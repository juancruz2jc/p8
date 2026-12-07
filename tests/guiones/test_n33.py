# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n33.py
# -----------------------------------------------------------------------------
# Pruebas N33 (sin red; modelo simulado). Origen: la corrida con el modelo
# real del 7-dic-2026 (c60, c25, c26).
# - Parte 1: en cada paso de la toma de datos, ninguna respuesta (precio,
#   fuera de tema, «no entiendo») trae dos veces la pregunta del paso; la
#   forma corta y la larga cuentan como la misma (conductor._tiene_pregunta_del_paso).
# - Parte 3: la línea Área del resumen sin «(por definir en la visita)» y con
#   «y» entre los trabajos por medir.
# Correr: python manage.py test tests.guiones.test_n33 --parallel 1
# =============================================================================
import re

from django.test import SimpleTestCase

from apps.chatbot.engine import conductor
from tests.guiones.caminos import escenarios as e
from tests.guiones.caminos import motor_caminos as mc
from tests.guiones.test_n30 import _Conversacion

INICIO = [e.SALA, "Sí, sigamos", "Acepto"]
# Lo que hay que decir para llegar a cada paso (después del consentimiento).
PASOS = {
    "nombre": [],
    "telefono": [mc.NOMBRE],
    "correo": [mc.NOMBRE, mc.CELULAR],
    "mapa": [mc.NOMBRE, mc.CELULAR, mc.CORREO],
    "municipio": [mc.NOMBRE, mc.CELULAR, mc.CORREO, mc.PIN],
    "zona": [mc.NOMBRE, mc.CELULAR, mc.CORREO, mc.PIN, "Sí, es correcto"],
    "referencia": [mc.NOMBRE, mc.CELULAR, mc.CORREO, mc.PIN, "Sí, es correcto", "Urbana"],
}
DESVIOS = ("cuanto me va a costar?", "Cuanto cuesta un computador?", "no entiendo")


def _preguntas(texto: str) -> list:
    return [m.group(0) for m in re.finditer(r"¿[^¿?]*\?", texto or "")]


class SinPreguntaDuplicadaTests(_Conversacion):
    """Parte 1."""

    def test_cada_paso(self):
        for paso, antes in PASOS.items():
            for desvio in DESVIOS:
                with self.subTest(paso=paso, desvio=desvio):
                    conv = self.charla(INICIO + antes + [desvio])
                    reply = conv.turnos[-1]["reply"]
                    preguntas = _preguntas(reply)
                    ideas = [conductor._ideas(q) for q in preguntas]
                    for idea in conductor.IDEAS_DEL_PASO:
                        self.assertLessEqual(sum(1 for i in ideas if idea in i), 1, reply)
                    normales = [q.lower() for q in preguntas]
                    self.assertEqual(len(normales), len(set(normales)), reply)

    def test_c60_una_sola_vez(self):
        conv = self.charla(INICIO + ["cuanto me va a costar?"])
        reply = conv.turnos[-1]["reply"]
        self.assertEqual(reply.lower().count("nombre completo"), 1, reply)
        self.assertIn("$", reply)


class IdeaDelPasoTests(SimpleTestCase):
    LARGA = "Para que nuestro equipo te contacte, ¿cuál es tu nombre completo?"

    def test_corta_y_larga(self):
        self.assertTrue(conductor._tiene_pregunta_del_paso("Con 40 m², $1. ¿Cuál es tu nombre completo?", self.LARGA))
        self.assertTrue(conductor._tiene_pregunta_del_paso(self.LARGA, "¿Cuál es tu nombre completo?"))
        self.assertTrue(conductor._tiene_pregunta_del_paso("¿Me das tu celular?",
                                                           "¿Cuál es tu número de celular de contacto?"))
        self.assertFalse(conductor._tiene_pregunta_del_paso("¿Cuál es tu correo electrónico?", self.LARGA))
        self.assertFalse(conductor._tiene_pregunta_del_paso("Lo siento, no entiendo.", self.LARGA))

    def test_otras_ideas(self):
        self.assertTrue(conductor._tiene_pregunta_del_paso("Ok. ¿Es zona urbana o rural?",
                                                           "¿Esa zona es urbana o rural?"))
        self.assertTrue(conductor._tiene_pregunta_del_paso(
            "¿Tienes alguna referencia para llegar?", "¿Alguna referencia para llegar? Si no hace falta, escribe 'no'."))


class AreaDelResumenTests(_Conversacion):
    """Parte 3."""

    def test_c25_un_servicio_por_definir(self):
        c = next(x for x in e.CAMINOS if x["id"] == "c25")
        conv = self.charla(c["mensajes"], c["modelo"])
        resumen = mc._turno_de(conv.turnos, "no")["reply"]
        self.assertIn("• Área: 40 m²; por medir en la visita para Instalar una piscina\n", resumen + "\n")
        self.assertIn("Instalar una piscina (por definir en la visita)", resumen)  # la línea Servicios

    def test_c26_dos_con_y(self):
        c = next(x for x in e.CAMINOS if x["id"] == "c26")
        conv = self.charla(c["mensajes"], c["modelo"])
        resumen = mc._turno_de(conv.turnos, "no#3")["reply"]
        linea = next(ln for ln in resumen.splitlines() if ln.startswith("• Área:"))
        self.assertNotIn("(por definir en la visita)", linea)
        self.assertRegex(linea, r"^• Área: 40 m²; por medir en la visita para \S.* y \S")
