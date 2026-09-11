from django.conf import settings
from django.db import models
from django.utils import timezone


class Appointment(models.Model):
    class Estado(models.TextChoices):
        PROGRAMADA = 'programada', 'Programada'
        CANCELADA = 'cancelada', 'Cancelada'

    titulo = models.CharField(max_length=200)
    fecha_hora = models.DateTimeField()
    ubicacion = models.CharField(max_length=255)
    cliente_nombre = models.CharField(max_length=150)
    cliente_telefono = models.CharField(max_length=20, blank=True, null=True)
    notas = models.TextField(blank=True, null=True)
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='citas_creadas',
    )
    estado = models.CharField(max_length=15, choices=Estado.choices, default=Estado.PROGRAMADA)

    # Fase 2f (futura, no implementada): id del evento correspondiente en
    # Google Calendar una vez que exista esa integración. Sin uso todavía.
    google_event_id = models.CharField(max_length=255, blank=True, null=True)

    class Meta:
        ordering = ['fecha_hora']
        verbose_name = 'Cita'
        verbose_name_plural = 'Citas'

    def __str__(self):
        return f"{self.titulo} — {self.fecha_hora:%d/%m/%Y %H:%M}"

    @property
    def es_pasada(self) -> bool:
        return self.fecha_hora < timezone.now()
