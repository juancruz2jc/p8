# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_limites.py
# -----------------------------------------------------------------------------
# PRUEBAS de la protección del chat: 429 por sesión y por IP, largo máximo,
# tope de mensajes por conversación, IP detrás de Cloudflare, LOGGING de
# producción con el filtro de datos de contacto y el widget (chat.js) ante
# un 429 (con Node, si está instalado).
# Correr: python manage.py test apps.chatbot.test_limites
# =============================================================================
import importlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from apps.chatbot import limites
from apps.chatbot.models import ChatSession

URL = '/chatbot/api/mensaje/'


class _Api(TestCase):

    def setUp(self):
        cache.clear()
        # Sin modelo real: lo que llegue al RAG responde al instante.
        rag = patch('apps.chatbot.engine.adapter.get_response', return_value='respuesta de prueba')
        rag.start()
        self.addCleanup(rag.stop)

    def enviar(self, mensaje, session_id='', **extra):
        return self.client.post(URL, data=json.dumps({'message': mensaje, 'session_id': session_id}),
                                content_type='application/json', **extra)


class LimitesDeMensajesTests(_Api):

    @override_settings(CHATBOT_LIMITE_SESION_MIN=2, CHATBOT_LIMITE_IP_MIN=100)
    def test_limite_por_sesion_responde_429_amable(self):
        session_id = self.enviar('hola').json()['session_id']
        self.assertEqual(self.enviar('hola', session_id).status_code, 200)
        self.assertEqual(self.enviar('hola', session_id).status_code, 200)
        r = self.enviar('hola', session_id)
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r['Retry-After'], '60')
        self.assertEqual(r.json()['reply'], limites.MENSAJE_DEMASIADOS)
        self.assertEqual(r.json()['error'], limites.MENSAJE_DEMASIADOS)
        # Otra conversación sigue funcionando.
        self.assertEqual(self.enviar('hola').status_code, 200)

    @override_settings(CHATBOT_LIMITE_SESION_MIN=100, CHATBOT_LIMITE_IP_MIN=3)
    def test_limite_por_ip_en_los_tres_endpoints(self):
        self.client.post('/chatbot/api/sesion/nueva/')
        self.client.get('/chatbot/api/estado/')
        self.assertEqual(self.enviar('hola').status_code, 200)
        self.assertEqual(self.enviar('hola').status_code, 429)
        self.assertEqual(self.client.post('/chatbot/api/sesion/nueva/').status_code, 429)
        self.assertEqual(self.client.get('/chatbot/api/estado/').status_code, 429)
        otra_ip = self.enviar('hola', REMOTE_ADDR='10.0.0.9')
        self.assertEqual(otra_ip.status_code, 200)

    @override_settings(CHATBOT_MENSAJE_MAX=20)
    def test_mensaje_muy_largo_400_con_texto(self):
        self.assertEqual(self.enviar('a' * 20).status_code, 200)
        r = self.enviar('a' * 21)
        self.assertEqual(r.status_code, 400)
        self.assertIn('máximo 20 caracteres', r.json()['reply'])
        self.assertEqual(self.enviar('').json(), {'error': 'Mensaje vacío'})

    def test_por_defecto_1000_caracteres(self):
        self.assertEqual(settings.CHATBOT_MENSAJE_MAX, 1000)
        self.assertEqual(self.enviar('b' * 1001).status_code, 400)

    @override_settings(CHATBOT_MENSAJES_MAX_SESION=2)
    def test_tope_de_mensajes_por_conversacion(self):
        session_id = self.enviar('hola').json()['session_id']
        self.assertEqual(self.enviar('hola', session_id).status_code, 200)
        r = self.enviar('hola', session_id)
        self.assertEqual(r.status_code, 429)
        # N52 (2b): con SEGURIDAD_LIMITES, WhatsApp o «Hablar con una persona».
        self.assertEqual(r.json()['reply'], limites.MENSAJE_TOPE_CONVERSACION)
        self.assertTrue(r.json()['options'])
        sesion = ChatSession.objects.get(session_id=session_id)
        self.assertEqual(sesion.messages.filter(role='user').count(), 2, 'el rechazado no se guarda')

    def test_valores_por_defecto(self):
        from config.settings import base
        self.assertEqual((base.CHATBOT_LIMITE_SESION_MIN, base.CHATBOT_LIMITE_IP_MIN,
                          base.CHATBOT_MENSAJES_MAX_SESION, base.CHATBOT_CONFIAR_PROXY), (20, 150, 200, False))


class IpDelClienteTests(SimpleTestCase):

    def peticion(self, REMOTE_ADDR='10.1.1.1', **meta):
        return RequestFactory().post('/', REMOTE_ADDR=REMOTE_ADDR, **meta)

    @override_settings(CHATBOT_CONFIAR_PROXY=False)
    def test_sin_proxy_ignora_las_cabeceras(self):
        r = self.peticion(HTTP_CF_CONNECTING_IP='1.2.3.4', HTTP_X_FORWARDED_FOR='5.6.7.8')
        self.assertEqual(limites.ip_del_cliente(r), '10.1.1.1')

    @override_settings(CHATBOT_CONFIAR_PROXY=True)
    def test_con_proxy_cloudflare_y_luego_x_forwarded_for(self):
        # N52 (2c): las cabeceras solo valen si la petición llega del túnel local.
        tunel = {'REMOTE_ADDR': '127.0.0.1'}
        self.assertEqual(limites.ip_del_cliente(self.peticion(HTTP_CF_CONNECTING_IP='1.2.3.4',
                                                              HTTP_X_FORWARDED_FOR='5.6.7.8', **tunel)), '1.2.3.4')
        self.assertEqual(limites.ip_del_cliente(self.peticion(HTTP_X_FORWARDED_FOR='5.6.7.8, 9.9.9.9', **tunel)),
                         '5.6.7.8')
        self.assertEqual(limites.ip_del_cliente(self.peticion()), '10.1.1.1')
        self.assertEqual(limites.ip_del_cliente(self.peticion(HTTP_CF_CONNECTING_IP='no-es-ip', **tunel)), '127.0.0.1')
        self.assertEqual(limites.ip_del_cliente(self.peticion(HTTP_CF_CONNECTING_IP='1.2.3.4')), '10.1.1.1')
        self.assertEqual(limites.ip_del_cliente(self.peticion(HTTP_CF_CONNECTING_IP='2001:db8::1', **tunel)),
                         '2001:db8::1')


class ProxyEnLaSesionTests(_Api):

    @override_settings(CHATBOT_CONFIAR_PROXY=True)
    def test_la_sesion_guarda_la_ip_de_cloudflare(self):
        session_id = self.enviar('hola', HTTP_CF_CONNECTING_IP='190.1.2.3').json()['session_id']
        self.assertEqual(ChatSession.objects.get(session_id=session_id).client_ip, '190.1.2.3')

    def test_sin_proxy_una_cabecera_inventada_no_llega_a_la_base(self):
        session_id = self.enviar('hola', HTTP_X_FORWARDED_FOR='<script>').json()['session_id']
        self.assertEqual(ChatSession.objects.get(session_id=session_id).client_ip, '127.0.0.1')


class ConfiguracionDeProduccionTests(SimpleTestCase):

    def test_logging_de_produccion_enmascara_datos_de_contacto(self):
        sys.modules.pop('config.settings.production', None)
        with patch.dict(os.environ, {'DJANGO_SECRET_KEY': 'clave-solo-para-la-prueba'}):
            produccion = importlib.import_module('config.settings.production')
        sys.modules.pop('config.settings.production', None)
        logging = produccion.LOGGING
        self.assertEqual(logging['filters']['sin_datos_contacto']['()'],
                         'apps.chatbot.privacidad.FiltroDatosContacto')
        for nombre, handler in logging['handlers'].items():
            self.assertIn('sin_datos_contacto', handler.get('filters', []), nombre)
        self.assertTrue(produccion.CHATBOT_CONFIAR_PROXY)
        # El filtro de verdad enmascara.
        from apps.chatbot.privacidad import FiltroDatosContacto
        import logging as py_logging
        registro = py_logging.LogRecord('apps', py_logging.WARNING, '', 0, 'cliente %s escribió',
                                        ('3109876543',), None)
        FiltroDatosContacto().filter(registro)
        self.assertNotIn('3109876543', registro.getMessage())


NODE = shutil.which('node')
# Carga static/js/chat.js en Node con un DOM mínimo de mentira (cualquier
# propiedad existe) y simula un fetch que responde 429: el widget debe
# mostrar el texto del servidor y dejar el campo de texto usable.
SCRIPT_NODE = r"""
const fs = require('fs'); const vm = require('vm');
function stub() {
  const f = function () { return stub(); };
  return new Proxy(f, { get: (t, k) => {
      if (k === Symbol.toPrimitive) return () => '';
      if (k === 'then') return undefined;
      if (!(k in t)) t[k] = stub();
      return t[k]; },
    set: (t, k, v) => { t[k] = v; return true; } });
}
const input = stub(); input.readOnly = false; input.value = '';
const sendBtn = stub(); sendBtn.disabled = false;
const documento = stub();
documento.getElementById = (id) => id === 'chat-input' ? input : (id === 'chat-send-btn' ? sendBtn : null);
documento.activeElement = null;
const burbujas = [];
const ctx = { console, setTimeout, clearTimeout, AbortController, JSON, Promise, Error, Object, Array, String,
  document: documento, window: stub(), sessionStorage: stub(), localStorage: stub(), navigator: stub(),
  fetch: async () => ({ ok: false, status: Number(process.argv[2]),
                        json: async () => JSON.parse(process.argv[3]) }) };
ctx.window.matchMedia = () => ({ matches: false, addEventListener() {} });
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);
ctx.addBubble = (rol, texto) => burbujas.push([rol, texto]);
ctx.showTyping = () => {}; ctx.removeTyping = () => {}; ctx.clearOptionButtons = () => {};
ctx.esCompacto = () => true; ctx.saveSession = () => {};
vm.runInContext('sendChatMessage("hola")', ctx).then(() => {
  console.log(JSON.stringify({ burbujas, readOnly: input.readOnly, disabled: sendBtn.disabled,
                               enviando: vm.runInContext('chatState.enviando', ctx) }));
}).catch((e) => { console.log(JSON.stringify({ error: String(e) })); process.exit(1); });
"""


@skipUnless(NODE, 'Node no está instalado')
class WidgetAnte429Tests(SimpleTestCase):

    def correr(self, status: int, cuerpo: dict) -> dict:
        chat_js = Path(settings.BASE_DIR) / 'static' / 'js' / 'chat.js'
        salida = subprocess.run([NODE, '-e', SCRIPT_NODE, str(chat_js), str(status), json.dumps(cuerpo)],
                                capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(salida.returncode, 0, salida.stdout + salida.stderr)
        return json.loads(salida.stdout.strip().splitlines()[-1])

    def test_429_muestra_el_texto_y_deja_el_chat_usable(self):
        r = self.correr(429, {'error': limites.MENSAJE_DEMASIADOS, 'reply': limites.MENSAJE_DEMASIADOS})
        self.assertEqual(r['burbujas'], [['user', 'hola'], ['bot', limites.MENSAJE_DEMASIADOS]])
        self.assertEqual((r['readOnly'], r['disabled'], r['enviando']), (False, False, False))

    def test_400_por_mensaje_largo_muestra_el_texto(self):
        texto = 'Tu mensaje es muy largo (máximo 1000 caracteres). Escríbelo más corto o en varias partes.'
        r = self.correr(400, {'error': texto, 'reply': texto})
        self.assertEqual(r['burbujas'][-1], ['bot', texto])

    def test_429_sin_cuerpo_legible_muestra_el_aviso_generico(self):
        r = self.correr(429, None)
        self.assertEqual(r['burbujas'][-1][0], 'bot')
        self.assertIn('no está disponible', r['burbujas'][-1][1])
        self.assertFalse(r['enviando'])
