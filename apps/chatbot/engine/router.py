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
from .geocodificador import obtener_geocodificador
from .respuesta_rag import gancho_cotizar
from .rules import servicios_catalogo as catalogo
from .rules import ubicacion
from .rules.comprension_turno import ClienteOllamaTurno, ComprensionTurno
from .rules.idea_cliente import ClienteOllamaIdea
from .rules.conversation_manager import (
    SENTINEL_TEMA_NO, SENTINEL_TEMA_SI, ConversationManager, SesionChat,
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
    url_whatsapp=f"https://wa.me/{settings.WHATSAPP_NUMBER.replace('+', '').replace(' ', '')}",
    # Respaldo LLM de la comprensión del turno (cliente propio, timeout 25 s).
    comprension=ComprensionTurno(cliente_llm=ClienteOllamaTurno(base_url=settings.OLLAMA_BASE_URL)),
    # Geocodificación inversa solo desde el servidor (GEOCODER=nominatim|ninguno).
    geocodificador=obtener_geocodificador(),
    base_coordenadas=(settings.BASE_LAT, settings.BASE_LNG),
    # Relación con p8 (solicitud o cotización aprobada anterior), desde la base.
    consultar_relacion=lambda celular, correo: _relacion_previa(celular, correo),
    # "Contar mi idea": mismo modelo, num_ctx y timeout que la comprensión del turno.
    extractor_idea=ClienteOllamaIdea(base_url=settings.OLLAMA_BASE_URL),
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
OPCION_COTIZAR_DESDE_RAG = {"label": "Quiero cotizar", "value": "Quiero cotizar"}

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
    return sesion


def _guardar_sesion_fsm(session, sesion: SesionChat) -> None:
    # Calificación progresiva en cada turno (también si nunca hay solicitud):
    # el panel solo muestra cuántas sesiones hay por nivel.
    calificacion = _manager.actualizar_calificacion(sesion)
    if calificacion:
        session.puntaje = calificacion["puntaje"]
        session.nivel = calificacion["nivel"]
    session.intake_state = {campo: getattr(sesion, campo) for campo in _ESTADO_FIELDS}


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
    nunca se cuenta a sí misma."""
    from django.db.models import Q

    from apps.portal.models import ProjectInquiry
    from apps.quotations.models import Quotation

    filtro = Q()
    if celular:
        filtro |= Q(cliente_telefono=celular)
    if correo:
        filtro |= Q(cliente_email__iexact=correo)
    if not filtro:
        return None
    anteriores = ProjectInquiry.objects.filter(filtro)
    if Quotation.objects.filter(apu__proyecto_inquiry__in=anteriores,
                                estado=Quotation.Estado.APROBADA).exists():
        return "cotizacion_aprobada"
    return "solicitud_anterior" if anteriores.exists() else None


def _recordar_tema(sesion: SesionChat, categoria: str) -> None:
    """Sobrescribe `tema_sesion` (el tema más reciente gana). Solo se llama
    cuando SÍ se detectó una categoría: un mensaje sin categoría nunca borra
    el tema — no significa que el usuario cambió de asunto."""
    sesion.tema_sesion = {"categoria": categoria, "turno": sesion.contador_turnos}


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
    tema = (sesion.tema_sesion or {}).get("categoria")
    return bool(
        tema
        and catalogo.categoria_valida(tema)
        and not sesion.finalizada
        and tema != sesion.arbol_categoria
        and catalogo.detectar_categoria_en_texto(message) is None
    )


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
        "selector": _manager.selector_estado_actual(sesion),
    }


def handle_message(session, message: str) -> dict:
    """
    Punto de entrada del router. Muta `session.mode` / `session.intake_state`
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

    # 0) Respuesta a la confirmación "¿Es sobre <tema>?" (botones "Sí,
    #    continuar" / "No, elegir otra"). Valores internos, solo pueden venir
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
        resultado = _manager.procesar_mensaje(sesion, message)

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
            pregunta_rag = (
                f'Dame información breve y útil sobre el servicio "{nombre_servicio}" '
                "(qué incluye, para qué sirve, o algún detalle relevante que no sea el "
                "precio). Responde en máximo 1 a 3 oraciones — quiero una aclaración "
                "rápida, no la explicación completa."
            )
            respuesta_rag = glosario.resaltar_terminos(
                adapter.get_response(pregunta_rag, hint_busqueda=hint)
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
            hint = catalogo.hint_busqueda_categoria(sesion.arbol_categoria)
            if ubicacion.menciona_fuera_de_colombia(resultado["pregunta_rag"]):
                respuesta_rag = ubicacion.MENSAJE_SOLO_COLOMBIA_INFO
            else:
                respuesta_rag = glosario.resaltar_terminos(
                    adapter.get_response(resultado["pregunta_rag"], hint_busqueda=hint)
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

    # 2) Intenciones de control / inicio o reanudación del árbol: siempre reglas.
    if intencion.nombre in ("vacio", "saludo", "despedida", "cancelar", "iniciar_entrevista"):
        if intencion.nombre == "iniciar_entrevista" and _debe_confirmar_tema(sesion, message):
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
        # Obras fuera de Colombia: respuesta fija, nunca del LLM (un asesor
        # RAG llegó a ofrecerlas "cobrando viáticos"; p8 no las toma).
        fuera_de_colombia = ubicacion.menciona_fuera_de_colombia(message)
        reply = (ubicacion.MENSAJE_SOLO_COLOMBIA_INFO if fuera_de_colombia
                 else adapter.get_response(message, hint_busqueda=hint_busqueda))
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
        categoria_del_mensaje = catalogo.detectar_categoria_en_texto(message)
        if categoria_del_mensaje is not None:
            _recordar_tema(sesion, categoria_del_mensaje)
            _guardar_sesion_fsm(session, sesion)
        if reply != adapter.MENSAJE_NO_DISPONIBLE and not fuera_de_colombia:
            # El gancho sale siempre hasta que exista perfil. Con perfil
            # respondido (Fase 3 iniciada) y nivel Curioso no se presiona:
            # sin gancho, solo queda el botón.
            nivel = (_manager.actualizar_calificacion(sesion) or {}).get("nivel")
            sin_gancho = bool(sesion.datos.get("perfil")) and nivel in NIVELES_SIN_GANCHO
            if not sin_gancho:
                categoria_gancho = categoria_del_mensaje or (sesion.tema_sesion or {}).get("categoria")
                reply += "\n\n" + gancho_cotizar(categoria_gancho, sesion.contador_turnos)
            options = [dict(OPCION_COTIZAR_DESDE_RAG)]
        resultado_router = {"reply": reply, "mode": "ai", "ficha_proyecto": None, "options": options}

    _log_turno(intencion_nombre, modo_previo, resultado_router["mode"])
    return resultado_router


def _log_turno(intencion_nombre: str, modo_previo: str, modo_resultante: str) -> None:
    logger.info(
        "chatbot turn: intencion=%s modo_previo=%s modo_resultante=%s transicion=%s",
        intencion_nombre, modo_previo, modo_resultante, modo_previo != modo_resultante,
    )
