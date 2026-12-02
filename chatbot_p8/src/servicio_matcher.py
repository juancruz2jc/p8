# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — chatbot_p8/src/servicio_matcher.py
# -----------------------------------------------------------------------------
# Identifica el servicio de una pregunta para verificar precios citados.
# =============================================================================
"""
servicio_matcher.py
====================
Identificación best-effort de a qué servicio de `data/arbol_servicios.json`
se refiere una pregunta en texto libre — usada por la validación
post-generación de precios en `rag_pipeline.py` (ver
`_verificar_precios_citados`, v2) para poder comparar la cifra citada
contra el precio REAL del servicio (ground truth), en vez de solo contra
el contexto recuperado en esa llamada puntual (v1, más frágil ante un
retriever que no trajo el chunk de precio esa vez en particular).

Deliberadamente independiente de Django: `chatbot_p8` debe poder correr
solo (ver `evaluar_chatbot.py`, RAGAS), así que esto NO importa
`apps.chatbot.engine.rules.servicios_catalogo` (depende de
`django.conf.settings`) — relee `data/arbol_servicios.json` directamente,
replicando el mismo criterio de coincidencia por nombre normalizado que
ya usa el árbol de botones (`servicios_catalogo.buscar_candidatos_por_texto`),
pero en la dirección inversa: ahí el texto del usuario es corto (un botón)
y se busca como substring del nombre; aquí la pregunta es una oración
libre, así que se puntúa por superposición de tokens significativos del
nombre dentro de la pregunta.

Alcance deliberadamente acotado (ver addendum del rediseño v2): esto NO
intenta resolver el 100% de los casos de matching pregunta->servicio, eso
es justamente el trabajo del retriever vectorial. Si hay ambigüedad
genuina (0 o más de 1 servicio califican con evidencia suficiente),
`identificar_servicio` devuelve `None` — el llamador debe caer a un
mecanismo de respaldo más débil, nunca forzar una identificación de baja
confianza.
"""
import json
import os
import re
import unicodedata

_RUTA_ARBOL = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'arbol_servicios.json'
)

_servicios_cache = None

# Umbral deliberadamente conservador: exige al menos 3 tokens
# significativos en común Y que sean al menos el 35% de los tokens del
# nombre del servicio — Y que sea el ÚNICO servicio que cumpla ambas
# condiciones. Si dos o más servicios califican, se trata como
# ambigüedad genuina (nunca se "elige el mejor de varios").
UMBRAL_TOKENS_MINIMOS = 3
UMBRAL_RATIO = 0.35

_STOPWORDS = {
    'de', 'la', 'el', 'en', 'y', 'a', 'para', 'con', 'del', 'las', 'los', 'o',
    'un', 'una', 'al', 'su', 'sus', 'sobre', 'que', 'se', 'es', 'lo',
}

# Palabras de cantidad en español -> dígito, para acercar frases naturales
# ("pintura de dos manos", "estuco doble mano") a cómo el catálogo nombra
# sus variantes numeradas ("2ª mano", "doble mano"). Acotado a 1-4 (rango
# real de manos/variantes en el catálogo) — no es un normalizador
# numérico general de propósito amplio.
_PALABRAS_NUMERO = {
    'un': '1', 'uno': '1', 'una': '1', 'primer': '1', 'primera': '1', 'sencillo': '1', 'sencilla': '1',
    'dos': '2', 'segundo': '2', 'segunda': '2', 'doble': '2',
    'tres': '3', 'tercer': '3', 'tercera': '3', 'triple': '3',
    'cuatro': '4', 'cuarto': '4', 'cuarta': '4',
}


def normalizar(texto: str) -> str:
    texto = (texto or '').strip().lower()
    texto = unicodedata.normalize('NFKD', texto)
    return ''.join(c for c in texto if not unicodedata.combining(c))


def _tokenizar(texto_normalizado: str) -> set:
    # Los ordinales del catálogo ("2ª", "1ª") pierden el acento en
    # `normalizar()` (NFKD) y quedan pegados a la "a" ("2a", sin espacio)
    # — sepáralos ANTES de filtrar, o el "2" se pierde por completo (queda
    # como token "2a", que no es dígito puro ni tiene longitud >= 3).
    con_espacios = re.sub(r'(\d)([a-z])', r'\1 \2', texto_normalizado)
    limpio = re.sub(r'[^a-z0-9\s]', ' ', con_espacios)
    tokens = set()
    for palabra in limpio.split():
        palabra = _PALABRAS_NUMERO.get(palabra, palabra)
        if palabra.isdigit() or (len(palabra) >= 3 and palabra not in _STOPWORDS):
            tokens.add(palabra)
    return tokens


def _cargar_servicios() -> list:
    global _servicios_cache
    if _servicios_cache is None:
        with open(_RUTA_ARBOL, encoding='utf-8') as f:
            data = json.load(f)
        _servicios_cache = data['servicios']
    return _servicios_cache


def identificar_servicio(pregunta: str):
    """Devuelve el dict del servicio (con precio_solo_mano_obra/
    precio_con_materiales/nombre/etc., tal cual vive en
    arbol_servicios.json) si la pregunta lo identifica sin ambigüedad, o
    `None` si no hay evidencia suficiente o hay más de un candidato
    igual de válido."""
    tokens_pregunta = _tokenizar(normalizar(pregunta))
    if not tokens_pregunta:
        return None

    candidatos = []
    for servicio in _cargar_servicios():
        tokens_nombre = _tokenizar(normalizar(servicio.get('nombre', '')))
        if not tokens_nombre:
            continue
        overlap = tokens_nombre & tokens_pregunta
        if len(overlap) >= UMBRAL_TOKENS_MINIMOS and len(overlap) / len(tokens_nombre) >= UMBRAL_RATIO:
            candidatos.append(servicio)

    if len(candidatos) == 1:
        return candidatos[0]
    return None
