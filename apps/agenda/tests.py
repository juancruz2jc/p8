from datetime import timedelta

from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.utils import timezone

from apps.agenda.models import Appointment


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
        self.assertEqual(cita.estado, Appointment.Estado.PROGRAMADA)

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
