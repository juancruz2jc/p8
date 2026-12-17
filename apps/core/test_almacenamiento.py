# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/test_almacenamiento.py
# -----------------------------------------------------------------------------
# N57: con el almacenamiento de producción (apps/core/almacenamiento.py),
# collectstatic deja los archivos de static/vendor/ byte a byte iguales al
# original (el integrity de base.html sigue valiendo) y sigue reescribiendo
# las referencias del resto (CSS con url()).
# collectstatic va a una carpeta temporal: no toca staticfiles/.
# Probar: python manage.py test apps.core.test_almacenamiento
# =============================================================================
import base64
import hashlib
import json
import re
import tempfile
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase, override_settings

from config.settings import base as ajustes_base

RAIZ = Path(settings.BASE_DIR)


class AlmacenamientoProduccionTests(SimpleTestCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._tmp = tempfile.TemporaryDirectory()
        cls.destino = Path(cls._tmp.name)
        storages = {**settings.STORAGES, 'staticfiles': ajustes_base.STORAGES['staticfiles']}
        with override_settings(STATIC_ROOT=str(cls.destino), STORAGES=storages):
            call_command('collectstatic', interactive=False, verbosity=0, stdout=StringIO())
        cls.manifiesto = json.loads((cls.destino / 'staticfiles.json').read_text(encoding='utf-8'))['paths']

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()
        super().tearDownClass()

    def test_produccion_usa_el_almacenamiento_propio(self):
        self.assertEqual(ajustes_base.STORAGES['staticfiles']['BACKEND'],
                         'apps.core.almacenamiento.AlmacenamientoEstaticos')

    def test_vendor_con_hash_es_identico_y_cumple_el_integrity(self):
        base = (RAIZ / 'templates' / 'base.html').read_text(encoding='utf-8')
        pares = re.findall(r"\{% static '(vendor/[^']+)' %\}\"\s*integrity=\"(sha384-[^\"]+)\"", base)
        self.assertEqual(len(pares), 5)  # lucide, marked, DOMPurify, Leaflet (js y css)
        for ruta, integridad in pares:
            with self.subTest(ruta=ruta):
                servido = (self.destino / self.manifiesto[ruta]).read_bytes()
                self.assertNotEqual(self.manifiesto[ruta], ruta)  # nombre con hash
                self.assertEqual(servido, (RAIZ / 'static' / ruta).read_bytes())
                self.assertEqual('sha384-' + base64.b64encode(hashlib.sha384(servido).digest()).decode(),
                                 integridad)

    def test_el_mapa_referido_existe_con_su_nombre_original(self):
        for ruta in ('vendor/lucide@1.69.0/lucide.min.js.map', 'vendor/dompurify@3.4.17/purify.min.js.map',
                     'vendor/leaflet@1.9.4/leaflet.js.map', 'vendor/leaflet@1.9.4/images/marker-icon.png'):
            self.assertTrue((self.destino / ruta).exists(), ruta)

    def test_el_resto_sigue_con_referencias_reescritas(self):
        css = (self.destino / self.manifiesto['css/custom.css']).read_text(encoding='utf-8')
        urls = [u for u in re.findall(r"url\(['\"]?([^'\")]+)", css) if u.startswith(('../', '/static/'))]
        self.assertTrue(urls, 'custom.css no tiene url() a estáticos')
        self.assertTrue(all(re.search(r'\.[0-9a-f]{12}\.', u) for u in urls), urls[:5])
