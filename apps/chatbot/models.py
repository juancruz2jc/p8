# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/models.py
# -----------------------------------------------------------------------------
# ChatSession (una conversación: modo reglas/IA, estado JSON del motor en
# intake_state, puntaje, nivel, último paso y resultado) y ChatMessage (cada
# mensaje; los del asistente con duración y origen de la respuesta).
# - "Abandonada" se calcula al leer: ChatSession.con_resultado_actual().
# Campo nuevo -> makemigrations chatbot -> migrate. El ESTADO del motor no
# necesita migración: vive en intake_state (ver router._ESTADO_FIELDS).
# - ChatMessage.tokens_*: consumo de la nube en el turno, tal como lo
#   informó el proveedor (tokens_contados = entrada - caché + salida).
# - ConsumoNubeDia: tokens y llamadas por modelo y día UTC (cupo diario que
#   no se pierde al reiniciar; ver engine/presupuesto_nube.py).
# - Quejas: ChatMessage.es_queja/tipo_queja/nivel_queja (mensajes del
#   cliente) y ChatSession.queja_tipo/queja_nivel (la más grave). Las pone
#   apps/chatbot/alertas.py; tipos en engine/quejas.py.
# - SugerenciaSemanal: sugerencias del tablero de gestión (una por semana y
#   regla; apps/chatbot/sugerencias.py).
# - AlertaConversacion (una por sesión y tipo) y su historial EventoAlerta
#   (inmutable, como la auditoría). Panel: /admin-p8/alertas/.
# - N50: EncuestaSatisfaccion (una por sesión: calificación 1–10, si
#   recomendaría, observaciones y en qué momento se respondió) y
#   ChatSession.encuesta_ofrecida (el momento en que el chat ya la ofreció,
#   para no ofrecerla dos veces). Lógica en apps/chatbot/encuestas.py; panel
#   en /admin-p8/encuestas/.
# - N56: ChatSession.origen (real/piloto/demo) e id_origen; ver apps/core/origen.py.
# =============================================================================
import uuid
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import models
from django.db.models import Case, Exists, OuterRef, Q, Value, When
from django.utils import timezone

from apps.core.origen import campo_id_origen, campo_origen


class ChatSession(models.Model):
    MODE_CHOICES = [('intake', 'Reglas (intake)'), ('ai', 'IA (RAG)')]

    session_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    client_ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    mode = models.CharField(max_length=10, choices=MODE_CHOICES, default='intake')
    intake_state = models.JSONField(default=dict, blank=True)
    # Calificación progresiva de la sesión (ver engine/rules/calificacion.py),
    # también si nunca llega a solicitud. El panel solo cuenta sesiones por nivel.
    puntaje = models.PositiveSmallIntegerField(null=True, blank=True)
    nivel = models.CharField(max_length=15, blank=True, default='', db_index=True)

    class Resultado(models.TextChoices):
        EN_CURSO = 'en_curso', 'En curso'
        SOLICITUD = 'solicitud', 'Terminó en solicitud'
        # Pidió que una persona lo contactara sin cotización (reclamo, 6C):
        # terminó, no es abandono.
        CONTACTO = 'contacto', 'Terminó en contacto'
        ABANDONADA = 'abandonada', 'Abandonada'

    # Paso del motor en el último turno (ver router._ultimo_paso): se calcula
    # de intake_state, sin LLM. Vacío en sesiones anteriores a este campo.
    ultimo_paso = models.CharField(max_length=50, blank=True, default='', db_index=True)
    # Se guarda "en_curso" o "solicitud". "Abandonada" NO se guarda: se
    # decide al leer (ver con_resultado_actual / resultado_actual), con
    # settings.CHATBOT_ABANDONO_MINUTOS, sin tareas programadas.
    resultado = models.CharField(max_length=12, choices=Resultado.choices, default=Resultado.EN_CURSO)
    # Molestia del cliente que detectó la capa de intención (engine/
    # capa_intencion.py): el nivel más alto de la sesión (0 = ninguna, 1 =
    # confusión, 2 = molestia con el chat, 3 = enojo fuerte) y su motivo
    # (confusion, no_responde_lo_pedido, menus_repetidos, molestia_fuerte).
    # Para alertas futuras del panel; hoy solo se guarda.
    frustracion_nivel = models.PositiveSmallIntegerField(default=0)
    frustracion_motivo = models.CharField(max_length=40, blank=True, default='')
    # La queja más grave de la sesión (tipo de engine/quejas.py y nivel bajo,
    # medio o alto); vacíos si no hubo quejas.
    queja_tipo = models.CharField(max_length=20, blank=True, default='', db_index=True)
    queja_nivel = models.CharField(max_length=10, blank=True, default='')
    # N50: momento en que el chat ofreció la encuesta de satisfacción
    # (despues_de_envio / cierre_sin_envio); vacío si todavía no la ofreció.
    # Sirve para ofrecerla una sola vez por sesión (apps/chatbot/encuestas.py).
    encuesta_ofrecida = models.CharField(max_length=20, blank=True, default='')

    # N56: real / piloto (importado de las pruebas con usuarios) / demo; ver
    # apps/core/origen.py (guardas: sin correos, cupos ni límites).
    origen = campo_origen()
    id_origen = campo_id_origen()

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Sesión de chat'
        verbose_name_plural = 'Sesiones de chat'

    def __str__(self):
        return f"Sesión {str(self.session_id)[:8]}… — {self.created_at.strftime('%Y-%m-%d %H:%M')}"

    @staticmethod
    def limite_abandono():
        """Antes de este momento sin actividad, una sesión sin solicitud
        cuenta como abandonada."""
        minutos = getattr(settings, 'CHATBOT_ABANDONO_MINUTOS', 30)
        return timezone.now() - timedelta(minutes=minutos)

    @classmethod
    def con_resultado_actual(cls, queryset=None):
        """Queryset con la anotación `resultado_actual` (en_curso, solicitud
        o abandonada) para filtrar y mostrar en el panel."""
        from apps.portal.models import ProjectInquiry

        qs = cls.objects.all() if queryset is None else queryset
        tiene_solicitud = Exists(ProjectInquiry.objects.filter(session=OuterRef('pk')))
        return qs.annotate(
            tiene_solicitud=tiene_solicitud,
            resultado_actual=Case(
                When(Q(resultado=cls.Resultado.SOLICITUD) | Q(tiene_solicitud=True),
                     then=Value(cls.Resultado.SOLICITUD)),
                When(resultado=cls.Resultado.CONTACTO, then=Value(cls.Resultado.CONTACTO)),
                When(updated_at__lt=cls.limite_abandono(), then=Value(cls.Resultado.ABANDONADA)),
                default=Value(cls.Resultado.EN_CURSO),
                output_field=models.CharField(),
            ),
        )

    @property
    def resultado_actual_calculado(self) -> str:
        """Lo mismo que la anotación, para una sola sesión ya cargada."""
        if self.resultado == self.Resultado.SOLICITUD or self.inquiries.exists():
            return self.Resultado.SOLICITUD
        if self.resultado == self.Resultado.CONTACTO:
            return self.Resultado.CONTACTO
        if self.updated_at and self.updated_at < self.limite_abandono():
            return self.Resultado.ABANDONADA
        return self.Resultado.EN_CURSO

    def get_history(self) -> list:
        return [
            {'role': msg.role, 'content': msg.display_content or msg.content}
            for msg in self.messages.all()
        ]


class ChatMessage(models.Model):
    ROLE_CHOICES = [('user', 'Usuario'), ('assistant', 'Asistente')]

    session = models.ForeignKey(ChatSession, on_delete=models.CASCADE, related_name='messages')
    role = models.CharField(max_length=10, choices=ROLE_CHOICES)
    # `content` es lo que de verdad procesa el motor de reglas/IA (para un
    # click de botón del árbol, el `value` interno — ej. "plomeria_electricidad",
    # "__ir_a_rag__"). `display_content` es el texto legible que el usuario
    # vio en su propia burbuja (el `label` del botón); vacío para mensajes
    # escritos a mano, donde ambos coinciden. Sin esto, reconstruir el
    # historial desde el backend (ver ChatStateView / `get_history`) solo
    # tenía el value crudo para mostrar — bug reportado: el historial
    # reconstruido mostraba "plomeria_electricidad" o "__ir_a_rag__"
    # literalmente en vez de la etiqueta legible.
    display_content = models.TextField(blank=True, default='')
    content = models.TextField()
    timestamp = models.DateTimeField(auto_now_add=True)

    class Origen(models.TextChoices):
        # Parte 8: «reglas» solo cuando decidieron las reglas con una entrada
        # limpia; un respaldo NUNCA se muestra como «Motor de reglas».
        REGLAS = 'reglas', 'Reglas'
        VALIDADOR = 'validador', 'Reglas (validador de datos)'
        LLM_LOCAL = 'llm_local', 'Modelo local'
        LLM_NUBE = 'llm_nube', 'Modelo (nube)'
        RESPALDO = 'respaldo', 'Respaldo (sin modelo)'

    # Solo en mensajes del asistente (ver views.ChatMessageView y
    # engine/traza_turno.py): cuánto tardó el turno y quién produjo la
    # respuesta. Nulos en mensajes del cliente y en los anteriores.
    duracion_ms = models.PositiveIntegerField(null=True, blank=True)
    origen = models.CharField(max_length=10, choices=Origen.choices, null=True, blank=True)
    # Por qué se descartó la frase del modelo y se usó la respuesta segura
    # (engine/entendimiento_modelo.py: cifra, promesa, larga...). Vacío si no hubo descarte.
    motivo_descarte = models.CharField(max_length=40, blank=True, default='')
    # Consumo de la nube en el turno (sumado si hubo varias llamadas), tal como
    # lo devolvió el proveedor; nulos si no hubo llamadas. tokens_contados =
    # entrada - caché + salida (lo que cuenta para los límites del proveedor).
    modelo_nube = models.CharField(max_length=100, blank=True, default='')
    tokens_entrada = models.PositiveIntegerField(null=True, blank=True)
    tokens_salida = models.PositiveIntegerField(null=True, blank=True)
    tokens_cache = models.PositiveIntegerField(null=True, blank=True)
    tokens_contados = models.PositiveIntegerField(null=True, blank=True)
    # N18: cada llamada a un modelo del turno (auditoría de latencia):
    # [{"proveedor", "tarea", "ms", "marca" (frio | tibio | nube), "resultado"}].
    llamadas_modelo = models.JSONField(default=list, blank=True)
    # N19: eventos del turno para la auditoría, p. ej. {"tipo":
    # "estimado_referencial", "servicio", "claves", "min", "max", ...}.
    eventos = models.JSONField(default=list, blank=True)
    # Solo en mensajes del cliente: ¿es una queja?, de qué tipo
    # (engine/quejas.py) y con qué nivel (bajo, medio, alto).
    es_queja = models.BooleanField(default=False, db_index=True)
    tipo_queja = models.CharField(max_length=20, blank=True, default='')
    nivel_queja = models.CharField(max_length=10, blank=True, default='')
    # Solo en mensajes del cliente durante la toma de datos: el campo que
    # respondía (celular, correo...) y si el validador lo rechazó. Para la
    # métrica "datos rechazados" del tablero (apps/chatbot/tablero.py).
    campo_dato = models.CharField(max_length=40, blank=True, default='', db_index=True)
    dato_rechazado = models.BooleanField(default=False)

    class Meta:
        ordering = ['timestamp']
        verbose_name = 'Mensaje'
        verbose_name_plural = 'Mensajes'

    def __str__(self):
        return f"[{self.role}] {self.content[:60]}…"


class ConsumoNubeDia(models.Model):
    """Consumo de un modelo de la nube en un día (UTC), para el cupo diario."""

    fecha = models.DateField()
    modelo = models.CharField(max_length=100)
    llamadas = models.PositiveIntegerField(default=0)
    tokens_entrada = models.PositiveIntegerField(default=0)
    tokens_salida = models.PositiveIntegerField(default=0)
    tokens_cache = models.PositiveIntegerField(default=0)
    tokens_contados = models.PositiveIntegerField(default=0)
    # El proveedor dijo que se agotó el límite diario de este modelo.
    agotado = models.BooleanField(default=False)
    # Ya se avisó en el registro que pasó el 80 % del cupo diario.
    aviso_80 = models.BooleanField(default=False)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-fecha', 'modelo']
        constraints = [models.UniqueConstraint(fields=['fecha', 'modelo'], name='consumo_nube_dia_unico')]
        verbose_name = 'Consumo diario de la nube'
        verbose_name_plural = 'Consumo diario de la nube'

    def __str__(self):
        return f"{self.fecha} {self.modelo}: {self.tokens_contados} tokens, {self.llamadas} llamadas"


class AlertaConversacion(models.Model):
    """Una alerta de conversación para el equipo: una por sesión y tipo
    (generación idempotente en apps/chatbot/alertas.py)."""

    class Tipo(models.TextChoices):
        FRUSTRACION = 'frustracion', 'Frustración'
        RECLAMO_EMPRESA = 'reclamo_empresa', 'Reclamo a la empresa'
        ABANDONO_SIN_SOLICITUD = 'abandono_sin_solicitud', 'Abandono sin solicitud'
        SIN_AVANCE = 'sin_avance', 'Sin avance'
        PIDIO_PERSONA = 'pidio_persona', 'Pidió una persona'

    class Nivel(models.TextChoices):
        BAJO = 'bajo', 'Bajo'
        MEDIO = 'medio', 'Medio'
        ALTO = 'alto', 'Alto'

    class Estado(models.TextChoices):
        NUEVA = 'nueva', 'Nueva'
        EN_REVISION = 'en_revision', 'En revisión'
        RESUELTA = 'resuelta', 'Resuelta'
        DESCARTADA = 'descartada', 'Descartada'

    sesion = models.ForeignKey(ChatSession, on_delete=models.CASCADE, related_name='alertas',
                               verbose_name='Conversación')
    tipo = models.CharField(max_length=30, choices=Tipo.choices, db_index=True)
    # El tipo de queja (engine/quejas.py), si aplica.
    subtipo = models.CharField(max_length=20, blank=True, default='', db_index=True)
    motivo = models.CharField(max_length=255, blank=True, default='')
    nivel = models.CharField(max_length=10, choices=Nivel.choices, default=Nivel.MEDIO, db_index=True)
    # Para ordenar por nivel en la base (alto = 3).
    peso_nivel = models.PositiveSmallIntegerField(default=2, db_index=True)
    estado = models.CharField(max_length=15, choices=Estado.choices, default=Estado.NUEVA, db_index=True)
    notas = models.TextField(blank=True, default='')
    creada = models.DateTimeField(auto_now_add=True, db_index=True)
    actualizada = models.DateTimeField(auto_now=True)
    atendida_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='+', verbose_name='Atendida por')
    atendida_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-peso_nivel', '-creada', '-pk']
        constraints = [models.UniqueConstraint(fields=['sesion', 'tipo'], name='alerta_unica_por_sesion_y_tipo')]
        verbose_name = 'Alerta de conversación'
        verbose_name_plural = 'Alertas de conversación'

    def __str__(self):
        return f"{self.get_tipo_display()} ({self.get_nivel_display()}) — sesión #{self.sesion_id}"

    @property
    def subtipo_etiqueta(self) -> str:
        from .engine.quejas import ETIQUETAS
        return ETIQUETAS.get(self.subtipo, self.subtipo)


class EventoAlertaQuerySet(models.QuerySet):
    """Historial inmutable: ni update() ni delete() en bloque."""

    def update(self, **kwargs):
        raise PermissionDenied('El historial de una alerta no se puede modificar.')

    def delete(self):
        raise PermissionDenied('El historial de una alerta no se puede eliminar.')


class EventoAlerta(models.Model):
    """Un cambio en una alerta (creada, nivel, estado, nota), con quién lo
    hizo (vacío si fue el chat). Inmutable, como los registros de auditoría."""

    class Tipo(models.TextChoices):
        CREADA = 'creada', 'Alerta creada'
        NIVEL = 'nivel', 'Nivel actualizado'
        ESTADO = 'estado', 'Cambio de estado'
        NOTA = 'nota', 'Nota agregada'
        CONTACTO = 'contacto', 'El cliente dejó sus datos de contacto'
        NOTIFICADA = 'notificada', 'Aviso enviado al administrador'

    alerta = models.ForeignKey(AlertaConversacion, on_delete=models.CASCADE, related_name='eventos')
    tipo = models.CharField(max_length=15, choices=Tipo.choices)
    fecha = models.DateTimeField(default=timezone.now, db_index=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='+', verbose_name='Usuario')
    detalle = models.TextField(blank=True, default='')

    objects = EventoAlertaQuerySet.as_manager()

    class Meta:
        ordering = ['fecha', 'pk']
        verbose_name = 'Evento de alerta'
        verbose_name_plural = 'Historial de alertas'

    def __str__(self):
        return f"{self.get_tipo_display()} — alerta #{self.alerta_id} ({self.fecha:%Y-%m-%d %H:%M})"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise PermissionDenied('El historial de una alerta no se puede modificar.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionDenied('El historial de una alerta no se puede eliminar.')


class SugerenciaSemanal(models.Model):
    """Sugerencia del tablero de gestión, calculada por reglas (S1 a S8) para
    una semana (lunes). Una por semana y regla: se guarda para el historial."""

    class Prioridad(models.TextChoices):
        ALTA = 'alta', 'Alta'
        MEDIA = 'media', 'Media'
        BAJA = 'baja', 'Baja'

    class Estado(models.TextChoices):
        NUEVA = 'nueva', 'Nueva'
        APLICADA = 'aplicada', 'Aplicada'
        DESCARTADA = 'descartada', 'Descartada'

    semana = models.DateField(db_index=True, help_text='Lunes de la semana.')
    regla = models.CharField(max_length=4)
    prioridad = models.CharField(max_length=5, choices=Prioridad.choices, default=Prioridad.MEDIA)
    evidencia = models.JSONField(default=dict, blank=True)
    texto = models.TextField()
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.NUEVA, db_index=True)
    nota = models.TextField(blank=True, default='')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='+', verbose_name='Atendida por')
    creada = models.DateTimeField(auto_now_add=True)
    actualizada = models.DateTimeField(auto_now=True)
    atendida_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-semana', 'regla']
        constraints = [models.UniqueConstraint(fields=['semana', 'regla'], name='sugerencia_unica_por_semana')]
        verbose_name = 'Sugerencia semanal'
        verbose_name_plural = 'Sugerencias semanales'

    def __str__(self):
        return f"{self.regla} — semana del {self.semana:%Y-%m-%d}"


class EncuestaSatisfaccion(models.Model):
    """N50: encuesta de satisfacción al final de la conversación (una por
    sesión). Sin datos personales: solo la sesión, la solicitud que la
    sesión haya creado, las respuestas y el contexto del momento."""

    class Recomendaria(models.TextChoices):
        SI = 'si', 'Sí'
        TAL_VEZ = 'tal_vez', 'Tal vez'
        NO = 'no', 'No'

    class Momento(models.TextChoices):
        DESPUES_DE_ENVIO = 'despues_de_envio', 'Después de enviar la solicitud'
        CIERRE_SIN_ENVIO = 'cierre_sin_envio', 'Cierre sin envío'
        ENLACE_DEL_PIE = 'enlace_del_pie', 'Enlace del pie del chat'

    CALIFICACION_MIN = 1
    CALIFICACION_MAX = 10
    OBSERVACIONES_MAX = 500

    sesion = models.OneToOneField(ChatSession, on_delete=models.CASCADE, related_name='encuesta')
    solicitud = models.ForeignKey('portal.ProjectInquiry', on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name='encuestas')
    calificacion = models.PositiveSmallIntegerField()
    recomendaria = models.CharField(max_length=8, choices=Recomendaria.choices)
    observaciones = models.TextField(blank=True, default='', max_length=OBSERVACIONES_MAX)
    momento = models.CharField(max_length=20, choices=Momento.choices)
    mensajes_cliente = models.PositiveSmallIntegerField(default=0,
                                                        help_text='Mensajes del cliente en la sesión al responder.')
    fecha = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-fecha', '-pk']
        constraints = [
            models.CheckConstraint(condition=Q(calificacion__gte=1) & Q(calificacion__lte=10),
                                   name='encuesta_calificacion_1_a_10'),
        ]
        verbose_name = 'Encuesta de satisfacción'
        verbose_name_plural = 'Encuestas de satisfacción'

    def __str__(self):
        return f"Encuesta {self.calificacion}/10 — {self.fecha:%Y-%m-%d %H:%M}"
