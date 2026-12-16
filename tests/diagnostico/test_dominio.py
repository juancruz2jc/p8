# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/diagnostico/test_dominio.py  (N55)
# -----------------------------------------------------------------------------
# Dominio propio (p8construcciones.dev) y túnel con nombre:
#   FuncionesDominioTests: config/settings/dominio.py (funciones puras).
#   AjustesProduccionDominioTests: settings de producción y del piloto en un
#     proceso aparte (base SQLite en memoria; nunca la real): hosts aceptados
#     y rechazados, CSRF con el origen nuevo, www -> dominio (301), HSTS.
#   EnlacesAbsolutosTests: correos de cita (nueva y confirmada) y enlace de
#     la cotización por WhatsApp con URL_PUBLICA.
#   IpRealDetrasDelTunelTests: límites por IP con cloudflared local.
#   StartProduccionTunelSecoTests: start_produccion.ps1 -Seco con
#     TUNEL_MODO=servicio y rapido (no llama al dominio ni arranca nada).
# =============================================================================
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from config.settings import dominio

PROYECTO = Path(settings.BASE_DIR)
PRODUCCION_PS1 = PROYECTO / 'operacion' / 'start_produccion.ps1'
PLANTILLA_CHAT = PROYECTO / 'operacion' / 'env_produccion_chatbot.txt'
DOMINIO = 'p8construcciones.dev'
URL = f'https://{DOMINIO}'


class FuncionesDominioTests(SimpleTestCase):

    def test_hosts_con_dominio_sin_trycloudflare(self):
        hosts, origenes = dominio.hosts_y_origenes(['', '*', 'interno.lan'], DOMINIO, False)
        self.assertEqual(hosts, ['interno.lan', '127.0.0.1', 'localhost', DOMINIO, f'www.{DOMINIO}'])
        self.assertEqual(origenes, [URL, f'https://www.{DOMINIO}'])

    def test_trycloudflare_solo_si_se_permite(self):
        hosts, origenes = dominio.hosts_y_origenes([''], DOMINIO, True)
        self.assertIn('.trycloudflare.com', hosts)
        self.assertIn('https://*.trycloudflare.com', origenes)

    def test_normaliza_el_dominio(self):
        for valor in ('p8construcciones.dev', 'https://www.P8construcciones.dev/', ' www.p8construcciones.dev '):
            self.assertEqual(dominio.dominio_publico(valor), DOMINIO)
        self.assertEqual(dominio.dominio_publico(''), '')
        for malo in ('localhost', '*.p8construcciones.dev', 'p8construcciones.dev:8765'):
            with self.assertRaises(ImproperlyConfigured):
                dominio.dominio_publico(malo)

    def test_url_publica_https_y_sin_ruta(self):
        self.assertEqual(dominio.url_publica(URL + '/'), URL)
        for mala in ('http://p8construcciones.dev', 'https://p8construcciones.dev/admin-p8'):
            with self.assertRaises(ImproperlyConfigured):
                dominio.url_publica(mala)


# Proceso aparte con los settings de producción (o del piloto). Solo la base
# cambia: SQLite en memoria (estas comprobaciones no la usan).
SCRIPT_AJUSTES = r'''
import importlib, json, os, sys, types
origen = importlib.import_module(os.environ["P8_MODULO_AJUSTES"])
ajustes = types.ModuleType("ajustes_dominio_prueba")
ajustes.__dict__.update({k: v for k, v in vars(origen).items() if k.isupper()})
ajustes.DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
sys.modules[ajustes.__name__] = ajustes
os.environ["DJANGO_SETTINGS_MODULE"] = ajustes.__name__
import django
django.setup()
from django.conf import settings
from django.test import Client
https = {"HTTP_X_FORWARDED_PROTO": "https"}

def pedir(host, ruta="/politica-privacidad/", **extra):
    r = Client().get(ruta, HTTP_HOST=host, **extra)
    return [r.status_code, r.get("Location", "")]

def post_csrf(host, origen):
    c = Client(enforce_csrf_checks=True)
    c.cookies["csrftoken"] = "a" * 32
    r = c.post("/politica-privacidad/", {"csrfmiddlewaretoken": "a" * 32}, HTTP_HOST=host,
               HTTP_ORIGIN=origen, **https)
    return r.status_code  # 405 = CSRF aceptado (la vista no admite POST); 403 = rechazado

res = {
    "hosts": settings.ALLOWED_HOSTS, "origenes": settings.CSRF_TRUSTED_ORIGINS,
    "url_publica": settings.URL_PUBLICA, "dominio": settings.DOMINIO_PUBLICO,
    "hsts": [settings.SECURE_HSTS_SECONDS, settings.SECURE_HSTS_INCLUDE_SUBDOMAINS, settings.SECURE_HSTS_PRELOAD],
    "proxy": [settings.SECURE_PROXY_SSL_HEADER, settings.USE_X_FORWARDED_HOST, settings.CHATBOT_CONFIAR_PROXY,
              settings.SESSION_COOKIE_SECURE, settings.CSRF_COOKIE_SECURE],
    "middleware0": settings.MIDDLEWARE[0],
    "get": {h: pedir(h, **https) for h in ["p8construcciones.dev", "www.p8construcciones.dev",
                                           "algo-aleatorio.trycloudflare.com", "otro.example.com"]},
    "www_ruta": pedir("www.p8construcciones.dev", "/proyectos/?categoria=educativo", **https),
    "www_http": pedir("www.p8construcciones.dev", "/proyectos/"),
    "csrf": {
        "dominio": post_csrf("p8construcciones.dev", "https://p8construcciones.dev"),
        "dominio_por_local": post_csrf("127.0.0.1", "https://p8construcciones.dev"),
        "ajeno": post_csrf("p8construcciones.dev", "https://malo.example.com"),
        "tunel_por_local": post_csrf("127.0.0.1", "https://algo-aleatorio.trycloudflare.com"),
    },
}
pagina = Client().get("/politica-privacidad/", HTTP_HOST="127.0.0.1", **https)
contenido = pagina.content.decode("utf-8")
inicio = contenido.find('property="og:image" content="')
res["og_image"] = contenido[inicio:inicio + 120] if inicio >= 0 else ""
print("RESULTADO " + json.dumps(res))
'''


class AjustesProduccionDominioTests(SimpleTestCase):

    def ejecutar(self, modulo='config.settings.production', **entorno):
        env = {k: v for k, v in os.environ.items()
               if k not in ('DOMINIO_PUBLICO', 'URL_PUBLICA', 'PERMITIR_TRYCLOUDFLARE', 'DJANGO_SECURE_HSTS_SECONDS')}
        env.update({'DJANGO_SECRET_KEY': 'clave-de-prueba-' + 'x' * 50, 'DJANGO_ALLOWED_HOSTS': '',
                    'DJANGO_CSRF_TRUSTED_ORIGINS': '', 'PYTHONIOENCODING': 'utf-8',
                    'P8_MODULO_AJUSTES': modulo, 'CHATBOT_PRECARGAR': '0', **entorno})
        r = subprocess.run([sys.executable, '-c', SCRIPT_AJUSTES], cwd=PROYECTO, env=env, capture_output=True,
                           text=True, encoding='utf-8', timeout=180)
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])
        linea = [x for x in r.stdout.splitlines() if x.startswith('RESULTADO ')][-1]
        return json.loads(linea[len('RESULTADO '):])

    def test_dominio_www_y_rechazos_sin_trycloudflare(self):
        r = self.ejecutar(DOMINIO_PUBLICO=DOMINIO, URL_PUBLICA=URL)
        self.assertEqual(r['dominio'], DOMINIO)
        self.assertEqual(r['url_publica'], URL)
        self.assertNotIn('.trycloudflare.com', r['hosts'])
        self.assertNotIn('*', r['hosts'])
        self.assertEqual(r['get']['p8construcciones.dev'], [200, ''])
        self.assertEqual(r['get']['www.p8construcciones.dev'], [301, f'{URL}/politica-privacidad/'])
        self.assertEqual(r['get']['algo-aleatorio.trycloudflare.com'][0], 400)
        self.assertEqual(r['get']['otro.example.com'][0], 400)

    def test_www_conserva_ruta_y_consulta_en_un_solo_salto(self):
        r = self.ejecutar(DOMINIO_PUBLICO=DOMINIO, URL_PUBLICA=URL)
        self.assertEqual(r['middleware0'], 'apps.core.middleware_dominio.RedirigirWwwMiddleware')
        self.assertEqual(r['www_ruta'], [301, f'{URL}/proyectos/?categoria=educativo'])
        # Sin X-Forwarded-Proto (http): directo al https del dominio, no a https://www...
        self.assertEqual(r['www_http'], [301, f'{URL}/proyectos/'])

    def test_trycloudflare_con_la_variable(self):
        r = self.ejecutar(DOMINIO_PUBLICO=DOMINIO, URL_PUBLICA=URL, PERMITIR_TRYCLOUDFLARE='1')
        self.assertEqual(r['get']['algo-aleatorio.trycloudflare.com'], [200, ''])
        self.assertEqual(r['get']['p8construcciones.dev'], [200, ''])
        self.assertEqual(r['get']['otro.example.com'][0], 400)
        self.assertEqual(r['csrf']['tunel_por_local'], 405)

    def test_csrf_con_el_origen_nuevo(self):
        r = self.ejecutar(DOMINIO_PUBLICO=DOMINIO, URL_PUBLICA=URL)
        self.assertIn(URL, r['origenes'])
        self.assertIn(f'https://www.{DOMINIO}', r['origenes'])
        self.assertNotIn('https://*.trycloudflare.com', r['origenes'])
        self.assertEqual(r['csrf']['dominio'], 405)
        self.assertEqual(r['csrf']['dominio_por_local'], 405)
        self.assertEqual(r['csrf']['ajeno'], 403)
        self.assertEqual(r['csrf']['tunel_por_local'], 403)

    def test_https_cookies_hsts_y_proxy(self):
        r = self.ejecutar(DOMINIO_PUBLICO=DOMINIO, URL_PUBLICA=URL, DJANGO_SECURE_HSTS_SECONDS='86400')
        self.assertEqual(r['hsts'], [86400, False, False])
        self.assertEqual(r['proxy'], [['HTTP_X_FORWARDED_PROTO', 'https'], False, True, True, True])
        self.assertIn(f'content="{URL}/static/', r['og_image'])  # og:image con el dominio aunque llegue por 127.0.0.1

    def test_sin_variables_no_acepta_ningun_host_publico(self):
        r = self.ejecutar()
        self.assertEqual(r['hosts'], ['127.0.0.1', 'localhost'])
        self.assertEqual(r['url_publica'], '')
        self.assertEqual(r['get']['p8construcciones.dev'][0], 400)
        self.assertEqual(r['get']['algo-aleatorio.trycloudflare.com'][0], 400)

    def test_piloto_sigue_con_el_tunel_rapido(self):
        r = self.ejecutar('config.settings.piloto', DOMINIO_PUBLICO=DOMINIO, URL_PUBLICA=URL)
        self.assertEqual(sorted(r['hosts']), ['.trycloudflare.com', '127.0.0.1', 'localhost'])
        self.assertEqual(r['url_publica'], '')
        self.assertEqual(r['dominio'], '')
        self.assertEqual(r['get']['algo-aleatorio.trycloudflare.com'], [200, ''])
        self.assertEqual(r['get']['www.p8construcciones.dev'][0], 400)
        self.assertNotEqual(r['middleware0'], 'apps.core.middleware_dominio.RedirigirWwwMiddleware')

    def test_url_publica_invalida_no_arranca(self):
        env = dict(os.environ, DJANGO_SECRET_KEY='clave-de-prueba-' + 'x' * 50, P8_MODULO_AJUSTES='config.settings.production',
                   URL_PUBLICA='http://p8construcciones.dev', PYTHONIOENCODING='utf-8')
        r = subprocess.run([sys.executable, '-c', SCRIPT_AJUSTES], cwd=PROYECTO, env=env, capture_output=True,
                           text=True, encoding='utf-8', timeout=180)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('URL_PUBLICA', r.stderr)


@override_settings(URL_PUBLICA=URL, NOTIFICACIONES_ADMIN_EMAIL='equipo@p8.test',
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class EnlacesAbsolutosTests(TestCase):

    def setUp(self):
        from apps.portal.models import ProjectInquiry
        self.admin = User.objects.create_user('admin_dominio', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.login(username='admin_dominio', password='pass12345')
        self.inquiry = ProjectInquiry.objects.create(cliente_nombre='Ana Torres', cliente_email='ana@correo.com',
                                                     cliente_telefono='3001234567', descripcion='Baño')

    def test_correo_de_cita_nueva_lleva_el_dominio(self):
        from apps.chatbot.views import ChatMessageView
        request = RequestFactory().post('/chatbot/api/mensaje/', HTTP_HOST='127.0.0.1')
        ChatMessageView()._crear_cita_y_notificar(request, self.inquiry)
        cuerpo = '\n'.join(m.body for m in mail.outbox)
        esperado = URL + reverse('admin_panel:solicitud_detalle', args=[self.inquiry.pk])
        self.assertIn(esperado, cuerpo)
        self.assertNotIn('127.0.0.1', cuerpo)

    def test_correo_de_cita_confirmada_lleva_el_dominio(self):
        from apps.agenda.models import Appointment
        cita = Appointment.objects.create(proyecto_inquiry=self.inquiry, titulo='Visita técnica', ubicacion='Popayán',
                                          cliente_nombre='Ana Torres', fecha_hora=timezone.now() + timedelta(days=5))
        self.client.post(reverse('admin_panel:cita_confirmar', args=[cita.pk]))
        cuerpo = '\n'.join(m.body for m in mail.outbox)
        self.assertIn(URL + reverse('admin_panel:cita_editar', args=[cita.pk]), cuerpo)
        self.assertNotIn('testserver', cuerpo)

    @override_settings(URL_PUBLICA='')
    def test_sin_url_publica_usa_el_host_como_antes(self):
        from apps.chatbot.views import ChatMessageView
        request = RequestFactory().post('/chatbot/api/mensaje/', HTTP_HOST='algo.trycloudflare.com', secure=True)
        with override_settings(ALLOWED_HOSTS=['algo.trycloudflare.com']):
            ChatMessageView()._crear_cita_y_notificar(request, self.inquiry)
        cuerpo = '\n'.join(m.body for m in mail.outbox)
        self.assertIn('https://algo.trycloudflare.com' + reverse('admin_panel:solicitud_detalle',
                                                                  args=[self.inquiry.pk]), cuerpo)

    @patch('apps.quotations.services.generar_pdf_cotizacion', return_value=b'%PDF-1.4 prueba')
    def test_enlace_de_la_cotizacion_por_whatsapp_lleva_el_dominio(self, _pdf):
        from decimal import Decimal
        from apps.apu.models import APU, APUItem
        from apps.quotations.models import Quotation
        apu = APU.objects.create(creado_por=self.admin, nombre_proyecto='Proyecto', cliente_nombre='Cliente',
                                 cliente_telefono='3001234567', estado=APU.Estado.COMPLETO)
        APUItem.objects.create(apu=apu, descripcion_libre='Material', tipo_snapshot='material',
                               cantidad=Decimal('1'), precio_unitario_snapshot=Decimal('100000'))
        self.client.post(f'/admin-p8/cotizaciones/generar/{apu.pk}/', {'cliente_email': 'cliente@test.com'})
        cotizacion = Quotation.objects.get(apu=apu)
        self.client.post(f'/admin-p8/cotizaciones/{cotizacion.pk}/aprobar/')
        r = self.client.get(f'/admin-p8/cotizaciones/{cotizacion.pk}/')
        enlace = URL + reverse('quotation_public_download', args=[cotizacion.public_token])
        self.assertIn(quote(enlace), r.context['whatsapp_url'])
        self.assertNotIn('testserver', r.context['whatsapp_url'])


@override_settings(CHATBOT_CONFIAR_PROXY=True, CHATBOT_LIMITE_IP_MIN=1, SEGURIDAD_LIMITES=True)
class IpRealDetrasDelTunelTests(SimpleTestCase):
    """El túnel con nombre (servicio cloudflared) corre en esta máquina: la
    petición llega desde 127.0.0.1 con Cf-Connecting-Ip, igual que el rápido.
    Si Waitress ya reescribió REMOTE_ADDR con X-Forwarded-For (proxy de
    confianza), esa es la IP del cliente."""

    def setUp(self):
        cache.clear()

    def peticion(self, **meta):
        return RequestFactory().post('/chatbot/api/mensaje/', HTTP_HOST=DOMINIO, HTTP_X_FORWARDED_PROTO='https', **meta)

    def test_ip_del_cliente_con_cloudflared_local(self):
        from apps.chatbot import limites
        r = self.peticion(REMOTE_ADDR='127.0.0.1', HTTP_CF_CONNECTING_IP='181.50.1.2',
                          HTTP_X_FORWARDED_FOR='181.50.1.2')
        self.assertEqual(limites.ip_del_cliente(r), '181.50.1.2')
        reescrita = self.peticion(REMOTE_ADDR='181.50.1.2', HTTP_CF_CONNECTING_IP='9.9.9.9')
        self.assertEqual(limites.ip_del_cliente(reescrita), '181.50.1.2')

    def test_los_limites_cuentan_por_ip_real(self):
        from apps.chatbot import limites
        uno = limites.ip_del_cliente(self.peticion(REMOTE_ADDR='127.0.0.1', HTTP_CF_CONNECTING_IP='181.50.1.2'))
        dos = limites.ip_del_cliente(self.peticion(REMOTE_ADDR='127.0.0.1', HTTP_CF_CONNECTING_IP='190.60.3.4'))
        self.assertTrue(limites.permitir_ip(uno))
        self.assertFalse(limites.permitir_ip(uno))
        self.assertTrue(limites.permitir_ip(dos), 'otro cliente detrás del mismo túnel no comparte el cupo')


@unittest.skipUnless(os.name == 'nt' and shutil.which('powershell'), 'PowerShell de Windows')
class StartProduccionTunelSecoTests(SimpleTestCase):

    def seco(self, lineas: str, codigo_esperado: int = 0) -> str:
        tmp = tempfile.mkdtemp(prefix='p8_tunel_')
        try:
            archivo = Path(tmp) / 'env_prueba.txt'
            archivo.write_text(
                'DJANGO_SECRET_KEY=clave-de-prueba-solo-para-este-proceso-' + 'x' * 30 + '\n'
                'DB_MOTOR=postgres\nDB_NOMBRE=p8_produccion\nDB_USUARIO=p8_app_prod\n'
                'DB_HOST=127.0.0.1\nDB_PUERTO=5432\n' + PLANTILLA_CHAT.read_text(encoding='utf-8') + '\n' + lineas,
                encoding='utf-8')
            # Variables de la terminal que no deben contar: solo valen las del archivo.
            env = dict(os.environ, URL_PUBLICA='https://malo.example.com', TUNEL_MODO='servicio',
                       PERMITIR_TRYCLOUDFLARE='1')
            r = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(PRODUCCION_PS1),
                                '-Seco', '-EnvPrueba', str(archivo)],
                               cwd=PROYECTO, env=env, capture_output=True, text=True, timeout=300,
                               stdin=subprocess.DEVNULL)
            salida = r.stdout + r.stderr
            if codigo_esperado == 0:
                self.assertEqual(r.returncode, 0, salida[-3000:])
            else:
                self.assertNotEqual(r.returncode, 0, salida[-3000:])
            self.assertNotIn('malo.example.com', salida)
            return salida
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_seco_con_servicio(self):
        salida = self.seco(f'DOMINIO_PUBLICO={DOMINIO}\nURL_PUBLICA={URL}\nTUNEL_MODO=servicio\n')
        self.assertIn("== Tunel: servicio de Windows 'cloudflared'", salida)
        self.assertIn("Tunel:           servicio de Windows 'cloudflared' (tunel con nombre):", salida)
        self.assertIn(f'URL publica:     {URL}', salida)
        self.assertIn(f'Panel:           {URL}/admin-p8/', salida)
        self.assertIn('se probaria tras arrancar Waitress (modo seco: sin llamada)', salida)
        self.assertIn('el servicio cloudflared sigue corriendo', salida)
        self.assertIn('MODO SECO', salida)

    def test_seco_con_tunel_rapido_como_antes(self):
        salida = self.seco(f'DOMINIO_PUBLICO={DOMINIO}\nURL_PUBLICA={URL}\nTUNEL_MODO=rapido\n')
        self.assertIn('Tunel:           rapido (*.trycloudflare.com', salida)
        self.assertIn('URL publica:     (se obtendria al arrancar el tunel)', salida)
        self.assertIn('detiene Waitress y el tunel', salida)
        self.assertNotIn('servicio de Windows', salida)

    def test_sin_tunel_modo_es_rapido(self):
        salida = self.seco('')
        self.assertIn('Tunel:           rapido', salida)

    def test_servicio_sin_dominio_no_arranca(self):
        salida = self.seco('TUNEL_MODO=servicio\n', codigo_esperado=1)
        self.assertIn('Con TUNEL_MODO=servicio, .env.produccion debe tener DOMINIO_PUBLICO', salida)

    def test_tunel_modo_invalido(self):
        salida = self.seco('TUNEL_MODO=otro\n', codigo_esperado=1)
        self.assertIn("TUNEL_MODO='otro' no es valido", salida)
