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

import re

from . import adapter
from .rules.conversation_manager import ConversationManager, SesionChat
from .rules.nlp_engine import clasificar_intencion

_manager = ConversationManager()

HANDOFF_IA_REGEX = re.compile(
    r"\b(hablar con (el )?asistente( de)? ia|hablar con la ia|"
    r"ayuda (mas|más) avanzada|algo (mas|más) complejo|pregunta (mas|más) compleja)\b",
    re.IGNORECASE,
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
    sesion = _cargar_sesion_fsm(session)

    # 1) Entrevista o captura de contacto en curso: siempre reglas.
    if sesion.en_entrevista or sesion.en_contacto:
        resultado = _manager.procesar_mensaje(sesion, message)
        _guardar_sesion_fsm(session, sesion)
        session.mode = "intake"
        return {
            "reply": resultado["respuesta"],
            "mode": "intake",
            "ficha_proyecto": resultado.get("ficha_proyecto"),
        }

    intencion = clasificar_intencion(message)
    pide_ia_explicito = bool(HANDOFF_IA_REGEX.search(message))

    # 2) Intenciones de control / entrevista: siempre reglas.
    if intencion.nombre in ("vacio", "saludo", "despedida", "cancelar", "iniciar_entrevista"):
        resultado = _manager.procesar_mensaje(sesion, message)
        _guardar_sesion_fsm(session, sesion)
        session.mode = "intake"
        return {
            "reply": resultado["respuesta"],
            "mode": "intake",
            "ficha_proyecto": resultado.get("ficha_proyecto"),
        }

    # 3) FAQ / off-topic: reglas, pero solo si la sesión no está ya en
    #    modo IA y el usuario no pidió explícitamente hablar con la IA.
    if not pide_ia_explicito and session.mode != "ai" and intencion.nombre in ("faq", "off_topic"):
        resultado = _manager.procesar_mensaje(sesion, message)
        _guardar_sesion_fsm(session, sesion)
        return {
            "reply": resultado["respuesta"],
            "mode": "intake",
            "ficha_proyecto": None,
        }

    # 4) Escalamiento a IA: mensaje no reconocido por las reglas
    #    ("desconocido"), petición explícita, o la sesión ya venía en IA.
    session.mode = "ai"
    _guardar_sesion_fsm(session, sesion)
    reply = adapter.get_response(message)
    return {"reply": reply, "mode": "ai", "ficha_proyecto": None}
