# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/requests_mgmt/tests.py
# -----------------------------------------------------------------------------
# PRUEBAS de: bandeja de solicitudes, filtros y flujo.
# Correr: python manage.py test apps.requests_mgmt.tests
# (las marcadas pytest: python -m pytest apps/requests_mgmt/tests.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
"""
Solicitudes del chatbot en el panel: listado, detalle, flujo de 3 pasos y
las acciones que lo hacen avanzar. Requiere BD — correr con
`python manage.py test apps.requests_mgmt` (NO con pytest suelto: sin
pytest-django, pytest usaría db.sqlite3 de desarrollo).
"""
from datetime import timedelta
from io import StringIO
from unittest.mock import patch
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.core.management import CommandError, call_command
from django.templatetags.static import static
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.agenda.management.commands import limpiar_agenda
from apps.agenda.models import Appointment
from apps.apu.models import APU
from apps.portal.models import ProjectInquiry
from apps.quotations.models import Quotation
from apps.requests_mgmt.flujo import calcular_flujo, siguiente_paso, solicitudes_con_relaciones
from apps.requests_mgmt.templatetags.solicitudes import cop, rango_cop


def _solicitud(**kwargs) -> ProjectInquiry:
    datos = {
        'cliente_nombre': 'Ana Torres', 'cliente_telefono': '3109876543',
        'cliente_email': 'ana@correo.com', 'tipo_proyecto': 'remodelacion',
        'descripcion': 'Instalación de sanitario (inodoro)', 'ubicacion_municipio': 'Popayán',
        'categoria_servicio': 'plomeria_electricidad',
        'servicios_detalle': [{
            'servicio_id': '13a', 'nombre': 'Instalación de sanitario (inodoro)',
            'categoria': 'plomeria_electricidad', 'unidad_cobro': 'unidad',
            'precio_solo_mano_obra': {'min': 150000, 'max': 250000}, 'roles': ['Instalador'],
        }],
    }
    datos.update(kwargs)
    return ProjectInquiry.objects.create(**datos)


class SolicitudesPanelTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user('admin_sol', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.login(username='admin_sol', password='pass12345')
        self.solicitud = _solicitud()

    def test_listado_muestra_por_defecto_solo_las_por_revisar(self):
        _solicitud(cliente_nombre='Ya Contactado', estado='contactado')
        r = self.client.get('/admin-p8/solicitudes/')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Ana Torres')
        self.assertNotContains(r, 'Ya Contactado')
        r = self.client.get('/admin-p8/solicitudes/?estado=todas')
        self.assertContains(r, 'Ya Contactado')

    def test_urgentes_primero_y_badge_en_el_menu(self):
        _solicitud(cliente_nombre='Cliente Urgente', urgencia_detectada=ProjectInquiry.Urgencia.CRITICA)
        r = self.client.get('/admin-p8/solicitudes/')
        contenido = r.content.decode()
        self.assertLess(contenido.index('Cliente Urgente'), contenido.index('Ana Torres'))
        # badge del sidebar con el conteo de pendientes (se pinta en desktop y mobile)
        self.assertContains(r, '2<span class="sr-only"> por revisar</span>', count=2)

    def test_busqueda(self):
        _solicitud(cliente_nombre='Pedro Gómez', ubicacion_municipio='Cali')
        r = self.client.get('/admin-p8/solicitudes/?q=cali')
        self.assertContains(r, 'Pedro Gómez')
        self.assertNotContains(r, 'Ana Torres')

    def test_detalle_muestra_servicios_precios_legibles_y_siguiente_paso(self):
        r = self.client.get(f'/admin-p8/solicitudes/{self.solicitud.pk}/')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '$150.000 – $250.000')
        self.assertContains(r, 'Plomería o electricidad')  # no el id crudo del árbol
        self.assertContains(r, 'Elegir horario')  # paso 1: visita técnica
        self.assertContains(r, 'wa.me/573109876543')

    def test_detalle_muestra_la_direccion_con_enlace_al_mapa(self):
        con_direccion = _solicitud(direccion='Carrera 9 # 4-35, barrio Valencia')
        r = self.client.get(f'/admin-p8/solicitudes/{con_direccion.pk}/')
        self.assertContains(r, 'Carrera 9 # 4-35, barrio Valencia, Popayán')
        self.assertContains(r, 'google.com/maps/search/?api=1&amp;query=Carrera%209%20%23%204-35')
        # Sin dirección (solicitudes anteriores al cambio): guion, sin enlace.
        r = self.client.get(f'/admin-p8/solicitudes/{self.solicitud.pk}/')
        self.assertNotContains(r, 'Ver en el mapa')

    def test_detalle_con_punto_en_el_mapa(self):
        """P3: mini mapa, dirección aproximada, referencia, departamento,
        distancia en línea recta y los dos botones de Google Maps."""
        con_punto = _solicitud(
            direccion='Calle 5, Centro, Popayán, Cauca, Colombia', departamento='Cauca',
            latitud='2.441900', longitud='-76.606300', distancia_km='0.95',
            referencia='casa esquinera de rejas verdes', fuente_ubicacion='mapa',
        )
        r = self.client.get(f'/admin-p8/solicitudes/{con_punto.pk}/')
        self.assertContains(r, 'id="mapa-solicitud"')
        # N57: Leaflet autoalojado (la ruta la calcula {% static %}, que codifica la @).
        self.assertContains(r, static('vendor/leaflet@1.9.4/leaflet.js'))
        self.assertContains(r, static('vendor/leaflet@1.9.4/leaflet.css'))
        self.assertNotContains(r, 'unpkg.com/leaflet')
        self.assertContains(r, "referrerPolicy: 'strict-origin-when-cross-origin'")
        self.assertContains(r, 'Calle 5, Centro, Popayán, Cauca, Colombia')
        self.assertContains(r, 'casa esquinera de rejas verdes')
        self.assertContains(r, 'km en línea recta')
        self.assertContains(r, 'https://www.google.com/maps/search/?api=1&amp;query=2.441900,-76.606300')
        self.assertContains(r, 'https://www.google.com/maps/dir/?api=1&amp;destination=2.441900,-76.606300')
        # Sin punto (camino escrito / solicitudes previas): ni mapa ni Leaflet.
        r = self.client.get(f'/admin-p8/solicitudes/{self.solicitud.pk}/')
        self.assertNotContains(r, 'id="mapa-solicitud"')
        self.assertNotContains(r, 'leaflet@1.9.4')

    def test_listado_muestra_mapa_emergente_solo_con_punto(self):
        _solicitud(cliente_nombre='Con Punto', latitud='2.441900', longitud='-76.606300', departamento='Cauca')
        _solicitud(cliente_nombre='Sin Punto')  # camino escrito: sin coordenadas
        r = self.client.get('/admin-p8/solicitudes/')
        self.assertContains(r, 'class="mapa-emergente-trigger', count=1)
        self.assertContains(r, 'data-lat="2.441900" data-lng="-76.606300"')
        self.assertContains(r, 'id="mapa-emergente" role="tooltip"')
        self.assertContains(r, "referrerPolicy: 'strict-origin-when-cross-origin'")

    def test_busqueda_por_referencia_y_departamento(self):
        _solicitud(cliente_nombre='Lucía Paz', referencia='frente a la cancha', departamento='Nariño')
        self.assertContains(self.client.get('/admin-p8/solicitudes/?q=la cancha'), 'Lucía Paz')
        self.assertContains(self.client.get('/admin-p8/solicitudes/?q=nariño'), 'Lucía Paz')

    def test_busqueda_por_direccion(self):
        _solicitud(cliente_nombre='Pedro Gómez', direccion='Vereda La Playa, finca El Roble')
        r = self.client.get('/admin-p8/solicitudes/?q=la playa')
        self.assertContains(r, 'Pedro Gómez')
        self.assertNotContains(r, 'Ana Torres')

    def test_agendar_lleva_la_direccion_a_la_cita(self):
        con_direccion = _solicitud(direccion='Carrera 9 # 4-35, barrio Valencia')
        self.client.post(f'/admin-p8/solicitudes/{con_direccion.pk}/agendar/')
        cita = Appointment.objects.get(proyecto_inquiry=con_direccion)
        self.assertEqual(cita.ubicacion, 'Carrera 9 # 4-35, barrio Valencia, Popayán')

    def test_agendar_lleva_direccion_geocodificada_y_referencia_a_la_cita(self):
        """La dirección geocodificada ya trae el municipio: no se repite."""
        con_punto = _solicitud(direccion='Calle 5, Centro, Popayán, Cauca, Colombia',
                               referencia='casa esquinera', latitud='2.441900', longitud='-76.606300')
        self.client.post(f'/admin-p8/solicitudes/{con_punto.pk}/agendar/')
        cita = Appointment.objects.get(proyecto_inquiry=con_punto)
        self.assertEqual(cita.ubicacion, 'Calle 5, Centro, Popayán, Cauca, Colombia (Ref.: casa esquinera)')

    def test_agendar_crea_cita_una_sola_vez(self):
        r = self.client.post(f'/admin-p8/solicitudes/{self.solicitud.pk}/agendar/')
        cita = Appointment.objects.get(proyecto_inquiry=self.solicitud)
        self.assertRedirects(r, f'/admin-p8/agenda/{cita.pk}/editar/')
        self.assertEqual(cita.estado, Appointment.Estado.PROPUESTA)
        self.assertIsNone(cita.fecha_hora)
        # segunda vez: reutiliza la cita existente, no duplica
        self.client.post(f'/admin-p8/solicitudes/{self.solicitud.pk}/agendar/')
        self.assertEqual(Appointment.objects.filter(proyecto_inquiry=self.solicitud).count(), 1)

    def test_agendar_tras_cancelar_crea_cita_nueva(self):
        self.client.post(f'/admin-p8/solicitudes/{self.solicitud.pk}/agendar/')
        Appointment.objects.filter(proyecto_inquiry=self.solicitud).update(estado='cancelada')
        self.client.post(f'/admin-p8/solicitudes/{self.solicitud.pk}/agendar/')
        self.assertEqual(Appointment.objects.filter(proyecto_inquiry=self.solicitud).count(), 2)

    def test_guardar_fecha_en_cita_propuesta_queda_en_la_misma_pantalla_para_confirmar(self):
        self.client.post(f'/admin-p8/solicitudes/{self.solicitud.pk}/agendar/')
        cita = Appointment.objects.get(proyecto_inquiry=self.solicitud)
        r = self.client.post(f'/admin-p8/agenda/{cita.pk}/editar/', {
            'titulo': cita.titulo, 'fecha_hora': '2026-12-01T10:00', 'ubicacion': 'Popayán',
            'cliente_nombre': 'Ana Torres', 'cliente_telefono': '', 'cliente_email': '', 'notas': '',
        })
        self.assertRedirects(r, f'/admin-p8/agenda/{cita.pk}/editar/')

    def test_gestion_guarda_estado_y_notas(self):
        r = self.client.post(f'/admin-p8/solicitudes/{self.solicitud.pk}/gestion/', {
            'estado': 'descartado', 'notas_internas': 'Fuera de cobertura',
            'motivo_descarte': 'No llegamos a esa zona',  # obligatorio al descartar (ver test_descarte.py)
        })
        self.assertEqual(r.status_code, 302)
        self.solicitud.refresh_from_db()
        self.assertEqual(self.solicitud.estado, 'descartado')
        self.assertEqual(self.solicitud.notas_internas, 'Fuera de cobertura')
        self.assertIsNone(siguiente_paso(calcular_flujo(self.solicitud)))

    def test_flujo_completo_hasta_cotizacion_enviada(self):
        s = self.solicitud
        s.estado = 'contactado'
        s.save()
        Appointment.objects.create(
            proyecto_inquiry=s, titulo='Visita', ubicacion='Popayán', cliente_nombre='Ana',
            fecha_hora=timezone.now() + timedelta(days=2), estado='confirmada',
        )
        apu = APU.objects.create(
            creado_por=self.admin, proyecto_inquiry=s, nombre_proyecto='Baño',
            cliente_nombre='Ana', estado='completo',
        )
        self.assertEqual(siguiente_paso(calcular_flujo(s)).clave, 'enviar')
        Quotation.objects.create(
            numero_cotizacion='COT-TEST-0001', apu=apu, cliente_email='ana@correo.com',
            estado='enviada', pdf_file='x.pdf',
        )
        s = ProjectInquiry.objects.get(pk=s.pk)
        self.assertIsNone(siguiente_paso(calcular_flujo(s)))
        r = self.client.get(f'/admin-p8/solicitudes/{s.pk}/')
        self.assertContains(r, 'Flujo completo')

    def test_anonimo_redirige_al_login(self):
        self.client.logout()
        r = self.client.get('/admin-p8/solicitudes/')
        self.assertEqual(r.status_code, 302)
        self.assertIn('/admin-p8/login/', r['Location'])


class QueSigueEnTodoElPanelTests(TestCase):
    """El flujo de 3 pasos ("qué sigue") se ve en el inicio, en el listado
    filtrado por paso y en la cita, el APU y la cotización de la solicitud."""

    def setUp(self):
        self.admin = User.objects.create_user('admin_flujo', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.login(username='admin_flujo', password='pass12345')
        self.nueva = _solicitud(cliente_nombre='Cliente Nuevo')                       # paso 1, sin horario
        self.contactada = _solicitud(cliente_nombre='Cliente Contactado', estado='contactado')
        self.cita = Appointment.objects.create(                                       # paso 1, por confirmar
            proyecto_inquiry=self.contactada, titulo='Visita', ubicacion='Popayán', cliente_nombre='C',
            fecha_hora=timezone.now() + timedelta(days=3),
        )
        _solicitud(cliente_nombre='Descartada', estado='descartado')                  # no cuenta

    def test_inicio_muestra_los_3_pasos_con_su_conteo_y_enlace(self):
        r = self.client.get('/admin-p8/')
        pasos = {p['clave']: p for p in r.context['pasos_flujo']}
        self.assertEqual([p['numero'] for p in r.context['pasos_flujo']], [1, 2, 3])
        self.assertEqual(pasos['visita']['conteo'], 2)
        self.assertEqual(sum(p['conteo'] for p in pasos.values()), 2)  # la descartada no cuenta
        self.assertContains(r, '?paso=visita')
        self.assertContains(r, '¿Qué hay que hacer?')

    def test_apu_creado_a_mano_suma_aparte_en_el_paso_4(self):
        APU.objects.create(creado_por=self.admin, nombre_proyecto='Manual', cliente_nombre='X')
        r = self.client.get('/admin-p8/')
        pasos = {p['clave']: p for p in r.context['pasos_flujo']}
        self.assertEqual(pasos['apu']['sin_solicitud'], 1)
        self.assertContains(r, '+ 1 creado a mano')

    def test_listado_filtrado_por_paso(self):
        r = self.client.get('/admin-p8/solicitudes/?paso=visita')
        self.assertContains(r, 'Cliente Contactado')  # contactada: el filtro no se queda en "Por revisar"
        self.assertContains(r, 'Cliente Nuevo')
        self.assertNotIn('Descartada', [s.cliente_nombre for s in r.context['solicitudes']])
        self.assertContains(r, 'paso 1 de 3: Visita técnica')
        self.cita.estado = 'confirmada'
        self.cita.save()
        r = self.client.get('/admin-p8/solicitudes/?paso=apu')
        self.assertContains(r, 'Cliente Contactado')
        self.assertNotContains(r, 'Cliente Nuevo')
        r = self.client.get('/admin-p8/solicitudes/?paso=inventado')
        self.assertContains(r, 'Cliente Nuevo')  # clave inválida: sin filtro

    def test_cita_muestra_el_flujo_con_la_instruccion_de_esta_pantalla(self):
        r = self.client.get(f'/admin-p8/agenda/{self.cita.pk}/editar/')
        self.assertContains(r, 'va en el paso 1 de 3')
        self.assertContains(r, 'Estás en la cita: si el horario le sirve al cliente')
        self.assertContains(r, f'/admin-p8/solicitudes/{self.contactada.pk}/')
        # El botón "Revisar y confirmar visita" llevaría a esta misma pantalla: no se muestra.
        self.assertNotContains(r, 'Revisar y confirmar visita')

    def test_apu_y_cotizacion_de_una_solicitud_muestran_el_flujo(self):
        self.cita.estado = 'confirmada'
        self.cita.save()
        apu = APU.objects.create(creado_por=self.admin, proyecto_inquiry=self.contactada,
                                 nombre_proyecto='Baño', cliente_nombre='C')
        r = self.client.get(f'/admin-p8/apu/{apu.pk}/')
        self.assertContains(r, 'va en el paso 2 de 3')
        self.assertContains(r, 'Estás en el APU')

        apu.estado = 'completo'
        apu.save()
        q = Quotation.objects.create(numero_cotizacion='COT-TEST-0002', apu=apu,
                                     cliente_email='c@correo.com', pdf_file='x.pdf')
        r = self.client.get(f'/admin-p8/cotizaciones/{q.pk}/')
        self.assertContains(r, 'va en el paso 3 de 3')
        self.assertContains(r, 'pulsa «Aprobar y enviar»')

        q.estado = 'aprobada'  # aprobada pero el correo no salió
        q.save()
        r = self.client.get(f'/admin-p8/cotizaciones/{q.pk}/')
        self.assertContains(r, 'Pulsa «Reenviar por correo»')

    def test_apu_creado_a_mano_tiene_su_propia_guia(self):
        apu = APU.objects.create(creado_por=self.admin, nombre_proyecto='Manual', cliente_nombre='X')
        r = self.client.get(f'/admin-p8/apu/{apu.pk}/')
        self.assertContains(r, 'Completar el APU')
        self.assertNotContains(r, 'va en el paso')


class PasosSinDuplicidadTests(TestCase):
    """Pasos que antes se hacían dos o tres veces: contactar + agendar +
    confirmar la visita, y generar + aprobar + enviar la cotización."""

    def setUp(self):
        self.admin = User.objects.create_user('admin_dup', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.login(username='admin_dup', password='pass12345')
        self.solicitud = _solicitud(cliente_email='ana@correo.com')

    def _cita_con_fecha(self):
        return Appointment.objects.create(
            proyecto_inquiry=self.solicitud, titulo='Visita', ubicacion='Popayán', cliente_nombre='Ana',
            fecha_hora=timezone.now() + timedelta(days=4),
        )

    def _apu_con_linea(self):
        apu = APU.objects.create(creado_por=self.admin, proyecto_inquiry=self.solicitud,
                                 nombre_proyecto='Baño', cliente_nombre='Ana')
        apu.items.create(descripcion_libre='Cerámica', cantidad=10, precio_unitario_snapshot=50000,
                         tipo_snapshot='material')
        return apu

    def test_horario_elegido_por_el_cliente_queda_por_confirmar(self):
        self._cita_con_fecha()
        pasos = calcular_flujo(ProjectInquiry.objects.get(pk=self.solicitud.pk))
        self.assertEqual([p.clave for p in pasos], ['visita', 'apu', 'enviar'])
        self.assertEqual(pasos[0].estado, 'en_curso')
        self.assertTrue(pasos[0].actual)

    def test_sin_horario_el_primer_paso_es_elegirlo(self):
        paso = siguiente_paso(calcular_flujo(self.solicitud))
        self.assertEqual(paso.clave, 'visita')
        self.assertIn('Elige el lunes y la hora', paso.detalle)

    def test_visita_confirmada_pasa_al_apu(self):
        cita = self._cita_con_fecha()
        self.client.post(f'/admin-p8/agenda/{cita.pk}/confirmar/')
        s = solicitudes_con_relaciones().get(pk=self.solicitud.pk)
        self.assertEqual(siguiente_paso(calcular_flujo(s)).clave, 'apu')

    def test_confirmar_la_visita_marca_la_solicitud_como_contactada(self):
        cita = self._cita_con_fecha()
        self.client.post(f'/admin-p8/agenda/{cita.pk}/confirmar/')
        self.solicitud.refresh_from_db()
        self.assertEqual(self.solicitud.estado, 'contactado')

    def test_confirmar_no_reabre_una_solicitud_descartada(self):
        cita = self._cita_con_fecha()
        self.solicitud.estado = 'descartado'
        self.solicitud.save()
        self.client.post(f'/admin-p8/agenda/{cita.pk}/confirmar/')
        self.solicitud.refresh_from_db()
        self.assertEqual(self.solicitud.estado, 'descartado')

    def test_apu_trae_el_correo_del_cliente_ya_cargado(self):
        apu = self._apu_con_linea()
        r = self.client.get(f'/admin-p8/apu/{apu.pk}/')
        self.assertContains(r, 'value="ana@correo.com"')
        self.assertContains(r, 'Revisar el PDF y enviar')
        self.assertContains(r, 'Enviar sin revisar')
        self.assertNotContains(r, 'Marcar como completo')

    @patch('apps.quotations.views.enviar_correo_cotizacion')
    def test_admin_envia_desde_el_apu_en_un_solo_paso(self, enviar):
        apu = self._apu_con_linea()
        r = self.client.post(f'/admin-p8/apu/{apu.pk}/enviar-cotizacion/',
                             {'cliente_email': 'ana@correo.com', 'accion': 'enviar'})
        q = Quotation.objects.get(apu=apu)
        self.assertRedirects(r, f'/admin-p8/cotizaciones/{q.pk}/', fetch_redirect_response=False)
        self.assertEqual(q.estado, 'enviada')
        self.assertEqual(q.aprobada_por, self.admin)
        enviar.assert_called_once()
        apu.refresh_from_db()
        self.assertEqual(apu.estado, 'completo')
        s = solicitudes_con_relaciones().get(pk=self.solicitud.pk)
        pasos = {p.clave: p.estado for p in calcular_flujo(s)}
        self.assertEqual(pasos['apu'], 'hecho')
        self.assertEqual(pasos['enviar'], 'hecho')
        self.assertEqual(s.estado, 'contactado')  # enviarle la cotización es contactarlo

    @patch('apps.quotations.views.enviar_correo_cotizacion')
    def test_revisar_antes_deja_la_cotizacion_pendiente(self, enviar):
        apu = self._apu_con_linea()
        self.client.post(f'/admin-p8/apu/{apu.pk}/enviar-cotizacion/',
                         {'cliente_email': 'ana@correo.com', 'accion': 'revisar'})
        self.assertEqual(Quotation.objects.get(apu=apu).estado, 'pendiente_aprobacion')
        enviar.assert_not_called()

    @patch('apps.quotations.views.enviar_correo_cotizacion')
    def test_sin_rol_asesor_ni_experto_pueden_enviar_la_cotizacion(self, enviar):
        # "Enviar sin revisar" es solo del Administrador (v2.4); el experto
        # usa "Enviar a aprobación" (apps/admin_panel/test_roles.py).
        apu = self._apu_con_linea()
        for nombre, grupo in (('sin_rol_dup', None), ('asesor_dup', 'Asesor'), ('experto_dup', 'Trabajador experto')):
            with self.subTest(grupo or 'sin rol'):
                usuario = User.objects.create_user(nombre, password='pass12345')
                if grupo:
                    usuario.groups.add(Group.objects.get(name=grupo))
                self.client.login(username=nombre, password='pass12345')
                r = self.client.post(f'/admin-p8/apu/{apu.pk}/enviar-cotizacion/',
                                     {'cliente_email': 'ana@correo.com', 'accion': 'enviar'})
                self.assertEqual(r.status_code, 403)
                self.assertFalse(Quotation.objects.filter(apu=apu).exists())
        enviar.assert_not_called()

    def test_no_se_envia_un_apu_sin_lineas_ni_con_correo_invalido(self):
        vacio = APU.objects.create(creado_por=self.admin, nombre_proyecto='Vacío', cliente_nombre='X')
        self.client.post(f'/admin-p8/apu/{vacio.pk}/enviar-cotizacion/',
                         {'cliente_email': 'x@correo.com', 'accion': 'enviar'})
        apu = self._apu_con_linea()
        self.client.post(f'/admin-p8/apu/{apu.pk}/enviar-cotizacion/',
                         {'cliente_email': 'no-es-correo', 'accion': 'enviar'})
        self.assertFalse(Quotation.objects.exists())
        apu.refresh_from_db()
        self.assertEqual(apu.estado, 'borrador')  # sigue editable


class FiltrosPlantillaTests(TestCase):
    def test_cop_y_rango(self):
        self.assertEqual(cop(Decimal('1234567.4')), '$1.234.567')
        self.assertEqual(rango_cop({'min': 8000, 'max': 15000}), '$8.000 – $15.000')
        self.assertEqual(rango_cop(None), '—')
        self.assertEqual(rango_cop({'min': 5000, 'max': 5000}), '$5.000')


class LimpiarAgendaCommandTests(TestCase):
    def test_borra_citas_y_conserva_solicitudes(self):
        s = _solicitud()
        Appointment.objects.create(proyecto_inquiry=s, titulo='Visita', ubicacion='X', cliente_nombre='A')
        # La BD de tests es SQLite en memoria: no hay archivo que respaldar.
        with patch.object(limpiar_agenda.Command, '_respaldar_sqlite', return_value=None):
            call_command('limpiar_agenda', '--si', stdout=StringIO())
        self.assertEqual(Appointment.objects.count(), 0)
        self.assertTrue(ProjectInquiry.objects.filter(pk=s.pk).exists())

    @override_settings(ES_PRODUCCION=True)
    def test_en_produccion_no_corre_sin_confirmacion(self):
        s = _solicitud()
        Appointment.objects.create(proyecto_inquiry=s, titulo='Visita', ubicacion='X', cliente_nombre='A')
        with self.assertRaises(CommandError):
            call_command('limpiar_agenda', '--si', stdout=StringIO())
        self.assertEqual(Appointment.objects.count(), 1)
        with patch.object(limpiar_agenda.Command, '_respaldar_sqlite', return_value=None):
            call_command('limpiar_agenda', '--si', '--confirmo-produccion', stdout=StringIO())
        self.assertEqual(Appointment.objects.count(), 0)


class SinOpcionesQueNoHacenFaltaTests(TestCase):
    """El selector de franjas solo se abre cuando hace falta, y "Crear APU"
    no se repite fuera del paso 2."""

    def setUp(self):
        self.admin = User.objects.create_user('admin_vis', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.login(username='admin_vis', password='pass12345')
        from apps.agenda.disponibilidad import franjas_para_panel
        self.inicio = franjas_para_panel()[1]['franjas'][0]['inicio']
        self.solicitud = _solicitud()

    def _cita(self, **kw):
        return Appointment.objects.create(proyecto_inquiry=self.solicitud, titulo='Visita', ubicacion='Popayán',
                                          cliente_nombre='Ana', **kw)

    def test_sin_horario_el_selector_esta_abierto(self):
        r = self.client.get(f'/admin-p8/agenda/{self._cita().pk}/editar/')
        self.assertContains(r, '<details class="group mt-5" open>')

    def test_horario_elegido_por_el_cliente_queda_plegado_con_boton_cambiar(self):
        r = self.client.get(f'/admin-p8/agenda/{self._cita(fecha_hora=self.inicio).pk}/editar/')
        self.assertContains(r, '<details class="group mt-5" >')
        self.assertContains(r, 'Cambiar horario')
        self.assertContains(r, 'El cliente eligió este horario en el chatbot')

    def test_visita_confirmada_queda_plegada_con_boton_editar(self):
        r = self.client.get(f'/admin-p8/agenda/{self._cita(fecha_hora=self.inicio, estado="confirmada").pk}/editar/')
        self.assertContains(r, '<details class="group mt-5" >')
        self.assertContains(r, 'Editar horario')
        self.assertContains(r, 'Crear APU desde esta solicitud')  # el siguiente paso, directo

    def test_crear_apu_no_se_repite_en_la_columna_lateral(self):
        r = self.client.get(f'/admin-p8/solicitudes/{self.solicitud.pk}/')
        self.assertNotContains(r, 'Crear APU')            # paso 1: la visita, todavía no el APU
        self.assertNotContains(r, 'presupuesto-titulo')   # sin APU no hay tarjeta lateral
        APU.objects.create(creado_por=self.admin, proyecto_inquiry=self.solicitud,
                           nombre_proyecto='Baño', cliente_nombre='Ana')
        r = self.client.get(f'/admin-p8/solicitudes/{self.solicitud.pk}/')
        self.assertContains(r, 'presupuesto-titulo')      # ya hay APU: se lista


class CatalogoPaginadoTests(TestCase):

    def setUp(self):
        from apps.catalog.models import CatalogItem, CategoriaItem
        self.admin = User.objects.create_user('admin_cat', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.login(username='admin_cat', password='pass12345')
        cats = [CategoriaItem.objects.create(nombre=f'Categoría {i:02d}') for i in range(12)]
        for i in range(17):
            CatalogItem.objects.create(nombre=f'Ítem {i:02d}', categoria=cats[0], tipo='material',
                                       unidad_medida='unidad', precio_base=Decimal('1000'))

    def test_listas_paginadas_y_botones_arriba(self):
        r = self.client.get('/admin-p8/catalogo/')
        self.assertEqual(len(r.context['categorias'].object_list), 10)
        self.assertEqual(len(r.context['items'].object_list), 15)
        html = r.content.decode()
        self.assertLess(html.index('Agregar categoría'), html.index('categorias-tbody'))
        self.assertLess(html.index('Agregar ítem'), html.index('items-tbody'))
        self.assertIn('Página 1 de 2 · 17 ítems', html)

    def test_cada_paginacion_conserva_la_otra(self):
        r = self.client.get('/admin-p8/catalogo/', {'pag': 2, 'pag_cat': 2, 'q': 'Ítem'})
        self.assertEqual(len(r.context['items'].object_list), 2)
        self.assertEqual(len(r.context['categorias'].object_list), 2)
        self.assertContains(r, 'pag=2&pag_cat=1')  # "Anterior" de categorías no pierde la página de ítems


class AjustesPruebasDelDuenoTests(TestCase):
    """Lo que salió de las pruebas del dueño en el panel: vista previa del
    PDF con sus acciones al lado, envíos agrupados, barra de pasos fija,
    datos de la visita plegados en el paso 2 y buscador del catálogo."""

    def setUp(self):
        self.admin = User.objects.create_user('admin_ajustes', password='pass12345')
        self.admin.groups.add(Group.objects.get(name='Administrador Principal'))
        self.client.login(username='admin_ajustes', password='pass12345')
        self.solicitud = _solicitud(estado='contactado')
        from apps.agenda.disponibilidad import franjas_para_panel
        self.cita = Appointment.objects.create(
            proyecto_inquiry=self.solicitud, titulo='Visita', ubicacion='Popayán', cliente_nombre='Ana',
            fecha_hora=franjas_para_panel()[1]['franjas'][0]['inicio'], estado='confirmada',
        )
        self.apu = APU.objects.create(creado_por=self.admin, proyecto_inquiry=self.solicitud,
                                      nombre_proyecto='Baño', cliente_nombre='Ana', cliente_telefono='3109876543')
        self.apu.items.create(descripcion_libre='Cerámica', cantidad=10, precio_unitario_snapshot=50000,
                              tipo_snapshot='material')

    def _revisar(self):
        return self.client.post(f'/admin-p8/apu/{self.apu.pk}/enviar-cotizacion/',
                                {'cliente_email': 'ana@correo.com', 'accion': 'revisar'})

    def test_revisar_el_pdf_abre_la_vista_previa_con_las_acciones(self):
        r = self._revisar()
        q = Quotation.objects.get(apu=self.apu)
        self.assertRedirects(r, f'/admin-p8/cotizaciones/{q.pk}/#vista-previa', fetch_redirect_response=False)
        r = self.client.get(f'/admin-p8/cotizaciones/{q.pk}/')
        self.assertContains(r, f'<iframe src="/admin-p8/cotizaciones/{q.pk}/pdf/')
        self.assertContains(r, 'Aprobar y enviar')
        self.assertContains(r, 'Volver a editar el APU')

        pdf = self.client.get(f'/admin-p8/cotizaciones/{q.pk}/pdf/')
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertEqual(pdf['X-Frame-Options'], 'SAMEORIGIN')  # el visor lo puede mostrar
        self.assertIn('inline', pdf['Content-Disposition'])
        descarga = self.client.get(f'/admin-p8/cotizaciones/{q.pk}/pdf/?descargar=1')
        self.assertIn('attachment', descarga['Content-Disposition'])

    def test_volver_a_editar_reabre_el_apu_y_conserva_el_numero(self):
        self._revisar()
        q = Quotation.objects.get(apu=self.apu)
        r = self.client.post(f'/admin-p8/cotizaciones/{q.pk}/volver-a-editar/')
        self.assertRedirects(r, f'/admin-p8/apu/{self.apu.pk}/', fetch_redirect_response=False)
        self.apu.refresh_from_db()
        self.assertEqual(self.apu.estado, 'borrador')
        numero = q.numero_cotizacion
        self._revisar()
        q.refresh_from_db()
        self.assertEqual(q.estado, 'pendiente_aprobacion')
        self.assertEqual(q.numero_cotizacion, numero)

    def test_volver_a_editar_no_aplica_a_una_cotizacion_enviada(self):
        self._revisar()
        q = Quotation.objects.get(apu=self.apu)
        q.estado = 'enviada'
        q.save()
        self.client.post(f'/admin-p8/cotizaciones/{q.pk}/volver-a-editar/')
        q.refresh_from_db()
        self.assertEqual(q.estado, 'enviada')

    def test_enviada_agrupa_correo_y_whatsapp_aparte_de_descargar(self):
        self._revisar()
        q = Quotation.objects.get(apu=self.apu)
        q.estado = 'enviada'
        q.save()
        html = self.client.get(f'/admin-p8/cotizaciones/{q.pk}/').content.decode()
        bloque = html[html.index('Enviar al cliente</h2>'):]
        self.assertIn('Reenviar por correo', bloque[:3000])
        self.assertIn('Enviar por WhatsApp', bloque[:3000])
        self.assertLess(html.index('Descargar PDF'), html.index('Enviar al cliente</h2>'))

    def test_barra_de_pasos_dice_donde_estas_y_a_donde_lleva_cada_paso(self):
        r = self.client.get(f'/admin-p8/apu/{self.apu.pk}/')
        self.assertContains(r, f'aria-label="Pasos de la solicitud #{self.solicitud.pk}"')
        self.assertContains(r, 'Estás aquí')
        self.assertContains(r, f'href="/admin-p8/agenda/{self.cita.pk}/editar/"')  # paso 1 -> la cita
        self.assertContains(r, 'Te lleva a la cita de la visita')

    def test_con_la_visita_confirmada_sus_datos_quedan_plegados(self):
        self.apu.delete()  # confirmada, todavía sin APU: el horario aún se puede cambiar
        r = self.client.get(f'/admin-p8/solicitudes/{self.solicitud.pk}/')
        self.assertContains(r, 'Abrir la cita')
        self.assertNotContains(r, 'Agendar visita')
        r = self.client.get(f'/admin-p8/agenda/{self.cita.pk}/editar/')
        self.assertContains(r, 'class="group/visita"')
        self.assertContains(r, 'Ábrelo solo si hay que cambiar el horario')
        # Recién confirmada (hay que avisarle al cliente) no se pliega.
        r = self.client.get(f'/admin-p8/agenda/{self.cita.pk}/editar/?aviso=confirmada')
        self.assertNotContains(r, 'class="group/visita"')

    def test_buscador_del_catalogo_filtra_sin_recargar(self):
        r = self.client.get('/admin-p8/catalogo/')
        self.assertContains(r, 'hx-select="#catalogo-items"')
        self.assertContains(r, 'id="catalogo-items"')

    def _datos_cita(self, franja):
        return {'titulo': 'Visita', 'ubicacion': 'Popayán', 'cliente_nombre': 'Ana',
                'cliente_telefono': '3109876543', 'cliente_email': 'ana@correo.com', 'notas': '', 'franja': franja}

    def test_con_el_apu_en_curso_la_visita_ya_no_se_reprograma(self):
        from apps.agenda.disponibilidad import franjas_para_panel, valor_franja
        original = self.cita.fecha_hora
        r = self.client.get(f'/admin-p8/agenda/{self.cita.pk}/editar/')
        self.assertContains(r, 'La visita ya se realizó')
        self.assertNotContains(r, 'Editar horario')
        self.assertNotContains(r, 'Cancelar esta visita')
        self.assertNotContains(r, 'Avísale al cliente')

        otra = franjas_para_panel()[2]['franjas'][1]['valor']
        r = self.client.post(f'/admin-p8/agenda/{self.cita.pk}/editar/', self._datos_cita(otra))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'su horario no se puede cambiar')
        self.cita.refresh_from_db()
        self.assertEqual(self.cita.fecha_hora, original)

        # Los demás datos (p. ej. corregir el teléfono) sí se guardan.
        datos = self._datos_cita(valor_franja(original))
        datos['cliente_telefono'] = '3001112233'
        r = self.client.post(f'/admin-p8/agenda/{self.cita.pk}/editar/', datos)
        self.assertEqual(r.status_code, 302)
        self.cita.refresh_from_db()
        self.assertEqual((self.cita.cliente_telefono, self.cita.fecha_hora), ('3001112233', original))

    def test_con_el_apu_en_curso_la_visita_no_se_cancela(self):
        self.client.post(f'/admin-p8/agenda/{self.cita.pk}/cancelar/')
        self.cita.refresh_from_db()
        self.assertEqual(self.cita.estado, 'confirmada')

    def test_apu_sin_visita_confirmada_no_bloquea_el_horario(self):
        self.cita.estado = 'propuesta'
        self.cita.save()
        r = self.client.get(f'/admin-p8/agenda/{self.cita.pk}/editar/')
        self.assertNotContains(r, 'La visita ya se realizó')
        self.assertContains(r, 'Cambiar horario')
