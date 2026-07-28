# -*- coding: utf-8 -*-
"""
nlp_engine.py
=============
Motor de clasificación de intención "básico pero completo" del motor de
reglas. No usa un LLM externo; implementa:

    1. Normalización de texto (minúsculas, sin tildes, sin espacios extra).
    2. Detección de intención por scoring de palabras clave + regex.
    3. Extracción de entidades delegada a `regex_validators`.

Diseño intencionalmente desacoplado: `router.py` decide, a partir del
resultado de `clasificar_intencion`, si la respuesta la da este motor o
si escala el mensaje al chatbot de IA (RAG).
"""

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Optional

from .knowledge_base import FAQ_BASE
from . import regex_validators as rv


def normalizar(texto: str) -> str:
    """minusculas + sin tildes, para comparar de forma robusta."""
    texto = texto.strip().lower()
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return texto


@dataclass
class Intencion:
    nombre: str                     # ej: "faq", "iniciar_entrevista", "off_topic"
    confianza: float = 0.0
    faq_id: Optional[str] = None
    respuesta_faq: Optional[str] = None
    metadata: dict = field(default_factory=dict)


# Intenciones "de control" de la conversación (no son FAQ)
INICIAR_INTERVIEW_REGEX = re.compile(
    r"\b(cotizacion|cotizar|presupuesto|quiero (un|una) (remodelacion|construccion|proyecto)|"
    r"necesito (remodelar|construir)|hacer un proyecto|quiero remodelar|quiero construir)\b",
    re.IGNORECASE,
)

CANCELAR_REGEX = re.compile(r"\b(cancelar|salir|detener|ya no quiero|olvidalo)\b", re.IGNORECASE)

# Palabras que indican que el mensaje probablemente no tiene relación
# con construcción/remodelación.
OFFTOPIC_HINTS = [
    "clima", "futbol", "fútbol", "receta", "pelicula", "película",
    "musica", "música", "chiste", "politica", "política", "deportes",
]

UMBRAL_CONFIANZA_FAQ = 1  # al menos 1 palabra clave debe coincidir (modo libre)
UMBRAL_CONFIANZA_FAQ_ESTRICTO = 2  # exige más evidencia dentro de un flujo estructurado


def _score_faq(texto_normalizado: str, entrada: dict) -> int:
    score = 0
    for palabra in entrada["palabras_clave"]:
        p_norm = normalizar(palabra)
        if p_norm in texto_normalizado:
            score += 1
    return score


def es_pregunta_explicita(texto: str) -> bool:
    """Heurística simple: el usuario probablemente está preguntando algo
    (y no respondiendo un campo de la entrevista) si usa '?' / '¿'."""
    return "?" in texto or "¿" in texto


def buscar_mejor_faq(texto: str, umbral: int = UMBRAL_CONFIANZA_FAQ) -> Optional[dict]:
    """Devuelve la entrada de FAQ_BASE con mayor coincidencia de keywords."""
    texto_norm = normalizar(texto)
    mejor = None
    mejor_score = 0
    for entrada in FAQ_BASE:
        score = _score_faq(texto_norm, entrada)
        if score > mejor_score:
            mejor_score = score
            mejor = entrada
    if mejor_score >= umbral:
        return mejor
    return None


def clasificar_intencion(texto: str, modo_estructurado: bool = False) -> Intencion:
    """
    Punto de entrada del motor NLP.

    Cuando `modo_estructurado=False` (modo libre, fuera de la entrevista):
        1. Cancelación explícita.
        2. Saludo / despedida.
        3. Intención de iniciar cotización/entrevista.
        4. Coincidencia con FAQ (umbral bajo: 1 palabra clave).
        5. Off-topic (si no matchea nada relevante y contiene pistas).
        6. Desconocido (fallback) — el router lo escala a la IA.

    Cuando `modo_estructurado=True` (dentro de la entrevista o captura de
    contacto): solo se reconoce cancelación explícita o una FAQ con
    evidencia fuerte (>=2 palabras clave, o el mensaje contiene '?'/'¿').
    Esto evita que una respuesta legítima del usuario (ej. "quiero cambiar
    el piso de la cocina" como descripción del proyecto) sea malinterpretada
    como una pregunta y desvíe el flujo de la entrevista.
    """
    if not texto or not texto.strip():
        return Intencion(nombre="vacio")

    if CANCELAR_REGEX.search(texto):
        return Intencion(nombre="cancelar", confianza=1.0)

    if modo_estructurado:
        if es_pregunta_explicita(texto):
            faq = buscar_mejor_faq(texto, umbral=1)
        else:
            faq = buscar_mejor_faq(texto, umbral=UMBRAL_CONFIANZA_FAQ_ESTRICTO)
        if faq:
            return Intencion(
                nombre="faq", confianza=0.8, faq_id=faq["id"], respuesta_faq=faq["respuesta"]
            )
        return Intencion(nombre="respuesta_campo", confianza=0.0)

    if rv.es_saludo(texto):
        return Intencion(nombre="saludo", confianza=1.0)

    if rv.es_despedida(texto):
        return Intencion(nombre="despedida", confianza=1.0)

    if INICIAR_INTERVIEW_REGEX.search(texto):
        return Intencion(nombre="iniciar_entrevista", confianza=0.9)

    faq = buscar_mejor_faq(texto)
    if faq:
        return Intencion(
            nombre="faq",
            confianza=0.8,
            faq_id=faq["id"],
            respuesta_faq=faq["respuesta"],
        )

    texto_norm = normalizar(texto)
    if any(pista in texto_norm for pista in OFFTOPIC_HINTS):
        return Intencion(nombre="off_topic", confianza=0.6)

    return Intencion(nombre="desconocido", confianza=0.0)
