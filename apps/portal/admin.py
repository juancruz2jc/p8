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
    list_display = ['cliente_nombre', 'tipo_proyecto', 'ubicacion_municipio', 'estado', 'fecha_creacion']
    list_filter = ['estado', 'tipo_proyecto', 'ubicacion_zona']
    search_fields = ['cliente_nombre', 'cliente_email', 'cliente_telefono', 'ubicacion_municipio']
    list_editable = ['estado']
    readonly_fields = ['session', 'conversacion_chatbot', 'creado_por_ip', 'fecha_creacion', 'fecha_actualizacion']
    ordering = ['-fecha_creacion']
