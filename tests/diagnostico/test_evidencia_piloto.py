# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/diagnostico/test_evidencia_piloto.py  (N56)
# -----------------------------------------------------------------------------
# Pruebas del comando evidencia_piloto (apps/core/evidencia_piloto.py) y de
# las guardas de origen (apps/core/origen.py):
#   - --simular no escribe nada (ni en la base ni en disco);
#   - --aplicar borra SOLO los ids listados (con sus dependientes), marca la
#     lista demo, importa la ventana con claves nuevas y remapeo de FK,
#     conserva fechas, deja respaldo JSON y zip de los PDF verificados y
#     quita los PDF de media/ solo después del commit;
#   - rollback: ventana que no cuadra, lista incompleta o inexistente y una
#     falla en la verificación dejan la base y media/ como estaban;
#   - guardas: piloto y demo no envían correos ni arman WhatsApp, no ocupan
#     cupos de agenda, no cuentan en los límites y no generan alertas nuevas;
#   - panel: filtro ?origen= y etiqueta «Piloto»/«Demo».
# La "base de origen" es la misma base de pruebas (FuenteDjango) con los
# session_id cambiados, como si fuera otra base. Solo PostgreSQL.
# Probar: python manage.py test tests.diagnostico.test_evidencia_piloto --parallel 1
# =============================================================================
import json
import shutil
import tempfile
import uuid
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock, skipUnless
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group, User
from django.core import mail
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.admin_panel.roles import ADMIN_GROUP
from apps.agenda.models import Appointment
from apps.apu.models import APU
from apps.chatbot.models import (AlertaConversacion, ChatMessage, ChatSession, EncuestaSatisfaccion,
                                 EventoAlerta)
from apps.core import evidencia_piloto as ep
from apps.core.origen import EnvioBloqueado, Origen, es_simulado
from apps.portal.models import ProjectInquiry
from apps.quotations.models import Quotation
from apps.requests_mgmt.models import EventoSolicitud

BOGOTA = ZoneInfo('America/Bogota')
EN_VENTANA = datetime(2026, 12, 11, 15, 30, tzinfo=BOGOTA)
FUERA = datetime(2026, 11, 20, 9, 0, tzinfo=BOGOTA)
ES_POSTGRES = connection.vendor == 'postgresql'


class FuenteOtraBase(ep.FuenteDjango):
    """La misma base, pero con session_id distintos: como si fuera el archivo."""

    def __init__(self):
        super().__init__('default')
        self.base = 'archivo_de_prueba'
        self.uuids = {}

    def filas(self, sql, params=None):
        filas = super().filas(sql, params)
        if 'FROM chatbot_chatsession' in sql:
            for f in filas:
                f['session_id'] = self.uuids.setdefault(f['session_id'], str(uuid.uuid4()))
        return filas


def _fecha(modelo, pk, campo, valor):
    modelo.objects.filter(pk=pk).update(**{campo: valor})


@skipUnless(ES_POSTGRES, 'evidencia_piloto solo funciona con PostgreSQL')
class EvidenciaPilotoTests(TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='n56_'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.media = self.tmp / 'media'
        self.respaldos = self.tmp / 'respaldos' / 'n56'
        ajustes = override_settings(MEDIA_ROOT=str(self.media))
        ajustes.enable()
        self.addCleanup(ajustes.disable)
        self.equipo = User.objects.create_user('equipo_n56', password='x' * 12)

        # --- "Producción": prueba que se borra, demo que se conserva, real
        self.s_borrar = ChatSession.objects.create()
        ChatMessage.objects.create(session=self.s_borrar, role='user', content='hola prueba')
        self.i_borrar = ProjectInquiry.objects.create(session=self.s_borrar, cliente_nombre='QA')
        self.c_borrar = Appointment.objects.create(proyecto_inquiry=self.i_borrar, titulo='t', ubicacion='u',
                                                   cliente_nombre='QA')
        self.a_borrar = APU.objects.create(creado_por=self.equipo, proyecto_inquiry=self.i_borrar,
                                           nombre_proyecto='p', cliente_nombre='QA', estado='completo')
        self.pdf = 'cotizaciones/2026/COT-PRUEBA.pdf'
        (self.media / 'cotizaciones' / '2026').mkdir(parents=True)
        (self.media / self.pdf).write_bytes(b'%PDF-1.4 prueba')
        self.q_borrar = Quotation.objects.create(numero_cotizacion='COT-T-1', apu=self.a_borrar,
                                                 cliente_email='qa@example.com', pdf_file=self.pdf)
        self.e_borrar = EventoSolicitud.objects.create(solicitud=self.i_borrar, tipo='solicitud_creada')
        self.s_demo = ChatSession.objects.create()
        self.i_demo = ProjectInquiry.objects.create(session=self.s_demo, cliente_nombre='Dueño')
        self.c_demo = Appointment.objects.create(proyecto_inquiry=self.i_demo, titulo='d', ubicacion='u',
                                                 cliente_nombre='Dueño')
        self.s_real = ChatSession.objects.create()
        ChatMessage.objects.create(session=self.s_real, role='user', content='cliente real')
        for s in (self.s_borrar, self.s_demo, self.s_real):
            _fecha(ChatSession, s.pk, 'created_at', FUERA)
        for i in (self.i_borrar, self.i_demo):
            _fecha(ProjectInquiry, i.pk, 'fecha_creacion', FUERA)

        # --- "Archivo": la ventana del piloto
        self.p1 = ChatSession.objects.create(intake_state={'datos': {'autorizacion_datos_fecha': 'x'}})
        self.p2 = ChatSession.objects.create()
        for n, s in enumerate((self.p1, self.p1, self.p1, self.p2)):
            m = ChatMessage.objects.create(session=s, role='user' if n % 2 == 0 else 'assistant', content=f'mensaje {n}')
            _fecha(ChatMessage, m.pk, 'timestamp', EN_VENTANA + timedelta(minutes=n))
        self.pi = ProjectInquiry.objects.create(session=self.p1, cliente_nombre='Piloto Uno')
        self.pc = Appointment.objects.create(proyecto_inquiry=self.pi, titulo='visita', ubicacion='u',
                                             cliente_nombre='Piloto Uno', notas='llamar antes',
                                             fecha_hora=EN_VENTANA + timedelta(days=4))
        self.pe = EventoSolicitud.objects.create(solicitud=self.pi, tipo='revisada', usuario=self.equipo)
        self.enc = EncuestaSatisfaccion.objects.create(sesion=self.p1, solicitud=self.pi, calificacion=9,
                                                       recomendaria='si', momento='despues_de_envio')
        self.al = AlertaConversacion.objects.create(sesion=self.p2, tipo='frustracion')
        EventoAlerta.objects.create(alerta=self.al, tipo='creada', usuario=self.equipo)
        for s in (self.p1, self.p2):
            _fecha(ChatSession, s.pk, 'created_at', EN_VENTANA)
        _fecha(ProjectInquiry, self.pi.pk, 'fecha_creacion', EN_VENTANA)
        _fecha(EncuestaSatisfaccion, self.enc.pk, 'fecha', EN_VENTANA)
        self.lista = {
            'borrar': {SES: [self.s_borrar.pk], INQ: [self.i_borrar.pk], CITA: [self.c_borrar.pk],
                       APU_T: [self.a_borrar.pk], COT: [self.q_borrar.pk]},
            'demo': {SES: [self.s_demo.pk], INQ: [self.i_demo.pk], CITA: [self.c_demo.pk]},
        }

    def _p(self, aplicar, lista=None, esperado=(2, 4, 1, 1)):
        return ep.Parametros(desde=date(2026, 12, 10), hasta=date(2026, 12, 12), lista=lista or self.lista,
                             aplicar=aplicar, respaldos=self.respaldos, esperado=esperado)

    def _foto(self):
        return {m.__name__: sorted(m.objects.values_list('pk', flat=True))
                for m in (ChatSession, ChatMessage, ProjectInquiry, Appointment, APU, Quotation, EventoSolicitud,
                          EncuestaSatisfaccion, AlertaConversacion, EventoAlerta)} | {
            'origenes': sorted(ChatSession.objects.values_list('pk', 'origen'))}

    # ------------------------------------------------------------------ simular
    def test_simular_no_escribe_nada(self):
        antes = self._foto()
        r = ep.ejecutar(self._p(False), FuenteOtraBase())
        self.assertEqual(self._foto(), antes)
        self.assertFalse(self.respaldos.exists())
        self.assertTrue((self.media / self.pdf).exists())
        texto = '\n'.join(r.lineas)
        self.assertIn('SIMULACIÓN', texto)
        self.assertIn('conversaciones 2', texto)
        self.assertEqual(r.borrado[ep.MSG], [m.pk for m in self.s_borrar.messages.all()])
        # La conexión sigue usable para escribir (la transacción de solo lectura se deshizo).
        ChatSession.objects.create()

    # ------------------------------------------------------------------ aplicar
    def test_aplicar_borra_solo_lo_listado_marca_demo_e_importa_con_remapeo(self):
        with self.captureOnCommitCallbacks(execute=True):
            r = ep.ejecutar(self._p(True), FuenteOtraBase())
        # Borrado: lo listado y sus dependientes; nada más.
        self.assertFalse(ChatSession.objects.filter(pk=self.s_borrar.pk).exists())
        self.assertFalse(ChatMessage.objects.filter(session_id=self.s_borrar.pk).exists())
        for modelo, obj in ((ProjectInquiry, self.i_borrar), (Appointment, self.c_borrar), (APU, self.a_borrar),
                            (Quotation, self.q_borrar), (EventoSolicitud, self.e_borrar)):
            self.assertFalse(modelo.objects.filter(pk=obj.pk).exists(), modelo)
        self.assertEqual(ChatSession.objects.get(pk=self.s_real.pk).origen, Origen.REAL)
        self.assertEqual(self.s_real.messages.count(), 1)
        # Demo: solo cambia el origen.
        for modelo, obj in ((ChatSession, self.s_demo), (ProjectInquiry, self.i_demo), (Appointment, self.c_demo)):
            self.assertEqual(modelo.objects.get(pk=obj.pk).origen, Origen.DEMO)
        # Importado: claves nuevas, id_origen, fechas conservadas, FK remapeadas.
        nuevas = ChatSession.objects.filter(origen=Origen.PILOTO)
        self.assertEqual(sorted(nuevas.values_list('id_origen', flat=True)), sorted([self.p1.pk, self.p2.pk]))
        n1 = nuevas.get(id_origen=self.p1.pk)
        self.assertNotEqual(n1.pk, self.p1.pk)
        self.assertEqual(n1.created_at, EN_VENTANA)
        self.assertEqual(n1.intake_state, self.p1.intake_state)  # el ocultamiento depende de esto
        self.assertEqual(list(n1.messages.order_by('timestamp').values_list('content', 'timestamp')),
                         list(self.p1.messages.order_by('timestamp').values_list('content', 'timestamp')))
        ni = ProjectInquiry.objects.get(origen=Origen.PILOTO)
        self.assertEqual((ni.id_origen, ni.session_id, ni.fecha_creacion), (self.pi.pk, n1.pk, EN_VENTANA))
        nc = Appointment.objects.get(origen=Origen.PILOTO)
        self.assertEqual((nc.id_origen, nc.proyecto_inquiry_id, nc.estado), (self.pc.pk, ni.pk, 'cancelada'))
        self.assertTrue(nc.notas.startswith('Prueba piloto'))
        self.assertIn('llamar antes', nc.notas)
        self.assertEqual(EncuestaSatisfaccion.objects.exclude(pk=self.enc.pk).get().sesion_id, n1.pk)
        self.assertEqual(EventoSolicitud.objects.get(solicitud=ni).usuario, self.equipo)
        na = AlertaConversacion.objects.get(sesion__origen=Origen.PILOTO)
        self.assertEqual(na.sesion.id_origen, self.p2.pk)
        self.assertEqual(EventoAlerta.objects.filter(alerta=na).count(), 1)
        # Los originales de la "ventana" no se tocaron.
        self.assertEqual(ChatSession.objects.get(pk=self.p1.pk).origen, Origen.REAL)
        # Respaldos verificados y PDF fuera de media/ después del commit.
        eliminados = json.loads(Path(r.archivos['eliminados']).read_text(encoding='utf-8'))['tablas']
        self.assertEqual([f['id'] for f in eliminados[INQ]], [self.i_borrar.pk])
        self.assertEqual([f['id'] for f in eliminados[ep.EV]], [self.e_borrar.pk])
        with zipfile.ZipFile(r.archivos['zip_pdf']) as z:
            self.assertEqual(z.read(self.pdf), b'%PDF-1.4 prueba')
        self.assertFalse((self.media / self.pdf).exists())
        corr = json.loads(Path(r.archivos['correspondencia']).read_text(encoding='utf-8'))['tablas']
        self.assertEqual(corr[SES][str(self.p1.pk)], n1.pk)
        resumen = json.loads(Path(r.archivos['resumen']).read_text(encoding='utf-8'))
        self.assertNotIn('Piloto Uno', json.dumps(resumen))  # sin datos personales
        self.assertTrue(any('SHA-256' in v for v in r.verificaciones))

    def test_no_importa_dos_veces(self):
        with self.captureOnCommitCallbacks(execute=True):
            ep.ejecutar(self._p(True), FuenteOtraBase())
        with self.assertRaisesMessage(ep.ErrorEvidencia, 'ya tiene'):
            ep.ejecutar(self._p(True, lista={'borrar': {t: [] for t in ep.CLAVES_LISTA.values()},
                                              'demo': {t: [] for t in ep.CLAVES_DEMO.values()}},
                               esperado=None), FuenteOtraBase())

    # ------------------------------------------------------------------ rollback
    def _sin_cambios(self, antes):
        self.assertEqual(self._foto(), antes)
        self.assertTrue((self.media / self.pdf).exists())
        self.assertFalse(list(self.respaldos.glob('correspondencia_*')) if self.respaldos.exists() else [])

    def test_ventana_que_no_cuadra_no_toca_nada(self):
        antes = self._foto()
        with self.assertRaisesMessage(ep.ErrorEvidencia, 'no cuadra'):
            ep.ejecutar(self._p(True, esperado=(49, 1308, 27, 22)), FuenteOtraBase())
        self._sin_cambios(antes)
        self.assertFalse(self.respaldos.exists())

    def test_lista_incompleta_no_toca_nada(self):
        lista = json.loads(json.dumps(self.lista))
        lista['borrar'][CITA] = []  # la cita depende de una solicitud que se borra
        antes = self._foto()
        with self.assertRaisesMessage(ep.ErrorEvidencia, 'no están en la lista'):
            ep.ejecutar(self._p(True, lista=lista), FuenteOtraBase())
        self._sin_cambios(antes)

    def test_ids_inexistentes_o_en_las_dos_listas(self):
        for cambio, mensaje in (({'borrar': {SES: [999999]}}, 'no existen'),
                                ({'demo': {SES: [self.s_borrar.pk]}}, 'a la vez')):
            lista = json.loads(json.dumps(self.lista))
            for sec, d in cambio.items():
                for t, ids in d.items():
                    lista[sec][t] = lista[sec][t] + ids
            antes = self._foto()
            with self.subTest(mensaje=mensaje), self.assertRaisesMessage(ep.ErrorEvidencia, mensaje):
                ep.ejecutar(self._p(True, lista=lista), FuenteOtraBase())
            self._sin_cambios(antes)

    def test_falla_en_la_verificacion_deshace_todo(self):
        antes = self._foto()
        with mock.patch.object(ep, 'verificar', side_effect=ep.ErrorEvidencia('SHA-256 distinto (forzado)')):
            with self.captureOnCommitCallbacks(execute=True), self.assertRaisesMessage(ep.ErrorEvidencia, 'forzado'):
                ep.ejecutar(self._p(True), FuenteOtraBase())
        self._sin_cambios(antes)
        # El respaldo JSON y el zip se conservan (son copias); la correspondencia no.
        self.assertTrue(list(self.respaldos.glob('eliminados_*.json')))

    def test_detecta_un_cambio_fuera_de_la_lista(self):
        original = ep.importar

        def importar_y_tocar_otra_fila(p, datos, r):
            mapas = original(p, datos, r)
            ChatMessage.objects.filter(session=self.s_real).update(content='cambiado')
            return mapas
        antes = self._foto()
        with mock.patch.object(ep, 'importar', importar_y_tocar_otra_fila):
            with self.assertRaisesMessage(ep.ErrorEvidencia, 'fuera de la lista'):
                ep.ejecutar(self._p(True), FuenteOtraBase())
        self._sin_cambios(antes)
        self.assertEqual(self.s_real.messages.get().content, 'cliente real')

    def test_lista_desde_archivo(self):
        ruta = self.tmp / 'lista.json'
        ruta.write_text(json.dumps({'borrar': {'conversaciones': [3, 1]}, 'demo': {'solicitudes': [5]}}),
                        encoding='utf-8')
        lista = ep.leer_lista(ruta)
        self.assertEqual(lista['borrar'][SES], [1, 3])
        self.assertEqual(lista['demo'][INQ], [5])
        ruta.write_text(json.dumps({'borrar': {'mensajes': [1]}}), encoding='utf-8')
        with self.assertRaisesMessage(ep.ErrorEvidencia, 'desconocidas'):
            ep.leer_lista(ruta)


SES, INQ, CITA, APU_T, COT = ep.SES, ep.INQ, ep.CITA, ep.APU, ep.COT


@override_settings(NOTIFICACIONES_ADMIN_EMAIL='equipo@example.com',
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class GuardasDeOrigenTests(TestCase):

    def setUp(self):
        self.equipo = User.objects.create_user('equipo_guardas', password='x' * 12)
        self.sesion = ChatSession.objects.create(origen=Origen.PILOTO)
        self.solicitud = ProjectInquiry.objects.create(session=self.sesion, origen=Origen.PILOTO,
                                                       cliente_telefono='3101234567', cliente_email='c@example.com',
                                                       motivo_descarte='fuera de cobertura')
        lunes = timezone.localdate() + timedelta(days=(7 - timezone.localdate().weekday()) % 7 or 7)
        self.momento = timezone.make_aware(datetime.combine(lunes, datetime.min.time()).replace(hour=8))
        self.cita = Appointment.objects.create(proyecto_inquiry=self.solicitud, origen=Origen.PILOTO, titulo='t',
                                               ubicacion='u', cliente_nombre='P', cliente_telefono='3101234567',
                                               cliente_email='c@example.com', fecha_hora=self.momento,
                                               estado='confirmada')

    def test_origen_por_relacion(self):
        demo = ProjectInquiry.objects.create(origen=Origen.DEMO)
        cita_sin_origen_propio = Appointment.objects.create(proyecto_inquiry=demo, titulo='t', ubicacion='u',
                                                            cliente_nombre='D')
        apu = APU.objects.create(creado_por=self.equipo, proyecto_inquiry=demo, nombre_proyecto='p',
                                 cliente_nombre='D')
        cot = Quotation.objects.create(numero_cotizacion='COT-G-1', apu=apu, cliente_email='d@example.com',
                                       pdf_file='x.pdf')
        self.assertTrue(es_simulado(cita_sin_origen_propio))
        self.assertTrue(es_simulado(cot))
        self.assertFalse(es_simulado(ProjectInquiry.objects.create()))

    def test_sin_correos_ni_whatsapp(self):
        from apps.agenda.avisos import enviar_aviso_correo, url_whatsapp
        from apps.agenda.email import enviar_notificacion_cita_nueva, enviar_notificaciones_cita_confirmada
        from apps.chatbot.alertas import notificar_admin
        from apps.quotations.email import enviar_correo_cotizacion
        from apps.requests_mgmt.avisos import enviar_descarte_correo, url_whatsapp_descarte
        apu = APU.objects.create(creado_por=self.equipo, proyecto_inquiry=self.solicitud, nombre_proyecto='p',
                                 cliente_nombre='P')
        cot = Quotation.objects.create(numero_cotizacion='COT-G-2', apu=apu, cliente_email='c@example.com',
                                       pdf_file='x.pdf')
        for envio in (lambda: enviar_correo_cotizacion(cot), lambda: enviar_aviso_correo(self.cita, 'confirmada'),
                      lambda: enviar_descarte_correo(self.solicitud)):
            with self.assertRaises(EnvioBloqueado):
                envio()
        enviar_notificacion_cita_nueva(self.cita, 'https://p8/panel')
        enviar_notificaciones_cita_confirmada(self.cita, 'https://p8/panel')
        alerta = AlertaConversacion.objects.create(sesion=self.sesion, tipo='frustracion')
        self.assertFalse(notificar_admin(alerta, 'https://p8/panel'))
        self.assertIsNone(url_whatsapp(self.cita, 'confirmada'))
        self.assertIsNone(url_whatsapp_descarte(self.solicitud))
        self.assertEqual(mail.outbox, [])
        # Lo mismo con un registro real sí envía (la guarda no apaga todo).
        real = Appointment.objects.create(titulo='r', ubicacion='u', cliente_nombre='R', fecha_hora=self.momento,
                                          cliente_telefono='3101234567')
        enviar_notificacion_cita_nueva(real, 'https://p8/panel')
        self.assertEqual(len(mail.outbox), 1)
        self.assertIsNotNone(url_whatsapp(real, 'confirmada'))

    def test_no_ocupa_cupos_de_agenda(self):
        from apps.agenda.disponibilidad import cita_que_choca
        self.assertIsNone(cita_que_choca(self.momento))
        demo = Appointment.objects.create(origen=Origen.DEMO, titulo='d', ubicacion='u', cliente_nombre='D',
                                          fecha_hora=self.momento, estado='confirmada')
        self.assertIsNone(cita_que_choca(self.momento))
        real = Appointment.objects.create(titulo='r', ubicacion='u', cliente_nombre='R', fecha_hora=self.momento,
                                          estado='confirmada')
        self.assertEqual(cita_que_choca(self.momento), real)
        self.assertNotEqual(cita_que_choca(self.momento), demo)

    @override_settings(SEGURIDAD_SOLICITUDES_IP_DIA=2, SEGURIDAD_SOLICITUDES_CONTACTO_DIA=2)
    def test_no_cuenta_en_los_limites(self):
        from apps.chatbot import limites
        with mock.patch.object(limites, '_seguridad', return_value=True):
            for _ in range(3):
                ProjectInquiry.objects.create(origen=Origen.PILOTO, creado_por_ip='10.0.0.9',
                                              cliente_telefono='3109998877')
            self.assertTrue(limites.solicitud_permitida('3109998877', '', '10.0.0.9'))
            for _ in range(2):
                ProjectInquiry.objects.create(creado_por_ip='10.0.0.9')
            self.assertFalse(limites.solicitud_permitida('', '', '10.0.0.9'))

    def test_no_genera_alertas_de_abandono(self):
        from apps.chatbot import alertas
        hace = timezone.now() - timedelta(days=2)
        for origen in (Origen.PILOTO, Origen.REAL):
            s = ChatSession.objects.create(origen=origen)
            for n in range(4):
                ChatMessage.objects.create(session=s, role='user', content=f'hola {n}')
            ChatSession.objects.filter(pk=s.pk).update(updated_at=hace)
        alertas.sincronizar_abandonos()
        self.assertFalse(AlertaConversacion.objects.filter(sesion__origen=Origen.PILOTO).exists())
        self.assertTrue(AlertaConversacion.objects.filter(sesion__origen=Origen.REAL).exists())


class PanelOrigenTests(TestCase):

    def setUp(self):
        admin = User.objects.create_user('admin_n56', password='x' * 12)
        admin.groups.add(Group.objects.get(name=ADMIN_GROUP))
        self.client.force_login(admin)
        self.piloto = ChatSession.objects.create(origen=Origen.PILOTO)
        self.real = ChatSession.objects.create()
        self.sp = ProjectInquiry.objects.create(session=self.piloto, origen=Origen.PILOTO, cliente_nombre='Piloto P',
                                                cliente_telefono='3101234567')
        self.sd = ProjectInquiry.objects.create(origen=Origen.DEMO, cliente_nombre='Demo D')
        self.sr = ProjectInquiry.objects.create(cliente_nombre='Real R')
        self.cp = Appointment.objects.create(proyecto_inquiry=self.sp, origen=Origen.PILOTO, titulo='tp',
                                             ubicacion='u', cliente_nombre='Cita Piloto')
        self.cr = Appointment.objects.create(titulo='tr', ubicacion='u', cliente_nombre='Cita Real')

    def test_conversaciones_filtro_y_etiqueta(self):
        r = self.client.get(reverse('admin_panel:conversaciones'), {'origen': 'piloto'})
        self.assertEqual([c.pk for c in r.context['conversaciones']], [self.piloto.pk])
        self.assertContains(r, '>Piloto</span>', html=False)
        self.assertContains(r, 'name="origen"')
        todas = self.client.get(reverse('admin_panel:conversaciones'))
        self.assertEqual({c.pk for c in todas.context['conversaciones']}, {self.piloto.pk, self.real.pk})
        d = self.client.get(reverse('admin_panel:conversacion_detalle', args=[self.piloto.pk]))
        self.assertContains(d, '>Piloto</span>', html=False)

    def test_solicitudes_filtro_y_etiqueta(self):
        url = reverse('admin_panel:solicitudes')
        r = self.client.get(url, {'origen': 'demo', 'estado': 'todas'})
        self.assertEqual([s.pk for s in r.context['solicitudes']], [self.sd.pk])
        self.assertContains(r, '>Demo</span>', html=False)
        r = self.client.get(url, {'origen': 'real', 'estado': 'todas'})
        self.assertEqual([s.pk for s in r.context['solicitudes']], [self.sr.pk])
        self.assertNotContains(r, '>Piloto</span>', html=False)
        d = self.client.get(reverse('admin_panel:solicitud_detalle', args=[self.sp.pk]))
        self.assertContains(d, '>Piloto</span>', html=False)
        self.assertNotContains(d, 'wa.me/573101234567')  # sin WhatsApp al cliente
        self.assertNotContains(d, 'WhatsApp<span class="sr-only">')
        # La misma solicitud sin piloto (ni ella ni su conversación) sí lo tiene.
        real = ProjectInquiry.objects.create(cliente_nombre='Real T', cliente_telefono='3101234567')
        self.assertContains(self.client.get(reverse('admin_panel:solicitud_detalle', args=[real.pk])),
                            'wa.me/573101234567')

    def test_agenda_filtro_y_etiqueta(self):
        r = self.client.get(reverse('admin_panel:agenda'), {'origen': 'piloto'})
        nombres = [c.cliente_nombre for g in r.context['grupos'] for c in g['citas']]
        self.assertEqual(nombres, ['Cita Piloto'])
        self.assertContains(r, '>Piloto</span>', html=False)
        r = self.client.get(reverse('admin_panel:agenda'), {'origen': 'nada'})
        self.assertEqual(r.status_code, 200)  # valor desconocido = todos
