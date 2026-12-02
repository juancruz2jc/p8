# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/admin_panel/permissions.py
# -----------------------------------------------------------------------------
# Permiso DRF para la documentación OpenAPI en producción (mismo rol del panel).
# =============================================================================
from rest_framework.permissions import BasePermission

from apps.admin_panel.roles import ADMIN_GROUP


class EsUsuarioDelPanel(BasePermission):
    """Usuario autenticado con el rol del panel (Administrador Principal) —
    mismo criterio que RoleRequiredMixin. Restringe la documentación OpenAPI en producción
    (ver SPECTACULAR_SETTINGS en config/settings/production.py)."""

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and user.groups.filter(name=ADMIN_GROUP).exists())
