# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/admin_panel/tests.py
# -----------------------------------------------------------------------------
# PRUEBAS de: login, permisos, menú e inicio del panel.
# Correr: python manage.py test apps.admin_panel.tests
# (las marcadas pytest: python -m pytest apps/admin_panel/tests.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
import json
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.contrib.sessions.models import Session
from django.test import TestCase
from django.utils import timezone

AVISO_SESION = 'Si estabas trabajando, tu sesión pudo expirar por inactividad.'


class ExpiracionSesionTests(TestCase):
    """Sesión del panel con vencimiento por inactividad (SESSION_COOKIE_AGE
    + SESSION_SAVE_EVERY_REQUEST, ver config/settings/base.py)."""

    def setUp(self):
        self.admin = User.objects.create_user('admin_sesion', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.login(username='admin_sesion', password='pass12345')

    def _sesion(self) -> Session:
        return Session.objects.get(session_key=self.client.session.session_key)

    def test_limite_por_defecto_de_30_minutos(self):
        self.assertEqual(settings.SESSION_COOKIE_AGE, 1800)
        self.assertTrue(settings.SESSION_SAVE_EVERY_REQUEST)

    def test_cada_request_renueva_el_vencimiento(self):
        Session.objects.filter(pk=self._sesion().pk).update(expire_date=timezone.now() + timedelta(minutes=1))
        self.assertEqual(self.client.get('/admin-p8/').status_code, 200)
        restante = self._sesion().expire_date - timezone.now()
        self.assertGreater(restante, timedelta(seconds=settings.SESSION_COOKIE_AGE - 60))

    def test_sesion_inactiva_mas_alla_del_limite_redirige_al_login_con_aviso(self):
        # Última actividad hace más de SESSION_COOKIE_AGE: la sesión ya venció.
        Session.objects.filter(pk=self._sesion().pk).update(expire_date=timezone.now() - timedelta(seconds=1))
        r = self.client.get('/admin-p8/solicitudes/')
        self.assertRedirects(r, '/admin-p8/login/?next=/admin-p8/solicitudes/', fetch_redirect_response=False)
        self.assertContains(self.client.get(r['Location']), AVISO_SESION)

    def test_login_directo_no_muestra_el_aviso(self):
        self.client.logout()
        self.assertNotContains(self.client.get('/admin-p8/login/'), AVISO_SESION)


class ChatbotSinSesionDjangoTests(TestCase):

    def test_el_chatbot_no_crea_sesion_de_django(self):
        r = self.client.post('/chatbot/api/mensaje/', data=json.dumps({'message': 'hola'}),
                             content_type='application/json')
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(settings.SESSION_COOKIE_NAME, r.cookies)
        self.assertEqual(Session.objects.count(), 0)


class DocumentacionOpenAPITests(TestCase):
    """La restricción vive en production.py (SERVE_PERMISSIONS se lee al
    importar las vistas de drf-spectacular, así que override_settings no la
    cambia): aquí se prueba la clase de permiso; la configuración real de
    producción, en ConfiguracionProduccionTests."""

    def _permite(self, user) -> bool:
        from types import SimpleNamespace
        from apps.admin_panel.permissions import EsUsuarioDelPanel
        return EsUsuarioDelPanel().has_permission(SimpleNamespace(user=user), None)

    def test_solo_usuarios_del_panel(self):
        from django.contrib.auth.models import AnonymousUser
        sin_rol = User.objects.create_user('sin_rol_api', password='x')
        admin = User.objects.create_user('admin_api', password='x')
        admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.assertFalse(self._permite(AnonymousUser()))
        self.assertFalse(self._permite(sin_rol))
        self.assertTrue(self._permite(admin))


# Se ejecuta en un proceso aparte con los settings de producción (el de los
# tests es development). Solo se cambia la base de datos por SQLite en
# memoria: estas comprobaciones no la usan y nunca deben tocar la base real.
SCRIPT_PRODUCCION = '''
import importlib, os, sys, types
produccion = importlib.import_module("config.settings.production")
ajustes = types.ModuleType("ajustes_produccion_prueba")
ajustes.__dict__.update({k: v for k, v in vars(produccion).items() if k.isupper()})
ajustes.DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
sys.modules[ajustes.__name__] = ajustes
os.environ["DJANGO_SETTINGS_MODULE"] = ajustes.__name__
import django
django.setup()
from django.conf import settings
from django.test import Client
print("SSL", settings.SECURE_SSL_REDIRECT, settings.SESSION_COOKIE_SECURE, settings.CSRF_COOKIE_SECURE)
print("HSTS", settings.SECURE_HSTS_SECONDS)
print("LOG", sorted(settings.LOGGING["loggers"]))
print("HTTP", Client().get("/api/schema/").status_code)
print("API", Client().get("/api/schema/", secure=True).status_code,
      Client().get("/api/docs/swagger/", secure=True).status_code)
tunel = {"HTTP_HOST": "algo-aleatorio.trycloudflare.com"}
respuesta = Client().get("/politica-privacidad/", HTTP_X_FORWARDED_PROTO="https", **tunel)
print("TUNEL", respuesta.status_code, respuesta.get("Strict-Transport-Security"))
sin_proto = Client().get("/politica-privacidad/", **tunel)
print("SIN_PROTO", sin_proto.status_code, sin_proto["Location"])
print("HOST_AJENO", Client().get("/politica-privacidad/", HTTP_HOST="otro.example.com",
                                 HTTP_X_FORWARDED_PROTO="https").status_code)
print("MEDIA", Client().get("/media/cotizaciones/2026/COT-2026-0001.pdf", HTTP_X_FORWARDED_PROTO="https",
                            **tunel).status_code)
print("HOSTS", "*" in settings.ALLOWED_HOSTS)
'''


class ConfiguracionProduccionTests(TestCase):

    def _ejecutar(self, **entorno):
        import os
        import subprocess
        import sys
        env = {**{k: v for k, v in os.environ.items()
                  if k not in ('DOMINIO_PUBLICO', 'URL_PUBLICA', 'PERMITIR_TRYCLOUDFLARE')},
               'DJANGO_SETTINGS_MODULE': 'config.settings.production',
               'DJANGO_ALLOWED_HOSTS': 'testserver', 'PYTHONIOENCODING': 'utf-8',
               # N55: el guion prueba el túnel rápido (*.trycloudflare.com).
               'PERMITIR_TRYCLOUDFLARE': '1', **entorno}
        return subprocess.run([sys.executable, '-c', SCRIPT_PRODUCCION], cwd=settings.BASE_DIR, env=env,
                              capture_output=True, text=True, encoding='utf-8', timeout=180)

    def test_sin_secret_key_no_arranca(self):
        # Vacía (no ausente) para que load_dotenv no la tome de un .env local.
        r = self._ejecutar(DJANGO_SECRET_KEY='')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('ImproperlyConfigured', r.stderr)

    def test_https_logging_y_documentacion_restringida(self):
        r = self._ejecutar(DJANGO_SECRET_KEY='clave-de-prueba-' + 'x' * 50)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('SSL True True True', r.stdout)
        self.assertIn('HSTS 3600', r.stdout)
        self.assertIn("LOG ['apps', 'django', 'django.request']", r.stdout)
        self.assertIn('HTTP 301', r.stdout)  # redirige a HTTPS
        self.assertIn('API 403 403', r.stdout)  # anónimo: sin esquema ni Swagger


    def test_tunel_de_cloudflare_responde_sin_bucle_de_redireccion(self):
        r = self._ejecutar(DJANGO_SECRET_KEY='clave-de-prueba-' + 'x' * 50, DJANGO_ALLOWED_HOSTS='*')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('TUNEL 200 max-age=3600', r.stdout)
        # Sin el encabezado sí redirige: por eso Waitress debe conservarlo.
        self.assertIn('SIN_PROTO 301 https://algo-aleatorio.trycloudflare.com/politica-privacidad/', r.stdout)
        self.assertIn('HOST_AJENO 400', r.stdout)
        self.assertIn('HOSTS False', r.stdout)

    def test_las_cotizaciones_no_se_sirven_por_media(self):
        r = self._ejecutar(DJANGO_SECRET_KEY='clave-de-prueba-' + 'x' * 50)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('MEDIA 404', r.stdout)


class RolesDelPanelTests(TestCase):
    """Desde la v2.4 hay tres roles (0003_crear_roles_asesor_y_experto); el
    grupo "Trabajador" que retiró la 0002 sigue sin existir. La matriz
    completa se prueba en apps/admin_panel/test_roles.py."""

    def test_existen_los_tres_roles_y_no_el_trabajador_retirado(self):
        for nombre in ('Administrador Principal', 'Asesor', 'Trabajador experto'):
            self.assertTrue(Group.objects.filter(name=nombre).exists(), nombre)
        self.assertFalse(Group.objects.filter(name='Trabajador').exists())

    def test_usuario_sin_rol_recibe_403_en_el_panel(self):
        User.objects.create_user('sin_rol_panel', password='pass12345')
        self.client.login(username='sin_rol_panel', password='pass12345')
        self.assertEqual(self.client.get('/admin-p8/').status_code, 403)
