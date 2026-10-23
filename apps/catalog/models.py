from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models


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

    class Meta:
        ordering = ['nombre']
        verbose_name = 'Ítem de catálogo'
        verbose_name_plural = 'Ítems de catálogo'

    def __str__(self):
        return f"{self.nombre} ({self.get_unidad_medida_display()})"

    @property
    def se_cuenta_por_unidades(self) -> bool:
        """Unidades y paquetes van en números enteros (1, 2, 3…); m² y ml
        admiten decimales (12,5 m²). Lo usan los campos de cantidad del APU."""
        return self.unidad_medida in (self.UnidadMedida.UNIDAD, self.UnidadMedida.PAQUETE)


class PriceHistory(models.Model):
    catalog_item = models.ForeignKey(
        CatalogItem, on_delete=models.CASCADE, related_name='historial_precios',
    )
    precio = models.DecimalField(max_digits=12, decimal_places=2)
    fecha = models.DateField()

    class Meta:
        ordering = ['-fecha', '-id']
        verbose_name = 'Historial de precio'
        verbose_name_plural = 'Historial de precios'

    def __str__(self):
        return f"{self.catalog_item.nombre} — {self.precio} ({self.fecha})"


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
