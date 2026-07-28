import sys
import os
import logging
from django.conf import settings

logger = logging.getLogger(__name__)

# chatbot_p8's pipeline prints Unicode symbols (✓, ✗) to stdout/stderr.
# On Windows, a redirected/non-UTF8 console defaults to cp1252 and raises
# UnicodeEncodeError on those prints, crashing initialization. Force UTF-8.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, 'reconfigure'):
        _stream.reconfigure(encoding='utf-8', errors='replace')

_chatbot_instance = None


def _get_chatbot():
    """Lazy singleton — loads the RAG pipeline once, reuses it for all requests."""
    global _chatbot_instance
    if _chatbot_instance is not None:
        return _chatbot_instance

    chatbot_path = str(settings.CHATBOT_PATH)
    # Resolve relative path against project root
    if not os.path.isabs(chatbot_path):
        chatbot_path = os.path.join(str(settings.BASE_DIR), chatbot_path)
    chatbot_path = os.path.normpath(chatbot_path)

    if chatbot_path not in sys.path:
        sys.path.insert(0, chatbot_path)

    from src.rag_pipeline import ChatbotRAG
    _chatbot_instance = ChatbotRAG()
    return _chatbot_instance


def get_response(message: str) -> str:
    """
    Send a message to the RAG chatbot and return the text reply.
    Falls back to a friendly error message if Ollama is unavailable.
    """
    try:
        chatbot = _get_chatbot()
        result = chatbot.consultar(message)
        return result['respuesta']
    except Exception as exc:
        logger.error('Chatbot error: %s', exc, exc_info=True)
        return (
            'Lo siento, el asistente no está disponible en este momento. '
            'Por favor contáctanos directamente por WhatsApp para atención inmediata.'
        )
