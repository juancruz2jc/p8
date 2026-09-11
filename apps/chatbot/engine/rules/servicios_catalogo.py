# -*- coding: utf-8 -*-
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
from pathlib import Path
from typing import Optional

from django.conf import settings

from . import regex_validators as rv

ID_NO_SEGURO = "no_seguro"
SENTINEL_IR_A_RAG = "__ir_a_rag__"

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
