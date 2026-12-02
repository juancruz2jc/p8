# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/admin_panel/mixins.py
# -----------------------------------------------------------------------------
# Permisos y MENÚ LATERAL del panel (/admin-p8/).
# - SECCIÓN NUEVA en el menú: agrega un dict a NAV_ITEMS (key, label,
#   url_name, group 'Gestión'/'Configuración', icon de lucide.dev). En la
#   vista pon active_nav_key = '<key>' para que se marque activa.
# - Contador (badge) en el menú: agrega la cuenta en `badges` de
#   PanelContextMixin y 'badge': '<nombre>' en el item.
# - Toda vista del panel debe heredar PanelViewMixin (exige el rol).
# =============================================================================
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from apps.admin_panel.roles import ADMIN_GROUP

# Modulos del panel. Todos visibles para el unico rol con acceso
# (Administrador Principal, ver apps/admin_panel/roles.py).
#
# Agrupado por proceso (no por modulo tecnico) para el sidebar — GESTION es
# el dia a dia (lo que un usuario revisa seguido), CONFIGURACION es lo que se
# toca ocasionalmente para mantener los datos base que alimentan un APU.
# `icon` es un nombre de icono de Lucide (ya cargado globalmente, ver
# templates/base_admin.html) — reemplaza el martillo repetido que tenia cada
# tarjeta del dashboard viejo.
# Orden de "Gestión" = orden del flujo de trabajo (ver
# apps/requests_mgmt/flujo.py): la solicitud llega del chatbot → se agenda la
# visita → se arma el APU → se genera y envía la cotización. APU vive acá y no
# en "Configuración": es trabajo diario por cliente, no un dato base.
NAV_ITEMS = [
    {'key': 'dashboard', 'label': 'Inicio', 'url_name': 'admin_panel:dashboard', 'group': 'Gestión', 'icon': 'layout-dashboard'},
    {'key': 'solicitudes', 'label': 'Solicitudes', 'url_name': 'admin_panel:solicitudes', 'group': 'Gestión', 'icon': 'inbox', 'badge': 'solicitudes_pendientes'},
    {'key': 'agenda', 'label': 'Agenda', 'url_name': 'admin_panel:agenda', 'group': 'Gestión', 'icon': 'calendar-days'},
    {'key': 'apu', 'label': 'APU', 'url_name': 'admin_panel:apu', 'group': 'Gestión', 'icon': 'calculator'},
    {'key': 'cotizaciones', 'label': 'Cotizaciones', 'url_name': 'admin_panel:cotizaciones', 'group': 'Gestión', 'icon': 'file-text'},
    {'key': 'catalogo', 'label': 'Catálogo', 'url_name': 'admin_panel:catalogo', 'group': 'Configuración', 'icon': 'package'},
    {'key': 'parametros_costo', 'label': 'Parámetros de costo', 'url_name': 'admin_panel:parametros_costo', 'group': 'Configuración', 'icon': 'sliders-horizontal'},
]


class RoleRequiredMixin(LoginRequiredMixin):
    """
    Restringe una vista del panel a usuarios autenticados que pertenezcan a
    alguno de los grupos en `allowed_groups`.

    - Usuario anonimo -> redirect a login (comportamiento estandar de
      LoginRequiredMixin), no es el caso que HU-01 pide como 403 explicito.
    - Usuario autenticado SIN el rol requerido -> PermissionDenied (403
      explicito, ver templates/403.html), nunca un redirect silencioso.

    `allowed_groups`: solo el Administrador Principal (unico rol con acceso
    al panel desde la v2.3 del SRS).
    """
    login_url = 'admin_panel:login'
    allowed_groups = (ADMIN_GROUP,)

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not request.user.groups.filter(name__in=self.allowed_groups).exists():
            raise PermissionDenied(
                "Tu usuario no pertenece a un rol con acceso a esta sección del panel."
            )
        # Salta LoginRequiredMixin.dispatch (repetiría el chequeo de arriba)
        # y va directo a AccessMixin/View.dispatch.
        return super(LoginRequiredMixin, self).dispatch(request, *args, **kwargs)


class PanelContextMixin:
    """Contexto compartido por las vistas del panel: items del nav (con el
    activo marcado) y el rol del usuario actual, para el sidebar de
    templates/admin_panel/_panel_base.html."""

    active_nav_key = None

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        # Contador del menú (badge de "Solicitudes"): una sola query por
        # página, para que una solicitud nueva del chatbot se note desde
        # cualquier pantalla del panel, no solo desde el inicio.
        from apps.portal.models import ProjectInquiry
        badges = {
            'solicitudes_pendientes': ProjectInquiry.objects.filter(
                estado=ProjectInquiry.EstadoSolicitud.PENDIENTE
            ).count(),
        }
        ctx['nav_items'] = [
            {
                **item,
                'url': reverse(item['url_name']),
                'active': item['key'] == self.active_nav_key,
                'badge_count': badges.get(item.get('badge'), 0),
            }
            for item in NAV_ITEMS
        ]
        # Solo se usa junto a RoleRequiredMixin (PanelViewMixin), que ya
        # garantiza que el usuario tiene el único rol del panel.
        ctx['user_role'] = ADMIN_GROUP
        return ctx


class PanelViewMixin(RoleRequiredMixin, PanelContextMixin):
    """Combinación de conveniencia: rol requerido + contexto del shell."""
    pass


class HtmxTemplateMixin:
    """
    Patrón reutilizable: una vista responde la página completa en una
    petición normal, o un fragmento HTML cuando la petición viene de HTMX
    (header `HX-Request: true`, que htmx.org agrega solo a cada request que
    dispara). Primer uso real: apps/catalog/ (Fase 2b, edición inline de
    filas). Pensado para que los módulos de APU y Cotizaciones (fases
    futuras) reutilicen el mismo mecanismo en vez de reimplementarlo.

    Uso: definir `template_name` (página completa, vía el mixin normal de
    Django) y `htmx_template_name` (fragmento) en la vista concreta;
    get_template_names() elige uno u otro según corresponda. Si una vista
    SIEMPRE responde fragmento (ej. las de edición de fila de
    apps/catalog/views.py), sobreescribe get_template_names() directamente
    en vez de usar este mixin — no hay nada que "elegir" ahí.

    No depende de django-htmx (no está instalado en el proyecto) — el chequeo
    del header se hace a mano, es una sola línea.
    """
    htmx_template_name = None

    def is_htmx(self) -> bool:
        return self.request.headers.get('HX-Request') == 'true'

    def get_template_names(self):
        if self.is_htmx() and self.htmx_template_name:
            return [self.htmx_template_name]
        return super().get_template_names()
