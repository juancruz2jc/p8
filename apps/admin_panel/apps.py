# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/admin_panel/apps.py
# -----------------------------------------------------------------------------
# Configuración de la app del panel. No se edita.
# =============================================================================
from django.apps import AppConfig


class AdminPanelConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.admin_panel'
    verbose_name = 'Panel Administrativo p8'
