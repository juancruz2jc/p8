# =============================================================================
# GUÍA DE MANTENIMIENTO — chatbot_p8/src/query_rewriter.py
# -----------------------------------------------------------------------------
# Reformula la pregunta antes de buscar (sin LLM). Sinónimos: aquí.
# =============================================================================
"""Reformulación de consultas antes de la búsqueda vectorial.

El retriever (ChromaDB + paraphrase-multilingual-MiniLM-L12-v2) pierde
precisión cuando la consulta es una pregunta completa en lenguaje natural,
porque el relleno interrogativo genérico ("¿Cuánto cuesta...?", "¿Qué precio
tiene...?") es casi idéntico entre preguntas de dominios distintos y diluye,
en un modelo de embeddings compacto, la señal semántica específica (los
términos reales del servicio) que debería dominar la cercanía vectorial.

Este módulo limpia esa clase de relleno con reglas (regex), sin llamar al
LLM, antes de pasar la consulta al retriever. La pregunta original del
usuario sigue siendo la que se le muestra al LLM para redactar la
respuesta; solo la consulta de *búsqueda* se reformula.

Además de limpiar relleno interrogativo, este módulo normaliza un pequeño
conjunto de sinónimos, apócopes y erratas comunes de dominio (ver
`_SINONIMOS_ORTOGRAFIA` y `_SINONIMOS_TERMINO`) hacia el término "oficial"
que usan los documentos fuente. Motivación medida en la corrida de RAGAS
del 2026-08-23: la pregunta "¿Cuánto vale el repello fino o enrepello por
metro cuadrado?" recuperaba un contexto totalmente ajeno (precio de
porcelanato) pese a que la reformulación ya limpiaba el relleno
interrogativo.

IMPORTANTE — probado y descartado: "losa de cimentación" (la otra
pregunta que fallaba en esa misma corrida) NO tiene el mismo problema.
Se investigó como candidato a sinónimo (los documentos usan "cimentación
en losa (placa de cimentación)", orden invertido) y se probó mapear
"losa de cimentación" -> "placa de cimentación", pero medido directamente
contra la base vectorial (similarity_search_with_score) el cambio no
mueve el ranking del chunk correcto (permanece fuera del top-15, de
hecho un puesto peor: 17 -> 19). La frase "losa de cimentación" ya
aparece tal cual en el corpus (FAQ de 06_Servicios_Construccion), así
que no es una laguna léxica. El fallo real es competencia semántica
entre chunks de una pregunta conceptual/comparativa contra un corpus
denso en contenido de construcción — el mismo tipo de límite del modelo
de embeddings que motivó la búsqueda híbrida original, no algo que un
sinónimo de consulta pueda resolver. Se dejó sin mapear a propósito; no
se aplicó ningún fix a ciegas. Queda para la ronda de reranker/embeddings.

Para "enrepello" el efecto medido es igual de modesto (no saca el chunk
del top-4 por sí solo), pero se mantiene: es un sinónimo real y
correcto, de bajo riesgo, y punto de partida razonable para cuando se
revisen retrieval-side fixes (reranker/top-k) en la próxima ronda.
"""

import re

_STEM_PATTERNS = [
    r'cu[aá]nto (?:cuesta|vale|sale|cuestan|valen|cobran por|cobran|cobra)',
    r'cu[aá]nto me cuesta',
    r'qu[eé] tan caro (?:es|sale)',
    r'qu[eé] (?:precio|costo) tiene[n]?',
    r'cu[aá]l es el (?:precio|costo|valor) de',
    r'cu[aá]l es el (?:precio|costo|valor)',
    r'a c[oó]mo (?:est[aá]|sale|queda)',
    r'para qu[eé] sirve',
    r'cu[aá]ndo conviene (?:usar|utilizar)',
    r'qu[eé] ventajas tiene[n]?',
    r'por qu[eé] hay que',
    r'qu[eé] material es mejor para',
    r'c[oó]mo funciona',
    r'en qu[eé] consiste',
    r'qu[eé] incluye',
    r'qu[eé] es',
]

_STEM_REGEX = re.compile(
    r'^\s*(?:' + '|'.join(_STEM_PATTERNS) + r')\s*',
    re.IGNORECASE
)

_SALUDOS_REGEX = re.compile(
    r'^\s*(?:hola|buenas|buenos d[ií]as|buenas tardes|buenas noches)[,!.\s]*',
    re.IGNORECASE
)

_RELLENO_INICIAL_REGEX = re.compile(
    r'^\s*(?:por favor|quisiera saber|quiero saber|necesito saber|'
    r'me gustar[ií]a saber|me podr[ií]an? decir|podr[ií]an? decirme|'
    r'me pueden decir|dime|d[ií]game)[,]?\s*',
    re.IGNORECASE
)

_ARTICULOS_INICIALES = {'el', 'la', 'los', 'las', 'un', 'una', 'unos', 'unas'}

# Erratas ortográficas comunes que no son sinónimos de dominio, solo
# confusiones de escritura frecuentes en español ("loza"/crockery en vez
# de "losa"/concrete slab).
_SINONIMOS_ORTOGRAFIA = [
    (re.compile(r'\bloza\b', re.IGNORECASE), 'losa'),
]

# Sinónimos, apócopes y variantes regionales de un solo término hacia la
# palabra que usan los documentos fuente (04_Precios, 06_Servicios_
# Construccion, 07_Servicios_Remodelacion).
_SINONIMOS_TERMINO = [
    # "enrepello" sí aparece en el documento (como alias entre paréntesis
    # de "Repello fino"), pero es una palabra rara/compuesta que distorsiona
    # el embedding de una consulta corta — ver docstring del módulo.
    (re.compile(r'\benrepello\b', re.IGNORECASE), 'repello fino'),
    # "cielorraso" (una palabra) vs. el término de los documentos, siempre
    # escrito en dos palabras.
    (re.compile(r'\bcielorrasos?\b', re.IGNORECASE), 'cielo raso'),
    # "Durock" es la marca que los clientes usan en la práctica para pedir
    # lo que los documentos llaman genéricamente "Superboard" (fibrocemento).
    (re.compile(r'\bdurock\b', re.IGNORECASE), 'superboard'),
    # "friso" es el sinónimo regional (Costa Caribe colombiana) de repello
    # de pared; la empresa tiene cobertura nacional.
    (re.compile(r'\bfrisos?\b', re.IGNORECASE), 'repello'),
    # "baldosín"/"baldosa" es el término coloquial colombiano para la
    # cerámica de piso/pared; los documentos solo usan "cerámica".
    (re.compile(r'\bbaldos(?:[ií]nes?|as?)\b', re.IGNORECASE), 'cerámica'),
]


def _normalizar_sinonimos(texto: str) -> str:
    """Aplica primero las erratas ortográficas y luego los sinónimos de
    término, para que una errata dentro de un término compuesto quede
    corregida antes de evaluar los patrones de sinónimos.
    """
    for patron, reemplazo in _SINONIMOS_ORTOGRAFIA:
        texto = patron.sub(reemplazo, texto)
    for patron, reemplazo in _SINONIMOS_TERMINO:
        texto = patron.sub(reemplazo, texto)
    return texto


def reformular_consulta(pregunta: str) -> str:
    """Extrae los términos de búsqueda relevantes de una pregunta natural.

    Quita saludos, relleno conversacional y "muletillas" interrogativas
    (cuánto cuesta / qué precio tiene / cuál es el valor de / etc.), y el
    artículo inicial que suele quedar después de removerlas, para que la
    consulta que llega al retriever se parezca más a las palabras clave
    del contenido indexado. También normaliza un pequeño conjunto de
    sinónimos/erratas de dominio conocidos hacia el término que usan los
    documentos fuente (ver `_normalizar_sinonimos`).

    Si el resultado queda vacío o demasiado corto (la pregunta no coincidía
    con ningún patrón conocido y el texto no tenía relleno reconocible),
    se retorna la pregunta original sin modificar como salvaguarda.
    """
    if not pregunta or not pregunta.strip():
        return pregunta

    texto = pregunta.strip()
    texto = texto.replace('¿', '').replace('?', '').strip()
    texto = _normalizar_sinonimos(texto)

    texto = _SALUDOS_REGEX.sub('', texto)
    texto = _RELLENO_INICIAL_REGEX.sub('', texto)
    texto = _STEM_REGEX.sub('', texto, count=1)

    palabras = texto.split()
    while palabras and palabras[0].lower().strip(',.') in _ARTICULOS_INICIALES:
        palabras.pop(0)
    texto = ' '.join(palabras)

    texto = re.sub(r'\s+', ' ', texto).strip()

    if len(texto) < 2:
        return pregunta.strip()

    return texto
