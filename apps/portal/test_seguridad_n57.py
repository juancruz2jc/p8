# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/portal/test_seguridad_n57.py
# -----------------------------------------------------------------------------
# N57 Fase 1 (endurecimiento del sitio público):
# - Bibliotecas autoalojadas: el archivo de static/vendor coincide con el
#   integrity (SHA-384) de base.html y el portal ya no las pide a unpkg.
# - Comentarios HTML: las páginas públicas no mandan al navegador
#   comentarios con rutas, variables, proveedores ni detalles internos.
# - robots.txt, sitemap.xml (con y sin URL_PUBLICA) y security.txt.
# Probar: python manage.py test apps.portal.test_seguridad_n57
# =============================================================================
import base64
import hashlib
import re
from datetime import date, timedelta
from pathlib import Path

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.portal.models import ArticuloEducativo

RAIZ = Path(settings.BASE_DIR)
VENDOR = {
    'vendor/lucide@1.69.0/lucide.min.js': 'sha384-6iN78+GkFbQdB1F7IuFcDqTN6chgnZXz63RQyfn/A7h3RSBsbBSdICClgxmW2nAX',
    'vendor/marked@12.0.2/marked.min.js': 'sha384-/TQbtLCAerC3jgaim+N78RZSDYV7ryeoBCVqTuzRrFec2akfBkHS7ACQ3PQhvMVi',
    'vendor/dompurify@3.4.17/purify.min.js': 'sha384-P0JNneQf81HOl9VwNXK76cQ9VMD6Nfsnepxb0cCOg8+UzEdzgPHAPV4wVQrvYQSx',
    # N57 Fase 2: Leaflet (también en las dos plantillas del panel con mapa).
    'vendor/leaflet@1.9.4/leaflet.js': 'sha384-cxOPjt7s7Iz04uaHJceBmS+qpjv2JkIHNVcuOrM+YHwZOmJGBXI00mdUXEq65HTH',
    'vendor/leaflet@1.9.4/leaflet.css': 'sha384-sHL9NAb7lN7rfvG5lfHpm643Xkcjzp4jFvuavGOndn6pjVqS6ny56CAt3nsEVT4H',
}
PLANTILLAS_LEAFLET = ['templates/base.html', 'templates/requests_mgmt/solicitud_detail.html',
                      'templates/requests_mgmt/solicitud_list.html']
IMAGENES_LEAFLET = {
    'layers.png': '1dbbe9d028e292f36fcba8f8b3a28d5e8932754fc2215b9ac69e4cdecf5107c6',
    'layers-2x.png': '066daca850d8ffbef007af00b06eac0015728dee279c51f3cb6c716df7c42edf',
    'marker-icon.png': '574c3a5cca85f4114085b6841596d62f00d7c892c7b03f28cbfa301deb1dc437',
    'marker-icon-2x.png': '00179c4c1ee830d3a108412ae0d294f55776cfeb085c60129a39aa6fc4ae2528',
    'marker-shadow.png': '264f5c640339f042dd729062cfc04c17f8ea0f29882b538e3848ed8f10edb4da',
}
PAGINAS_PUBLICAS = ['home', 'services', 'services_remodeling', 'services_construction', 'projects',
                    'process', 'learn', 'coverage', 'about', 'contact', 'privacy_policy', 'terms']
# Lo que un comentario visible NO debe contener: rutas o archivos, variables
# de entorno, proveedores, nombres de fases o detalles de implementación.
INTERNO = re.compile(
    r'[/\\]|\.(py|html|js|css|json)\b|(?-i:\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b)|\bN\d+\b|unpkg|cdn|WhiteNoise|htmx|'
    r'Tailwind|Leaflet|openstreetmap|\bOSM\b|nube|Groq|Gemini|Ollama|collectstatic|manifiesto|Referer|'
    r'prueba|test|\bms\b|segundos|minutos|umbral|límite|timeout|README|tools', re.I)


class BibliotecasAutoalojadasTests(TestCase):

    def test_el_archivo_coincide_con_el_integrity_de_la_plantilla(self):
        base = (RAIZ / 'templates' / 'base.html').read_text(encoding='utf-8')
        for ruta, integridad in VENDOR.items():
            with self.subTest(ruta=ruta):
                datos = (RAIZ / 'static' / ruta).read_bytes()
                calculado = 'sha384-' + base64.b64encode(hashlib.sha384(datos).digest()).decode()
                self.assertEqual(calculado, integridad)
                self.assertIn(f"{{% static '{ruta}' %}}", base)
                self.assertIn(f'integrity="{integridad}"', base)

    def test_leaflet_en_las_tres_plantillas_con_mapa_y_sus_imagenes(self):
        for plantilla in PLANTILLAS_LEAFLET:
            with self.subTest(plantilla=plantilla):
                texto = (RAIZ / plantilla).read_text(encoding='utf-8')
                self.assertNotIn('unpkg.com/leaflet', texto)
                for ruta in ('vendor/leaflet@1.9.4/leaflet.js', 'vendor/leaflet@1.9.4/leaflet.css'):
                    self.assertIn(f"{{% static '{ruta}' %}}", texto)
                    self.assertIn(f'integrity="{VENDOR[ruta]}"', texto)
        css = (RAIZ / 'static/vendor/leaflet@1.9.4/leaflet.css').read_text(encoding='utf-8')
        for nombre, sha256 in IMAGENES_LEAFLET.items():
            with self.subTest(imagen=nombre):
                datos = (RAIZ / 'static/vendor/leaflet@1.9.4/images' / nombre).read_bytes()
                self.assertEqual(hashlib.sha256(datos).hexdigest(), sha256)
        for usada in re.findall(r'url\((images/[^)]+)\)', css):
            self.assertTrue((RAIZ / 'static/vendor/leaflet@1.9.4' / usada).exists(), usada)

    def test_el_portal_no_pide_estas_bibliotecas_a_unpkg(self):
        html = self.client.get(reverse('home')).content.decode()
        self.assertNotIn('unpkg.com', html)
        for nombre in ('lucide', 'marked', 'dompurify', 'leaflet'):
            self.assertNotIn(f'unpkg.com/{nombre}', html)
        for ruta in VENDOR:
            self.assertIn(ruta.rsplit('/', 1)[-1].split('.')[0], html)


class ComentariosVisiblesTests(TestCase):

    def setUp(self):
        ArticuloEducativo.objects.create(slug='guia-prueba-n57', titulo='Guía', contenido='Texto.', orden=1)

    def test_las_paginas_publicas_no_revelan_detalles_internos_en_comentarios(self):
        urls = [reverse(n) for n in PAGINAS_PUBLICAS] + [reverse('learn_detail', args=['guia-prueba-n57'])]
        for url in urls:
            with self.subTest(url=url):
                r = self.client.get(url)
                self.assertEqual(r.status_code, 200)
                html = r.content.decode()
                # Los <script> pueden tener texto con "/" (JSON-LD, código).
                html = re.sub(r'<script\b.*?</script>', '', html, flags=re.S | re.I)
                for comentario in re.findall(r'<!--(.*?)-->', html, flags=re.S):
                    self.assertIsNone(INTERNO.search(comentario), comentario.strip()[:120])


class RobotsYSitemapTests(TestCase):

    def setUp(self):
        ArticuloEducativo.objects.create(slug='publicado-n57', titulo='Sí', contenido='x', orden=1)
        ArticuloEducativo.objects.create(slug='borrador-n57', titulo='No', contenido='x', orden=2, publicado=False)

    @override_settings(URL_PUBLICA='https://p8construcciones.dev')
    def test_robots_anuncia_el_sitemap_con_url_publica(self):
        r = self.client.get('/robots.txt')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r['Content-Type'].startswith('text/plain'))
        texto = r.content.decode()
        self.assertIn('User-agent: *', texto)
        self.assertIn('Sitemap: https://p8construcciones.dev/sitemap.xml', texto.splitlines())
        self.assertNotIn('Disallow', texto)

    @override_settings(URL_PUBLICA='')
    def test_robots_sin_url_publica_usa_el_host(self):
        texto = self.client.get('/robots.txt').content.decode()
        self.assertIn('Sitemap: http://testserver/sitemap.xml', texto.splitlines())

    @override_settings(URL_PUBLICA='https://p8construcciones.dev')
    def test_sitemap_con_paginas_publicas_y_articulos_publicados(self):
        r = self.client.get('/sitemap.xml')
        self.assertEqual(r.status_code, 200)
        xml = r.content.decode()
        locs = re.findall(r'<loc>(.*?)</loc>', xml)
        for nombre in PAGINAS_PUBLICAS:
            self.assertIn('https://p8construcciones.dev' + reverse(nombre), locs)
        self.assertIn('https://p8construcciones.dev/aprende/publicado-n57/', locs)
        self.assertNotIn('https://p8construcciones.dev/aprende/borrador-n57/', locs)
        self.assertTrue(all(loc.startswith('https://p8construcciones.dev/') for loc in locs))
        for privada in ('/admin', '/chatbot/', '/api/', '/cotizaciones/'):
            self.assertFalse(any(privada in loc for loc in locs), privada)

    @override_settings(URL_PUBLICA='')
    def test_sitemap_sin_url_publica_usa_el_host(self):
        locs = re.findall(r'<loc>(.*?)</loc>', self.client.get('/sitemap.xml').content.decode())
        self.assertIn('http://testserver/', locs)


class SecurityTxtTests(TestCase):
    URL = '/.well-known/security.txt'

    def _vence(self, dias: int) -> str:
        return (date.today() + timedelta(days=dias)).isoformat()

    def test_sin_contacto_o_sin_fecha_responde_404(self):
        for contacto, expira in (('', self._vence(90)), ('seguridad@example.com', ''),
                                 ('seguridad@example.com', 'no-es-fecha'), ('sin-arroba', self._vence(90))):
            with self.subTest(contacto=contacto, expira=expira), \
                    self.settings(SECURITY_TXT_CONTACTO=contacto, SECURITY_TXT_EXPIRA=expira):
                self.assertEqual(self.client.get(self.URL).status_code, 404)

    def test_vencido_responde_404(self):
        with self.settings(SECURITY_TXT_CONTACTO='seguridad@example.com', SECURITY_TXT_EXPIRA=self._vence(-1)):
            self.assertEqual(self.client.get(self.URL).status_code, 404)

    @override_settings(URL_PUBLICA='https://p8construcciones.dev')
    def test_con_contacto_y_fecha_cumple_rfc_9116(self):
        vence = self._vence(120)
        with self.settings(SECURITY_TXT_CONTACTO='seguridad@example.com', SECURITY_TXT_EXPIRA=vence):
            r = self.client.get(self.URL)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'text/plain; charset=utf-8')
        lineas = r.content.decode().splitlines()
        self.assertIn('Contact: mailto:seguridad@example.com', lineas)
        self.assertIn(f'Expires: {vence}T23:59:59Z', lineas)
        self.assertIn('Canonical: https://p8construcciones.dev/.well-known/security.txt', lineas)
        self.assertEqual(sum(1 for x in lineas if x.startswith('Expires:')), 1)

    def test_solo_get(self):
        with self.settings(SECURITY_TXT_CONTACTO='seguridad@example.com', SECURITY_TXT_EXPIRA=self._vence(30)):
            self.assertEqual(self.client.post(self.URL).status_code, 405)
