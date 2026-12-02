# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/quotations/apps.py
# -----------------------------------------------------------------------------
# Configuración de la app cotizaciones. No se edita.
# =============================================================================
from django.apps import AppConfig


class QuotationsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.quotations'
    verbose_name = 'Cotizaciones'
