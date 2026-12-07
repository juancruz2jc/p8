# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_probar_caminos.py
# -----------------------------------------------------------------------------
# N23 (5.3): el comando probar_caminos.
# - Se niega a usar la nube sin LLM_PROVEEDOR=nube configurado o sin clave, y
#   no escribe nada.
# - Con el modelo SIMULADO (conductor_falso; sin red) corre los caminos por la
#   API real, escribe el CSV y el .md por turno (respuesta, proveedor,
#   latencia, afirmaciones, «juicio» vacío), nunca muestra la clave y no deja
#   solicitudes ni conversaciones en la base (transacción deshecha).
# Probar: python manage.py test apps.chatbot.test_probar_caminos --parallel 1
# =============================================================================
import csv
import io
import tempfile
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from apps.chatbot.engine import conductor_datos as cd
from apps.chatbot.models import ChatSession
from apps.portal.models import ProjectInquiry
from tests.guiones import motor
from tests.guiones.caminos import escenarios
from tests.guiones.conductor_falso import activo


def _leer(ruta: Path) -> list:
    with ruta.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


class ProbarCaminosTests(TestCase):
    def setUp(self):
        cd.reiniciar()
        self.addCleanup(cd.reiniciar)

    def test_se_niega_a_la_nube_sin_clave(self):
        ajustes = {**motor.NUBE, "LLM_NUBE_CLAVE": ""}
        with tempfile.TemporaryDirectory() as carpeta, override_settings(**ajustes):
            salida_csv = Path(carpeta) / "caminos.csv"
            with self.assertRaisesMessage(CommandError, "clave"):
                call_command("probar_caminos", solo="c29", salida=str(salida_csv), stdout=io.StringIO())
            self.assertFalse(salida_csv.exists())

    def test_se_niega_a_la_nube_sin_configuracion(self):
        ajustes = {**motor.NUBE, "LLM_NUBE_URL_BASE": ""}
        with tempfile.TemporaryDirectory() as carpeta, override_settings(**ajustes):
            with self.assertRaises(CommandError):
                call_command("probar_caminos", solo="c29", salida=str(Path(carpeta) / "c.csv"),
                             stdout=io.StringIO())

    def test_camino_desconocido(self):
        with self.assertRaises(CommandError):
            call_command("probar_caminos", desde="c999", stdout=io.StringIO())

    def test_con_modelo_simulado_csv_md_y_sin_rastro(self):
        clave = "clave-que-no-debe-salir-456"
        caminos = {c["id"]: c for c in escenarios.CAMINOS}
        guion = {**caminos["c03"]["modelo"], **caminos["c29"]["modelo"]}
        with tempfile.TemporaryDirectory() as carpeta, motor.entorno("nube_falsa"), \
                override_settings(LLM_NUBE_CLAVE=clave, **motor.COMUNES), activo(guion) as falso:
            salida_csv = Path(carpeta) / "caminos.csv"
            consola = io.StringIO()
            call_command("probar_caminos", solo="c29,c03", salida=str(salida_csv), stdout=consola)
            filas = _leer(salida_csv)
            md = salida_csv.with_suffix(".md").read_text(encoding="utf-8")
        self.assertEqual({f["camino"] for f in filas}, {"c03", "c29"})
        finales = [f for f in filas if f["turno"] == "final"]
        self.assertEqual(len(finales), 2)
        self.assertEqual([f["fallas"] for f in filas if f["fallas"]], [], "los caminos cumplen sus afirmaciones")
        turnos = [f for f in filas if f["turno"] != "final"]
        self.assertTrue(all(f["respuesta"] and f["proveedor"] == "simulado" for f in turnos))
        self.assertTrue(all(f["latencia_ms"].isdigit() for f in turnos))
        self.assertTrue(all(f["juicio"] == "" for f in filas))
        self.assertGreaterEqual(falso.llamadas, 2)
        self.assertIn("| camino | turno |", md)
        self.assertNotIn(clave, consola.getvalue() + md + salida_csv.name)
        # Nada quedó en la base.
        self.assertEqual(ProjectInquiry.objects.count(), 0)
        self.assertEqual(ChatSession.objects.count(), 0)

    def test_una_falla_queda_anotada(self):
        camino = {"id": "x1", "titulo": "falla a propósito", "mensajes": ["hola"],
                  "espera": {"contiene": {"hola": "texto que nunca sale"}}, "modelo": {}}
        from apps.chatbot.management.commands.probar_caminos import Command
        with motor.entorno("ninguno"), activo({}):
            filas = Command().correr_camino(camino, "simulado", 0)
        self.assertIn("texto que nunca sale", filas[-1]["fallas"])


class OpcionesYTokensN24Tests(TestCase):
    """N24 (Parte 5): --max, --desde, --pausa y la estimación de tokens."""

    def setUp(self):
        cd.reiniciar()
        self.addCleanup(cd.reiniciar)

    def _correr(self, **opciones):
        caminos = {c["id"]: c for c in escenarios.CAMINOS}
        guion = {**caminos["c03"]["modelo"], **caminos["c29"]["modelo"], **caminos["c30"]["modelo"]}
        with tempfile.TemporaryDirectory() as carpeta, motor.entorno("ninguno"), activo(guion):
            salida_csv = Path(carpeta) / "caminos.csv"
            call_command("probar_caminos", salida=str(salida_csv), stdout=io.StringIO(), **opciones)
            return _leer(salida_csv), salida_csv.with_suffix(".md").read_text(encoding="utf-8")

    def test_max_y_desde(self):
        filas, _ = self._correr(desde="c29", max=2)
        ids = [c["id"] for c in escenarios.CAMINOS]
        esperados = ids[ids.index("c29"):ids.index("c29") + 2]
        self.assertEqual([f["camino"] for f in filas if f["turno"] == "final"], esperados)

    def test_tokens_por_turno_y_por_camino(self):
        filas, md = self._correr(solo="c03")
        final = next(f for f in filas if f["turno"] == "final")
        turnos = [f for f in filas if f["turno"] != "final"]
        self.assertGreater(int(final["tokens_estimados"]), 0)
        self.assertEqual(int(final["tokens_estimados"]) >= max(int(t["tokens_estimados"]) for t in turnos), True)
        for t in turnos:
            if t["llamadas_modelo"] == "0":
                self.assertEqual(t["tokens_estimados"], "0")
        self.assertIn("## Tokens estimados por camino", md)
        self.assertIn("| c03 |", md)

    def test_estimar_tokens(self):
        from apps.chatbot.management.commands.probar_caminos import estimar_tokens
        self.assertEqual(estimar_tokens(0), 0)
        self.assertEqual(estimar_tokens(1), 1)
        self.assertEqual(estimar_tokens(8), 2)
        self.assertEqual(estimar_tokens(9), 3)

    def test_pausa_entre_turnos_con_llamada(self):
        from apps.chatbot.management.commands.probar_caminos import Command
        camino = {"id": "x2", "titulo": "dos turnos con el modelo",
                  "mensajes": ["quiero pintar la sala", "y cuánto se demora?"], "espera": {}, "modelo": {}}
        esperas = []
        with motor.entorno("ninguno"), activo({}) as falso:
            Command().correr_camino(camino, "simulado", 30.0, dormir=esperas.append)
        if falso.llamadas >= 2:
            self.assertTrue(esperas and all(0 < e <= 30.0 for e in esperas))

    def test_pausa_explicita_vale_sin_nube(self):
        from apps.chatbot.management.commands import probar_caminos as pcm
        with tempfile.TemporaryDirectory() as carpeta, motor.entorno("ninguno"), activo({}):
            consola = io.StringIO()
            call_command("probar_caminos", solo="c58", pausa=0.5, salida=str(Path(carpeta) / "c.csv"),
                         stdout=consola)
        self.assertIn("pausa mínima 0.5 s", consola.getvalue())
        self.assertTrue(hasattr(pcm, "CARACTERES_TOKEN"))
