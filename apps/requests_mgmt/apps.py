# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/requests_mgmt/apps.py
# -----------------------------------------------------------------------------
# Configuración de la app de solicitudes. No se edita.
# =============================================================================
from django.apps import AppConfig


class RequestsMgmtConfig(AppConfig):
    """Gestión de solicitudes del chatbot dentro del panel /admin-p8/.

    Sin modelos propios: trabaja sobre `portal.ProjectInquiry` (lo que crea
    el chatbot) y la conecta con Agenda, APU y Cotizaciones — es la "bandeja
    de entrada" desde la que arranca el flujo del administrador."""
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.requests_mgmt'
    verbose_name = 'Solicitudes'
