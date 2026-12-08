# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/costo_visita.py  (N44, punto 7)
# -----------------------------------------------------------------------------
# «¿La visita tiene costo?» es una pregunta distinta del precio de la obra:
# la responden las reglas, de frente y primero, en cualquier paso
# (exploración, toma de datos, resumen, visita, después de enviar); luego el
# conductor retoma la pregunta del paso.
# - es_pregunta(): la visita + una palabra de costo («y la visita tiene costo»,
#   «esa tal visita es cara», «y esa visita se me cobra?»). En la toma de datos
#   o después de enviar, también «me van a cobrar» / «entonces sí me cobran»
#   sin nombrar una obra (ahí se refieren a la visita). No se activa con el
#   precio de una obra («¿cuánto cuesta pintar la sala?», «¿qué cuesta la
#   obra?») ni con el día («¿la visita es el lunes?»).
# - texto(): UNA sola fuente, la entrada aprobada «visita_costo» de la base de
#   conocimiento (data/conocimiento_p8.json). Las zonas aledañas sin costo
#   salen de ese mismo texto («como Silvia, Piendamó, Timbío o El Tambo»). Si
#   ya se conoce el municipio, la respuesta es la de ese municipio.
# OJO: hoy hay otros textos sobre la visita fuera de Popayán que no dicen lo
# mismo (ver docs/matriz_caminos.md, N44, punto 7). Esta respuesta no los usa.
# N45 (12): MUNICIPIOS_SIN_VIATICOS es la única lista de municipios sin costo
# (Popayán, Silvia, Piendamó, Timbío, El Tambo); el aviso de viáticos del flujo
# la usa por código DANE: sin aviso en esos municipios en zona urbana.
# Pruebas: tests/guiones/test_n44.py (CostoVisitaTests), test_n45.py.
# N46 (3f, 5a): hipotesis(texto, anterior) reconoce «si es rural», «y en
# Cajibío?», «y en una vereda?» después de hablar de la visita (o con una
# palabra de costo) y texto_hipotesis responde: gratis en Popayán, Silvia,
# Piendamó, Timbío y El Tambo; fuera o en zona rural, viáticos acordados.
# =============================================================================
import re
from typing import Optional

ID_ENTRADA = "visita_costo"
# N45 (12): UNA sola lista de municipios sin viáticos (zona urbana), por código
# DANE (divipola.json). La usan texto() y el aviso de viáticos
# (conversation_manager._requiere_aviso_viaticos). Son los del texto aprobado
# «visita_costo» más Popayán; si el dueño cambia ese texto, cambiar esta lista.
MUNICIPIOS_SIN_VIATICOS = {
    "19001": "Popayán",
    "19743": "Silvia",
    "19548": "Piendamó",
    "19807": "Timbío",
    "19256": "El Tambo",
}


def sin_viaticos(municipio_codigo: Optional[str]) -> bool:
    """¿El municipio (código DANE) está en la lista sin viáticos?"""
    return (municipio_codigo or "") in MUNICIPIOS_SIN_VIATICOS


def nombre_sin_viaticos(nombre: Optional[str]) -> bool:
    """Lo mismo por nombre («Piendamó - Tunía», «Timbío (Cauca)»)."""
    limpio = _sin_tildes((nombre or "").split("(")[0]).strip()
    return any(limpio == _sin_tildes(n) or limpio.startswith(_sin_tildes(n) + " ")
               for n in MUNICIPIOS_SIN_VIATICOS.values())
# Respaldo solo si la entrada aprobada no se puede leer (mismo contenido).
RESPALDO = ("La visita técnica es gratis en Popayán y en zonas aledañas a las que se va y vuelve en horas, "
            "como Silvia, Piendamó, Timbío o El Tambo. Más lejos, los viáticos se acuerdan contigo.")
_VISITA = re.compile(r"\bvisitas?\b")
_COSTO = re.compile(r"\b(?:costo|costos|cuesta|cuestan|cobr\w*|cara|caro|gratis|gratuit\w*|pag\w*|vale|valor|"
                    r"precio|sin costo|tiene costo|plata)\b")
_COBRAN = re.compile(r"\b(?:me (?:la |lo )?(?:van a |va a )?cobr\w*|(?:si|entonces) me cobr\w*|"
                     r"(?:se|la|lo) cobr\w*|me (?:toca|tocaria) pagar)\b")
# Una obra nombrada: entonces es el precio del trabajo, no de la visita.
_OBRA = re.compile(r"\b(?:pint\w*|obra|trabajo|enchap\w*|piso|pisos|techo|cielo|pared\w*|muro|construi\w*|"
                   r"remodel\w*|instal\w*|cocina|bano|sala|fachada|metro|metros|m2|plancha|casa)\b")


def es_pregunta(texto: str, *, en_datos: bool = False) -> bool:
    from .rules import regex_validators as rv
    norm = rv.normalizar(texto or "")
    if not norm or norm.startswith("__"):
        return False
    sin_visita = _VISITA.sub(" ", norm)
    if _VISITA.search(norm) and _COSTO.search(norm) and not _OBRA.search(sin_visita):
        return True
    return en_datos and bool(_COBRAN.search(norm)) and not _OBRA.search(norm)


def _aprobado() -> str:
    try:
        from . import conocimiento
        for entrada in conocimiento.entradas():
            if entrada.get("id") == ID_ENTRADA and entrada.get("estado") == conocimiento.APROBADO:
                return conocimiento.texto_aprobado(entrada) or RESPALDO
    except Exception:  # noqa: BLE001 — sin la base, el mismo texto de respaldo
        pass
    return RESPALDO


def aledanas(texto: Optional[str] = None) -> list:
    """Los municipios sin costo que nombra el texto aprobado."""
    m = re.search(r"\bcomo ([^.;]+)", texto or _aprobado())
    if not m:
        return []
    return [p.strip() for p in re.split(r",|\bo\b|\by\b", m.group(1)) if p.strip()]


def _sin_tildes(texto: str) -> str:
    from .rules import regex_validators as rv
    return rv.normalizar(texto or "")


def texto(municipio: Optional[str] = None) -> str:
    """La respuesta, de frente: «No, la visita técnica es gratis…»."""
    aprobado = _aprobado()
    if municipio:
        nombre = municipio.split("(")[0].strip()
        if nombre_sin_viaticos(nombre):  # N45 (12): la misma lista que el aviso de viáticos
            return f"No, en {nombre} la visita técnica es gratis."
        lejos = re.search(r"M[aá]s lejos,?\s*([^.]*\.)", aprobado)
        detalle = lejos.group(1) if lejos else "los viáticos se acuerdan contigo."
        return f"En {nombre} no hay una tarifa fija de visita: {detalle}"
    return "No, " + aprobado[0].lower() + aprobado[1:]


# N46 (3f): hipótesis sobre el costo de la visita («si es rural», «si es en
# Cajibío», «y en una vereda?», «si es en el campo me cobran?», «y si es en
# Silvia?», «y en Cali?»). Cuentan si traen una palabra de costo o si la
# respuesta anterior fue la del costo de la visita (gratis / viáticos).
RURAL = "Si la obra queda en zona rural, los viáticos de la visita técnica se acuerdan contigo."
RURAL_EN_LISTA = " En zona rural, los viáticos se acuerdan contigo."
_RURAL = re.compile(r"\b(?:rural|ruralidad|veredas?|campo|finca|corregimiento|afueras)\b")
_HIPOTESIS = re.compile(r"^(?:pero\s+)?(?:y\s+)?(?:si\s+)?(?:es\s+|fuera\s+|queda\s+|fuese\s+|fuera\s+)?"
                        r"(?:en\s+|de\s+)?(?:la\s+|el\s+|una\s+|un\s+)?(?:zona\s+|area\s+|municipio\s+de\s+)?"
                        r"(?P<lugar>[a-z ]+?)"
                        r"(?:\s+(?:me|nos)?\s*(?:cobr\w*|cuesta|vale|tiene costo|es gratis|tambien|igual))*$")
_MARCA_HIPOTESIS = re.compile(r"^(?:pero\s+)?(?:y\s+(?:si\s+)?|si\s+)")
_CONTEXTO = re.compile(r"visita t[eé]cnica es gratis|vi[aá]ticos", re.IGNORECASE)


def hipotesis(texto: str, anterior: Optional[str] = None) -> Optional[dict]:
    """{"rural": True} o {"municipio": nombre}, o None. Sin palabra de costo
    solo cuenta tras la respuesta del costo de la visita (`anterior`)."""
    from .rules import regex_validators as rv
    from .rules import municipios
    norm = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", rv.normalizar(texto or ""))).strip()
    if not norm or norm.startswith("__") or _OBRA.search(_VISITA.sub(" ", norm)):
        return None
    costo = bool(_COSTO.search(norm) or _COBRAN.search(norm) or re.search(r"\bcobr\w*", norm))
    if not (costo or _CONTEXTO.search(anterior or "")):
        return None
    if not (_MARCA_HIPOTESIS.match(norm) or costo):
        return None
    if _RURAL.search(norm):
        return {"rural": True}
    m = _HIPOTESIS.match(_VISITA.sub(" ", norm).strip())
    if not m or not _MARCA_HIPOTESIS.match(norm):
        return None
    lugar = m.group("lugar").strip()
    resultado = municipios.resolver(lugar)
    if resultado.estado == "exacto":
        return {"municipio": municipios.nombre(resultado.codigos[0])}
    return None


def texto_hipotesis(hip: dict) -> str:
    if hip.get("rural"):
        return RURAL
    nombre = hip["municipio"]
    base = texto(nombre)
    return base + (RURAL_EN_LISTA if nombre_sin_viaticos(nombre) else "")


def municipio_de(sesion) -> Optional[str]:
    datos = getattr(sesion, "datos", None) or {}
    return datos.get("ubicacion_municipio") or None
