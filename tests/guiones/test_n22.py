# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n22.py
# -----------------------------------------------------------------------------
# Guion N22, modo conductor con el modelo simulado. Conversación A: casa de
# dos pisos, «toda la casa», el cliente acepta reparar y pintar (empaste y
# pintura, servicio 37, que solo tiene precio de mano de obra), «ni idea»,
# «no sé»: la referencia de solo mano de obra sale UNA vez, con la oferta de
# seguir, sin repetir preguntas. También cuando el modelo entiende «reparar y
# pintar» escrito (referencia de pintura, según el número de manos).
# Correr: python manage.py test tests.guiones.test_n22 --parallel 1
# =============================================================================
import json

from django.test import TestCase

from apps.chatbot.engine import conductor_validador as vd
from apps.chatbot.engine import estimado_referencial as er
from apps.chatbot.models import ChatMessage
from tests.guiones import motor
from tests.guiones.conductor_falso import act, activo, salida
from tests.guiones.test_conductor_guiones import Afirmaciones, ClienteConductor, _estado, transcripcion
from tests.guiones.test_n19 import A, CASA, CIFRA

REPARAR = "Sí, reparar y pintar"


def _con_rango(turnos: list) -> list:
    return [t for t in turnos if er.es_texto_estimado(t["reply"])]


class ConversacionAN22Tests(Afirmaciones, TestCase):
    def _comprobar(self, c, desde_no_se: int, falso):
        self.assertEqual(len(_con_rango(c.turnos)), 1, "la referencia sale una sola vez")
        for turno in c.turnos[2:]:
            self.assertFalse(vd.PIDE_CAMPO["servicio"].search(vd.pregunta_final(turno["reply"])),
                             transcripcion(c.turnos))
        self.no_vuelve_a_pedir_medida(c.turnos, desde_no_se)
        self.sin_pregunta_repetida(c.turnos)
        for entrada in falso.entradas:  # el modelo nunca recibió cifras
            self.assertNotRegex(json.dumps(entrada, ensure_ascii=False), CIFRA)

    def test_empaste_y_pintura_solo_mano_de_obra(self):
        with motor.entorno("ninguno") as modelo, activo(A) as falso:
            c = ClienteConductor(self, modelo)
            for texto in ("Hola", CASA, "Toda la casa"):
                t = c.di(texto)
            self.assertIn("Empaste y pintura", t["botones"])
            t = c.di("Empaste y pintura")  # acepta reparar y pintar
            self.assertIn("No sé las medidas", t["botones"])
            t = c.di("Ni idea")
            desde_no_se = len(c.turnos) - 1
            self.assertEqual(t["reply"], "Como referencia, el empaste y pintura de muros en p8 cuesta $14.000 por "
                             "m² solo en mano de obra; si también ponemos los materiales, se define en la visita "
                             "técnica, que es gratuita. ¿Seguimos con la cotización?", transcripcion(c.turnos))
            self.assertEqual(t["botones"], ["Sí, sigamos", "Todavía no"])
            self.assertTrue(_estado(c)["servicios"][-1]["medida"]["valor"]["pendiente_visita"])
            m = ChatMessage.objects.filter(session__session_id=c.session_id, role="assistant").last()
            c.di("no sé")
            self._comprobar(c, desde_no_se, falso)
        evento = m.eventos[0]
        self.assertEqual((evento["tipo"], evento["tipo_rango"]), ("estimado_referencial", er.SOLO_MANO_OBRA))
        self.assertEqual(evento["claves"], ["pisos_paredes_pintura:37"])
        self.assertEqual((evento["min"], evento["mo_min"]), (None, 14000))

    def test_el_modelo_entiende_reparar_y_pintar(self):
        guion = {**A, REPARAR: salida("Perfecto, reparamos y pintamos. ¿Cuántos metros son, más o menos?",
                                      "preguntar_dato", "medida",
                                      [act("servicio", "reparar y pintar las paredes", "reparar y pintar")])}
        with motor.entorno("ninguno") as modelo, activo(guion) as falso:
            c = ClienteConductor(self, modelo)
            for texto in ("Hola", CASA, "Toda la casa", REPARAR):
                c.di(texto)
            t = c.di("Ni idea")
            desde_no_se = len(c.turnos) - 1
            self.assertTrue(er.es_texto_estimado(t["reply"]), transcripcion(c.turnos))
            self.assertIn("a dos manos: $15.000–$25.000", t["reply"])  # N23 (4.1): por variante
            self.assertEqual(t["botones"], ["Sí, sigamos", "Todavía no"])
            c.di("no sé")
            self._comprobar(c, desde_no_se, falso)
