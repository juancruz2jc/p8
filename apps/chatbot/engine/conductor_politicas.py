# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/conductor_politicas.py
# -----------------------------------------------------------------------------
# POLÍTICAS DE LA EMPRESA EN EL MODO CONDUCTOR (N14, punto 5; prioridad
# máxima; docs/modo_conductor.md, «Políticas de la empresa»).
# El modelo solo afirma o niega una política comercial cuando una entrada
# APROBADA de conocimiento_p8.json la respalda. Dos filtros:
# - Entrada (tema_de + respaldo): el tema de la pregunta del cliente. Con
#   entrada aprobada, su texto va en DATOS_EMPRESA; sin ella, se instruye al
#   modelo con conductor_config.POLITICA_SEGURA. Materiales: siempre las dos
#   modalidades (conductor_config.RESPUESTA_MATERIALES).
# - Salida (afirmaciones): lo que la respuesta del modelo afirma o niega de
#   esos temas; el validador lo rechaza si nada aprobado lo respalda.
# Para agregar un tema: su regex de pregunta (TEMAS), las entradas que lo
# respaldan (RESPALDO) y su regex de afirmación (AFIRMA).
# N16 (dic-2026): «trabajan en» ya no es cobertura («trabajan en alturas»);
# cobertura no se activa con alturas ni con pintura exterior; el respaldo de
# cobertura es solo cobertura_popayan (zona_rural ya no va siempre);
# horario_visita no se activa con «qué hora es» ni con el horario de atención.
# texto_seguro(tema): si el tema no tiene entrada aprobada pero su entrada por
# confirmar trae «respuesta_corta», se usa ese texto en vez de POLITICA_SEGURA;
# debe contener NUCLEO_SEGURA para pasar el validador.
# N17-A: duracion_obra ya está aprobada (su texto conserva NUCLEO_SEGURA para
# las remodelaciones); «factur…» es tema pagos, y la entrada factura llega por
# palabras clave, no como respaldo.
# Probar: python manage.py test apps.chatbot.test_conductor --parallel 1
# =============================================================================
"""Temas de política comercial: detección en la pregunta y en la respuesta."""

import re
from typing import Optional

# Pregunta del cliente (texto normalizado: minúsculas, sin tildes).
TEMAS = {
    "materiales": re.compile(r"\bmateriale?s?\b"),
    "pagos": re.compile(r"\b(?:anticipos?|abonos?|cuotas?|formas? de pago|como (?:se )?pag\w*|pagar|pago|pagos|"
                        r"tarjeta|transferencia|financ\w*|de contado|credito|factur\w*)\b"),
    "garantia": re.compile(r"\bgarant\w*"),
    "plazo_obra": re.compile(r"\b(?:cuanto (?:tiempo )?(?:se )?(?:demora|demoran|tarda|tardan|dura|duran)\w*|"
                             r"duracion|en cuanto tiempo|cuando (?:terminan|acaban|empiezan|inician))\b"),
    "cobertura": re.compile(r"\b(?:cubren|cobertura|zonas? rurales?|rural|veredas?|fuera de popayan|"
                            r"otros? municipios?|otras? ciudades?|van hasta|llegan hasta)\b"),
    "horario_visita": re.compile(r"\b(?:que dias?|que horas?|horarios?|dias de visita|a que hora)\b"),
    "descuentos": re.compile(r"\b(?:descuentos?|rebajas?|promocion\w*|negociable|negociar)\b"),
    "licencias": re.compile(r"\b(?:licencias?|permisos?|tramites?|tramitan|curaduria)\b"),
}
# Temas que NO son de política aunque coincidan (la visita, la cotización).
_EXCLUYE = {
    "plazo_obra": re.compile(r"\b(?:visita|cotizacion)\b"),
    "horario_visita": re.compile(r"\b(?:queda|quedo)\b.*\bvisita\b|\bque hora es\b|\batiend\w*|\batencion\b|"
                                 r"\bwhatsapp\b|\babren\b|\bcierran\b"),
    "cobertura": re.compile(r"\balturas?\b|\bpintura\b|\bexterior\w*|\bafuera\b"),
}

# Entradas aprobadas de conocimiento_p8.json que respaldan cada tema.
RESPALDO = {
    "materiales": ("materiales",),
    "pagos": ("formas_pago",),  # la factura llega por palabras clave (entrada factura), no como respaldo
    "garantia": ("garantia",),
    "plazo_obra": ("duracion_obra",),
    "cobertura": ("cobertura_popayan",),
    "horario_visita": ("horario_visita",),
    "descuentos": ("precio_fijo",),
    "licencias": ("requisitos_construccion",),
}

# Afirmaciones (o negaciones) en la respuesta del modelo (normalizada).
_VERBOS_MATERIALES = (r"(?:encarg\w*|pon\w*|compr\w*|inclu\w*|suministr\w*|consig\w*|pag\w*|corre\w*|"
                      r"tra(?:e|emos|en|igo)\b|llev\w*|toca\w*|asum\w*|cuenta)")
AFIRMA = {
    "materiales": re.compile(r"\bmateriales?\b[^.?!]{0,60}\b" + _VERBOS_MATERIALES + r"|\b" + _VERBOS_MATERIALES
                             + r"[^.?!]{0,40}\bmateriales?\b"),
    "pagos": re.compile(r"\b(?:anticipos?|abonos?|cuotas?|formas? de pago|se paga|pagas|pagos? (?:en|con|por|al|"
                        r"contra)|tarjeta|transferencia|efectivo|financ\w*|de contado)\b"),
    "garantia": re.compile(r"\bgarant\w*"),
    "plazo_obra": re.compile(r"\b(?:tarda|demora|dura|se hace|queda list[oa]|terminamos|termina)\w*\s+(?:en\s+)?"
                             r"(?:unos?\s+|unas\s+|mas o menos\s+)?(?:\d+|un|una|dos|tres|cuatro|pocos?|pocas?)\s*"
                             r"(?:dias?|semanas?|meses|mes|horas?)\b"),
    "cobertura": re.compile(r"\b(?:cobertura|cubrimos|llegamos a|vamos a (?:cualquier|todo)|trabajamos en "
                            r"(?:todo|toda|todos|cualquier)|zonas? rurales?)\b"),
    "horario_visita": re.compile(r"\bhorario|\batendemos de\b|\babrimos\b|\bde lunes a\b|"
                                 r"\b\d{1,2}\s*(?:a\.?\s?m|p\.?\s?m)"),
    "descuentos": re.compile(r"\b(?:descuentos?|rebajas?|promocion\w*)\b"),
    "licencias": re.compile(r"\b(?:licencias?|permisos?|tramites?|tramitamos|curaduria)\b"),
    "tramites": re.compile(r"\b(?:nos encargamos|nosotros (?:nos )?(?:encargamos|gestionamos|tramitamos|"
                           r"compramos|ponemos|suministramos)|gestionamos)\b"),
}
# Las dos modalidades de cotización (lo único aprobado sobre materiales).
_SOLO_MANO = re.compile(r"\bsolo (?:la )?mano de obra\b")
_CON_MATERIALES = re.compile(r"\bmano de obra (?:mas|con|y) (?:los )?materiales\b|\bmateriales incluidos\b|"
                             r"\bincluye(?:ndo)? (?:los )?materiales\b")
# La frase de POLITICA_SEGURA (núcleo, normalizado).
NUCLEO_SEGURA = "lo define el equipo de p8"
# N51 (B2): el núcleo de la POLITICA_SEGURA nueva; las respuestas aprobadas
# que ya traen NUCLEO_SEGURA siguen valiendo.
NUCLEOS_SEGUROS = (NUCLEO_SEGURA, "queda por escrito en la cotizacion")


def norm(texto: str) -> str:
    from . import conductor_validador as vd
    return vd.norm(texto or "")


def tema_de(texto: str) -> Optional[str]:
    """El tema de política de la pregunta del cliente (el primero), o None."""
    n = norm(texto)
    for tema, regex in TEMAS.items():
        if regex.search(n) and not (tema in _EXCLUYE and _EXCLUYE[tema].search(n)):
            return tema
    return None


def respaldo(tema: Optional[str]) -> list:
    """Los textos APROBADOS que respaldan el tema (lista vacía si ninguno)."""
    if not tema:
        return []
    from . import conocimiento
    por_id = {e.get("id"): e for e in conocimiento.entradas()}
    textos = []
    for ident in RESPALDO.get(tema, ()):
        entrada = por_id.get(ident)
        if entrada and entrada.get("estado") == conocimiento.APROBADO and conocimiento.texto_datos(entrada):
            textos.append(conocimiento.texto_datos(entrada))
    return textos


def texto_seguro(tema: Optional[str]) -> str:
    """Lo que se dice de un tema sin entrada aprobada: el texto seguro de su
    entrada por confirmar (si lo tiene) o POLITICA_SEGURA."""
    from . import conductor_config as cfg
    from . import conocimiento
    por_id = {e.get("id"): e for e in conocimiento.entradas()}
    for ident in RESPALDO.get(tema or "", ()):
        seguro = conocimiento.texto_seguro(por_id.get(ident) or {})
        if seguro and NUCLEO_SEGURA in norm(seguro):
            return seguro
    return cfg.POLITICA_SEGURA


def ambas_modalidades(texto_norm: str) -> bool:
    return bool(_SOLO_MANO.search(texto_norm) and _CON_MATERIALES.search(texto_norm))


def en_frase_aprobada(texto_norm: str, fragmento: str, aprobados_norm: str) -> bool:
    """¿La frase de la respuesta que contiene el fragmento está, tal cual, en
    los textos aprobados? (el modelo repitió un dato aprobado)."""
    if not fragmento or not aprobados_norm:
        return False
    for frase in re.split(r"[.!?;]\s*", texto_norm):
        if fragmento in frase:
            frase = frase.strip(" ,")
            return len(frase) >= 15 and frase in aprobados_norm
    return False


def afirmaciones(texto_norm: str) -> list:
    """[(tema, fragmento)] de lo que la respuesta afirma o niega."""
    salida = []
    for tema, regex in AFIRMA.items():
        m = regex.search(texto_norm)
        if m:
            salida.append((tema, m.group(0)[:60]))
    return salida


def instruccion(tema: Optional[str]) -> str:
    """Lo que se le indica al modelo para este tema (va en la entrada)."""
    from . import conductor_config as cfg
    if tema == "materiales":
        return ("El cliente pregunta por materiales. Responde SOLO con esto, sin agregar nada: «"
                + cfg.RESPUESTA_MATERIALES + "»")
    if tema and not respaldo(tema):
        return ("No hay dato aprobado sobre esto. Responde SOLO con esto, sin afirmar ni negar nada más: «"
                + texto_seguro(tema) + "»")
    if tema:
        return "Usa SOLO DATOS_EMPRESA para este tema; no agregues condiciones que no estén ahí."
    return ""
