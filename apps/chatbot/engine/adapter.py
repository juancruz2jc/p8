# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/adapter.py
# -----------------------------------------------------------------------------
# Puente Django -> RAG (chatbot_p8/src/rag_pipeline.py). get_response()
# nunca lanza error: si Ollama falla devuelve MENSAJE_NO_DISPONIBLE.
# - Cambiar el texto de "asistente no disponible": MENSAJE_NO_DISPONIBLE.
# - Cambiar el largo de las respuestas: respuesta_rag.MAX_PALABRAS.
# - Modelo/URL de Ollama: LLM_LOCAL_MODELO / OLLAMA_BASE_URL en .env (los lee
#   chatbot_p8/src/rag_pipeline.py). El RAG usa SOLO el modelo local y SOLO
#   con LLM_PROVEEDOR=local (G26, 4d: con la nube nunca se pasa en silencio
#   a Ollama; sus documentos traen precios, así que no van a la nube). Con
#   nube o ninguno responde MENSAJE_NO_DISPONIBLE.
# - Si ya hay LLM_MAX_CONCURRENTES llamadas al modelo, responde MENSAJE_OCUPADO
#   sin hacer cola (llm_cliente.ranura_modelo).
# - `contexto=`: qué paso de la cotización ve el cliente (lo arma
#   conversation_manager._contexto_paso). Rangos "$X - $Y" del modelo se
#   reescriben "entre $X y $Y" (regex_validators.rangos_en_palabras).
# - Si el modelo respondió, marca el turno como "llm_local" (traza_turno.py).
# - get_response(..., segura=True): RUTA SEGURA de dudas abiertas
#   (engine/duda_segura.py: sin precios en el prompt y con validador). La usa
#   el router para toda pregunta escrita; el RAG de siempre queda para los
#   botones "Más información" y "¿Qué materiales necesito?".
# - G27 (B1/B2): el RAG consulta el cortacircuitos antes de llamar (abierto:
#   lo aprobado o el respaldo, sin esperar), le cuenta el resultado y nunca
#   hace esperar al cliente más que LLM_LOCAL_TIMEOUT (_consultar_con_plazo).
# - Pruebas: el RAG real (modelo de embeddings + ChromaDB) NUNCA se carga:
#   apps.py no lo precarga en pruebas y apps/core/rag_falso.py deja un RAG
#   falso por defecto (G27, A5: la batería se quedaba sin memoria).
# =============================================================================
import sys
import os
import logging
import threading
from django.conf import settings

from . import llm_cliente, traza_turno
from .respuesta_rag import acortar_respuesta, pide_detalle
from .rules.regex_validators import rangos_en_palabras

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

# Hay demasiadas consultas al modelo a la vez: respuesta de reglas, sin cola.
MENSAJE_OCUPADO = (
    'En este momento estoy atendiendo muchas consultas a la vez. Intenta de nuevo en un '
    'minuto o escríbenos por WhatsApp para atención inmediata.'
)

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


def get_response(message: str, hint_busqueda: str | None = None, contexto: str | None = None,
                 segura: bool = False, tema: set | None = None) -> str:
    """
    Send a message to the RAG chatbot and return the text reply.
    Falls back to a friendly error message if Ollama is unavailable.

    `hint_busqueda`: palabras clave opcionales (ver
    `apps.chatbot.engine.rules.servicios_catalogo.hint_busqueda_categoria`)
    para sesgar la búsqueda vectorial hacia la categoría del árbol que el
    usuario venía explorando antes de pasar a modo IA — nunca se le
    presenta al LLM como si fuera parte de la pregunta del usuario, ver
    `ChatbotRAG.consultar` en chatbot_p8/src/rag_pipeline.py.

    `contexto`: en qué punto de la cotización va el cliente y qué se le
    preguntó (ver router.py). El LLM lo recibe junto al mensaje para
    responder con sentido a "no es eso" o "solo quiero X"; la búsqueda de
    documentos sigue usando solo el mensaje del cliente.

    `segura=True`: ruta segura de dudas abiertas (engine/duda_segura.py):
    pasajes locales sin precios, generación por llm_cliente y validador. Si
    no hay modelo o la respuesta no pasa: el texto aprobado de la base de
    conocimiento (coincidencia fuerte) o el respaldo cálido (duda_segura.sin_modelo).

    `tema`: el tema de la conversación (validador_asesor.tema_de_sesion). Si
    la respuesta trae cifras que no salen del mensaje ni de lo consultado, o
    habla de otro tema, se usa la respuesta segura fija (validador_asesor.py).
    """
    if segura:
        from . import duda_segura
        return duda_segura.responder_o_respaldo(message, contexto=contexto, pistas=hint_busqueda or "", tema=tema)
    if llm_cliente.proveedor() != llm_cliente.PROVEEDOR_LOCAL:
        return MENSAJE_NO_DISPONIBLE
    from . import circuito_modelo, duda_segura
    if circuito_modelo.abierto() or traza_turno.es_motivo_respaldo(traza_turno.motivo_del_turno()):
        # G27 (B2): con el cortacircuitos abierto (o un modelo ya falló en el
        # turno) el RAG no se llama: lo aprobado o el respaldo, sin esperar.
        logger.info('llm tarea=rag proveedor=local motivo=circuito_abierto')
        return duda_segura.sin_modelo(message, motivo=llm_cliente.motivo_detallado(
            circuito_modelo.MOTIVO, llm_cliente.PROVEEDOR_LOCAL, 'rag'))
    with llm_cliente.ranura_modelo() as hay_ranura:
        if not hay_ranura:
            logger.info('llm tarea=rag proveedor=- motivo=ocupado')
            return MENSAJE_OCUPADO
        return _consultar_rag(message, hint_busqueda, contexto, tema)


def _consultar_con_plazo(chatbot, message: str, hint_busqueda: str | None, contexto: str | None) -> dict:
    """G27 (B1): la consulta al RAG con el plazo de un turno (LLM_LOCAL_TIMEOUT).
    Corre en un hilo; si no termina a tiempo, el cliente no la espera
    (PlazoVencido) y el hilo termina solo."""
    resultado: dict = {}

    def consultar():
        try:
            if contexto:
                resultado['datos'] = chatbot.consultar(message, hint_busqueda=hint_busqueda, contexto=contexto)
            else:
                resultado['datos'] = chatbot.consultar(message, hint_busqueda=hint_busqueda)
        except BaseException as exc:  # se relanza en el hilo del turno
            resultado['error'] = exc

    plazo = llm_cliente.plazo_turno_local()
    hilo = threading.Thread(target=consultar, daemon=True, name='rag_consulta')
    hilo.start()
    hilo.join(plazo)
    if hilo.is_alive():
        raise llm_cliente.PlazoVencido(f'plazo de {plazo} s vencido (rag)')
    if 'error' in resultado:
        raise resultado['error']
    return resultado['datos']


def _consultar_rag(message: str, hint_busqueda: str | None, contexto: str | None,
                   tema: set | None = None) -> str:
    from . import circuito_modelo
    try:
        chatbot = _get_chatbot()
        result = _consultar_con_plazo(chatbot, message, hint_busqueda, contexto)
        circuito_modelo.registrar(None, None)
        traza_turno.marcar(traza_turno.LLM_LOCAL)
        # Límite duro de extensión: el modelo no siempre respeta el del prompt.
        texto = acortar_respuesta(result['respuesta'], detallada=pide_detalle(message))
        from . import duda_segura, validador_asesor
        motivo = validador_asesor.motivo(texto, message, result.get('textos') or [], tema)
        if motivo:
            logger.info('rag respuesta descartada motivo=%s', motivo)
            return duda_segura.RESPUESTA_SEGURA
        # "$1.000.000 - $2.000.000" se leía como una resta: "entre ... y ...".
        return rangos_en_palabras(texto)
    except Exception as exc:
        # G27 (B2/B8): el fallo cuenta para el cortacircuitos y queda en la traza.
        motivo = llm_cliente._motivo_de_excepcion(exc)
        circuito_modelo.registrar(None, motivo)
        traza_turno.marcar_fallo(llm_cliente.motivo_detallado(motivo, llm_cliente.PROVEEDOR_LOCAL, 'rag'))
        logger.error('Chatbot error: %s', exc, exc_info=not isinstance(exc, llm_cliente.PlazoVencido))
        return MENSAJE_NO_DISPONIBLE
