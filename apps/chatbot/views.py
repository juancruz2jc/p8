import json
import uuid
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.views import View
from django.views.generic import TemplateView
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from .models import ChatSession, ChatMessage
from .engine import router
from apps.portal.models import ProjectInquiry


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
            ProjectInquiry.objects.create(
                session=session,
                cliente_nombre=ficha.get('cliente_nombre') or '',
                cliente_email=ficha.get('cliente_email') or '',
                cliente_telefono=ficha.get('cliente_telefono') or '',
                tipo_proyecto=ficha.get('tipo_proyecto') or 'otro',
                descripcion=ficha.get('descripcion') or '',
                area_m2=ficha.get('area_m2'),
                presupuesto_cliente=ficha.get('presupuesto_cliente'),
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
                conversacion_chatbot=session.get_history(),
                creado_por_ip=_get_client_ip(request),
            )

        return JsonResponse({
            'reply': reply,
            'session_id': str(session.session_id),
            'mode': resultado['mode'],
            # None/ausente en cualquier turno que no sea un paso de menú
            # (ver Paso 2 del rediseño) — el frontend solo renderiza botones
            # cuando esta clave viene con una lista.
            'options': resultado.get('options'),
        })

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
