# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/validador_asesor.py
# -----------------------------------------------------------------------------
# Revisa la respuesta del asesor (modelo) ANTES de mostrarla. Si falla, quien
# llama usa la respuesta segura fija (duda_segura.RESPUESTA_SEGURA).
#   V1 cifras_inventadas(): toda cifra de la respuesta (medidas, cantidades,
#      años, porcentajes) debe estar en el mensaje del cliente o en los textos
#      consultados (pasajes de los documentos y la situación de la cotización).
#   V2 fuera_de_tema(): la respuesta debe tratar del tema de la conversación.
#      Los temas son las categorías del catálogo (por el léxico), los trabajos
#      especiales y los objetos fuera del catálogo (rejas, piscinas...). Se
#      descarta si la respuesta nombra un objeto o trabajo especial que nadie
#      nombró, o si habla de algún tema y NINGUNO es del tema de la sesión ni
#      del mensaje del cliente.
# tema_de_sesion(sesion): el tema que se pasa al asesor (adapter.get_response(tema=)).
# Probar: python manage.py test apps.chatbot.test_validador_asesor
# =============================================================================
"""
validador_asesor.py
===================
Cifras y tema de la respuesta del asesor.
"""

import re
from typing import Iterable, Optional

from . import lexico

_CIFRA = re.compile(r"\d+(?:[.,]\d+)*")


def _normalizar_cifra(cifra: str) -> str:
    """"1.000" y "1000" son la misma; "2,5" y "2.5" también."""
    sin_miles = re.sub(r"[.,](?=\d{3}(?:\D|$))", "", cifra)
    valor = sin_miles.replace(",", ".")
    if "." in valor:
        valor = valor.rstrip("0").rstrip(".")
    return valor.lstrip("0") or "0"


def cifras(texto: str) -> set:
    """Cifras del texto. No cuenta el exponente de "m2"/"m³" ni números
    pegados a letras ("piso2")."""
    salida = set()
    for m in _CIFRA.finditer(texto or ""):
        antes = (texto or "")[m.start() - 1] if m.start() > 0 else ""
        if antes.isalpha() and antes.lower() != "x":
            continue
        salida.add(_normalizar_cifra(m.group(0)))
    return salida


def cifras_inventadas(respuesta: str, consultados: Iterable[str]) -> set:
    """Cifras de la respuesta que no aparecen en ningún texto consultado."""
    permitidas = set()
    for texto in consultados:
        permitidas |= cifras(texto or "")
    return cifras(respuesta) - permitidas


# ---------------------------------------------------------------------------
# Tema
# ---------------------------------------------------------------------------
def _objetos_regex():
    from .rules.conversation_manager import OBJETOS_FUERA_DE_CATALOGO_REGEX
    return OBJETOS_FUERA_DE_CATALOGO_REGEX


def _categoria(clave: Optional[str]) -> Optional[str]:
    return clave.split(":", 1)[0] if clave and ":" in clave else clave


def temas_de_texto(texto: str) -> set:
    """Categorías del catálogo, trabajos especiales y objetos que nombra."""
    if not texto:
        return set()
    temas = set()
    for c in lexico.buscar(texto):
        entrada = c.entrada
        if c.conteo:
            continue
        if entrada.tipo == "servicio":
            temas.add(_categoria(entrada.ident))
        elif entrada.tipo in ("familia", "ambiguo"):
            try:
                alcanzados = lexico.alcanzables({"familia": entrada.ident})
            except Exception:  # familia desconocida: no aporta tema
                alcanzados = set()
            temas |= {_categoria(s) for s in alcanzados}
        elif entrada.tipo == "especial":
            temas.add(f"especial:{entrada.ident}")
    for m in _objetos_regex().finditer(lexico.normalizar(texto)):
        temas.add("objeto:" + re.sub(r"(es|s)$", "", m.group(0).split()[0]))
    return {t for t in temas if t}


def tema_de_sesion(sesion) -> set:
    """El tema de la conversación: servicios de la solicitud, categoría del
    árbol, idea en curso, tema actual y lo que contó el cliente."""
    if sesion is None:
        return set()
    from . import preguntas_turno
    temas = set()
    for s in sesion.servicios_acumulados or []:
        categoria = s.get("categoria") or _categoria(s.get("clave"))
        if categoria:
            temas.add(categoria)
        if s.get("personalizado") or s.get("descripcion_cliente"):
            temas |= temas_de_texto(" ".join(str(s.get(k) or "") for k in ("nombre", "descripcion_cliente")))
    if sesion.arbol_categoria:
        temas.add(sesion.arbol_categoria)
    idea = sesion.idea or {}
    if idea.get("clave"):
        temas.add(_categoria(idea["clave"]))
    if (sesion.arbol_resultado or {}).get("categoria"):
        temas.add(sesion.arbol_resultado["categoria"])
    servicio = preguntas_turno.servicio_actual(sesion) or {}
    if servicio.get("clave"):
        temas.add(_categoria(servicio["clave"]))
    textos = [servicio.get("texto"), (sesion.necesidad or {}).get("texto")] + list(
        getattr(sesion, "idea_texto", None) or [])
    for texto in textos:
        temas |= temas_de_texto(texto or "")
    return {t for t in temas if t}


def fuera_de_tema(respuesta: str, pregunta: str, tema: Optional[Iterable[str]]) -> bool:
    """¿La respuesta habla de otro tema? Solo si nombra algún tema y ninguno
    es del tema de la sesión ni del mensaje del cliente."""
    temas_respuesta = temas_de_texto(respuesta)
    if not temas_respuesta:
        return False
    permitidos = set(tema or []) | temas_de_texto(pregunta)
    if not permitidos:
        return False
    # Un objeto o trabajo especial concreto (rejas, piscina...) que nadie
    # nombró: la respuesta se fue a otro tema aunque comparta una categoría
    # amplia (pintar una reja y pintar la cocina son "pintura").
    concretos = {t for t in temas_respuesta if t.startswith(("objeto:", "especial:"))}
    if concretos and not (concretos & permitidos):
        return True
    return not (temas_respuesta & permitidos)


def motivo(respuesta: str, pregunta: str, consultados: Iterable[str], tema: Optional[Iterable[str]]) -> Optional[str]:
    """"cifra_inventada", "otro_tema" o None."""
    if cifras_inventadas(respuesta, [pregunta, *consultados]):
        return "cifra_inventada"
    if fuera_de_tema(respuesta, pregunta, tema):
        return "otro_tema"
    return None
