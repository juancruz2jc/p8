# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/conductor.py
# -----------------------------------------------------------------------------
# MODO CONDUCTOR (LLM_MODO="conductor"; docs/modo_conductor.md). El modelo
# entiende y conversa en TODO el texto libre; el código decide solo lo
# concreto (LISTA CERRADA, regla_del_turno) y valida lo que el modelo propone
# (conductor_validador). Las reglas y plantillas de siempre son la RED DE
# SEGURIDAD: si el modelo falla, tarda o su salida no pasa el validador dos
# veces, atender() devuelve None y el turno sigue por capa_intencion como en
# modo «reglas» (con las invariantes I1–I4 de siempre al final).
# - regla_del_turno(): eventos (botones, pin del mapa), formato (dato limpio
#   del paso: teléfono, correo...), sí/no corto, saludo, despedida o salida,
#   pedir una persona y el flujo de contacto activo. None = va al modelo.
# - atender(): estado único (conductor_estado) + modelo (conductor_modelo) +
#   validador, UN reintento con la corrección explicada; aplica las
#   actualizaciones, mueve el modo (conductor_modos) y arma la respuesta: el
#   texto del modelo + la pregunta obligatoria o los botones que exige la
#   acción (los pone el código, nunca el modelo).
# - despues(): en modo conductor, tras CUALQUIER turno (también los de
#   reglas): modo según lo que pasó (persona, solicitud enviada, despedida),
#   pendiente del flujo, historial corto y, en «contacto_con_persona»
#   (terminado) y «cerrada», quita una pregunta de datos que resurja.
# Rechazos: capa["conductor"]["rechazos"] (códigos, sin datos personales),
# traza del turno (marcar_descarte) y el registro (logger).
# Probar: python manage.py test apps.chatbot.test_conductor tests.guiones.test_conductor_guiones
# =============================================================================
"""Modo conductor: el modelo conversa, el código decide lo concreto y valida."""

import logging
import re
from contextvars import ContextVar
from typing import Optional

from django.conf import settings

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
    "ubicacion": "¿En qué barrio o ciudad es la obra?",
    "zona": "¿Es zona urbana o rural?",
    "referencia": "¿Alguna referencia para llegar?",
    "plazo": "¿Para cuándo te gustaría tenerlo listo?",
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


_regla: ContextVar = ContextVar("conductor_regla", default=None)
# Rechazos de un turno que terminó en la red de seguridad: el flujo vuelve a
# leer la sesión, así que se guardan aquí y `despues` los suma al estado.
_rechazos_turno: ContextVar = ContextVar("conductor_rechazos", default=None)


def fijar_regla(regla: Optional[str]) -> None:
    """La regla que decidió este turno (None: el modelo; "red_de_seguridad")."""
    _regla.set(regla)
    if regla is None:
        _rechazos_turno.set(None)


def regla_fijada() -> Optional[str]:
    return _regla.get()


def activo() -> bool:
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
    if rv.es_saludo(crudo) and palabras <= 4:
        return "saludo"
    return None


# ---------------------------------------------------------------------------
# Turno del modelo
# ---------------------------------------------------------------------------
def _pregunta_de(estado: dict, campo: Optional[str]) -> str:
    if campo == "medida" and (ce.servicio_actual(estado) or {}).get("lineal"):
        return PREGUNTA_MEDIDA_LINEAL
    return PREGUNTAS.get(campo or "", "")


def _registrar_rechazos(estado: dict, motivos: list, tipo: str) -> None:
    for motivo in motivos:
        traza_turno.marcar_descarte(f"conductor_{motivo}")
        logger.info("conductor rechazo=%s tipo=%s", motivo, tipo)
    estado["rechazos"] = (list(estado.get("rechazos") or []) + [
        {"turno": estado.get("turnos", 0), "tipo": tipo, "motivo": m} for m in motivos])[-MAX_RECHAZOS:]


def atender(session, sesion, capa: dict, texto: str, opciones: Optional[list], paso_texto: str) -> Optional[dict]:
    """{"respuesta", "options"} del turno, o None (sigue la red de seguridad)."""
    from . import conocimiento, contacto_persona, detalles_obra, meta_intencion
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    if estado["modo"] in (modos.CONTACTO, modos.CERRADA) and not contacto_persona.activo(capa):
        # Texto libre nuevo tras el contacto o la despedida: se vuelve a explorar.
        modos.aplicar(estado, modos.TEMA_NUEVO)
    nombres = [v for v in [(getattr(sesion, "datos", None) or {}).get("nombre")] if v]
    contexto = {
        "datos_empresa": conocimiento.bloque_datos_empresa(texto),
        "ultima_pregunta": vd.pregunta_final(capa.get("ultima") or ""),
        "es_queja": meta_intencion.queja(texto) is not None,
        # Cifras calculadas por el código desde el mensaje (60 m² = 4 x 15).
        "cifras_extra": [str(detalles_obra.de_capa(capa))],
        "nombres": nombres,
        "pregunta_para": lambda accion, campo: _pregunta_de(estado, campo) if accion == "preguntar_dato" else "",
    }
    usuario = cmod.entrada(estado, texto, estado.get("historial"), contexto["datos_empresa"], nombres)
    revision = None
    for intento in range(2):
        salida, fallo = cmod.llamar(usuario, intentos=2 if intento == 0 else 1)
        if salida is None:
            _registrar_rechazos(estado, [f"modelo_{fallo}"], "modelo")
            _rechazos_turno.set(list(estado["rechazos"]))
            return None
        revision = vd.validar(salida, estado, texto, contexto)
        if revision.descartadas:
            _registrar_rechazos(estado, revision.descartadas, "actualizacion")
        if revision.ok:
            break
        _registrar_rechazos(estado, revision.motivos, "respuesta")
        if intento == 0:
            usuario = cmod.entrada(estado, texto, estado.get("historial"), contexto["datos_empresa"], nombres,
                                   correccion=vd.correccion(revision.motivos))
    if revision is None or not revision.ok:
        _rechazos_turno.set(list(estado["rechazos"]))
        logger.info("conductor red_de_seguridad motivos=%s", ",".join(revision.motivos if revision else []))
        return None
    respuesta = _aplicar(sesion, capa, estado, revision, opciones, paso_texto)
    traza_turno.marcar_decision(3, "conductor", revision.plan["accion"],
                                campos=[a["campo"] for a in revision.actualizaciones])
    return respuesta


def _aplicar_actualizaciones(sesion, estado: dict, actualizaciones: list) -> set:
    from .rules import regex_validators as rv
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
        else:
            estado["general"][nombre] = ce.campo(valor, ce.DICHO, evidencia)
            if nombre in ce.CAMPOS_CONTACTO:
                # Con autorización: también en los datos del flujo (validados).
                datos = dict(getattr(sesion, "datos", None) or {})
                clave = {"nombre": "nombre", "telefono": "celular", "correo": "email"}[nombre]
                if not datos.get(clave):
                    datos[clave] = rv.extraer_celular(valor) if nombre == "telefono" else valor
                    sesion.datos = datos
        llenos.add(nombre)
    return llenos


def _aplicar(sesion, capa: dict, estado: dict, revision, opciones: Optional[list], paso_texto: str) -> dict:
    from . import meta_intencion, preguntas_turno
    plan = revision.plan
    llenos = _aplicar_actualizaciones(sesion, estado, revision.actualizaciones)
    if (llenos & {"servicio"}) and estado["modo"] in (modos.CONTACTO, modos.ENVIADA, modos.CERRADA) \
            and not getattr(sesion, "en_contacto", False):
        modos.aplicar(estado, modos.TEMA_NUEVO)
    ce.espejo_detalles(capa, estado)
    ce.espejo_idea(sesion, estado)
    if "servicio" in llenos and (getattr(sesion, "pregunta_pendiente", None) or {}).get("tipo") == "abierta":
        sesion.pregunta_pendiente = None  # «¿Qué trabajo tienes en mente?» ya quedó respondida
    partes = [plan["respuesta"]]
    botones = None
    # La pregunta pendiente: se llenó, o se retoma UNA vez, o se suelta.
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
        if not capa.get("pidio_persona"):
            botones = [meta_intencion.boton_persona()]
    elif accion in ("pedir_consentimiento", "pedir_ubicacion", "pedir_contacto"):
        en_flujo = bool(getattr(sesion, "en_contacto", False) or getattr(sesion, "en_arbol", False))
        if en_flujo and opciones:
            botones = opciones  # el paso obligatorio del flujo, con sus botones
        elif en_flujo and paso_texto and not vd.misma_pregunta(vd.pregunta_final(paso_texto) or vd.norm(paso_texto),
                                                               vd.pregunta_final(capa.get("ultima") or "")):
            partes.append(paso_texto)
        else:
            actual = ce.servicio_actual(estado)
            if actual is not None:
                tipo = actual["tipo"]["valor"]
                contexto = dict(capa.get("contexto") or {})
                contexto["servicio_actual"] = {"nombre": tipo, "texto": ce.texto_servicio(actual), "clave": None,
                                               "unidad": "ml" if actual.get("lineal") else "m2"}
                capa["contexto"] = contexto  # lo lee preguntas_turno.servicio_actual al tocar el botón
                botones = [{"label": preguntas_turno.ETIQUETA_COTIZAR_TEMA, "value": preguntas_turno.SENT_COTIZAR_TEMA}]
            else:
                partes.append(PREGUNTAS["servicio"])
        if estado["modo"] == modos.EXPLORANDO:
            modos.aplicar(estado, modos.PIDE_DATO)
            estado["pendiente"] = {"campo": "solicitud", "texto": "", "retomas": 1}
        retomar = ""
    elif accion == "cerrar":
        modos.aplicar(estado, modos.DESPEDIDA)
        retomar = ""
    if retomar and not vd.misma_pregunta(vd.pregunta_final(retomar) or vd.norm(retomar), vd.pregunta_final(capa.get("ultima") or "")):
        partes.append(retomar)
    elif retomar and opciones:
        botones = botones or opciones  # sin repetir la pregunta: quedan sus botones
    # Respuesta del modelo en un paso del flujo: quedan los botones y el
    # selector (mapa o franjas) del paso, sin repetir su pregunta.
    en_flujo = bool(getattr(sesion, "en_contacto", False) or getattr(sesion, "en_arbol", False))
    if botones is None and opciones and en_flujo and accion != "cerrar":
        botones = opciones
    selector = None
    if en_flujo and accion != "cerrar":
        from . import router
        try:
            selector = router._manager.selector_estado_actual(sesion)
        except Exception:
            logger.exception("conductor selector_fallo")
    ce.guardar(capa, estado)
    sesion.capa = capa
    respuesta = " ".join(p.strip() for p in partes if p and p.strip())
    return {"respuesta": respuesta, "options": botones, "selector": selector}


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
    if regla is not None and estado["modo"] in (modos.EXPLORANDO, modos.RECOGIENDO) \
            and (getattr(sesion, "en_contacto", False) or getattr(sesion, "en_arbol", False)):
        # El paso del flujo preguntó: esa es la pendiente (se retoma una vez).
        # Si el paso no pregunta (el mapa), no queda una pregunta vieja (la
        # autorización ya respondida); sus botones y el mapa siguen a la vista.
        modos.aplicar(estado, modos.PIDE_DATO)
        estado["pendiente"] = ({"campo": "flujo", "texto": _ultima_oracion_pregunta(reply), "retomas": 0}
                               if pregunta else None)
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
