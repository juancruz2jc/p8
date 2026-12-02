# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/adapter.py
# -----------------------------------------------------------------------------
# Puente Django -> RAG (chatbot_p8/src/rag_pipeline.py). get_response()
# nunca lanza error: si Ollama falla devuelve MENSAJE_NO_DISPONIBLE.
# - Cambiar el texto de "asistente no disponible": MENSAJE_NO_DISPONIBLE.
# - Cambiar el largo de las respuestas: respuesta_rag.MAX_PALABRAS.
# - Cambiar modelo/URL de Ollama: chatbot_p8/src/rag_pipeline.py.
# =============================================================================
import sys
import os
import logging
import threading
from django.conf import settings

from .respuesta_rag import acortar_respuesta, pide_detalle

logger = logging.getLogger(__name__)

MENSAJE_NO_DISPONIBLE = (
    'Lo siento, el asistente no está disponible en este momento. '
    'Por favor contáctanos directamente por WhatsApp para atención inmediata.'
)

# chatbot_p8's pipeline prints Unicode symbols (✓, ✗) to stdout/stderr.
# On Windows, a redirected/non-UTF8 console defaults to cp1252 and raises
# UnicodeEncodeError on those prints, crashing initialization. Force UTF-8.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, 'reconfigure'):
        _stream.reconfigure(encoding='utf-8', errors='replace')

_chatbot_instance = None
_chatbot_lock = threading.Lock()


def _get_chatbot():
    """Lazy singleton — loads the RAG pipeline once, reuses it for all requests.

    `runserver` (y cualquier WSGI server con threading) atiende requests
    concurrentes en hilos separados: sin el lock, dos requests que llegan
    mientras `_chatbot_instance` sigue en None (la primera inicialización
    puede tardar varios segundos) pasaban el chequeo `is not None` a la
    vez y cada una construía su propio `ChatbotRAG()` — confirmado con una
    reproducción real (3 requests concurrentes en una sesión limpia
    generaron múltiples "Inicializando chatbot..." y una contención de
    varios minutos contra el modelo/GPU). El chequeo doble (antes y
    dentro del lock) evita adquirir el lock en el camino común, ya
    resuelto, sin perder la protección la primera vez."""
    global _chatbot_instance
    if _chatbot_instance is not None:
        return _chatbot_instance

    with _chatbot_lock:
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


def get_response(message: str, hint_busqueda: str | None = None) -> str:
    """
    Send a message to the RAG chatbot and return the text reply.
    Falls back to a friendly error message if Ollama is unavailable.

    `hint_busqueda`: palabras clave opcionales (ver
    `apps.chatbot.engine.rules.servicios_catalogo.hint_busqueda_categoria`)
    para sesgar la búsqueda vectorial hacia la categoría del árbol que el
    usuario venía explorando antes de pasar a modo IA — nunca se le
    presenta al LLM como si fuera parte de la pregunta del usuario, ver
    `ChatbotRAG.consultar` en chatbot_p8/src/rag_pipeline.py.
    """
    try:
        chatbot = _get_chatbot()
        result = chatbot.consultar(message, hint_busqueda=hint_busqueda)
        # Límite duro de extensión: el modelo no siempre respeta el del prompt.
        return acortar_respuesta(result['respuesta'], detallada=pide_detalle(message))
    except Exception as exc:
        logger.error('Chatbot error: %s', exc, exc_info=True)
        return MENSAJE_NO_DISPONIBLE
