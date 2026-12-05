# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_conversaciones.py
# -----------------------------------------------------------------------------
# PRUEBAS de: último paso y resultado de la sesión, duración y origen de
# cada respuesta, búsqueda del mismo cliente (clientes.py) y la pantalla
# "Conversaciones" del panel (filtros, transcripción, privacidad).
# Correr: python manage.py test apps.chatbot.test_conversaciones
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.admin_panel.roles import ADMIN_GROUP
from apps.chatbot import clientes
from apps.chatbot.conversaciones import etiqueta_ultimo_paso
from apps.chatbot.engine import router, traza_turno
from apps.chatbot.engine.rules.conversation_manager import SesionChat
from apps.chatbot.models import ChatMessage, ChatSession
from apps.portal.models import ProjectInquiry

URL_MENSAJE = '/chatbot/api/mensaje/'
AUTORIZADA = {'autorizacion_datos_fecha': '2026-11-30T10:00:00+00:00'}


def _sesion(**kwargs) -> ChatSession:
    return ChatSession.objects.create(**kwargs)


def _envejecer(sesion: ChatSession, minutos: int) -> None:
    """updated_at es auto_now: se cambia con update() para simular inactividad."""
    ChatSession.objects.filter(pk=sesion.pk).update(updated_at=timezone.now() - timedelta(minutes=minutos))


class _Fake:
    def __init__(self, mode='intake'):
        self.mode = mode
        self.intake_state = {}


class UltimoPasoTests(TestCase):

    def test_estados_del_motor(self):
        casos = [
            ({'finalizada': True}, 'solicitud_registrada'),
            ({'conversacion_cerrada': True}, 'conversacion_cerrada'),
            ({'en_resumen': True}, 'resumen'),
            ({'en_arbol': True, 'arbol_paso': 'autorizacion_datos'}, 'arbol_autorizacion_datos'),
            ({'en_arbol': True, 'arbol_paso': None}, 'arbol_categoria'),
        ]
        for atributos, esperado in casos:
            sesion = SesionChat()
            for campo, valor in atributos.items():
                setattr(sesion, campo, valor)
            self.assertEqual(router._ultimo_paso(_Fake(), sesion), esperado)

    def test_contacto_usa_el_campo_actual(self):
        sesion = SesionChat()
        sesion.en_contacto = True
        campos = router._manager._campos_contacto_efectivos(sesion)
        sesion.indice_contacto = [c for c, _ in campos].index('celular')
        self.assertEqual(router._ultimo_paso(_Fake(), sesion), 'contacto_celular')
        sesion.indice_contacto = 999
        self.assertEqual(router._ultimo_paso(_Fake(), sesion), 'contacto')

    def test_asesor_e_inicio(self):
        self.assertEqual(router._ultimo_paso(_Fake('ai'), SesionChat()), 'asesor_ia')
        self.assertEqual(router._ultimo_paso(_Fake(), SesionChat()), 'inicio')

    def test_se_guarda_en_cada_turno(self):
        r = self.client.post(URL_MENSAJE, data=json.dumps({'message': 'quiero cotizar'}),
                             content_type='application/json')
        sesion = ChatSession.objects.get(session_id=r.json()['session_id'])
        self.assertTrue(sesion.ultimo_paso)
        self.assertNotEqual(etiqueta_ultimo_paso(sesion.ultimo_paso), 'Sin registrar')

    def test_etiquetas(self):
        self.assertEqual(etiqueta_ultimo_paso(''), 'Sin registrar')
        self.assertEqual(etiqueta_ultimo_paso('contacto_celular'), 'Datos: celular')
        self.assertEqual(etiqueta_ultimo_paso('arbol_area'), 'Cotización: medidas')
        self.assertEqual(etiqueta_ultimo_paso('asesor_ia'), 'Hablando con el asesor')


class ResultadoTests(TestCase):

    def _resultado(self, sesion):
        return ChatSession.con_resultado_actual().get(pk=sesion.pk).resultado_actual

    def test_reciente_sin_solicitud_esta_en_curso(self):
        sesion = _sesion()
        self.assertEqual(self._resultado(sesion), 'en_curso')
        self.assertEqual(sesion.resultado_actual_calculado, 'en_curso')

    @override_settings(CHATBOT_ABANDONO_MINUTOS=30)
    def test_inactiva_sin_solicitud_es_abandonada(self):
        sesion = _sesion()
        _envejecer(sesion, 31)
        self.assertEqual(self._resultado(sesion), 'abandonada')
        sesion.refresh_from_db()
        self.assertEqual(sesion.resultado_actual_calculado, 'abandonada')
        # El valor guardado no cambia: abandonada solo se calcula al leer.
        self.assertEqual(sesion.resultado, 'en_curso')

    @override_settings(CHATBOT_ABANDONO_MINUTOS=120)
    def test_el_limite_sale_del_setting(self):
        sesion = _sesion()
        _envejecer(sesion, 60)
        self.assertEqual(self._resultado(sesion), 'en_curso')

    def test_con_solicitud_nunca_es_abandonada(self):
        sesion = _sesion()
        ProjectInquiry.objects.create(session=sesion, cliente_nombre='Ana')
        _envejecer(sesion, 600)
        self.assertEqual(self._resultado(sesion), 'solicitud')


class DuracionYOrigenTests(TestCase):

    def _post(self, mensaje='hola', session_id=None):
        cuerpo = {'message': mensaje}
        if session_id:
            cuerpo['session_id'] = session_id
        return self.client.post(URL_MENSAJE, data=json.dumps(cuerpo), content_type='application/json')

    def test_respuesta_de_reglas(self):
        r = self._post('hola')
        sesion = ChatSession.objects.get(session_id=r.json()['session_id'])
        usuario, asistente = sesion.messages.order_by('pk')
        self.assertIsNone(usuario.origen)
        self.assertIsNone(usuario.duracion_ms)
        self.assertEqual(asistente.origen, 'reglas')
        self.assertIsNotNone(asistente.duracion_ms)

    def test_respuesta_del_modelo(self):
        def responde_con_modelo(session, message):
            traza_turno.marcar(traza_turno.LLM_LOCAL)
            return {'reply': 'Respuesta del modelo.', 'mode': 'ai', 'ficha_proyecto': None, 'options': None}

        with patch('apps.chatbot.views.router.handle_message', side_effect=responde_con_modelo):
            r = self._post('¿qué es el estuco?')
        self.assertEqual(r.json()['reply'], 'Respuesta del modelo.')
        asistente = ChatMessage.objects.filter(role='assistant').get()
        self.assertEqual(asistente.origen, 'llm_local')

    # El proveedor lo fija la prueba (local, con el RAG falso de abajo): con
    # LLM_PROVEEDOR=ninguno en el entorno el adaptador respondía antes de
    # consultar el RAG y la prueba fallaba sin que nada estuviera roto.
    @override_settings(LLM_PROVEEDOR='local')
    def test_el_adaptador_marca_llm_local_solo_si_responde(self):
        falso = type('RAG', (), {'consultar': lambda self, m, **kw: {'respuesta': 'Hola.'}})()
        with patch('apps.chatbot.engine.adapter._get_chatbot', return_value=falso):
            token = traza_turno.iniciar()
            router.adapter.get_response('hola')
            self.assertEqual(traza_turno.terminar(token), 'llm_local')
        with patch('apps.chatbot.engine.adapter._get_chatbot', side_effect=RuntimeError('sin Ollama')):
            token = traza_turno.iniciar()
            router.adapter.get_response('hola')
            self.assertEqual(traza_turno.terminar(token), 'reglas')

    def test_dato_rechazado_por_el_validador(self):
        sesion = _sesion(intake_state={'en_contacto': True, 'datos': dict(AUTORIZADA)})

        def rechaza(sesion_fsm, mensaje):
            sesion_fsm.reintentos_campo_actual += 1
            return {'respuesta': 'Ese número no me cuadra.', 'estado': 'contacto', 'ficha_proyecto': None}

        with patch.object(router._manager, 'procesar_mensaje', side_effect=rechaza):
            self._post('123', session_id=str(sesion.session_id))
        self.assertEqual(ChatMessage.objects.get(role='assistant').origen, 'validador')

    def test_prioridad_de_origenes(self):
        token = traza_turno.iniciar()
        traza_turno.marcar(traza_turno.VALIDADOR)
        traza_turno.marcar(traza_turno.LLM_LOCAL)
        self.assertEqual(traza_turno.terminar(token), 'llm_local')
        traza_turno.marcar(traza_turno.LLM_NUBE)  # sin traza abierta: no hace nada
        self.assertEqual(traza_turno.terminar(traza_turno.iniciar()), 'reglas')


class ClientesTests(TestCase):

    def test_solicitudes_por_celular_normalizado_o_correo(self):
        a = ProjectInquiry.objects.create(cliente_telefono='+573109876543')
        b = ProjectInquiry.objects.create(cliente_telefono='3109876543')  # creada a mano
        c = ProjectInquiry.objects.create(cliente_email='Ana@Correo.com')
        ProjectInquiry.objects.create(cliente_telefono='+573000000000')
        self.assertEqual(set(clientes.solicitudes_del_cliente('310 987 6543', None)), {a, b})
        self.assertEqual(set(clientes.solicitudes_del_cliente(None, 'ana@correo.COM')), {c})
        self.assertFalse(clientes.solicitudes_del_cliente(None, None).exists())

    def test_sesiones_solo_con_autorizacion(self):
        autorizada = _sesion(intake_state={'datos': {**AUTORIZADA, 'celular': '+573109876543'}})
        _sesion(intake_state={'datos': {'celular': '+573109876543'}})  # sin autorizar
        con_correo = _sesion(intake_state={'datos': {**AUTORIZADA, 'email': 'ana@correo.com'}})
        self.assertEqual(clientes.sesiones_del_cliente('3109876543', None), [autorizada])
        self.assertEqual(clientes.sesiones_del_cliente(None, 'ANA@correo.com'), [con_correo])

    def test_contacto_de_sesion(self):
        sin_autorizar = _sesion(intake_state={'datos': {'celular': '+573109876543'}})
        self.assertEqual(clientes.contacto_de_sesion(sin_autorizar), ('', ''))
        autorizada = _sesion(intake_state={'datos': {**AUTORIZADA, 'celular': '+573109876543',
                                                     'email': 'ana@correo.com'}})
        self.assertEqual(clientes.contacto_de_sesion(autorizada), ('+573109876543', 'ana@correo.com'))
        con_solicitud = _sesion()
        ProjectInquiry.objects.create(session=con_solicitud, cliente_telefono='3001112233',
                                      cliente_email='Pedro@correo.com')
        self.assertEqual(clientes.contacto_de_sesion(con_solicitud), ('+573001112233', 'pedro@correo.com'))

    def test_interacciones_sin_la_actual_ni_duplicados(self):
        actual = _sesion(intake_state={'datos': {**AUTORIZADA, 'celular': '+573109876543'}})
        otra = _sesion(intake_state={'datos': {**AUTORIZADA, 'celular': '+573109876543'}})
        con_solicitud = _sesion(intake_state={'datos': {**AUTORIZADA, 'celular': '+573109876543'}})
        solicitud = ProjectInquiry.objects.create(session=con_solicitud, cliente_telefono='+573109876543')
        r = clientes.interacciones_del_cliente('+573109876543', None, excluir_sesion=actual)
        self.assertEqual(r.solicitudes, [solicitud])
        self.assertEqual(r.sesiones, [otra])
        self.assertEqual(r.total, 2)


class PanelConversacionesTests(TestCase):

    def setUp(self):
        self.admin = User.objects.create_user('admin_conv', password='pass12345')
        self.admin.groups.add(Group.objects.get(name=ADMIN_GROUP))
        self.client.login(username='admin_conv', password='pass12345')

    def test_exige_el_rol_del_panel(self):
        self.client.logout()
        r = self.client.get('/admin-p8/conversaciones/')
        self.assertEqual(r.status_code, 302)
        User.objects.create_user('sin_rol', password='pass12345')
        self.client.login(username='sin_rol', password='pass12345')
        self.assertEqual(self.client.get('/admin-p8/conversaciones/').status_code, 403)
        sesion = _sesion()
        self.assertEqual(self.client.get(f'/admin-p8/conversaciones/{sesion.pk}/').status_code, 403)
        # El Trabajador experto tampoco ve Conversaciones; el Asesor sí (v2.4).
        for nombre, grupo, esperado in (('experto_conv', 'Trabajador experto', 403), ('asesor_conv', 'Asesor', 200)):
            usuario = User.objects.create_user(nombre, password='pass12345')
            usuario.groups.add(Group.objects.get(name=grupo))
            self.client.force_login(usuario)
            self.assertEqual(self.client.get('/admin-p8/conversaciones/').status_code, esperado, grupo)

    def test_menu_y_listado(self):
        _sesion(nivel='Curioso', ultimo_paso='asesor_ia')
        r = self.client.get('/admin-p8/conversaciones/')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Conversaciones del chatbot')
        self.assertContains(r, 'Hablando con el asesor')
        self.assertTrue(any(i['key'] == 'conversaciones' and i['active'] for i in r.context['nav_items']))

    def test_filtros(self):
        en_curso = _sesion(nivel='Prioritario', ultimo_paso='contacto_celular')
        abandonada = _sesion(nivel='Curioso', ultimo_paso='asesor_ia')
        _envejecer(abandonada, 600)
        con_solicitud = _sesion(ultimo_paso='solicitud_registrada', resultado='solicitud')
        ProjectInquiry.objects.create(session=con_solicitud, cliente_nombre='Lucía Mesa')
        ChatMessage.objects.create(session=abandonada, role='user', content='quiero un techo en drywall')
        vieja = _sesion()
        ChatSession.objects.filter(pk=vieja.pk).update(created_at=timezone.now() - timedelta(days=40))

        def ids(query):
            r = self.client.get('/admin-p8/conversaciones/?' + query)
            return {c.pk for c in r.context['conversaciones']}

        # `vieja` empezó hace 40 días pero tuvo actividad reciente: en curso.
        self.assertEqual(ids('resultado=abandonada'), {abandonada.pk})
        self.assertEqual(ids('resultado=en_curso'), {en_curso.pk, vieja.pk})
        self.assertEqual(ids('resultado=solicitud'), {con_solicitud.pk})
        self.assertEqual(ids('nivel=Prioritario'), {en_curso.pk})
        self.assertEqual(ids('paso=contacto_celular'), {en_curso.pk})
        self.assertEqual(ids('q=drywall'), {abandonada.pk})
        self.assertEqual(ids('q=lucía'), {con_solicitud.pk})
        hoy = timezone.localdate().isoformat()
        self.assertNotIn(vieja.pk, ids(f'desde={hoy}'))
        self.assertEqual(ids(f'hasta={(timezone.localdate() - timedelta(days=30)).isoformat()}'), {vieja.pk})
        # Fechas inválidas se ignoran en vez de dar error.
        self.assertEqual(ids('desde=no-es-fecha'), {en_curso.pk, abandonada.pk, con_solicitud.pk, vieja.pk})

    def test_paginacion_conserva_filtros(self):
        for _ in range(26):
            _sesion(nivel='Curioso')
        r = self.client.get('/admin-p8/conversaciones/?nivel=Curioso')
        self.assertTrue(r.context['is_paginated'])
        self.assertContains(r, '?nivel=Curioso&page=2')
        r = self.client.get('/admin-p8/conversaciones/?nivel=Curioso&page=2')
        self.assertEqual(len(r.context['conversaciones']), 1)

    def test_detalle_oculta_contacto_sin_autorizacion(self):
        sesion = _sesion()
        # Mensaje guardado completo (p. ej. de antes del ocultamiento al guardar).
        ChatMessage.objects.create(session=sesion, role='user', content='mi número es 3109876543 y ana@correo.com')
        r = self.client.get(f'/admin-p8/conversaciones/{sesion.pk}/')
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, '3109876543')
        self.assertNotContains(r, 'ana@correo.com')
        self.assertContains(r, 'no autorizó el tratamiento de sus datos')

    def test_detalle_con_autorizacion_muestra_lo_que_vio_el_cliente(self):
        sesion = _sesion(intake_state={'datos': {**AUTORIZADA, 'celular': '+573109876543'}})
        ChatMessage.objects.create(session=sesion, role='user', content='3109876543')
        ChatMessage.objects.create(session=sesion, role='user', content='__acepto_datos__', display_content='Acepto')
        ChatMessage.objects.create(session=sesion, role='assistant', content='Gracias.', origen='reglas', duracion_ms=12)
        r = self.client.get(f'/admin-p8/conversaciones/{sesion.pk}/')
        self.assertContains(r, '3109876543')
        self.assertContains(r, 'Acepto')
        self.assertNotContains(r, '__acepto_datos__')
        self.assertContains(r, '12 ms')

    def test_detalle_enlaza_solicitud_y_otras_interacciones(self):
        sesion = _sesion(intake_state={'datos': {**AUTORIZADA, 'celular': '+573109876543'}})
        solicitud = ProjectInquiry.objects.create(session=sesion, cliente_nombre='Ana Torres',
                                                  cliente_telefono='+573109876543')
        anterior = ProjectInquiry.objects.create(cliente_nombre='Ana T.', cliente_telefono='3109876543')
        otra = _sesion(intake_state={'datos': {**AUTORIZADA, 'celular': '+573109876543'}})
        ajena = _sesion(intake_state={'datos': {'celular': '+573109876543'}})  # sin autorizar
        r = self.client.get(f'/admin-p8/conversaciones/{sesion.pk}/')
        self.assertContains(r, f'/admin-p8/solicitudes/{solicitud.pk}/')
        self.assertContains(r, f'/admin-p8/solicitudes/{anterior.pk}/')
        self.assertContains(r, f'/admin-p8/conversaciones/{otra.pk}/')
        self.assertNotContains(r, f'/admin-p8/conversaciones/{ajena.pk}/')

    def test_detalle_sin_contacto(self):
        sesion = _sesion()
        r = self.client.get(f'/admin-p8/conversaciones/{sesion.pk}/')
        self.assertContains(r, 'no se puede relacionar con otras interacciones')
        self.assertEqual(self.client.get('/admin-p8/conversaciones/999999/').status_code, 404)
