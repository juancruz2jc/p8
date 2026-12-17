# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/agenda/models.py
# -----------------------------------------------------------------------------
# Modelo Appointment (visita técnica). Estados: propuesta/confirmada/
# cancelada. Campo nuevo -> makemigrations agenda -> migrate, y agrégalo a
# apps/agenda/forms.py si se edita desde el panel.
# N56: origen (real/piloto/demo) e id_origen; ver apps/core/origen.py.
# =============================================================================
from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.origen import campo_id_origen, campo_origen


class Appointment(models.Model):
    class Estado(models.TextChoices):
        # Addendum (reconstrucción Módulo 3, Paso 2): reemplaza la antigua
        # PROGRAMADA por dos estados — una cita recién creada (por el
        # chatbot o a mano) no se considera agendada en firme hasta que un
        # admin ejecuta la acción explícita "Confirmar cita" (ver
        # AppointmentConfirmView), incluso si ya tiene fecha/hora asignada.
        # Migración de datos 0002 mapea filas viejas 'programada' -> 'confirmada'.
        PROPUESTA = 'propuesta', 'Propuesta'
        CONFIRMADA = 'confirmada', 'Confirmada'
        CANCELADA = 'cancelada', 'Cancelada'

    # Origen de la cita: se llena automáticamente cuando el chatbot completa
    # Fase 3 y crea la ProjectInquiry (ver apps/chatbot/views.py); queda en
    # NULL para citas creadas a mano por un admin sin solicitud de por medio.
    # SET_NULL (no CASCADE): si se borra la solicitud, la cita se conserva.
    proyecto_inquiry = models.ForeignKey(
        'portal.ProjectInquiry', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='citas', verbose_name='Solicitud de origen',
    )

    titulo = models.CharField(max_length=200)
    # Nullable: una cita recién creada desde el chatbot todavía no tiene
    # fecha/hora — el admin la asigna después, antes de confirmar.
    fecha_hora = models.DateTimeField(null=True, blank=True)
    ubicacion = models.CharField(max_length=255)
    cliente_nombre = models.CharField(max_length=150)
    cliente_telefono = models.CharField(max_length=20, blank=True, null=True)
    # Denormalizado (igual que cliente_nombre/cliente_telefono) en vez de
    # depender de `proyecto_inquiry.cliente_email`: así el correo dual de
    # confirmación (ver apps/agenda/email.py) funciona igual para una cita
    # sin solicitud de origen, si el admin lo llena a mano.
    cliente_email = models.EmailField(blank=True, default='')
    # Addendum (preferencias de horario): momentos que el cliente dijo que
    # le funcionan para la visita, capturados TAL CUAL los escribió en
    # Fase 3 del chatbot (texto libre, sin parsear fechas/horas
    # estructuradas — ver conversation_manager.CAMPOS_CONTACTO). Solo
    # contexto para que el admin elija mejor la fecha real; nunca un
    # compromiso del sistema. Queda vacío en una cita creada a mano desde
    # el panel (sin `proyecto_inquiry` de origen) — ver AppointmentCreateView.
    preferencia_horario_cliente = models.TextField(
        blank=True, default='', verbose_name='Preferencia de horario del cliente',
    )
    notas = models.TextField(blank=True, null=True)
    # Nullable: una cita creada por el chatbot no tiene un usuario humano
    # detrás — solo las creadas a mano desde el panel (AppointmentCreateView)
    # lo llenan.
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
        related_name='citas_creadas',
    )
    estado = models.CharField(max_length=15, choices=Estado.choices, default=Estado.PROPUESTA)

    # Fase 2f (futura, no implementada): id del evento correspondiente en
    # Google Calendar una vez que exista esa integración. Sin uso todavía.
    google_event_id = models.CharField(max_length=255, blank=True, null=True)

    # N56: real / piloto (importado de las pruebas con usuarios) / demo; ver
    # apps/core/origen.py (guardas: sin correos, cupos ni límites).
    origen = campo_origen()
    id_origen = campo_id_origen()

    class Meta:
        ordering = ['fecha_hora']
        verbose_name = 'Cita'
        verbose_name_plural = 'Citas'

    def __str__(self):
        cuando = f"{self.fecha_hora:%d/%m/%Y %H:%M}" if self.fecha_hora else "sin fecha"
        return f"{self.titulo} — {cuando}"

    @property
    def es_pasada(self) -> bool:
        return bool(self.fecha_hora) and self.fecha_hora < timezone.now()

    @property
    def visita_realizada(self) -> bool:
        """Visita confirmada cuya solicitud ya tiene APU: si se está armando
        el presupuesto es porque la visita se hizo, así que su horario ya no
        se cambia ni se cancela (ver AppointmentForm.clean_franja y
        AppointmentCancelView). Un APU sin la visita confirmada (cliente que
        mandó medidas antes) no bloquea nada: la visita sigue por agendar."""
        return bool(
            self.pk and self.estado == self.Estado.CONFIRMADA and self.proyecto_inquiry_id
            and self.proyecto_inquiry.apus.exists()
        )
