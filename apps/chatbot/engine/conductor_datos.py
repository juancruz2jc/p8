# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/conductor_datos.py
# -----------------------------------------------------------------------------
# FASE DE DATOS DEL MODO CONDUCTOR (docs/modo_conductor.md, «Fase de datos»).
# Las reglas la conducen: consentimiento → nombre → teléfono → correo → mapa →
# resumen → confirmación → envío (orden en conductor_config.ORDEN_DATOS).
# - Antes del consentimiento: el nombre, el celular, el correo y una
#   dirección o referencia que el cliente escriba se SACAN del mensaje
#   (extraer) y se guardan SOLO en la memoria del proceso (_RETENIDOS, por
#   conversación), nunca en la base: el mensaje sigue enmascarado a todo el
#   motor, a la transcripción y al modelo. Al aceptar (al_aceptar) pasan a
#   sesion.datos y esos pasos se saltan; si no acepta (descartar), se borran.
#   Un reinicio del proceso los pierde (se piden en su paso).
# - paso_fase(sesion): el paso de la fase de datos en curso (o None).
# - valor_del_paso(paso, texto): la respuesta al paso, validada por formato
#   (nunca el modelo); None si el texto no responde el paso.
# - fuera_de_orden(sesion, texto): datos de contacto de OTRO paso dichos ya
#   con autorización: se guardan en su campo y ese paso se salta después.
# - N26: nombre_corregido(texto): «me llamo X», «mi nombre es X», «corrijo: X»
#   al pedir el teléfono (validado: nombre y apellido, sin palabras de datos).
# Probar: python manage.py test apps.chatbot.test_conductor tests.guiones.test_n26 --parallel 1
# =============================================================================
"""Fase de datos del conductor: retención antes del consentimiento y pasos."""

import re
import threading
from contextvars import ContextVar
from typing import Optional

from . import conductor_config as cfg

_RETENIDOS: dict = {}
_LOCK = threading.Lock()
_sesion_actual: ContextVar = ContextVar("conductor_sesion_actual", default=None)

CAMPOS_RETENIDOS = ("nombre", "celular", "email", "referencia")
NOTA_REFERENCIA = " (la dijo antes de la toma de datos; confirmarla en la visita)"

_CORTE_NOMBRE = (r"y|mi|vivo|en|con|para|que|quiero|necesito|tengo|el|la|los|las|celular|cel|numero|telefono|"
                 r"correo|whatsapp|de mi|del|por|a|al|soy|es|me")
_NOMBRE = re.compile(r"\b(me llamo|mi nombre es|le habla|les habla)\s+((?:[^\W\d_]+\s*){1,4})", re.IGNORECASE)
_PREFIJO_NOMBRE = re.compile(r"^\s*(?:me llamo|mi nombre es|soy|le habla|les habla|nombre:?)\s+", re.IGNORECASE)
_NO_SON_NOMBRE = {"no", "si", "quiero", "tengo", "que", "por", "para", "como", "cuanto", "ya", "te", "dije", "di",
                  "mi", "es", "esta", "hola", "gracias", "ok", "listo", "necesito", "puedo", "porque", "donde",
                  "cuando", "espera", "momento", "bueno", "dale", "claro", "nada", "eso", "esto", "lo", "un", "una"}
_PREGUNTA = re.compile(r"\?|^\s*¿|^(?:que|como|cuando|cuanto|cuanta|donde|por que|porque|para que|quien|cual)\b")


# ---------------------------------------------------------------------------
# Conversación del turno (la fija capa_intencion)
# ---------------------------------------------------------------------------
def fijar_sesion(session_id) -> None:
    _sesion_actual.set(str(session_id) if session_id else None)


def _clave() -> Optional[str]:
    return _sesion_actual.get()


def retenidos() -> dict:
    with _LOCK:
        return dict(_RETENIDOS.get(_clave()) or {})


def retener(**datos) -> None:
    clave = _clave()
    if not clave:
        return
    with _LOCK:
        actual = _RETENIDOS.setdefault(clave, {})
        for campo, valor in datos.items():
            if valor and campo in CAMPOS_RETENIDOS and not actual.get(campo):
                actual[campo] = valor


def descartar() -> None:
    with _LOCK:
        _RETENIDOS.pop(_clave(), None)


def reiniciar() -> None:
    """Pruebas: vacía la memoria de todas las conversaciones."""
    with _LOCK:
        _RETENIDOS.clear()


def al_aceptar(sesion) -> None:
    """Tras «Acepto»: lo retenido pasa a los datos del flujo (y sale de memoria)."""
    with _LOCK:
        datos = _RETENIDOS.pop(_clave(), None) or {}
    for campo, valor in datos.items():
        if campo == "referencia":
            sesion.datos.setdefault("referencia", valor + NOTA_REFERENCIA)
        else:
            sesion.datos.setdefault(campo, valor)


# ---------------------------------------------------------------------------
# Extracción y enmascarado (antes del consentimiento)
# ---------------------------------------------------------------------------
def _nombre_de(texto: str) -> Optional[tuple]:
    m = _NOMBRE.search(texto or "")
    if not m:
        return None
    palabras = m.group(2).split()
    nombre = []
    for p in palabras:
        if re.fullmatch(_CORTE_NOMBRE, p.lower()):
            break
        nombre.append(p)
    if not nombre:
        return None
    limpio = " ".join(w.capitalize() for w in nombre)
    fin = m.start(2) + len(" ".join(palabras[:len(nombre)]))
    return limpio, m.start(2), fin


def extraer(texto: str) -> tuple:
    """(texto enmascarado, {campo: valor}) con el nombre, el celular, el
    correo y la dirección o referencia que traiga el mensaje."""
    from . import llm_cliente
    from .rules import regex_validators as rv
    datos = {}
    salida = texto or ""
    correo = llm_cliente._CORREO.search(salida)
    if correo:
        datos["email"] = correo.group(0).lower()
        salida = llm_cliente._CORREO.sub("[CORREO]", salida)
    for regex in (llm_cliente._DIRECCION, llm_cliente._MANZANA):
        m = regex.search(salida)
        if m:
            datos.setdefault("referencia", m.group(0).strip())
            salida = regex.sub("[DIRECCION]", salida)
    celular = celular_en(salida)
    if celular:
        datos["celular"] = celular
    salida = llm_cliente._TELEFONO.sub("[TELEFONO]", salida)
    nombre = _nombre_de(salida)
    if nombre:
        datos["nombre"] = nombre[0]
        salida = salida[:nombre[1]] + "[NOMBRE]" + salida[nombre[2]:]
    return salida, datos


def celular_en(texto: str) -> Optional[str]:
    """El celular (+57...) que aparezca en el texto, o None."""
    from . import llm_cliente
    from .rules import regex_validators as rv
    for m in llm_cliente._TELEFONO.finditer(texto or ""):
        celular = rv.extraer_celular(re.sub(r"[\s.-]", "", m.group(0)))
        if celular:
            return celular
    return None


def enmascarar(texto: str) -> str:
    return extraer(texto)[0]


# ---------------------------------------------------------------------------
# Pasos de la fase de datos
# ---------------------------------------------------------------------------
def en_fase(sesion) -> bool:
    return paso_fase(sesion) is not None


def paso_fase(sesion) -> Optional[str]:
    """consentimiento | nombre | telefono | correo | ubicacion | zona |
    direccion | referencia | resumen | horario | correccion; None fuera."""
    if getattr(sesion, "finalizada", False):
        return None
    if getattr(sesion, "en_arbol", False) and getattr(sesion, "arbol_paso", None) == "autorizacion_datos":
        return "consentimiento"
    if not getattr(sesion, "en_contacto", False):
        return None
    if sesion.correccion:
        return "correccion"
    if sesion.en_resumen:
        return "resumen"
    from . import router
    campos = router._manager._campos_contacto_efectivos(sesion)
    if not 0 <= sesion.indice_contacto < len(campos):
        return "resumen"
    return cfg.PASO_DE_CAMPO.get(campos[sesion.indice_contacto][0], campos[sesion.indice_contacto][0])


def es_cerrado(paso: Optional[str]) -> bool:
    """¿Paso cerrado? La confirmación del municipio del punto va con el mapa."""
    if paso == "municipio":
        paso = "ubicacion"
    return paso in cfg.CAMPOS_SIN_PREGUNTAS


def es_pregunta(texto: str) -> bool:
    from .rules import regex_validators as rv
    return bool(_PREGUNTA.search(rv.normalizar(texto or "")) or "?" in (texto or ""))


def valor_del_paso(sesion, paso: Optional[str], texto: str) -> Optional[str]:
    """El valor que responde el paso (validado por formato), o None."""
    from . import llm_cliente
    from .rules import regex_validators as rv
    crudo = (texto or "").strip()
    if not crudo or es_pregunta(crudo):
        return None
    norm = rv.normalizar(crudo)
    if paso == "nombre":
        candidato = _PREFIJO_NOMBRE.sub("", crudo).strip(" .,")
        if llm_cliente._CORREO.search(candidato) or re.search(r"\d", candidato):
            return None
        if set(rv.normalizar(candidato).split()) & _NO_SON_NOMBRE:
            return None
        if re.fullmatch(r"[^\W\d_]+(?:[ '-][^\W\d_]+){0,4}", candidato) and len(candidato) <= 60:
            return candidato
        return None
    if paso == "telefono":
        return celular_en(crudo)
    if paso == "correo":
        m = llm_cliente._CORREO.search(crudo)
        return m.group(0) if m and rv.validar_email(m.group(0)) else None
    if paso == "zona":
        m = re.search(r"\b(urbana|rural)\b", norm)
        return m.group(1).capitalize() if m else None
    if paso in ("referencia", "direccion"):
        return crudo  # texto libre (un «no» la deja como no dada)
    return None


def fuera_de_orden(sesion, paso: Optional[str], texto: str) -> list:
    """Con autorización: celular, correo o nombre de OTRO paso dichos ahora
    se guardan en su campo (si faltan). Devuelve los campos guardados."""
    if not getattr(sesion, "en_contacto", False):
        return []
    _, datos = extraer(texto)
    propio = {"nombre": "nombre", "telefono": "celular", "correo": "email"}.get(paso)
    guardados = []
    for campo in ("nombre", "celular", "email"):
        valor = datos.get(campo)
        if valor and campo != propio and not sesion.datos.get(campo):
            sesion.datos[campo] = valor
            guardados.append(campo)
    return guardados


ETIQUETA_GUARDADO = {"nombre": "tu nombre", "celular": "tu celular", "email": "tu correo"}


def nota_guardados(campos: list) -> str:
    if not campos:
        return ""
    nombres = [ETIQUETA_GUARDADO[c] for c in campos]
    texto = nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]
    return f"Anoté {texto}. "


# ---------------------------------------------------------------------------
# N26: corrección del nombre mientras se pide el teléfono
# ---------------------------------------------------------------------------
_CORRIGE_NOMBRE = re.compile(
    r"^\W*(?:(?:no|perd[oó]n|disculpa|ojo)\W+)?"
    r"(?:me llamo|mi nombre es|mi nombre correcto es|el nombre es|"
    r"corri(?:jo|ge)(?: mi nombre| el nombre)(?: a| por| es)?|corri(?:jo|ge)\s*:)\W*(.+?)\W*$", re.IGNORECASE)
_NO_ES_NOMBRE = re.compile(r"\b(?:celular|telefono|teléfono|numero|número|correo|email|direccion|dirección)\b",
                           re.IGNORECASE)
NOMBRE_CORREGIDO = "Listo, corregí tu nombre: {nombre}."


def nombre_corregido(texto: str) -> Optional[str]:
    """«me llamo X», «mi nombre es X», «corrijo: X»: el nombre nuevo ya
    validado (nombre y apellido) y normalizado; None si no es una corrección
    o el nombre no pasa la validación."""
    from .rules import regex_validators as rv
    m = _CORRIGE_NOMBRE.match((texto or "").strip())
    if not m:
        return None
    nombre = m.group(1).strip(" .,:;")
    if _NO_ES_NOMBRE.search(nombre):
        return None
    return rv.normalizar_nombre(nombre) if rv.validar_nombre(nombre) else None
