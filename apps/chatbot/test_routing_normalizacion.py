# -*- coding: utf-8 -*-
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

from apps.chatbot.engine import router as chatbot_router
from apps.chatbot.engine.rules.conversation_manager import (
    SENTINEL_IR_COTIZACION, SENTINEL_MAS_INFO, SENTINEL_SEGUIMOS,
)
from apps.chatbot.engine.router import (
    HANDOFF_IA_REGEX, OPCION_COTIZAR_DESDE_RAG, SUGERENCIA_COTIZAR_DESDE_RAG,
)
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
            "Popayán",  # ubicacion_municipio
            "urbana",  # ubicacion_zona
            # área NO se repregunta acá: ya se capturó arriba ("5 m2") para
            # calcular el total del servicio 27 — ver
            # conversation_manager._campos_contacto_efectivos.
            "2 meses",  # plazo_dias
            "no",  # observaciones
            "Lunes en la mañana",  # preferencia_horario
            "Ana Torres",
            "3109876543",
            "ana@correo.com",
        ]
        resultado = None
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


# ---------------------------------------------------------------------------
# 5. Sugerencia "Quiero cotizar" al cerrar una respuesta del RAG (addendum)
# ---------------------------------------------------------------------------
# `adapter.get_response` se mockea a propósito: requiere Ollama vivo, y acá
# solo interesa la lógica de router.py que decide si agregar o no el cierre
# — no la calidad de la respuesta del LLM en sí (eso ya lo cubre RAGAS/
# Botium aparte).

class TestSugerenciaCotizarDesdeRAG:

    @patch('apps.chatbot.engine.router.adapter.get_response', return_value='Respuesta simulada del asesor.')
    def test_mensaje_con_categoria_real_agrega_la_sugerencia(self, _mock):
        # "desconocido" (sin el verbo quiero/necesito) -> sigue escalando
        # al RAG igual que antes del addendum, pero AHORA la respuesta
        # cierra invitando a "Quiero cotizar" porque sí menciona una
        # categoría real (cerámica -> pisos_paredes_pintura).
        session = FakeSession()
        resultado = chatbot_router.handle_message(session, "cuánto cuesta cambiar la cerámica de un baño")
        assert resultado["mode"] == "ai"
        assert SUGERENCIA_COTIZAR_DESDE_RAG in resultado["reply"]
        # Botón real (protocolo de options), no solo texto.
        assert resultado["options"] == [OPCION_COTIZAR_DESDE_RAG]

    @patch('apps.chatbot.engine.router.adapter.get_response', return_value='Respuesta simulada del asesor.')
    def test_pregunta_informativa_sin_categoria_no_agrega_la_sugerencia(self, _mock):
        session = FakeSession()
        resultado = chatbot_router.handle_message(session, "aceptan pagos con tarjeta de crédito")
        assert resultado["mode"] == "ai"
        assert SUGERENCIA_COTIZAR_DESDE_RAG not in resultado["reply"]
        assert resultado["options"] is None

    @patch('apps.chatbot.engine.router.adapter.get_response', return_value='Respuesta simulada del asesor.')
    def test_pulsar_el_boton_entra_al_arbol_sin_volver_a_llamar_a_la_ia(self, mock_ia):
        session = FakeSession()
        primero = chatbot_router.handle_message(session, "cuánto cuesta cambiar la cerámica de un baño")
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
        r = chatbot_router.handle_message(session, "y cuánto cuestan las puertas de madera")
        assert r["options"] == [OPCION_COTIZAR_DESDE_RAG]  # 'puertas' es de la categoría carpintería

        r = chatbot_router.handle_message(session, r["options"][0]["value"])
        assert "Retomamos donde quedamos" in r["reply"]
        assert session.intake_state["arbol_categoria"] == "carpinteria"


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
        assert "¿Quieres más información sobre este servicio, o seguimos?" in r["reply"]
        # La sesión sigue exactamente en el mismo punto del árbol.
        assert session.intake_state["arbol_paso"] == "mas_info"
        assert session.intake_state["en_arbol"] is True
        assert len(session.intake_state["servicios_acumulados"]) == 1

    @patch('apps.chatbot.engine.router.adapter.get_response', return_value='Respuesta breve del asesor.')
    def test_mas_informacion_repetida_no_duplica_el_servicio_acumulado(self, mock_ia):
        session = FakeSession()
        for paso in ("quiero cotizar", "plomeria_electricidad", "13a"):
            chatbot_router.handle_message(session, paso)

        chatbot_router.handle_message(session, SENTINEL_MAS_INFO)
        chatbot_router.handle_message(session, SENTINEL_MAS_INFO)
        r = chatbot_router.handle_message(session, SENTINEL_MAS_INFO)
        assert mock_ia.call_count == 3
        assert session.intake_state["arbol_paso"] == "mas_info"
        assert len(session.intake_state["servicios_acumulados"]) == 1
        assert "¿Quieres más información sobre este servicio, o seguimos?" in r["reply"]

        # Y "Seguimos" después de pedir información varias veces sigue
        # funcionando con normalidad.
        r = chatbot_router.handle_message(session, SENTINEL_SEGUIMOS)
        assert session.intake_state["arbol_paso"] == "agregar_servicio"
        assert mock_ia.call_count == 3  # "Seguimos" no vuelve a llamar al RAG
