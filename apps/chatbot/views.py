# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/views.py
# -----------------------------------------------------------------------------
# API JSON del widget: POST /chatbot/api/mensaje/, GET /api/estado/,
# POST /api/sesion/nueva/. Aquí se CREA la ProjectInquiry y la cita cuando el
# motor devuelve 'ficha_proyecto'.
# - Campo nuevo en la solicitud: agrégalo en ProjectInquiry.objects.create(...)
#   leyendo ficha.get('<campo>') (y que _generar_ficha_proyecto lo ponga).
# - NO cambies las claves de la respuesta {reply, session_id, mode, options,
#   selector}: las usan static/js/chat.js y Botium.
# Probar: python manage.py test apps.chatbot
# =============================================================================
import json
import logging
import uuid
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils.dateparse import parse_datetime
from django.views.generic import TemplateView
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, extend_schema
from rest_framework.negotiation import BaseContentNegotiation
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView
from .models import ChatSession, ChatMessage
from .privacidad import texto_para_transcripcion
from .engine import router
from .engine.rules.conversation_manager import PREGUNTA_DUDAS_FINAL
from .serializers import (
    ErrorSerializer, EstadoRespuestaSerializer, MensajeEntradaSerializer,
    MensajeRespuestaSerializer, SesionNuevaRespuestaSerializer,
)
from apps.agenda.disponibilidad import etiqueta_franja, parsear_valor_franja
from apps.agenda.email import enviar_notificacion_cita_nueva
from apps.agenda.services import crear_cita_desde_solicitud
from apps.agenda.models import Appointment
from apps.portal.models import ProjectInquiry

logger = logging.getLogger(__name__)

# El cliente eligió una franja libre, pero otra conversación la tomó en el
# mismo instante (ver `crear_cita_desde_solicitud`): la solicitud y la cita
# quedan creadas igual, sin fecha, y se le dice la verdad al cliente en vez
# del cierre "separé tu visita" que ya había armado el motor de reglas.
MENSAJE_FRANJA_PERDIDA = (
    "¡Listo! Registré tu solicitud, pero el horario que elegiste se ocupó hace un "
    "momento. Nuestro equipo te contactará para acordar otro día y hora para la "
    "visita técnica. ¡Gracias por confiar en p8!"
)


def _get_client_ip(request) -> str:
    x_forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded:
        return x_forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '')


class ChatView(TemplateView):
    template_name = 'chatbot/chat_full.html'


class _NegociacionSoloJSON(BaseContentNegotiation):
    """Siempre responde JSON, sin mirar el header Accept: con solo
    JSONRenderer, la negociación por defecto de DRF devolvería 406 a un
    cliente que pida, por ejemplo, solo text/html."""

    def select_parser(self, request, parsers):
        return parsers[0] if parsers else None

    def select_renderer(self, request, renderers, format_suffix=None):
        return renderers[0], renderers[0].media_type


class _ChatAPIView(APIView):
    """Base de los endpoints JSON del widget. Sin autenticación a propósito:
    con SessionAuthentication, DRF exigiría CSRF en cuanto el navegador
    tuviera una sesión del panel abierta y el chat dejaría de funcionar para
    el administrador. `APIView.as_view()` ya marca la vista como exenta de
    CSRF (RNF-SEG-03); el cuerpo se lee de `request.body`, no de
    `request.data`, para no depender del Content-Type (igual que antes)."""

    authentication_classes = []
    permission_classes = [AllowAny]
    renderer_classes = [JSONRenderer]
    parser_classes = [JSONParser]
    content_negotiation_class = _NegociacionSoloJSON


_EJEMPLO_SESSION_ID = '3f2b8c1e-5d4a-4b7e-9c2f-1a6d8e0b7c45'
_EJEMPLO_SELECTOR = {
    'placeholder': 'Elige día y hora de la visita',
    'groups': [{
        'label': 'lunes 2 de noviembre',
        'options': [
            {'label': '8:00 a. m. – 10:00 a. m.', 'value': '__franja__2026-11-02T08:00',
             'display': 'lunes 2 de noviembre, 8:00 a. m. – 10:00 a. m.'},
        ],
    }],
}
_RESPUESTAS_ERROR = {400: ErrorSerializer}


class ChatMessageView(_ChatAPIView):
    """POST /chatbot/api/mensaje/ — recibe un mensaje del usuario y devuelve
    la respuesta del asistente."""

    @extend_schema(
        tags=['Chatbot'],
        operation_id='chatbot_enviar_mensaje',
        summary='Enviar un mensaje al asistente',
        description=(
            'Procesa un mensaje del usuario con el motor de reglas o, si la conversación pasó al '
            'asesor, con el modelo de lenguaje. Devuelve la respuesta, el modo que respondió y, '
            'cuando aplica, los botones (`options`) o el menú de franjas de visita (`selector`). '
            'Si el turno cierra la solicitud, crea la solicitud y su cita propuesta. '
            'Endpoint anónimo y exento de CSRF (RNF-SEG-03).'
        ),
        request=MensajeEntradaSerializer,
        responses={200: MensajeRespuestaSerializer, **_RESPUESTAS_ERROR},
        examples=[
            OpenApiExample(
                'Mensaje escrito', request_only=True,
                value={'message': 'Quiero remodelar el baño', 'session_id': _EJEMPLO_SESSION_ID},
            ),
            OpenApiExample(
                'Clic en un botón', request_only=True,
                value={'message': '__acepto_datos__', 'display': 'Acepto', 'session_id': _EJEMPLO_SESSION_ID},
            ),
            OpenApiExample(
                'Respuesta con botones', response_only=True, status_codes=['200'],
                value={
                    'reply': '¿Qué tipo de servicio necesitas?',
                    'session_id': _EJEMPLO_SESSION_ID, 'mode': 'intake',
                    'options': [{'label': 'Pisos', 'value': 'pisos'}, {'label': 'Pintura', 'value': 'pintura'}],
                    'selector': None,
                },
            ),
            OpenApiExample(
                'Respuesta del asesor IA', response_only=True, status_codes=['200'],
                value={
                    'reply': 'El estuco acrílico se aplica sobre el revoque seco...',
                    'session_id': _EJEMPLO_SESSION_ID, 'mode': 'ai',
                    'options': [{'label': 'Quiero cotizar', 'value': 'Quiero cotizar'}],
                    'selector': None,
                },
            ),
            OpenApiExample(
                'Respuesta con franjas de visita', response_only=True, status_codes=['200'],
                value={
                    'reply': '¿Qué día y hora te queda bien para la visita técnica?',
                    'session_id': _EJEMPLO_SESSION_ID, 'mode': 'intake',
                    'options': [{'label': '← Volver', 'value': '__volver__'}],
                    'selector': _EJEMPLO_SELECTOR,
                },
            ),
            OpenApiExample('JSON inválido', response_only=True, status_codes=['400'], value={'error': 'JSON inválido'}),
            OpenApiExample('Mensaje vacío', response_only=True, status_codes=['400'], value={'error': 'Mensaje vacío'}),
        ],
    )
    def post(self, request):
        try:
            body = json.loads(request.body)
        except (json.JSONDecodeError, ValueError):
            return Response({'error': 'JSON inválido'}, status=400)
        if not isinstance(body, dict):
            return Response({'error': 'JSON inválido'}, status=400)

        entrada = MensajeEntradaSerializer(data=body)
        if not entrada.is_valid():
            return Response({'error': 'Mensaje vacío'}, status=400)
        message = entrada.validated_data['message']

        # `display`: el label legible que el usuario vio en su propia
        # burbuja cuando el mensaje viene de un botón (value != label). Si
        # el frontend no lo manda (o coincide con `message`, ej. texto
        # escrito a mano), se guarda vacío — ver ChatMessage.display_content.
        display = entrada.validated_data['display']
        if display == message:
            display = ''

        session_id = entrada.validated_data['session_id']
        session = self._get_or_create_session(request, session_id)

        # Antes de la autorización de datos, la transcripción no guarda
        # celulares ni correos (ver privacidad.py); el motor recibe el texto.
        ChatMessage.objects.create(
            session=session, role='user',
            content=texto_para_transcripcion(session, message),
            display_content=texto_para_transcripcion(session, display),
        )

        resultado = router.handle_message(session, message)
        reply = resultado['reply']

        ficha = resultado.get('ficha_proyecto')
        inquiry = None
        if ficha:
            inquiry = ProjectInquiry.objects.create(
                session=session,
                cliente_nombre=ficha.get('cliente_nombre') or '',
                cliente_email=ficha.get('cliente_email') or '',
                cliente_telefono=ficha.get('cliente_telefono') or '',
                tipo_proyecto=ficha.get('tipo_proyecto') or 'otro',
                descripcion=ficha.get('descripcion') or '',
                area_m2=ficha.get('area_m2'),
                ubicacion_municipio=ficha.get('ubicacion_municipio') or '',
                municipio_codigo=ficha.get('municipio_codigo') or '',
                departamento=ficha.get('departamento') or '',
                latitud=ficha.get('latitud'),
                longitud=ficha.get('longitud'),
                distancia_km=ficha.get('distancia_km'),
                referencia=ficha.get('referencia') or '',
                fuente_ubicacion=ficha.get('fuente_ubicacion') or '',
                perfil=ficha.get('perfil') or '',
                puntaje=ficha.get('puntaje'),
                nivel=ficha.get('nivel') or '',
                desglose=ficha.get('desglose') or {},
                ubicacion_zona=ficha.get('ubicacion_zona'),
                direccion=ficha.get('direccion') or '',
                aplica_viaticos=bool(ficha.get('aplica_viaticos')),
                plazo_dias=ficha.get('plazo_dias'),
                observaciones=ficha.get('observaciones') or '',
                urgencia_detectada=ficha.get('urgencia_detectada') or ProjectInquiry.Urgencia.NORMAL,
                servicio_ids=ficha.get('servicio_ids') or [],
                categoria_servicio=ficha.get('categoria_servicio') or '',
                roles_identificados=ficha.get('roles_identificados') or [],
                precio_solo_mano_obra=ficha.get('precio_solo_mano_obra'),
                precio_con_materiales=ficha.get('precio_con_materiales'),
                area_o_longitud=ficha.get('area_o_longitud'),
                precio_total_solo_mano_obra=ficha.get('precio_total_solo_mano_obra'),
                precio_total_con_materiales=ficha.get('precio_total_con_materiales'),
                cotizacion_tras_visita=bool(ficha.get('cotizacion_tras_visita')),
                servicios_detalle=ficha.get('servicios_detalle') or [],
                conversacion_chatbot=session.get_history(),
                creado_por_ip=_get_client_ip(request),
                autorizacion_datos_fecha=parse_datetime(ficha.get('autorizacion_datos_fecha') or ''),
            )
            fecha_hora = parsear_valor_franja(ficha.get('horario_visita') or '')
            cita = self._crear_cita_y_notificar(request, inquiry, fecha_hora)
            if fecha_hora is not None and cita.fecha_hora is None:
                reply = MENSAJE_FRANJA_PERDIDA + "\n\n" + PREGUNTA_DUDAS_FINAL
                # Sin franja real no cuentan los 25 puntos de "eligió franja".
                calificacion = router.recalificar_sin_franja(session)
                if calificacion:
                    inquiry.puntaje = calificacion['puntaje']
                    inquiry.nivel = calificacion['nivel']
                    inquiry.desglose = calificacion['desglose']
                    inquiry.save(update_fields=['puntaje', 'nivel', 'desglose'])

        ChatMessage.objects.create(session=session, role='assistant', content=reply)
        session.save(update_fields=['mode', 'intake_state', 'puntaje', 'nivel', 'updated_at'])
        if inquiry is not None:
            # La transcripción guardada en la solicitud incluye el mensaje
            # de cierre, que se decide después de crear la cita.
            inquiry.conversacion_chatbot = session.get_history()
            inquiry.save(update_fields=['conversacion_chatbot'])

        return Response({
            'reply': reply,
            'session_id': str(session.session_id),
            'mode': resultado['mode'],
            # None/ausente en cualquier turno que no sea un paso de menú
            # (ver Paso 2 del rediseño) — el frontend solo renderiza botones
            # cuando esta clave viene con una lista.
            'options': resultado.get('options'),
            # Menú desplegable de franjas de visita (solo en el paso de
            # agendar, ver router.handle_message); None en cualquier otro.
            'selector': resultado.get('selector'),
        })

    def _crear_cita_y_notificar(self, request, inquiry: ProjectInquiry, fecha_hora=None) -> Appointment:
        """Addendum Paso 2 (vínculo Agenda <-> Solicitudes): toda
        `ProjectInquiry` que crea el chatbot genera automáticamente una
        `Appointment` vinculada, en estado `propuesta` (default del modelo)
        — no se considera agendada en firme hasta que el admin la confirme
        explícitamente desde el panel (ver AppointmentConfirmView).

        `fecha_hora`: la franja de lunes que el cliente eligió en el menú
        del chatbot (None si cerró la solicitud sin elegir). Se re-verifica
        al crear la cita; si ya no está libre, la cita queda sin fecha y el
        llamador ajusta la respuesta (ver MENSAJE_FRANJA_PERDIDA). La
        etiqueta legible de la franja elegida se guarda también en
        `preferencia_horario_cliente`, para que el admin vea qué pidió el
        cliente aunque luego cambie la fecha.

        La notificación por correo al equipo es best-effort: si el envío
        falla (SMTP mal configurado, etc.) no debe tumbar la respuesta al
        cliente que sí completó su solicitud — se registra en el log y
        listo, la cita ya quedó creada de todas formas."""
        preferencia = etiqueta_franja(fecha_hora) if fecha_hora else ''
        appointment = crear_cita_desde_solicitud(inquiry, preferencia, fecha_hora)
        try:
            # El correo lleva al detalle de la SOLICITUD (no a la cita): ahí
            # el admin ve todo lo que contó el cliente y sigue el flujo
            # completo (agendar → APU → cotización) desde un solo lugar.
            link_panel = request.build_absolute_uri(reverse('admin_panel:solicitud_detalle', args=[inquiry.pk]))
            enviar_notificacion_cita_nueva(appointment, link_panel)
        except Exception as exc:
            logger.error('No se pudo notificar la cita nueva #%s por correo: %s', appointment.pk, exc, exc_info=True)
        return appointment

    def _get_or_create_session(self, request, session_id: str | None) -> ChatSession:
        if session_id:
            try:
                return ChatSession.objects.get(session_id=session_id)
            except (ChatSession.DoesNotExist, ValueError, ValidationError):
                # Sesión inexistente o session_id malformado: no es motivo
                # para reventar el request con un 500, se abre una sesión
                # nueva (ver router.es_token_de_arbol / recuperar_token_arbol
                # para la red de seguridad que evita que esto se vea como un
                # "no te entendí" y escale a la IA cuando el mensaje era en
                # realidad un click de botón del árbol).
                pass
        return ChatSession.objects.create(
            client_ip=_get_client_ip(request),
            user_agent=request.META.get('HTTP_USER_AGENT', '')[:500],
        )


class ChatStateView(_ChatAPIView):
    """GET /chatbot/api/estado/?session_id=... — reconstrucción de solo
    lectura para que el widget recupere, al reabrirse, el historial real
    (desde `ChatMessage`, no desde sessionStorage) y los `options` del
    menú vigente si la sesión está a mitad del árbol de servicios. Cierra
    el hueco de persistencia pendiente del Paso 2 y, de paso, es la
    mitigación real del bug de "el chatbot deja de pensar": la respuesta
    del backend siempre queda guardada en `ChatMessage` aunque el usuario
    haya navegado a otra página mientras se procesaba (ver resumen del
    Paso 3) — este endpoint es lo que permite volver a verla."""

    @extend_schema(
        tags=['Chatbot'],
        operation_id='chatbot_consultar_estado',
        summary='Consultar el estado de una conversación',
        description=(
            'Devuelve, sin modificar nada, el historial de la conversación y los botones o el menú '
            'de franjas del paso en que quedó, para que el widget la reconstruya al reabrirse. '
            'Si no se envía `session_id` o la sesión no existe, responde 200 con un estado vacío '
            '(`session_id` null, `mode` intake, `history` vacío).'
        ),
        parameters=[
            OpenApiParameter(
                'session_id', str, OpenApiParameter.QUERY, required=False,
                description='UUID de la conversación. Opcional: sin él se devuelve un estado vacío.',
            ),
        ],
        responses={200: EstadoRespuestaSerializer},
        examples=[
            OpenApiExample(
                'Conversación en curso', response_only=True, status_codes=['200'],
                value={
                    'session_id': _EJEMPLO_SESSION_ID, 'mode': 'intake',
                    'history': [
                        {'role': 'user', 'content': 'Quiero remodelar el baño'},
                        {'role': 'assistant', 'content': '¿Qué tipo de servicio necesitas?'},
                    ],
                    'options': [{'label': 'Pisos', 'value': 'pisos'}, {'label': 'Pintura', 'value': 'pintura'}],
                    'selector': None,
                },
            ),
            OpenApiExample(
                'Sesión inexistente', response_only=True, status_codes=['200'],
                value={'session_id': None, 'mode': 'intake', 'history': [], 'options': None, 'selector': None},
            ),
        ],
    )
    def get(self, request):
        session_id = request.GET.get('session_id')
        if not session_id:
            return Response({'session_id': None, 'mode': 'intake', 'history': [], 'options': None, 'selector': None})

        try:
            session = ChatSession.objects.get(session_id=session_id)
        except (ChatSession.DoesNotExist, ValueError, ValidationError):
            return Response({'session_id': None, 'mode': 'intake', 'history': [], 'options': None, 'selector': None})

        estado = router.obtener_estado_actual(session)
        return Response({
            'session_id': str(session.session_id),
            'mode': estado['mode'],
            'history': session.get_history(),
            'options': estado['options'],
            'selector': estado['selector'],
        })


class NewSessionView(_ChatAPIView):
    """POST /chatbot/api/sesion/nueva/ — abre una conversación vacía."""

    @extend_schema(
        tags=['Chatbot'],
        operation_id='chatbot_crear_sesion',
        summary='Crear una sesión de chat',
        description=(
            'Abre una conversación nueva y devuelve su `session_id`. No recibe cuerpo. '
            'Endpoint anónimo y exento de CSRF (RNF-SEG-03).'
        ),
        request=None,
        responses={200: SesionNuevaRespuestaSerializer},
        examples=[
            OpenApiExample(
                'Sesión creada', response_only=True, status_codes=['200'],
                value={'session_id': _EJEMPLO_SESSION_ID},
            ),
        ],
    )
    def post(self, request):
        session = ChatSession.objects.create(
            client_ip=_get_client_ip(request),
            user_agent=request.META.get('HTTP_USER_AGENT', '')[:500],
        )
        return Response({'session_id': str(session.session_id)})
