from django import forms

from apps.catalog.forms import StyledModelForm
from apps.portal.models import ProjectInquiry


class SolicitudGestionForm(StyledModelForm):
    """Lo único que el equipo edita de una solicitud: su estado y las notas
    internas. Lo demás es lo que contó el cliente en el chat — se muestra,
    no se reescribe."""

    placeholders = {
        'notas_internas': 'Ej.: Llamé el 12/10, pide visita después de las 2 pm. Prefiere cerámica nacional.',
    }

    class Meta:
        model = ProjectInquiry
        fields = ['estado', 'notas_internas']
        widgets = {
            'notas_internas': forms.Textarea(attrs={'rows': 4}),
        }
