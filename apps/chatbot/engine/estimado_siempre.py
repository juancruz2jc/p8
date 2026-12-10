# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/estimado_siempre.py  (N47)
# -----------------------------------------------------------------------------
# N47: el objetivo del chat es que el cliente salga con un presupuesto
# aproximado. Este módulo junta lo que el conductor necesita para no
# responder nunca «El valor depende de las medidas…» cuando hay precio:
# - texto_precio(estado, crudo): el mejor estimado disponible, en orden:
#   (1) los servicios que nombra el mensaje (precio_servicio), (2) la ficha
#   (conductor._texto_precio: total con la medida o rango por variante),
#   (3) el trabajo del mensaje anterior del cliente («¿cuánto tiempo tarda
#   una casa desde cero?» + «Y cuánto costaría??»), (4) los trabajos de la
#   ficha sin fila del 04, dicho con honestidad (precio_servicio.sin_rango;
#   las goteras: SIN_PRECIO_CAUSA). ("", False) si no hay nada.
# - respuesta_precio(...): lo que antes era la respuesta guiada sin cifras
#   (conductor._precio_guiado): el estimado y la pregunta siguiente; sin
#   fila, el texto honesto y los botones de seguir o hablar con una persona.
#   El texto genérico (cfg.PRECIO_GUIADO) solo sale si no hay ningún trabajo.
# - Modalidad («ya compré los materiales», «yo pongo los materiales», «tengo
#   la pintura», «únicamente la mano de obra»): modalidad_dicha() y
#   atender_modalidad(): «Sí, cotizamos solo la mano de obra…», la modalidad
#   en la ficha (estado["modalidad"] y cada servicio: estimado_referencial la
#   usa en los rangos y totales siguientes), en la solicitud
#   (preferencia_precio de cada servicio, el campo del flujo antiguo) y la
#   nota «El cliente ya tiene los materiales» en observaciones.
# - Variantes (más de 4 filas del 04, p. ej. pisos): botones_variantes()
#   cambia «¿Seguimos…?» por ELEGIR_VARIANTE con los grupos del léxico (las
#   opciones del flujo antiguo); elegir_variante() guarda la elegida
#   (servicio["claves_04"]) y da su rango.
# - medida_igual(): «lo mismo», «la misma medida» a la pregunta de la medida
#   de un trabajo nuevo: copia la medida del otro trabajo (N47, punto 4).
# Lo llama conductor._decidir_turno (y decidir para los botones).
# Probar: python manage.py test tests.guiones.test_n47 --parallel 1
# =============================================================================
"""N47: estimados en la mayoría de los casos (modalidad, variantes, sin fila)."""

import re
from contextvars import ContextVar
from typing import Optional

from . import conductor_estado as ce
from . import precio_servicio as ps

SOLO_MANO_OBRA, CON_MATERIALES = "solo_mano_obra", "con_materiales"  # los del flujo antiguo (preferencia_precio)
NOTA_MODALIDAD = {SOLO_MANO_OBRA: "Modalidad: solo mano de obra",
                  CON_MATERIALES: "Modalidad: mano de obra + materiales"}
NOTA_MATERIALES = "El cliente ya tiene los materiales"
SI_SOLO_MANO_OBRA = "Sí, cotizamos solo la mano de obra; los materiales los pones tú."
SI_CON_MATERIALES = "Listo, lo cotizamos con mano de obra y materiales."
SIN_PRECIO_CAUSA = ("Para {nombre} no tenemos un precio de referencia, porque depende de la causa; en la visita "
                    "gratuita se revisa y se cotiza.")
SENT_VARIANTE = "__n47_variante__"
NOTA_VARIANTE = "Variante elegida: {etiqueta}"
MISMA_MEDIDA = "Listo, anoté la misma medida, unos {m2} m², para {trabajo}."

# Trabajos sin fila del 04 que dependen de la causa (no del diseño ni la medida).
_POR_CAUSA = re.compile(r"\b(?:goter\w*|filtraci\w*|humedad\w*|grieta\w*|fisura\w*|gotea\w*)")
_NIEGA = re.compile(r"\bno (?:tengo|tenemos|he comprado|hemos comprado|compre|compramos|pongo|ponemos|cuento)\b")
_MATERIAL = (r"(?:material\w*|ceramica\w*|baldosa\w*|porcelanato\w*|pintura\w*|tejas?|enchape\w*|cemento|"
             r"ladrillos?|bloques?|drywall|griferia\w*|sanitario\w*|laminado\w*|piso\w*|vinilo\w*|estuco)")
_TIENE_MATERIALES = re.compile(
    r"\bya (?:compre|compramos|tengo|tenemos|consegui|conseguimos|cuento con|contamos con)\s+(?:todos?\s+|todas?\s+)?"
    r"(?:(?:los|las|el|la|mis|mi|nuestros|nuestras)\s+)?" + _MATERIAL + r"|"
    r"\b(?:yo|nosotros|nosotras) (?:pongo|ponemos|compro|compramos|consigo|conseguimos|doy|damos|aporto|aportamos)"
    r"\s+(?:(?:los|el|las|la|todo el|todos los)\s+)?" + _MATERIAL + r"|"
    r"\b(?:los|el|las|la) material\w* (?:los|las|lo|la) (?:pongo|ponemos|compro|compramos|tengo|tenemos)\b|"
    r"\btengo (?:la|las|el|los|mi|mis) " + _MATERIAL)
_SOLO_MO = re.compile(r"\b(?:unicamente|solamente|solo|nada mas|exclusivamente)\s+(?:la\s+|por la\s+)?mano de obra\b")
_QUIERE = re.compile(r"\b(?:quiero|quisiera|queremos|necesito|necesitamos|contratar|contrato|cotiz\w*|es posible|"
                     r"se puede|puedo|podemos|podria|podrian|me interesa|seria|serian|me cobran|cobrarian|cuanto)\b")
_CON_MATERIALES = re.compile(r"\b(?:ustedes|que ustedes) (?:ponen|pongan|compran|compren|consiguen|consigan|traen|"
                             r"traigan) (?:los |el |todo el )?material\w*|\bmano de obra (?:\+|y|mas|con) material\w*|"
                             r"\ba todo costo\b|\bcon (?:todo y |los )?materiales incluidos\b")
_PREGUNTA_QUIEN = re.compile(r"\b(?:ponen|compran|consiguen|traen)\b")  # indicativo: pregunta
_LO_MISMO = re.compile(r"^(?:es |son |seria |serian |mide |miden )?(?:lo mismo|la misma(?: medida| area)?|el mismo(?: tamano)?|"
                       r"igual(?: que (?:lo|la|el) (?:otro|otra|anterior))?|las mismas medidas|los mismos metros|"
                       r"(?:esa|esas) misma\w*(?: medida\w*)?|lo mismo que (?:lo|la|el) (?:otro|otra|anterior))\b")


def _norm(texto: str) -> str:
    from .rules import regex_validators as rv
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s+]", " ", rv.normalizar(texto or ""))).strip()


# ---------------------------------------------------------------------------
# Modalidad
# ---------------------------------------------------------------------------
def tiene_materiales(crudo: str) -> bool:
    norm = _norm(crudo)
    return bool(_TIENE_MATERIALES.search(norm)) and not _NIEGA.search(norm)


def modalidad_dicha(crudo: str) -> Optional[str]:
    """SOLO_MANO_OBRA («ya compré los materiales», «únicamente la mano de
    obra»), CON_MATERIALES («que ustedes pongan los materiales», «a todo
    costo») o None (una pregunta como «¿los materiales los compro yo?»)."""
    if not crudo or crudo.startswith("__"):
        return None
    norm = _norm(crudo)
    if tiene_materiales(crudo):
        return SOLO_MANO_OBRA
    if _SOLO_MO.search(norm) and not _NIEGA.search(norm) and (_QUIERE.search(norm) or len(norm.split()) <= 6):
        return SOLO_MANO_OBRA
    encontrada = _CON_MATERIALES.search(norm)
    if encontrada and not re.search(r"\b(?:o|u) (?:solo|la) mano de obra\b|\bo no\b", norm) \
            and not ("?" in crudo and _PREGUNTA_QUIEN.search(encontrada.group(0))):
        return CON_MATERIALES  # «¿ustedes ponen los materiales?» es pregunta (va al modelo), no la modalidad
    return None


def aplicar_modalidad(estado: dict, modalidad: str, materiales: bool = False) -> None:
    """La modalidad en la ficha (y en cada servicio, para los estimados) y en
    las notas de la solicitud (observaciones)."""
    from . import conductor_memoria
    estado["modalidad"] = modalidad
    for s in estado.get("servicios") or []:
        s["modalidad"] = modalidad
    notas = [n for n in estado.get("notas_solicitud") or [] if n not in NOTA_MODALIDAD.values()]
    estado["notas_solicitud"] = notas
    conductor_memoria.anotar_nota(estado, NOTA_MODALIDAD[modalidad])
    if materiales:
        conductor_memoria.anotar_nota(estado, NOTA_MATERIALES)


def atender_modalidad(sesion, capa: dict, estado: dict, crudo: str) -> Optional[dict]:
    """«Ya compré los materiales… ¿solo la mano de obra?»: por reglas, la
    modalidad guardada y el rango de mano de obra de los trabajos de la ficha
    (con la pregunta siguiente). None si el mensaje no dice la modalidad."""
    from . import conductor
    from . import conductor_config as cfg
    modalidad = modalidad_dicha(crudo)
    if modalidad is None:
        return None
    aplicar_modalidad(estado, modalidad, materiales=tiene_materiales(crudo))
    inicio = SI_SOLO_MANO_OBRA if modalidad == SOLO_MANO_OBRA else SI_CON_MATERIALES
    if not estado["servicios"]:
        conductor._guardar(sesion, capa, estado)
        return {"respuesta": f"{inicio} {cfg.SIN_SERVICIOS}", "options": None, "selector": None}
    precio, _ = texto_precio(estado, "")
    texto = f"{inicio} {precio}".strip()
    conductor._marcar_precio(estado)
    texto, botones = conductor._con_pregunta_siguiente(sesion, capa, estado, texto)
    conductor._guardar(sesion, capa, estado)
    from . import traza_turno
    traza_turno.marcar_decision(1, "modalidad", modalidad, campos=[])
    return {"respuesta": texto, "options": botones, "selector": None}


# ---------------------------------------------------------------------------
# El mejor estimado disponible
# ---------------------------------------------------------------------------
def sin_precio_por_causa(nombre: str) -> Optional[str]:
    """«Para las goteras no tenemos un precio de referencia, porque depende
    de la causa; …» o None si el trabajo no es de los que dependen de la causa."""
    if not _POR_CAUSA.search(_norm(nombre)):
        return None
    from . import estimado_referencial as er
    return SIN_PRECIO_CAUSA.format(nombre=er._nombre_con_articulo(nombre.strip().lower()))


def _nombre_ficha(servicio_: dict) -> str:
    return str((servicio_.get("tipo") or {}).get("valor") or servicio_.get("clave") or "").strip()


# «¿Cuánto tiempo se demoraría en hacer una casa…?»: el trabajo sin la pregunta de plazo.
_QUITA_PREGUNTA = re.compile(r"^(?:y\s+)?(?:cuanto|que tanto)\s+(?:tiempo\s+)?(?:se\s+)?(?:demor|tard|dur|toma|lleva)\w*"
                             r"(?:\s+(?:en|para))?\s+")


def _mensaje_anterior(estado: dict) -> str:
    historial = [h for h in estado.get("historial") or [] if h.get("rol") == "cliente"]
    return str(historial[-1].get("texto") or "") if historial else ""


def texto_precio(estado: dict, crudo: str) -> tuple:
    """(texto sin pregunta final, hay_cifra). Ver la guía."""
    from . import conductor
    from . import estimado_referencial as er
    if not er.activo():
        return "", False  # estimados apagados: como antes (la respuesta guiada)
    m2 = conductor.medida_en_pregunta_de_precio(crudo) if crudo else None
    menciones = ps.menciones(crudo, estado) if crudo and not crudo.startswith("__") else []
    if menciones:
        texto = ps.texto(estado, menciones, m2, crudo)
        return texto, "$" in texto
    texto, calculo = conductor._texto_precio(estado, m2)
    if calculo is not None:
        return texto, True
    servicios = [s for s in estado.get("servicios") or [] if ce.sabido(s.get("tipo"))]
    if not servicios:
        anterior = _QUITA_PREGUNTA.sub("", _norm(_mensaje_anterior(estado))).strip()
        previas = ps.menciones(anterior, estado, referente=False) if anterior else []
        if previas:
            texto = ps.texto(estado, previas, None, "")
            if "$" in texto:
                return texto, True
        if anterior:
            from . import servicios_reglas as sr
            detectados = sr.detectar(anterior, exigir_pedido=False)
            if len(detectados) == 1:
                prueba = ce.nuevo()
                servicio_, _ = sr.agregar(prueba, detectados[0], anterior[:80])
                texto, calculo = conductor._texto_precio({"servicios": [servicio_]})
                if calculo is not None:
                    return texto, True
        return "", False
    partes = []
    for s in servicios:
        nombre = _nombre_ficha(s)
        parte = ps.sin_rango(nombre, s) if nombre else ""
        if parte and parte not in partes:
            partes.append(parte)
    return " ".join(partes), False


def sin_repetir(texto: str, capa: dict) -> str:
    """N47 (3b): si la respuesta anterior ya decía lo mismo, «Como te conté,
    …» (nunca el mismo texto dos veces seguidas)."""
    from . import conductor_validador as vd
    from . import formato_precios
    if not texto or texto.startswith("Como te conté") or vd.norm(texto)[:60] not in vd.norm(capa.get("ultima") or ""):
        return texto
    if formato_precios.SALTO in texto:
        return texto  # N51-A: el bloque de viñetas es corto; no se le antepone «Como te conté»
    return "Como te conté, " + texto[:1].lower() + texto[1:]


def botones_sin_precio() -> list:
    """Los de la respuesta guiada: «Seguir con la cotización» y «Hablar con
    una persona» (el camino del precio de conductor_persona)."""
    from . import conductor_config as cfg
    return [dict(b) for b in cfg.BOTONES_PRECIO]


PREGUNTA_SIN_FILA = "¿Cómo quieres seguir?"


def respuesta_sin_fila(sesion, capa: dict, estado: dict, texto: str) -> dict:
    """N47 (3c): sin fila del 04: el texto honesto y los botones de seguir o
    hablar con una persona (como la respuesta guiada, sin su texto genérico)."""
    from . import conductor
    from . import traza_turno
    estado["precio_guiado"] = int(estado.get("turnos") or 0)
    estado["pendiente"] = None
    conductor._persona_ok.set(True)
    conductor._guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "precio", "sin_fila", campos=[])
    return {"respuesta": f"{sin_repetir(texto, capa)} {PREGUNTA_SIN_FILA}", "options": botones_sin_precio(),
            "selector": None}


def respuesta_precio(sesion, capa: dict, estado: dict, crudo: str) -> Optional[dict]:
    """La respuesta de precio por reglas cuando no la dio otra (antes, la
    respuesta guiada sin cifras). None: no hay ningún trabajo ni estimado."""
    from . import conductor
    from . import conductor_config as cfg
    from . import traza_turno
    texto, hay_cifra = texto_precio(estado, crudo)
    if not texto:
        return None
    conductor._marcar_precio(estado)
    if not hay_cifra:
        return respuesta_sin_fila(sesion, capa, estado, texto)
    texto, botones = conductor._con_pregunta_siguiente(sesion, capa, estado, sin_repetir(texto, capa))
    conductor._guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "precio", "estimado_siempre" if hay_cifra else "sin_fila", campos=[])
    return {"respuesta": texto, "options": botones, "selector": None}


# ---------------------------------------------------------------------------
# Variantes con botones
# ---------------------------------------------------------------------------
def botones_variantes(sesion, capa: dict, respuesta: dict) -> dict:
    """Con más de 4 variantes (el cálculo dejó sus opciones): la pregunta para
    elegir y los botones, en vez de «¿Seguimos con la cotización?»."""
    from . import conductor
    from . import conductor_config as cfg
    from . import estimado_referencial as er
    datos = er.opciones_del_turno()
    texto = (respuesta or {}).get("respuesta") or ""
    if not datos or not texto.endswith(cfg.PREGUNTA_SEGUIR) or "$" not in texto:
        return respuesta
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    estado["variantes"] = {"servicio": datos.get("servicio"), "opciones": datos["opciones"],
                           "turno": estado.get("turnos", 0)}
    conductor._guardar(sesion, capa, estado)
    botones = [{"label": o["etiqueta"], "value": f"{SENT_VARIANTE}{i}"} for i, o in enumerate(datos["opciones"])]
    botones.append(dict(cfg.BOTONES_SEGUIR[0]))
    texto = texto[:-len(cfg.PREGUNTA_SEGUIR)].rstrip() + " " + er.ELEGIR_VARIANTE
    return dict(respuesta, respuesta=texto, options=botones)


def elegir_variante(sesion, capa: dict, estado: dict, crudo: str) -> Optional[dict]:
    """El botón de una variante: queda en el servicio y se da su rango."""
    from . import conductor
    from . import conductor_memoria
    from . import traza_turno
    variantes = estado.get("variantes") or {}
    try:
        opcion = variantes["opciones"][int(crudo[len(SENT_VARIANTE):])]
    except (KeyError, IndexError, ValueError, TypeError):
        return None
    servicio_ = next((s for s in estado["servicios"] if s.get("clave") == variantes.get("servicio")), None)
    if servicio_ is None:
        servicio_ = next((s for s in estado["servicios"] if not s.get("claves_04")), None)
    if servicio_ is None:
        return None
    servicio_["claves_04"] = list(opcion["claves"])
    servicio_["variante_nombre"] = opcion["etiqueta"].lower()
    conductor_memoria.anotar_nota(estado, NOTA_VARIANTE.format(etiqueta=opcion["etiqueta"]))
    estado["variantes"] = None
    texto, calculo = conductor._texto_precio({"servicios": [servicio_]})
    if calculo is None:
        texto = ""
    texto = f"Listo, {opcion['etiqueta'].lower()}. {texto}".strip()
    conductor._marcar_precio(estado)
    texto, botones = conductor._con_pregunta_siguiente(sesion, capa, estado, texto)
    conductor._guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "precio", "variante_elegida", campos=[])
    return {"respuesta": texto, "options": botones, "selector": None}


# ---------------------------------------------------------------------------
# «Lo mismo»: la medida del otro trabajo
# ---------------------------------------------------------------------------
def medida_igual(sesion, capa: dict, estado: dict, crudo: str) -> Optional[dict]:
    """A la pregunta de la medida de un trabajo, «lo mismo» / «la misma
    medida»: la medida en m² del otro trabajo que ya la tiene."""
    from . import conductor
    pendiente = estado.get("pendiente") or {}
    if pendiente.get("campo") != "medida" or not _LO_MISMO.match(_norm(crudo)):
        return None
    destino = next((s for s in estado["servicios"] if s.get("clave") == pendiente.get("servicio")), None) \
        or next((s for s in estado["servicios"] if not ce.sabido(s.get("medida"))), None)
    origen = next((s for s in estado["servicios"] if s is not destino and ce.sabido(s.get("medida"))
                   and (s["medida"]["valor"] or {}).get("unidad") == "m2"), None)
    if destino is None or origen is None:
        return None
    destino["medida"] = ce.campo(dict(origen["medida"]["valor"]), ce.DICHO, crudo[:80])
    estado["pendiente"] = None
    estado["medida_por_regla"] = estado.get("turnos")
    m2 = origen["medida"]["valor"].get("valor")
    texto = MISMA_MEDIDA.format(m2=f"{m2:g}".replace(".", ","), trabajo=conductor._nombre_trabajo(destino))
    texto, botones = conductor._con_pregunta_siguiente(sesion, capa, estado, texto)
    conductor._guardar(sesion, capa, estado)
    return {"respuesta": texto, "options": botones, "selector": None}


# ---------------------------------------------------------------------------
# El total al recibir la medida
# ---------------------------------------------------------------------------
def firma_medidas(estado: dict) -> list:
    """[(clave, medida, cantidad)] de los trabajos con medida o cantidad."""
    firma = []
    for s in estado.get("servicios") or []:
        medida = s.get("medida") if ce.sabido(s.get("medida")) else None
        valor = (medida or {}).get("valor") or {}
        if valor.get("pendiente_visita"):
            valor = {}
        cantidad = (s.get("cantidad") or {}).get("valor") if ce.sabido(s.get("cantidad")) else None
        if valor.get("valor") or cantidad:
            firma.append([s.get("clave"), valor.get("valor"), valor.get("unidad"), cantidad])
    return firma


_FIRMA_TURNO: ContextVar = ContextVar("estimado_firma_turno", default=None)


def recordar_firma(estado: dict) -> None:
    """Las medidas al empezar el turno (conductor.decidir)."""
    _FIRMA_TURNO.set(firma_medidas(estado))


def total_al_medir(sesion, estado: dict, texto: str) -> str:
    """N47 (1c): el turno dejó la medida (o la cantidad) de un trabajo con
    precio y la respuesta termina en «¿Seguimos con la cotización?» sin
    cifras: el total aproximado de ESE trabajo antes de la pregunta (una vez
    por medida). Antes: «Anoto: pintura exterior, 120 m². ¿Seguimos…?». Lo
    llama conductor.despues (después del acuse del primer turno); deja el
    total en estado["estimado_total"] para no repetirlo si luego pide el precio."""
    from . import conductor
    from . import conductor_config as cfg
    firma_antes = _FIRMA_TURNO.get()
    _FIRMA_TURNO.set(None)
    if firma_antes is None or not (texto or "").endswith(cfg.PREGUNTA_SEGUIR) or "$" in texto             or getattr(sesion, "finalizada", False) or getattr(sesion, "en_contacto", False):
        return texto
    firma = firma_medidas(estado)
    nuevas = {f[0] for f in firma if f not in firma_antes}
    if not nuevas or estado.get("total_al_medir") == firma:
        return texto
    servicios = [s for s in estado["servicios"] if s.get("clave") in nuevas]
    total, calculo = conductor._texto_precio(dict(estado, servicios=servicios))
    if calculo is None or calculo.get("al_irse") is None:
        return texto  # N51-A: sin total (solo la referencia por m²); antes se buscaba «serían aproximadamente»
    estado["total_al_medir"] = firma
    if len(servicios) == len([s for s in estado["servicios"] if ce.sabido(s.get("tipo"))]):
        estado["estimado_total"] = {"texto": calculo["texto"], "turno": estado.get("turnos", 0)}
    from . import traza_turno
    traza_turno.marcar_decision(1, "precio", "total_al_medir", campos=[])
    cuerpo = texto[:-len(cfg.PREGUNTA_SEGUIR)].rstrip()
    return f"{cuerpo} {total} {cfg.PREGUNTA_SEGUIR}".strip()
