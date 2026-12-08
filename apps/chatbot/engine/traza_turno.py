# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/traza_turno.py
# -----------------------------------------------------------------------------
# ORIGEN de la respuesta de un turno (reglas, validador, llm_local,
# llm_nube), sin cambiar lo que responde el chat. La vista abre la traza
# (iniciar), los módulos que llaman a un modelo o rechazan un dato la marcan
# (marcar) y la vista la cierra (terminar) para guardar ChatMessage.origen.
# - Fuente nueva (p. ej. un modelo en la nube): llama marcar("llm_nube")
#   donde responda con éxito. Si gana sobre otra, revisa PRIORIDAD.
# - Fuera de una traza abierta (pruebas que llaman al router directo),
#   marcar() no hace nada.
# - RESPALDO: el RESPALDO CÁLIDO (duda_segura.RESPALDOS) o las reglas tras
#   un modelo que no respondió. Siempre con motivo (marcar_respaldo):
#   timeout, no_disponible, cupo, excepcion, sin_dato, o el de la guarda que
#   descartó la frase (cifra, promesa, larga... = descarte del validador).
#   El segundo modelo de la nube cuenta como LLM_NUBE (su nombre queda en
#   ChatMessage.modelo_nube). Ver docs/orden_decision_turno.md (Parte 8).
# - marcar_descarte(motivo): una guarda descartó la frase del modelo y se usó
#   la respuesta segura; terminar_detalle() devuelve (origen, motivo) para
#   ChatMessage.origen y ChatMessage.motivo_descarte.
# - sumar_consumo(modelo, entrada, salida, cache): tokens de cada llamada a la
#   nube del turno (lo llama presupuesto_nube.registrar); consumo_del_turno()
#   los devuelve sumados para ChatMessage.tokens_* y ChatMessage.modelo_nube.
# - marcar_queja(tipo, es_queja, fuente): el modelo o el flujo de reclamo
#   dicen que el mensaje es una queja (y de qué tipo); queja_del_turno() lo
#   entrega a apps/chatbot/alertas.py, que la combina con las reglas.
# - DECISIÓN DEL TURNO (dic-2026, G25): marcar_decision(nivel, intencion,
#   accion) la deja el manejador que decide (reparacion.py, la guarda de
#   preguntas, idea_primero...); marcar_disparador({...}) deja QUÉ palabra o
#   regla activó un cambio de la ficha. A diferencia del origen, funcionan
#   también sin traza abierta (pruebas que llaman al router directo): la
#   capa de intención los recoge al final del turno (capa["decision"] y
#   ficha_historial). Ver docs/orden_decision_turno.md.
# - N18: registrar_llamada(proveedor, tarea, ms, marca, resultado) deja la
#   latencia de cada llamada a un modelo con la marca frío/tibio (local) o
#   «nube»; llamadas_del_turno() las entrega a la vista, que las guarda en
#   ChatMessage.llamadas_modelo (auditoría del turno).
# =============================================================================
from contextvars import ContextVar
from typing import Optional

REGLAS = "reglas"
VALIDADOR = "validador"
LLM_LOCAL = "llm_local"
LLM_NUBE = "llm_nube"
RESPALDO = "respaldo"

# Si en un mismo turno hubo varias fuentes, se guarda la de mayor peso: una
# respuesta que pasó por un modelo cuenta como del modelo aunque el motor de
# reglas haya agregado la pregunta siguiente.
PRIORIDAD = {REGLAS: 0, VALIDADOR: 1, LLM_LOCAL: 2, LLM_NUBE: 3, RESPALDO: 4}

_origenes: ContextVar[Optional[set]] = ContextVar("origenes_turno", default=None)
_descartes: ContextVar[Optional[list]] = ContextVar("descartes_turno", default=None)
# N41: el fallo del reintento cuando ya había un descarte (la etiqueta del
# respaldo lleva los dos motivos).
_fallo_tras_descarte: ContextVar[Optional[str]] = ContextVar("fallo_tras_descarte", default=None)
_consumo: ContextVar[Optional[dict]] = ContextVar("consumo_turno", default=None)
_queja: ContextVar[Optional[dict]] = ContextVar("queja_turno", default=None)
_decision: ContextVar[Optional[dict]] = ContextVar("decision_turno", default=None)
_disparadores: ContextVar[Optional[list]] = ContextVar("disparadores_turno", default=None)
_llamadas: ContextVar[Optional[list]] = ContextVar("llamadas_turno", default=None)
_eventos: ContextVar[Optional[list]] = ContextVar("eventos_turno", default=None)


def abrir_decision() -> None:
    """La capa de intención la abre al empezar cada turno."""
    _decision.set({})
    _disparadores.set([])


def marcar_decision(nivel: int, intencion: str, accion: str, **extra) -> None:
    """Quién decidió el turno: nivel (1 reglas sin modelo, 2 base de
    conocimiento, 3 modelo, 4 respaldo), intención y acción sobre el estado.
    La primera marca del turno gana (la del manejador que lo atendió)."""
    decision = _decision.get()
    if decision is None:
        decision = {}
        _decision.set(decision)
    if not decision:
        decision.update({"nivel": nivel, "intencion": intencion, "accion": accion, **extra})


def decision_del_turno() -> dict:
    return dict(_decision.get() or {})


def marcar_disparador(disparador: dict) -> None:
    """Qué activó una detección (regla, palabras del cliente, tipeo)."""
    lista = _disparadores.get()
    if lista is None:
        lista = []
        _disparadores.set(lista)
    if disparador and disparador not in lista:
        lista.append(dict(disparador))


def disparadores_del_turno() -> list:
    return list(_disparadores.get() or [])


def iniciar():
    """Abre la traza del turno; devuelve el token para `terminar`."""
    _descartes.set([])
    _fallo_tras_descarte.set(None)
    _consumo.set({})
    _queja.set({})
    _llamadas.set([])
    _eventos.set([])
    return _origenes.set(set())


def registrar_llamada(proveedor: str, tarea: str, ms: int, marca: str, resultado: str, **extra) -> None:
    """N18: latencia de una llamada a un modelo en este turno (sin traza: nada).
    marca: «frio» o «tibio» (local) o «nube»; resultado: «ok» o el motivo."""
    llamadas = _llamadas.get()
    if llamadas is None:
        return
    llamadas.append({"proveedor": proveedor, "tarea": tarea, "ms": int(ms), "marca": marca,
                     "resultado": resultado, **{k: v for k, v in extra.items() if v is not None}})


def registrar_evento(tipo: str, **datos) -> None:
    """N19: un evento del turno para la auditoría (ChatMessage.eventos), p. ej.
    «estimado_referencial» con el servicio y los valores mostrados."""
    eventos = _eventos.get()
    if eventos is None:
        return
    eventos.append({"tipo": tipo, **datos})


def eventos_del_turno() -> list:
    """Los eventos del turno ([] si ninguno); los borra."""
    eventos = list(_eventos.get() or [])
    _eventos.set(None)
    return eventos


def llamadas_del_turno() -> list:
    """Las llamadas del turno ([] si ninguna); las borra."""
    llamadas = list(_llamadas.get() or [])
    _llamadas.set(None)
    return llamadas


def marcar_queja(tipo: Optional[str], *, es_queja: bool = True, fuente: str = "modelo") -> None:
    """El mensaje del cliente es una queja (tipo de engine/quejas.py o None)."""
    queja = _queja.get()
    if queja is None:
        return
    if tipo and (not queja.get("tipo") or fuente != "modelo"):
        queja["tipo"] = tipo
    queja["es_queja"] = bool(queja.get("es_queja")) or es_queja
    queja["fuente"] = queja.get("fuente") or fuente


def queja_del_turno() -> dict:
    """Lo que se marcó en el turno ({} si nada); lo borra."""
    queja = dict(_queja.get() or {})
    _queja.set(None)
    return queja


def sumar_consumo(modelo: str, entrada: int, salida: int, cache: int, *, estimado: bool = False) -> None:
    """Tokens de una llamada a la nube en este turno (sin traza: nada)."""
    consumo = _consumo.get()
    if consumo is None:
        return
    for clave, valor in (("entrada", entrada), ("salida", salida), ("cache", cache)):
        consumo[clave] = consumo.get(clave, 0) + int(valor or 0)
    consumo["contados"] = consumo.get("contados", 0) + max(0, int(entrada or 0) - int(cache or 0)) + int(salida or 0)
    consumo["llamadas"] = consumo.get("llamadas", 0) + 1
    consumo["modelo"] = modelo
    consumo["estimado"] = bool(consumo.get("estimado")) or estimado


def consumo_del_turno() -> dict:
    """Tokens sumados del turno ({} si no hubo llamadas a la nube); lo borra."""
    consumo = dict(_consumo.get() or {})
    _consumo.set(None)
    return consumo


def marcar_descarte(motivo: str) -> None:
    """Una guarda descartó la frase del modelo en este turno."""
    descartes = _descartes.get()
    if descartes is not None and motivo:
        descartes.append(motivo)


def terminar_detalle(token) -> tuple:
    """(origen, motivo del descarte o "") y cierra la traza."""
    descartes = list(_descartes.get() or [])
    _descartes.set(None)
    return terminar(token), (descartes[-1] if descartes else "")


MOTIVOS_RESPALDO = ("timeout", "no_disponible", "cupo", "excepcion", "circuito_abierto", "sin_dato",
                    "descarte_validador", "frio", "sin_clave", "sin_configuracion", "respaldo_por_timeout")


def es_motivo_respaldo(motivo: str) -> bool:
    """G27 (B8): «timeout:local:entendimiento» o «excepcion:http_500» también
    son motivos de respaldo (se mira la primera parte)."""
    return bool(motivo) and str(motivo).split(":", 1)[0] in MOTIVOS_RESPALDO


def marcar_fallo(motivo: str) -> None:
    """G27 (B8): un modelo no respondió en este turno (sin cambiar el origen:
    si las reglas resuelven, el turno sigue siendo de reglas). Como el
    respaldo, el primer motivo del turno gana."""
    descartes = _descartes.get()
    if descartes is not None and motivo and not descartes:
        descartes.append(motivo)
    elif descartes and motivo and descartes[0] != motivo:
        _fallo_tras_descarte.set(motivo)  # N41: el reintento falló tras un descarte


# N41: formas cortas de los motivos de descarte para la etiqueta de 40 caracteres.
_CORTOS = {"dato_ya_sabido": "ya_sabido", "pregunta_repetida": "repetida", "respuesta_vacia": "vacia",
           "sin_anclaje": "anclaje", "ejemplo_del_prompt": "ejemplo", "dato_no_aprobado": "no_aprobado",
           "politica_sin_respaldo": "politica", "promesa_de_proceso": "promesa"}


def _dos_motivos(motivo: str, previo: str, segundo: str) -> str:
    """N41: «respaldo_por_timeout:ya_sabido+cupo:nube»: el rechazo de la
    primera respuesta y el fallo del reintento. El segundo va completo (motivo
    y proveedor); el primero se acorta si no cabe en 40 caracteres."""
    previo = previo.replace("conductor_", "")
    previo = _CORTOS.get(previo, previo)
    segundo = ":".join(segundo.split(":")[:2])
    espacio = 40 - len(motivo) - len(segundo) - 2
    return f"{motivo}:{previo[:max(espacio, 1)]}+{segundo}"[:40]


def marcar_respaldo(motivo: str) -> None:
    """El turno terminó en respaldo (origen RESPALDO). El primer motivo del
    turno gana: un plazo vencido no se vuelve «sin_dato» al responder."""
    marcar(RESPALDO)
    descartes = _descartes.get()
    if descartes is not None and motivo and not descartes:
        descartes.append(motivo)


def marcar_respaldo_primero(motivo: str) -> None:
    """N18: respaldo por reglas tras un fallo del modelo. Este motivo va
    primero (el fallo ya marcado queda como detalle):
    «respaldo_por_timeout:conductor_modelo_timeout»."""
    marcar(RESPALDO)
    descartes = _descartes.get()
    if descartes is None or not motivo:
        return
    previo = (descartes[0] if descartes else "").replace("conductor_modelo_", "").replace(":conductor", "")
    junto = f"{motivo}:{previo}" if previo and not previo.startswith(motivo) else motivo
    segundo = _fallo_tras_descarte.get()
    if segundo and previo and not previo.startswith(motivo):
        junto = _dos_motivos(motivo, previo, segundo)  # N41: los dos motivos
    descartes[:] = [junto[:40]]  # ChatMessage.motivo_descarte: 40 caracteres


def motivo_del_turno() -> str:
    """El último motivo de descarte o respaldo marcado ("" si ninguno)."""
    descartes = _descartes.get() or []
    return descartes[-1] if descartes else ""


def origenes_marcados() -> set:
    """Las fuentes marcadas hasta ahora en el turno (sin cerrar la traza)."""
    return set(_origenes.get() or set())


def marcar(origen: str) -> None:
    marcados = _origenes.get()
    if marcados is not None and origen in PRIORIDAD:
        marcados.add(origen)


def terminar(token) -> str:
    """Cierra la traza y devuelve el origen del turno ("reglas" si nadie
    marcó nada)."""
    marcados = _origenes.get() or set()
    _origenes.reset(token)
    return max(marcados | {REGLAS}, key=PRIORIDAD.__getitem__)
