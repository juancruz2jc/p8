# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/agenda/admin.py
# -----------------------------------------------------------------------------
# Admin de Django para las citas.
# =============================================================================
from django.contrib import admin

from apps.agenda.models import Appointment


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ['titulo', 'fecha_hora', 'cliente_nombre', 'estado', 'proyecto_inquiry', 'creado_por']
    list_filter = ['estado']
    search_fields = ['titulo', 'cliente_nombre', 'ubicacion', 'cliente_email']
    readonly_fields = ['proyecto_inquiry']
