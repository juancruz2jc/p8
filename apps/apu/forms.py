from django import forms

from apps.apu.models import APU, APUItem
from apps.catalog.forms import StyledModelForm
from apps.catalog.models import CatalogItem


class APUForm(StyledModelForm):
    placeholders = {
        'nombre_proyecto': 'Remodelación baño — Conjunto Torres de Milano',
        'cliente_nombre': 'Nombre del cliente',
        'cliente_telefono': '3001234567',
    }

    class Meta:
        model = APU
        fields = ['nombre_proyecto', 'cliente_nombre', 'cliente_telefono']


class APUItemCatalogoForm(StyledModelForm):
    """Agregar línea desde el catálogo — precio_unitario_snapshot y
    tipo_snapshot se copian del CatalogItem elegido en la vista (no son
    campos de este form), el usuario solo elige el ítem y la cantidad."""

    catalog_item = forms.ModelChoiceField(
        queryset=CatalogItem.objects.filter(activo=True).select_related('categoria').order_by('nombre'),
        label='Ítem del catálogo',
    )

    placeholders = {
        'cantidad': '10',
    }

    class Meta:
        model = APUItem
        fields = ['catalog_item', 'cantidad']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['catalog_item'].label_from_instance = (
            lambda obj: f"{obj.nombre} — {obj.categoria.nombre} (${obj.precio_base})"
        )


class APUItemLibreForm(StyledModelForm):
    """Línea libre — sin ítem de catálogo asociado; tipo y precio se
    escriben a mano porque no hay de dónde copiarlos."""

    placeholders = {
        'descripcion_libre': 'Transporte de materiales a obra',
        'cantidad': '1',
        'precio_unitario_snapshot': '50000',
    }

    class Meta:
        model = APUItem
        fields = ['descripcion_libre', 'tipo_snapshot', 'cantidad', 'precio_unitario_snapshot']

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
