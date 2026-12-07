# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_rango_n22.py
# -----------------------------------------------------------------------------
# Pruebas N22 (sin red, sin modelo real) del rango referencial:
# - Mesones: N22 los dejó sin rango; desde N24 (restablecido en N26) van por
#   m², solo mano de obra (apps/chatbot/test_mesones_n24.py).
# - Solo mano de obra (31–39, demoliciones 1 y 5): texto propio, sin ejemplo,
#   máximo 55 palabras; 40 (por baño) sin rango.
# - Pintura de techos (38) y rampas (30) con rango; construcción 4–6 y 10–12
#   sin rango; incoherentes sin rango.
# La conversación A está en tests/guiones/test_n22.py.
# Correr: python manage.py test apps.chatbot.test_rango_n22 --parallel 1
# =============================================================================
import re

from django.test import SimpleTestCase

from apps.chatbot.engine import estimado_referencial as er
from apps.chatbot.engine.rules.conversation_manager import (ConversationManager, SENTINEL_AREA_NO_SE,
                                                            SesionChat)

CIFRA = re.compile(r"\$\s?\d")
FINAL_MO = ("por m² solo en mano de obra; si también ponemos los materiales, se define en la visita técnica, "
            "que es gratuita. ¿Seguimos con la cotización?")


def _ficha(clave: str) -> dict:
    categoria, _, ident = clave.partition(":")
    return {"flujo_id": ident, "flujo_categoria": categoria, "tipo": {"valor": clave}}


class MesonesTests(SimpleTestCase):
    """N22 los sacó; N24 (restablecido en N26) los volvió a poner: por m², solo mano de obra."""

    def test_rango_solo_mano_de_obra(self):
        for sid in ("24a", "24b", "24c"):
            with self.subTest(sid=sid):
                r = er.calcular(_ficha(f"bano_cocina_integral:{sid}"))
                self.assertEqual(r["tipo"], er.SOLO_MANO_OBRA)
                self.assertFalse(er.precio_oculto(f"bano_cocina_integral:{sid}"))
                self.assertIn("$37.000 por m² solo en mano de obra; el material va aparte", r["texto"])

    def test_resumen_con_precio_solo_mano_de_obra(self):
        cm, sesion = ConversationManager(), SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "bano_cocina_integral")
        cm.procesar_mensaje(sesion, "24a")
        cm.procesar_mensaje(sesion, "2")
        if not sesion.servicios_acumulados:
            sesion.servicios_acumulados.append(dict(sesion.arbol_resultado))
        resumen = cm._formatear_resumen_servicios(sesion)
        self.assertIn("Instalación de mesón en granito: $74.000", resumen)
        self.assertIn("Total estimado: $74.000", resumen)

    def test_el_04_no_cambia(self):
        # N24: el 04 sigue diciendo «por mesón» (no se toca); el árbol lo corrige a m², solo mano de obra.
        from django.conf import settings
        from apps.chatbot.engine.rules import servicios_catalogo as sc
        ruta = settings.BASE_DIR / "chatbot_p8" / "data" / "documentos" / "04_Precios_Remodelacion_y_Construccion_P8.txt"
        self.assertIn("Por mesón (mesón completo, como paquete)", ruta.read_text(encoding="utf-8"))
        servicio = sc.obtener_servicio("bano_cocina_integral", "24a")
        self.assertEqual(servicio["unidad_cobro"], "m²")
        self.assertIsNone(servicio["precio_con_materiales"])
        self.assertEqual(servicio["precio_solo_mano_obra"], {"min": 37000, "max": 37000})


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

    def test_por_bano_sin_rango(self):
        self.assertIsNone(er.calcular(_ficha("plomeria_electricidad:40")))

    def test_material_del_cliente_sin_rango(self):
        self.assertIsNone(er.calcular(_ficha("pisos_paredes_pintura:10e")))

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

    def test_construccion_estructural_sin_rango(self):
        for sid in ("4", "5", "6", "10", "11", "12"):
            with self.subTest(sid=sid):
                self.assertIsNone(er.calcular(_ficha(f"construccion_nueva:{sid}")))

    def test_incoherentes_sin_rango(self):
        self.assertEqual(er.incoherentes(), ["construccion_nueva:1", "construccion_nueva:18", "construccion_nueva:7",
                                             "pisos_paredes_pintura:10b", "pisos_paredes_pintura:2"])
        for clave in er.incoherentes():
            with self.subTest(clave=clave):
                self.assertIsNone(er.calcular(_ficha(clave)))
