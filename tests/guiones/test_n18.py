# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n18.py
# -----------------------------------------------------------------------------
# Guiones N18 (Parte 2), modo conductor con el modelo simulado:
# - conversación A (pintar la casa de dos pisos, «Toda la casa», «Ni idea» a
#   los m²): llega a «Seguir con la cotización» sin repetir pregunta alguna,
#   sin volver a pedir el trabajo ni la medida;
# - el trabajo que eligen las reglas o el árbol queda en la ficha (2.2);
# - el texto de «Toda la casa» no anuncia ni lista los servicios que siguen,
#   máximo dos oraciones y una pregunta (2.3);
# - variantes de «no sé» (con y sin tildes) con un trabajo ya anotado: la
#   medida queda «pendiente de visita» y se ofrece seguir (2.1).
# Correr: python manage.py test tests.guiones.test_n18 --parallel 1
# =============================================================================
import re

from django.test import TestCase

from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import llm_cliente
from apps.chatbot.engine import conductor_validador as vd
from tests.guiones import motor
from tests.guiones.conductor_falso import act, activo, salida
from tests.guiones.test_conductor_guiones import Afirmaciones, ClienteConductor, _estado, transcripcion

CASA = "quiero pintar mi casa de dos pisos"
A = {
    "Hola": salida("¡Hola! Cuéntame qué te gustaría arreglar, remodelar o construir."),
    # El turno del trabajo lo atienden las reglas (el modelo no respondió).
    CASA: llm_cliente.PlazoVencido("simulado"),
}


def _oraciones(texto: str) -> int:
    return len([o for o in re.split(r"(?<=[.!?])\s+", texto.strip()) if o])


class ConversacionATests(Afirmaciones, TestCase):
    def test_llega_a_la_oferta_sin_repetir_preguntas(self):
        with motor.entorno("ninguno") as modelo, activo(A):
            c = ClienteConductor(self, modelo)  # el arnés verifica I1–I4 en cada turno
            c.di("Hola")
            t = c.di(CASA)
            self.assertIn("Toda la casa", t["botones"])
            t = c.di("Toda la casa")
            # 2.3: corto, sin anunciar lo que sigue.
            self.assertNotIn("después seguimos", t["reply"].lower())
            self.assertNotIn("anoto todo", t["reply"].lower())
            self.assertNotIn("exterior", t["reply"].lower())
            self.assertLessEqual(_oraciones(t["reply"]), 2, t["reply"])
            self.assertEqual(t["reply"].count("?"), 1)
            # 2.2: el trabajo que eligió el flujo está en la ficha.
            self.assertTrue(_estado(c)["servicios"], transcripcion(c.turnos))
            t = c.di("Solo pintura, dos manos")
            self.assertIn("No sé las medidas", t["botones"])
            t = c.di("Ni idea")
            self.assertTrue(_estado(c)["servicios"][-1]["medida"]["valor"]["pendiente_visita"])
            pasos = [t]
            for _ in range(3):  # materiales y precio: hasta «Seguir con la cotización»
                if "Seguir con la cotización" in t["botones"] or cfg.PREGUNTA_SEGUIR in t["reply"]:
                    break
                t = c.di(t["botones"][0])
                pasos.append(t)
            self.assertTrue("Seguir con la cotización" in t["botones"] or cfg.PREGUNTA_SEGUIR in t["reply"],
                            transcripcion(c.turnos))
            for turno in c.turnos[2:]:
                final = vd.pregunta_final(turno["reply"])
                self.assertFalse(vd.PIDE_CAMPO["servicio"].search(final), transcripcion(c.turnos))
            self.no_vuelve_a_pedir_medida(c.turnos, 5)
            self.sin_pregunta_repetida(c.turnos)


TRABAJO = "quiero pintar la fachada de mi casa"
SERVICIO = salida("Listo, la pintura de la fachada. ¿Cuántos metros cuadrados son, más o menos?",
                  "preguntar_dato", "medida", [act("servicio", "pintar la fachada", "pintar la fachada")])
VARIANTES = ("no sé", "no se", "Ni idea", "ni idea", "no tengo las medidas", "no las sé", "no las se",
             "No sé las medidas exactas", "no se las medidas exactas")


class NoSeTests(TestCase):
    def test_variantes_dejan_la_medida_pendiente_de_visita(self):
        for texto in VARIANTES:
            with self.subTest(texto=texto):
                guion = {TRABAJO: SERVICIO}
                with motor.entorno("ninguno") as modelo, activo(guion) as falso:
                    c = ClienteConductor(self, modelo)
                    c.di(TRABAJO)
                    antes = falso.llamadas
                    t = c.di(texto)
                    self.assertEqual(falso.llamadas, antes, "la regla, sin el modelo")
                    medida = _estado(c)["servicios"][-1]["medida"]
                    self.assertTrue(medida["valor"]["pendiente_visita"])
                    self.assertIn(cfg.PREGUNTA_SEGUIR, t["reply"])
                    self.assertFalse(vd.PIDE_CAMPO["medida"].search(vd.pregunta_final(t["reply"])))

    def test_sin_trabajo_no_aplica(self):
        with motor.entorno("ninguno") as modelo, activo({"Hola": salida("¡Hola! ¿Qué quieres arreglar?")}) as falso:
            c = ClienteConductor(self, modelo)
            c.di("Hola")
            antes = falso.llamadas
            c.di("no sé")
            self.assertEqual(falso.llamadas, antes + 1, "sin trabajo, lo atiende el modelo")
            self.assertEqual(_estado(c)["servicios"], [])

    def test_queja_con_no_se_pide_perdon(self):
        with motor.entorno("ninguno") as modelo, activo({TRABAJO: SERVICIO}):
            c = ClienteConductor(self, modelo)
            c.di(TRABAJO)
            t = c.di("ya te dije que no se")
        self.assertIn("perdona", t["reply"].lower())
        self.assertIn(cfg.PREGUNTA_SEGUIR, t["reply"])
