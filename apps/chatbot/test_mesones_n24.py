# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_mesones_n24.py
# -----------------------------------------------------------------------------
# Mesones 24a–24c. Historia: la sexta ronda (6-dic-2026) los puso por m², solo
# mano de obra (N24, N26). N46: el dueño decidió el 8-dic que el 04 es la
# fuente de precios TAL CUAL; el 04 dice «Por mesón (mesón completo, como
# paquete)», con precio con materiales por tipo. Desde N46:
# - Catálogo (árbol regenerado): unidad «mesón», con y sin materiales del 04.
# - Rango: «por mesón con materiales» (por tipo si no se dice cuál), la mano
#   de obra «por mesón», sin ejemplo por m².
# - Conductor: «¿Cuántos mesones … son?»; con la cantidad, el total por mesón.
# Los valores se leen del 04 (tests/guiones/precios_04.py), nunca a mano.
# Sin red y sin modelo real.
# Correr: python manage.py test apps.chatbot.test_mesones_n24 --parallel 1
# =============================================================================
from django.test import SimpleTestCase

from apps.chatbot.engine import conductor
from apps.chatbot.engine import conductor_estado as ce
from apps.chatbot.engine import estimado_referencial as er
from apps.chatbot.engine.rules import servicios_catalogo as sc
from tests.guiones import precios_04 as p04
from tests.guiones.test_n30 import _Conversacion

MESONES = ("24a", "24b", "24c")


def _ficha(texto: str, cantidad=None) -> dict:
    servicio = {"clave": texto, "tipo": ce.campo(texto, ce.DICHO, "prueba")}
    if cantidad is not None:
        servicio["cantidad"] = ce.campo(cantidad, ce.DICHO, "prueba")
    return servicio


class CatalogoTests(SimpleTestCase):
    def test_por_meson_como_el_04(self):
        filas = {f["id"]: f for f in p04.filas_04()}
        for sid in MESONES:
            with self.subTest(sid=sid):
                servicio = sc.obtener_servicio("bano_cocina_integral", sid)
                self.assertEqual(servicio["unidad_cobro"], "mesón")
                cifras = p04._cifras(filas[f"R{sid}"]["cm"])
                self.assertEqual((servicio["precio_con_materiales"]["min"],
                                  servicio["precio_con_materiales"]["max"]), (min(cifras), max(cifras)))

    def test_precio_visible(self):
        for sid in MESONES:
            with self.subTest(sid=sid):
                self.assertFalse(er.precio_oculto(f"bano_cocina_integral:{sid}"))


class RangoTests(SimpleTestCase):
    def test_un_tipo(self):
        cm = p04.servicio("bano_cocina_integral:24a")["precio_con_materiales"]
        mo = p04.mano_de_obra("bano_cocina_integral:24a")
        texto = er.calcular(_ficha("mesón en granito"))["texto"]
        self.assertIn(f"{p04.valor(cm['min'], cm['max'])} por mesón con materiales "
                      f"(solo mano de obra: {p04.valor(*mo)} por mesón)", texto)
        self.assertNotIn("Por ejemplo", texto)

    def test_sin_tipo_por_variante(self):
        texto = er.calcular(_ficha("mesón"))["texto"]
        self.assertIn("va por mesón con materiales: en granito: " + p04.guion("bano_cocina_integral:24a"), texto)
        self.assertIn(f"por mesón).", texto)

    def test_total_con_cantidad(self):
        cm = p04.servicio("bano_cocina_integral:24a")["precio_con_materiales"]
        total = er.total_para_ficha([_ficha("mesón en granito", 2)])
        self.assertIn(f"Con 2 mesones, serían aproximadamente entre {p04.pesos(cm['min'] * 2)} y "
                      f"{p04.pesos(cm['max'] * 2)} con materiales", total["texto"])


class ConductorTests(_Conversacion):
    TRABAJO = "quiero cambiar el mesón de la cocina"

    def test_pregunta_cuantos(self):
        self.assertEqual(self.charla([self.TRABAJO]).turnos[-1]["reply"], "¿Cuántos mesones de la cocina son?")

    def test_no_se_referencia_por_meson(self):
        reply = self.charla([self.TRABAJO, "No sé"]).turnos[-1]["reply"]
        self.assertTrue(er.es_texto_estimado(reply), reply)
        self.assertIn("va por mesón con materiales", reply)
        self.assertNotIn("serían aproximadamente", reply)

    def test_con_cantidad_el_total(self):
        turnos = self.charla([self.TRABAJO, "son 2", "¿cuánto me saldría?"]).turnos
        # N47 (1c): el total por variante sale con la cantidad; al pedir el precio, su resumen.
        self.assertIn("con 2 mesones, serían aproximadamente", turnos[-1]["reply"])
        reply = turnos[-2]["reply"]
        self.assertIn("Con 2 mesones, serían aproximadamente", reply)
        self.assertIn(f"en granito: {p04.pesos(p04.servicio('bano_cocina_integral:24a')['precio_con_materiales']['min'] * 2)}",
                      reply)

    def test_es_meson(self):
        self.assertTrue(conductor.es_meson(_ficha("mesón en granito")))
        self.assertFalse(conductor.es_meson(_ficha("pintar la sala")))
        self.assertFalse(conductor.es_meson({**_ficha("mesón"), "libre": True}))
