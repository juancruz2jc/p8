# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/requests_mgmt/models.py
# -----------------------------------------------------------------------------
# EventoSolicitud: HISTORIAL de una solicitud (creada, revisada, cita
# confirmada, APU, cotización, contactada, descartada). Solo se agregan
# filas, nunca se editan: se crean con apps/requests_mgmt/eventos.py
# (registrar_evento) y en /admin/ son de solo lectura.
# - Tipo nuevo: agrégalo a Tipo (TextChoices) -> makemigrations requests_mgmt
#   -> llama registrar_evento(solicitud, EventoSolicitud.Tipo.<NUEVO>) donde
#   ocurre la acción.
# =============================================================================
from django.conf import settings
from django.db import models
from django.utils import timezone


class EventoSolicitud(models.Model):
    """Un hito del proceso de una solicitud, con su fecha y quién lo hizo
    (vacío si lo hizo el chatbot o el sistema). Sirve para medir tiempos
    entre pasos (p. ej. de la solicitud a la revisión del dueño)."""

    class Tipo(models.TextChoices):
        SOLICITUD_CREADA = 'solicitud_creada', 'Solicitud creada'
        REVISADA = 'revisada', 'Revisada por el equipo'
        CITA_CONFIRMADA = 'cita_confirmada', 'Visita confirmada'
        APU_CREADO = 'apu_creado', 'APU creado'
        APU_COMPLETO = 'apu_completo', 'APU completo'
        COTIZACION_CREADA = 'cotizacion_creada', 'Cotización generada'
        COTIZACION_APROBADA = 'cotizacion_aprobada', 'Cotización aprobada'
        COTIZACION_RECHAZADA = 'cotizacion_rechazada', 'Cotización rechazada'
        # "Volver a editar el APU" antes de aprobarla: no es un rechazo.
        COTIZACION_RETIRADA = 'cotizacion_retirada', 'Cotización retirada para corregir el APU'
        COTIZACION_ENVIADA = 'cotizacion_enviada', 'Cotización enviada al cliente'
        CONTACTADA = 'contactada', 'Solicitud marcada como contactada'
        DESCARTADA = 'descartada', 'Solicitud descartada'
        # El Administrador o el Asesor corrigió a mano el perfil del cliente
        # (el detalle dice de cuál a cuál y cómo quedó la prioridad).
        PERFIL_MODIFICADO = 'perfil_modificado', 'Perfil del cliente corregido'

    solicitud = models.ForeignKey(
        'portal.ProjectInquiry', on_delete=models.CASCADE, related_name='eventos',
        verbose_name='Solicitud',
    )
    tipo = models.CharField(max_length=30, choices=Tipo.choices, db_index=True)
    # default (no auto_now_add) para que la migración de datos pueda poner la
    # fecha real de los eventos reconstruidos.
    fecha = models.DateTimeField(default=timezone.now, db_index=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='Usuario',
    )
    detalle = models.CharField(max_length=255, blank=True, default='')

    class Meta:
        ordering = ['fecha', 'pk']
        verbose_name = 'Evento de solicitud'
        verbose_name_plural = 'Eventos de solicitudes'

    def __str__(self):
        return f'{self.get_tipo_display()} — solicitud #{self.solicitud_id} ({self.fecha:%Y-%m-%d %H:%M})'
