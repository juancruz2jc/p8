# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/ayuda_turno.py
# -----------------------------------------------------------------------------
# Ayuda, recuperación, despedida y la oferta de una persona. Todo con reglas y
# textos fijos (el modelo no se llama aquí). Va en la capa de intención
# después de preguntas_turno.py y antes de idea_primero.py
# (docs/orden_decision_turno.md).
#   PERSONA COMO ÚLTIMO RECURSO (puede_ofrecer_persona / oferta_persona):
#     - Se ofrece SOLO si el cliente la pide (intencion_turno.pide_humano:
#       verbo de petición + asesor/persona/humano) o tras TURNOS_SIN_AVANCE
#       turnos escritos seguidos sin avance real (huella() no cambia: ni idea
#       ni dato nuevo). La molestia sola no ofrece persona: primero se ayuda.
#     - Máximo 1 oferta cada TURNOS_ENTRE_OFERTAS turnos y MAX_OFERTAS por
#       sesión. Si ya la pidió (capa["pidio_persona"]), no se vuelve a ofrecer.
#   SÍ / NO (registrar_si_no / valor_si_no): cuando el asistente hace una
#     pregunta con una opción de sí y otra de no, un "sí" o "no" corto del
#     siguiente turno se resuelve contra ESA pregunta (como si tocara el
#     botón), nunca contra el paso del flujo que hay debajo.
#   AYUDA (atender): meta-preguntas sobre las opciones o el proceso (A1),
#     "¿qué?"/"no entendí" (A2: más simple y luego un ejemplo), "no me
#     respondiste" (A3: retomar su última idea), despedida (A4) y confusión
#     (A6).
#   BOTONES DE MENÚS ANTERIORES escritos a mano (atender_boton_anterior, A6):
#     va DESPUÉS de idea_primero (si el léxico entiende la etiqueta, manda el
#     léxico). "Agregar otro servicio" e "Ir a la cotización" se hacen si aún
#     se puede; los demás reciben una frase amable y el paso actual.
#   Explicaciones por
#     paso en EXPLICACION_PASO (para los datos: EXPLICACION_DATO).
# Textos con variantes (tuplas): nunca el mismo dos turnos seguidos.
# Dic-2026: la despedida (responder_despedida) ya NO borra la pregunta
#   pendiente: «cuando vuelvas, seguimos donde íbamos».
# G26 (dic-2026): con el trabajo anotado, la oferta de persona usa
#   OFERTA_PERSONA_CON_FICHA (no vuelve a pedir el trabajo).
# Probar: python manage.py test apps.chatbot.test_ayuda_turno
# N45 (4b): «Mira este ejemplo:» solo si el paso tiene un ejemplo concreto.
# =============================================================================
"""
ayuda_turno.py
==============
Ayuda, recuperación, despedida y la persona como último recurso.
"""

import json
import logging
import re
from typing import Callable, Optional

from . import lexico
from .rules import intencion_turno as it

logger = logging.getLogger(__name__)

TURNOS_SIN_AVANCE = 3
TURNOS_ENTRE_OFERTAS = 8
MAX_OFERTAS = 2
MAX_PREVIAS = 12

# ---------------------------------------------------------------------------
# Textos fijos (variantes)
# ---------------------------------------------------------------------------
OFERTA_PERSONA = (
    "Probemos de otra forma: cuéntame en una frase qué quieres hacer y dónde, por ejemplo «cambiar el piso de "
    "la cocina», y yo lo ubico. ¿O prefieres que una persona del equipo te contacte?",
    "Busquemos otro camino: dime qué parte de tu casa o negocio quieres intervenir y qué te gustaría cambiar. "
    "¿O te queda más cómodo que una persona del equipo te contacte?",
    "Para avanzar más rápido, escríbeme el trabajo con tus palabras, como «pintar dos habitaciones», y lo armo "
    "por ti. ¿O prefieres que una persona del equipo te contacte?",
)
# G26 (Parte 1b): con el trabajo ya anotado la oferta no lo vuelve a pedir.
OFERTA_PERSONA_CON_FICHA = (
    "Si se te complica por aquí, una persona del equipo puede revisar lo que tengo anotado y llamarte. ¿Te "
    "parece que te contacten?",
    "Para no darte vueltas, una persona del equipo puede seguir con lo que ya anotamos. ¿Prefieres que te "
    "contacten?",
)
OFERTA_PERSONA_DATO = (
    "Vamos un dato a la vez; si alguno no lo sabes, dímelo y lo resolvemos en la visita. ¿O prefieres que una "
    "persona del equipo te contacte?",
    "Si este dato se te complica, escríbelo como lo dirías normalmente y yo lo acomodo. ¿O te queda más "
    "cómodo que una persona del equipo te contacte?",
)
VISITA = ("La visita técnica es cuando alguien del equipo va al lugar de la obra, toma medidas y revisa cómo "
          "está para darte el precio exacto. En Popayán y sus alrededores es gratuita.")
REFORMULA_PREFIJO = ("Te lo digo más sencillo: ", "En pocas palabras: ")
EJEMPLO_PREFIJO = ("Mira este ejemplo: ", "Te pongo un ejemplo: ")
# «No me respondiste» / «ya te dije» (parte 4): sin eco de la ficha («Lo que
# me pediste es…»); una disculpa + la pregunta del paso en una frase.
RETOMA_DISCULPA = ("Tienes razón, perdona.", "Perdona, tienes razón.")
LARGO_IDEA = 90
PIDE_REPETIR = (
    "Tienes razón, perdona. Para no enredarnos, ¿me repites en una frase qué necesitas? Por ejemplo, «cambiar el "
    "piso de la sala» o «arreglar una gotera del techo».",
    "Perdona, quiero responderte bien. ¿Me escribes en una frase qué trabajo quieres hacer? Por ejemplo, «pintar "
    "la fachada».",
)
COTIZAR_IDEA = "¿Lo dejamos listo para cotizar?"
DESPEDIDAS = (
    "¡Con gusto! Gracias por escribirnos. Lo que me contaste queda guardado: cuando quieras, me escribes y "
    "seguimos donde íbamos.",
    "¡Hasta pronto! Aquí queda todo como lo dejaste; si vuelves a escribir, retomamos justo donde quedamos.",
)
BOTON_ANTERIOR = (
    "Esa opción era de un paso anterior y ya quedó atrás. Ahora vamos aquí: ",
    "Ese botón era de antes y ya lo tengo en cuenta. Seguimos en este punto: ",
)
AYUDA_PREFIJO = ("Con gusto te explico. ", "Claro, te cuento. ")
MOLESTIA_MENUS = (
    "Perdona lo de las opciones. No tienes que usarlas: puedes escribirme con tus palabras, por ejemplo «quiero "
    "cambiar el piso de la cocina», y yo lo ubico.",
    "Tienes razón con las opciones. Escríbeme directamente lo que necesitas, por ejemplo «arreglar la humedad "
    "de una pared», y lo armo por ti.",
)
MOLESTIA_FUERTE = (
    "Lamento que esto se haya enredado; vamos directo al grano.",
    "Te pido disculpas por la vuelta; arreglemos esto rápido.",
)

# Explicación simple (A2, primera vez) y ejemplo (A2, segunda vez) por paso. A1
# usa las dos.
EXPLICACION_PASO = {
    "inicio": ("Aquí me cuentas qué trabajo quieres hacer en tu casa o negocio y yo armo tu solicitud.",
               "escríbeme «quiero cambiar el piso de la sala» o «pintar la fachada»."),
    "menu": ("Las opciones son los tipos de trabajo que hacemos: toca el que más se parezca a lo que necesitas, "
             "o escríbemelo con tus palabras.",
             "si quieres cambiar la cerámica del baño, puedes escribir «cambiar la cerámica del baño»."),
    "confirmar": ("Te pregunto si entendí bien tu trabajo: si es eso, responde «sí»; si no, cuéntamelo de otra "
                  "forma.",
                  "si te propuse el servicio correcto, escribe «sí»; si no, «no, es otra cosa»."),
    "elegir": ("Tu trabajo se puede hacer de varias formas: toca la que más se parezca a la tuya. Si ninguna es, "
               "toca «Otra cosa».",
               "para un cielo raso puedes elegir si lo quieres en drywall o en PVC."),
    "especial": ("Ese trabajo no tiene un precio fijo en nuestra lista; te pregunto si lo agrego a tu solicitud "
                 "para que lo revisen en la visita.",
                 "si quieres que lo incluyamos, responde «sí»."),
    "paquete": ("Te pregunto si quieres cotizar el paquete completo o solo una parte.",
                "puedes escribir «el paquete completo» o «solo el enchape»."),
    "medidas": ("Necesito el tamaño aproximado del espacio para el estimado; si no lo sabes, lo medimos en la "
                "visita.",
                "escribe «3 por 4 metros» o «unos 12 metros cuadrados»; si no lo sabes, «no sé»."),
    "materiales": ("Te pregunto si los materiales los pones tú o si los incluimos en la cotización.",
                   "puedes escribir «solo la mano de obra» o «con materiales»."),
    "mas_info": ("Ese servicio ya quedó en tu solicitud. Puedes pedir más información sobre él o seguir con la "
                 "cotización.",
                 "si ya lo tienes claro, toca «Seguir con la cotización»."),
    "agregar": ("Ya tengo tu trabajo anotado. «Agregar otro servicio» es para cotizar algo más; «Ir a la "
                "cotización» sigue con tus datos para agendar la visita técnica.",
                "si no necesitas nada más, toca «Ir a la cotización»."),
    "autorizacion": ("Necesito tu permiso solo para guardar tus datos y que el equipo te contacte.",
                     "si estás de acuerdo, toca «Acepto»."),
    "resumen": ("Es el resumen de tu solicitud: revisa que todo esté bien antes de enviarla.",
                "si todo está bien, confírmalo; si un dato está mal, dime cuál y lo corregimos."),
    "tras_solicitud": ("Tu solicitud ya quedó registrada; el equipo te contacta para agendar la visita técnica.",
                       "si tienes otra duda sobre tu solicitud, escríbemela."),
}
EXPLICACION_DATO = {
    "ubicacion": ("Necesito ubicar la obra en el mapa para que el equipo llegue a la visita.",
                  "toca «Usar mi ubicación»; si no puedes, toca «No puedo usar el mapa» y la escribimos."),
    "ubicacion_municipio": ("Te pregunto en qué ciudad o municipio queda la obra.",
                            "escribe «Popayán» o «Timbío»."),
    "ubicacion_zona": ("Te pregunto si la obra queda en la ciudad (zona urbana) o en el campo (zona rural).",
                       "escribe «urbana» o «rural»."),
    "direccion": ("Necesito la dirección de la obra para llegar el día de la visita.",
                  "escribe «Carrera 9 # 4-35, barrio Valencia»."),
    "referencia": ("Una referencia nos ayuda a encontrar el lugar el día de la visita.",
                   "escribe «frente al parque principal» o «casa de rejas verdes»."),
    "area_m2": ("Necesito el tamaño aproximado para el estimado; si no lo sabes, lo medimos en la visita.",
                "escribe «3 por 4 metros»; si no lo sabes, «no sé»."),
    "plazo_dias": ("Te pregunto para cuándo necesitas el trabajo, para organizar la visita y la obra.",
                   "escribe «en un mes» o «no tengo afán»."),
    "observaciones": ("Aquí puedes contar detalles de tu proyecto que quieras que el equipo sepa.",
                      "escribe «el piso actual está levantado» o «no tengo más detalles»."),
    "nombre": ("Te pido tu nombre para saber con quién hablamos.", "escribe «Ana Torres»."),
    "celular": ("Te pido tu celular para contactarte y coordinar la visita.", "escribe «3101234567»."),
    "email": ("Te pido tu correo para enviarte el agendamiento de la visita y la cotización.",
              "escribe «ana@gmail.com»."),
    "perfil_cliente": ("Te pregunto si la obra es para tu casa, un negocio o una empresa.",
                       "escribe «para mi casa»."),
    "horario_visita": ("Te pregunto qué horario te sirve para la visita técnica.",
                       "toca el horario que mejor te quede."),
}

# ---------------------------------------------------------------------------
# Vocabulario (español general de Colombia)
# ---------------------------------------------------------------------------
_SOBRE_OPCIONES = re.compile(
    r"\b((para|pa) que (son|sirven|es|me sirven) (esas|estas|las|esos|estos|los|tantas)? ?(opciones|botones)|"
    r"no entiendo (las|esas|estas|los|esos|estos) (opciones|botones)|"
    r"que (son|significan|quieren decir) (esas|estas|las|esos|estos|los) (opciones|botones)|"
    r"(cual|que) (opcion|boton) (elijo|escojo|toco|marco|debo)|que hago con (las|esas|estas) opciones|"
    r"por que me (muestras|das|pones|vuelves a mostrar|sigues mostrando|sacas) (otra vez )?(todas )?"
    r"(esas|estas|las|tantas) (opciones|botones))\b")
_SOBRE_PROCESO = re.compile(
    r"\b(que (debo|tengo que|toca) (hacer|responder|escribir|poner|elegir|escoger)|que hago( ahora| aqui)?$|"
    r"como (funciona|es) (esto|el proceso|esta vaina)|que sigue|como sigo|cual es el (siguiente )?paso|"
    r"que me (estas|esta) (preguntando|pidiendo)|no se que (hacer|responder|elegir|escoger|poner|escribir)|"
    r"como (le )?hago|que se supone que (hago|debo))\b")
_SOBRE_VISITA = re.compile(
    r"\b((cual|que|de que|cuales) visitas?|que es (la|una|esa) visita( tecnica)?|la visita (de que|para que|"
    r"que es)|como es (la|esa) visita|en que consiste la visita)\b")
_CONFUSION = re.compile(
    r"\b((estoy|me siento|me tienes|ando|quede|me quede|sigo)( un poco| algo| muy| medio| bastante| como| re)? "
    r"(confundid\w|confus\w|perdid\w|enredad\w|desubicad\w|despistad\w)|"
    r"me (confundi|perdi|enrede|confundiste|enredaste|perdiste)|"
    r"no entiendo (nada|esto|que pasa|que es esto|el proceso|como funciona))\b")
_NO_ENTENDI = re.compile(
    r"^(y )?(que|q|ques|ah|eh|mande|como|como asi|como dice|como dijiste|que dijiste|perdon|perdona|disculpa|"
    r"no entendi|no te entendi|no entiendo|no te entiendo|no comprendo|no capte|no le entendi|"
    r"explicame( mejor| otra vez)?|repite|repitelo|repitemelo|otra vez|que significa( eso)?|"
    r"que quiere decir( eso)?|no se que es eso)( por favor| porfa)?$")
_NO_RESPONDE = re.compile(
    r"\b(no me (has |haz )?(respondido|respondiste|contestaste|contestado|respondes|contestas|responde|contesta|"
    r"estas respondiendo|esta respondiendo|estas contestando|dijiste)|sigues sin (responder|contestar)\w*|"
    r"no respondiste|no contestaste|no (me )?(respondes|contestas) (a )?lo que|"
    r"no es lo que (te )?(pregunte|pedi|dije|necesito)|eso no (es|fue) lo que (te )?(pregunte|pedi|dije)|"
    r"ya te (lo )?dije|te (pregunte|pedi) (otra cosa|algo)|no me (estas )?(paras bolas|pones atencion))\b")
# Lo que queda después de la queja ("ya te dije que quiero ..." -> "quiero ...").
_QUEJA_INICIAL = re.compile(
    r"^(pero |y |es que |oye |oiga )*(ya te (lo )?dije( que| eso)?|te (dije|pedi|pregunte)( que)?|"
    r"no me (respondiste|has respondido|contestaste|respondes)( (a )?lo que (te )?(dije|pedi|pregunte))?( que)?|"
    r"sigues sin responder(me)?|no es lo que (te )?(pedi|dije))[\s,.:]*")
_DESPEDIDA = re.compile(
    r"^((ok|listo|bueno|vale|bien|no)[, ]+)?((muchas |mil )?gracias[, ]+)?"
    r"(adios|chao|chau|bye|hasta luego|hasta pronto|hasta manana|nos vemos|me voy|"
    r"(quiero |voy a |vamos a )?(finalizar|terminar|cerrar|salir|dejarlo)( esto| el chat| la conversacion| aqui| aca"
    r"| por ahora| por hoy)*|ya no (quiero|necesito)( nada)?( mas)?|eso es todo|eso seria todo|"
    r"ya no|por ahora no( gracias)?|ya termine)( gracias| muchas gracias)?$")
_SI_LABEL = re.compile(r"^(si|acepto|confirmar|correcto|claro|agregarlo|es correcto|que una persona me contacte)\b")
_NO_LABEL = re.compile(r"^(no(?! se\b)|seguir aqui)\b")
_AGREGAR_OTRO = re.compile(r"^(agregar|anadir|sumar) (otro|otra|un|mas) (servicio|trabajo)")
_IR_COTIZACION = re.compile(r"^(ir|vamos|pasar) a la cotizacion")
_GENERICA = re.compile(r"^(si|no|volver|otra cosa|ver mas|no se|seguir aqui|seguimos|listo)\b")


def _norm(texto: str) -> str:
    return it.limpiar(texto or "")


def _variante(lista: tuple, sesion, desfase: int = 0) -> str:
    from . import idea_primero
    return idea_primero._variante(lista, sesion, desfase)


def es_despedida(texto: str) -> bool:
    """"adiós", "gracias, ya no", "quiero finalizar"... (no "gracias" solo)."""
    n = _norm(texto)
    return bool(n) and len(n.split()) <= 8 and bool(_DESPEDIDA.match(n))


def es_meta_pregunta(texto: str) -> Optional[str]:
    """"opciones", "proceso", "visita" o None."""
    n = _norm(texto)
    if not n or len(n.split()) > 16:
        return None
    if _SOBRE_VISITA.search(n) and len(n.split()) <= 8:
        return "visita"
    if _SOBRE_OPCIONES.search(n):
        return "opciones"
    if _SOBRE_PROCESO.search(n):
        return "proceso"
    return None


def es_confusion(texto: str) -> bool:
    return bool(_CONFUSION.search(_norm(texto)))


def no_entendio(texto: str) -> bool:
    """"¿qué?", "¿cómo así?", "no entendí" (respuesta corta, sin más contenido)."""
    n = _norm(texto)
    if not n or len(n.split()) > 6:
        return False
    from .conocimiento import corregir_tipeo
    return bool(_NO_ENTENDI.match(n) or _NO_ENTENDI.match(corregir_tipeo(n)))  # "otra vex"


def reclama_respuesta(texto: str) -> bool:
    """"No me respondiste", "sigues sin responderme", "ya te dije"... y la
    queja "¿para qué sirves si me vas a mandar con una persona?" (P4)."""
    n = _norm(texto)
    return bool(_NO_RESPONDE.search(n) or it.QUEJA_CON_PERSONA_REGEX.search(n)) and not it.pide_humano(texto)


def resto_tras_queja(texto: str) -> str:
    """"ya te dije que quiero pintar la sala" -> "quiero pintar la sala"
    (con las tildes y mayúsculas que escribió el cliente)."""
    m = _QUEJA_INICIAL.match(_norm(texto))
    if not m or not m.group(0).strip():
        return (texto or "").strip()
    quitar = len(m.group(0).split())
    palabras = [p for p in re.split(r"\s+", (texto or "").strip()) if re.search(r"\w", p)]
    return " ".join(palabras[quitar:]).strip(" ,.;:")


# ---------------------------------------------------------------------------
# Persona como último recurso
# ---------------------------------------------------------------------------
def huella(sesion) -> str:
    """Lo capturado hasta ahora (ideas y datos). Si no cambia en un turno, ese
    turno no tuvo avance real. Moverse por los menús no cuenta, ni el tema
    de conversación (se deduce del texto y se guarda al final del turno)."""
    from . import idea_primero
    datos = {k: v for k, v in (sesion.datos or {}).items() if v not in (None, "", [], {})}
    partes = {
        "servicios": [s.get("nombre") for s in sesion.servicios_acumulados or []],
        "datos": sorted((k, str(v)[:60]) for k, v in datos.items()),
        # Solo lo que de verdad cuenta un trabajo ("pues eso mismo" no).
        "idea_texto": [t for t in getattr(sesion, "idea_texto", None) or [] if idea_primero.describe_trabajo(t)],
        "necesidad": (sesion.necesidad or {}).get("texto"),
        "resultado": (sesion.arbol_resultado or {}).get("nombre"),
        "idea": [(sesion.idea or {}).get(k) for k in ("servicios", "nombre", "area")],
        "finalizada": bool(sesion.finalizada),
    }
    return json.dumps(partes, sort_keys=True, ensure_ascii=False, default=str)


def puede_ofrecer_persona(sesion, capa: dict) -> bool:
    """P2 y P3: nunca si ya la pidió; máximo 1 cada 8 turnos y 2 por sesión."""
    if capa.get("pidio_persona") or sesion.finalizada:
        return False
    ofertas = [int(t) for t in capa.get("persona_ofertas") or []]
    if len(ofertas) >= MAX_OFERTAS:
        return False
    return not ofertas or sesion.contador_turnos - ofertas[-1] >= TURNOS_ENTRE_OFERTAS


def contar_avance(sesion, capa: dict, libre: bool, neutral: bool) -> int:
    """Turnos escritos seguidos sin avance real (P1 b). Un turno con avance
    vuelve a cero; un clic o una pregunta respondida no suman ni restan."""
    actual = huella(sesion)
    avance = dict(capa.get("avance") or {})
    if avance.get("huella") != actual:
        avance = {"huella": actual, "sin": 0}
    elif libre and not neutral:
        avance["sin"] = int(avance.get("sin") or 0) + 1
    capa["avance"] = avance
    return int(avance.get("sin") or 0)


def oferta_persona(sesion, capa: dict, resultado: dict) -> dict:
    """Agrega la oferta (texto constructivo + botones) a la respuesta del turno."""
    from . import capa_intencion as ci
    from . import siguiente_pregunta
    if sesion.en_contacto:
        lista = OFERTA_PERSONA_DATO
    elif siguiente_pregunta.trabajo_anotado(sesion, capa):
        lista = OFERTA_PERSONA_CON_FICHA
    else:
        lista = OFERTA_PERSONA
    texto = _variante(lista, sesion, desfase=len(capa.get("persona_ofertas") or []))
    capa["persona_ofertas"] = list(capa.get("persona_ofertas") or []) + [sesion.contador_turnos]
    capa["avance"] = {**(capa.get("avance") or {}), "sin": 0}
    opciones = [o for o in resultado.get("options") or []
                if o.get("value") not in (ci.SENTINEL_CAPA_PERSONA, ci.SENTINEL_CAPA_SEGUIR)]
    opciones += [ci._opcion_persona(), {"label": ci.ETIQUETA_SEGUIR_AQUI, "value": ci.SENTINEL_CAPA_SEGUIR}]
    respuesta = (resultado.get("reply") or "").strip()
    logger.info("ayuda_turno oferta_persona turno=%s ofertas=%s", sesion.contador_turnos,
                len(capa["persona_ofertas"]))
    return {**resultado, "reply": (respuesta + "\n\n" + texto) if respuesta else texto, "options": opciones}


# ---------------------------------------------------------------------------
# Sí / no contra la última pregunta del asistente
# ---------------------------------------------------------------------------
def registrar_si_no(capa: dict, reply: str, opciones: Optional[list], turno: int) -> None:
    """Si la respuesta pregunta algo con una opción de sí y otra de no, se
    guarda para resolver un "sí" o "no" corto del turno siguiente."""
    from . import capa_intencion as ci
    capa.pop("pregunta_si_no", None)
    if "?" not in (reply or "") or not opciones:
        return
    valores = [o.get("value") for o in opciones]
    preguntas = re.findall(r"¿[^?]*\?", reply or "")
    if (ci.SENTINEL_CAPA_PERSONA in valores and ci.SENTINEL_CAPA_SEGUIR in valores and preguntas
            and "persona" in preguntas[-1].lower()):
        # La última pregunta es la de la persona (aunque debajo haya otro
        # paso con sus botones, como la autorización de datos).
        capa["pregunta_si_no"] = {"si": ci.SENTINEL_CAPA_PERSONA, "no": ci.SENTINEL_CAPA_SEGUIR, "turno": turno}
        return
    si, no, volver = [], [], None
    for o in opciones:
        valor, etiqueta = o.get("value"), _norm(o.get("label") or "")
        if valor == ci.SENTINEL_CAPA_PERSONA or _SI_LABEL.match(etiqueta):
            si.append(valor)
        elif valor == ci.SENTINEL_CAPA_SEGUIR or _NO_LABEL.match(etiqueta):
            no.append(valor)
        elif str(valor or "").startswith("__volver") or etiqueta == "volver":
            volver = valor
    if len(si) == 1 and len(no) <= 1 and (no or volver):
        capa["pregunta_si_no"] = {"si": si[0], "no": no[0] if no else volver, "turno": turno}


def valor_si_no(sesion, capa: dict, texto: str) -> Optional[str]:
    """El valor del botón que corresponde a un "sí"/"no" corto, o None."""
    from . import preguntas_turno
    pregunta = capa.get("pregunta_si_no") or {}
    if not pregunta or sesion.pregunta_pendiente or int(pregunta.get("turno", -1)) != sesion.contador_turnos:
        return None
    respuesta = preguntas_turno.si_o_no(texto)
    return pregunta.get(respuesta) if respuesta else None


def recordar_opciones(capa: dict, opciones: Optional[list]) -> None:
    """Opciones a la vista y las de turnos anteriores (para A6)."""
    actuales = [{"label": o.get("label"), "value": o.get("value")} for o in opciones or [] if o.get("label")]
    previas = [o for o in capa.get("previas") or [] if o.get("label")]
    for o in capa.get("mostradas") or []:
        if o not in previas:
            previas.append(o)
    capa["previas"] = previas[-MAX_PREVIAS:]
    capa["mostradas"] = actuales


# ---------------------------------------------------------------------------
# Dónde vamos (para explicar)
# ---------------------------------------------------------------------------
def tipo_paso(sesion) -> str:
    from .rules import conversation_manager as cmod
    if sesion.finalizada:
        return "tras_solicitud"
    if sesion.en_contacto:
        if sesion.en_resumen:
            return "resumen"
        from . import preguntas_turno
        campo = preguntas_turno._campo_contacto(sesion)
        return f"dato:{campo}" if campo else "resumen"
    pendiente = (sesion.pregunta_pendiente or {}).get("tipo")
    if pendiente in ("confirmar", "elegir"):
        return pendiente
    if pendiente == "especial_detalle":
        return "medidas"
    if pendiente in ("abierta", "otra_cosa"):
        return "inicio"
    if not sesion.en_arbol:
        return "inicio"
    etapa = (sesion.idea or {}).get("etapa")
    por_etapa = {"confirmar": "confirmar", "elegir": "elegir", "personalizado": "especial", "paquete": "paquete",
                 "paquete_parte": "paquete", "area": "medidas", "esperando": "inicio"}
    if etapa in por_etapa:
        return por_etapa[etapa]
    paso = sesion.arbol_paso
    if paso == "autorizacion_datos":
        return "autorizacion"
    if paso == "agregar_servicio":
        return "agregar"
    if paso == "area":
        return "medidas"
    if paso == "preferencia_precio":
        return "materiales"
    if paso == "mas_info":
        return "mas_info"
    if paso in cmod.PASOS_MENU_ARBOL:
        return "menu"
    return "menu"


def explicacion(sesion) -> tuple:
    """(explicación simple, ejemplo) del paso en que va."""
    paso = tipo_paso(sesion)
    if paso.startswith("dato:"):
        campo = paso.split(":", 1)[1]
        return EXPLICACION_DATO.get(campo) or EXPLICACION_PASO["resumen"]
    return EXPLICACION_PASO.get(paso) or EXPLICACION_PASO["inicio"]


# ---------------------------------------------------------------------------
# Respuestas
# ---------------------------------------------------------------------------
def _retomar(sesion, prefijo: str, extra: Optional[list] = None) -> dict:
    """prefijo + la pregunta del paso (con sus opciones)."""
    from . import capa_intencion as ci, preguntas_turno
    pregunta, opciones, selector = preguntas_turno._pregunta_a_retomar(sesion)
    if pregunta:
        return ci._resp(prefijo.rstrip() + "\n\n" + pregunta, (opciones or []) + (extra or []), selector)
    return ci._resp(prefijo.strip(), extra or None, estado="ai")


def _registrar_molestia(sesion, capa: dict, nivel: int, motivo: str) -> None:
    """P5: la molestia se registra aunque no se ofrezca una persona."""
    previa = capa.get("frustracion") or {}
    capa["frustracion"] = {"nivel": max(nivel, int(previa.get("nivel") or 0)), "motivo": motivo,
                           "turno": sesion.contador_turnos, "veces": int(previa.get("veces") or 0) + 1}
    sesion.capa = capa


def responder_meta(sesion, tipo: str) -> dict:
    """A1: explicación fija del paso (1-2 frases) con un ejemplo, en máximo
    45 palabras. Si esa explicación se acaba de dar, solo el ejemplo. En la
    autorización, el permiso en una frase (sin «Por ejemplo, toca Acepto»)."""
    from . import meta_intencion
    if tipo == "visita":
        return _corto(sesion, VISITA, persona=False, con_paso=False)
    simple, ejemplo = explicacion(sesion)
    if tipo_paso(sesion) == "autorizacion":
        return _corto(sesion, _variante(AYUDA_PREFIJO, sesion).strip(), persona=False)
    if simple in ((sesion.capa or {}).get("ultima") or "") and (ejemplo or "").strip():
        # N45 (4b): «Mira este ejemplo:» solo con un ejemplo concreto.
        frase = _variante(EJEMPLO_PREFIJO, sesion) + ejemplo[:1].upper() + ejemplo[1:]
    else:
        frase = f"{_variante(AYUDA_PREFIJO, sesion)}{simple} Por ejemplo, {ejemplo}"
    if meta_intencion.palabras(frase) > meta_intencion.MAX_PALABRAS:
        return _corto(sesion, _variante(AYUDA_PREFIJO, sesion).strip(), persona=False)
    return _corto(sesion, frase, persona=False, con_paso=False)


def responder_no_entendi(sesion, capa: dict) -> dict:
    """A2: la primera vez, más simple; si vuelve a no entender, un ejemplo
    (meta_intencion.explicar, máximo 45 palabras)."""
    from . import meta_intencion
    return meta_intencion.responder(sesion, capa, meta_intencion.NO_ENTIENDO)


def _corta(texto: str) -> str:
    """La idea en segunda persona; si es larga, lo que se entendió de ella
    ("una casa de dos pisos..., y quieres cotizar los interiores."), marcado
    con RESUMEN al inicio."""
    from . import idea_primero
    from .rules.reconocimiento import extraer_espacio, frase_reconocimiento
    if len(texto) > LARGO_IDEA:
        resumen = frase_reconocimiento(texto, extraer_espacio(texto))
        if resumen:
            resumen = re.sub(r"^(Entiendo|Entendido|Listo)[,.:]\s*", "", resumen.strip())
            return RESUMEN + resumen[:1].upper() + resumen[1:]
    return texto  # texto interno (contexto), nunca se muestra (Parte 1)


# Marca interna (no se muestra): la idea viene resumida.
RESUMEN = "§"


def _idea_registrada(sesion) -> Optional[tuple]:
    """(texto de la idea en segunda persona, ¿ya está en la solicitud?)."""
    from . import idea_primero, preguntas_turno
    contexto = (sesion.capa or {}).get("contexto") or {}
    ultima = (contexto.get("ultima_idea") or {}).get("texto")
    textos = list(getattr(sesion, "idea_texto", None) or [])
    servicio = preguntas_turno.servicio_actual(sesion) or {}
    en_solicitud = bool(sesion.servicios_acumulados or textos)
    if ultima:
        return _corta(ultima), en_solicitud
    if textos:
        return _corta(textos[-1]), True
    if servicio.get("texto"):
        return servicio["texto"], en_solicitud
    nombres = [s.get("nombre") for s in sesion.servicios_acumulados or [] if s.get("nombre")]
    if nombres:
        return f"cotizar {nombres[-1][:1].lower() + nombres[-1][1:]}", True
    return None


def responder_reclamo(session, sesion, capa: dict, texto: str, opciones: Optional[list]) -> Optional[Callable]:
    """A3: "no me respondiste". Si el mensaje trae un trabajo nuevo, se atiende
    ese trabajo; si no, se retoma la última idea o se pide en una frase."""
    from . import capa_intencion as ci, idea_primero, preguntas_turno
    _registrar_molestia(sesion, capa, 2, "no_responde_lo_pedido")
    resto = resto_tras_queja(texto)
    idea = _idea_registrada(sesion)
    if resto and idea_primero.describe_trabajo(resto):
        nuevo = lexico.normalizar(resto)
        ya = idea and any(lexico.normalizar(p) in nuevo or nuevo in lexico.normalizar(p)
                          for p in list(getattr(sesion, "idea_texto", None) or []) if p)
        if not ya:
            manejador = idea_primero.atender(session, sesion, resto, opciones)
            if manejador is not None:
                def con_disculpa():
                    r = manejador()
                    r["respuesta"] = "Tienes razón, perdona. " + (r.get("respuesta") or "")
                    return r
                return con_disculpa
    if idea is None:
        return lambda: ci._resp(_variante(PIDE_REPETIR, sesion), None, estado="arbol" if sesion.en_arbol else "ai")
    texto_idea, _ = idea

    def retomar():
        pregunta, _, _ = preguntas_turno._pregunta_a_retomar(sesion)
        if pregunta:
            return _corto(sesion, _variante(RETOMA_DISCULPA, sesion))
        extra = [{"label": preguntas_turno.ETIQUETA_COTIZAR_TEMA, "value": preguntas_turno.SENT_COTIZAR_TEMA}]
        if not preguntas_turno.servicio_actual(sesion) and not texto_idea.startswith(RESUMEN):
            preguntas_turno._guardar_contexto(sesion, servicio_actual={
                "nombre": None, "texto": texto_idea, "clave": None, "unidad": "otro"})
        return ci._resp(f"{_variante(RETOMA_DISCULPA, sesion)} {COTIZAR_IDEA}", extra,
                        estado="arbol" if sesion.en_arbol else "ai")
    return retomar


def _corto(sesion, frase: str, persona: bool = True, con_paso: bool = True) -> dict:
    """Frase + la pregunta del paso en una frase + botones del paso (y de
    persona si `persona` o si el paso no tiene botones). Parte 3: sin texto
    legal ni la pregunta completa del paso, máximo 45 palabras."""
    from . import capa_intencion as ci, meta_intencion
    opciones, selector = meta_intencion.opciones_paso(sesion)
    texto = f"{frase} {meta_intencion.reformulacion(sesion)}" if con_paso else frase
    if meta_intencion.palabras(texto) > meta_intencion.MAX_PALABRAS:
        texto = f"{frase} {meta_intencion.SIN_PASO}"
    estado = "contacto" if sesion.en_contacto else ("arbol" if sesion.en_arbol else "ai")
    botones = meta_intencion.con_salida(opciones, capa=sesion.capa, persona=persona)
    return ci._resp(texto, botones, selector, estado=estado)


def responder_despedida(sesion) -> dict:
    """A4: cordial, deja la puerta abierta; sin menú ni oferta de persona."""
    from . import capa_intencion as ci
    # La pregunta pendiente queda (dic-2026): «cuando vuelvas, seguimos donde
    # íbamos»; los botones no se muestran en la despedida (sin menú).
    estado = "contacto" if sesion.en_contacto else ("arbol" if sesion.en_arbol else "ai")
    if getattr(sesion, "finalizada", False):
        # N44 (11b): enviada la solicitud, nunca «queda guardado; seguimos donde íbamos».
        from . import conductor
        return ci._resp(conductor.despedida_enviada(sesion), None, estado=estado)
    return ci._resp(_variante(DESPEDIDAS, sesion), None, estado=estado)


def responder_molestia(sesion, capa: dict, nivel: int, motivo: str) -> dict:
    """Molestia sin pedir persona: primero se ayuda (explica, da un ejemplo o
    retoma lo que pidió). La oferta de persona la decide _despues (P1 b)."""
    from . import capa_intencion as ci
    _registrar_molestia(sesion, capa, nivel, motivo)
    empatia = ci.EMPATIA.get(nivel, ci.EMPATIA[1])
    frase = empatia[(capa["frustracion"]["veces"] - 1) % len(empatia)]
    if sesion.en_contacto:
        return _corto(sesion, frase)
    if motivo == "menus_repetidos":
        # Sin pegarle el paso completo (máximo 45 palabras): la frase ya
        # invita a escribir con sus palabras; los botones siguen a la vista.
        return _corto(sesion, _variante(MOLESTIA_MENUS, sesion), con_paso=False)
    if motivo == "molestia_fuerte":
        if _idea_registrada(sesion):
            return _corto(sesion, _variante(MOLESTIA_FUERTE, sesion))
        # Una sola disculpa (MOLESTIA_FUERTE ya la trae) y la salida a una
        # persona (parte 3: queja fuerte = botón «Prefiero hablar con una persona»).
        from . import meta_intencion
        pide = re.sub(r"^(Tienes razón, perdona\.|Perdona, [^.?]*\.)\s*", "", _variante(PIDE_REPETIR, sesion))
        return ci._resp(f"{_variante(MOLESTIA_FUERTE, sesion)} {pide}", meta_intencion.con_salida(None, capa=capa),
                        estado="arbol" if sesion.en_arbol else "ai")
    return _corto(sesion, frase)


def _boton_anterior(sesion, capa: dict, texto: str) -> Optional[dict]:
    """A6: la etiqueta de un botón de un paso anterior, escrita a mano."""
    n = _norm(texto)
    if not n:
        return None
    if any(_norm(o.get("label") or "") == n for o in capa.get("mostradas") or []):
        return None  # está a la vista: lo resuelve el flujo
    if len(n.split()) < 2 or _GENERICA.match(n):
        return None  # "No", "Volver", "Otra cosa": no se sabe de qué paso eran
    previa = next((o for o in reversed(capa.get("previas") or []) if _norm(o.get("label") or "") == n), None)
    return previa


def _desde_agregar(sesion, sentinel: str) -> Optional[dict]:
    """"Agregar otro servicio" / "Ir a la cotización" escritos después: si
    todavía se puede (hay servicios y no está en la toma de datos), se hace."""
    from . import capa_intencion as ci
    if not sesion.servicios_acumulados or sesion.en_contacto or sesion.finalizada:
        return None
    cm = ci._manager()
    sesion.idea = None
    sesion.pregunta_pendiente = None
    sesion.en_arbol = True
    sesion.arbol_paso = "agregar_servicio"
    return cm._avanzar_arbol_agregar_servicio(sesion, sentinel)


def atender_boton_anterior(sesion, capa: dict, texto: str) -> Optional[tuple]:
    """A6: escribió la etiqueta de un botón de un paso anterior y nadie más la
    entendió (va después de idea_primero). Si la acción sigue siendo posible
    se hace; si no, se le dice con amabilidad y se retoma el paso actual."""
    from .rules import conversation_manager as cmod
    previa = _boton_anterior(sesion, capa, texto)
    if previa is None:
        return None
    etiqueta = _norm(previa.get("label") or "")
    sentinel = (cmod.SENTINEL_AGREGAR_SERVICIO if _AGREGAR_OTRO.match(etiqueta)
                else cmod.SENTINEL_IR_COTIZACION if _IR_COTIZACION.match(etiqueta) else None)
    if sentinel:
        return "ayuda_boton_anterior", lambda: (
            _desde_agregar(sesion, sentinel) or _retomar(sesion, _variante(BOTON_ANTERIOR, sesion)))
    return "ayuda_boton_anterior", lambda: _retomar(sesion, _variante(BOTON_ANTERIOR, sesion).rstrip(": ") + ".")


# ---------------------------------------------------------------------------
# Entrada (capa_intencion.atender, antes de idea_primero)
# ---------------------------------------------------------------------------
def _con_trabajo(texto: str) -> bool:
    """¿El mensaje habla de un trabajo o de la obra (no del chat)?"""
    from . import meta_intencion
    return bool(meta_intencion._TRABAJO.search(meta_intencion.normalizar(texto)))


def atender(session, sesion, capa: dict, texto: str, opciones: Optional[list]) -> Optional[tuple]:
    """(regla, manejador) o None."""
    if not (texto or "").strip():
        return None
    if es_despedida(texto) and not sesion.finalizada:
        return "ayuda_despedida", lambda: responder_despedida(sesion)
    if reclama_respuesta(texto):
        manejador = responder_reclamo(session, sesion, capa, texto, opciones)
        if manejador is not None:
            return "ayuda_reclamo", manejador
    if _con_trabajo(texto):
        # «Qué fastidio la gotera del techo», «no entiendo por qué se agrieta
        # la pared»: palabras fuertes, pero cuenta un trabajo (no es queja ni
        # confusión del chat). Lo atiende el flujo (idea, pregunta o paso).
        return None
    meta = es_meta_pregunta(texto)
    if meta:
        if meta != "visita":
            _registrar_molestia(sesion, capa, 1, "confusion")
        return f"ayuda_meta_{meta}", lambda: responder_meta(sesion, meta)
    if no_entendio(texto):
        _registrar_molestia(sesion, capa, 1, "confusion")
        return "ayuda_no_entendi", lambda: responder_no_entendi(sesion, capa)
    if es_confusion(texto):
        _registrar_molestia(sesion, capa, 1, "confusion")
        return "ayuda_confusion", lambda: responder_meta(sesion, "proceso")
    molestia = None if it.pide_humano(texto) else it.frustracion_por_reglas(texto)
    if molestia:
        # Molestia sin pedir persona: se ayuda aquí, antes de que el flujo
        # descarte la pregunta que estaba abierta (así se retoma esa).
        nivel, motivo = molestia
        return "ayuda_molestia", lambda: responder_molestia(sesion, capa, nivel, motivo)
    return None
