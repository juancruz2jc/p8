# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n40.py
# -----------------------------------------------------------------------------
# N40 (sin red, modelo simulado), prueba en vivo del 7-dic-2026 14:03:
# - Punto 1: un servicio de la base se reconoce con cualquier introducción
#   («tengo en mente poner…») y se deduplica («Poner unas rejas» = «Rejas»).
# - Punto 2: «Por ahora tienes N servicios»: los de la solicitud y los de la
#   ficha del conductor, sin repetir y nombrados.
# - Punto 4: «De la casa en general» responde la medida ambigua; si el modelo
#   falla con trabajos en la ficha, responden las reglas del conductor (nunca
#   «¿Qué trabajo tienes en mente?» ni un trabajo especial duplicado).
# - Caminos c101–c103 (tests/guiones/caminos/escenarios.py).
# Probar: python manage.py test tests.guiones.test_n40 --parallel 1
# =============================================================================
from django.test import SimpleTestCase

from apps.chatbot.engine import conductor
from apps.chatbot.engine import conductor_estado as ce
from apps.chatbot.engine import servicios_reglas as sr
from apps.chatbot.engine.rules.conversation_manager import ConversationManager
from tests.guiones.caminos import escenarios as e
from tests.guiones.conductor_falso import salida
from tests.guiones.test_n30 import _Conversacion


class ClaveSueltaTests(SimpleTestCase):
    def test_introduccion_no_cambia_el_trabajo(self):
        self.assertEqual(ce.clave_suelta("poner unas rejas"), ce.clave_suelta("Rejas"))
        self.assertEqual(ce.clave_suelta("Tengo en mente poner unas rejas"), ce.clave_suelta("rejas"))
        self.assertNotEqual(ce.clave_suelta("rejas"), ce.clave_suelta("portón"))

    def test_pedido_con_cualquier_introduccion(self):
        for texto in ("Tengo en mente poner unas rejas", "estoy pensando en instalar un portón",
                      "me gustaría hacer unas rejas", "necesito colocar unas rejas"):
            with self.subTest(texto=texto):
                self.assertTrue(sr.pide_trabajo(texto))
        self.assertFalse(sr.pide_trabajo("es de ladrillo"))


class DeTodoTests(SimpleTestCase):
    def test_respuestas_de_todo(self):
        for texto in ("ambos", "ambas", "los dos", "las dos", "de todo", "en total", "todo", "en general",
                      "De la casa en general", "de toda la casa", "de la casa", "completa", "entera"):
            with self.subTest(texto=texto):
                self.assertTrue(conductor._de_todo_respuesta(texto))

    def test_no_son_de_todo(self):
        for texto in ("todo bien", "todo listo", "¿cuánto cuesta todo?", "del enchape"):
            with self.subTest(texto=texto):
                self.assertFalse(conductor._de_todo_respuesta(texto))


class ConteoServiciosTests(_Conversacion):
    def _texto(self, conv):
        return ConversationManager()._texto_pregunta_agregar_servicio(conv.sesion())

    def test_cuenta_la_ficha_del_conductor(self):
        conv = self.charla(e.N37_INICIO + ["de todo", e.REJAS_N40], e.MODELO_N40)
        texto = self._texto(conv)
        self.assertIn("Por ahora tienes 3 servicios en tu solicitud:", texto)
        self.assertIn("pintura", texto.lower())
        self.assertIn("enchape de cerámica", texto)
        self.assertIn("rejas", texto)

    def test_sin_duplicar_el_trabajo_especial(self):
        conv = self.charla(e.N37_INICIO + ["de todo", e.REJAS_N40], e.MODELO_N40)
        sesion = conv.sesion()
        sesion.servicios_acumulados.append({"servicio_id": "personalizado-9", "nombre": "Poner unas rejas",
                                            "personalizado": True})
        texto = ConversationManager()._texto_pregunta_agregar_servicio(sesion)
        self.assertIn("Por ahora tienes 3 servicios", texto)

    def test_un_servicio(self):
        conv = self.charla([e.SALA])
        self.assertIn("Por ahora tienes 1 servicio en tu solicitud:", self._texto(conv))


class RespaldoConFichaTests(_Conversacion):
    """El modelo falla (plazo) con trabajos en la ficha: responden las reglas
    del conductor, no el flujo antiguo."""

    def test_sin_que_trabajo_ni_trabajo_especial(self):
        modelo = {**e.MODELO_N39,
                  "¿y eso incluye el material?": [salida("¿Cuántos pisos tiene tu casa?", "preguntar_dato", "pisos"),
                                                   TimeoutError("plazo")]}
        conv = self.charla(e.N37_INICIO + ["¿y eso incluye el material?"], modelo)
        reply = conv.turnos[-1]["reply"]
        self.assertNotIn("Qué trabajo tienes en mente", reply)
        self.assertNotIn("trabajo especial", reply)
        self.assertIn("30 m²", reply)  # la medida ambigua sigue siendo la pregunta abierta
        self.assertFalse(conv.sesion().servicios_acumulados)
