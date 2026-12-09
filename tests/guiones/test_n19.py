# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n19.py
# -----------------------------------------------------------------------------
# Guiones N19, modo conductor con el modelo simulado: rango referencial por
# m² cuando el cliente no sabe las medidas o pide precio sin medidas.
# - Conversación A (casa de dos pisos, pintura, «ni idea», «no sé»): el rango
#   sale UNA vez, con «Sí, sigamos» / «Todavía no», sin repetir preguntas.
# - Variantes de «no sé»; precio sin medidas; servicio cobrado por unidad
#   (sanitario) e incoherente (cielo raso en drywall, 10b): sin cifras;
#   interruptor apagado: sin cifras; el cliente da los m²: no sale; no se
#   repite en la conversación; evento estimado_referencial en la auditoría;
#   el modelo no recibe cifras en el historial.
# Correr: python manage.py test tests.guiones.test_n19 --parallel 1
# =============================================================================
import json
import re

from django.test import TestCase, override_settings

from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import conductor_validador as vd
from apps.chatbot.engine import estimado_referencial as er
from apps.chatbot.engine import llm_cliente
from apps.chatbot.models import ChatMessage
from tests.guiones import motor
from tests.guiones.conductor_falso import act, activo, salida
from tests.guiones.test_conductor_guiones import Afirmaciones, ClienteConductor, _estado, transcripcion

CASA = "quiero pintar mi casa de dos pisos"
A = {
    "Hola": salida("¡Hola! Cuéntame qué te gustaría arreglar, remodelar o construir."),
    CASA: llm_cliente.PlazoVencido("simulado"),
    "no sé": salida("Tranquilo, no hay afán. Cuando quieras seguimos."),
}
CIFRA = re.compile(r"\$\s?\d")


def _con_rango(turnos: list) -> list:
    return [t for t in turnos if er.es_texto_estimado(t["reply"])]


def _guion(trabajo: str, servicio: str) -> dict:
    return {trabajo: salida(f"Listo, {servicio}. ¿Cuántos metros son, más o menos?", "preguntar_dato", "medida",
                            [act("servicio", servicio, servicio)])}


class ConversacionATests(Afirmaciones, TestCase):
    def test_rango_una_vez_y_la_oferta(self):
        with motor.entorno("ninguno") as modelo, activo(A) as falso:
            c = ClienteConductor(self, modelo)
            c.di("Hola")
            c.di(CASA)
            c.di("Toda la casa")
            t = c.di("Solo pintura, dos manos")
            self.assertIn("No sé las medidas", t["botones"])
            t = c.di("Ni idea")
            desde_no_se = len(c.turnos) - 1
            self.assertTrue(er.es_texto_estimado(t["reply"]), transcripcion(c.turnos))
            self.assertIn("la pintura a dos manos", t["reply"])  # N21 (3.4)
            self.assertIn("entre $15.000 y $25.000 por m²", t["reply"])
            self.assertIn("entre $750.000 y $1.250.000", t["reply"])
            self.assertEqual(t["botones"], ["Sí, sigamos", "Todavía no"])
            self.assertLessEqual(len(t["reply"].split()), er.MAX_PALABRAS)
            self.assertTrue(_estado(c)["servicios"][-1]["medida"]["valor"]["pendiente_visita"])
            t = c.di("no sé")
            self.assertEqual(len(_con_rango(c.turnos)), 1, "el rango sale una sola vez")
            for turno in c.turnos[2:]:
                final = vd.pregunta_final(turno["reply"])
                self.assertFalse(vd.PIDE_CAMPO["servicio"].search(final), transcripcion(c.turnos))
            self.no_vuelve_a_pedir_medida(c.turnos, desde_no_se)
            self.sin_pregunta_repetida(c.turnos)
            # El modelo nunca recibió cifras (ni en el historial).
            for entrada in falso.entradas:
                self.assertNotRegex(json.dumps(entrada, ensure_ascii=False), CIFRA)

    def test_evento_en_la_auditoria(self):
        with motor.entorno("ninguno") as modelo, activo(A):
            c = ClienteConductor(self, modelo)
            for texto in ("Hola", CASA, "Toda la casa", "Solo pintura, dos manos", "No sé las medidas"):
                t = c.di(texto)
            self.assertTrue(er.es_texto_estimado(t["reply"]))  # también con el botón
            m = ChatMessage.objects.filter(session__session_id=c.session_id, role="assistant").last()
            t = c.di("Sí, sigamos")
            self.assertEqual(_estado(c)["oferta"]["estado"], "aceptada")
            self.assertIn("Acepto", t["botones"])  # la toma de datos, con el consentimiento
        evento = m.eventos[0]
        self.assertEqual(evento["tipo"], "estimado_referencial")
        self.assertEqual(evento["claves"], ["pisos_paredes_pintura:8b"])
        self.assertEqual((evento["min"], evento["max"], evento["mo_min"]), (15000, 25000, 12000))
        self.assertEqual((evento["ejemplo_min"], evento["ejemplo_max"]), (750000, 1250000))


FACHADA = "quiero pintar la fachada de mi casa"


class NoSeYPrecioTests(TestCase):
    def test_variantes_de_no_se(self):
        for texto in ("no sé", "no se", "ni idea", "No tengo las medidas", "no las sé", "no sé las medidas exactas"):
            with self.subTest(texto=texto):
                with motor.entorno("ninguno") as modelo, activo(_guion(FACHADA, "pintar la fachada")):
                    c = ClienteConductor(self, modelo)
                    c.di(FACHADA)
                    t = c.di(texto)
                self.assertTrue(er.es_texto_estimado(t["reply"]), t["reply"])
                self.assertIn("la pintura exterior", t["reply"])
                self.assertEqual(t["botones"], ["Sí, sigamos", "Todavía no"])

    def test_precio_sin_medidas(self):
        for pregunta in ("cuánto vale", "cuánto me sale", "quisiera un precio", "me das un estimado"):
            with self.subTest(pregunta=pregunta):
                with motor.entorno("ninguno") as modelo, activo(_guion(FACHADA, "pintar la fachada")) as falso:
                    c = ClienteConductor(self, modelo)
                    c.di(FACHADA)
                    antes = falso.llamadas
                    t = c.di(pregunta)
                    self.assertEqual(falso.llamadas, antes, "el rango lo calcula el código")
                self.assertTrue(er.es_texto_estimado(t["reply"]), t["reply"])
                self.assertEqual(t["botones"], ["Sí, sigamos", "Todavía no"])

    def test_no_se_repite_en_la_conversacion(self):
        with motor.entorno("ninguno") as modelo, activo(_guion(FACHADA, "pintar la fachada")):
            c = ClienteConductor(self, modelo)
            c.di(FACHADA)
            c.di("no sé")
            t = c.di("cuánto me sale")
        # La referencia completa sale una vez; N23 (4.4): al volver a pedir el
        # precio, su resumen en una frase.
        completas = [x for x in c.turnos if x["reply"].startswith("Como referencia")]
        self.assertEqual(len(completas), 1)
        self.assertTrue(t["reply"].startswith("Como te conté, "), t["reply"])

    def _con_los_m2(self, total: bool) -> list:
        guion = {**_guion(FACHADA, "pintar la fachada"),
                 "son 40 m2": salida("Perfecto, unos 40 m².", "responder", "",
                                     [act("medida", 40, "40 m2", unidad="m2")])}
        with motor.entorno("ninguno") as modelo, activo(guion),                 override_settings(CONDUCTOR_ESTIMADO_TOTAL_ACTIVO=total):
            c = ClienteConductor(self, modelo)
            c.di(FACHADA)
            c.di("son 40 m2")
            c.di("cuánto me sale")
        return c.turnos

    def test_con_los_m2_no_sale(self):
        # Sin el total (N23 apagado): no sale el total. N47 (3): la pregunta de
        # precio da la referencia por m² (nunca el texto genérico).
        turnos = self._con_los_m2(False)
        self.assertFalse(any("serían aproximadamente" in t["reply"] for t in turnos))
        self.assertIn("$", turnos[-1]["reply"])

    def test_con_los_m2_sale_el_total(self):
        # N23 (4.3): con el interruptor, el total aproximado con los 40 m².
        # N47 (1c): el total sale al dar la medida; al pedir el precio, su resumen.
        turnos = self._con_los_m2(True)
        self.assertIn("Con 40 m², serían aproximadamente", turnos[-2]["reply"])
        self.assertIn("con 40 m², serían aproximadamente", turnos[-1]["reply"])


class SinCifrasTests(TestCase):
    def _sin_rango(self, trabajo: str, servicio: str, texto: str = "no sé") -> dict:
        with motor.entorno("ninguno") as modelo, activo(_guion(trabajo, servicio)):
            c = ClienteConductor(self, modelo)
            c.di(trabajo)
            t = c.di(texto)
        self.assertFalse(er.es_texto_estimado(t["reply"]), t["reply"])
        self.assertNotRegex(t["reply"], CIFRA)
        return t

    # N46 (2a): el sanitario (por unidad) y el cielo raso en drywall (fila
    # corregida del 04) ya tienen rango; sin rango quedan 7c, 7d, C9 y C20.
    def test_unidad_con_rango_n46(self):
        with motor.entorno("ninguno") as modelo, activo(_guion("quiero cambiar el inodoro", "cambiar el inodoro")):
            c = ClienteConductor(self, modelo)
            c.di("quiero cambiar el inodoro")
            t = c.di("no sé")
        self.assertIn("es el precio de instalación", t["reply"])

    @override_settings(CONDUCTOR_ESTIMADO_ACTIVO=False)
    def test_interruptor_apagado(self):
        self._sin_rango(FACHADA, "pintar la fachada")
        self._sin_rango(FACHADA, "pintar la fachada", "cuánto me sale")
