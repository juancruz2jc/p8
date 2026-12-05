# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/portal/views.py
# -----------------------------------------------------------------------------
# Vistas del PORTAL público (una por página). Para una PÁGINA NUEVA:
# 1) crea la vista aquí (TemplateView con template_name);
# 2) agrega la ruta en apps/portal/urls.py con un name;
# 3) crea templates/portal/<pagina>.html con {% extends "base.html" %};
# 4) enlázala en templates/components/navbar.html (desktop Y móvil) y/o footer.
# Filtros de proyectos: ProjectsView.get_queryset (parámetro ?categoria=).
# =============================================================================
from django.views.generic import DetailView, ListView, TemplateView
from .models import ArticuloEducativo, GalleryProject


class HomeView(TemplateView):
    template_name = 'portal/home.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['featured_projects'] = GalleryProject.objects.filter(is_featured=True)[:6]
        ctx['all_projects_count'] = GalleryProject.objects.count()
        ctx['cities_list'] = ['Popayán', 'Bogotá', 'Medellín', 'Cali', 'Pereira', 'Santander de Quilichao']
        return ctx


class AboutView(TemplateView):
    template_name = 'portal/about.html'


class ServicesView(TemplateView):
    template_name = 'portal/services.html'


class ServicesRemodelingView(TemplateView):
    template_name = 'portal/services_remodeling.html'


class ServicesConstructionView(TemplateView):
    template_name = 'portal/services_construction.html'


class ProjectsView(ListView):
    model = GalleryProject
    template_name = 'portal/projects.html'
    context_object_name = 'projects'

    def get_queryset(self):
        qs = GalleryProject.objects.all()
        category = self.request.GET.get('categoria')
        if category and category != 'todos':
            qs = qs.filter(category=category)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['all_projects'] = GalleryProject.objects.all()
        ctx['categories'] = GalleryProject.CATEGORY_CHOICES
        ctx['active_category'] = self.request.GET.get('categoria', 'todos')
        return ctx


class ProcessView(TemplateView):
    template_name = 'portal/process.html'


class CoverageView(TemplateView):
    template_name = 'portal/coverage.html'


class ContactView(TemplateView):
    template_name = 'portal/contact.html'


class PrivacyPolicyView(TemplateView):
    template_name = 'portal/privacy_policy.html'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        # Con LLM_PROVEEDOR=nube la sección 6 dice que algunos mensajes se
        # procesan fuera de Colombia (apps/chatbot/engine/llm_cliente.py).
        from apps.chatbot.engine.llm_cliente import usa_nube
        ctx['llm_en_nube'] = usa_nube()
        return ctx


class TermsView(TemplateView):
    template_name = 'portal/terms_conditions.html'


class LearnIndexView(ListView):
    """Índice de la sección educativa: tarjetas con título y resumen."""
    template_name = 'portal/learn_index.html'
    context_object_name = 'articulos'

    def get_queryset(self):
        return ArticuloEducativo.objects.filter(publicado=True)


class LearnDetailView(DetailView):
    """Artículo completo, con enlaces al anterior/siguiente según `orden`."""
    template_name = 'portal/learn_detail.html'
    context_object_name = 'articulo'

    def get_queryset(self):
        return ArticuloEducativo.objects.filter(publicado=True)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        publicados = list(self.get_queryset())
        idx = next((i for i, a in enumerate(publicados) if a.pk == self.object.pk), None)
        ctx['articulo_anterior'] = publicados[idx - 1] if idx else None
        ctx['articulo_siguiente'] = publicados[idx + 1] if idx is not None and idx + 1 < len(publicados) else None
        return ctx
