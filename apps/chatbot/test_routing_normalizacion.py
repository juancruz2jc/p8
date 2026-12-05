# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_routing_normalizacion.py
# -----------------------------------------------------------------------------
# PRUEBAS de: router reglas/IA y gancho comercial (pytest).
# Correr: python manage.py test apps.chatbot.test_routing_normalizacion
# (las marcadas pytest: python -m pytest apps/chatbot/test_routing_normalizacion.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
"""
test_routing_normalizacion.py
==============================
Regresión para el bug de enrutamiento del chatbot: las regex de control
(inicio de entrevista, cancelación, handoff explícito a IA) se evaluaban
contra el texto crudo del usuario en vez de contra `normalizar()` (minúsculas
+ sin tildes), el mismo criterio que ya usaba `buscar_mejor_faq`.

Efecto en producción: un usuario que escribía "quiero una cotización" (con
tilde) no activaba `iniciar_entrevista` -> `clasificar_intencion` devolvía
"desconocido" -> `router.py` escalaba el turno a la IA (que improvisa varias
preguntas en un solo mensaje) -> cuando en un turno posterior el patrón sí
coincidía (por azar de redacción), la FSM de `conversation_manager.py`
arrancaba desde cero y repetía preguntas ya respondidas.

Estos tests no requieren Django configurado ni base de datos: usan un doble
de prueba (`FakeSession`) en vez de `ChatSession`, igual que
`apps/chatbot/tests.py` ya hacía con la lógica pura del motor de reglas.
"""

from unittest.mock import patch

import pytest

from apps.chatbot.agenda_falsa import PRIMERA_FRANJA, AgendaFalsa
from apps.chatbot.engine import preguntas_turno, router as chatbot_router
from apps.chatbot.engine.rules.conversation_manager import (
    SENTINEL_ACEPTO_DATOS, SENTINEL_IR_COTIZACION, SENTINEL_MAS_INFO, SENTINEL_SEGUIMOS,
)
from apps.chatbot.engine.adapter import MENSAJE_NO_DISPONIBLE
from apps.chatbot.engine.respuesta_rag import GANCHOS_CATEGORIA, GANCHOS_GENERALES, OBJETO_CATEGORIA
from apps.chatbot.engine.router import HANDOFF_IA_REGEX, OPCION_COTIZAR_DESDE_RAG
from apps.chatbot.engine.rules.nlp_engine import clasificar_intencion, normalizar


class FakeSession:
    """Doble de prueba de `ChatSession`: `router.handle_message` solo lee y
    escribe `.mode` / `.intake_state`, así que no hace falta Django ni BD."""

    def __init__(self):
        self.mode = "intake"
        self.intake_state = {}


# ---------------------------------------------------------------------------
# 1. clasificar_intencion — variantes con y sin tilde deben clasificar igual
# ---------------------------------------------------------------------------

class TestClasificarIntencionNormalizacion:

    def test_reproduce_bug_cotizacion_con_tilde(self):
        # Caso exacto reportado: con el código viejo esto devolvía
        # "desconocido" en vez de "iniciar_entrevista".
        assert clasificar_intencion("quiero una cotización").nombre == "iniciar_entrevista"

    @pytest.mark.parametrize("con_tilde, sin_tilde", [
        ("quiero una cotización", "quiero una cotizacion"),
        ("quiero una remodelación", "quiero una remodelacion"),
        ("quiero una construcción", "quiero una construccion"),
        ("necesito remodelar el baño de mi casa", "necesito remodelar el bano de mi casa"),
    ])
    def test_iniciar_entrevista_tilde_y_sin_tilde_son_equivalentes(self, con_tilde, sin_tilde):
        assert clasificar_intencion(con_tilde).nombre == "iniciar_entrevista"
        assert clasificar_intencion(sin_tilde).nombre == "iniciar_entrevista"

    def test_iniciar_entrevista_con_tilde_en_frase_completa(self):
        intent = clasificar_intencion("Hola, quisiera una cotización para mi proyecto")
        assert intent.nombre == "iniciar_entrevista"

    def test_iniciar_entrevista_con_area_con_tilde(self):
        intent = clasificar_intencion("quiero cotizar, el área del apartamento es de 45 m2")
        assert intent.nombre == "iniciar_entrevista"

    @pytest.mark.parametrize("mensaje", ["cancelar", "ya no quiero", "olvídalo", "olvidalo"])
    def test_cancelar_tilde_y_sin_tilde(self, mensaje):
        assert clasificar_intencion(mensaje).nombre == "cancelar"

    @pytest.mark.parametrize("con_tilde, sin_tilde", [
        ("qué tal", "que tal"),
        ("buenos días", "buenos dias"),
    ])
    def test_saludo_tilde_y_sin_tilde(self, con_tilde, sin_tilde):
        assert clasificar_intencion(con_tilde).nombre == "saludo"
        assert clasificar_intencion(sin_tilde).nombre == "saludo"

    def test_afirmacion_asi_es(self):
        # "así es" en modo estructurado no debe interpretarse como FAQ ni
        # romper el flujo (queda como respuesta de campo salvo que matchee FAQ).
        assert clasificar_intencion(
            "así es", modo_estructurado=True
        ).nombre == "respuesta_campo"

    def test_pregunta_de_precio_no_matchea_ni_con_tilde(self):
        # Las preguntas de precio se escalan a IA a propósito (RAG consulta
        # la lista de precios completa); esto debe ser consistente con y sin
        # tilde, no depender de cómo el usuario acentuó "cuánto".
        con_tilde = clasificar_intencion("cuánto cuesta cambiar la cerámica de un baño")
        sin_tilde = clasificar_intencion("cuanto cuesta cambiar la ceramica de un bano")
        assert con_tilde.nombre == "desconocido"
        assert sin_tilde.nombre == "desconocido"


# ---------------------------------------------------------------------------
# 2. HANDOFF_IA_REGEX (router.py) — mismo criterio de normalización
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("mensaje", [
    "quiero hablar con el asistente de ia",
    "necesito ayuda más avanzada",
    "necesito ayuda mas avanzada",
])
def test_handoff_ia_regex_matchea_con_y_sin_tilde(mensaje):
    assert HANDOFF_IA_REGEX.search(normalizar(mensaje))


# ---------------------------------------------------------------------------
# 3. router.handle_message — el primer turno con tildes debe entrar en FSM
#    sin pasar por la IA, y no debe duplicar preguntas ya respondidas.
# ---------------------------------------------------------------------------

class TestRouterHandleMessage:

    def test_primer_turno_con_tildes_entra_en_arbol_sin_ia(self):
        session = FakeSession()
        resultado = chatbot_router.handle_message(
            session, "Hola, quisiera una cotización para mi proyecto"
        )

        assert resultado["mode"] == "intake"
        assert session.mode == "intake"
        # Debe arrancar mostrando el menú de categorías del árbol (por
        # botones), no una improvisación de la IA con varias preguntas en
        # un solo mensaje.
        assert resultado["options"] is not None
        assert len(resultado["options"]) >= 6
        assert session.intake_state["en_arbol"] is True
        assert session.intake_state["arbol_paso"] == "categoria"

    def test_navegacion_del_arbol_no_pasa_a_ia_y_no_repite_menu(self):
        session = FakeSession()
        chatbot_router.handle_message(session, "quiero una cotización")  # arranca el árbol

        turnos = ["carpinteria", "27"]  # categoría -> servicio (sin submenú)
        respuestas = []
        for mensaje in turnos:
            resultado = chatbot_router.handle_message(session, mensaje)
            assert resultado["mode"] == "intake", "no debe escalar a IA durante el árbol"
            respuestas.append(resultado["reply"])

        # El menú de categorías (primer turno) no debe repetirse en los
        # turnos siguientes de la misma navegación.
        menu_categorias = respuestas[0]
        assert menu_categorias not in respuestas[1:]

    def test_flujo_completo_una_sola_ficha_sin_pasar_a_ia(self):
        session = FakeSession()
        pasos = [
            "hola",
            "quiero una cotización",
            "carpinteria",
            "27",  # Closets y muebles a medida (se cobra por m² -> pide área)
            "5 m2",
            "solo_mano_obra",  # tiene ambos niveles de precio -> pregunta preferencia
            # Addendum (selección de múltiples servicios): ruta más corta
            # tras resolver el servicio, para llegar a Fase 3 con uno solo.
            SENTINEL_SEGUIMOS,
            SENTINEL_IR_COTIZACION,
            SENTINEL_ACEPTO_DATOS,  # autorización de datos (Ley 1581)
            "__sin_mapa__",  # ubicacion: camino escrito
            "Popayán",  # ubicacion_municipio
            "urbana",  # ubicacion_zona
            "Carrera 9 # 4-35, barrio Valencia",  # direccion
            "no",  # referencia
            # área NO se repregunta acá: ya se capturó arriba ("5 m2") para
            # calcular el total del servicio 27 — ver
            # conversation_manager._campos_contacto_efectivos.
            "2 meses",  # plazo_dias
            "no",  # observaciones
            "Ana Torres",
            "3109876543",
            "ana@correo.com", "__perfil__propietario_vivienda",
            "__confirmar_resumen__",  # resumen antes de crear la solicitud
            PRIMERA_FRANJA,  # horario_visita (menú desplegable)
        ]
        resultado = None
        with patch.object(chatbot_router._manager, "agenda", AgendaFalsa()):
            for paso in pasos:
                resultado = chatbot_router.handle_message(session, paso)
                assert resultado["mode"] == "intake", (
                    f"la sesión saltó a modo ai en el paso {paso!r}"
                )

        assert resultado["ficha_proyecto"] is not None
        ficha = resultado["ficha_proyecto"]
        assert ficha["cliente_nombre"] == "Ana Torres"
        assert ficha["cliente_email"] == "ana@correo.com"
        assert ficha["servicio_ids"] == ["27"]
        assert ficha["categoria_servicio"] == "carpinteria"
        assert ficha["area_m2"] == 5.0  # reutilizado de area_o_longitud, no repreguntado
        assert "presupuesto_cliente" not in ficha
        assert ficha["plazo_dias"] == 60
        assert ficha["horario_visita"] == PRIMERA_FRANJA


# ---------------------------------------------------------------------------
# 5. Gancho comercial + botón "Quiero cotizar" al cerrar respuestas del RAG
# ---------------------------------------------------------------------------
# `adapter.get_response` se mockea a propósito: requiere Ollama vivo, y acá
# solo interesa la lógica de router.py que agrega el cierre
# — no la calidad de la respuesta del LLM en sí (eso ya lo cubre RAGAS/
# Botium aparte).

class TestSugerenciaCotizarDesdeRAG:

    @patch('apps.chatbot.engine.router.adapter.get_response', return_value='Respuesta simulada del asesor.')
    def test_mensaje_con_categoria_real_cierra_con_gancho_del_tema(self, _mock):
        # Cerámica -> pisos_paredes_pintura: el gancho nombra ese tema. (Una
        # pregunta INFORMATIVA: si el cliente cuenta una obra concreta, el
        # cierre es "Anoté lo que me contaste", ver test_mejoras_conversacion.)
        session = FakeSession()
        resultado = chatbot_router.handle_message(session, "qué tipo de cerámica recomiendan para un baño")
        assert resultado["mode"] == "ai"
        assert resultado["reply"].startswith("Respuesta simulada del asesor.\n\n")
        assert OBJETO_CATEGORIA["pisos_paredes_pintura"] in resultado["reply"]
        # Botón real (protocolo de options), no solo texto.
        assert resultado["options"] == [OPCION_COTIZAR_DESDE_RAG]

    @patch('apps.chatbot.engine.router.adapter.get_response', return_value='Respuesta simulada del asesor.')
    def test_pregunta_suelta_sin_categoria_tambien_cierra_invitando_a_cotizar(self, _mock):
        session = FakeSession()
        resultado = chatbot_router.handle_message(session, "aceptan pagos con tarjeta de crédito")
        assert resultado["mode"] == "ai"
        assert any(g in resultado["reply"] for g in GANCHOS_GENERALES)
        assert resultado["options"] == [OPCION_COTIZAR_DESDE_RAG]

    @patch('apps.chatbot.engine.router.adapter.get_response', return_value='Respuesta simulada del asesor.')
    def test_curioso_no_recibe_gancho_pero_conserva_el_boton(self, _mock):
        # P4: la regla aplica solo con perfil respondido ("Solo estoy explorando"
        # en una Fase 3 ya iniciada); sin perfil, el gancho sale siempre.
        session = FakeSession()
        session.intake_state = {"datos": {"perfil": "explorando"}}
        resultado = chatbot_router.handle_message(session, "aceptan pagos con tarjeta de crédito")
        assert resultado["reply"] == "Respuesta simulada del asesor."
        assert resultado["options"] == [OPCION_COTIZAR_DESDE_RAG]
        assert session.nivel == "Curioso"

    @patch('apps.chatbot.engine.router.adapter.get_response', return_value='Respuesta simulada del asesor.')
    def test_el_gancho_rota_entre_turnos(self, _mock):
        session = FakeSession()
        r1 = chatbot_router.handle_message(session, "aceptan pagos con tarjeta de crédito")
        r2 = chatbot_router.handle_message(session, "trabajan los domingos")
        assert r1["reply"] != r2["reply"]

    @patch('apps.chatbot.engine.router.adapter.get_response', return_value=MENSAJE_NO_DISPONIBLE)
    def test_sin_gancho_si_el_asesor_no_esta_disponible(self, _mock):
        session = FakeSession()
        resultado = chatbot_router.handle_message(session, "aceptan pagos con tarjeta de crédito")
        assert resultado["reply"] == MENSAJE_NO_DISPONIBLE
        assert resultado["options"] is None

    def test_los_ganchos_solo_usan_politicas_reales(self):
        # Ninguna promesa que la empresa no ofrezca (ver
        # 02_Politicas_y_Condiciones_P8.txt): nada de descuentos, y la
        # visita gratuita siempre con su condición (Popayán).
        for gancho in GANCHOS_GENERALES + GANCHOS_CATEGORIA:
            texto = gancho.lower()
            assert "descuento" not in texto and "rebaja" not in texto
            if "gratuita" in texto or "gratis" in texto:
                assert "popayán" in texto

    @patch('apps.chatbot.engine.router.adapter.get_response', return_value='Respuesta simulada del asesor.')
    def test_pulsar_el_boton_entra_al_arbol_sin_volver_a_llamar_a_la_ia(self, mock_ia):
        session = FakeSession()
        primero = chatbot_router.handle_message(session, "qué tipo de cerámica recomiendan para un baño")
        boton = primero["options"][0]
        assert session.mode == "ai" and mock_ia.call_count == 1

        segundo = chatbot_router.handle_message(session, boton["value"])
        assert mock_ia.call_count == 1, "el clic no debe volver a consultar al RAG"
        assert segundo["mode"] == "intake" and session.mode == "intake"
        # Desde la memoria de sesión, el mensaje que disparó el botón ya dejó
        # un tema recordado: en vez de asumirlo, se pide confirmarlo.
        assert [o["value"] for o in segundo["options"]] == ["__tema_si__", "__tema_no__"]
        assert "Pisos, paredes y pintura" in segundo["reply"]

        tercero = chatbot_router.handle_message(session, "__tema_si__")
        assert mock_ia.call_count == 1
        assert session.intake_state["en_arbol"] is True
        assert session.intake_state["arbol_categoria"] == "pisos_paredes_pintura"
        assert session.intake_state["arbol_paso"] == "grupo"  # saltó la elección de categoría

    @patch('apps.chatbot.engine.router.adapter.get_response', return_value='Respuesta simulada del asesor.')
    def test_boton_desde_una_categoria_ya_explorada_retoma_donde_iba(self, _mock):
        session = FakeSession()
        for paso in ("quiero una cotización", "carpinteria", "__ir_a_rag__"):
            chatbot_router.handle_message(session, paso)
        assert session.mode == "ai"
        r = chatbot_router.handle_message(session, "las puertas de madera aguantan la humedad")
        # Ya venía en carpintería: en vez de "¿quieres saber cuánto te
        # costaría...?", se ofrece seguir con la solicitud donde la dejó.
        assert r["options"] == [{"label": "Seguir con mi solicitud", "value": "__seguir_solicitud__"}]
        assert "seguimos con tu solicitud de *Puertas, ventanas o muebles a medida*" in r["reply"]

        r = chatbot_router.handle_message(session, r["options"][0]["value"])
        assert "Retomamos donde quedamos" in r["reply"]
        assert session.intake_state["arbol_categoria"] == "carpinteria"

    @patch('apps.chatbot.engine.router.adapter.get_response', return_value='Respuesta simulada del asesor.')
    def test_explorando_una_categoria_y_cuenta_una_obra_se_ofrece_cotizar_esa(self, _mock):
        session = FakeSession()
        for paso in ("quiero una cotización", "carpinteria", "__ir_a_rag__"):
            chatbot_router.handle_message(session, paso)
        r = chatbot_router.handle_message(session, "y cuánto cuestan las puertas de madera")
        # Ajuste (N1): la pregunta de precio se responde con la política de
        # precios (sin cifras) y se ofrece cotizar ESA obra con el botón
        # "Cotizar ese trabajo" (antes: "Anoté lo que me contaste" + "Contar mi idea").
        assert r["options"] == [{"label": preguntas_turno.ETIQUETA_COTIZAR_TEMA,
                                 "value": preguntas_turno.SENT_COTIZAR_TEMA}]
        assert "puerta" in r["reply"].lower() and "visita técnica" in r["reply"]
        r = chatbot_router.handle_message(session, r["options"][0]["value"])
        # Parte 1 (dic-2026): sin eco de la frase del cliente; el nombre del catálogo.
        assert "puerta" in r["reply"].lower() and "«" not in r["reply"]


# ---------------------------------------------------------------------------
# 6. Selección de múltiples servicios: botón "Más información" (addendum)
# ---------------------------------------------------------------------------

class TestMasInfoRouterIntegration:
    """El botón "Más información" (ver conversation_manager._avanzar_arbol_mas_info)
    necesita al asesor RAG para ESTE turno sin escalar la sesión a modo IA
    — router.py es quien de verdad llama a `adapter.get_response` y pega la
    respuesta con la pregunta "¿más información o seguimos?" repetida, todo
    en un solo turno."""

    @patch('apps.chatbot.engine.router.adapter.get_response', return_value='Incluye sellado con silicona alrededor de la base.')
    def test_mas_informacion_llama_al_rag_y_repite_la_pregunta_sin_escalar(self, mock_ia):
        session = FakeSession()
        for paso in ("quiero cotizar", "plomeria_electricidad", "13a"):
            chatbot_router.handle_message(session, paso)
        assert session.intake_state["arbol_paso"] == "mas_info"

        r = chatbot_router.handle_message(session, SENTINEL_MAS_INFO)
        assert mock_ia.call_count == 1
        assert r["mode"] == "intake" and session.mode == "intake"
        assert "Incluye sellado con silicona alrededor de la base." in r["reply"]
        assert "¿Seguimos con tu solicitud?" in r["reply"]
        # "Más información" ya no se vuelve a ofrecer para este servicio.
        assert [o["value"] for o in r["options"]] == [SENTINEL_SEGUIMOS, "__volver__"]
        # La sesión sigue exactamente en el mismo punto del árbol.
        assert session.intake_state["arbol_paso"] == "mas_info"
        assert session.intake_state["en_arbol"] is True
        assert len(session.intake_state["servicios_acumulados"]) == 1

    @patch('apps.chatbot.engine.router.adapter.get_response', return_value='Respuesta breve del asesor.')
    def test_mas_informacion_solo_una_vez_por_servicio(self, mock_ia):
        # Pedirla otra vez (botón viejo del historial) devolvía siempre la
        # misma respuesta: un ciclo sin salida. Ahora no se repite.
        session = FakeSession()
        for paso in ("quiero cotizar", "plomeria_electricidad", "13a"):
            chatbot_router.handle_message(session, paso)

        chatbot_router.handle_message(session, SENTINEL_MAS_INFO)
        r = chatbot_router.handle_message(session, SENTINEL_MAS_INFO)
        assert mock_ia.call_count == 1, "la segunda vez no consulta al RAG"
        assert "Ya te compartí la información de este servicio" in r["reply"]
        assert SENTINEL_MAS_INFO not in [o["value"] for o in r["options"]]
        assert session.intake_state["arbol_paso"] == "mas_info"
        assert len(session.intake_state["servicios_acumulados"]) == 1

        r = chatbot_router.handle_message(session, SENTINEL_SEGUIMOS)
        assert session.intake_state["arbol_paso"] == "agregar_servicio"
        assert mock_ia.call_count == 1  # "Seguimos" no vuelve a llamar al RAG

    @patch('apps.chatbot.engine.router.adapter.get_response', return_value='Respuesta breve del asesor.')
    def test_otro_servicio_de_la_misma_solicitud_si_ofrece_mas_informacion(self, mock_ia):
        session = FakeSession()
        for paso in ("quiero cotizar", "plomeria_electricidad", "13a", SENTINEL_MAS_INFO,
                     SENTINEL_SEGUIMOS, "__agregar_servicio__", "plomeria_electricidad", "13b"):
            r = chatbot_router.handle_message(session, paso)
        assert SENTINEL_MAS_INFO in [o["value"] for o in r["options"]]
        chatbot_router.handle_message(session, SENTINEL_MAS_INFO)
        assert mock_ia.call_count == 2

    @patch('apps.chatbot.engine.router.adapter.get_response', return_value='Respuesta breve del asesor.')
    def test_volver_y_reelegir_el_mismo_servicio_no_reabre_el_ciclo(self, mock_ia):
        session = FakeSession()
        for paso in ("quiero cotizar", "plomeria_electricidad", "13a", SENTINEL_MAS_INFO,
                     "__volver__", "13a"):
            r = chatbot_router.handle_message(session, paso)
        assert session.intake_state["arbol_paso"] == "mas_info"
        assert SENTINEL_MAS_INFO not in [o["value"] for o in r["options"]]

    @patch('apps.chatbot.engine.router.adapter.get_response', return_value='Respuesta breve del asesor.')
    def test_una_solicitud_nueva_desde_cero_vuelve_a_ofrecerla(self, mock_ia):
        session = FakeSession()
        for paso in ("quiero cotizar", "plomeria_electricidad", "13a", SENTINEL_MAS_INFO, "cancelar",
                     "quiero cotizar", "__tema_no__", "plomeria_electricidad", "13a"):
            r = chatbot_router.handle_message(session, paso)
        assert session.intake_state["arbol_paso"] == "mas_info"
        assert SENTINEL_MAS_INFO in [o["value"] for o in r["options"]]
