from django.contrib.auth.views import LoginView as DjangoLoginView
from django.contrib.auth.views import LogoutView as DjangoLogoutView
from django.urls import reverse_lazy
from django.utils import timezone
from django.views.generic import TemplateView

from apps.admin_panel.mixins import PanelViewMixin
from apps.agenda.models import Appointment
from apps.apu.models import APU
from apps.catalog.models import CatalogItem, CostParameter
from apps.quotations.models import Quotation


class PanelLoginView(DjangoLoginView):
    """Login propio del panel — no reutiliza /accounts/login/ ni el login
    nativo de /admin/ (HU-02). Cualquier usuario con credenciales válidas
    puede autenticarse acá; la pertenencia a un rol del panel se verifica
    recién al entrar a una vista protegida por RoleRequiredMixin."""
    template_name = 'admin_panel/login.html'
    redirect_authenticated_user = True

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

        # ── Cotizaciones recientes ───────────────────────────────────────
        ctx['cotizaciones_recientes'] = Quotation.objects.select_related('apu').all()[:8]

        # ── Próximas visitas ──────────────────────────────────────────────
        ctx['proximas_visitas'] = Appointment.objects.filter(
            estado=Appointment.Estado.CONFIRMADA, fecha_hora__gte=ahora,
        ).order_by('fecha_hora')[:5]

        # ── Acciones pendientes ───────────────────────────────────────────
        # Los 3 conteos son estados/campos reales que ya existen — no se
        # inventa ninguna categoría sin datos detrás.
        ctx['pendiente_cotizaciones'] = ctx['kpi_cotizaciones_pendientes']
        ctx['pendiente_visitas_por_confirmar'] = Appointment.objects.filter(
            estado=Appointment.Estado.PROPUESTA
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
