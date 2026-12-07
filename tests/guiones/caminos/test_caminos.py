# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/caminos/test_caminos.py
# -----------------------------------------------------------------------------
# N23 (5.2): corre cada camino de escenarios.py con el modelo del conductor
# SIMULADO (conductor_falso, sin red) por la API real del widget, y comprueba
# las afirmaciones comunes y la «espera» de cada camino. Un subTest por camino.
# Probar: python manage.py test tests.guiones.caminos --parallel 1
# =============================================================================
from django.test import TestCase

from apps.chatbot.engine import conductor_datos as cd
from apps.requests_mgmt.eventos import registrar_evento
from apps.requests_mgmt.models import EventoSolicitud
from tests.guiones import motor
from tests.guiones.caminos import escenarios, motor_caminos
from tests.guiones.conductor_falso import activo


def _transcripcion(turnos) -> str:
    return "\n" + "\n".join(f"  C: {t['cliente']}\n  A: {t['reply'][:220]} [{t['conductor']} llamada(s)]"
                            for t in turnos)


def _gancho(mensaje: str, conv) -> None:
    if mensaje == escenarios.REVISADA:
        solicitud = conv.solicitud()
        registrar_evento(solicitud, EventoSolicitud.Tipo.REVISADA, detalle="Prueba")


class CaminosTests(TestCase):
    def setUp(self):
        cd.reiniciar()
        self.addCleanup(cd.reiniciar)

    def test_hay_al_menos_40_caminos(self):
        self.assertGreaterEqual(len(escenarios.CAMINOS), 40)
        self.assertEqual(len({c["id"] for c in escenarios.CAMINOS}), len(escenarios.CAMINOS))

    def test_caminos(self):
        for camino in escenarios.CAMINOS:
            with self.subTest(camino=camino["id"]):
                cd.reiniciar()
                with motor.entorno("ninguno"), activo(camino["modelo"]) as falso:
                    conv = motor_caminos.Conversador(self.client, contador=lambda: falso.llamadas)
                    fallas = motor_caminos.correr(camino, conv, antes_de=_gancho)
                self.assertEqual(fallas, [], f"{camino['id']} {camino['titulo']}" + _transcripcion(conv.turnos))
