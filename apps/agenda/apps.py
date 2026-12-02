# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/agenda/apps.py
# -----------------------------------------------------------------------------
# Configuración de la app agenda. No se edita.
# =============================================================================
from django.apps import AppConfig


class AgendaConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.agenda'
    verbose_name = 'Agenda'
