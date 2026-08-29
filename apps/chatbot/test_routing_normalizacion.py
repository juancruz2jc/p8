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

import pytest

from apps.chatbot.engine import router as chatbot_router
from apps.chatbot.engine.router import HANDOFF_IA_REGEX
from apps.chatbot.engine.rules.conversation_manager import CAMPOS_ENTREVISTA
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

    def test_primer_turno_con_tildes_entra_en_fsm_sin_ia(self):
        session = FakeSession()
        resultado = chatbot_router.handle_message(
            session, "Hola, quisiera una cotización para mi proyecto"
        )

        assert resultado["mode"] == "intake"
        assert session.mode == "intake"
        # Debe arrancar exactamente con la primera pregunta ya redactada en
        # CAMPOS_ENTREVISTA, no con una improvisación de la IA con varias
        # preguntas en un solo mensaje.
        assert CAMPOS_ENTREVISTA[0][1] in resultado["reply"]
        assert session.intake_state["en_entrevista"] is True
        assert session.intake_state["indice_campo"] == 0

    def test_una_pregunta_por_turno_sin_repetir(self):
        session = FakeSession()
        chatbot_router.handle_message(session, "quiero una cotización")  # arranca la FSM

        turnos = [
            "es una remodelación de mi apartamento",
            "quiero cambiar pisos y pintar toda la sala",
            "35 m2",
            "Popayán",
            "urbana",
            "10 millones",
            "1 mes",
            "sin observaciones",
        ]
        respuestas = []
        for mensaje in turnos:
            resultado = chatbot_router.handle_message(session, mensaje)
            assert resultado["mode"] == "intake", "no debe escalar a IA durante la entrevista"
            # Disciplina de "una pregunta por turno": a lo sumo un signo de
            # interrogación de cierre por mensaje del bot.
            assert resultado["reply"].count("?") <= 1, (
                f"el bot hizo más de una pregunta en un turno: {resultado['reply']!r}"
            )
            respuestas.append(resultado["reply"])

        # Ninguna pregunta de CAMPOS_ENTREVISTA debe aparecer dos veces en
        # las respuestas del bot durante la entrevista.
        for _, pregunta in CAMPOS_ENTREVISTA:
            apariciones = sum(1 for r in respuestas if pregunta in r)
            assert apariciones <= 1, f"la pregunta se repitió: {pregunta!r}"

    def test_flujo_completo_una_sola_ficha_sin_pasar_a_ia(self):
        session = FakeSession()
        pasos = [
            "hola",
            "quiero una cotización",
            "es una remodelación de mi apartamento",
            "quiero cambiar pisos y pintar toda la sala",
            "35 m2",
            "Popayán",
            "urbana",
            "10 millones",
            "1 mes",
            "sin observaciones",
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
        assert ficha["tipo_proyecto"] == "remodelacion"
        assert ficha["area_m2"] == 35.0
