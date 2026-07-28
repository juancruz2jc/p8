import json
import uuid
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

        session_id = body.get('session_id')
        session = self._get_or_create_session(request, session_id)

        ChatMessage.objects.create(session=session, role='user', content=message)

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
                plazo_dias=ficha.get('plazo_dias'),
                observaciones=ficha.get('observaciones') or '',
                conversacion_chatbot=session.get_history(),
                creado_por_ip=_get_client_ip(request),
            )

        return JsonResponse({
            'reply': reply,
            'session_id': str(session.session_id),
            'mode': resultado['mode'],
        })

    def _get_or_create_session(self, request, session_id: str | None) -> ChatSession:
        if session_id:
            try:
                return ChatSession.objects.get(session_id=session_id)
            except ChatSession.DoesNotExist:
                pass
        return ChatSession.objects.create(
            client_ip=_get_client_ip(request),
            user_agent=request.META.get('HTTP_USER_AGENT', '')[:500],
        )


@method_decorator(csrf_exempt, name='dispatch')
class NewSessionView(View):
    def post(self, request):
        session = ChatSession.objects.create(
            client_ip=_get_client_ip(request),
            user_agent=request.META.get('HTTP_USER_AGENT', '')[:500],
        )
        return JsonResponse({'session_id': str(session.session_id)})
