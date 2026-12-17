# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_api.py
# -----------------------------------------------------------------------------
# PRUEBAS de: API JSON del chat (contrato reply/options/selector).
# Correr: python manage.py test apps.chatbot.test_api
# (las marcadas pytest: python -m pytest apps/chatbot/test_api.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
"""
Contrato HTTP de los tres endpoints JSON del chatbot (SRS v3.0 §3.1.4,
RNF-SEG-03) y su documentación OpenAPI (§3.4). Las vistas son APIView de
DRF, pero la respuesta debe ser la misma que cuando eran vistas de Django:
`chat.js` y Botium (`$.reply`) no cambian.
"""

import json
import os
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.test import Client, TestCase
from drf_spectacular.generators import SchemaGenerator

from apps.admin_panel.roles import ADMIN_GROUP
from apps.agenda.disponibilidad import AgendaChatbot
from apps.chatbot.models import ChatSession
from apps.chatbot.serializers import (
    EstadoRespuestaSerializer, MensajeRespuestaSerializer, SelectorFranjasSerializer,
)

URL_MENSAJE = '/chatbot/api/mensaje/'
URL_ESTADO = '/chatbot/api/estado/'
URL_SESION_NUEVA = '/chatbot/api/sesion/nueva/'
CLAVES_MENSAJE = {'reply', 'session_id', 'mode', 'options', 'selector'}
CLAVES_ESTADO = {'session_id', 'mode', 'history', 'options', 'selector'}
# N50: una sesión que existe trae además si ya respondió la encuesta.
CLAVES_ESTADO_SESION = CLAVES_ESTADO | {'encuesta_respondida'}


@patch('apps.chatbot.engine.router.adapter.get_response', return_value='Respuesta simulada del asesor.')
class MensajeContratoTests(TestCase):

    def _post(self, cuerpo, client=None, **extra):
        datos = cuerpo if isinstance(cuerpo, (str, bytes)) else json.dumps(cuerpo)
        return (client or self.client).post(URL_MENSAJE, data=datos, content_type='application/json', **extra)

    def test_responde_200_con_exactamente_las_cinco_claves(self, _llm):
        r = self._post({'message': 'hola'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'application/json')
        datos = r.json()
        self.assertEqual(set(datos), CLAVES_MENSAJE)
        self.assertTrue(MensajeRespuestaSerializer(data=datos).is_valid())

    def test_respuesta_del_asesor_ia_no_depende_de_ollama(self, llm):
        r = self._post({'message': '¿qué diferencia hay entre estuco y pintura?'})
        datos = r.json()
        self.assertEqual(set(datos), CLAVES_MENSAJE)
        if datos['mode'] == 'ai':
            llm.assert_called()
            self.assertIn('Respuesta simulada del asesor.', datos['reply'])
        self.assertIsNone(datos['selector'])

    def test_session_id_vacio_como_lo_manda_botium_abre_sesion(self, _llm):
        r = self._post({'message': 'hola', 'session_id': ''})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(ChatSession.objects.filter(session_id=r.json()['session_id']).exists())

    def test_reutiliza_la_sesion_recibida(self, _llm):
        primero = self._post({'message': 'hola'}).json()['session_id']
        segundo = self._post({'message': 'hola', 'session_id': primero}).json()['session_id']
        self.assertEqual(primero, segundo)

    def test_json_invalido_responde_400_con_error(self, _llm):
        for cuerpo in ('{no es json', '', '[]', '"hola"'):
            with self.subTest(cuerpo=cuerpo):
                r = self._post(cuerpo)
                self.assertEqual(r.status_code, 400)
                self.assertEqual(r.json(), {'error': 'JSON inválido'})

    def test_mensaje_vacio_o_que_no_es_texto_responde_400_con_error(self, _llm):
        for cuerpo in ({}, {'message': ''}, {'message': '   '}, {'message': None}, {'message': 5}):
            with self.subTest(cuerpo=cuerpo):
                r = self._post(cuerpo)
                self.assertEqual(r.status_code, 400)
                self.assertEqual(r.json(), {'error': 'Mensaje vacío'})

    def test_display_o_session_id_que_no_son_texto_se_ignoran(self, _llm):
        r = self._post({'message': 'hola', 'display': 5, 'session_id': ['x']})
        self.assertEqual(r.status_code, 200)

    def test_sin_content_type_json_sigue_funcionando(self, _llm):
        # N52 (4): solo JSON (415 con otro tipo); con SEGURIDAD_LIMITES=0, como antes.
        r = self.client.post(URL_MENSAJE, data=json.dumps({'message': 'hola'}), content_type='text/plain')
        self.assertEqual(r.status_code, 415)
        with patch.dict(os.environ, {'SEGURIDAD_LIMITES': '0'}):
            r = self.client.post(URL_MENSAJE, data=json.dumps({'message': 'hola'}), content_type='text/plain')
        self.assertEqual(r.status_code, 200)

    def test_accept_html_no_da_406(self, _llm):
        r = self._post({'message': 'hola'}, HTTP_ACCEPT='text/html')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'application/json')


class EstadoYSesionNuevaContratoTests(TestCase):

    def test_estado_sin_session_id_devuelve_estado_vacio(self):
        r = self.client.get(URL_ESTADO)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {'session_id': None, 'mode': 'intake', 'history': [], 'options': None, 'selector': None})

    def test_estado_de_sesion_invalida_o_inexistente_da_404_generico(self):
        # N57: antes 200 con estado vacío; ahora 404 con el mismo cuerpo en
        # los dos casos (no dice si el formato era malo o si no existe).
        for valor in ('no-es-un-uuid', '00000000-0000-4000-8000-000000000000'):
            with self.subTest(valor=valor):
                r = self.client.get(URL_ESTADO, {'session_id': valor})
                self.assertEqual(r.status_code, 404)
                self.assertEqual(r.json(), {'error': 'No encontrado.'})

    def test_estado_de_una_sesion_con_historial_mantiene_sus_claves(self):
        session_id = self.client.post(URL_MENSAJE, data=json.dumps({'message': 'hola'}),
                                      content_type='application/json').json()['session_id']
        datos = self.client.get(URL_ESTADO, {'session_id': session_id}).json()
        self.assertEqual(set(datos), CLAVES_ESTADO_SESION)
        self.assertEqual(datos['session_id'], session_id)
        self.assertEqual(set(datos['history'][0]), {'role', 'content'})
        self.assertTrue(EstadoRespuestaSerializer(data=datos).is_valid())

    def test_sesion_nueva_sin_cuerpo_devuelve_session_id(self):
        # chat.js hace `fetch(NEW_SESSION_URL, {method: 'POST'})`, sin cuerpo ni Content-Type.
        r = self.client.generic('POST', URL_SESION_NUEVA)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(set(r.json()), {'session_id'})
        self.assertTrue(ChatSession.objects.filter(session_id=r.json()['session_id']).exists())

    def test_selector_real_de_la_agenda_cumple_el_serializer(self):
        selector = AgendaChatbot().selector()
        self.assertIsNotNone(selector)
        self.assertTrue(SelectorFranjasSerializer(data=selector).is_valid())


@patch('apps.chatbot.engine.router.adapter.get_response', return_value='Respuesta simulada del asesor.')
class ExencionCSRFTests(TestCase):
    """RNF-SEG-03: los dos POST del chat no exigen token CSRF, ni siquiera
    con una sesión del panel abierta en el mismo navegador."""

    def _clientes(self):
        anonimo = Client(enforce_csrf_checks=True)
        admin = User.objects.create_user('admin_csrf', password='pass12345')
        admin.groups.add(Group.objects.get(name=ADMIN_GROUP))
        con_panel = Client(enforce_csrf_checks=True)
        con_panel.force_login(admin)
        return {'anónimo': anonimo, 'con sesión del panel': con_panel}

    def test_post_sin_token_funciona_en_los_dos_endpoints_exentos(self, _llm):
        for nombre, client in self._clientes().items():
            with self.subTest(cliente=nombre):
                r = client.post(URL_MENSAJE, data=json.dumps({'message': 'hola'}), content_type='application/json')
                self.assertEqual(r.status_code, 200)
                self.assertEqual(client.post(URL_SESION_NUEVA).status_code, 200)

    def test_el_resto_del_sitio_mantiene_csrf(self, _llm):
        client = Client(enforce_csrf_checks=True)
        r = client.post('/admin-p8/login/', {'username': 'x', 'password': 'y'})
        self.assertEqual(r.status_code, 403)


class EsquemaOpenAPITests(TestCase):

    def test_el_esquema_documenta_exactamente_los_tres_endpoints_del_chatbot(self):
        esquema = SchemaGenerator().get_schema(request=None, public=True)
        self.assertEqual(set(esquema['paths']), {URL_MENSAJE, URL_ESTADO, URL_SESION_NUEVA})
        self.assertEqual(set(esquema['paths'][URL_MENSAJE]), {'post'})
        self.assertEqual(set(esquema['paths'][URL_ESTADO]), {'get'})
        self.assertEqual(set(esquema['paths'][URL_SESION_NUEVA]), {'post'})
        for ruta in esquema['paths'].values():
            for operacion in ruta.values():
                self.assertEqual(operacion['tags'], ['Chatbot'])

    def test_opciones_y_selector_son_componentes_con_nombre_y_nulables(self):
        esquema = SchemaGenerator().get_schema(request=None, public=True)
        componentes = esquema['components']['schemas']
        for nombre in ('OpcionChat', 'SelectorFranjas', 'GrupoSelector', 'FranjaSelector', 'Error'):
            self.assertIn(nombre, componentes)
        respuesta = componentes['MensajeRespuesta']['properties']
        self.assertTrue(respuesta['options']['nullable'])
        self.assertTrue(respuesta['selector']['nullable'])
        errores = esquema['paths'][URL_MENSAJE]['post']['responses']
        self.assertIn('400', errores)
