# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_estado_n57.py
# -----------------------------------------------------------------------------
# N57 Fase 1 d): GET /chatbot/api/estado/.
# - session_id: UUID v4 de 36 caracteres (ChatSession.session_id).
# - Formato inválido o inexistente: 404 con el mismo cuerpo genérico.
# - Más de SEGURIDAD_ESTADO_FALLIDOS_MIN fallos por minuto por IP: 429,
#   también para un session_id válido; otra IP no se ve afectada.
# - Con SEGURIDAD_LIMITES=0 no hay tope (como los demás SEGURIDAD_*).
# - El widget (chat.js) trata el 404 como sesión desconocida y arranca de cero.
# Probar: python manage.py test apps.chatbot.test_estado_n57
# =============================================================================
import json
import os
import re
import uuid
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.core.cache import cache
from django.test import TestCase, override_settings

from apps.chatbot.models import ChatSession

URL_ESTADO = '/chatbot/api/estado/'
URL_NUEVA = '/chatbot/api/sesion/nueva/'
CUERPO_404 = {'error': 'No encontrado.'}


class EstadoSessionIdTests(TestCase):

    def setUp(self):
        cache.clear()

    def test_session_id_es_uuid4_de_36_caracteres(self):
        sid = self.client.post(URL_NUEVA).json()['session_id']
        self.assertEqual(len(sid), 36)
        self.assertEqual(uuid.UUID(sid).version, 4)
        self.assertEqual(str(ChatSession.objects.get().session_id), sid)

    def test_valida_responde_200_con_su_historial(self):
        sid = self.client.post(URL_NUEVA).json()['session_id']
        r = self.client.get(URL_ESTADO, {'session_id': sid})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['session_id'], sid)

    def test_formatos_invalidos_e_inexistente_dan_el_mismo_404(self):
        valores = ['x', 'no-es-un-uuid', "1' OR '1'='1", 'a' * 500,
                   '{12345678-1234-4123-8123-123456789abc}',      # uuid.UUID lo aceptaría
                   '123456781234412381231234567890ab',            # sin guiones
                   'urn:uuid:12345678-1234-4123-8123-123456789abc',
                   str(uuid.uuid4())]                             # bien formado, no existe
        for valor in valores:
            with self.subTest(valor=valor[:40]):
                r = self.client.get(URL_ESTADO, {'session_id': valor})
                self.assertEqual(r.status_code, 404)
                self.assertEqual(r.json(), CUERPO_404)
                self.assertEqual(r['Content-Type'], 'application/json')

    def test_sin_session_id_sigue_respondiendo_estado_vacio(self):
        r = self.client.get(URL_ESTADO)
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.json()['session_id'])

    @override_settings(SEGURIDAD_ESTADO_FALLIDOS_MIN=3)
    def test_demasiados_fallos_por_ip_dan_429_y_no_afectan_a_otra_ip(self):
        sid = self.client.post(URL_NUEVA).json()['session_id']
        for _ in range(3):
            self.assertEqual(self.client.get(URL_ESTADO, {'session_id': str(uuid.uuid4())}).status_code, 404)
        r = self.client.get(URL_ESTADO, {'session_id': str(uuid.uuid4())})
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r['Retry-After'], '60')
        # Bloqueada la IP, tampoco consulta una sesión válida en esa ventana.
        self.assertEqual(self.client.get(URL_ESTADO, {'session_id': sid}).status_code, 429)
        otra = self.client.get(URL_ESTADO, {'session_id': sid}, REMOTE_ADDR='10.9.9.9')
        self.assertEqual(otra.status_code, 200)

    @override_settings(SEGURIDAD_ESTADO_FALLIDOS_MIN=3)
    def test_las_consultas_validas_no_cuentan_como_fallos(self):
        sid = self.client.post(URL_NUEVA).json()['session_id']
        for _ in range(10):
            self.assertEqual(self.client.get(URL_ESTADO, {'session_id': sid}).status_code, 200)

    @override_settings(SEGURIDAD_ESTADO_FALLIDOS_MIN=2)
    def test_sin_el_interruptor_de_n52_no_hay_tope_de_fallos(self):
        with patch.dict(os.environ, {'SEGURIDAD_LIMITES': '0'}):
            for _ in range(6):
                self.assertEqual(self.client.get(URL_ESTADO, {'session_id': 'x'}).status_code, 404)

    def test_el_esquema_documenta_404_y_429(self):
        from drf_spectacular.generators import SchemaGenerator
        esquema = SchemaGenerator().get_schema(request=None, public=True)
        respuestas = esquema['paths'][URL_ESTADO]['get']['responses']
        self.assertIn('404', respuestas)
        self.assertIn('429', respuestas)


class WidgetTrata404ComoSesionDesconocidaTests(TestCase):
    """chat.js: un 404 de /api/estado/ arranca de cero (como el antiguo 200
    con session_id null) en vez de quedarse con la sesión muerta."""

    def test_chat_js_maneja_el_404(self):
        js = (Path(settings.BASE_DIR) / 'static' / 'js' / 'chat.js').read_text(encoding='utf-8')
        bloque = js[js.index('fetch(`${CHAT_STATE_URL}'):]
        bloque = bloque[:bloque.index('renderTurnControls')]
        self.assertRegex(bloque, re.compile(r"!resp\.ok && resp\.status !== 404"))
        self.assertIn('resp.status === 404 ? {} : await resp.json()', bloque)
        self.assertIn('chatState.sessionId = null;', bloque)
