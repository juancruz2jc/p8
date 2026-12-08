# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/mensaje_previo.py
# -----------------------------------------------------------------------------
# META-INTENCIÓN "sobre_mensaje_previo" (nivel 1): el cliente comenta el
# MENSAJE ANTERIOR DEL CHAT ("no entiendo bien tu mensaje", "está mal
# redactado", "qué quisiste decir", "repítelo", "dímelo más claro").
# No es una pregunta de la empresa (no va a "sin dato") ni una queja de
# servicio: se responde con una disculpa corta y el mensaje anterior en
# palabras simples (máx. 45 palabras), sin pedir autorización ni cotización.
#   - Con modelo (y el cortacircuitos cerrado): el modelo recibe el mensaje
#     anterior del asistente (mensaje_previo_asistente, enmascarado) y lo
#     reformula; su frase pasa por las mismas guardas.
#   - Sin modelo o si falla: version_corta(mensaje anterior): la versión
#     corta registrada para esa plantilla (VERSIONES_CORTAS) o su primera
#     idea. NUNCA se copia texto del cliente.
#   - Segunda vez seguida: además se ofrece hablar con una persona.
#   - En la autorización de datos: la respuesta corta de siempre
#     (meta_intencion.REFORMULA_AUTORIZACION).
# Agregar una forma de decirlo: _PATRONES (sin tildes, en minúsculas).
# Agregar la versión corta de una plantilla larga: VERSIONES_CORTAS.
# Probar: python manage.py test tests.guiones.test_mensaje_previo
# =============================================================================
"""Comentarios del cliente sobre el mensaje anterior del chat."""

import logging
import re
from typing import Optional

from . import conocimiento, lexico, quejas, traza_turno

logger = logging.getLogger(__name__)

SOBRE_MENSAJE_PREVIO = "sobre_mensaje_previo"
MAX_PALABRAS = 45
MAX_PALABRAS_MENSAJE = 18  # un comentario sobre el mensaje es corto

# Sobre el mensaje del chat (no sobre la obra). Texto ya normalizado (sin
# tildes ni signos, errores de tipeo corregidos con conocimiento.corregir_tipeo).
_MENSAJE = r"(?:tu|el|ese|este|su|lo|la)?\s*(?:mensaje|respuesta|texto|explicacion|frase|escrito)"
_DIJO = (r"(?:lo\s+)?(?:que\s+)?(?:me\s+)?(?:dijiste|dijo|escribiste|escribio|pusiste|puso|"
         r"respondiste|contestaste|quisiste decir|quiso decir|acabas de decir|me acabas de decir)")
_PATRONES = re.compile(
    r"^(?:pero\s+|es que\s+|oye\s+|oiga\s+|perdon\s+|disculpa\s+|y\s+)?(?:"
    # «no entiendo (bien) tu mensaje / lo que dijiste / tu respuesta»
    rf"no\s+(?:te\s+)?(?:entiendo|entendi|comprendo|comprendi|capto|cacho)\s+(?:bien\s+|muy bien\s+|nada\s+)?"
    rf"(?:{_MENSAJE}|{_DIJO}|eso que (?:dijiste|escribiste)|lo que (?:me )?(?:pusiste|escribiste))"
    # «no se entiende (tu mensaje)», «no se entendio»
    rf"|(?:{_MENSAJE}\s+|(?:eso|lo)\s+que\s+(?:me\s+)?(?:dijiste|escribiste|pusiste)\s+)?"
    rf"no\s+se\s+(?:entiende|entiendo|entendio|comprende|le entiende)(?:\s+{_MENSAJE})?(?:\s+nada|\s+bien)?"
    # «(ese mensaje) está mal redactado / mal escrito / confuso / enredado»
    rf"|(?:{_MENSAJE}\s+)?(?:esta|estuvo|quedo|es)\s+(?:muy\s+|como\s+)?(?:mal\s+redactad\w|mal\s+escrit\w|"
    r"confus\w|enredad\w|raro|rara|incomplet\w)"
    rf"|(?:{_MENSAJE}\s+)?mal\s+redactad\w"
    # «no tiene sentido (tu mensaje / lo que dijiste)»
    rf"|(?:{_MENSAJE}\s+|eso\s+|lo que dijiste\s+)?no\s+tiene\s+(?:ningun\s+)?sentido(?:\s+{_MENSAJE}|\s+{_DIJO})?"
    # «qué dijiste», «qué quisiste decir», «qué me quieres decir»
    r"|(?:que|como)\s+(?:me\s+)?(?:dijiste|quisiste decir|quieres decir|me quieres decir|escribiste|"
    r"me dijiste|fue lo que dijiste|es lo que dijiste|significa (?:eso|tu mensaje|lo que dijiste))"
    # «explícame (bien) lo que dijiste / tu mensaje», «quiero que me expliques…»
    rf"|(?:quiero que\s+)?(?:me\s+)?(?:explicame|explicas|expliques|aclarame|aclaras|aclares)\s+(?:bien\s+|mejor\s+)?"
    rf"(?:{_MENSAJE}|{_DIJO}|eso que dijiste)(?:\s+(?:del|de|sobre|acerca de)\s+\w+(?:\s+\w+){{0,6}})?"
    # «repítelo», «repite (eso / tu mensaje)», «dímelo (más) claro / de otra forma»
    rf"|(?:me\s+)?(?:repitelo|repitemelo|repite(?:\s+(?:eso|{_MENSAJE}|por favor))?|repetirlo|lo puedes repetir|"
    r"puedes repetir(?:lo)?|me lo repites|lo repites)"
    r"|(?:dimelo|dilo|explicalo|escribelo|ponlo)\s+(?:mas\s+)?(?:claro|sencillo|simple|facil|de otra (?:forma|manera))"
    r"|(?:me lo puedes|puedes)\s+(?:decir|explicar|escribir)\s+(?:mas\s+)?(?:claro|sencillo|simple|de otra (?:forma|manera))"
    r")(?:\s+(?:por favor|porfa|porfavor|pls|ya))?$")

DISCULPAS = (
    "Perdona, me expliqué mal. En pocas palabras:",
    "Tienes razón, no quedó claro. Te lo digo más simple:",
    "Disculpa el enredo. Lo que quise decir:",
)
OFRECE_PERSONA = "Si prefieres, una persona del equipo te contacta: toca el botón de abajo."
GENERICA = "Te estaba preguntando cómo seguimos con tu solicitud; toca una opción o cuéntame con tus palabras."

# Versión corta de las plantillas largas o enredadas. La clave es un trozo
# del texto de la plantilla (sin tildes, en minúsculas); el valor, cómo
# decirla en simple. Lo que no esté aquí se reformula con su primera idea.
VERSIONES_CORTAS = (
    ("depende de las medidas, los materiales", "el precio exacto lo da la visita técnica, que es gratis, "
                                               "porque depende de las medidas y los materiales."),
    ("segun las medidas", "el precio exacto lo da la visita técnica, que es gratis, "
                                           "porque depende de las medidas y los materiales."),
    ("rango de referencia de casi", "te doy un rango de referencia; el valor exacto lo confirma la visita "
                                    "técnica, que es gratuita."),
    ("lo confirma el equipo", "eso te lo confirma una persona del equipo; tu pregunta ya quedó anotada."),
    ("te lo confirme el equipo", "eso te lo confirma una persona del equipo; tu pregunta ya quedó anotada."),
    ("agregamos otro servicio", "¿quieres sumar otro trabajo o ya pasamos a la cotización?"),
    ("sumar otro trabajo", "¿quieres sumar otro trabajo o ya pasamos a la cotización?"),
    ("que trabajo tienes en mente", "cuéntame qué arreglo o construcción quieres hacer."),
    ("cuentame que te gustaria hacer", "cuéntame qué arreglo o construcción quieres hacer."),
    ("te ayudo con tu obra", "cuéntame qué quieres arreglar o construir, o mira la lista de servicios."),
    ("cuentame como la imaginas", "cuéntame tu idea como te salga; con eso arrancamos."),
    ("autorizas el uso de tus datos", "necesito tu permiso para guardar tus datos y que el equipo te contacte."),
    ("necesito tu permiso", "necesito tu permiso para guardar tus datos y que el equipo te contacte."),
    ("visita tecnica", "el siguiente paso es la visita técnica para ver la obra y darte el precio exacto."),
)


# Errores de tipeo frecuentes en estas frases (además de conocimiento.corregir_tipeo).
_FIJAS = {"ke": "que", "k": "que", "q": "que", "qe": "que", "xq": "por que", "kisiste": "quisiste",
          "kieres": "quieres", "xfa": "por favor", "repitelo": "repitelo", "repitemelo": "repitemelo", "repiteme": "repitemelo", "plis": "por favor", "dijistes": "dijiste", "escribistes": "escribiste", "pusistes": "pusiste"}
_VOCABULARIO = ("mensaje", "respuesta", "entiendo", "entendi", "entiende", "redactado", "redactada", "quisiste",
                "dijiste", "escribiste", "explicame", "expliques", "sentido", "claro",
                "sencillo", "confuso", "confusa", "enredado", "explicacion")


def _norm(texto: str) -> str:
    import difflib
    palabras = []
    for p in conocimiento.corregir_tipeo(quejas.normalizar(texto or "")).split():
        p = _FIJAS.get(p, p)
        # Una palabra de obra («repello», «estuco») nunca se corrige.
        if len(p) >= 5 and p not in _VOCABULARIO and not lexico.buscar(p):
            cercana = difflib.get_close_matches(p, _VOCABULARIO, n=1, cutoff=0.8)
            p = cercana[0] if cercana else p
        palabras.append(p)
    return " ".join(palabras)


def detectar(texto: str) -> bool:
    """¿El mensaje comenta el mensaje anterior del chat (y nada más)?"""
    crudo = (texto or "").strip()
    if not crudo or crudo.startswith("__"):
        return False
    norm = _norm(crudo)
    if not norm or len(norm.split()) > MAX_PALABRAS_MENSAJE:
        return False
    return bool(_PATRONES.match(norm) or _PATRONES.match(quejas.normalizar(crudo)))


def _palabras(texto: str) -> int:
    return len(re.findall(r"\w+", re.sub(r"\]\([^)]*\)", "]", texto or "")))


def _limpio(texto: str) -> str:
    """Sin markdown ni enlaces, en una línea."""
    texto = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", texto or "")
    texto = re.sub(r"[*_`#>]", "", texto)
    return re.sub(r"\s+", " ", texto).strip()


def _oraciones(texto: str) -> list:
    return [o.strip() for o in re.split(r"(?<=[.!?])\s+", texto) if o.strip()]


def version_corta(previo: str) -> str:
    """El mensaje anterior del chat en palabras simples (sin texto del cliente):
    la versión corta registrada o su primera idea, y su pregunta si la tiene."""
    limpio = _limpio(previo)
    if not limpio:
        return GENERICA
    norm = quejas.normalizar(limpio)
    for clave, corta in VERSIONES_CORTAS:
        if quejas.normalizar(clave) in norm:
            return corta
    oraciones = [o for o in _oraciones(limpio) if not re.match(r"^(¡?hola|claro|listo|perfecto|dale)\b[.!,]?$",
                                                                o, re.IGNORECASE)]
    if not oraciones:
        return GENERICA
    primera = re.sub(r"^(Claro|Listo|Perfecto|Dale|Bueno|Con gusto)[,.:!]\s*", "", oraciones[0])
    pregunta = next((o for o in reversed(oraciones) if o.endswith("?")), "")
    texto = primera if not pregunta or pregunta == oraciones[0] else f"{primera} {pregunta}"
    if _palabras(texto) > 32:
        texto = pregunta if pregunta and _palabras(pregunta) <= 32 else " ".join(primera.split()[:30]).rstrip(",;:") + "."
    return texto[:1].upper() + texto[1:]


def _minuscula(texto: str) -> str:
    """Tras «En pocas palabras:» sigue en minúscula (no si empieza por ¿ o un nombre)."""
    return texto[:1].lower() + texto[1:] if texto[:1].isupper() and texto[1:2].islower() else texto


def _disculpa(capa: dict) -> str:
    n = int(capa.get("n_sobre_previo") or 0)
    capa["n_sobre_previo"] = n + 1
    return DISCULPAS[n % len(DISCULPAS)]


def _con_modelo(sesion, capa: dict, texto: str, previo: str) -> Optional[str]:
    """La reformulación del modelo (validada) o None. El modelo recibe el
    mensaje anterior del asistente, enmascarado, en la parte dinámica."""
    from . import decision_modelo as dm, entendimiento_modelo as em
    if not em.activo():
        return None
    paso = dm.paso_de(sesion)
    estado = dm.estado_para_modelo(sesion, capa, paso, texto)
    nombres = [n for n in [(sesion.datos or {}).get("nombre")] if n]
    estado["mensaje_previo_asistente"] = em.enmascarar_asistente(_limpio(previo), nombres)[:400]
    estado["tarea"] = ("El cliente no entendió mensaje_previo_asistente: reformúlalo en una o dos frases simples, "
                       "sin datos nuevos, sin cifras y sin copiar sus palabras. accion=responder_y_retomar.")
    ent = em.entender(texto, estado, capa=capa, nombres=nombres)
    n3 = capa.setdefault("n3", {})
    if ent is None:
        traza_turno.marcar_respaldo(em.motivo_detallado(n3))  # G27 (B8)
        n3.pop("fallo", None)
        return None
    frase = (ent.respuesta or "").strip()
    datos = list((estado.get("DATOS_EMPRESA") or {}).get("datos") or [])
    motivo = em.motivo_guarda(frase, mensaje=texto, aprobados=[previo] + datos, anteriores=[],
                              intencion="aclarar", accion="responder_y_retomar") if frase else "vacia"
    if motivo or _palabras(frase) > 35:
        traza_turno.marcar_descarte(motivo or "larga")
        traza_turno.marcar(traza_turno.RESPALDO)
        return None
    return frase


def responder(sesion, capa: dict, texto: str) -> dict:
    """Disculpa + el mensaje anterior en simple (máx. 45 palabras), con los
    botones del paso; a la segunda vez seguida, también la persona."""
    from . import capa_intencion as ci, meta_intencion as mi
    turno = int(getattr(sesion, "contador_turnos", 0) or 0)
    previo_reg = capa.get("sobre_previo") or {}
    seguida = previo_reg.get("turno") == turno - 1
    # Si ya reformulamos y vuelve a no entender, se reformula el MISMO
    # mensaje de antes (no la reformulación).
    base = previo_reg.get("base") if seguida and previo_reg.get("base") else (capa.get("ultima") or "")
    veces = int(previo_reg.get("veces") or 0) + 1 if seguida else 1
    capa["sobre_previo"] = {"turno": turno, "veces": veces, "base": base[:600]}
    from . import ayuda_turno
    ayuda_turno._registrar_molestia(sesion, capa, 1, "confusion")
    disculpa = _disculpa(capa)
    reformulada = _con_modelo(sesion, capa, texto, base) if base else None
    cuerpo = reformulada or version_corta(base)
    respuesta = f"{disculpa} {_minuscula(cuerpo)}"
    if _palabras(respuesta) > MAX_PALABRAS:
        respuesta = f"{disculpa} {_minuscula(version_corta(base))}"
    if _palabras(respuesta) > MAX_PALABRAS:
        respuesta = f"{disculpa} {GENERICA}"
    ofrecer = veces >= 2 and not capa.get("pidio_persona")
    if ofrecer and _palabras(f"{respuesta} {OFRECE_PERSONA}") <= MAX_PALABRAS:
        respuesta = f"{respuesta} {OFRECE_PERSONA}"
    logger.info("mensaje_previo veces=%d con_modelo=%s", veces, bool(reformulada))
    opciones, selector = mi.opciones_paso(sesion, capa)
    estado = "contacto" if sesion.en_contacto else ("arbol" if sesion.en_arbol else "ai")
    return ci._resp(respuesta, mi.con_salida(opciones, capa=capa, persona=ofrecer or not opciones), selector,
                    estado=estado)
