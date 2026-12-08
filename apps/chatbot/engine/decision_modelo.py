# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/decision_modelo.py
# -----------------------------------------------------------------------------
# CONTROL DETERMINISTA alrededor del entendimiento por modelo
# (entendimiento_modelo.py). El modelo entiende y redacta una frase; AQUÍ el
# código decide: si el turno va al modelo (necesita_modelo), qué acciones
# están permitidas en el paso (ACCIONES_PASO), qué se hace con la acción
# (aplicar) y cuál es la pregunta pendiente, en corto (pregunta_corta).
# - necesita_modelo(turno, paso): las reglas deciden SOLO si el mensaje es
#   una respuesta limpia a la pregunta pendiente (etiqueta de botón, dato
#   válido con relleno corto, sí/no corto a una pregunta de sí o no, "no sé"
#   donde la pregunta lo ofrece, saludo o despedida corta, FAQ clara, trabajo
#   limpio que el léxico entiende). Todo lo demás va al modelo. Salvaguardas:
#   si la respuesta anterior fue de respaldo o el cliente se quejó en el turno
#   anterior, o repite lo mismo, va al modelo. Las señales se prenden y apagan
#   en SENALES (o settings.ENTENDIMIENTO_SENALES); ver
#   docs/senales_necesita_modelo.md.
# - Datos personales (nombre, celular, correo, dirección): los extraen y
#   validan SOLO los validadores locales (extraer_dato); el modelo no los ve.
# - Acción no permitida en el paso -> "aclarar" (se registra en capa["n3"]).
# - corregir_campo -> el gestor reabre el campo (_iniciar_correccion);
#   marcar_pendiente / "no sé" -> "no sé" al flujo (queda pendiente para la
#   visita) y no se vuelve a preguntar; un dato que el cliente dijo no saber
#   antes de su paso queda en capa["pendientes"] y el paso se salta solo
#   (saltar_pendientes, también con las reglas).
# - responder_y_retomar: la frase del modelo (si pasa las guardas) + la
#   pregunta pendiente corta del código ("Paso X de N: ..."), con dos
#   variantes para no repetir el mismo texto dos veces seguidas.
# - Un trabajo que el léxico no conoce se registra como trabajo especial con
#   la frase limpia del modelo (nunca la queja ni el texto crudo).
# G26 (dic-2026): responder_y_retomar y pregunta_corta («inicio») usan
#   siguiente_pregunta: con un trabajo esperando, la ficha no se reemplaza.
#   Señal alcance_todo («todas esas» -> reglas). «Limpio» solo si el léxico y
#   detalles_obra consumen todo el mensaje. Respaldo con http_<código>.
# Probar: python manage.py test apps.chatbot.test_entendimiento_modelo
#         apps.chatbot.test_matriz_desvios
# Dic-2026 (G25, Parte 3): «trabajo_limpio» acepta también una familia del
#   léxico con verbo de obra («pintar las paredes de mi casa»), hasta
#   MAX_PALABRAS_TRABAJO_REGLAS (14) palabras, sin «?» ni palabras de duda
#   (_DUDA_TRABAJO): se resuelve por reglas sin esperar al modelo.
# =============================================================================
"""Qué va al modelo y qué hace el código con lo que el modelo entendió."""

import difflib
import json
import logging
import re
from dataclasses import dataclass, field
from typing import Callable, Optional

from django.conf import settings

from . import entendimiento_modelo as em
from . import conocimiento, siguiente_pregunta, traza_turno
from .rules import idea_cliente
from .rules import intencion_turno as it
from .rules import regex_validators as rv

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Pasos, campos y acciones permitidas
# ---------------------------------------------------------------------------
CAMPO_DE_PASO = {
    "ubicacion": "ubicacion", "municipio": "ubicacion_municipio", "zona": "ubicacion_zona",
    "direccion": "direccion", "referencia": "referencia", "area": "area_m2", "plazo": "plazo_dias",
    "observaciones": "observaciones", "nombre": "nombre", "celular": "celular", "correo": "email",
    "perfil": "perfil_cliente", "agenda": "horario_visita",
}
PASO_DE_CAMPO = {v: k for k, v in CAMPO_DE_PASO.items()}
# Lo que se le manda al flujo para dejar un dato pendiente para la visita.
# (El correo es obligatorio en el flujo: no queda pendiente; tras dos
# intentos el flujo sigue solo, como con los demás datos.)
VALOR_PENDIENTE = {"area_m2": "no sé", "plazo_dias": "no sé", "referencia": "no", "observaciones": "no"}
# "Ya te dije" en estos pasos: si no trae el dato, queda pendiente (el
# correo no: "ya te dije" no significa que no tenga).
PENDIENTE_TRAS_YA_LO_DIJE = {"area_m2", "plazo_dias", "referencia", "observaciones"}
# Campos de texto libre: el flujo recibe lo que escribió (sin el relleno).
TEXTO_LIBRE = ("ubicacion_municipio", "direccion", "referencia", "observaciones")

_BASE = {"responder_y_retomar", "aclarar", "pedir_persona", "despedir"}
_DATO = _BASE | {"aceptar_y_avanzar", "corregir_campo"}
ACCIONES_PASO = {
    "inicio": _BASE | {"aceptar_y_avanzar"},
    "arbol": _BASE | {"aceptar_y_avanzar", "ir_a_cotizacion"},
    "agregar_servicio": _BASE | {"aceptar_y_avanzar", "ir_a_cotizacion"},
    "autorizacion": _BASE | {"aceptar_y_avanzar"},
    "ubicacion": _DATO, "municipio": _DATO, "zona": _DATO, "direccion": _DATO,
    "referencia": _DATO | {"marcar_pendiente"}, "area": _DATO | {"marcar_pendiente"},
    "plazo": _DATO | {"marcar_pendiente"}, "observaciones": _DATO | {"marcar_pendiente"},
    "nombre": _DATO, "celular": _DATO, "correo": _DATO,
    "perfil": _DATO, "resumen": _DATO, "agenda": _DATO, "correccion": _DATO,
    "tras_solicitud": _BASE,
}
# Qué espera cada paso (va al modelo para que entienda la respuesta).
DATO_ESPERADO = {
    "inicio": "la obra que quiere hacer, con sus palabras",
    "arbol": "elegir una opción o contar la obra con sus palabras",
    "agregar_servicio": "agregar otro servicio o ir a la cotización",
    "autorizacion": "aceptar o no aceptar el tratamiento de datos",
    "ubicacion": "marcar un punto en el mapa o decir que no puede usar el mapa",
    "municipio": "municipio de Colombia", "zona": "urbana o rural", "direccion": "dirección de la obra",
    "referencia": "referencia para llegar, o 'no'", "area": "metros cuadrados o ancho por largo, o 'no sé'",
    "plazo": "en cuánto tiempo quiere la obra lista, o 'no sé'", "observaciones": "un detalle extra, o 'no'",
    "nombre": "nombre y apellido", "celular": "celular colombiano de 10 dígitos",
    "correo": "correo electrónico", "perfil": "si la obra es para su casa, un negocio o una empresa",
    "resumen": "confirmar los datos o corregir alguno", "agenda": "elegir día y hora en el menú",
    "correccion": "el dato corregido", "tras_solicitud": "dudas finales o despedida",
}
PREGUNTAS_CORTAS = {
    "inicio": ("¿Qué trabajo tienes en mente? Cuéntamelo con tus palabras.",
               "Cuéntame qué te gustaría hacer y lo dejo listo."),
    "agregar_servicio": ("¿Agregamos otro servicio o vamos a la cotización?",
                         "¿Quieres sumar otro trabajo o pasamos a la cotización?"),
    "autorizacion": ("¿Autorizas el uso de tus datos para registrar la solicitud? Toca «Acepto» o «No acepto».",
                     "Para seguir necesito tu autorización: toca «Acepto» o «No acepto»."),
    "ubicacion": ("Marca el punto de la obra en el mapa, o toca «No puedo usar el mapa».",
                  "Cuando puedas, marca la obra en el mapa o toca «No puedo usar el mapa»."),
    "municipio": ("¿En qué municipio es la obra?", "¿En qué ciudad o municipio queda la obra?"),
    "zona": ("¿La zona es urbana o rural?", "¿Es zona urbana o rural?"),
    "direccion": ("¿Cuál es la dirección de la obra?",
                  "Escríbeme la dirección de la obra, por ejemplo «Carrera 9 # 4-35»."),
    "referencia": ("¿Alguna referencia para llegar? Si no hace falta, escribe «no».",
                   "¿Hay algo que ayude a ubicar el lugar? Si no, escribe «no»."),
    "area": ("¿Cuántos metros tiene, más o menos? Si no sabes, escribe «no sé».",
             "¿Qué medidas tiene el espacio, aproximadamente? Si no las sabes, escribe «no sé»."),
    "plazo": ("¿Para cuándo lo necesitas? Si no sabes, escribe «no sé».",
              "¿En cuánto tiempo te gustaría tenerlo listo? Si aún no sabes, escribe «no sé»."),
    "observaciones": ("¿Algún detalle más que debamos saber? Si no, escribe «no».",
                      "¿Quieres agregar algún detalle? Si no, escribe «no»."),
    "nombre": ("¿Cuál es tu nombre completo?", "¿Me dices tu nombre y apellido?"),
    "celular": ("¿A qué celular te contactamos?", "¿Cuál es tu número de celular?"),
    "correo": ("¿Cuál es tu correo electrónico?", "¿Me das tu correo electrónico?"),
    "resumen": ("¿Confirmas tus datos o corriges alguno? Toca una opción.",
                "Revisa tus datos de arriba: ¿los confirmo o corriges alguno?"),
    "agenda": ("Elige el día y la hora de tu visita en el menú de abajo.",
               "Escoge en el menú el lunes y la hora que te queden mejor."),
    "tras_solicitud": ("¿Te ayudo con algo más?", "¿Algo más en lo que te ayude?"),
}
# Señales de necesita_modelo (configurables con settings.ENTENDIMIENTO_SENALES).
SENALES = {
    "boton_escrito": True,       # texto igual a la etiqueta de una opción visible -> reglas
    "dato_limpio": True,         # dato válido con relleno corto ("es", "me llamo") -> reglas
    "si_no_corto": True,         # sí/no de hasta MAX_PALABRAS_SI_NO palabras a una pregunta de sí o no -> reglas
    "no_se_ofrecido": True,      # "no sé" corto donde la pregunta lo ofrece (área, plazo) -> reglas
    "saludo_despedida": True,    # saludo o despedida corta -> reglas
    "faq_clara": True,           # pregunta con respuesta en la FAQ aprobada -> reglas
    "trabajo_limpio": True,      # trabajo que el léxico entiende, sin queja ni pregunta -> reglas
    "alcance_todo": True,        # «todas esas» frente a un menú del trabajo (G26) -> reglas
    "salvaguarda_respaldo": True,  # tras una respuesta de respaldo o una queja -> modelo
    "salvaguarda_repeticion": True,  # el cliente repite lo mismo -> modelo
}
MAX_PALABRAS_SI_NO = 3
MAX_PALABRAS_SALUDO = 4
# Parte 5: la FAQ por reglas solo con mensajes cortos (unas 9 palabras) y
# coincidencia fuerte; un trabajo limpio, hasta 12. Lo largo o personal va
# al modelo (nivel 3).
MAX_PALABRAS_FAQ_REGLAS = 9
MAX_PALABRAS_TRABAJO_REGLAS = 14  # Parte 3 (G25): «limpio» hasta 14 palabras
# Palabras de duda: con ellas el trabajo no es «limpio» (decide el modelo).
_DUDA_TRABAJO = re.compile(r"\b(no se|nose|creo|tal vez|talvez|quizas|quiza|a lo mejor|puede ser|no estoy segur[oa]|"
                           r"depende|o sea|mas o menos|como que|no sabria)\b")
UMBRAL_REPETICION = 0.6


def senal(nombre: str) -> bool:
    propias = getattr(settings, "ENTENDIMIENTO_SENALES", None) or {}
    return bool(propias.get(nombre, SENALES.get(nombre, True)))


def _manager():
    from . import router
    return router._manager


def paso_de(sesion) -> str:
    """Nombre del paso del flujo (para el modelo, las acciones y la pregunta corta)."""
    from . import preguntas_turno
    if sesion.finalizada:
        return "tras_solicitud"
    if sesion.en_contacto:
        if sesion.correccion:
            return "correccion"
        if sesion.en_resumen:
            return "resumen"
        return PASO_DE_CAMPO.get(preguntas_turno._campo_contacto(sesion) or "", "resumen")
    if sesion.en_arbol:
        if sesion.arbol_paso == "autorizacion_datos" and not sesion.idea:
            return "autorizacion"
        if sesion.arbol_paso == "agregar_servicio" and not sesion.idea:
            return "agregar_servicio"
        return "arbol"
    return "inicio"


def acciones_permitidas(paso: str) -> set:
    return set(ACCIONES_PASO.get(paso, _BASE))


# ---------------------------------------------------------------------------
# Datos: solo validadores locales
# ---------------------------------------------------------------------------
_RELLENO = re.compile(
    r"^(?:(?:pues|bueno|ok|listo|claro|si|sí|ah|ya)[\s,]+)?"
    r"(?:(?:mi|el|la)\s+)?"
    r"(?:(?:numero|número|celular|cel|telefono|teléfono|whatsapp|correo|email|e-mail|mail|nombre(?: completo)?|"
    r"direccion|dirección|municipio|ciudad|zona|area|área|plazo)\s+)?"
    r"(?:(?:es|seria|sería|son|queda en|es en)\s*:?\s*|:\s*|me llamo\s+|soy\s+|en\s+)?",
    re.IGNORECASE)
_CELULAR_EN = re.compile(r"(?<!\d)(?:\+?57[\s.-]?)?3\d{2}[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")
_CORREO_EN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_NOMBRE_TRAS = re.compile(
    r"\b(?:me llamo|mi nombre es|mi nombre completo es|soy|es|nombre:)\s+((?:[a-záéíóúñ'-]+\s*){2,5})$",
    re.IGNORECASE)
_NEGATIVAS = {"no", "ninguna", "ninguno", "nada", "no hace falta", "no gracias", "no hay", "sin referencia",
              "no tengo", "nop", "no señor", "no senor"}


def sin_relleno(texto: str) -> str:
    return _RELLENO.sub("", (texto or "").strip(), count=1).strip(" .,;:")


def _nombre_valido(valor: str) -> bool:
    palabras = valor.lower().split()
    return rv.validar_nombre(valor) and not any(p in em._COMUNES for p in palabras)


def dato_limpio(sesion, campo: str, texto: str) -> Optional[str]:
    """El valor a enviar al flujo si el mensaje es SOLO el dato del paso (con
    relleno corto), o None. Nunca usa el modelo."""
    valor = sin_relleno(texto)
    if not valor or "?" in texto or len(valor.split()) > 12:
        return None
    norm = rv.normalizar(valor)
    if campo == "nombre":
        return valor if _nombre_valido(valor) else None
    if campo == "celular":
        return valor if rv.extraer_celular(valor) else None
    if campo == "email":
        return valor if rv.validar_email(valor) else None
    if campo == "area_m2":
        return valor if rv.validar_y_normalizar("area_m2", valor).valido and len(norm.split()) <= 6 else None
    if campo == "plazo_dias":
        return valor if rv.extraer_plazo_dias(valor) is not None and len(norm.split()) <= 4 else None
    if campo == "ubicacion_zona":
        return valor if norm in ("urbana", "urbano", "rural", "zona urbana", "zona rural") else None
    if campo == "ubicacion_municipio":
        return valor if _manager()._validar_valor_campo("ubicacion_municipio", valor) else None
    if campo in ("referencia", "observaciones"):
        # Texto libre: las reglas solo deciden un "no" o una referencia con
        # pista de lugar ("frente al parque"); lo demás (preguntas, quejas,
        # "de dónde son ustedes") lo entiende el modelo.
        if norm in _NEGATIVAS:
            return "no"
        return valor if (campo == "referencia" and rv.PISTA_DIRECCION_REGEX.search(norm)
                         and _texto_de_dato_limpio(sesion, campo, texto)) else None
    if campo == "direccion":
        from . import idea_primero
        # Con relleno, solo si trae una pista de dirección (calle, #, barrio...)
        # y no es un trabajo ("es para arreglar una gotera" no es dirección).
        return valor if (rv.PISTA_DIRECCION_REGEX.search(norm) and idea_primero.parece_direccion(valor)
                         and rv.extraer_direccion(valor)
                         and not idea_primero.trabajo_en_dato(valor, None)) else None
    if campo == "perfil_cliente":
        return valor if rv.extraer_perfil(valor) and len(norm.split()) <= 4 else None
    return None


def _texto_de_dato_limpio(sesion, campo: str, texto: str) -> bool:
    """Una referencia o un detalle sin queja, sin pregunta y sin trabajo nuevo."""
    from . import ayuda_turno, idea_primero
    from .rules.comprension_turno import parece_pregunta
    norm = rv.normalizar(texto)
    return not (parece_pregunta(texto) or ayuda_turno.reclama_respuesta(texto) or it.frustracion_por_reglas(texto)
                or ayuda_turno.es_confusion(texto) or ayuda_turno.no_entendio(texto) or rv.es_no_se(texto)
                or idea_primero.trabajo_en_dato(texto, "referencia" if campo == "referencia" else None)
                or rv.es_frase_correccion(texto) or len(norm.split()) > 15)


def dato_sin_relleno(sesion, texto: str) -> Optional[str]:
    """En la toma de datos: el dato sin el relleno, si el mensaje es solo el
    dato del paso con relleno corto y quitarlo cambia algo; si no, None."""
    if not sesion.en_contacto or sesion.en_resumen or sesion.correccion:
        return None
    campo = CAMPO_DE_PASO.get(paso_de(sesion))
    if not campo or campo in ("ubicacion", "horario_visita"):
        return None
    valor = dato_limpio(sesion, campo, texto)
    if not valor or valor.strip() == (texto or "").strip():
        return None
    return valor


def extraer_dato(campo: str, texto: str) -> Optional[str]:
    """El dato del campo DENTRO de un mensaje con más texto ("ya te dije que
    es 3001234567"), validado localmente, o None."""
    texto = texto or ""
    if campo == "celular":
        numeros = {re.sub(r"\D", "", m.group(0))[-10:] for m in _CELULAR_EN.finditer(texto)}
        return numeros.pop() if len(numeros) == 1 else None
    if campo == "email":
        correos = {m.group(0).lower() for m in _CORREO_EN.finditer(texto)}
        return correos.pop() if len(correos) == 1 and rv.validar_email(next(iter(correos))) else None
    if campo == "nombre":
        m = _NOMBRE_TRAS.search(texto.strip(" .!"))
        candidato = m.group(1).strip() if m else sin_relleno(texto)
        return candidato if _nombre_valido(candidato) else None
    if campo == "area_m2":
        medidas = rv.interpretar_medidas(texto)
        if medidas and medidas.get("tipo") == "area":
            return f"{medidas['valor']:g}".replace(".", ",") + " m2"
        m = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:m2|m²|mts2|metros? cuadrados?)", rv.normalizar(texto))
        return f"{m.group(1)} m2" if m else None
    if campo == "plazo_dias":
        dias = rv.extraer_plazo_dias(texto)
        return f"{dias} días" if dias else None
    if campo == "ubicacion_zona":
        return rv.extraer_zona(texto)
    if campo in TEXTO_LIBRE:
        valor = sin_relleno(texto)
        return valor or None
    return None


# ---------------------------------------------------------------------------
# "No sé" dicho antes de tiempo: el dato queda pendiente y su paso se salta
# ---------------------------------------------------------------------------
_NO_SE = r"(?:no s[eé]|no sabr[ií]a|ni idea|no tengo (?:ni )?idea|desconozco|no (?:lo|la|las|los) s[eé]|no estoy segur[oa])"
_PENDIENTE_AREA = re.compile(_NO_SE + r".{0,40}\b(?:medid\w*|mide|miden|metros|tamano|area|grande)\b|"
                             r"\b(?:medid\w*|metros|tamano|area)\b.{0,30}" + _NO_SE)
_PENDIENTE_PLAZO = re.compile(_NO_SE + r".{0,40}\b(?:cuanto (?:tiempo|se demora|demora|tarda)|plazo|cuando|"
                                       r"fecha|se pueda demorar|demora\w*)\b|\b(?:plazo|fecha)\b.{0,30}" + _NO_SE)


def registrar_pendientes(sesion, capa: dict, texto: str, campos: Optional[list] = None) -> None:
    """Datos que el cliente dijo no saber (por reglas o por el modelo)."""
    norm = rv.normalizar(texto or "")
    nuevos = set(campos or [])
    if _PENDIENTE_AREA.search(norm):
        nuevos.add("area_m2")
    if _PENDIENTE_PLAZO.search(norm):
        nuevos.add("plazo_dias")
    nuevos &= {"area_m2", "plazo_dias"}
    if nuevos:
        capa["pendientes"] = sorted(set(capa.get("pendientes") or []) | nuevos)
        sesion.capa = capa


def saltar_pendientes(session, procesar: Callable, resultado: dict) -> dict:
    """Si el paso que quedó pide un dato que el cliente ya dijo no saber, se
    deja pendiente para la visita sin volver a preguntarlo (máximo 2 pasos)."""
    from . import capa_intencion, router
    for _ in range(2):
        sesion = router._cargar_sesion_fsm(session)
        pendientes = set((sesion.capa or {}).get("pendientes") or [])
        campo = CAMPO_DE_PASO.get(paso_de(sesion))
        if not sesion.en_contacto or sesion.correccion or campo not in pendientes:
            return resultado
        pregunta, _, _ = capa_intencion.paso_actual(sesion)
        reply = resultado.get("reply") or ""
        corte = reply.find(pregunta) if pregunta else -1
        previo = reply[:corte].strip() if corte > 0 else ""
        siguiente = procesar(session, VALOR_PENDIENTE[campo])
        texto = (previo + "\n\n" if previo else "") + (siguiente.get("reply") or "")
        resultado = {**siguiente, "reply": texto}
    return resultado


# ---------------------------------------------------------------------------
# necesita_modelo
# ---------------------------------------------------------------------------
@dataclass
class Turno:
    texto: str
    opciones: list = field(default_factory=list)
    capa: dict = field(default_factory=dict)
    sesion: object = None


_SI_NO_CORTO = re.compile(
    r"^(si|sí|no|claro|dale|listo|ok|okay|vale|de una|de acuerdo|correcto|exacto|asi es|esta bien|"
    r"si esta bien|si claro|si señor|si senor|no señor|no senor|no gracias|nop|bueno|perfecto|confirmo|acepto|"
    r"no acepto|todo bien|si todo bien|esta correcto|eso es)$")
_NO_SE_CORTO = re.compile(r"^(no se|no lo se|no la se|no las se|ni idea|no sabria|no tengo idea|aun no se)$")


def _es_etiqueta(texto: str, opciones: list) -> bool:
    limpio = it.limpiar(texto)
    return bool(limpio) and any(it.limpiar(o.get("label") or "") == limpio for o in opciones or [])


def _pregunta_si_no(turno: Turno, paso: str) -> bool:
    if paso in ("autorizacion", "resumen") or (turno.capa or {}).get("pregunta_si_no"):
        return True
    from . import ayuda_turno
    etiquetas = [rv.normalizar(o.get("label") or "") for o in turno.opciones or []]
    return any(ayuda_turno._SI_LABEL.match(e) for e in etiquetas) and any(ayuda_turno._NO_LABEL.match(e)
                                                                        for e in etiquetas)


def _salvaguarda(turno: Turno) -> Optional[str]:
    n3 = (turno.capa or {}).get("n3") or {}
    if senal("salvaguarda_respaldo") and (n3.get("prev_respaldo") or n3.get("prev_queja")):
        return "tras_respaldo_o_queja"
    previo = n3.get("prev_texto") or ""
    if senal("salvaguarda_repeticion") and previo and difflib.SequenceMatcher(
            None, rv.normalizar(previo), rv.normalizar(turno.texto)).ratio() >= UMBRAL_REPETICION:
        return "repite"
    return None


_PIDE_PRECIO = re.compile(r"\b(cuanto|precio|valor|vale|cuesta|cobran|cotiz\w*|presupuesto)\b")


def _trabajo_limpio(turno: Turno, paso: str) -> bool:
    """Un trabajo completo que el léxico entiende, sin queja ni pregunta, en un
    paso que acepta ideas."""
    from . import ayuda_turno, faq_aprobada, idea_primero
    texto = turno.texto
    if paso not in ("inicio", "arbol", "agregar_servicio") or faq_aprobada.es_pregunta(texto):
        return False
    if (ayuda_turno.reclama_respuesta(texto) or it.frustracion_por_reglas(texto) or ayuda_turno.es_confusion(texto)
            or it.pide_humano(texto) or rv.es_no_se(texto)):
        return False
    from .rules.comprension_turno import parece_pregunta
    if parece_pregunta(texto) or _PIDE_PRECIO.search(rv.normalizar(texto)):
        return False
    norm = rv.normalizar(texto)
    if _DUDA_TRABAJO.search(norm):
        return False
    # Un servicio del catálogo, o una familia del léxico con un verbo de obra
    # («pintar las paredes de mi casa»: sus opciones se preguntan por reglas).
    # Si el léxico reconoce apenas el lugar, eso lo entiende el modelo.
    trabajos = idea_primero.entender(texto)
    con_verbo = bool(idea_primero._INTENCION.search(norm))
    # G26 (Parte 3b): «limpio» solo si el léxico y los detalles de la obra
    # (detalles_obra) consumen TODO el mensaje; si queda una palabra con
    # contenido que nadie conoce, lo entiende el modelo.
    from . import detalles_obra
    if _sustantivo_desconocido(set(detalles_obra.resto_sin_detalles(texto).split())):
        return False
    return bool(trabajos) and all(
        t.get("tipo") == "servicio" or (t.get("tipo") == "elegir" and con_verbo and t.get("opciones"))
        for t in trabajos)


def faq_corta_clara(texto: str) -> bool:
    """¿Pregunta corta (<= MAX_PALABRAS_FAQ_REGLAS) con respuesta aprobada
    clara? Solo entonces la FAQ se responde por reglas (Parte 5)."""
    from . import ayuda_turno, faq_aprobada, idea_primero
    norm = re.sub(r"[^\w\s]", " ", rv.normalizar(texto or ""))
    if len(norm.split()) > MAX_PALABRAS_FAQ_REGLAS:
        return False
    if not faq_aprobada.es_pregunta(texto):
        return False
    encontrada = faq_aprobada.buscar(texto)
    return (encontrada is not None and conocimiento.confirma_faq(texto, encontrada.ident)
            and not ayuda_turno.reclama_respuesta(texto) and not it.frustracion_por_reglas(texto)
            and not idea_primero.describe_trabajo(texto))


def necesita_modelo(turno: Turno, paso: str) -> tuple:
    """(True/False, señal). False: deciden las reglas."""
    from . import ayuda_turno, detalles_obra, faq_aprobada, idea_primero
    texto = (turno.texto or "").strip()
    norm = rv.normalizar(texto)
    norm_sin_signos = re.sub(r"[^\w\s]", " ", norm).strip()
    norm_sin_signos = re.sub(r"\s+", " ", norm_sin_signos)
    if not norm_sin_signos:
        return False, "vacio"
    if senal("boton_escrito") and _es_etiqueta(texto, turno.opciones):
        return False, "boton_escrito"
    campo = CAMPO_DE_PASO.get(paso)
    if senal("dato_limpio") and campo and turno.sesion is not None and dato_limpio(turno.sesion, campo, texto):
        return False, "dato_limpio"
    pendiente = getattr(turno.sesion, "pregunta_pendiente", None) or {}
    if (senal("alcance_todo") and pendiente.get("tipo") == "elegir" and pendiente.get("trabajo")
            and detalles_obra.es_todas(texto)):
        # G26 (Parte 1c): «todas esas» frente a las opciones del turno anterior.
        return False, "alcance_todo"
    motivo = _salvaguarda(turno)
    if motivo:
        return True, motivo
    palabras = len(norm_sin_signos.split())
    if (senal("si_no_corto") and palabras <= MAX_PALABRAS_SI_NO and _SI_NO_CORTO.match(norm_sin_signos)
            and _pregunta_si_no(turno, paso)):
        return False, "si_no_corto"
    if senal("no_se_ofrecido") and paso in ("area", "plazo") and _NO_SE_CORTO.match(norm_sin_signos):
        return False, "no_se_ofrecido"
    if senal("saludo_despedida") and palabras <= MAX_PALABRAS_SALUDO and (
            idea_primero.es_saludo_o_charla(texto) and rv.es_saludo(texto) or ayuda_turno.es_despedida(texto)):
        return False, "saludo_despedida"
    if senal("faq_clara") and faq_corta_clara(texto):
        return False, "faq_clara"
    if senal("trabajo_limpio") and palabras <= MAX_PALABRAS_TRABAJO_REGLAS and _trabajo_limpio(turno, paso):
        return False, "trabajo_limpio"
    return True, "texto_libre"


# ---------------------------------------------------------------------------
# Estado para el modelo (sin datos personales)
# ---------------------------------------------------------------------------
_FAQ_GENERALES = ("servicios_ofrecidos", "como_cotizar", "visita_que_es")
_OCULTOS = {"nombre": "[NOMBRE]", "celular": "[CELULAR]", "email": "[CORREO]", "direccion": "[DIRECCION]",
            "referencia": "dada", "ubicacion": "punto en el mapa", "observaciones": "dada"}


def _faq(texto: str) -> list:
    from . import faq_aprobada
    salida, ids = [], set()
    encontrada = faq_aprobada.buscar(texto) if faq_aprobada.es_pregunta(texto) else None
    if encontrada:
        salida.append(str(encontrada.respuesta)[:260])
        ids.add(encontrada.ident)
    for entrada in faq_aprobada.datos().get("preguntas") or []:
        if entrada.get("id") in _FAQ_GENERALES and entrada.get("id") not in ids:
            salida.append(entrada["respuesta"][:220])
    return salida


def _datos_recogidos(sesion, pendientes: set) -> dict:
    cm = _manager()
    salida = {}
    try:
        campos = [c for c, _ in cm._campos_contacto_efectivos(sesion)]
    except Exception:
        campos = []
    datos = sesion.datos or {}
    for campo in campos:
        if campo in ("horario_visita", "perfil_cliente"):
            continue
        valor = datos.get(campo)
        if campo in pendientes or valor == "pendiente" or (campo in datos and valor in (None, "")):
            salida[campo] = "pendiente para la visita"
        elif valor not in (None, ""):
            if campo in _OCULTOS:
                salida[campo] = _OCULTOS[campo]
            elif campo == "ubicacion_municipio":
                salida[campo] = str(datos.get("ubicacion_municipio") or "dado")[:40]
            else:
                salida[campo] = str(valor)[:30]
    return salida


def _trabajo_actual(sesion, nombres: list) -> list:
    trabajos = [s.get("nombre") for s in sesion.servicios_acumulados or [] if s.get("nombre")]
    if not trabajos and getattr(sesion, "idea_texto", None):
        trabajos = list(sesion.idea_texto)[-1:]
    return [em.enmascarar(t, nombres)[:80] for t in trabajos[:4]]


# Parte 5: los dos últimos turnos (cliente y asistente), enmascarados, con un
# tope de ~150 tokens, para que el modelo entienda «lo que me dijiste».
TURNOS_HISTORIAL = 2
MAX_TOKENS_HISTORIAL = 150


def historial_para_modelo(capa: dict, nombres: list) -> list:
    """[{"cliente", "asistente"}] de los últimos TURNOS_HISTORIAL turnos, sin
    datos personales y dentro de MAX_TOKENS_HISTORIAL (se recorta primero lo
    más viejo y, después, lo más largo)."""
    turnos = ((capa.get("n3") or {}).get("historial") or [])[-TURNOS_HISTORIAL:]
    historial = [{"cliente": em.enmascarar(t.get("c") or "", nombres)[:160],
                  "asistente": em.enmascarar_asistente(t.get("a") or "", nombres)[:240]} for t in turnos]

    def tokens() -> int:
        return em.estimar_tokens(json.dumps(historial, ensure_ascii=False, separators=(",", ":")))

    largo = 240
    while historial and tokens() > MAX_TOKENS_HISTORIAL and largo > 40:
        largo -= 40
        for i, t in enumerate(historial):
            tope = largo if i == len(historial) - 1 else largo // 2
            historial[i] = {"cliente": t["cliente"][:max(tope, 60)], "asistente": t["asistente"][:tope]}
    while historial and tokens() > MAX_TOKENS_HISTORIAL:
        historial.pop(0)
    return historial


def estado_para_modelo(sesion, capa: dict, paso: str, texto: str) -> dict:
    nombres = [n for n in [(sesion.datos or {}).get("nombre")] if n]
    pendientes = set(capa.get("pendientes") or [])
    historial = historial_para_modelo(capa, nombres)
    try:
        catalogo = sorted({str(s.get("nombre") or "")[:45] for s in idea_cliente.catalogo_servicios().values()
                           if s.get("nombre")})
    except Exception:
        catalogo = []
    return {
        "paso": paso,
        "pregunta_pendiente": PREGUNTAS_CORTAS.get(paso, ("",))[0] or _pregunta_arbol(sesion),
        "dato_esperado": DATO_ESPERADO.get(paso, ""),
        "acciones_permitidas": sorted(acciones_permitidas(paso)),
        "datos_recogidos": _datos_recogidos(sesion, pendientes),
        "trabajo_actual": _trabajo_actual(sesion, nombres),
        "historial": historial,
        "faq": _faq(texto),
        "servicios_catalogo": catalogo[:40],
        # Parte 4a: lo aprobado que se relaciona con el mensaje (parte dinámica).
        "DATOS_EMPRESA": {"nota": conocimiento.ENCABEZADO_DATOS,
                          "datos": conocimiento.bloque_datos_empresa(texto)},
    }


def _pregunta_arbol(sesion) -> str:
    from . import capa_intencion
    texto, _, _ = capa_intencion.paso_actual(sesion)
    preguntas = re.findall(r"¿[^?]*\?", texto or "")
    return (preguntas[-1] if preguntas else (texto or "").split("\n")[0])[:160]


# ---------------------------------------------------------------------------
# Pregunta pendiente en corto (la agrega el código)
# ---------------------------------------------------------------------------
def pregunta_corta(sesion, paso: str, capa: dict) -> str:
    cm = _manager()
    variantes = PREGUNTAS_CORTAS.get(paso)
    if paso == "municipio" and (sesion.datos or {}).get("municipio_sugerido"):
        variantes = ("¿El municipio que te propuse es el correcto? Si no, escríbeme cuál es.",
                     "¿Es correcto ese municipio? Si no, dime cuál es.")
    if not variantes:
        base = _pregunta_arbol(sesion)
        variantes = (base, "Toca una opción de abajo o escríbemelo con tus palabras.") if base else ("",)
    n3 = capa.setdefault("n3", {})
    if paso == "inicio" and siguiente_pregunta.trabajo_anotado(sesion, capa):
        # G26 (Parte 1b): con el trabajo anotado, la pregunta que falta en la
        # ficha (nunca «¿Qué trabajo tienes en mente?»).
        texto, _ = siguiente_pregunta.pregunta_de_trabajo(sesion, capa, variantes[0])
        n3["ultima_pregunta"] = texto
        return texto
    ultima = n3.get("ultima_pregunta")
    elegida = next((v for v in variantes if v and v != ultima), variantes[0])
    n3["ultima_pregunta"] = elegida
    campo = CAMPO_DE_PASO.get(paso)
    prefijo = cm._paso_de(sesion, campo) if campo else ""
    return prefijo + elegida if elegida else ""


# ---------------------------------------------------------------------------
# Aplicar lo que entendió el modelo (decide el código)
# ---------------------------------------------------------------------------
def _valor_si_no(opciones: list, intencion: str, capa: dict) -> Optional[str]:
    from . import ayuda_turno
    pendiente = (capa or {}).get("pregunta_si_no") or {}
    clave = "si" if intencion == "afirmar" else "no"
    if pendiente.get(clave):
        return pendiente[clave]
    regex = ayuda_turno._SI_LABEL if intencion == "afirmar" else ayuda_turno._NO_LABEL
    encontrados = [o.get("value") for o in opciones or [] if regex.match(rv.normalizar(o.get("label") or ""))]
    return encontrados[0] if len(encontrados) == 1 else None


def _estado_resp(sesion) -> str:
    return "contacto" if sesion.en_contacto else ("arbol" if sesion.en_arbol else "ai")


def _guardas_del_conductor(sesion, capa: dict, respuesta: str, aprobados: list) -> tuple:
    """N44 (5a): (motivo, texto de reglas) si la frase promete un plazo o un
    envío, da por guardado un dato que no está o afirma algo de la empresa."""
    from . import conductor_config as cfg
    from . import conductor_estado as ce
    from . import conductor_validador as vd
    if not (respuesta or "").strip():
        return None, None
    try:
        estado = ce.sincronizar(sesion, ce.de_capa(capa))
    except Exception:  # noqa: BLE001 — sin estado, solo las guardas de texto
        estado = ce.de_capa({})
    enviada = ce.sabido((estado.get("solicitud") or {}).get("enviada"))
    if vd.promesa_de_proceso(respuesta) or vd.promesa_de_envio(respuesta, estado):
        return vd.PROMESA_DE_PROCESO, cfg.PROCESO_ENVIADA if enviada else cfg.PROCESO_SIN_ENVIAR
    if vd.dato_guardado_falso(respuesta, estado, dict(getattr(sesion, "datos", None) or {})):
        return vd.DATO_GUARDADO_FALSO, None
    if vd.afirmacion_sobre_empresa(respuesta, " ".join(a for a in aprobados if a)):
        return vd.AFIRMACION_SOBRE_EMPRESA, cfg.CONFIRMA_EL_EQUIPO
    return None, None


def frase_validada(sesion, capa: dict, ent: em.Entendimiento, texto: str, estado: dict) -> str:
    """La frase del modelo si pasa las guardas; si no, la respuesta segura."""
    from . import faq_aprobada, preguntas_turno, validador_asesor
    campo = CAMPO_DE_PASO.get(estado.get("paso") or "")
    clave_explicacion = {"email": "email", "celular": "celular", "nombre": "nombre", "direccion": "direccion",
                         "area_m2": "medidas", "plazo_dias": "fecha"}.get(campo or "", "datos")
    explicacion = preguntas_turno.EXPLICACIONES.get(clave_explicacion)
    # Respaldo: solo una respuesta de la FAQ que corresponda a ESTA pregunta
    # (completa); nunca la general de servicios para cualquier cosa.
    encontrada = faq_aprobada.buscar(texto) if ent.intencion.startswith("pregunta_") else None
    faq = encontrada.respuesta if encontrada else None
    if faq is None and ent.intencion.startswith("pregunta_"):
        fuerte = conocimiento.aprobada_fuerte(texto)
        faq = conocimiento.texto_respuesta(fuerte, texto) if fuerte else None  # N25: + «qué incluye» si lo pide
    datos_empresa = list((estado.get("DATOS_EMPRESA") or {}).get("datos") or [])
    aprobados = list(estado.get("faq") or []) + datos_empresa + [explicacion or "",
                                                                 estado.get("pregunta_pendiente") or ""]
    n3 = capa.setdefault("n3", {})
    anteriores = [capa.get("ultima") or "", n3.get("ultima_frase") or ""]
    motivo = em.motivo_guarda(ent.respuesta, mensaje=texto, aprobados=aprobados, anteriores=anteriores,
                              tema=validador_asesor.tema_de_sesion(sesion), intencion=ent.intencion,
                              accion=ent.accion)
    seguro_conductor = None
    if not motivo:
        # N44 (5a): toda frase del modelo pasa también por las guardas del
        # conductor (promesas, datos que no están guardados, afirmaciones de la
        # empresa), también después de enviar la solicitud.
        motivo, seguro_conductor = _guardas_del_conductor(sesion, capa, ent.respuesta, aprobados)
    if motivo:
        logger.info("entendimiento frase_descartada motivo=%s", motivo)
        traza_turno.marcar_descarte(motivo)
        traza_turno.marcar(traza_turno.RESPALDO)  # descarte del validador: respaldo
        n3["descartes"] = dict(n3.get("descartes") or {}, **{motivo: int((n3.get("descartes") or {}).get(
            motivo) or 0) + 1})
        n3["prev_respaldo"] = True
        if getattr(settings, "DEBUG", False) and not getattr(settings, "EN_PRODUCCION", False):
            # G26 (4a): SOLO en desarrollo, la frase descartada ENMASCARADA en
            # la traza (para calibrar el validador). Nunca en producción.
            n3["descartada_dev"] = {"turno": int(sesion.contador_turnos or 0), "motivo": motivo,
                                    "texto": em.enmascarar_asistente(ent.respuesta or "")[:300]}
            logger.info("entendimiento frase_descartada_dev motivo=%s texto=%s", motivo, n3["descartada_dev"]["texto"])
        frase = seguro_conductor or em.respuesta_segura(ent.intencion, capa.get("ultima") or "", faq=faq,
                                                        explicacion=explicacion)
    else:
        frase = ent.respuesta.strip()
        if ent.intencion.startswith("pregunta_") and conocimiento.pregunta_sin_dato(texto):
            # Pregunta sin dato aprobado: el modelo la respondió con honestidad;
            # queda anotada para el dueño (tablero S2 y ficha de la solicitud).
            from . import duda_segura
            traza_turno.marcar_descarte(duda_segura.MOTIVO_SIN_DATO)
    n3["ultima_frase"] = frase
    return frase


def responder_y_retomar(sesion, capa: dict, ent: em.Entendimiento, paso: str, texto: str, estado: dict) -> dict:
    from . import capa_intencion, idea_primero
    frase = frase_validada(sesion, capa, ent, texto, estado)
    pendiente = sesion.pregunta_pendiente or {}
    if paso == "inicio" and pendiente.get("trabajo"):
        # G26 (Parte 0a, T7): con un trabajo esperando respuesta, la ficha NO
        # se reemplaza por la pregunta del trabajo; sigue la que falta.
        sesion.capa = capa
        siguiente = siguiente_pregunta.para_sesion(sesion, capa)
        pregunta = siguiente.texto if siguiente else ""
        opciones = (siguiente.opciones if siguiente else None) or pendiente.get("opciones") or None
        respuesta = frase + ("\n\n" + pregunta if pregunta else "")
        return capa_intencion._resp(respuesta, opciones, None, estado=_estado_resp(sesion))
    pregunta = pregunta_corta(sesion, paso, capa)
    sesion.capa = capa
    _, opciones, selector = capa_intencion.paso_actual(sesion)
    if paso == "inicio":
        opciones = [idea_primero._op(idea_primero.ETIQUETA_LISTA, idea_primero.SENT_LISTA)]
        idea_primero._pendiente(sesion, "abierta", pregunta, opciones, intentos=0)
    respuesta = frase + ("\n\n" + pregunta if pregunta else "")
    return capa_intencion._resp(respuesta, opciones, selector, estado=_estado_resp(sesion))


_NO_SUSTANTIVO = {
    # Verbos mal escritos frecuentes (G26): no son sustantivos desconocidos.
    "kiero", "qiero", "kisiera", "quisiera", "nesecito", "necesito", "nesesito",
    "nuevo", "nueva", "nuevos", "nuevas", "grande", "grandes", "pequeno", "pequena", "viejo", "vieja", "viejos",
    "completo", "completa", "todos", "todas", "bonito", "bonita", "moderno", "moderna", "entero", "entera",
    "problema", "problemas", "parte", "partes", "lado", "cosas", "trabajo", "trabajos", "favor", "mismo",
    "misma", "otro", "otra", "otros", "otras", "ahora", "tambien", "porque", "donde", "cuando", "segundo",
    "primer", "primero", "piso", "metros", "unos", "unas", "algunos", "algunas", "nuestra", "nuestro",
    "dentro", "adentro", "fuera", "afuera", "encima", "debajo", "atras", "frente", "arriba", "abajo",
    # G26 (3b): verbos conjugados frecuentes que no son el trabajo.
    "tengo", "tiene", "tenemos", "tienen", "quiero", "quiere", "queremos", "quieren", "quisiera", "quisieramos",
    "necesito", "necesita", "necesitamos", "gustaria", "podria", "podrian", "puede", "pueden", "puedo", "seria",
    "estan", "busco", "buscamos", "deseo", "deseamos", "hagan", "hacerle", "hacerlo",
}


def _sustantivo_desconocido(palabras: set) -> bool:
    """¿Hay una palabra con contenido (no verbo en infinitivo, no adjetivo ni
    palabra general) que el léxico no conoce? Entonces el léxico no entiende
    el trabajo completo."""
    from .lexico import STOPWORDS, buscar
    for palabra in palabras:
        if (len(palabra) < 5 or palabra in STOPWORDS or palabra in _NO_SUSTANTIVO
                or re.search(r"(ar|er|ir)(le|les|lo|la|los|las|me|te|se|nos)?$", palabra)
                or palabra.isdigit()):
            continue
        if not buscar(palabra):
            return True
    return False


def lexico_cubre(trabajo: str) -> bool:
    """¿El léxico entiende el trabajo completo? Reconoce algo (un servicio o
    un menú para elegir) y no queda ninguna palabra con contenido que no
    conozca. Si solo reconoce el lugar ("la humedad de la pared" -> "las
    paredes"), no: se registra como trabajo especial para no perder lo que
    pidió."""
    from . import idea_primero
    if not idea_primero.entender(trabajo):
        return False
    return not _sustantivo_desconocido(set(rv.normalizar(trabajo).split()))


def registrar_trabajo(session, sesion, capa: dict, trabajo: str, paso: str, estado: dict) -> Optional[Callable]:
    """El trabajo (frase limpia) entra a la solicitud: servicio del catálogo
    si el léxico lo reconoce; si no, trabajo especial con esa frase. En la
    toma de datos se anota y se retoma el paso."""
    from . import capa_intencion, idea_primero
    trabajo = idea_cliente.limpiar_trabajo(trabajo) or (trabajo or "").strip()
    if not trabajo or sesion.finalizada:
        return None
    if sesion.en_contacto or paso == "autorizacion":
        def anotar():
            acuse = idea_primero.anotar_en_contacto(sesion, trabajo)
            if not acuse:
                idea_primero._guardar_idea_texto(sesion, trabajo)
                acuse = "Anotado: ese trabajo queda en tu solicitud."
            pregunta = pregunta_corta(sesion, paso, capa)
            sesion.capa = capa
            _, opciones, selector = capa_intencion.paso_actual(sesion)
            return capa_intencion._resp(acuse + ("\n\n" + pregunta if pregunta else ""), opciones, selector,
                                        estado=_estado_resp(sesion))
        return anotar
    if idea_primero._a_mitad_de_servicio(sesion):
        return lambda: idea_primero._anotar_para_despues(sesion, trabajo)
    if lexico_cubre(trabajo):
        return lambda: idea_primero._idea(sesion, trabajo)

    def especial():
        idea_primero._guardar_idea_texto(sesion, trabajo)
        return idea_primero._registrar_especial(
            sesion, {"texto": trabajo, "tipo": "especial", "clave": None, "especial": None, "familia": None,
                     "nombre": "", "opciones": [], "pregunta": ""}, preguntar=True)
    return especial


def aplicar(session, sesion, capa: dict, ent: em.Entendimiento, paso: str, texto: str, opciones: list,
            estado: dict) -> Optional[tuple]:
    """("enviar", valor) para la máquina de estados, ("manejador", f) para
    responder aquí, o None (siguen las reglas con el texto original)."""
    from . import ayuda_turno, capa_intencion
    from .rules import conversation_manager as cmod
    n3 = capa.setdefault("n3", {})
    accion, intencion = ent.accion, ent.intencion
    if intencion == "no_se":
        # Un botón «No sé» a la vista (tamaño de un trabajo especial, medidas
        # del árbol): se toca ese botón.
        boton = next((o.get("value") for o in opciones or []
                      if _NO_SE_CORTO.match(re.sub(r"[^\w\s]", "", rv.normalizar(o.get("label") or "")).strip())),
                     None)
        if boton:
            return "enviar", boton
    if accion not in acciones_permitidas(paso):
        logger.info("entendimiento accion_no_permitida accion=%s paso=%s", accion, paso)
        n3["no_permitidas"] = int(n3.get("no_permitidas") or 0) + 1
        accion = "aclarar"
    valores = [o.get("value") for o in opciones or []]
    campo = CAMPO_DE_PASO.get(paso)
    registrar_pendientes(sesion, capa, "", ent.campos_desconocidos)

    if accion == "pedir_persona":
        return "manejador", lambda: capa_intencion._ir_a_contacto(sesion, capa, "modelo", texto)
    if accion == "despedir":
        return "manejador", lambda: ayuda_turno.responder_despedida(sesion)

    if accion == "corregir_campo" and sesion.en_contacto:
        objetivo = ent.campo_corregido if ent.campo_corregido not in (None, "trabajo") else campo
        if objetivo and objetivo in CAMPO_DE_PASO.values():
            valor = extraer_dato(objetivo, texto)
            if objetivo == campo and not sesion.correccion:
                # Corrige el dato que se está pidiendo: es la respuesta al
                # paso (si la trae) o se vuelve a pedir en corto.
                if valor:
                    return "enviar", valor
                return "manejador", lambda: responder_y_retomar(sesion, capa, ent, paso, texto, estado)
            return "manejador", lambda: _manager()._iniciar_correccion(sesion, objetivo, valor)
        accion = "aclarar"

    # "No sé" o "ya te dije" sobre un dato que puede quedar pendiente: lo
    # decide el código, diga lo que diga la acción.
    if campo in VALOR_PENDIENTE and (accion == "marcar_pendiente" or intencion == "no_se" or (
            intencion == "ya_lo_dije" and campo in PENDIENTE_TRAS_YA_LO_DIJE)):
        valor = extraer_dato(campo, texto) if intencion == "ya_lo_dije" else None
        return "enviar", valor or VALOR_PENDIENTE[campo]
    if accion == "marcar_pendiente":
        accion = "aclarar"  # nombre, celular...: no pueden quedar pendientes

    if intencion == "retroceder":
        volver = next((v for v in valores if str(v or "").startswith("__volver")), None)
        if volver:
            return "enviar", volver
    if accion == "ir_a_cotizacion":
        for valor in (cmod.SENTINEL_IR_COTIZACION, cmod.SENTINEL_SEGUIMOS):
            if valor in valores:
                return "enviar", valor
        accion = "aclarar"

    if accion == "aceptar_y_avanzar":
        if intencion in ("afirmar", "negar"):
            valor = _valor_si_no(opciones, intencion, capa)
            if valor:
                return "enviar", valor
            if intencion == "negar" and campo in ("referencia", "observaciones"):
                return "enviar", "no"
        if ent.trabajo and intencion in ("describir_trabajo", "cambiar_tema", "ya_lo_dije", "corregir_dato"):
            manejador = registrar_trabajo(session, sesion, capa, ent.trabajo, paso, estado)
            if manejador:
                return "manejador", manejador
        if campo:
            valor = extraer_dato(campo, texto)
            if valor:
                return "enviar", valor
        elif paso in ("arbol", "agregar_servicio", "tras_solicitud"):
            return None  # el flujo interpreta el texto (opción escrita, "seguimos"...)
    if ent.trabajo and intencion in ("describir_trabajo", "ya_lo_dije", "cambiar_tema", "queja"):
        manejador = registrar_trabajo(session, sesion, capa, ent.trabajo, paso, estado)
        if manejador:
            return "manejador", manejador
    return "manejador", lambda: responder_y_retomar(sesion, capa, ent, paso, texto, estado)


# ---------------------------------------------------------------------------
# Turno con modelo (lo llama capa_intencion.atender)
# ---------------------------------------------------------------------------
TIPO_CAPA = {
    "describir_trabajo": it.IDEA_PROYECTO, "pregunta_precio": it.PREGUNTA, "pregunta_proceso": it.PREGUNTA,
    "pregunta_empresa": it.PREGUNTA, "por_que_dato": it.PREGUNTA, "pedir_persona": it.PEDIR_HUMANO,
    "afirmar": it.RESPUESTA_AL_PASO, "negar": it.RESPUESTA_AL_PASO, "no_se": it.RESPUESTA_AL_PASO,
    "ya_lo_dije": it.FRUSTRACION, "corregir_dato": it.VOLVER_O_CORREGIR, "cambiar_tema": it.IDEA_PROYECTO,
    "retroceder": it.VOLVER_O_CORREGIR, "pausar": it.CHARLA, "cancelar": it.VOLVER_O_CORREGIR,
    "queja": it.FRUSTRACION, "reclamo": it.PEDIR_HUMANO, "saludo": it.CHARLA, "despedida": it.CHARLA,
    "otra": it.AMBIGUA,
}


def faq_aprobada_buscar(texto: str) -> Optional[str]:
    from . import faq_aprobada
    encontrada = faq_aprobada.buscar(texto)
    return encontrada.respuesta if encontrada else None


def responder_faq(sesion, capa: dict, paso: str, respuesta: str) -> dict:
    from . import capa_intencion
    pregunta = pregunta_corta(sesion, paso, capa)
    sesion.capa = capa
    _, opciones, selector = capa_intencion.paso_actual(sesion)
    return capa_intencion._resp(respuesta + ("\n\n" + pregunta if pregunta else ""), opciones, selector,
                                estado=_estado_resp(sesion))


def turno_con_modelo(session, sesion, capa: dict, texto: str, opciones: list) -> Optional[tuple]:
    """(plan, intención para la capa) o None si el turno sigue con las reglas."""
    paso = paso_de(sesion)
    va, motivo = necesita_modelo(Turno(texto, list(opciones or []), capa, sesion), paso)
    n3 = capa.setdefault("n3", {})
    n3["turnos"] = int(n3.get("turnos") or 0) + 1
    n3.pop("fallo_turno", None)
    n3.pop("fallo_http", None)
    if not va:
        logger.info("entendimiento necesita_modelo=no senal=%s paso=%s", motivo, paso)
        if motivo == "faq_clara" and paso not in ("inicio", "arbol", "agregar_servicio"):
            # En la toma de datos, la respuesta aprobada y la pregunta
            # pendiente en corto (sin modelo y sin el asesor).
            faq = faq_aprobada_buscar(texto)
            if faq:
                plan = ("manejador", lambda: responder_faq(sesion, capa, paso, faq))
                return plan, it.Intencion(it.PREGUNTA, regla="faq_aprobada"), None
        return None
    estado = estado_para_modelo(sesion, capa, paso, texto)
    nombres = [n for n in [(sesion.datos or {}).get("nombre")] if n]
    ent = em.entender(texto, estado, capa=capa, nombres=nombres)
    sesion.capa = capa
    if ent is None:
        # El modelo no respondió: lo que siga es RESPALDO, nunca «reglas», y
        # en este turno no se llama a otro modelo (capa_intencion._duda).
        motivo = n3.pop("fallo", None) or "no_disponible"
        n3["fallo_turno"] = motivo
        # G26 (Parte 4b): el código HTTP y el `code` del error (enmascarado).
        http = n3.get("fallo_http")
        # G27 (B8): qué proveedor venció y en qué fase («timeout:local:entendimiento»).
        detallado = em.motivo_detallado({**n3, "fallo": motivo})
        traza_turno.marcar_respaldo(f"{detallado}:http_{http}"[:40] if http else detallado)
        n3["prev_respaldo"] = True
        return None
    n3["al_modelo"] = int(n3.get("al_modelo") or 0) + 1
    n3["prev_respaldo"] = False
    if ent.intencion in ("queja", "reclamo", "ya_lo_dije") or ent.tipo_queja:
        # Para las alertas (apps/chatbot/alertas.py): sin tipo válido, las
        # reglas lo clasifican.
        traza_turno.marcar_queja(ent.tipo_queja, es_queja=ent.intencion != "ya_lo_dije" or bool(ent.tipo_queja),
                                 fuente="modelo")
    if ent.intencion == "reclamo":
        # Reclamo a la empresa: contacto con una persona sin cotización (6C).
        from . import contacto_persona
        manejador = contacto_persona.iniciar(sesion, capa, "modelo")
        return ("manejador", manejador), it.Intencion(it.PEDIR_HUMANO, regla="modelo_reclamo",
                                                      origen=ent.origen), ent
    trabajo = idea_cliente.limpiar_trabajo(ent.trabajo or "") or (ent.trabajo or "").strip()
    contexto = dict(capa.get("contexto") or {})
    if trabajo and not (contexto.get("servicio_actual") or {}).get("clave"):
        # El trabajo limpio (no el texto crudo) es "de qué se habla" para
        # las respuestas de precio y de "¿por qué este dato?".
        contexto["servicio_actual"] = {"nombre": trabajo, "texto": trabajo, "clave": None, "unidad": "otro"}
        capa["contexto"] = contexto
    plan = aplicar(session, sesion, capa, ent, paso, texto, opciones, estado)
    sesion.capa = capa
    if plan is None:
        return None
    tipo = TIPO_CAPA.get(ent.intencion, it.AMBIGUA)
    regla = "ayuda_despedida" if ent.accion == "despedir" else f"modelo_{ent.intencion}"
    return plan, it.Intencion(tipo, regla=regla, origen=ent.origen), ent


def despues_del_turno(capa: dict, texto: str, reply: str, intencion, por_modelo: Optional[str]) -> None:
    """Memoria para las salvaguardas del turno siguiente (capa["n3"])."""
    from . import capa_intencion, duda_segura
    n3 = capa.setdefault("n3", {})
    regla = getattr(intencion, "regla", "") or ""
    queja = (getattr(intencion, "intencion", None) == it.FRUSTRACION or regla in ("modelo_queja", "modelo_ya_lo_dije"))
    respaldo = (any(a in (reply or "") for a in capa_intencion.ACLARACIONES) or capa_intencion.NO_RECONOCI in
                (reply or "") or duda_segura.es_respaldo(reply))
    if por_modelo is None:
        n3["prev_respaldo"] = bool(n3.get("prev_respaldo")) and not texto or respaldo
    n3["prev_queja"] = bool(queja)
    # Nunca el texto crudo: sin celulares, correos ni documentos (como
    # capa["anteriores"]); al enviarlo al modelo se enmascara además.
    limpio = idea_cliente.quitar_datos_de_contacto(texto or "")[:200]
    n3["prev_texto"] = limpio
    historial = list(n3.get("historial") or [])
    resumen = ("[resumen de datos]" if "revisa tus datos" in (reply or "").lower()
               else idea_cliente.quitar_datos_de_contacto(reply or "")[:200])
    historial.append({"c": limpio, "a": resumen})
    n3["historial"] = historial[-4:]
