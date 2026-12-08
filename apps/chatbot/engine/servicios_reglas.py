# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/servicios_reglas.py
# -----------------------------------------------------------------------------
# N30 (Parte 1): las reglas son dueñas de los servicios de la ficha del
# conductor. En cada mensaje del cliente:
#   detectar(texto) -> [{"id", "nombre", "consulta", "segmento", "m2"}]
#     * Palabras del árbol (lexico / idea_primero.entender), con formas como
#       «pintarla», «enchaparla», «el piso», «el baño».
#     * id canónico: la clave del catálogo («fachada_exteriores:8d») o
#       «familia:<id>» («familia:ceramica»). La pintura se separa en
#       pintura_interior (sala, cuarto, habitación, apartamento…),
#       pintura_exterior (fachada, exterior) y «pintura» (ambigua: casa de
#       dos pisos). «consulta»: el texto con el que estimado_referencial
#       resuelve las variantes (interior sin exterior y al revés).
#     * «m2»: la medida dicha EN LA MISMA FRASE que el servicio («enchapar el
#       baño, 12 m²»). Nunca se hereda la de otro servicio.
#   agregar(estado, det, evidencia) -> (servicio, nuevo)
#     * La lista solo crece; un id ya presente devuelve el existente.
#   quitar_pedido(texto, estado) -> servicio a quitar o None
#     * Solo con una frase explícita («mejor no quiero pintar», «olvida el
#       enchape»); conductor pide confirmación antes de quitarlo.
# Solo se detectan trabajos del catálogo (servicio o familia). Lo que no está
# en el catálogo («una pérgola de madera») lo agrega conductor._agregar_servicio
# como texto libre cuando el cliente dice «también / además».
# Probar: python manage.py test tests.guiones.test_n30 --parallel 1
# N37: canonico() no inventa el espacio del nombre de la familia («Mesón de
# la cocina» -> «Mesón» si no lo dijo: _sin_espacio_no_dicho); detectar()
# acepta el pedido justo antes del trabajo o heredado por «y».
# N45 (1b): pide_trabajo reconoce el trabajo sin verbo en un mensaje corto
# («enchape para la cocina», «cerámica para el piso») con _NOMINAL.
# =============================================================================
"""Servicios de la ficha por reglas (N30)."""

import re
from typing import Optional

from . import conductor_estado as ce
from . import lexico

PINTURA_INTERIOR = "pintura_interior"
PINTURA_EXTERIOR = "pintura_exterior"
PINTURA = "pintura"

# id -> (nombre canónico, texto con el que se resuelven las variantes de precio)
CANONICOS = {
    PINTURA_INTERIOR: ("Pintura interior", "Pintura de paredes por dentro"),
    PINTURA_EXTERIOR: ("Pintura exterior (fachada)", "pintura exterior fachada"),
    PINTURA: ("Pintura", "pintura"),
    "familia:ceramica": ("Enchape de cerámica", "enchape de ceramica"),
    "familia:pisos": ("Piso", "piso"),
    "familia:banos": ("Baño", "baño"),
}
_CLAVES_PINTURA = {"fachada_exteriores:8d"}
_FAMILIAS_PINTURA = {"pintura", "pintura_interior"}

_INTERIOR = re.compile(r"\b(?:sala|salas|cuarto|cuartos|habitacion\w*|apartamento\w*|apto|alcoba\w*|comedor\w*|"
                       r"interior\w*|por dentro|adentro|pieza|piezas|oficina\w*|estudio|pasillo\w*)\b")
_EXTERIOR = re.compile(r"\b(?:fachada\w*|exterior\w*|por fuera|afuera|muro exterior|frente de la casa)\b")
_M2 = re.compile(r"(\d{1,6}(?:[.,]\d{1,2})?)\s*(?:m2|m²|mts2|mt2|metros? cuadrados?|metros?|mts?)\b")
_CLITICO = re.compile(r"\b(\w{3,}(?:ar|er|ir))(?:la|lo|las|los|le|les)\b")
_AGREGA = re.compile(r"\b(?:tambien|ademas|aparte|de paso)\b")
# N40: introducciones de un pedido («tengo en mente», «estoy pensando en»,
# «poner», «instalar»): el trabajo nombrado después es un pedido.
_INTRODUCCION = re.compile(r"\b(?:tengo en mente|tengo pensado|estoy pensando en|pienso|pensaba|me gustaria|"
                           r"quisiera|necesito|poner|ponerle|instalar|colocar|hacer|montar)\b")
_QUITA = re.compile(r"\b(?:(?:mejor|ya|pensandolo bien,?)\s+no\s+(?:quiero|voy a|necesito|hagamos|haremos)|"
                    r"no quiero (?:el|la|lo de|los|las)?|olvida(?:te)?(?: de)?|quita(?:le|r)?|saca(?:r)?|"
                    r"elimina(?:r)?|cancela(?:r)?|borra(?:r)?|descarta(?:r)?)\b")


def _norm(texto: str) -> str:
    return lexico.normalizar(texto or "")


def medida_de(segmento: str, solo_cuadrados: bool = False) -> Optional[float]:
    """Los m² dichos en el segmento («12 m²», «40 metros cuadrados»). Con
    `solo_cuadrados`, «40 metros» no cuenta (puertas, canales: no son m²)."""
    m = _M2.search(_norm(segmento))
    if not m:
        return None
    if solo_cuadrados and not re.search(r"m2|m²|mts2|mt2|cuadrad", m.group(0)):
        return None
    try:
        valor = float(m.group(1).replace(",", "."))
    except ValueError:
        return None
    return valor if 0 < valor <= 100000 else None


def _sin_articulo(nombre: str) -> str:
    limpio = re.sub(r"^(?:el|la|los|las)\s+", "", (nombre or "").strip(), flags=re.IGNORECASE)
    return limpio[:1].upper() + limpio[1:]


def _pintura(segmento: str, texto: str) -> str:
    """Interior, exterior o ambigua: primero por lo dicho en la frase y, si no
    dice nada, por el resto del mensaje («casa de dos pisos»: ambigua)."""
    for fuente in (_norm(segmento), _norm(texto)):
        interior, exterior = bool(_INTERIOR.search(fuente)), bool(_EXTERIOR.search(fuente))
        if interior and not exterior:
            return PINTURA_INTERIOR
        if exterior and not interior:
            return PINTURA_EXTERIOR
        if interior and exterior:
            return PINTURA
    return PINTURA


_ESPACIO_DEL_NOMBRE = re.compile(r"^(.+?)\s+(?:de la|del|de los|de las)\s+(cocina|bano|baño|sala|cuarto|"
                                 r"habitacion|habitación|patio|garaje|comedor|terraza)$", re.IGNORECASE)


def _sin_espacio_no_dicho(nombre: str, texto: str) -> str:
    """N37 (Parte 3): «Mesón de la cocina» solo si el cliente dijo la cocina;
    si no, «Mesón» (nunca se inventa el espacio)."""
    m = _ESPACIO_DEL_NOMBRE.match(nombre or "")
    if not m:
        return nombre
    espacio = _norm(m.group(2))
    return nombre if re.search(r"\b" + re.escape(espacio[:4]), _norm(texto)) else m.group(1)


def canonico(trabajo: dict, texto: str) -> Optional[dict]:
    """{"id", "nombre", "consulta"} de un trabajo de idea_primero.entender, o
    None (texto libre o proyecto especial: no es del catálogo)."""
    tipo, clave, familia = trabajo.get("tipo"), trabajo.get("clave"), trabajo.get("familia")
    segmento = trabajo.get("texto") or ""
    if (tipo == "servicio" and clave in _CLAVES_PINTURA) or (tipo == "elegir" and familia in _FAMILIAS_PINTURA):
        ident = _pintura(segmento, texto)
    elif tipo == "servicio" and clave:
        return {"id": clave, "nombre": lexico.nombre_servicio(clave), "consulta": segmento}
    elif tipo == "elegir" and familia:
        ident = f"familia:{familia}"
        if ident not in CANONICOS:
            fam = lexico.familia(familia) or {}
            nombre = _sin_espacio_no_dicho(_sin_articulo(fam.get("nombre") or familia), texto)
            return {"id": ident, "nombre": nombre, "consulta": segmento}
    else:
        return None
    nombre, consulta = CANONICOS[ident]
    return {"id": ident, "nombre": nombre, "consulta": consulta}


def pide_trabajo(texto: str) -> bool:
    """¿El mensaje pide un trabajo? Un verbo de pedido u obra («quiero»,
    «pintar», «enchaparla») o «también / además». «Es de ladrillo» describe
    el lugar: no es un trabajo nuevo."""
    from . import idea_primero
    norm = _CLITICO.sub(r"\1", _norm(texto))
    return bool(idea_primero._INTENCION.search(norm) or idea_primero._PEDIDO_EXPLICITO.search(norm)
                or _AGREGA.search(norm) or _INTRODUCCION.search(norm) or _NOMINAL.match(norm))


# N45 (1b): el trabajo dicho sin verbo, como pedido corto: «enchape para la
# cocina», «cerámica para el piso», «pintura para la fachada». Solo el mensaje
# completo y corto (el trabajo lo confirma idea_primero.entender en detectar);
# «el piso es de madera» describe el lugar (sin «para / en»).
_NOMINAL = re.compile(r"^(?:y |tambien |ademas |un |una |el |la |unos |unas )?[a-z]+(?: de [a-z]+| [a-z]+)? "
                      r"(?:para|en) (?:el|la|los|las|mi|mis|un|una|toda la|todo el) [a-z]+(?: [a-z]+){0,3}$")


def detectar(texto: str, exigir_pedido: bool = True) -> list:
    """Servicios del catálogo nombrados en el mensaje, en orden y sin repetir."""
    from . import idea_primero
    if not texto or texto.startswith("__") or "@" in texto or re.match(r"^\s*(?:ubicacion:|📍)", texto):
        return []
    if exigir_pedido and not pide_trabajo(texto):
        return []
    texto = _CLITICO.sub(r"\1", texto)  # «enchaparla» -> «enchapar»
    try:
        trabajos = idea_primero.entender(texto)
    except Exception:  # noqa: BLE001 — la detección nunca rompe el turno
        return []
    vistos, salida = set(), []
    norm_texto, desde, anterior_pedido = _norm(texto), 0, False
    for trabajo in trabajos:
        segmento = trabajo.get("texto") or ""
        # N37: el pedido puede ir justo antes del trabajo («además quiero un
        # mesón y unas rejas») o heredarse por «y» del trabajo anterior pedido.
        inicio = norm_texto.find(_norm(segmento), desde) if segmento else -1
        previo = norm_texto[desde:inicio] if inicio >= 0 else ""
        if inicio >= 0:
            desde = inicio + len(_norm(segmento))
        pedido = pide_trabajo(segmento) or pide_trabajo(previo) or (
            anterior_pedido and re.fullmatch(r"[\s,]*(?:y|e)?[\s,]*", previo or "") is not None)
        anterior_pedido = pedido
        det = canonico(trabajo, texto)
        if det is None or det["id"] in vistos:
            continue
        # Varios trabajos: cada uno necesita su propio pedido («las paredes
        # miden 4 metros, también quisiera la fachada»: solo la fachada).
        if exigir_pedido and len(trabajos) > 1 and not pedido:
            continue
        vistos.add(det["id"])
        det["segmento"] = trabajo.get("texto") or ""
        det["m2"] = medida_de(det["segmento"], solo_cuadrados=not _por_m2(det))
        salida.append(det)
    if len(salida) == 1 and salida[0]["m2"] is None:
        # «quiero pintar la sala, son 40 metros»: un solo servicio.
        salida[0]["m2"] = medida_de(texto, solo_cuadrados=not _por_m2(salida[0]))
    return salida


def _por_m2(det: dict) -> bool:
    """¿Todas sus variantes del catálogo se cobran por m²?"""
    from . import estimado_referencial as er
    claves = _claves({"canonico": det["id"], "consulta": det.get("consulta"),
                      "tipo": ce.campo(det.get("nombre") or "", ce.DICHO)})
    return bool(claves) and all((er.familia_de(c) or {}).get("unidad", "m2") == "m2" for c in claves)


def presente(estado: dict, ident: str) -> Optional[dict]:
    return next((s for s in estado["servicios"] if s.get("canonico") == ident), None)


def agregar(estado: dict, det: dict, evidencia: str = "") -> tuple:
    """(servicio de la ficha, nuevo). Nunca duplica ni reemplaza."""
    existente = presente(estado, det["id"])
    if existente is not None:
        return existente, False
    servicio_ = ce.agregar_servicio(estado, det["nombre"], ce.DICHO, evidencia or det.get("segmento") or "")
    if servicio_.get("canonico") and servicio_["canonico"] != det["id"]:
        # La clave por palabras chocó con otro servicio: uno nuevo, aparte.
        servicio_ = {"clave": f"{ce.clave_servicio(det['nombre'])} {det['id']}",
                     "tipo": ce.campo(det["nombre"], ce.DICHO, evidencia), "lineal": False}
        estado["servicios"].append(servicio_)
    servicio_["canonico"] = det["id"]
    servicio_["consulta"] = det.get("consulta") or det["nombre"]
    servicio_["tipo"] = ce.campo(det["nombre"], ce.DICHO, evidencia or det.get("segmento") or "")
    return servicio_, True


def asignar_m2(servicio_: dict, m2: float, evidencia: str) -> None:
    servicio_["medida"] = ce.campo({"valor": float(m2), "unidad": "m2"}, ce.DICHO, evidencia)
    servicio_.pop("cantidad", None)  # N30: nunca «(40 unidades)» de unos m²


def quitar_pedido(texto: str, estado: dict) -> Optional[dict]:
    """El servicio de la ficha que el cliente pide quitar explícitamente."""
    norm = _norm(texto)
    m = _QUITA.search(norm)
    if not m or not estado.get("servicios"):
        return None
    resto = norm[m.end():].strip()
    if not resto:
        return None
    for det in detectar(resto, exigir_pedido=False) or detectar(texto, exigir_pedido=False):
        servicio_ = presente(estado, det["id"])
        if servicio_ is None and det["id"].startswith("pintura"):
            servicio_ = next((s for s in estado["servicios"] if (s.get("canonico") or "").startswith("pintura")),
                             None)
        if servicio_ is not None:
            return servicio_
    return None


def nombre(servicio_: dict) -> str:
    return str((servicio_.get("tipo") or {}).get("valor") or "")


def _genericos() -> set:
    return {PINTURA, PINTURA_INTERIOR, PINTURA_EXTERIOR}


def es_generico(servicio_: dict) -> bool:
    ident = servicio_.get("canonico") or ""
    return ident in _genericos() or ident.startswith("familia:")


def _claves(servicio_: dict) -> set:
    from . import estimado_referencial as er
    try:
        return set(er.claves_del_servicio(servicio_)[0])
    except Exception:  # noqa: BLE001 — sin catálogo, sin refinamiento
        return set()


def refina(estado: dict, servicio_: dict) -> bool:
    """¿Este servicio es el mismo trabajo, más concreto, que uno genérico de la
    ficha («Empaste y pintura» dentro de «Pintura»)?"""
    propias = _claves(servicio_)
    if not propias:
        return False
    return any(es_generico(g) and g is not servicio_ and propias <= _claves(g) and propias != _claves(g)
               for g in estado["servicios"])


def refinar(estado: dict) -> None:
    """N30: el trabajo concreto (elegido en el árbol o dicho con más detalle)
    reemplaza al genérico de la misma familia que pusieron las reglas; la
    medida del genérico pasa al concreto si este no tiene. No es quitar un
    servicio: es el mismo trabajo, precisado."""
    servicios = estado.get("servicios") or []
    for generico in [s for s in servicios if es_generico(s)]:
        claves = _claves(generico)
        if not claves:
            continue
        concreto = next((s for s in servicios if s is not generico and not es_generico(s)
                         and _claves(s) and _claves(s) <= claves), None)
        if concreto is None:
            continue
        if not (ce.sabido(concreto.get("medida")) or ce.sabido(concreto.get("cantidad"))):
            for campo_ in ("medida", "cantidad"):
                if generico.get(campo_):
                    concreto[campo_] = generico[campo_]
        servicios.remove(generico)
