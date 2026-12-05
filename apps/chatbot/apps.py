# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/apps.py
# -----------------------------------------------------------------------------
# Arranque de la app chatbot: precarga el RAG al iniciar el servidor
# (CHATBOT_PRECARGAR=0 en .env lo evita, útil en pruebas).
# Dic-2026 (Parte 7b): con LLM_PROVEEDOR=local también precalienta el modelo
# local en OTRO hilo (CHATBOT_PRECALENTAR_LOCAL), sin bloquear el arranque ni
# las respuestas; mientras tanto, la primera llamada usa el plazo en frío.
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
        from . import checks  # noqa: F401  (registra la revisión de WHATSAPP_NUMBER)
        # ready() corre también en cada comando de gestión: los scripts de
        # operación/respaldo lo apagan para no cargar el modelo sin necesidad.
        if os.getenv('CHATBOT_PRECARGAR', '1') == '0':
            return
        # Pre-warm the RAG pipeline in a background thread so the first user
        # request doesn't block while loading the embedding model + ChromaDB.
        # Un solo hilo: primero el modelo local (arranque en frío, G25), luego
        # el RAG.
        thread = threading.Thread(target=self._precargar, daemon=True)
        thread.start()

    @classmethod
    def _precargar(cls):
        cls._precalentar_local()
        cls._prewarm_chatbot()

    @staticmethod
    def _precalentar_local():
        try:
            from apps.chatbot.engine import entendimiento_modelo
            # Solo LLM_PROVEEDOR=local y nunca en las pruebas (debe_precalentar).
            if not entendimiento_modelo.debe_precalentar():
                return
            entendimiento_modelo.precalentar_local()
        except Exception as exc:  # nunca rompe el arranque
            logger.warning('Chatbot: precalentar modelo local falló: %s', exc)

    @staticmethod
    def _prewarm_chatbot():
        try:
            from apps.chatbot.engine.adapter import _get_chatbot
            logger.info('Chatbot: pre-warming RAG pipeline...')
            _get_chatbot()
            logger.info('Chatbot: RAG pipeline ready.')
        except Exception as exc:
            logger.warning('Chatbot pre-warm failed (Ollama may be off): %s', exc)
