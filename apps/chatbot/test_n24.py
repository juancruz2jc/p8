# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_n24.py
# -----------------------------------------------------------------------------
# N24, pruebas directas (sin red, sin modelo real):
# - Parte 2: qué cuenta como «medida suelta» (conductor._medida_suelta).
# La Parte 3 (texto fijo de la etapa cerrada sin «Sigo aquí contigo.») y la
# variante que no pierde el paso se prueban de punta a punta en
# tests/guiones/caminos (c14, c01 y c62); la medida ambigua en c54–c58.
# Correr: python manage.py test apps.chatbot.test_n24 --parallel 1
# =============================================================================
from django.test import SimpleTestCase

from apps.chatbot.engine import conductor


class MedidaSueltaTests(SimpleTestCase):
    def test_medidas_sueltas(self):
        for texto, m2 in (("Mide aprox unos 30m2", 30.0), ("son 30 metros cuadrados", 30.0),
                          ("unos 40 m²", 40.0), ("como 5 por 6", 30.0)):
            with self.subTest(texto=texto):
                self.assertEqual(conductor._medida_suelta(texto), m2)

    def test_dicen_de_que_trabajo(self):
        for texto in ("30 m2 de piso", "la cocina mide 30 m2"):
            with self.subTest(texto=texto):
                self.assertIsNone(conductor._medida_suelta(texto))

    def test_numero_solo_solo_si_se_pidio_la_medida(self):
        self.assertIsNone(conductor._medida_suelta("30"))
        self.assertEqual(conductor._medida_suelta("30", pide_medida=True), 30.0)
        self.assertEqual(conductor._medida_suelta("2,5", pide_medida=True), 2.5)

