# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/context_processors.py
# -----------------------------------------------------------------------------
# Pasa el mensaje de bienvenida del chatbot a las plantillas. El TEXTO se
# cambia en conversation_manager.MENSAJE_BIENVENIDA (única fuente).
# =============================================================================
from .engine.rules.conversation_manager import MENSAJE_BIENVENIDA


def chatbot_context(request):
    """Expone el copy del chatbot al frontend para que templates/js no
    mantengan su propia copia del mensaje de bienvenida (ver
    conversation_manager.MENSAJE_BIENVENIDA, la única fuente de verdad)."""
    return {
        'chatbot_welcome_message': MENSAJE_BIENVENIDA,
    }
