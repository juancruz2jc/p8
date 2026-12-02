# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/rules/ubicacion.py
# -----------------------------------------------------------------------------
# Valida el punto del mapa ("ubicacion:<lat>,<lng>") y estima el municipio.
# El texto de "solo trabajamos en Colombia" está aquí (MENSAJE_SOLO_COLOMBIA_INFO).
# =============================================================================
"""
ubicacion.py
============
Paso "ubicacion" de Fase 3 (punto en el mapa): validación determinística
del valor que manda el widget y estimación del municipio. Sin Django ni red:
la geocodificación inversa la hace `engine/geocodificador.py` (inyectada en
`ConversationManager`) y aquí solo se valida lo que devuelve.

Formato del valor (mismo endpoint del chat): "ubicacion:<lat>,<lng>".
"""

import re
from dataclasses import dataclass
from typing import Optional

from . import municipios as mun

PREFIJO = "ubicacion:"
_VALOR_REGEX = re.compile(r"^ubicacion:\s*(-?\d{1,3}(?:\.\d{1,8})?)\s*,\s*(-?\d{1,3}(?:\.\d{1,8})?)$")

# Rectángulo que contiene a Colombia continental y San Andrés y Providencia.
# Es un filtro de rango (no de frontera): el municipio se valida aparte.
LAT_MIN, LAT_MAX = -4.25, 13.5
LNG_MIN, LNG_MAX = -82.0, -66.8

# Más allá de esto, el centro poblado más cercano no sirve como estimación.
MAX_KM_ESTIMACION = 40.0


# p8 solo hace obras dentro de Colombia (determinístico, nunca el LLM: un
# asesor RAG llegó a decir que "se puede con viáticos"). Países y ciudades
# que NO son también lugares colombianos en DIVIPOLA: "Brasil", "Argentina",
# "Bolivia", "Estados Unidos", "Costa Rica", "Guayaquil" o "Madrid" sí lo son,
# así que solos no cuentan; para esos hacen falta las frases explícitas.
FUERA_DE_COLOMBIA_REGEX = re.compile(
    r"\b(fuera (del pais|de colombia)|otro pais|en el exterior|en el extranjero|"
    r"ecuador|peru|venezuela|panama|mexico|chile|espana|canada|eeuu|"
    r"quito|lima|caracas|miami|tulcan)\b"
)


MENSAJE_SOLO_COLOMBIA_INFO = (
    "p8 solo hace obras dentro de Colombia: no tomamos proyectos en otros países, "
    "ni siquiera cobrando viáticos. Dentro de Colombia sí atendemos proyectos en "
    "todo el país."
)


def menciona_fuera_de_colombia(texto: str) -> bool:
    return bool(FUERA_DE_COLOMBIA_REGEX.search(mun.normalizar_lugar(texto)))


def es_valor_de_mapa(valor: str) -> bool:
    return (valor or "").strip().lower().startswith(PREFIJO)


def parsear(valor: str) -> Optional[tuple[float, float]]:
    """(lat, lng) si el valor tiene el formato y cae en el rango de
    Colombia; None en cualquier otro caso."""
    match = _VALOR_REGEX.match((valor or "").strip().lower())
    if not match:
        return None
    lat, lng = float(match.group(1)), float(match.group(2))
    if not (LAT_MIN <= lat <= LAT_MAX and LNG_MIN <= lng <= LNG_MAX):
        return None
    return lat, lng


@dataclass
class MunicipioEstimado:
    codigo: str
    origen: str                 # "geocodificador" | "centro_poblado"
    lugar: Optional[str] = None  # centro poblado usado para estimar


def municipio_desde_geocodificador(nombres: list, departamento: str) -> Optional[str]:
    """Código DANE si alguno de los nombres que dio el geocodificador
    (municipality, city, town...) identifica UN municipio del catálogo,
    priorizando el del departamento informado."""
    for nombre in nombres:
        if not nombre:
            continue
        for texto in (f"{nombre}, {departamento}" if departamento else None, nombre):
            if not texto:
                continue
            resultado = mun.resolver(texto)
            if resultado.estado == "exacto" and not resultado.centro_poblado:
                return resultado.codigos[0]
    return None


def estimar_municipio(lat: float, lng: float, geo: Optional[dict]) -> Optional[MunicipioEstimado]:
    """Municipio del geocodificador validado contra DIVIPOLA; si falla o no
    coincide, el del centro poblado más cercano según las coordenadas del
    JSON. None si el punto está demasiado lejos de todo (mar, frontera)."""
    if geo:
        codigo = municipio_desde_geocodificador(geo.get("nombres_municipio") or [], geo.get("departamento") or "")
        if codigo:
            return MunicipioEstimado(codigo, "geocodificador")
    codigo, lugar, km = mun.lugar_mas_cercano(lat, lng)
    if km > MAX_KM_ESTIMACION:
        return None
    return MunicipioEstimado(codigo, "centro_poblado", lugar)
