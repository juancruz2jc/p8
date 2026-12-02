# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/apu/apps.py
# -----------------------------------------------------------------------------
# Configuración de la app APU. No se edita.
# =============================================================================
from django.apps import AppConfig


class ApuConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.apu'
    verbose_name = 'APU'
