# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/agenda/forms.py
# -----------------------------------------------------------------------------
# Formulario de la cita en el panel (valida cruces de horario). Campo nuevo:
# agrégalo a Meta.fields y píntalo en templates/agenda/appointment_form.html.
# =============================================================================
from django import forms

from apps.agenda.disponibilidad import (
    cita_que_choca, franjas_para_panel, parsear_valor_franja, valor_franja,
)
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
    """Las visitas solo se hacen los lunes, en franjas de 2 horas (la misma
    regla del chatbot — ver apps/agenda/disponibilidad.py). En vez de un
    campo libre de fecha y hora, el admin elige una franja libre de los
    próximos lunes: así cambiar la hora o posponer al lunes siguiente es un
    solo clic y nunca se cruza con otra cita.

    `franja` es opcional: una cita puede quedar sin horario todavía (llegó
    del chatbot sin que el cliente eligiera); "Confirmar" sí lo exige."""

    franja = forms.CharField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = Appointment
        fields = [
            'titulo', 'ubicacion', 'cliente_nombre',
            'cliente_telefono', 'cliente_email', 'notas',
        ]
        labels = {
            'titulo': 'Título de la visita',
            'ubicacion': 'Dirección de la visita',
            'cliente_nombre': 'Nombre del cliente',
            'cliente_telefono': 'Teléfono del cliente',
            'cliente_email': 'Correo del cliente',
            'notas': 'Notas',
        }
        help_texts = {
            'cliente_telefono': 'Para avisarle por WhatsApp.',
            'cliente_email': 'Para avisarle por correo.',
        }
        widgets = {
            'titulo': forms.TextInput(attrs={'class': _INPUT_CLASS, 'placeholder': 'Visita técnica — remodelación baño'}),
            'ubicacion': forms.TextInput(attrs={'class': _INPUT_CLASS, 'placeholder': 'Carrera 9 # 4-35, barrio Valencia, Popayán'}),
            'cliente_nombre': forms.TextInput(attrs={'class': _INPUT_CLASS, 'placeholder': 'Nombre del cliente'}),
            'cliente_telefono': forms.TextInput(attrs={'class': _INPUT_CLASS, 'placeholder': '3001234567'}),
            'cliente_email': forms.EmailInput(attrs={'class': _INPUT_CLASS, 'placeholder': 'cliente@correo.com'}),
            'notas': forms.Textarea(attrs={'class': _INPUT_CLASS, 'rows': 3, 'placeholder': 'Detalles adicionales de la visita'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        actual = self.instance.fecha_hora if self.instance.pk else None
        if actual and not self.is_bound:
            self.initial['franja'] = valor_franja(actual)
        # Para pintar el selector: franjas de los próximos lunes, con las
        # ocupadas por OTRAS citas deshabilitadas.
        self.grupos_franjas = franjas_para_panel(excluir_pk=self.instance.pk)
        self.valores_libres = {
            f['valor'] for g in self.grupos_franjas for f in g['franjas'] if f['libre']
        }
        # El horario actual siempre es válido (aunque ya no esté en la
        # lista: p. ej. una cita vieja que no cae en lunes).
        self.valor_actual = valor_franja(actual) if actual else ''
        self.visita_realizada = self.instance.visita_realizada

    def clean_franja(self):
        valor = (self.cleaned_data.get('franja') or '').strip()
        if self.visita_realizada:
            # La plantilla ya no muestra el selector; esto cubre un POST armado
            # a mano o una pestaña abierta desde antes de crear el APU.
            if valor != self.valor_actual:
                raise forms.ValidationError(
                    'La visita ya se realizó y se está armando el APU: su horario no se puede cambiar.'
                )
            return self.instance.fecha_hora
        if not valor:
            return None
        if valor == self.valor_actual:
            return self.instance.fecha_hora
        inicio = parsear_valor_franja(valor)
        if inicio is None or valor not in self.valores_libres:
            raise forms.ValidationError('Elige uno de los horarios libres de la lista.')
        # Red de seguridad: otra persona pudo tomar la franja entre medio.
        otra = cita_que_choca(inicio, excluir_pk=self.instance.pk)
        if otra:
            raise forms.ValidationError(
                f'Ese horario se acaba de ocupar con «{otra.titulo}» '
                f'({otra.cliente_nombre or "sin nombre"}). Elige otro.'
            )
        return inicio

    def save(self, commit=True):
        self.instance.fecha_hora = self.cleaned_data.get('franja')
        return super().save(commit=commit)
