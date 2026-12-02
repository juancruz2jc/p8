# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/rules/servicios_catalogo.py
# -----------------------------------------------------------------------------
# Lee chatbot_p8/data/arbol_servicios.json y arma los MENÚS del árbol.
# - Agrupar servicios en submenús: SECCION_LABELS, CONSTRUCCION_GRUPOS,
#   SUBGRUPOS_GRUPO.
# - Palabras que identifican cada categoría: HINT_BUSQUEDA_RAG.
# Tras editar el JSON reinicia el servidor (se carga una vez y se cachea).
# =============================================================================
"""
servicios_catalogo.py
======================
Carga `chatbot_p8/data/arbol_servicios.json` (fuente de verdad cerrada en
el Paso 1 del rediseño) y expone consultas de solo lectura para la Fase 1
del árbol de decisión: categorías, agrupación en submenús cuando una
categoría tiene demasiados servicios para un solo menú (Ley de Miller,
~7 opciones), y resolución de un servicio puntual.

La agrupación en submenús (`SECCION_LABELS`, `CONSTRUCCION_GRUPOS`) es una
decisión de UX del chatbot, no un dato extraído del documento — por eso
vive aquí y no en el JSON ni en el parser (que ya están cerrados).
"""

import json
import re
from pathlib import Path
from typing import Optional

from django.conf import settings

from . import regex_validators as rv

ID_NO_SEGURO = "no_seguro"
SENTINEL_IR_A_RAG = "__ir_a_rag__"
SENTINEL_VOLVER = "__volver__"

_catalogo_cache: Optional[dict] = None


def _ruta_arbol_servicios() -> Path:
    chatbot_path = Path(settings.CHATBOT_PATH)
    if not chatbot_path.is_absolute():
        chatbot_path = Path(settings.BASE_DIR) / chatbot_path
    return chatbot_path / "data" / "arbol_servicios.json"


def _cargar() -> dict:
    """Carga perezosa y cacheada (singleton a nivel de proceso, igual que
    el adaptador RAG en `engine/adapter.py`)."""
    global _catalogo_cache
    if _catalogo_cache is not None:
        return _catalogo_cache

    with open(_ruta_arbol_servicios(), encoding="utf-8") as f:
        data = json.load(f)

    servicios_por_categoria: dict[str, dict[str, dict]] = {}
    for servicio in data["servicios"]:
        cat = servicio.get("categoria")
        if not cat:
            continue
        servicios_por_categoria.setdefault(cat, {})[servicio["id"]] = servicio

    _catalogo_cache = {
        "categorias": data["categorias"],  # dict ordenado: id -> {nombre, servicio_ids}
        "servicios_por_categoria": servicios_por_categoria,
    }
    return _catalogo_cache


# ---------------------------------------------------------------------------
# Agrupación en submenús (dominio del chatbot — ver docstring del módulo)
# ---------------------------------------------------------------------------

# `seccion` (solo presente en servicios del documento de remodelación) ->
# etiqueta legible de submenú.
SECCION_LABELS = {
    "1": "Pisos — enchape y cerámica",
    "2": "Paredes — repello y estuco",
    "3": "Pintura de paredes",
    "4": "Cielos rasos",
    "6": "Pisos especializados",
    "7": "Drywall y divisiones livianas",
}

# El documento de construcción no trae columna `seccion` en el JSON (esa
# extracción es exclusiva del documento de remodelación — ver
# `parse_arbol_servicios.py`). Sus 20 servicios se agrupan aquí a mano por
# FASE del documento fuente, en 5 grupos de ≤7 para respetar Miller.
CONSTRUCCION_GRUPOS = {
    "terreno": {"label": "Preparación del terreno", "ids": ["1", "2", "3"]},
    "cimentacion": {"label": "Cimentación", "ids": ["4", "5"]},
    "estructura": {
        "label": "Estructura (muros, columnas, cubierta)",
        "ids": ["6", "7", "8", "9", "10", "11", "12"],
    },
    "redes": {"label": "Redes de agua, aguas negras y luz", "ids": ["13", "14", "15", "16"]},
    "cierre": {"label": "Pisos interiores y cierre de obra gris", "ids": ["17", "18", "19", "20"]},
}

UMBRAL_SUBMENU = 7  # Ley de Miller: por encima de esto, se agrega un nivel intermedio.

# División de un nivel adicional para grupos puntuales que, incluso como
# submenú de sección, siguen por encima del rango recomendado por la Ley de
# Miller (~5-7). Hoy solo aplica a "Paredes, repello y estuco" (seccion "2"
# de pisos_paredes_pintura): 8 servicios reales. Se separa "preparación de
# la pared" (demolición + los 3 tipos de repello) de "acabado final" (los 4
# tipos de estuco) — corte que calza con los ids reales del grupo (5,
# 6a-6c vs. 7a-7d) y con el orden natural del trabajo: el repello va antes
# del estuco. Es una decisión de UX del chatbot (igual que
# `CONSTRUCCION_GRUPOS`), no un dato extraído del documento — por eso vive
# aquí y no en el JSON ni en el parser.
SUBGRUPOS_GRUPO = {
    ("pisos_paredes_pintura", "2"): {
        "preparacion": {
            "label": "Demolición y repello (preparación de la pared)",
            # 35 (lineales: relleno) viene de la lista de precios del dueño
            # (2026-07); va con el repello porque el relleno es preparación.
            "ids": ["5", "6a", "6b", "6c", "35"],
        },
        "acabado_estuco": {
            "label": "Estuco (acabado final)",
            # 34 (lineales: estuco), misma lista de precios del dueño.
            "ids": ["7a", "7b", "7c", "7d", "34"],
        },
    },
}

# Palabras clave por categoría para sesgar la búsqueda vectorial del asesor
# RAG hacia el documento/sección correspondiente cuando el usuario cambia
# de modo (árbol -> RAG) sin perder el contexto de qué venía explorando —
# ver `apps/chatbot/engine/router.py` y `chatbot_p8/src/rag_pipeline.py`.
# Deliberadamente NO son la pregunta del usuario ni se le muestran al LLM
# como si el usuario las hubiera escrito: son una consulta de búsqueda
# adicional para el retriever (mismo mecanismo que ya usa
# `reformular_consulta` para la consulta reescrita).
HINT_BUSQUEDA_RAG = {
    "pisos_paredes_pintura": "pisos paredes pintura enchape cerámica repello estuco cielo raso acabados",
    "bano_cocina_integral": "remodelación integral de baño o cocina mesón sanitarios",
    "plomeria_electricidad": "instalaciones hidrosanitarias plomería tubería agua potable aguas negras eléctrico",
    "carpinteria": "puertas ventanas closets muebles a medida carpintería",
    "fachada_exteriores": "fachada exteriores enchape de fachada rampas accesos",
    "construccion_nueva": "construcción nueva obra gris cimentación estructura mampostería",
}


def hint_busqueda_categoria(categoria_id: Optional[str]) -> Optional[str]:
    """Frase de palabras clave para sesgar el retriever hacia la categoría
    dada, o None si no hay categoría o no se reconoce (ej. `no_seguro`)."""
    if not categoria_id:
        return None
    return HINT_BUSQUEDA_RAG.get(categoria_id)


# Palabras funcionales que aparecen dentro de las frases de
# HINT_BUSQUEDA_RAG (ej. "remodelación integral DE baño O cocina...") y que,
# solas, no identifican ninguna categoría — sin este filtro,
# `detectar_categoria_en_texto` matchearía "de"/"o" contra prácticamente
# cualquier oración en español. El umbral de longitud mínima (ver abajo) es
# la segunda red de seguridad, por si aparece alguna otra palabra corta que
# no esté en esta lista.
_STOPWORDS_HINT = {"de", "o", "y", "la", "el", "los", "las", "un", "una", "en", "con", "para", "del", "al", "a"}
_LONGITUD_MINIMA_PALABRA_CLAVE = 4


_MANO_DE_OBRA_RE = re.compile(r"\bmanos?\s+de\s+obras?\b")


def _patron_palabra_clave(palabra_norm: str) -> "re.Pattern":
    """Patrón que acepta singular y plural de una palabra clave, sea cual sea
    la forma en que esté escrita en `HINT_BUSQUEDA_RAG` ("puertas" calza con
    "puerta", "sanitario" con "sanitarios", "paredes" con "pared"). Antes se
    exigía la palabra exacta, así que "cuánto cuesta una puerta" no detectaba
    carpintería aunque "puertas" sí. Se sigue exigiendo palabra completa
    (`\\b`), y el umbral de longitud mínima se evalúa sobre la palabra
    original, no sobre la raíz."""
    raices = {palabra_norm}
    if palabra_norm.endswith("s"):
        raices.add(palabra_norm[:-1])            # puertas -> puerta
    if palabra_norm.endswith("es") and len(palabra_norm) - 2 >= _LONGITUD_MINIMA_PALABRA_CLAVE:
        raices.add(palabra_norm[:-2])            # paredes -> pared
    alternativas = "|".join(re.escape(r) for r in sorted(raices, key=len, reverse=True))
    return re.compile(rf"\b(?:{alternativas})(?:e?s)?\b")


def detectar_categoria_en_texto(texto: str) -> Optional[str]:
    """Busca en texto libre una mención directa de alguna categoría real
    del árbol, reutilizando las MISMAS palabras clave de
    `HINT_BUSQUEDA_RAG` (ya elegidas para representar cada categoría, ver
    esa constante) — no una lista nueva y separada. Devuelve el primer
    `categoria_id` cuya palabra clave aparece como palabra completa en el
    texto normalizado, o `None` si ninguna calza.

    Uso doble (addendum): (1) ampliar `iniciar_entrevista` en
    `nlp_engine.py` para frases como "quiero hacer una remodelación" que
    antes escalaban al RAG sin necesidad; (2) decidir si la respuesta del
    asesor RAG debe cerrar sugiriendo "Quiero cotizar" (ver `router.py`) —
    solo cuando el mensaje realmente menciona algo del dominio, nunca en
    preguntas genuinamente informativas ("¿hacen descuentos?").

    Deliberadamente tolerante a algún falso positivo ocasional (ej. la
    palabra "agua" sola): prioriza los casos claros, no una clasificación
    perfecta — ver el addendum que introdujo esta función."""
    texto_norm = rv.normalizar(texto)
    # "mano de obra" es un término de PRECIO presente en casi cualquier
    # pregunta de costos ("¿cuánto cuesta ..., solo mano de obra?"), no una
    # mención de la categoría "obra gris" (construccion_nueva). Sin quitarlo,
    # la palabra clave "obra" clasificaba esas preguntas como construcción
    # nueva y, con `tema_sesion`, pisaba el tema real que el usuario traía.
    texto_norm = _MANO_DE_OBRA_RE.sub(" ", texto_norm)
    if not texto_norm.strip():
        return None
    for categoria_id, hint in HINT_BUSQUEDA_RAG.items():
        for palabra in hint.split():
            palabra_norm = rv.normalizar(palabra)
            if palabra_norm in _STOPWORDS_HINT or len(palabra_norm) < _LONGITUD_MINIMA_PALABRA_CLAVE:
                continue
            if _patron_palabra_clave(palabra_norm).search(texto_norm):
                return categoria_id
    return None


def listar_categorias() -> list[dict]:
    """Las categorías reales del árbol + la opción de salida hacia el
    asesor RAG ('no estoy seguro'), que no es una categoría de datos."""
    categorias = _cargar()["categorias"]
    opciones = [{"id": cid, "nombre": c["nombre"]} for cid, c in categorias.items()]
    opciones.append({"id": ID_NO_SEGURO, "nombre": "No estoy seguro / hablar con un asesor"})
    return opciones


def nombre_categoria(categoria_id: str) -> str:
    return _cargar()["categorias"].get(categoria_id, {}).get("nombre", categoria_id)


def categoria_valida(categoria_id: str) -> bool:
    return categoria_id in _cargar()["categorias"]


def servicios_de_categoria(categoria_id: str) -> dict:
    """id de servicio -> dict del servicio, acotado a esta categoría."""
    return _cargar()["servicios_por_categoria"].get(categoria_id, {})


def grupos_de_categoria(categoria_id: str) -> Optional[dict]:
    """
    Devuelve {grupo_id: {"label": str, "servicios": [servicio, ...]}} si la
    categoría necesita un nivel intermedio de submenú, o None si sus
    servicios caben en un único menú (<= UMBRAL_SUBMENU opciones).
    """
    servicios = servicios_de_categoria(categoria_id)
    if not servicios:
        return None

    if categoria_id == "construccion_nueva":
        grupos = {}
        for gid, info in CONSTRUCCION_GRUPOS.items():
            items = [servicios[sid] for sid in info["ids"] if sid in servicios]
            if items:
                grupos[gid] = {"label": info["label"], "servicios": items}
        return grupos or None

    if len(servicios) <= UMBRAL_SUBMENU:
        return None

    grupos: dict[str, dict] = {}
    for servicio in servicios.values():
        seccion = servicio.get("seccion")
        label = SECCION_LABELS.get(seccion, f"Otros (sección {seccion})")
        grupos.setdefault(seccion, {"label": label, "servicios": []})["servicios"].append(servicio)
    return grupos


def subgrupos_de_grupo(categoria_id: str, grupo_id: str) -> Optional[dict]:
    """
    Devuelve {subgrupo_id: {"label": str, "servicios": [servicio, ...]}} si
    ESTE grupo puntual necesita un nivel adicional de submenú (ver
    `SUBGRUPOS_GRUPO`), o None si no aplica — la gran mayoría de grupos no
    lo necesitan y siguen yendo directo de "grupo" a "servicio".
    """
    info = SUBGRUPOS_GRUPO.get((categoria_id, grupo_id))
    if not info:
        return None

    servicios = servicios_de_categoria(categoria_id)
    subgrupos: dict[str, dict] = {}
    for sgid, sg in info.items():
        items = [servicios[sid] for sid in sg["ids"] if sid in servicios]
        if items:
            subgrupos[sgid] = {"label": sg["label"], "servicios": items}
    return subgrupos or None


def obtener_servicio(categoria_id: str, servicio_id: str) -> Optional[dict]:
    return servicios_de_categoria(categoria_id).get(servicio_id)


def buscar_candidatos_por_texto(servicios: list[dict], texto: str) -> list[dict]:
    """Fallback de Fase 2: si el usuario escribió texto libre en vez de
    tocar un botón del menú de servicios, busca coincidencias por nombre
    dentro del conjunto de servicios visibles en ese menú. Puede devolver
    0, 1 o varios candidatos — varios candidatos disparan la excepción de
    desambiguación (ver `conversation_manager._avanzar_arbol`)."""
    texto_norm = rv.normalizar(texto)
    if not texto_norm:
        return []
    return [s for s in servicios if texto_norm in rv.normalizar(s["nombre"])]
