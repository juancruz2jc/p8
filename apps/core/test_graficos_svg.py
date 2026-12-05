# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/test_graficos_svg.py
# -----------------------------------------------------------------------------
# Pruebas de los gráficos SVG del panel (apps/core/graficos_svg.py): cada
# función con datos normales, vacíos, en cero, un solo punto y valores
# grandes; el SVG debe ser XML válido, accesible (role="img", aria-label,
# <title>, tabla oculta), sin divisiones por cero y con el texto escapado.
# Correr: python manage.py test apps.core.test_graficos_svg
# =============================================================================
import re
import xml.etree.ElementTree as ET

from django.template import Context, Template
from django.test import SimpleTestCase

from apps.core import graficos_svg as g

SVG_NS = '{http://www.w3.org/2000/svg}'


def svgs(html: str) -> list:
    """Cada <svg> del HTML, parseado como XML (falla si no es válido)."""
    return [ET.fromstring(m) for m in re.findall(r'<svg\b.*?</svg>', str(html), re.S)]


GRANDE = 10 ** 9


def todas(valores):
    """Las funciones con la misma serie de datos."""
    filas = [{'etiqueta': f'Fila {i}', 'valor': v} for i, v in enumerate(valores)]
    return {
        'sparkline': g.sparkline(valores, 'Serie'),
        'mini_barras': g.mini_barras(valores, 'Serie'),
        'area': g.area([{'nombre': 'A', 'valores': valores}, {'nombre': 'B', 'valores': valores[::-1]}],
                       [str(i) for i in range(len(valores))], 'Área'),
        'donut': g.donut(filas, 'Donut'),
        'barras_h': g.barras_h(filas, 'Barras'),
        'apiladas': g.barras_apiladas([{'segmentos': filas}], 'Apiladas'),
        'embudo': g.embudo([{'nombre': f['etiqueta'], 'n': f['valor']} for f in filas], 'Embudo'),
        'calor': g.mapa_calor([valores, valores], ['L', 'M'], [str(i) for i in range(len(valores))], 'Calor'),
    }


class GraficosValidosTests(SimpleTestCase):

    def test_svg_valido_y_accesible(self):
        for nombre, html in todas([3, 0, 7, 12, 5]).items():
            with self.subTest(nombre):
                lista = svgs(html)
                self.assertTrue(lista, nombre)
                principal = lista[-1] if nombre != 'donut' else lista[0]
                self.assertEqual(principal.get('role'), 'img')
                self.assertTrue(principal.get('aria-label'))
                self.assertIsNotNone(principal.find(f'{SVG_NS}title'))
                self.assertIn('class="sr-only"', str(html), 'tabla alternativa oculta')
                self.assertIn('data-tip=', str(html), 'tooltip')
                self.assertIn('pd-anim', str(html), 'animación desactivable')

    def test_anillo_y_medidor(self):
        for html in (g.anillo(42.5, 'Abandono'), g.anillo(0, 'Cero'), g.anillo(250, 'Pasado de 100'),
                     g.medidor(2.4, 3, 'p50'), g.medidor(9, 3, 'p50 lento'), g.medidor(0, 3, 'p50 cero'),
                     g.medidor(GRANDE, 3, 'enorme'), g.medidor(1, None, 'sin meta')):
            with self.subTest(html=str(html)[:60]):
                self.assertTrue(svgs(html))
        self.assertIn('42,5 %', str(g.anillo(42.5, 'Abandono')))
        self.assertIn('pd-ok', str(g.medidor(2.4, 3, 'p50')))
        self.assertIn('pd-peligro', str(g.medidor(9, 3, 'p50')))
        self.assertIn('meta', str(g.medidor(2.4, 3, 'p50')))


class DatosLimiteTests(SimpleTestCase):

    def test_vacio_y_ceros_dan_estado_vacio(self):
        for datos in ([], [0, 0, 0], None):
            for nombre, html in todas(datos or []).items():
                if nombre in ('sparkline', 'mini_barras') and datos:
                    continue  # una serie en cero se dibuja plana
                with self.subTest(datos=datos, nombre=nombre):
                    self.assertIn('pd-vacio', str(html))
        self.assertIn(g.VACIO, str(g.area([], [], 'x')))
        self.assertIn('—', str(g.anillo(None, 'Sin dato')))
        self.assertIn('sin datos', str(g.medidor(None, 3, 'p50')))

    def test_serie_en_cero_sin_division_por_cero(self):
        for html in (g.sparkline([0, 0, 0], 'x'), g.mini_barras([0, 0], 'x')):
            self.assertTrue(svgs(html))

    def test_un_solo_punto(self):
        for nombre, html in todas([5]).items():
            with self.subTest(nombre):
                self.assertTrue(svgs(html), nombre)
                self.assertNotIn('nan', str(html).lower())

    def test_valores_grandes_y_raros(self):
        for nombre, html in todas([GRANDE, 1, GRANDE // 3, -5, None]).items():
            with self.subTest(nombre):
                texto = str(html).lower()
                self.assertTrue(svgs(html))
                self.assertNotIn('nan', texto)
                self.assertNotIn('inf', texto.replace('info', ''))
        self.assertIn('1.000.000.000', str(g.barras_h([{'etiqueta': 'x', 'valor': GRANDE}], 'B')))

    def test_texto_escapado(self):
        html = str(g.barras_h([{'etiqueta': '<script>alert(1)</script>', 'valor': 3}], 'T "raro" & <b>'))
        self.assertNotIn('<script>', html)
        self.assertIn('&lt;script&gt;', html)
        self.assertTrue(svgs(html))


class FormatoTests(SimpleTestCase):

    def test_numero_y_escala(self):
        self.assertEqual(g.numero(1234567), '1.234.567')
        self.assertEqual(g.numero(12.5, 1), '12,5')
        self.assertEqual(g.numero(None), '—')
        self.assertEqual(g.escala(0), (1.0, 0.25))
        self.assertEqual(g.escala(3, enteros=True), (3, 1))
        tope, paso = g.escala(87)
        self.assertGreaterEqual(tope, 87)
        self.assertEqual(tope, paso * 4)

    def test_donut_con_enlaces_y_activo(self):
        html = str(g.donut([{'etiqueta': 'A', 'valor': 2, 'url': '?tipo=a', 'activo': True},
                            {'etiqueta': 'B', 'valor': 0}], 'D', centro='2'))
        self.assertIn('href="?tipo=a"', html)
        self.assertIn('aria-current="true"', html)
        self.assertTrue(svgs(html))

    def test_etiquetas_de_plantilla(self):
        html = Template('{% load graficos %}{% sparkline datos "S" %}{% anillo 50 "A" %}{{ 2150|ms_a_s }}|'
                        '{{ 1234|numero_co }}|{{ "Ana María"|iniciales }}|{{ -3|absoluto }}').render(
            Context({'datos': [1, 2, 3]}))
        self.assertIn('<svg', html)
        self.assertIn('2,2|1.234|AM|3', html)
