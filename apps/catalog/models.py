# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/catalog/models.py
# -----------------------------------------------------------------------------
# Catálogo: CategoriaItem, CatalogItem (precio con historial automático),
# PriceHistory y CostParameter (recargos). Los ítems se DESACTIVAN, no se
# borran. DIAS_VIGENCIA_PRECIO marca precios viejos.
# =============================================================================
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.utils import timezone

# Un precio con más días que esto se marca como "revisar vigencia" en el
# catálogo y en las líneas del APU que lo usan.
DIAS_VIGENCIA_PRECIO = 90


def precio_desactualizado(fecha) -> bool:
    return bool(fecha) and (timezone.now() - fecha).days > DIAS_VIGENCIA_PRECIO


class CategoriaItem(models.Model):
    nombre = models.CharField(max_length=150, unique=True)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Categoría de ítem'
        verbose_name_plural = 'Categorías de ítem'

    def __str__(self):
        return self.nombre


class CatalogItem(models.Model):
    class UnidadMedida(models.TextChoices):
        M2 = 'm2', 'm²'
        ML = 'ml', 'ml'
        UNIDAD = 'unidad', 'Unidad'
        PAQUETE = 'paquete', 'Paquete'

    class TipoItem(models.TextChoices):
        MATERIAL = 'material', 'Material'
        MANO_DE_OBRA = 'mano_de_obra', 'Mano de obra'
        SERVICIO = 'servicio', 'Servicio'

    nombre = models.CharField(max_length=200)
    unidad_medida = models.CharField(max_length=10, choices=UnidadMedida.choices)
    tipo = models.CharField(max_length=20, choices=TipoItem.choices)
    categoria = models.ForeignKey(
        CategoriaItem, on_delete=models.PROTECT, related_name='items',
        verbose_name='Categoría',
    )
    precio_base = models.DecimalField(
        max_digits=12, decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'), message='El precio debe ser mayor a 0.')],
    )
    # Palabras sueltas para las recomendaciones del APU (ver
    # apps/apu/recomendaciones.py): "pintura, paredes" hace que el ítem se
    # sugiera en cualquier servicio de pintura aunque su nombre no lo diga.
    palabras_clave = models.CharField(
        max_length=255, blank=True, default='', verbose_name='Palabras clave',
        help_text='Para recomendarlo en el APU. Ej.: pintura, paredes, fachada.',
    )
    activo = models.BooleanField(default=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True, verbose_name='Fecha de creación')
    # Auditoría de precios: la pone save() sola cada vez que cambia
    # precio_base (nunca se edita a mano). Vacía = el precio no ha cambiado
    # desde que se creó el ítem; ver `fecha_precio`.
    fecha_actualizacion_precio = models.DateTimeField(
        null=True, blank=True, editable=False, verbose_name='Última actualización de precio',
    )

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Ítem de catálogo'
        verbose_name_plural = 'Ítems de catálogo'

    def __str__(self):
        return f"{self.nombre} ({self.get_unidad_medida_display()})"

    @classmethod
    def from_db(cls, db, field_names, values):
        instancia = super().from_db(db, field_names, values)
        # Precio tal como está en la BD, para que save() sepa si cambió.
        instancia._precio_guardado = instancia.__dict__.get('precio_base')
        return instancia

    def save(self, *args, **kwargs):
        """Cada cambio de precio_base queda en el historial (precio anterior →
        nuevo) dentro de la misma transacción, antes de sobrescribir el
        precio; al crear el ítem se registra su precio inicial."""
        creando = self._state.adding
        precio_guardado = getattr(self, '_precio_guardado', None)
        update_fields = kwargs.get('update_fields')
        cambio_precio = (
            not creando and precio_guardado is not None and self.precio_base != precio_guardado
            and (update_fields is None or 'precio_base' in update_fields)
        )
        with transaction.atomic():
            if cambio_precio:
                ahora = timezone.now()
                self.fecha_actualizacion_precio = ahora
                if update_fields is not None:
                    kwargs['update_fields'] = {*update_fields, 'fecha_actualizacion_precio'}
                PriceHistory.objects.create(
                    catalog_item=self, precio_anterior=precio_guardado, precio=self.precio_base, fecha=ahora,
                )
            super().save(*args, **kwargs)
            if creando:
                PriceHistory.objects.create(
                    catalog_item=self, precio_anterior=None, precio=self.precio_base, fecha=self.fecha_creacion,
                )
        self._precio_guardado = self.precio_base

    @property
    def fecha_precio(self):
        """Desde cuándo rige el precio actual: la última actualización o,
        si nunca cambió, la creación del ítem."""
        return self.fecha_actualizacion_precio or self.fecha_creacion

    @property
    def precio_desactualizado(self) -> bool:
        return precio_desactualizado(self.fecha_precio)

    @property
    def se_cuenta_por_unidades(self) -> bool:
        """Unidades y paquetes van en números enteros (1, 2, 3…); m² y ml
        admiten decimales (12,5 m²). Lo usan los campos de cantidad del APU."""
        return self.unidad_medida in (self.UnidadMedida.UNIDAD, self.UnidadMedida.PAQUETE)


class PriceHistory(models.Model):
    """Un cambio de precio de un ítem del catálogo. Lo crea solo
    CatalogItem.save(); el primer registro (sin precio anterior) es el
    precio inicial del ítem."""
    catalog_item = models.ForeignKey(
        CatalogItem, on_delete=models.CASCADE, related_name='historial_precios',
    )
    precio_anterior = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True, verbose_name='Precio anterior',
    )
    precio = models.DecimalField(max_digits=12, decimal_places=2, verbose_name='Precio nuevo')
    fecha = models.DateTimeField(default=timezone.now, verbose_name='Fecha del cambio')

    class Meta:
        ordering = ['-fecha', '-id']
        verbose_name = 'Historial de precio'
        verbose_name_plural = 'Historial de precios'

    def __str__(self):
        return f"{self.catalog_item.nombre} — {self.precio_anterior} → {self.precio} ({self.fecha:%Y-%m-%d})"

    @property
    def es_precio_inicial(self) -> bool:
        return self.precio_anterior is None

    @property
    def variacion_pct(self) -> Decimal | None:
        """Variación porcentual frente al precio anterior (None si es el inicial)."""
        if not self.precio_anterior:
            return None
        return (self.precio - self.precio_anterior) / self.precio_anterior * 100


class CostParameter(models.Model):
    class TipoParametro(models.TextChoices):
        PORCENTAJE = 'porcentaje', 'Porcentaje'
        VALOR_FIJO = 'valor_fijo', 'Valor fijo'

    class AplicaA(models.TextChoices):
        SUBTOTAL_MATERIALES = 'subtotal_materiales', 'Subtotal materiales'
        SUBTOTAL_MANO_OBRA = 'subtotal_mano_obra', 'Subtotal mano de obra'
        SUBTOTAL_SERVICIOS = 'subtotal_servicios', 'Subtotal servicios'
        TOTAL_GENERAL = 'total_general', 'Total general'

    nombre = models.CharField(max_length=150)
    tipo = models.CharField(max_length=20, choices=TipoParametro.choices)
    aplica_a = models.CharField(max_length=30, choices=AplicaA.choices, verbose_name='Aplica a')
    valor = models.DecimalField(max_digits=10, decimal_places=2)
    activo = models.BooleanField(default=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Parámetro de costo'
        verbose_name_plural = 'Parámetros de costo'

    def __str__(self):
        return f"{self.nombre} ({self.get_tipo_display()})"
