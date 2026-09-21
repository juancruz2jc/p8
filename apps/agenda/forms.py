from django import forms

from apps.agenda.models import Appointment

# Duplicado chico a propósito, no importado de apps/catalog/forms.py::
# StyledModelForm — evita acoplar apps/agenda a apps/catalog por un helper
# de estilos de 4 líneas (mismo criterio que apps/quotations/telefono.py
# con el normalizador del chatbot).
_INPUT_CLASS = (
    'w-full border border-gray-200 rounded-lg px-3.5 py-2.5 text-sm '
    'focus:outline-none focus:border-primary transition'
)


class AppointmentForm(forms.ModelForm):
    # Declarado a mano (no vía Meta.widgets) porque el input HTML5
    # datetime-local manda el valor como "YYYY-MM-DDTHH:MM" (con T) — los
    # DATETIME_INPUT_FORMATS por defecto de Django usan espacio, no "T", así
    # que hay que declarar el formato explícito para poder parsear el POST
    # y también para que el valor ya cargado se muestre bien al editar.
    # `required=False` (addendum Paso 2): una cita puede crearse sin fecha
    # todavía — se agenda en firme recién con la acción "Confirmar cita"
    # (ver AppointmentConfirmView), que si exige que ya tenga fecha/hora.
    fecha_hora = forms.DateTimeField(
        label='Fecha y hora',
        required=False,
        input_formats=['%Y-%m-%dT%H:%M'],
        widget=forms.DateTimeInput(
            attrs={'class': _INPUT_CLASS, 'type': 'datetime-local'},
            format='%Y-%m-%dT%H:%M',
        ),
    )

    class Meta:
        model = Appointment
        fields = [
            'titulo', 'fecha_hora', 'ubicacion', 'cliente_nombre',
            'cliente_telefono', 'cliente_email', 'notas',
        ]
        widgets = {
            'titulo': forms.TextInput(attrs={'class': _INPUT_CLASS, 'placeholder': 'Visita técnica — remodelación baño'}),
            'ubicacion': forms.TextInput(attrs={'class': _INPUT_CLASS, 'placeholder': 'Conjunto Torres de Milano, Popayán'}),
            'cliente_nombre': forms.TextInput(attrs={'class': _INPUT_CLASS, 'placeholder': 'Nombre del cliente'}),
            'cliente_telefono': forms.TextInput(attrs={'class': _INPUT_CLASS, 'placeholder': '3001234567'}),
            'cliente_email': forms.EmailInput(attrs={'class': _INPUT_CLASS, 'placeholder': 'cliente@correo.com'}),
            'notas': forms.Textarea(attrs={'class': _INPUT_CLASS, 'rows': 3, 'placeholder': 'Detalles adicionales de la visita'}),
        }
