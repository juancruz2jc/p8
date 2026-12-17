# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/views.py
# -----------------------------------------------------------------------------
# API JSON del widget: POST /chatbot/api/mensaje/, GET /api/estado/,
# POST /api/sesion/nueva/. Aquí se CREA la ProjectInquiry y la cita cuando el
# motor devuelve 'ficha_proyecto'.
# - Campo nuevo en la solicitud: agrégalo en ProjectInquiry.objects.create(...)
#   leyendo ficha.get('<campo>') (y que _generar_ficha_proyecto lo ponga).
# - Cada respuesta del asistente guarda duracion_ms (turno completo) y origen
#   (engine/traza_turno.py) y, si hubo llamadas a la nube, el modelo y sus
#   tokens (entrada, salida, caché, contados) y (N18) cada llamada a un modelo
#   con su latencia y la marca frío/tibio/nube (llamadas_modelo) y (N19) los
#   eventos del turno, p. ej. estimado_referencial (eventos); la solicitud
#   nueva registra su evento
#   "solicitud_creada" (apps/requests_mgmt/eventos.py).
# - NO cambies las claves de la respuesta {reply, session_id, mode, options,
#   selector}: las usan static/js/chat.js y Botium.
# - Límites (limites.py): por IP en los 3 endpoints y por sesión en el de
#   mensajes -> 429 {error, reply}; mensaje muy largo -> 400 {error}; tope de
#   mensajes por conversación -> 429. El widget muestra ese texto.
# - N50: si el turno CIERRA la conversación (apps/chatbot/encuestas.py), la
#   respuesta trae además 'encuesta': {'momento': ...} y el widget pinta la
#   tarjeta de satisfacción aparte, después del cierre. /api/estado/ dice si
#   la sesión ya respondió la encuesta ('encuesta_respondida'). El envío de
#   la encuesta está en views_encuesta.py (POST con CSRF).
# Probar: python manage.py test apps.chatbot
# =============================================================================
import json
import logging
import re
import time
import uuid
from django.conf import settings
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils.dateparse import parse_datetime
from django.views.generic import TemplateView
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.negotiation import BaseContentNegotiation
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.url_publica import url_absoluta

from . import alertas, encuestas, limites
from .tablero import dato_del_turno
from .models import ChatSession, ChatMessage
from .privacidad import texto_para_transcripcion
from .engine import guarda_final, llm_cliente, router, seguridad, traza_turno
from .engine.rules.conversation_manager import PREGUNTA_DUDAS_FINAL
from .serializers import (
    ErrorSerializer, EstadoRespuestaSerializer, MensajeEntradaSerializer,
    MensajeRespuestaSerializer, SesionNuevaRespuestaSerializer,
)
from apps.agenda.disponibilidad import etiqueta_franja, parsear_valor_franja
from apps.agenda.email import enviar_notificacion_cita_nueva
from apps.agenda.services import crear_cita_desde_solicitud
from apps.agenda.models import Appointment
from apps.core.utils import recortar_a_max_length
from apps.portal.models import ProjectInquiry
from apps.requests_mgmt.eventos import registrar_evento
from apps.requests_mgmt.prioridad import prioridad_de_ficha
from apps.requests_mgmt.models import EventoSolicitud

logger = logging.getLogger(__name__)

# Lo que un turno del chat guarda en la sesión.
_CAMPOS_SESION_TURNO = ['mode', 'intake_state', 'puntaje', 'nivel', 'ultimo_paso', 'resultado',
                        'frustracion_nivel', 'frustracion_motivo']
MOTIVO_EXCEPCION = 'excepcion'
RESPUESTA_EXCEPCION = ('Perdona, tuve un problema para procesar tu mensaje. Puedes escribirlo de nuevo o, si '
                       'prefieres, una persona del equipo de p8 te contacta.')


def respuesta_por_excepcion(session) -> dict:
    """Respuesta de respaldo cuando el turno falla: disculpa corta y la
    opción de que una persona lo contacte."""
    from .engine.capa_intencion import ETIQUETA_PERSONA, SENTINEL_CAPA_PERSONA
    return {'reply': RESPUESTA_EXCEPCION, 'mode': session.mode or 'intake', 'ficha_proyecto': None,
            'options': [{'label': ETIQUETA_PERSONA, 'value': SENTINEL_CAPA_PERSONA}], 'selector': None}

# El cliente eligió una franja libre, pero otra conversación la tomó en el
# mismo instante (ver `crear_cita_desde_solicitud`): la solicitud y la cita
# quedan creadas igual, sin fecha, y se le dice la verdad al cliente en vez
# del cierre "separé tu visita" que ya había armado el motor de reglas.
MENSAJE_FRANJA_PERDIDA = (
    "¡Listo! Registré tu solicitud, pero el horario que elegiste se ocupó hace un "
    "momento. Nuestro equipo te contactará para acordar otro día y hora para la "
    "visita técnica. ¡Gracias por confiar en p8!"
)


def _campos_consumo(consumo: dict) -> dict:
    """Campos de ChatMessage con los tokens de la nube del turno ({} si no hubo)."""
    if not consumo:
        return {}
    return {'modelo_nube': str(consumo.get('modelo') or '')[:100], 'tokens_entrada': consumo.get('entrada', 0),
            'tokens_salida': consumo.get('salida', 0), 'tokens_cache': consumo.get('cache', 0),
            'tokens_contados': consumo.get('contados', 0)}


def _get_client_ip(request) -> str:
    # Cabeceras de proxy solo con CHATBOT_CONFIAR_PROXY (ver limites.py).
    return limites.ip_del_cliente(request)


def _limite_superado(texto: str) -> Response:
    """429 con el texto en `error` y en `reply` (el widget muestra cualquiera)."""
    return Response({'error': texto, 'reply': texto}, status=429, headers={'Retry-After': '60'})


def _opcion_persona() -> list:
    from .engine.capa_intencion import ETIQUETA_PERSONA, SENTINEL_CAPA_PERSONA
    return [{'label': ETIQUETA_PERSONA, 'value': SENTINEL_CAPA_PERSONA}]


def _tope_de_conversacion() -> Response:
    """N52 (2b): al tope de mensajes, WhatsApp o una persona; sin el modelo."""
    texto = limites.MENSAJE_TOPE_CONVERSACION
    return Response({'error': texto, 'reply': texto, 'options': _opcion_persona()}, status=429,
                    headers={'Retry-After': '60'})


def _cuerpo_no_permitido(request):
    """N52 (4): solo JSON y con un tamaño máximo de cuerpo."""
    if not seguridad.activa('LIMITES'):
        return None
    if len(request.body or b'') > settings.SEGURIDAD_CUERPO_MAX:
        return Response({'error': 'Petición demasiado grande'}, status=413)
    tipo = (request.content_type or '').split(';')[0].strip().lower()
    if request.body and tipo != 'application/json':  # vacío: lo responde «JSON inválido»
        return Response({'error': 'Tipo de contenido no permitido'}, status=415)
    return None


def _respuesta_inyeccion(session) -> dict:
    """N52 (1b): la respuesta fija más la pregunta del paso (la última
    pregunta del asistente), sin tocar el estado de la conversación."""
    ultima = session.messages.filter(role='assistant').order_by('-timestamp', '-pk').first()
    pregunta = seguridad.pregunta_del_paso(ultima.content if ultima else '')
    texto = f'{seguridad.RESPUESTA_INYECCION} {pregunta or "¿Qué trabajo quieres hacer en tu casa o local?"}'
    return {'reply': texto, 'mode': session.mode or 'intake', 'ficha_proyecto': None, 'options': None,
            'selector': None}


def _limite_por_ip(request):
    return None if limites.permitir_ip(_get_client_ip(request)) else _limite_superado(limites.MENSAJE_DEMASIADOS)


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
                    'options': [{'label': 'Contar mi idea', 'value': 'Quiero cotizar'}],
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
        bloqueo = _limite_por_ip(request) or _cuerpo_no_permitido(request)
        if bloqueo is not None:
            return bloqueo
        try:
            body = json.loads(request.body)
        except (json.JSONDecodeError, ValueError):
            return Response({'error': 'JSON inválido'}, status=400)
        if not isinstance(body, dict):
            return Response({'error': 'JSON inválido'}, status=400)

        entrada = MensajeEntradaSerializer(data=body)
        if not entrada.is_valid():
            codigos = entrada.errors.get('message') or []
            if any(getattr(e, 'code', '') == 'muy_largo' for e in codigos):
                texto = limites.mensaje_muy_largo()
                return Response({'error': texto, 'reply': texto}, status=400)
            return Response({'error': 'Mensaje vacío'}, status=400)
        message = entrada.validated_data['message']
        session_id = entrada.validated_data['session_id']
        if session_id and not limites.permitir_sesion(session_id):
            return _limite_superado(limites.MENSAJE_DEMASIADOS)
        if session_id and not limites.permitir_repetido(session_id, message):
            return _limite_superado(limites.MENSAJE_REPETIDO)  # N52 (2e)

        # `display`: el label legible que el usuario vio en su propia
        # burbuja cuando el mensaje viene de un botón (value != label). Si
        # el frontend no lo manda (o coincide con `message`, ej. texto
        # escrito a mano), se guarda vacío — ver ChatMessage.display_content.
        display = entrada.validated_data['display']
        if display == message:
            display = ''

        session = self._get_or_create_session(request, session_id)
        if session is None:
            return _limite_superado(limites.MENSAJE_SESIONES)  # N52 (2c): sesiones nuevas por hora por IP
        if session.messages.filter(role='user').count() >= limites.mensajes_max_sesion():
            if seguridad.activa('LIMITES'):
                return _tope_de_conversacion()
            return _limite_superado(limites.MENSAJE_CONVERSACION_LARGA)

        # Señales para las alertas de conversación (mensaje repetido,
        # respuesta anterior lenta o de respaldo): se miran antes del turno.
        try:
            previas = alertas.senales_previas(session)
        except Exception:
            logger.exception('alertas senales_previas')
            previas = alertas.Previas()

        # Para la métrica "datos rechazados" del tablero: el paso y los
        # reintentos del campo antes del turno.
        paso_antes = session.ultimo_paso or ''
        # N50: la encuesta se ofrece en el turno que PASA a cerrada.
        huella_antes = encuestas.huella(session)
        reintentos_antes = int((session.intake_state or {}).get('reintentos_campo_actual') or 0)

        # Antes de la autorización de datos, la transcripción no guarda
        # celulares ni correos (ver privacidad.py); el motor recibe el texto.
        mensaje_cliente = ChatMessage.objects.create(
            session=session, role='user',
            content=texto_para_transcripcion(session, message),
            display_content=texto_para_transcripcion(session, display),
        )

        # Duración y origen del turno: solo se registran, no cambian la respuesta.
        traza = traza_turno.iniciar()
        # El nombre que el cliente ya dio se oculta si algo sale a la nube.
        nombres = llm_cliente.fijar_nombres_del_turno(
            ((session.intake_state or {}).get('datos') or {}).get('nombre'))
        inicio = time.monotonic()
        fallo_turno = False
        # N52 (1b): un intento de manipular al asistente no va al modelo; si no
        # trae ningún dato útil, la respuesta fija y la pregunta del paso.
        inyeccion = seguridad.activa('FILTRO_INYECCION') and seguridad.es_inyeccion(message)
        seguridad.marcar_turno(inyeccion)
        try:
            with llm_cliente.plazo_del_turno():  # N46 (3b): el turno no pasa de CONDUCTOR_PLAZO_TURNO_S
                from .engine import formato_precios
                formato_precios.fijar_mensaje(display or message)  # N51-A: «solo la pintura», «el total»
                if inyeccion:
                    traza_turno.marcar_descarte(seguridad.MOTIVO_INYECCION)
                    traza_turno.registrar_evento('seguridad', motivo=seguridad.MOTIVO_INYECCION)
                    logger.warning('chat %s sesion=%s', seguridad.MOTIVO_INYECCION, session.pk)
                if inyeccion and not seguridad.trae_dato(message):
                    resultado = _respuesta_inyeccion(session)
                else:
                    resultado = router.handle_message(session, message)
            # N44 (1): nunca sale un mensaje vacío ni de solo saludo.
            resultado = guarda_final.asegurar(session, resultado)
        except Exception:
            # El turno falló: nunca un error 500 ni un mensaje del cliente sin
            # respuesta. Se descarta lo que el turno alcanzó a cambiar en la
            # sesión y se responde con la disculpa de respaldo.
            logger.exception('chat turno con excepcion sesion=%s', session.pk)
            fallo_turno = True
            session.refresh_from_db(fields=_CAMPOS_SESION_TURNO)
            resultado = respuesta_por_excepcion(session)
        finally:
            origen, motivo_descarte = traza_turno.terminar_detalle(traza)
            consumo = traza_turno.consumo_del_turno()
            llamadas_modelo = traza_turno.llamadas_del_turno()
            eventos_turno = traza_turno.eventos_del_turno()
            queja_traza = traza_turno.queja_del_turno()
            llm_cliente.limpiar_nombres_del_turno(nombres)
            seguridad.marcar_turno(False)
        if fallo_turno:
            # Cuenta en la métrica de respaldos del panel y del tablero.
            origen, motivo_descarte = ChatMessage.Origen.RESPALDO, MOTIVO_EXCEPCION
        duracion_ms = int((time.monotonic() - inicio) * 1000)
        reply = resultado['reply']

        ficha = resultado.get('ficha_proyecto')
        inquiry = None
        if ficha and not limites.solicitud_permitida(ficha.get('cliente_telefono') or '',
                                                     ficha.get('cliente_email') or '', _get_client_ip(request)):
            # N52 (2d): tope de solicitudes por día (celular/correo e IP): no se crea otra.
            logger.warning('chat tope_solicitudes sesion=%s', session.pk)
            ficha = None
            reply = limites.MENSAJE_SOLICITUDES
            resultado = {**resultado, 'reply': reply, 'options': _opcion_persona(), 'selector': None}
        if ficha:
            campos_solicitud = dict(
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
                perfil_cliente=ficha.get('perfil_cliente') or ProjectInquiry.PerfilCliente.POR_DEFINIR,
                perfil_origen=ficha.get('perfil_origen') or '',
                prioridad_estrategica=prioridad_de_ficha(ficha),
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
            # N53: PostgreSQL rechaza un texto más largo que su campo (SQLite lo
            # guardaba entero): se recorta con «…» y cada recorte va al registro
            # con el campo, el largo y la sesión, nunca el texto. Los campos de
            # opciones no se recortan (apps/core/utils.py).
            campos_solicitud, _ = recortar_a_max_length(ProjectInquiry, campos_solicitud, ref=f'sesion={session.pk}')
            inquiry = ProjectInquiry.objects.create(**campos_solicitud)
            session.resultado = ChatSession.Resultado.SOLICITUD
            registrar_evento(inquiry, EventoSolicitud.Tipo.SOLICITUD_CREADA, detalle='Desde el chatbot')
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

        ChatMessage.objects.create(session=session, role='assistant', content=reply,
                                   duracion_ms=duracion_ms, origen=origen, motivo_descarte=motivo_descarte,
                                   llamadas_modelo=llamadas_modelo, eventos=eventos_turno,
                                   **_campos_consumo(consumo))
        session.save(update_fields=[*_CAMPOS_SESION_TURNO, 'updated_at'])
        if not fallo_turno:
            try:
                campo, rechazado = dato_del_turno(paso_antes, reintentos_antes, session, message)
                if campo:
                    ChatMessage.objects.filter(pk=mensaje_cliente.pk).update(campo_dato=campo,
                                                                             dato_rechazado=rechazado)
            except Exception:
                logger.exception('tablero dato_del_turno sesion=%s', session.pk)
        try:
            alertas.registrar_turno(
                session, mensaje_cliente, message, previas, queja_traza,
                enlace=lambda alerta: url_absoluta(request,
                    reverse('admin_panel:alerta_detalle', args=[alerta.pk])))
        except Exception:
            # Las alertas nunca tumban la respuesta al cliente.
            logger.exception('alertas registrar_turno sesion=%s', session.pk)
        if inquiry is not None:
            # La transcripción guardada en la solicitud incluye el mensaje
            # de cierre, que se decide después de crear la cita.
            inquiry.conversacion_chatbot = session.get_history()
            inquiry.save(update_fields=['conversacion_chatbot'])
        encuesta = None
        if not fallo_turno:
            try:
                momento = encuestas.oferta_del_turno(
                    session, huella_antes, inquiry is not None or session.inquiries.exists())
                if momento:
                    encuestas.marcar_ofrecida(session, momento)
                    encuesta = {'momento': momento}
            except Exception:
                # La encuesta nunca tumba la respuesta al cliente.
                logger.exception('encuesta oferta sesion=%s', session.pk)

        cuerpo = {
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
        }
        if encuesta:
            # N50: tarjeta de satisfacción, aparte y después del cierre.
            cuerpo['encuesta'] = encuesta
        return Response(cuerpo)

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
            link_panel = url_absoluta(request, reverse('admin_panel:solicitud_detalle', args=[inquiry.pk]))
            enviar_notificacion_cita_nueva(appointment, link_panel)
        except Exception as exc:
            logger.error('No se pudo notificar la cita nueva #%s por correo: %s', appointment.pk, exc, exc_info=True)
        return appointment

    def _get_or_create_session(self, request, session_id: str | None) -> ChatSession | None:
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
        if not limites.permitir_sesion_nueva(_get_client_ip(request)):
            return None  # N52 (2c)
        return ChatSession.objects.create(
            client_ip=_get_client_ip(request),
            user_agent=request.META.get('HTTP_USER_AGENT', '')[:500],
        )


# N57: session_id = UUID v4 (ChatSession.session_id, uuid.uuid4) en su forma
# canónica de 36 caracteres, que es la que entrega NewSessionView.
_UUID_CANONICO = re.compile(r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}')
_NO_ENCONTRADA = {'error': 'No encontrado.'}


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
            'Sin `session_id` responde 200 con un estado vacío (`session_id` null, `mode` intake, '
            '`history` vacío). Con un `session_id` que no es un UUID canónico o que no existe responde '
            '404 con el mismo cuerpo genérico en los dos casos; demasiados 404 desde una IP en un '
            'minuto dan 429.'
        ),
        parameters=[
            OpenApiParameter(
                'session_id', str, OpenApiParameter.QUERY, required=False,
                description='UUID de la conversación. Opcional: sin él se devuelve un estado vacío.',
            ),
        ],
        responses={200: EstadoRespuestaSerializer, 404: OpenApiResponse(description='No encontrado.'),
                   429: OpenApiResponse(description='Demasiadas consultas.')},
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
                'Sin session_id', response_only=True, status_codes=['200'],
                value={'session_id': None, 'mode': 'intake', 'history': [], 'options': None, 'selector': None},
            ),
            OpenApiExample(
                'Sesión inválida o inexistente', response_only=True, status_codes=['404'],
                value=_NO_ENCONTRADA,
            ),
        ],
    )
    def get(self, request):
        bloqueo = _limite_por_ip(request)
        if bloqueo is not None:
            return bloqueo
        session_id = request.GET.get('session_id')
        if not session_id:
            return Response({'session_id': None, 'mode': 'intake', 'history': [], 'options': None, 'selector': None})

        # N57: formato inválido e inexistente responden igual (404 genérico,
        # sin decir cuál de los dos fue); los fallos cuentan por IP.
        ip = _get_client_ip(request)
        if limites.estado_fallidos_superado(ip):
            return _limite_superado(limites.MENSAJE_DEMASIADOS)
        session = None
        if _UUID_CANONICO.fullmatch(session_id):
            session = ChatSession.objects.filter(session_id=session_id).first()
        if session is None:
            limites.registrar_estado_fallido(ip)
            return Response(_NO_ENCONTRADA, status=404)

        estado = router.obtener_estado_actual(session)
        return Response({
            'session_id': str(session.session_id),
            'mode': estado['mode'],
            'history': session.get_history(),
            'options': estado['options'],
            'selector': estado['selector'],
            # N50: el widget oculta «Calificar el asistente» si ya respondió.
            'encuesta_respondida': encuestas.ya_respondida(session),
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
        bloqueo = _limite_por_ip(request)
        if bloqueo is not None:
            return bloqueo
        if not limites.permitir_sesion_nueva(_get_client_ip(request)):
            return _limite_superado(limites.MENSAJE_SESIONES)  # N52 (2c)
        session = ChatSession.objects.create(
            client_ip=_get_client_ip(request),
            user_agent=request.META.get('HTTP_USER_AGENT', '')[:500],
        )
        return Response({'session_id': str(session.session_id)})
