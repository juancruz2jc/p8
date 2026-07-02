from django.views.generic import TemplateView, ListView
from .models import GalleryProject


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


class TermsView(TemplateView):
    template_name = 'portal/terms_conditions.html'
