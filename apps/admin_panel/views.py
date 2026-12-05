# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/admin_panel/views.py
# -----------------------------------------------------------------------------
# Login, logout e INICIO (dashboard) del panel. Tarjeta o dato nuevo en el
# inicio: calcúlalo en DashboardView.get_context_data y píntalo en
# templates/admin_panel/dashboard.html.
# - "Solicitudes por perfil del cliente": conteo por perfil y prioridad
#   estratégica (_solicitudes_por_perfil); cada número lleva al listado
#   filtrado (?perfil=&prioridad=&estado=todas).
# - "Resumen del día" (dic-2026): tarjetas_del_rol() arma las tarjetas con
#   cifra, mini-gráfico de 14 días y enlace SOLO para lo que el rol puede
#   abrir (matriz PERMISOS de roles.py). Tarjeta nueva: agrégala ahí con
#   su permiso; nunca la muestres sin `puede(...)`.
# =============================================================================
from datetime import timedelta

from django.contrib.auth.views import LoginView as DjangoLoginView
from django.contrib.auth.views import LogoutView as DjangoLogoutView
from django.db.models import Count
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.generic import TemplateView

from apps.admin_panel.mixins import PanelViewMixin
from apps.admin_panel.roles import puede
from apps.agenda.models import Appointment
from apps.apu.models import APU
from apps.catalog.models import CatalogItem, CostParameter
from apps.chatbot.models import AlertaConversacion, ChatSession
from apps.core import graficos_svg as gs
from apps.portal.models import ProjectInquiry
from apps.quotations.models import Quotation
from apps.requests_mgmt.flujo import (
    CLAVES_PASOS, conteo_por_paso, solicitudes_con_relaciones, titulo_paso,
)


class PanelLoginView(DjangoLoginView):
    """Login propio del panel — no reutiliza /accounts/login/ ni el login
    nativo de /admin/ (HU-02). Cualquier usuario con credenciales válidas
    puede autenticarse acá; la pertenencia a un rol del panel se verifica
    recién al entrar a una vista protegida por RoleRequiredMixin."""
    template_name = 'admin_panel/login.html'
    redirect_authenticated_user = True

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        # Llegó redirigido desde una página protegida (?next=...): no tenía
        # sesión, o se le venció por inactividad (SESSION_COOKIE_AGE).
        ctx['aviso_sesion'] = self.request.method == 'GET' and bool(self.request.GET.get(self.redirect_field_name))
        return ctx

    def get_success_url(self):
        return str(reverse_lazy('admin_panel:dashboard'))


class PanelLogoutView(DjangoLogoutView):
    next_page = reverse_lazy('admin_panel:login')


def _solicitudes_por_perfil() -> dict:
    """Tabla pequeña del inicio: solicitudes (todas, sin datos personales)
    por perfil del cliente y prioridad estratégica."""
    base = reverse('admin_panel:solicitudes')
    grupos = (ProjectInquiry.objects.order_by().values('perfil_cliente', 'prioridad_estrategica')
              .annotate(n=Count('pk')))
    conteo = {(g['perfil_cliente'], g['prioridad_estrategica']): g['n'] for g in grupos}
    prioridades = ProjectInquiry.PrioridadEstrategica.choices
    filas = []
    for perfil, etiqueta in ProjectInquiry.PerfilCliente.choices:
        celdas = [{'conteo': conteo.get((perfil, pr), 0),
                   'url': f'{base}?estado=todas&perfil={perfil}&prioridad={pr}'} for pr, _ in prioridades]
        filas.append({'perfil': perfil, 'etiqueta': etiqueta, 'celdas': celdas,
                      'total': sum(c['conteo'] for c in celdas)})
    totales = [sum(f['celdas'][i]['conteo'] for f in filas) for i in range(len(prioridades))]
    return {'columnas': [e for _, e in prioridades], 'filas': filas, 'totales': totales,
            'total': sum(totales)}


DIAS_MINI = 14


def por_dia(fechas, hoy, dias: int = DIAS_MINI) -> list:
    """Conteo por día local de los últimos `dias` días (el último es hoy)."""
    inicio = hoy - timedelta(days=dias - 1)
    conteo = [0] * dias
    for f in fechas:
        if f is None:
            continue
        i = (timezone.localtime(f).date() - inicio).days
        if 0 <= i < dias:
            conteo[i] += 1
    return conteo


def _desde(hoy, dias: int = DIAS_MINI):
    from datetime import datetime, time
    return timezone.make_aware(datetime.combine(hoy - timedelta(days=dias - 1), time.min))


def tarjetas_del_rol(user, hoy=None) -> list:
    """Tarjetas del resumen del día, solo con lo que el rol puede ver."""
    hoy = hoy or timezone.localdate()
    desde = _desde(hoy)
    etiquetas = [(hoy - timedelta(days=DIAS_MINI - 1 - i)).strftime('%d/%m') for i in range(DIAS_MINI)]
    tarjetas = []

    def agregar(clave, titulo, valor, nota, icono, url, serie=None, serie_titulo=''):
        tarjetas.append({'clave': clave, 'titulo': titulo, 'valor': valor, 'nota': nota, 'icono': icono, 'url': url,
                         'grafico': gs.sparkline(serie, serie_titulo, etiquetas,
                                                 'pd-s-claro' if not tarjetas else 'pd-s1') if serie is not None else '',
                         'semana': sum((serie or [])[-7:])})

    if puede(user, 'solicitudes'):
        nuevas = ProjectInquiry.objects.filter(estado=ProjectInquiry.EstadoSolicitud.PENDIENTE).count()
        serie = por_dia(ProjectInquiry.objects.filter(fecha_creacion__gte=desde).values_list('fecha_creacion', flat=True), hoy)
        agregar('solicitudes', 'Solicitudes nuevas', nuevas, f'{serie[-1]} llegaron hoy', 'inbox',
                reverse('admin_panel:solicitudes'), serie, 'Solicitudes recibidas por día')
    if puede(user, 'alertas'):
        nuevas = AlertaConversacion.objects.filter(estado=AlertaConversacion.Estado.NUEVA).count()
        serie = por_dia(AlertaConversacion.objects.filter(creada__gte=desde).values_list('creada', flat=True), hoy)
        agregar('alertas', 'Alertas nuevas', nuevas, 'quejas, reclamos y pedidos de una persona', 'bell-ring',
                reverse('admin_panel:alertas'), serie, 'Alertas creadas por día')
    if puede(user, 'cotizaciones'):
        pendientes = Quotation.objects.filter(estado=Quotation.Estado.PENDIENTE_APROBACION).count()
        serie = por_dia(Quotation.objects.filter(fecha_creacion__gte=desde).values_list('fecha_creacion', flat=True), hoy)
        agregar('cotizaciones', 'Cotizaciones por aprobar', pendientes, 'esperan la revisión del Administrador',
                'file-check-2', reverse('admin_panel:cotizaciones'), serie, 'Cotizaciones creadas por día')
    if puede(user, 'apu'):
        borradores = APU.objects.filter(estado=APU.Estado.BORRADOR).count()
        serie = por_dia(APU.objects.filter(fecha_creacion__gte=desde).values_list('fecha_creacion', flat=True), hoy)
        agregar('apu', 'APU en borrador', borradores, 'por completar', 'calculator', reverse('admin_panel:apu'),
                serie, 'APU creados por día')
    if puede(user, 'agenda'):
        manana = hoy + timedelta(days=1)
        citas = Appointment.objects.exclude(estado=Appointment.Estado.CANCELADA).filter(
            fecha_hora__date__gte=hoy, fecha_hora__date__lte=manana)
        n_hoy = sum(1 for c in citas if timezone.localtime(c.fecha_hora).date() == hoy)
        agregar('agenda', 'Agenda de hoy y mañana', citas.count(), f'{n_hoy} hoy · {citas.count() - n_hoy} mañana',
                'calendar-days', reverse('admin_panel:agenda'))
    if puede(user, 'conversaciones') and len(tarjetas) < 4:
        serie = por_dia(ChatSession.objects.filter(created_at__gte=desde).values_list('created_at', flat=True), hoy)
        agregar('conversaciones', 'Conversaciones del chat', serie[-1], 'empezaron hoy', 'messages-square',
                reverse('admin_panel:conversaciones'), serie, 'Conversaciones por día')
    return tarjetas


def agenda_hoy_y_manana(user, hoy=None) -> list:
    if not puede(user, 'agenda'):
        return []
    hoy = hoy or timezone.localdate()
    return list(Appointment.objects.exclude(estado=Appointment.Estado.CANCELADA)
                .filter(fecha_hora__date__gte=hoy, fecha_hora__date__lte=hoy + timedelta(days=1))
                .order_by('fecha_hora')[:6])


class DashboardView(PanelViewMixin, TemplateView):
    """Panel de control con datos reales — reemplaza las 5 tarjetas
    "En construcción" (Cotizaciones y Agenda ya tienen módulos completos
    desde el Módulo 3; Catálogo/Parámetros/APU desde Fase 2b-c). "Proyectos"
    (ciclo de ejecución con % de avance) queda fuera a propósito: requiere
    un modelo de datos que todavía no existe, se aborda en una ronda aparte."""
    template_name = 'admin_panel/dashboard.html'
    active_nav_key = 'dashboard'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ahora = timezone.now()

        ctx['saludo'] = self._saludo_segun_hora(ahora)

        # ── KPIs ──────────────────────────────────────────────────────────
        ctx['kpi_cotizaciones_total'] = Quotation.objects.count()
        ctx['kpi_cotizaciones_pendientes'] = Quotation.objects.filter(
            estado=Quotation.Estado.PENDIENTE_APROBACION
        ).count()
        ctx['kpi_visitas_proximas'] = Appointment.objects.filter(
            estado=Appointment.Estado.CONFIRMADA, fecha_hora__gte=ahora,
        ).count()
        # Cuarta tarjeta: no hay todavía un módulo de "Proyectos" con más
        # peso de negocio que mostrar, así que el catálogo activo (lo que
        # alimenta cada APU) es el dato con más sentido disponible hoy.
        ctx['kpi_servicios_catalogo'] = CatalogItem.objects.filter(activo=True).count()

        # ── Sesiones del chatbot por nivel (solo conteos, sin datos personales)
        conteo = dict(ChatSession.objects.exclude(nivel='').values_list('nivel').annotate(n=Count('pk')))
        ctx['sesiones_por_nivel'] = [
            {'nivel': nivel, 'conteo': conteo.get(nivel, 0)}
            for nivel in ('Prioritario', 'Calificado', 'Explorador', 'Curioso')
        ]

        ctx['solicitudes_por_perfil'] = _solicitudes_por_perfil()

        # ── Cotizaciones recientes ───────────────────────────────────────
        ctx['cotizaciones_recientes'] = Quotation.objects.select_related('apu').all()[:8]

        # ── Próximas visitas ──────────────────────────────────────────────
        ctx['proximas_visitas'] = Appointment.objects.filter(
            estado=Appointment.Estado.CONFIRMADA, fecha_hora__gte=ahora,
        ).order_by('fecha_hora')[:5]

        # ── Flujo: los mismos pasos de la ficha de cada solicitud ──────
        # Cada tarjeta = cuántas solicitudes están detenidas en ese paso, y
        # lleva al listado filtrado por él (?paso=). Los APU y cotizaciones
        # creados a mano (sin solicitud) no tienen flujo de solicitud: se
        # suman aparte en los pasos 4-6 para que no queden invisibles.
        conteo = conteo_por_paso(
            solicitudes_con_relaciones().exclude(estado=ProjectInquiry.EstadoSolicitud.DESCARTADO)
        )
        sin_solicitud = {
            'apu': APU.objects.filter(proyecto_inquiry__isnull=True, estado=APU.Estado.BORRADOR).count(),
            # Completos sin cotización (de antes de "Enviar cotización" en el
            # APU) + cotizaciones esperando aprobación o con el correo fallido.
            'enviar': APU.objects.filter(
                proyecto_inquiry__isnull=True, estado=APU.Estado.COMPLETO, quotation__isnull=True,
            ).count() + Quotation.objects.filter(
                apu__proyecto_inquiry__isnull=True,
                estado__in=[Quotation.Estado.PENDIENTE_APROBACION, Quotation.Estado.APROBADA],
            ).count(),
        }
        enlaces_sin_solicitud = {'apu': 'admin_panel:apu', 'enviar': 'admin_panel:cotizaciones'}
        ctx['pasos_flujo'] = [
            {
                'numero': i, 'clave': clave, 'titulo': titulo_paso(clave), 'conteo': conteo[clave],
                'sin_solicitud': sin_solicitud.get(clave, 0),
                'url_sin_solicitud': reverse(enlaces_sin_solicitud[clave]) if clave in enlaces_sin_solicitud else '',
                'url': f"{reverse('admin_panel:solicitudes')}?paso={clave}",
            }
            for i, clave in enumerate(CLAVES_PASOS, start=1)
        ]
        pendientes = ProjectInquiry.objects.filter(estado=ProjectInquiry.EstadoSolicitud.PENDIENTE)
        ctx['kpi_solicitudes_pendientes'] = pendientes.count()
        ctx['solicitudes_recientes'] = pendientes.order_by('-fecha_creacion')[:5]
        ctx['pendiente_visitas_por_agendar'] = Appointment.objects.filter(
            estado=Appointment.Estado.PROPUESTA, fecha_hora__isnull=True,
        ).count()

        # ── Acciones pendientes ───────────────────────────────────────────
        # Los conteos son estados/campos reales que ya existen — no se
        # inventa ninguna categoría sin datos detrás.
        ctx['pendiente_cotizaciones'] = ctx['kpi_cotizaciones_pendientes']
        # Con fecha ya asignada, solo falta el clic de "Confirmar" (las sin
        # fecha se cuentan aparte, en "por agendar").
        ctx['pendiente_visitas_por_confirmar'] = Appointment.objects.filter(
            estado=Appointment.Estado.PROPUESTA, fecha_hora__isnull=False,
        ).count()
        ctx['pendiente_envios_fallidos'] = Quotation.objects.filter(
            ultimo_error_envio__isnull=False
        ).exclude(ultimo_error_envio='').count()

        # ── Tarjetas secundarias (Catálogo / Parámetros / APU) ────────────
        ctx['total_catalogo'] = ctx['kpi_servicios_catalogo']
        ctx['total_parametros'] = CostParameter.objects.filter(activo=True).count()
        ctx['total_apu'] = APU.objects.count()
        ctx['total_apu_completos'] = APU.objects.filter(estado=APU.Estado.COMPLETO).count()

        # ── Resumen del día (según el rol) ─────────────────────────────────
        hoy = timezone.localdate()
        ctx['tarjetas_rol'] = tarjetas_del_rol(self.request.user, hoy)
        ctx['agenda_hoy_manana'] = agenda_hoy_y_manana(self.request.user, hoy)
        ctx['manana'] = hoy + timedelta(days=1)
        ctx['grafico_niveles'] = gs.donut(
            [{'etiqueta': i['nivel'], 'valor': i['conteo'], 'clase': c}
             for i, c in zip(ctx['sesiones_por_nivel'], ('pd-s1', 'pd-s2', 'pd-s3', 'pd-s5'))],
            'Conversaciones del chatbot por nivel', centro=gs.numero(sum(i['conteo'] for i in ctx['sesiones_por_nivel'])),
            centro_sub='sesiones', texto_vacio='Aún no hay conversaciones con nivel asignado.')
        ctx['accesos_rapidos'] = [i for i in ctx['nav_items'] if i['key'] != 'dashboard']
        return ctx

    @staticmethod
    def _saludo_segun_hora(ahora) -> str:
        hora_local = timezone.localtime(ahora).hour
        if hora_local < 12:
            return 'Buenos días'
        if hora_local < 19:
            return 'Buenas tardes'
        return 'Buenas noches'


class PlaceholderView(PanelViewMixin, TemplateView):
    """Vista generica reutilizada por los 5 modulos de Fase 2a (Catalogo,
    Parametros de Costo, APU, Cotizaciones, Agenda). Cada URL la instancia
    con `extra_context={'module_name': '...'}` y `active_nav_key='...'`
    (ver admin_panel/urls.py) — sin funcionalidad real todavia, solo el
    control de acceso ya resuelto para cuando se construya cada modulo."""
    template_name = 'admin_panel/placeholder.html'
