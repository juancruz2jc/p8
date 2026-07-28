from django.db import models


class ProjectInquiry(models.Model):
    """Ficha de proyecto levantada por el chatbot (motor de reglas) al
    completar la entrevista de perfil + datos de contacto."""

    class TipoProyecto(models.TextChoices):
        OBRA_NUEVA = 'obra_nueva', 'Obra nueva'
        REMODELACION = 'remodelacion', 'Remodelación'
        OTRO = 'otro', 'Otro'

    class ZonaUbicacion(models.TextChoices):
        URBANA = 'urbana', 'Urbana'
        RURAL = 'rural', 'Rural'

    class EstadoSolicitud(models.TextChoices):
        PENDIENTE = 'pendiente', 'Pendiente de revisión'
        CONTACTADO = 'contactado', 'Contactado'
        DESCARTADO = 'descartado', 'Descartado'

    session = models.ForeignKey(
        'chatbot.ChatSession', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='inquiries', verbose_name='Sesión de chat',
    )

    cliente_nombre = models.CharField(max_length=150, blank=True, default='')
    cliente_email = models.EmailField(blank=True, default='')
    cliente_telefono = models.CharField(max_length=20, blank=True, default='')

    tipo_proyecto = models.CharField(max_length=20, choices=TipoProyecto.choices, default=TipoProyecto.OTRO)
    descripcion = models.TextField(blank=True, default='')
    area_m2 = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    presupuesto_cliente = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)

    ubicacion_municipio = models.CharField(max_length=100, blank=True, default='')
    ubicacion_zona = models.CharField(max_length=10, choices=ZonaUbicacion.choices, null=True, blank=True)
    plazo_dias = models.PositiveIntegerField(null=True, blank=True)
    observaciones = models.TextField(blank=True, default='')

    estado = models.CharField(max_length=20, choices=EstadoSolicitud.choices, default=EstadoSolicitud.PENDIENTE)

    conversacion_chatbot = models.JSONField(default=list, blank=True)
    creado_por_ip = models.GenericIPAddressField(null=True, blank=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-fecha_creacion']
        verbose_name = 'Solicitud de proyecto'
        verbose_name_plural = 'Solicitudes de proyecto'

    def __str__(self):
        return f"{self.cliente_nombre or 'Sin nombre'} — {self.get_tipo_proyecto_display()} ({self.estado})"


class GalleryProject(models.Model):
    CATEGORY_CHOICES = [
        ('residencial', 'Residencial'),
        ('educativo', 'Educativo'),
        ('militar', 'Militar / Seguridad'),
        ('empresarial', 'Empresarial / Institucional'),
    ]

    name = models.CharField(max_length=200, verbose_name='Nombre del proyecto')
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES, verbose_name='Categoría', db_index=True)
    city = models.CharField(max_length=100, verbose_name='Ciudad')
    department = models.CharField(max_length=100, verbose_name='Departamento')
    description = models.TextField(verbose_name='Descripción')
    image = models.ImageField(upload_to='projects/', blank=True, null=True, verbose_name='Imagen')
    is_featured = models.BooleanField(default=False, verbose_name='Destacado')
    order = models.PositiveIntegerField(default=0, verbose_name='Orden')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['order', '-created_at']
        verbose_name = 'Proyecto'
        verbose_name_plural = 'Proyectos'

    def __str__(self):
        return f"{self.name} — {self.city}"

    def get_category_color(self) -> str:
        colors = {
            'residencial': '#2563EB',
            'educativo': '#16A34A',
            'militar': '#7C3AED',
            'empresarial': '#D97706',
        }
        return colors.get(self.category, '#6B7280')

    def get_category_icon(self) -> str:
        icons = {
            'residencial': 'home',
            'educativo': 'graduation-cap',
            'militar': 'shield',
            'empresarial': 'building-2',
        }
        return icons.get(self.category, 'briefcase')
