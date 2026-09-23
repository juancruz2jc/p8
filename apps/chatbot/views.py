import json
import logging
import uuid
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.urls import reverse
from django.views import View
from django.views.generic import TemplateView
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from .models import ChatSession, ChatMessage
from .engine import router
from apps.agenda.email import enviar_notificacion_cita_nueva
from apps.agenda.models import Appointment
from apps.portal.models import ProjectInquiry

logger = logging.getLogger(__name__)


def _get_client_ip(request) -> str:
    x_forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded:
        return x_forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '')


class ChatView(TemplateView):
    template_name = 'chatbot/chat_full.html'


@method_decorator(csrf_exempt, name='dispatch')
class ChatMessageView(View):
    """POST /chatbot/api/message/ — receives a user message, returns bot reply."""

    def post(self, request):
        try:
            body = json.loads(request.body)
        except (json.JSONDecodeError, ValueError):
            return JsonResponse({'error': 'JSON inválido'}, status=400)

        message = body.get('message', '').strip()
        if not message:
            return JsonResponse({'error': 'Mensaje vacío'}, status=400)

        # `display`: el label legible que el usuario vio en su propia
        # burbuja cuando el mensaje viene de un botón (value != label). Si
        # el frontend no lo manda (o coincide con `message`, ej. texto
        # escrito a mano), se guarda vacío — ver ChatMessage.display_content.
        display = body.get('display', '').strip()
        if display == message:
            display = ''

        session_id = body.get('session_id')
        session = self._get_or_create_session(request, session_id)

        ChatMessage.objects.create(session=session, role='user', content=message, display_content=display)

        resultado = router.handle_message(session, message)
        reply = resultado['reply']

        ChatMessage.objects.create(session=session, role='assistant', content=reply)
        session.save(update_fields=['mode', 'intake_state', 'updated_at'])

        ficha = resultado.get('ficha_proyecto')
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
                ubicacion_zona=ficha.get('ubicacion_zona'),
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
            )
            self._crear_cita_y_notificar(request, inquiry, ficha.get('preferencia_horario') or '')

        return JsonResponse({
            'reply': reply,
            'session_id': str(session.session_id),
            'mode': resultado['mode'],
            # None/ausente en cualquier turno que no sea un paso de menú
            # (ver Paso 2 del rediseño) — el frontend solo renderiza botones
            # cuando esta clave viene con una lista.
            'options': resultado.get('options'),
        })

    def _crear_cita_y_notificar(self, request, inquiry: ProjectInquiry, preferencia_horario: str = '') -> None:
        """Addendum Paso 2 (vínculo Agenda <-> Solicitudes): toda
        `ProjectInquiry` que crea el chatbot genera automáticamente una
        `Appointment` vinculada, sin fecha/hora todavía (el admin la asigna
        después) y en estado `propuesta` (default del modelo) — no se
        considera agendada en firme hasta que el admin la confirme
        explícitamente desde el panel (ver AppointmentConfirmView).

        `preferencia_horario`: momentos que el cliente dijo que le
        funcionan para la visita (Fase 3, texto libre tal cual lo escribió
        — ver conversation_manager.CAMPOS_CONTACTO) — solo contexto para
        que el admin elija mejor la fecha real, nunca un compromiso.

        La notificación por correo al equipo es best-effort: si el envío
        falla (SMTP mal configurado, etc.) no debe tumbar la respuesta al
        cliente que sí completó su solicitud — se registra en el log y
        listo, la cita ya quedó creada de todas formas."""
        # `descripcion` puede ser la unión de varios servicios (addendum:
        # selección de múltiples servicios) — se recorta defensivamente
        # para no exceder `Appointment.titulo` (CharField(200)), que en
        # Postgres (producción) sí se hace respetar a nivel de base de datos.
        titulo = f"Visita técnica — {inquiry.descripcion or inquiry.get_tipo_proyecto_display()}"
        appointment = Appointment.objects.create(
            proyecto_inquiry=inquiry,
            titulo=titulo[:200],
            ubicacion=inquiry.ubicacion_municipio or 'Por definir',
            cliente_nombre=inquiry.cliente_nombre or '',
            cliente_telefono=inquiry.cliente_telefono or '',
            cliente_email=inquiry.cliente_email or '',
            preferencia_horario_cliente=preferencia_horario,
            notas=f"Generada automáticamente desde la solicitud #{inquiry.pk} del chatbot.",
        )
        try:
            link_panel = request.build_absolute_uri(reverse('admin_panel:cita_editar', args=[appointment.pk]))
            enviar_notificacion_cita_nueva(appointment, link_panel)
        except Exception as exc:
            logger.error('No se pudo notificar la cita nueva #%s por correo: %s', appointment.pk, exc, exc_info=True)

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


class ChatStateView(View):
    """GET /chatbot/api/estado/?session_id=... — reconstrucción de solo
    lectura para que el widget recupere, al reabrirse, el historial real
    (desde `ChatMessage`, no desde sessionStorage) y los `options` del
    menú vigente si la sesión está a mitad del árbol de servicios. Cierra
    el hueco de persistencia pendiente del Paso 2 y, de paso, es la
    mitigación real del bug de "el chatbot deja de pensar": la respuesta
    del backend siempre queda guardada en `ChatMessage` aunque el usuario
    haya navegado a otra página mientras se procesaba (ver resumen del
    Paso 3) — este endpoint es lo que permite volver a verla."""

    def get(self, request):
        session_id = request.GET.get('session_id')
        if not session_id:
            return JsonResponse({'session_id': None, 'mode': 'intake', 'history': [], 'options': None})

        try:
            session = ChatSession.objects.get(session_id=session_id)
        except (ChatSession.DoesNotExist, ValueError, ValidationError):
            return JsonResponse({'session_id': None, 'mode': 'intake', 'history': [], 'options': None})

        estado = router.obtener_estado_actual(session)
        return JsonResponse({
            'session_id': str(session.session_id),
            'mode': estado['mode'],
            'history': session.get_history(),
            'options': estado['options'],
        })


@method_decorator(csrf_exempt, name='dispatch')
class NewSessionView(View):
    def post(self, request):
        session = ChatSession.objects.create(
            client_ip=_get_client_ip(request),
            user_agent=request.META.get('HTTP_USER_AGENT', '')[:500],
        )
        return JsonResponse({'session_id': str(session.session_id)})
