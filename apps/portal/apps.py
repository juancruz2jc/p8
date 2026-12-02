# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/portal/apps.py
# -----------------------------------------------------------------------------
# Configuración de la app portal (nombre visible en /admin/). No se edita.
# =============================================================================
from django.apps import AppConfig


class PortalConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.portal'
    verbose_name = 'Portal Web'
