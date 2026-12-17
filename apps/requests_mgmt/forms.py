# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/requests_mgmt/forms.py
# -----------------------------------------------------------------------------
# Formulario de gestión de una solicitud (estado, notas, descarte). Campo
# editable nuevo: agrégalo a Meta.fields y píntalo en solicitud_detail.html
# con {% include "admin_panel/_campo.html" with campo=gestion_form.<campo> %}.
# permitir_descarte=False quita la opción "Descartado" (rol sin permiso).
# SolicitudPerfilForm: corrección a mano del perfil del cliente (solo el
# campo; la vista pone el origen "manual" y recalcula la prioridad).
# =============================================================================
from django import forms

from apps.catalog.forms import StyledModelForm
from apps.portal.models import ProjectInquiry
from apps.core.origen import es_simulado
from apps.quotations.telefono import formatear_telefono_whatsapp

from .avisos import AVISO_CORREO, AVISO_WHATSAPP


class SolicitudGestionForm(StyledModelForm):
    """Lo único que el equipo edita de una solicitud: su estado, las notas
    internas y, al descartarla, el motivo (obligatorio) y si se le avisa al
    cliente. Lo demás es lo que contó el cliente en el chat — se muestra,
    no se reescribe."""

    placeholders = {
        'notas_internas': 'Ej.: Llamé el 12/10, pide visita después de las 2 pm. Prefiere cerámica nacional.',
        'motivo_descarte': 'Ej.: por ahora no tenemos disponibilidad de equipo para trabajos en esa zona.',
    }

    # No es un campo del modelo: solo decide qué hacer al guardar el descarte.
    # Se pinta a mano en el template (radios), no con _campo.html.
    avisar_por = forms.ChoiceField(
        label='¿Avisarle al cliente?',
        # 'no' y no '': StyledModelForm reescribe la opción vacía como
        # "Selecciona …", pensado para <select>, no para radios.
        choices=[('no', 'No avisarle'), (AVISO_WHATSAPP, 'Por WhatsApp'), (AVISO_CORREO, 'Por correo')],
        initial='no',
        required=False,
        widget=forms.RadioSelect,
    )

    class Meta:
        model = ProjectInquiry
        fields = ['estado', 'motivo_descarte', 'notas_internas']
        widgets = {
            'notas_internas': forms.Textarea(attrs={'rows': 4}),
            'motivo_descarte': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, permitir_descarte: bool = True, **kwargs):
        super().__init__(*args, **kwargs)
        # Descartar es solo del Administrador (apps/admin_panel/roles.py):
        # para los demás la opción no aparece y, si llega, es inválida.
        if not permitir_descarte:
            self.fields['estado'].choices = [
                (valor, texto) for valor, texto in self.fields['estado'].choices
                if valor != ProjectInquiry.EstadoSolicitud.DESCARTADO
            ]

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('estado') != ProjectInquiry.EstadoSolicitud.DESCARTADO:
            # Avisar solo aplica al descarte; un radio que quedó marcado
            # mientras se cambiaba el estado no debe mandar nada.
            cleaned['avisar_por'] = 'no'
            return cleaned

        if not (cleaned.get('motivo_descarte') or '').strip():
            self.add_error('motivo_descarte', 'Escribe por qué se descarta la solicitud.')
        aviso = cleaned.get('avisar_por')
        if aviso in (AVISO_WHATSAPP, AVISO_CORREO) and es_simulado(self.instance):  # N56
            self.add_error('avisar_por', 'Es una solicitud de piloto o demo: no se le escribe al cliente.')
        elif aviso == AVISO_WHATSAPP and not formatear_telefono_whatsapp(self.instance.cliente_telefono):
            self.add_error('avisar_por', 'El cliente no dejó un celular válido para WhatsApp.')
        elif aviso == AVISO_CORREO and not self.instance.cliente_email:
            self.add_error('avisar_por', 'El cliente no dejó correo.')
        return cleaned


class SolicitudPerfilForm(forms.Form):
    """Corrección a mano del perfil del cliente (Administrador y Asesor)."""
    perfil_cliente = forms.ChoiceField(
        label='Perfil del cliente', choices=ProjectInquiry.PerfilCliente.choices,
        widget=forms.Select(attrs={'class': 'w-full border border-gray-200 rounded-lg px-3 py-2 text-sm'}),
    )
