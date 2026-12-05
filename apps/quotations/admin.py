# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/quotations/admin.py
# -----------------------------------------------------------------------------
# Admin de Django de cotizaciones.
# =============================================================================
from django.contrib import admin

from apps.quotations.models import Quotation, SequenceCounter


@admin.register(Quotation)
class QuotationAdmin(admin.ModelAdmin):
    list_display = ['numero_cotizacion', 'apu', 'cliente_email', 'estado', 'fecha_creacion']
    list_filter = ['estado', 'retirada']
    search_fields = ['numero_cotizacion', 'cliente_email', 'apu__nombre_proyecto']
    readonly_fields = ['numero_cotizacion', 'public_token', 'fecha_creacion']


@admin.register(SequenceCounter)
class SequenceCounterAdmin(admin.ModelAdmin):
    list_display = ['anio', 'ultimo_numero']
