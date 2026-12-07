# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/context_processors.py
# -----------------------------------------------------------------------------
# Pasa el mensaje de bienvenida del chatbot a las plantillas. El TEXTO se
# cambia en conversation_manager.MENSAJE_BIENVENIDA (única fuente).
# Aviso de la nube (solo con LLM_PROVEEDOR=nube): AVISO_NUBE_WIDGET, que es
# la MISMA constante del texto de autorización
# (conversation_manager.AVISO_NUBE_AUTORIZACION). Se muestra arriba del chat
# en máximo 2 líneas, con el enlace a la Política de privacidad y un botón
# para cerrarlo (recordado en sessionStorage); el enlace «Aviso de
# privacidad» del pie lo vuelve a mostrar. Con proveedor local o ninguno no
# se muestra (el proveedor local nunca envía nada a la nube).
# También pasa SENTINEL_CAPA_PERSONA para el enlace «Hablar con una persona».
# N18: chatbot_modelo_local (LLM_PROVEEDOR=local) para el aviso de espera del
# widget a los 20 s (static/js/chat.js).
# =============================================================================
from .engine import llm_cliente
from .engine.capa_intencion import SENTINEL_CAPA_PERSONA
from .engine.rules.conversation_manager import AVISO_NUBE_AUTORIZACION, MENSAJE_BIENVENIDA

AVISO_NUBE_WIDGET = AVISO_NUBE_AUTORIZACION


def chatbot_context(request):
    """Expone el copy del chatbot al frontend para que templates/js no
    mantengan su propia copia del mensaje de bienvenida (ver
    conversation_manager.MENSAJE_BIENVENIDA, la única fuente de verdad)."""
    return {
        'chatbot_welcome_message': MENSAJE_BIENVENIDA,
        'chatbot_aviso_nube': AVISO_NUBE_WIDGET if llm_cliente.usa_nube() else '',
        'chatbot_sentinel_persona': SENTINEL_CAPA_PERSONA,
        'chatbot_modelo_local': llm_cliente.proveedor_configurado() == llm_cliente.PROVEEDOR_LOCAL,
    }
