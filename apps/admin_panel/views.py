from django.contrib.auth.views import LoginView as DjangoLoginView
from django.contrib.auth.views import LogoutView as DjangoLogoutView
from django.urls import reverse_lazy
from django.views.generic import TemplateView

from apps.admin_panel.mixins import PanelViewMixin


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
    template_name = 'admin_panel/dashboard.html'
    active_nav_key = 'dashboard'


class PlaceholderView(PanelViewMixin, TemplateView):
    """Vista generica reutilizada por los 5 modulos de Fase 2a (Catalogo,
    Parametros de Costo, APU, Cotizaciones, Agenda). Cada URL la instancia
    con `extra_context={'module_name': '...'}` y `active_nav_key='...'`
    (ver admin_panel/urls.py) — sin funcionalidad real todavia, solo el
    control de acceso ya resuelto para cuando se construya cada modulo."""
    template_name = 'admin_panel/placeholder.html'
