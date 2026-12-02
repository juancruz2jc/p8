# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/admin_panel/views.py
# -----------------------------------------------------------------------------
# Login, logout e INICIO (dashboard) del panel. Tarjeta o dato nuevo en el
# inicio: calcúlalo en DashboardView.get_context_data y píntalo en
# templates/admin_panel/dashboard.html.
# =============================================================================
from django.contrib.auth.views import LoginView as DjangoLoginView
from django.contrib.auth.views import LogoutView as DjangoLogoutView
from django.db.models import Count
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.generic import TemplateView

from apps.admin_panel.mixins import PanelViewMixin
from apps.agenda.models import Appointment
from apps.apu.models import APU
from apps.catalog.models import CatalogItem, CostParameter
from apps.chatbot.models import ChatSession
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
