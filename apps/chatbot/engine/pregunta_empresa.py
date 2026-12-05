# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/pregunta_empresa.py
# -----------------------------------------------------------------------------
# PREGUNTAS SOBRE LA EMPRESA SIN MODELO (dic-2026, Parte 2a de G25).
# «¿Ustedes hacen varios servicios o solo uno y la cotización cómo se
# maneja?» es una PREGUNTA, aunque nombre palabras del catálogo: nunca abre
# un trabajo por reglas (idea_primero.atender y _responder_pendiente lo
# consultan). Una pregunta de DOS partes con una entrada aprobada fuerte para
# cada una se responde aquí con las dos (unas 70 palabras); las de una parte
# siguen la ruta de dudas de siempre (el asesor con el modelo o, sin modelo,
# duda_segura.sin_modelo con la misma base). Lo anotado en la ficha y la
# pregunta pendiente NO se tocan: los botones del paso quedan a la vista
# (capa_intencion: pendiente_conservado).
# - es_pregunta_empresa(): signos de pregunta, interrogativas, «ustedes»,
#   «cómo se maneja», «hacen», «cuánto»... SIN un pedido explícito de trabajo
#   («¿me pueden pintar la sala?» sí es un pedido; «quiero cotizar...» también).
# - Palabras clave nuevas para que una pregunta encuentre su entrada: en
#   conocimiento_p8.json#palabras_clave (nunca se edita respuesta_aprobada).
# Probar: python manage.py test tests.guiones.test_g25_reparacion
# =============================================================================
"""Guarda de preguntas sobre la empresa y respuesta con la base de conocimiento."""

import re
from typing import Optional

from . import conocimiento, lexico, traza_turno

MAX_PALABRAS_KB = 75
MAX_ENTRADAS = 2

_INTERROGATIVA = re.compile(
    r"^(que|cual|cuales|como|cuando|cuanto|cuanta|cuantos|cuantas|donde|quien|quienes|por que|para que|"
    r"ustedes|hacen|tienen|trabajan|manejan|ofrecen|cobran|se puede|puedo|es posible|sera que|y si)\b")
_SENAL = re.compile(
    r"\b(ustedes|usted hace|hacen ustedes|que hacen|hacen varios|como se maneja|se maneja|manejan|como manejan|"
    r"como funciona|como es el|como es la|como trabajan|ofrecen|prestan|cuanto|cuanta|cuantos|cuantas|"
    r"que tal es|que incluye|incluyen|cobran)\b")
_QUIERE_SABER = re.compile(r"\b(quiero|quisiera|queria|me gustaria|necesito|deseo) (saber|preguntar|conocer|averiguar|"
                           r"consultar|que me (digan|expliquen|cuenten))\b( si)?")
# Un pedido de trabajo dentro de la pregunta: «¿me pueden pintar...?», «quiero cotizar...».
_PIDE_TRABAJO = re.compile(
    r"\b(cotizar(me|lo|la|los|las)?|me (puedes|pueden|podrias|podrian|haces|hacen) (hacer|poner|instalar|cambiar|"
    r"arreglar|construir|pintar|cotizar|enchapar|remodelar|reparar)|(quiero|quisiera|me gustaria|deseo|necesito|"
    r"tengo pensado) (que me )?(\w+ ){0,2}(hacer|poner|instalar|cambiar|arreglar|construir|pintar|remodelar|"
    r"enchapar|reparar|cotizar|levantar|tumbar|impermeabilizar)|me (puedes|pueden|podrias|podrian) "
    r"(prestar|ayudar|colaborar)|(por ?)?cuanto me (sale|saldria|cuesta|costaria|cobran|cobrarian|vale|valdria))\b")
# («¿Cuánto me sale un techo de 20 metros?» es pedir la cotización de SU trabajo.)
_PARTES = re.compile(r"\?|¿|\s+y\s+(?=(el tema|la |lo |como |cuanto|cuando|donde|que |si |en cuanto|cual|"
                     r"tambien|ademas))", re.IGNORECASE)


def es_pregunta_empresa(texto: str) -> bool:
    """¿Es una pregunta sobre la empresa (no un pedido de trabajo)?"""
    crudo = (texto or "").strip()
    if not crudo or crudo.startswith("__"):
        return False
    norm = lexico.normalizar(crudo)
    norm = re.sub(r"[^\w\s]", " ", norm)
    sin_saber = _QUIERE_SABER.sub(" ", norm)
    pregunta = ("?" in crudo or "¿" in crudo or bool(_INTERROGATIVA.match(sin_saber.strip()))
                or bool(_QUIERE_SABER.search(norm)) or bool(_SENAL.search(norm)))
    if not pregunta:
        return False
    if _PIDE_TRABAJO.search(sin_saber):
        return False
    from .idea_primero import _IDEA_SIN_DETALLE
    if _IDEA_SIN_DETALLE.search(norm):
        return False  # «tengo una idea de obra… ¿me pueden prestar el servicio?»: cuenta una idea
    from .faq_aprobada import es_pregunta
    # Con señal fuerte («ustedes», «cómo se maneja», «quisiera saber») o
    # escrita como pregunta.
    return bool(_SENAL.search(norm) or _QUIERE_SABER.search(norm) or es_pregunta(crudo))


def partes(texto: str) -> list:
    """La pregunta en sus partes («... o solo uno» / «el tema de cotización...»)."""
    trozos = [t for t in _PARTES.split(texto or "") if t and len(t.split()) >= 2]
    return [t.strip(" ,.;") for t in trozos if t.strip(" ,.;")] or [texto]


def entradas_para(texto: str) -> list:
    """Hasta 2 entradas aprobadas con coincidencia fuerte, en el orden de la pregunta."""
    elegidas = []
    for parte in partes(texto) + [texto]:
        resultados = conocimiento.buscar_conocimiento(parte, k=2)
        if not resultados or not resultados[0].fuerte or not resultados[0].aprobada:
            continue
        if len(resultados) > 1 and resultados[1].puntaje >= resultados[0].puntaje:
            continue  # empate entre dos temas en esta parte: no se adivina
        entrada = resultados[0].entrada
        if entrada.get("id") not in [e.get("id") for e in elegidas]:
            elegidas.append(entrada)
        if len(elegidas) >= MAX_ENTRADAS:
            break
    return elegidas


def respuesta(texto: str) -> Optional[tuple]:
    """(texto aprobado, ids) de una pregunta de DOS partes con una entrada
    fuerte para cada una, en ~70 palabras; None si no. Una pregunta de una
    sola parte sigue la ruta de dudas de siempre (el asesor con el modelo o,
    sin modelo, duda_segura.sin_modelo con la misma base de conocimiento)."""
    elegidas = entradas_para(texto)
    if len(elegidas) < MAX_ENTRADAS:
        return None
    textos = [conocimiento.texto_aprobado(e) for e in elegidas]
    if len(" ".join(textos).split()) > MAX_PALABRAS_KB:
        return None
    return " ".join(textos), [e.get("id") for e in elegidas]


def responder(sesion, capa: dict, texto: str) -> Optional[callable]:
    """Manejador del turno (nivel 2: base de conocimiento) o None."""
    hallado = respuesta(texto)
    if hallado is None:
        return None
    cuerpo, ids = hallado
    if cuerpo in (capa.get("ultima") or ""):
        return None  # ya lo leyó en el turno anterior: la ruta de siempre

    def manejador():
        from . import meta_intencion
        from .capa_intencion import _resp
        traza_turno.marcar_decision(2, "pregunta_empresa", "responder_kb", entradas=ids)
        opciones, selector = meta_intencion.opciones_paso(sesion, capa)
        pendiente = sesion.pregunta_pendiente or {}
        if not opciones and pendiente.get("opciones"):
            opciones = list(pendiente["opciones"])  # la pregunta del paso sigue a la vista
        estado = "contacto" if sesion.en_contacto else ("arbol" if sesion.en_arbol else "ai")
        return _resp(cuerpo, opciones, selector, estado=estado)
    return manejador
