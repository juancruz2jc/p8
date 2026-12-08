# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n43.py
# -----------------------------------------------------------------------------
# N43 (sin red, modelo simulado), batería 15:52 y conversación de las 16:00:
# - A: «no sé las medidas la verdad» con la medida ya anotada la retira (por
#   medir en la visita; la estimación ya no la usa). Caminos c104 y c108.
# - B: el texto libre no promete plazos, contacto, agenda ni retomar
#   (conductor_validador.promesa_de_proceso, motivo PROMESA_DE_PROCESO):
#   responden las reglas con el texto fijo y los datos validados se aplican.
#   Camino c107.
# - C: «dos pisos» no es la cantidad de un trabajo (PISOS_NO_ES_CANTIDAD) y
#   la pregunta del modelo que nombra dos trabajos («la pintura y el
#   enchape,») no asigna la medida a uno solo. Caminos c105 y c106.
# Probar: python manage.py test tests.guiones.test_n43 --parallel 1
# =============================================================================
import json

from django.test import SimpleTestCase

from apps.chatbot.engine import conductor
from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import conductor_estado as ce
from apps.chatbot.engine import conductor_validador as vd
from tests.guiones.caminos import escenarios as e
from tests.guiones.conductor_falso import act, salida
from tests.guiones.test_n30 import _Conversacion

CONTACTO = "Te contactaremos en breve para coordinar la visita; pronto recibirás un mensaje con la fecha y hora."
RETOMAR = "¡Hasta pronto! Aquí queda todo como lo dejaste; si vuelves a escribir, retomamos justo donde quedamos."


def _contexto() -> dict:
    return {"datos_empresa": [], "ultima_pregunta": "", "es_queja": False, "nombres": [],
            "pregunta_para": lambda accion, campo: ""}


def _validar(texto: str, mensaje: str, actualizaciones=None):
    return vd.validar(json.dumps(salida(texto, "responder", "", actualizaciones), ensure_ascii=False),
                      ce.nuevo(), mensaje, _contexto())


class PromesaDeProcesoTests(SimpleTestCase):
    def test_las_dos_frases_de_la_conversacion(self):
        self.assertTrue(vd.promesa_de_proceso(CONTACTO))
        self.assertTrue(vd.promesa_de_proceso(RETOMAR))
        for texto, mensaje in ((CONTACTO, "¿Cuándo se contactarían conmigo?"), (RETOMAR, "Ya es todo")):
            with self.subTest(texto=texto):
                r = _validar(texto, mensaje)
                self.assertFalse(r.ok)
                self.assertIn(vd.PROMESA_DE_PROCESO, r.motivos)

    def test_otras_promesas(self):
        for texto in ("El equipo te llamará mañana mismo.", "Tu visita queda agendada para el lunes.",
                      "Nos pondremos en contacto contigo.", "Te escribiremos en las próximas horas."):
            with self.subTest(texto=texto):
                self.assertTrue(vd.promesa_de_proceso(texto))

    def test_no_son_promesas(self):
        for texto in ("¿Qué tan pronto quieres empezar la obra?", "¿Quieres que una persona te contacte?",
                      "Como referencia, la pintura va entre $6.000 y $30.000 por m².",
                      "Listo: la pintura de la sala, unos 40 m².", "¿Seguimos con la cotización?"):
            with self.subTest(texto=texto):
                self.assertIsNone(vd.promesa_de_proceso(texto))


class PromesaEnConversacionTests(_Conversacion):
    def test_texto_fijo_y_datos_validados(self):
        modelo = {e.SALA: salida(CONTACTO, "responder", "", [act("servicio", "pintar la sala", "pintar la sala"),
                                                           act("medida", 40, "40 metros cuadrados", unidad="m2")]),
                  e.CONTACTO_N43: salida(CONTACTO), "Ya es todo": salida(RETOMAR)}
        conv = self.charla([e.SALA, e.CONTACTO_N43, "Ya es todo"], modelo)
        for turno in conv.turnos:
            self.assertNotIn("pronto", turno["reply"].lower())
            self.assertNotIn("retomamos", turno["reply"])
        self.assertIn(cfg.PROCESO_SIN_ENVIAR, conv.turnos[1]["reply"])
        # Los datos validados del primer turno se aplicaron aunque el texto se descartó.
        servicio = conv.estado()["servicios"][0]
        self.assertEqual(servicio["medida"]["valor"]["valor"], 40.0)


class PisosNoEsCantidadTests(SimpleTestCase):
    def test_dos_pisos_no_es_cantidad(self):
        self.assertEqual(vd.tipar(act("cantidad", 2, "dos pisos"), ce.nuevo()), (None, vd.PISOS_NO_ES_CANTIDAD))
        self.assertEqual(vd.tipar(act("cantidad", 3, "casa de 3 plantas"), ce.nuevo())[1], vd.PISOS_NO_ES_CANTIDAD)
        self.assertEqual(vd.tipar(act("cantidad", 2, "dos puertas"), ce.nuevo()), (2, None))


class NombradosEnTests(SimpleTestCase):
    SERVICIOS = [{"clave": "pintura", "tipo": ce.campo("Pintura", ce.DICHO, "pintar")},
                 {"clave": "ceramica enchape", "tipo": ce.campo("Enchape de cerámica", ce.DICHO, "enchapar")}]

    def _claves(self, texto):
        return [s["clave"] for s in conductor._nombrados_en(texto, self.SERVICIOS)]

    def test_con_coma_y_por_raiz(self):
        self.assertEqual(self._claves("Para ayudarte con la pintura y el enchape, ¿cuántos metros?"),
                         ["pintura", "ceramica enchape"])
        self.assertEqual(self._claves("¿Cuántos metros cuadrados quieres pintar y enchapar?"),
                         ["pintura", "ceramica enchape"])
        self.assertEqual(self._claves("¿Más o menos cuánto mide el enchape de cerámica?"), ["ceramica enchape"])


class MedidaRetiradaTests(_Conversacion):
    def _medidas(self, conv):
        return {s["clave"]: (s.get("medida") or {}).get("valor") for s in conv.estado()["servicios"]}

    def test_antes_de_los_datos_quedan_por_medir(self):
        conv = self.charla(e.N37_INICIO + ["de todo", "no sé las medidas la verdad", e.COSTO], e.MODELO_N39)
        for valor in self._medidas(conv).values():
            self.assertTrue(valor["pendiente_visita"], valor)
        self.assertNotIn("30 m²", conv.turnos[-1]["reply"])
        self.assertEqual(conv.turnos[-1]["conductor"], 0)

    def test_solo_el_trabajo_nombrado(self):
        conv = self.charla(e.N37_INICIO + ["de todo", "no sé la medida del enchape"], e.MODELO_N39)
        medidas = self._medidas(conv)
        self.assertEqual(medidas["pintura"]["valor"], 30.0)
        self.assertTrue(medidas["ceramica enchape"]["pendiente_visita"])

    def test_no_sabe_sin_medida_anotada_como_antes(self):
        self.assertEqual(conductor._retira_medidas(ce.nuevo(), "no sé las medidas la verdad"), [])
        self.assertEqual(conductor._retira_medidas(ce.nuevo(), "no sé"), [])
