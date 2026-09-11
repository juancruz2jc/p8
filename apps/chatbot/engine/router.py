"""
router.py
=========
Decide, turno a turno, si un mensaje del widget lo responde el motor de
reglas (rápido, gratis, sin depender de Ollama) o el chatbot de IA (RAG),
y mantiene la sesión (`ChatSession.mode` / `ChatSession.intake_state`)
consistente entre requests.

Estrategia:
    1. Si la sesión está a mitad del árbol de servicios (Fase 1/2) o de la
       captura de contacto (Fase 3), el motor de reglas siempre responde
       (no tiene sentido que la IA improvise mientras se navega un menú o
       se validan campos estructurados).
    2. Si no, se clasifica la intención con el motor de reglas (barato,
       sin red). Saludo, despedida, cancelación e inicio/reanudación del
       árbol se resuelven ahí mismo. Preguntas FAQ y off-topic también,
       mientras la sesión no esté ya escalada a IA.
    3. Cualquier mensaje que el motor de reglas no reconozca
       ("desconocido"), que pida explícitamente hablar con la IA, o que
       llegue cuando la sesión ya está en modo IA, se responde con el
       chatbot de IA. Desde ahí, el usuario puede volver al árbol en
       cualquier momento con una frase como "quiero cotizar" — se retoma
       exactamente donde había quedado (ver
       `ConversationManager.reanudar_o_iniciar_arbol`).
"""

import logging
import re

from django.conf import settings

from . import adapter
from .rules import servicios_catalogo as catalogo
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
    "en_arbol", "arbol_paso", "arbol_categoria", "arbol_grupo",
    "arbol_candidatos", "arbol_resultado",
    "en_contacto", "indice_contacto", "datos",
    "finalizada", "reintentos_campo_actual",
)


def _cargar_sesion_fsm(session) -> SesionChat:
    data = session.intake_state or {}
    sesion = SesionChat()
    sesion.en_arbol = data.get("en_arbol", False)
    sesion.arbol_paso = data.get("arbol_paso", "categoria")
    sesion.arbol_categoria = data.get("arbol_categoria")
    sesion.arbol_grupo = data.get("arbol_grupo")
    sesion.arbol_candidatos = list(data.get("arbol_candidatos") or [])
    sesion.arbol_resultado = data.get("arbol_resultado")
    sesion.en_contacto = data.get("en_contacto", False)
    sesion.indice_contacto = data.get("indice_contacto", 0)
    sesion.datos = dict(data.get("datos") or {})
    sesion.finalizada = data.get("finalizada", False)
    sesion.reintentos_campo_actual = data.get("reintentos_campo_actual", 0)
    return sesion


def _guardar_sesion_fsm(session, sesion: SesionChat) -> None:
    session.intake_state = {campo: getattr(sesion, campo) for campo in _ESTADO_FIELDS}


def obtener_estado_actual(session) -> dict:
    """Reconstrucción de solo lectura para `GET /chatbot/api/estado/`
    (ver views.ChatStateView): no avanza la conversación ni escribe nada,
    solo indica qué `options` deberían acompañar al último mensaje del bot
    si el widget se reabre ahora mismo. Cierra el hueco de persistencia que
    quedó pendiente del Paso 2 (los menús no sobrevivían a cerrar/reabrir
    el widget)."""
    sesion = _cargar_sesion_fsm(session)
    return {
        "mode": session.mode,
        "options": _manager.opciones_estado_actual(sesion),
    }


def handle_message(session, message: str) -> dict:
    """
    Punto de entrada del router. Muta `session.mode` / `session.intake_state`
    en memoria (el llamador es responsable de guardar el modelo).

    Devuelve {"reply": str, "mode": "intake"|"ai", "ficha_proyecto": dict|None,
    "options": list[dict]|None}. La clave "options" solo viene poblada en
    pasos de menú del árbol de servicios; está ausente/None en cualquier
    otro turno, incluidas todas las respuestas del asesor RAG.
    """
    # --- DEBUG TEMPORAL (Paso 2): menú de prueba del protocolo de
    # opciones/botones backend->frontend. Gateado por
    # settings.CHATBOT_TEST_MENU_ENABLED (False en producción).
    if getattr(settings, "CHATBOT_TEST_MENU_ENABLED", False) and normalizar(message) == "test menu":
        logger.debug("chatbot test menu triggered")
        return {
            "reply": "Menú de prueba — elige una opción o escribe lo que quieras:",
            "mode": session.mode,
            "ficha_proyecto": None,
            "options": [
                {"label": "Opción A", "value": "test_opcion_a"},
                {"label": "Opción B", "value": "test_opcion_b"},
                {"label": "No estoy seguro", "value": "test_no_seguro"},
            ],
        }

    modo_previo = session.mode
    sesion = _cargar_sesion_fsm(session)

    # 1) Árbol de servicios o captura de contacto en curso: siempre reglas.
    #    No hay clasificación de intención de alto nivel aquí a propósito:
    #    cualquier mensaje se trata como respuesta al paso actual del árbol
    #    o al campo actual de contacto (ver conversation_manager.py).
    if sesion.en_arbol or sesion.en_contacto:
        intencion_nombre = "arbol_en_curso"
        resultado = _manager.procesar_mensaje(sesion, message)
        _guardar_sesion_fsm(session, sesion)
        # "ai_handoff" es la única señal con la que el árbol pide pasar a
        # modo IA (botón "Tengo una duda, hablar con el asesor") sin perder
        # el punto donde iba — el resto de estados del árbol/contacto viajan
        # siempre como intake.
        modo_resultante = "ai" if resultado.get("estado") == "ai_handoff" else "intake"
        session.mode = modo_resultante
        resultado_router = {
            "reply": resultado["respuesta"],
            "mode": modo_resultante,
            "ficha_proyecto": resultado.get("ficha_proyecto"),
            "options": resultado.get("options"),
        }
        _log_turno(intencion_nombre, modo_previo, resultado_router["mode"])
        return resultado_router

    # 1.5) Red de seguridad ante pérdida de continuidad de sesión: si el
    #      mensaje es exactamente el id de una categoría del árbol (algo que
    #      solo puede venir de tocar un botón, nunca de texto libre humano)
    #      pero `sesion.en_arbol` es False, es que el estado de la sesión no
    #      llegó hasta acá (ej. `session_id` no resolvió y el backend creó
    #      una sesión nueva en blanco — ver `views._get_or_create_session`).
    #      Sin esto, ese click cae en "desconocido" y escala a la IA real,
    #      que puede colgarse minutos si Ollama no responde, en vez de
    #      simplemente arrancar el árbol en esa categoría.
    if _manager.es_token_de_arbol(message):
        resultado = _manager.recuperar_token_arbol(sesion, message.strip())
        _guardar_sesion_fsm(session, sesion)
        session.mode = "intake"
        resultado_router = {
            "reply": resultado["respuesta"],
            "mode": "intake",
            "ficha_proyecto": resultado.get("ficha_proyecto"),
            "options": resultado.get("options"),
        }
        _log_turno("recuperacion_continuidad_arbol", modo_previo, "intake")
        return resultado_router

    intencion = clasificar_intencion(message)
    intencion_nombre = intencion.nombre
    pide_ia_explicito = bool(HANDOFF_IA_REGEX.search(normalizar(message)))

    # 2) Intenciones de control / inicio o reanudación del árbol: siempre reglas.
    if intencion.nombre in ("vacio", "saludo", "despedida", "cancelar", "iniciar_entrevista"):
        resultado = _manager.procesar_mensaje(sesion, message)
        _guardar_sesion_fsm(session, sesion)
        session.mode = "intake"
        resultado_router = {
            "reply": resultado["respuesta"],
            "mode": "intake",
            "ficha_proyecto": resultado.get("ficha_proyecto"),
            "options": resultado.get("options"),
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
            "options": None,
        }

    # 4) Escalamiento a IA: mensaje no reconocido por las reglas
    #    ("desconocido"), petición explícita, o la sesión ya venía en IA.
    else:
        session.mode = "ai"
        _guardar_sesion_fsm(session, sesion)
        # Addendum: si el usuario venía explorando una categoría del árbol
        # antes de pasar a modo IA (`sesion.arbol_categoria`, el mismo dato
        # de estado del árbol — no se duplica en otro lado), se le pasa al
        # RAG como sesgo de búsqueda mientras la sesión siga en modo IA sin
        # volver al árbol. No es "para siempre": en cuanto el usuario elige
        # otra categoría (o cancela/reinicia), `arbol_categoria` cambia y
        # el hint cambia con él; y si la pregunta del usuario ya es
        # específica de otro tema, el propio retriever la prioriza sobre
        # el hint (ver `_recuperar_documentos` en rag_pipeline.py).
        hint_busqueda = catalogo.hint_busqueda_categoria(sesion.arbol_categoria)
        reply = adapter.get_response(message, hint_busqueda=hint_busqueda)
        resultado_router = {"reply": reply, "mode": "ai", "ficha_proyecto": None, "options": None}

    _log_turno(intencion_nombre, modo_previo, resultado_router["mode"])
    return resultado_router


def _log_turno(intencion_nombre: str, modo_previo: str, modo_resultante: str) -> None:
    logger.info(
        "chatbot turn: intencion=%s modo_previo=%s modo_resultante=%s transicion=%s",
        intencion_nombre, modo_previo, modo_resultante, modo_previo != modo_resultante,
    )
