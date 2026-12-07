# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/post_envio.py
# -----------------------------------------------------------------------------
# N23: el chat DESPUÉS de enviar la solicitud, en modo conductor. Lo deciden
# las reglas; el modelo del conductor no se llama (conductor.decidir).
# - SOLICITUD ENVIADA (sin cerrar):
#     * «cambiar las medidas / el área», «son 55 m²»: pide la nueva medida
#       en m² (o la toma del mensaje), la valida y la registra con
#       apps/requests_mgmt/cambios.py (sobrescribe si la solicitud sigue sin
#       revisar; si el equipo ya la revisó, queda como nota y se marca «con
#       cambios del cliente»). Confirma «Listo, actualicé el área a X m²».
#     * Nombre, celular, correo, ubicación y visita: TEXTO_DATOS_EQUIPO (no
#       se cambian por el chat) y se ofrece dejar un comentario. N32: la
#       petición queda YA como nota («El cliente pidió corregir: correo»,
#       cambios.pedir_correccion) y marca «con cambios del cliente», aunque
#       después responda «no» al comentario.
#     * «Quiero agregar algo / dejar un comentario»: PREGUNTA_COMENTARIO; el
#       siguiente mensaje queda como nota de la solicitud.
#     * «También quiero…» (otro trabajo): nota «También quiere: …» (SERVICIO_NOTA).
#     * Lo demás (dudas, costo total, materiales, «nueva», botones): sigue el
#       flujo de siempre tras la solicitud (devuelve None).
# - CERRADA (tras «eso es todo», «gracias, nada más», la despedida): ningún
#   mensaje llama al modelo. Despedida o gracias: la despedida corta; «nueva»
#   y los botones: el flujo de siempre; N32: pedir una persona: PERSONA_CERRADA
#   (el WhatsApp, como en el rechazo del consentimiento); fuera de tema: lo
#   responde conductor._tras_envio_por_reglas; todo lo demás: TEXTO_CERRADA.
# Estado del paso: estado_conductor["post_envio"] = {"paso": "medida"|"comentario"}.
# Probar: python manage.py test apps.chatbot.test_post_envio tests.guiones.caminos --parallel 1
# =============================================================================
"""Reglas del chat después de enviar la solicitud (N23)."""

import logging
import re
from typing import Optional

from .rules import regex_validators as rv

logger = logging.getLogger(__name__)

TEXTO_CERRADA = ("Tu solicitud ya quedó registrada y no puedo modificarla desde aquí. Si quieres cambiar algo, "
                 "el equipo lo ajusta cuando te contacte, o escribe «nueva» para crear otra solicitud.")
TEXTO_DATOS_EQUIPO = "Eso lo ajusta el equipo cuando te contacte para confirmar la visita."
PREGUNTA_COMENTARIO = "¿Quieres agregar algo para el equipo?"
PIDE_MEDIDA = "¿Cuál es la nueva medida en m²? Escribe solo el número, por ejemplo 55."
REPIDE_MEDIDA = ("No logré leer la medida. Escríbeme solo el número de metros cuadrados, por ejemplo 55 "
                 "(o «no» si prefieres dejarla como estaba).")
MEDIDA_APLICADA = "Listo, actualicé el área a {m2} m²."
MEDIDA_NOTA = ("Listo, le dejé al equipo la nueva medida ({m2} m²). Como ya están revisando tu solicitud, "
               "ellos la ajustan cuando te contacten.")
MEDIDA_SIN_SOLICITUD = "No encontré tu solicitud para cambiar la medida; el equipo la ajusta cuando te contacte."
MEDIDA_SIN_CAMBIO = "Listo, la medida queda como estaba."
PIDE_COMENTARIO = "Claro, escríbeme lo que quieres que sepa el equipo."
COMENTARIO_GUARDADO = "Listo, le dejé tu comentario al equipo."
SIN_COMENTARIO = "Listo. Si necesitas algo más, aquí estoy."
CIERRE_ENVIADA = " ¿Te ayudo con algo más? Si no, ya terminamos."
# N32 (Parte 4b): pedir una persona con la conversación cerrada.
PERSONA_CERRADA = ("Tu solicitud ya está registrada y el equipo te contactará. Si quieres hablar ya con una persona, "
                   "puedes escribirnos directamente {contacto}.")
# N32 (Parte 5): el dato que pidió corregir, en la nota para el equipo.
_DATO_A_CORREGIR = (
    (re.compile(r"\b(?:correo|email|e-mail|mail)\b"), "correo"),
    (re.compile(r"\b(?:celular|telefono|numero|whatsapp)\b"), "celular"),
    (re.compile(r"\b(?:visita|cita|fecha|hora|horario|dia|reprogramar|aplazar|adelantar)\b"), "fecha de la visita"),
    (re.compile(r"\b(?:direccion|ubicacion|punto|mapa|barrio|municipio)\b"), "dirección"),
    (re.compile(r"\bnombre\b"), "nombre"),
)
SERVICIO_NOTA = "Listo, le dejé al equipo que también quieres «{trabajo}»; lo revisan contigo en la visita técnica."
MAX_M2 = 100000

_VERBO_CAMBIO = r"(?:cambi\w*|corregi\w*|corrij\w*|modific\w*|actualiz\w*|ajust\w*|edit\w*|poner otra|otra)"
_CAMBIA_MEDIDA = re.compile(rf"\b{_VERBO_CAMBIO}\b.*\b(?:medidas?|area|metros?|m2|tamano)\b|"
                            rf"\b(?:medidas?|area|metros?|m2)\b.*\b{_VERBO_CAMBIO}\b|"
                            r"\b(?:en realidad|mejor|ahora) (?:son|es|mide|miden)\b|\bla medida (?:es|son|era)\b")
_CAMBIA_DATO = re.compile(rf"\b{_VERBO_CAMBIO}\b.*\b(?:nombre|celular|telefono|numero|correo|email|e-mail|mail|"
                          r"direccion|ubicacion|punto|mapa|barrio|municipio|visita|cita|fecha|hora|horario|dia)\b|"
                          r"\b(?:nombre|celular|telefono|correo|direccion|ubicacion|visita|cita|fecha|hora)\b.*"
                          rf"\b{_VERBO_CAMBIO}\b|\b(?:mi|el) (?:correo|celular|telefono|numero) (?:es|era|cambio)\b|"
                          r"\b(?:reprogramar|mover|aplazar|adelantar|cancelar) (?:la )?(?:visita|cita)\b")
_COMENTARIO = re.compile(r"\b(?:agregar|anadir|dejar|decirle|decir|contar|comentar|avisar)\b.*"
                         r"\b(?:algo|comentario|nota|mensaje|equipo|detalle)\b|\b(?:un|una) (?:comentario|nota)\b")
_NO = re.compile(r"^(?:no|nop|nada|ninguno|ninguna|asi esta bien|dejala|dejalo|no gracias|mejor no)\b")
_SI = re.compile(r"^(?:si|sí|claro|dale|ok|bueno|listo)\b")
_SOLO_NUMERO = re.compile(r"^\s*(\d{1,6}(?:[.,]\d{1,2})?)\s*(?:m2|m²|mts2?|metros(?: cuadrados)?|mt2)?\s*$",
                          re.IGNORECASE)
_NUMERO_EN_TEXTO = re.compile(r"\b(\d{1,6}(?:[.,]\d{1,2})?)\s*(?:m2|m²|mts2?|metros(?: cuadrados)?|mt2)?\b",
                              re.IGNORECASE)


def leer_m2(texto: str, *, suelto: bool) -> Optional[float]:
    """Los m² del texto: «55», «55 m2», «6 por 12», «la medida es 70». Con
    `suelto`, acepta un número sin unidad aunque venga con más palabras."""
    medidas = rv.interpretar_medidas(texto or "")
    if medidas and medidas.get("tipo") == "area" and medidas.get("valor"):
        return float(medidas["valor"])
    m = _SOLO_NUMERO.match(texto or "")
    if m is None and suelto:
        numeros = _NUMERO_EN_TEXTO.findall(rv.normalizar(texto or ""))
        m_valor = numeros[-1] if len(numeros) == 1 else None
    else:
        m_valor = m.group(1) if m else None
    if not m_valor:
        return None
    try:
        return float(m_valor.replace(",", "."))
    except ValueError:
        return None


def _valida(m2: Optional[float]) -> bool:
    return m2 is not None and 1 <= m2 <= MAX_M2


def _respuesta(texto: str, options: Optional[list] = None) -> dict:
    return {"respuesta": texto, "options": options, "selector": None}


def es_cerrada(sesion, estado: dict) -> bool:
    from . import conductor_modos as modos
    return bool(getattr(sesion, "conversacion_cerrada", False)) or estado.get("modo") == modos.CERRADA


def _aplicar_medida(session, sesion, m2: float) -> str:
    from apps.requests_mgmt import cambios
    solicitud = cambios.solicitud_de_sesion(session)
    if solicitud is None:
        return MEDIDA_SIN_SOLICITUD
    resultado = cambios.cambiar_area(solicitud, m2)
    logger.info("post_envio medida resultado=%s solicitud=%s", resultado, solicitud.pk)
    if resultado == cambios.APLICADO:
        datos = getattr(sesion, "datos", None)
        if isinstance(datos, dict):
            datos["area_m2"] = m2
        return MEDIDA_APLICADA.format(m2=f"{m2:g}")
    return MEDIDA_NOTA.format(m2=f"{m2:g}")


def _guardar_comentario(session, texto: str) -> str:
    from apps.requests_mgmt import cambios
    solicitud = cambios.solicitud_de_sesion(session)
    if solicitud is None:
        return TEXTO_DATOS_EQUIPO
    cambios.agregar_comentario(solicitud, texto)
    return COMENTARIO_GUARDADO


def dato_a_corregir(norm: str) -> str:
    """N32 (Parte 5): «correo», «celular», «fecha de la visita», «dirección»
    o «nombre» (el primero que nombre el mensaje); «datos» si no se sabe."""
    for patron, dato in _DATO_A_CORREGIR:
        if patron.search(norm or ""):
            return dato
    return "datos"


def _persona_cerrada() -> str:
    from . import router
    url = getattr(router._manager, "url_whatsapp", "") or ""
    return PERSONA_CERRADA.format(contacto=f"por [WhatsApp]({url})" if url else "por WhatsApp")


def _pedir_correccion(session, dato: str) -> None:
    from apps.requests_mgmt import cambios
    solicitud = cambios.solicitud_de_sesion(session)
    if solicitud is not None:
        cambios.pedir_correccion(solicitud, dato)


def atender(session, sesion, estado: dict, crudo: str, *, es_boton: bool, despedirse) -> Optional[dict]:
    """La respuesta de las reglas, o None (sigue el flujo de siempre tras la
    solicitud). `despedirse()`: la despedida corta del conductor."""
    if not getattr(sesion, "finalizada", False):
        return None
    norm = rv.normalizar(crudo or "")
    paso = (estado.get("post_envio") or {}).get("paso")
    # Con un paso abierto (la medida, el comentario), «55» es la respuesta
    # aunque el flujo lo lea como una opción numerada: solo los valores de
    # botón («__…») cuentan como clic.
    # Cerrada: igual, todo lo escrito recibe el texto fijo.
    boton = crudo.startswith("__") or (es_boton and not paso and not es_cerrada(sesion, estado))
    if boton or not norm or norm == "nueva":
        estado.pop("post_envio", None)
        return None
    from . import ayuda_turno
    despedida = ayuda_turno.es_despedida(crudo) or (rv.es_despedida(crudo) and len(norm.split()) <= 5) or bool(
        re.fullmatch(r"(?:muchas )?gracias(?: por todo)?|(?:ok|listo|bueno|vale),? gracias|nada mas,? gracias|"
                     r"gracias,? nada mas|eso es todo(?:,? gracias)?", norm))
    if es_cerrada(sesion, estado):
        estado.pop("post_envio", None)
        if despedida:
            return despedirse()
        from . import meta_intencion
        if meta_intencion.pide_persona(crudo):
            return _respuesta(_persona_cerrada())  # N32 (Parte 4b)
        return _respuesta(TEXTO_CERRADA)
    if paso == "medida":
        if _NO.match(norm):
            estado.pop("post_envio", None)
            return _respuesta(MEDIDA_SIN_CAMBIO + CIERRE_ENVIADA)
        m2 = leer_m2(crudo, suelto=True)
        if _valida(m2):
            estado.pop("post_envio", None)
            return _respuesta(_aplicar_medida(session, sesion, m2) + CIERRE_ENVIADA)
        if estado["post_envio"].get("repetida"):
            estado.pop("post_envio", None)  # no se insiste una tercera vez
            return None
        estado["post_envio"]["repetida"] = True
        return _respuesta(REPIDE_MEDIDA)
    if paso == "comentario":
        estado.pop("post_envio", None)
        if _NO.match(norm) and len(norm.split()) <= 3:
            return _respuesta(SIN_COMENTARIO)
        if _SI.match(norm) and len(norm.split()) <= 2:
            estado["post_envio"] = {"paso": "comentario"}
            return _respuesta(PIDE_COMENTARIO)
        return _respuesta(_guardar_comentario(session, crudo) + CIERRE_ENVIADA)
    if despedida:
        return None  # la despedida de siempre (cierra la conversación)
    if _CAMBIA_DATO.search(norm) and not _CAMBIA_MEDIDA.search(norm):
        _pedir_correccion(session, dato_a_corregir(norm))  # N32 (Parte 5): la nota, ya
        estado["post_envio"] = {"paso": "comentario"}
        return _respuesta(f"{TEXTO_DATOS_EQUIPO} {PREGUNTA_COMENTARIO}")
    if _CAMBIA_MEDIDA.search(norm) or (rv.interpretar_medidas(crudo) or {}).get("tipo") == "area":
        m2 = leer_m2(crudo, suelto=bool(_CAMBIA_MEDIDA.search(norm)))
        if _valida(m2):
            return _respuesta(_aplicar_medida(session, sesion, m2) + CIERRE_ENVIADA)
        estado["post_envio"] = {"paso": "medida"}
        return _respuesta(PIDE_MEDIDA)
    from .conductor import _trabajo_agregado
    trabajo = _trabajo_agregado(crudo)
    if len(trabajo) >= 3:
        # «También quiero pintar la fachada» con la solicitud ya enviada: queda
        # como nota para el equipo (la solicitud no se modifica por el chat).
        from apps.requests_mgmt import cambios
        solicitud = cambios.solicitud_de_sesion(session)
        if solicitud is not None:
            cambios.agregar_comentario(solicitud, f"También quiere: {trabajo}")
        return _respuesta(SERVICIO_NOTA.format(trabajo=trabajo) + CIERRE_ENVIADA)
    if _COMENTARIO.search(norm):
        estado["post_envio"] = {"paso": "comentario"}
        return _respuesta(PIDE_COMENTARIO)
    return None
