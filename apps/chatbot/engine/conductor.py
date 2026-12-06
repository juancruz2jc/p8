# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/conductor.py
# -----------------------------------------------------------------------------
# MODO CONDUCTOR (LLM_MODO="conductor"; docs/modo_conductor.md, «Reparto»).
# El MODELO conduce la conversación del proyecto (también el saludo): entiende,
# responde, pregunta datos del proyecto y propone la cotización. Las REGLAS
# conducen la FASE DE DATOS (conductor_datos; orden en conductor_config):
# consentimiento → nombre → teléfono → correo → mapa → resumen → envío.
# - decidir(): el turno en modo conductor. Devuelve {"regla", "respuesta"}
#   (la responde el conductor) o {"regla", "mensaje"} (sigue el flujo de
#   siempre con ese texto: botones, pin del mapa, el dato del paso ya
#   validado por formato, persona, despedida o salida).
# - Oferta: proponer_cotizacion válido -> «¿Seguimos con la cotización?» con
#   Sí / Todavía no (regla). «Sí» (o pedir cotizar o agendar) abre la fase de
#   datos; «Todavía no» vuelve a conversar y no se insiste sin datos nuevos.
# - Fase de datos: el texto que no responde el paso es un desvío. En un paso
#   CERRADO (conductor_config.CAMPOS_SIN_PREGUNTAS) respuesta fija y la duda
#   se guarda (la responde el modelo tras confirmar el resumen); en uno
#   ABIERTO responde el modelo y el paso se retoma UNA vez. Al segundo desvío
#   en el mismo paso, se ofrece una persona.
# - Red de seguridad: si el modelo falla tras el reintento, UNA frase honesta
#   (conductor_config.RED_SEGURIDAD), sin manejadores que interpreten el texto;
#   a la segunda seguida, una persona.
# - N14: políticas sin respaldo (conductor_politicas: entrada y salida), el
#   precio sin medidas (respuesta guiada + «Seguir con la cotización» /
#   «Hablar con una persona», conductor_persona), la visita «por coordinar»,
#   «¿para cuándo quedó la visita?» desde el estado, despedidas según el
#   estado, el nombre con la marca {nombre}, un texto por motivo de rechazo y
#   la persona como último recurso (guarda en despues: una oferta cada
#   conductor_config.VENTANA_PERSONA turnos, solo en los casos permitidos).
# - despues(): tras CUALQUIER turno: modo, historial, dudas tras el resumen.
# Rechazos: capa["conductor"]["rechazos"] y el registro (acción propuesta,
# modo y motivo; sin datos personales).
# Probar: python manage.py test apps.chatbot.test_conductor tests.guiones.test_conductor_guiones
# =============================================================================
"""Modo conductor: el modelo conversa, el código decide lo concreto y valida."""

import logging
import re
from contextvars import ContextVar
from typing import Optional

from django.conf import settings

from . import conductor_config as cfg
from . import conductor_datos as cd
from . import conductor_persona as cp
from . import conductor_politicas as pol
from . import conductor_estado as ce
from . import conductor_modelo as cmod
from . import conductor_modos as modos
from . import conductor_validador as vd
from . import traza_turno

logger = logging.getLogger(__name__)

MAX_HISTORIAL = 6
MAX_RECHAZOS = 30

# Pregunta canónica de cada dato (la agrega el código con preguntar_dato).
PREGUNTAS = {
    "servicio": "¿Qué trabajo quieres hacer?",
    "cantidad": "¿Cuántas unidades son?",
    "medida": "¿Más o menos cuánto mide? Si no lo sabes, lo medimos en la visita.",
    "zona": "¿Es zona urbana o rural?",
    "referencia": "¿Alguna referencia para llegar?",
    "plazo": "¿Para cuándo te gustaría tenerlo listo?",
    "espacio": "¿En qué espacio es: casa, apartamento, local...?",
}
PREGUNTA_MEDIDA_LINEAL = "¿Más o menos cuántos metros de largo son? Si no lo sabes, lo medimos en la visita."

# Tras despedirse (o con el contacto con una persona ya hecho) estas reglas
# no reabren un paso: «ok», «gracias», «sí», «no», un dato suelto.
REGLAS_SIN_REABRIR = ("si_no", "despedida", "salida", "formato")
CIERRES = ("Con gusto. Si necesitas algo más, aquí estoy.",
           "Listo. Cuando quieras retomar, escríbeme.")

_PIN = re.compile(r"^\s*(?:ubicacion:\s*-?\d|📍)")
_SALIDA = re.compile(r"\b(?:no quiero (?:hablar|seguir|conversar)(?: mas)?|ya no quiero (?:hablar|seguir)|"
                     r"no (?:hablo|sigo|escribo|converso) mas|"
                     r"dejemos(?:lo)? (?:asi|hasta aqui)|no me escribas mas)\b")


# Frases que no van pegadas a una respuesta normal (N14, puntos 6 y 7).
_FRASE_PERSONA = re.compile(r"\s*(?:Si (?:lo )?prefieres|Si quieres),?\s+(?:que\s+)?una persona del equipo[^.!?]*[.!?]",
                            re.IGNORECASE)
_FRASE_CANAL = re.compile(r"[^.!?]*\b(?:te|lo|la)\s+(?:contactar\w*|llamar\w*|escribir\w*)\s+por\s+"
                          r"(?:tel[eé]fono|whatsapp|correo|celular)[^.!?]*[.!?]", re.IGNORECASE)
_SIN_HORARIO = re.compile(r"\b(?:no puedo (?:en )?ningun\w*|ningun\w* (?:horario |dia |de esos )?me sirve|"
                          r"no me sirve ningun\w*|otro dia|otra fecha|no puedo (?:ese|los|el) (?:dia|lunes)|"
                          r"no puedo los lunes|ningun horario)\b")
_PIDE_PRECIO = re.compile(r"\b(?:cuanto (?:cuesta|cuestan|vale|valen|sale|salen|cobran|me cobran|me sale|me saldria|"
                          r"costaria|valdria|seria|es)|precios?|valor|costos?|tarifas?)\b")
_PREGUNTA_VISITA = re.compile(r"\b(?:para )?cuando (?:queda|quedo|es|seria|sera|va a ser|vienen|viene|van a venir)\b|"
                              r"\bque dia (?:es|queda|quedo|vienen|viene)\b|\bfecha de (?:la|mi) visita\b")
_AGRADECE = {"bueno", "ok", "okey", "okay", "vale", "listo", "perfecto", "dale", "de", "acuerdo", "entendido",
             "genial", "super", "muchas", "mil", "gracias", "bien", "muy", "esta", "ya", "va"}
_SOLO_PREGUNTO = re.compile(r"\bsolo (?:estaba )?pregunt\w*|\bera (?:solo )?(?:una )?(?:pregunta|duda)\b|"
                            r"\bsolo (?:queria )?(?:saber|averiguar)\b")
_FINALIZA = re.compile(r"^(?:no|nada|nada mas|ya|ya no|no gracias|ya finalizamos|finalicemos|finalizamos|"
                       r"eso es todo|es todo|ya esta|listo|ninguna|no tengo mas|no mas)\b")

_regla: ContextVar = ContextVar("conductor_regla", default=None)
# Una oferta de persona permitida en este turno (los casos de N14, punto 7).
_persona_ok: ContextVar = ContextVar("conductor_persona_ok", default=False)
# Rechazos de un turno que terminó en la red de seguridad: el flujo vuelve a
# leer la sesión, así que se guardan aquí y `despues` los suma al estado.
_rechazos_turno: ContextVar = ContextVar("conductor_rechazos", default=None)


def fijar_regla(regla: Optional[str]) -> None:
    """La regla que decidió este turno (None: el modelo; "red_de_seguridad")."""
    _regla.set(regla)
    if regla is None:
        _rechazos_turno.set(None)


def abrir_turno() -> None:
    """Al empezar el turno: sin regla, sin rechazos y sin permiso para ofrecer
    una persona (lo dan decidir, la red de seguridad o despues)."""
    fijar_regla(None)
    _persona_ok.set(False)


def regla_fijada() -> Optional[str]:
    return _regla.get()


def activo() -> bool:
    """Modo conductor con un modelo disponible. Sin proveedor, el modo
    conductor se comporta como «reglas» (el flujo de siempre)."""
    return getattr(settings, "LLM_MODO", "reglas") == "conductor" and cmod.disponible()


def en_modo_conductor() -> bool:
    return getattr(settings, "LLM_MODO", "reglas") == "conductor"


# ---------------------------------------------------------------------------
# Lo que deciden las reglas (lista cerrada)
# ---------------------------------------------------------------------------
def regla_del_turno(sesion, capa: dict, texto: str, *, es_boton: bool, limpio: bool) -> Optional[str]:
    """El motivo si este turno lo deciden las reglas; None si va al modelo."""
    from . import ayuda_turno, contacto_persona, meta_intencion
    from .rules import regex_validators as rv
    crudo = (texto or "").strip()
    if not crudo or es_boton or crudo.startswith("__"):
        return "evento"
    if _PIN.match(rv.normalizar(crudo)) or crudo.startswith("📍"):
        return "evento_mapa"
    if contacto_persona.activo(capa):
        return "contacto_persona"
    # Un «sí», un «no» o un dato suelto responden a la última pregunta: si la
    # hizo el modelo (fuera del flujo), los entiende el modelo; si la hizo el
    # flujo, las reglas.
    pregunto_modelo = ((capa.get("decision") or {}).get("intencion") == "conductor"
                       and not getattr(sesion, "en_contacto", False) and not getattr(sesion, "en_arbol", False))
    if limpio and not pregunto_modelo:
        return "formato"
    if rv.respuesta_corta(crudo) and not pregunto_modelo:
        return "si_no"
    norm = rv.normalizar(crudo)
    palabras = len(norm.split())
    if meta_intencion.rechaza_persona(crudo):
        return None  # matiz: lo entiende el modelo
    if meta_intencion.pide_persona(crudo) or contacto_persona.pide_canal(crudo):
        return "persona"
    if _SALIDA.search(norm) or meta_intencion.detectar(crudo, sesion) == (meta_intencion.CANCELAR, None):
        return "salida"
    if ayuda_turno.es_despedida(crudo) or (rv.es_despedida(crudo) and palabras <= 5):
        return "despedida"
    return None  # el saludo también lo responde el modelo


# ---------------------------------------------------------------------------
# Turno del modelo
# ---------------------------------------------------------------------------
def _pregunta_de(estado: dict, campo: Optional[str]) -> str:
    if campo == "medida" and (ce.servicio_actual(estado) or {}).get("lineal"):
        return PREGUNTA_MEDIDA_LINEAL
    return PREGUNTAS.get(campo or "", "")


def _registrar_rechazos(estado: dict, motivos: list, tipo: str, accion: str = "", fragmentos=None) -> None:
    """Traza, registro (acción propuesta, modo, motivo y el fragmento que lo
    activó, enmascarado; sin datos personales) y estado."""
    from .rules.idea_cliente import quitar_datos_de_contacto
    for motivo in motivos:
        traza_turno.marcar_descarte(f"conductor_{motivo}")
        fragmento = quitar_datos_de_contacto(str((fragmentos or {}).get(motivo) or ""))[:60]
        logger.info("conductor rechazo=%s tipo=%s accion=%s modo=%s fase=%s fragmento=«%s»", motivo, tipo,
                    accion or "-", estado.get("modo"), estado.get("fase_datos") or "-", fragmento)
    estado["rechazos"] = (list(estado.get("rechazos") or []) + [
        {"turno": estado.get("turnos", 0), "tipo": tipo, "motivo": m, **({"accion": accion} if accion else {})}
        for m in motivos])[-MAX_RECHAZOS:]


def _acciones(estado: dict) -> tuple:
    return cfg.acciones_permitidas(estado.get("modo"), bool(estado.get("fase_datos")))


def _consultar(sesion, capa: dict, estado: dict, texto: str):
    """El modelo + el validador, con UN reintento con la corrección. La
    revisión válida, o None (falló el modelo o dos salidas rechazadas)."""
    from . import conocimiento, detalles_obra, meta_intencion
    nombres = [v for v in [(getattr(sesion, "datos", None) or {}).get("nombre"), cd.retenidos().get("nombre")] if v]
    acciones = _acciones(estado)
    # Políticas (N14, punto 5): el tema de la pregunta y lo aprobado que lo respalda.
    tema = pol.tema_de(texto)
    datos_empresa = list(conocimiento.bloque_datos_empresa(texto))
    for extra in pol.respaldo(tema) + ([cfg.RESPUESTA_MATERIALES] if tema == "materiales" else []):
        if extra not in datos_empresa:
            datos_empresa.append(extra)
    estado["tema_turno"] = tema
    estado["motivos_fallo"] = []
    estado["puede_usar_nombre"] = _puede_usar_nombre(estado)
    contexto = {
        "datos_empresa": datos_empresa,
        "aprobados_estado": ce.aprobados_del_estado(estado),
        "tema": tema,
        "tema_sin_respaldo": bool(tema and tema != "materiales" and not pol.respaldo(tema)),
        "ultima_pregunta": vd.pregunta_final(capa.get("ultima") or ""),
        "es_queja": meta_intencion.queja(texto) is not None,
        # Cifras calculadas por el código desde el mensaje (60 m² = 4 x 15).
        "cifras_extra": [str(detalles_obra.de_capa(capa))],
        "nombres": nombres,
        "acciones": acciones,
        "fase_datos": estado.get("fase_datos"),
        "pregunta_para": lambda accion, campo: _pregunta_de(estado, campo) if accion == "preguntar_dato" else "",
    }
    instruccion = pol.instruccion(tema)
    usuario = cmod.entrada(estado, texto, estado.get("historial"), contexto["datos_empresa"], nombres,
                           acciones=acciones, instruccion_tema=instruccion)
    for intento in range(2):
        salida, fallo = cmod.llamar(usuario, intentos=2 if intento == 0 else 1)
        if salida is None:
            _registrar_rechazos(estado, [f"modelo_{fallo}"], "modelo")
            estado["motivos_fallo"] = [f"modelo_{fallo}"]
            return None
        contexto["ultimo_intento"] = intento == 1
        revision = vd.validar(salida, estado, texto, contexto)
        if revision.descartadas:
            _registrar_rechazos(estado, revision.descartadas, "actualizacion", revision.accion)
        if revision.ok:
            return revision
        _registrar_rechazos(estado, revision.motivos, "respuesta", revision.accion, revision.fragmentos)
        estado["motivos_fallo"] = list(revision.motivos)
        if intento == 0:
            usuario = cmod.entrada(estado, texto, estado.get("historial"), contexto["datos_empresa"], nombres,
                                   correccion=vd.correccion(revision.motivos, acciones, revision.faltan),
                                   acciones=acciones, instruccion_tema=instruccion)
    logger.info("conductor red_de_seguridad modo=%s", estado.get("modo"))
    return None


def atender(session, sesion, capa: dict, texto: str, opciones: Optional[list], paso_texto: str) -> Optional[dict]:
    """El turno del modelo fuera de la fase de datos: {"respuesta", "options",
    "selector"}, o None si el modelo falló (la red de seguridad la pone decidir)."""
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    estado["fase_datos"] = None
    if estado["modo"] in (modos.CONTACTO, modos.CERRADA):
        from . import contacto_persona
        if not contacto_persona.activo(capa):
            # Texto libre nuevo tras el contacto o la despedida: se vuelve a explorar.
            modos.aplicar(estado, modos.TEMA_NUEVO)
    revision = _consultar(sesion, capa, estado, texto)
    if revision is None:
        ce.guardar(capa, estado)
        sesion.capa = capa
        return None
    estado["fallos_seguidos"] = 0
    respuesta = _aplicar(sesion, capa, estado, revision, opciones, paso_texto, texto)
    traza_turno.marcar_decision(3, "conductor", revision.plan["accion"],
                                campos=[a["campo"] for a in revision.actualizaciones])
    return respuesta


def _aplicar_actualizaciones(sesion, estado: dict, actualizaciones: list) -> set:
    """Datos del proyecto en la ficha (dichos). Una referencia va a su campo
    del flujo (o, sin autorización, solo a la memoria de conductor_datos)."""
    llenos = set()
    for act in actualizaciones:
        nombre, valor, evidencia = act["campo"], act["valor"], act["evidencia"]
        if nombre == "servicio":
            ce.agregar_servicio(estado, valor, ce.DICHO, evidencia)
        elif nombre in ce.CAMPOS_SERVICIO:
            destino = (ce.agregar_servicio(estado, act["servicio"], ce.DICHO, evidencia) if act.get("servicio")
                       else ce.servicio_actual(estado))
            if destino is None:
                _registrar_rechazos(estado, ["sin_servicio"], "actualizacion")
                continue
            destino[nombre] = ce.campo(valor, ce.DICHO, evidencia)
        elif nombre == "referencia":
            if ce.sabido(estado["general"].get("consentimiento")):
                sesion.datos.setdefault("referencia", valor + cd.NOTA_REFERENCIA)
            else:
                cd.retener(referencia=valor)
        else:
            estado["general"][nombre] = ce.campo(valor, ce.DICHO, evidencia)
        llenos.add(nombre)
    return llenos


def _firma(estado: dict) -> str:
    """Lo que se sabe del proyecto: si cambia, hay información nueva."""
    import json
    servicios = [[s["clave"], (s.get("medida") or {}).get("valor"), (s.get("cantidad") or {}).get("valor")]
                 for s in estado["servicios"]]
    general = {n: (estado["general"].get(n) or {}).get("valor") for n in ("ubicacion", "plazo", "espacio")}
    return json.dumps([servicios, general], sort_keys=True, default=str)


def _aplicar(sesion, capa: dict, estado: dict, revision, opciones: Optional[list], paso_texto: str,
            texto: str = "") -> dict:
    from . import meta_intencion
    plan = dict(revision.plan)
    # La persona solo si el cliente la pidió o se quejó (N14, punto 7): nunca
    # pegada a una respuesta normal.
    pidio = bool(texto) and (meta_intencion.pide_persona(texto) or meta_intencion.queja(texto) is not None)
    if not (plan["accion"] == "ofrecer_persona" and pidio):
        plan["respuesta"] = _FRASE_PERSONA.sub("", plan["respuesta"]).strip() or plan["respuesta"]
    plan["respuesta"] = con_nombre(sesion, estado, plan["respuesta"])
    llenos = _aplicar_actualizaciones(sesion, estado, revision.actualizaciones)
    if (llenos & {"servicio"}) and estado["modo"] in (modos.CONTACTO, modos.ENVIADA, modos.CERRADA):
        modos.aplicar(estado, modos.TEMA_NUEVO)
    ce.espejo_detalles(capa, estado)
    ce.espejo_idea(sesion, estado)
    partes = [plan["respuesta"]]
    botones = None
    # El barrio, la ciudad o una referencia dichos antes de tiempo: se avisa
    # UNA vez que el punto exacto se marca en el mapa más adelante.
    if ("ubicacion" in llenos or "referencia" in llenos or cd.retenidos().get("referencia")) \
            and not estado.get("aviso_mapa") and not ce.sabido(estado["general"].get("consentimiento")):
        partes.append(cfg.AVISO_MAPA)
        estado["aviso_mapa"] = True
    # La pregunta pendiente del modelo: se llenó, o se retoma UNA vez, o se suelta.
    pendiente = estado.get("pendiente") if estado["modo"] == modos.RECOGIENDO else None
    retomar = ""
    if pendiente:
        if pendiente.get("campo") in llenos:
            modos.aplicar(estado, modos.DATO_RECIBIDO)
            estado["pendiente"] = None
        elif int(pendiente.get("retomas") or 0) == 0:
            modos.aplicar(estado, modos.DESVIO)
            pendiente["retomas"] = 1
            retomar = pendiente.get("texto") or ""
        else:
            modos.aplicar(estado, modos.DESVIO_REPETIDO)
    accion, campo = plan["accion"], plan.get("campo")
    if accion == "preguntar_dato" and campo:
        pregunta = "" if vd.pregunta_final(plan["respuesta"]) else _pregunta_de(estado, campo)
        if pregunta:
            partes.append(pregunta)
        modos.aplicar(estado, modos.PIDE_DATO)
        estado["pendiente"] = {"campo": campo, "texto": pregunta or plan["respuesta"], "retomas": 0}
        retomar = ""
    elif accion == "ofrecer_persona":
        if pidio and not capa.get("pidio_persona"):
            _persona_ok.set(True)
            botones = [meta_intencion.boton_persona()]
    elif accion == "proponer_cotizacion":
        oferta = estado.get("oferta") or {}
        if oferta.get("estado") == "rechazada" and oferta.get("firma") == _firma(estado):
            # «Todavía no» y nada nuevo del proyecto: no se insiste.
            _registrar_rechazos(estado, ["oferta_sin_novedad"], "actualizacion", accion)
        else:
            partes[0] = vd.quitar_pregunta_final(plan["respuesta"]) or plan["respuesta"]
            partes.append(cfg.PREGUNTA_SEGUIR)
            botones = [dict(b) for b in cfg.BOTONES_SEGUIR]
            estado["oferta"] = {"estado": "pendiente", "firma": _firma(estado), "turno": estado.get("turnos", 0)}
            estado["pendiente"] = None
        retomar = ""
    elif accion == "cerrar":
        modos.aplicar(estado, modos.DESPEDIDA)
        retomar = ""
    if retomar and not vd.misma_pregunta(vd.pregunta_final(retomar) or vd.norm(retomar),
                                         vd.pregunta_final(capa.get("ultima") or "")):
        partes.append(retomar)
    ce.guardar(capa, estado)
    sesion.capa = capa
    respuesta = " ".join(p.strip() for p in partes if p and p.strip())
    return {"respuesta": respuesta, "options": botones, "selector": None}


# ---------------------------------------------------------------------------
# Decisión del turno en modo conductor (reglas del conductor + modelo)
# ---------------------------------------------------------------------------
_TODAVIA_NO = re.compile(r"^(?:no,?\s+)?(?:todavia|aun|aún)\s+no\b|^(?:mas tarde|despues|luego|ahora no|"
                         r"otro dia|mejor despues|no por ahora|por ahora no)\b|"
                         r"^(?:yo )?no (?:quiero|me interesa)(?: eso| seguir)?$")
_PIDE_COTIZAR = re.compile(r"\b(?:cotiz\w*|agend\w*|ir a la cotizacion|programar la visita|"
                           r"(?:quiero|pedir|sacar) (?:la )?(?:visita|cita))\b")


def _propio(regla: str, respuesta: dict) -> dict:
    return {"regla": regla, "respuesta": respuesta}


def _flujo(regla: str, mensaje: Optional[str] = None, directo: bool = False) -> dict:
    return {"regla": regla, "mensaje": mensaje, "directo": directo}


def _sin_volver(opciones: Optional[list]) -> Optional[list]:
    from .rules import servicios_catalogo as catalogo
    if not opciones:
        return opciones
    return [o for o in opciones if o.get("value") != catalogo.SENTINEL_VOLVER] or None


def _selector(sesion) -> Optional[dict]:
    from . import router
    try:
        return router._manager.selector_estado_actual(sesion)
    except Exception:
        logger.exception("conductor selector_fallo")
        return None


def _guardar(sesion, capa: dict, estado: dict) -> None:
    ce.guardar(capa, estado)
    sesion.capa = capa


def decidir(session, sesion, capa: dict, texto: str, opciones: Optional[list], paso_texto: str, *,
            es_boton: bool, limpio: bool) -> dict:
    """Qué pasa en este turno (ver la guía del archivo)."""
    from . import preguntas_turno
    from .rules import conversation_manager as cmg
    from .rules import regex_validators as rv
    crudo = (texto or "").strip()
    norm = rv.normalizar(crudo)
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    paso = cd.paso_fase(sesion)
    finalizada = bool(getattr(sesion, "finalizada", False))
    # «Hablar con una persona» desde la pregunta de precio (conductor_persona).
    if cp.activo(estado):
        respuesta = cp.atender(sesion, capa, estado, crudo)
        if respuesta is not None:
            _guardar(sesion, capa, estado)
            return _propio("persona_precio", respuesta)
        estado[cp.CLAVE] = {"paso": "suelto"}
    if crudo == cfg.SENT_PERSONA_PRECIO:
        _persona_ok.set(True)
        respuesta = cp.iniciar(sesion, capa, estado)
        _guardar(sesion, capa, estado)
        return _propio("persona_precio", respuesta)
    if crudo == cfg.SENT_SEGUIR_COTIZACION:
        return _propio("seguir_cotizacion", _seguir_cotizacion(sesion, capa, estado))
    if crudo == cfg.SENT_SEGUIR_SI:
        return _propio("seguir_si", iniciar_fase_datos(sesion, capa, estado))
    if crudo == cfg.SENT_SEGUIR_NO:
        return _propio("seguir_no", _todavia_no(sesion, capa, estado))
    if crudo in (preguntas_turno.SENT_COTIZAR_TEMA, cmg.SENTINEL_IR_COTIZACION) and paso is None \
            and ce.sabe(estado, "servicio") and not finalizada:
        return _propio("cotizar", iniciar_fase_datos(sesion, capa, estado))
    if paso is not None:
        return _decidir_fase(session, sesion, capa, estado, paso, crudo, opciones, paso_texto, es_boton, limpio)
    # El cierre tras la persona: una sola pregunta y, si no hay más, la despedida.
    cierre = _cierre(sesion, capa, estado, crudo, norm)
    if cierre is not None:
        return cierre
    turnos = int(estado.get("turnos") or 0)
    # «ok», «sí», «dale» justo después de la respuesta guiada de precio: seguir.
    if int(estado.get("precio_guiado", -9)) == turnos - 1 and not es_boton and (
            preguntas_turno.si_o_no(crudo) == "si" or set(norm.split()) <= _AGRADECE and norm):
        return _propio("seguir_cotizacion", _seguir_cotizacion(sesion, capa, estado))
    regla = regla_del_turno(sesion, capa, crudo, es_boton=es_boton, limpio=limpio)
    agradece = bool(norm) and set(re.sub(r"[^\w\s]", " ", norm).split()) <= _AGRADECE and len(norm.split()) <= 5
    if (regla == "despedida" or (_SOLO_PREGUNTO.search(norm) and not cd.es_pregunta(crudo))
            or (agradece and (finalizada or "gracias" in norm) and estado["modo"] != modos.CERRADA)) \
            and not contacto_persona_activo(capa):
        return _propio("despedida", _despedida(sesion, capa, estado))
    if regla is not None:
        return _flujo(regla)
    # «¿Para cuándo quedó la visita?»: desde el estado de la solicitud.
    if finalizada and _PREGUNTA_VISITA.search(norm):
        _guardar(sesion, capa, estado)
        return _propio("visita", {"respuesta": _texto_visita(estado), "options": None, "selector": None})
    oferta = estado.get("oferta") or {}
    if oferta.get("estado") == "pendiente" and int(oferta.get("turno", -9)) == turnos - 1:
        if _TODAVIA_NO.search(norm) or preguntas_turno.si_o_no(crudo) == "no":
            return _propio("seguir_no", _todavia_no(sesion, capa, estado))
        if preguntas_turno.si_o_no(crudo) == "si":
            return _propio("seguir_si", iniciar_fase_datos(sesion, capa, estado))
    if _PIDE_COTIZAR.search(norm) and not cd.es_pregunta(crudo) and ce.sabe(estado, "servicio") \
            and not finalizada:
        return _propio("cotizar", iniciar_fase_datos(sesion, capa, estado))
    precio = bool(_PIDE_PRECIO.search(norm)) and not finalizada
    respuesta = atender(session, sesion, capa, crudo, opciones, paso_texto)
    if precio and not _sabe_medida(sesion, capa):
        # Preguntó el precio sin medidas: respuesta guiada (sin cifras) y dos botones.
        return _propio("precio_guiado", _precio_guiado(sesion, capa))
    if respuesta is not None:
        return _propio(None, respuesta)
    return _propio("red_de_seguridad", red_de_seguridad(sesion, capa, crudo))


def contacto_persona_activo(capa: dict) -> bool:
    from . import contacto_persona
    return contacto_persona.activo(capa)


def _sabe_medida(sesion, capa: dict) -> bool:
    """¿Hay medida (no «pendiente de visita») o cantidad del trabajo actual?"""
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    actual = ce.servicio_actual(estado) or {}
    medida = actual.get("medida")
    return (ce.sabido(medida) and not medida["valor"].get("pendiente_visita")) or ce.sabido(actual.get("cantidad"))


def _precio_guiado(sesion, capa: dict) -> dict:
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    estado["precio_guiado"] = int(estado.get("turnos") or 0)
    estado["pendiente"] = None
    _persona_ok.set(True)
    _guardar(sesion, capa, estado)
    return {"respuesta": cfg.PRECIO_GUIADO, "options": [dict(b) for b in cfg.BOTONES_PRECIO], "selector": None}


def _seguir_cotizacion(sesion, capa: dict, estado: dict) -> dict:
    """«Seguir con la cotización»: con los mínimos, la toma de datos; si no, el
    primer dato que falta (una vez)."""
    estado["precio_guiado"] = -9
    faltan = vd.faltan_minimos(estado)
    if not faltan:
        return iniciar_fase_datos(sesion, capa, estado)
    campo = faltan[0]
    pregunta = _pregunta_de(estado, campo)
    modos.aplicar(estado, modos.PIDE_DATO)
    estado["pendiente"] = {"campo": campo, "texto": pregunta, "retomas": 0}
    _guardar(sesion, capa, estado)
    return {"respuesta": pregunta, "options": None, "selector": None}


def _cierre(sesion, capa: dict, estado: dict, crudo: str, norm: str) -> Optional[dict]:
    """Tras «El equipo se pondrá en contacto contigo»: un «gracias» u «ok» recibe
    UNA pregunta («¿Tienes alguna otra pregunta o ya finalizamos?»); un «no»
    a esa pregunta, la despedida."""
    from . import preguntas_turno
    cierre = estado.get("cierre")
    palabras = set(re.sub(r"[^\w\s]", " ", norm).split())
    if cierre == "pendiente" and palabras and palabras <= _AGRADECE:
        estado["cierre"] = "preguntado"
        _guardar(sesion, capa, estado)
        return _propio("cierre", {"respuesta": cfg.PREGUNTA_FINALIZAR, "options": None, "selector": None})
    if cierre == "preguntado":
        estado["cierre"] = None
        if _FINALIZA.search(norm) or (palabras and palabras <= _AGRADECE):
            return _propio("despedida", _despedida(sesion, capa, estado))
        if preguntas_turno.si_o_no(crudo) == "si" and not cd.es_pregunta(crudo):
            _guardar(sesion, capa, estado)
            return _propio("cierre", {"respuesta": cfg.SIGUE_PREGUNTANDO, "options": None, "selector": None})
    return None


def _primer_nombre(sesion) -> str:
    datos = getattr(sesion, "datos", None) or {}
    if not datos.get("autorizacion_datos_fecha"):
        return ""
    nombre = (datos.get("nombre") or "").strip()
    return nombre.split()[0].capitalize() if nombre else ""


def _despedida(sesion, capa: dict, estado: dict) -> dict:
    """La despedida según el estado (N14, punto 8): solo preguntó, datos sin
    enviar, solicitud enviada o persona solicitada."""
    from . import contacto_persona
    nombre = _primer_nombre(sesion)
    coma = f", {nombre}" if nombre else ""
    solicitud = estado.get("solicitud") or {}
    if getattr(sesion, "finalizada", False):
        fecha = (solicitud.get("visita_fecha") or {}).get("valor")
        texto = (cfg.DESPEDIDA_ENVIADA_FECHA.format(nombre=coma, fecha=fecha[:1].lower() + fecha[1:]) if fecha
                 else cfg.DESPEDIDA_ENVIADA_SIN_FECHA.format(nombre=coma))
    elif contacto_persona.registrado(capa):
        texto = cfg.DESPEDIDA_PERSONA.format(nombre=coma)
    elif (getattr(sesion, "datos", None) or {}).get("autorizacion_datos_fecha") or getattr(sesion, "en_contacto",
                                                                                           False):
        texto = cfg.DESPEDIDA_SIN_ENVIAR.format(nombre=coma)
    else:
        texto = cfg.DESPEDIDA_SOLO_PREGUNTO
    estado["cierre"] = None
    estado["pendiente"] = None
    _guardar(sesion, capa, estado)
    return {"respuesta": texto, "options": None, "selector": None}


def _texto_visita(estado: dict) -> str:
    solicitud = estado.get("solicitud") or {}
    fecha = (solicitud.get("visita_fecha") or {}).get("valor")
    if fecha:
        return cfg.VISITA_CON_FECHA.format(fecha=fecha[:1].lower() + fecha[1:])
    if ce.sabido(solicitud.get("visita_por_coordinar")):
        return cfg.VISITA_POR_COORDINAR
    return cfg.VISITA_SIN_SOLICITUD


def _puede_usar_nombre(estado: dict) -> bool:
    usos = list(estado.get("nombre_turnos") or [])
    return not usos or int(estado.get("turnos") or 0) - int(usos[-1]) >= cfg.USO_NOMBRE


def con_nombre(sesion, estado: dict, texto: str) -> str:
    """La marca {nombre} del modelo -> el nombre de pila (como máximo en una de
    cada USO_NOMBRE respuestas); si no toca o no se sabe, se quita."""
    if cfg.MARCA_NOMBRE not in (texto or ""):
        return texto
    nombre = _primer_nombre(sesion)
    if nombre and _puede_usar_nombre(estado):
        texto = texto.replace(cfg.MARCA_NOMBRE, nombre, 1)
        estado["nombre_turnos"] = (list(estado.get("nombre_turnos") or []) + [int(estado.get("turnos") or 0)])[-3:]
    texto = re.sub(r"\s*,?\s*\{nombre\}\s*(?=[,.!?¡¿]|$)", "", texto)
    texto = re.sub(r"\{nombre\}\s*,?\s*", "", texto)
    texto = re.sub(r"\s+([,.!?])", r"\1", texto)
    texto = re.sub(r"^([¡¿]?)\s*,\s*", r"\1", texto)
    return re.sub(r"\s{2,}", " ", texto).strip()


_TEXTO_MOTIVO = (
    # (motivo, texto, cuenta como fallo de comprensión)
    (vd.MATERIALES_UNA_MODALIDAD, cfg.RESPUESTA_MATERIALES, False),
    (vd.POLITICA_SIN_RESPALDO, cfg.POLITICA_SEGURA, False),
    (vd.DATO_NO_APROBADO, cfg.DATO_SIN_CONFIRMAR, False),
    (vd.PREGUNTA_REPETIDA, cfg.YA_ANOTADO, False),
    (vd.DATO_YA_SABIDO, cfg.YA_ANOTADO, False),
)


def texto_por_motivo(motivos: list, tema: Optional[str] = None) -> tuple:
    """(texto, es_fallo) para el turno que el modelo no pudo resolver. «No te
    entendí» solo cuando de verdad falló la comprensión (N14, punto 4)."""
    if tema == "materiales":
        return cfg.RESPUESTA_MATERIALES, False
    if tema and not pol.respaldo(tema):
        return cfg.POLITICA_SEGURA, False
    for motivo, texto, fallo in _TEXTO_MOTIVO:
        if motivo in (motivos or []):
            return texto, fallo
    if any(str(m).startswith("modelo_") for m in motivos or []):
        return cfg.RED_MODELO_CAIDO, True
    return cfg.RED_SEGURIDAD, True


def red_de_seguridad(sesion, capa: dict, texto: str, extra: Optional[dict] = None) -> dict:
    """El modelo falló tras el reintento: UN texto según el motivo (N14); si
    falló la comprensión dos veces seguidas, una persona. Ningún manejador
    interpreta el texto libre."""
    from . import meta_intencion
    from .rules import regex_validators as rv
    previo = ce.de_capa(capa)
    estado = ce.sincronizar(sesion, previo)
    texto_red, es_fallo = texto_por_motivo(previo.get("motivos_fallo") or [], previo.get("tema_turno"))
    botones = list((extra or {}).get("options") or []) or None
    if not es_fallo:
        _guardar(sesion, capa, estado)
        return {"respuesta": texto_red, "options": botones, "selector": (extra or {}).get("selector")}
    fallos = int(estado.get("fallos_seguidos") or 0) + 1
    estado["fallos_seguidos"] = fallos
    if fallos >= 2 and not capa.get("pidio_persona"):
        texto_red = cfg.RED_SEGURIDAD_PERSONA
        botones = (botones or []) + [meta_intencion.boton_persona()]
        _persona_ok.set(True)
    elif rv.es_saludo(texto) and len(rv.normalizar(texto).split()) <= 4:
        texto_red = cfg.RED_SEGURIDAD_SALUDO
    _guardar(sesion, capa, estado)
    return {"respuesta": texto_red, "options": botones, "selector": (extra or {}).get("selector")}


def _todavia_no(sesion, capa: dict, estado: dict) -> dict:
    estado["oferta"] = {"estado": "rechazada", "firma": _firma(estado), "turno": estado.get("turnos", 0)}
    estado["pendiente"] = None
    if estado["modo"] == modos.RECOGIENDO:
        modos.aplicar(estado, modos.DESVIO_REPETIDO)
    _guardar(sesion, capa, estado)
    return {"respuesta": cfg.TEXTO_TODAVIA_NO, "options": None, "selector": None}


def _servicios_a_la_solicitud(sesion, estado: dict) -> None:
    """Los trabajos de la ficha del conductor, como servicios de la solicitud
    (sin precio: se cotizan en la visita)."""
    acumulados = sesion.servicios_acumulados
    for s in estado["servicios"]:
        if any(x.get("conductor_clave") == s["clave"] for x in acumulados):
            continue
        nombre = ce.texto_servicio(s)
        cantidad = s.get("cantidad")
        if ce.sabido(cantidad):
            nombre += f" ({cantidad['valor']} unidades)"
        medida = s.get("medida") or {}
        numero = 1 + sum(1 for x in acumulados if x.get("personalizado"))
        acumulados.append({
            "servicio_id": f"personalizado-{numero}", "documento_fuente": "", "nombre": nombre[:1].upper() + nombre[1:],
            "categoria": None, "roles": [], "unidad_cobro": None, "precio_solo_mano_obra": None,
            "precio_con_materiales": None, "incluido_sin_costo": False, "area_o_longitud": None,
            "precio_total_solo_mano_obra": None, "precio_total_con_materiales": None, "preferencia_precio": None,
            "personalizado": True, "descripcion_cliente": nombre, "conductor_clave": s["clave"],
            **({"area_pendiente": True} if ce.sabido(medida) and medida["valor"].get("pendiente_visita") else {}),
        })


def iniciar_fase_datos(sesion, capa: dict, estado: dict) -> dict:
    """«Sí» a la cotización (o pidió cotizar): la fase de datos por reglas,
    con el consentimiento primero (una sola vez)."""
    from . import router
    from .rules import conversation_manager as cmg
    cm = router._manager
    estado["oferta"] = {"estado": "aceptada", "firma": _firma(estado), "turno": estado.get("turnos", 0)}
    estado["pendiente"] = None
    estado["desvio"] = None
    if getattr(sesion, "en_contacto", False):
        _guardar(sesion, capa, estado)
        texto, opciones, selector = _paso_vigente(sesion)
        return {"respuesta": cfg.INICIO_DATOS + (texto or ""), "options": opciones, "selector": selector}
    _servicios_a_la_solicitud(sesion, estado)
    sesion.idea = None
    sesion.pregunta_pendiente = None
    if ce.sabido(estado["general"].get("consentimiento")):
        resultado = cm._cerrar_fase1_e_iniciar_contacto(sesion)
        _guardar(sesion, capa, estado)
        return {"respuesta": cfg.INICIO_DATOS + resultado["respuesta"], "options": resultado.get("options"),
                "selector": resultado.get("selector")}
    sesion.en_arbol = True
    sesion.arbol_paso = "autorizacion_datos"
    _guardar(sesion, capa, estado)
    opciones = [{"label": "Acepto", "value": cmg.SENTINEL_ACEPTO_DATOS},
                {"label": "No acepto", "value": cmg.SENTINEL_NO_ACEPTO_DATOS}]
    return {"respuesta": cfg.INICIO_DATOS + cm._texto_autorizacion_datos(), "options": opciones, "selector": None}


def _paso_vigente(sesion) -> tuple:
    """(texto corto del paso, opciones, selector) para retomarlo."""
    from . import capa_intencion
    paso = cd.paso_fase(sesion)
    texto, opciones, selector = capa_intencion.paso_actual(sesion)
    if paso == "consentimiento":
        texto = cfg.RETOMA_CONSENTIMIENTO
    elif paso == "resumen":
        texto = cfg.RETOMA_RESUMEN
    elif paso == "horario":
        texto = cfg.RETOMA_HORARIO
    return texto, _sin_volver(opciones), selector or _selector(sesion)


def _decidir_fase(session, sesion, capa: dict, estado: dict, paso: str, crudo: str, opciones, paso_texto: str,
                  es_boton: bool, limpio: bool) -> dict:
    """La fase de datos: las reglas resuelven la respuesta del paso; el resto
    es un desvío (paso cerrado: respuesta fija; abierto: el modelo + retomar)."""
    from . import meta_intencion
    from .rules import conversation_manager as cmg
    from .rules import regex_validators as rv
    regla = regla_del_turno(sesion, capa, crudo, es_boton=es_boton, limpio=False)
    if regla == "salida":
        # «No hablo más» en la toma de datos: se respeta, sin repetir el paso.
        _guardar(sesion, capa, estado)
        return _propio("salida", {"respuesta": cfg.SALIDA_EN_DATOS, "options": None, "selector": None})
    if regla == "despedida":
        return _propio("despedida", _despedida(sesion, capa, estado))
    if regla == "evento_mapa":
        # El pin del mapa lo resuelven las reglas: directo, sin entendimiento (N14, punto 13).
        return _flujo(regla, directo=True)
    if regla in ("evento", "contacto_persona", "persona"):
        return _flujo(regla)
    norm = rv.normalizar(crudo)
    if paso == "horario" and _SIN_HORARIO.search(norm):
        # «Ningún horario me sirve» escrito: la solicitud queda con la visita por coordinar.
        return _flujo("formato", cmg.SENTINEL_SIN_HORARIO, directo=True)
    valor = cd.valor_del_paso(sesion, paso, crudo)
    guardados = cd.fuera_de_orden(sesion, paso, crudo)
    if valor is not None:
        return _flujo("formato", valor, directo=True)
    if paso in ("telefono", "correo") and (cp.no_tiene(crudo) or (paso == "correo" and "celular" in guardados)):
        return _propio("sin_" + paso, _sin_dato(sesion, capa, estado, paso, guardados))
    if limpio or (paso in ("consentimiento", "municipio", "resumen", "correccion")
                  and rv.respuesta_corta(crudo)):
        return _flujo("formato", directo=True)
    if paso == "correccion":
        return _flujo("formato", directo=True)  # «Corregir un dato»: lo resuelve el flujo
    if guardados:
        texto, opciones_paso, selector = _paso_vigente(sesion)
        _guardar(sesion, capa, estado)
        return _propio("fuera_de_orden", {"respuesta": cd.nota_guardados(guardados) + (texto or ""),
                                          "options": opciones_paso, "selector": selector})
    # Desvío: una pregunta, una queja u otra cosa en este paso.
    from . import capa_intencion
    clave = capa_intencion.clave_paso(sesion)
    previo = estado.get("desvio") or {}
    n = int(previo.get("n") or 0) + 1 if previo.get("paso") == clave else 1
    queja = meta_intencion.queja(crudo) is not None
    quejas = int(previo.get("quejas") or 0) + 1 if queja and previo.get("paso") == clave else int(queja)
    estado["desvio"] = {"paso": clave, "n": n, "quejas": quejas}
    pregunta = cd.es_pregunta(crudo)
    texto_paso, opciones_paso, selector = _paso_vigente(sesion)
    # La persona, solo como último recurso: la segunda queja seguida en el
    # paso (nunca en el teléfono ni el correo; N14, puntos 6 y 7).
    ofrecer = quejas >= 2 and paso not in ("telefono", "correo") and not capa.get("pidio_persona")
    persona = [meta_intencion.boton_persona()] if ofrecer else []
    if cd.es_cerrado(paso):
        if pregunta and not queja:
            estado["dudas"] = (list(estado.get("dudas") or []) + [cd.enmascarar(crudo)[:200]])[-3:]
        inicio = cfg.QUEJA_PASO if queja else (cfg.DUDA_DESPUES if pregunta else "")
        if ofrecer:
            _persona_ok.set(True)
            respuesta = " ".join(p for p in (inicio, cfg.OFRECE_PERSONA) if p)
        elif n >= 2:
            clave_corto = "municipio" if paso == "municipio" else paso
            respuesta = " ".join(p for p in (inicio, cfg.POR_AHORA_CORTO.get(clave_corto, "")) if p)
        else:
            por_ahora = cfg.POR_AHORA_MUNICIPIO if paso == "municipio" else cfg.POR_AHORA.get(paso, texto_paso or "")
            respuesta = " ".join(p for p in (inicio, por_ahora) if p)
        _guardar(sesion, capa, estado)
        return _propio("paso_cerrado", {"respuesta": respuesta, "options": ((opciones_paso or []) + persona) or None,
                                        "selector": selector})
    # Paso abierto: responde el modelo y el paso se retoma UNA vez.
    estado["fase_datos"] = paso
    revision = _consultar(sesion, capa, estado, crudo)
    if revision is None:
        _guardar(sesion, capa, estado)
        red = red_de_seguridad(sesion, capa, crudo, {"options": opciones_paso, "selector": selector})
        if not red.get("respuesta", "").endswith("?") and texto_paso and n == 1:
            red["respuesta"] = red["respuesta"] + " " + texto_paso
        return _propio("red_de_seguridad", red)
    estado["fallos_seguidos"] = 0
    _aplicar_actualizaciones(sesion, estado, revision.actualizaciones)
    respuesta = _FRASE_PERSONA.sub("", revision.plan["respuesta"]).strip() or revision.plan["respuesta"]
    respuesta = _FRASE_CANAL.sub("", respuesta).strip() or respuesta
    partes = [con_nombre(sesion, estado, respuesta)]
    botones = list(opciones_paso or [])
    if ofrecer:
        _persona_ok.set(True)
        partes.append(cfg.OFRECE_PERSONA)
        botones += persona
    elif n == 1 and texto_paso:
        partes.append(texto_paso)
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(3, "conductor", "responder_en_paso", campos=[])
    return _propio(None, {"respuesta": " ".join(p.strip() for p in partes if p and p.strip()),
                          "options": botones or None, "selector": selector})


def _sin_dato(sesion, capa: dict, estado: dict, paso: str, guardados: list) -> dict:
    """«No tengo correo» (o celular): se guarda «sin correo» y se sigue; basta
    uno de los dos. Sin ninguno, se explica y se pide uno (N14, punto 6)."""
    from . import router
    cm = router._manager
    datos = sesion.datos
    campo = "email" if paso == "correo" else "celular"
    otro = "celular" if campo == "email" else "email"
    if "celular" in guardados and campo == "email":
        # Dio el celular cuando se le pidió «el celular o el correo».
        datos.pop("celular_no_tiene", None)
        prefijo = cd.nota_guardados(["celular"])
    elif not datos.get(otro) and datos.get(f"{otro}_no_tiene"):
        datos[f"{campo}_no_tiene"] = True
        _guardar(sesion, capa, estado)
        return {"respuesta": cfg.PERSONA_PIDE_UNO, "options": None, "selector": None}
    else:
        prefijo = cfg.SIN_CORREO if campo == "email" else cfg.SIN_TELEFONO
    datos.setdefault(campo, None)
    if not datos.get(campo):
        datos[f"{campo}_no_tiene"] = True
    sesion.reintentos_campo_actual = 0
    sesion.indice_contacto += 1
    resultado = cm._continuar_tras_campo(sesion, campo, prefijo)
    _guardar(sesion, capa, estado)
    return {"respuesta": resultado.get("respuesta") or "", "options": _sin_volver(resultado.get("options")),
            "selector": resultado.get("selector")}


# ---------------------------------------------------------------------------
# Después de cada turno (también los de reglas)
# ---------------------------------------------------------------------------
def despues(session, texto: str, regla: Optional[str], resultado: dict) -> dict:
    """Modo, pendiente del flujo e historial; en «cerrada» y en
    «contacto_con_persona» (terminado) quita una pregunta de datos que resurja."""
    from . import contacto_persona, router
    from .rules import idea_cliente
    sesion = router._cargar_sesion_fsm(session)
    capa = dict(sesion.capa or {})
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    modo_previo = estado["modo"]
    if _rechazos_turno.get():
        estado["rechazos"] = list(_rechazos_turno.get())[-MAX_RECHAZOS:]  # turno en la red de seguridad
        _rechazos_turno.set(None)
    estado["turnos"] = int(estado.get("turnos") or 0) + 1
    ce.espejo_idea(sesion, estado)  # el flujo pudo rehacer idea_aplicada (p. ej. al tocar «Cotizar»)
    reply = (resultado or {}).get("reply") or ""
    if regla == "persona" or contacto_persona.activo(capa):
        modos.aplicar(estado, modos.PIDE_PERSONA)
    elif regla is None and modo_previo in (modos.CONTACTO, modos.ENVIADA, modos.CERRADA):
        # El modelo atendió texto libre nuevo (contó su necesidad): se explora.
        modos.aplicar(estado, modos.TEMA_NUEVO)
    if getattr(sesion, "finalizada", False) and estado["modo"] not in (modos.ENVIADA, modos.CERRADA):
        modos.aplicar(estado, modos.SOLICITUD_CREADA)
    if regla in ("despedida", "salida") or getattr(sesion, "conversacion_cerrada", False):
        modos.aplicar(estado, modos.DESPEDIDA)
    pregunta = vd.pregunta_final(reply)
    if getattr(sesion, "en_contacto", False) or getattr(sesion, "en_arbol", False):
        # En la fase de datos el paso lo retoman las reglas (conductor_datos):
        # ninguna pregunta del flujo queda como pendiente del modelo.
        estado["pendiente"] = None
    if estado.get("dudas") and getattr(sesion, "resumen_confirmado", False):
        # Las dudas de los pasos cerrados, tras confirmar el resumen.
        respuesta_dudas = _responder_dudas(sesion, capa, estado)
        reply = respuesta_dudas + "\n\n" + reply if reply else respuesta_dudas
        resultado = {**resultado, "reply": reply}
    if (modo_previo in (modos.CERRADA, modos.CONTACTO) and estado["modo"] == modo_previo
            and not contacto_persona.activo(capa) and regla in REGLAS_SIN_REABRIR):
        # «ok», «gracias», «sí» tras despedirse o tras el contacto con una
        # persona: se agradece; ningún paso anterior vuelve a aparecer.
        reply = CIERRES[1] if (capa.get("ultima") or "") == CIERRES[0] else CIERRES[0]
        resultado = {**resultado, "reply": reply, "options": None, "selector": None}
        sesion.pregunta_pendiente = None
    quitar = (estado["modo"] == modos.CERRADA
              or (estado["modo"] == modos.CONTACTO and not contacto_persona.activo(capa)))
    if quitar and pregunta and vd.campos_preguntados(pregunta) and regla != "evento":
        reply = _sin_ultima_pregunta(reply)
        resultado = {**resultado, "reply": reply, "options": None}
        sesion.pregunta_pendiente = None
    from . import invariantes
    molestia = bool(texto) and not texto.startswith("__") and invariantes.es_molestia(texto, capa.get("decision"))
    estado["molestias"] = int(estado.get("molestias") or 0) + 1 if molestia else 0
    if estado["molestias"] >= 2:
        _persona_ok.set(True)  # la segunda queja o molestia seguida (I4)
    resultado = _guarda_persona(estado, capa, regla, resultado)
    reply = (resultado or {}).get("reply") or ""
    if regla != "evento" and texto and not texto.startswith("__"):
        estado["historial"] = (list(estado.get("historial") or []) + [
            {"rol": "cliente", "texto": idea_cliente.quitar_datos_de_contacto(texto)[:200]}])
    if reply:
        estado["historial"] = (list(estado.get("historial") or []) + [{"rol": "asistente", "texto": reply[:300]}])
    estado["historial"] = estado["historial"][-MAX_HISTORIAL:]
    if pregunta:
        estado["preguntas"] = (list(estado.get("preguntas") or []) + [pregunta])[-5:]
    ce.guardar(capa, estado)
    sesion.capa = capa
    router._guardar_sesion_fsm(session, sesion)
    return resultado


def persona_reciente(capa: dict) -> bool:
    """¿Se ofreció una persona en los últimos turnos (antes de este)? Entonces
    no se vuelve a ofrecer (N14, punto 7)."""
    estado = ce.de_capa(capa)
    ultimo = estado.get("persona_turno")
    if ultimo is None:
        return False
    distancia = int(estado.get("turnos") or 0) - int(ultimo)
    return 0 < distancia < cfg.VENTANA_PERSONA


def es_oferta_persona(opcion: dict) -> bool:
    from . import capa_intencion
    return (opcion or {}).get("value") in (capa_intencion.SENTINEL_CAPA_PERSONA, cfg.SENT_PERSONA_PRECIO)


def _guarda_persona(estado: dict, capa: dict, regla: Optional[str], resultado: dict) -> dict:
    """La persona como último recurso (N14, punto 7): una oferta solo en los
    casos permitidos (_persona_ok: lo pidió, el camino del precio, la segunda
    queja o el segundo fallo seguidos), como máximo una cada VENTANA_PERSONA
    turnos y nunca en dos mensajes seguidos. Cualquier otra (botón o frase)
    se quita, venga de donde venga."""
    from . import contacto_persona
    reply = (resultado or {}).get("reply") or ""
    opciones = list((resultado or {}).get("options") or [])
    ofertas = [o for o in opciones if es_oferta_persona(o)]
    frase = cfg.OFRECE_PERSONA in reply or bool(_FRASE_PERSONA.search(reply))
    if not (ofertas or frase) or regla == "persona" or contacto_persona.activo(capa):
        return resultado
    turno = int(estado.get("turnos") or 0)
    ultimo = estado.get("persona_turno")
    reciente = ultimo is not None and turno - int(ultimo) < cfg.VENTANA_PERSONA
    if _persona_ok.get() and not reciente:
        estado["persona_turno"] = turno
        if _FRASE_PERSONA.search(reply):
            # La frase de otras capas («Si prefieres, una persona…») -> la del conductor.
            reply = _FRASE_PERSONA.sub("", reply).strip()
            if cfg.OFRECE_PERSONA not in reply:
                reply = f"{reply} {cfg.OFRECE_PERSONA}".strip()
            return {**resultado, "reply": reply}
        return resultado
    limpio = _FRASE_PERSONA.sub("", reply.replace(cfg.OFRECE_PERSONA, "")).strip() or reply
    restantes = [o for o in opciones if not es_oferta_persona(o)]
    logger.info("conductor persona_quitada reciente=%s permitida=%s", reciente, _persona_ok.get())
    return {**resultado, "reply": limpio, "options": restantes or None}


def _responder_dudas(sesion, capa: dict, estado: dict) -> str:
    """El modelo responde las dudas guardadas en los pasos cerrados (sin
    preguntar nada); si falla, una persona las responde al contactarlo."""
    dudas = list(estado.get("dudas") or [])
    estado["dudas"] = []
    estado["fase_datos"] = "dudas"
    revision = _consultar(sesion, capa, estado, " ".join(dudas))
    estado["fase_datos"] = None
    if revision is None:
        return cfg.DUDAS_SIN_MODELO
    texto = vd.quitar_pregunta_final(revision.plan["respuesta"]) or revision.plan["respuesta"]
    return "Sobre tu duda: " + texto


def _ultima_oracion_pregunta(texto: str) -> str:
    """La última oración con «?» (las oraciones se cortan en «. », «! » o un
    salto de línea; el punto de un correo no corta)."""
    lineas = [ln for ln in (texto or "").splitlines() if "?" in ln]
    if not lineas:
        return ""
    oraciones = re.split(r"(?<=[.!?])\s+", lineas[-1])
    preguntas = [o for o in oraciones if "?" in o]
    return preguntas[-1].strip() if preguntas else ""


def _sin_ultima_pregunta(texto: str) -> str:
    """El texto sin su última oración con pregunta (si queda algo)."""
    ultima = _ultima_oracion_pregunta(texto)
    if not ultima:
        return texto
    limpio = texto[: texto.rfind(ultima)].rstrip(" ¿")
    return limpio.strip() or texto
