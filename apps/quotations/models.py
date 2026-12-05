# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/quotations/models.py
# -----------------------------------------------------------------------------
# Cotización (estado, número COT-AAAA-NNNN, token público) y contador anual.
# =============================================================================
import uuid

from django.conf import settings
from django.db import models

from apps.apu.models import APU


class SequenceCounter(models.Model):
    """Contador atómico por año para `Quotation.numero_cotizacion`
    (COT-YYYY-NNNN). Se lee y actualiza dentro de una transacción que tiene
    el bloqueo de escritura de la base — ver
    apps/quotations/numero.py::siguiente_numero_cotizacion(). No se toca
    directamente desde ningún otro lado."""

    anio = models.PositiveIntegerField(unique=True)
    ultimo_numero = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = 'Contador de cotizaciones'
        verbose_name_plural = 'Contadores de cotizaciones'

    def __str__(self):
        return f"{self.anio}: {self.ultimo_numero}"


class Quotation(models.Model):
    class Estado(models.TextChoices):
        PENDIENTE_APROBACION = 'pendiente_aprobacion', 'Pendiente de aprobación'
        APROBADA = 'aprobada', 'Aprobada'
        RECHAZADA = 'rechazada', 'Rechazada'
        ENVIADA = 'enviada', 'Enviada'

    numero_cotizacion = models.CharField(max_length=20, unique=True, editable=False)
    apu = models.OneToOneField(APU, on_delete=models.CASCADE, related_name='quotation')
    cliente_email = models.EmailField(verbose_name='Correo del cliente')
    estado = models.CharField(max_length=25, choices=Estado.choices, default=Estado.PENDIENTE_APROBACION)
    pdf_file = models.FileField(upload_to='cotizaciones/%Y/')
    public_token = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    comentarios_admin = models.TextField(blank=True, null=True)
    aprobada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    # No estaba en la lista de campos original — agregado para poder cumplir
    # "queda en aprobada con un mensaje de error visible" (Fase 2d, Paso 4)
    # sin depender solo de un mensaje flash de una sola vez.
    ultimo_error_envio = models.TextField(blank=True, null=True)
    # "Volver a editar el APU" sobre una pendiente: queda en estado
    # "rechazada" (para regenerarla con el mismo número), pero NO es un
    # rechazo del aprobador. Ver estado_panel y QuotationVolverEditarView.
    retirada = models.BooleanField(
        default=False, verbose_name='Retirada para corregir el APU',
        help_text='Se volvió a editar el APU antes de enviarla; no la rechazó el aprobador.',
    )

    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_aprobacion = models.DateTimeField(null=True, blank=True)
    fecha_envio_cliente = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-fecha_creacion']
        verbose_name = 'Cotización'
        verbose_name_plural = 'Cotizaciones'

    def __str__(self):
        return self.numero_cotizacion

    # cliente_nombre/telefono viven en APU — no se duplican acá (restricción
    # explícita del Paso 2), se exponen como atajo de lectura.
    @property
    def estado_panel(self) -> str:
        """El estado como se muestra en el panel: una retirada no se ve
        como "Rechazada" (ese texto es solo para el rechazo del aprobador)."""
        if self.estado == self.Estado.RECHAZADA and self.retirada:
            return 'retirada'
        return self.estado

    def get_estado_panel_display(self) -> str:
        return 'Retirada para corregir el APU' if self.estado_panel == 'retirada' else self.get_estado_display()

    @property
    def cliente_nombre(self):
        return self.apu.cliente_nombre

    @property
    def cliente_telefono(self):
        return self.apu.cliente_telefono
