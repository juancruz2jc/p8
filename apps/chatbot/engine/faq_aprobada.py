# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/faq_aprobada.py
# -----------------------------------------------------------------------------
# Preguntas frecuentes con respuesta FIJA (data/faq_aprobada.json), sin
# modelo de lenguaje. Va ANTES del asesor (RAG) y de la FAQ vieja
# (rules/knowledge_base.py): si una pregunta está aquí, el asesor no la toca.
# - Agregar o cambiar una pregunta: edita el JSON (patrones, respuesta,
#   fuente). Una respuesta sin fuente no se agrega: va a "por_confirmar".
# - Un patrón es un grupo de palabras que deben estar TODAS en el mensaje
#   (sin tildes, singular o plural da igual, errores pequeños se toleran).
#   Gana el patrón con más palabras; a igual número, el primero del archivo.
# - Solo se responde si el mensaje es una pregunta o no describe un trabajo
#   ("quiero cotizar un mesón con garantía" es una idea, no una pregunta).
# - Pregunta sin signos: _INTERROGATIVA (al inicio) y _INTERROGATIVA_DENTRO
#   ("es mejor", "aguantan la humedad", "la información de..."). Si una duda
#   se toma como trabajo, el ajuste va en esas dos listas.
# - "solo_sin_trabajo" en el JSON: esa respuesta general no sale si el
#   mensaje nombra un trabajo del léxico o un objeto fuera del catálogo.
# Probar: python manage.py test apps.chatbot.test_idea_primero
# =============================================================================
"""
faq_aprobada.py
===============
Buscador de la FAQ aprobada: palabras clave, sin modelo.
"""

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Optional

from django.conf import settings

from . import lexico

RUTA_FAQ = Path(__file__).resolve().parent / "data" / "faq_aprobada.json"

# Palabras con que empieza una pregunta aunque no lleve "?".
_INTERROGATIVA = re.compile(
    r"^(y\s+)?((a|en|de|para|con|por)\s+)?(que|como|cuanto|cuantos|cuantas|cuando|donde|cual|cuales|quien|quienes|por que|para que|"
    r"tienen|hacen|trabajan|ofrecen|dan|cobran|puedo|pueden|podrian|hay|es|son|incluye|incluyen|manejan|"
    r"atienden|van|llegan|ustedes|me pueden|se puede|necesito saber|quisiera saber|quiero saber|"
    r"informacion|info)\b"
)


# Pregunta en medio de la frase: "las cocinas con qué material las trabajan".
_INTERROGATIVA_DENTRO = re.compile(
    r"\b(con que|en que material|que material|que tipo de|cuales son|como se hace|es mejor|cual es mejor|"
    r"diferencia entre|vale la pena|sirve para|me recomienda\w*|recomiendan|que significa|que incluye|"
    r"la informacion|informacion de|informacion sobre|info de|"
    r"aguanta|aguantan|resiste|resisten|se dana|se danan|se pudre|se pudren|se oxida|se oxidan)\b")


@dataclass
class RespuestaFaq:
    ident: str
    respuesta: str
    atajos: list = field(default_factory=list)
    fuente: str = ""


@lru_cache(maxsize=1)
def datos() -> dict:
    return json.loads(RUTA_FAQ.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _patrones() -> tuple:
    salida = []
    for orden, entrada in enumerate(datos().get("preguntas") or []):
        for patron in entrada.get("patrones") or []:
            partes = tuple(lexico.tokens(patron, con_stopwords=True))
            if partes:
                salida.append((partes, orden, entrada))
    return tuple(salida)


def es_pregunta(texto: str) -> bool:
    norm = lexico.normalizar(texto)
    return ("?" in (texto or "") or "¿" in (texto or "") or bool(_INTERROGATIVA.match(norm))
            or bool(_INTERROGATIVA_DENTRO.search(norm)))


def _contiene(palabras: list, parte: str) -> bool:
    return any(lexico.parecida(p, parte) if len(parte) >= 5 else p == parte for p in palabras)


def buscar(texto: str) -> Optional[RespuestaFaq]:
    """La pregunta aprobada que corresponde al mensaje, o None."""
    palabras = lexico.tokens(texto, con_stopwords=True)
    if not palabras:
        return None
    from .rules import intencion_turno
    nombra_trabajo = any(c.entrada.tipo in ("familia", "ambiguo", "especial", "servicio") and not c.conteo
                         for c in lexico.buscar(texto)) or intencion_turno._objetos_fuera_de_catalogo(texto)
    mejor = None
    for partes, orden, entrada in _patrones():
        if entrada.get("solo_sin_trabajo") and nombra_trabajo:
            continue
        if all(_contiene(palabras, parte) for parte in partes):
            clave = (len(partes), -orden)
            if mejor is None or clave > mejor[0]:
                mejor = (clave, entrada)
    if mejor is None:
        return None
    entrada = mejor[1]
    from .contacto_persona import whatsapp_legible
    numero = whatsapp_legible() or "el número de nuestra página"  # N46 (5c)
    return RespuestaFaq(entrada["id"], entrada["respuesta"].replace("{whatsapp}", numero),
                        list(entrada.get("atajos") or []), entrada.get("fuente", ""))


def recargar() -> None:
    datos.cache_clear()
    _patrones.cache_clear()
