# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_ayuda_turno.py
# -----------------------------------------------------------------------------
# Pruebas de engine/ayuda_turno.py y de lo que toca en la capa de intención:
#   - Persona como último recurso (P1-P6): petición explícita vs. queja,
#     ofertas tras 3 turnos sin avance, tope de ofertas, nunca tras pedirla,
#     textos constructivos.
#   - Sí / no contra la ÚLTIMA pregunta del asistente (A5), incluido el caso
#     real: "no" a "¿Prefieres que una persona te contacte?" en el paso de
#     autorización de datos no es "No acepto".
#   - Meta-preguntas (A1), "¿qué?" (A2), "no me respondiste" (A3), despedida
#     (A4), botones de menús anteriores y confusión (A6).
#   - Trabajo contado en el paso de dirección (W1) y direcciones reales.
#   - Las 9 conversaciones de evidencia, solo reglas y asesor simulado.
# Las frases de las pruebas son variantes propias (mínimo 5 por intención),
# no las de las conversaciones de evidencia.
# Correr: python manage.py test apps.chatbot.test_ayuda_turno
# =============================================================================
"""Pruebas de ayuda, recuperación, despedida, persona y dirección."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from apps.chatbot.engine import ayuda_turno, capa_intencion, idea_primero
from apps.chatbot.engine import router as chatbot_router
from apps.chatbot.engine.rules import intencion_turno as it
from apps.chatbot.engine.rules.conversation_manager import SENTINEL_ACEPTO_DATOS
from apps.chatbot.test_mejoras_conversacion import DIRECCION, SIN_MAPA, Chat
from scripts import matriz_desvios as md

PERSONA = capa_intencion.SENTINEL_CAPA_PERSONA
SEGUIR = capa_intencion.SENTINEL_CAPA_SEGUIR
HASTA_AUTORIZACION = ["quiero cotizar", "pisos_paredes_pintura", "1", "2", "20", "solo la mano de obra",
                      "__seguimos__", "__ir_cotizacion__"]
# Pedir un asesor ya no abre la cotización (contacto con una persona): se
# entra por una cotización real.
HASTA_DIRECCION = md.RUTAS["zona"] + ["urbana"]
DERROTISTAS = ("no logro ayudarte", "no puedo ayudarte", "no te estoy sirviendo", "perder tiempo")


def _oferta_proactiva(reply: str) -> bool:
    return "prefieres que una persona" in reply.lower()


class _ConChat(unittest.TestCase):
    """Conversación por el router con el asesor simulado y sin modelo."""

    def setUp(self):
        self.chat = Chat()
        self.sin_modelo = patch.object(capa_intencion, "_usar_modelo", return_value=False)
        self.sin_modelo.start()

    def tearDown(self):
        self.sin_modelo.stop()
        self.chat.cerrar()

    def valores(self, r=None):
        return [o["value"] for o in ((r or self.chat.ultimo).get("options") or [])]

    def ofrece_persona(self, r=None) -> bool:
        return PERSONA in self.valores(r)

    def oferta_proactiva(self, r=None) -> bool:
        """La oferta de persona con texto (P1 b, P2). Desde diciembre de 2026
        una queja trae además el botón «Prefiero hablar con una persona»
        (docs/orden_decision_turno.md, nivel 1): eso no es esta oferta."""
        return _oferta_proactiva((r or self.chat.ultimo).get("reply") or "")


# ---------------------------------------------------------------------------
# P1 a) y P4: petición explícita vs. queja que menciona a una persona
# ---------------------------------------------------------------------------
class PedirPersonaTests(unittest.TestCase):

    def test_peticiones_explicitas(self):
        for texto in ("quiero hablar con un asesor", "me pueden llamar por favor", "necesito una persona real",
                      "pásame con alguien del equipo", "prefiero que me atienda un humano", "un asesor",
                      "quisiera que me contacte una persona", "comuníqueme con el ingeniero"):
            with self.subTest(texto=texto):
                self.assertTrue(it.pide_humano(texto))

    def test_quejas_que_mencionan_una_persona_son_molestia(self):
        for texto in ("de qué sirves si igual me vas a pasar con un asesor",
                      "para qué te escribo si al final me toca hablar con alguien",
                      "entonces para qué estás si me mandas con una persona",
                      "siempre me mandas con un asesor y no me respondes",
                      "para qué chateo contigo si me vas a mandar donde un humano"):
            with self.subTest(texto=texto):
                self.assertFalse(it.pide_humano(texto))
                self.assertEqual(it.frustracion_por_reglas(texto)[0], 2)

    def test_una_persona_que_haga_el_trabajo_no_es_pedir_persona(self):
        for texto in ("necesito una persona que me pinte la sala", "quiero alguien que me arregle el techo",
                      "busco un humano que me instale la puerta", "necesito un maestro para enchapar",
                      "no quiero un asesor, quiero pintar"):
            with self.subTest(texto=texto):
                self.assertFalse(it.pide_humano(texto))


# ---------------------------------------------------------------------------
# P1 b), P2, P3: cuándo se ofrece una persona
# ---------------------------------------------------------------------------
class PoliticaPersonaTests(unittest.TestCase):

    def _sesion(self, turno=20, finalizada=False):
        return SimpleNamespace(contador_turnos=turno, finalizada=finalizada)

    def test_tope_por_sesion_y_por_turnos(self):
        self.assertTrue(ayuda_turno.puede_ofrecer_persona(self._sesion(), {}))
        self.assertFalse(ayuda_turno.puede_ofrecer_persona(self._sesion(20), {"persona_ofertas": [15]}))
        self.assertTrue(ayuda_turno.puede_ofrecer_persona(self._sesion(23), {"persona_ofertas": [15]}))
        self.assertFalse(ayuda_turno.puede_ofrecer_persona(self._sesion(90), {"persona_ofertas": [5, 15]}))

    def test_nunca_si_ya_la_pidio_o_termino(self):
        self.assertFalse(ayuda_turno.puede_ofrecer_persona(self._sesion(), {"pidio_persona": True}))
        self.assertFalse(ayuda_turno.puede_ofrecer_persona(self._sesion(finalizada=True), {}))


class OfertaPersonaEnConversacionTests(_ConChat):

    def test_una_molestia_sola_no_ofrece_persona_y_ayuda(self):
        for molestia in ("no me entiendes nada", "esto no sirve para nada", "qué fastidio con estas opciones",
                         "me estás haciendo perder el tiempo", "no me estás respondiendo"):
            with self.subTest(molestia=molestia):
                self.chat.cerrar()
                self.chat = Chat()
                r = self.chat.di("quiero cotizar", "__ip_lista__", molestia)
                # Nivel 1: la queja trae el botón de persona, pero no la oferta.
                self.assertFalse(self.oferta_proactiva(r), r["reply"])
                self.assertTrue(self.ofrece_persona(r), r["reply"])
                self.assertRegex(r["reply"], r"(?i)por ejemplo|en una frase|con tus palabras")
                self.assertTrue(self.chat.st["capa"]["frustracion"]["nivel"] >= 1, "P5: queda registrada")

    def test_tres_turnos_sin_avance_ofrecen_persona_una_vez(self):
        self.chat.di("quiero cotizar", "__ip_lista__")
        r1 = self.chat.di("mmm no sé")
        r2 = self.chat.di("pues eso mismo")
        self.assertFalse(self.ofrece_persona(r1) or self.ofrece_persona(r2))
        r3 = self.chat.di("como le explico")
        self.assertTrue(self.ofrece_persona(r3))
        self.assertIn("¿O prefieres que una persona del equipo te contacte?", r3["reply"])
        r4 = self.chat.di("ajá")
        self.assertFalse(self.ofrece_persona(r4), "P2: no otra oferta antes de 8 turnos")

    def test_un_avance_reinicia_la_cuenta(self):
        self.chat.di("quiero cotizar", "__ip_lista__", "mmm no sé", "pues eso mismo")
        self.chat.di("quiero pintar la sala")  # avance real: una idea
        r = self.chat.di("mmm")
        self.assertFalse(self.ofrece_persona(r))

    def test_tras_pedir_persona_no_se_vuelve_a_ofrecer(self):
        self.chat.di("hola", "quiero que me llame un asesor")
        self.assertTrue(self.chat.st["capa"]["pidio_persona"])
        for texto in ("no entiendo", "mmm", "qué fastidio", "no me respondes", "esto no sirve", "eh?"):
            r = self.chat.di(texto)
            self.assertFalse(self.ofrece_persona(r), texto)

    def test_textos_constructivos_y_sin_repetir(self):
        textos = ayuda_turno.OFERTA_PERSONA + ayuda_turno.OFERTA_PERSONA_DATO + capa_intencion.ACLARACIONES
        for texto in textos:
            for frase in DERROTISTAS:
                self.assertNotIn(frase, texto.lower())
        self.chat.di("quiero cotizar", "__ip_lista__")
        anterior = None
        for texto in ("mmm", "eh", "pues", "ajá", "este", "bueno pues", "ujum", "a ver"):
            r = self.chat.di(texto)
            self.assertNotEqual(r["reply"], anterior)
            for frase in DERROTISTAS:
                self.assertNotIn(frase, r["reply"].lower())
            anterior = r["reply"]


# ---------------------------------------------------------------------------
# A5: sí / no contra la última pregunta del asistente
# ---------------------------------------------------------------------------
class SiNoUltimaPreguntaTests(_ConChat):

    def _oferta_en_autorizacion(self):
        self.chat.di(*HASTA_AUTORIZACION)
        r = self.chat.di("mmm", "ajá pues", "pues como le digo")
        self.assertEqual(self.chat.st["arbol_paso"], "autorizacion_datos")
        self.assertTrue(self.ofrece_persona(r))

    def test_no_a_la_persona_no_es_no_acepto(self):
        for no in ("no", "no gracias", "nop", "no señor"):
            with self.subTest(no=no):
                self.chat.cerrar()
                self.chat = Chat()
                self._oferta_en_autorizacion()
                r = self.chat.di(no)
                self.assertEqual(self.chat.st["arbol_paso"], "autorizacion_datos")
                self.assertIn("Listo, sigamos", r["reply"])
                self.assertNotIn("respetamos tu decisión", r["reply"])
                self.assertIn(SENTINEL_ACEPTO_DATOS, self.valores(r))

    def test_si_a_la_persona(self):
        for si in ("sí", "si claro", "dale", "de una", "sí por favor"):
            with self.subTest(si=si):
                self.chat.cerrar()
                self.chat = Chat()
                self._oferta_en_autorizacion()
                r = self.chat.di(si)
                self.assertTrue(self.chat.st["capa"].get("pidio_persona"))
                # Pedir una persona: contacto sin cotización. Ya leyó el texto
                # legal de la cotización: la autorización en su versión corta.
                self.assertIn("¿Autorizas el tratamiento de tus datos?", r["reply"])
                self.assertEqual(self.chat.st["capa"]["contacto_persona"]["paso"], "autorizacion")

    def test_registro_de_la_pregunta(self):
        capa = {}
        opciones = [{"label": "Agregarlo a mi solicitud", "value": "__si__"}, {"label": "← Volver", "value": "__volver__"}]
        ayuda_turno.registrar_si_no(capa, "¿Lo agrego a tu solicitud?", opciones, 7)
        self.assertEqual(capa["pregunta_si_no"], {"si": "__si__", "no": "__volver__", "turno": 7})
        ayuda_turno.registrar_si_no(capa, "Listo.", opciones, 8)
        self.assertNotIn("pregunta_si_no", capa, "sin pregunta no hay sí/no")
        dos_si = [{"label": "Sí, es eso", "value": "a"}, {"label": "Sí, otra", "value": "b"}]
        ayuda_turno.registrar_si_no(capa, "¿Cuál?", dos_si, 9)
        self.assertNotIn("pregunta_si_no", capa, "ambiguo: lo resuelve el flujo")


# ---------------------------------------------------------------------------
# A1, A2, A3, A4, A6
# ---------------------------------------------------------------------------
class AyudaTests(_ConChat):

    def test_meta_preguntas_se_explican_sin_persona(self):
        for texto in ("para qué son estas opciones", "no entiendo esos botones", "cuál opción toco",
                      "qué tengo que hacer aquí", "cómo funciona esto", "que es esa visita"):
            with self.subTest(texto=texto):
                self.chat.cerrar()
                self.chat = Chat()
                self.chat.di("quiero cotizar", "__ip_lista__")
                antes = self.valores()
                r = self.chat.di(texto)
                self.assertFalse(self.ofrece_persona(r))
                self.assertRegex(r["reply"], r"Por ejemplo|visita técnica es")
                self.assertEqual([v for v in self.valores(r) if v in antes], antes, "el paso sigue a la vista")

    def test_que_reformula_y_luego_da_un_ejemplo(self):
        self.chat.di("quiero cotizar", "__ip_lista__")
        r1 = self.chat.di("¿qué?")
        self.assertRegex(r1["reply"], r"^(Te lo digo más sencillo|En pocas palabras)")
        r2 = self.chat.di("no entendí")
        self.assertRegex(r2["reply"], r"^(Mira este ejemplo|Te pongo un ejemplo)")
        self.assertNotEqual(r1["reply"], r2["reply"])

    def test_no_me_respondiste_retoma_la_idea(self):
        for queja in ("no me respondiste", "sigues sin contestarme", "no me has respondido nada",
                      "eso no es lo que te pregunté", "no me estás contestando"):
            with self.subTest(queja=queja):
                self.chat.cerrar()
                self.chat = Chat()
                self.chat.di("hola", "quiero cambiar la cerámica del baño")
                antes = self.valores()
                r = self.chat.di(queja)
                # Parte 4: sin eco de la ficha («Lo que me pediste es...»); se
                # reconoce y el paso sigue a la vista con sus botones.
                self.assertRegex(r["reply"], r"^(Perdona|Tienes razón)")
                self.assertNotIn("Lo que me pediste", r["reply"])
                self.assertLessEqual(len(r["reply"].split()), 45)
                self.assertTrue([v for v in self.valores(r) if v in antes], "el paso sigue a la vista")

    def test_no_me_respondiste_sin_idea_pide_una_frase(self):
        r = self.chat.di("hola", "no me respondiste")
        self.assertRegex(r["reply"], r"^Perdona")
        self.assertIn("qué trabajo", r["reply"].lower())
        self.assertLessEqual(len(r["reply"].split()), 45)

    def test_queja_con_un_trabajo_nuevo_atiende_el_trabajo(self):
        r = self.chat.di("hola", "ya te dije que quiero pintar la fachada")
        self.assertIn("Tienes razón", r["reply"])
        self.assertRegex(r["reply"].lower(), r"fachada")

    def test_despedida_sin_menu_ni_persona(self):
        for adios in ("adiós", "chao, gracias", "gracias, ya no", "quiero terminar la conversación",
                      "eso es todo, gracias", "bueno, hasta luego"):
            with self.subTest(adios=adios):
                self.chat.cerrar()
                self.chat = Chat()
                self.chat.di("quiero cotizar", "__ip_lista__", "pisos_paredes_pintura")
                r = self.chat.di(adios)
                self.assertFalse(r.get("options"), "sin menú")
                self.assertRegex(r["reply"], r"cuando quieras|si vuelves a escribir")

    def test_gracias_solo_no_es_despedida(self):
        for texto in ("gracias", "listo", "ok", "no gracias"):
            self.assertFalse(ayuda_turno.es_despedida(texto), texto)

    def test_confusion_explica_el_paso(self):
        for texto in ("estoy algo confundida", "ando medio perdido", "me enredé con esto", "no entiendo nada",
                      "me siento un poco confuso"):
            with self.subTest(texto=texto):
                self.chat.cerrar()
                self.chat = Chat()
                self.chat.di("quiero cotizar", "__ip_lista__")
                r = self.chat.di(texto)
                # «No entiendo nada» (nivel 1): la primera vez, más sencillo.
                self.assertRegex(r["reply"], r"Por ejemplo|^(Te lo digo más sencillo|En pocas palabras)")
                self.assertFalse(self.ofrece_persona(r))

    def test_boton_de_un_menu_anterior(self):
        # "Agregar otro servicio" ya no está a la vista pero sigue siendo posible: se hace.
        self.chat.di(*HASTA_AUTORIZACION[:7])
        self.assertIn("__agregar_servicio__", self.valores())
        self.chat.di("__agregar_servicio__", "__volver__", "__ir_cotizacion__")
        self.assertEqual(self.chat.st["arbol_paso"], "autorizacion_datos")
        r = self.chat.di("Agregar otro servicio")
        self.assertEqual(self.chat.st["arbol_paso"], "categoria")
        self.assertNotIn("No reconocí", r["reply"])

    def test_boton_anterior_que_ya_no_aplica(self):
        self.chat.di(*HASTA_AUTORIZACION[:6])
        self.assertIn("Más información del servicio", [o["label"] for o in self.chat.ultimo["options"]])
        self.chat.di("__seguimos__")
        r = self.chat.di("Más información del servicio")
        self.assertRegex(r["reply"], r"^(Esa opción era de un paso anterior|Ese botón era de antes)")
        self.assertIn("__ir_cotizacion__", self.valores(r))


# ---------------------------------------------------------------------------
# W1: un trabajo contado en el paso de la dirección no es la dirección
# ---------------------------------------------------------------------------
class DireccionTests(_ConChat):

    def _en_direccion(self):
        self.chat.di(*HASTA_DIRECCION)
        self.assertIn("dirección", self.chat.ultimo["reply"])

    def test_trabajo_no_se_guarda_como_direccion(self):
        for trabajo in ("quiero cambiar el piso de la cocina", "necesito pintar dos habitaciones",
                        "es para arreglar una gotera del techo", "quiero enchapar el baño de 2 por 3",
                        "me gustaría hacer un muro en drywall"):
            with self.subTest(trabajo=trabajo):
                self.chat.cerrar()
                self.chat = Chat()
                self._en_direccion()
                r = self.chat.di(trabajo)
                self.assertNotEqual((self.chat.st.get("datos") or {}).get("direccion"), trabajo)
                self.assertIn("Ahora sí, escríbeme la dirección de la obra", r["reply"])
                idea = " ".join(self.chat.st.get("idea_texto") or [])
                self.assertIn(trabajo.split()[-1], idea + str(self.chat.st.get("servicios_acumulados")))

    def test_direcciones_reales_se_aceptan(self):
        for direccion in (DIRECCION, "Calle 5 # 10-20 barrio Centro", "Cra 6 No 3-15",
                          "frente al parque de Caldas, casa azul", "vereda La Laguna, finca El Recreo",
                          "Mz 4 casa 12 urbanización Los Andes"):
            with self.subTest(direccion=direccion):
                self.chat.cerrar()
                self.chat = Chat()
                self._en_direccion()
                r = self.chat.di(direccion)
                self.assertNotIn("Ahora sí, escríbeme la dirección", r["reply"])
                self.assertTrue((self.chat.st.get("datos") or {}).get("direccion"))

    def test_preguntas_en_el_paso_de_direccion_no_son_un_trabajo(self):
        for pregunta in ("¿qué materiales necesito comprar?", "¿cuánto se demoran en hacer el trabajo?",
                         "¿necesito estar en la casa para la visita?", "¿quiero saber si cobran la visita?",
                         "¿hay que pintar antes de que lleguen?"):
            with self.subTest(pregunta=pregunta):
                self.assertFalse(idea_primero.trabajo_en_dato(pregunta, "direccion"))

    def test_referencia_que_describe_el_lugar_no_es_un_trabajo(self):
        for referencia in ("casa de rejas verdes", "al pie de la tienda grande", "portón negro de dos pisos",
                           "la casa con techo de teja", "edificio amarillo"):
            self.assertFalse(idea_primero.trabajo_en_dato(referencia, "referencia"), referencia)
        for trabajo in ("quiero cambiar el techo", "es para arreglar la fachada", "necesito pintar la reja",
                        "me gustaría ampliar la cocina", "tengo pensado enchapar el baño"):
            self.assertTrue(idea_primero.trabajo_en_dato(trabajo, "referencia"), trabajo)

    def test_senales_de_direccion(self):
        for texto in ("calle 8 con carrera 5", "Av. Panamericana km 3", "diagonal 12 # 4-50",
                      "cerca del colegio, casa esquinera", "transversal 9 #22-10"):
            self.assertTrue(idea_primero.parece_direccion(texto), texto)
        for texto in ("quiero cambiar el piso", "pintar la sala", "una gotera en el techo"):
            self.assertFalse(idea_primero.parece_direccion(texto), texto)


# ---------------------------------------------------------------------------
# Las 9 conversaciones de evidencia (solo reglas, asesor simulado)
# ---------------------------------------------------------------------------
class ConversacionesEvidencia6BTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from scripts import reproducir_conversaciones as repro
        cls.repro = repro
        cls.conversaciones = repro.leer_conversaciones()

    def _reproducir(self, mensajes):
        with patch.object(chatbot_router.adapter, "get_response", return_value="Respuesta simulada."), \
                patch.object(capa_intencion, "_usar_modelo", return_value=False):
            return self.repro.reproducir(mensajes)

    def test_persona_despedida_y_repeticiones(self):
        # Ajuste N3: 14 conversaciones (4 + 10). Antes eran 9 y luego 12: el
        # lector no abría «Cotización 8» ni «Cotización 9» como conversaciones.
        self.assertEqual(len(self.conversaciones), 14)
        for archivo, numero, mensajes in self.conversaciones:
            turnos = self._reproducir(mensajes)
            nombre = f"{archivo}#{numero}"
            ofertas, pidio, anterior = [], False, None
            for i, t in enumerate(turnos, 1):
                with self.subTest(conversacion=nombre, turno=i, cliente=t["cliente"][:60]):
                    valores = [o.get("value") for o in t["opciones"] or []]
                    self.assertNotEqual(t["reply"], anterior, "respuesta repetida")
                    for frase in DERROTISTAS:
                        self.assertNotIn(frase, t["reply"].lower())
                    if not t["clic"] and it.pide_humano(t["cliente"]):
                        pidio = True
                    if _oferta_proactiva(t["reply"]):
                        self.assertFalse(pidio, "P3: ya la había pedido")
                        ofertas.append(i)
                    if not t["clic"] and ayuda_turno.es_despedida(t["cliente"]):
                        self.assertFalse(t["opciones"], "despedida sin menú")
                        self.assertNotIn(PERSONA, valores)
                anterior = t["reply"]
            with self.subTest(conversacion=nombre, ofertas=ofertas):
                self.assertLessEqual(len(ofertas), 2, "P2: máximo 2 por sesión")
                for a, b in zip(ofertas, ofertas[1:]):
                    self.assertGreaterEqual(b - a, 8, "P2: 1 cada 8 turnos")
