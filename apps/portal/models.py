# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/portal/models.py
# -----------------------------------------------------------------------------
# Modelos del PORTAL: ProjectInquiry (la SOLICITUD que crea el chatbot y
# que gestiona el panel), GalleryProject (portafolio) y ArticuloEducativo.
# - Campo nuevo: agrégalo aquí -> python manage.py makemigrations portal ->
#   python manage.py migrate. Si lo llena el chatbot, agrégalo también en
#   conversation_manager._generar_ficha_proyecto y en apps/chatbot/views.py
#   (ProjectInquiry.objects.create). Para verlo en el panel, en
#   templates/requests_mgmt/solicitud_detail.html; para editarlo en /admin/,
#   en apps/portal/admin.py.
# - Nueva opción de un choices (estado, perfil, categoría...): agrégala en la
#   clase TextChoices + makemigrations (Django guarda los choices).
# - Nunca borres un campo con datos sin respaldo (python manage.py respaldar_bd).
# - N56: ProjectInquiry.origen (real/piloto/demo) e id_origen; ver apps/core/origen.py.
# =============================================================================
from django.contrib.staticfiles import finders
from django.core.exceptions import ValidationError
from django.db import models
from django.templatetags.static import static
from django.urls import reverse
from django.utils.text import slugify

from apps.core.origen import campo_id_origen, campo_origen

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
    # Municipio validado contra DIVIPOLA en el chatbot (ver
    # apps/chatbot/engine/rules/municipios.py). Vacíos en solicitudes previas.
    municipio_codigo = models.CharField(max_length=5, blank=True, default='',
                                        verbose_name='Código DANE del municipio')
    departamento = models.CharField(max_length=100, blank=True, default='')
    ubicacion_zona = models.CharField(max_length=10, choices=ZonaUbicacion.choices, null=True, blank=True)
    # Dirección del lugar del trabajo: la que escribió el cliente (camino
    # escrito) o la aproximada que devolvió el geocodificador para el punto
    # del mapa (`fuente_ubicacion`).
    direccion = models.CharField(max_length=255, blank=True, default='', verbose_name='Dirección')
    # Punto marcado en el mapa del chatbot (vacíos en el camino escrito y en
    # solicitudes previas) y distancia en línea recta desde la sede
    # (settings.BASE_LAT/BASE_LNG), no por carretera.
    latitud = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitud = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    distancia_km = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True,
                                       verbose_name='Distancia en línea recta (km)')
    referencia = models.CharField(max_length=255, blank=True, default='', verbose_name='Referencia para llegar')

    class FuenteUbicacion(models.TextChoices):
        MAPA = 'mapa', 'Punto en el mapa'
        ESCRITO = 'escrito', 'Escrita por el cliente'

    fuente_ubicacion = models.CharField(max_length=10, choices=FuenteUbicacion.choices, blank=True, default='')

    # Perfilamiento (P4): prioridad INTERNA de atención calculada con reglas
    # fijas (apps/chatbot/engine/rules/calificacion.py). El cliente nunca ve
    # el puntaje. Vacíos en solicitudes previas ("Sin calificar").
    class Perfil(models.TextChoices):
        PROPIETARIO = 'propietario', 'Propietario'
        PROFESIONAL = 'profesional', 'Maestro de obra o profesional'
        EMPRESA = 'empresa', 'Empresa o entidad'
        EXPLORANDO = 'explorando', 'Solo está explorando'

    class Nivel(models.TextChoices):
        PRIORITARIO = 'Prioritario', 'Prioritario'
        CALIFICADO = 'Calificado', 'Calificado'
        EXPLORADOR = 'Explorador', 'Explorador'
        CURIOSO = 'Curioso', 'Curioso'

    perfil = models.CharField(max_length=15, choices=Perfil.choices, blank=True, default='')

    # PERFIL DEL CLIENTE y PRIORIDAD ESTRATÉGICA (v2.4): otros dos ejes,
    # independientes del nivel. NO cambian el puntaje ni ningún precio.
    # Reglas en apps/chatbot/engine/rules/perfiles.py; el equipo puede
    # corregir el perfil a mano en la ficha (origen "manual").
    class PerfilCliente(models.TextChoices):
        PROPIETARIO_VIVIENDA = 'propietario_vivienda', 'Propietario de vivienda'
        PROPIETARIO_NEGOCIO = 'propietario_negocio', 'Propietario de negocio'
        EMPRESA_PRIVADA = 'empresa_privada', 'Empresa privada'
        ENTIDAD_PUBLICA = 'entidad_publica', 'Entidad pública'
        INTERMEDIARIO = 'intermediario', 'Intermediario (arquitecto, maestro, administrador…)'
        POR_DEFINIR = 'por_definir', 'Por definir'

    class PerfilOrigen(models.TextChoices):
        PREGUNTADO = 'preguntado', 'Lo respondió el cliente'
        DETECTADO = 'detectado', 'Detectado en la conversación'
        MANUAL = 'manual', 'Corregido por el equipo'

    class PrioridadEstrategica(models.TextChoices):
        NORMAL = 'normal', 'Normal'
        ALTA = 'alta', 'Alta'

    perfil_cliente = models.CharField(max_length=25, choices=PerfilCliente.choices,
                                      default=PerfilCliente.POR_DEFINIR, db_index=True,
                                      verbose_name='Perfil del cliente')
    perfil_origen = models.CharField(max_length=12, choices=PerfilOrigen.choices, blank=True, default='',
                                     verbose_name='Origen del perfil')
    prioridad_estrategica = models.CharField(max_length=8, choices=PrioridadEstrategica.choices,
                                             default=PrioridadEstrategica.NORMAL, db_index=True,
                                             verbose_name='Prioridad estratégica')
    puntaje = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name='Puntaje de prioridad')
    nivel = models.CharField(max_length=15, choices=Nivel.choices, blank=True, default='', verbose_name='Nivel')
    desglose = models.JSONField(default=dict, blank=True, verbose_name='Desglose del puntaje')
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
    # N23: el cliente pidió un cambio por el chat cuando el equipo ya había
    # revisado la solicitud (el cambio quedó como nota, sin sobrescribir).
    # Historial: apps/requests_mgmt/models.py (CambioSolicitud).
    con_cambios_cliente = models.BooleanField(default=False, verbose_name='Con cambios del cliente')

    # Exclusivamente del equipo de p8: a diferencia de `observaciones` (lo
    # que el CLIENTE contó en el chat), esto lo escribe un admin tras
    # revisar/contactar la solicitud. El chatbot nunca lo toca.
    notas_internas = models.TextField(
        blank=True, default='',
        verbose_name='Notas internas',
        help_text='Notas del equipo — no visible para el cliente.',
    )
    # Obligatorio al descartar (ver SolicitudGestionForm). A diferencia de
    # `notas_internas`, este texto SÍ le llega al cliente si el admin elige
    # avisarle por WhatsApp o por correo (ver apps/requests_mgmt/avisos.py).
    motivo_descarte = models.TextField(
        blank=True, default='',
        verbose_name='Motivo del descarte',
        help_text='Se le envía al cliente si eliges avisarle.',
    )

    # --- Árbol de servicios (Paso 3 del rediseño del chatbot) ---
    # IDs de `chatbot_p8/data/arbol_servicios.json` (ej. ["24a"]). Lista en
    # vez de un solo valor: el árbol resuelve un servicio por pasada, pero
    # el dato no debe asumir que nunca habrá más de uno.
    servicio_ids = models.JSONField(default=list, blank=True, verbose_name='Servicios identificados')
    # Categorías del árbol involucradas, unidas por ", " si la solicitud
    # combina varios servicios de categorías distintas (addendum:
    # selección de múltiples servicios).
    categoria_servicio = models.CharField(max_length=60, blank=True, default='', verbose_name='Categoría del árbol')
    # Roles identificados en Fase 2 — uso interno del equipo, nunca se le
    # muestra al cliente como pregunta (ver conversation_manager.py). Unión
    # de los roles de TODOS los servicios acumulados, sin duplicados.
    roles_identificados = models.JSONField(default=list, blank=True, verbose_name='Roles identificados')
    # Addendum (selección de múltiples servicios): desglose completo de
    # CADA servicio acumulado en la solicitud (nombre, categoría, unidad,
    # área, precios propios) — ver
    # `ConversationManager._generar_ficha_proyecto`. Es la fuente
    # autoritativa para cualquier cantidad de servicios; los campos de
    # abajo (`precio_solo_mano_obra`, `area_o_longitud`, etc.) resumen solo
    # el PRIMER servicio, por compatibilidad con lecturas existentes.
    servicios_detalle = models.JSONField(
        default=list, blank=True, verbose_name='Desglose por servicio',
        help_text='Un ítem por cada servicio acumulado en la solicitud '
                  '(nombre, categoría, precios y área propios).',
    )
    # Tarifa UNITARIA del PRIMER servicio acumulado (por m²/ml/unidad, tal
    # como está en el dato) — ver `servicios_detalle` para el resto.
    precio_solo_mano_obra = models.JSONField(null=True, blank=True, verbose_name='Precio solo mano de obra (unitario, 1er servicio)')
    precio_con_materiales = models.JSONField(null=True, blank=True, verbose_name='Precio con materiales (unitario, 1er servicio)')
    # Área o longitud aproximada del PRIMER servicio acumulado (solo aplica
    # a servicios cobrados por m²/ml) — ver `servicios_detalle` para el
    # resto. El TOTAL de abajo, en cambio, SÍ es la suma de TODOS los
    # servicios acumulados (adición estimada de mano de obra por
    # separado, y de mano de obra + materiales por separado) — addendum
    # del Paso 3: el cliente necesita "cuánto se le va a ir la obra", no
    # solo la tarifa.
    area_o_longitud = models.FloatField(null=True, blank=True, verbose_name='Área/longitud aproximada informada (1er servicio)')
    precio_total_solo_mano_obra = models.JSONField(null=True, blank=True, verbose_name='Total estimado solo mano de obra (suma)')
    precio_total_con_materiales = models.JSONField(null=True, blank=True, verbose_name='Total estimado con materiales (suma)')
    # True cuando AL MENOS UNO de los servicios acumulados no tenía precio
    # en el dato (ej. construcción mixta) y se le avisó al cliente que se
    # cotiza tras visita/planos, en vez de inventar un rango.
    cotizacion_tras_visita = models.BooleanField(default=False, verbose_name='Cotización tras visita técnica')

    conversacion_chatbot = models.JSONField(default=list, blank=True)
    creado_por_ip = models.GenericIPAddressField(null=True, blank=True)
    # Momento en que el cliente aceptó el tratamiento de sus datos en el
    # chatbot (Ley 1581 de 2012), antes de dar cualquier dato personal. Vacía
    # en solicitudes anteriores a este paso o creadas a mano.
    autorizacion_datos_fecha = models.DateTimeField(
        null=True, blank=True, verbose_name='Autorización de tratamiento de datos',
    )
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    # N56: real / piloto (importado de las pruebas con usuarios) / demo; ver
    # apps/core/origen.py (guardas: sin correos, cupos ni límites).
    origen = campo_origen()
    id_origen = campo_id_origen()

    class Meta:
        ordering = ['-fecha_creacion']
        verbose_name = 'Solicitud de proyecto'
        verbose_name_plural = 'Solicitudes de proyecto'

    def __str__(self):
        return f"{self.cliente_nombre or 'Sin nombre'} — {self.get_tipo_proyecto_display()} ({self.estado})"

    @property
    def desglose_legible(self) -> list:
        """[{categoria, puntos, maximo, motivos}] para el panel: sirve para
        explicarle al cliente cómo se calculó su prioridad."""
        from apps.chatbot.engine.rules.calificacion import explicar
        return explicar(self.desglose or {})

    @property
    def area_por_medir(self) -> bool:
        """N31: sin área y con algún trabajo «por medir en la visita»."""
        return self.area_m2 is None and any(
            isinstance(d, dict) and d.get('area_pendiente') for d in (self.servicios_detalle or []))

    @property
    def nivel_o_sin_calificar(self) -> str:
        return self.nivel or 'Sin calificar'

    @property
    def tiene_punto(self) -> bool:
        return self.latitud is not None and self.longitud is not None

    @property
    def coordenadas_texto(self) -> str:
        """'2.444800,-76.614700' (punto decimal, sin espacios) o ''."""
        return f"{self.latitud:.6f},{self.longitud:.6f}" if self.tiene_punto else ''

    @property
    def url_maps_busqueda(self) -> str:
        if not self.tiene_punto:
            return ''
        return f"https://www.google.com/maps/search/?api=1&query={self.coordenadas_texto}"

    @property
    def url_maps_ruta(self) -> str:
        if not self.tiene_punto:
            return ''
        return f"https://www.google.com/maps/dir/?api=1&destination={self.coordenadas_texto}"

    @property
    def esta_descartada(self) -> bool:
        return self.estado == self.EstadoSolicitud.DESCARTADO

    def clean(self):
        # Descartar es definitivo: una solicitud descartada no vuelve a
        # otro estado (ni desde el panel ni desde el admin de Django, que
        # también validan con este clean()).
        super().clean()
        if not self.pk:
            return
        anterior = type(self).objects.filter(pk=self.pk).values_list('estado', flat=True).first()
        if anterior == self.EstadoSolicitud.DESCARTADO and not self.esta_descartada:
            raise ValidationError({'estado': 'La solicitud está descartada y no puede cambiar de estado.'})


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

    def get_category_badge_color(self) -> str:
        """Fondo opaco de la insignia de categoría, solo para las categorías
        cuyo color con texto blanco no llega a 4,5:1 (WCAG AA, texto de 12 px).
        Mismo tono que get_category_color, oscurecido lo mínimo. Cadena vacía
        para las demás: la plantilla usa entonces el color de categoría
        semitransparente de siempre."""
        return {
            'educativo': '#12873D',    # #16A34A da 3,30:1; este, 4,61:1
            'empresarial': '#B16105',  # #D97706 da 3,19:1; este, 4,58:1
        }.get(self.category, '')

    def get_image_url(self) -> str | None:
        """URL de la foto del proyecto: la subida desde el admin si existe;
        si no, la del repositorio en `static/images/projects/<slug del
        nombre>.webp`. None si no hay ninguna (la tarjeta usa el SVG)."""
        if self.image:
            return self.image.url
        ruta = f'images/projects/{slugify(self.name)}.webp'
        return static(ruta) if finders.find(ruta) else None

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
