# =============================================================================
# GUÍA DE MANTENIMIENTO — config/urls.py
# -----------------------------------------------------------------------------
# URLs RAÍZ del proyecto: /admin/ (Django), /admin-p8/ (panel), portal (/),
# /chatbot/, documentación OpenAPI y descarga pública de cotizaciones.
# - Página nueva del PORTAL: no la pongas aquí, va en apps/portal/urls.py.
# - Pantalla nueva del PANEL: va en apps/admin_panel/urls.py.
# - Una app nueva con prefijo propio: path('<prefijo>/', include('apps.x.urls')).
# Ojo: en producción /media/ solo sirve fotos de proyectos (ver el final).
# =============================================================================
from django.contrib import admin
from django.urls import path, include, re_path
from django.conf import settings
from django.conf.urls.static import static
from django.views.static import serve
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)

from django.contrib.sitemaps.views import sitemap

from apps.portal.sitemaps import SITEMAPS
from apps.portal.views_archivos import robots_txt, security_txt
from apps.quotations.views import QuotationPublicDownloadView

urlpatterns = [
    path('admin/', admin.site.urls),
    path('admin-p8/', include('apps.admin_panel.urls')),
    path('cotizaciones/<uuid:public_token>/descargar/', QuotationPublicDownloadView.as_view(), name='quotation_public_download'),
    # N57: archivos de la raíz (apps/portal/views_archivos.py, apps/portal/sitemaps.py).
    path('robots.txt', robots_txt, name='robots_txt'),
    path('.well-known/security.txt', security_txt, name='security_txt'),
    path('sitemap.xml', sitemap, {'sitemaps': SITEMAPS}, name='sitemap'),
    path('', include('apps.portal.urls')),
    path('chatbot/', include('apps.chatbot.urls')),

    # OpenAPI Schema & Docs
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/swagger/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('api/docs/redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

# static() no hace nada con DEBUG=False. En producción solo se sirven las fotos
# del portafolio: media/cotizaciones/ tiene nombres adivinables (COT-AAAA-NNNN.pdf)
# con datos de clientes, y esos PDF solo salen por las vistas con token o sesión.
if not settings.DEBUG:
    urlpatterns += [
        re_path(r'^media/(?P<path>projects/.+)$', serve, {'document_root': settings.MEDIA_ROOT}),
    ]
