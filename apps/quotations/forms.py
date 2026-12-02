# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/quotations/forms.py
# -----------------------------------------------------------------------------
# Formularios de cotización (rechazo con comentario, etc.).
# =============================================================================
from django import forms

_INPUT_CLASS = (
    'w-full border border-gray-200 rounded-lg px-3.5 py-2.5 text-sm '
    'focus:outline-none focus:border-primary transition'
)


class QuotationEmailForm(forms.Form):
    """No es un ModelForm de Quotation a propósito: en el momento en que se
    pide este dato todavía puede no existir el registro (alta nueva)."""
    cliente_email = forms.EmailField(
        label='Correo del cliente',
        widget=forms.EmailInput(attrs={'class': _INPUT_CLASS, 'placeholder': 'cliente@email.com'}),
    )


class QuotationRejectForm(forms.Form):
    comentario = forms.CharField(
        label='Motivo del rechazo',
        widget=forms.Textarea(attrs={
            'class': _INPUT_CLASS, 'rows': 3,
            'placeholder': 'Ej. el precio de instalación eléctrica no incluye el cableado exterior',
        }),
    )
