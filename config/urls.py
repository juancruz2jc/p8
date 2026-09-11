from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

from apps.quotations.views import QuotationPublicDownloadView

urlpatterns = [
    path('admin/', admin.site.urls),
    path('admin-p8/', include('apps.admin_panel.urls')),
    # Pública a propósito — sin login, fuera de /admin-p8/. El public_token
    # (UUID) es la única credencial (Fase 2d, Paso 6).
    path('cotizaciones/<uuid:public_token>/descargar/', QuotationPublicDownloadView.as_view(), name='quotation_public_download'),
    path('', include('apps.portal.urls')),
    path('chatbot/', include('apps.chatbot.urls')),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
