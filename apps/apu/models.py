# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/apu/models.py
# -----------------------------------------------------------------------------
# Modelos del APU (presupuesto interno): APU, APUItem (líneas), parámetros
# de costo aplicados y medidas de la visita. Campo nuevo -> makemigrations apu.
# =============================================================================
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from apps.catalog.models import CatalogItem, CostParameter, precio_desactualizado


class APU(models.Model):
    class Estado(models.TextChoices):
        BORRADOR = 'borrador', 'Borrador'
        COMPLETO = 'completo', 'Completo'

    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='apus_creados',
    )
    # Vínculo con la solicitud de origen (addendum Módulo 3, Paso 3 —
    # brecha APU-11 del audit original). SET_NULL, no CASCADE: un APU no
    # debe desaparecer si se borra la solicitud, y sigue siendo válido
    # crear un APU sin pasar por el chatbot (mismo patrón que
    # Appointment.proyecto_inquiry del Paso 2). `Quotation` no repite este
    # vínculo — se conecta a la solicitud transitivamente vía
    # `quotation.apu.proyecto_inquiry`.
    proyecto_inquiry = models.ForeignKey(
        'portal.ProjectInquiry', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='apus', verbose_name='Solicitud de origen',
    )
    nombre_proyecto = models.CharField(max_length=200)
    cliente_nombre = models.CharField(max_length=150)
    cliente_telefono = models.CharField(max_length=20, blank=True, null=True)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.BORRADOR)
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    fecha_actualizacion = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-fecha_actualizacion']
        verbose_name = 'APU'
        verbose_name_plural = 'APUs'

    def __str__(self):
        return f"{self.nombre_proyecto} — {self.cliente_nombre}"

    @property
    def es_editable(self) -> bool:
        return self.estado == self.Estado.BORRADOR


class APUItem(models.Model):
    """Una línea de un APU. `precio_unitario_snapshot`/`tipo_snapshot` se
    copian del CatalogItem al momento de agregar la línea (o se escriben a
    mano si es una línea libre) — el cálculo de totales nunca vuelve a leer
    CatalogItem.precio_base ni CatalogItem.tipo, así que un APU ya construido
    no cambia si el catálogo cambia después."""

    apu = models.ForeignKey(APU, on_delete=models.CASCADE, related_name='items')
    catalog_item = models.ForeignKey(
        CatalogItem, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    descripcion_libre = models.CharField(max_length=255, blank=True, null=True)
    cantidad = models.DecimalField(
        max_digits=10, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'), message='La cantidad debe ser mayor a 0.')],
    )
    precio_unitario_snapshot = models.DecimalField(max_digits=12, decimal_places=2)
    # Desde cuándo regía en el catálogo el precio copiado (CatalogItem.
    # fecha_precio), para juzgar su vigencia. Vacía en líneas libres (precio
    # escrito a mano) y en líneas anteriores a este campo.
    fecha_precio_snapshot = models.DateTimeField(null=True, blank=True, verbose_name='Fecha del precio usado')
    tipo_snapshot = models.CharField(max_length=20, choices=CatalogItem.TipoItem.choices)
    # A qué servicio del APU pertenece la línea (p. ej. "Pintura — 2ª mano"):
    # agrupa la tabla por servicio y alimenta el historial de las
    # recomendaciones (apps/apu/recomendaciones.py). Vacío en líneas viejas.
    servicio = models.CharField(max_length=200, blank=True, default='')

    class Meta:
        ordering = ['id']
        verbose_name = 'Ítem de APU'
        verbose_name_plural = 'Ítems de APU'

    def __str__(self):
        return self.descripcion

    def clean(self):
        if not self.catalog_item_id and not (self.descripcion_libre or '').strip():
            raise ValidationError('Una línea de APU necesita un ítem del catálogo o una descripción libre.')

    @property
    def descripcion(self) -> str:
        if self.catalog_item_id:
            return self.catalog_item.nombre
        return self.descripcion_libre or '(sin descripción)'

    @property
    def subtotal(self):
        return self.cantidad * self.precio_unitario_snapshot

    @property
    def precio_desactualizado(self) -> bool:
        return precio_desactualizado(self.fecha_precio_snapshot)


class APUCostParameter(models.Model):
    """Un parámetro de costo incluido en un APU — snapshot de CostParameter
    al momento de marcarlo, por el mismo motivo que APUItem."""

    apu = models.ForeignKey(APU, on_delete=models.CASCADE, related_name='parametros')
    cost_parameter = models.ForeignKey(
        CostParameter, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    nombre_snapshot = models.CharField(max_length=150)
    tipo_snapshot = models.CharField(max_length=20, choices=CostParameter.TipoParametro.choices)
    aplica_a_snapshot = models.CharField(max_length=30, choices=CostParameter.AplicaA.choices)
    valor_snapshot = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        ordering = ['id']
        verbose_name = 'Parámetro de APU'
        verbose_name_plural = 'Parámetros de APU'

    def __str__(self):
        return self.nombre_snapshot


class APUMedicion(models.Model):
    """Una medida real tomada en la visita técnica, para un servicio del APU
    ("Habitación 1: 4 × 3 m = 12 m²"). El tipo define qué campos se piden y
    cómo se calcula el resultado — ver apps/apu/mediciones.py."""

    apu = models.ForeignKey(APU, on_delete=models.CASCADE, related_name='mediciones')
    servicio = models.CharField(max_length=200, blank=True, default='')
    tipo = models.CharField(max_length=20)
    espacio = models.CharField(max_length=100, blank=True, default='', verbose_name='Espacio o elemento')
    valores = models.JSONField(default=dict)
    resultado = models.DecimalField(max_digits=12, decimal_places=2)
    unidad = models.CharField(max_length=10)

    class Meta:
        ordering = ['id']
        verbose_name = 'Medida de la visita'
        verbose_name_plural = 'Medidas de la visita'

    def __str__(self):
        return f'{self.servicio} — {self.espacio or self.tipo}: {self.resultado} {self.unidad}'
