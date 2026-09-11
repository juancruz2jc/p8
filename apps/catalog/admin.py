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
    readonly_fields = ['precio', 'fecha']
    can_delete = False


@admin.register(CatalogItem)
class CatalogItemAdmin(admin.ModelAdmin):
    list_display = ['nombre', 'categoria', 'tipo', 'unidad_medida', 'precio_base', 'activo']
    list_filter = ['tipo', 'categoria', 'activo']
    search_fields = ['nombre']
    inlines = [PriceHistoryInline]


@admin.register(CostParameter)
class CostParameterAdmin(admin.ModelAdmin):
    list_display = ['nombre', 'tipo', 'aplica_a', 'valor', 'activo']
    list_filter = ['tipo', 'aplica_a', 'activo']
    search_fields = ['nombre']
