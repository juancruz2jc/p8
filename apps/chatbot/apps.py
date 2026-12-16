# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/apps.py
# -----------------------------------------------------------------------------
# Arranque de la app chatbot: precarga el RAG al iniciar el servidor
# (CHATBOT_PRECARGAR=0 en .env lo evita, útil en pruebas).
# Dic-2026 (Parte 7b): con LLM_PROVEEDOR=local también precalienta el modelo
# local en OTRO hilo (CHATBOT_PRECALENTAR_LOCAL), sin bloquear el arranque ni
# las respuestas; mientras tanto, la primera llamada usa el plazo en frío.
# G26 (4c, 4e): al arrancar el servidor, UNA línea con el proveedor efectivo,
# la URL base, los modelos y si hay clave (nunca la clave), con AVISOS EN
# MAYÚSCULAS si falta algo (linea_arranque). En producción (DEBUG=False) con
# LLM_PROVEEDOR=nube incompleto, el arranque se detiene (ImproperlyConfigured);
# `manage.py check` y `manage.py diagnostico_nube` sí corren para verlo.
# G27 (A3/A5): nunca precarga en las pruebas (EN_PRUEBAS) ni en el proceso
# vigilante del autorecargador de runserver (solo en el que atiende).
# =============================================================================
import os
import sys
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
        self._revisar_arranque()
        # ready() corre también en cada comando de gestión: los scripts de
        # operación/respaldo lo apagan para no cargar el modelo sin necesidad.
        if os.getenv('CHATBOT_PRECARGAR', '1') == '0':
            return
        from django.conf import settings
        if getattr(settings, 'EN_PRUEBAS', False):
            # G27 (A5): en las pruebas nunca se carga el RAG real (embeddings +
            # ChromaDB + torch en cada proceso: la batería se quedaba sin memoria).
            return
        if self._proceso_vigilante():
            # G27 (A3): el proceso que vigila los cambios de runserver no atiende
            # pedidos: precalentar ahí duplicaba la carga del modelo.
            return
        # Pre-warm the RAG pipeline in a background thread so the first user
        # request doesn't block while loading the embedding model + ChromaDB.
        # Un solo hilo: primero el modelo local (arranque en frío, G25), luego
        # el RAG.
        thread = threading.Thread(target=self._precargar, daemon=True)
        thread.start()

    @staticmethod
    def _proceso_vigilante() -> bool:
        """¿Es el proceso padre del autorecargador de runserver?"""
        comando = sys.argv[1] if len(sys.argv) > 1 else ''
        return (comando == 'runserver' and '--noreload' not in sys.argv
                and os.environ.get('RUN_MAIN') != 'true')

    @staticmethod
    def _revisar_arranque():
        from django.conf import settings
        if getattr(settings, 'EN_PRUEBAS', False):
            return
        comando = sys.argv[1] if len(sys.argv) > 1 else ''
        es_servidor = comando in ('runserver', 'runserver_plus') or 'gunicorn' in os.path.basename(sys.argv[0] or '')
        if es_servidor:
            logger.warning(linea_arranque())
        if not settings.DEBUG and comando not in ('check', 'diagnostico_nube', 'config_chatbot', 'help', ''):
            from django.core.exceptions import ImproperlyConfigured
            from .checks import errores_nube
            errores = errores_nube()
            if errores:
                raise ImproperlyConfigured('; '.join(e.msg for e in errores))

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


def linea_arranque() -> str:
    """G26 (4e): proveedor efectivo, URL base, modelos y si hay clave (nunca
    la clave), con AVISOS EN MAYÚSCULAS si falta algo."""
    from django.conf import settings
    from .engine import llm_cliente, presupuesto_nube
    proveedor = llm_cliente.proveedor()
    partes = [f"Chatbot: proveedor={proveedor}"]
    avisos = []
    if proveedor == llm_cliente.PROVEEDOR_NUBE:
        url = str(getattr(settings, 'LLM_NUBE_URL_BASE', '') or '')
        partes += [f"url_base={url or '-'}", f"modelos={','.join(presupuesto_nube.modelos()) or '-'}",
                   f"clave={'presente' if getattr(settings, 'LLM_NUBE_CLAVE', '') else 'AUSENTE'}"]
        avisos = [f"AVISO: FALTA {v}" for v in llm_cliente.faltantes_nube()]
        if avisos:
            avisos.append("AVISO: EL CHAT RESPONDERÁ SIN MODELO (RESPALDO); NO SE USA OLLAMA")
    elif proveedor == llm_cliente.PROVEEDOR_LOCAL:
        partes += [f"modelo_local={llm_cliente.modelo_local()}",
                   f"ollama={getattr(settings, 'OLLAMA_BASE_URL', '') or '-'}"]
    else:
        avisos = ["AVISO: SIN MODELO DE LENGUAJE (LLM_PROVEEDOR=ninguno)"]
    return " ".join(partes + avisos)
