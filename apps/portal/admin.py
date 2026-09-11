from django.contrib import admin
from .models import GalleryProject, ProjectInquiry


@admin.register(GalleryProject)
class GalleryProjectAdmin(admin.ModelAdmin):
    list_display = ['name', 'category', 'city', 'is_featured', 'order']
    list_filter = ['category', 'is_featured']
    search_fields = ['name', 'city', 'description']
    list_editable = ['is_featured', 'order']
    ordering = ['order', 'name']


@admin.register(ProjectInquiry)
class ProjectInquiryAdmin(admin.ModelAdmin):
    list_display = [
        'cliente_nombre', 'servicio_ids', 'categoria_servicio',
        'ubicacion_municipio', 'ubicacion_zona', 'aplica_viaticos',
        'cotizacion_tras_visita', 'urgencia_detectada', 'estado', 'fecha_creacion',
    ]
    list_filter = [
        'estado', 'categoria_servicio', 'cotizacion_tras_visita', 'tipo_proyecto',
        'ubicacion_zona', 'aplica_viaticos', 'urgencia_detectada',
    ]
    search_fields = ['cliente_nombre', 'cliente_email', 'cliente_telefono', 'ubicacion_municipio']
    list_editable = ['estado']
    readonly_fields = [
        'session', 'conversacion_chatbot', 'creado_por_ip', 'fecha_creacion', 'fecha_actualizacion',
        'servicio_ids', 'categoria_servicio', 'roles_identificados',
        'precio_solo_mano_obra', 'precio_con_materiales',
        'area_o_longitud', 'precio_total_solo_mano_obra', 'precio_total_con_materiales',
        'cotizacion_tras_visita', 'aplica_viaticos', 'urgencia_detectada',
    ]
    ordering = ['-fecha_creacion']
