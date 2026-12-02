# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/catalog/forms.py
# -----------------------------------------------------------------------------
# Formularios del catálogo. StyledModelForm da el estilo a TODOS los
# formularios del panel (clases Tailwind y placeholders): úsalo como base.
# =============================================================================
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
            attrs = field.widget.attrs
            if isinstance(field.widget, forms.CheckboxInput):
                attrs.setdefault('class', _CHECKBOX_CLASS)
            else:
                attrs.setdefault('class', _INPUT_CLASS)
            if name in self.placeholders:
                attrs.setdefault('placeholder', self.placeholders[name])
            # Nombre accesible SIEMPRE, aunque el template no pinte un
            # <label> visible (las filas de edición inline dentro de <tr> no
            # tienen espacio para uno): sin esto un lector de pantalla solo
            # anunciaba "cuadro de edición" / "cuadro combinado".
            attrs.setdefault('aria-label', str(field.label))
            if field.required and not isinstance(field.widget, forms.CheckboxInput):
                attrs.setdefault('aria-required', 'true')
            self._etiquetar_opcion_vacia(field)

    @staticmethod
    def _etiquetar_opcion_vacia(field) -> None:
        """Reemplaza el "---------" por defecto de Django en los <select>
        (que no admiten `placeholder`) por una instrucción legible."""
        texto = f'Selecciona {str(field.label).lower()}…'
        if isinstance(field, forms.ModelChoiceField):
            if field.empty_label is not None:
                field.empty_label = texto
            return
        if isinstance(field, forms.ChoiceField):
            choices = list(field.choices)
            if choices and choices[0][0] == '':
                field.choices = [('', texto)] + choices[1:]

    def full_clean(self):
        super().full_clean()
        # aria-invalid en los campos con error, para que el borde rojo (ver
        # .panel-shell [aria-invalid] en custom.css) y el lector de pantalla
        # señalen el campo exacto, no solo el mensaje de texto debajo.
        for name in self.errors:
            if name in self.fields:
                self.fields[name].widget.attrs['aria-invalid'] = 'true'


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
        'precio_base': 'Ej.: 45000',
        'palabras_clave': 'Ej.: pintura, paredes, fachada',
    }

    class Meta:
        model = CatalogItem
        fields = ['nombre', 'categoria', 'tipo', 'unidad_medida', 'precio_base', 'palabras_clave', 'activo']
        labels = {'precio_base': 'Precio base (COP)', 'unidad_medida': 'Unidad de medida'}
        help_texts = {
            'tipo': 'Define en qué subtotal del APU suma esta línea (materiales, mano de obra o servicios).',
            'precio_base': 'Precio por unidad, en pesos, sin puntos ni signo $.',
        }


class CostParameterForm(StyledModelForm):
    placeholders = {
        'nombre': 'Administración, Imprevistos, Utilidad, Recargo zona rural…',
        'valor': 'Ej.: 10 (si es %) o 50000 (si es valor fijo)',
    }

    class Meta:
        model = CostParameter
        fields = ['nombre', 'tipo', 'aplica_a', 'valor', 'activo']
        labels = {'tipo': 'Tipo de parámetro'}
        help_texts = {
            'tipo': 'Porcentaje: se calcula sobre el subtotal elegido. Valor fijo: se suma tal cual, en pesos.',
            'aplica_a': 'Sobre qué parte del presupuesto se aplica.',
            'valor': 'Solo el número: 10 = 10 % · 50000 = $50.000.',
        }
