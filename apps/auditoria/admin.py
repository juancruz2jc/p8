# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/auditoria/admin.py
# -----------------------------------------------------------------------------
# Admin de solo lectura del registro de accesos.
# =============================================================================
from django.contrib import admin

from apps.auditoria.models import RegistroAcceso


@admin.register(RegistroAcceso)
class RegistroAccesoAdmin(admin.ModelAdmin):
    """Solo consulta: nadie (ni un superusuario) agrega, edita ni borra
    registros desde aquí. Filtrable por usuario, fecha e IP."""
    list_display = ['fecha', 'username', 'resultado', 'ip', 'origen', 'usuario']
    list_filter = ['exito', 'origen', ('fecha', admin.DateFieldListFilter), 'usuario']
    search_fields = ['username', 'ip']
    search_help_text = 'Busca por nombre de usuario o IP (p. ej. 190.24.).'
    date_hierarchy = 'fecha'
    list_select_related = ['usuario']
    readonly_fields = ['fecha', 'username', 'usuario', 'exito', 'ip', 'origen', 'user_agent']
    actions = None

    @admin.display(description='Resultado', boolean=True, ordering='exito')
    def resultado(self, obj: RegistroAcceso) -> bool:
        return obj.exito

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
