# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/test_correo.py  (N57B)
# -----------------------------------------------------------------------------
# PRUEBAS del envío de correo (apps/core/correo.py) con el backend locmem:
# cada disparador llega al destino correcto con enlaces de
# https://p8construcciones.dev, texto + HTML; nada para piloto/demo, sin
# correo ni sin autorización de datos; un fallo SMTP simulado no rompe la
# acción, queda en auditoría y el panel ofrece «Reenviar»; tras el commit;
# ajustes de producción (CORREO_ACTIVO) y el comando probar_correo.
# Correr: python manage.py test apps.core.test_correo
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
import smtplib
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.core import mail
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.agenda.models import Appointment
from apps.apu.models import APU
from apps.auditoria.models import EnvioCorreo
from apps.chatbot.models import AlertaConversacion, ChatSession, EventoAlerta
from apps.core import correo
from apps.core.origen import Origen
from apps.portal.models import ProjectInquiry
from apps.quotations.models import Quotation
from config.settings.correo import ajustes_correo, remitente

DOMINIO = 'https://p8construcciones.dev'
EQUIPO = 'equipo@p8.test'
ENVIO = 'django.core.mail.EmailMultiAlternatives.send'

AJUSTES = dict(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    URL_PUBLICA=DOMINIO, NOTIFICACIONES_ADMIN_EMAIL=EQUIPO,
    DEFAULT_FROM_EMAIL='p8 Construcción & Remodelación <cuenta@p8.test>',
    CORREO_RESPONDER_A='atencion@p8.test',
)


@override_settings(**AJUSTES)
class _Base(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('admin_correo', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.force_login(self.admin)
        self.sesion = ChatSession.objects.create(
            intake_state={'datos': {'autorizacion_datos_fecha': '2026-12-14T10:00:00+00:00'}})
        self.solicitud = ProjectInquiry.objects.create(
            session=self.sesion, cliente_nombre='Luisa Ortega', cliente_email='luisa@correo.com',
            cliente_telefono='3001110002', descripcion='Pintura de fachada',
            autorizacion_datos_fecha=timezone.now(),
        )
        self.cita = Appointment.objects.create(
            proyecto_inquiry=self.solicitud, titulo='Visita', ubicacion='Popayán', cliente_nombre='Luisa Ortega',
            cliente_email='luisa@correo.com', cliente_telefono='3001110002',
            fecha_hora=timezone.now() + timedelta(days=10),
        )

    def ultimo_envio(self, tipo):
        return EnvioCorreo.objects.filter(tipo=tipo).order_by('-id').first()

    def assertHtmlYTexto(self, mensaje, *contiene):
        self.assertEqual(len(mensaje.alternatives), 1)
        html, mime = mensaje.alternatives[0][:2]
        self.assertEqual(mime, 'text/html')
        for texto in contiene:
            self.assertIn(texto, mensaje.body)
            self.assertIn(texto, html)
        self.assertEqual(mensaje.from_email, 'p8 Construcción & Remodelación <cuenta@p8.test>')
        self.assertEqual(mensaje.reply_to, ['atencion@p8.test'])


class DisparadoresTests(_Base):

    def test_solicitud_del_chat_avisa_al_equipo_con_el_dominio(self):
        from apps.agenda.email import enviar_notificacion_cita_nueva
        enviar_notificacion_cita_nueva(self.cita)
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertEqual(m.to, [EQUIPO])
        self.assertHtmlYTexto(m, f'{DOMINIO}/admin-p8/solicitudes/{self.solicitud.pk}/')
        envio = self.ultimo_envio('cita_nueva')
        self.assertEqual((envio.estado, envio.objeto_tipo, envio.objeto_id), ('enviado', 'cita', self.cita.pk))
        self.assertEqual(envio.destino, 'eq***@p8.test')

    def test_confirmar_la_visita_avisa_al_equipo_y_al_cliente(self):
        resp = self.client.post(reverse('admin_panel:cita_confirmar', args=[self.cita.pk]), follow=True)
        self.assertEqual([m.to for m in mail.outbox], [[EQUIPO], ['luisa@correo.com']])
        self.assertHtmlYTexto(mail.outbox[0], f'{DOMINIO}/admin-p8/agenda/{self.cita.pk}/editar/')
        cliente = mail.outbox[1]
        self.assertIn('Confirmamos tu visita técnica', cliente.subject)
        from apps.agenda.disponibilidad import etiqueta_dia, etiqueta_rango_horas
        self.assertHtmlYTexto(cliente, 'Hola Luisa', etiqueta_dia(self.cita.fecha_hora).lower(),
                              etiqueta_rango_horas(self.cita.fecha_hora))
        self.assertContains(resp, 'Se le envió la fecha y hora por correo')
        self.assertContains(resp, 'Reenviar por correo')
        self.assertEqual(self.ultimo_envio('aviso_cita').parametros, {'aviso': 'confirmada'})

    def test_confirmar_otra_vez_o_reprogramar_no_repite_el_correo(self):
        self.client.post(reverse('admin_panel:cita_confirmar', args=[self.cita.pk]))
        self.assertEqual(len(mail.outbox), 2)
        mail.outbox.clear()
        # Volver a pulsar «Confirmar» con la visita ya confirmada: solo el aviso interno.
        self.client.post(reverse('admin_panel:cita_confirmar', args=[self.cita.pk]))
        self.assertEqual([m.to for m in mail.outbox], [[EQUIPO]])
        mail.outbox.clear()
        # Reprogramar (otro horario, sigue confirmada): nada sale solo.
        self.cita.refresh_from_db()
        self.cita.fecha_hora = self.cita.fecha_hora + timedelta(days=7)
        self.cita.save(update_fields=['fecha_hora'])
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(EnvioCorreo.objects.filter(tipo='aviso_cita').count(), 1)

    def test_confirmar_respeta_las_guardas_del_cliente(self):
        # Sin autorización de datos: la visita se confirma, al cliente no le sale nada.
        ProjectInquiry.objects.filter(pk=self.solicitud.pk).update(autorizacion_datos_fecha=None)
        self.sesion.intake_state = {'datos': {}}
        self.sesion.save()
        resp = self.client.post(reverse('admin_panel:cita_confirmar', args=[self.cita.pk]), follow=True)
        self.assertEqual([m.to for m in mail.outbox], [[EQUIPO]])
        envio = self.ultimo_envio('aviso_cita')
        self.assertEqual((envio.estado, envio.motivo),
                         ('omitido', 'El cliente no autorizó el tratamiento de datos.'))
        self.assertContains(resp, 'Ahora avísale al cliente por WhatsApp o por correo')
        # Sin correo del cliente.
        otra = Appointment.objects.create(titulo='Sin correo', cliente_nombre='Pedro', cliente_email='',
                                          fecha_hora=timezone.now() + timedelta(days=12))
        mail.outbox.clear()
        self.client.post(reverse('admin_panel:cita_confirmar', args=[otra.pk]))
        self.assertEqual([m.to for m in mail.outbox], [[EQUIPO]])

    def test_confirmar_piloto_no_escribe(self):
        ChatSession.objects.filter(pk=self.sesion.pk).update(origen=Origen.PILOTO)
        self.client.post(reverse('admin_panel:cita_confirmar', args=[self.cita.pk]))
        self.cita.refresh_from_db()
        self.assertEqual(self.cita.estado, Appointment.Estado.CONFIRMADA)
        self.assertEqual(len(mail.outbox), 0)

    def test_aviso_de_la_visita_al_cliente(self):
        for aviso, asunto in (('confirmada', 'Confirmamos tu visita técnica'),
                              ('reprogramada', 'Cambio de horario de tu visita técnica')):
            mail.outbox.clear()
            self.client.post(reverse('admin_panel:cita_avisar_correo', args=[self.cita.pk]), {'tipo': aviso})
            self.assertEqual(len(mail.outbox), 1)
            self.assertEqual(mail.outbox[0].to, ['luisa@correo.com'])
            self.assertIn(asunto, mail.outbox[0].subject)
            self.assertHtmlYTexto(mail.outbox[0], 'Hola Luisa')
            self.assertEqual(self.ultimo_envio('aviso_cita').parametros, {'aviso': aviso})

    def test_descarte_al_cliente(self):
        self.client.post(reverse('admin_panel:solicitud_gestion', args=[self.solicitud.pk]), {
            'estado': 'descartado', 'notas_internas': '', 'motivo_descarte': 'No cubrimos esa zona.',
            'avisar_por': 'correo'})
        self.assertEqual([m.to for m in mail.outbox], [['luisa@correo.com']])
        self.assertHtmlYTexto(mail.outbox[0], 'No cubrimos esa zona')

    def _cotizacion(self):
        apu = APU.objects.create(creado_por=self.admin, nombre_proyecto='Fachada', cliente_nombre='Luisa Ortega',
                                 proyecto_inquiry=self.solicitud, estado=APU.Estado.COMPLETO)
        cot = Quotation(numero_cotizacion='COT-2026-0901', apu=apu, cliente_email='luisa@correo.com',
                        estado=Quotation.Estado.PENDIENTE_APROBACION)
        cot.pdf_file.save('cot_prueba_n57b.pdf', ContentFile(b'%PDF-1.4 prueba'), save=False)
        cot.save()
        return cot

    def test_cotizacion_aprobada_con_pdf_y_enlace_publico(self):
        cot = self._cotizacion()
        self.client.post(reverse('admin_panel:cotizacion_aprobar', args=[cot.pk]))
        cot.refresh_from_db()
        self.assertEqual(cot.estado, Quotation.Estado.ENVIADA)
        self.assertEqual(len(mail.outbox), 1)
        m = mail.outbox[0]
        self.assertEqual(m.to, ['luisa@correo.com'])
        self.assertEqual([a[0] for a in m.attachments], ['COT-2026-0901.pdf'])
        self.assertHtmlYTexto(m, f'{DOMINIO}/cotizaciones/{cot.public_token}/descargar/')

    def test_alerta_al_equipo(self):
        from apps.chatbot.alertas import notificar_admin
        alerta = AlertaConversacion.objects.create(sesion=self.sesion, tipo='reclamo_empresa', nivel='alto',
                                                   motivo='Reclamo a la empresa')
        self.assertTrue(notificar_admin(alerta, 'http://127.0.0.1:8765/otro'))
        self.assertEqual([m.to for m in mail.outbox], [[EQUIPO]])
        self.assertHtmlYTexto(mail.outbox[0], f'{DOMINIO}/admin-p8/alertas/{alerta.pk}/')
        self.assertTrue(alerta.eventos.filter(tipo=EventoAlerta.Tipo.NOTIFICADA).exists())

    def test_auditoria_sin_contenido(self):
        from apps.agenda.avisos import enviar_aviso_correo
        enviar_aviso_correo(self.cita, 'confirmada')
        envio = self.ultimo_envio('aviso_cita')
        campos = {f.name for f in EnvioCorreo._meta.fields}
        self.assertFalse(campos & {'asunto', 'cuerpo', 'texto', 'html', 'contenido'})
        self.assertEqual(envio.destino, 'lu***@correo.com')
        self.assertNotIn('luisa@correo.com', str(envio.parametros) + envio.motivo)


class GuardasTests(_Base):

    def test_piloto_y_demo_no_envian_nada(self):
        from apps.agenda.avisos import enviar_aviso_correo
        from apps.agenda.email import enviar_notificacion_cita_nueva
        from apps.core.origen import EnvioBloqueado
        for origen in (Origen.PILOTO, Origen.DEMO):
            ChatSession.objects.filter(pk=self.sesion.pk).update(origen=origen)
            self.cita.refresh_from_db()
            enviar_notificacion_cita_nueva(self.cita)
            with self.assertRaises(EnvioBloqueado):
                enviar_aviso_correo(self.cita, 'confirmada')
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(set(EnvioCorreo.objects.values_list('estado', flat=True)), {'omitido'})

    def test_sin_autorizacion_de_datos_no_se_le_escribe_al_cliente(self):
        from apps.agenda.avisos import enviar_aviso_correo
        from apps.agenda.email import enviar_notificacion_cita_nueva
        ProjectInquiry.objects.filter(pk=self.solicitud.pk).update(autorizacion_datos_fecha=None)
        self.sesion.intake_state = {'datos': {}}
        self.sesion.save()
        self.cita.refresh_from_db()
        with self.assertRaises(correo.CorreoNoEnviado):
            enviar_aviso_correo(self.cita, 'confirmada')
        self.assertEqual(self.ultimo_envio('aviso_cita').motivo, 'El cliente no autorizó el tratamiento de datos.')
        # Al equipo sí: es el aviso interno de la solicitud.
        enviar_notificacion_cita_nueva(self.cita)
        self.assertEqual([m.to for m in mail.outbox], [[EQUIPO]])

    def test_cita_manual_sin_solicitud_si_se_avisa(self):
        from apps.agenda.avisos import enviar_aviso_correo
        manual = Appointment.objects.create(titulo='Manual', cliente_nombre='Pedro', cliente_email='pedro@correo.com',
                                            fecha_hora=timezone.now() + timedelta(days=3))
        enviar_aviso_correo(manual, 'confirmada')
        self.assertEqual([m.to for m in mail.outbox], [['pedro@correo.com']])

    def test_sin_correo_de_destino(self):
        self.assertEqual(correo.enviar('cita_confirmada', self.cita).estado, 'enviado')
        with override_settings(NOTIFICACIONES_ADMIN_EMAIL=''):
            r = correo.enviar('cita_confirmada', self.cita)
        self.assertEqual((r.estado, r.codigo), ('omitido', 'sin_destino'))
        self.cita.cliente_email = ''
        r = correo.enviar('aviso_cita', self.cita, parametros={'aviso': 'confirmada'})
        self.assertEqual((r.estado, r.codigo), ('omitido', 'sin_destino'))


class FallosTests(_Base):

    def test_fallo_smtp_no_rompe_el_chat(self):
        from apps.agenda.email import enviar_notificacion_cita_nueva
        with patch(ENVIO, side_effect=smtplib.SMTPServerDisconnected('Connection unexpectedly closed')):
            envio = enviar_notificacion_cita_nueva(self.cita)
        self.assertEqual(envio.resultado.estado, 'fallido')
        self.assertIn('SMTPServerDisconnected', self.ultimo_envio('cita_nueva').motivo)

    def test_fallo_al_confirmar_no_rompe_la_accion_y_se_reenvia(self):
        url_ficha = reverse('admin_panel:cita_editar', args=[self.cita.pk])
        with patch(ENVIO, side_effect=smtplib.SMTPAuthenticationError(535, b'Username and Password not accepted')):
            resp = self.client.post(reverse('admin_panel:cita_confirmar', args=[self.cita.pk]), follow=True)
        self.cita.refresh_from_db()
        self.assertEqual(self.cita.estado, Appointment.Estado.CONFIRMADA)
        self.assertContains(resp, 'no se pudo avisar al equipo por correo')
        envio = self.ultimo_envio('cita_confirmada')
        self.assertEqual(envio.estado, 'fallido')
        self.assertIn('Gmail rechazó el inicio de sesión', envio.motivo)
        ficha = self.client.get(url_ficha)
        self.assertContains(ficha, 'Correo no enviado: Aviso al equipo: visita confirmada')
        self.assertContains(ficha, reverse('admin_panel:correo_reenviar', args=[envio.pk]))
        # Reenviar, ya con el servidor bien: sale y el aviso desaparece.
        resp = self.client.post(reverse('admin_panel:correo_reenviar', args=[envio.pk]), {'volver': url_ficha})
        self.assertRedirects(resp, url_ficha, fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)
        nuevo = self.ultimo_envio('cita_confirmada')
        self.assertEqual((nuevo.estado, nuevo.reenvio), ('enviado', True))
        ficha = self.client.get(url_ficha)
        self.assertNotContains(ficha, 'Correo no enviado: Aviso al equipo')
        # El correo al cliente también falló al confirmar: queda su propio Reenviar.
        self.assertContains(ficha, 'Correo no enviado: Aviso al cliente: horario de la visita')
        cliente = self.ultimo_envio('aviso_cita')
        self.client.post(reverse('admin_panel:correo_reenviar', args=[cliente.pk]), {'volver': url_ficha})
        self.assertEqual(mail.outbox[-1].to, ['luisa@correo.com'])
        self.assertNotContains(self.client.get(url_ficha), 'Correo no enviado')

    def test_fallo_del_descarte_deja_la_solicitud_descartada(self):
        with patch(ENVIO, side_effect=TimeoutError('timed out')):
            resp = self.client.post(reverse('admin_panel:solicitud_gestion', args=[self.solicitud.pk]), {
                'estado': 'descartado', 'notas_internas': '', 'motivo_descarte': 'Sin cupo.', 'avisar_por': 'correo'},
                follow=True)
        self.solicitud.refresh_from_db()
        self.assertEqual(self.solicitud.estado, 'descartado')
        self.assertContains(resp, 'no se pudo enviar el correo')
        self.assertContains(resp, 'Correo no enviado: Aviso al cliente: solicitud descartada')

    def test_fallo_de_la_cotizacion_la_deja_aprobada(self):
        cot = DisparadoresTests._cotizacion(self)
        with patch(ENVIO, side_effect=smtplib.SMTPException('caído')):
            self.client.post(reverse('admin_panel:cotizacion_aprobar', args=[cot.pk]))
        cot.refresh_from_db()
        self.assertEqual(cot.estado, Quotation.Estado.APROBADA)
        self.assertIn('SMTPException', cot.ultimo_error_envio)
        self.assertEqual(self.ultimo_envio('cotizacion').estado, 'fallido')

    def test_auditoria_inmutable(self):
        correo.enviar('cita_confirmada', self.cita)
        envio = self.ultimo_envio('cita_confirmada')
        from django.core.exceptions import PermissionDenied
        with self.assertRaises(PermissionDenied):
            envio.save()
        with self.assertRaises(PermissionDenied):
            EnvioCorreo.objects.all().delete()


class TrasElCommitTests(_Base):

    def test_dentro_de_una_transaccion_sale_al_confirmar(self):
        with self.captureOnCommitCallbacks(execute=True):
            with transaction.atomic():
                envio = correo.enviar_tras_commit('cita_confirmada', self.cita)
                self.assertIsNone(envio.resultado)
                self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(envio.resultado.estado, 'enviado')
        self.assertEqual(len(mail.outbox), 1)

    def test_si_la_transaccion_se_deshace_no_sale(self):
        with self.captureOnCommitCallbacks(execute=True):
            try:
                with transaction.atomic():
                    correo.enviar_tras_commit('cita_confirmada', self.cita)
                    raise RuntimeError('se deshace')
            except RuntimeError:
                pass
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(EnvioCorreo.objects.exists())


class AjustesProduccionTests(TestCase):

    def test_apagado_es_archivo(self):
        a = ajustes_correo({'EMAIL_HOST_USER': 'c@gmail.com', 'EMAIL_HOST_PASSWORD': 'no-se-usa'}, Path('/p8'))
        self.assertFalse(a['CORREO_ACTIVO'])
        self.assertEqual(a['EMAIL_BACKEND'], 'django.core.mail.backends.filebased.EmailBackend')
        self.assertEqual(a['EMAIL_FILE_PATH'], Path('/p8') / 'logs_produccion' / 'correos')
        self.assertEqual(a['EMAIL_HOST_PASSWORD'], '')

    def test_activo_es_gmail_con_la_clave_solo_de_memoria(self):
        a = ajustes_correo({'CORREO_ACTIVO': '1', 'EMAIL_HOST_USER': 'cuenta@gmail.com',
                            'EMAIL_HOST_PASSWORD': 'la-del-archivo', 'CORREO_CLAVE_APP': 'la-de-memoria',
                            'CORREO_RESPONDER_A': 'atencion@p8.test'}, Path('/p8'))
        self.assertEqual((a['EMAIL_BACKEND'], a['EMAIL_HOST'], a['EMAIL_PORT'], a['EMAIL_USE_TLS'], a['EMAIL_TIMEOUT']),
                         ('django.core.mail.backends.smtp.EmailBackend', 'smtp.gmail.com', 587, True, 15))
        self.assertEqual(a['EMAIL_HOST_PASSWORD'], 'la-de-memoria')
        self.assertEqual(a['DEFAULT_FROM_EMAIL'], 'p8 Construcción & Remodelación <cuenta@gmail.com>')
        self.assertEqual(a['CORREO_RESPONDER_A'], 'atencion@p8.test')
        sin_clave = ajustes_correo({'CORREO_ACTIVO': '1', 'EMAIL_HOST_PASSWORD': 'la-del-archivo'}, Path('/p8'))
        self.assertEqual(sin_clave['EMAIL_HOST_PASSWORD'], '')


class RemitenteTests(TestCase):
    """DEFAULT_FROM_EMAIL tal como lo escriben a mano en .env.produccion."""

    def test_formatos_aceptados(self):
        esperado = 'p8 Construcción & Remodelación <p8.cuenta@gmail.com>'
        for valor in ('p8 Construcción & Remodelación <p8.cuenta@gmail.com>',
                      '"p8 Construcción & Remodelación p8.cuenta@gmail.com"',
                      'p8 Construcción & Remodelación p8.cuenta@gmail.com',
                      '"p8 Construcción & Remodelación" <p8.cuenta@gmail.com>',
                      "'p8 Construcción & Remodelación <p8.cuenta@gmail.com>'"):
            self.assertEqual(remitente(valor, 'otra@gmail.com'), esperado, valor)
        self.assertEqual(remitente('', 'p8.cuenta@gmail.com'), esperado)
        self.assertEqual(remitente('p8.cuenta@gmail.com', ''), 'p8.cuenta@gmail.com')

    def test_el_remitente_con_tildes_se_puede_enviar(self):
        valor = ajustes_correo({'CORREO_ACTIVO': '1', 'EMAIL_HOST_USER': 'p8.cuenta@gmail.com',
                                'DEFAULT_FROM_EMAIL': '"p8 Construcción & Remodelación p8.cuenta@gmail.com"'},
                               Path('/p8'))['DEFAULT_FROM_EMAIL']
        with override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
                               DEFAULT_FROM_EMAIL=valor):
            r = correo.enviar('prueba', None, para='destino@p8.test')
            self.assertEqual(r.estado, 'enviado', r.motivo)
            mensaje = mail.outbox[0].message()
        self.assertIn('<p8.cuenta@gmail.com>', mensaje['From'])


@override_settings(**AJUSTES)
class ProbarCorreoTests(TestCase):

    def test_envia_la_prueba(self):
        salida = StringIO()
        call_command('probar_correo', 'destino@p8.test', stdout=salida)
        self.assertIn('OK: correo de prueba', salida.getvalue())
        self.assertIn('de***@p8.test', salida.getvalue())
        self.assertEqual(mail.outbox[0].to, ['destino@p8.test'])
        self.assertIn(DOMINIO, mail.outbox[0].body)
        self.assertEqual(EnvioCorreo.objects.get().tipo, 'prueba')

    def test_destino_invalido(self):
        with self.assertRaises(CommandError):
            call_command('probar_correo', 'no-es-correo')

    def test_fallo_se_reporta(self):
        with patch(ENVIO, side_effect=smtplib.SMTPAuthenticationError(535, b'bad')):
            with self.assertRaisesMessage(CommandError, 'Gmail rechazó el inicio de sesión'):
                call_command('probar_correo', 'destino@p8.test')

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend', EMAIL_HOST='smtp.gmail.com',
                       EMAIL_PORT=587, EMAIL_USE_TLS=True, EMAIL_HOST_USER='cuenta@gmail.com',
                       EMAIL_HOST_PASSWORD='clave-de-prueba')
    def test_solo_login_no_envia(self):
        with patch('smtplib.SMTP') as smtp:
            salida = StringIO()
            call_command('probar_correo', '--solo-login', stdout=salida)
        self.assertIn('OK: login SMTP en smtp.gmail.com:587 como cuenta@gmail.com (no se envió nada)', salida.getvalue())
        conexion = smtp.return_value
        conexion.starttls.assert_called_once()
        conexion.login.assert_called_once_with('cuenta@gmail.com', 'clave-de-prueba')
        conexion.sendmail.assert_not_called()
        self.assertNotIn('clave-de-prueba', salida.getvalue())
        with patch('smtplib.SMTP') as smtp:
            smtp.return_value.login.side_effect = smtplib.SMTPAuthenticationError(535, b'bad')
            with self.assertRaisesMessage(CommandError, 'Gmail rechazó el inicio de sesión'):
                call_command('probar_correo', '--solo-login')
