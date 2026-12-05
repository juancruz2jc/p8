# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/requests_mgmt/test_eventos.py
# -----------------------------------------------------------------------------
# PRUEBAS de: historial de solicitudes (EventoSolicitud, registrar_evento),
# en qué acciones se registra cada evento, que un fallo al registrar no
# rompa la acción, el bloque "Historial" y la migración de reconstrucción.
# Correr: python manage.py test apps.requests_mgmt.test_eventos
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
import importlib
import json
from datetime import datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch

from django.apps import apps as django_apps
from django.contrib import admin
from django.contrib.auth.models import Group, User
from django.test import RequestFactory, TestCase
from django.utils import timezone

from apps.admin_panel.roles import ADMIN_GROUP
from apps.agenda.models import Appointment
from apps.apu.models import APU, APUItem
from apps.chatbot.models import ChatSession
from apps.portal.models import ProjectInquiry
from apps.quotations.models import Quotation
from apps.requests_mgmt.eventos import registrar_evento, registrar_evento_unico
from apps.requests_mgmt.models import EventoSolicitud

Tipo = EventoSolicitud.Tipo
CREAR_FALLA = 'apps.requests_mgmt.models.EventoSolicitud.objects.create'


def _tipos(solicitud) -> list:
    return list(solicitud.eventos.values_list('tipo', flat=True))


class RegistrarEventoTests(TestCase):

    def setUp(self):
        self.solicitud = ProjectInquiry.objects.create(cliente_nombre='Ana')

    def test_registra_con_usuario_y_detalle(self):
        usuario = User.objects.create_user('u1', password='x')
        evento = registrar_evento(self.solicitud, Tipo.REVISADA, usuario=usuario, detalle='x' * 300)
        self.assertEqual(evento.usuario, usuario)
        self.assertEqual(len(evento.detalle), 255)
        self.assertIsNotNone(evento.fecha)

    def test_sin_solicitud_no_hace_nada(self):
        self.assertIsNone(registrar_evento(None, Tipo.APU_CREADO))
        self.assertFalse(EventoSolicitud.objects.exists())

    def test_un_fallo_no_lanza_error_y_queda_en_el_log(self):
        with patch(CREAR_FALLA, side_effect=RuntimeError('disco lleno')):
            with self.assertLogs('apps.requests_mgmt.eventos', level='ERROR') as log:
                self.assertIsNone(registrar_evento(self.solicitud, Tipo.REVISADA))
        self.assertIn('revisada', log.output[0])
        # La base sigue usable después del fallo (savepoint).
        self.assertIsNotNone(registrar_evento(self.solicitud, Tipo.REVISADA))

    def test_unico_solo_la_primera_vez(self):
        registrar_evento_unico(self.solicitud, Tipo.REVISADA)
        registrar_evento_unico(self.solicitud, Tipo.REVISADA)
        self.assertEqual(_tipos(self.solicitud), ['revisada'])

    def test_admin_de_solo_lectura(self):
        modelo_admin = admin.site._registry[EventoSolicitud]
        request = RequestFactory().get('/')
        request.user = User.objects.create_superuser('root', password='x')
        self.assertFalse(modelo_admin.has_add_permission(request))
        self.assertFalse(modelo_admin.has_change_permission(request))
        self.assertFalse(modelo_admin.has_delete_permission(request))


class EventosEnLasAccionesTests(TestCase):

    def setUp(self):
        self.admin = User.objects.create_user('admin_ev', password='pass12345')
        self.admin.groups.add(Group.objects.get(name=ADMIN_GROUP))
        self.client.login(username='admin_ev', password='pass12345')
        self.solicitud = ProjectInquiry.objects.create(
            cliente_nombre='Ana Torres', cliente_telefono='+573109876543', cliente_email='ana@correo.com',
        )

    def _apu(self, estado=APU.Estado.BORRADOR) -> APU:
        apu = APU.objects.create(creado_por=self.admin, proyecto_inquiry=self.solicitud,
                                 nombre_proyecto='Baño', cliente_nombre='Ana Torres', estado=estado)
        APUItem.objects.create(apu=apu, descripcion_libre='Mano de obra', cantidad=1,
                               precio_unitario_snapshot=100000, tipo_snapshot='mano_de_obra')
        return apu

    def _cotizacion(self, estado=Quotation.Estado.PENDIENTE_APROBACION) -> Quotation:
        return Quotation.objects.create(numero_cotizacion='COT-2026-0777', apu=self._apu(APU.Estado.COMPLETO),
                                        estado=estado, cliente_email='ana@correo.com', pdf_file='x.pdf')

    def test_chatbot_registra_solicitud_creada_y_marca_la_sesion(self):
        ficha = {'cliente_nombre': 'Luis', 'cliente_telefono': '+573001112233'}
        respuesta = {'reply': 'Listo.', 'mode': 'intake', 'ficha_proyecto': ficha, 'options': None}
        with patch('apps.chatbot.views.router.handle_message', return_value=respuesta):
            r = self.client.post('/chatbot/api/mensaje/', data=json.dumps({'message': 'enviar'}),
                                 content_type='application/json')
        sesion = ChatSession.objects.get(session_id=r.json()['session_id'])
        self.assertEqual(sesion.resultado, 'solicitud')
        nueva = sesion.inquiries.get()
        self.assertEqual(_tipos(nueva), ['solicitud_creada'])
        self.assertIsNone(nueva.eventos.get().usuario)

    def test_chatbot_crea_la_solicitud_aunque_falle_el_evento(self):
        respuesta = {'reply': 'Listo.', 'mode': 'intake', 'ficha_proyecto': {'cliente_nombre': 'Luis'},
                     'options': None}
        with patch('apps.chatbot.views.router.handle_message', return_value=respuesta), \
                patch(CREAR_FALLA, side_effect=RuntimeError('falla')):
            r = self.client.post('/chatbot/api/mensaje/', data=json.dumps({'message': 'enviar'}),
                                 content_type='application/json')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(ProjectInquiry.objects.filter(cliente_nombre='Luis').exists())

    def test_abrir_la_ficha_la_marca_revisada_una_vez(self):
        url = f'/admin-p8/solicitudes/{self.solicitud.pk}/'
        self.client.get(url)
        r = self.client.get(url)
        self.assertEqual(_tipos(self.solicitud), ['revisada'])
        self.assertEqual(self.solicitud.eventos.get().usuario, self.admin)
        self.assertContains(r, 'Historial')
        self.assertContains(r, 'Revisada por el equipo')

    def test_la_ficha_abre_aunque_falle_el_evento(self):
        with patch(CREAR_FALLA, side_effect=RuntimeError('falla')):
            r = self.client.get(f'/admin-p8/solicitudes/{self.solicitud.pk}/')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Sin eventos registrados.')

    def test_gestion_contactada_y_descartada(self):
        url = f'/admin-p8/solicitudes/{self.solicitud.pk}/gestion/'
        self.client.post(url, {'estado': 'contactado', 'notas_internas': '', 'motivo_descarte': '', 'avisar_por': 'no'})
        self.client.post(url, {'estado': 'contactado', 'notas_internas': 'otra nota', 'motivo_descarte': '',
                               'avisar_por': 'no'})  # sin cambio de estado: sin evento nuevo
        self.client.post(url, {'estado': 'descartado', 'notas_internas': '', 'motivo_descarte': 'Sin cobertura',
                               'avisar_por': 'no'})
        self.assertEqual(_tipos(self.solicitud), ['contactada', 'descartada'])
        self.assertEqual(self.solicitud.eventos.last().detalle, 'Sin aviso al cliente')

    def test_gestion_guarda_aunque_falle_el_evento(self):
        with patch(CREAR_FALLA, side_effect=RuntimeError('falla')):
            r = self.client.post(f'/admin-p8/solicitudes/{self.solicitud.pk}/gestion/',
                                 {'estado': 'contactado', 'notas_internas': '', 'motivo_descarte': '',
                                  'avisar_por': 'no'})
        self.assertEqual(r.status_code, 302)
        self.solicitud.refresh_from_db()
        self.assertEqual(self.solicitud.estado, 'contactado')

    def test_confirmar_la_visita(self):
        lunes = timezone.localtime() + timedelta(days=(7 - timezone.localtime().weekday()) % 7 or 7)
        cita = Appointment.objects.create(proyecto_inquiry=self.solicitud, titulo='Visita', ubicacion='Popayán',
                                          cliente_nombre='Ana Torres',
                                          fecha_hora=lunes.replace(hour=8, minute=0, second=0, microsecond=0))
        self.client.post(f'/admin-p8/agenda/{cita.pk}/confirmar/')
        cita.refresh_from_db()
        self.assertEqual(cita.estado, 'confirmada')
        self.assertEqual(_tipos(self.solicitud), ['cita_confirmada', 'contactada'])

    def test_confirmar_la_visita_aunque_falle_el_evento(self):
        cita = Appointment.objects.create(proyecto_inquiry=self.solicitud, titulo='Visita', ubicacion='Popayán',
                                          cliente_nombre='Ana Torres',
                                          fecha_hora=timezone.now() + timedelta(days=14))
        with patch(CREAR_FALLA, side_effect=RuntimeError('falla')):
            self.client.post(f'/admin-p8/agenda/{cita.pk}/confirmar/')
        cita.refresh_from_db()
        self.solicitud.refresh_from_db()
        self.assertEqual(cita.estado, 'confirmada')
        self.assertEqual(self.solicitud.estado, 'contactado')

    def test_apu_creado_y_completo(self):
        self.client.post(f'/admin-p8/apu/nuevo/?solicitud={self.solicitud.pk}',
                         {'nombre_proyecto': 'Baño', 'cliente_nombre': 'Ana Torres', 'cliente_telefono': ''})
        apu = self.solicitud.apus.get()
        self.client.post(f'/admin-p8/apu/{apu.pk}/marcar-completo/')
        self.client.post(f'/admin-p8/apu/{apu.pk}/marcar-completo/')  # ya completo: sin evento
        self.assertEqual(_tipos(self.solicitud), ['apu_creado', 'apu_completo'])

    @patch('apps.quotations.services.generar_pdf_cotizacion', return_value=b'%PDF-1.4 prueba')
    def test_enviar_desde_el_apu(self, _pdf):
        apu = self._apu()
        with patch('apps.quotations.views.enviar_correo_cotizacion'):
            self.client.post(f'/admin-p8/apu/{apu.pk}/enviar-cotizacion/',
                             {'cliente_email': 'ana@correo.com', 'accion': 'enviar'})
        self.assertEqual(_tipos(self.solicitud), ['apu_completo', 'cotizacion_creada', 'cotizacion_aprobada',
                                                  'cotizacion_enviada', 'contactada'])
        self.assertEqual({e.usuario for e in self.solicitud.eventos.all()}, {self.admin})

    def test_aprobar_y_rechazar(self):
        q = self._cotizacion()
        with patch('apps.quotations.views.enviar_correo_cotizacion', side_effect=RuntimeError('SMTP caído')):
            self.client.post(f'/admin-p8/cotizaciones/{q.pk}/aprobar/')
        # Aprobada, pero el correo falló: no hay evento de envío.
        self.assertEqual(_tipos(self.solicitud), ['cotizacion_aprobada'])
        with patch('apps.quotations.views.enviar_correo_cotizacion'):
            self.client.post(f'/admin-p8/cotizaciones/{q.pk}/reenviar/')
        self.assertEqual(_tipos(self.solicitud)[1:], ['cotizacion_enviada', 'contactada'])

        otra = ProjectInquiry.objects.create(cliente_nombre='Otro')
        apu = APU.objects.create(creado_por=self.admin, proyecto_inquiry=otra, nombre_proyecto='Cocina',
                                 cliente_nombre='Otro', estado=APU.Estado.COMPLETO)
        q2 = Quotation.objects.create(numero_cotizacion='COT-2026-0778', apu=apu, cliente_email='o@correo.com',
                                      pdf_file='x.pdf')
        self.client.post(f'/admin-p8/cotizaciones/{q2.pk}/rechazar/', {'comentario': 'Falta el enchape'})
        evento = otra.eventos.get()
        self.assertEqual(evento.tipo, 'cotizacion_rechazada')
        self.assertIn('Falta el enchape', evento.detalle)

    def test_aprobar_aunque_falle_el_evento(self):
        q = self._cotizacion()
        with patch('apps.quotations.views.enviar_correo_cotizacion'), \
                patch(CREAR_FALLA, side_effect=RuntimeError('falla')):
            self.client.post(f'/admin-p8/cotizaciones/{q.pk}/aprobar/')
        q.refresh_from_db()
        self.assertEqual(q.estado, 'enviada')

    def test_historial_ordenado_en_la_ficha(self):
        ahora = timezone.now()
        EventoSolicitud.objects.create(solicitud=self.solicitud, tipo=Tipo.COTIZACION_ENVIADA, fecha=ahora)
        EventoSolicitud.objects.create(solicitud=self.solicitud, tipo=Tipo.SOLICITUD_CREADA,
                                       fecha=ahora - timedelta(days=3))
        r = self.client.get(f'/admin-p8/solicitudes/{self.solicitud.pk}/')
        html = r.content.decode()
        self.assertLess(html.index('Solicitud creada'), html.index('Cotización enviada al cliente'))
        self.assertLess(html.index('Cotización enviada al cliente'), html.index('Revisada por el equipo'))


class ReconstruirEventosTests(TestCase):
    """La migración 0002: solo fechas que ya existen, detalle "reconstruido"."""

    def test_reconstruye_con_las_fechas_existentes(self):
        migracion = importlib.import_module('apps.requests_mgmt.migrations.0002_reconstruir_eventos')
        usuario = User.objects.create_user('aprobador', password='x')
        creada = datetime(2026, 10, 1, 9, 0, tzinfo=dt_timezone.utc)
        aprobada = datetime(2026, 10, 5, 9, 0, tzinfo=dt_timezone.utc)
        solicitud = ProjectInquiry.objects.create(cliente_nombre='Ana')
        sin_nada = ProjectInquiry.objects.create(cliente_nombre='Sin más')
        ProjectInquiry.objects.filter(pk=solicitud.pk).update(fecha_creacion=creada)
        apu = APU.objects.create(creado_por=usuario, proyecto_inquiry=solicitud, nombre_proyecto='Baño',
                                 cliente_nombre='Ana')
        Quotation.objects.create(numero_cotizacion='COT-2026-0888', apu=apu, cliente_email='a@correo.com',
                                 pdf_file='x.pdf', estado='aprobada', fecha_aprobacion=aprobada,
                                 aprobada_por=usuario)
        EventoSolicitud.objects.all().delete()

        migracion.reconstruir(django_apps, None)

        eventos = {e.tipo: e for e in solicitud.eventos.all()}
        self.assertEqual(set(eventos), {'solicitud_creada', 'apu_creado', 'cotizacion_creada',
                                        'cotizacion_aprobada'})  # sin envío: no hay fecha de envío
        self.assertEqual(eventos['solicitud_creada'].fecha, creada)
        self.assertEqual(eventos['cotizacion_aprobada'].fecha, aprobada)
        self.assertEqual(eventos['cotizacion_aprobada'].usuario, usuario)
        self.assertEqual({e.detalle for e in eventos.values()}, {'reconstruido'})
        self.assertEqual(_tipos(sin_nada), ['solicitud_creada'])

        migracion.borrar_reconstruidos(django_apps, None)
        self.assertFalse(EventoSolicitud.objects.exists())
