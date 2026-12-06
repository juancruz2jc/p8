# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/requests_mgmt/test_visita_por_coordinar.py
# -----------------------------------------------------------------------------
# PRUEBAS del panel para las «visitas por coordinar» (N14, punto 2): la
# solicitud llega sin fecha de visita (el cliente dijo que ningún horario le
# servía); el listado la marca, la cuenta y la filtra, y la fecha se fija con
# «Agendar visita» -> el formulario de la cita. Datos de prueba falsos.
# Correr: python manage.py test apps.requests_mgmt.test_visita_por_coordinar
# =============================================================================
from django.contrib.auth.models import Group, User
from django.test import TestCase
from django.urls import reverse

from apps.agenda.disponibilidad import franjas_para_panel
from apps.agenda.models import Appointment
from apps.portal.models import ProjectInquiry
from apps.requests_mgmt.flujo import visita_por_coordinar


def _solicitud(nombre: str, **extra) -> ProjectInquiry:
    datos = {'cliente_nombre': nombre, 'cliente_telefono': '3001112233', 'cliente_email': 'prueba@ejemplo.com',
             'tipo_proyecto': 'remodelacion', 'descripcion': 'Pintura de la sala',
             'ubicacion_municipio': 'Popayán'}
    datos.update(extra)
    return ProjectInquiry.objects.create(**datos)


class VisitaPorCoordinarPanelTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('admin_coordinar', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.login(username='admin_coordinar', password='pass12345')
        self.lunes = franjas_para_panel()[1]['franjas']
        self.sin_fecha = _solicitud('Cliente Sin Fecha')
        Appointment.objects.create(titulo='Visita sin fecha', ubicacion='Popayán', cliente_nombre='Cliente Sin Fecha',
                                   proyecto_inquiry=self.sin_fecha, fecha_hora=None)
        self.con_fecha = _solicitud('Cliente Con Fecha')
        Appointment.objects.create(titulo='Visita con fecha', ubicacion='Popayán', cliente_nombre='Cliente Con Fecha',
                                   proyecto_inquiry=self.con_fecha, fecha_hora=self.lunes[0]['inicio'])

    def test_marca_cuenta_y_filtra(self):
        self.assertTrue(visita_por_coordinar(self.sin_fecha))
        self.assertFalse(visita_por_coordinar(self.con_fecha))
        r = self.client.get(reverse('admin_panel:solicitudes'))
        self.assertContains(r, 'Visitas por coordinar')
        self.assertEqual(r.context['visitas_por_coordinar'], 1)
        self.assertContains(r, 'Visita por coordinar', count=1)  # etiqueta en la fila (el botón es plural)
        r = self.client.get(reverse('admin_panel:solicitudes') + '?visita=por_coordinar')
        self.assertContains(r, 'Cliente Sin Fecha')
        self.assertNotContains(r, 'Cliente Con Fecha')
        self.assertContains(r, 'Quitar este filtro')
        detalle = self.client.get(reverse('admin_panel:solicitud_detalle', args=[self.sin_fecha.pk]))
        self.assertContains(detalle, 'Visita por coordinar')

    def test_descartada_no_cuenta(self):
        _solicitud('Cliente Descartado', estado='descartado')
        r = self.client.get(reverse('admin_panel:solicitudes'))
        self.assertEqual(r.context['visitas_por_coordinar'], 1)

    def test_se_puede_fijar_la_fecha(self):
        r = self.client.post(reverse('admin_panel:solicitud_agendar', args=[self.sin_fecha.pk]))
        cita = Appointment.objects.get(proyecto_inquiry=self.sin_fecha)
        self.assertRedirects(r, reverse('admin_panel:cita_editar', args=[cita.pk]))
        franja = self.lunes[2]
        r = self.client.post(reverse('admin_panel:cita_editar', args=[cita.pk]), {
            'titulo': cita.titulo, 'franja': franja['valor'], 'ubicacion': 'Popayán',
            'cliente_nombre': 'Cliente Sin Fecha', 'cliente_telefono': '', 'cliente_email': '', 'notas': ''})
        self.assertEqual(r.status_code, 302)
        cita.refresh_from_db()
        self.assertEqual(cita.fecha_hora, franja['inicio'])
        self.sin_fecha.refresh_from_db()
        self.assertFalse(visita_por_coordinar(self.sin_fecha))
        r = self.client.get(reverse('admin_panel:solicitudes') + '?visita=por_coordinar')
        self.assertNotContains(r, 'Cliente Sin Fecha')
