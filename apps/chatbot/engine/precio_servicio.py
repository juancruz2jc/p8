# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/precio_servicio.py
# -----------------------------------------------------------------------------
# N37 (Parte 1): una pregunta de precio que NOMBRA un servicio se responde por
# ESE servicio, en cualquier etapa (exploración, toma de datos, tras enviar):
# - con medida asignada: el total aproximado; sin medida: la referencia por m²
#   (el mismo cálculo de conductor._texto_precio, con solo ese servicio);
# - sin rango en el catálogo (rejas, portones, los «sin_detalle», los libres o
#   un precio oculto): SIN_RANGO («Las rejas se cotizan en la visita técnica,
#   según el diseño y la medida.»).
# Nunca el precio de otro servicio. Si nombra varios, uno por uno.
# - menciones(texto, estado): los servicios nombrados (respuesta_servicios.
#   servicios_mencionados) o, con «eso / ese / esa», el último servicio que
#   nombró el cliente (estado["ultimo_servicio"], ver recordar()).
# - texto(estado, menciones, m2): la respuesta sin pregunta final (la pregunta
#   siguiente la pone quien llama).
# - recordar(estado, texto, turno): guarda el último servicio nombrado (solo
#   si el mensaje nombró UNO).
# - _por_objeto: «precio del drywall»: la palabra no nombra un servicio sola;
#   los servicios en cuyas palabras clave aparece (máximo MAX_POR_OBJETO).
# Si el mensaje no nombra ninguno, quien llama sigue como antes (la ficha).
# Probar: python manage.py test tests.guiones.test_n37 --parallel 1
# =============================================================================
import copy
import re
from typing import Optional

SIN_RANGO = "{nombre} se {verbo} en la visita técnica, según el diseño y la medida."
_REFERENTE = re.compile(r"\b(?:eso|ese|esa|esos|esas|esto|este|esta|ellas?|ellos?)\b|\bson (?:muy |tan )?car[oa]s\b|"
                        r"\b(?:es|son|sale|salen) (?:muy |tan )?(?:car[oa]s?|barat[oa]s?)\b")


def _norm(texto: str) -> str:
    from .rules import regex_validators as rv
    return rv.normalizar(texto or "")


def recordar(estado: dict, texto: str, turno: Optional[int] = None) -> None:
    """El último servicio que nombró el cliente (para «eso», «son caras?»)."""
    from . import respuesta_servicios as rs
    try:
        menciones = rs.servicios_mencionados(texto, estado)
    except Exception:  # noqa: BLE001 — recordar nunca rompe el turno
        return
    if len(menciones) == 1:
        m = menciones[0]
        estado["ultimo_servicio"] = {"nombre": m.nombre, "palabra": m.palabra, "clave": m.clave_ficha,
                                     "det": m.det, "entrada": (m.entrada or {}).get("id"),
                                     "turno": estado.get("turnos") if turno is None else turno}


def _de_memoria(estado: dict):
    from . import respuesta_servicios as rs
    ultimo = estado.get("ultimo_servicio") or {}
    if not ultimo.get("nombre"):
        return None
    clave = ultimo.get("clave")
    if clave is None:
        # Se nombró antes de estar en la ficha: ¿ya está?
        from . import servicios_reglas as sr
        det = ultimo.get("det")
        presente = sr.presente(estado, det["id"]) if det else None
        if presente is None:
            presente = next((s for s in estado.get("servicios") or []
                             if rs._misma_familia(rs._nombre_ficha(s), ultimo.get("palabra") or ultimo["nombre"])), None)
        clave = presente["clave"] if presente else None
    entrada = rs._entrada(ultimo["entrada"]) if ultimo.get("entrada") else None
    return rs.Mencion(ultimo["nombre"], entrada, clave, bool(ultimo.get("det")), det=ultimo.get("det"),
                      palabra=ultimo.get("palabra") or "")


# N37: lo que se pregunta en «precio del drywall», «cuánto cuesta el drywall».
_OBJETO_PRECIO = re.compile(r"\b(?:precio|precios|valor|costo)\s+(?:de|del|de la|de los|de las)\s+([a-zñ]{4,})\b|"
                            r"\b(?:cuesta|cuestan|vale|valen|sale|salen)\s+(?:el|la|los|las|un|una|unos|unas)\s+"
                            r"([a-zñ]{4,})\b")
MAX_POR_OBJETO = 3


def _por_objeto(texto: str, estado: dict) -> list:
    """N37: la palabra que se pregunta no nombra un servicio por sí sola
    («drywall»): los servicios en cuyas palabras clave aparece («cielo en
    drywall», «muro en drywall»), cada uno con esa frase. Solo en la
    pregunta de precio y como último recurso."""
    from . import conocimiento as kb
    from . import respuesta_servicios as rs
    m = _OBJETO_PRECIO.search(_norm(texto))
    if not m:
        return []
    palabra = m.group(1) or m.group(2)
    salida, vistos = [], set()
    for e in kb.entradas():
        if e.get("tema") != kb.TEMA_SERVICIO or e.get("estado") != kb.APROBADO:
            continue
        frase = next((f for f in e.get("palabras_clave") or [] if palabra in _norm(f).split()), None)
        if frase is None:
            continue
        for mencion in rs.servicios_mencionados(frase, estado)[:1]:
            clave = mencion.clave_ficha or (mencion.det or {}).get("id") or mencion.nombre
            if clave in vistos:
                continue
            vistos.add(clave)
            if not mencion.det:
                mencion.palabra = frase.strip().lower()  # N39: con sus tildes
            salida.append(mencion)
    return salida[:MAX_POR_OBJETO]


def menciones(texto: str, estado: dict, referente: bool = True) -> list:
    from . import respuesta_servicios as rs
    encontradas = rs.servicios_mencionados(texto, estado)
    if not encontradas and not _REFERENTE.search(_norm(texto)):
        encontradas = _por_objeto(texto, estado)
    if encontradas or not referente or not _REFERENTE.search(_norm(texto)):
        return encontradas
    memoria = _de_memoria(estado)
    return [memoria] if memoria is not None else []


def nombre_de(m) -> str:
    """El nombre con que se responde: la palabra del cliente («rejas») si el
    servicio no está en el catálogo; si no, el nombre del servicio."""
    nombre = m.palabra if (m.palabra and not m.det) else m.nombre
    return (nombre or "").strip()


def _con_articulo(nombre: str) -> str:
    from . import estimado_referencial as er
    texto = er._nombre_con_articulo(nombre.lower())
    return texto[:1].upper() + texto[1:]


def _plural(nombre: str) -> bool:
    primera = _norm(nombre).split()[0] if _norm(nombre) else ""
    return primera.endswith("s") and primera not in ("mes", "gas", "cesped")


def sin_rango(nombre: str) -> str:
    return SIN_RANGO.format(nombre=_con_articulo(nombre), verbo="cotizan" if _plural(nombre) else "cotiza")


def _servicio_de(m, estado: dict) -> Optional[dict]:
    """El servicio de la ficha, o uno de prueba con lo que detectó el
    detector (sin tocar la ficha)."""
    from . import conductor_estado as ce
    from . import servicios_reglas as sr
    if m.clave_ficha:
        return next((s for s in estado.get("servicios") or [] if s.get("clave") == m.clave_ficha), None)
    if m.det:
        prueba = ce.nuevo()
        servicio_, _ = sr.agregar(prueba, copy.deepcopy(m.det), "")
        return servicio_
    return None


def _nombrado(texto_precio: str, nombre: str) -> str:
    """El texto del precio siempre nombra el servicio («Con 30 m², …» no lo
    dice: «Para el enchape de cerámica, con 30 m², …»)."""
    raices = {p[:5] for p in _norm(nombre).split() if len(p) >= 5}
    if any(r in _norm(texto_precio) for r in raices):
        return texto_precio
    if texto_precio.startswith("Con "):
        return f"Para {_con_articulo(nombre).lower()}, c{texto_precio[1:]}"
    return f"{_con_articulo(nombre)}: {texto_precio[:1].lower()}{texto_precio[1:]}"


def texto(estado: dict, encontradas: list, m2: Optional[float] = None) -> str:
    """La respuesta de precio, servicio por servicio (sin pregunta final)."""
    from . import conductor
    partes = []
    for m in encontradas:
        nombre = nombre_de(m)
        servicio_ = _servicio_de(m, estado)
        calculo = None
        if servicio_ is not None and not servicio_.get("libre"):
            parte, calculo = conductor._texto_precio({"servicios": [servicio_]}, m2)
        if calculo is None:
            partes.append(sin_rango(nombre))
        else:
            partes.append(_nombrado(parte, nombre))
    return " ".join(p for p in partes if p)
