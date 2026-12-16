# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/diagnostico/test_ensayo_produccion.py  (N53, Fase 3)
# -----------------------------------------------------------------------------
# config.settings.ensayo_produccion (prueba de humo del ensayo de producción):
#   - solo arranca con DB_MOTOR=postgres y DB_NOMBRE=p8_produccion_ensayo;
#   - no envía correos (locmem) y deja media/ fuera de la carpeta real;
#   - conserva HTTPS, cookies seguras y el registro de producción.
# Corre en un proceso aparte (sin conectarse a ninguna base) y en los dos motores.
# Probar: python manage.py test tests.diagnostico.test_ensayo_produccion --parallel 1
# =============================================================================
import os
import subprocess
import sys

from django.conf import settings
from django.test import SimpleTestCase

SCRIPT = '''
import django
django.setup()
from django.conf import settings
print("BASE", settings.DATABASES["default"]["NAME"], settings.DATABASES["default"]["USER"])
print("CORREO", settings.EMAIL_BACKEND, repr(settings.EMAIL_HOST_PASSWORD))
print("MEDIA_FUERA", not str(settings.MEDIA_ROOT).startswith(str(settings.BASE_DIR)))
print("SSL", settings.SECURE_SSL_REDIRECT, settings.SESSION_COOKIE_SECURE, settings.DEBUG)
'''


class AjustesEnsayoTests(SimpleTestCase):

    def _correr(self, **entorno):
        env = {k: v for k, v in os.environ.items() if not k.startswith('DB_') and k != 'P8_MEDIA_ENSAYO'}
        env.update({'DJANGO_SETTINGS_MODULE': 'config.settings.ensayo_produccion', 'DJANGO_SECRET_KEY': 'x' * 50,
                    'PYTHONIOENCODING': 'utf-8', 'CHATBOT_PRECARGAR': '0', 'LLM_PROVEEDOR': 'ninguno',
                    'EMAIL_HOST_PASSWORD': 'no-debe-quedar', **entorno})
        return subprocess.run([sys.executable, '-c', SCRIPT], cwd=settings.BASE_DIR, env=env,
                              capture_output=True, text=True, encoding='utf-8', timeout=180)

    def test_solo_con_la_base_del_ensayo(self):
        for entorno in ({}, {'DB_MOTOR': 'sqlite'},
                        {'DB_MOTOR': 'postgres', 'DB_NOMBRE': 'p8_produccion', 'DB_USUARIO': 'p8_app_prod'},
                        {'DB_MOTOR': 'postgres', 'DB_NOMBRE': 'p8_desarrollo', 'DB_USUARIO': 'p8_app_dev'}):
            with self.subTest(entorno=entorno):
                r = self._correr(**entorno)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn('ImproperlyConfigured', r.stderr)

    def test_sin_correos_media_aparte_y_https(self):
        r = self._correr(DB_MOTOR='postgres', DB_NOMBRE='p8_produccion_ensayo', DB_USUARIO='p8_app_prod')
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertIn('BASE p8_produccion_ensayo p8_app_prod', r.stdout)
        self.assertIn("CORREO django.core.mail.backends.locmem.EmailBackend ''", r.stdout)
        self.assertIn('MEDIA_FUERA True', r.stdout)
        self.assertIn('SSL True True False', r.stdout)


class MediaEnPruebasTests(SimpleTestCase):
    """Las pruebas no escriben en media/ (la carpeta real de producción)."""

    def test_media_temporal(self):
        from pathlib import Path
        self.assertNotEqual(Path(settings.MEDIA_ROOT).resolve(), (Path(settings.BASE_DIR) / 'media').resolve())
        self.assertTrue(Path(settings.MEDIA_ROOT).name.startswith('p8_media_pruebas_'))
