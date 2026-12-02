# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/glosario.py
# -----------------------------------------------------------------------------
# Resalta términos técnicos en respuestas del chatbot con enlace a /aprende/.
# Término nuevo: agrégalo con el slug del artículo (debe existir en
# apps/portal/articulos.py). El texto del LLM se ESCAPA antes: no lo quites.
# =============================================================================
"""
glosario.py
===========
Fase 2 del glosario educativo (ver `apps.portal.models.ArticuloEducativo`):
detecta menciones de términos técnicos en las respuestas del asesor RAG y
de las FAQs del motor de reglas, y las envuelve en un link clickeable hacia
`/aprende/<slug>/` con un tooltip (`resumen_corto` del artículo).

Alcance deliberado (ver `router.py` y `rules/nlp_engine.py`, únicos dos
puntos que llaman a `resaltar_terminos`): SOLO texto de RAG y de FAQs.
Nunca se aplica al texto de los menús del árbol de decisión — ese texto
nunca pasa por esta función.

Requisito de seguridad (no opcional): el texto de entrada puede venir de
un LLM (RAG) y nunca es confiable. `resaltar_terminos` escapa CADA
fragmento de texto original antes de devolverlo; los únicos tags HTML que
produce son `<a href="/aprende/<slug>/" ...>`, construidos enteramente a
partir de datos propios (slug/resumen_corto de `ArticuloEducativo`), nunca
a partir de texto interpretado del LLM. El texto ya viaja como `reply` en
el JSON del endpoint; el frontend (`static/js/chat.js`, función
`addBubble`) ya renderiza las burbujas del bot con `marked.parse()` +
`DOMPurify.sanitize()` — `marked` deja pasar HTML embebido en el markdown
tal cual (verificado con marked@12 real), así que estos tags sobreviven
intactos hasta el DOM, y DOMPurify es la segunda capa de defensa que
elimina cualquier cosa peligrosa que se hubiera colado.
"""
import html
import re
import unicodedata
from typing import Optional

CLASE_CSS_TERMINO = "chat-glosario-term"

# Mapa slug -> frases gatillo (ver la ronda de confirmación con el dueño:
# "Confirmo el plan"). Los términos se escriben aquí con su ortografía
# normal (con tildes); se normalizan una sola vez al importar el módulo
# (ver `_TERMINOS_ORDENADOS`), así que no hace falta escribirlos ya
# normalizados a mano.
#
# Casos deliberadamente dejados fuera o acotados (ver la Parte 2 del plan):
# - "tipos-de-cubierta-y-techo": "techo"/"cubierta" sueltos son el trigger
#   de mayor riesgo de falso positivo de los 8 (palabras cortas y
#   genéricas), pero se aceptaron porque casi cualquier mención de "techo"
#   en este dominio SÍ es sobre el tema del artículo.
# - "como-tomar-medidas-para-tu-proyecto": sin ancla corta y distintiva
#   como el resto; se usan solo frases largas para evitar falsos positivos
#   con una palabra suelta como "medidas", a costa de menor cobertura.
TERMINOS_GLOSARIO: dict[str, list[str]] = {
    "que-es-enchapar": ["enchape", "enchapar", "enchapado"],
    "que-es-el-estuco-y-sus-acabados": ["estuco"],
    "repello-que-es-y-por-que-es-necesario": ["repello"],
    "drywall-vs-construccion-tradicional": ["drywall"],
    "que-son-los-viaticos-y-quien-los-paga": ["viáticos", "viático"],
    "como-es-el-proceso-de-instalar-un-piso": [
        "instalar un piso", "instalación de piso", "instalar el piso",
    ],
    "tipos-de-cubierta-y-techo": ["techo", "cubierta"],
    "como-tomar-medidas-para-tu-proyecto": ["tomar medidas", "tomar las medidas"],
}


def _quitar_tildes_preservando_longitud(texto: str) -> str:
    """Como `regex_validators.normalizar`, pero SIN `.strip()` y carácter
    por carácter: el resultado debe tener exactamente la misma longitud
    que `texto`, posición a posición, porque los spans de match que se
    calculan sobre el texto normalizado se usan tal cual para cortar el
    texto ORIGINAL (con tildes y mayúsculas reales) al construir la
    salida. Un carácter que no decompone a un único carácter base (caso
    raro en español) se deja tal cual en vez de arriesgar un desfase."""
    resultado = []
    for c in texto:
        base = "".join(
            ch for ch in unicodedata.normalize("NFKD", c) if not unicodedata.combining(ch)
        )
        resultado.append(base if len(base) == 1 else c)
    return "".join(resultado)


def _normalizar_termino(texto: str) -> str:
    return _quitar_tildes_preservando_longitud(texto).lower()


# (termino_normalizado, slug) — plana, sin agrupar por slug: `resaltar_terminos`
# recorre esta lista para encontrar, por cada slug, la aparición más
# temprana entre todos sus sinónimos (Fase 1), y luego decide entre slugs
# distintos que se solapan dando prioridad al término más largo/específico
# ("instalar un piso" sobre "piso", que hoy no está en la lista pero el
# mecanismo queda general para cualquier término futuro) — ver Fase 2 más
# abajo. El orden de esta lista en sí ya no es significativo.
_TERMINOS_ORDENADOS: list[tuple[str, str]] = [
    (_normalizar_termino(termino), slug)
    for slug, terminos in TERMINOS_GLOSARIO.items()
    for termino in terminos
]


def _articulos_publicados() -> dict[str, dict]:
    """slug -> {"resumen_corto": str}, solo de artículos publicados. Se
    consulta en vivo (sin caché de proceso): es una tabla de 8 filas, el
    costo de la query es insignificante frente a un turno de chat, y así
    un artículo despublicado desde el admin deja de enlazarse de
    inmediato, sin esperar a un reinicio del proceso."""
    # Import diferido: evita que `apps.chatbot` dependa de que
    # `apps.portal` (o Django) ya esté configurado en el momento en que se
    # importa este módulo (mismo criterio que `chatbot.engine.adapter`
    # con el path de `chatbot_p8`).
    from apps.portal.models import ArticuloEducativo

    return {
        a.slug: {"resumen_corto": a.resumen_corto}
        for a in ArticuloEducativo.objects.filter(publicado=True).only("slug", "resumen_corto")
    }


def _se_solapa(span: tuple[int, int], ocupados: list[tuple[int, int, str, str]]) -> bool:
    inicio, fin = span
    return any(inicio < f and i < fin for i, f, _slug, _texto in ocupados)


def resaltar_terminos(texto: Optional[str]) -> str:
    """Escapa `texto` como HTML y envuelve la primera aparición de cada
    término del glosario (con artículo publicado) en un link a
    `/aprende/<slug>/` con el `resumen_corto` como tooltip (`title`).

    Nunca resalta el mismo artículo dos veces en una misma respuesta,
    aunque calcen dos términos-sinónimo distintos del mismo slug.

    Si `texto` es None/vacío, o ningún término calza, devuelve el texto
    tal cual (solo escapado) — sin overhead de construir HTML de más."""
    if not texto:
        return html.escape(texto or "")

    texto_norm = _normalizar_termino(texto)
    articulos = _articulos_publicados()
    if not articulos:
        return html.escape(texto)

    # Fase 1: para cada slug con artículo publicado, la aparición MÁS
    # TEMPRANA en el texto entre TODOS sus términos-sinónimo — no la más
    # larga. "Resalta solo la primera aparición" es por artículo, no por
    # sinónimo: en "el enchape... el proceso de enchapar", debe resaltarse
    # "enchape" (el primero en aparecer), no "enchapar" solo por ser la
    # palabra más larga de las dos.
    candidatos_por_slug: dict[str, tuple[int, int]] = {}
    for termino_norm, slug in _TERMINOS_ORDENADOS:
        if slug not in articulos:
            continue
        patron = re.compile(r"\b" + re.escape(termino_norm) + r"\b")
        m = patron.search(texto_norm)
        if not m:
            continue
        actual = candidatos_por_slug.get(slug)
        if actual is None or m.start() < actual[0]:
            candidatos_por_slug[slug] = (m.start(), m.end())

    if not candidatos_por_slug:
        return html.escape(texto)

    # Fase 2: solapes ENTRE artículos distintos — el candidato más
    # largo/específico gana (ver docstring del módulo); a igual longitud,
    # el que aparece primero en el texto.
    candidatos = sorted(
        ((inicio, fin, slug) for slug, (inicio, fin) in candidatos_por_slug.items()),
        key=lambda c: (-(c[1] - c[0]), c[0]),
    )
    ocupados: list[tuple[int, int, str, str]] = []  # (inicio, fin, slug, texto_match)
    for inicio, fin, slug in candidatos:
        if not _se_solapa((inicio, fin), ocupados):
            ocupados.append((inicio, fin, slug, texto[inicio:fin]))

    if not ocupados:
        return html.escape(texto)

    ocupados.sort(key=lambda o: o[0])

    partes = []
    cursor = 0
    for inicio, fin, slug, texto_match in ocupados:
        partes.append(html.escape(texto[cursor:inicio]))
        resumen = articulos[slug]["resumen_corto"] or ""
        partes.append(
            f'<a href="/aprende/{html.escape(slug)}/" class="{CLASE_CSS_TERMINO}" '
            f'title="{html.escape(resumen)}">{html.escape(texto_match)}</a>'
        )
        cursor = fin
    partes.append(html.escape(texto[cursor:]))
    return "".join(partes)
