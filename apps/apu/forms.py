# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/apu/forms.py
# -----------------------------------------------------------------------------
# Formularios del APU (crear, línea libre, cantidad, medidas).
# =============================================================================
from django import forms

from apps.apu.models import APU, APUItem
from apps.catalog.forms import StyledModelForm
from apps.catalog.models import CatalogItem


def validar_cantidad_entera(form, catalog_item, cantidad) -> None:
    """Un ítem que se cuenta por unidades (o paquetes) no admite 2,5."""
    if catalog_item and cantidad is not None and catalog_item.se_cuenta_por_unidades and cantidad % 1:
        form.add_error('cantidad', f'«{catalog_item.nombre}» se cuenta por {catalog_item.get_unidad_medida_display().lower()}: '
                                   'usa un número entero (1, 2, 3…).')


class APUForm(StyledModelForm):
    placeholders = {
        'nombre_proyecto': 'Remodelación baño — Conjunto Torres de Milano',
        'cliente_nombre': 'Nombre del cliente',
        'cliente_telefono': '3001234567',
    }

    class Meta:
        model = APU
        fields = ['nombre_proyecto', 'cliente_nombre', 'cliente_telefono']
        labels = {
            'nombre_proyecto': 'Nombre del proyecto',
            'cliente_nombre': 'Nombre del cliente',
            'cliente_telefono': 'Teléfono del cliente',
        }


class APUItemCatalogoForm(StyledModelForm):
    """Agregar línea desde el catálogo — precio_unitario_snapshot y
    tipo_snapshot se copian del CatalogItem elegido en la vista (no son
    campos de este form), el usuario solo elige el ítem y la cantidad."""

    catalog_item = forms.ModelChoiceField(
        queryset=CatalogItem.objects.filter(activo=True).select_related('categoria').order_by('nombre'),
        label='Ítem del catálogo',
    )

    placeholders = {
        'cantidad': 'Ej.: 10',
    }

    class Meta:
        model = APUItem
        fields = ['catalog_item', 'cantidad']
        help_texts = {'cantidad': 'En la unidad del ítem (m², ml, unidad…).'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['catalog_item'].label_from_instance = (
            lambda obj: f"{obj.nombre} — {obj.categoria.nombre} (${obj.precio_base})"
        )

    def clean(self):
        cleaned = super().clean()
        validar_cantidad_entera(self, cleaned.get('catalog_item'), cleaned.get('cantidad'))
        return cleaned


class APUItemLibreForm(StyledModelForm):
    """Línea libre — sin ítem de catálogo asociado; tipo y precio se
    escriben a mano porque no hay de dónde copiarlos."""

    placeholders = {
        'descripcion_libre': 'Transporte de materiales a obra',
        'cantidad': 'Ej.: 1',
        'precio_unitario_snapshot': 'Ej.: 50000',
    }

    class Meta:
        model = APUItem
        fields = ['descripcion_libre', 'tipo_snapshot', 'cantidad', 'precio_unitario_snapshot']
        labels = {
            'descripcion_libre': 'Descripción',
            'tipo_snapshot': 'Tipo',
            'precio_unitario_snapshot': 'Precio unitario (COP)',
        }
        help_texts = {
            'tipo_snapshot': 'Define en qué subtotal suma esta línea.',
            'precio_unitario_snapshot': 'En pesos, sin puntos ni signo $.',
        }

    def clean_descripcion_libre(self):
        valor = (self.cleaned_data.get('descripcion_libre') or '').strip()
        if not valor:
            raise forms.ValidationError('La descripción es obligatoria en una línea libre.')
        return valor


class APUItemCantidadForm(StyledModelForm):
    """Editar solo la cantidad de una línea vinculada al catálogo — precio y
    tipo quedan congelados desde que se agregó, no se editan acá."""

    class Meta:
        model = APUItem
        fields = ['cantidad']
        help_texts = {'cantidad': 'En la unidad del ítem (m², ml, unidad…).'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        item = self.instance.catalog_item
        if item and item.se_cuenta_por_unidades:
            self.fields['cantidad'].widget.attrs.update({'step': '1', 'min': '1', 'inputmode': 'numeric'})
        else:
            self.fields['cantidad'].widget.attrs.update({'step': '0.01', 'min': '0.01', 'inputmode': 'decimal'})

    def clean(self):
        cleaned = super().clean()
        validar_cantidad_entera(self, self.instance.catalog_item, cleaned.get('cantidad'))
        return cleaned
