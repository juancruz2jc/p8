# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/apps.py
# -----------------------------------------------------------------------------
# Arranque de la app chatbot: precarga el RAG al iniciar el servidor
# (CHATBOT_PRECARGAR=0 en .env lo evita, útil en pruebas).
# =============================================================================
import os
import threading
import logging
from django.apps import AppConfig

logger = logging.getLogger(__name__)


class ChatbotConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.chatbot'
    verbose_name = 'Chatbot IA'

    def ready(self):
        # ready() corre también en cada comando de gestión: los scripts de
        # operación/respaldo lo apagan para no cargar el modelo sin necesidad.
        if os.getenv('CHATBOT_PRECARGAR', '1') == '0':
            return
        # Pre-warm the RAG pipeline in a background thread so the first user
        # request doesn't block while loading the embedding model + ChromaDB.
        thread = threading.Thread(target=self._prewarm_chatbot, daemon=True)
        thread.start()

    @staticmethod
    def _prewarm_chatbot():
        try:
            from apps.chatbot.engine.adapter import _get_chatbot
            logger.info('Chatbot: pre-warming RAG pipeline...')
            _get_chatbot()
            logger.info('Chatbot: RAG pipeline ready.')
        except Exception as exc:
            logger.warning('Chatbot pre-warm failed (Ollama may be off): %s', exc)
