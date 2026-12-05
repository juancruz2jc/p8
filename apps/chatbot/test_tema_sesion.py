# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_tema_sesion.py
# -----------------------------------------------------------------------------
# PRUEBAS de: memoria del tema y confirmación (pytest).
# Correr: python manage.py test apps.chatbot.test_tema_sesion
# (las marcadas pytest: python -m pytest apps/chatbot/test_tema_sesion.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
"""
test_tema_sesion.py
====================
Memoria estructurada de la sesión para el asesor RAG (`tema_sesion`) y el
fix de singular/plural en `detectar_categoria_en_texto`.

`adapter.get_response` se mockea: aquí solo importa qué `hint_busqueda` recibe
el RAG y qué decide el router, no la calidad de la respuesta del LLM (eso lo
cubren Botium/RAGAS). El estado se serializa a JSON en cada turno, igual que
el `JSONField` de `ChatSession`.
"""

import json
from unittest.mock import patch

import pytest

from apps.chatbot.engine import router as chatbot_router
from apps.chatbot.engine.rules import servicios_catalogo as catalogo
from apps.chatbot.engine.rules.nlp_engine import clasificar_intencion

SI = "__tema_si__"
NO = "__tema_no__"
# Ajuste (mejoras 6A, E2/E3): sin tema previo, "quiero cotizar" abre la
# pregunta abierta (la lista, con "Ver lista de servicios"); el menú de
# categorías va en pantallas de máximo 6: 4 + "Ver más" + "Otra cosa".
MENU_CATEGORIAS = 6
HINT_PISOS = catalogo.HINT_BUSQUEDA_RAG["pisos_paredes_pintura"]
HINT_CARPINTERIA = catalogo.HINT_BUSQUEDA_RAG["carpinteria"]


class FakeSession:
    def __init__(self):
        self.mode = "intake"
        self.intake_state = {}


class Chat:
    def __init__(self):
        self.session = FakeSession()
        self.ia = patch.object(chatbot_router.adapter, "get_response", return_value="Respuesta simulada.")
        self.mock_ia = self.ia.start()
        self.ultimo = None

    def cerrar(self):
        self.ia.stop()

    def di(self, mensaje):
        self.session.intake_state = json.loads(json.dumps(self.session.intake_state))
        self.ultimo = chatbot_router.handle_message(self.session, mensaje)
        return self.ultimo

    @property
    def st(self):
        return self.session.intake_state

    @property
    def tema(self):
        return (self.st.get("tema_sesion") or {}).get("categoria")

    def valores(self):
        return [o["value"] for o in (self.ultimo.get("options") or [])]

    def ultimo_hint(self):
        return self.mock_ia.call_args.kwargs.get("hint_busqueda")


@pytest.fixture
def chat():
    c = Chat()
    yield c
    c.cerrar()


# ---------------------------------------------------------------------------
# 1. tema_sesion se persiste; un mensaje sin categoría no lo borra
# ---------------------------------------------------------------------------

class TestPersistenciaDelTema:

    def test_pregunta_del_asesor_con_categoria_deja_el_tema(self, chat):
        assert chat.tema is None
        chat.di("qué tipo de cerámica recomiendan para un baño")
        assert chat.tema == "pisos_paredes_pintura"
        assert chat.st["tema_sesion"]["turno"] == 1

    def test_mensaje_sin_categoria_no_borra_el_tema(self, chat):
        chat.di("qué tipo de cerámica recomiendan para un baño")
        chat.di("aceptan pagos con tarjeta de crédito")
        assert chat.tema == "pisos_paredes_pintura"

    def test_cambio_real_de_tema_sobrescribe(self, chat):
        chat.di("qué tipo de cerámica recomiendan para un baño")
        assert chat.tema == "pisos_paredes_pintura"
        chat.di("y cuánto cuestan las ventanas en aluminio")
        assert chat.tema == "carpinteria"      # B, no se quedó pegado a A
        assert chat.st["tema_sesion"]["turno"] == 2

    def test_elegir_categoria_en_el_arbol_tambien_actualiza_el_tema(self, chat):
        chat.di("qué tipo de cerámica recomiendan para un baño")
        chat.di("quiero cotizar")
        chat.di(NO)                       # "No, elegir otra" -> menú de categorías
        assert chat.tema == "pisos_paredes_pintura"
        chat.di("carpinteria")            # el usuario elige una categoría con el botón
        assert chat.tema == "carpinteria"


# ---------------------------------------------------------------------------
# 2. tema_sesion como respaldo del hint de recuperación
# ---------------------------------------------------------------------------

class TestHintDeRecuperacion:

    def test_sin_categoria_propia_usa_el_tema_recordado(self, chat):
        chat.di("qué tipo de cerámica recomiendan para un baño")
        chat.di("aceptan pagos con tarjeta de crédito")
        assert chat.ultimo_hint() == HINT_PISOS

    def test_sin_tema_ni_arbol_no_hay_hint(self, chat):
        chat.di("aceptan pagos con tarjeta de crédito")
        assert chat.ultimo_hint() is None

    def test_categoria_propia_gana_sobre_el_tema_recordado(self, chat):
        chat.di("qué tipo de cerámica recomiendan para un baño")
        chat.di("y cuánto cuestan las ventanas en aluminio")
        # El hint NO es el del tema viejo (pisos): el mensaje trae su propio tema.
        assert chat.ultimo_hint() != HINT_PISOS

    def test_el_hint_nunca_se_mezcla_con_el_texto_que_ve_el_llm(self, chat):
        chat.di("qué tipo de cerámica recomiendan para un baño")
        chat.di("aceptan pagos con tarjeta de crédito")
        # El mensaje que recibe el RAG es exactamente el del usuario.
        assert chat.mock_ia.call_args.args[0] == "aceptan pagos con tarjeta de crédito"


# ---------------------------------------------------------------------------
# 3. Intención de cotizar sin categoría -> confirmación, no suposición
# ---------------------------------------------------------------------------

class TestConfirmacionDeTema:

    def test_caso_motivador_quiero_cotizarlo_pregunta_con_la_categoria_correcta(self, chat):
        chat.di("qué tipo de cerámica recomiendan para un baño")
        assert chat.tema == "pisos_paredes_pintura"

        r = chat.di("quiero cotizarlo")
        assert r["mode"] == "intake"
        assert r["reply"] == (
            "Con gusto. Por lo que veníamos hablando, ¿tu solicitud es sobre "
            "*Pisos, paredes y pintura*?"
        )
        assert [(o["label"], o["value"]) for o in r["options"]] == [
            ("Sí, es eso", SI), ("No, quiero otro servicio", NO),
        ]
        assert chat.st["en_arbol"] is False     # no entró al árbol en silencio
        assert chat.mock_ia.call_count == 1     # ni volvió a llamar a la IA

    @pytest.mark.parametrize("frase", [
        "quiero cotizarlo", "ayúdenme a avanzar con eso", "quiero cotizar",
        "quisiera una cotización", "necesito proceder con eso",
    ])
    def test_distintas_formas_de_pedirlo_sin_nombrar_la_categoria(self, chat, frase):
        chat.di("qué tipo de cerámica recomiendan para un baño")
        r = chat.di(frase)
        assert chat.valores() == [SI, NO], frase

    def test_si_continuar_entra_directo_al_submenu_de_esa_categoria(self, chat):
        chat.di("qué tipo de cerámica recomiendan para un baño")
        chat.di("quiero cotizarlo")
        r = chat.di(SI)
        assert chat.st["en_arbol"] is True
        assert chat.st["arbol_categoria"] == "pisos_paredes_pintura"
        assert chat.st["arbol_paso"] == "grupo"            # saltó la elección de categoría
        assert "Perfecto, continuamos con *Pisos, paredes y pintura*" in r["reply"]
        assert "__volver__" in chat.valores()
        # "← Volver" desde ahí regresa al menú de las 7 categorías.
        chat.di("__volver__")
        assert chat.st["arbol_paso"] == "categoria" and len(chat.valores()) == MENU_CATEGORIAS

    def test_no_elegir_otra_muestra_el_menu_normal_de_7_categorias(self, chat):
        chat.di("qué tipo de cerámica recomiendan para un baño")
        chat.di("quiero cotizarlo")
        chat.di(NO)
        assert chat.st["en_arbol"] is True and chat.st["arbol_paso"] == "categoria"
        assert len(chat.valores()) == MENU_CATEGORIAS and "__ip_ver_mas__" in chat.valores()

    def test_la_confirmacion_persiste_al_reabrir_el_widget(self, chat):
        chat.di("qué tipo de cerámica recomiendan para un baño")
        chat.di("quiero cotizarlo")
        estado = chatbot_router.obtener_estado_actual(chat.session)
        assert [o["value"] for o in estado["options"]] == [SI, NO]
        chat.di("hola, ¿qué horarios tienen?")     # cualquier otro mensaje la descarta
        assert chatbot_router.obtener_estado_actual(chat.session)["options"] is None

    def test_mismo_tema_que_la_categoria_en_curso_reanuda_sin_preguntar(self, chat):
        for paso in ("quiero una cotización", "pisos_paredes_pintura", "__ir_a_rag__"):
            chat.di(paso)
        chat.di("qué tal es un cielo raso en pvc")   # tema == categoría del árbol (sin pedir una obra)
        r = chat.di("quiero cotizarlo")
        assert "Retomamos donde quedamos" in r["reply"]
        assert chat.st["en_arbol"] is True

    def test_si_conto_una_obra_concreta_se_ofrece_cotizar_eso(self, chat):
        # Mejoras dic-2026: "cuánto cuesta un cielo raso en pvc" es una obra
        # concreta (necesidad): se pregunta por ESO y "Sí" va directo al servicio.
        for paso in ("quiero una cotización", "pisos_paredes_pintura", "__ir_a_rag__"):
            chat.di(paso)
        chat.di("cuánto cuesta un cielo raso en pvc")
        r = chat.di("quiero cotizarlo")
        # Parte 1 (dic-2026): sin eco de la frase del cliente.
        assert "el trabajo que me contaste" in r["reply"] and "«" not in r["reply"]
        assert chat.valores() == [SI, NO]

    def test_mensaje_con_categoria_propia_no_pide_confirmacion(self, chat):
        chat.di("qué tipo de cerámica recomiendan para un baño")
        r = chat.di("quiero cotizar unas ventanas")     # trae su propia categoría
        assert chat.valores() != [SI, NO]
        # Ajuste (6A, I1): el trabajo nombrado se resuelve con el léxico (una
        # pregunta sobre la ventana) en lugar de abrir el menú de la categoría.
        assert "ventana" in r["reply"].lower()


# ---------------------------------------------------------------------------
# 3b. Control: sin tema previo el comportamiento es el de siempre
# ---------------------------------------------------------------------------

class TestSinTemaPrevio:

    @pytest.mark.parametrize("frase", ["quiero cotizar", "quiero cotizarlo", "ayúdenme a avanzar con eso"])
    def test_cae_a_la_pregunta_abierta(self, chat, frase):
        r = chat.di(frase)
        assert chat.tema is None
        assert r["mode"] == "intake"
        assert not chat.st["en_arbol"]
        assert chat.valores() == ["__ip_lista__"] and SI not in chat.valores()
        assert chat.mock_ia.call_count == 0
        chat.di("__ip_lista__")
        assert chat.st["en_arbol"] is True and chat.st["arbol_paso"] == "categoria"
        assert len(chat.valores()) == MENU_CATEGORIAS

    def test_clic_viejo_de_confirmacion_sin_tema_no_falla_y_da_el_menu(self, chat):
        chat.di(SI)
        assert chat.st["arbol_paso"] == "categoria" and len(chat.valores()) == MENU_CATEGORIAS

    def test_nueva_consulta_tras_finalizar_olvida_el_tema(self, chat):
        chat.di("qué tipo de cerámica recomiendan para un baño")
        chat.st["finalizada"] = True      # una sesión finalizada real conserva en_contacto=True
        chat.st["en_contacto"] = True
        chat.di("nueva")
        assert chat.tema is None


# ---------------------------------------------------------------------------
# 5. Singular / plural en detectar_categoria_en_texto
# ---------------------------------------------------------------------------

class TestSingularPlural:

    @pytest.mark.parametrize("frase, categoria", [
        ("cuánto cuesta una puerta", "carpinteria"),              # antes: None
        ("quiero cambiar la ventana de la sala", "carpinteria"),   # antes: None
        ("necesito un closet a medida", "carpinteria"),            # antes: None
        ("cuánto cuesta un piso nuevo", "pisos_paredes_pintura"),  # antes: None
        ("hay que reparar una pared", "pisos_paredes_pintura"),    # antes: None
        ("instalación de un sanitario", "bano_cocina_integral"),   # antes: None
        ("construcción de una rampa", "fachada_exteriores"),       # antes: None
    ])
    def test_singular_que_antes_no_se_detectaba(self, frase, categoria):
        assert catalogo.detectar_categoria_en_texto(frase) == categoria

    @pytest.mark.parametrize("frase, categoria", [
        ("cuánto cuestan las puertas", "carpinteria"),
        ("cuánto cuestan las ventanas", "carpinteria"),
        ("cambiar los pisos", "pisos_paredes_pintura"),
        ("cuánto cuestan las pinturas", "pisos_paredes_pintura"),  # plural de una clave singular
        ("cotizar una remodelación de baño", "bano_cocina_integral"),
    ])
    def test_plural_sigue_funcionando(self, frase, categoria):
        assert catalogo.detectar_categoria_en_texto(frase) == categoria

    @pytest.mark.parametrize("frase", [
        "aceptan pagos con tarjeta de crédito", "hacen descuentos", "cuál es el horario",
        "trabajan en Cali", "cuánto dura la garantía",
    ])
    def test_sin_falsos_positivos_nuevos(self, frase):
        assert catalogo.detectar_categoria_en_texto(frase) is None

    @pytest.mark.parametrize("frase", [
        "¿y cuánto cuestan dos manos, solo mano de obra?",
        "cuánto cobran de mano de obra por m2",
        "el precio es solo mano de obra o con materiales",
    ])
    def test_mano_de_obra_no_se_confunde_con_construccion_nueva(self, frase):
        assert catalogo.detectar_categoria_en_texto(frase) is None

    def test_obra_gris_y_obra_a_secas_siguen_detectandose(self):
        assert catalogo.detectar_categoria_en_texto("tienen obra gris") == "construccion_nueva"
        assert catalogo.detectar_categoria_en_texto("hacen la obra en Cali") == "construccion_nueva"
        # Mezcla: la mano de obra se ignora pero la categoría real del mensaje se conserva.
        assert catalogo.detectar_categoria_en_texto("cerámica, solo mano de obra") == "pisos_paredes_pintura"

    def test_pregunta_de_precio_con_mano_de_obra_no_pisa_el_tema_recordado(self, chat):
        chat.di("qué tipo de cerámica recomiendan para un baño")
        chat.di("¿y cuánto cuestan dos manos, solo mano de obra?")
        assert chat.tema == "pisos_paredes_pintura"          # NO se volvió construccion_nueva
        # Ajuste (N1): una pregunta de precio ya no va al asesor (no hay hint
        # de búsqueda); la responde la política de precios sobre el tema que
        # se venía hablando, no sobre obra nueva.
        assert chat.ultimo_hint() is None
        assert "visita técnica" in chat.ultimo["reply"]
        assert "construcción" not in chat.ultimo["reply"].lower()

    def test_quiero_una_puerta_ahora_arranca_la_entrevista(self):
        assert clasificar_intencion("quiero una puerta nueva").nombre == "iniciar_entrevista"
