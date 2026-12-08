# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_rango_n22.py
# -----------------------------------------------------------------------------
# Pruebas N22 (sin red, sin modelo real) del rango referencial:
# - Mesones: N22 los dejó sin rango; N24 (N26) los puso por m², solo mano de
#   obra; N46 (8-dic): el 04 es la fuente tal cual: «por mesón», con materiales.
# - Solo mano de obra (31–39, demoliciones 1 y 5): texto propio, sin ejemplo,
#   máximo 55 palabras; N46: 40 (por baño) y 10e (material del cliente) con rango.
# - Pintura de techos (38) y rampas (30) con rango; N46: construcción 4–6 y
#   10–12 con rango por etapa, la advertencia del 04 y sin ejemplo; ya no hay
#   incoherentes (el dueño corrigió el 04). Precios: tests/guiones/precios_04.
# La conversación A está en tests/guiones/test_n22.py.
# Correr: python manage.py test apps.chatbot.test_rango_n22 --parallel 1
# =============================================================================
import re

from django.test import SimpleTestCase

from apps.chatbot.engine import estimado_referencial as er
from apps.chatbot.engine.rules.conversation_manager import (ConversationManager, SENTINEL_AREA_NO_SE,
                                                            SesionChat)
from tests.guiones import precios_04 as p04

CIFRA = re.compile(r"\$\s?\d")
FINAL_MO = ("por m² solo en mano de obra; si también ponemos los materiales, se define en la visita técnica, "
            "que es gratuita. ¿Seguimos con la cotización?")


def _ficha(clave: str) -> dict:
    categoria, _, ident = clave.partition(":")
    return {"flujo_id": ident, "flujo_categoria": categoria, "tipo": {"valor": clave}}


class MesonesTests(SimpleTestCase):
    """N22 los sacó; N24 (N26) por m², solo mano de obra; N46: como dice el 04,
    por mesón y con materiales (decisión del dueño del 8-dic: el 04 tal cual)."""

    def test_rango_por_meson(self):
        for sid in ("24a", "24b", "24c"):
            with self.subTest(sid=sid):
                clave = f"bano_cocina_integral:{sid}"
                r = er.calcular(_ficha(clave))
                self.assertEqual(r["tipo"], er.CON_MATERIALES)
                self.assertFalse(er.precio_oculto(clave))
                cm = p04.servicio(clave)["precio_con_materiales"]
                self.assertIn(f"{p04.valor(cm['min'], cm['max'])} por mesón con materiales", r["texto"])
                self.assertNotIn("Por ejemplo", r["texto"])

    def test_el_arbol_dice_lo_del_04(self):
        from django.conf import settings
        from apps.chatbot.engine.rules import servicios_catalogo as sc
        ruta = settings.BASE_DIR / "chatbot_p8" / "data" / "documentos" / "04_Precios_Remodelacion_y_Construccion_P8.txt"
        self.assertIn("Por mesón (mesón completo, como paquete)", ruta.read_text(encoding="utf-8"))
        servicio = sc.obtener_servicio("bano_cocina_integral", "24a")
        self.assertEqual(servicio["unidad_cobro"], "mesón")
        self.assertIsNotNone(servicio["precio_con_materiales"])


class SoloManoDeObraTests(SimpleTestCase):
    CASOS = {
        "pisos_paredes_pintura:1": ("el levantamiento de cerámica", "$20.000"),
        "pisos_paredes_pintura:5": ("la demolición de paredes", "$12.000"),
        "pisos_paredes_pintura:31": ("el enchape faltante", "$39.000"),
        "pisos_paredes_pintura:32": ("el enchape de lineales y guardaescoba", "$20.000"),
        "pisos_paredes_pintura:33": ("el cambio de carteras de enchape", "$22.000"),
        "pisos_paredes_pintura:34": ("el estuco de lineales", "$6.000"),
        "pisos_paredes_pintura:35": ("el relleno de lineales", "$6.000"),
        "pisos_paredes_pintura:36": ("la pintura de lineales", "$4.000"),
        "pisos_paredes_pintura:37": ("el empaste y pintura de muros", "$14.000"),
        "pisos_paredes_pintura:38": ("la pintura y masilla de cielos", "$22.000"),
        "pisos_paredes_pintura:39": ("el panel de cielos faltantes", "$42.000"),
    }

    def test_texto_de_solo_mano_de_obra(self):
        for clave, (nombre, valor) in self.CASOS.items():
            with self.subTest(clave=clave):
                r = er.calcular(_ficha(clave))
                self.assertEqual(r["tipo"], er.SOLO_MANO_OBRA)
                self.assertEqual(r["texto"], f"Como referencia, {nombre} en p8 cuesta {valor} {FINAL_MO}")
                self.assertTrue(er.es_texto_estimado(r["texto"]))
                self.assertNotIn("Por ejemplo", r["texto"])
                self.assertIsNone(r["min"])
                self.assertLessEqual(len(r["texto"].split()), er.MAX_PALABRAS)

    def test_por_bano_con_rango(self):  # N46 (2a): «aparato aparte»
        texto = er.calcular(_ficha("plomeria_electricidad:40"))["texto"]
        self.assertIn(f"{p04.valor(*p04.mano_de_obra('plomeria_electricidad:40'))} por baño", texto)
        self.assertIn("los aparatos van aparte", texto)

    def test_material_del_cliente_con_rango(self):  # N46 (2a)
        texto = er.calcular(_ficha("pisos_paredes_pintura:10e"))["texto"]
        self.assertIn(f"{p04.valor(*p04.mano_de_obra('pisos_paredes_pintura:10e'))} por m² solo en mano de obra",
                      texto)

    def test_variantes_no_mezclan_los_dos_tipos(self):
        r = er.calcular({"tipo": {"valor": "reparar y pintar las paredes"}})  # 37 y 8a–8c
        self.assertEqual(r["tipo"], er.CON_MATERIALES)
        self.assertNotIn("pisos_paredes_pintura:37", r["claves"])
        r = er.calcular({"tipo": {"valor": "demoler"}})  # 1 y 5: solo mano de obra
        self.assertEqual(r["claves"], ["pisos_paredes_pintura:1", "pisos_paredes_pintura:5"])
        self.assertIn("cuesta, según lo que haya que demoler, entre $12.000 y $20.000", r["texto"])

    def test_solo_si_esta_en_las_familias(self):
        original = er.configuracion()
        sin_enchapes = {**original, "por_clave": {k: v for k, v in original["por_clave"].items()
                                                  if v["nombre"] != "enchapes"}}
        from unittest import mock
        with mock.patch.object(er, "configuracion", return_value=sin_enchapes):
            self.assertIsNone(er.calcular(_ficha("pisos_paredes_pintura:31")))


class RecuperadosYExcluidosTests(SimpleTestCase):
    def test_pintura_de_techos_y_rampas(self):
        techos = er.calcular(_ficha("pisos_paredes_pintura:38"))
        self.assertIn("la pintura y masilla de cielos", techos["texto"])
        rampas = er.calcular(_ficha("fachada_exteriores:30"))
        self.assertEqual(rampas["tipo"], er.CON_MATERIALES)
        self.assertIn("entre $180.000 y $280.000 por m² con materiales (solo mano de obra: $100.000 por m²)",
                      rampas["texto"])
        self.assertNotIn("Por ejemplo", rampas["texto"])

    def test_construccion_por_etapa_con_advertencia(self):  # N46 (2c)
        for sid in ("4", "5", "6", "10", "11", "12"):
            with self.subTest(sid=sid):
                texto = er.calcular(_ficha(f"construccion_nueva:{sid}"))["texto"]
                self.assertIn("no reemplaza un presupuesto con planos y estudio de suelos", texto)
                self.assertNotIn("Por ejemplo", texto)

    def test_sin_incoherentes(self):
        self.assertEqual(er.incoherentes(), [])  # N46: el dueño corrigió el 04
