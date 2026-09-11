from django.contrib import admin

from apps.apu.models import APU, APUCostParameter, APUItem


class APUItemInline(admin.TabularInline):
    model = APUItem
    extra = 0


class APUCostParameterInline(admin.TabularInline):
    model = APUCostParameter
    extra = 0


@admin.register(APU)
class APUAdmin(admin.ModelAdmin):
    list_display = ['nombre_proyecto', 'cliente_nombre', 'estado', 'creado_por', 'fecha_actualizacion']
    list_filter = ['estado']
    search_fields = ['nombre_proyecto', 'cliente_nombre']
    inlines = [APUItemInline, APUCostParameterInline]
