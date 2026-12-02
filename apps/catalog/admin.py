# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/catalog/admin.py
# -----------------------------------------------------------------------------
# Admin de Django del catálogo.
# =============================================================================
from django.contrib import admin

from apps.catalog.models import CategoriaItem, CatalogItem, CostParameter, PriceHistory


@admin.register(CategoriaItem)
class CategoriaItemAdmin(admin.ModelAdmin):
    list_display = ['nombre', 'activo']
    list_filter = ['activo']
    search_fields = ['nombre']


class PriceHistoryInline(admin.TabularInline):
    model = PriceHistory
    extra = 0
    fields = ['fecha', 'precio_anterior', 'precio']
    readonly_fields = ['fecha', 'precio_anterior', 'precio']
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False  # Lo llena CatalogItem.save(), no se escribe a mano.


@admin.register(CatalogItem)
class CatalogItemAdmin(admin.ModelAdmin):
    list_display = ['nombre', 'categoria', 'tipo', 'unidad_medida', 'precio_base', 'fecha_precio', 'activo']
    list_filter = ['tipo', 'categoria', 'activo']
    search_fields = ['nombre']
    readonly_fields = ['fecha_creacion', 'fecha_actualizacion_precio']
    inlines = [PriceHistoryInline]

    @admin.display(description='Precio vigente desde', ordering='fecha_actualizacion_precio')
    def fecha_precio(self, obj: CatalogItem):
        return obj.fecha_precio


@admin.register(CostParameter)
class CostParameterAdmin(admin.ModelAdmin):
    list_display = ['nombre', 'tipo', 'aplica_a', 'valor', 'activo']
    list_filter = ['tipo', 'aplica_a', 'activo']
    search_fields = ['nombre']
