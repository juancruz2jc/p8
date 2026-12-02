# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/portal/admin.py
# -----------------------------------------------------------------------------
# Admin de Django (/admin/) para Solicitudes, Proyectos del portafolio y
# Artículos. Campo nuevo en un modelo -> agrégalo a list_display / fieldsets
# / readonly_fields según quieras verlo. Los filtros de la lista se agregan
# en list_filter y la búsqueda en search_fields.
# =============================================================================
from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html, format_html_join
from django.utils.text import Truncator
from .models import ArticuloEducativo, GalleryProject, ProjectInquiry


@admin.register(GalleryProject)
class GalleryProjectAdmin(admin.ModelAdmin):
    list_display = ['name', 'category', 'city', 'is_featured', 'order']
    list_filter = ['category', 'is_featured']
    search_fields = ['name', 'city', 'description']
    list_editable = ['is_featured', 'order']
    ordering = ['order', 'name']


@admin.register(ArticuloEducativo)
class ArticuloEducativoAdmin(admin.ModelAdmin):
    list_display = ['orden', 'titulo', 'slug', 'publicado', 'actualizado']
    list_display_links = ['titulo']
    list_editable = ['orden', 'publicado']
    list_filter = ['publicado']
    search_fields = ['titulo', 'resumen_corto', 'contenido']
    ordering = ['orden', 'titulo']
    # El slug se sugiere desde el título solo al CREAR; al editar no cambia
    # (es el identificador estable para enlazar — ver el modelo).
    prepopulated_fields = {'slug': ('titulo',)}


@admin.register(ProjectInquiry)
class ProjectInquiryAdmin(admin.ModelAdmin):
    list_display = [
        'cliente_nombre', 'servicio_ids', 'categoria_servicio',
        'ubicacion_municipio', 'ubicacion_zona', 'aplica_viaticos',
        'cotizacion_tras_visita', 'urgencia_detectada', 'estado',
        'notas_internas_corta', 'fecha_creacion',
    ]
    list_filter = [
        'estado', 'categoria_servicio', 'cotizacion_tras_visita', 'tipo_proyecto',
        'ubicacion_zona', 'aplica_viaticos', 'urgencia_detectada', 'fuente_ubicacion', 'departamento',
        'nivel', 'perfil',
    ]
    search_fields = ['cliente_nombre', 'cliente_email', 'cliente_telefono', 'ubicacion_municipio', 'direccion',
                     'referencia', 'departamento']
    list_editable = ['estado']
    readonly_fields = [
        'session', 'conversacion_chatbot', 'creado_por_ip', 'fecha_creacion', 'fecha_actualizacion',
        'servicio_ids', 'categoria_servicio', 'roles_identificados', 'servicios_detalle',
        'precio_solo_mano_obra', 'precio_con_materiales',
        'area_o_longitud', 'precio_total_solo_mano_obra', 'precio_total_con_materiales',
        'cotizacion_tras_visita', 'aplica_viaticos', 'urgencia_detectada',
        'apu_acciones',
    ]
    ordering = ['-fecha_creacion']

    # Addendum (selección de múltiples servicios): sin `fieldsets`, Django
    # simplemente listaba los campos en orden de declaración del modelo, y
    # el trío heredado (`precio_solo_mano_obra`, `precio_con_materiales`,
    # `area_o_longitud` — solo el PRIMER servicio) quedaba mezclado entre
    # los demás campos con un `verbose_name` largo como única advertencia,
    # fácil de pasar por alto para alguien que entra a revisar rápido. Se
    # aísla en su propia sección con encabezado explícito, después de
    # "Servicios (desglose)" para que "arriba" en la descripción tenga
    # sentido en el orden real de la página.
    fieldsets = [
        ('Cliente', {
            'fields': ['cliente_nombre', 'cliente_email', 'cliente_telefono'],
        }),
        ('Proyecto', {
            'fields': [
                'tipo_proyecto', 'descripcion', 'area_m2', 'presupuesto_cliente',
                'plazo_dias', 'observaciones',
            ],
        }),
        ('Ubicación', {
            'fields': ['ubicacion_municipio', 'ubicacion_zona', 'direccion', 'aplica_viaticos'],
        }),
        ('Gestión interna', {
            'fields': ['estado', 'urgencia_detectada', 'notas_internas', 'apu_acciones'],
        }),
        ('Servicios identificados', {
            'fields': ['servicio_ids', 'categoria_servicio', 'roles_identificados'],
        }),
        ('Servicios (desglose)', {
            'fields': ['servicios_detalle'],
            'description': 'Un ítem por cada servicio acumulado en la solicitud — '
                            'fuente autoritativa para cualquier cantidad de servicios.',
        }),
        ('Datos heredados — solo el primer servicio', {
            'fields': ['precio_solo_mano_obra', 'precio_con_materiales', 'area_o_longitud'],
            'description': 'Estos tres campos resumen ÚNICAMENTE el primer servicio de la '
                            'solicitud, por compatibilidad con lecturas antiguas. Si la '
                            'solicitud combina varios servicios, revisa "Servicios (desglose)" '
                            'arriba para el detalle completo de cada uno.',
        }),
        ('Estimado total (todos los servicios)', {
            'fields': [
                'precio_total_solo_mano_obra', 'precio_total_con_materiales',
                'cotizacion_tras_visita',
            ],
        }),
        ('Metadatos', {
            'fields': [
                'session', 'conversacion_chatbot', 'creado_por_ip',
                'fecha_creacion', 'fecha_actualizacion',
            ],
        }),
    ]

    def get_readonly_fields(self, request, obj=None):
        # Descartar es definitivo (ver ProjectInquiry.clean, que además
        # rechaza el cambio desde la columna editable del listado).
        campos = list(super().get_readonly_fields(request, obj))
        if obj and obj.esta_descartada:
            campos += ['estado', 'motivo_descarte']
        return campos

    @admin.display(description='Notas internas')
    def notas_internas_corta(self, obj: ProjectInquiry) -> str:
        """Vista previa truncada en la lista — separada a propósito de
        `observaciones` (que sí sale del cliente): esta es la única columna
        de la lista que el equipo escribe para sí mismo."""
        return Truncator(obj.notas_internas).chars(60)

    @admin.display(description='APU')
    def apu_acciones(self, obj: ProjectInquiry):
        """Addendum Módulo 3, Paso 3: punto de entrada para armar la
        cotización a partir de esta solicitud — enlaza al panel
        (/admin-p8/), que usa un sistema de sesión/roles separado de este
        admin nativo (ver docs/ANEXO1_SRS_MODULO_ADMINISTRATIVO.md); un
        usuario logueado aquí pero sin rol en el panel verá el login o un
        403 al hacer clic, es la fricción esperada de tener dos sistemas
        de acceso distintos, no un bug de este botón."""
        if not obj.pk:
            return '—'
        crear_url = reverse('admin_panel:apu_nuevo') + f'?solicitud={obj.pk}'
        html = format_html(
            '<a href="{}" target="_blank" rel="noopener"><strong>Abrir en el panel p8</strong></a> '
            '(flujo completo: agendar, APU, cotización) · '
            '<a href="{}" target="_blank" rel="noopener">Crear APU desde esta solicitud</a>',
            reverse('admin_panel:solicitud_detalle', args=[obj.pk]), crear_url,
        )
        existentes = list(obj.apus.all())
        if existentes:
            enlaces = format_html_join(
                ', ',
                '<a href="{}" target="_blank" rel="noopener">{}</a>',
                (
                    (reverse('admin_panel:apu_detalle', args=[apu.pk]), apu.nombre_proyecto or f'APU #{apu.pk}')
                    for apu in existentes
                ),
            )
            html = format_html(
                '{}<br><span style="color:#6b7280;font-size:12px;">APUs ya creados desde esta solicitud: {}</span>',
                html, enlaces,
            )
        return html
