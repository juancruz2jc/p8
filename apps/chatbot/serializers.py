# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/serializers.py
# -----------------------------------------------------------------------------
# Esquema OpenAPI de la API del chat (/api/docs/). Si agregas una clave a la
# respuesta del chat, descríbela aquí para que la documentación quede al día.
# =============================================================================
"""Serializers de la API JSON del chatbot.

Los de entrada validan el cuerpo de `POST /chatbot/api/mensaje/`; los de
salida describen el contrato `{reply, session_id, mode, options, selector}`
para el esquema OpenAPI (drf-spectacular). Las vistas arman la respuesta con
el mismo dict de siempre y no la pasan por estos serializers: así ningún
campo extra del motor (ej. `display` de una franja) se pierde por el camino.
"""

from rest_framework import serializers

from . import limites
from .models import ChatMessage, ChatSession


class _TextoEstrictoField(serializers.CharField):
    """CharField que no convierte números ni otros tipos a texto: un
    `message` que no es string se rechaza igual que uno vacío."""

    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail('invalid')
        return super().to_internal_value(data)


class MensajeEntradaSerializer(serializers.Serializer):
    message = _TextoEstrictoField(
        help_text='Texto escrito por el usuario o `value` del botón que pulsó. '
                  'Se le quitan los espacios de los extremos y no puede quedar vacío.',
    )
    display = serializers.CharField(
        required=False, allow_blank=True, default='',
        help_text='Etiqueta legible que el usuario vio en su burbuja (el `label` del botón). '
                  'Si coincide con `message` o no es texto, se ignora.',
    )
    session_id = serializers.CharField(
        required=False, allow_blank=True, allow_null=True, default=None,
        help_text='UUID de la conversación. Si falta, viene vacío, no existe o está mal '
                  'formado, se abre una sesión nueva sin error.',
    )

    def to_internal_value(self, data):
        # `display` y `session_id` nunca provocan un 400: si no son texto se
        # tratan como ausentes, igual que hacía la vista antes de DRF.
        data = dict(data)
        if not isinstance(data.get('display', ''), str):
            data['display'] = ''
        # El display es solo para mostrar: se recorta, no se rechaza.
        data['display'] = data.get('display', '')[:limites.mensaje_max()]
        if not isinstance(data.get('session_id'), (str, type(None))):
            data['session_id'] = None
        return super().to_internal_value(data)

    def validate_message(self, valor: str) -> str:
        """Largo máximo: limites.mensaje_max() (600 con SEGURIDAD_LIMITES; la
        vista responde 400 con un texto si el error tiene el código "muy_largo")."""
        if len(valor) > limites.mensaje_max():
            raise serializers.ValidationError('Mensaje muy largo', code='muy_largo')
        return valor


class OpcionChatSerializer(serializers.Serializer):
    label = serializers.CharField(help_text='Texto del botón.')
    value = serializers.CharField(help_text='Valor que el widget envía como `message` al pulsarlo.')


class FranjaSelectorSerializer(serializers.Serializer):
    label = serializers.CharField(help_text='Rango de horas de la franja.')
    value = serializers.CharField(help_text='Valor que el widget envía como `message` al elegirla.')
    display = serializers.CharField(help_text='Día y rango de horas, para la burbuja del usuario.')


class GrupoSelectorSerializer(serializers.Serializer):
    label = serializers.CharField(help_text='Día de la visita.')
    options = FranjaSelectorSerializer(many=True)


class SelectorFranjasSerializer(serializers.Serializer):
    placeholder = serializers.CharField()
    groups = GrupoSelectorSerializer(many=True, help_text='Franjas libres agrupadas por día.')


class EncuestaOfertaSerializer(serializers.Serializer):
    momento = serializers.ChoiceField(choices=['despues_de_envio', 'cierre_sin_envio'])


class MensajeRespuestaSerializer(serializers.Serializer):
    reply = serializers.CharField(help_text='Respuesta del asistente.')
    session_id = serializers.UUIDField(help_text='UUID de la conversación (el recibido o uno nuevo).')
    mode = serializers.ChoiceField(
        choices=ChatSession.MODE_CHOICES,
        help_text='`intake`: respondió el motor de reglas; `ai`: respondió el asesor IA.',
    )
    options = OpcionChatSerializer(
        many=True, allow_null=True,
        help_text='Botones de respuesta rápida; null en los turnos que no son un menú.',
    )
    selector = SelectorFranjasSerializer(
        allow_null=True,
        help_text='Menú desplegable de franjas de visita; null salvo en el paso de agendar.',
    )
    encuesta = EncuestaOfertaSerializer(
        required=False,
        help_text='Solo en el turno que cierra la conversación (N50): el widget muestra la encuesta.',
    )


class MensajeHistorialSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=ChatMessage.ROLE_CHOICES)
    content = serializers.CharField(help_text='Texto mostrado en la burbuja.')


class EstadoRespuestaSerializer(serializers.Serializer):
    session_id = serializers.UUIDField(
        allow_null=True, help_text='null si no se envió `session_id` o la sesión no existe.',
    )
    mode = serializers.ChoiceField(choices=ChatSession.MODE_CHOICES)
    history = MensajeHistorialSerializer(many=True)
    options = OpcionChatSerializer(many=True, allow_null=True)
    selector = SelectorFranjasSerializer(allow_null=True)
    encuesta_respondida = serializers.BooleanField(
        required=False, help_text='La sesión ya respondió la encuesta de satisfacción (N50).')


class SesionNuevaRespuestaSerializer(serializers.Serializer):
    session_id = serializers.UUIDField()


class ErrorSerializer(serializers.Serializer):
    error = serializers.CharField()
