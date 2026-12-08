# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/capa_intencion.py
# -----------------------------------------------------------------------------
# N18: un texto repetido ya no lleva «Te lo repito en corto:» (_variante) y,
# con un trabajo elegido, _aclarar no vuelve a preguntar cuál es.
# CAPA DE INTENCIÓN: va DELANTE de la máquina de estados (router._procesar_turno
# + conversation_manager.py) sin reemplazarla. En cada turno:
#   Modo conductor (conductor.activo(), docs/modo_conductor.md): antes de
#   todo, conductor.decidir; solo los botones, el pin, el dato del paso y la
#   lista cerrada siguen por lo de abajo.
#   0. Primero idea_primero.py (saludo fijo, pregunta abierta, FAQ aprobada,
#      la idea del cliente con el léxico y la pregunta pendiente). Lo que no
#      atiende sigue abajo como siempre. Al final, idea_primero.paginar deja
#      los menús del árbol en máximo 6 opciones por pantalla.
#   1. Si el mensaje es un botón (valor "__..." o valor exacto de una opción
#      visible) pasa directo a la máquina de estados. El modelo nunca se usa.
#   2. Si es texto libre, intencion_turno.py lo clasifica (reglas -> modelo
#      con validador -> "ambigua") y aquí se decide quién responde:
#        respuesta_al_paso / volver_o_corregir -> la máquina de estados
#          (si escribió una opción, se le pasa el VALOR de esa opción);
#        pregunta            -> ruta segura (duda_segura.py) + el mismo paso;
#        idea_proyecto       -> "Entendí esto: ... ¿es correcto?" o UNA
#                               pregunta de aclaración con atajos;
#        frustracion         -> se registra y se ayuda primero
#                               (ayuda_turno.responder_molestia), sin
#                               ofrecer una persona;
#        pedir_humano        -> contacto con una persona SIN cotización
#                               (contacto_persona.iniciar_persona);
#        fuera_de_catalogo   -> camino de "trabajo especial";
#        charla              -> frase breve + el mismo paso;
#        ambigua             -> pregunta de aclaración distinta cada vez.
#   3. Después de responder: contador anti-bucle por paso (capa["bucle"]),
#      nunca el mismo texto dos veces seguidas, "No reconocí esa opción" solo
#      si el texto parece un intento de elegir una opción, y la oferta de una
#      persona solo con la política de ayuda_turno (3 turnos sin avance, tope
#      por sesión, nunca si ya la pidió).
# - Antes de todo: un "sí"/"no" corto se resuelve contra la ÚLTIMA pregunta
#   del asistente (ayuda_turno.valor_si_no). Después de preguntas_turno va
#   ayuda_turno.atender (ayuda, "no me respondiste", despedida); en el paso de
#   dirección, idea_primero.idea_en_direccion (un trabajo no es la dirección).
# - NIVEL 1 (engine/meta_intencion.py), justo después del flujo 6C y antes
#   de cualquier manejador de paso: pedir una persona, queja, «no entiendo»
#   y cancelar se reconocen sin modelo. Luego la REPETICIÓN: si el cliente
#   repite casi el mismo mensaje en el mismo paso sin avanzar, ese mensaje
#   no vuelve al manejador del paso: va al modelo (si hay) o al respaldo
#   honesto, y a la segunda repetición se ofrece una persona.
# - A1: si el cliente ESCRIBE la etiqueta de una opción a la vista (la de
#   capa["mostradas"], sin importar mayúsculas, tildes ni signos), se trata
#   igual que el clic: se usa el valor de esa opción (opcion_escrita).
# - Reclamo a la empresa (engine/quejas.py, o la intención "reclamo" del
#   modelo): se abre el contacto con una persona sin cotización
#   (engine/contacto_persona.py, flujo 6C); mientras está activo, ese flujo
#   atiende el turno antes que todo lo demás.
# - El estado de la capa vive en SesionChat.capa (intake_state["capa"]).
# - Textos: EMPATIA_*, ACLARACIONES, ETIQUETA_PERSONA, ETIQUETA_SEGUIR_AQUI
#   (las ofertas de persona y las ayudas están en ayuda_turno.py).
# - El modelo nunca decide el paso siguiente: solo etiqueta el mensaje.
# - Antes de idea_primero va preguntas_turno.atender (precio, "¿por qué
#   este dato?"); al final de cada turno, preguntas_turno.actualizar_contexto.
#   Orden completo: docs/orden_decision_turno.md.
# - Con LLM_PROVEEDOR=nube (N3), antes de la cadena de reglas va el
#   entendimiento por modelo (decision_modelo.turno_con_modelo): si el turno
#   no es una respuesta limpia, el modelo entiende y redacta una frase y
#   decision_modelo decide qué hacer. Si el modelo falla, siguen las reglas.
#   Con cualquier proveedor: un dato con relleno va limpio al flujo
#   (decision_modelo.dato_sin_relleno), un "no sé las medidas" dicho antes de
#   su paso lo deja pendiente (saltar_pendientes) y el texto legal largo sale
#   una sola vez (_autorizacion_corta). Ver docs/senales_necesita_modelo.md.
# Cierre sin repetición (_sin_cierre_repetido, en _despues): la pregunta de
#   retoma no se repite en TURNOS_ENTRE_CIERRES turnos ni si cerró uno de los
#   dos mensajes anteriores; si el cliente preguntó, va una de INVITACIONES.
#   Un dato o una corrección (_TIPOS_CON_RETOMA) sí la repiten.
# El cortacircuitos del modelo se ata a la sesión en atender
#   (circuito_modelo.fijar_sesion).
# Dic-2026 (G25, docs/orden_decision_turno.md «Reparar sin modelo»):
#   - atender() envuelve el turno (_atender): instantánea de la ficha antes y
#     después (ficha_historial.registrar_turno) y la DECISIÓN del turno en
#     capa["decision"] / capa["decisiones"] (nivel, intención, acción, si
#     llamó al modelo, cambios de la ficha). Un error ahí nunca rompe la
#     respuesta.
#   - Nivel 1, tras las meta-intenciones: reparacion.detectar (corrección
#     con deshacer, quejas con lo anotado, charla social).
#   - Pregunta de la empresa de dos partes: pregunta_empresa (nivel 2). A
#     mitad de un trabajo, una pregunta no borra la pregunta pendiente
#     (pendiente_conservado) y sus botones siguen a la vista.
# G26 (dic-2026): _anotar_detalles guarda los detalles de la obra antes del
#   turno; estimado.py atiende «dame un estimado» con el trabajo anotado (antes
#   del modelo) y invariantes.aplicar revisa I1–I4 justo antes de enviar.
# Probar: python manage.py test apps.chatbot.test_intencion_turno
#         tests.guiones.test_g25_reparacion
# N36: _variante repite el texto COMPLETO con una frase de apoyo delante
# (nunca recorta listas, cifras ni la pregunta). _es_boton: una medida escrita
# («30m2», «3x4») no es un botón (_MEDIDA_ESCRITA).
# N45 (4c): _variante ya no antepone «Sigo aquí contigo.»; un número suelto
# («2») con una pregunta de cantidad o medida pendiente es texto escrito,
# no un botón (_es_boton).
# N46: despedida_enviada tras registrar sin fecha (3d); _variante no
# repite la pregunta del paso si la salida ya la hizo (8, c128).
# =============================================================================
"""
capa_intencion.py
=================
Atiende el texto libre en cualquier paso, antes de que la máquina de estados
lo interprete como opción. Ver guía arriba.
"""

import copy
import logging
import re
from typing import Callable, Optional

from django.conf import settings

from . import adapter, ayuda_turno, faq_aprobada, idea_primero, llm_cliente, preguntas_turno, traza_turno
from . import contacto_persona, decision_modelo, entendimiento_modelo, meta_intencion, quejas
from . import estimado, pregunta_empresa, reparacion
from .rules import conversation_manager as cmod
from .rules import idea_cliente
from .rules import intencion_turno as it
from .rules import regex_validators as rv
from .rules import servicios_catalogo as catalogo
from .rules.reconocimiento import extraer_espacio, frase_reconocimiento

logger = logging.getLogger(__name__)

SENTINEL_CAPA_PERSONA = "__capa_persona__"
SENTINEL_CAPA_SEGUIR = "__capa_seguir__"
ETIQUETA_PERSONA = "Que una persona me contacte"
ETIQUETA_SEGUIR_AQUI = "Seguir aquí"
PREGUNTA_PERSONA = "¿Prefieres que una persona del equipo te contacte?"
MAX_ANTERIORES = 2
# Turnos después de una molestia en que no se muestra el cierre comercial.
TURNOS_SIN_GANCHO_TRAS_MOLESTIA = 3

EMPATIA = {
    1: ("Con calma, vamos paso a paso y te ayudo.",
        "Perdona si fue confuso; lo vemos con calma."),
    2: ("Tienes razón, no te estaba respondiendo lo que pedías. Perdona.",
        "Perdona, entiendo que las opciones no te están sirviendo."),
    3: ("Lamento mucho la molestia; no es la atención que queremos darte.",
        "Te pido disculpas: esto no debió ser tan enredado."),
}
ACLARACIONES = (
    "No estoy seguro de haberte entendido. ¿Qué trabajo quieres hacer? Por ejemplo: «pintar la sala» o "
    "«cambiar el piso del baño».",
    "Para ayudarte mejor, ¿me cuentas en qué parte de tu casa o local es el trabajo y qué te gustaría "
    "cambiar?",
    "Creo que no te estoy entendiendo bien. ¿Me cuentas tu idea con tus palabras para ubicarla en "
    "nuestros servicios?",  # N36 (Parte 5): con pregunta, como las otras
    # N18: con un trabajo ya elegido, nunca se vuelve a preguntar cuál es.
    "No estoy seguro de haberte entendido.",
)
ACLARACION_CON_TRABAJO = ACLARACIONES[-1]
# Interiores de una casa ("cotiza los interiores"): atajos de los servicios más probables.
ATAJOS_INTERIORES = ("pisos_paredes_pintura:37", "pisos_paredes_pintura:14", "pisos_paredes_pintura:10a",
                     "bano_cocina_integral:22", "bano_cocina_integral:23", "carpinteria:26a", "carpinteria:27")
ATAJOS_EXTERIORES = ("fachada_exteriores:28", "fachada_exteriores:8d")
TEXTO_ACLARAR_IDEA = "Para empezar bien: ¿qué trabajo de {alcance} quieres cotizar primero? Te dejo los más comunes."

_clasificador: Optional[it.ClasificadorIntencion] = None


def clasificador() -> it.ClasificadorIntencion:
    """Con modelo solo si INTENCION_CON_MODELO y hay proveedor."""
    global _clasificador
    if _clasificador is None:
        _clasificador = it.ClasificadorIntencion(cliente_llm=it.ClienteLLMIntencion())
    return _clasificador


def _usar_modelo() -> bool:
    # Con el modelo local tampoco: queda fuera del camino crítico (reglas,
    # léxico y FAQ aprobada deciden; el modelo solo responde dudas abiertas).
    return (getattr(settings, "INTENCION_CON_MODELO", True)
            and llm_cliente.proveedor() not in (llm_cliente.PROVEEDOR_NINGUNO, llm_cliente.PROVEEDOR_LOCAL))


# ---------------------------------------------------------------------------
# Lectura del paso actual
# ---------------------------------------------------------------------------
def _manager():
    from . import router
    return router._manager


def paso_actual(sesion) -> tuple[Optional[str], Optional[list], Optional[dict]]:
    """(texto de la pregunta pendiente, opciones, selector) sin mutar la sesión.
    None si no hay un paso pendiente (inicio o asesor)."""
    cm = _manager()
    if sesion.finalizada:
        return None, None, None
    if sesion.en_contacto:
        try:
            opciones, selector = cm._controles_paso_actual(sesion)
            return cm._pregunta_pendiente(sesion), opciones, selector
        except (IndexError, KeyError):
            return None, None, None
    if not sesion.en_arbol:
        return None, None, None
    idea = sesion.idea or {}
    etapa = idea.get("etapa")
    volver = [cmod._opcion_volver()]
    if etapa == "confirmar":
        return cm._texto_confirmar_idea(idea), cm._opciones_confirmar_idea(idea), None
    if etapa == "elegir":
        r = cm._siguiente_paso_idea(copy.deepcopy(sesion))
        return r["respuesta"], r["options"], None
    if etapa == "personalizado":
        return ("¿Agrego ese trabajo a tu solicitud como trabajo especial?",
                cm._opciones_personalizado(idea), None)
    if etapa == "paquete":
        return "¿Quieres cotizar el paquete completo o solo una parte?", cm._opciones_paquete(), None
    if etapa == "paquete_parte":
        return "Cuéntame qué parte quieres cotizar.", volver, None
    if etapa == "esperando":
        return cmod.MENSAJE_PIDE_IDEA, volver, None
    if etapa == "area":
        return cmod.MENSAJE_PIDE_AREA_IDEA, volver, None
    texto, opciones = cm._render_menu_actual(sesion)
    return texto, opciones, None


def clave_paso(sesion) -> str:
    """Identifica el paso para el contador anti-bucle."""
    if sesion.finalizada:
        return "tras_solicitud"
    if sesion.en_contacto:
        return f"contacto:{sesion.indice_contacto}:{bool(sesion.en_resumen)}"
    if sesion.en_arbol:
        etapa = (sesion.idea or {}).get("etapa")
        return f"arbol:{sesion.arbol_paso}:{sesion.arbol_categoria}:{sesion.arbol_grupo}:{etapa}"
    return "inicio"


def contexto(sesion, opciones: Optional[list]) -> it.ContextoPaso:
    etiquetas = [o["label"] for o in (opciones or []) if o.get("label")]
    if sesion.en_contacto:
        cm = _manager()
        campos = cm._campos_contacto_efectivos(sesion)
        campo = None
        if sesion.correccion:
            campo = sesion.correccion.get("campo")
        elif not sesion.en_resumen and 0 <= sesion.indice_contacto < len(campos):
            campo = campos[sesion.indice_contacto][0]
        return it.ContextoPaso(paso=f"contacto_{campo or 'resumen'}", etiquetas=etiquetas, campo=campo,
                               en_flujo=True)
    if sesion.en_arbol:
        etapa = (sesion.idea or {}).get("etapa")
        if etapa:
            return it.ContextoPaso(paso=f"idea_{etapa}", etiquetas=etiquetas, en_flujo=True,
                                   acepta_texto=etapa in ("esperando", "paquete_parte"),
                                   paso_medidas=etapa == "area")
        return it.ContextoPaso(paso=sesion.arbol_paso, etiquetas=etiquetas, en_flujo=True,
                               paso_medidas=sesion.arbol_paso == "area")
    return it.ContextoPaso(paso="tras_solicitud" if sesion.finalizada else "inicio", etiquetas=etiquetas,
                           en_flujo=sesion.finalizada)


def _etiqueta(texto: str) -> str:
    return it.limpiar(re.sub(r"[←→«»✓✔•·]", " ", texto or ""))


def opcion_escrita(texto: str, opciones: Optional[list], capa: dict) -> Optional[str]:
    """A1: valor de la opción a la vista cuya etiqueta escribió el cliente
    (una sola coincidencia), o None. Así, escribir «Pintura de paredes» es
    lo mismo que tocar ese botón."""
    valor = (texto or "").strip()
    if not valor or valor.startswith("__"):
        return None
    escrito = _etiqueta(valor)
    if not escrito:
        return None
    visibles = list(capa.get("mostradas") or []) or [o for o in opciones or [] if o.get("label")]
    valores = {o.get("value") for o in visibles if o.get("value") and _etiqueta(o.get("label") or "") == escrito}
    return valores.pop() if len(valores) == 1 else None


def _es_boton(texto: str, opciones: list, capa: dict, cm) -> bool:
    """Clic de botón (o un valor que solo puede venir de uno): no se clasifica.
    Un texto igual a la ETIQUETA de una opción sí es texto escrito."""
    valor = (texto or "").strip()
    if not valor or valor.startswith("__"):
        return True
    valores = {o.get("value") for o in opciones or []} | set(capa.get("valores") or [])
    etiquetas = {o.get("label") for o in opciones or []}
    if valor in valores and valor not in etiquetas:
        return True
    if _MEDIDA_ESCRITA.search(valor.lower()):
        return False  # N36 (Parte 3): «30m2», «40 m²», «3x4» los escribió el cliente
    pendiente = ((capa.get("conductor") or {}).get("pendiente") or {}).get("campo")
    if pendiente in ("cantidad", "medida") and re.fullmatch(r"\d{1,4}(?:[.,]\d+)?", valor):
        return False  # N45 (2c): «2» responde «¿Cuántos sanitarios son?»: lo escribió el cliente
    return cm.es_token_de_arbol(valor) or not re.search(r"[a-záéíóúñ]{2,}", valor.lower())


# N36 (Parte 3): una medida escrita a mano no es un botón (antes «30m2» no tenía
# dos letras seguidas y saltaba todas las reglas de medida).
_MEDIDA_ESCRITA = re.compile(r"\d\s*(?:m2|m²|mts?2?|mt|metros?)(?![a-z0-9])|\d\s*(?:x|por)\s*\d")


# ---------------------------------------------------------------------------
# Entrada principal
# ---------------------------------------------------------------------------
def atender(session, message: str, procesar: Callable) -> dict:
    """Punto de entrada (router.handle_message). `procesar(session, texto)`
    es la máquina de estados de siempre. Alrededor del turno: el historial de
    la ficha (ficha_historial) y la decisión del turno (capa["decision"])."""
    from . import ficha_historial, router
    traza_turno.abrir_decision()
    from . import conductor
    conductor.abrir_turno()
    if conductor.activo():
        # Antes de la autorización, el nombre, el celular, el correo y la
        # dirección del mensaje se quedan SOLO en memoria (conductor_datos):
        # el motor, la ficha, el modelo y la base ven el texto enmascarado.
        from . import conductor_datos
        conductor_datos.fijar_sesion(getattr(session, "session_id", None))
        autorizo = ((session.intake_state or {}).get("datos") or {}).get("autorizacion_datos_fecha")
        if not autorizo and message and not message.startswith("__"):
            message, retenidos = conductor_datos.extraer(message)
            conductor_datos.retener(**retenidos)
    previa = router._cargar_sesion_fsm(session)
    antes = ficha_historial.instantanea(previa)
    restaurable = ficha_historial.estado_restaurable(previa)
    llamadas_antes = int(((previa.capa or {}).get("n3") or {}).get("llamadas") or 0)
    nuevos = _anotar_detalles(session, previa, message)
    resultado = _atender(session, message, procesar)
    try:
        # G26 (Parte 2, I5): las invariantes, justo antes de enviar, sea cual
        # sea la capa que respondió (engine/invariantes.py).
        from . import invariantes
        resultado = invariantes.aplicar(session, message, resultado, nuevos)
    except Exception:  # la guarda nunca rompe la respuesta
        logger.exception("capa_intencion invariantes_fallo")
    from . import conductor
    if conductor.en_modo_conductor():
        try:
            # Modo, pendiente e historial del conductor tras CUALQUIER turno.
            resultado = conductor.despues(session, message, conductor.regla_fijada(), resultado)
        except Exception:  # el conductor nunca rompe la respuesta
            logger.exception("capa_intencion conductor_despues_fallo")
    try:
        _registrar_ficha_y_decision(session, message, antes, restaurable, llamadas_antes)
    except Exception:  # el registro nunca rompe la respuesta
        logger.exception("capa_intencion registro_ficha_fallo")
    return resultado


MAX_DECISIONES = 40


def _anotar_detalles(session, previa, message: str) -> dict:
    """G26 (Parte 3a): los detalles de la obra del mensaje (inmueble, pisos,
    «toda la casa», m², estimado) quedan en la ficha ANTES del turno, así
    ninguna capa los pierde. No en la toma de datos ni con botones."""
    from . import detalles_obra
    texto = (message or "").strip()
    if not texto or texto.startswith("__") or previa.en_contacto or previa.finalizada:
        return {}
    from . import conductor_memoria
    if (previa.capa or {}).get("ultima", "").rstrip().endswith(conductor_memoria.PREGUNTA_PAQUETE):
        return {}  # N46 (2g): «todo completo» es el paquete, no «toda la casa»
    try:
        capa = dict(previa.capa or {})
        nuevos = detalles_obra.actualizar(capa, texto)
        if nuevos:
            session.intake_state = {**(session.intake_state or {}), "capa": capa}
        return nuevos
    except Exception:
        logger.exception("capa_intencion detalles_fallo")
        return {}


def _registrar_ficha_y_decision(session, message: str, antes: dict, restaurable: dict, llamadas_antes: int) -> None:
    from . import ficha_historial, router
    sesion = router._cargar_sesion_fsm(session)
    capa = dict(sesion.capa or {})
    turno = int(sesion.contador_turnos or 0)
    origenes = traza_turno.origenes_marcados()
    texto = (message or "").strip()
    if origenes & {traza_turno.LLM_LOCAL, traza_turno.LLM_NUBE}:
        origen = ficha_historial.MODELO
    elif texto.startswith("__") or texto in [o.get("label") for o in capa.get("opciones_vistas") or []]:
        origen = ficha_historial.CLIENTE  # un clic: lo eligió el cliente
    else:
        origen = ficha_historial.REGLAS
    decision = dict(capa.get("decision") or {})
    cambios = ficha_historial.registrar_turno(
        capa, antes, ficha_historial.instantanea(sesion), turno=turno, origen=origen,
        disparadores=traza_turno.disparadores_del_turno(), restaurable=restaurable,
        regla=str(decision.get("accion") or ""), texto="" if texto.startswith("__") else texto)
    llamadas = int((capa.get("n3") or {}).get("llamadas") or 0)
    decision.update({"turno": turno, "llamada_modelo": llamadas > llamadas_antes,
                     "ficha": [f"{c['accion']}:{c['id']}" for c in cambios]})
    capa["decision"] = decision
    capa["decisiones"] = (list(capa.get("decisiones") or []) + [decision])[-MAX_DECISIONES:]
    session.intake_state = {**(session.intake_state or {}), "capa": capa}


def _decision_por_defecto(intencion, por_modelo: Optional[str], reply: str) -> dict:
    """La decisión del turno si ningún manejador la marcó."""
    from . import conocimiento, duda_segura
    regla = (intencion.regla if intencion else None) or ""
    nombre = (intencion.intencion if intencion else None) or "boton_o_paso"
    if por_modelo:
        return {"nivel": 3, "intencion": nombre, "accion": por_modelo}
    if duda_segura.es_respaldo(reply):
        return {"nivel": 4, "intencion": nombre, "accion": "respaldo_calido"}
    if any(conocimiento.texto_aprobado(e) and conocimiento.texto_aprobado(e) in reply
           for e in conocimiento.entradas()):
        return {"nivel": 2, "intencion": nombre, "accion": regla or "respuesta_aprobada"}
    return {"nivel": 1, "intencion": nombre, "accion": regla or "flujo"}


def _atender(session, message: str, procesar: Callable) -> dict:
    from . import router
    cm = _manager()
    texto = (message or "").strip()
    sesion = router._cargar_sesion_fsm(session)
    capa = dict(sesion.capa or {})
    from . import duda_segura
    duda_segura.iniciar_turno(capa.get("respaldos"))  # respaldo cálido sin repetir en la sesión
    from . import circuito_modelo
    circuito_modelo.fijar_sesion(capa.setdefault("n3", {}))  # cortacircuitos de esta sesión (Parte 4)
    paso_antes = clave_paso(sesion)
    texto_paso, opciones, _ = paso_actual(sesion)
    resultado, intencion, enviado = None, None, message
    acuse_contacto = None
    escrita = opcion_escrita(message, opciones, capa)
    if escrita is not None and escrita != message:
        # A1: escribió la etiqueta de una opción a la vista = el clic.
        logger.info("capa_intencion opcion_escrita=si")
        message = enviado = texto = escrita

    # Modo conductor (LLM_MODO="conductor", docs/modo_conductor.md): el modelo
    # conversa en todo el texto libre y el código valida; las reglas deciden
    # solo la lista cerrada (conductor.regla_del_turno). Si el modelo falla o
    # su salida no pasa el validador, sigue todo lo de abajo (red de seguridad).
    from . import conductor
    if conductor.activo():
        es_boton = _es_boton(message, opciones, capa, cm)
        limpio_paso = (not es_boton and not texto.startswith("__")
                       and bool(decision_modelo.dato_sin_relleno(sesion, texto) or _respuesta_limpia(sesion, texto)
                                or ayuda_turno.valor_si_no(sesion, capa, texto)))
        if not es_boton and contacto_persona.cede_al_modelo(sesion, capa, texto):
            logger.info("capa_intencion conductor=cuenta_aqui")
        decision = conductor.decidir(session, sesion, capa, texto, opciones, texto_paso, es_boton=es_boton,
                                     limpio=limpio_paso)
        conductor.fijar_regla(decision["regla"])
        if "respuesta" in decision:
            logger.info("capa_intencion conductor=%s paso=%s", decision["regla"] or "modelo", paso_antes)
            intencion = it.Intencion(it.PREGUNTA, regla="conductor")  # entendido: neutral
            resultado = _turno_propio(session, sesion, message, lambda: decision["respuesta"])
            return _despues(session, message, resultado, intencion, paso_antes, opciones,
                            "conductor" if decision["regla"] is None else None)
        if decision.get("mensaje"):
            # El dato del paso, ya validado por formato: lo procesa el flujo.
            message = enviado = texto = decision["mensaje"]
        # Lo demás (botones, pin del mapa, el dato del paso, persona,
        # despedida, salida) sigue por el flujo de siempre (abajo).
        if decision.get("directo"):
            # Fase de datos: la respuesta del paso va directo al flujo (sin
            # manejadores que reinterpreten el texto).
            resultado = procesar(session, message)
            if decision.get("despedida_enviada") and isinstance(resultado, dict):
                # N46 (3d): cerró en el paso de la visita: la despedida de
                # solicitud registrada (sin fecha), no el texto de agenda.
                from . import router
                sesion_fin = router._cargar_sesion_fsm(session)
                if getattr(sesion_fin, "finalizada", False):
                    resultado = {**resultado, "reply": conductor.despedida_enviada(sesion_fin),
                                 "options": None, "selector": None}
            return _despues(session, message, resultado, None, paso_antes, opciones, None)
    elif conductor.en_modo_conductor():
        conductor.fijar_regla(conductor.regla_del_turno(
            sesion, capa, texto, es_boton=_es_boton(message, opciones, capa, cm), limpio=False))

    # Flujo 6C (reclamo -> contacto con una persona sin cotización).
    manejo_6c = contacto_persona.atender(sesion, capa, message)
    if (manejo_6c is None and not contacto_persona.activo(capa) and not _es_boton(message, opciones, capa, cm)
            and quejas.es_reclamo_empresa(texto)):
        manejo_6c = contacto_persona.iniciar(sesion, capa, "palabras")
    if manejo_6c is not None:
        intencion = it.Intencion(it.PEDIR_HUMANO, regla="contacto_persona")
        resultado = _turno_propio(session, sesion, message, manejo_6c)
        resultado = _paginar(session, resultado)
        return _despues(session, message, resultado, intencion, paso_antes, opciones, None)

    # «No, mejor otro día» en la autorización de la cotización: no es un «No
    # acepto» (respuesta limpia estricta); despedida amable sin guardar datos.
    if (not texto.startswith("__") and sesion.en_arbol and sesion.arbol_paso == "autorizacion_datos"
            and contacto_persona.posterga_respuesta(texto)):
        intencion = it.Intencion(it.RESPUESTA_AL_PASO, regla="autorizacion_posterga")
        resultado = _turno_propio(session, sesion, message, lambda: contacto_persona.despedida_cotizacion(sesion))
        return _despues(session, message, resultado, intencion, paso_antes, opciones, None)

    # G27 (B5/B6): «explícame cada opción», «no sé qué es eso» frente a una
    # pregunta con opciones: se explican las opciones (nunca la misma pregunta
    # tal cual) con el botón «No sé, que lo defina el técnico», que avanza.
    from . import explica_opciones
    if texto == explica_opciones.SENT_TECNICO and (sesion.pregunta_pendiente or {}).get("tipo") == "elegir":
        intencion = it.Intencion(it.RESPUESTA_AL_PASO, regla="explica_opciones_tecnico")
        sesion.capa = capa
        resultado = _turno_propio(session, sesion, message, lambda: explica_opciones.tecnico(sesion))
        return _despues(session, message, resultado, intencion, paso_antes, opciones, None)
    if not _es_boton(message, opciones, capa, cm) and explica_opciones.aplica(sesion, texto):
        logger.info("capa_intencion nivel=1 explica_opciones paso=%s", paso_antes)
        intencion = it.Intencion(it.PREGUNTA, regla="explica_opciones")
        sesion.capa = capa
        resultado = _turno_propio(session, sesion, message, lambda: explica_opciones.responder(sesion, capa, texto))
        return _despues(session, message, resultado, intencion, paso_antes, opciones, None)

    # Nivel 1 (docs/orden_decision_turno.md): meta-intenciones sin modelo,
    # antes de cualquier manejador de paso (incluido el de autorización).
    meta = None if _es_boton(message, opciones, capa, cm) else meta_intencion.detectar(texto, sesion)
    # Nivel 1, reparaciones (reparacion.py, G25): corrección con deshacer,
    # quejas que responden con lo anotado y charla social. Una persona, un
    # rechazo o cancelar (meta) van primero.
    if meta is None or meta[0] == meta_intencion.QUEJA:
        boton_rep = texto in (reparacion.SENT_CORR_SI, reparacion.SENT_CORR_NO, reparacion.SENT_REP_SEGUIR,
                              reparacion.SENT_REP_CAMBIAR)
        rep = (reparacion.detectar(texto, sesion, capa)
               if boton_rep or not _es_boton(message, opciones, capa, cm) else None)
        if rep is not None:
            tipo_rep, detalle_rep = rep
            manejador_rep = reparacion.responder(sesion, capa, tipo_rep, detalle_rep)
            if manejador_rep is not None:
                logger.info("capa_intencion nivel=1 reparacion=%s paso=%s", tipo_rep, paso_antes)
                tipo_capa = {reparacion.CHARLA: it.CHARLA, reparacion.REPARACION: it.FRUSTRACION}.get(
                    tipo_rep, it.VOLVER_O_CORREGIR)
                intencion = it.Intencion(tipo_capa, regla=f"nivel1_{tipo_rep}")
                sesion.capa = capa
                resultado = _turno_propio(session, sesion, message, manejador_rep)
                resultado = _paginar(session, resultado)
                return _despues(session, message, resultado, intencion, paso_antes, opciones, None)
    if meta is not None:
        tipo_meta, detalle = meta
        logger.info("capa_intencion nivel=1 meta=%s paso=%s", tipo_meta, paso_antes)
        if tipo_meta == meta_intencion.CANCELAR:
            # Cancelar: la máquina de estados de siempre (sin pasar por el paso).
            intencion = it.Intencion(it.VOLVER_O_CORREGIR, datos={"accion": "cancelar"}, regla="nivel1_cancelar")
            resultado = _paginar(session, procesar(session, message))
            return _despues(session, message, resultado, intencion, paso_antes, opciones, None)
        pendiente = meta_intencion.pendiente_tras_repetir(sesion, tipo_meta, detalle)
        if pendiente:
            # "Ya te dije" en un dato que puede quedar pendiente (medidas,
            # plazo, referencia): la acción concreta es no volver a pedirlo.
            intencion = it.Intencion(it.FRUSTRACION, regla="nivel1_ya_lo_dije_pendiente")
            resultado = _paginar(session, procesar(session, pendiente))
            resultado = {**resultado, "reply": f"{meta_intencion.YA_LO_DIJO} {resultado.get('reply') or ''}".strip()}
            return _despues(session, message, resultado, intencion, paso_antes, opciones, None)
        if tipo_meta == meta_intencion.RECHAZA_PERSONA:
            intencion = it.Intencion(it.RESPUESTA_AL_PASO, regla="nivel1_rechaza_persona")
            manejador = (lambda: meta_intencion.responder_rechazo(sesion, capa))  # noqa: E731
        elif tipo_meta == meta_intencion.PEDIR_PERSONA:
            intencion = it.Intencion(it.PEDIR_HUMANO, regla="nivel1_pedir_persona")
            manejador = contacto_persona.iniciar_persona(sesion, capa, "palabras", texto)
        else:
            tipo_capa = it.FRUSTRACION if tipo_meta == meta_intencion.QUEJA else it.PREGUNTA
            intencion = it.Intencion(tipo_capa, regla=f"nivel1_{tipo_meta}")
            manejador = (lambda: meta_intencion.responder(sesion, capa, tipo_meta, detalle))  # noqa: E731
        sesion.capa = capa
        resultado = _turno_propio(session, sesion, message, manejador)
        resultado = _paginar(session, resultado)
        return _despues(session, message, resultado, intencion, paso_antes, opciones, None)

    if not _es_boton(message, opciones, capa, cm):
        valor = ayuda_turno.valor_si_no(sesion, capa, texto)
        if valor:
            # "sí"/"no" corto: responde la ÚLTIMA pregunta del asistente
            # (persona, trabajo especial, "¿es correcto?"), como si tocara
            # ese botón; nunca el paso del flujo que hay debajo.
            logger.info("capa_intencion si_no_ultima_pregunta valor=%s", valor)
            message = enviado = texto = valor
            capa.pop("pregunta_si_no", None)

    # Orden de decisión por turno (docs/orden_decision_turno.md):
    # 1) botones, 2) datos estructurados, 3) sí/no contra la pregunta
    # pendiente, 4) pregunta de precio o "¿por qué este dato?"
    # (preguntas_turno.py), 5) léxico y reglas (idea_primero y clasificador),
    # 6) modelo para lo ambiguo (no con el proveedor local), 7) respuesta segura.
    propio = None
    por_modelo = None
    limpio = None
    if texto not in (SENTINEL_CAPA_PERSONA, SENTINEL_CAPA_SEGUIR) and not _es_boton(message, opciones, capa, cm):
        # Dato con relleno corto ("es 3001234567", "me llamo Ana Ruiz"): al
        # flujo va solo el dato (lo validan los validadores locales).
        limpio = decision_modelo.dato_sin_relleno(sesion, texto)
        if limpio:
            logger.info("capa_intencion dato_sin_relleno paso=%s", decision_modelo.paso_de(sesion))
            enviado = limpio
    # Parte 4: repitió casi el mismo mensaje en el mismo paso, sin avanzar: la
    # respuesta anterior falló. No vuelve al manejador del paso.
    repeticiones = 0
    if (limpio is None and texto not in (SENTINEL_CAPA_PERSONA, SENTINEL_CAPA_SEGUIR)
            and not _es_boton(message, opciones, capa, cm) and not _respuesta_limpia(sesion, texto)):
        repeticiones = _repeticiones(capa, paso_antes, texto)
        if repeticiones:
            logger.info("capa_intencion repeticion=%s paso=%s", repeticiones, paso_antes)
    # Nivel 2 antes del 3 (Parte 6): una pregunta de la empresa de dos partes
    # con respuesta aprobada en la base no espera al modelo.
    empresa = None
    if (limpio is None and texto not in (SENTINEL_CAPA_PERSONA, SENTINEL_CAPA_SEGUIR) and not repeticiones
            and not sesion.en_contacto and not sesion.finalizada
            and not _es_boton(message, opciones, capa, cm) and pregunta_empresa.es_pregunta_empresa(texto)):
        empresa = pregunta_empresa.responder(sesion, capa, texto)
    # G26 (Parte 3c): pidió un estimado con el trabajo ya anotado: respuesta
    # honesta con el dato que falta, antes del modelo (sin cifras inventadas).
    pide_estimado = False
    if (limpio is None and texto not in (SENTINEL_CAPA_PERSONA, SENTINEL_CAPA_SEGUIR) and empresa is None
            and not _es_boton(message, opciones, capa, cm) and estimado.aplica(sesion, capa, texto)):
        pide_estimado = True
        intencion = it.Intencion(it.PREGUNTA, regla="estimado_con_trabajo")
        propio = lambda: estimado.responder(sesion, capa)  # noqa: E731
    if (limpio is None and texto not in (SENTINEL_CAPA_PERSONA, SENTINEL_CAPA_SEGUIR) and repeticiones < 2
            and empresa is None and not pide_estimado
            and not _es_boton(message, opciones, capa, cm) and entendimiento_modelo.activo()):
        # Entendimiento por modelo (nube): el modelo entiende y redacta una
        # frase; decision_modelo decide la acción, el paso y los datos. Si no
        # hace falta (respuesta limpia) o el modelo falla, siguen las reglas.
        plan = decision_modelo.turno_con_modelo(session, sesion, capa, texto, opciones)
        if plan is not None:
            (tipo_plan, valor_plan), intencion, entendido = plan
            por_modelo = entendido.accion if entendido else "faq_aprobada"
            if tipo_plan == "manejador":
                propio = valor_plan
            else:
                enviado = valor_plan
                router._guardar_sesion_fsm(session, sesion)
        else:
            router._guardar_sesion_fsm(session, sesion)
    if por_modelo is not None or limpio or pide_estimado:
        pass
    elif repeticiones:
        # Sin modelo (o falló), o segunda repetición: respaldo honesto.
        intencion = it.Intencion(it.AMBIGUA, regla="repeticion")
        propio = lambda: meta_intencion.respaldo_honesto(sesion, capa, repeticiones)  # noqa: E731
    elif texto not in (SENTINEL_CAPA_PERSONA, SENTINEL_CAPA_SEGUIR):
        if _es_boton(message, opciones, capa, cm):
            propio = (preguntas_turno.atender_boton(sesion, texto)
                      or idea_primero.atender_boton(sesion, texto))
        else:
            pregunta = preguntas_turno.atender(session, sesion, texto)
            ayuda = None if pregunta is not None else ayuda_turno.atender(session, sesion, capa, texto, opciones)
            # Nivel 2 (Parte 2a): pregunta sobre la empresa -> base de
            # conocimiento (calculada arriba, antes del modelo); nunca abre
            # un trabajo y no toca la ficha.
            if pregunta is None and ayuda is None and empresa is not None:
                pregunta = ("kb_pregunta_empresa", empresa)
            direccion = None if (pregunta or ayuda) else idea_primero.idea_en_direccion(sesion, texto)
            if pregunta is not None:
                intencion = it.Intencion(it.PREGUNTA, regla=pregunta[0])
                propio = pregunta[1]
            elif ayuda is not None:
                # Ayuda, recuperación o despedida (ayuda_turno.py).
                tipo = it.CHARLA if ayuda[0] == "ayuda_despedida" else it.FRUSTRACION
                intencion = it.Intencion(tipo, regla=ayuda[0])
                propio = ayuda[1]
            elif direccion is not None:
                # Contó un trabajo en el paso de la dirección: se anota y se
                # vuelve a pedir la dirección (no se guarda como dirección).
                intencion = it.Intencion(it.IDEA_PROYECTO, regla="idea_en_direccion")
                propio = lambda: _resp(direccion, *paso_actual(sesion)[1:], estado="contacto")  # noqa: E731
            elif ((sesion.pregunta_pendiente or {}).get("tipo") in ("abierta", "otra_cosa")
                  and (acuse_abierta := idea_primero.anotar_en_contacto(sesion, texto))):
                # Respondió "¿qué trabajo tienes en mente?" estando ya en la
                # toma de datos con "Servicio por definir": se anota ahí y se
                # repite el paso (igual que si lo contara sin la pregunta).
                sesion.pregunta_pendiente = None
                intencion = it.Intencion(it.IDEA_PROYECTO, regla="idea_en_contacto")
                propio = lambda: _con_paso(sesion, acuse_abierta + "\n\n")  # noqa: E731
            else:
                propio = idea_primero.atender(session, sesion, texto, opciones)
                anterior = None if propio is not None else ayuda_turno.atender_boton_anterior(sesion, capa, texto)
                if anterior is not None:
                    intencion = it.Intencion(it.RESPUESTA_AL_PASO, regla=anterior[0])
                    propio = anterior[1]
            if propio is not None:
                if intencion is None:
                    intencion = it.Intencion(it.IDEA_PROYECTO, regla="idea_primero")
            else:
                acuse_contacto = idea_primero.anotar_en_contacto(sesion, texto)
                if acuse_contacto and not _campo_texto_libre(sesion):
                    # Contó su trabajo en un paso que pide otro dato: se anota
                    # y se repite el paso (sin tomarlo como ese dato).
                    acuse = acuse_contacto
                    acuse_contacto = None
                    intencion = it.Intencion(it.IDEA_PROYECTO, regla="idea_en_contacto")
                    propio = lambda: _con_paso(sesion, acuse + "\n\n")  # noqa: E731
                elif acuse_contacto:
                    router._guardar_sesion_fsm(session, sesion)
    pendiente_conservado = None
    if propio is None and sesion.pregunta_pendiente:
        if (sesion.pregunta_pendiente.get("trabajo") and not _es_boton(message, opciones, capa, cm)
                and pregunta_empresa.es_pregunta_empresa(texto)):
            # G25: una pregunta de la empresa a mitad de un trabajo no lo borra;
            # tras la respuesta, sus botones siguen a la vista.
            pendiente_conservado = dict(sesion.pregunta_pendiente)
        else:
            # La pregunta que había quedado abierta ya no aplica.
            sesion.pregunta_pendiente = None
            session.intake_state = {**(session.intake_state or {}), "pregunta_pendiente": None}

    if propio is not None:
        resultado = _turno_propio(session, sesion, message, propio)
    elif por_modelo is not None or limpio:
        pass  # el dato limpio o lo que decidió el modelo va al flujo (enviado)
    elif texto in (SENTINEL_CAPA_PERSONA, SENTINEL_CAPA_SEGUIR):
        resultado = _turno_propio(session, sesion, message, lambda: (
            _ir_a_contacto(sesion, capa) if texto == SENTINEL_CAPA_PERSONA else _seguir_aqui(sesion)))
    elif not _es_boton(message, opciones, capa, cm):
        boton = _boton_escrito(sesion, texto, opciones)
        if boton is not None:
            # Escribió la etiqueta de un botón que no está a la vista
            # («Contar mi idea con mis palabras»): se atiende como ese botón.
            intencion = it.Intencion(it.RESPUESTA_AL_PASO, regla="boton_escrito")
            if callable(boton):
                resultado = _turno_propio(session, sesion, message, boton)
            else:
                enviado = boton
        else:
            ctx = contexto(sesion, opciones)
            intencion = clasificador().clasificar(texto, ctx, capa.get("anteriores") or [],
                                                  usar_modelo=_usar_modelo() and not sesion.en_contacto
                                                  and not sesion.finalizada)
            logger.info("capa_intencion intencion=%s origen=%s regla=%s paso=%s", intencion.intencion,
                        intencion.origen, intencion.regla, ctx.paso)
            if intencion.regla == "texto_del_paso" and (sesion.idea or {}).get("etapa") == "esperando":
                # Lo que contó en "Contar mi idea": mismo camino que una idea
                # escrita en cualquier paso (reconocimiento + aclaración).
                intencion = it.Intencion(it.IDEA_PROYECTO, regla="idea_contada")
                resultado = _turno_propio(session, sesion, message, lambda: _idea(sesion, texto, intencion))
            elif intencion.intencion == it.RESPUESTA_AL_PASO:
                enviado = _valor_a_enviar(session, sesion, intencion, opciones, message)
                if enviado is None:
                    resultado = _turno_propio(session, sesion, message, lambda: _seguir_corto(sesion, texto))
                elif (enviado == message and intencion.origen.startswith("llm") and sesion.en_arbol
                      and not (ctx.acepta_texto or ctx.paso_medidas or ctx.campo)):
                    # El modelo dice "responde al paso" pero no hay opción que
                    # corresponda: en un menú, eso se aclara (no se adivina).
                    resultado = _turno_propio(session, sesion, message, lambda: _aclarar(sesion, texto, capa))
            else:
                manejador = _manejador(sesion, intencion, texto, opciones, capa)
                if manejador is not None:
                    resultado = _turno_propio(session, sesion, message, manejador)

    if resultado is None:
        resultado = procesar(session, enviado)
    if pendiente_conservado is not None:
        viva = router._cargar_sesion_fsm(session)
        if not viva.pregunta_pendiente and not (viva.en_arbol or viva.en_contacto or viva.finalizada):
            viva.pregunta_pendiente = pendiente_conservado
            router._guardar_sesion_fsm(session, viva)
        propias = list(pendiente_conservado.get("opciones") or [])
        if propias:
            valores = {o.get("value") for o in propias}
            resultado = {**resultado, "options": propias + [o for o in resultado.get("options") or []
                                                            if o.get("value") not in valores]}
    if acuse_contacto:
        resultado = {**resultado, "reply": acuse_contacto + "\n\n" + (resultado.get("reply") or "")}
    if not _es_boton(message, opciones, capa, cm):
        # "No sé las medidas" dicho antes de su paso: queda pendiente para la
        # visita y ese paso no se pregunta (con o sin modelo).
        sesion = router._cargar_sesion_fsm(session)
        capa_pend = dict(sesion.capa or {})
        decision_modelo.registrar_pendientes(sesion, capa_pend, texto)
        if capa_pend.get("pendientes"):
            router._guardar_sesion_fsm(session, sesion)
            resultado = decision_modelo.saltar_pendientes(session, procesar, resultado)
    resultado = _paginar(session, resultado)
    return _despues(session, message, resultado, intencion, paso_antes, opciones, por_modelo)


def _campo_texto_libre(sesion) -> bool:
    """¿El paso de la toma de datos acepta una descripción como respuesta?"""
    if not sesion.en_contacto or sesion.en_resumen:
        return False
    campos = _manager()._campos_contacto_efectivos(sesion)
    campo = campos[sesion.indice_contacto][0] if 0 <= sesion.indice_contacto < len(campos) else None
    return campo == "observaciones"


def _paginar(session, resultado: dict) -> dict:
    """Menús del árbol en máximo 6 opciones por pantalla (idea_primero)."""
    from . import router
    sesion = router._cargar_sesion_fsm(session)
    capa = dict(sesion.capa or {})
    nuevo = idea_primero.paginar(sesion, resultado, capa)
    if nuevo is not resultado:
        session.intake_state = {**(session.intake_state or {}), "capa": capa}
    nuevo.pop("_paginado", None)
    return nuevo


def _turno_propio(session, sesion, message: str, manejador: Callable) -> dict:
    """La capa responde este turno: misma contabilidad que la máquina de estados."""
    from . import router
    sesion.contador_turnos += 1
    sesion.confirmando_tema = False
    cm = _manager()
    cm.analizar_mensaje_cliente(sesion, message, None)
    r = manejador()
    if r.get("estado") == "pregunta_rag":
        r = _responder_pregunta_rag(sesion, r)
    router._guardar_sesion_fsm(session, sesion)
    # Con una pregunta pendiente (bienvenida, "¿qué trabajo tienes en mente?")
    # se está tomando la solicitud: modo intake.
    modo = "intake" if (sesion.en_arbol or sesion.en_contacto or sesion.finalizada
                        or sesion.pregunta_pendiente) else "ai"
    session.mode = modo
    return {"reply": r["respuesta"], "mode": modo, "ficha_proyecto": r.get("ficha_proyecto"),
            "options": r.get("options"), "selector": r.get("selector")}


def _valor_a_enviar(session, sesion, intencion: it.Intencion, opciones: Optional[list],
                    message: str) -> Optional[str]:
    """Si escribió (casi) una opción visible, se envía su VALOR. None: quiso
    seguir ("seguimos", "quiero cotizar") y no hay un botón de seguir aquí
    (la capa le recuerda el paso, sin "elige una de las opciones")."""
    valores = [o.get("value") for o in opciones or []]
    indice = intencion.datos.get("opcion")
    if isinstance(indice, int) and 0 <= indice < len(valores):
        _guardar_medidas_de_la_eleccion(session, sesion, message)
        return valores[indice]
    accion = intencion.datos.get("accion")
    if accion in ("seguir", "cotizar") and sesion.en_arbol:
        for preferido in (cmod.SENTINEL_IDEA_CONFIRMAR, cmod.SENTINEL_SEGUIMOS, cmod.SENTINEL_IR_COTIZACION):
            if preferido in valores:
                return preferido
        if not (sesion.idea or {}).get("etapa") in ("esperando", "paquete_parte"):
            return None
    return message


def _guardar_medidas_de_la_eleccion(session, sesion, message: str) -> None:
    """"En pvc de 2 metros por 1.5" al elegir entre servicios de la idea: la
    medida se guarda en la idea para no volver a preguntarla."""
    idea = sesion.idea or {}
    if idea.get("etapa") != "elegir" or idea.get("area"):
        return
    area = idea_cliente.area_por_regla(idea_cliente.quitar_datos_de_contacto(message))
    if area:
        estado = dict(session.intake_state or {})
        estado["idea"] = {**idea, "area": area}
        session.intake_state = estado


# Etiquetas de botones que el cliente escribe a mano aunque no estén a la vista.
_ETIQUETA_CONTAR_IDEA = it.limpiar(cmod.ETIQUETA_CONTAR_IDEA)
_ETIQUETA_DUDA = it.limpiar("Tengo una duda, hablar con el asesor")


def _boton_escrito(sesion, texto: str, opciones: Optional[list]):
    """Valor (str) o manejador (callable) del botón cuya etiqueta escribió; None si no."""
    limpio = it.limpiar(texto)
    if not limpio:
        return None
    visibles = {it.limpiar(o.get("label") or "") for o in opciones or []}
    if limpio in visibles:
        return None  # está a la vista: lo resuelve el clasificador (opción exacta)
    import difflib
    if difflib.SequenceMatcher(None, limpio, _ETIQUETA_CONTAR_IDEA).ratio() >= 0.85 or limpio in (
            "contar mi idea", "contarte mi idea", "quiero contar mi idea"):
        return lambda: _pedir_idea(sesion)
    if difflib.SequenceMatcher(None, limpio, _ETIQUETA_DUDA).ratio() >= 0.85 or limpio == "tengo una duda":
        return lambda: _esperar_duda(sesion)
    return None


def _pedir_idea(sesion) -> dict:
    if not sesion.en_arbol:
        _manager().reanudar_o_iniciar_arbol(sesion)
    sesion.idea = {"etapa": "esperando"}
    return _resp(cmod.MENSAJE_PIDE_IDEA, [cmod._opcion_volver()])


def _esperar_duda(sesion) -> dict:
    """"Tengo una duda": se queda en el mismo paso y la siguiente pregunta la
    responde la ruta segura (sin cambiar de modo ni pedir frases especiales)."""
    texto, opciones, selector = paso_actual(sesion)
    if texto is None:
        return _resp("Claro, cuéntame tu duda y te respondo.", None, estado="ai")
    return _resp("Claro, escríbeme tu duda y te respondo. Tu cotización queda justo donde íbamos.",
                 opciones, selector)


def _seguir_corto(sesion, texto: str) -> dict:
    """Quiso seguir pero en este paso no hay botón de seguir: se le recuerda
    qué falta, en corto y sin "elige una de las opciones"."""
    cm = _manager()
    if sesion.arbol_paso == "autorizacion_datos" and not sesion.idea:
        return _resp("Para registrar tu solicitud necesito tu autorización: toca «Acepto» o «No acepto» "
                     "(arriba está para qué usamos tus datos).", cm._opciones_autorizacion_datos())
    return _con_paso(sesion, "Listo, sigamos. ")


def _manejador(sesion, intencion: it.Intencion, texto: str, opciones, capa: dict) -> Optional[Callable]:
    """Quién responde el texto libre. None = la máquina de estados."""
    tipo = intencion.intencion
    en_arbol, en_contacto, final = sesion.en_arbol, sesion.en_contacto, sesion.finalizada
    if tipo == it.FRUSTRACION:
        return lambda: ayuda_turno.responder_molestia(sesion, capa, int(intencion.datos.get("nivel") or 1),
                                                      intencion.datos.get("motivo") or "confusion")
    if tipo == it.PEDIR_HUMANO:
        return lambda: _ir_a_contacto(sesion, capa, "palabras", texto)
    if en_contacto or final:
        # Fase 3 y la solicitud registrada ya entienden preguntas y datos
        # (comprension_turno.py); la capa solo atiende molestia y persona.
        return None
    if (tipo in (it.PREGUNTA, it.IDEA_PROYECTO) and en_arbol and rv.es_pregunta_costo(texto)
            and _manager()._es_pregunta_general(texto) and _manager()._servicios_de_la_solicitud(sesion)):
        return None  # "¿cuánto me saldría todo?": los números del sistema (gestor)
    if tipo == it.IDEA_PROYECTO and intencion.datos.get("costo") and not en_arbol:
        # "¿Cuánto cuesta un techo de 3 por 4?" fuera del árbol: el router lo
        # responde por la ruta segura, lo anota y ofrece cotizar ESO (los
        # precios salen del catálogo al cotizar).
        return None
    if tipo == it.VOLVER_O_CORREGIR:
        if intencion.datos.get("accion") == "otro_servicio" and en_arbol:
            def otro_servicio():
                sesion.idea = None  # lo que estaba ofreciendo queda sin aplicar
                return _manager()._avanzar_arbol_agregar_servicio(sesion, cmod.SENTINEL_AGREGAR_SERVICIO)
            return otro_servicio
        return None
    if tipo == it.PREGUNTA:
        if not en_arbol and not intencion.datos.get("cotizar") and not intencion.datos.get("mas_info"):
            # Fuera del árbol responde el asesor del router: ruta segura, tema
            # de la conversación, "seguir con mi solicitud" y cierre contextual.
            return None
        return lambda: _pregunta(sesion, texto, intencion)
    if tipo == it.IDEA_PROYECTO:
        return lambda: _idea(sesion, texto, intencion)
    if tipo == it.FUERA_DE_CATALOGO:
        return lambda: _fuera_de_catalogo(sesion, texto)
    if tipo == it.CHARLA:
        if not en_arbol:
            return None  # saludo / despedida de siempre
        return lambda: _con_paso(sesion, "¡Con gusto! Aquí sigo. ")
    if tipo == it.AMBIGUA:
        if not en_arbol:
            return None  # el asesor responde con la ruta segura
        etiquetas = [o["label"] for o in opciones or []]
        if it.parece_intento_de_opcion(texto, etiquetas):
            return None  # "No reconocí esa opción" tiene sentido aquí
        if it.palabra_en_varias_opciones(texto, etiquetas):
            return None  # "repello" -> el flujo pregunta cuál de los repellos
        return lambda: _aclarar(sesion, texto, capa)
    return None


# ---------------------------------------------------------------------------
# Respuestas de la capa
# ---------------------------------------------------------------------------
def _resp(texto: str, opciones=None, selector=None, estado: str = "arbol") -> dict:
    return {"respuesta": texto, "estado": estado, "ficha_proyecto": None, "options": opciones,
            "selector": selector}


def _con_paso(sesion, prefijo: str, extra_opciones: Optional[list] = None) -> dict:
    texto, opciones, selector = paso_actual(sesion)
    if texto is None:
        return _resp(prefijo.strip(), extra_opciones)
    return _resp(prefijo + texto, (opciones or []) + (extra_opciones or []), selector)


def _opcion_persona() -> dict:
    return {"label": ETIQUETA_PERSONA, "value": SENTINEL_CAPA_PERSONA}


def _responder_pregunta_rag(sesion, r: dict) -> dict:
    """Estado "pregunta_rag" que devuelve el gestor: se responde por la ruta segura."""
    respuesta = _duda(sesion, r.get("pregunta_rag") or "", r.get("contexto_rag"))
    r = dict(r)
    r["respuesta"] = respuesta + "\n\n" + (r.get("respuesta") or "")
    return r


def _duda(sesion, pregunta: str, contexto_rag: Optional[str] = None) -> str:
    from . import glosario
    from .rules import ubicacion
    if ubicacion.menciona_fuera_de_colombia(pregunta):
        return ubicacion.MENSAJE_SOLO_COLOMBIA_INFO
    hint = catalogo.hint_busqueda_categoria(sesion.arbol_categoria)
    from . import validador_asesor
    return glosario.resaltar_terminos(
        adapter.get_response(pregunta, hint_busqueda=hint, contexto=contexto_rag, segura=True,
                             tema=validador_asesor.tema_de_sesion(sesion)))


def _pregunta(sesion, texto: str, intencion: Optional[it.Intencion] = None) -> dict:
    cm = _manager()
    contexto_rag = cm._contexto_paso(sesion) if sesion.en_arbol else cm.contexto_conversacion(sesion)
    if intencion is not None and intencion.datos.get("mas_info"):
        # "Más información" escrito: sobre lo que está viendo.
        sobre = _que_esta_viendo(sesion)
        texto = f"Dame información breve sobre {sobre}" if sobre else "¿Qué servicios ofrece p8?"
    respuesta = _duda(sesion, texto, contexto_rag)
    if intencion is not None and intencion.datos.get("cotizar") and it._objetos_fuera_de_catalogo(texto):
        # "¿Qué necesito para pintar una reja? y cotízamela": se responde y se
        # ofrece como trabajo especial (no tiene precio de lista).
        r = _fuera_de_catalogo(sesion, texto)
        r["respuesta"] = respuesta + "\n\n" + r["respuesta"]
        return r
    paso, opciones, selector = paso_actual(sesion)
    if paso is None:
        return _resp(respuesta, [dict(OPCION_COTIZAR)], estado="ai")
    seguir = "" if paso.startswith("¿Seguimos") else cmod.PREFIJO_SEGUIR_COTIZACION
    return _resp(respuesta + "\n\n" + seguir + paso, opciones, selector)


OPCION_COTIZAR = {"label": idea_primero.ETIQUETA_CONTAR_IDEA, "value": idea_primero.VALOR_COTIZAR}
CIERRE_CORTO = "¿Qué quieres hacer?"


def _es_cierre_suelto(texto: str) -> bool:
    """¿Es una frase de cierre para retomar (no la pregunta de un paso)?"""
    from .respuesta_rag import GANCHOS_CATEGORIA, GANCHOS_GENERALES
    texto = (texto or "").strip()
    if (texto in GANCHOS_GENERALES or texto in idea_primero.RETOMAR_SIN_PASO or texto in duda_segura_cierres()
            or texto in decision_modelo.PREGUNTAS_CORTAS.get("inicio", ())):
        return True
    return any(texto.startswith(g.split("{objeto}")[0]) and texto.endswith(g.split("{objeto}")[1])
               for g in GANCHOS_CATEGORIA)


# Parte 3: invitaciones abiertas cuando la pregunta de retoma ya se hizo hace
# poco (rotan; ninguna se repite en los últimos 3 turnos).
INVITACIONES = (
    "Si te queda otra duda, aquí estoy.",
    "Cuando quieras, seguimos con tu solicitud.",
    "Dime si quieres saber algo más.",
    "Con gusto te resuelvo otra pregunta si la tienes.",
)
TURNOS_ENTRE_CIERRES = 3
# Un dato o una corrección sí repiten la pregunta del paso (es su respuesta).
_TIPOS_CON_RETOMA = (it.RESPUESTA_AL_PASO, it.VOLVER_O_CORREGIR, it.PEDIR_HUMANO)


def _norm_cierre(texto: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", rv.normalizar(texto or "")).strip()


def _cierres_conocidos() -> set:
    from . import duda_segura
    textos = set(GANCHOS_GENERALES_TODOS()) | set(idea_primero.RETOMAR_SIN_PASO) | set(duda_segura.CIERRES)
    textos |= {CIERRE_CORTO} | set(getattr(idea_primero, "RETOMAR_MENU", ()))
    for variantes in decision_modelo.PREGUNTAS_CORTAS.values():
        textos |= set(variantes)
    return {_norm_cierre(t) for t in textos if t}


def GANCHOS_GENERALES_TODOS() -> tuple:
    from .respuesta_rag import GANCHOS_GENERALES
    return tuple(GANCHOS_GENERALES)


def _partir_cierre(reply: str) -> tuple:
    """(cuerpo, cierre) si la respuesta termina en una pregunta de retoma
    separada del resto; si no, (reply, "")."""
    texto = (reply or "").rstrip()
    if "\n\n" in texto:
        cuerpo, ultimo = texto.rsplit("\n\n", 1)
        ultimo = ultimo.strip()
        if cuerpo.strip() and ultimo and len(ultimo.split()) <= 25 and (
                ultimo.endswith("?") or _es_cierre_suelto(ultimo) or _norm_cierre(ultimo) in _cierres_conocidos()):
            return cuerpo.rstrip(), ultimo
    oraciones = re.split(r"(?<=[.!?])\s+", texto)
    if len(oraciones) >= 2 and _norm_cierre(oraciones[-1]) in _cierres_conocidos():
        return " ".join(oraciones[:-1]).rstrip(), oraciones[-1].strip()
    return texto, ""


def _clave_pregunta(cierre: str) -> tuple:
    """(clave normalizada, última pregunta) de un cierre: se comparan las
    preguntas («¿Agregamos otro servicio…?» y «¿Quieres agregar otro
    servicio…?» son la misma), no el adorno que las precede."""
    preguntas = re.findall(r"¿[^?¿]*\?", cierre or "")
    pregunta = preguntas[-1].strip() if preguntas else ""
    return _norm_cierre(pregunta or cierre), pregunta


def _parecido_cierre(clave: str, usados: set) -> bool:
    import difflib
    return any(u and (u == clave or difflib.SequenceMatcher(None, u, clave).ratio() >= 0.75) for u in usados)


def _sin_cierre_repetido(sesion, capa: dict, reply: str, libre: bool, intencion, texto: str = "") -> str:
    """Quita la pregunta de retoma repetida (Parte 3) y deja registro."""
    turno = int(getattr(sesion, "contador_turnos", 0) or 0)
    recientes = [c for c in capa.get("cierres") or [] if turno - int(c.get("t") or 0) < TURNOS_ENTRE_CIERRES]
    cuerpo, cierre = _partir_cierre(reply)
    usados = {c.get("c") for c in recientes}
    previos = [_partir_cierre(capa.get(k) or "")[1] for k in ("ultima", "penultima")]
    usados |= {_clave_pregunta(c)[0] for c in previos if c}
    tipo = getattr(intencion, "intencion", None)
    # Solo tras una pregunta del cliente (D4): una queja o un dato conservan la
    # pregunta del paso, que es la guía para seguir.
    pregunto = tipo == it.PREGUNTA or (texto or "").rstrip().endswith("?")
    if (libre and pregunto and cierre and _parecido_cierre(_clave_pregunta(cierre)[0], usados)
            and tipo not in _TIPOS_CON_RETOMA and LEGAL_FRAGMENTO not in reply
            and "una persona" not in cierre):  # la oferta de persona nunca se quita
        inicio = int(capa.get("n_invitacion") or 0) % len(INVITACIONES)
        invitacion = next((i for i in INVITACIONES[inicio:] + INVITACIONES[:inicio]
                           if not _parecido_cierre(_norm_cierre(i), usados)), "")
        capa["n_invitacion"] = int(capa.get("n_invitacion") or 0) + 1
        # N17: la invitación entra después del tope de 45 palabras; si no cabe,
        # va el cierre corto (si no se usó hace poco) o ninguno.
        if invitacion and meta_intencion.palabras(cuerpo + "\n\n" + invitacion) > meta_intencion.MAX_PALABRAS:
            corto = CIERRE_CORTO if not _parecido_cierre(_norm_cierre(CIERRE_CORTO), usados) else ""
            cabe = corto and meta_intencion.palabras(cuerpo + "\n\n" + corto) <= meta_intencion.MAX_PALABRAS
            invitacion = corto if cabe else ""
        logger.info("capa_intencion cierre_omitido turno=%s", turno)
        reply = cuerpo + ("\n\n" + invitacion if invitacion else "")
        cierre = invitacion
    if cierre:
        recientes.append({"t": turno, "c": _clave_pregunta(cierre)[0]})
    elif _clave_pregunta(reply)[1] and reply.rstrip().endswith("?"):
        # Sin cierre separable (la pregunta es el mensaje): igual cuenta.
        recientes.append({"t": turno, "c": _clave_pregunta(reply)[0]})
    capa["cierres"] = recientes[-6:]
    capa["penultima"] = capa.get("ultima") or ""
    return reply


# N14: el consentimiento corto (y su variante para hablar con una persona).
LEGAL_FRAGMENTO = "te pediré datos personales"
# Pasos cuya pregunta de retoma se puede omitir (los botones del paso siguen a
# la vista); en los de dato, el cliente necesita saber qué se le pide.
PASOS_CIERRE_OPCIONAL = ("inicio", "arbol", "agregar_servicio", "tras_solicitud")


def duda_segura_cierres() -> tuple:
    from . import duda_segura
    return duda_segura.CIERRES


def _que_esta_viendo(sesion) -> Optional[str]:
    idea = sesion.idea or {}
    if idea.get("clave"):
        categoria, sid = idea["clave"].split(":", 1)
        servicio = catalogo.obtener_servicio(categoria, sid) or {}
        return f"el servicio «{servicio.get('nombre')}»" if servicio.get("nombre") else None
    if sesion.arbol_resultado and sesion.arbol_resultado.get("nombre"):
        return f"el servicio «{sesion.arbol_resultado['nombre']}»"
    if sesion.arbol_categoria:
        return f"los servicios de «{catalogo.nombre_categoria(sesion.arbol_categoria)}»"
    return None


def _asegurar_arbol(sesion) -> None:
    """Para cotizar una idea fuera del árbol: con servicios ya elegidos se
    agrega como otro; si no, se abre el árbol (sin mostrar el menú)."""
    cm = _manager()
    if sesion.en_arbol:
        return
    if sesion.servicios_acumulados:
        sesion.en_arbol = True
        sesion.arbol_paso = "agregar_servicio"
        cm._avanzar_arbol_agregar_servicio(sesion, cmod.SENTINEL_AGREGAR_SERVICIO)
    else:
        cm.iniciar_arbol(sesion)
    if sesion.necesidad:
        sesion.necesidad["usada"] = True


def _idea(sesion, texto: str, intencion: it.Intencion) -> dict:
    # La idea se entiende con el léxico (idea_primero.py), sin listas de
    # servicios para elegir. Lo de abajo queda para los pasos que no la aceptan.
    if sesion.en_arbol and faq_aprobada.es_pregunta(texto) and not idea_primero.describe_trabajo(texto):
        # "¿Con qué material trabajan las cocinas?": es una duda, no un pedido.
        return _pregunta(sesion, texto)
    if idea_primero.acepta_idea(sesion) and (idea_primero.entender(texto) or extraer_espacio(texto)):
        return idea_primero._idea(sesion, texto)
    if idea_primero._a_mitad_de_servicio(sesion) and idea_primero.entender(texto):
        return idea_primero._anotar_para_despues(sesion, texto)
    cm = _manager()
    espacio = extraer_espacio(texto)
    reconocimiento = frase_reconocimiento(texto, espacio)
    prefijo = (reconocimiento + " ") if reconocimiento else ""
    _asegurar_arbol(sesion)
    limpio = idea_cliente.quitar_datos_de_contacto(texto)
    seguros, dudosos = idea_cliente.servicios_por_regla(limpio)
    servicios_modelo = [s for s in intencion.servicios if s in idea_cliente.catalogo_servicios()]
    if not seguros and servicios_modelo and intencion.origen.startswith("llm"):
        seguros = servicios_modelo[:3]
    # Idea amplia de un espacio ("cotiza los interiores de mi casa"): UNA
    # pregunta de aclaración con atajos, en vez de adivinar.
    if not seguros and (espacio.get("tipo") or espacio.get("alcance")) and not \
            cm._proyecto_especial(limpio) and not cmod.OBJETOS_FUERA_DE_CATALOGO_REGEX.search(rv.normalizar(limpio)):
        atajos = ATAJOS_EXTERIORES if espacio.get("alcance") == "exteriores" else ATAJOS_INTERIORES
        atajos = [c for c in atajos if c in idea_cliente.catalogo_servicios()]
        # Las medidas del lote no son el área a pintar o enchapar: no se usan
        # como área del servicio (se pregunta en su paso).
        sesion.idea = {"etapa": "elegir", "servicios": [], "dudosos": [atajos], "area": None,
                       "plazo_dias": idea_cliente.plazo_por_regla(limpio), "detalles": limpio[:300],
                       "origen": "capa", "orden": {}}
        r = cm._siguiente_paso_idea(sesion)
        alcance = espacio.get("alcance") or "tu proyecto"
        r["respuesta"] = prefijo + TEXTO_ACLARAR_IDEA.format(alcance=alcance)
        return r
    r = cm._procesar_idea(sesion, limpio)
    if r.get("estado") != "pregunta_rag":
        r["respuesta"] = prefijo + r["respuesta"]
    return r


def _nombre_desde_pregunta(texto: str) -> str:
    """"¿cuánto cuesta pintar una reja?" -> "Pintar una reja"."""
    limpio = re.sub(r"^[¿\s]+", "", texto or "")
    limpio = re.sub(
        r"^(hola[,\s]+)?(me puedes |me pueden |puedes |pueden )?(cotizar(me)?|necesito (el )?precio (para|de)|"
        r"que necesito para|qu[eé] necesito para|cu[aá]nto (cuesta|vale|sale|se me va|me cuesta|me vale)( para)?|"
        r"cu[aá]l es el precio (de|para)|precio (de|para)|quiero saber el precio (de|para|del))\s+",
        "", limpio, flags=re.IGNORECASE)
    # "... y me puedes hacer la cotización": esa cola no es parte del trabajo.
    limpio = re.sub(r"[\s,]+y\s+(me\s+)?(puedes|pueden|podrias|podrías|haces|hacen|das|dan|cotiz)\b.*$", "",
                    limpio, flags=re.IGNORECASE)
    # "en hierro una reja de 12 metros" -> "Reja de 12 metros (en hierro)".
    limpio = re.sub(r"^((quiero|quisiera|necesito|me gustar[ií]a|deseo|toca|tengo que|hay que)\s+)?"
                    r"(que (me|nos) (hagan|hicieran|construyan|pongan|instalen|arreglen|cambien|coticen)\s+)?",
                    "", limpio, flags=re.IGNORECASE)
    norm = rv.normalizar(limpio)
    objeto = cmod.OBJETOS_FUERA_DE_CATALOGO_REGEX.search(norm)
    if objeto and objeto.start() > 0 and not _manager()._VERBO_OBRA_REGEX.search(norm[:objeto.start()]):
        antes = re.sub(r"\b(una?|el|la|los|las|unos|unas|mi|su)\s*$", "", norm[:objeto.start()]).strip(" ,")
        limpio = norm[objeto.start():] + (f" ({antes})" if antes else "")
    return _manager()._nombre_trabajo_especial(limpio)


def _fuera_de_catalogo(sesion, texto: str) -> dict:
    cm = _manager()
    _asegurar_arbol(sesion)
    limpio = idea_cliente.quitar_datos_de_contacto(texto)
    no_ofrecido = no_ofrecido_en(limpio)
    if no_ofrecido:
        # Único caso en que se dice "no lo ofrecemos": está en la lista explícita.
        sesion.idea = None
        texto_paso, opciones, selector = paso_actual(sesion)
        return _resp(f"Ese trabajo ({no_ofrecido}) no lo ofrecemos en p8. Si quieres, cuéntame otro trabajo "
                     "que necesites." + ("\n\n" + texto_paso if texto_paso else ""), opciones, selector)
    especial = cm._proyecto_especial(limpio)
    if especial:
        return cm._ofrecer_personalizado(sesion, limpio, *especial)
    return cm._ofrecer_personalizado(sesion, limpio, _nombre_desde_pregunta(limpio))


def no_ofrecido_en(texto: str) -> Optional[str]:
    """Palabra de settings.CHATBOT_NO_OFRECIDOS que aparece en el texto (vacía
    por defecto: entonces nunca se dice "no ofrecemos")."""
    norm = rv.normalizar(texto or "")
    for palabra in getattr(settings, "CHATBOT_NO_OFRECIDOS", []) or []:
        if palabra and re.search(rf"\b{re.escape(rv.normalizar(palabra))}\b", norm):
            return palabra
    return None


def _seguir_aqui(sesion) -> dict:
    if sesion.en_arbol or sesion.en_contacto:
        texto, opciones, selector = paso_actual(sesion)
        extra = []
        if sesion.en_arbol and sesion.arbol_paso in cmod.PASOS_MENU_ARBOL and not sesion.idea and not any(
                o.get("value") == cmod.SENTINEL_CONTAR_IDEA for o in opciones or []):
            extra = [{"label": cmod.ETIQUETA_CONTAR_IDEA, "value": cmod.SENTINEL_CONTAR_IDEA}]
        return _resp("Listo, sigamos. Puedes tocar una opción o escribirme con tus palabras lo que necesitas.\n\n"
                     + texto, (opciones or []) + extra, selector)
    if sesion.finalizada:
        return _resp("Listo. Pregúntame lo que necesites sobre tu solicitud.", None, estado="finalizado")
    sesion.en_arbol = True
    _manager().reanudar_o_iniciar_arbol(sesion)
    sesion.idea = {"etapa": "esperando"}
    return _resp("Listo. " + cmod.MENSAJE_PIDE_IDEA, [cmod._opcion_volver()])


def _ir_a_contacto(sesion, capa: dict, origen: str = "boton", texto: str = "") -> dict:
    """Pedir una persona (botón, modelo o reglas): la escalera de contacto
    SIN cotización (contacto_persona.iniciar_persona). El botón va directo a
    los datos (E2); lo escrito pasa primero por E1. Nunca arma la solicitud,
    ni muestra el resumen, precios o "Servicio por definir"."""
    return contacto_persona.iniciar_persona(sesion, capa, origen, texto)()


def _respuesta_limpia(sesion, texto: str) -> bool:
    """¿El texto es una respuesta limpia al dato del paso? (nivel 2)."""
    campo = decision_modelo.CAMPO_DE_PASO.get(decision_modelo.paso_de(sesion))
    try:
        return bool(campo and decision_modelo.dato_limpio(sesion, campo, texto))
    except Exception:
        return False


def _repeticiones(capa: dict, paso_antes: str, texto: str) -> int:
    """Cuántas veces seguidas repitió (casi) el mismo mensaje en este paso."""
    previo = capa.get("repeticion") or {}
    if previo.get("paso") != paso_antes or not meta_intencion.es_repeticion(previo.get("texto"), texto):
        return 0
    return int(previo.get("n") or 0) + 1


NOMBRE_POR_DEFINIR = "Servicio por definir"


def _hay_trabajo(sesion) -> bool:
    """¿Ya hay un trabajo elegido (en curso o en la solicitud)?"""
    return bool(getattr(sesion, "arbol_resultado", None) or getattr(sesion, "servicios_acumulados", None))


def _aclarar(sesion, texto: str, capa: dict) -> dict:
    """Ambigua: pregunta de aclaración distinta cada vez; a la tercera, la
    explicación del paso con un ejemplo (la oferta de una persona la decide
    _despues, con la política de ayuda_turno)."""
    bucle = capa.get("bucle") or {}
    n = int(bucle.get("n") or 0) + 1 if bucle.get("paso") == clave_paso(sesion) else 1
    paso, opciones, selector = paso_actual(sesion)
    if re.search(r"mano de obra|material", rv.normalizar(texto)) and sesion.arbol_paso != "preferencia_precio":
        # "Solo mano de obra" escrito antes de tiempo: se le dice cuándo se pregunta.
        if (sesion.idea or {}).get("etapa") == "paquete":
            return _resp("Eso te lo pregunto justo después. Primero: ¿quieres cotizar el paquete completo o "
                         "solo una parte?", opciones)
        return _resp("Lo de los materiales (si los pones tú o los incluimos) te lo pregunto apenas elijas el servicio.\n\n" + paso,
                     opciones, selector)
    if n >= 3:
        simple, ejemplo = ayuda_turno.explicacion(sesion)
        return _resp(f"Probemos así: {simple} Por ejemplo, {ejemplo}\n\n{paso}", opciones, selector)
    ultima = capa.get("ultima")
    if _hay_trabajo(sesion) and paso:
        # N18 (Parte 2.1): el trabajo ya está anotado; solo se repite el paso.
        return _resp(ACLARACION_CON_TRABAJO + "\n\n" + paso, opciones, selector)
    candidatas = [a for a in ACLARACIONES[:-1] if a != ultima]
    frase = candidatas[(n - 1) % len(candidatas)]
    extra = []
    if n >= 2:
        if sesion.arbol_paso in cmod.PASOS_MENU_ARBOL and not sesion.idea:
            extra.append({"label": cmod.ETIQUETA_CONTAR_IDEA, "value": cmod.SENTINEL_CONTAR_IDEA})
    valores = {o.get("value") for o in opciones or []}
    return _resp(frase, (opciones or []) + [o for o in extra if o["value"] not in valores], selector)


# ---------------------------------------------------------------------------
# Después de responder: anti-bucle, anti-repetición, memoria de la capa
# ---------------------------------------------------------------------------
NO_RECONOCI = "No reconocí esa opción."
SIN_RESOLVER = (it.AMBIGUA, it.FRUSTRACION)


def _despues(session, message: str, resultado: dict, intencion: Optional[it.Intencion], paso_antes: str,
             opciones_antes: Optional[list], por_modelo: Optional[str] = None) -> dict:
    from . import router
    sesion = router._cargar_sesion_fsm(session)
    capa = dict(sesion.capa or {})
    reply = resultado.get("reply") or ""
    texto = (message or "").strip()
    libre = intencion is not None
    etiquetas = [o["label"] for o in opciones_antes or []]

    # El texto legal largo se muestra una sola vez por sesión; después, una
    # línea con el enlace a la política.
    legal = _manager()._texto_autorizacion_datos()
    if legal in reply:
        if capa.get("legal_visto"):
            reply = reply.replace(legal, _autorizacion_corta())
            resultado = {**resultado, "reply": reply}
        capa["legal_visto"] = True

    # "No reconocí esa opción" solo si el texto parece un intento de elegir una.
    if libre and NO_RECONOCI in reply and not it.parece_intento_de_opcion(texto, etiquetas):
        r = _aclarar(sesion, texto, capa)
        resultado = {**resultado, "reply": r["respuesta"], "options": r["options"],
                     "selector": r.get("selector")}
        reply = resultado["reply"]

    paso_despues = clave_paso(sesion)
    sin_resolver = libre and (intencion.intencion in SIN_RESOLVER or NO_RECONOCI in reply) \
        and paso_despues == paso_antes
    bucle = capa.get("bucle") or {}
    if sin_resolver:
        n = int(bucle.get("n") or 0) + 1 if bucle.get("paso") == paso_antes else 1
        capa["bucle"] = {"paso": paso_antes, "n": n}
    elif paso_despues != bucle.get("paso") or (libre and intencion.intencion in (
            it.IDEA_PROYECTO, it.PEDIR_HUMANO, it.FUERA_DE_CATALOGO, it.VOLVER_O_CORREGIR)):
        # Avanzó de paso o el cliente dijo algo que se pudo atender: de cero.
        # (Una pregunta o una charla en el mismo paso no reinician la cuenta.)
        capa.pop("bucle", None)

    # Persona como último recurso (ayuda_turno): tras TURNOS_SIN_AVANCE
    # turnos escritos sin avance real, con el tope por sesión y por turnos, y
    # solo en un turno que tampoco se resolvió (molestia, ayuda, ambiguo): no
    # en uno constructivo como "quiero cotizar".
    if libre and it.pide_humano(texto):
        # P3: si escribió que quiere hablar con alguien (aunque lo atienda el
        # asesor), no se le vuelve a ofrecer una persona.
        capa["pidio_persona"] = True
    neutral = (not libre or intencion.intencion in (it.PREGUNTA, it.CHARLA, it.PEDIR_HUMANO)
               or (intencion.regla or "") == "ayuda_despedida")
    sin_avance = ayuda_turno.contar_avance(sesion, capa, libre, neutral)
    if libre and not neutral and sin_avance >= ayuda_turno.TURNOS_SIN_AVANCE:
        # Para la alerta "sin avance" del panel (apps/chatbot/alertas.py).
        capa["sin_avance_max"] = max(int(capa.get("sin_avance_max") or 0), sin_avance)
    if (libre and sin_avance >= ayuda_turno.TURNOS_SIN_AVANCE and not neutral
            and (intencion.intencion in SIN_RESOLVER or NO_RECONOCI in reply)
            and ayuda_turno.puede_ofrecer_persona(sesion, capa)
            and SENTINEL_CAPA_PERSONA not in [o.get("value") for o in resultado.get("options") or []]):
        resultado = ayuda_turno.oferta_persona(sesion, capa, resultado)
        reply = resultado["reply"]

    # Respaldo honesto (5a): «una persona del equipo te lo confirma» va con
    # el botón para pedirla (y los del paso).
    from . import duda_segura
    indice = duda_segura.indice_respaldo(reply)
    if indice is not None:
        resultado = {**resultado, "options": meta_intencion.con_salida(resultado.get("options"), ETIQUETA_PERSONA)}
        usados = [i for i in (capa.get("respaldos") or []) if i != indice]
        capa["respaldos"] = (usados + [indice])[-len(duda_segura.RESPALDOS):]

    # Máximo 45 palabras con un dato aprobado largo: el cierre suelto ("Cuando
    # quieras, cuéntame qué te gustaría hacer.") pasa a uno corto o se quita.
    if libre and meta_intencion.palabras(reply) > meta_intencion.MAX_PALABRAS and legal not in reply \
            and "\n\n" in reply:
        cuerpo, cierre = reply.rsplit("\n\n", 1)
        pregunta = _clave_pregunta(cierre)[1]
        if _es_cierre_suelto(cierre):
            corto = cuerpo + "\n\n" + CIERRE_CORTO
            reply = corto if meta_intencion.palabras(corto) <= meta_intencion.MAX_PALABRAS else cuerpo
            resultado = {**resultado, "reply": reply}
        elif pregunta and pregunta != cierre.strip() and len(cierre.split()) <= 30 and "una persona" not in cierre:
            # "Cuando quieras, seguimos… ¿Agregamos otro servicio…?": solo la pregunta.
            corto = cuerpo + "\n\n" + pregunta
            if decision_modelo.paso_de(sesion) not in PASOS_CIERRE_OPCIONAL:
                reply = corto  # paso de dato: la pregunta pendiente siempre queda
            else:
                if meta_intencion.palabras(corto) > meta_intencion.MAX_PALABRAS:
                    corto = cuerpo + "\n\n" + CIERRE_CORTO
                reply = corto if meta_intencion.palabras(corto) <= meta_intencion.MAX_PALABRAS else cuerpo
            resultado = {**resultado, "reply": reply}

    # Un mensaje, una idea, una pregunta (5b): si la respuesta a un mensaje
    # libre trae pegada la pregunta completa del paso y pasa de 45 palabras,
    # la pregunta va en una frase (los botones y el selector no cambian). El
    # texto legal completo (la primera vez) no se toca.
    if libre and meta_intencion.palabras(reply) > meta_intencion.MAX_PALABRAS and legal not in reply:
        paso_txt, _, _ = paso_actual(sesion)
        if paso_txt and paso_txt.strip() in reply and reply.strip() != paso_txt.strip():
            corto = reply.replace(paso_txt.strip(), meta_intencion.reformulacion(sesion))
            if meta_intencion.palabras(corto) < meta_intencion.palabras(reply):
                reply = corto
                resultado = {**resultado, "reply": reply}

    # Cierre sin repetición (Parte 3): la misma pregunta de retoma no se
    # agrega si ya cerró uno de los dos mensajes anteriores (máximo una vez
    # cada 3 turnos); en su lugar, la respuesta sola o una invitación abierta
    # distinta (tras preguntas de la empresa seguidas).
    # Solo en pasos de navegación (inicio, menú, agregar servicio, después de
    # la solicitud): en un paso de dato (zona, nombre, correo…) la pregunta
    # pendiente se mantiene, con otra redacción (decision_modelo.pregunta_corta).
    reply = _sin_cierre_repetido(sesion, capa, reply,
                                 libre and decision_modelo.paso_de(sesion) in PASOS_CIERRE_OPCIONAL, intencion, texto)
    if reply != (resultado.get("reply") or ""):
        resultado = {**resultado, "reply": reply}

    # Memoria de repetición (parte 4): texto y paso de este mensaje.
    if texto and not texto.startswith("__"):
        repetidas = _repeticiones(capa, paso_antes, texto)
        capa["repeticion"] = {"texto": idea_cliente.quitar_datos_de_contacto(texto)[:200], "paso": paso_antes,
                              "n": repetidas}

    # Nunca el mismo texto dos veces seguidas. N24: salvo el texto fijo de la
    # etapa cerrada (post_envio.TEXTO_CERRADA), que se repite tal cual, sin
    # «Sigo aquí contigo.» delante.
    from . import post_envio
    if reply and reply == capa.get("ultima") and reply != post_envio.TEXTO_CERRADA:
        resultado = {**resultado, "reply": _variante(reply, sesion, resultado)}
        reply = resultado["reply"]

    capa["ultima"] = reply
    # Decisión del turno (G25): la que marcó el manejador o la de siempre.
    capa["decision"] = traza_turno.decision_del_turno() or _decision_por_defecto(intencion, por_modelo, reply)
    capa["valores"] = [o.get("value") for o in resultado.get("options") or []][:20]
    capa["opciones_vistas"] = [{"label": o.get("label"), "value": o.get("value")}
                               for o in resultado.get("options") or [] if o.get("value")][:20]
    # Para el turno siguiente: un "sí"/"no" corto responde ESTA pregunta, y
    # las etiquetas que quedan atrás se reconocen si las escribe (ayuda_turno).
    ayuda_turno.registrar_si_no(capa, reply, resultado.get("options"), sesion.contador_turnos)
    ayuda_turno.recordar_opciones(capa, resultado.get("options"))
    # Contexto del turno (preguntas_turno): servicio actual, última pregunta
    # del asistente y última petición del cliente.
    sesion.capa = capa
    peticion = (intencion.regla if intencion and intencion.regla in (
        preguntas_turno.PREGUNTA_PRECIO, preguntas_turno.INSISTE_PRECIO, preguntas_turno.POR_QUE_DATO)
        else (intencion.intencion if intencion else None))
    preguntas_turno.actualizar_contexto(sesion, texto, peticion, resultado)
    capa = dict(sesion.capa or {})
    if libre:
        anteriores = list(capa.get("anteriores") or [])
        anteriores.append(idea_cliente.quitar_datos_de_contacto(texto)[:200])
        capa["anteriores"] = anteriores[-MAX_ANTERIORES:]
        # Memoria corta para las salvaguardas de necesita_modelo y el
        # historial (enmascarado al enviarlo) del entendimiento por modelo.
        decision_modelo.despues_del_turno(capa, texto, reply, intencion, por_modelo)
    sesion.capa = capa
    _registrar_frustracion(session, capa)
    session.intake_state = {**(session.intake_state or {}), "capa": capa}
    return resultado


def _autorizacion_corta() -> str:
    """La autorización de datos tras haber leído ya el texto completo (6b):
    una línea, sin repetir el aviso de la nube (va una sola vez, en el texto
    completo)."""
    return contacto_persona.RECUERDA_AUTORIZACION.format(url=_manager().url_politica)


VARIANTE_APOYO = "Sigo aquí contigo."
VARIANTE_APOYO_2 = "Te lo dejo de nuevo:"


def _variante(reply: str, sesion, resultado: dict) -> str:
    """Otra forma de decir lo mismo (el cliente ya leyó ese texto). N36 (Parte
    5): nunca recorta el cuerpo: una frase de apoyo delante y el texto
    COMPLETO (listas, cifras y la pregunta final). Antes se quedaba con la
    primera línea («…tras la visita técnica:» sin la lista)."""
    # N45 (4c): sin «Sigo aquí contigo.» delante (no hay lógica de pausa
    # larga): la respuesta repetida va tal cual, sin prefijo; las reglas del
    # conductor evitan repetirla (conductor_memoria).
    salida = reply
    # Sin prefijo, la variante quita el acuse corto del principio («Listo,
    # sigamos.», «Perfecto.»): el cuerpo y la pregunta quedan completos.
    acuse = re.match(r"^\s*[¡]?[^.!?¿\n]{1,25}[.!]\s+(?=\S)", salida)
    if acuse and len(acuse.group(0).split()) <= 3 and "?" in salida[acuse.end():]:
        salida = salida[acuse.end():]
    # N24: si hay un paso pendiente (p. ej. el nombre en la toma de datos),
    # la variante no lo pierde.
    from . import conductor_validador
    paso, _, _ = paso_actual(sesion)
    if paso and salida.rstrip().endswith(paso.strip()):
        # N45 (4c): sin el prefijo, la variante no repite la pregunta del paso
        # al final si el texto ya pregunta otra cosa («¿Me lo escribes completo?»).
        cuerpo = salida.rstrip()[: -len(paso.strip())].rstrip()
        if "?" in cuerpo:
            return cuerpo
    if paso and conductor_validador.norm(paso) not in conductor_validador.norm(salida):
        if not (conductor_validador.campos_preguntados(paso) & conductor_validador.campos_preguntados(salida)):
            salida += f"\n\n{paso}"
        elif salida == reply and salida[:1].isupper():
            # N46 (8, c128): el texto ya pide ese dato con otras palabras
            # («Escríbeme tu celular o tu correo»): sin la pregunta del paso
            # (sería otra pregunta); para no repetir idéntico, «Como te decía, …».
            salida = f"Como te decía, {salida[:1].lower()}{salida[1:]}"
    return salida


def _registrar_frustracion(session, capa: dict) -> None:
    """Nivel y motivo en la sesión (para alertas futuras del panel)."""
    frustracion = capa.get("frustracion")
    if not frustracion:
        return
    nivel = int(frustracion.get("nivel") or 0)
    if nivel > int(getattr(session, "frustracion_nivel", 0) or 0):
        session.frustracion_nivel = nivel
        session.frustracion_motivo = (frustracion.get("motivo") or "")[:40]


def molestia_reciente(sesion) -> bool:
    """Para el router: tras una molestia no se muestra el cierre comercial."""
    frustracion = (sesion.capa or {}).get("frustracion") or {}
    turno = frustracion.get("turno")
    return turno is not None and sesion.contador_turnos - int(turno) <= TURNOS_SIN_GANCHO_TRAS_MOLESTIA
