# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/estimado.py
# -----------------------------------------------------------------------------
# PEDIDO DE ESTIMADO CON EL TRABAJO YA ANOTADO (G26, Parte 3c). «Quisiera un
# precio», «dame un estimado», «cuánto me sale» cuando la ficha ya tiene el
# trabajo. Lo atiende ANTES del modelo (capa_intencion._atender), así una
# frase del modelo descartada no borra la ficha ni repite la pregunta.
# La respuesta:
#   (i)   dice con honestidad que un número sin ver el sitio puede fallar;
#   (ii)  explica qué datos permiten un estimado serio (DATOS_SERIOS);
#   (iii) pregunta el dato que falta (siguiente_pregunta);
#   (iv)  anota «pidió estimado» en la ficha (capa["detalles"]["pide_estimado"]
#         y capa["estimado"]["veces"]).
# A la segunda insistencia ofrece una persona (botón). Nunca inventa cifras:
# no hay números en estos textos.
# Cambiar: HONESTO / INSISTE / DATOS_SERIOS / OFRECE_PERSONA.
# Probar: python manage.py test apps.chatbot.test_estimado tests.guiones.test_g26_conversacion
# =============================================================================
"""Pedido de estimado con el trabajo anotado: honesto, sin cifras inventadas."""

from typing import Optional

from . import detalles_obra, siguiente_pregunta as sp

HONESTO = (
    "Te soy sincero: un número sin ver el sitio puede quedar lejos de la realidad; "
    "el valor exacto sale de la visita técnica.",
    "Prefiero ser honesto contigo: una cifra sin ver el lugar puede fallar por mucho; "
    "el valor exacto sale de la visita técnica.",
)
INSISTE = (
    "Entiendo que quieras una cifra ya, y no quiero darte un número que después no se cumpla.",
    "Te entiendo; aun así, un valor sin ver la obra podría engañarte, y eso no te lo quiero hacer.",
)
DATOS_SERIOS = "Para un estimado serio necesito {datos}; con eso el equipo prepara tu cotización."
OFRECE_PERSONA = "Si prefieres, una persona del equipo revisa tu caso y te contacta: toca el botón de abajo."
# Qué dato sirve, según lo que falte en la ficha.
DATO_DE_CAMPO = {
    "alcance": "qué partes vas a incluir",
    "inmueble": "si es casa, apartamento, local u oficina",
    "pisos": "cuántos pisos tiene",
    "medidas": "el tamaño aproximado en metros cuadrados",
    "ubicacion": "la ciudad de la obra",
}
DATO_ESTADO = "cómo está hoy la superficie"


def _lista(partes: list) -> str:
    return partes[0] if len(partes) == 1 else ", ".join(partes[:-1]) + " y " + partes[-1]


def aplica(sesion, capa: dict, texto: str) -> bool:
    """¿Pide un estimado con el trabajo ya anotado, fuera de la toma de datos?"""
    from .rules import conversation_manager as cmod
    if sesion.en_contacto or sesion.finalizada or not detalles_obra.pide_estimado(texto):
        return False
    if sesion.en_arbol and not sesion.pregunta_pendiente and sesion.arbol_paso not in cmod.PASOS_MENU_ARBOL:
        return False  # a mitad de un servicio del catálogo: la ruta de precios de siempre
    return sp.trabajo_anotado(sesion, capa)


def responder(sesion, capa: dict) -> dict:
    from . import capa_intencion, meta_intencion
    estado = capa.setdefault("estimado", {})
    veces = int(estado.get("veces") or 0) + 1
    estado["veces"] = veces
    capa[detalles_obra.CLAVE] = {**detalles_obra.de_capa(capa), "pide_estimado": True}
    ficha = sp.ficha_de(sesion, capa)
    faltan = [c for c in ("alcance", "inmueble", "pisos", "medidas", "ubicacion") if sp._falta(c, ficha)]
    datos = [DATO_DE_CAMPO[c] for c in faltan[:2]] + [DATO_ESTADO]
    siguiente = sp.siguiente_pregunta(ficha, {})
    pregunta = siguiente.texto if siguiente else ""
    opciones: Optional[list] = list(siguiente.opciones or []) if siguiente else []
    if veces == 1:
        texto = f"{HONESTO[0]} {DATOS_SERIOS.format(datos=_lista(datos))} {pregunta}".strip()
        opciones = opciones or None
    else:
        texto = f"{INSISTE[(veces - 2) % len(INSISTE)]} {pregunta} {OFRECE_PERSONA}".strip()
        opciones = meta_intencion.con_salida(opciones, capa=capa)
    sesion.capa = capa
    return capa_intencion._resp(texto, opciones, estado="arbol" if sesion.en_arbol else "ai")
