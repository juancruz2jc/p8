# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/requests_mgmt/admin.py
# -----------------------------------------------------------------------------
# Historial de solicitudes en /admin/: SOLO LECTURA (no se agrega, edita ni
# borra a mano; los eventos los crea registrar_evento en eventos.py).
# =============================================================================
from django.contrib import admin

from .models import CambioSolicitud, EventoSolicitud


@admin.register(EventoSolicitud)
class EventoSolicitudAdmin(admin.ModelAdmin):
    list_display = ['fecha', 'solicitud', 'tipo', 'usuario', 'detalle']
    list_filter = ['tipo']
    search_fields = ['solicitud__cliente_nombre', 'detalle']
    date_hierarchy = 'fecha'
    readonly_fields = ['solicitud', 'tipo', 'fecha', 'usuario', 'detalle']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CambioSolicitud)
class CambioSolicitudAdmin(admin.ModelAdmin):
    """N23: cambios del cliente tras el envío (solo lectura, como el historial)."""
    list_display = ('solicitud', 'campo', 'valor_anterior', 'valor_nuevo', 'aplicado', 'origen', 'fecha')
    list_filter = ('campo', 'aplicado')
    readonly_fields = ('solicitud', 'campo', 'valor_anterior', 'valor_nuevo', 'aplicado', 'origen', 'fecha')

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
