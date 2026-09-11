from django import forms

from apps.catalog.models import CategoriaItem, CatalogItem, CostParameter

_INPUT_CLASS = (
    'w-full border border-gray-200 rounded-lg px-3 py-2 text-sm '
    'focus:outline-none focus:border-primary transition'
)
_CHECKBOX_CLASS = 'rounded border-gray-300 text-primary focus:ring-primary'


class StyledModelForm(forms.ModelForm):
    """Aplica las clases Tailwind del panel a todos los widgets, para no
    repetir `attrs={'class': ...}` en cada campo de cada formulario del
    módulo (ver templates/admin_panel/_panel_base.html para el resto de la
    identidad visual reutilizada).

    `placeholders`: dict opcional {nombre_campo: texto}, declarado por cada
    subclase — solo tiene efecto visual en inputs de texto/número (un
    `<select>` no soporta `placeholder`, el navegador lo ignora, por eso los
    campos choices de este módulo — categoria/tipo/unidad_medida/aplica_a —
    no lo necesitan)."""

    placeholders: dict[str, str] = {}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs.setdefault('class', _CHECKBOX_CLASS)
            else:
                field.widget.attrs.setdefault('class', _INPUT_CLASS)
            if name in self.placeholders:
                field.widget.attrs.setdefault('placeholder', self.placeholders[name])


class CategoriaItemForm(StyledModelForm):
    placeholders = {
        'nombre': 'Pisos, Paredes, Plomería…',
    }

    class Meta:
        model = CategoriaItem
        fields = ['nombre', 'activo']


class CatalogItemForm(StyledModelForm):
    """El dropdown de categoría incluye activas e inactivas a propósito: si
    solo mostrara activas, desactivar una categoría dejaría sin forma de
    editar (ni siquiera guardar sin cambios) los ítems que ya la usan — el
    valor actual del ítem dejaría de estar en el queryset permitido."""

    placeholders = {
        'nombre': 'Enchape de piso en cerámica',
        'precio_base': '45000',
    }

    class Meta:
        model = CatalogItem
        fields = ['nombre', 'categoria', 'tipo', 'unidad_medida', 'precio_base', 'activo']


class CostParameterForm(StyledModelForm):
    placeholders = {
        'nombre': 'IVA, Recargo zona rural…',
        'valor': '19 (%) o 50000 (valor fijo)',
    }

    class Meta:
        model = CostParameter
        fields = ['nombre', 'tipo', 'aplica_a', 'valor', 'activo']
