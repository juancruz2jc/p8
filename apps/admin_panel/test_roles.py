# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/admin_panel/test_roles.py
# -----------------------------------------------------------------------------
# PRUEBAS de: los tres roles del panel (v2.4). Recorre la MATRIZ COMPLETA de
# apps/admin_panel/roles.py (cada rol x cada URL del panel: entra o 403),
# lo que el Trabajador experto no puede hacer ni por POST directo, el menú,
# la página 403, la auditoría de accesos denegados, el evento "revisada",
# el descarte, el comando asignar_rol y la migración de los grupos.
# Correr: python manage.py test apps.admin_panel.test_roles
# Si cambias la matriz a propósito, la prueba de la matriz se ajusta sola
# (lee PERMISOS); si una URL nueva no está en PERMISOS, falla a propósito.
# =============================================================================
import importlib
import shutil
import tempfile
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.apps import apps as django_apps
from django.contrib.auth.models import Group, User
from django.core.files.base import ContentFile
from django.core.management import CommandError, call_command
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.admin_panel import urls as panel_urls
from apps.admin_panel.roles import (
    ADMIN_GROUP, ASESOR_GROUP, EXPERTO_GROUP, PERMISOS, ROLES_PANEL, puede, rol_del_usuario,
)
from apps.agenda.models import Appointment
from apps.apu.models import APU, APUItem, APUMedicion
from apps.auditoria.models import AccesoDenegado
from apps.catalog.models import CatalogItem, CategoriaItem, CostParameter
from apps.chatbot.models import AlertaConversacion, ChatSession, SugerenciaSemanal
from apps.portal.models import ProjectInquiry
from apps.quotations.models import Quotation
from apps.requests_mgmt.models import EventoSolicitud

SIN_ROL = 'sin rol'
ROLES = (ADMIN_GROUP, ASESOR_GROUP, EXPERTO_GROUP, SIN_ROL)
SIN_PERMISO = ('login', 'logout')  # públicas: no pasan por la matriz
ENVIO = 'apps.quotations.views.enviar_correo_cotizacion'


def _usuario(rol: str, nombre: str | None = None) -> User:
    user = User.objects.create_user(nombre or f'u_{rol.replace(" ", "_").lower()}', password='pass12345')
    if rol != SIN_ROL:
        user.groups.add(Group.objects.get(name=rol))
    return user


class _Datos(TestCase):
    """Un objeto de cada tipo para poder abrir todas las URL del panel."""

    @classmethod
    def setUpTestData(cls):
        cls.usuarios = {rol: _usuario(rol) for rol in ROLES}
        admin = cls.usuarios[ADMIN_GROUP]
        cls.sesion = ChatSession.objects.create()
        cls.alerta = AlertaConversacion.objects.create(sesion=cls.sesion, tipo='reclamo_empresa', nivel='alto',
                                                       peso_nivel=3, subtipo='reclamo_empresa')
        cls.sugerencia = SugerenciaSemanal.objects.create(semana=timezone.localdate(), regla='S1', texto='Prueba')
        cls.solicitud = ProjectInquiry.objects.create(
            session=cls.sesion, cliente_nombre='Ana Torres', cliente_telefono='+573109876543',
            cliente_email='ana@correo.com',
        )
        cls.cita = Appointment.objects.create(
            proyecto_inquiry=cls.solicitud, titulo='Visita', ubicacion='Popayán', cliente_nombre='Ana Torres',
            cliente_email='ana@correo.com', cliente_telefono='+573109876543',
            fecha_hora=timezone.now() + timezone.timedelta(days=10),
        )
        # N57B: un correo fallido para «Reenviar».
        from apps.auditoria.models import EnvioCorreo
        cls.envio_correo = EnvioCorreo.objects.create(tipo='cita_confirmada', objeto_tipo='cita',
                                                      objeto_id=cls.cita.pk, estado='fallido', motivo='prueba')
        cls.categoria = CategoriaItem.objects.create(nombre='Pinturas')
        cls.item = CatalogItem.objects.create(nombre='Vinilo', unidad_medida='m2', tipo='material',
                                              categoria=cls.categoria, precio_base=Decimal('10000'))
        cls.parametro = CostParameter.objects.create(nombre='Imprevistos', tipo='porcentaje',
                                                     aplica_a='total_general', valor=Decimal('5'))
        # Borrador: las acciones de líneas y medidas responden 403 sobre un APU completo.
        cls.apu = APU.objects.create(creado_por=admin, proyecto_inquiry=cls.solicitud,
                                     nombre_proyecto='Baño', cliente_nombre='Ana Torres')
        cls.linea = APUItem.objects.create(apu=cls.apu, descripcion_libre='Mano de obra', cantidad=1,
                                           precio_unitario_snapshot=Decimal('100000'), tipo_snapshot='mano_de_obra')
        cls.medida = APUMedicion.objects.create(apu=cls.apu, tipo='lineal', valores={'longitud': 2},
                                                resultado=Decimal('2'), unidad='ml')
        # Completo y sin cotización: para "generar cotización".
        cls.apu_completo = APU.objects.create(creado_por=admin, nombre_proyecto='Cocina', cliente_nombre='Luis',
                                              estado=APU.Estado.COMPLETO)
        APUItem.objects.create(apu=cls.apu_completo, descripcion_libre='Obra', cantidad=1,
                               precio_unitario_snapshot=Decimal('50000'), tipo_snapshot='mano_de_obra')
        apu_cotizado = APU.objects.create(creado_por=admin, proyecto_inquiry=cls.solicitud,
                                          nombre_proyecto='Sala', cliente_nombre='Ana Torres',
                                          estado=APU.Estado.COMPLETO)
        cls.cotizacion = Quotation.objects.create(numero_cotizacion='COT-2026-0901', apu=apu_cotizado,
                                                  cliente_email='ana@correo.com')

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._media = tempfile.mkdtemp()
        cls._override = override_settings(MEDIA_ROOT=cls._media)
        cls._override.enable()
        cls.cotizacion.pdf_file.save('cot.pdf', ContentFile(b'%PDF-1.4 prueba'), save=True)

    @classmethod
    def tearDownClass(cls):
        cls._override.disable()
        shutil.rmtree(cls._media, ignore_errors=True)
        super().tearDownClass()

    def entrar(self, rol: str) -> None:
        self.client.force_login(self.usuarios[rol])


# Argumentos de cada URL del panel (las que no aparecen no llevan).
def _kwargs(c: _Datos) -> dict:
    return {
        'solicitud_detalle': {'pk': c.solicitud.pk}, 'solicitud_gestion': {'pk': c.solicitud.pk},
        'solicitud_agendar': {'pk': c.solicitud.pk}, 'conversacion_detalle': {'pk': c.sesion.pk},
        'solicitud_perfil': {'pk': c.solicitud.pk},
        'alerta_detalle': {'pk': c.alerta.pk}, 'alerta_gestion': {'pk': c.alerta.pk},
        'tablero_sugerencia': {'pk': c.sugerencia.pk},
        'categoria_row': {'pk': c.categoria.pk}, 'categoria_editar': {'pk': c.categoria.pk},
        'categoria_toggle': {'pk': c.categoria.pk},
        'item_row': {'pk': c.item.pk}, 'item_editar': {'pk': c.item.pk}, 'item_toggle': {'pk': c.item.pk},
        'catalogo_item_detalle': {'pk': c.item.pk},
        'parametro_row': {'pk': c.parametro.pk}, 'parametro_editar': {'pk': c.parametro.pk},
        'parametro_toggle': {'pk': c.parametro.pk},
        'apu_detalle': {'pk': c.apu.pk}, 'apu_marcar_completo': {'pk': c.apu.pk},
        'apu_enviar_cotizacion': {'pk': c.apu.pk}, 'apu_volver_borrador': {'pk': c.apu.pk},
        'apu_selector': {'apu_pk': c.apu.pk}, 'apu_medida_campos': {'apu_pk': c.apu.pk},
        'apu_medida_agregar': {'apu_pk': c.apu.pk}, 'apu_medida_eliminar': {'pk': c.medida.pk},
        'apu_item_agregar_catalogo': {'apu_pk': c.apu.pk}, 'apu_sugerencia_agregar': {'apu_pk': c.apu.pk},
        'apu_item_agregar_libre': {'apu_pk': c.apu.pk}, 'apu_item_agregar_libre_cancelar': {'apu_pk': c.apu.pk},
        'apu_item_row': {'pk': c.linea.pk}, 'apu_item_editar': {'pk': c.linea.pk},
        'apu_item_eliminar': {'pk': c.linea.pk},
        'apu_parametro_toggle': {'apu_pk': c.apu.pk, 'parametro_pk': c.parametro.pk},
        'cotizacion_generar': {'apu_pk': c.apu_completo.pk},
        'cotizacion_detalle': {'pk': c.cotizacion.pk}, 'cotizacion_aprobar': {'pk': c.cotizacion.pk},
        'cotizacion_rechazar': {'pk': c.cotizacion.pk}, 'cotizacion_reenviar': {'pk': c.cotizacion.pk},
        'cotizacion_pdf': {'pk': c.cotizacion.pk}, 'cotizacion_volver_editar': {'pk': c.cotizacion.pk},
        'cita_editar': {'pk': c.cita.pk}, 'cita_cancelar': {'pk': c.cita.pk}, 'cita_confirmar': {'pk': c.cita.pk},
        'cita_avisar_whatsapp': {'pk': c.cita.pk}, 'cita_avisar_correo': {'pk': c.cita.pk},
        'correo_reenviar': {'pk': c.envio_correo.pk},
    }


def _metodo(patron) -> str:
    """GET si la vista lo tiene (se abre la pantalla); si solo acepta POST,
    POST vacío (la acción, sin datos)."""
    return 'get' if hasattr(patron.callback.view_class, 'get') else 'post'


class MatrizCompletaTests(_Datos):

    def test_cada_url_del_panel_esta_en_la_matriz(self):
        nombres = {p.name for p in panel_urls.urlpatterns} - set(SIN_PERMISO)
        self.assertEqual(sorted(nombres - set(PERMISOS)), [], 'URL del panel sin fila en roles.PERMISOS')

    @patch(ENVIO)
    @patch('apps.quotations.services.generar_pdf_cotizacion', return_value=b'%PDF-1.4 prueba')
    def test_cada_rol_en_cada_url_entra_o_recibe_403(self, _pdf, _correo):
        """Permitido: 200 (o 302 si la vista redirige al terminar); no
        permitido: 403. Cada petición se deshace para que la siguiente vea
        los mismos datos."""
        argumentos = _kwargs(self)
        for patron in panel_urls.urlpatterns:
            if patron.name in SIN_PERMISO:
                continue
            url = reverse(f'admin_panel:{patron.name}', kwargs=argumentos.get(patron.name))
            metodo = _metodo(patron)
            for rol in ROLES:
                permitido = rol in PERMISOS[patron.name]
                with self.subTest(url=patron.name, rol=rol, metodo=metodo):
                    self.entrar(rol)
                    with transaction.atomic():
                        r = getattr(self.client, metodo)(url)
                        transaction.set_rollback(True)
                    if permitido:
                        self.assertIn(r.status_code, (200, 302), f'{rol} debería entrar a {patron.name}')
                    else:
                        self.assertEqual(r.status_code, 403, f'{rol} no debería entrar a {patron.name}')

    def test_anonimo_va_al_login(self):
        r = self.client.get(reverse('admin_panel:solicitudes'))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse('admin_panel:login'), r['Location'])
        self.assertFalse(AccesoDenegado.objects.exists())


class ExpertoNoApruebaNiEnviaTests(_Datos):
    """Ni con los botones ocultos ni mandando el POST a mano."""

    def setUp(self):
        self.entrar(EXPERTO_GROUP)

    @patch(ENVIO)
    def test_no_aprueba_rechaza_ni_reenvia_por_post_directo(self, correo):
        for nombre, datos in (('cotizacion_aprobar', {}), ('cotizacion_rechazar', {'comentario': 'x'}),
                              ('cotizacion_reenviar', {})):
            with self.subTest(nombre):
                r = self.client.post(reverse(f'admin_panel:{nombre}', args=[self.cotizacion.pk]), datos)
                self.assertEqual(r.status_code, 403)
        self.cotizacion.refresh_from_db()
        self.assertEqual(self.cotizacion.estado, Quotation.Estado.PENDIENTE_APROBACION)
        self.assertIsNone(self.cotizacion.aprobada_por)
        correo.assert_not_called()
        self.assertFalse(EventoSolicitud.objects.filter(tipo__in=['cotizacion_aprobada', 'cotizacion_rechazada',
                                                                  'cotizacion_enviada']).exists())

    @patch(ENVIO)
    def test_enviar_sin_revisar_desde_el_apu_es_403_y_no_crea_nada(self, correo):
        r = self.client.post(reverse('admin_panel:apu_enviar_cotizacion', args=[self.apu.pk]),
                             {'cliente_email': 'ana@correo.com', 'accion': 'enviar'})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(Quotation.objects.filter(apu=self.apu).exists())
        self.apu.refresh_from_db()
        self.assertEqual(self.apu.estado, APU.Estado.BORRADOR)
        correo.assert_not_called()

    @patch(ENVIO)
    @patch('apps.quotations.services.generar_pdf_cotizacion', return_value=b'%PDF-1.4 prueba')
    def test_enviar_a_aprobacion_la_deja_pendiente_sin_correo(self, _pdf, correo):
        r = self.client.post(reverse('admin_panel:apu_enviar_cotizacion', args=[self.apu.pk]),
                             {'cliente_email': 'ana@correo.com', 'accion': 'revisar'}, follow=True)
        q = Quotation.objects.get(apu=self.apu)
        self.assertEqual(q.estado, Quotation.Estado.PENDIENTE_APROBACION)
        correo.assert_not_called()
        self.assertContains(r, 'enviada a aprobación')
        self.assertNotContains(r, 'Aprobar y enviar')
        creada = self.solicitud.eventos.get(tipo='cotizacion_creada')
        self.assertEqual(creada.usuario, self.usuarios[EXPERTO_GROUP])

    def test_el_apu_muestra_enviar_a_aprobacion(self):
        r = self.client.get(reverse('admin_panel:apu_detalle', args=[self.apu.pk]))
        self.assertContains(r, 'Enviar a aprobación')
        self.assertNotContains(r, 'Enviar sin revisar')
        self.entrar(ADMIN_GROUP)
        r = self.client.get(reverse('admin_panel:apu_detalle', args=[self.apu.pk]))
        self.assertContains(r, 'Enviar sin revisar')

    @patch(ENVIO)
    def test_el_administrador_aprueba_y_queda_su_usuario(self, _correo):
        self.entrar(ADMIN_GROUP)
        self.client.post(reverse('admin_panel:cotizacion_aprobar', args=[self.cotizacion.pk]))
        aprobada = self.solicitud.eventos.get(tipo='cotizacion_aprobada')
        self.assertEqual(aprobada.usuario, self.usuarios[ADMIN_GROUP])

    def test_el_403_queda_en_la_auditoria_sin_la_query_string(self):
        self.client.post(reverse('admin_panel:cotizacion_aprobar', args=[self.cotizacion.pk]) + '?q=Ana+Torres')
        registro = AccesoDenegado.objects.get()
        self.assertEqual(registro.usuario, self.usuarios[EXPERTO_GROUP])
        self.assertEqual(registro.rol, EXPERTO_GROUP)
        self.assertEqual(registro.ruta, reverse('admin_panel:cotizacion_aprobar', args=[self.cotizacion.pk]))
        self.assertEqual((registro.metodo, registro.permiso), ('POST', 'cotizacion_aprobar'))
        self.assertNotIn('Ana', str(registro))
        with self.assertRaises(PermissionDenied):
            registro.save()
        with self.assertRaises(PermissionDenied):
            AccesoDenegado.objects.all().delete()

    def test_un_fallo_de_la_auditoria_no_cambia_el_403(self):
        with patch('apps.auditoria.denegados.AccesoDenegado.objects.create', side_effect=RuntimeError('disco')):
            r = self.client.post(reverse('admin_panel:cotizacion_aprobar', args=[self.cotizacion.pk]))
        self.assertEqual(r.status_code, 403)


class SolicitudesPorRolTests(_Datos):

    def _ficha(self):
        return self.client.get(reverse('admin_panel:solicitud_detalle', args=[self.solicitud.pk]))

    def test_revisada_solo_al_abrirla_administrador_o_asesor(self):
        self.entrar(EXPERTO_GROUP)
        r = self._ficha()
        self.assertFalse(self.solicitud.eventos.filter(tipo='revisada').exists())
        self.assertContains(r, 'Solo lectura para tu rol.')
        self.assertNotContains(r, reverse('admin_panel:solicitud_gestion', args=[self.solicitud.pk]))
        self.entrar(ASESOR_GROUP)
        self._ficha()
        revisada = self.solicitud.eventos.get(tipo='revisada')
        self.assertEqual(revisada.usuario, self.usuarios[ASESOR_GROUP])

    def test_el_asesor_marca_contactada_pero_no_descarta(self):
        self.entrar(ASESOR_GROUP)
        r = self._ficha()
        self.assertNotIn('descartado', [v for v, _ in r.context['gestion_form'].fields['estado'].choices])
        url = reverse('admin_panel:solicitud_gestion', args=[self.solicitud.pk])
        r = self.client.post(url, {'estado': 'descartado', 'motivo_descarte': 'x', 'notas_internas': '',
                                   'avisar_por': 'no'})
        self.assertEqual(r.status_code, 403)
        self.solicitud.refresh_from_db()
        self.assertEqual(self.solicitud.estado, 'pendiente')
        self.assertEqual(AccesoDenegado.objects.get().permiso, 'solicitud_descartar')
        self.client.post(url, {'estado': 'contactado', 'motivo_descarte': '', 'notas_internas': 'Llamé',
                               'avisar_por': 'no'})
        self.solicitud.refresh_from_db()
        self.assertEqual(self.solicitud.estado, 'contactado')

    def test_el_administrador_descarta(self):
        self.entrar(ADMIN_GROUP)
        self.client.post(reverse('admin_panel:solicitud_gestion', args=[self.solicitud.pk]),
                         {'estado': 'descartado', 'motivo_descarte': 'Sin cobertura', 'notas_internas': '',
                          'avisar_por': 'no'})
        self.solicitud.refresh_from_db()
        self.assertEqual(self.solicitud.estado, 'descartado')


class MenuYRolTests(_Datos):

    def _menu(self, rol):
        self.entrar(rol)
        r = self.client.get(reverse('admin_panel:dashboard'))
        return r, [i['key'] for i in r.context['nav_items']]

    def test_cada_rol_ve_solo_lo_suyo(self):
        esperado = {
            ADMIN_GROUP: ['dashboard', 'solicitudes', 'conversaciones', 'tablero', 'alertas', 'encuestas', 'agenda', 'apu',
                          'cotizaciones', 'catalogo', 'parametros_costo'],
            ASESOR_GROUP: ['dashboard', 'solicitudes', 'conversaciones', 'tablero', 'alertas', 'encuestas', 'agenda'],
            EXPERTO_GROUP: ['dashboard', 'solicitudes', 'apu', 'cotizaciones', 'catalogo', 'parametros_costo'],
        }
        for rol, claves in esperado.items():
            with self.subTest(rol):
                r, menu = self._menu(rol)
                self.assertEqual(menu, claves)
                self.assertEqual(r.context['user_role'], rol)

    def test_con_varios_grupos_vale_el_de_mayor_privilegio(self):
        user = _usuario(ASESOR_GROUP, 'varios')
        user.groups.add(Group.objects.get(name=EXPERTO_GROUP))
        self.assertEqual(rol_del_usuario(User.objects.get(pk=user.pk)), EXPERTO_GROUP)
        user.groups.add(Group.objects.get(name=ADMIN_GROUP))
        self.assertEqual(rol_del_usuario(User.objects.get(pk=user.pk)), ADMIN_GROUP)
        self.assertEqual(ROLES_PANEL[0], ADMIN_GROUP)

    def test_lo_que_no_esta_en_la_matriz_es_solo_del_administrador(self):
        self.assertTrue(puede(self.usuarios[ADMIN_GROUP], 'algo_nuevo'))
        self.assertFalse(puede(self.usuarios[ASESOR_GROUP], 'algo_nuevo'))
        self.assertFalse(puede(self.usuarios[SIN_ROL], 'dashboard'))

    def test_la_pagina_403_dice_el_rol_actual(self):
        self.entrar(ASESOR_GROUP)
        r = self.client.get(reverse('admin_panel:apu'))
        self.assertEqual(r.status_code, 403)
        self.assertContains(r, 'Tu rol actual: <strong>Asesor</strong>', status_code=403)
        self.assertContains(r, 'Volver al inicio del panel', status_code=403)
        self.entrar(SIN_ROL)
        r = self.client.get(reverse('admin_panel:dashboard'))
        self.assertContains(r, 'sin rol del panel', status_code=403)
        self.assertNotContains(r, 'Volver al inicio del panel', status_code=403)


class AsignarRolTests(TestCase):

    def test_deja_un_solo_rol_y_conserva_otros_grupos(self):
        user = _usuario(ADMIN_GROUP, 'pedro')
        otro = Group.objects.create(name='Boletín')
        user.groups.add(otro)
        salida = StringIO()
        call_command('asignar_rol', 'pedro', 'asesor', stdout=salida)
        nombres = set(user.groups.values_list('name', flat=True))
        self.assertEqual(nombres, {ASESOR_GROUP, 'Boletín'})
        self.assertIn('Asesor', salida.getvalue())
        call_command('asignar_rol', 'pedro', 'Trabajador experto', stdout=StringIO())
        self.assertEqual(set(user.groups.values_list('name', flat=True)), {EXPERTO_GROUP, 'Boletín'})

    def test_rol_invalido_lista_los_validos(self):
        _usuario(SIN_ROL, 'maria')
        with self.assertRaises(CommandError) as error:
            call_command('asignar_rol', 'maria', 'Trabajador')
        mensaje = str(error.exception)
        for valido in ('administrador', 'asesor', 'experto', ADMIN_GROUP, EXPERTO_GROUP):
            self.assertIn(valido, mensaje)

    def test_usuario_inexistente(self):
        with self.assertRaisesMessage(CommandError, 'No existe el usuario "nadie"'):
            call_command('asignar_rol', 'nadie', 'asesor')


class MigracionDeGruposTests(TestCase):

    def test_existen_los_tres_roles_y_no_el_retirado(self):
        for rol in ROLES_PANEL:
            self.assertTrue(Group.objects.filter(name=rol).exists(), rol)
        self.assertFalse(Group.objects.filter(name='Trabajador').exists())

    def test_la_reversa_solo_borra_grupos_sin_usuarios(self):
        migracion = importlib.import_module('apps.admin_panel.migrations.0003_crear_roles_asesor_y_experto')
        _usuario(ASESOR_GROUP, 'con_rol')
        migracion.borrar_grupos_vacios(django_apps, None)
        self.assertTrue(Group.objects.filter(name=ASESOR_GROUP).exists())
        self.assertFalse(Group.objects.filter(name=EXPERTO_GROUP).exists())
        migracion.crear_grupos(django_apps, None)
        self.assertTrue(Group.objects.filter(name=EXPERTO_GROUP).exists())
