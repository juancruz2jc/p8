# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/preguntas_turno.py
# -----------------------------------------------------------------------------
# Preguntas del cliente que se responden ANTES del léxico de servicios (paso
# 4 del orden de decisión: docs/orden_decision_turno.md). Todo con reglas y
# textos fijos: el modelo no se llama aquí.
#   - Pregunta de precio ("¿cuánto cuestan las ventanas en aluminio?"): un
#     servicio nombrado DENTRO de una pregunta no es la descripción de un
#     trabajo. Se responde la política de precios (sin cifras: el valor
#     depende de medidas, materiales y estado del lugar; se cotiza en la
#     visita técnica gratuita) y el servicio queda como tema actual.
#   - Insistencia ("necesito el precio", "dame un estimado"): segunda
#     respuesta, más directa, que explica que la cotización formal llega al
#     correo. No se ofrece una persona aquí (eso es del flujo de N2).
#   - "¿Por qué me piden el correo?": explicación fija del dato
#     (EXPLICACIONES) y se retoma la pregunta que estaba abierta.
#   - Contexto del turno en sesion.capa["contexto"]: servicio_actual,
#     ultima_pregunta (tipo, texto, opciones) y ultima_peticion (intención,
#     texto). "Eso", "lo mismo", "lo de antes" se resuelven contra
#     servicio_actual; nombrar otro servicio lo reemplaza.
#     ultima_idea: la última idea de trabajo (idea_del_texto), para
#     "no me respondiste" (ayuda_turno).
#   - si_o_no(): respuesta corta a una pregunta pendiente. Solo "sí" y "no"
#     se resuelven contra la pregunta; lo demás sigue el flujo normal.
# Agregar vocabulario: las listas en MAYÚSCULAS de abajo (español general de
# Colombia, nunca frases copiadas de una conversación concreta).
# Cambiar un texto: las tuplas de variantes (nunca el mismo dos veces
# seguidas: se alternan con el número de turno).
# Sin eco (dic-2026): el servicio de una pregunta de precio se nombra con el
# catálogo o el léxico (servicio_del_texto), nunca con la frase del cliente;
# sin nombre claro, la versión genérica. Lo revisa tests/guiones/test_sin_eco.
# Probar: python manage.py test apps.chatbot.test_preguntas_turno
# =============================================================================
"""
preguntas_turno.py
==================
Pregunta de precio, por qué se pide un dato, referencias y sí/no.
"""

import logging
import re
from typing import Callable, Optional

from . import lexico
from .rules import regex_validators as rv

logger = logging.getLogger(__name__)

PREGUNTA_PRECIO = "pregunta_precio"
INSISTE_PRECIO = "insiste_precio"
POR_QUE_DATO = "por_que_dato"
PREFIJO = "__pt_"
SENT_COTIZAR_TEMA = "__pt_cotizar_tema__"
ETIQUETA_COTIZAR_TEMA = "Cotizar ese trabajo"

# ---------------------------------------------------------------------------
# Textos fijos (variantes)
# ---------------------------------------------------------------------------
PRECIO_PRIMERA = (
    "El valor de {servicio} depende de las medidas, los materiales y el estado del lugar, así que lo "
    "cotizamos con exactitud en la visita técnica gratuita.",
    "Te soy sincero: el precio de {servicio} cambia según las medidas, los materiales y el lugar; en la "
    "visita técnica, que es gratis, se cotiza con exactitud.",
)
PRECIO_OFERTA = "Si me cuentas {dato}, dejo lista tu solicitud."
PRECIO_INSISTE = (
    "Entiendo que quieras una cifra ya, pero cada obra es distinta y un número sin ver el sitio podría fallar "
    "por mucho. Con tus datos, el equipo prepara la cotización formal de {servicio} y te llega a tu correo.",
    "Te entiendo, y prefiero no darte un valor que después no se cumpla: cada obra es diferente. Con tus "
    "datos, el equipo arma la cotización formal de {servicio} y te la envía a tu correo.",
)
PRECIO_SIN_SERVICIO = (
    # N46 (2d): sí damos rangos de referencia (documento 04); nunca «no damos un número».
    "Te doy un rango de referencia de casi cualquier trabajo; el valor exacto se confirma en la visita técnica, "
    "que es gratuita. ¿Qué trabajo quieres cotizar? Cuéntamelo con tus palabras.",
    "Tenemos precios de referencia de casi todos los trabajos; el valor final lo confirma la visita técnica, que "
    "es gratuita. ¿Qué trabajo tienes en mente?",  # N36 (Parte 5): toda variante conserva la pregunta
)
PRECIO_REFERENCIA_SIN_TEMA = (
    "Claro. ¿De qué trabajo quieres saber el precio? Cuéntamelo con tus palabras, por ejemplo «pintar la "
    "sala» o «cambiar el piso del baño».",
    "Con gusto. ¿Sobre qué trabajo es la pregunta? Escríbemelo como se lo contarías a un maestro.",
)
# Lo que sirve para dejar lista la solicitud, según cómo se cobra el servicio.
DATO_UTIL = {
    "m2": "las medidas aproximadas (largo y ancho)",
    "ml": "cuántos metros lineales son, más o menos",
    "unidad": "cuántas unidades necesitas",
    "meson": "cuántos m² tiene el mesón, aproximadamente",  # N24: ya no se usa (los mesones van en m²)
    "paquete": "cómo es el espacio y qué quieres incluir",
    "otro": "las medidas aproximadas y cómo está el lugar hoy",
}
# Para qué se pide cada dato. Coherente con la autorización de datos
# (conversation_manager._texto_autorizacion_datos): contactarte, ubicar y
# agendar la visita técnica y preparar tu cotización.
EXPLICACIONES = {
    "nombre": "Tu nombre es para saber con quién hablamos cuando te contactemos y para poner la cotización a "
              "tu nombre.",
    "celular": "El celular es para contactarte y coordinar contigo el día de la visita técnica.",
    "email": "El correo es para enviarte el agendamiento de la visita técnica y, después, la cotización "
             "formal.",
    "direccion": "La dirección es para ubicar la obra y llegar a la visita técnica; también nos dice si aplican "
                 "viáticos por estar fuera de Popayán.",
    "descripcion": "Los detalles de tu proyecto le sirven al equipo para preparar la visita y tu cotización con lo "
                   "que de verdad necesitas.",
    "medidas": "Las medidas nos sirven para darte un estimado inicial; si no las sabes, las tomamos en la visita "
               "técnica.",
    "fecha": "La fecha o el plazo nos ayuda a agendar la visita y a organizar la obra según cuándo la necesitas.",
    "presupuesto": "Tu presupuesto nos ayuda a proponerte opciones que se ajusten a lo que tienes pensado "
                   "invertir.",
    "datos": "Pedimos solo lo necesario para contactarte, ubicar y agendar tu visita técnica y preparar tu "
             "cotización, como dice la autorización de datos.",
}
RETOMAR_SIN_PASO = "Cuando quieras, cuéntame qué trabajo tienes en mente."

# ---------------------------------------------------------------------------
# Vocabulario (español general de Colombia)
# ---------------------------------------------------------------------------
_PALABRA_PRECIO = re.compile(
    r"\b(precios?|costos?|costoso|costosa|costosos|costaria|costara|cuesta|cuestan|valor|valdria|valdra|"
    r"cobran?|cobrarian|cobraria|cobrarias|tarifas?|caro|cara|caros|caras|carisimo|barato|barata|baratos|"
    r"economico|economica|estimado|aproximado|cotizacion aproximada)\b")
# "Vale" y "sale" son precio solo con "cuánto"/"qué" o en pregunta ("vale, listo" no lo es).
_VERBO_PRECIO_DEBIL = re.compile(r"\b(vale|valen|sale|salen|saldria|saldra|seria|serian|queda|quedaria|es|son|"
                                 r"me va|va a salir|va a costar)\b")
_CUANTO = re.compile(r"\b(cuanto|cuanta|cuantos|cuantas)\b")
_A_COMO = re.compile(r"\ba como (esta|estan|es|sale|salen|va|van|el|la|los|las)\b|^a como\b")
# "¿cuánto se demora?", "¿cuántos metros tiene?": cuánto, pero no de plata.
_CUANTO_NO_PLATA = re.compile(
    r"\bcuant[oa]s? (tiempo|dias?|semanas?|meses|horas?|se demora\w*|demora\w*|tarda\w*|dura\w*|metros?|mide|"
    r"miden|visitas?|personas?|trabajadores?|maestros?|banos?|pisos|cuartos?|habitaciones|piezas?|ventanas?|"
    r"puertas?|anos?|garantia)\b")
_NO_PRECIO = re.compile(r"\b(vale la pena|no vale nada)\b")
# De esto se encarga la FAQ aprobada (respuesta fija con fuente).
_TEMA_FAQ = re.compile(r"\b(visitas?|viaticos?|garantia|anticipo|formas? de pago|pagos?|abonos?)\b")
_INSISTE = re.compile(
    r"\b(necesito|quiero|quisiera|dame|deme|denme|dime|digame|diganme|regalame|regaleme|pasame|paseme|me das|me da|"
    r"me dan|me puedes dar|me pueden dar|solo quiero saber|solo necesito|quiero saber|necesito saber)\b"
    r".*\b(precio|precios|valor|estimado|aproximado|numero|cifra|cuanto|costo|presupuesto)\b"
    r"|\b(mas o menos|aproximadamente|a grandes rasgos|por encima|al ojo|a ojo)\b.*\bcuanto\b"
    r"|\bcuanto\b.*\b(mas o menos|aproximadamente|a grandes rasgos|por encima|al ojo)\b"
    r"|^(pero|ya pero|ya|bueno pero|si pero|ok pero|vale pero|listo pero)\b.*\b(cuanto|precio|numero|cifra|valor)\b"
    r"|\b(un|una) (numero|cifra|valor aproximado|estimado|aproximado)\b")
_REFERENCIA = re.compile(
    r"\b(eso|esa|ese|esos|esas|esto|esta|este|lo mismo|lo de antes|lo que te dije|lo que le dije|lo anterior|"
    r"eso mismo|lo que te pregunte|lo que le pregunte|lo que pregunte|lo del principio|lo de arriba)\b")
_NUEVO_TEMA = re.compile(r"\b(otro tema|otra cosa|otro servicio|otra obra|otro trabajo|cambiando de tema)\b")

# Por qué se pide un dato.
_POR_QUE = re.compile(
    r"\b(por que|para que|pa que|pa q|por cual razon|con que fin|que van a hacer con|que hacen con|"
    r"es necesario|es obligatorio|toca dar|toca darles|tengo que dar|hay que dar|para que sirve|por que razon|"
    r"para que es|para que lo|para que la|para que les)\b")
_PORQUE_JUNTO = re.compile(r"^(y )?(eso )?porque\b")  # "porque me piden el correo?" (sin tilde ni espacio)
_PALABRAS_CAMPO = (
    ("email", r"correos?|e ?mail|email|gmail|hotmail|outlook"),
    ("celular", r"celular|cel|telefonos?|whatsapp|wasap|movil|numero de contacto|numero|numeros"),
    ("nombre", r"nombres?|apellidos?"),
    ("direccion", r"direccion|ubicacion|mapa|barrio|referencia|municipio|ciudad|zona|donde vivo|donde queda"),
    ("medidas", r"medidas?|metros|area|tamano|dimensiones"),
    ("fecha", r"fecha|plazo|cuando|tiempo|horario|dia de la visita"),
    ("presupuesto", r"presupuesto|cuanto tengo|plata disponible"),
    ("descripcion", r"descripcion|detalles?|observaciones|que quiero hacer|mi idea|el proyecto"),
    ("datos", r"datos|informacion personal|mis datos|tantos datos|tanta informacion"),
)
_CAMPO_DE_PASO = {
    "nombre": "nombre", "celular": "celular", "email": "email", "direccion": "direccion", "referencia": "direccion",
    "ubicacion": "direccion", "ubicacion_municipio": "direccion", "ubicacion_zona": "direccion",
    "area_m2": "medidas", "plazo_dias": "fecha", "horario_visita": "fecha", "observaciones": "descripcion",
    "perfil_cliente": "datos", "presupuesto": "presupuesto",
}

# Sí / no cortos a una pregunta pendiente.
_SI = re.compile(
    r"^(si+|sip|sii+|si senor|si senora|si claro|claro|claro que si|claro si|exacto|exactamente|eso es|eso mismo|"
    r"dale|de una|correcto|asi es|aja|aha|listo si|si eso|si es eso|si es|ok si|bueno si|si por favor|perfecto|"
    r"afirmativo|efectivamente|sisas|obvio|por supuesto|si eso es|si correcto|si gracias|si senor eso)$")
_NO = re.compile(
    r"^(no+|nop|nope|no senor|no senora|no es eso|no era eso|para nada|negativo|no otra cosa|nada que ver|"
    r"no exactamente|no no|no gracias|tampoco|nones|no eso no|no es asi|no esa no|no ese no|ninguno|ninguna)$")


def _norm(texto: str) -> str:
    # G27 (B3): «cuanot», «preico»: las palabras críticas con tipeo corregido.
    from . import tipeo_critico
    return tipeo_critico.corregir(texto or "")


def _manager():
    from .rules.conversation_manager import ConversationManager
    from . import router
    return getattr(router, "_manager", None) or ConversationManager()


# ---------------------------------------------------------------------------
# Detectores
# ---------------------------------------------------------------------------
def _es_interrogativa(texto: str) -> bool:
    from . import faq_aprobada
    return faq_aprobada.es_pregunta(texto)


def es_pregunta_precio(texto: str) -> bool:
    """¿Pregunta por el precio? (con o sin signos). "¿Cuánto se demora?",
    "vale la pena", "vale, listo" o el costo de la visita no lo son."""
    n = _NO_PRECIO.sub(" ", _norm(texto)).strip()
    if not n or _TEMA_FAQ.search(n):
        return False
    if _A_COMO.search(n):
        return True
    palabra = _PALABRA_PRECIO.search(n)
    cuanto = _CUANTO.search(n)
    if cuanto and _CUANTO_NO_PLATA.search(n) and not palabra:
        return False
    if palabra:
        return True
    if cuanto and (_VERBO_PRECIO_DEBIL.search(n) or _es_interrogativa(texto)):
        return True
    if re.search(r"\b(vale|valen)\b", n) and (_es_interrogativa(texto) or re.search(r"\bque\b", n)):
        return len(n.split()) > 1 and not re.fullmatch(r"(ok |bueno |listo )?vale( listo| si| gracias)?", n)
    return False


def insiste_precio(texto: str) -> bool:
    """"Necesito el precio", "dame un estimado", "ya, pero cuánto"."""
    n = _norm(texto)
    return bool(n) and not _TEMA_FAQ.search(n) and bool(_INSISTE.search(n))


def tiene_referencia(texto: str) -> bool:
    """"Eso", "lo mismo", "lo de antes"... (se resuelve con servicio_actual)."""
    return bool(_REFERENCIA.search(_norm(texto)))


def si_o_no(texto: str) -> Optional[str]:
    """"si", "no" o None (cualquier otra cosa: una intención nueva)."""
    n = re.sub(r"\s+", " ", _norm(texto).replace(",", " ")).strip()
    if not n or len(n.split()) > 3:  # respuesta limpia estricta (máx. 3 palabras)
        return None
    if _SI.match(n):
        return "si"
    if _NO.match(n):
        return "no"
    return None


def campo_por_que(texto: str, campo_actual: Optional[str]) -> Optional[str]:
    """El dato por el que pregunta "¿por qué / para qué...?", o None.
    Si no nombra un dato, es el que se está pidiendo ahora (solo si la
    pregunta no trae otro contenido: "¿por qué es tan caro?" no es de datos)."""
    n = _norm(texto)
    if not n:
        return None
    marcador = _POR_QUE.search(n) or (_PORQUE_JUNTO.search(n) and ("?" in (texto or "") or "¿" in (texto or "")))
    if not marcador:
        return None
    for campo, patron in _PALABRAS_CAMPO:
        if re.search(rf"\b({patron})\b", n):
            return campo
    if not campo_actual or _PALABRA_PRECIO.search(n) or es_pregunta_precio(texto):
        return None
    resto = re.sub(r"\b(y|eso|esto|por que|para que|pa que|porque|es|me|lo|la|el|les|piden|pides|preguntan|"
                   r"preguntas|necesitan|necesitas|quieren|sirve|tengo que dar|toca|dar|darlo|darla|eso mismo|"
                   r"es necesario|es obligatorio|ustedes|usted|tu|uds|ese|esa|dato|razon|o sea|pero|ah|ok|"
                   r"que van a hacer con|con que fin)\b", " ", n).strip()
    return campo_actual if len(resto.split()) <= 1 else None


def intencion_de_frase(texto: str, campo: Optional[str] = None) -> str:
    """Etiqueta de una frase suelta (sin contexto), para la prueba de humo
    con tests/frases_independientes_N1.csv."""
    if campo_por_que(texto, campo):
        return POR_QUE_DATO
    if insiste_precio(texto):
        return INSISTE_PRECIO
    if es_pregunta_precio(texto):
        return PREGUNTA_PRECIO
    return si_o_no(texto) or "otra"


# ---------------------------------------------------------------------------
# Contexto del turno
# ---------------------------------------------------------------------------
def _contexto(sesion_o_estado) -> dict:
    capa = getattr(sesion_o_estado, "capa", None)
    if capa is None and isinstance(sesion_o_estado, dict):
        capa = sesion_o_estado.get("capa")
    return dict((capa or {}).get("contexto") or {})


def servicio_actual(sesion_o_estado) -> Optional[dict]:
    """{"nombre", "texto", "clave", "unidad"} del servicio del que se habla, o None."""
    return _contexto(sesion_o_estado).get("servicio_actual") or None


def _guardar_contexto(sesion, **cambios) -> None:
    capa = dict(sesion.capa or {})
    contexto = dict(capa.get("contexto") or {})
    contexto.update(cambios)
    capa["contexto"] = contexto
    sesion.capa = capa


def _unidad(clave: Optional[str]) -> str:
    if not clave:
        return "otro"
    from .rules import idea_cliente
    servicio = idea_cliente.catalogo_servicios().get(clave) or {}
    unidad = lexico.normalizar(str(servicio.get("unidad_cobro") or ""))
    if unidad.startswith("ml"):
        return "ml"
    if unidad.startswith("m2") or unidad.startswith("m "):
        return "m2"
    if unidad.startswith("unidad"):
        return "unidad"
    if unidad.startswith("meson"):  # N21: por mesón completo
        return "meson"
    if "paquete" in unidad or unidad.startswith("bano"):
        return "paquete"
    return "otro"


_QUITAR_DE_LA_FRASE = re.compile(
    r"^[¿¡\s]*((y|pero|ya|oiga|oye|bueno|ok|una pregunta)[,\s]+)*|"
    r"\b(cu[aá]nt[oa]s?|qu[eé] precio tiene|qu[eé] precio maneja|qu[eé] precio|a c[oó]mo (est[aá]n?|sale|va)|"
    r"(me |nos )?(cuestan?|valen?|salen?|saldr[ií]a|costar[ií]a|cobran|cobrar[ií]an|cobra|ser[ií]a)|"
    r"(es|ser[ií]a|me sale|me queda|sale) (muy |tan |m[aá]s )?(caro|cara|costoso|costosa|barato|barata)|"
    r"precio( de| del| para)?|valor( aproximado)?( de| del| para)?|el metro de|por)\b|[?¿!.]+$",
    re.IGNORECASE)


def _frase_trabajo(texto: str) -> str:
    """"¿cuánto cuestan las ventanas en aluminio?" -> "las ventanas en aluminio"."""
    frase = re.sub(r"^[¿¡\s]*(y |pero |ya )?(necesito|quiero|quisiera|dame|deme|d[ií]game|dime|me das|me da)"
                   r"( saber)?( el| un| una)? (precio|valor|costo|estimado|aproximado|cu[aá]nto)"
                   r"( aproximado)?( de| del| para| por)?\s+", "", texto or "", flags=re.IGNORECASE)
    frase = re.sub(r"\b(se )?(me |nos )?va (a salir |a costar )?(para |en )?(hacer )?", " ", frase,
                   flags=re.IGNORECASE)
    frase = _QUITAR_DE_LA_FRASE.sub(" ", frase)
    # Sin medidas ni "cuál es el...": el nombre del trabajo, no la pregunta.
    frase = re.sub(r"\b(de |con |en )?\d+([.,]\d+)?\s*(m2|m²|mts?|metros?( cuadrados| lineales)?)?"
                   r"(\s*(x|por|\*)\s*\d+([.,]\d+)?\s*(m2|m²|mts?|metros?)?)*", " ", frase, flags=re.IGNORECASE)
    frase = re.sub(r"\b(cu[aá]l (es|ser[ií]a)( el| la)?|m[aá]s o menos|aproximadamente|por favor)\b", " ", frase,
                   flags=re.IGNORECASE)
    frase = re.sub(r"\s+", " ", frase).strip(" ,.;:?¿")
    frase = re.sub(r"^(es|me|y|el|de|que)\s+(?=\w)", "", frase, flags=re.IGNORECASE) if len(frase.split()) > 2 \
        else frase
    return frase[:120]


# Palabras de insistencia o de referencia: no nombran un trabajo.
_SIN_TRABAJO = re.compile(
    r"\b(d[ée]me|dame|denme|dime|d[ií]game|d[ií]ganme|reg[aá]lame|p[aá]same|necesito|quiero|quisiera|saber|"
    r"s[oó]lo|estimado|aproximado|aproximadamente|n[uú]mero|cifra|m[aá]s o menos|eso|esto|esa|ese|"
    r"lo mismo|lo de antes|lo anterior|lo que te (dije|pregunt[ée])|pero|ya|un|una|de|del|el|la|lo)\b",
    re.IGNORECASE)


def servicio_del_texto(texto: str) -> Optional[dict]:
    """El servicio (o la familia) que nombra el texto, sin decidir nada."""
    frase = _frase_trabajo(texto)
    if not re.sub(r"[\s,.;:]+", " ", _SIN_TRABAJO.sub(" ", frase)).strip():
        return None
    if not frase or not lexico.buscar(frase):
        return None
    r = lexico.resolver(frase)
    if r.tipo == "nada":
        return None
    if r.tipo == "servicio" and r.clave:
        nombre = lexico.nombre_servicio(r.clave)
    else:
        # Parte 1: solo un nombre del catálogo o del léxico ("las paredes"),
        # nunca la frase del cliente. Sin nombre claro: None (texto genérico).
        nombre = (r.nombre or "").strip() or None
        servicios = [o.get("servicio") for o in r.opciones or []]
        if not nombre and servicios and all(servicios):
            # Varias variantes del mismo trabajo («porcelanato»): el nombre
            # del catálogo de la primera, que es la más común.
            primero = lexico.nombre_servicio(servicios[0]) or ""
            nombre = (primero[:1].lower() + primero[1:]) or None
    alcance = set()
    for opcion in r.opciones or []:
        alcance |= lexico.alcanzables(opcion)
    return {"nombre": nombre, "texto": frase, "clave": r.clave if r.tipo == "servicio" else None,
            "unidad": _unidad(r.clave if r.tipo == "servicio" else None), "alcance": sorted(alcance)}


_DESEO_INICIAL = re.compile(
    r"^[¿¡\s]*((hola|buenas|buenos dias|buenas tardes|oye|oiga|pues|bueno|es que|y|pero)[,\s]+)*"
    r"((yo )?(quiero|quisiera|necesito|me gustaria|me gustaría|deseo|busco|tengo pensado|tenia pensado|"
    r"tenía pensado|estoy pensando en|pienso)( que( me)? | )?)?(un proyecto para |hacer un proyecto para )?",
    re.IGNORECASE)


def idea_del_texto(texto: str) -> Optional[str]:
    """La idea de trabajo que cuenta el texto, sin "quiero..." y sin datos de
    contacto ("quiero remodelar el antejardín de mi casa" -> "remodelar el
    antejardín de mi casa"), o None si no describe un trabajo."""
    from . import ayuda_turno, idea_primero
    from .rules import idea_cliente
    # "ya te dije que quiero ..." -> "quiero ..." (la queja no es la idea).
    limpio = ayuda_turno.resto_tras_queja(idea_cliente.quitar_datos_de_contacto(texto or ""))
    if not idea_primero.describe_trabajo(limpio) or es_pregunta_precio(limpio):
        return None
    # Solo la frase del trabajo, sin la pregunta o la queja que trae pegada.
    idea = _DESEO_INICIAL.sub("", idea_cliente.limpiar_trabajo(limpio) or limpio).strip(" ,.;:¿?¡!")
    return idea[:160] or None


def actualizar_contexto(sesion, texto: str, intencion: Optional[str], resultado: dict) -> None:
    """Al final de cada turno (capa_intencion._despues): última pregunta del
    asistente, última petición del cliente y, si nombró un servicio, el tema."""
    contexto = _contexto(sesion)
    respuesta = resultado.get("reply") or resultado.get("respuesta") or ""
    preguntas = re.findall(r"¿[^?]*\?", respuesta)
    pendiente = sesion.pregunta_pendiente or {}
    from . import capa_intencion
    tipo = pendiente.get("tipo") or capa_intencion.clave_paso(sesion)
    contexto["ultima_pregunta"] = {"tipo": tipo, "texto": (preguntas[-1] if preguntas else "")[:200],
                                   "opciones": [o.get("label") for o in resultado.get("options") or []][:10]}
    if texto and intencion is not None and not texto.startswith("__"):  # texto escrito, no un clic
        from .rules import idea_cliente
        anterior = contexto.get("ultima_peticion") or {}
        if anterior.get("turno") != sesion.contador_turnos:
            contexto["ultima_peticion"] = {"intencion": intencion or "otra", "turno": sesion.contador_turnos,
                                           "texto": idea_cliente.quitar_datos_de_contacto(texto)[:200]}
        idea = idea_del_texto(texto)
        if idea:
            # Última idea concreta (para "no me respondiste": ayuda_turno).
            contexto["ultima_idea"] = {"texto": idea, "turno": sesion.contador_turnos}
        if _NUEVO_TEMA.search(_norm(texto)):
            contexto["servicio_actual"] = None
        elif intencion not in (PREGUNTA_PRECIO, INSISTE_PRECIO) and not tiene_referencia(texto):
            nombrado = servicio_del_texto(texto)
            if nombrado:
                contexto["servicio_actual"] = nombrado
    resultado_arbol = sesion.arbol_resultado or {}
    if resultado_arbol.get("nombre") and not contexto.get("servicio_actual"):
        contexto["servicio_actual"] = {"nombre": resultado_arbol["nombre"], "texto": resultado_arbol["nombre"],
                                       "clave": None, "unidad": "otro"}
    _guardar_contexto(sesion, **contexto)


# ---------------------------------------------------------------------------
# En qué punto de la conversación estamos
# ---------------------------------------------------------------------------
def campo_actual(sesion) -> Optional[str]:
    """El dato que se está pidiendo ahora (clave de EXPLICACIONES) o None."""
    if sesion.finalizada:
        return None
    if sesion.en_contacto and not sesion.en_resumen:
        try:
            campos = _manager()._campos_contacto_efectivos(sesion)
            return _CAMPO_DE_PASO.get(campos[sesion.indice_contacto][0], "datos")
        except (IndexError, KeyError):
            return None
    if sesion.en_arbol and sesion.arbol_paso == "area":
        return "medidas"
    if sesion.en_arbol and sesion.arbol_paso == "autorizacion_datos":
        return "datos"
    pendiente = sesion.pregunta_pendiente or {}
    if pendiente.get("tipo") == "especial_detalle":
        return "medidas"
    if pendiente.get("tipo") in ("abierta", "otra_cosa"):
        return "descripcion"
    return None


def _campo_contacto(sesion) -> Optional[str]:
    if not sesion.en_contacto or sesion.en_resumen:
        return None
    try:
        return _manager()._campos_contacto_efectivos(sesion)[sesion.indice_contacto][0]
    except (IndexError, KeyError):
        return None


def _pregunta_a_retomar(sesion) -> tuple:
    """(texto, opciones, selector) de la pregunta que estaba abierta."""
    from . import capa_intencion
    pendiente = sesion.pregunta_pendiente
    if pendiente and pendiente.get("texto"):
        return pendiente["texto"], pendiente.get("opciones") or None, None
    if sesion.en_contacto or sesion.en_arbol:
        return capa_intencion.paso_actual(sesion)
    return None, None, None


def _en_flujo(sesion) -> bool:
    return bool(sesion.en_contacto or sesion.en_arbol or sesion.pregunta_pendiente)


# ---------------------------------------------------------------------------
# Respuestas
# ---------------------------------------------------------------------------
def _variante(lista: tuple, sesion) -> str:
    from . import idea_primero
    return idea_primero._variante(lista, sesion)


def _resp(texto: str, opciones=None, selector=None) -> dict:
    from . import capa_intencion
    return capa_intencion._resp(texto, opciones, selector, estado="ai")


def _con_retoma(sesion, texto: str, opciones_si_no_hay: Optional[list] = None) -> dict:
    pregunta, opciones, selector = _pregunta_a_retomar(sesion)
    if pregunta:
        return _resp(f"{texto}\n\n{pregunta}", opciones, selector)
    return _resp(texto, opciones_si_no_hay)


def _menu_de_eleccion(sesion) -> bool:
    """¿Se le está pidiendo QUÉ trabajo quiere (un menú del árbol o la
    pregunta abierta), no un dato? Si nombra uno, esa es la respuesta."""
    if (sesion.pregunta_pendiente or {}).get("tipo") in ("abierta", "otra_cosa"):
        return True
    return bool(sesion.en_arbol and not sesion.en_contacto and not sesion.pregunta_pendiente
                and sesion.arbol_paso not in ("area", "autorizacion_datos"))


def _responder_precio(sesion, texto: str, servicio: Optional[dict], insiste: bool) -> dict:
    from . import idea_primero, router
    _guardar_contexto(sesion, servicio_actual=servicio)
    nuevo = servicio is not None and servicio_del_texto(texto) is not None
    # El tema de la sesión (router.tema_sesion) sigue al servicio del que se
    # pregunta, como en la ruta del asesor.
    if servicio and servicio.get("clave"):
        router._recordar_tema(sesion, servicio["clave"].split(":")[0])
    elif nuevo:
        categoria = router.catalogo.detectar_categoria_en_texto(texto)
        if categoria:
            router._recordar_tema(sesion, categoria)
    if servicio is not None and not servicio.get("nombre"):
        servicio = None  # sin un nombre claro del catálogo: la versión genérica (sin eco)
    if servicio is None:
        lista = PRECIO_REFERENCIA_SIN_TEMA if (tiene_referencia(texto) or insiste) else PRECIO_SIN_SERVICIO
        respuesta = _variante(lista, sesion)
        if _en_flujo(sesion):
            return _con_retoma(sesion, respuesta.split(" ¿")[0])
        idea_primero._pendiente(sesion, "abierta", idea_primero.PREGUNTAS_ABIERTAS[0],
                                [idea_primero._op(idea_primero.ETIQUETA_LISTA, idea_primero.SENT_LISTA)], intentos=0)
        return _resp(respuesta, [idea_primero._op(idea_primero.ETIQUETA_LISTA, idea_primero.SENT_LISTA)])
    nombre = servicio["nombre"]  # del catálogo o del léxico (validado), sin asteriscos
    if insiste:
        respuesta = _variante(PRECIO_INSISTE, sesion).format(servicio=nombre)
    else:
        respuesta = _variante(PRECIO_PRIMERA, sesion).format(servicio=nombre)
    if _en_flujo(sesion) and not (nuevo and _menu_de_eleccion(sesion)):
        return _con_retoma(sesion, respuesta)
    # Nombró un trabajo estando en un menú: se ofrece cotizar ESO (sin
    # volver a mostrar el menú justo después de que contó qué quiere).
    if (sesion.pregunta_pendiente or {}).get("tipo") in ("abierta", "otra_cosa"):
        sesion.pregunta_pendiente = None
    # "Quiero cotizar" después también cotiza ESTO, con la medida que dio
    # (necesidad de la sesión, la misma que usa la ruta de siempre).
    _manager().recordar_necesidad(sesion, texto)
    medida = (sesion.necesidad or {}).get("medida") or {}
    if medida.get("tipo") == "area":
        oferta = (f"Ya tengo la medida que me diste ({medida['texto']}): toca *{ETIQUETA_COTIZAR_TEMA}* y dejo "
                  f"lista tu solicitud de {nombre}.")
    elif medida.get("tipo") in ("lado", "metros_sueltos"):
        oferta = (f"Una cosa: ¿esos {medida['valor']:g} metros son de ancho, de largo o el área total? Con eso "
                  f"dejo lista tu solicitud de {nombre}.")
    elif _medidas_anotadas(sesion):
        # G27 (B4): ya dio las medidas (por superficie): no se le vuelven a pedir.
        oferta = (f"Ya tengo tus medidas aproximadas ({_medidas_anotadas(sesion)}): toca *{ETIQUETA_COTIZAR_TEMA}* "
                  "y dejo lista tu solicitud.")
    else:
        oferta = PRECIO_OFERTA.format(dato=DATO_UTIL.get(servicio.get("unidad") or "otro", DATO_UTIL["otro"]),
                                      servicio=nombre)
    return _resp(f"{respuesta} {oferta}", [idea_primero._op(ETIQUETA_COTIZAR_TEMA, SENT_COTIZAR_TEMA)])


def _medidas_anotadas(sesion) -> str:
    """G27 (B4): las medidas de la ficha en palabras normalizadas ("" si no hay)."""
    from . import detalles_obra, medidas_obra
    detalles = detalles_obra.de_capa(getattr(sesion, "capa", None))
    if detalles.get("medidas"):
        return medidas_obra.frase(detalles["medidas"])
    if detalles.get("m2"):
        return f"unos {float(detalles['m2']):g} m²".replace(".", ",")
    return ""


def _responder_por_que(sesion, campo: str) -> dict:
    explicacion = EXPLICACIONES.get(campo) or EXPLICACIONES["datos"]
    pregunta, opciones, selector = _pregunta_a_retomar(sesion)
    if pregunta:
        return _resp(f"{explicacion}\n\n{pregunta}", opciones, selector)
    return _resp(f"{explicacion} {RETOMAR_SIN_PASO}")


def _servicio_de_la_pregunta(sesion, texto: str) -> Optional[dict]:
    """El nombrado en el texto; si no nombra ninguno ("¿y eso cuánto vale?",
    "¿cuánto sale?"), el tema actual."""
    nombrado = servicio_del_texto(texto)
    actual = servicio_actual(sesion)
    if nombrado and actual and not nombrado.get("clave"):
        # Un detalle del tema ("¿y en pvc?" después de "un techo"): se
        # combina con lo que ya se hablaba si así se reconoce el servicio.
        junto = servicio_del_texto(f"{actual['texto']} {nombrado['texto']}")
        if junto and junto.get("clave") and junto["clave"] in (nombrado.get("alcance") or []):
            return junto
    return nombrado or actual


def _de_la_solicitud(sesion, servicio: Optional[dict]) -> bool:
    """¿Pregunta por la solicitud que ya está armada? Esa la responde la ruta
    de siempre con los números aprobados del catálogo."""
    acumulados = sesion.servicios_acumulados or []
    if not acumulados:
        return False
    if servicio is None:
        return True
    nombres = {lexico.normalizar(s.get("nombre") or "") for s in acumulados}
    return lexico.normalizar(servicio.get("nombre") or "") in nombres


# ---------------------------------------------------------------------------
# Entrada (capa_intencion.atender, antes de idea_primero)
# ---------------------------------------------------------------------------
def atender_boton(sesion, valor: str) -> Optional[Callable]:
    if valor != SENT_COTIZAR_TEMA:
        return None
    from . import idea_primero
    servicio = servicio_actual(sesion)
    if not servicio:
        return lambda: idea_primero._pregunta_abierta(sesion)
    necesidad = sesion.necesidad or {}
    if necesidad:
        sesion.necesidad = {**necesidad, "usada": True}
    return lambda: idea_primero._idea(sesion, servicio["texto"])


TEMAS_COSTO_NO_OBRA = ("viaticos", "cobertura", "visita")


def _otro_tema_aprobado(texto: str) -> bool:
    """¿La base de conocimiento encuentra, con fuerza, un costo que no es el
    de la obra (viáticos, transporte, la visita, la cobertura)? "Mano de obra"
    o "materiales" siguen siendo precio de la obra."""
    from .conocimiento import buscar_conocimiento
    resultados = buscar_conocimiento(texto, k=1)
    return (bool(resultados) and resultados[0].fuerte
            and resultados[0].entrada.get("tema") in TEMAS_COSTO_NO_OBRA)


def atender(session, sesion, texto: str) -> Optional[tuple]:
    """(intención, manejador) o None. Orden: 2) datos estructurados, 3) sí/no
    contra la pregunta pendiente (los resuelve quien preguntó), 4) por qué
    se pide un dato y preguntas de precio."""
    if sesion.finalizada or not (texto or "").strip():
        return None
    from . import idea_primero
    from .rules import comprension_turno
    # 4) antes que 2) solo si es claramente una pregunta por un dato:
    # "¿para qué necesitan la dirección?" también pasaría como dirección.
    campo = campo_por_que(texto, campo_actual(sesion))
    if campo and (_es_interrogativa(texto) or _POR_QUE.match(_norm(texto))):
        logger.info("preguntas_turno por_que campo=%s", campo)
        return POR_QUE_DATO, lambda: _responder_por_que(sesion, campo)
    # 2) Datos estructurados: un correo o un celular válidos en su paso.
    campo_contacto = _campo_contacto(sesion)
    if campo_contacto and comprension_turno.pasa_validador(campo_contacto, texto):
        return None
    if idea_primero._solo_datos_de_contacto(texto):
        return None
    if sesion.en_arbol and sesion.arbol_paso == "area" and rv.interpretar_medidas(texto):
        return None  # la medida que se pedía ("20 metros, ¿cuánto sale?"): el paso la usa
    pendiente = sesion.pregunta_pendiente or {}
    if pendiente.get("tipo") == "elegir" and idea_primero._destino_escrito(pendiente, texto) is not None:
        # Responde la pregunta abierta ("en pvc de 2 por 1.5, ¿cuál es el
        # precio?"): primero se aplica la respuesta; el estimado sale de ahí.
        return None
    # 3) Sí / no: los resuelve la pregunta que estaba abierta.
    if si_o_no(texto) is not None:
        return None
    # 4) ¿Por qué me piden este dato?
    campo = campo_por_que(texto, campo_actual(sesion))
    if campo:
        logger.info("preguntas_turno por_que campo=%s", campo)
        return POR_QUE_DATO, lambda: _responder_por_que(sesion, campo)
    # 4) Precio.
    pregunta = es_pregunta_precio(texto)
    insiste = insiste_precio(texto)
    if not (pregunta or insiste):
        return None
    if not servicio_del_texto(texto) and _otro_tema_aprobado(texto):
        # "¿me cobran el transporte si es en una vereda?": no es el precio de
        # una obra sino los viáticos; lo responde lo aprobado (o el modelo).
        return None
    if sesion.en_resumen:
        return None  # el resumen ya muestra el estimado con los números aprobados
    anterior = (_contexto(sesion).get("ultima_peticion") or {}).get("intencion")
    servicio = _servicio_de_la_pregunta(sesion, texto)
    if _de_la_solicitud(sesion, servicio) and not servicio_del_texto(texto) and not tiene_referencia(texto):
        return None  # "¿cuánto me sale todo?": la ruta de siempre, con el estimado del sistema
    nombrado = servicio_del_texto(texto)
    repite = anterior in (PREGUNTA_PRECIO, INSISTE_PRECIO) and (
        nombrado is None or (servicio_actual(sesion) or {}).get("nombre") == nombrado["nombre"])
    # Insiste solo si ya se le respondió el precio ("necesito precio para
    # pintar una reja" de entrada es la primera pregunta).
    insistencia = bool(servicio) and anterior in (PREGUNTA_PRECIO, INSISTE_PRECIO) and (insiste or repite)
    intencion = INSISTE_PRECIO if insistencia else PREGUNTA_PRECIO
    logger.info("preguntas_turno precio intencion=%s con_servicio=%s", intencion, bool(servicio))
    return intencion, lambda: _responder_precio(sesion, texto, servicio, insistencia)
