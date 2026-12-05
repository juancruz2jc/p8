# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/router.py
# -----------------------------------------------------------------------------
# CEREBRO que decide quién responde cada mensaje: motor de REGLAS (menús,
# datos) o ASESOR IA (RAG). Orden: botón Seguir -> solicitud ya registrada ->
# confirmación de tema -> árbol/contacto en curso -> intenciones de control
# (saludo, cotizar...) -> FAQ -> asesor IA (con gancho comercial).
# - Campo nuevo en SesionChat: agrégalo a _ESTADO_FIELDS Y a
#   _cargar_sesion_fsm, o se pierde entre mensajes.
# - Cambiar el cierre comercial del asesor: respuesta_rag.gancho_cotizar o el
#   bloque "gancho" del paso 4 de handle_message.
# - Cambiar qué dispara la cotización: nlp_engine.INICIAR_INTERVIEW_REGEX.
# - "Necesito X" (sin preguntar) va directo a cotizar X: paso 1.7
#   (conversation_manager.cotizar_descripcion).
# - Lo que no es una opción del árbol llega como estado "pregunta_rag" con
#   "contexto_rag": se pasa al asesor como adapter.get_response(contexto=).
#   Igual en "Más información", "¿Qué materiales necesito?", preguntas de la
#   toma de datos y dudas tras registrar la solicitud (contexto de la
#   cotización: conversation_manager.contexto_conversacion).
# - Dónde quedó la conversación (ChatSession.ultimo_paso): _ultimo_paso,
#   llamado en _guardar_sesion_fsm. Paso nuevo: agrégalo ahí y su etiqueta
#   en apps/chatbot/conversaciones.py.
# - obtener_estado_actual (reabrir el widget) muestra los menús del árbol
#   paginados igual que en el turno (idea_primero.paginar, primera pantalla).
# Probar: python -m pytest apps/chatbot/test_routing_normalizacion.py
#         apps/chatbot/test_tema_sesion.py apps/chatbot/test_mejoras_conversacion.py
# =============================================================================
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
from typing import Optional

from django.conf import settings
from django.urls import reverse_lazy

from apps.agenda.disponibilidad import AgendaChatbot

from . import adapter
from . import glosario
from . import traza_turno
from .geocodificador import obtener_geocodificador
from .respuesta_rag import gancho_cotizar
from .rules import servicios_catalogo as catalogo
from .rules import ubicacion
from . import llm_cliente
from . import capa_intencion
from . import contacto_persona
from .rules.intencion_turno import es_pregunta, limpiar as limpiar_intencion
from .rules.comprension_turno import ClienteLLMTurno, ComprensionTurno, parece_pregunta
from .rules.idea_cliente import ClienteOllamaIdea
from .rules import regex_validators as rv
from .rules.conversation_manager import (
    ETIQUETA_SEGUIR_SOLICITUD, SENTINEL_SEGUIR_SOLICITUD, SENTINEL_TEMA_NO, SENTINEL_TEMA_SI,
    ConversationManager, SesionChat,
)
from .rules.nlp_engine import clasificar_intencion, normalizar

logger = logging.getLogger(__name__)

# La agenda real del panel (franjas de lunes libres) y los enlaces del paso
# de autorización de datos se inyectan aquí: el motor de reglas no depende
# de Django (ver ConversationManager.__init__). `reverse_lazy` porque este
# módulo se importa mientras se cargan las URLs.
_manager = ConversationManager(
    agenda=AgendaChatbot(),
    url_politica=reverse_lazy("privacy_policy"),
    # Solo con un número válido (contacto_persona.whatsapp_valido): vacío o de
    # relleno, el chat nunca muestra el enlace.
    url_whatsapp=(f"https://wa.me/{settings.WHATSAPP_NUMBER.replace('+', '').replace(' ', '')}"
                  if contacto_persona.whatsapp_valido() else None),
    # Respaldo LLM de la comprensión del turno (engine/llm_cliente.py: nube,
    # local o ninguno según LLM_PROVEEDOR).
    comprension=ComprensionTurno(cliente_llm=ClienteLLMTurno()),
    # Geocodificación inversa solo desde el servidor (GEOCODER=nominatim|ninguno).
    geocodificador=obtener_geocodificador(),
    base_coordenadas=(settings.BASE_LAT, settings.BASE_LNG),
    # Relación con p8 (solicitud o cotización aprobada anterior), desde la base.
    consultar_relacion=lambda celular, correo: _relacion_previa(celular, correo),
    # "Contar mi idea": solo el modelo local (ver ClienteOllamaIdea).
    extractor_idea=ClienteOllamaIdea(),
    # Aviso legal de la nube en la autorización de datos (LLM_PROVEEDOR=nube).
    procesa_en_nube=llm_cliente.usa_nube,
)

# Literal sin tilde: se evalúa contra `normalizar(message)`, igual que las
# demás intenciones de control en nlp_engine.py (ver ese módulo para el
# porqué: comparar contra texto crudo dejaba pasar variantes con tilde).
HANDOFF_IA_REGEX = re.compile(
    r"\b(hablar con (el )?asistente( de)? ia|hablar con la ia|"
    r"ayuda mas avanzada|algo mas complejo|pregunta mas compleja)\b"
)

# Botón que acompaña al gancho comercial de las respuestas del asesor RAG y
# de las FAQ (ver handle_message, pasos 3 y 4). Manda el mismo texto que
# escribiría el usuario ("Quiero cotizar"), así entra al árbol por la ruta
# normal de `iniciar_entrevista` (paso 2) sin lógica adicional: si venía
# explorando una categoría, retoma ahí; si no, arranca desde el menú.
# Etiqueta "Contar mi idea" (idea_primero.py); el valor sigue siendo "Quiero cotizar".
OPCION_COTIZAR_DESDE_RAG = {"label": "Contar mi idea", "value": "Quiero cotizar"}

# P4: en estos niveles el asesor no presiona (sin gancho comercial; el botón
# "Quiero cotizar" sigue disponible), PERO solo si la sesión ya respondió la
# pregunta de perfil (Fase 3 iniciada). Antes de eso el gancho sale siempre:
# sin perfil, el puntaje máximo posible es 23 y todos serían "Curioso".
NIVELES_SIN_GANCHO = {"Curioso"}

_ESTADO_FIELDS = (
    "en_arbol", "arbol_paso", "arbol_categoria", "arbol_grupo", "arbol_subgrupo",
    "arbol_candidatos", "arbol_resultado", "servicios_acumulados", "servicios_con_mas_info",
    "arbol_historial", "en_contacto", "indice_contacto", "datos",
    "finalizada", "reintentos_campo_actual",
    "tema_sesion", "contador_turnos", "confirmando_tema",
    "correccion", "municipio_candidatos",
    "en_resumen", "resumen_confirmado", "observacion_pendiente", "esperando_pregunta",
    "no_entendidos_llm_seguidos", "calificacion", "idea", "idea_aplicada",
    # Mejoras de conversación (dic-2026): ver SesionChat. Si agregas un campo
    # a SesionChat, agrégalo AQUÍ y en `_cargar_sesion_fsm` o no se guardará
    # entre mensajes.
    "necesidad", "perfil_inferido", "terminos_tecnicos", "fuera_de_tema", "conversacion_cerrada",
    "perfil_cliente",
    # Capa de intención (engine/capa_intencion.py).
    "capa",
    # Idea primero (engine/idea_primero.py).
    "pregunta_pendiente", "trabajos", "idea_texto",
)


def _cargar_sesion_fsm(session) -> SesionChat:
    data = session.intake_state or {}
    sesion = SesionChat()
    sesion.en_arbol = data.get("en_arbol", False)
    sesion.arbol_paso = data.get("arbol_paso", "categoria")
    sesion.arbol_categoria = data.get("arbol_categoria")
    sesion.arbol_grupo = data.get("arbol_grupo")
    sesion.arbol_subgrupo = data.get("arbol_subgrupo")
    sesion.arbol_candidatos = list(data.get("arbol_candidatos") or [])
    sesion.arbol_resultado = data.get("arbol_resultado")
    sesion.servicios_acumulados = list(data.get("servicios_acumulados") or [])
    sesion.servicios_con_mas_info = list(data.get("servicios_con_mas_info") or [])
    sesion.arbol_historial = list(data.get("arbol_historial") or [])
    sesion.en_contacto = data.get("en_contacto", False)
    sesion.indice_contacto = data.get("indice_contacto", 0)
    sesion.datos = dict(data.get("datos") or {})
    sesion.finalizada = data.get("finalizada", False)
    sesion.reintentos_campo_actual = data.get("reintentos_campo_actual", 0)
    sesion.tema_sesion = data.get("tema_sesion")
    sesion.contador_turnos = data.get("contador_turnos", 0)
    sesion.confirmando_tema = data.get("confirmando_tema", False)
    sesion.correccion = data.get("correccion")
    sesion.municipio_candidatos = list(data.get("municipio_candidatos") or [])
    sesion.en_resumen = data.get("en_resumen", False)
    sesion.resumen_confirmado = data.get("resumen_confirmado", False)
    sesion.observacion_pendiente = data.get("observacion_pendiente")
    sesion.esperando_pregunta = data.get("esperando_pregunta", False)
    sesion.no_entendidos_llm_seguidos = data.get("no_entendidos_llm_seguidos", 0)
    sesion.calificacion = data.get("calificacion")
    sesion.idea = data.get("idea")
    sesion.idea_aplicada = data.get("idea_aplicada")
    sesion.necesidad = data.get("necesidad")
    sesion.perfil_inferido = data.get("perfil_inferido")
    sesion.terminos_tecnicos = list(data.get("terminos_tecnicos") or [])
    sesion.fuera_de_tema = data.get("fuera_de_tema", 0)
    sesion.conversacion_cerrada = data.get("conversacion_cerrada", False)
    sesion.perfil_cliente = data.get("perfil_cliente")
    sesion.capa = dict(data.get("capa") or {})
    sesion.pregunta_pendiente = data.get("pregunta_pendiente")
    sesion.trabajos = list(data.get("trabajos") or [])
    sesion.idea_texto = list(data.get("idea_texto") or [])
    return sesion


def _guardar_sesion_fsm(session, sesion: SesionChat) -> None:
    # Calificación progresiva en cada turno (también si nunca hay solicitud):
    # el panel solo muestra cuántas sesiones hay por nivel.
    calificacion = _manager.actualizar_calificacion(sesion)
    if calificacion:
        session.puntaje = calificacion["puntaje"]
        session.nivel = calificacion["nivel"]
    session.intake_state = {campo: getattr(sesion, campo) for campo in _ESTADO_FIELDS}
    session.ultimo_paso = _ultimo_paso(session, sesion)


def _ultimo_paso(session, sesion: SesionChat) -> str:
    """Dónde quedó la conversación, solo con el estado del motor (sin LLM).
    Valores: solicitud_registrada, conversacion_cerrada, resumen,
    contacto_<campo>, arbol_<paso>, asesor_ia o inicio. Las etiquetas
    legibles del panel están en apps/chatbot/conversaciones.py."""
    if sesion.finalizada:
        return "solicitud_registrada"
    if sesion.conversacion_cerrada:
        return "conversacion_cerrada"
    if sesion.en_resumen:
        return "resumen"
    if sesion.en_contacto:
        campos = _manager._campos_contacto_efectivos(sesion)
        if 0 <= sesion.indice_contacto < len(campos):
            return f"contacto_{campos[sesion.indice_contacto][0]}"[:50]
        return "contacto"
    if sesion.en_arbol:
        return f"arbol_{sesion.arbol_paso or 'categoria'}"[:50]
    if session.mode == "ai":
        return "asesor_ia"
    return "inicio"


def recalificar_sin_franja(session) -> Optional[dict]:
    """Para views.py: la franja elegida se ocupó justo al crear la cita."""
    sesion = _cargar_sesion_fsm(session)
    calificacion = _manager.recalificar_sin_franja(sesion)
    if calificacion:
        _guardar_sesion_fsm(session, sesion)  # finalizada: no se vuelve a recalcular
    return calificacion


def _relacion_previa(celular: Optional[str], correo: Optional[str]) -> Optional[str]:
    """Relación con p8 por celular o correo. Se consulta ANTES de crear la
    solicitud actual (y la calificación no se recalcula después), así que
    nunca se cuenta a sí misma. La búsqueda del cliente vive en
    apps/chatbot/clientes.py (la misma que usa el panel)."""
    from apps.chatbot.clientes import relacion_previa

    return relacion_previa(celular, correo)


def _recordar_tema(sesion: SesionChat, categoria: str) -> None:
    """Sobrescribe `tema_sesion` (el tema más reciente gana). Solo se llama
    cuando SÍ se detectó una categoría: un mensaje sin categoría nunca borra
    el tema — no significa que el usuario cambió de asunto."""
    sesion.tema_sesion = {"categoria": categoria, "turno": sesion.contador_turnos}


def _tema(sesion: SesionChat) -> set:
    """Tema de la conversación para el validador del asesor (otro tema ->
    respuesta segura; ver engine/validador_asesor.py)."""
    from . import validador_asesor
    return validador_asesor.tema_de_sesion(sesion)


def _hint_de_recuperacion(sesion: SesionChat, message: str) -> Optional[str]:
    """Palabras clave que sesgan la búsqueda del RAG. Un tema explícito en el
    mensaje actual siempre gana sobre el recordado: en ese caso el hint es el
    de siempre (categoría del árbol, si la hay) y `tema_sesion` no interviene.
    Solo cuando el mensaje no trae categoría propia se usa `tema_sesion`, y
    después la categoría del árbol."""
    if catalogo.detectar_categoria_en_texto(message) is None and sesion.tema_sesion:
        hint = catalogo.hint_busqueda_categoria(sesion.tema_sesion.get("categoria"))
        if hint:
            return hint
    return catalogo.hint_busqueda_categoria(sesion.arbol_categoria)


def _debe_confirmar_tema(sesion: SesionChat, message: str) -> bool:
    """Intención de cotizar sin categoría en el mensaje + tema recordado que
    aún no es la categoría en curso del árbol -> preguntar antes de entrar.
    Si el usuario ya estaba en esa misma categoría del árbol, se reanuda
    directamente ("Retomamos donde quedamos")."""
    if sesion.finalizada or catalogo.detectar_categoria_en_texto(message) is not None:
        return False
    # El cliente ya contó QUÉ quiere (ver ConversationManager.recordar_necesidad):
    # se le pregunta si cotiza eso, salvo que tenga servicios ya elegidos.
    if _manager.necesidad_vigente(sesion) and not sesion.servicios_acumulados:
        return True
    tema = (sesion.tema_sesion or {}).get("categoria")
    return bool(
        tema
        and catalogo.categoria_valida(tema)
        and tema != sesion.arbol_categoria
    )


def obtener_estado_actual(session) -> dict:
    """Reconstrucción de solo lectura para `GET /chatbot/api/estado/`
    (ver views.ChatStateView): no avanza la conversación ni escribe nada,
    solo indica qué `options` deberían acompañar al último mensaje del bot
    si el widget se reabre ahora mismo. Cierra el hueco de persistencia que
    quedó pendiente del Paso 2 (los menús no sobrevivían a cerrar/reabrir
    el widget)."""
    from . import idea_primero
    sesion = _cargar_sesion_fsm(session)
    opciones = _manager.opciones_estado_actual(sesion)
    # Los menús del árbol se muestran igual que en el turno: máximo 6 por
    # pantalla (primera pantalla; la copia de `capa` no se guarda).
    opciones = idea_primero.paginar(sesion, {"options": opciones}, dict(sesion.capa or {})).get("options")
    return {
        "mode": session.mode,
        "options": opciones,
        "selector": _manager.selector_estado_actual(sesion),
    }


def handle_message(session, message: str) -> dict:
    """Punto de entrada: la capa de intención (engine/capa_intencion.py)
    atiende el texto libre y deja lo demás a `_procesar_turno`, la máquina de
    estados de siempre. Mismo contrato de respuesta que `_procesar_turno`."""
    return capa_intencion.atender(session, message, _procesar_turno)


def _procesar_turno(session, message: str) -> dict:
    """
    Máquina de estados (reglas) del router. Muta `session.mode` / `session.intake_state`
    en memoria (el llamador es responsable de guardar el modelo).

    Devuelve {"reply": str, "mode": "intake"|"ai", "ficha_proyecto": dict|None,
    "options": list[dict]|None}. La clave "options" solo viene poblada en
    pasos de menú del árbol de servicios; está ausente/None en cualquier
    otro turno, incluidas todas las respuestas del asesor RAG. La clave
    "selector" (menú desplegable de franjas de visita, ver
    `apps.agenda.disponibilidad.AgendaChatbot.selector`) solo viene en el
    paso de agendar la visita.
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
    sesion.contador_turnos += 1
    sesion.confirmando_tema = False  # se vuelve a activar solo si este turno la pregunta
    # Perfilamiento progresivo desde el primer mensaje (ya no se pregunta el
    # perfil): lo que el cliente dice de sí mismo, su vocabulario y si habla
    # fuera de tema. Solo alimenta la prioridad interna; el cliente no lo ve.
    en_flujo = sesion.en_arbol or sesion.en_contacto or sesion.finalizada
    _manager.analizar_mensaje_cliente(
        sesion, message, None if en_flujo or message.startswith("__") else clasificar_intencion(message).nombre
    )

    # Botón "Seguir con mi solicitud" (gancho del asesor cuando hay una
    # solicitud en pausa): retoma el árbol donde quedó.
    if message.strip() == SENTINEL_SEGUIR_SOLICITUD and not en_flujo:
        resultado = _manager.reanudar_o_iniciar_arbol(sesion)
        _guardar_sesion_fsm(session, sesion)
        session.mode = "intake"
        _log_turno("seguir_solicitud", modo_previo, "intake")
        return {"reply": resultado["respuesta"], "mode": "intake", "ficha_proyecto": None,
                "options": resultado.get("options"), "selector": resultado.get("selector")}

    # Solicitud ya registrada: dudas finales (costo total, materiales, lo
    # que sea) o despedida. Ver ConversationManager._responder_tras_solicitud.
    if sesion.finalizada:
        resultado = _manager.procesar_mensaje(sesion, message)
        reply = resultado["respuesta"]
        if resultado.get("estado") == "pregunta_rag":
            pregunta = resultado["pregunta_rag"]
            if ubicacion.menciona_fuera_de_colombia(pregunta):
                respuesta_rag = ubicacion.MENSAJE_SOLO_COLOMBIA_INFO
            else:
                categorias = [s.get("categoria") for s in sesion.servicios_acumulados if s.get("categoria")]
                hint = catalogo.hint_busqueda_categoria(categorias[0] if categorias else None)
                extra = {"contexto": resultado["contexto_rag"]} if resultado.get("contexto_rag") else {}
                respuesta_rag = glosario.resaltar_terminos(
                    adapter.get_response(pregunta, hint_busqueda=hint, segura=True, tema=_tema(sesion), **extra))
            reply = respuesta_rag + "\n\n" + reply
        _guardar_sesion_fsm(session, sesion)
        session.mode = "intake"
        _log_turno("tras_solicitud", modo_previo, "intake")
        return {"reply": reply, "mode": "intake", "ficha_proyecto": None,
                "options": resultado.get("options"), "selector": None}

    # 0) Respuesta a la confirmación "¿Es sobre <tema>?" (botones "Sí,
    #    es eso" / "No, quiero otro servicio"). Valores internos, solo pueden venir
    #    de un botón. Si la sesión ya está en el árbol o en contacto son un
    #    clic viejo y se ignoran (caen al árbol como "opción no reconocida").
    if (
        message.strip() in (SENTINEL_TEMA_SI, SENTINEL_TEMA_NO)
        and not (sesion.en_arbol or sesion.en_contacto or sesion.finalizada)
    ):
        resultado = _manager.responder_confirmacion_tema(sesion, message.strip())
        if sesion.arbol_categoria:
            _recordar_tema(sesion, sesion.arbol_categoria)
        _guardar_sesion_fsm(session, sesion)
        session.mode = "intake"
        resultado_router = {
            "reply": resultado["respuesta"], "mode": "intake",
            "ficha_proyecto": None, "options": resultado.get("options"),
        }
        _log_turno("confirmacion_tema", modo_previo, "intake")
        return resultado_router

    # 1) Árbol de servicios o captura de contacto en curso: siempre reglas.
    #    No hay clasificación de intención de alto nivel aquí a propósito:
    #    cualquier mensaje se trata como respuesta al paso actual del árbol
    #    o al campo actual de contacto (ver conversation_manager.py).
    if sesion.en_arbol or sesion.en_contacto:
        intencion_nombre = "arbol_en_curso"
        categoria_previa = sesion.arbol_categoria
        reintentos_previos = sesion.reintentos_campo_actual
        resultado = _manager.procesar_mensaje(sesion, message)
        if sesion.reintentos_campo_actual > reintentos_previos:
            # Un validador rechazó el dato (celular, correo, municipio...).
            traza_turno.marcar(traza_turno.VALIDADOR)

        if resultado.get("estado") == "mas_info_rag":
            # Selección de múltiples servicios, botón "Más información":
            # este turno SÍ necesita al asesor RAG, pero sin escalar la
            # sesión a modo IA ni perder el punto del árbol — se responde
            # con la aclaración del RAG pegada a la misma pregunta "¿más
            # información o seguimos?", todo en un solo turno (ver
            # ConversationManager._avanzar_arbol_mas_info /
            # .continuar_tras_mas_info). La instrucción de longitud (1-3
            # oraciones) va en la pregunta misma, no en el prompt de
            # sistema compartido por TODAS las respuestas del RAG — así no
            # afecta al resto de la conversación con el asesor.
            nombre_servicio = resultado.get("mas_info_nombre") or "este servicio"
            hint = catalogo.hint_busqueda_categoria(resultado.get("mas_info_categoria"))
            # "¿Qué materiales necesito?" trae su propia pregunta (mas_info_pregunta).
            # Sin medidas ni tamaños: "sirve para una cocina de 8 a 12 m²"
            # confundía (las medidas son las del cliente, no las del catálogo).
            pregunta_rag = resultado.get("mas_info_pregunta") or (
                f'Dame información breve y útil sobre el servicio "{nombre_servicio}": '
                "qué trabajos PUEDE incluir y para qué sirve, sin el precio y sin "
                "mencionar medidas ni tamaños del espacio. Responde en máximo 1 a 3 "
                "oraciones — quiero una aclaración rápida, no la explicación completa."
            )
            # Con el contexto de la cotización (servicios, medidas, quién pone
            # los materiales) para que no se contradiga con lo ya conversado.
            extra = {"contexto": resultado["contexto_rag"]} if resultado.get("contexto_rag") else {}
            respuesta_rag = glosario.resaltar_terminos(
                adapter.get_response(pregunta_rag, hint_busqueda=hint, tema=_tema(sesion), **extra)
            )
            continuacion = _manager.continuar_tras_mas_info(sesion)
            _guardar_sesion_fsm(session, sesion)
            session.mode = "intake"
            resultado_router = {
                "reply": respuesta_rag + "\n\n" + continuacion["respuesta"],
                "mode": "intake",
                "ficha_proyecto": None,
                "options": continuacion.get("options"),
            }
            _log_turno(intencion_nombre, modo_previo, "intake")
            return resultado_router

        if resultado.get("estado") == "pregunta_rag":
            # Pregunta a mitad del árbol o de Fase 3 (ver comprension_turno):
            # responde el asesor RAG (con su verificador de precios) y se
            # repite la pregunta pendiente, sin cambiar de modo ni de paso.
            # También lo que el cliente ESCRIBIÓ y no era una opción ("no es
            # eso", "solo necesito los materiales de la cocina"): responde el
            # modelo con `contexto_rag` (qué se le preguntó y qué opciones vio).
            hint = catalogo.hint_busqueda_categoria(sesion.arbol_categoria)
            if ubicacion.menciona_fuera_de_colombia(resultado["pregunta_rag"]):
                respuesta_rag = ubicacion.MENSAJE_SOLO_COLOMBIA_INFO
            else:
                extra = {"contexto": resultado["contexto_rag"]} if resultado.get("contexto_rag") else {}
                # Texto libre del cliente: ruta segura (sin precios en el
                # prompt y con validador; ver engine/duda_segura.py).
                respuesta_rag = glosario.resaltar_terminos(
                    adapter.get_response(resultado["pregunta_rag"], hint_busqueda=hint, segura=True,
                                         tema=_tema(sesion), **extra)
                )
            _guardar_sesion_fsm(session, sesion)
            session.mode = "intake"
            _log_turno("pregunta_en_flujo", modo_previo, "intake")
            return {
                "reply": respuesta_rag + "\n\n" + resultado["respuesta"],
                "mode": "intake", "ficha_proyecto": None,
                "options": resultado.get("options"), "selector": resultado.get("selector"),
            }

        # Elegir una categoría en el árbol es la señal de tema más fuerte: se
        # recuerda igual que una mención al asesor, para que el hint y la
        # confirmación de tema no se queden con un tema anterior más viejo.
        if sesion.arbol_categoria and sesion.arbol_categoria != categoria_previa:
            _recordar_tema(sesion, sesion.arbol_categoria)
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
            "selector": resultado.get("selector"),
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
            "selector": resultado.get("selector"),
        }
        _log_turno("recuperacion_continuidad_arbol", modo_previo, "intake")
        return resultado_router

    intencion = clasificar_intencion(message)
    intencion_nombre = intencion.nombre
    pide_ia_explicito = bool(HANDOFF_IA_REGEX.search(normalizar(message)))

    # 1.7) El cliente dice QUÉ necesita, sin preguntar ("Necesito una reja en
    #      hierro de 12 metros", "solo quiero construir el segundo piso"): se
    #      cotiza eso directo (servicio del catálogo o trabajo especial) en
    #      vez de mostrarle el menú de categorías. Una PREGUNTA ("¿cuánto
    #      cuesta...?") la sigue respondiendo el asesor (paso 4).
    descripcion = None
    if (intencion.nombre in ("iniciar_entrevista", "desconocido", "faq") and not pide_ia_explicito
            # es_pregunta: también "qué necesito para pintar una reja" (antes se
            # ofrecía como trabajo especial llamado "Qué necesito para...").
            and not message.startswith("__") and not es_pregunta(message)):
        descripcion = _manager.cotizar_descripcion(sesion, message)
    if descripcion is not None:
        _guardar_sesion_fsm(session, sesion)
        session.mode = "intake"
        _log_turno("descripcion_directa", modo_previo, "intake")
        return {"reply": descripcion["respuesta"], "mode": "intake", "ficha_proyecto": None,
                "options": descripcion.get("options"), "selector": descripcion.get("selector")}

    # 2) Intenciones de control / inicio o reanudación del árbol: siempre reglas.
    if intencion.nombre in ("vacio", "saludo", "despedida", "cancelar", "iniciar_entrevista"):
        if (intencion.nombre == "iniciar_entrevista" and sesion.servicios_acumulados
                and _manager.hay_solicitud_en_pausa(sesion)):
            # Ya tenía servicios elegidos: se retoma, sin preguntar el tema
            # (antes "Sí, continuar" reiniciaba el árbol y se perdían).
            resultado = _manager.reanudar_o_iniciar_arbol(sesion)
        elif intencion.nombre == "iniciar_entrevista" and _debe_confirmar_tema(sesion, message):
            resultado = _manager.confirmar_tema(sesion)
        else:
            resultado = _manager.procesar_mensaje(sesion, message)
        _guardar_sesion_fsm(session, sesion)
        session.mode = "intake"
        resultado_router = {
            "reply": resultado["respuesta"],
            "mode": "intake",
            "ficha_proyecto": resultado.get("ficha_proyecto"),
            "options": resultado.get("options"),
            "selector": resultado.get("selector"),
        }

    # 3) FAQ / off-topic: reglas, pero solo si la sesión no está ya en
    #    modo IA y el usuario no pidió explícitamente hablar con la IA.
    elif not pide_ia_explicito and session.mode != "ai" and intencion.nombre in ("faq", "off_topic"):
        resultado = _manager.procesar_mensaje(sesion, message)
        # Una FAQ que menciona una categoría real (ej. "¿qué material usan
        # para el cielo raso?") establece el tema igual que una pregunta al
        # asesor RAG: es un turno informativo sobre ese tema, y si no se
        # recordara, "quiero cotizarlo" justo después no tendría a qué
        # referirse. (Sin esto, las preguntas cubiertas por FAQ de reglas
        # —cielo raso, estuco, etc.— nunca llegan al RAG ni dejan tema.)
        if intencion.nombre == "faq":
            categoria_faq = catalogo.detectar_categoria_en_texto(message)
            if categoria_faq is not None:
                _recordar_tema(sesion, categoria_faq)
            _manager.recordar_necesidad(sesion, message)
        _guardar_sesion_fsm(session, sesion)
        resultado_router = {
            "reply": resultado["respuesta"],
            "mode": "intake",
            "ficha_proyecto": None,
            # La FAQ ya cierra invitando a cotizar; el botón lo deja a un toque.
            "options": [dict(OPCION_COTIZAR_DESDE_RAG)] if intencion.nombre == "faq" else None,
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
        hint_busqueda = _hint_de_recuperacion(sesion, message)
        # Proyecto especial ("¿qué me ofrecen para el segundo piso?"): el
        # asesor recibe qué es y por qué no tiene precio de lista, y el tema
        # es su categoría ("segundo PISO" no es pisos y pintura).
        especial = _manager.proyecto_especial(message)
        contexto_rag = None
        if especial:
            hint_busqueda = catalogo.hint_busqueda_categoria(especial["categoria"]) or hint_busqueda
            contexto_rag = (f"El cliente pregunta por: {especial['nombre']}. {especial['explicacion']} "
                            "p8 sí lo hace, como trabajo especial que se cotiza tras la visita técnica gratuita. "
                            "Explícale en pocas palabras qué incluye ese trabajo.")
        # Obras fuera de Colombia: respuesta fija, nunca del LLM (un asesor
        # RAG llegó a ofrecerlas "cobrando viáticos"; p8 no las toma).
        fuera_de_colombia = ubicacion.menciona_fuera_de_colombia(message)
        # Lo que el cliente cuenta que quiere hacer ("cuánto me cuesta un
        # techo de 3 por 4") se recuerda para cotizarlo después sin menús.
        necesidad = _manager.recordar_necesidad(sesion, message)
        # "¿Cuánto me saldría todo?" con una solicitud en pausa: los números
        # del sistema, no del LLM.
        costo_de_la_solicitud = (
            not fuera_de_colombia and sesion.servicios_acumulados
            and rv.es_pregunta_costo(message) and _manager._es_pregunta_general(message)
        )
        if fuera_de_colombia:
            reply = ubicacion.MENSAJE_SOLO_COLOMBIA_INFO
        elif costo_de_la_solicitud:
            reply = _manager.texto_costo_solicitud(sesion)
        elif contexto_rag:
            reply = adapter.get_response(message, hint_busqueda=hint_busqueda, contexto=contexto_rag, segura=True,
                                         tema=_tema(sesion))
        else:
            reply = adapter.get_response(message, hint_busqueda=hint_busqueda, segura=True, tema=_tema(sesion))
        # Fase 2 del glosario educativo: el texto del RAG es de un LLM, así
        # que `resaltar_terminos` lo escapa como HTML antes de envolver
        # cualquier término reconocido — ver `glosario.py` para el porqué.
        reply = glosario.resaltar_terminos(reply)
        # Toda respuesta suelta del asesor cierra con un gancho comercial y
        # el botón "Quiero cotizar": informar sin invitar a cotizar no le
        # sirve a p8. El gancho es del sistema, no del LLM (ver
        # respuesta_rag.py), y se adapta al tema si el mensaje (o la
        # conversación) trae una categoría real. Se omite solo cuando el
        # asesor no está disponible: ahí el mensaje ya remite a WhatsApp.
        options = None
        categoria_del_mensaje = (especial["categoria"] if especial
                                 else catalogo.detectar_categoria_en_texto(message))
        if categoria_del_mensaje is not None:
            _recordar_tema(sesion, categoria_del_mensaje)
            _guardar_sesion_fsm(session, sesion)
        if reply != adapter.MENSAJE_NO_DISPONIBLE and not fuera_de_colombia:
            # Con servicios ya elegidos se ofrece seguir; si solo iba
            # explorando una categoría y ahora contó una obra concreta, se le
            # ofrece cotizar ESA obra (rama de abajo).
            if _manager.hay_solicitud_en_pausa(sesion) and (sesion.servicios_acumulados or not necesidad):
                # Ya eligió un servicio (o va por una categoría) y vino a
                # preguntar: no se le vuelve a vender "¿quieres saber cuánto
                # te costaría...?", se le ofrece seguir donde iba.
                nombre = _manager.nombre_solicitud_en_pausa(sesion)
                de_que = f" de *{nombre}*" if nombre else ""
                reply += (f"\n\nCuando quieras, seguimos con tu solicitud{de_que} justo donde la dejamos: "
                          f"toca *{ETIQUETA_SEGUIR_SOLICITUD}*.")
                options = [{"label": ETIQUETA_SEGUIR_SOLICITUD, "value": SENTINEL_SEGUIR_SOLICITUD}]
            else:
                # Sin gancho para quien dijo que solo está explorando, o para
                # un "Curioso" que ya llegó a la Fase 3 (antes de eso el
                # puntaje máximo posible es bajo y todos serían "Curioso").
                nivel = (_manager.actualizar_calificacion(sesion) or {}).get("nivel")
                perfil = (sesion.perfil_inferido or {}).get("valor") or sesion.datos.get("perfil")
                fase3_iniciada = bool(sesion.datos.get("autorizacion_datos_fecha") or sesion.datos.get("perfil"))
                sin_gancho = (perfil == "explorando" or (fase3_iniciada and nivel in NIVELES_SIN_GANCHO)
                              # Tras una molestia no se vende nada (capa_intencion).
                              or capa_intencion.molestia_reciente(sesion))
                if necesidad and not sin_gancho:
                    reply += "\n\n" + _manager.texto_gancho_necesidad(necesidad)
                elif not sin_gancho:
                    # El cierre nombra solo el tema de ESTE mensaje; sin tema propio va
                    # el cierre general (antes se usaba el tema de la sesión y salía
                    # "pisos, paredes o pintura" cuando el cliente preguntaba por un techo).
                    # Excepción: un seguimiento explícito ("¿y cuánto cuestan dos
                    # manos?") sigue hablando del tema recordado.
                    categoria_gancho = categoria_del_mensaje
                    if categoria_gancho is None and re.match(r"y\b", limpiar_intencion(message)):
                        categoria_gancho = (sesion.tema_sesion or {}).get("categoria")
                    reply += "\n\n" + gancho_cotizar(categoria_gancho, sesion.contador_turnos)
                options = [dict(OPCION_COTIZAR_DESDE_RAG)]
        # Guardado final: `recordar_necesidad` y el perfilamiento cambiaron la
        # sesión después del guardado del inicio de este paso.
        _guardar_sesion_fsm(session, sesion)
        resultado_router = {"reply": reply, "mode": "ai", "ficha_proyecto": None, "options": options}

    _log_turno(intencion_nombre, modo_previo, resultado_router["mode"])
    return resultado_router


def _log_turno(intencion_nombre: str, modo_previo: str, modo_resultante: str) -> None:
    logger.info(
        "chatbot turn: intencion=%s modo_previo=%s modo_resultante=%s transicion=%s",
        intencion_nombre, modo_previo, modo_resultante, modo_previo != modo_resultante,
    )
