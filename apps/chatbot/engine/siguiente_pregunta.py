# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/siguiente_pregunta.py
# -----------------------------------------------------------------------------
# UN SOLO PUNTO QUE ELIGE LA SIGUIENTE PREGUNTA (G26, Parte 1a). La ficha es la
# fuente de verdad: la pregunta sale de lo que FALTA en ella, nunca de una
# constante. Con el trabajo anotado nunca se pregunta «¿Qué trabajo tienes en
# mente?».
# - ficha_de(sesion, capa) -> dict con lo anotado:
#     trabajo   el resumen del trabajo EN CURSO (pregunta abierta, cola,
#               servicio a medias; ficha_historial.resumen) o "". Los
#               servicios ya agregados no cuentan: «¿qué otro trabajo?» vale.
#     alcance   (texto, opciones) de la pregunta abierta del trabajo (elegir,
#               confirmar, tipeo, detalle) o None si no falta
#     y los detalles (detalles_obra): inmueble, pisos, toda, m2, ciudad,
#     plazo_dias, pide_estimado.
# - siguiente_pregunta(ficha, contexto) -> Pregunta(campo, texto, opciones) o
#   None. Orden: trabajo -> alcance -> tipo de inmueble -> pisos (casa) ->
#   medidas aproximadas -> ubicación -> plazo. `contexto`:
#     evitar      textos (normalizados o no) que NO se pueden repetir (I2)
#     por_defecto texto de la pregunta del trabajo (cada plantilla da el suyo)
#     sin_alcance True: no repetir la pregunta abierta del trabajo
# - para_sesion(sesion, capa, **contexto): atajo con la ficha de la sesión.
# - pregunta_de_trabajo(sesion, capa, por_defecto): lo que usan las plantillas
#   que antes preguntaban el trabajo con una constante (Parte 1b): si el
#   trabajo ya está anotado, la pregunta que falta; si no, por_defecto.
# - PREGUNTA_ALCANCE: la pregunta de alcance de una familia cuando ya se sabe
#   el inmueble (pintura: «¿Qué partes de la casa vamos a pintar?»).
# Cambiar: textos en TEXTOS y PREGUNTA_ALCANCE. El orden, en ORDEN.
# Probar: python manage.py test apps.chatbot.test_siguiente_pregunta
# =============================================================================
"""La siguiente pregunta, elegida desde lo que falta en la ficha."""

import re
from dataclasses import dataclass, field
from typing import Optional

from . import detalles_obra, lexico

ORDEN = ("trabajo", "alcance", "inmueble", "pisos", "medidas", "ubicacion", "plazo")

TEXTOS = {
    "trabajo": "¿Qué trabajo tienes en mente? Cuéntamelo con tus palabras.",
    "inmueble": "¿La obra es en una casa, un apartamento, un local o una oficina?",
    "pisos": "¿De cuántos pisos es la casa?",
    "medidas": "¿Más o menos cuántos metros cuadrados son? Si no los sabes, se miden en la visita.",
    "ubicacion": "¿En qué ciudad o municipio queda la obra?",
    "plazo": "¿Para cuándo te gustaría tenerlo listo?",
}
# Familias del léxico con su pregunta de alcance cuando ya se sabe el inmueble.
PREGUNTA_ALCANCE = {
    "pintura": "¿Qué partes de {lugar} vamos a pintar?",
}
LUGAR = {"casa": "la casa", "apartamento": "el apartamento", "local": "el local", "oficina": "la oficina"}
# Familias con la opción «Toda la casa» (todas sus opciones a la vez, Parte 1c).
FAMILIAS_CON_TODO = {"pintura"}
ETIQUETA_TODO = {"casa": "Toda la casa", "apartamento": "Todo el apartamento", "local": "Todo el local",
                 "oficina": "Toda la oficina"}
TIPOS_ALCANCE = ("elegir", "confirmar", "tipeo", "especial_detalle", "otra_cosa")


@dataclass
class Pregunta:
    campo: str
    texto: str
    opciones: Optional[list] = field(default=None)


def normalizar(texto: str) -> str:
    return re.sub(r"[^\w\s]", "", lexico.normalizar(texto or "")).strip()


def ficha_de(sesion, capa: Optional[dict]) -> dict:
    """Lo anotado en la ficha, con lo que la siguiente pregunta necesita."""
    from . import ficha_historial
    capa = capa if capa is not None else (getattr(sesion, "capa", None) or {})
    try:
        # El trabajo EN CURSO (pregunta abierta, cola, servicio a medias). Los
        # servicios ya agregados no cuentan: «¿qué otro trabajo?» es válido.
        agregados = {i for i in ficha_historial.instantanea(sesion) if i.startswith("servicio:")}
        trabajo = ficha_historial.resumen(sesion, capa, sin=agregados)
    except Exception:  # la ficha nunca rompe la respuesta
        trabajo = ""
    pendiente = getattr(sesion, "pregunta_pendiente", None) or {}
    alcance = None
    if pendiente.get("trabajo") and pendiente.get("tipo") in TIPOS_ALCANCE and pendiente.get("texto"):
        alcance = (pendiente["texto"], pendiente.get("opciones") or None)
    if not trabajo and pendiente.get("trabajo"):
        trabajo = ficha_historial.nombre_trabajo(pendiente["trabajo"])
    ficha = {"trabajo": trabajo, "alcance": alcance}
    ficha.update(detalles_obra.de_capa(capa))
    datos = getattr(sesion, "datos", None) or {}
    if not ficha.get("ciudad") and (datos.get("municipio") or datos.get("direccion")):
        ficha["ciudad"] = datos.get("municipio") or "dada"
    aplicada = getattr(sesion, "idea_aplicada", None) or {}
    if not ficha.get("m2") and aplicada.get("area"):
        ficha["m2"] = aplicada["area"]
    if not ficha.get("plazo_dias") and aplicada.get("plazo_dias"):
        ficha["plazo_dias"] = aplicada["plazo_dias"]
    return ficha


def _falta(campo: str, ficha: dict) -> bool:
    if campo == "trabajo":
        return not ficha.get("trabajo")
    if campo == "alcance":
        return bool(ficha.get("alcance"))
    if campo == "inmueble":
        return not ficha.get("inmueble")
    if campo == "pisos":
        return ficha.get("inmueble") == "casa" and not ficha.get("pisos")
    if campo == "medidas":
        return not ficha.get("m2") and not ficha.get("toda") and not ficha.get("medidas")
    if campo == "ubicacion":
        return not ficha.get("ciudad")
    if campo == "plazo":
        return not ficha.get("plazo_dias")
    return False


def _texto_alcance(ficha: dict) -> tuple:
    texto, opciones = ficha["alcance"]
    return texto, opciones


def siguiente_pregunta(ficha: dict, contexto: Optional[dict] = None) -> Optional[Pregunta]:
    """La primera pregunta de ORDEN cuyo dato falta y que no está en
    contexto["evitar"]. None si no falta nada que preguntar."""
    contexto = contexto or {}
    evitar = {normalizar(t) for t in (contexto.get("evitar") or []) if t}
    for campo in ORDEN:
        if not _falta(campo, ficha):
            continue
        if campo == "alcance" and contexto.get("sin_alcance"):
            continue
        if campo == "trabajo":
            texto, opciones = contexto.get("por_defecto") or TEXTOS["trabajo"], contexto.get("opciones_trabajo")
        elif campo == "alcance":
            texto, opciones = _texto_alcance(ficha)
        else:
            texto, opciones = TEXTOS[campo], None
        candidata = normalizar(texto)
        if any(e and (e in candidata or candidata in e) for e in evitar):
            if campo == "trabajo":
                return None  # sin el trabajo no se pregunta lo demás
            continue
        return Pregunta(campo, texto, opciones)
    return None


def para_sesion(sesion, capa: Optional[dict] = None, **contexto) -> Optional[Pregunta]:
    return siguiente_pregunta(ficha_de(sesion, capa), contexto)


def trabajo_anotado(sesion, capa: Optional[dict] = None) -> bool:
    return bool(ficha_de(sesion, capa).get("trabajo"))


def pregunta_de_trabajo(sesion, capa: Optional[dict], por_defecto: str) -> tuple:
    """(texto, opciones|None) de la pregunta del trabajo para una plantilla:
    por_defecto si no hay trabajo anotado; si lo hay, la que falta."""
    ficha = ficha_de(sesion, capa)
    if not ficha.get("trabajo"):
        return por_defecto, None
    pregunta = siguiente_pregunta(ficha, {"por_defecto": por_defecto})
    if pregunta is None:
        return "¿Seguimos con lo que tengo anotado?", None
    return pregunta.texto, pregunta.opciones


def pregunta_alcance(trabajo: dict, detalles: dict) -> Optional[str]:
    """La pregunta de alcance de la familia cuando se sabe el inmueble."""
    plantilla = PREGUNTA_ALCANCE.get(str(trabajo.get("familia") or ""))
    lugar = LUGAR.get(str(detalles.get("inmueble") or ""))
    return plantilla.format(lugar=lugar) if plantilla and lugar else None


def etiqueta_todo(trabajo: dict, detalles: dict) -> Optional[str]:
    if str(trabajo.get("familia") or "") not in FAMILIAS_CON_TODO:
        return None
    return ETIQUETA_TODO.get(str(detalles.get("inmueble") or ""), "Todo, por dentro y por fuera")
