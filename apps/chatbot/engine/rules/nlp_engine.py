# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/rules/nlp_engine.py
# -----------------------------------------------------------------------------
# Clasifica la intención de un mensaje libre: saludo, despedida, cancelar,
# iniciar cotización, FAQ, fuera de tema o desconocido (-> asesor IA).
# - Más frases para "quiero cotizar": INICIAR_INTERVIEW_REGEX.
# - Más temas fuera de alcance: OFFTOPIC_HINTS.
# - Las FAQ se editan en knowledge_base.py, no aquí.
# Literales SIN tilde. Probar: python -m pytest apps/chatbot/test_routing_normalizacion.py
# =============================================================================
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
from dataclasses import dataclass, field
from typing import Optional

from .comprension_turno import parece_pregunta
from .knowledge_base import FAQ_BASE
from . import regex_validators as rv
from . import servicios_catalogo as catalogo
from .. import glosario

# Única fuente de verdad de la normalización de texto (ver regex_validators.py).
# Se re-exporta aquí para no romper a quien ya importaba `normalizar` desde
# este módulo.
normalizar = rv.normalizar


@dataclass
class Intencion:
    nombre: str                     # ej: "faq", "iniciar_entrevista", "off_topic"
    confianza: float = 0.0
    faq_id: Optional[str] = None
    respuesta_faq: Optional[str] = None
    metadata: dict = field(default_factory=dict)


# Intenciones "de control" de la conversación (no son FAQ).
# Literales SIEMPRE sin tilde: se evalúan contra `normalizar(texto)` (ver
# `clasificar_intencion`), nunca contra el texto crudo del usuario. Antes se
# comparaban contra el texto tal cual llegaba, así que "cotización" (con
# tilde) no matcheaba "cotizacion" y el mensaje caía en "desconocido",
# escalando a la IA en vez de arrancar la entrevista.
INICIAR_INTERVIEW_REGEX = re.compile(
    r"\b(cotizacion|cotizar|presupuesto|quiero (un|una) (remodelacion|construccion|proyecto)|"
    r"necesito (remodelar|construir)|hacer un proyecto|quiero remodelar|quiero construir)\b"
)

# Addendum: red de causa raíz para "quiero hacer una remodelación",
# "necesito una construcción", "quiero arreglar mi baño" y similares —
# antes NINGUNO de estos calzaba con INICIAR_INTERVIEW_REGEX (exige la
# forma exacta "quiero un/una <categoría>" o un verbo específico) y
# terminaban escalando al asesor RAG sin necesidad, ya que el árbol de
# botones los resuelve perfecto. Estructural a propósito, NO un simple
# "cualquier palabra de categoría en el mensaje": exige un verbo de
# intención/necesidad Y que el texto mencione una categoría real del
# árbol (`servicios_catalogo.detectar_categoria_en_texto`, mismas palabras
# clave que ya existen para el hint RAG↔árbol — ver ese módulo). Deja los
# casos ambiguos (sin verbo, o sin categoría reconocible) para la red de
# seguridad de la pieza 2 (sugerencia "Quiero cotizar" desde el RAG).
VERBO_INTENCION_PROYECTO_REGEX = re.compile(r"\b(quiero|necesito|deseo|me gustaria)\b")

# Intención de avanzar con la solicitud SIN nombrar el proyecto, refiriéndose
# a él con un pronombre ("quiero cotizarlo", "ayúdenme a avanzar con eso").
# INICIAR_INTERVIEW_REGEX no lo cubre: exige `cotizar` como palabra completa
# ("cotizarlo" no calza) y no tiene ninguna forma de "avanzar con eso". Junto
# con `tema_sesion` (ver router.py) permite preguntar "¿es sobre <tema>?" en
# vez de asumir la categoría. Deliberadamente NO incluye "seguir/continuar con
# eso" a secas: es demasiado ambiguo ("seguimos con lo que hablábamos" puede
# ser solo seguir conversando).
INTENCION_AVANZAR_SIN_CATEGORIA_REGEX = re.compile(
    r"\b(cotiz(arlo|arla|arlos|arlas|arme|amos|emos)|"
    r"(avanzar|proceder|arrancar|empezar)\s+con\s+(eso|esto|ello|el proyecto|la obra|el trabajo)|"
    r"(avanzar|proceder|seguir|continuar)\s+con\s+(la|mi|el)\s+(solicitud|cotizacion|proceso))\b"
)

# Patrón hermano de INICIAR_INTERVIEW_REGEX: agendar/programar una visita
# técnica también debe arrancar la entrevista de captura de datos. Agendar
# de forma automática (Google Calendar) es de Fase 2; por ahora lo correcto
# es capturar la solicitud igual que con una cotización, para que el equipo
# la evalúe después — sin esto, "quiero agendar una visita en Cali" caía en
# "desconocido" y se escalaba a la IA, que respondía de forma defensiva.
#
# Addendum (incidente reportado por Juanito: el RAG inventó fechas y horas
# concretas cuando le pidieron "agendar una visita" — ver `prompts.py` para
# la regla de seguridad agregada al prompt del RAG como red adicional).
# La versión anterior de este patrón exigía el verbo EXACTO ("agendar",
# no "agendarme"/"agenden"/"agéndame") pegado directamente a "visita",
# "inspección" o "diagnóstico" — dejaba fuera formas conjugadas o con
# pronombre clítico ("podrían agendarme una visita", "quiero que me
# agenden una cita") y la palabra "cita" (sinónimo natural de "visita"
# que ningún usuario dudaría en usar). "agend*" por sí solo ya es
# suficiente en este dominio: aquí "agendar" SIEMPRE es agendar una
# visita, nunca otra cosa — no hace falta que aparezca ningún sustantivo
# cerca. "programar"/"coordinar" sí son más ambiguos en español general
# (programar un pago, coordinar con alguien), así que para esos dos se
# sigue exigiendo un sustantivo de visita/cita cerca, o una referencia
# vaga a ella (mismo criterio que `INTENCION_AVANZAR_SIN_CATEGORIA_REGEX`
# para "cotizarlo").
AGENDAR_VERBO_REGEX = re.compile(r"\b(agend\w*|programa\w*|coordin\w*)\b")
AGENDAR_OBJETO_REGEX = re.compile(r"\b(visita|cita|inspeccion|diagnostico|eso|esto|ello|lo)\b")


def _es_intencion_agendar(texto_norm: str) -> bool:
    m = AGENDAR_VERBO_REGEX.search(texto_norm)
    if not m:
        return False
    if m.group(1).startswith("agend"):
        return True
    return bool(AGENDAR_OBJETO_REGEX.search(texto_norm))

# Saludo(s) al inicio del mensaje ("hola, buenas tardes, ...") y frases de
# pura cortesía que no son una consulta. Ver el bloque de saludo en
# `clasificar_intencion`.
SALUDO_INICIAL_REGEX = re.compile(
    r"^(\s*[,.!¡]*\s*(hola|holi|buenas|buenos\s*dias|buenas\s*tardes|buenas\s*noches|buen\s*dia|"
    r"que\s*tal|hey|saludos)\b)+"
)
CORTESIA_REGEX = re.compile(
    r"^(como\s+(estas|esta|estan|vas|va|te\s+va|le\s+va)|que\s+mas|todo\s+bien|"
    r"un\s+saludo|mucho\s+gusto|buen\s+dia|espero\s+que\s+(estes|este)\s+bien)\b[\s\w]{0,15}$"
)

CANCELAR_REGEX = re.compile(r"\b(cancelar|salir|detener|ya no quiero|olvidalo)\b")

# Palabras que indican que el mensaje probablemente no tiene relación
# con construcción/remodelación. Se comparan contra texto normalizado, así
# que basta la forma sin tilde de cada una (las variantes con tilde nunca
# podían matchear: quedaban comparadas contra un texto ya sin diacríticos).
OFFTOPIC_HINTS = [
    "clima", "futbol", "receta", "pelicula",
    "musica", "chiste", "politica", "deportes",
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


def _intencion_faq(faq: dict, confianza: float) -> Intencion:
    """Construye la `Intencion` de una FAQ resuelta, aplicando el resaltado
    de términos del glosario educativo (Fase 2 — ver `glosario.py`) al
    texto de la respuesta. Único punto de construcción para los dos sitios
    de `clasificar_intencion` que devuelven una FAQ, así el resaltado se
    aplica siempre, sin duplicar la llamada."""
    return Intencion(
        nombre="faq",
        confianza=confianza,
        faq_id=faq["id"],
        respuesta_faq=glosario.resaltar_terminos(faq["respuesta"]),
    )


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

    texto_norm = normalizar(texto)

    if CANCELAR_REGEX.search(texto_norm):
        return Intencion(nombre="cancelar", confianza=1.0)

    if modo_estructurado:
        if es_pregunta_explicita(texto):
            faq = buscar_mejor_faq(texto, umbral=1)
        else:
            faq = buscar_mejor_faq(texto, umbral=UMBRAL_CONFIANZA_FAQ_ESTRICTO)
        if faq:
            return _intencion_faq(faq, confianza=0.8)
        return Intencion(nombre="respuesta_campo", confianza=0.0)

    # iniciar_entrevista se evalúa ANTES que saludo/despedida a propósito:
    # SALUDO_REGEX matchea con `search()` en cualquier posición inicial del
    # mensaje, así que "Hola, quisiera una cotización..." coincide con
    # "hola" y, si saludo se revisara primero, la intención real (arrancar
    # la entrevista) nunca se llegaría a evaluar. Un saludo + petición
    # explícita en el mismo mensaje debe tratarse como la petición.
    if (
        INICIAR_INTERVIEW_REGEX.search(texto_norm)
        or _es_intencion_agendar(texto_norm)
        or INTENCION_AVANZAR_SIN_CATEGORIA_REGEX.search(texto_norm)
    ):
        return Intencion(nombre="iniciar_entrevista", confianza=0.9)

    # Addendum: "quiero/necesito ... <categoría real>" (ver
    # VERBO_INTENCION_PROYECTO_REGEX arriba) — se evalúa aparte porque
    # depende del catálogo, no de un patrón fijo como el bloque anterior.
    # Pero una PREGUNTA ("quiero saber cuánto cuesta un piso", "necesito saber
    # si hacen fachadas") no es pedir el menú: la responde el asesor y el
    # sistema recuerda lo que contó (ver router `_recordar_necesidad`). Antes
    # caía aquí y el cliente recibía los botones del árbol en vez de respuesta.
    if (VERBO_INTENCION_PROYECTO_REGEX.search(texto_norm)
            and catalogo.detectar_categoria_en_texto(texto) is not None
            and not parece_pregunta(texto)):
        return Intencion(nombre="iniciar_entrevista", confianza=0.8)

    if rv.es_saludo(texto):
        # "Hola, ¿qué servicios me ofreces?": el saludo no se come la
        # pregunta (antes respondía solo la bienvenida). Se clasifica lo que
        # viene después del saludo; si es cortesía ("cómo estás"), es saludo.
        resto = SALUDO_INICIAL_REGEX.sub("", texto_norm).strip(" ,.;:!¡?¿")
        if len(resto.split()) >= 2 and not CORTESIA_REGEX.match(resto):
            intencion_resto = clasificar_intencion(resto)
            if intencion_resto.nombre not in ("vacio", "saludo"):
                return intencion_resto
        return Intencion(nombre="saludo", confianza=1.0)

    # "Gracias, ¿y cuánto cuesta el estuco?" es una pregunta, no una despedida.
    if rv.es_despedida(texto) and not parece_pregunta(texto):
        return Intencion(nombre="despedida", confianza=1.0)

    faq = buscar_mejor_faq(texto)
    if faq:
        return _intencion_faq(faq, confianza=0.8)

    if any(pista in texto_norm for pista in OFFTOPIC_HINTS):
        return Intencion(nombre="off_topic", confianza=0.6)

    return Intencion(nombre="desconocido", confianza=0.0)
