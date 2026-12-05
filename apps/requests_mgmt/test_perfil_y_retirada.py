# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/requests_mgmt/test_perfil_y_retirada.py
# -----------------------------------------------------------------------------
# PRUEBAS del panel para: perfil del cliente y prioridad estratégica
# (guardado al crear la solicitud, etiqueta, filtros, orden, corrección a
# mano por rol, evento "perfil_modificado", tabla del inicio, listado de
# conversaciones), cotización RETIRADA (no cuenta como rechazo) y la visita
# en solo lectura para el Trabajador experto.
# Correr: python manage.py test apps.requests_mgmt.test_perfil_y_retirada
# =============================================================================
import importlib
import json
from decimal import Decimal
from unittest.mock import patch

from django.apps import apps as django_apps
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.admin_panel.roles import ADMIN_GROUP, ASESOR_GROUP, EXPERTO_GROUP
from apps.admin_panel.test_roles import _usuario
from apps.agenda.models import Appointment
from apps.apu.models import APU
from apps.chatbot.agenda_falsa import PRIMERA_FRANJA, AgendaFalsa
from apps.chatbot.engine import router as chatbot_router
from apps.chatbot.models import ChatSession
from apps.portal.models import ProjectInquiry
from apps.quotations.models import Quotation
from apps.requests_mgmt.models import EventoSolicitud

P = ProjectInquiry.PerfilCliente
TIPO = EventoSolicitud.Tipo


class _Base(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.admin = _usuario(ADMIN_GROUP)
        cls.asesor = _usuario(ASESOR_GROUP)
        cls.experto = _usuario(EXPERTO_GROUP)
        cls.sesion = ChatSession.objects.create(resultado=ChatSession.Resultado.SOLICITUD)
        cls.solicitud = ProjectInquiry.objects.create(
            session=cls.sesion, cliente_nombre='Ana Torres', cliente_telefono='+573109876543',
            cliente_email='ana@correo.com', perfil_cliente=P.PROPIETARIO_VIVIENDA,
            perfil_origen=ProjectInquiry.PerfilOrigen.PREGUNTADO, puntaje=40, nivel='Calificado',
        )

    def url_perfil(self, solicitud=None):
        return reverse('admin_panel:solicitud_perfil', args=[(solicitud or self.solicitud).pk])

    def eventos(self, tipo, solicitud=None):
        return EventoSolicitud.objects.filter(solicitud=solicitud or self.solicitud, tipo=tipo)


class CorreccionManualDelPerfilTests(_Base):

    def test_administrador_y_asesor_corrigen_y_queda_el_evento(self):
        for usuario, perfil in ((self.admin, P.ENTIDAD_PUBLICA), (self.asesor, P.INTERMEDIARIO)):
            with self.subTest(usuario=usuario.username):
                self.client.force_login(usuario)
                r = self.client.post(self.url_perfil(), {'perfil_cliente': perfil})
                self.assertRedirects(r, reverse('admin_panel:solicitud_detalle', args=[self.solicitud.pk]),
                                     fetch_redirect_response=False)
                self.solicitud.refresh_from_db()
                self.assertEqual(self.solicitud.perfil_cliente, perfil)
                self.assertEqual(self.solicitud.perfil_origen, 'manual')
                evento = self.eventos(TIPO.PERFIL_MODIFICADO).latest('pk')
                self.assertEqual(evento.usuario, usuario)
        eventos = list(self.eventos(TIPO.PERFIL_MODIFICADO).order_by('pk'))
        self.assertEqual(len(eventos), 2)
        self.assertEqual(eventos[0].detalle, 'De «Propietario de vivienda» a «Entidad pública»; '
                                             'prioridad estratégica: alta')
        self.assertTrue(eventos[1].detalle.startswith('De «Entidad pública» a «Intermediario'))
        self.assertEqual(self.solicitud.prioridad_estrategica, 'normal', 'intermediario sin umbrales: normal')

    def test_el_experto_recibe_403_y_no_cambia_nada(self):
        self.client.force_login(self.experto)
        r = self.client.post(self.url_perfil(), {'perfil_cliente': P.EMPRESA_PRIVADA})
        self.assertEqual(r.status_code, 403)
        self.solicitud.refresh_from_db()
        self.assertEqual((self.solicitud.perfil_cliente, self.solicitud.perfil_origen),
                         (P.PROPIETARIO_VIVIENDA, 'preguntado'))
        self.assertFalse(self.eventos(TIPO.PERFIL_MODIFICADO).exists())

    def test_mismo_perfil_o_valor_invalido_no_registran_nada(self):
        self.client.force_login(self.admin)
        self.client.post(self.url_perfil(), {'perfil_cliente': P.PROPIETARIO_VIVIENDA})
        self.client.post(self.url_perfil(), {'perfil_cliente': 'jefe_de_estado'})
        self.solicitud.refresh_from_db()
        self.assertEqual(self.solicitud.perfil_origen, 'preguntado')
        self.assertFalse(self.eventos(TIPO.PERFIL_MODIFICADO).exists())

    def test_corregir_no_cambia_puntaje_ni_nivel(self):
        self.client.force_login(self.admin)
        self.client.post(self.url_perfil(), {'perfil_cliente': P.EMPRESA_PRIVADA})
        self.solicitud.refresh_from_db()
        self.assertEqual((self.solicitud.puntaje, self.solicitud.nivel), (40, 'Calificado'))
        self.assertEqual(self.solicitud.prioridad_estrategica, 'alta')

    @override_settings(OPORTUNIDAD_GRANDE_M2='100')
    def test_la_prioridad_se_recalcula_con_los_umbrales(self):
        self.solicitud.area_m2 = Decimal('150')
        self.solicitud.save(update_fields=['area_m2'])
        self.client.force_login(self.asesor)
        self.client.post(self.url_perfil(), {'perfil_cliente': P.PROPIETARIO_NEGOCIO})
        self.solicitud.refresh_from_db()
        self.assertEqual(self.solicitud.prioridad_estrategica, 'alta')

    def test_la_ficha_muestra_el_formulario_solo_a_quien_puede_corregir(self):
        url = reverse('admin_panel:solicitud_detalle', args=[self.solicitud.pk])
        for usuario, con_formulario in ((self.admin, True), (self.asesor, True), (self.experto, False)):
            with self.subTest(usuario=usuario.username):
                self.client.force_login(usuario)
                r = self.client.get(url)
                self.assertContains(r, 'Perfil del cliente')
                self.assertContains(r, 'Propietario de vivienda')
                if con_formulario:
                    self.assertContains(r, self.url_perfil())
                else:
                    self.assertNotContains(r, self.url_perfil())


class ListadoFiltrosYOrdenTests(_Base):

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        crear = ProjectInquiry.objects.create
        cls.alta = crear(cliente_nombre='Alcaldía', perfil_cliente=P.ENTIDAD_PUBLICA, prioridad_estrategica='alta',
                         puntaje=10)
        cls.normal_puntaje_alto = crear(cliente_nombre='Puntaje alto', perfil_cliente=P.PROPIETARIO_NEGOCIO,
                                        puntaje=90)
        cls.urgente = crear(cliente_nombre='Gotera', urgencia_detectada=ProjectInquiry.Urgencia.CRITICA, puntaje=5)

    def nombres(self, query=''):
        self.client.force_login(self.admin)
        r = self.client.get(reverse('admin_panel:solicitudes') + query)
        return [s.cliente_nombre for s in r.context['solicitudes']]

    def test_orden_urgente_luego_estrategica_luego_puntaje(self):
        self.assertEqual(self.nombres(), ['Gotera', 'Alcaldía', 'Puntaje alto', 'Ana Torres'])

    def test_filtros_por_perfil_y_prioridad(self):
        self.assertEqual(self.nombres('?perfil=entidad_publica'), ['Alcaldía'])
        self.assertEqual(self.nombres('?prioridad=alta'), ['Alcaldía'])
        self.assertEqual(self.nombres('?perfil=propietario_negocio&prioridad=alta'), [])
        self.assertEqual(len(self.nombres('?perfil=inventado')), 4, 'valor desconocido: sin filtro')

    def test_etiquetas_y_filtros_en_la_pagina(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse('admin_panel:solicitudes') + '?perfil=entidad_publica')
        self.assertContains(r, 'Entidad pública')
        self.assertContains(r, 'Estratégica</span>', html=False)
        self.assertContains(r, 'name="perfil"')
        self.assertContains(r, '&perfil=entidad_publica')  # se mantiene en las pestañas

    def test_tabla_del_inicio_por_perfil_y_prioridad(self):
        self.client.force_login(self.admin)
        tabla = self.client.get(reverse('admin_panel:dashboard')).context['solicitudes_por_perfil']
        filas = {f['perfil']: [c['conteo'] for c in f['celdas']] for f in tabla['filas']}
        self.assertEqual(tabla['columnas'], ['Normal', 'Alta'])
        self.assertEqual(filas['entidad_publica'], [0, 1])
        self.assertEqual(filas['propietario_vivienda'], [1, 0])
        self.assertEqual(filas['por_definir'], [1, 0])
        self.assertEqual(tabla['total'], 4)

    def test_conversaciones_muestra_el_perfil_si_hay_solicitud(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse('admin_panel:conversaciones'))
        self.assertContains(r, 'Propietario de vivienda')


class PerfilAlCrearLaSolicitudTests(TestCase):
    """Fin a fin por la API del widget: el perfil detectado se guarda con su
    origen y la prioridad estratégica."""

    def conversar(self, pasos):
        session_id = ''
        with patch.object(chatbot_router._manager, 'agenda', AgendaFalsa()):
            for paso in pasos:
                r = self.client.post('/chatbot/api/mensaje/', content_type='application/json',
                                     data=json.dumps({'message': paso, 'session_id': session_id}))
                session_id = r.json()['session_id']

    def test_detectado_se_guarda_con_prioridad_alta(self):
        self.conversar(['quiero cotizar para el hotel de mi familia', 'plomeria_electricidad', '13a',
                        '__seguimos__', '__ir_cotizacion__', '__acepto_datos__', '__sin_mapa__', 'Popayán',
                        'urbana', 'Carrera 9 # 4-35', 'no', '80 m2', '2 meses', 'no', 'Ana Torres', '3109876543',
                        'hotel@correo.com', '__confirmar_resumen__', PRIMERA_FRANJA])
        s = ProjectInquiry.objects.get(cliente_email='hotel@correo.com')
        self.assertEqual((s.perfil_cliente, s.perfil_origen, s.prioridad_estrategica),
                         ('empresa_privada', 'detectado', 'alta'))

    def test_preguntado_se_guarda(self):
        self.conversar(['quiero cotizar', 'plomeria_electricidad', '13a', '__seguimos__', '__ir_cotizacion__',
                        '__acepto_datos__', '__sin_mapa__', 'Popayán', 'urbana', 'Carrera 9 # 4-35', 'no', '80 m2',
                        '2 meses', 'no', 'Ana Torres', '3109876543', 'casa@correo.com', 'en mi casa',
                        '__confirmar_resumen__', PRIMERA_FRANJA])
        s = ProjectInquiry.objects.get(cliente_email='casa@correo.com')
        self.assertEqual((s.perfil_cliente, s.perfil_origen, s.prioridad_estrategica),
                         ('propietario_vivienda', 'preguntado', 'normal'))


class CotizacionRetiradaTests(_Base):

    def setUp(self):
        apu = APU.objects.create(creado_por=self.admin, proyecto_inquiry=self.solicitud, nombre_proyecto='Baño',
                                 cliente_nombre='Ana Torres', estado=APU.Estado.COMPLETO)
        self.q = Quotation.objects.create(numero_cotizacion='COT-2026-0777', apu=apu, cliente_email='ana@correo.com',
                                          estado=Quotation.Estado.PENDIENTE_APROBACION)
        self.client.force_login(self.admin)

    def test_volver_a_editar_registra_retirada_y_no_rechazo(self):
        self.client.post(reverse('admin_panel:cotizacion_volver_editar', args=[self.q.pk]))
        self.q.refresh_from_db()
        self.assertEqual((self.q.estado, self.q.retirada, self.q.estado_panel), ('rechazada', True, 'retirada'))
        self.assertEqual(self.q.get_estado_panel_display(), 'Retirada para corregir el APU')
        self.assertTrue(self.eventos(TIPO.COTIZACION_RETIRADA).exists())
        self.assertFalse(self.eventos(TIPO.COTIZACION_RECHAZADA).exists())
        lista = self.client.get(reverse('admin_panel:cotizaciones'))
        self.assertContains(lista, '>Retirada</span>', html=False)
        self.assertNotContains(lista, '>Rechazada</span>', html=False)
        ficha = self.client.get(reverse('admin_panel:solicitud_detalle', args=[self.solicitud.pk]))
        self.assertContains(ficha, 'Cotización retirada para corregir el APU')
        self.assertNotContains(ficha, '>Rechazada</span>', html=False)

    def test_el_rechazo_del_aprobador_sigue_siendo_rechazo(self):
        self.client.post(reverse('admin_panel:cotizacion_rechazar', args=[self.q.pk]),
                         {'comentario': 'Faltan materiales'})
        self.q.refresh_from_db()
        self.assertEqual((self.q.estado, self.q.retirada, self.q.estado_panel), ('rechazada', False, 'rechazada'))
        self.assertTrue(self.eventos(TIPO.COTIZACION_RECHAZADA).exists())
        self.assertFalse(self.eventos(TIPO.COTIZACION_RETIRADA).exists())

    def test_la_migracion_marca_las_viejas_sin_tocar_el_historial(self):
        migracion = importlib.import_module('apps.quotations.migrations.0003_marcar_retiradas_existentes')
        Quotation.objects.filter(pk=self.q.pk).update(estado='rechazada',
                                                      comentarios_admin=migracion.COMENTARIO_RETIRADA)
        evento_viejo = EventoSolicitud.objects.create(solicitud=self.solicitud, tipo=TIPO.COTIZACION_RECHAZADA,
                                                      detalle='COT-2026-0777')
        migracion.marcar_retiradas(django_apps, None)
        self.q.refresh_from_db()
        self.assertTrue(self.q.retirada)
        evento_viejo.refresh_from_db()
        self.assertEqual(evento_viejo.tipo, TIPO.COTIZACION_RECHAZADA, 'los eventos guardados no se tocan')


class VisitaParaElExpertoTests(_Base):

    def test_ve_fecha_y_direccion_sin_enlace_a_la_agenda(self):
        fecha = timezone.now() + timezone.timedelta(days=7)
        cita = Appointment.objects.create(
            proyecto_inquiry=self.solicitud, titulo='Visita', ubicacion='Carrera 9 # 4-35, Popayán',
            cliente_nombre='Ana Torres', fecha_hora=fecha, estado=Appointment.Estado.CONFIRMADA,
        )
        self.client.force_login(self.experto)
        r = self.client.get(reverse('admin_panel:solicitud_detalle', args=[self.solicitud.pk]))
        self.assertContains(r, 'Dirección de la visita:')
        self.assertContains(r, 'Carrera 9 # 4-35, Popayán')
        self.assertContains(r, timezone.localtime(fecha).strftime('%d/%m/%Y'))
        self.assertNotContains(r, reverse('admin_panel:cita_editar', args=[cita.pk]))
        self.assertNotContains(r, reverse('admin_panel:agenda'))
        self.assertEqual(self.client.get(reverse('admin_panel:cita_editar', args=[cita.pk])).status_code, 403)
