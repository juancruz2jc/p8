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
# - N44: no_es_dato_libre (pregunta o reclamo en nombre, dirección,
#   referencia o municipio: no se guarda), sin_muletilla («vea es …»),
#   celular_invalido / texto_celular_invalido (la razón concreta),
#   sin_correo, confirma_resumen / pide_resumen y dia_preferido.
#   Pruebas: tests.guiones.test_n44.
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


_INDICATIVO_EXTRANJERO = re.compile(r"(?<![\d])\+\s*(?!5\s*7)\d")


def celular_en(texto: str) -> Optional[str]:
    """El celular (+57...) que aparezca en el texto, o None. N44 (6b): con un
    indicativo de otro país («+1 305 555 1234») no hay celular de Colombia."""
    from . import llm_cliente
    from .rules import regex_validators as rv
    if _INDICATIVO_EXTRANJERO.search(texto or ""):
        return None
    for m in llm_cliente._TELEFONO.finditer(texto or ""):
        celular = rv.extraer_celular(re.sub(r"[\s.-]", "", m.group(0)))
        if celular:
            return celular
    return None


# N44 (9): «no sé», «no me acuerdo», «no uso correo», «paso»… en el paso del
# correo: sin correo (el mensaje completo; con «@» siempre se valida).
_SIN_CORREO = re.compile(
    r"^(?:(?:pues|la verdad|uy|ay|mmm|ah|ahh|eh|no)\s+)*"
    r"(?:no(?: se| me lo se| se cual es| lo se| lo recuerdo| me acuerdo| recuerdo| uso(?: correo| email| eso)?| tengo(?: correo| email)?| manejo(?: eso| correo| email)?)?|ninguno|"
    r"ninguna|(?:despues|luego|mas tarde) (?:lo|se lo|te lo) doy|paso|sin correo)(?:\s+(?:la verdad|gracias|"
    r"cual es|de correo|el correo))?$")


def sin_correo(texto: str) -> bool:
    from .rules import regex_validators as rv
    if "@" in (texto or ""):
        return False
    n = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", rv.normalizar(texto or ""))).strip()
    return bool(n) and bool(_SIN_CORREO.match(n))


# N44 (8): el «sí» natural en el resumen (mensaje completo). «sí pero cambia
# el correo», «casi, falta algo» o «está mal el nombre» no confirman.
_CONFIRMA = (r"si(?: senor| senora| claro)?|esta bien|todo bien|todo correcto|todo (?:esta|estan) (?:bien|correctos?)|"
             r"esta todo (?:bien|correcto)|correcto|es correcto|asi es|perfecto|listo|dale|de una|ok|okay|confirmo|"
             r"confirmado|enviala|envialo|claro|todo ok")
_CONFIRMA_RESUMEN = re.compile(rf"^(?:{_CONFIRMA})(?:\s+(?:{_CONFIRMA}|gracias|muchas gracias))*$")
_PIDE_RESUMEN = re.compile(r"^(?:y\s+)?(?:cuales datos|que datos|muestrame lo que tienes|repiteme todo|repite todo|"
                           r"a ver los datos|a ver|cuales son los datos|que datos tienes|que tienes)$")


def _limpio(texto: str) -> str:
    from .rules import regex_validators as rv
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", rv.normalizar(texto or ""))).strip()


def confirma_resumen(texto: str) -> bool:
    return bool(_CONFIRMA_RESUMEN.match(_limpio(texto)))


def pide_resumen(texto: str) -> bool:
    return bool(_PIDE_RESUMEN.match(_limpio(texto)))


# N44 (10): un día que no está en el menú de visitas (solo lunes).
_DIA_PREFERIDO = re.compile(r"\b(martes|miercoles|jueves|viernes|sabados?|domingos?|fines? de semana|entre semana)\b"
                            r"(?:\s+(?:en|por|a|de)\s+la\s+(manana|tarde|noche))?")
_CON_TILDE = {"miercoles": "miércoles", "sabado": "sábado", "sabados": "sábado", "domingos": "domingo",
              "manana": "mañana", "fines de semana": "fin de semana"}


def dia_preferido(texto: str) -> Optional[str]:
    """«¿pueden un sábado en la mañana?» -> «sábado en la mañana»."""
    from .rules import regex_validators as rv
    m = _DIA_PREFERIDO.search(rv.normalizar(texto or ""))
    if not m:
        return None
    dia = _CON_TILDE.get(m.group(1), m.group(1))
    return f"{dia} en la {_CON_TILDE.get(m.group(2), m.group(2))}" if m.group(2) else dia


_NUMERO_ESCRITO = re.compile(r"\+?\d[\d\s.()-]{3,}\d")


def celular_invalido(texto: str) -> Optional[dict]:
    """N44 (6a, 6b): el número escrito que no es un celular de Colombia, con la
    razón: {"numero", "razon": digitos|no_es_celular|extranjero, "digitos", "indicativo"}.
    None si no hay número (5 cifras o más) o si es válido."""
    if celular_en(texto):
        return None
    m = max(_NUMERO_ESCRITO.findall(texto or ""), key=lambda x: len(re.sub(r"\D", "", x)), default=None)
    digitos = re.sub(r"\D", "", m or "")
    if len(digitos) < 5:
        return None
    numero = m.strip()
    if numero.startswith("+") and not digitos.startswith("57"):
        indicativo = digitos[:1] if digitos.startswith(("1", "7")) else digitos[:2]
        return {"numero": numero, "razon": "extranjero", "digitos": len(digitos), "indicativo": indicativo}
    local = digitos[2:] if digitos.startswith("57") and len(digitos) == 12 else digitos
    if len(local) != 10:
        return {"numero": numero, "razon": "digitos", "digitos": len(local), "indicativo": None}
    return {"numero": numero, "razon": "no_es_celular", "digitos": 10, "indicativo": None}


def texto_celular_invalido(info: dict) -> str:
    from . import conductor_config as cfg
    if info["razon"] == "extranjero":
        return cfg.CELULAR_EXTRANJERO.format(indicativo=info["indicativo"])
    if info["razon"] == "digitos":
        return cfg.CELULAR_DIGITOS.format(numero=info["numero"], n=info["digitos"])
    return cfg.CELULAR_NO_ES_CELULAR.format(numero=info["numero"])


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
        if no_es_dato_libre(paso, crudo):
            return None  # N44 (4): una pregunta o un reclamo no es la dirección
        return sin_muletilla(crudo) if paso == "direccion" else crudo  # un «no» la deja como no dada
    return None


# ---------------------------------------------------------------------------
# N44 (4): preguntas, quejas o reclamos en los pasos de texto libre (nombre,
# dirección, referencia, municipio escrito) no se guardan como dato.
# Criterio: pregunta (es_pregunta), inicio de reclamo («pero», «osea», «cómo
# así», «respóndame», «no entiendo», «por qué») o palabras de reclamo
# («cobrar», «para qué quiere») — salvo que traiga rasgos de dirección
# (números, «calle», «carrera», «barrio», «vereda», «frente a», «al lado de»,
# «casa»…), que en dirección y referencia lo hacen dato.
# ---------------------------------------------------------------------------
PASOS_TEXTO_LIBRE = ("nombre", "direccion", "referencia", "municipio")
_RASGO_DIRECCION = re.compile(
    r"\d|\b(?:calle|cll?|carrera|cra|kra|kr|cr|avenida|av|diagonal|dg|transversal|tv|barrio|vereda|finca|"
    r"manzana|mz|casa|lote|frente|cerca|lado|esquina|callejon|edificio|apto|apartamento|conjunto|sector|"
    r"corregimiento|km|kilometro|via|parque|iglesia|escuela|colegio|tienda|cancha|puente|porton|entrada|"
    r"bodega|local|piso|bloque|torre|urbanizacion|portal|glorieta|salida|sobre la)\b")
_INICIO_RECLAMO = re.compile(
    r"^(?:pero|osea|o sea|como asi|respondame|respondeme|responda|responde|contesteme|contesta|no entiendo|"
    r"no le entiendo|no te entiendo|por que|porque|para que|y eso|venga|ya le dije|ya te dije|cuanto|que|"
    r"no se para que)\b")
_RECLAMO = re.compile(
    r"\b(?:cobr\w*|cuesta|cuestan|precio|presupuesto|respond\w*|contest\w*|no entiendo|"
    r"para que (?:quiere|quieren|necesita|necesitan|es|sirve|me pide|lo pide)|"
    r"no (?:les|le|te) (?:dare|doy|voy a dar|paso)|por que me pide)\b")
_SIN_DATO_OK = {"no", "ninguna", "ninguno", "nada", "no hace falta", "no hay", "no tengo", "no aplica"}
_MULETILLA = re.compile(r"^(?:(?:vea|mire|mira|pues|bueno|ok|listo|claro|ah)[\s,.]+)+(?:es\s+|queda\s+en\s+)?",
                        re.IGNORECASE)


def no_es_dato_libre(paso: Optional[str], texto: str) -> bool:
    """¿El mensaje es una pregunta, queja o reclamo y no el dato del paso?"""
    from .rules import regex_validators as rv
    if paso not in PASOS_TEXTO_LIBRE:
        return False
    norm = rv.normalizar(texto or "").strip(" .,!¡")
    if not norm or norm in _SIN_DATO_OK or norm.startswith("__"):
        return False
    if es_pregunta(texto):
        return True
    if paso in ("direccion", "referencia") and _RASGO_DIRECCION.search(norm):
        return False
    return bool(_INICIO_RECLAMO.search(norm) or _RECLAMO.search(norm))


def sin_muletilla(texto: str) -> str:
    """«vea es carrera 8 con 45…» -> «carrera 8 con 45…»."""
    limpio = _MULETILLA.sub("", (texto or "").strip()).strip()
    return limpio if len(limpio) >= 3 else (texto or "").strip()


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
