from datetime import timedelta

from django.contrib.auth.models import Group, User
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.agenda.models import Appointment
from apps.portal.models import ProjectInquiry


class AppointmentFlowTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('admin_ag', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.trabajador = User.objects.create_user('trab_ag', password='pass12345')
        self.trabajador.groups.add(Group.objects.get(name='Trabajador'))

        self.ca = self.client_class()
        self.ca.login(username='admin_ag', password='pass12345')
        self.ct = self.client_class()
        self.ct.login(username='trab_ag', password='pass12345')

        self.futura = Appointment.objects.create(
            titulo='Visita futura', fecha_hora=timezone.now() + timedelta(days=3),
            ubicacion='Popayán', cliente_nombre='Cliente A', creado_por=self.trabajador,
        )
        self.pasada = Appointment.objects.create(
            titulo='Visita pasada', fecha_hora=timezone.now() - timedelta(days=3),
            ubicacion='Popayán', cliente_nombre='Cliente B', creado_por=self.trabajador,
        )

    def test_listado_por_defecto_solo_muestra_futuras_programadas(self):
        r = self.ct.get('/admin-p8/agenda/')
        self.assertEqual(r.status_code, 200)
        content = r.content.decode('utf-8')
        self.assertIn('Visita futura', content)
        self.assertNotIn('Visita pasada', content)

    def test_ver_pasadas_muestra_la_pasada_no_la_futura(self):
        r = self.ct.get('/admin-p8/agenda/?ver=pasadas')
        content = r.content.decode('utf-8')
        self.assertIn('Visita pasada', content)
        self.assertNotIn('Visita futura', content)

    def test_trabajador_puede_crear_editar_cancelar_sin_restriccion(self):
        # crear
        r = self.ct.post('/admin-p8/agenda/nueva/', {
            'titulo': 'Nueva visita', 'fecha_hora': '2026-12-01T10:00',
            'ubicacion': 'Cali', 'cliente_nombre': 'Cliente C', 'cliente_telefono': '', 'notas': '',
        })
        self.assertEqual(r.status_code, 302)
        cita = Appointment.objects.get(titulo='Nueva visita')
        self.assertEqual(cita.creado_por, self.trabajador)
        # Addendum Paso 2: ya no queda "programada" de una — toda cita nace
        # 'propuesta', sin importar si ya tiene fecha, hasta que se confirme
        # explícitamente (ver AppointmentConfirmTests más abajo).
        self.assertEqual(cita.estado, Appointment.Estado.PROPUESTA)

        # editar una cita creada por OTRO usuario (sin ownership, mismo
        # criterio ya confirmado en Fase 2c para APU)
        r = self.ct.post(f'/admin-p8/agenda/{self.futura.pk}/editar/', {
            'titulo': 'Visita futura editada', 'fecha_hora': '2026-12-05T14:00',
            'ubicacion': 'Popayán', 'cliente_nombre': 'Cliente A', 'cliente_telefono': '', 'notas': '',
        })
        self.assertEqual(r.status_code, 302)
        self.futura.refresh_from_db()
        self.assertEqual(self.futura.titulo, 'Visita futura editada')

        # cancelar (soft)
        r = self.ct.post(f'/admin-p8/agenda/{self.futura.pk}/cancelar/')
        self.assertEqual(r.status_code, 302)
        self.futura.refresh_from_db()
        self.assertEqual(self.futura.estado, Appointment.Estado.CANCELADA)
        self.assertTrue(Appointment.objects.filter(pk=self.futura.pk).exists())  # no se borro

    def test_cancelada_desaparece_del_listado_principal_pero_no_de_bd(self):
        self.ct.post(f'/admin-p8/agenda/{self.futura.pk}/cancelar/')
        r = self.ct.get('/admin-p8/agenda/')
        self.assertNotIn('Visita futura', r.content.decode('utf-8'))

        r = self.ct.get('/admin-p8/agenda/?ver=pasadas')
        self.assertIn('Visita futura', r.content.decode('utf-8'))

        self.assertEqual(Appointment.objects.filter(pk=self.futura.pk).count(), 1)

    def test_admin_tambien_tiene_acceso_completo(self):
        r = self.ca.get('/admin-p8/agenda/nueva/')
        self.assertEqual(r.status_code, 200)
        r = self.ca.post(f'/admin-p8/agenda/{self.pasada.pk}/cancelar/')
        self.assertEqual(r.status_code, 302)
        self.pasada.refresh_from_db()
        self.assertEqual(self.pasada.estado, Appointment.Estado.CANCELADA)

    def test_google_event_id_reservado_sin_uso(self):
        self.assertIsNone(self.futura.google_event_id)
        campo = Appointment._meta.get_field('google_event_id')
        self.assertTrue(campo.blank)
        self.assertTrue(campo.null)

    def test_listado_por_defecto_incluye_propuesta_sin_fecha(self):
        # Addendum Paso 2: una cita recién creada por el chatbot no tiene
        # fecha_hora todavía — debe seguir apareciendo en "próximas" (es
        # justo la que más urge que el admin revise), no desaparecer.
        Appointment.objects.create(
            titulo='Cita del chatbot sin fecha', ubicacion='Por definir',
            cliente_nombre='Cliente Bot',
        )
        r = self.ct.get('/admin-p8/agenda/')
        content = r.content.decode('utf-8')
        self.assertIn('Cita del chatbot sin fecha', content)
        self.assertIn('Por definir', content)  # placeholder de fecha, no la ubicación homónima


@override_settings(NOTIFICACIONES_ADMIN_EMAIL='equipo@p8.test')
class AppointmentConfirmTests(TestCase):
    """Addendum Paso 2 (vínculo Agenda <-> Solicitudes): la acción explícita
    'Confirmar cita' — separada de solo guardar fecha_hora — y sus dos
    correos (equipo siempre, cliente si hay `cliente_email`)."""

    def setUp(self):
        self.trabajador = User.objects.create_user('trab_ag2', password='pass12345')
        self.trabajador.groups.add(Group.objects.get(name='Trabajador'))
        self.ct = self.client_class()
        self.ct.login(username='trab_ag2', password='pass12345')

        self.inquiry = ProjectInquiry.objects.create(
            cliente_nombre='Ana Torres', cliente_email='ana@correo.com',
            cliente_telefono='3001234567', descripcion='Remodelación de baño',
        )
        # Simula lo que hace ChatMessageView tras crear la ProjectInquiry
        # (ver apps/chatbot/views.py::_crear_cita_y_notificar): sin fecha,
        # estado por defecto (propuesta), datos del cliente pre-llenados.
        self.cita_bot = Appointment.objects.create(
            proyecto_inquiry=self.inquiry,
            titulo='Visita técnica — Remodelación de baño',
            ubicacion='Popayán', cliente_nombre='Ana Torres',
            cliente_telefono='3001234567', cliente_email='ana@correo.com',
        )
        self.cita_manual = Appointment.objects.create(
            titulo='Visita manual', ubicacion='Cali',
            cliente_nombre='Carlos Ruiz', creado_por=self.trabajador,
            fecha_hora=timezone.now() + timedelta(days=2),
        )

    def test_no_se_puede_confirmar_sin_fecha_hora(self):
        r = self.ct.post(f'/admin-p8/agenda/{self.cita_bot.pk}/confirmar/')
        self.assertEqual(r.status_code, 302)
        self.cita_bot.refresh_from_db()
        self.assertEqual(self.cita_bot.estado, Appointment.Estado.PROPUESTA)
        self.assertEqual(len(mail.outbox), 0)

    def test_confirmar_con_fecha_cambia_estado_y_envia_correo_dual(self):
        self.cita_bot.fecha_hora = timezone.now() + timedelta(days=5)
        self.cita_bot.save(update_fields=['fecha_hora'])

        r = self.ct.post(f'/admin-p8/agenda/{self.cita_bot.pk}/confirmar/')
        self.assertEqual(r.status_code, 302)
        self.cita_bot.refresh_from_db()
        self.assertEqual(self.cita_bot.estado, Appointment.Estado.CONFIRMADA)

        self.assertEqual(len(mail.outbox), 2)
        destinatarios = {tuple(m.to) for m in mail.outbox}
        self.assertIn(('equipo@p8.test',), destinatarios)
        self.assertIn(('ana@correo.com',), destinatarios)
        correo_cliente = next(m for m in mail.outbox if m.to == ['ana@correo.com'])
        self.assertIn(self.cita_bot.fecha_hora.strftime('%d/%m/%Y'), correo_cliente.body)
        self.assertIn('Ana Torres', correo_cliente.body)

    def test_confirmar_cita_sin_proyecto_inquiry_funciona_igual(self):
        # Cita manual, sin ProjectInquiry de origen y sin cliente_email ->
        # el flujo de confirmación no depende de que exista la solicitud.
        r = self.ct.post(f'/admin-p8/agenda/{self.cita_manual.pk}/confirmar/')
        self.assertEqual(r.status_code, 302)
        self.cita_manual.refresh_from_db()
        self.assertEqual(self.cita_manual.estado, Appointment.Estado.CONFIRMADA)

        # Sin cliente_email -> solo se envía el correo al equipo, no falla.
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['equipo@p8.test'])

    def test_no_se_puede_confirmar_cita_cancelada(self):
        self.cita_manual.estado = Appointment.Estado.CANCELADA
        self.cita_manual.save(update_fields=['estado'])

        r = self.ct.post(f'/admin-p8/agenda/{self.cita_manual.pk}/confirmar/')
        self.assertEqual(r.status_code, 302)
        self.cita_manual.refresh_from_db()
        self.assertEqual(self.cita_manual.estado, Appointment.Estado.CANCELADA)
        self.assertEqual(len(mail.outbox), 0)

    def test_preferencia_de_horario_se_ve_destacada_en_la_edicion(self):
        # Addendum (preferencias de horario), validación 3: el admin debe
        # verla clara y destacada AL MOMENTO de asignar fecha/confirmar —
        # en la misma página de edición, no en otro lado.
        self.cita_bot.preferencia_horario_cliente = 'Lunes en la mañana o martes a las 3pm'
        self.cita_bot.save(update_fields=['preferencia_horario_cliente'])

        r = self.ct.get(f'/admin-p8/agenda/{self.cita_bot.pk}/editar/')
        self.assertEqual(r.status_code, 200)
        content = r.content.decode('utf-8')
        self.assertIn('Horarios que le funcionan al cliente', content)
        self.assertIn('Lunes en la mañana o martes a las 3pm', content)

    def test_sin_preferencia_de_horario_no_muestra_el_bloque_destacado(self):
        # Cita manual (sin ProjectInquiry de origen): el campo queda vacío
        # y el bloque destacado simplemente no aparece — no rompe nada.
        r = self.ct.get(f'/admin-p8/agenda/{self.cita_manual.pk}/editar/')
        self.assertEqual(r.status_code, 200)
        content = r.content.decode('utf-8')
        self.assertNotIn('Horarios que le funcionan al cliente', content)
