# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/portal/test_aprende.py
# -----------------------------------------------------------------------------
# PRUEBAS de: sección /aprende/ y artículos.
# Correr: python manage.py test apps.portal.test_aprende
# (las marcadas pytest: python -m pytest apps/portal/test_aprende.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
"""
Sección educativa "Aprende" (/aprende/): parseo del markdown fuente, comando
de carga, vistas y enlace de navegación.

    python manage.py test apps.portal
"""

import html as html_lib
import re
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from apps.portal.articulos import derivar_resumen, parsear_articulos, render_markdown
from apps.portal.models import ArticuloEducativo

ARCHIVO_FUENTE = Path(settings.BASE_DIR) / 'docs' / 'contenido_educativo' / 'contenido_educativo_ampliado.md'

TITULOS_ESPERADOS = [
    'Cómo tomar medidas para tu proyecto',
    'Tipos de cubierta y techo',
    'Qué es enchapar',
    'Cómo es el proceso de instalar un piso',
    'Qué es el estuco y sus acabados',
    'Repello: qué es y por qué es necesario',
    'Drywall vs. construcción tradicional',
    'Qué son los viáticos y quién los paga',
]
ANOTACIONES = ['requiere revisión', 'base: documentación', 'complementado']


def _leer_fuente() -> str:
    return ARCHIVO_FUENTE.read_text(encoding='utf-8')


class ParseoDelMarkdownFuenteTests(SimpleTestCase):

    def setUp(self):
        self.fuente = _leer_fuente()
        self.articulos = parsear_articulos(self.fuente)

    def test_ocho_articulos_en_orden_con_titulos_limpios(self):
        self.assertEqual([a.orden for a in self.articulos], list(range(1, 9)))
        self.assertEqual([a.titulo for a in self.articulos], TITULOS_ESPERADOS)

    def test_ninguna_anotacion_interna_en_titulo_contenido_ni_resumen(self):
        for a in self.articulos:
            for campo in (a.titulo, a.contenido, a.resumen_corto):
                for nota in ANOTACIONES:
                    self.assertNotIn(nota, campo.lower(), f'{a.slug}: quedó "{nota}"')

    def test_nota_introductoria_y_seccion_siguiente_paso_no_se_cuelan(self):
        for a in self.articulos:
            self.assertNotIn('Nota general', a.contenido)
            self.assertNotIn('Siguiente paso', a.contenido)
            self.assertNotIn('Confírmame', a.contenido)
        self.assertTrue(self.articulos[-1].contenido.rstrip().endswith('no aplica a\ntodos los casos por igual.'))

    def test_el_cuerpo_es_un_fragmento_exacto_del_archivo_fuente(self):
        """No se reescribe ni se resume nada: cada contenido está literalmente
        en el original."""
        for a in self.articulos:
            self.assertIn(a.contenido, self.fuente, a.slug)

    def test_no_se_pierde_ninguna_linea_de_contenido(self):
        """Cálculo independiente por líneas: todo lo que hay entre '## 1.' y
        '## Siguiente paso' (salvo encabezados y separadores '---') está en
        algún artículo, y nada más."""
        lineas = self.fuente.splitlines()
        inicio = next(i for i, l in enumerate(lineas) if l.startswith('## 1.'))
        fin = next(i for i, l in enumerate(lineas) if l.startswith('## Siguiente paso'))
        esperadas = [
            l for l in lineas[inicio:fin]
            if l.strip() and not l.startswith('## ') and not re.match(r'^\s*-{3,}\s*$', l)
        ]
        obtenidas = [l for a in self.articulos for l in a.contenido.splitlines() if l.strip()]
        self.assertEqual(obtenidas, esperadas)

    def test_slugs_unicos_estables_y_sin_acentos(self):
        slugs = [a.slug for a in self.articulos]
        self.assertEqual(len(set(slugs)), 8)
        self.assertIn('que-es-enchapar', slugs)
        self.assertIn('drywall-vs-construccion-tradicional', slugs)
        for s in slugs:
            self.assertRegex(s, r'^[a-z0-9-]+$')

    def test_resumenes_cortos_no_vacios_y_dentro_del_limite(self):
        for a in self.articulos:
            self.assertTrue(a.resumen_corto, a.slug)
            self.assertLessEqual(len(a.resumen_corto), 300, a.slug)
            self.assertNotIn('**', a.resumen_corto)
            self.assertFalse(a.resumen_corto.endswith(':'), a.slug)


class DerivarResumenTests(SimpleTestCase):

    def test_una_oracion_larga(self):
        primera = 'Enchapar es instalar cerámica, porcelanato u otro material similar sobre un piso o una pared para darle acabado final visible al espacio.'
        self.assertGreater(len(primera), 110)
        self.assertEqual(derivar_resumen(primera + ' Segunda oración.'), primera)

    def test_oracion_corta_suma_la_segunda(self):
        self.assertEqual(derivar_resumen('Es corto. Y esto lo completa. Tercera.'), 'Es corto. Y esto lo completa.')

    def test_parrafo_que_introduce_una_lista_no_termina_en_dos_puntos(self):
        self.assertEqual(derivar_resumen('Instalar un piso tiene varios niveles de trabajo según lo que ya existe en el lugar:\n\n1. Uno'),
                         'Instalar un piso tiene varios niveles de trabajo según lo que ya existe en el lugar.')

    def test_trunca_en_limite_de_palabra(self):
        r = derivar_resumen('palabra ' * 80)
        self.assertLessEqual(len(r), 262)
        self.assertTrue(r.endswith('…'))

    def test_salta_listas_y_toma_el_primer_parrafo_de_texto(self):
        self.assertEqual(derivar_resumen('- item uno\n- item dos\n\nEste es el primer párrafo real del artículo con suficiente largo para ser un resumen útil.'),
                         'Este es el primer párrafo real del artículo con suficiente largo para ser un resumen útil.')


class RenderMarkdownTests(SimpleTestCase):

    def test_lista_pegada_a_la_linea_anterior_sigue_siendo_lista(self):
        # Así viene en el fuente: "**Consejos prácticos:**\n- Mide siempre..."
        html = str(render_markdown('**Consejos prácticos:**\n- Mide dos veces.\n- Despeja el área.'))
        self.assertIn('<strong>Consejos prácticos:</strong>', html)
        self.assertEqual(html.count('<li>'), 2)
        self.assertIn('<ul>', html)

    def test_lista_ordenada_y_continuacion_indentada(self):
        html = str(render_markdown('1. **Levantamiento**: se retira\n   con cuidado.\n2. **Evaluación**: se revisa.'))
        self.assertIn('<ol>', html)
        self.assertEqual(html.count('<li>'), 2)

    def test_parrafos_separados_por_linea_en_blanco(self):
        self.assertEqual(str(render_markdown('Uno.\n\nDos.')).count('<p>'), 2)

    def test_html_crudo_se_escapa(self):
        html = str(render_markdown('Hola <script>alert(1)</script> **ok**'))
        self.assertNotIn('<script>', html)
        self.assertIn('&lt;script&gt;', html)
        self.assertIn('<strong>ok</strong>', html)


class ComandoLoadArticulosTests(TestCase):

    def test_crea_los_ocho_articulos(self):
        out = StringIO()
        call_command('load_articulos', stdout=out)
        self.assertEqual(ArticuloEducativo.objects.count(), 8)
        self.assertEqual(list(ArticuloEducativo.objects.values_list('titulo', flat=True)), TITULOS_ESPERADOS)
        self.assertIn('8 creados', out.getvalue())

    def test_titulo_contenido_y_orden_coinciden_con_el_archivo(self):
        call_command('load_articulos', stdout=StringIO())
        esperados = {a.slug: a for a in parsear_articulos(_leer_fuente())}
        for art in ArticuloEducativo.objects.all():
            src = esperados[art.slug]
            self.assertEqual((art.titulo, art.contenido, art.orden, art.resumen_corto),
                             (src.titulo, src.contenido, src.orden, src.resumen_corto))
            self.assertTrue(art.publicado)

    def test_es_idempotente(self):
        call_command('load_articulos', stdout=StringIO())
        out = StringIO()
        call_command('load_articulos', stdout=out)
        self.assertEqual(ArticuloEducativo.objects.count(), 8)
        self.assertIn('0 creados', out.getvalue())

    def test_no_pisa_ediciones_del_admin_salvo_con_actualizar(self):
        call_command('load_articulos', stdout=StringIO())
        art = ArticuloEducativo.objects.get(slug='que-es-enchapar')
        art.contenido = 'Texto corregido a mano en el admin.'
        art.titulo = 'Título editado'
        art.save()

        call_command('load_articulos', stdout=StringIO())
        art.refresh_from_db()
        self.assertEqual(art.contenido, 'Texto corregido a mano en el admin.')

        call_command('load_articulos', '--actualizar', stdout=StringIO())
        art.refresh_from_db()
        self.assertEqual(art.slug, 'que-es-enchapar')            # el slug se conserva
        self.assertEqual(art.titulo, 'Qué es enchapar')
        self.assertIn('Enchapar es instalar cerámica', art.contenido)
        self.assertEqual(ArticuloEducativo.objects.count(), 8)   # sin duplicados


class PaginasAprendeTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        call_command('load_articulos', stdout=StringIO())

    def test_indice_lista_los_ocho_con_titulo_y_resumen(self):
        r = self.client.get(reverse('learn'))
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        for art in ArticuloEducativo.objects.all():
            self.assertContains(r, art.titulo)
            self.assertContains(r, art.get_absolute_url())
            self.assertIn(art.resumen_corto, html_lib.unescape(html))
        self.assertEqual(html.count('Leer artículo'), 8)

    def test_url_final(self):
        self.assertEqual(reverse('learn'), '/aprende/')
        self.assertEqual(reverse('learn_detail', args=['que-es-enchapar']), '/aprende/que-es-enchapar/')

    def test_cada_detalle_responde_y_muestra_el_contenido_completo_formateado(self):
        for art in ArticuloEducativo.objects.all():
            r = self.client.get(art.get_absolute_url())
            self.assertEqual(r.status_code, 200, art.slug)
            html = r.content.decode()
            self.assertIn('<h1', html)
            self.assertIn(art.titulo, html)
            self.assertIn('class="articulo-contenido"', html)
            self.assertIn('<p>', html)
            # Toda lista del markdown original se convierte en <ul>/<ol> real.
            fuente_tiene_lista = bool(re.search(r'^\s*(-|\d+\.)\s', art.contenido, re.M))
            self.assertEqual(fuente_tiene_lista, ('<ul>' in html or '<ol>' in html), art.slug)
            # La última línea del artículo (sin marcas) llega al HTML.
            ultima = art.contenido.strip().splitlines()[-1].replace('**', '').strip()
            self.assertIn(ultima.split(' ')[-1].rstrip('.'), html)

    def test_ninguna_pagina_publica_muestra_anotaciones_internas(self):
        urls = [reverse('learn')] + [a.get_absolute_url() for a in ArticuloEducativo.objects.all()]
        for url in urls:
            html = self.client.get(url).content.decode().lower()
            for nota in ANOTACIONES + ['siguiente paso', 'nota general']:
                self.assertNotIn(nota, html, f'{url}: aparece "{nota}"')

    def test_articulo_no_publicado_da_404_y_no_sale_en_el_indice(self):
        ArticuloEducativo.objects.filter(slug='que-es-enchapar').update(publicado=False)
        self.assertEqual(self.client.get('/aprende/que-es-enchapar/').status_code, 404)
        self.assertNotContains(self.client.get(reverse('learn')), 'Qué es enchapar')

    def test_slug_inexistente_da_404(self):
        self.assertEqual(self.client.get('/aprende/no-existe/').status_code, 404)

    def test_anterior_y_siguiente(self):
        r = self.client.get('/aprende/que-es-enchapar/')   # 3 de 8
        self.assertEqual(r.context['articulo_anterior'].slug, 'tipos-de-cubierta-y-techo')
        self.assertEqual(r.context['articulo_siguiente'].slug, 'como-es-el-proceso-de-instalar-un-piso')
        self.assertIsNone(self.client.get('/aprende/como-tomar-medidas-para-tu-proyecto/').context['articulo_anterior'])
        self.assertIsNone(self.client.get('/aprende/que-son-los-viaticos-y-quien-los-paga/').context['articulo_siguiente'])

    def test_meta_description_del_detalle_es_el_resumen(self):
        art = ArticuloEducativo.objects.get(slug='que-es-enchapar')
        self.assertContains(self.client.get(art.get_absolute_url()), f'<meta name="description" content="{art.resumen_corto}">', html=False)


class NavegacionYEstilosTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        call_command('load_articulos', stdout=StringIO())

    def test_enlace_aprende_en_la_navbar_de_todas_las_paginas_publicas(self):
        urls = [reverse(n) for n in ('home', 'about', 'services', 'services_remodeling', 'services_construction',
                                      'projects', 'process', 'coverage', 'contact', 'privacy_policy', 'terms',
                                      'learn')]
        urls.append('/aprende/que-es-enchapar/')
        for url in urls:
            html = self.client.get(url).content.decode()
            self.assertGreaterEqual(html.count('href="/aprende/"'), 2, f'{url}: falta el enlace (desktop + móvil)')
            self.assertIn('>Aprende</a>', html, url)

    def test_pagina_activa_marcada_en_la_navbar(self):
        html = self.client.get(reverse('learn')).content.decode()
        self.assertRegex(html, r'<a href="/aprende/" class="nav-link active">Aprende</a>')
        html = self.client.get('/aprende/que-es-enchapar/').content.decode()
        self.assertRegex(html, r'<a href="/aprende/" class="nav-link active">Aprende</a>')
        html = self.client.get(reverse('home')).content.decode()
        self.assertNotRegex(html, r'<a href="/aprende/" class="nav-link active">')

    def test_paginas_cargan_manrope_y_el_css_del_sitio(self):
        for url in (reverse('learn'), '/aprende/que-es-enchapar/'):
            html = self.client.get(url).content.decode()
            # Manrope autoalojada: precarga en components/_fonts.html (@font-face en custom.css)
            self.assertIn('fonts/manrope-latin-variable.woff2', html, url)
            self.assertIn('css/custom.css', html, url)
            self.assertIn('css/tailwind.css', html, url)          # Tailwind compilado, sin CDN
            self.assertNotIn('cdn.tailwindcss.com"', html, url)
            self.assertIn('font-body', html)                        # <body class="font-body ...">
            self.assertIn('class="page-hero"', html)                # mismo hero que el resto del sitio

    def test_custom_css_define_manrope_y_los_estilos_del_articulo(self):
        css = Path(finders.find('css/custom.css')).read_text(encoding='utf-8')
        self.assertIn("--font-primary: 'Manrope', sans-serif;", css)
        self.assertIn('font-family: var(--font-body);', css)
        self.assertIn('.articulo-contenido', css)
        # Los estilos nuevos solo usan tokens del sistema (nada de fuentes o colores ad hoc).
        bloque = css[css.index('.articulo-contenido {'):]
        self.assertNotIn('font-family', bloque)
        self.assertNotRegex(bloque, r'#[0-9A-Fa-f]{3,6}\b')
