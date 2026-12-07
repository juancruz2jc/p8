# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_mesones_n24.py
# -----------------------------------------------------------------------------
# Mesones 24a–24c por m², solo mano de obra (sexta ronda del dueño, 6-dic-2026:
# «se cobra por m², solo mano de obra, $37.000 por m² en los tres tipos»).
# N24 lo activó, N25 lo deshizo por error y N26 lo restableció.
# - Catálogo (árbol regenerado): unidad m², sin precio con materiales.
# - Rango: plantilla de solo mano de obra, «el material va aparte», sin ejemplo.
# - Árbol: «¿cuántos m² tiene el mesón, aproximadamente?» con 1,2 / 1,8 / 3 m²
#   y «No sé las medidas»; con m², total solo de mano de obra.
# - Conductor: la pregunta del mesón con el botón «No sé»; con «No sé», la
#   referencia por m² una sola vez y sin total; con m², el total de mano de
#   obra con el aviso del material (redondeo al millar, mitad hacia arriba).
# Sin red y sin modelo real (modelo simulado).
# Correr: python manage.py test apps.chatbot.test_mesones_n24 --parallel 1
# =============================================================================
from django.test import SimpleTestCase, TestCase, override_settings

from apps.chatbot.engine import conductor
from apps.chatbot.engine import conductor_estado as ce
from apps.chatbot.engine import estimado_referencial as er
from apps.chatbot.engine.rules import servicios_catalogo as sc
from apps.chatbot.engine.rules.conversation_manager import (ConversationManager, ETIQUETA_AREA_NO_SE,
                                                            SENTINEL_AREA_NO_SE, SesionChat)
from tests.guiones import motor
from tests.guiones.conductor_falso import act, activo, salida
from tests.guiones.test_conductor_guiones import ClienteConductor

MESONES = ("24a", "24b", "24c")
REFERENCIA = "$37.000 por m² solo en mano de obra; el material va aparte."


def _ficha(texto: str, m2=None) -> dict:
    servicio = {"clave": texto, "tipo": ce.campo(texto, ce.DICHO, "prueba")}
    if m2 is not None:
        servicio["medida"] = ce.campo({"valor": float(m2), "unidad": "m2"}, ce.DICHO, "prueba")
    return servicio


class CatalogoTests(SimpleTestCase):
    def test_unidad_m2_sin_precio_con_materiales(self):
        for sid in MESONES:
            with self.subTest(sid=sid):
                servicio = sc.obtener_servicio("bano_cocina_integral", sid)
                self.assertEqual(servicio["unidad_cobro"], "m²")
                self.assertIsNone(servicio["precio_con_materiales"])
                self.assertEqual(servicio["precio_solo_mano_obra"], {"min": 37000, "max": 37000})

    def test_precio_visible(self):
        for sid in MESONES:
            with self.subTest(sid=sid):
                self.assertFalse(er.precio_oculto(f"bano_cocina_integral:{sid}"))


class RangoTests(SimpleTestCase):
    def test_referencia_solo_mano_de_obra(self):
        for texto in ("mesón", "mesón en granito", "mesón de cocina en cuarzo"):
            with self.subTest(texto=texto):
                r = er.calcular(_ficha(texto))
                self.assertEqual(r["tipo"], er.SOLO_MANO_OBRA)
                self.assertIn(REFERENCIA, r["texto"])
                self.assertNotIn("según", r["texto"])  # los tres cuestan lo mismo
                self.assertNotIn("Por ejemplo", r["texto"])

    def test_total_con_m2(self):
        total = er.total_para_ficha([_ficha("mesón en granito", 2)])
        self.assertIn("Con 2 m², serían aproximadamente $74.000 solo en mano de obra; el material va aparte.",
                      total["texto"])

    def test_total_redondea_la_mitad_hacia_arriba(self):
        # N26: 2,5 × $37.000 = $92.500 -> $93.000 (round() de Python daría $92.000).
        total = er.total_para_ficha([_ficha("mesón en granito", 2.5)])
        self.assertIn("Con 2,5 m², serían aproximadamente $93.000 solo en mano de obra", total["texto"])


class ArbolTests(SimpleTestCase):
    def _hasta_area(self, sid: str):
        cm, sesion = ConversationManager(), SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "bano_cocina_integral")
        r = cm.procesar_mensaje(sesion, sid)
        self.assertEqual(sesion.arbol_paso, "area")
        return cm, sesion, r

    def test_pregunta_los_m2_con_botones(self):
        for sid in MESONES:
            with self.subTest(sid=sid):
                _, _, r = self._hasta_area(sid)
                self.assertIn("¿cuántos m² tiene el mesón, aproximadamente?", r["respuesta"])
                etiquetas = [o["label"] for o in r["options"]]
                self.assertIn(ETIQUETA_AREA_NO_SE, etiquetas)
                for ejemplo in ("≈ 1,2 m² · un mesón de baño (2 m × 0,6 m)",
                                "≈ 1,8 m² · el mesón de una cocina pequeña (3 m × 0,6 m)",
                                "≈ 3 m² · un mesón de cocina en L (5 m × 0,6 m)"):
                    self.assertIn(ejemplo, etiquetas)

    def test_con_m2_total_solo_mano_de_obra(self):
        cm, sesion, _ = self._hasta_area("24c")
        r = cm.procesar_mensaje(sesion, "3 por 0,6")
        self.assertEqual(sesion.arbol_resultado["area_o_longitud"], 1.8)
        self.assertIn("Solo mano de obra: $66.600", r["respuesta"])
        self.assertIn("el material va aparte", r["respuesta"])
        self.assertNotIn("Con materiales", r["respuesta"])

    def test_no_se_tarifa_sin_total(self):
        cm, sesion, _ = self._hasta_area("24b")
        r = cm.procesar_mensaje(sesion, SENTINEL_AREA_NO_SE)
        self.assertIn("Solo mano de obra: $37.000 por m²", r["respuesta"])
        self.assertIn("no puedo calcular un total", r["respuesta"])


def _guion(trabajo: str, respuesta: str = "Listo, cambiar el mesón de la cocina.") -> dict:
    return {trabajo: salida(respuesta, "preguntar_dato", "medida",
                            [act("servicio", "cambiar el mesón de la cocina", trabajo)])}


@override_settings(CONDUCTOR_ESTIMADO_ACTIVO=True, CONDUCTOR_ESTIMADO_TOTAL_ACTIVO=True)
class ConductorTests(TestCase):
    TRABAJO = "quiero cambiar el mesón de la cocina"

    def test_pregunta_del_meson_con_boton_no_se(self):
        with motor.entorno("ninguno") as modelo, activo(_guion(self.TRABAJO)):
            c = ClienteConductor(self, modelo)
            t = c.di(self.TRABAJO)
        self.assertIn(conductor.PREGUNTA_MEDIDA_MESON, t["reply"])
        self.assertIn("No sé", t["botones"])

    def test_no_se_referencia_una_vez_sin_total(self):
        with motor.entorno("ninguno") as modelo, activo(_guion(self.TRABAJO)):
            c = ClienteConductor(self, modelo)
            c.di(self.TRABAJO)
            t = c.di("No sé")
        self.assertTrue(er.es_texto_estimado(t["reply"]), t["reply"])
        self.assertEqual(t["reply"].count("$37.000 por m²"), 1, t["reply"])
        self.assertIn("el material va aparte", t["reply"])
        self.assertNotIn("serían aproximadamente", t["reply"])

    def test_con_m2_total_con_aviso_del_material(self):
        guion = {**_guion(self.TRABAJO),
                 "son 2 metros cuadrados": salida("Listo, 2 m².", "responder", "",
                                                  [act("medida", {"valor": 2, "unidad": "m2"}, "2 metros")])}
        with motor.entorno("ninguno") as modelo, activo(guion):
            c = ClienteConductor(self, modelo)
            c.di(self.TRABAJO)
            c.di("son 2 metros cuadrados")
            t = c.di("¿cuánto me saldría?")
        self.assertIn("serían aproximadamente $74.000 solo en mano de obra; el material va aparte", t["reply"])

    def test_es_meson(self):
        self.assertTrue(conductor.es_meson(_ficha("mesón en granito")))
        self.assertFalse(conductor.es_meson(_ficha("pintar la sala")))
        self.assertFalse(conductor.es_meson({**_ficha("mesón"), "libre": True}))
