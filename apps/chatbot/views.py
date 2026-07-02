import json
import uuid
from django.http import JsonResponse
from django.views import View
from django.views.generic import TemplateView
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from .models import ChatSession, ChatMessage
from .engine.adapter import get_response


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

        reply = get_response(message)

        ChatMessage.objects.create(session=session, role='assistant', content=reply)

        return JsonResponse({
            'reply': reply,
            'session_id': str(session.session_id),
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
