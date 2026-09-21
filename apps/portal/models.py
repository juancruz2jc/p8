from django.db import models
from django.urls import reverse

from .articulos import render_markdown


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

    class Urgencia(models.TextChoices):
        NORMAL = 'NORMAL', 'Normal'
        CRITICA = 'CRÍTICA', 'Crítica'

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
    # True cuando aplica la política de viáticos (proyecto fuera de Popayán
    # y/o zona rural — ver `conversation_manager._requiere_aviso_viaticos`):
    # no hay tarifa fija de visita, los costos de desplazamiento se
    # acuerdan con el cliente antes de confirmar la visita.
    aplica_viaticos = models.BooleanField(default=False, verbose_name='Aplica política de viáticos')
    plazo_dias = models.PositiveIntegerField(null=True, blank=True)
    observaciones = models.TextField(blank=True, default='')
    # Bandera interna, determinística (regex de palabras clave, no LLM) —
    # ver `apps.chatbot.engine.rules.regex_validators.detectar_urgencia`.
    # Solo sirve para que el equipo de p8 priorice al revisar la solicitud;
    # nunca cambia el flujo de la conversación con el cliente.
    urgencia_detectada = models.CharField(
        max_length=10, choices=Urgencia.choices, default=Urgencia.NORMAL,
        verbose_name='Urgencia detectada',
    )

    estado = models.CharField(max_length=20, choices=EstadoSolicitud.choices, default=EstadoSolicitud.PENDIENTE)

    # Exclusivamente del equipo de p8: a diferencia de `observaciones` (lo
    # que el CLIENTE contó en el chat), esto lo escribe un admin tras
    # revisar/contactar la solicitud. El chatbot nunca lo toca.
    notas_internas = models.TextField(
        blank=True, default='',
        verbose_name='Notas internas',
        help_text='Notas del equipo — no visible para el cliente.',
    )

    # --- Árbol de servicios (Paso 3 del rediseño del chatbot) ---
    # IDs de `chatbot_p8/data/arbol_servicios.json` (ej. ["24a"]). Lista en
    # vez de un solo valor: el árbol resuelve un servicio por pasada, pero
    # el dato no debe asumir que nunca habrá más de uno.
    servicio_ids = models.JSONField(default=list, blank=True, verbose_name='Servicios identificados')
    categoria_servicio = models.CharField(max_length=60, blank=True, default='', verbose_name='Categoría del árbol')
    # Roles identificados en Fase 2 — uso interno del equipo, nunca se le
    # muestra al cliente como pregunta (ver conversation_manager.py).
    roles_identificados = models.JSONField(default=list, blank=True, verbose_name='Roles identificados')
    # Tarifa UNITARIA (por m²/ml/unidad, tal como está en el dato).
    precio_solo_mano_obra = models.JSONField(null=True, blank=True, verbose_name='Precio solo mano de obra (unitario)')
    precio_con_materiales = models.JSONField(null=True, blank=True, verbose_name='Precio con materiales (unitario)')
    # Área o longitud aproximada que dio el cliente (solo aplica a
    # servicios cobrados por m²/ml) y el TOTAL resultante de multiplicar la
    # tarifa unitaria de arriba por esta cantidad — addendum del Paso 3:
    # el cliente necesita "cuánto se le va a ir la obra", no solo la tarifa.
    area_o_longitud = models.FloatField(null=True, blank=True, verbose_name='Área/longitud aproximada informada')
    precio_total_solo_mano_obra = models.JSONField(null=True, blank=True, verbose_name='Total estimado solo mano de obra')
    precio_total_con_materiales = models.JSONField(null=True, blank=True, verbose_name='Total estimado con materiales')
    # True cuando el servicio resuelto no tenía precio en el dato (ej.
    # construcción mixta) y se le avisó al cliente que se cotiza tras
    # visita/planos, en vez de inventar un rango.
    cotizacion_tras_visita = models.BooleanField(default=False, verbose_name='Cotización tras visita técnica')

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


class ArticuloEducativo(models.Model):
    """Artículo de la sección educativa "Aprende" del sitio público: explica en
    lenguaje sencillo un término o proceso de construcción/remodelación.

    Diseñado también para la Fase 2 (detectar estos términos en las respuestas
    del chatbot y enlazarlos con un tooltip): `slug` es el identificador
    estable para enlazar, y `resumen_corto` es el texto del tooltip. Por eso el
    slug NO se regenera al editar el título (ver `load_articulos`).
    """

    slug = models.SlugField(
        max_length=120, unique=True,
        help_text='Identificador estable en la URL (/aprende/<slug>/) y para enlazar desde el chatbot. '
                  'No lo cambies una vez publicado: rompería los enlaces existentes.',
    )
    titulo = models.CharField(max_length=200)
    resumen_corto = models.CharField(
        max_length=300, blank=True,
        help_text='1-2 oraciones. Se muestra en la tarjeta del índice y será el texto del tooltip en la Fase 2.',
    )
    contenido = models.TextField(
        help_text='Texto completo en formato Markdown (párrafos, **negrita**, listas con "-" o "1.").',
    )
    orden = models.PositiveIntegerField(default=0, db_index=True, help_text='Menor número = aparece primero.')
    publicado = models.BooleanField(
        default=True, help_text='Desmarcar para ocultarlo del sitio (por ejemplo, mientras se revisa).',
    )
    creado = models.DateTimeField(auto_now_add=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['orden', 'titulo']
        verbose_name = 'Artículo educativo'
        verbose_name_plural = 'Artículos educativos'

    def __str__(self):
        return self.titulo

    def get_absolute_url(self) -> str:
        return reverse('learn_detail', kwargs={'slug': self.slug})

    @property
    def contenido_html(self):
        """`contenido` (Markdown) renderizado a HTML seguro."""
        return render_markdown(self.contenido)
