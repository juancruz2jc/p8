# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/medidas_obra.py
# -----------------------------------------------------------------------------
# MEDIDAS POR SUPERFICIE (G27, B4). «Las paredes miden de alto 4 metros y de
# ancho unos 15 metros, también la fachada de 8 de alto y 15 de ancho» ->
#   {"paredes": {"m2": 60.0, "alto": 4.0, "ancho": 15.0, "aproximado": True},
#    "fachada": {"m2": 120.0, "alto": 8.0, "ancho": 15.0, "aproximado": True}}
# Sin modelo. Formas reconocidas (con «unos», «aprox», decimales con coma):
#   «X metros de alto y Y de ancho/largo», «de alto X y de ancho Y»,
#   «X por Y», «X x Y», «XxY», «N m2», «N m²», «N metros cuadrados», «N mts».
# El área la calcula el CÓDIGO (alto x ancho) y queda SIEMPRE como aproximada:
# la medida exacta la toma el técnico en la visita.
# Cada medida va a la superficie nombrada en la misma frase (la más cercana
# antes; si no hay, la de después: «50 metros cuadrados de paredes»).
# La medida pegada a un inmueble («apartamento de 45 m²») NO es de una
# superficie: queda solo como área general (detalles_obra «m2»), un solo lugar.
# Superficies: SUPERFICIES (paredes, fachada, piso, techo). «Casa de dos
# pisos» no es la superficie «piso» (es el número de niveles).
# - extraer(texto) -> dict por superficie ({} si no hay medidas con superficie).
# - frase(medidas) -> «paredes unos 60 m² y fachada unos 120 m² (aproximado)»
#   con los VALORES normalizados, nunca la frase del cliente.
# - area_del_inmueble(texto) -> el área pegada al inmueble (o None); la
#   guarda detalles_obra en «m2».
# - total(medidas) -> suma de las áreas (para la ficha: ya hay medidas).
# Lo guarda detalles_obra.extraer en capa["detalles"]["medidas"].
# Probar: python manage.py test tests.guiones.test_g27_conversacion
# =============================================================================
"""Medidas aproximadas por superficie (paredes, fachada, piso, techo)."""

import re
import unicodedata
from typing import Optional

SUPERFICIES = {
    "paredes": r"paredes|pared|muros|muro|tapias|tapia",
    "fachada": r"fachadas|fachada",
    "piso": r"pisos|piso|suelos|suelo",
    "techo": r"techos|techo|cielos? rasos?|cielorraso|cielo|tejado",
}
NOMBRES = {"paredes": "paredes", "fachada": "fachada", "piso": "piso", "techo": "techo"}
_NUM = r"(\d+(?:\.\d+)?)"
_APROX = r"(?:unos?\s+|como\s+|mas o menos\s+|aproximadamente\s+|aprox\s+|cerca de\s+)?"
_UNIDAD = r"(?:\s*(?:metros?|mts?|m)\b)?"
_DIM = r"(alto|altura|ancho|largo|anchura|longitud)"
# «de alto 4 metros», «alto de unos 4»
_DIM_ANTES = re.compile(rf"\b(?:de\s+|el\s+|la\s+)?{_DIM}\s+(?:de\s+|es de\s+|son\s+)?{_APROX}{_NUM}{_UNIDAD}")
# «4 metros de alto», «15 de ancho»
_DIM_DESPUES = re.compile(rf"{_APROX}{_NUM}{_UNIDAD}\s+(?:de\s+)?{_DIM}\b")
_POR = re.compile(rf"{_APROX}{_NUM}{_UNIDAD}\s*(?:por|x)\s*{_NUM}{_UNIDAD}")
_AREA = re.compile(rf"{_APROX}{_NUM}\s*(?:m2|m 2|metros? cuadrados?|mts? cuadrados?|mt2|mts2)\b")
_SUPERFICIE = re.compile(r"\b(" + "|".join(f"(?P<{k}>{v})" for k, v in SUPERFICIES.items()) + r")\b")
# «de dos pisos», «2 pisos», «tres plantas»: niveles, no la superficie.
_NIVELES = re.compile(r"\b(?:un|una|uno|dos|tres|cuatro|cinco|[1-9])\s+$")
_CORTE = re.compile(r"[;]|\btambien\b|\bademas\b|(?<=\D),|,(?=\D)")
_DISTANCIA_MAX = 90
# «un apartamento de 45 metros cuadrados»: la medida es del INMUEBLE (el área
# general, detalles_obra «m2»), aunque antes se haya nombrado una superficie
# («cambiar el piso de un apartamento de 45 m²»; con «paredes» serían 45 m² de
# paredes, que es falso).
_DEL_INMUEBLE = re.compile(r"\b(?:casa|casita|apartamento|apto|apartaestudio|local|oficina|bodega|finca)"
                           rf"\s+(?:que mide\s+|de\s+|mide\s+){_APROX}$")


def _norm(texto: str) -> str:
    t = unicodedata.normalize("NFKD", (texto or "").lower().replace("²", "2"))
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"(\d),(\d)", r"\1.\2", t)
    t = re.sub(r"(\d)\s*x\s*(\d)", r"\1 x \2", t)
    t = re.sub(r"[^a-z0-9.,;\s]", " ", t)
    t = re.sub(r"\.(?!\d)", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _f(valor: str) -> Optional[float]:
    try:
        v = float(valor)
    except (TypeError, ValueError):
        return None
    return v if 0 < v < 10000 else None


def _superficies(norm: str) -> list:
    salida = []
    for m in _SUPERFICIE.finditer(norm):
        tipo = next(k for k in SUPERFICIES if m.group(k))
        if tipo == "piso" and _NIVELES.search(norm[:m.start()][-12:]):
            continue
        salida.append((m.start(), m.end(), tipo))
    return salida


def _medidas(norm: str) -> list:
    """[(inicio, fin, {m2, alto, ancho})] sin solaparse."""
    usados: list = []
    salida = []

    def libre(a, b):
        return all(b <= x or a >= y for x, y in usados)

    dims = []
    for regex, g_dim, g_num in ((_DIM_ANTES, 1, 2), (_DIM_DESPUES, 2, 1)):
        for m in regex.finditer(norm):
            v = _f(m.group(g_num))
            if v is not None:
                dims.append((m.start(), m.end(), m.group(g_dim), v))
    dims.sort()
    i = 0
    while i < len(dims) - 1:
        a, b = dims[i], dims[i + 1]
        tipo_a = "alto" if a[2] in ("alto", "altura") else "ancho"
        tipo_b = "alto" if b[2] in ("alto", "altura") else "ancho"
        if b[0] - a[1] <= 30 and tipo_a != tipo_b and libre(a[0], b[1]) and not _CORTE.search(norm[a[1]:b[0]]):
            alto = a[3] if tipo_a == "alto" else b[3]
            ancho = b[3] if tipo_a == "alto" else a[3]
            salida.append((a[0], b[1], {"m2": round(alto * ancho, 2), "alto": alto, "ancho": ancho}))
            usados.append((a[0], b[1]))
            i += 2
            continue
        i += 1
    for m in _POR.finditer(norm):
        x, y = _f(m.group(1)), _f(m.group(2))
        if x and y and libre(m.start(), m.end()):
            salida.append((m.start(), m.end(), {"m2": round(x * y, 2), "alto": x, "ancho": y}))
            usados.append((m.start(), m.end()))
    for m in _AREA.finditer(norm):
        v = _f(m.group(1))
        if v and libre(m.start(), m.end()):
            salida.append((m.start(), m.end(), {"m2": v}))
            usados.append((m.start(), m.end()))
    return sorted(salida, key=lambda x: x[0])


def _misma_frase(norm: str, a: int, b: int) -> bool:
    return not _CORTE.search(norm[min(a, b):max(a, b)])


def area_del_inmueble(texto: str) -> Optional[float]:
    """El área pegada a un inmueble («apartamento de 45 m²», «casa de unos
    120 metros cuadrados»), o None. Es la que extraer() deja fuera."""
    norm = _norm(texto)
    if not norm or not re.search(r"\d", norm):
        return None
    for inicio, _fin, medida in _medidas(norm):
        if _DEL_INMUEBLE.search(norm[:inicio]) and medida.get("m2"):
            return float(medida["m2"])
    return None


def extraer(texto: str) -> dict:
    """Las medidas por superficie (aproximadas). {} si no hay."""
    norm = _norm(texto)
    if not norm or not re.search(r"\d", norm):
        return {}
    superficies = _superficies(norm)
    if not superficies:
        return {}
    salida: dict = {}
    for inicio, fin, medida in _medidas(norm):
        if _DEL_INMUEBLE.search(norm[:inicio]):
            continue
        antes = [s for s in superficies if s[1] <= inicio and inicio - s[1] <= _DISTANCIA_MAX
                 and _misma_frase(norm, s[1], inicio)]
        despues = [s for s in superficies if s[0] >= fin and s[0] - fin <= 25 and _misma_frase(norm, fin, s[0])]
        elegida = (antes[-1] if antes else None) or (despues[0] if despues else None)
        if elegida is None:
            cerca = [s for s in superficies if s[1] <= inicio and inicio - s[1] <= _DISTANCIA_MAX]
            elegida = cerca[-1] if cerca else None
        if elegida is None or elegida[2] in salida:
            continue
        salida[elegida[2]] = {**medida, "aproximado": True}
    return salida


def total(medidas: Optional[dict]) -> float:
    return round(sum(float(m.get("m2") or 0) for m in (medidas or {}).values()), 2)


def _m2(valor) -> str:
    return f"{float(valor):g} m²".replace(".", ",")


def frase(medidas: Optional[dict]) -> str:
    """«paredes unos 60 m² y fachada unos 120 m² (aproximado)» ("" si nada)."""
    partes = [f"{NOMBRES.get(k, k)} unos {_m2(v['m2'])}" for k, v in (medidas or {}).items() if v.get("m2")]
    if not partes:
        return ""
    texto = partes[0] if len(partes) == 1 else ", ".join(partes[:-1]) + " y " + partes[-1]
    return f"{texto} (aproximado)"
