# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/auditoria/apps.py
# -----------------------------------------------------------------------------
# Conecta las señales de login al arrancar. No se edita.
# =============================================================================
from django.apps import AppConfig


class AuditoriaConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.auditoria'
    verbose_name = 'Auditoría de seguridad'

    def ready(self):
        from apps.auditoria import signals  # noqa: F401  (conecta los receptores de login)
