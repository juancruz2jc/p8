# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/conocimiento_borradores.py
# -----------------------------------------------------------------------------
# BORRADORES DE CONOCIMIENTO (G27, parte C). data/conocimiento_borradores.json
# guarda respuestas en revisión: «general_de_obra» (las valida el arquitecto)
# y «dato_p8» (sin respuesta: es una pregunta para el dueño).
# - El chat NO usa este archivo: conocimiento.py sigue leyendo SOLO
#   conocimiento_p8.json. aprobadas() devuelve únicamente las entradas con
#   estado «aprobado» y con texto; un borrador nunca sale de aquí.
# - Para que el chat use una entrada: el arquitecto o el dueño la aprueba,
#   se copia el texto a conocimiento_p8.json (estado «aprobado», con fuente) y
#   se corre la prueba de cobertura. Ver docs/validacion_conocimiento.md.
# - como_aprobadas(): SOLO para medir (cobertura simulada, C6); no la llama
#   el chat.
# Probar: python manage.py test apps.chatbot.test_cobertura_conocimiento
# =============================================================================
"""Borradores de conocimiento: nada llega al chat hasta que se aprueba."""

import json
from pathlib import Path

RUTA = Path(__file__).resolve().parent / "data" / "conocimiento_borradores.json"
APROBADO = "aprobado"
GENERAL = "general_de_obra"
DATO_P8 = "dato_p8"


def todas() -> list:
    try:
        return list(json.loads(RUTA.read_text(encoding="utf-8")).get("entradas") or [])
    except (OSError, ValueError):
        return []


def aprobadas() -> list:
    """Las entradas aprobadas y con texto (hoy, ninguna)."""
    return [e for e in todas() if e.get("estado") == APROBADO and (e.get("respuesta_borrador") or "").strip()]


def preguntas_dueno() -> list:
    return [e for e in todas() if e.get("tipo") == DATO_P8]


def para_arquitecto() -> list:
    return [e for e in todas() if e.get("tipo") == GENERAL]


def como_aprobadas() -> list:
    """SOLO PARA MEDIR: los borradores generales con texto, con la forma de
    conocimiento_p8.json, como si estuvieran aprobados. Los dato_p8 quedan
    «por_confirmar» (sin respuesta)."""
    salida = []
    for e in todas():
        texto = (e.get("respuesta_borrador") or "").strip()
        salida.append({"id": e["id"], "tema": e.get("tema"), "palabras_clave": e.get("palabras_clave") or [],
                       "respuesta_aprobada": texto if e.get("tipo") == GENERAL else "",
                       "estado": "aprobado" if (texto and e.get("tipo") == GENERAL) else "por_confirmar",
                       "fuente": "simulado: " + (e.get("fuente") or "")})
    return salida
