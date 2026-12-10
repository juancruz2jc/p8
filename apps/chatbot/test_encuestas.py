# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_encuestas.py
# -----------------------------------------------------------------------------
# PRUEBAS de N50 (encuesta de satisfacción), sin red ni modelo:
# - Modelo: una por sesión, calificación 1–10 en la base.
# - Endpoint POST /chatbot/api/encuesta/: válidos, fuera de rango, opción
#   inválida, observaciones largas, cuerpo grande, duplicados, sin CSRF,
#   momento no ofrecido, sesión inexistente, límite de frecuencia.
# - Cuándo se ofrece (encuestas.oferta_del_turno) con estados armados a mano.
# - Panel /admin-p8/encuestas/ (permisos, cifras, filtro) y el CSV.
# - Widget: enlace «Calificar el asistente» y data-csrf.
# Las condiciones de aparición conversando de verdad: tests/guiones/test_n50.py.
# Correr: python manage.py test apps.chatbot.test_encuestas
# =============================================================================
import csv
import io
import json
from datetime import timedelta

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.admin_panel.roles import ADMIN_GROUP, ASESOR_GROUP, EXPERTO_GROUP
from apps.chatbot import encuestas
from apps.chatbot.models import ChatMessage, ChatSession, EncuestaSatisfaccion
from apps.portal.models import ProjectInquiry

URL = '/chatbot/api/encuesta/'


def _sesion(mensajes_cliente: int = 0, **campos) -> ChatSession:
    s = ChatSession.objects.create(**campos)
    for i in range(mensajes_cliente):
        ChatMessage.objects.create(session=s, role='user', content=f'mensaje {i}')
    return s


def _usuario(rol: str) -> User:
    u = User.objects.create_user(f'u_{rol.replace(" ", "_").lower()}', password='pass12345')
    u.groups.add(Group.objects.get_or_create(name=rol)[0])
    return u


class ModeloTests(TestCase):
    def test_una_por_sesion(self):
        s = _sesion()
        EncuestaSatisfaccion.objects.create(sesion=s, calificacion=7, recomendaria='si', momento='enlace_del_pie')
        with self.assertRaises(IntegrityError), transaction.atomic():
            EncuestaSatisfaccion.objects.create(sesion=s, calificacion=3, recomendaria='no', momento='enlace_del_pie')

    def test_calificacion_fuera_de_rango_en_la_base(self):
        for nota in (0, 11):
            with self.subTest(nota=nota), self.assertRaises(IntegrityError), transaction.atomic():
                EncuestaSatisfaccion.objects.create(sesion=_sesion(), calificacion=nota, recomendaria='si',
                                                    momento='enlace_del_pie')


class EndpointTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.sesion = _sesion(mensajes_cliente=4)

    def _post(self, cliente=None, **cuerpo):
        datos = {'session_id': str(self.sesion.session_id), 'calificacion': 8, 'recomendaria': 'si',
                 'momento': 'enlace_del_pie', **cuerpo}
        return (cliente or self.client).post(URL, json.dumps(datos), content_type='application/json')

    def test_valida(self):
        r = self._post(observaciones='  Muy útil  ')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json(), {'ok': True, 'reply': encuestas.GRACIAS})
        e = EncuestaSatisfaccion.objects.get(sesion=self.sesion)
        self.assertEqual((e.calificacion, e.recomendaria, e.observaciones, e.momento, e.mensajes_cliente),
                         (8, 'si', 'Muy útil', 'enlace_del_pie', 4))
        self.assertIsNone(e.solicitud)

    def test_extremos_y_opciones(self):
        for nota, rec in ((1, 'no'), (10, 'tal_vez')):
            with self.subTest(nota=nota):
                self.sesion = _sesion()
                self.assertEqual(self._post(calificacion=nota, recomendaria=rec).status_code, 201)

    def test_guarda_la_solicitud_de_la_sesion(self):
        inquiry = ProjectInquiry.objects.create(session=self.sesion, cliente_nombre='Ana')
        self.assertEqual(self._post().status_code, 201)
        self.assertEqual(EncuestaSatisfaccion.objects.get(sesion=self.sesion).solicitud, inquiry)

    def test_fuera_de_rango_y_tipos(self):
        for nota in (0, 11, -3, '7', 7.5, True, None):
            with self.subTest(nota=nota):
                r = self._post(calificacion=nota)
                self.assertEqual(r.status_code, 400)
                self.assertIn('calificacion', r.json()['error'])
        self.assertFalse(EncuestaSatisfaccion.objects.exists())

    def test_opcion_invalida(self):
        for rec in ('', 'quizas', 'SI', None, 1):
            with self.subTest(rec=rec):
                self.assertEqual(self._post(recomendaria=rec).status_code, 400)

    def test_observaciones(self):
        self.assertEqual(self._post(observaciones='x' * 501).status_code, 400)
        self.assertEqual(self._post(observaciones=['no']).status_code, 400)
        self.assertEqual(self._post(observaciones='x' * 500).status_code, 201)

    def test_cuerpo_demasiado_grande(self):
        r = self.client.post(URL, json.dumps({'session_id': str(self.sesion.session_id), 'relleno': 'x' * 5000}),
                             content_type='application/json')
        self.assertEqual(r.status_code, 413)

    def test_json_invalido_y_sesion(self):
        self.assertEqual(self.client.post(URL, 'no es json', content_type='application/json').status_code, 400)
        self.assertEqual(self.client.post(URL, '[1]', content_type='application/json').status_code, 400)
        self.assertEqual(self._post(session_id='').status_code, 400)
        self.assertEqual(self._post(session_id='00000000-0000-0000-0000-000000000000').status_code, 404)
        self.assertEqual(self._post(session_id='no-es-uuid').status_code, 404)

    def test_duplicada(self):
        self.assertEqual(self._post().status_code, 201)
        r = self._post(calificacion=2, recomendaria='no')
        self.assertEqual(r.status_code, 409)
        self.assertEqual(EncuestaSatisfaccion.objects.get(sesion=self.sesion).calificacion, 8)

    def test_sin_csrf_rechazada(self):
        estricto = Client(enforce_csrf_checks=True)
        self.assertEqual(self._post(estricto).status_code, 403)
        self.assertFalse(EncuestaSatisfaccion.objects.exists())

    def test_con_csrf_del_widget(self):
        estricto = Client(enforce_csrf_checks=True)
        pagina = estricto.get('/').content.decode()
        token = pagina.split('data-csrf="', 1)[1].split('"', 1)[0]
        self.assertTrue(token)
        datos = {'session_id': str(self.sesion.session_id), 'calificacion': 6, 'recomendaria': 'tal_vez'}
        r = estricto.post(URL, json.dumps(datos), content_type='application/json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(r.status_code, 201)

    def test_solo_post(self):
        self.assertEqual(self.client.get(URL).status_code, 405)

    def test_momento_solo_el_ofrecido(self):
        self.assertEqual(self._post(momento='despues_de_envio').status_code, 400)
        self.assertEqual(self._post(momento='otro').status_code, 400)
        self.sesion.encuesta_ofrecida = 'cierre_sin_envio'
        self.sesion.save()
        self.assertEqual(self._post(momento='despues_de_envio').status_code, 400)
        self.assertEqual(self._post(momento='cierre_sin_envio').status_code, 201)

    def test_sin_momento_cuenta_como_enlace(self):
        datos = {'session_id': str(self.sesion.session_id), 'calificacion': 5, 'recomendaria': 'no'}
        self.assertEqual(self.client.post(URL, json.dumps(datos), content_type='application/json').status_code, 201)
        self.assertEqual(EncuestaSatisfaccion.objects.get().momento, 'enlace_del_pie')

    @override_settings(CHATBOT_LIMITE_SESION_MIN=100, CHATBOT_LIMITE_IP_MIN=2)
    def test_limite_por_ip(self):
        self._post(calificacion=0)
        self._post(calificacion=0)
        r = self._post()
        self.assertEqual(r.status_code, 429)
        self.assertFalse(EncuestaSatisfaccion.objects.exists())

    @override_settings(CHATBOT_LIMITE_SESION_MIN=1, CHATBOT_LIMITE_IP_MIN=100)
    def test_limite_por_sesion(self):
        self._post(calificacion=0)
        self.assertEqual(self._post().status_code, 429)

    def test_texto_del_cliente_sin_caracteres_de_control(self):
        self.assertEqual(self._post(observaciones='hola\x00\x07 <script>x</script>\nadiós').status_code, 201)
        self.assertEqual(EncuestaSatisfaccion.objects.get().observaciones, 'hola <script>x</script>\nadiós')


def _con_conductor(despedidas=0, modo='explorando', cerrada=False) -> dict:
    return {'conversacion_cerrada': cerrada, 'capa': {'conductor': {'modo': modo, 'despedidas': despedidas}}}


class OfertaTests(TestCase):
    """encuestas.oferta_del_turno con estados del motor armados a mano."""

    def _oferta(self, antes: dict, despues: dict, mensajes=3, con_solicitud=False, **campos):
        s = _sesion(mensajes_cliente=mensajes, intake_state=antes, **campos)
        huella = encuestas.huella(s)
        s.intake_state = despues
        return encuestas.oferta_del_turno(s, huella, con_solicitud)

    def test_despues_del_envio(self):
        self.assertEqual(self._oferta(_con_conductor(), _con_conductor(cerrada=True), mensajes=1, con_solicitud=True),
                         'despues_de_envio')
        self.assertEqual(self._oferta(_con_conductor(modo='solicitud_enviada'), _con_conductor(modo='cerrada'),
                                      con_solicitud=True), 'despues_de_envio')

    def test_cierre_sin_envio_desde_tres_mensajes(self):
        self.assertEqual(self._oferta(_con_conductor(), _con_conductor(despedidas=1)), 'cierre_sin_envio')
        self.assertIsNone(self._oferta(_con_conductor(), _con_conductor(despedidas=1), mensajes=2))

    def test_sin_cierre_no(self):
        self.assertIsNone(self._oferta(_con_conductor(), _con_conductor(modo='recogiendo_solicitud'), mensajes=9))
        # Ya estaba cerrada y sigue cerrada («gracias» después de despedirse).
        self.assertIsNone(self._oferta(_con_conductor(modo='cerrada', despedidas=1),
                                       _con_conductor(modo='cerrada', despedidas=1), mensajes=9))
        self.assertIsNone(self._oferta({}, {}, mensajes=9))

    def test_ya_ofrecida_o_respondida_no(self):
        self.assertIsNone(self._oferta(_con_conductor(), _con_conductor(despedidas=1), mensajes=9,
                                       encuesta_ofrecida='cierre_sin_envio'))
        s = _sesion(mensajes_cliente=5, intake_state=_con_conductor())
        EncuestaSatisfaccion.objects.create(sesion=s, calificacion=9, recomendaria='si', momento='enlace_del_pie')
        huella = encuestas.huella(s)
        s.intake_state = _con_conductor(despedidas=1)
        self.assertIsNone(encuestas.oferta_del_turno(s, huella, False))

    def test_estado_raro_no_rompe(self):
        s = _sesion(intake_state={'capa': {'conductor': {'despedidas': 'x'}}})
        self.assertEqual(encuestas.huella(s), encuestas.Huella(False, 0))
        s = _sesion(intake_state={'capa': {'conductor': 'roto'}})
        self.assertEqual(encuestas.huella(s), encuestas.Huella(False, 0))


class PanelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin, cls.asesor, cls.experto = (_usuario(ADMIN_GROUP), _usuario(ASESOR_GROUP),
                                              _usuario(EXPERTO_GROUP))
        datos = [(10, 'si', 'Excelente', 'despues_de_envio'), (8, 'si', '', 'cierre_sin_envio'),
                 (3, 'no', '=HYPERLINK("x")', 'enlace_del_pie'), (8, 'tal_vez', 'Bien', 'despues_de_envio')]
        cls.encuestas = [EncuestaSatisfaccion.objects.create(sesion=_sesion(), calificacion=n, recomendaria=r,
                                                             observaciones=o, momento=m) for n, r, o, m in datos]
        # Una vieja, fuera del filtro de fechas.
        vieja = cls.encuestas[2]
        EncuestaSatisfaccion.objects.filter(pk=vieja.pk).update(fecha=timezone.now() - timedelta(days=40))

    def test_permisos(self):
        url = reverse('admin_panel:encuestas')
        self.assertEqual(self.client.get(url).status_code, 302)
        self.assertEqual(self.client.get(reverse('admin_panel:encuestas_csv')).status_code, 302)
        self.client.force_login(self.experto)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.get(reverse('admin_panel:encuestas_csv')).status_code, 403)
        for usuario in (self.admin, self.asesor):
            self.client.force_login(usuario)
            self.assertEqual(self.client.get(url).status_code, 200)

    def test_menu(self):
        self.client.force_login(self.asesor)
        self.assertContains(self.client.get(reverse('admin_panel:dashboard')), reverse('admin_panel:encuestas'))
        self.client.force_login(self.experto)
        self.assertNotContains(self.client.get(reverse('admin_panel:dashboard')), reverse('admin_panel:encuestas'))

    def test_cifras(self):
        self.client.force_login(self.asesor)
        r = self.client.get(reverse('admin_panel:encuestas'))
        resumen = r.context['resumen']
        self.assertEqual(resumen['total'], 4)
        self.assertEqual(resumen['promedio'], 7.2)  # (10 + 8 + 3 + 8) / 4 = 7,25
        self.assertEqual({d['nota']: d['cuenta'] for d in resumen['distribucion']}[8], 2)
        self.assertEqual([(x['valor'], x['porcentaje']) for x in resumen['recomendacion']],
                         [('si', 50.0), ('tal_vez', 25.0), ('no', 25.0)])
        self.assertContains(r, 'Ver conversación', count=4)
        self.assertContains(r, 'Después de enviar la solicitud')

    def test_filtro_de_fechas(self):
        self.client.force_login(self.admin)
        hoy = timezone.localdate()
        r = self.client.get(reverse('admin_panel:encuestas'),
                            {'desde': (hoy - timedelta(days=7)).isoformat(), 'hasta': hoy.isoformat()})
        self.assertEqual(r.context['resumen']['total'], 3)
        self.assertEqual(len(r.context['encuestas']), 3)
        self.assertNotContains(r, 'HYPERLINK')

    def test_escapa_las_observaciones(self):
        EncuestaSatisfaccion.objects.create(sesion=_sesion(), calificacion=5, recomendaria='no',
                                            observaciones='<script>alert(1)</script>', momento='enlace_del_pie')
        self.client.force_login(self.admin)
        r = self.client.get(reverse('admin_panel:encuestas'))
        self.assertNotContains(r, '<script>alert(1)</script>')
        self.assertContains(r, '&lt;script&gt;')

    def test_csv(self):
        self.client.force_login(self.asesor)
        r = self.client.get(reverse('admin_panel:encuestas_csv'))
        self.assertEqual(r.status_code, 200)
        self.assertIn('text/csv', r['Content-Type'])
        filas = list(csv.reader(io.StringIO(r.content.decode('utf-8-sig'))))
        self.assertEqual(filas[0], ['fecha', 'calificacion', 'recomendaria', 'observaciones', 'momento',
                                    'mensajes_cliente', 'solicitud', 'conversacion'])
        self.assertEqual(len(filas), 5)
        self.assertIn("'=HYPERLINK(\"x\")", [f[3] for f in filas])  # sin fórmulas al abrir en Excel
        self.assertTrue(all('/admin-p8/conversaciones/' in f[7] for f in filas[1:]))
        hoy = timezone.localdate()
        r = self.client.get(reverse('admin_panel:encuestas_csv'),
                            {'desde': (hoy - timedelta(days=7)).isoformat(), 'hasta': hoy.isoformat()})
        self.assertEqual(len(list(csv.reader(io.StringIO(r.content.decode('utf-8-sig'))))), 4)


class WidgetTests(TestCase):
    def test_enlace_y_csrf(self):
        r = self.client.get('/')
        self.assertContains(r, 'id="chat-calificar"')
        self.assertContains(r, 'Calificar el asistente')
        self.assertContains(r, 'data-encuesta-url="/chatbot/api/encuesta/"')
        self.assertContains(r, 'data-csrf="')

    def test_estado_dice_si_ya_respondio(self):
        s = _sesion()
        estado = self.client.get(f'/chatbot/api/estado/?session_id={s.session_id}').json()
        self.assertFalse(estado['encuesta_respondida'])
        EncuestaSatisfaccion.objects.create(sesion=s, calificacion=9, recomendaria='si', momento='enlace_del_pie')
        estado = self.client.get(f'/chatbot/api/estado/?session_id={s.session_id}').json()
        self.assertTrue(estado['encuesta_respondida'])
