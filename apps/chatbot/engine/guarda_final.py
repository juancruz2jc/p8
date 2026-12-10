# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/guarda_final.py  (N44, punto 1)
# -----------------------------------------------------------------------------
# Última guarda antes de entregar la respuesta al widget (apps/chatbot/views.py,
# justo después de router.handle_message): ningún mensaje sale vacío ni con
# solo un saludo o puntuación («¡Hola!», «...»). Si pasa, se reemplaza por la
# respuesta de reglas del paso actual y la traza registra el motivo
# «respuesta_vacia_final» (ChatMessage.motivo_descarte).
# - Toma de datos: la pregunta del paso vigente (conductor._paso_vigente), con
#   sus botones.
# - Solicitud enviada o cerrada: PREGUNTA_FINALIZAR.
# - Exploración: EXPLORACION_SIGUE (pide el lugar y las medidas, sin repetir
#   «¿qué trabajo tienes en mente?»: el cliente ya lo contó).
# Si algo falla al calcular el paso, igual sale EXPLORACION_SIGUE: esta guarda
# nunca lanza una excepción.
# N44 (2): la marca del nombre que quedó ({nombre}, {nombre_cliente}) se quita;
# cualquier otro marcador a la vista ({precio}, [TELEFONO]) se reemplaza por
# la respuesta de reglas del paso con el motivo «marcador_sin_reemplazar».
# N44 (10): _sin_retoma_duplicada quita RETOMA_HORARIO si la respuesta ya
# pide elegir en el menú.
# N46 (3c): también si la pide con otras palabras («elige la fecha y hora de
# la visita técnica»): _ELIGE_LA_VISITA.
# N45 (13): sin_doble_punto quita el punto de más tras «12:00 m.» o «p. m.».
# N51 (B1): «WhatsApp al [TELEFONO]» (venga de las reglas o del modelo) se
# repara con el número de la empresa (reparar_whatsapp) antes de revisar los
# marcadores; sin número configurado queda «por WhatsApp». Revisa TODA
# respuesta final, sea de reglas o del modelo.
# N51-A: formato_precios.a_lineas convierte los saltos del formato de precios
# en «\n» (un solo cierre y la pregunta final en su línea).
# Pruebas: tests/guiones/test_n44.py (RespuestaVaciaTests), test_n45.py.
# =============================================================================
import logging
import re

from . import traza_turno

logger = logging.getLogger(__name__)

MOTIVO = "respuesta_vacia_final"
MOTIVO_MARCADOR = "marcador_sin_reemplazar"
EXPLORACION_SIGUE = ("Entendido. Cuéntame un poco más: ¿en qué municipio sería y qué medidas aproximadas tiene? "
                     "Si no las sabes, las tomamos en la visita técnica.")

_SALUDOS = r"(?:hola|holi|buenas|buenos dias|buenas tardes|buenas noches|buen dia|hey|saludos|que tal)"
_SOLO_SALUDO = re.compile(rf"^(?:{_SALUDOS}|[\W_])*$")


def _norm(texto: str) -> str:
    from .rules import regex_validators as rv
    return rv.normalizar(texto or "")


def es_vacia(texto: str) -> bool:
    """¿Vacía, o solo saludo y puntuación?"""
    n = _norm(texto).strip()
    return not n or bool(_SOLO_SALUDO.match(n))


def _texto_del_paso(session) -> tuple:
    """(texto, opciones, selector) de reglas para el paso actual."""
    from . import conductor, router
    from . import conductor_config as cfg
    from . import conductor_datos as cd
    from . import conductor_estado as ce
    from . import conductor_modos as modos
    sesion = router._cargar_sesion_fsm(session)
    if cd.paso_fase(sesion):
        texto, opciones, selector = conductor._paso_vigente(sesion)
        if texto:
            return texto, opciones, selector
    estado = ce.de_capa(getattr(sesion, "capa", None) or {})
    if getattr(sesion, "finalizada", False) or estado.get("modo") in (modos.ENVIADA, modos.CERRADA):
        return cfg.PREGUNTA_FINALIZAR, None, None
    return EXPLORACION_SIGUE, None, None


def _sin_marca_de_nombre(texto: str) -> str:
    from . import conductor_validador as vd
    texto = vd.unificar_nombre(texto)
    if "{nombre}" not in texto:
        return texto
    texto = re.sub(r"\s*,?\s*\{nombre\}\s*(?=[,.!?¡¿]|$)", "", texto)
    texto = re.sub(r"\{nombre\}\s*,?\s*", "", texto)
    texto = re.sub(r"\s+([,.!?])", r"\1", texto)
    texto = re.sub(r"^([¡¿]?)\s*,\s*", r"\1", texto.strip())
    return re.sub(r"\s{2,}", " ", texto).strip()


_ELIGE_EN_MENU = re.compile(r"\b(?:elig|escog|selecciona)\w*\b[^.?!]*\bmen[uú]\b", re.IGNORECASE)
# N46 (3c, c117): la misma invitación con otras palabras («elige la fecha y
# hora de la visita técnica», «agenda el día de tu visita»): también sobra.
_ELIGE_LA_VISITA = re.compile(r"\b(?:elig|escog|selecciona|agend|program)\w*\b[^.?!]*\b(?:fecha|d[ií]a|hora|horario)\b"
                              r"[^.?!]*\bvisita\b", re.IGNORECASE)


def _sin_retoma_duplicada(texto: str) -> str:
    """N44 (10): «… elige el día en el menú. Cuando quieras, elige el día y la
    hora de tu visita en el menú de abajo.»: la segunda sobra."""
    from . import conductor_config as cfg
    if cfg.RETOMA_HORARIO not in texto:
        return texto
    resto = texto.replace(cfg.RETOMA_HORARIO, " ")
    if not (_ELIGE_EN_MENU.search(resto) or _ELIGE_LA_VISITA.search(resto)):
        return texto
    return re.sub(r"\s+", " ", resto).strip()


# N45 (13): la abreviatura que termina en punto («12:00 m.», «6 p. m.») seguida
# del punto de la frase («…a las 12:00 m..»): un solo punto (no toca «...»).
_DOBLE_PUNTO = re.compile(r"(?<![.])(\b(?:m|a\. m|p\. m)\.)\.(?!\.)")


def sin_doble_punto(texto: str) -> str:
    return _DOBLE_PUNTO.sub(r"\1", texto or "")


_WHATSAPP_MARCADOR = re.compile(r"(WhatsApp)(?:\s+(?:al|:))?\s*:?\s*\[(?:TEL[EÉ]FONO|CELULAR|WHATSAPP|N[UÚ]MERO)\]",
                                re.IGNORECASE)


def reparar_whatsapp(texto: str) -> str:
    """N51 (B1): «por WhatsApp al [TELEFONO]» -> el número de la empresa."""
    if not _WHATSAPP_MARCADOR.search(texto or ""):
        return texto
    from .contacto_persona import whatsapp_legible
    numero = whatsapp_legible()
    return _WHATSAPP_MARCADOR.sub(lambda m: f"{m.group(1)} al {numero}" if numero else m.group(1), texto)


def asegurar(session, resultado: dict) -> dict:
    """El resultado del turno, con la respuesta de reglas si la que iba a
    salir era vacía, solo un saludo o con un marcador sin reemplazar."""
    from . import conductor_validador as vd
    if not isinstance(resultado, dict):
        return resultado
    reply = resultado.get("reply") or ""
    limpio = _sin_marca_de_nombre(reply)
    if limpio != reply:
        resultado = {**resultado, "reply": limpio}
        traza_turno.marcar_descarte(MOTIVO_MARCADOR)
    from . import formato_precios
    en_lineas = formato_precios.a_lineas(limpio)  # N51-A: los saltos del formato de precios
    if en_lineas != limpio:
        limpio = en_lineas
        resultado = {**resultado, "reply": limpio}
    reparado = reparar_whatsapp(limpio)
    if reparado != limpio:
        limpio = reparado
        resultado = {**resultado, "reply": limpio}
        traza_turno.marcar_descarte(MOTIVO_MARCADOR)
    if vd.marcador_sin_reemplazar(limpio):
        return _por_reglas(session, resultado, MOTIVO_MARCADOR)
    sin_punto = sin_doble_punto(limpio)  # N45 (13): «12:00 m..»
    if sin_punto != limpio:
        limpio = sin_punto
        resultado = {**resultado, "reply": limpio}
    sin_doble = _sin_retoma_duplicada(limpio)
    if sin_doble != limpio:
        limpio = sin_doble
        resultado = {**resultado, "reply": limpio}
    if not es_vacia(limpio):
        return resultado
    return _por_reglas(session, resultado, MOTIVO)


def _por_reglas(session, resultado: dict, motivo: str) -> dict:
    try:
        texto, opciones, selector = _texto_del_paso(session)
    except Exception:  # noqa: BLE001 — la guarda nunca rompe el turno
        logger.exception("guarda_final sin paso sesion=%s", getattr(session, "pk", None))
        texto, opciones, selector = EXPLORACION_SIGUE, None, None
    traza_turno.marcar_descarte(motivo)
    traza_turno.registrar_evento(motivo, antes=(resultado.get("reply") or "")[:40])
    logger.warning("%s sesion=%s antes=%r", motivo, getattr(session, "pk", None), (resultado.get("reply") or "")[:40])
    nuevo = {**resultado, "reply": texto}
    if opciones and not resultado.get("options"):
        nuevo["options"] = opciones
    if selector and not resultado.get("selector"):
        nuevo["selector"] = selector
    return nuevo
