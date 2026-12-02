# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/requests_mgmt/test_descarte.py
# -----------------------------------------------------------------------------
# PRUEBAS de: descarte de solicitudes con aviso.
# Correr: python manage.py test apps.requests_mgmt.test_descarte
# (las marcadas pytest: python -m pytest apps/requests_mgmt/test_descarte.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
"""Descartar una solicitud desde el panel: motivo obligatorio y aviso opcional
al cliente por WhatsApp o por correo (ver forms.SolicitudGestionForm y
avisos.py). Además, la conversación del chat se muestra como texto plano."""
from urllib.parse import unquote

from django.contrib.auth.models import Group, User
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from apps.chatbot.models import ChatMessage, ChatSession
from apps.portal.models import ProjectInquiry


class DescartarSolicitudTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('admin_desc', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.force_login(self.admin)
        self.solicitud = ProjectInquiry.objects.create(
            cliente_nombre='Luisa Ortega', cliente_email='luisa@correo.com', cliente_telefono='3001110002',
            descripcion='Pintura — 2ª mano (acumulado)',
        )
        self.url = reverse('admin_panel:solicitud_gestion', args=[self.solicitud.pk])

    def _descartar(self, **extra):
        datos = {'estado': 'descartado', 'notas_internas': '', 'motivo_descarte': '', 'avisar_por': ''}
        datos.update(extra)
        return self.client.post(self.url, datos)

    def test_descartar_sin_motivo_no_guarda_y_muestra_el_error(self):
        resp = self._descartar()
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Escribe por qué se descarta la solicitud.')
        self.solicitud.refresh_from_db()
        self.assertEqual(self.solicitud.estado, 'pendiente')

    def test_descartar_con_motivo_sin_aviso_no_le_escribe_al_cliente(self):
        resp = self._descartar(motivo_descarte='No tenemos equipo disponible')
        self.assertRedirects(resp, reverse('admin_panel:solicitud_detalle', args=[self.solicitud.pk]))
        self.solicitud.refresh_from_db()
        self.assertEqual(self.solicitud.estado, 'descartado')
        self.assertEqual(self.solicitud.motivo_descarte, 'No tenemos equipo disponible')
        self.assertEqual(len(mail.outbox), 0)

    def test_aviso_por_correo_envia_el_motivo_al_cliente(self):
        self._descartar(motivo_descarte='No trabajamos en esa zona por ahora.', avisar_por='correo')
        self.assertEqual(len(mail.outbox), 1)
        correo = mail.outbox[0]
        self.assertEqual(correo.to, ['luisa@correo.com'])
        self.assertIn('No trabajamos en esa zona por ahora', correo.body)
        self.assertIn('Hola Luisa', correo.body)

    def test_aviso_por_whatsapp_deja_el_mensaje_listo_para_abrir(self):
        resp = self._descartar(motivo_descarte='Agenda llena este mes', avisar_por='whatsapp', )
        destino = reverse('admin_panel:solicitud_detalle', args=[self.solicitud.pk]) + '?aviso_descarte=whatsapp'
        self.assertRedirects(resp, destino)
        detalle = self.client.get(destino)
        self.assertContains(detalle, 'https://wa.me/573001110002?text=')
        self.assertIn('Agenda llena este mes', unquote(detalle.content.decode()))
        self.assertEqual(len(mail.outbox), 0)

    def test_no_deja_avisar_por_un_canal_que_el_cliente_no_dio(self):
        self.solicitud.cliente_email = ''
        self.solicitud.save()
        resp = self._descartar(motivo_descarte='Sin cupo', avisar_por='correo')
        self.assertContains(resp, 'El cliente no dejó correo.')
        self.solicitud.refresh_from_db()
        self.assertEqual(self.solicitud.estado, 'pendiente')

    def test_otro_estado_no_pide_motivo_ni_avisa(self):
        resp = self.client.post(self.url, {'estado': 'contactado', 'notas_internas': 'Llamé', 'avisar_por': 'correo'})
        self.assertRedirects(resp, reverse('admin_panel:solicitud_detalle', args=[self.solicitud.pk]))
        self.solicitud.refresh_from_db()
        self.assertEqual(self.solicitud.estado, 'contactado')
        self.assertEqual(len(mail.outbox), 0)

    def test_descartada_no_puede_volver_a_otro_estado(self):
        self._descartar(motivo_descarte='Sin cupo')
        resp = self.client.post(self.url, {'estado': 'pendiente', 'notas_internas': 'Retomar', 'avisar_por': 'no'})
        self.assertRedirects(resp, reverse('admin_panel:solicitud_detalle', args=[self.solicitud.pk]))
        self.solicitud.refresh_from_db()
        self.assertEqual(self.solicitud.estado, 'descartado')
        self.assertEqual(self.solicitud.notas_internas, '')

    def test_descartada_no_muestra_formulario_ni_agendar(self):
        self._descartar(motivo_descarte='Sin cupo')
        resp = self.client.get(reverse('admin_panel:solicitud_detalle', args=[self.solicitud.pk]))
        self.assertContains(resp, 'Ya no puede cambiar de estado.')
        self.assertNotContains(resp, reverse('admin_panel:solicitud_gestion', args=[self.solicitud.pk]))
        self.assertNotContains(resp, reverse('admin_panel:solicitud_agendar', args=[self.solicitud.pk]))

    def test_descartada_no_agenda_visita(self):
        self._descartar(motivo_descarte='Sin cupo')
        self.client.post(reverse('admin_panel:solicitud_agendar', args=[self.solicitud.pk]))
        self.assertFalse(self.solicitud.citas.exists())

    def test_modelo_rechaza_salir_de_descartado(self):
        from django.core.exceptions import ValidationError
        self.solicitud.estado = 'descartado'
        self.solicitud.save()
        self.solicitud.estado = 'contactado'
        with self.assertRaises(ValidationError):
            self.solicitud.full_clean()

    def test_conversacion_se_muestra_como_texto_plano(self):
        sesion = ChatSession.objects.create()
        ChatMessage.objects.create(
            session=sesion, role='assistant',
            content='El <a href="/aprende/x/" class="chat-glosario-term">estuco</a> &quot;premium&quot;',
        )
        self.solicitud.session = sesion
        self.solicitud.save()
        resp = self.client.get(reverse('admin_panel:solicitud_detalle', args=[self.solicitud.pk]))
        self.assertContains(resp, 'El estuco &quot;premium&quot;')  # comillas reales, re-escapadas al pintar
        self.assertNotContains(resp, 'chat-glosario-term')
        self.assertNotContains(resp, '&amp;quot;')
