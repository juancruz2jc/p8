from django.urls import path
from . import views

urlpatterns = [
    path('', views.HomeView.as_view(), name='home'),
    path('sobre-nosotros/', views.AboutView.as_view(), name='about'),
    path('servicios/', views.ServicesView.as_view(), name='services'),
    path('servicios/remodelacion/', views.ServicesRemodelingView.as_view(), name='services_remodeling'),
    path('servicios/construccion/', views.ServicesConstructionView.as_view(), name='services_construction'),
    path('proyectos/', views.ProjectsView.as_view(), name='projects'),
    path('como-trabajamos/', views.ProcessView.as_view(), name='process'),
    path('aprende/', views.LearnIndexView.as_view(), name='learn'),
    path('aprende/<slug:slug>/', views.LearnDetailView.as_view(), name='learn_detail'),
    path('cobertura/', views.CoverageView.as_view(), name='coverage'),
    path('contacto/', views.ContactView.as_view(), name='contact'),
    path('politica-privacidad/', views.PrivacyPolicyView.as_view(), name='privacy_policy'),
    path('terminos-condiciones/', views.TermsView.as_view(), name='terms'),
]
