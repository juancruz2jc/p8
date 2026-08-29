"""
router.py
=========
Decide, turno a turno, si un mensaje del widget lo responde el motor de
reglas (rápido, gratis, sin depender de Ollama) o el chatbot de IA (RAG),
y mantiene la sesión (`ChatSession.mode` / `ChatSession.intake_state`)
consistente entre requests.

Estrategia:
    1. Si la sesión está a mitad de la entrevista de perfil de proyecto o
       de la captura de contacto, el motor de reglas siempre responde
       (no tiene sentido que la IA improvise mientras se validan campos
       estructurados).
    2. Si no, se clasifica la intención con el motor de reglas (barato,
       sin red). Saludo, despedida, cancelación e inicio de entrevista se
       resuelven ahí mismo. Preguntas FAQ y off-topic también, mientras
       la sesión no esté ya escalada a IA.
    3. Cualquier mensaje que el motor de reglas no reconozca
       ("desconocido"), que pida explícitamente hablar con la IA, o que
       llegue cuando la sesión ya está en modo IA, se responde con el
       chatbot de IA. Desde ahí, el usuario puede volver a modo entrevista
       en cualquier momento con una frase como "quiero cotizar".
"""

import logging
import re

from . import adapter
from .rules.conversation_manager import ConversationManager, SesionChat
from .rules.nlp_engine import clasificar_intencion, normalizar

logger = logging.getLogger(__name__)

_manager = ConversationManager()

# Literal sin tilde: se evalúa contra `normalizar(message)`, igual que las
# demás intenciones de control en nlp_engine.py (ver ese módulo para el
# porqué: comparar contra texto crudo dejaba pasar variantes con tilde).
HANDOFF_IA_REGEX = re.compile(
    r"\b(hablar con (el )?asistente( de)? ia|hablar con la ia|"
    r"ayuda mas avanzada|algo mas complejo|pregunta mas compleja)\b"
)

_ESTADO_FIELDS = (
    "en_entrevista", "indice_campo", "en_contacto", "indice_contacto",
    "datos", "finalizada", "reintentos_campo_actual",
)


def _cargar_sesion_fsm(session) -> SesionChat:
    data = session.intake_state or {}
    sesion = SesionChat()
    sesion.en_entrevista = data.get("en_entrevista", False)
    sesion.indice_campo = data.get("indice_campo", 0)
    sesion.en_contacto = data.get("en_contacto", False)
    sesion.indice_contacto = data.get("indice_contacto", 0)
    sesion.datos = dict(data.get("datos") or {})
    sesion.finalizada = data.get("finalizada", False)
    sesion.reintentos_campo_actual = data.get("reintentos_campo_actual", 0)
    return sesion


def _guardar_sesion_fsm(session, sesion: SesionChat) -> None:
    session.intake_state = {campo: getattr(sesion, campo) for campo in _ESTADO_FIELDS}


def handle_message(session, message: str) -> dict:
    """
    Punto de entrada del router. Muta `session.mode` / `session.intake_state`
    en memoria (el llamador es responsable de guardar el modelo).

    Devuelve {"reply": str, "mode": "intake"|"ai", "ficha_proyecto": dict|None}
    """
    modo_previo = session.mode
    sesion = _cargar_sesion_fsm(session)

    # 1) Entrevista o captura de contacto en curso: siempre reglas. No hay
    #    clasificación de intención aquí a propósito: cualquier mensaje se
    #    trata como respuesta al campo actual (ver conversation_manager.py).
    if sesion.en_entrevista or sesion.en_contacto:
        intencion_nombre = "entrevista_en_curso"
        resultado = _manager.procesar_mensaje(sesion, message)
        _guardar_sesion_fsm(session, sesion)
        session.mode = "intake"
        resultado_router = {
            "reply": resultado["respuesta"],
            "mode": "intake",
            "ficha_proyecto": resultado.get("ficha_proyecto"),
        }
        _log_turno(intencion_nombre, modo_previo, resultado_router["mode"])
        return resultado_router

    intencion = clasificar_intencion(message)
    intencion_nombre = intencion.nombre
    pide_ia_explicito = bool(HANDOFF_IA_REGEX.search(normalizar(message)))

    # 2) Intenciones de control / entrevista: siempre reglas.
    if intencion.nombre in ("vacio", "saludo", "despedida", "cancelar", "iniciar_entrevista"):
        resultado = _manager.procesar_mensaje(sesion, message)
        _guardar_sesion_fsm(session, sesion)
        session.mode = "intake"
        resultado_router = {
            "reply": resultado["respuesta"],
            "mode": "intake",
            "ficha_proyecto": resultado.get("ficha_proyecto"),
        }

    # 3) FAQ / off-topic: reglas, pero solo si la sesión no está ya en
    #    modo IA y el usuario no pidió explícitamente hablar con la IA.
    elif not pide_ia_explicito and session.mode != "ai" and intencion.nombre in ("faq", "off_topic"):
        resultado = _manager.procesar_mensaje(sesion, message)
        _guardar_sesion_fsm(session, sesion)
        resultado_router = {
            "reply": resultado["respuesta"],
            "mode": "intake",
            "ficha_proyecto": None,
        }

    # 4) Escalamiento a IA: mensaje no reconocido por las reglas
    #    ("desconocido"), petición explícita, o la sesión ya venía en IA.
    else:
        session.mode = "ai"
        _guardar_sesion_fsm(session, sesion)
        reply = adapter.get_response(message)
        resultado_router = {"reply": reply, "mode": "ai", "ficha_proyecto": None}

    _log_turno(intencion_nombre, modo_previo, resultado_router["mode"])
    return resultado_router


def _log_turno(intencion_nombre: str, modo_previo: str, modo_resultante: str) -> None:
    logger.info(
        "chatbot turn: intencion=%s modo_previo=%s modo_resultante=%s transicion=%s",
        intencion_nombre, modo_previo, modo_resultante, modo_previo != modo_resultante,
    )
