from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.core import mail
from django.test import TestCase

from apps.apu.models import APU, APUItem
from apps.portal.models import ProjectInquiry
from apps.quotations.models import Quotation, SequenceCounter
from apps.quotations.numero import siguiente_numero_cotizacion
from apps.quotations.telefono import formatear_telefono_whatsapp

FAKE_PDF = b'%PDF-1.4 fake pdf content for tests'


def _mock_pdf(*args, **kwargs):
    """generar_pdf_cotizacion real depende de WeasyPrint, que no puede
    cargar sus librerias nativas en este entorno Windows (ver diagnostico
    de la Fase 2d) — se mockea para poder probar el resto del flujo."""
    return FAKE_PDF


class NumeroCotizacionTests(TestCase):
    def test_formato_y_secuencia(self):
        n1 = siguiente_numero_cotizacion()
        n2 = siguiente_numero_cotizacion()
        n3 = siguiente_numero_cotizacion()
        anio = SequenceCounter.objects.first().anio
        self.assertEqual(n1, f'COT-{anio}-0001')
        self.assertEqual(n2, f'COT-{anio}-0002')
        self.assertEqual(n3, f'COT-{anio}-0003')

    def test_una_sola_fila_de_contador_por_anio(self):
        siguiente_numero_cotizacion()
        siguiente_numero_cotizacion()
        self.assertEqual(SequenceCounter.objects.count(), 1)


class TelefonoWhatsappTests(TestCase):
    def test_diez_digitos_agrega_57(self):
        self.assertEqual(formatear_telefono_whatsapp('3001234567'), '573001234567')

    def test_con_mas_57_no_duplica(self):
        self.assertEqual(formatear_telefono_whatsapp('+57 300 123 4567'), '573001234567')

    def test_vacio_da_none(self):
        self.assertIsNone(formatear_telefono_whatsapp(''))
        self.assertIsNone(formatear_telefono_whatsapp(None))


@patch('apps.quotations.services.generar_pdf_cotizacion', side_effect=_mock_pdf)
class QuotationFlowTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('admin_q', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.trabajador = User.objects.create_user('trab_q', password='pass12345')
        self.trabajador.groups.add(Group.objects.get(name='Trabajador'))

        self.apu = APU.objects.create(
            creado_por=self.trabajador, nombre_proyecto='Proyecto Test',
            cliente_nombre='Cliente Test', cliente_telefono='3001234567',
            estado=APU.Estado.COMPLETO,
        )
        APUItem.objects.create(
            apu=self.apu, descripcion_libre='Material X', tipo_snapshot='material',
            cantidad=Decimal('1'), precio_unitario_snapshot=Decimal('100000'),
        )

        self.ca = self.client_class()
        self.ca.login(username='admin_q', password='pass12345')
        self.ct = self.client_class()
        self.ct.login(username='trab_q', password='pass12345')

    def test_trabajador_puede_generar_cotizacion(self, _mock):
        r = self.ct.post(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/', {'cliente_email': 'cliente@test.com'})
        self.assertEqual(r.status_code, 302)
        quotation = Quotation.objects.get(apu=self.apu)
        self.assertEqual(quotation.estado, Quotation.Estado.PENDIENTE_APROBACION)
        self.assertTrue(quotation.numero_cotizacion.startswith('COT-'))
        self.assertEqual(quotation.cliente_email, 'cliente@test.com')

    def test_no_se_puede_generar_dos_veces_para_el_mismo_apu(self, _mock):
        self.ct.post(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/', {'cliente_email': 'a@test.com'})
        r = self.ct.get(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/')
        # ya existe una pendiente -> redirige al detalle, no muestra el form de nuevo
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Quotation.objects.filter(apu=self.apu).count(), 1)

    def test_apu_no_completo_no_es_elegible(self, _mock):
        self.apu.estado = APU.Estado.BORRADOR
        self.apu.save()
        r = self.ca.get(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/')
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Quotation.objects.filter(apu=self.apu).exists())

    def test_trabajador_no_puede_aprobar_ni_rechazar(self, _mock):
        self.ct.post(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/', {'cliente_email': 'cliente@test.com'})
        quotation = Quotation.objects.get(apu=self.apu)

        r = self.ct.post(f'/admin-p8/cotizaciones/{quotation.pk}/aprobar/')
        self.assertEqual(r.status_code, 403)
        r = self.ct.post(f'/admin-p8/cotizaciones/{quotation.pk}/rechazar/', {'comentario': 'x'})
        self.assertEqual(r.status_code, 403)
        quotation.refresh_from_db()
        self.assertEqual(quotation.estado, Quotation.Estado.PENDIENTE_APROBACION)

    def test_aprobar_envia_correo_y_pasa_a_enviada(self, _mock):
        self.ca.post(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/', {'cliente_email': 'cliente@test.com'})
        quotation = Quotation.objects.get(apu=self.apu)

        r = self.ca.post(f'/admin-p8/cotizaciones/{quotation.pk}/aprobar/')
        self.assertEqual(r.status_code, 302)
        quotation.refresh_from_db()
        self.assertEqual(quotation.estado, Quotation.Estado.ENVIADA)
        self.assertEqual(quotation.aprobada_por, self.admin)
        self.assertIsNotNone(quotation.fecha_aprobacion)
        self.assertIsNotNone(quotation.fecha_envio_cliente)
        self.assertIsNone(quotation.ultimo_error_envio)

        self.assertEqual(len(mail.outbox), 1)
        enviado = mail.outbox[0]
        self.assertIn(quotation.numero_cotizacion, enviado.subject)
        self.assertEqual(enviado.to, ['cliente@test.com'])
        self.assertEqual(len(enviado.attachments), 1)
        nombre_adjunto, contenido, tipo = enviado.attachments[0]
        self.assertEqual(contenido, FAKE_PDF)
        self.assertEqual(tipo, 'application/pdf')

    def test_apu_sin_proyecto_inquiry_envia_normal_sin_tocar_solicitudes(self, _mock):
        # Addendum Módulo 3, Paso 3 — el APU de setUp() no tiene
        # proyecto_inquiry (comportamiento previo a este paso): el envío
        # debe funcionar exactamente igual, CO-12 es un no-op silencioso.
        self.assertIsNone(self.apu.proyecto_inquiry)
        self.ca.post(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/', {'cliente_email': 'cliente@test.com'})
        quotation = Quotation.objects.get(apu=self.apu)
        r = self.ca.post(f'/admin-p8/cotizaciones/{quotation.pk}/aprobar/')
        self.assertEqual(r.status_code, 302)
        quotation.refresh_from_db()
        self.assertEqual(quotation.estado, Quotation.Estado.ENVIADA)

    def test_aprobar_marca_solicitud_pendiente_como_contactada(self, _mock):
        # Cierre de la brecha CO-12: enviar la cotización es evidencia real
        # de que el equipo contactó al cliente de la solicitud de origen.
        inquiry = ProjectInquiry.objects.create(
            cliente_nombre='Cliente Test', estado=ProjectInquiry.EstadoSolicitud.PENDIENTE,
        )
        self.apu.proyecto_inquiry = inquiry
        self.apu.save(update_fields=['proyecto_inquiry'])

        self.ca.post(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/', {'cliente_email': 'cliente@test.com'})
        quotation = Quotation.objects.get(apu=self.apu)
        r = self.ca.post(f'/admin-p8/cotizaciones/{quotation.pk}/aprobar/')
        self.assertEqual(r.status_code, 302)

        inquiry.refresh_from_db()
        self.assertEqual(inquiry.estado, ProjectInquiry.EstadoSolicitud.CONTACTADO)

    def test_aprobar_no_reactiva_solicitud_ya_descartada(self, _mock):
        # Las transiciones de ProjectInquiry.estado son libres (ver
        # MODULO_3_COMPORTAMIENTO_REAL.md) — CO-12 no debe forzar hacia
        # adelante una decisión que el admin ya tomó.
        inquiry = ProjectInquiry.objects.create(
            cliente_nombre='Cliente Test', estado=ProjectInquiry.EstadoSolicitud.DESCARTADO,
        )
        self.apu.proyecto_inquiry = inquiry
        self.apu.save(update_fields=['proyecto_inquiry'])

        self.ca.post(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/', {'cliente_email': 'cliente@test.com'})
        quotation = Quotation.objects.get(apu=self.apu)
        self.ca.post(f'/admin-p8/cotizaciones/{quotation.pk}/aprobar/')

        inquiry.refresh_from_db()
        self.assertEqual(inquiry.estado, ProjectInquiry.EstadoSolicitud.DESCARTADO)

    @patch('apps.quotations.views.enviar_correo_cotizacion', side_effect=[RuntimeError('SMTP caído'), None])
    def test_fallo_de_envio_deja_aprobada_con_error_visible(self, _mock_send, _mock_pdf_arg):
        # side_effect con 2 valores: la 1ra llamada (al aprobar) falla, la
        # 2da (al reenviar) se comporta como un envio exitoso normal.
        self.ca.post(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/', {'cliente_email': 'cliente@test.com'})
        quotation = Quotation.objects.get(apu=self.apu)

        r = self.ca.post(f'/admin-p8/cotizaciones/{quotation.pk}/aprobar/')
        self.assertEqual(r.status_code, 302)
        quotation.refresh_from_db()
        self.assertEqual(quotation.estado, Quotation.Estado.APROBADA)  # NO enviada
        self.assertIn('SMTP caído', quotation.ultimo_error_envio)

        # reenviar recupera el flujo
        r = self.ca.post(f'/admin-p8/cotizaciones/{quotation.pk}/reenviar/')
        self.assertEqual(r.status_code, 302)
        quotation.refresh_from_db()
        self.assertEqual(quotation.estado, Quotation.Estado.ENVIADA)
        self.assertIsNone(quotation.ultimo_error_envio)

    def test_rechazar_exige_comentario_y_revierte_apu_a_borrador(self, _mock):
        self.ca.post(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/', {'cliente_email': 'cliente@test.com'})
        quotation = Quotation.objects.get(apu=self.apu)

        r = self.ca.post(f'/admin-p8/cotizaciones/{quotation.pk}/rechazar/', {'comentario': ''})
        quotation.refresh_from_db()
        self.assertEqual(quotation.estado, Quotation.Estado.PENDIENTE_APROBACION)  # sin comentario no rechaza

        r = self.ca.post(f'/admin-p8/cotizaciones/{quotation.pk}/rechazar/', {'comentario': 'Falta el baño 2'})
        self.assertEqual(r.status_code, 302)
        quotation.refresh_from_db()
        self.assertEqual(quotation.estado, Quotation.Estado.RECHAZADA)
        self.assertEqual(quotation.comentarios_admin, 'Falta el baño 2')

        self.apu.refresh_from_db()
        self.assertEqual(self.apu.estado, APU.Estado.BORRADOR)

    def test_regenerar_mantiene_numero_y_limpia_comentario(self, _mock):
        self.ca.post(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/', {'cliente_email': 'cliente@test.com'})
        quotation = Quotation.objects.get(apu=self.apu)
        self.ca.post(f'/admin-p8/cotizaciones/{quotation.pk}/rechazar/', {'comentario': 'Corregir precio'})
        numero_original = quotation.numero_cotizacion

        # el trabajador corrige y vuelve a marcar completo (accion propia de
        # apps/apu, acá solo se simula el efecto vía el modelo)
        self.apu.refresh_from_db()
        self.assertEqual(self.apu.estado, APU.Estado.BORRADOR)
        self.apu.estado = APU.Estado.COMPLETO
        self.apu.save()

        r = self.ca.get(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/')
        self.assertEqual(r.status_code, 200)  # elegible de nuevo (estaba rechazada)

        r = self.ca.post(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/', {'cliente_email': 'nuevo@test.com'})
        self.assertEqual(r.status_code, 302)

        quotation.refresh_from_db()
        self.assertEqual(quotation.numero_cotizacion, numero_original)  # mismo numero
        self.assertEqual(quotation.estado, Quotation.Estado.PENDIENTE_APROBACION)
        self.assertIsNone(quotation.comentarios_admin)
        self.assertEqual(quotation.cliente_email, 'nuevo@test.com')
        self.assertEqual(Quotation.objects.filter(apu=self.apu).count(), 1)  # no duplico

    def test_descarga_publica_sin_login(self, _mock):
        self.ca.post(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/', {'cliente_email': 'cliente@test.com'})
        quotation = Quotation.objects.get(apu=self.apu)

        anonimo = self.client_class()  # sin login

        # pendiente_aprobacion: no se comparte por este link
        r = anonimo.get(f'/cotizaciones/{quotation.public_token}/descargar/')
        self.assertEqual(r.status_code, 404)

        self.ca.post(f'/admin-p8/cotizaciones/{quotation.pk}/aprobar/')
        r = anonimo.get(f'/cotizaciones/{quotation.public_token}/descargar/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'application/pdf')
        self.assertEqual(b''.join(r.streaming_content), FAKE_PDF)

    def test_whatsapp_link_visible_solo_cuando_aprobada_o_enviada(self, _mock):
        self.ca.post(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/', {'cliente_email': 'cliente@test.com'})
        quotation = Quotation.objects.get(apu=self.apu)

        r = self.ca.get(f'/admin-p8/cotizaciones/{quotation.pk}/')
        self.assertNotIn('wa.me', r.content.decode('utf-8'))  # pendiente: sin link

        self.ca.post(f'/admin-p8/cotizaciones/{quotation.pk}/aprobar/')
        r = self.ca.get(f'/admin-p8/cotizaciones/{quotation.pk}/')
        content = r.content.decode('utf-8')
        self.assertIn('wa.me/573001234567', content)
        self.assertIn(str(quotation.public_token), content)


class ListadoCotizacionesTests(TestCase):
    """Búsqueda, orden y botón "Ver" (ícono de ojo) del listado."""

    def setUp(self):
        self.admin = User.objects.create_user('admin_lista_cot', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.login(username='admin_lista_cot', password='pass12345')
        for numero, proyecto, cliente in (('COT-T-1', 'Baño principal', 'Zoila'), ('COT-T-2', 'Fachada', 'Andrés')):
            apu = APU.objects.create(creado_por=self.admin, nombre_proyecto=proyecto, cliente_nombre=cliente,
                                     estado='completo')
            Quotation.objects.create(numero_cotizacion=numero, apu=apu, cliente_email='x@correo.com', pdf_file='x.pdf')

    def _numeros(self, url):
        return [q.numero_cotizacion for q in self.client.get(url).context['cotizaciones']]

    def test_busca_por_proyecto_cliente_o_numero(self):
        self.assertEqual(self._numeros('/admin-p8/cotizaciones/?q=fachada'), ['COT-T-2'])
        self.assertEqual(self._numeros('/admin-p8/cotizaciones/?q=zoila'), ['COT-T-1'])
        self.assertEqual(self._numeros('/admin-p8/cotizaciones/?q=T-2'), ['COT-T-2'])

    def test_ordena_por_cliente(self):
        self.assertEqual(self._numeros('/admin-p8/cotizaciones/?orden=cliente'), ['COT-T-2', 'COT-T-1'])

    def test_cada_fila_tiene_boton_ver(self):
        self.assertContains(self.client.get('/admin-p8/cotizaciones/'), 'data-lucide="eye"', count=2)
