# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_estimado_n19.py
# -----------------------------------------------------------------------------
# Pruebas N19 (sin red ni modelo) del rango referencial por m²
# (engine/estimado_referencial.py):
# - precios 8b y 8c de la tercera ronda del dueño en el catálogo;
# - servicios incoherentes que quedan (remodelación 2 y 10b; construcción 1,
#   7 y 18): sin rango;
# - unidad distinta de m², sobrecosto o sin precios: sin rango;
# - variantes (8a–8c): mínimo y máximo, «según el tipo de acabado»;
# - ejemplo x 50 m² redondeado a miles; máximo 55 palabras en TODO el catálogo.
# Correr: python manage.py test apps.chatbot.test_estimado_n19 --parallel 1
# =============================================================================
from django.test import SimpleTestCase, override_settings

from apps.chatbot.engine import estimado_referencial as er
from apps.chatbot.engine.rules import servicios_catalogo as sc


def _ficha(clave: str) -> dict:
    categoria, _, ident = clave.partition(":")
    return {"flujo_id": ident, "flujo_categoria": categoria, "tipo": {"valor": "x", "origen": "confirmado"}}


def _texto(valor: str) -> dict:
    return {"tipo": {"valor": valor, "origen": "dicho"}}


class PreciosTerceraRondaTests(SimpleTestCase):
    def test_8b_y_8c(self):
        s8b = sc.obtener_servicio("pisos_paredes_pintura", "8b")
        s8c = sc.obtener_servicio("pisos_paredes_pintura", "8c")
        self.assertEqual((s8b["precio_solo_mano_obra"]["min"], s8b["precio_con_materiales"]),
                         (12000, {"min": 15000, "max": 25000}))
        self.assertEqual((s8c["precio_solo_mano_obra"]["min"], s8c["precio_con_materiales"]),
                         (18000, {"min": 20000, "max": 30000}))
        self.assertEqual(s8b["unidad_cobro"], "m²")
        self.assertEqual(s8c["unidad_cobro"], "m²")

    def test_incoherentes_que_quedan(self):
        self.assertEqual(er.incoherentes(), ["construccion_nueva:1", "construccion_nueva:18", "construccion_nueva:7",
                                             "pisos_paredes_pintura:10b", "pisos_paredes_pintura:2"])


class CalcularTests(SimpleTestCase):
    def test_un_servicio(self):
        r = er.calcular(_ficha("pisos_paredes_pintura:8b"))
        self.assertEqual(r["texto"],
                         "Como referencia, la pintura a dos manos en p8 va entre $15.000 y $25.000 por m² con "
                         "materiales (solo mano de obra: $12.000 por m²). Por ejemplo, 50 m² serían entre $750.000 "
                         "y $1.250.000. El valor final lo confirmamos en la visita técnica, que es gratuita. "
                         "¿Seguimos con la cotización?")
        self.assertFalse(r["variantes"])
        self.assertEqual((r["ejemplo_min"], r["ejemplo_max"]), (750000, 1250000))

    def test_variantes_sin_coincidencia_clara(self):
        r = er.calcular(_texto("pintar las paredes"))
        self.assertEqual(r["claves"], ["pisos_paredes_pintura:8a", "pisos_paredes_pintura:8b",
                                       "pisos_paredes_pintura:8c"])  # 37 sin precio con materiales
        self.assertTrue(r["variantes"])
        # N23 (4.1): por variante, no mezclado; el rango junto queda en el resumen.
        self.assertIn("a una mano: $6.000–$9.000; a dos manos: $15.000–$25.000; a tres manos o más: "
                      "$20.000–$30.000", r["texto"])
        self.assertIn("según el número de manos", r["resumen"])  # N21 (3.5)
        self.assertIn("entre $6.000 y $30.000 por m²", r["resumen"])
        self.assertIn("solo mano de obra: entre $6.000 y $18.000 por m²", r["texto"])

    def test_coincidencia_clara_por_texto(self):
        r = er.calcular(_texto("pintar la fachada"))
        self.assertEqual(r["claves"], ["fachada_exteriores:8d"])
        self.assertNotIn("según el tipo de acabado", r["texto"])

    def test_redondeo_a_miles(self):
        r = er.calcular(_ficha("pisos_paredes_pintura:6a"))  # 22.000–32.000
        self.assertEqual((r["ejemplo_min"], r["ejemplo_max"]), (1100000, 1600000))
        self.assertEqual(round(12345 * 50, -3), 617000)

    def test_sin_rango(self):
        casos = {
            "incoherente R2": _ficha("pisos_paredes_pintura:2"),
            "incoherente R10b": _ficha("pisos_paredes_pintura:10b"),
            "incoherente C7": _ficha("construccion_nueva:7"),
            "unidad (sanitario)": _ficha("plomeria_electricidad:13a"),
            "ml (red hidráulica)": _ficha("construccion_nueva:13"),
            "paquete": _ficha("bano_cocina_integral:22"),
            "sobrecosto": _ficha("pisos_paredes_pintura:7c"),
            # N22: 37 (solo mano de obra) ya tiene texto propio (test_rango_n22).
            "sin ningún precio por m²": _ficha("plomeria_electricidad:40"),
            "fuera del catálogo": _texto("arreglar el canal"),
        }
        for nombre, ficha in casos.items():
            with self.subTest(nombre):
                self.assertIsNone(er.calcular(ficha))

    def test_maximo_55_palabras_en_todo_el_catalogo(self):
        for categoria, servicios in sc._cargar()["servicios_por_categoria"].items():
            for ident, servicio in servicios.items():
                r = er.calcular(_ficha(f"{categoria}:{ident}"))
                if r is not None:
                    with self.subTest(clave=f"{categoria}:{ident}"):
                        self.assertLessEqual(len(r["texto"].split()), er.MAX_PALABRAS, r["texto"])
                        self.assertTrue(r["texto"].endswith("¿Seguimos con la cotización?"))

    def test_concordancia(self):
        self.assertIn("los muros en drywall en p8 van", er.calcular(_ficha("pisos_paredes_pintura:20"))["texto"])
        self.assertIn("la instalación/cambio de ventana en aluminio en p8 va",
                      er.calcular(_ficha("carpinteria:26a"))["texto"])

    def test_historial_sin_cifras(self):
        texto = er.calcular(_ficha("pisos_paredes_pintura:8b"))["texto"]
        self.assertTrue(er.es_texto_estimado(texto))
        self.assertNotRegex(er.TEXTO_HISTORIAL, r"\$|\d")

    @override_settings(CONDUCTOR_ESTIMADO_ACTIVO=False)
    def test_interruptor(self):
        self.assertFalse(er.activo())
