# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/quotations/tests.py
# -----------------------------------------------------------------------------
# PRUEBAS de: cotizaciones, número, PDF y envío.
# Correr: python manage.py test apps.quotations.tests
# (las marcadas pytest: python -m pytest apps/quotations/tests.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
import json
import os
import subprocess
import sys
import tempfile
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.core import mail
from django.conf import settings
import threading
import unittest

from django.db import OperationalError, connection, connections
from django.test import SimpleTestCase, TestCase, TransactionTestCase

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


class NumeroConBaseBloqueadaTests(TestCase):
    def _bloqueada_las_primeras(self, veces):
        real = SequenceCounter.objects.get_or_create
        fallos = {'quedan': veces}

        def simulado(**kwargs):
            if fallos['quedan']:
                fallos['quedan'] -= 1
                raise OperationalError('database is locked')
            return real(**kwargs)
        return simulado

    def test_reintenta_y_no_repite_numeros(self):
        simulado = self._bloqueada_las_primeras(2)
        with patch.object(SequenceCounter.objects, 'get_or_create', side_effect=simulado), \
                patch('apps.quotations.numero.time.sleep') as espera:
            primero = siguiente_numero_cotizacion()
        segundo = siguiente_numero_cotizacion()
        self.assertEqual(espera.call_count, 2)
        self.assertTrue(primero.endswith('-0001'))
        self.assertTrue(segundo.endswith('-0002'))

    def test_si_sigue_bloqueada_termina_con_error_claro(self):
        error = OperationalError('database is locked')
        with patch.object(SequenceCounter.objects, 'get_or_create', side_effect=error), \
                patch('apps.quotations.numero.time.sleep'):
            with self.assertRaises(RuntimeError):
                siguiente_numero_cotizacion()

    def test_otro_error_de_base_no_se_reintenta(self):
        error = OperationalError('no such table')
        with patch.object(SequenceCounter.objects, 'get_or_create', side_effect=error), \
                patch('apps.quotations.numero.time.sleep') as espera:
            with self.assertRaises(OperationalError):
                siguiente_numero_cotizacion()
        espera.assert_not_called()


# En un proceso aparte, sobre una base en archivo y con las OPTIONS reales: la de
# los tests es en memoria, y ahí SQLite no se comporta igual con varios hilos.
SCRIPT_CONCURRENCIA = '''
import json, threading
import django
django.setup()
from django.core.management import call_command
from django.db import connection, connections
from apps.quotations.numero import siguiente_numero_cotizacion
call_command("migrate", verbosity=0)
with connection.cursor() as cursor:
    cursor.execute("PRAGMA journal_mode")
    modo = cursor.fetchone()[0]
connections.close_all()
numeros, errores = [], []
barrera = threading.Barrier(8)
def trabajar():
    try:
        barrera.wait()
        for _ in range(15):
            numeros.append(siguiente_numero_cotizacion())
    except Exception as exc:
        errores.append(repr(exc))
    finally:
        connections.close_all()
hilos = [threading.Thread(target=trabajar) for _ in range(8)]
[h.start() for h in hilos]
[h.join() for h in hilos]
print(json.dumps({"modo": modo, "numeros": numeros, "errores": errores}))
'''


class NumeroConcurrenteTests(SimpleTestCase):
    def test_varios_hilos_no_repiten_numeros_ni_fallan(self):
        with tempfile.TemporaryDirectory() as carpeta:
            env = {**os.environ, 'DJANGO_SETTINGS_MODULE': 'config.settings.development',
                   'DJANGO_SQLITE_PATH': os.path.join(carpeta, 'concurrencia.sqlite3'),
                   'DB_MOTOR': '',  # N53: esta prueba es del modo SQLite (vuelta atrás)
                   'CHATBOT_PRECARGAR': '0', 'PYTHONIOENCODING': 'utf-8'}
            r = subprocess.run([sys.executable, '-c', SCRIPT_CONCURRENCIA], cwd=settings.BASE_DIR, env=env,
                               capture_output=True, text=True, encoding='utf-8', timeout=240)
        self.assertEqual(r.returncode, 0, r.stderr)
        resultado = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual(resultado['modo'], 'wal')
        self.assertEqual(resultado['errores'], [])
        self.assertEqual(len(resultado['numeros']), 120)
        self.assertEqual(len(set(resultado['numeros'])), 120)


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

        self.apu = APU.objects.create(
            creado_por=self.admin, nombre_proyecto='Proyecto Test',
            cliente_nombre='Cliente Test', cliente_telefono='3001234567',
            estado=APU.Estado.COMPLETO,
        )
        APUItem.objects.create(
            apu=self.apu, descripcion_libre='Material X', tipo_snapshot='material',
            cantidad=Decimal('1'), precio_unitario_snapshot=Decimal('100000'),
        )

        self.ca = self.client_class()
        self.ca.login(username='admin_q', password='pass12345')

    def test_generar_cotizacion_queda_pendiente_de_revision(self, _mock):
        r = self.ca.post(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/', {'cliente_email': 'cliente@test.com'})
        self.assertEqual(r.status_code, 302)
        quotation = Quotation.objects.get(apu=self.apu)
        self.assertEqual(quotation.estado, Quotation.Estado.PENDIENTE_APROBACION)
        self.assertTrue(quotation.numero_cotizacion.startswith('COT-'))
        self.assertEqual(quotation.cliente_email, 'cliente@test.com')

    def test_no_se_puede_generar_dos_veces_para_el_mismo_apu(self, _mock):
        self.ca.post(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/', {'cliente_email': 'a@test.com'})
        r = self.ca.get(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/')
        # ya existe una pendiente -> redirige al detalle, no muestra el form de nuevo
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Quotation.objects.filter(apu=self.apu).count(), 1)

    def test_apu_no_completo_no_es_elegible(self, _mock):
        self.apu.estado = APU.Estado.BORRADOR
        self.apu.save()
        r = self.ca.get(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/')
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Quotation.objects.filter(apu=self.apu).exists())

    def test_sin_rol_ni_trabajador_experto_pueden_aprobar_ni_rechazar(self, _mock):
        # Aprobar y rechazar son solo del Administrador (v2.4).
        self.ca.post(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/', {'cliente_email': 'cliente@test.com'})
        quotation = Quotation.objects.get(apu=self.apu)
        for nombre, grupo in (('sin_rol_q', None), ('experto_q', 'Trabajador experto')):
            with self.subTest(grupo or 'sin rol'):
                usuario = User.objects.create_user(nombre, password='pass12345')
                if grupo:
                    usuario.groups.add(Group.objects.get(name=grupo))
                otro = self.client_class()
                otro.login(username=nombre, password='pass12345')
                r = otro.post(f'/admin-p8/cotizaciones/{quotation.pk}/aprobar/')
                self.assertEqual(r.status_code, 403)
                r = otro.post(f'/admin-p8/cotizaciones/{quotation.pk}/rechazar/', {'comentario': 'x'})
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

    @patch('apps.quotations.views.enviar_correo_cotizacion', side_effect=[None, RuntimeError('SMTP caído')])
    def test_fallo_al_reenviar_una_enviada_no_dice_que_quedo_aprobada(self, _mock_send, _mock_pdf_arg):
        # 1ra llamada (aprobar) envía bien; 2da (reenviar) falla.
        self.ca.post(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/', {'cliente_email': 'cliente@test.com'})
        quotation = Quotation.objects.get(apu=self.apu)
        self.ca.post(f'/admin-p8/cotizaciones/{quotation.pk}/aprobar/')
        quotation.refresh_from_db()
        self.assertEqual(quotation.estado, Quotation.Estado.ENVIADA)

        r = self.ca.post(f'/admin-p8/cotizaciones/{quotation.pk}/reenviar/', follow=True)
        textos = [str(m) for m in r.context['messages']]
        self.assertTrue(any('ya estaba enviada' in t and 'SMTP caído' in t for t in textos), textos)
        self.assertFalse(any('quedó aprobada' in t for t in textos), textos)
        quotation.refresh_from_db()
        self.assertEqual(quotation.estado, Quotation.Estado.ENVIADA)
        self.assertIn('SMTP caído', quotation.ultimo_error_envio)

    def test_fallo_de_aprobar_y_enviar_dice_que_quedo_aprobada(self, _mock_pdf_arg):
        with patch('apps.quotations.views.enviar_correo_cotizacion', side_effect=RuntimeError('SMTP caído')):
            self.ca.post(f'/admin-p8/cotizaciones/generar/{self.apu.pk}/', {'cliente_email': 'cliente@test.com'})
            quotation = Quotation.objects.get(apu=self.apu)
            r = self.ca.post(f'/admin-p8/cotizaciones/{quotation.pk}/aprobar/', follow=True)
        textos = [str(m) for m in r.context['messages']]
        self.assertTrue(any('quedó aprobada' in t for t in textos), textos)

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

        # se corrige el APU y se vuelve a marcar completo (accion propia de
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


@unittest.skipUnless(connection.vendor == 'postgresql', 'solo con DB_MOTOR=postgres')
class NumeroConcurrentePostgresTests(TransactionTestCase):
    """N53: 8 hilos con conexiones propias contra PostgreSQL (READ COMMITTED).
    Sin select_for_update() en apps/quotations/numero.py se repiten números."""

    def test_varios_hilos_no_repiten_numeros_ni_fallan(self):
        numeros, errores = [], []
        barrera = threading.Barrier(8)

        def trabajar():
            try:
                barrera.wait()
                for _ in range(15):
                    numeros.append(siguiente_numero_cotizacion())
            except Exception as exc:  # noqa: BLE001
                errores.append(repr(exc))
            finally:
                connections.close_all()

        hilos = [threading.Thread(target=trabajar) for _ in range(8)]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join()
        self.assertEqual(errores, [])
        self.assertEqual(len(numeros), 120)
        self.assertEqual(len(set(numeros)), 120)
        self.assertEqual(SequenceCounter.objects.get().ultimo_numero, 120)
