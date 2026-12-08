# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/idea_primero.py
# -----------------------------------------------------------------------------
# "IDEA PRIMERO": el cliente cuenta con sus palabras qué quiere hacer y el
# chat lo entiende con reglas (léxico + FAQ aprobada), sin modelo de lenguaje
# y sin mostrarle menús largos. Va DELANTE de la capa de intención
# (capa_intencion.atender lo llama primero); lo que no atiende sigue igual.
# Qué atiende (antes de pedir los datos de contacto):
#   - Saludo o charla ("hola", "cómo estás", "qué haces"): bienvenida fija.
#   - "Quiero cotizar" / "Tengo una idea": pregunta abierta con ejemplos.
#   - Preguntas de la FAQ aprobada (faq_aprobada.py): respuesta fija y se
#     retoma con UNA frase corta.
#   - Descripción de trabajos: se separa en trabajos ("las paredes y los
#     baños") y cada uno se resuelve con el léxico (lexico.py):
#       servicio claro  -> "Entendí: ... ¿es lo que necesitas?" [Sí / Es otra cosa]
#       varias opciones -> UNA pregunta natural + "Otra cosa"
#       no está        -> trabajo especial con sus palabras + UNA pregunta útil
#     Los trabajos que faltan quedan en sesion.trabajos y se retoman, en
#     orden, cuando el cliente sigue (conversation_manager._avanzar_arbol_mas_info).
#   - sesion.pregunta_pendiente: la pregunta que el asistente dejó abierta,
#     para entender un "sí", un "no" o un "no sé" cortos. Tipo nuevo: agrega
#     su rama en _responder_pendiente.
#   - Menús del árbol: máximo 6 opciones por pantalla ("Ver más", "Otra
#     cosa"): paginar(). Si escribe unas palabras de una opción del menú que
#     ve ("repello"), lo aclara el árbol (_nombra_opciones_del_menu).
#   - Paso de dirección o referencia: un trabajo contado ahí no es la
#     dirección (idea_en_direccion / trabajo_en_dato): se anota y se
#     vuelve a pedir el dato. Una dirección real (parece_direccion) sigue.
# Lo que deja pasar a la ruta de siempre (devuelve None):
#   - "Quiero cotizar" con un tema ya consultado, algo contado al asesor o
#     una solicitud en pausa: se retoma eso, no se empieza de cero.
#   - Preguntas de precio: las atiende antes preguntas_turno.py (política de
#     precios, sin cifras). Aquí solo llegan las de una solicitud ya armada
#     ("¿cuánto me sale todo?"), que la ruta de precios responde con el
#     catálogo (es_pregunta_de_precio).
#   - Confirmación "¿Es lo que necesitas?": solo sí/no (preguntas_turno.si_o_no)
#     se resuelven contra la pregunta; lo demás sigue el flujo normal.
#   - Molestia y "quiero hablar con una persona".
# En la toma de datos solo actualiza un "Servicio por definir" cuando el
# cliente describe su trabajo (anotar_en_contacto).
# Dic-2026 (G25):
#   - Cada trabajo de entender() lleva su "disparador" (palabras del cliente
#     que lo activaron, y si fue por un error de tipeo) y queda en la traza
#     (traza_turno.marcar_disparador) para el historial de la ficha.
#   - Un trabajo detectado SOLO por un error de tipeo pide confirmación
#     antes de iniciarse: pendiente tipo "tipeo" («¿Te refieres a el baño?»).
#   - Una pregunta sobre la empresa (pregunta_empresa.es_pregunta_empresa)
#     nunca abre un trabajo desde la pregunta pendiente: devuelve None y la
#     responde la base de conocimiento o la ruta de dudas.
# Textos: listas de variantes (nunca el mismo texto dos veces seguidas).
# El modelo nunca decide el paso ni calcula precios: aquí no se llama.
# Sin eco (dic-2026): los textos nunca repiten la frase del cliente; solo el
# nombre del catálogo o «un trabajo especial». La única excepción es
# texto_tu_idea (el resumen que el cliente revisa antes de enviar).
# Dic-2026: _despedida («chao») no borra la pregunta pendiente
#   (tests/guiones/test_g25_reparacion.py, DespedidaYPreguntaSimpleTests).
# G26 (dic-2026):
#   - Con un trabajo esperando respuesta, un mensaje que es SOLO detalles
#     («toda la casa», «de dos pisos»; detalles_obra.solo_detalles) no
#     reemplaza el trabajo: queda en la ficha y se retoma su pregunta.
#   - «Todas esas» / «toda la casa» frente a un menú (elegir): _elegir_todas
#     anota todas las opciones (la primera sigue, las demás a la cola).
#   - Pintura (siguiente_pregunta.FAMILIAS_CON_TODO) suma la opción «Toda la
#     casa»; con el inmueble anotado, la pregunta lo nombra
#     (siguiente_pregunta.pregunta_alcance).
# Probar: python manage.py test apps.chatbot.test_idea_primero apps.chatbot.test_lexico
# =============================================================================
"""
idea_primero.py
===============
Entender la idea del cliente por reglas y llevarla al catálogo, sin menús
largos ni callejones.
"""

import logging
import re
from typing import Callable, Optional

from . import faq_aprobada, lexico, preguntas_turno
from .rules import conversation_manager as cmod
from .rules import idea_cliente
from .rules import intencion_turno as it
from .rules import regex_validators as rv
from .rules.reconocimiento import extraer_espacio, frase_reconocimiento

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Botones propios (valores internos, nunca se muestran)
# ---------------------------------------------------------------------------
PREFIJO = "__ip_"
SENT_SERVICIOS = "__ip_servicios__"
SENT_IDEA = "__ip_idea__"
SENT_LISTA = "__ip_lista__"
SENT_SI = "__ip_si__"
SENT_OTRA = "__ip_otra__"
SENT_NOSE = "__ip_nose__"
SENT_ESPECIAL = "__ip_especial__"
SENT_VER_MAS = "__ip_ver_mas__"
SENT_OTRA_MENU = "__ip_otra_menu__"
SENT_OPCION = "__ip_op_"

ETIQUETA_VER_SERVICIOS = "Ver qué servicios ofrecen"
ETIQUETA_TENGO_IDEA = "Tengo una idea"
ETIQUETA_LISTA = "Ver lista de servicios"
ETIQUETA_SI = "Sí, es eso"
ETIQUETA_ES_OTRA = "Es otra cosa"
ETIQUETA_OTRA = "Otra cosa"
ETIQUETA_NO_SE = "No sé"
ETIQUETA_ESPECIAL = "Anotarlo con mis palabras"
ETIQUETA_VER_MAS = "Ver más"
# Botón comercial de las respuestas del asesor (antes "Quiero cotizar"): el
# valor sigue siendo "Quiero cotizar" y abre la pregunta abierta.
ETIQUETA_CONTAR_IDEA = "Contar mi idea"
VALOR_COTIZAR = "Quiero cotizar"

MAX_POR_PANTALLA = 6

# ---------------------------------------------------------------------------
# Textos (variantes: se rota con el número de turno)
# ---------------------------------------------------------------------------
BIENVENIDAS = (
    "¡Hola! Soy el asistente virtual de p8 Construcción & Remodelación. Cuéntame con tus palabras qué "
    "quieres hacer; por ejemplo: «quiero cambiar el piso de la cocina» o «pintar la fachada de mi casa». "
    "Si prefieres, mira primero qué servicios ofrecemos.",
    "¡Hola! Te ayudo con tu obra o remodelación. Escríbeme qué te gustaría arreglar, remodelar o "
    "construir, como «arreglar las paredes del cuarto» o «hacer un mesón en la cocina», o mira primero "
    "los servicios.",
)
PREGUNTAS_ABIERTAS = (
    "¡Listo! ¿Qué quieres hacer? Cuéntamelo con tus palabras. Por ejemplo: «arreglar las paredes y los baños "
    "del apartamento» o «poner un mesón nuevo en la cocina».",  # N36 (Parte 5): toda variante conserva la pregunta
    "Claro. ¿Qué trabajo tienes en mente? Escríbelo como se lo contarías a un maestro, por ejemplo: "
    "«cambiar el piso de la sala» o «pintar la casa por dentro».",
)
PIDE_MAS = (
    "Cuéntame un poco más: ¿qué parte de tu casa o negocio quieres arreglar, remodelar o construir? Por "
    "ejemplo, «el baño», «el piso de la sala» o «el techo».",
    "Para ubicarte bien, ¿qué trabajo quieres hacer y en qué parte? Por ejemplo, «pintar las "
    "paredes» o «cambiar la cerámica del baño».",  # N36 (Parte 5): toda variante conserva la pregunta
)
PIDE_TRABAJO_EN_ESPACIO = (
    "¿Qué te gustaría hacer ahí? Por ejemplo: pintar, cambiar los pisos o arreglar los baños.",
    "¿Qué trabajo quieres hacer en ese espacio? Puede ser pintura, pisos, baños, cocina o lo que tengas "
    "en mente.",
)
CONFIRMAR = (
    "Entendí: {nombre}. ¿Es lo que necesitas?",
    "Por lo que me contaste, entendí: {nombre}. ¿Es eso?",
)
ACUSE_ELEGIR = ("Entendido: {nombre}.", "Listo, {nombre}.", "Perfecto, vamos con {nombre}.")
OTRA_COSA = (
    "Claro. ¿Qué necesitas? Cuéntamelo con otras palabras y lo anoto tal cual.",  # N36 (Parte 5): toda variante conserva la pregunta
    "Sin problema. ¿Qué tienes en mente? Escríbelo como te salga y lo dejo anotado.",
)
REPREGUNTA_ELEGIR = (
    "Para no equivocarme: {pregunta}",
    "Te pregunto de otra forma: {pregunta}",
)
ESPECIAL = (
    "Lo anoto como trabajo especial, tal como me lo contaste. Eso lo revisa el dueño en la visita y te da el "
    "precio.",
    "Queda anotado como trabajo especial, con tus palabras. Lo cotiza el dueño después de la visita técnica.",
)
NO_SE_ELEGIR = (
    "Tranquilo: lo dejo anotado así y el maestro lo define contigo en la visita.",
    "No hay problema: queda anotado y en la visita lo definen juntos.",
)
RETOMAR_SIN_PASO = (
    "Si quieres, cuéntame qué trabajo tienes en mente.",
    "Cuando quieras, cuéntame qué te gustaría hacer.",
)
RETOMAR_MENU = (
    "¿Seguimos? Elige una opción o cuéntame qué necesitas.",
    "Sigamos con tu cotización: ¿eliges una opción o me escribes qué necesitas?",  # N36 (Parte 5): toda variante conserva la pregunta
)
NO_SE_MENU = (
    "Tranquilo, no tienes que saber el nombre del servicio.",
    "No hay problema si ninguna opción te suena.",
)
ESPERAR_DUDA = (
    "Claro, escríbeme tu duda y te respondo. Lo que me contaste queda guardado.",
    "Dale, cuéntame tu duda. Lo que llevamos no se pierde.",
)
DATOS_DESPUES = (
    "Tus datos de contacto te los pido al final, cuando armemos la solicitud.",
    "Gracias; el celular y el correo los anotamos al final.",
)
DESPEDIDAS = (
    "¡Con gusto! Lo que me contaste queda guardado; cuando vuelvas, seguimos donde íbamos.",
    "¡Hasta pronto! Si vuelves a escribir, retomamos tu solicitud justo donde quedó.",
)
SEGUNDA_PAGINA = ("Estas son las demás opciones:", "Aquí tienes el resto:")
OTRA_MENU = (
    "Claro. Cuéntame con tus palabras qué necesitas y lo ubico yo.",
    "Listo, escríbeme qué trabajo tienes en mente y lo busco por ti.",
)


def _variante(lista: tuple, sesion, desfase: int = 0) -> str:
    return lista[(int(getattr(sesion, "contador_turnos", 0) or 0) + desfase) % len(lista)]


# ---------------------------------------------------------------------------
# Reconocer frases
# ---------------------------------------------------------------------------
# Saludo y charla del español de Colombia (más fórmulas de cortesía). Un
# mensaje es saludo/charla si, quitando estas frases, no queda nada más.
_CHARLA = re.compile(
    r"\b(hola+|holi+s?|oli+s?|holanda|ola|hello|hi|hey|ey|buenas tardes|buenas noches|buenos dias|buenas|"
    r"buen dia|buena tarde|buena noche|saludos|cordial saludo|quiubo|quihubo|q hubo|que hubo|que mas|"
    r"que tal|como estas|como esta|como estan|como va|como vas|como te va|como le va|todo bien|bien y tu|"
    r"bien y usted|muy bien|que haces|que hace|que hacen|que hay|que cuentas|alo|amigo|amiga|parce|parcero|"
    r"vecino|vecina|senor|senora|senorita|don|dona|joven|por favor|porfa|quien eres|quien es usted|"
    r"eres un bot|eres real|eres una persona|con quien hablo|en que me puedes ayudar|en que me ayudas|"
    r"que puedes hacer|que sabes hacer|me ayudas|me puedes ayudar|una pregunta|ayuda|bien|y tu|y usted|"
    r"jaja+|jeje+|ok|okey|vale|listo|que estas haciendo|que esta haciendo|de que hablas|de que me hablas|"
    r"como asi|que es esto|que|eh|ah)\b"
)
_COTIZAR = re.compile(
    r"^(hola\s+)?(yo\s+)?(quiero|quisiera|necesito|me gustaria|deseo|vengo a|para|voy a|como|me pueden|me puedes|me podrian|pueden|puedes)?\s*"
    r"(pedir |solicitar |hacer |sacar |tener )?(una |un |la |el )?(cotizacion|cotizarme|cotizarlo|cotizarla|cotizarlos|cotizar|presupuesto|precio|"
    r"cotizar algo|cotizar una obra|cotizar un trabajo)(\s+(por favor|porfa|con ustedes|aqui))?$"
)
_INTENCION = re.compile(
    r"\b(quiero|quisiera|necesito|me gustaria|deseo|pienso|tengo pensado|tenia pensado|vamos a|toca|"
    r"tengo que|hay que|cotiz\w*|hacer|hacerle|poner|cambiar|instalar|arreglar|reparar|remodelar|renovar|"
    r"pintar|enchapar|construir|levantar|tumbar|demoler|quitar|mejorar|adecuar|ampliar|montar|"
    r"resanar|estucar|repellar|impermeabilizar|soldar|techar|me hagan|me hacen|me pueden hacer)\b"
)
# Pedido explícito: con esto una pregunta ("¿me puedes cotizar...?") también es una idea.
_PEDIDO_EXPLICITO = re.compile(
    r"\b(cotiz\w*|quiero|quisiera|me gustaria|deseo|tengo pensado|tenia pensado|me (puedes|pueden|podrias|"
    r"podrian) (hacer|poner|instalar|cambiar|arreglar|construir|pintar))\b"
)
# Botones de siempre escritos a mano (los atiende la capa de intención).
_NAVEGACION = re.compile(
    r"^(tengo una duda\b.*|hablar con (el|un) asesor|volver|atras|regresar|seguimos|sigamos|seguir\b.*|"
    r"continuar|continuemos|dale sigamos|ir a la cotizacion|vamos a la cotizacion|agregar otro servicio|"
    r"quiero otro servicio|otro servicio|ver mas( servicios)?|mas informacion|no estoy seguro|"
    r"eso es todo|nada mas|solo eso|ya esta)$"
)
_SEGUIR = re.compile(r"^(seguimos|sigamos|seguir\b.*|continuar|continuemos|dale sigamos)$")
_IR_COTIZACION = re.compile(r"^(ir a la cotizacion|vamos a la cotizacion|eso es todo|nada mas|solo eso|ya esta)$")
# Parte 5: "tengo una idea de obra, aún cruda..." sin decir cuál: se invita a
# contarla (sin mostrar el catálogo). Con modelo, la frase la escribe el modelo.
IDEA_SIN_DETALLE = "Claro que sí, con gusto. Cuéntame cómo la imaginas, aunque sea a grandes rasgos."
_IDEA_SIN_DETALLE = re.compile(
    r"\b(tengo|traigo|tenemos|hay) (una|un|como una|como un) (idea|proyecto|plan|ideita)\b|"
    r"\bidea (de|para) (una |un |mi )?(obra|proyecto|casa|remodelacion|construccion)\b")
_CONTAR_IDEA = re.compile(r"^(quiero )?(contar(te)? mi idea( con mis palabras)?|tengo una idea)$")
# Lo que no es el trabajo en sí ("me puedes hacer la cotización").
_SOLO_COTIZACION = re.compile(
    r"^(y\s+)?(me\s+)?((puedes|pueden|podrias|podrian)\s+)?(hacer|dar|pasar|enviar|mandar|sacar)?\s*"
    r"((la|una|el|un)\s+)?(cotizacion|presupuesto|precio|valor)(\s+(por favor|porfa))?$"
)
_SEPARADORES = re.compile(r"\s*(?:,|;|\by\b|\be\b|\btambi[eé]n\b|\badem[aá]s\b|\bluego\b|\bdespu[eé]s\b|"
                          r"\bpero\b|\bcon\s+eso\b)\s*", re.IGNORECASE)
_POSESIVOS = ((r"\bmi\b", "tu"), (r"\bmis\b", "tus"), (r"\bme\b", "te"), (r"\bnuestra\b", "tu"),
              (r"\bnuestro\b", "tu"))


def es_saludo_o_charla(texto: str) -> bool:
    norm = lexico.normalizar(texto)
    if not norm:
        return False
    if not _CHARLA.sub(" ", norm).strip():
        return True
    # "holas", "buenas tardez": la misma regla con el tipeo corregido.
    from .conocimiento import corregir_tipeo
    return not _CHARLA.sub(" ", corregir_tipeo(norm)).strip()


def es_pedido_de_cotizar(texto: str) -> bool:
    return bool(_COTIZAR.match(lexico.normalizar(texto)))


def _pide_avanzar_sin_decir_que(texto: str) -> bool:
    """"Ayúdenme a avanzar con eso": quiere empezar la solicitud pero no
    nombra ningún trabajo (sin tema previo: la pregunta abierta, E2)."""
    from .rules.nlp_engine import clasificar_intencion
    return (len(lexico.normalizar(texto).split()) <= 8 and not describe_trabajo(texto)
            and not lexico.buscar(texto) and clasificar_intencion(texto).nombre == "iniciar_entrevista")


def _a_segunda_persona(texto: str) -> str:
    salida = texto.strip(" .,¿?¡!")
    for patron, cambio in _POSESIVOS:
        salida = re.sub(patron, cambio, salida, flags=re.IGNORECASE)
    if len(salida) > 120:
        salida = salida[:120].rsplit(" ", 1)[0].rstrip(" ,.;") + "…"
    return salida


def _con_trabajo(coincidencias: list) -> list:
    return [c for c in coincidencias if c.entrada.tipo in ("familia", "ambiguo", "especial", "servicio")]


# "No es construcción nueva", "no quiero eso": dice lo que NO es.
_NIEGA_TRABAJO = re.compile(r"^(no es|no son|no era|no quiero eso|no busco|no necesito eso|no me refiero)\b")


# "¿Cuánto cuestan las ventanas?" (también en plural, que la regla del
# sistema de precios no cubre).
_PREGUNTA_PRECIO_PLURAL = re.compile(r"\b(cuanto|cuantos|que precio)\b.*\b(cuestan|valen|salen|cobran por)\b")


def es_pregunta_de_precio(texto: str) -> bool:
    return rv.es_pregunta_costo(texto) or bool(_PREGUNTA_PRECIO_PLURAL.search(lexico.normalizar(texto)))


def idea_sin_detalle(texto: str) -> bool:
    """¿Dice que tiene una idea de obra sin decir cuál ("tengo una idea de obra,
    aún cruda, ¿me pueden prestar ese servicio?")?"""
    norm = lexico.normalizar(texto)
    return bool(_IDEA_SIN_DETALLE.search(norm)) and not entender(texto) and not es_pregunta_de_precio(texto)


def describe_trabajo(texto: str) -> bool:
    """¿El cliente cuenta un trabajo (o un espacio que quiere intervenir)?
    Una pregunta suelta ("¿qué es el estuco?", "¿cuánto cuesta un mesón?")
    no lo es: la responde el asesor o la ruta de precios."""
    limpio = idea_cliente.quitar_datos_de_contacto(texto or "")
    norm = lexico.normalizar(limpio)
    if not norm or es_saludo_o_charla(limpio) or _NAVEGACION.match(norm) or _NIEGA_TRABAJO.match(norm):
        return False
    intencion = bool(_INTENCION.search(norm))
    sin_saber = re.sub(r"\b(quiero|quisiera|necesito|me gustaria) (saber|preguntar|conocer|averiguar)\b", " ", norm)
    # Solo preguntas de precio ("¿cuánto se demora?" no trae un trabajo).
    pregunta_precio = re.search(r"\b(cual es el precio|que precio|precio|vale|valen|cuesta|cuestan|sale|salen|cobra|cobran)\b", sin_saber)
    if faq_aprobada.es_pregunta(limpio) and not _PEDIDO_EXPLICITO.search(sin_saber) and not pregunta_precio:
        # "¿Qué necesito para pintar una reja?", "¿qué es el estuco?": una duda.
        # (Un "¿cuánto me sale un techo...?" sí trae un trabajo a cotizar.)
        return False
    coincidencias = lexico.buscar(limpio)
    trabajos = [c for c in _con_trabajo(coincidencias) if not c.conteo]
    if trabajos:
        return True
    espacio = extraer_espacio(limpio)
    if intencion and (espacio.get("tipo") or espacio.get("alcance") or lexico.espacios_en(limpio)):
        return True
    return intencion and _manager()._parece_pedido_de_obra(limpio)


# ---------------------------------------------------------------------------
# Separar y resolver los trabajos
# ---------------------------------------------------------------------------
def _trabajo_desde(texto: str, r: lexico.Resolucion) -> dict:
    return {"texto": texto.strip(" .,"), "tipo": r.tipo, "clave": r.clave, "especial": r.especial,
            "familia": r.familia, "nombre": r.nombre, "opciones": list(r.opciones or []),
            "pregunta": r.pregunta}


# Palabras que no nombran un objeto de obra (sí lo nombra "kiosco", "pérgola").
_SIN_OBJETO = {"remodelar", "arreglar", "reparar", "renovar", "cambiar", "hacer", "poner", "quiero", "quisiera",
               "necesito", "todo", "toda", "completo", "completa", "interior", "dentro", "adentro", "afuera",
               "algo", "cosa", "parte", "nuevo", "nueva", "viejo", "vieja", "grande", "pequeno", "cotizar",
               "cotizacion", "precio", "favor", "tambien", "solo", "mio", "mia", "tu", "tuyo"}


def _es_solo_espacio(texto: str, coincidencias: list) -> bool:
    """Solo nombra el lugar ("remodelar mi casa"), sin un objeto de obra."""
    if _con_trabajo(coincidencias) or not lexico.espacios_en(texto):
        return False
    lugares = {i for c in coincidencias if c.entrada.tipo == "espacio" for i in range(c.inicio, c.fin)}
    palabras = lexico.tokens(texto)
    resto = [w for i, w in enumerate(palabras) if i not in lugares and w not in _SIN_OBJETO
             and not re.match(r"^\d", w) and len(w) > 2]
    return not resto


def entender(texto: str) -> list:
    """Trabajos que describe el texto, en orden: [{texto, tipo, clave, ...}].
    "Arreglar algunas paredes y unos baños" -> paredes, baños. "Un
    apartamento con dos baños" -> nada (es el lugar, no un trabajo)."""
    trabajos = []
    texto = re.sub(r"\[[^\]]*\]", " ", texto or "")  # "[correo omitido]" y similares
    pares = [(s, _limpiar_segmento(s)) for s in _SEPARADORES.split(texto) if s and s.strip(" .,")]
    pares = [(crudo, limpio) for crudo, limpio in pares if limpio]
    segmentos = [limpio for _, limpio in pares]
    hubo_verbo = False
    # "tiene", "hay", "cada": describe cómo es el lugar.
    describe_lugar = bool(re.search(r"\b(tiene|tienen|hay|cada)\b", lexico.normalizar(texto)))
    for crudo, segmento in pares:
        coincidencias = lexico.buscar(segmento)
        utiles = _con_trabajo(coincidencias)
        # El verbo se mira en lo que escribió ("quiero una piscina": el
        # "quiero" se quita del eco, pero dice que lo pide).
        norm_crudo = lexico.normalizar(crudo)
        con_verbo = bool(_INTENCION.search(norm_crudo) or _PEDIDO_EXPLICITO.search(norm_crudo))
        if utiles and all(c.conteo for c in utiles) and not con_verbo:
            continue  # "dos baños", "tres cuartos": cómo es el lugar
        if utiles and not con_verbo and not hubo_verbo and describe_lugar:
            # "Mi apartamento tiene dos piezas, en cada una ventana, un baño":
            # sin un verbo antes, lo que se nombra describe el lugar.
            continue
        hubo_verbo = hubo_verbo or con_verbo
        proyecto = _manager()._proyecto_especial(crudo)
        if proyecto and not hubo_verbo:
            continue  # "vivo en un segundo piso": el lugar, no la obra
        if proyecto:
            trabajos.append({"texto": segmento.strip(" .,"), "tipo": "especial", "clave": None, "especial": None,
                             "familia": None, "nombre": proyecto[0], "opciones": [], "pregunta": "",
                             "proyecto": proyecto[0]})
            continue
        r = lexico.resolver(segmento, coincidencias)
        if r.tipo == "nada":
            if trabajos and not _es_solo_espacio(segmento, coincidencias) and not con_verbo:
                trabajos[-1]["texto"] += ", " + segmento.strip(" .,")  # "de 2 metros", "en granito"
                continue
            if con_verbo and not _es_solo_espacio(segmento, coincidencias) and not _solo_lugar(segmento) and (
                    _manager()._parece_pedido_de_obra(crudo) or it._objetos_fuera_de_catalogo(segmento)):
                trabajos.append({"texto": segmento.strip(" .,"), "tipo": "especial", "clave": None,
                                 "especial": None, "familia": None, "nombre": "", "opciones": [],
                                 "pregunta": ""})
            continue
        nuevo = _trabajo_desde(segmento, r)
        nuevo["disparador"] = _disparador(coincidencias, nuevo)
        previo = trabajos[-1] if trabajos else None
        if previo and (previo["tipo"], previo["clave"], previo["especial"], previo["familia"], previo["nombre"]) == \
                (nuevo["tipo"], nuevo["clave"], nuevo["especial"], nuevo["familia"], nuevo["nombre"]):
            previo["texto"] += ", " + nuevo["texto"]
            continue
        trabajos.append(nuevo)
    from . import traza_turno
    for trabajo in trabajos:
        traza_turno.marcar_disparador(trabajo.get("disparador") or {
            "regla": "proyecto_especial" if trabajo.get("proyecto") else "trabajo_especial",
            "familia": None, "clave": None, "palabras": [], "tipeo": False})
    return trabajos


def _disparador(coincidencias: list, trabajo: dict) -> dict:
    """Qué palabras del cliente activaron el trabajo y si fue solo por un
    error de tipeo (ninguna coincidencia exacta o igual al oído)."""
    utiles = [c for c in _con_trabajo(coincidencias) if not c.conteo] or list(coincidencias)
    palabras = sorted({p for c in utiles for p in c.palabras})
    return {"regla": "lexico", "familia": trabajo.get("familia"), "clave": trabajo.get("clave"),
            "palabras": palabras, "tipeo": bool(utiles) and all(c.tipeo for c in utiles)}


_MULETILLAS = re.compile(
    r"^((es que|pues|bueno|entonces|mire|mira|vea|oiga|si|sí)[\s,]+)*((yo\s+)?(tenia|tengo|tenía)\s+pensad[oa]\s+"
    r"(un proyecto |algo |una obra |un trabajo )?(para |de )?|la idea es |lo que (quiero|necesito) es |"
    r"me gustaria |me gustaría |quisiera |quiero |necesito |deseo )?", re.IGNORECASE)


def _limpiar_segmento(segmento: str) -> str:
    """Las palabras del trabajo, sin saludo ni "me puedes cotizar": "hola me
    puedes cotizar en hierro una reja de 12 metros" -> "reja de 12 metros
    (en hierro)". "" si el pedazo no trae trabajo ("y me haces la cotización")."""
    from .capa_intencion import _nombre_desde_pregunta
    texto = (segmento or "").strip(" .,;¿?¡!")
    norm = lexico.normalizar(texto)
    if not norm or _SOLO_COTIZACION.match(norm) or es_pedido_de_cotizar(texto) or es_saludo_o_charla(texto):
        return ""
    texto = re.sub(r"^(hola|buenas|buenos dias|buenas tardes|buenas noches)[\s,]+", "", texto, flags=re.IGNORECASE)
    texto = _MULETILLAS.sub("", texto).strip()
    nombre = _nombre_desde_pregunta(texto).strip(" .,")
    return (nombre[:1].lower() + nombre[1:]) if nombre else ""


_LUGAR = re.compile(r"^(?:\w+\s+){0,3}(mi|la|el|una|un|su|nuestra|nuestro)\s+(casa|apartamento|apto|local|"
                    r"oficina|vivienda|finca|negocio|bodega|lote)\b")


def _solo_lugar(segmento: str) -> bool:
    """"Remodelar mi casa": el lugar, no un trabajo concreto."""
    norm = lexico.normalizar(segmento)
    return bool(_LUGAR.search(norm)) and len(norm.split()) <= 5


# ---------------------------------------------------------------------------
# Utilidades de sesión
# ---------------------------------------------------------------------------
def _manager():
    from . import router
    return router._manager


def _resp(texto: str, opciones=None, estado: str = "arbol", selector=None) -> dict:
    return {"respuesta": texto, "estado": estado, "ficha_proyecto": None, "options": opciones,
            "selector": selector}


def _op(etiqueta: str, valor: str) -> dict:
    return {"label": etiqueta, "value": valor}


def _guardar_idea_texto(sesion, texto: str) -> None:
    """La idea para la ficha y el resumen: solo la frase del trabajo
    (idea_cliente.limpiar_trabajo), nunca una queja ni una pregunta suelta, y
    sin repetir la misma idea dicha de otra forma (se queda la más reciente)."""
    from . import ayuda_turno
    from .rules.comprension_turno import parece_pregunta
    crudo = idea_cliente.quitar_datos_de_contacto(texto or "")
    limpio = idea_cliente.limpiar_trabajo(crudo)[:300]
    if not limpio:
        return
    # parece_pregunta (y no faq_aprobada.es_pregunta, que también toma "es
    # para arreglar una gotera" como pregunta) para no perder un trabajo.
    if not (describe_trabajo(limpio) or describe_trabajo(crudo)) and (
            ayuda_turno.reclama_respuesta(crudo) or parece_pregunta(crudo) or ayuda_turno.es_confusion(crudo)
            or ayuda_turno.no_entendio(crudo) or it.frustracion_por_reglas(crudo)):
        return
    previas = [p for p in (sesion.idea_texto or []) if not _misma_idea(p, limpio)]
    sesion.idea_texto = (previas + [limpio])[-5:]


def _misma_idea(a: str, b: str) -> bool:
    """Dos frases que cuentan el mismo trabajo (mitad o más de las palabras
    con contenido en común)."""
    pa, pb = set(lexico.tokens(a)), set(lexico.tokens(b))
    if not pa or not pb:
        return lexico.normalizar(a) == lexico.normalizar(b)
    return len(pa & pb) / min(len(pa), len(pb)) >= 0.6


def texto_tu_idea(sesion) -> str:
    """"Tu idea: «...»" para los resúmenes ("" si el cliente no contó nada)."""
    partes = [p for p in (getattr(sesion, "idea_texto", None) or []) if p]
    return f"Tu idea: «{' / '.join(partes)}»" if partes else ""


def _asegurar_arbol(sesion) -> None:
    """El árbol abierto (sin mostrar su menú) para poder agregar servicios."""
    from . import capa_intencion
    cm = _manager()
    if sesion.en_arbol and sesion.arbol_paso == "agregar_servicio":
        cm._avanzar_arbol_agregar_servicio(sesion, cmod.SENTINEL_AGREGAR_SERVICIO)
        return
    capa_intencion._asegurar_arbol(sesion)


def _pendiente(sesion, tipo: str, texto: str, opciones: Optional[list], **extra) -> None:
    sesion.pregunta_pendiente = {"tipo": tipo, "texto": texto, "opciones": opciones or [], **extra}


def acepta_idea(sesion) -> bool:
    """¿En este punto se puede contar un trabajo? (no a mitad de un servicio
    ni en la toma de datos)."""
    if sesion.en_contacto or sesion.finalizada:
        return False
    if not sesion.en_arbol:
        return True
    if (sesion.idea or {}).get("etapa") == "area":
        return False
    return sesion.arbol_paso in cmod.PASOS_MENU_ARBOL + ("mas_info", "agregar_servicio")


# ---------------------------------------------------------------------------
# Entrada (la llama capa_intencion.atender)
# ---------------------------------------------------------------------------
def atender_boton(sesion, valor: str) -> Optional[Callable]:
    """Botones propios y los de cotizar/contar idea. None: no es de aquí."""
    if sesion.en_contacto or sesion.finalizada:
        return None
    if valor.startswith(PREFIJO):
        return lambda: _boton(sesion, valor)
    if not valor.startswith("__") and acepta_idea(sesion) and _solo_datos_de_contacto(valor):
        return lambda: _datos_antes_de_tiempo(sesion)  # un celular escrito (sin letras)
    if valor in (VALOR_COTIZAR, cmod.SENTINEL_CONTAR_IDEA) and not (
            sesion.en_arbol and sesion.arbol_paso not in cmod.PASOS_MENU_ARBOL + ("mas_info", "agregar_servicio")):
        if valor == VALOR_COTIZAR and not sesion.en_arbol and (
                sesion.servicios_acumulados or sesion.tema_sesion or sesion.arbol_categoria):
            # Solicitud en pausa o tema ya consultado al asesor: la ruta de
            # siempre lo retoma ("¿Seguimos con X?", "Retomamos donde quedamos").
            return None
        necesidad = sesion.necesidad or {}
        if valor == VALOR_COTIZAR and necesidad.get("texto") and not necesidad.get("usada") \
                and describe_trabajo(necesidad["texto"]):
            # Ya había contado qué quiere (al asesor): se cotiza ESO, sin volver a preguntar.
            def cotizar_necesidad():
                sesion.necesidad = {**necesidad, "usada": True}
                return _idea(sesion, necesidad["texto"])
            return cotizar_necesidad
        return lambda: _pregunta_abierta(sesion)
    return None


def atender(session, sesion, texto: str, opciones: Optional[list]) -> Optional[Callable]:
    """Texto escrito por el cliente. Devuelve el manejador del turno o None
    (lo atiende la capa de intención / la máquina de estados de siempre)."""
    if sesion.en_contacto or sesion.finalizada:
        return None
    pendiente = sesion.pregunta_pendiente
    norm = lexico.normalizar(texto)
    if pendiente and re.match(r"^tengo una duda\b", norm):
        # El botón de siempre "Tengo una duda, hablar con el asesor" escrito:
        # se espera la duda sin perder la pregunta que estaba abierta.
        return lambda: _resp(_variante(ESPERAR_DUDA, sesion), pendiente.get("opciones") or None)
    # Molestia y "quiero hablar con una persona": los atiende la capa de siempre.
    if it.frustracion_por_reglas(texto) or it.pide_humano(texto):
        return None
    if _CONTAR_IDEA.match(norm):
        return lambda: _pregunta_abierta(sesion)
    if not pendiente and acepta_idea(sesion) and idea_sin_detalle(texto):
        return lambda: _idea_sin_detalle(sesion)
    if _NAVEGACION.match(norm):
        if pendiente and re.match(r"^tengo una duda\b", norm):
            return lambda: _resp(_variante(ESPERAR_DUDA, sesion), pendiente.get("opciones") or None)
        if pendiente and pendiente.get("tipo") == "especial_detalle" and _SEGUIR.match(norm):
            return lambda: _continuar(sesion, "")
        if pendiente and pendiente.get("trabajo") and _IR_COTIZACION.match(norm):
            return lambda: _anotar_e_ir_a_cotizacion(sesion, pendiente)
        if pendiente and pendiente.get("tipo") in ("elegir", "confirmar") and _SEGUIR.match(norm):
            return lambda: _retomar(sesion, "Listo. ")
        return None
    if acepta_idea(sesion) and _solo_datos_de_contacto(texto):
        return lambda: _datos_antes_de_tiempo(sesion)
    if not pendiente and sesion.en_arbol and sesion.arbol_paso in cmod.PASOS_MENU_ARBOL and not sesion.idea \
            and len(norm.split()) <= 3 and (rv.es_no_se(texto) or rv.no_corto(texto)
                                            or norm in ("no se", "nose", "ni idea", "no lo se", "no tengo idea")):
        # "No" / "no sé" frente a la lista: no tiene que saber el nombre del
        # servicio; se le pregunta qué quiere hacer, con sus palabras.
        return lambda: _pregunta_abierta(sesion, _variante(NO_SE_MENU, sesion) + " ")
    if pendiente and pendiente.get("trabajo"):
        from . import detalles_obra
        destinos = pendiente.get("destinos") or []
        if pendiente.get("tipo") == "elegir" and (detalles_obra.es_todas(texto) or (
                detalles_obra.es_toda_la_casa(texto) and any(d.get("todas") for d in destinos))):
            # G26 (Parte 1c): «todas esas» / «toda la casa» = todas las opciones.
            return lambda: _elegir_todas(sesion, pendiente)
        # Medidas o plazo sueltos («de 3 por 4 metros») responden la pregunta
        # del trabajo (p. ej. el tamaño de un trabajo especial): siguen su camino.
        if detalles_obra.solo_detalles(texto) and not set(detalles_obra.extraer(texto)) <= {"m2", "plazo_dias"}:
            # G26 (Parte 0d): «toda la casa», «de dos pisos», «solo el baño»
            # con un trabajo esperando respuesta: es un detalle (queda en la
            # ficha) y el trabajo NO se reemplaza; se retoma su pregunta.
            return lambda: _retomar(sesion, "")
    if acepta_idea(sesion) and _solo_lugar_escrito(texto):
        return lambda: _idea(sesion, texto)
    categoria = _categoria_escrita(norm)
    if categoria and not (opciones and any(o.get("value") == categoria for o in opciones)):
        return lambda: _abrir_categoria(sesion, categoria)
    etiqueta = _etiqueta_escrita(texto, opciones)
    if etiqueta is not None:
        if etiqueta.startswith(PREFIJO):
            return lambda: _boton(sesion, etiqueta)
        return None  # escribió una opción del árbol: la resuelve el clasificador
    if sesion.en_arbol and not pendiente and sesion.arbol_paso in cmod.PASOS_MENU_ARBOL             and _nombra_opciones_del_menu(texto, opciones):
        return None  # "repello" en un menú con varios repellos: lo aclara el árbol
    en_paso = sesion.en_arbol and not pendiente
    pregunta = faq_aprobada.es_pregunta(texto)
    if not sesion.en_arbol and not pendiente and es_pregunta_de_precio(texto):
        # "¿Cuánto cuesta cambiar la cerámica de un baño de 3 por 2?" fuera del
        # flujo: la ruta de precios de siempre responde con el catálogo y
        # ofrece cotizar ESO (se responde primero lo que preguntó).
        return None
    # Parte 5: la FAQ por reglas solo con mensajes cortos; lo largo o personal
    # lo entiende el modelo (o, sin modelo, la ruta de dudas con su respaldo).
    from .decision_modelo import MAX_PALABRAS_FAQ_REGLAS
    corto = len(norm.split()) <= MAX_PALABRAS_FAQ_REGLAS
    faq = (faq_aprobada.buscar(texto)
           if corto and (pregunta or (not en_paso and not describe_trabajo(texto))) else None)
    if faq is not None:
        from .conocimiento import confirma_faq
        if not confirma_faq(texto, faq.ident):
            faq = None  # tema dudoso: la ruta de dudas (modelo o respaldo) decide
    if faq is not None:
        return lambda: _responder_faq(sesion, faq)
    if es_saludo_o_charla(texto):
        if not sesion.en_arbol and not sesion.servicios_acumulados:
            return lambda: _bienvenida(sesion)
        return lambda: _retomar(sesion, "¡Aquí sigo contigo! ")
    if rv.es_despedida(texto) and len(lexico.normalizar(texto).split()) <= 6 and not describe_trabajo(texto):
        return lambda: _despedida(sesion)
    if (es_pedido_de_cotizar(texto) or _pide_avanzar_sin_decir_que(texto)) and acepta_idea(sesion):
        necesidad = sesion.necesidad or {}
        if necesidad.get("texto") and not necesidad.get("usada") and not sesion.en_arbol:
            return None  # "¿Cotizar eso que me contaste?" (tema de la conversación)
        if (sesion.servicios_acumulados or sesion.tema_sesion or sesion.arbol_categoria) and not sesion.en_arbol:
            # Solicitud en pausa o tema ya consultado: la ruta de siempre
            # retoma ("Retomamos donde quedamos" / "¿Seguimos con X?").
            return None
        return lambda: _pregunta_abierta(sesion)
    if pendiente:
        manejador = _responder_pendiente(sesion, pendiente, texto)
        if manejador is not None:
            return manejador
    from . import pregunta_empresa
    if pregunta_empresa.es_pregunta_empresa(texto):
        return None  # Parte 2a: la pregunta la responde la ruta de dudas; no abre un trabajo
    if acepta_idea(sesion) and describe_trabajo(texto):
        return lambda: _idea(sesion, texto)
    if _a_mitad_de_servicio(sesion) and describe_trabajo(texto) and not (
            sesion.arbol_paso == "area" and re.search(r"\d", norm)):
        # (En el paso del área, un texto con números es la medida.)
        return lambda: _anotar_para_despues(sesion, texto)
    return None


def _solo_datos_de_contacto(texto: str) -> bool:
    """Un número de celular o un correo, sin nada más."""
    limpio = re.sub(r"\[[^\]]*\]", "", idea_cliente.quitar_datos_de_contacto(texto or ""))
    return limpio.strip(" .,;:-") == "" or not re.search(r"[a-zA-ZáéíóúñÁÉÍÓÚÑ]", texto or "") \
        and bool(re.search(r"\d{7,}", texto or ""))


def _datos_antes_de_tiempo(sesion) -> dict:
    """Escribió el celular o el correo antes de contar el trabajo: no se pierde
    (se le pide al final) y se vuelve a la pregunta, sin menú."""
    pendiente = sesion.pregunta_pendiente or {}
    texto = _variante(DATOS_DESPUES, sesion)
    if pendiente.get("texto"):
        return _resp(f"{texto} {pendiente['texto']}", pendiente.get("opciones") or None)
    _pendiente(sesion, "abierta", PREGUNTAS_ABIERTAS[0], [_op(ETIQUETA_LISTA, SENT_LISTA)], intentos=0)
    return _resp(f"{texto} {_variante(PREGUNTAS_ABIERTAS, sesion)}", [_op(ETIQUETA_LISTA, SENT_LISTA)])


def _solo_lugar_escrito(texto: str) -> bool:
    """"Mi casa o apartamento", "en la cocina": solo el lugar, en pocas
    palabras (se pregunta qué quiere hacer ahí)."""
    norm = lexico.normalizar(texto)
    return len(norm.split()) <= 5 and bool(lexico.espacios_en(texto)) and not _con_trabajo(lexico.buscar(texto)) \
        and not faq_aprobada.es_pregunta(texto)


def _categoria_escrita(norm: str) -> Optional[str]:
    """Id de la categoría del árbol cuya etiqueta escribió tal cual."""
    for categoria, etiqueta in cmod.ConversationManager.CATEGORIA_LABEL_CORTO.items():
        if categoria != cmod.catalogo.ID_NO_SEGURO and lexico.normalizar(etiqueta) == norm:
            return categoria
    return None


def _abrir_categoria(sesion, categoria: str) -> dict:
    cm = _manager()
    sesion.pregunta_pendiente = None
    sesion.idea = None
    if not sesion.en_arbol or sesion.arbol_paso not in cmod.PASOS_MENU_ARBOL:
        _mostrar_lista(sesion)
    return cm._ir_a_categoria(sesion, categoria)


def _a_mitad_de_servicio(sesion) -> bool:
    return (sesion.en_arbol and not sesion.en_contacto and not sesion.finalizada
            and not acepta_idea(sesion) and sesion.arbol_paso in ("area", "preferencia_precio")
            and bool(sesion.arbol_resultado))


def _anotar_para_despues(sesion, texto: str) -> dict:
    """Cuenta otro trabajo a mitad de un servicio: se anota para después (o,
    si es el mismo, se le dice) y se repite la pregunta del paso."""
    from . import capa_intencion
    _guardar_idea_texto(sesion, texto)
    actual = (sesion.arbol_resultado or {})
    clave_actual = _manager()._clave_servicio(actual)
    nuevos = [t for t in entender(texto) if not (t["tipo"] == "servicio" and t["clave"] == clave_actual)
              and not (t["tipo"] == "elegir" and clave_actual in _alcanzables_trabajo(t))]
    paso, opciones, selector = capa_intencion.paso_actual(sesion)
    if not nuevos:
        acuse = f"Sí, es {actual.get('nombre') or 'el servicio'} que estamos cotizando. "
    else:
        sesion.trabajos = list(sesion.trabajos or []) + nuevos
        acuse = "Anotado para después. "  # N18: sin listar lo que viene
    return _resp(acuse + (paso or ""), opciones, selector=selector)


def _alcanzables_trabajo(trabajo: dict) -> set:
    salida = set()
    for destino in trabajo.get("opciones") or []:
        salida |= lexico.alcanzables(destino)
    return salida


def _anotar_e_ir_a_cotizacion(sesion, pendiente: dict) -> dict:
    """"Ir a la cotización" con una pregunta abierta: lo que contó queda
    anotado con sus palabras y se pasa al resumen."""
    cm = _manager()
    trabajo = pendiente.get("trabajo") or {}
    sesion.trabajos = []
    if pendiente.get("tipo") != "especial_detalle" and trabajo:
        _registrar_especial(sesion, trabajo, preguntar=False)
    sesion.pregunta_pendiente = None
    if sesion.arbol_paso == "mas_info":
        cm._avanzar_arbol_mas_info(sesion, cmod.SENTINEL_SEGUIMOS)
    sesion.arbol_paso = "agregar_servicio"
    return cm._avanzar_arbol_agregar_servicio(sesion, cmod.SENTINEL_IR_COTIZACION)


def _etiqueta_escrita(texto: str, opciones: Optional[list]) -> Optional[str]:
    """Valor de la opción visible cuya etiqueta escribió tal cual."""
    limpio = lexico.normalizar(texto)
    for opcion in opciones or []:
        if limpio and lexico.normalizar(opcion.get("label") or "") == limpio:
            return opcion.get("value") or ""
    return None


# ---------------------------------------------------------------------------
# Respuestas
# ---------------------------------------------------------------------------
def _atajos_inicio() -> list:
    return [_op(ETIQUETA_VER_SERVICIOS, SENT_SERVICIOS), _op(ETIQUETA_TENGO_IDEA, SENT_IDEA)]


def _bienvenida(sesion) -> dict:
    texto = _variante(BIENVENIDAS, sesion)
    _pendiente(sesion, "abierta", PREGUNTAS_ABIERTAS[0], [_op(ETIQUETA_LISTA, SENT_LISTA)], intentos=0)
    return _resp(texto, _atajos_inicio(), estado="ai")


def _despedida(sesion) -> dict:
    # La pregunta pendiente NO se borra (dic-2026): la despedida promete
    # «cuando vuelvas, seguimos donde íbamos».
    if getattr(sesion, "finalizada", False):
        from . import conductor  # N44 (11b): el texto de la solicitud enviada
        return _resp(conductor.despedida_enviada(sesion), None, estado="arbol" if sesion.en_arbol else "ai")
    return _resp(_variante(DESPEDIDAS, sesion), None, estado="arbol" if sesion.en_arbol else "ai")


def _idea_sin_detalle(sesion) -> dict:
    opciones = [_op(ETIQUETA_LISTA, SENT_LISTA)]
    _pendiente(sesion, "abierta", IDEA_SIN_DETALLE, opciones, intentos=0)
    sesion.idea = None
    return _resp(IDEA_SIN_DETALLE, opciones, estado="arbol" if sesion.en_arbol else "ai")


def _pregunta_abierta(sesion, prefijo: str = "") -> dict:
    texto = _variante(PREGUNTAS_ABIERTAS, sesion)
    if prefijo:
        texto = re.sub(r"^(¡Listo!|Claro\.)\s*", "", texto)
    opciones = [_op(ETIQUETA_LISTA, SENT_LISTA)]
    _pendiente(sesion, "abierta", texto, opciones, intentos=0)
    sesion.idea = None
    return _resp(prefijo + texto, opciones, estado="arbol" if sesion.en_arbol else "ai")


def _mostrar_lista(sesion, prefijo: str = "") -> dict:
    """El árbol de servicios (lo pidió o no hubo avance con la pregunta abierta)."""
    cm = _manager()
    sesion.pregunta_pendiente = None
    sesion.idea = None
    if sesion.servicios_acumulados:
        sesion.en_arbol = True
        sesion.arbol_paso = "agregar_servicio"
        r = cm._avanzar_arbol_agregar_servicio(sesion, cmod.SENTINEL_AGREGAR_SERVICIO)
    else:
        r = cm.iniciar_arbol(sesion)
        r["respuesta"] = cm._texto_menu_categoria()
    r["respuesta"] = prefijo + r["respuesta"]
    return r


def _retomar_texto(sesion) -> tuple:
    """(frase corta para retomar, opciones)."""
    from . import capa_intencion
    pendiente = sesion.pregunta_pendiente
    if pendiente:
        return pendiente.get("texto") or "", pendiente.get("opciones") or None
    if sesion.en_arbol:
        paso, opciones, _ = capa_intencion.paso_actual(sesion)
        if sesion.arbol_paso in cmod.PASOS_MENU_ARBOL and not sesion.idea:
            return _variante(RETOMAR_MENU, sesion), opciones
        return paso or "", opciones
    return _variante(RETOMAR_SIN_PASO, sesion), [_op(ETIQUETA_TENGO_IDEA, SENT_IDEA)]


def _retomar(sesion, prefijo: str) -> dict:
    texto, opciones = _retomar_texto(sesion)
    return _resp((prefijo + texto).strip(), opciones, estado="arbol" if sesion.en_arbol else "ai")


def _responder_faq(sesion, faq: faq_aprobada.RespuestaFaq) -> dict:
    logger.info("idea_primero faq=%s", faq.ident)
    from . import traza_turno
    traza_turno.marcar_decision(2, "pregunta_empresa", "faq_aprobada", entradas=[faq.ident])
    en_flujo = sesion.en_arbol or bool(sesion.pregunta_pendiente)
    if not en_flujo:
        atajos = {"lista": _op(ETIQUETA_LISTA, SENT_LISTA), "idea": _op(ETIQUETA_TENGO_IDEA, SENT_IDEA)}
        opciones = [atajos[a] for a in faq.atajos if a in atajos][:2] or [_op(ETIQUETA_TENGO_IDEA, SENT_IDEA)]
        if faq.ident in ("servicios_ofrecidos", "como_cotizar"):
            # La respuesta ya invita a contar la idea: el siguiente texto se entiende como idea.
            _pendiente(sesion, "abierta", PREGUNTAS_ABIERTAS[0], [_op(ETIQUETA_LISTA, SENT_LISTA)], intentos=0)
            return _resp(faq.respuesta, opciones, estado="ai")
        return _resp(faq.respuesta + "\n\n" + _variante(RETOMAR_SIN_PASO, sesion), opciones, estado="ai")
    texto, opciones = _retomar_texto(sesion)
    return _resp(faq.respuesta + ("\n\n" + texto if texto else ""), opciones,
                 estado="arbol" if sesion.en_arbol else "ai")


def _boton(sesion, valor: str) -> dict:
    pendiente = sesion.pregunta_pendiente or {}
    if valor == SENT_SERVICIOS:
        faq = next((f for f in [faq_aprobada.buscar("qué servicios ofrecen")] if f), None)
        sesion.pregunta_pendiente = None
        return _responder_faq(sesion, faq)
    if valor in (SENT_IDEA,):
        return _pregunta_abierta(sesion)
    if valor == SENT_LISTA:
        return _mostrar_lista(sesion)
    if valor == SENT_VER_MAS:
        return _pagina_siguiente(sesion)
    if valor == SENT_OTRA_MENU:
        texto = _variante(OTRA_MENU, sesion)
        _pendiente(sesion, "abierta", texto, [_op(ETIQUETA_LISTA, SENT_LISTA)], intentos=0)
        return _resp(texto, [_op(ETIQUETA_LISTA, SENT_LISTA)])
    trabajo = pendiente.get("trabajo")
    if not trabajo:
        return _retomar(sesion, "")
    if valor == SENT_SI and pendiente.get("tipo") == "confirmar":
        return _aplicar_servicio(sesion, trabajo, trabajo["clave"], "")
    if pendiente.get("tipo") == "tipeo":
        if valor == SENT_SI:
            return _resolver_trabajo(sesion, {**trabajo, "confirmado": True}, "")
        if valor == SENT_OTRA:
            return _pregunta_abierta(sesion, "Entendido. ")
    if valor == SENT_OTRA:
        return _otra_cosa(sesion, trabajo)
    if valor == SENT_ESPECIAL:
        return _registrar_especial(sesion, trabajo, preguntar=False)
    if valor == SENT_NOSE:
        if pendiente.get("tipo") == "especial_detalle":
            return _continuar(sesion, "Tranquilo, eso se mide en la visita. ")
        return _registrar_especial(sesion, trabajo, preguntar=False,
                                   acuse=_variante(NO_SE_ELEGIR, sesion))
    if valor.startswith(SENT_OPCION) and pendiente.get("tipo") == "elegir":
        try:
            destino = pendiente["destinos"][int(valor[len(SENT_OPCION):].strip("_"))]
        except (KeyError, ValueError, IndexError):
            return _retomar(sesion, "")
        return _aplicar_destino(sesion, trabajo, destino)
    return _retomar(sesion, "")


# ---------------------------------------------------------------------------
# La idea
# ---------------------------------------------------------------------------
def _idea(sesion, texto: str, prefijo: str = "") -> dict:
    from . import capa_intencion
    limpio = idea_cliente.quitar_datos_de_contacto(texto)
    if capa_intencion.no_ofrecido_en(limpio):
        # Está en la lista explícita de lo que p8 no hace (CHATBOT_NO_OFRECIDOS).
        sesion.pregunta_pendiente = None
        return capa_intencion._fuera_de_catalogo(sesion, limpio)
    # G25 (Parte 1): el trabajo que esperaba respuesta no se pierde al contar
    # otro; queda en la cola, salvo que diga que cambia de idea («mejor...»).
    pendiente_previo = sesion.pregunta_pendiente or {}
    anterior = pendiente_previo.get("trabajo") if pendiente_previo.get("tipo") in (
        "elegir", "confirmar", "tipeo") else None
    if anterior is not None and _CAMBIA_DE_IDEA.search(lexico.normalizar(limpio)):
        anterior = None
    cola_previa = list(sesion.trabajos or [])
    _guardar_idea_texto(sesion, limpio)
    sesion.idea = None
    trabajos = entender(limpio)
    if not trabajos:
        espacio = extraer_espacio(limpio)
        reconocimiento = frase_reconocimiento(limpio, espacio)
        acuse = (reconocimiento + " ") if reconocimiento else "Gracias por contarme. "
        texto_pregunta = _variante(PIDE_TRABAJO_EN_ESPACIO, sesion)
        opciones = [_op(ETIQUETA_LISTA, SENT_LISTA)]
        _pendiente(sesion, "abierta", texto_pregunta, opciones, intentos=0)
        return _resp(prefijo + acuse + texto_pregunta, opciones, estado="arbol" if sesion.en_arbol else "ai")
    ids_nuevos = {_ident_trabajo(t) for t in trabajos}
    guardados = [t for t in ([anterior] if anterior else []) + cola_previa
                 if isinstance(t, dict) and _ident_trabajo(t) not in ids_nuevos]
    sesion.trabajos = trabajos[1:] + guardados
    progreso = ""
    if len(trabajos) > 1:
        nombres = [_nombre_corto(t) for t in trabajos]
        progreso = f"Vamos por partes: primero {nombres[0]}; luego {_lista(nombres[1:])}. "
    if anterior is not None and _ident_trabajo(anterior) not in ids_nuevos:
        progreso += f"Anoto para después {_nombre_corto(anterior)}. "
    return _resolver_trabajo(sesion, trabajos[0], prefijo + progreso)


_CAMBIA_DE_IDEA = re.compile(r"\b(mejor|en vez de|en lugar de|cambie de idea|cambio de idea|ya no|olvida|olvidalo)\b")


def _ident_trabajo(trabajo: dict) -> str:
    return str(trabajo.get("clave") or trabajo.get("familia") or trabajo.get("nombre") or trabajo.get("texto") or "")


def _nombre_corto(trabajo: dict) -> str:
    """Cómo nombrar un trabajo en «Vamos por partes»: el nombre del catálogo
    o del léxico, nunca la frase del cliente (Parte 1)."""
    if trabajo.get("tipo") == "servicio" and trabajo.get("clave"):
        nombre = lexico.nombre_servicio(trabajo["clave"])
        return nombre[:1].lower() + nombre[1:] if nombre else "ese trabajo"
    if trabajo.get("nombre") and trabajo.get("tipo") in ("elegir", "especial"):
        return trabajo["nombre"]
    return "un trabajo especial"


def _lista(nombres: list) -> str:
    return nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]


TIPEO_CONFIRMA = "¿Te refieres a {nombre}?"
ETIQUETA_TIPEO_SI = "Sí, eso"
ETIQUETA_TIPEO_NO = "No, otra cosa"


def _resolver_trabajo(sesion, trabajo: dict, prefijo: str = "") -> dict:
    estado = "arbol" if sesion.en_arbol else "ai"
    if (trabajo.get("disparador") or {}).get("tipeo") and not trabajo.get("confirmado"):
        # Parte 2b: detectado solo por un error de tipeo: primero se confirma.
        nombre = _nombre_corto(trabajo) or "eso"
        texto = TIPEO_CONFIRMA.format(nombre=nombre)
        opciones = [_op(ETIQUETA_TIPEO_SI, SENT_SI), _op(ETIQUETA_TIPEO_NO, SENT_OTRA)]
        _pendiente(sesion, "tipeo", texto, opciones, trabajo=trabajo)
        return _resp(prefijo + texto, opciones, estado=estado)
    if trabajo["tipo"] == "servicio" and trabajo.get("clave") in idea_cliente.catalogo_servicios():
        texto = _variante(CONFIRMAR, sesion).format(nombre=lexico.nombre_servicio(trabajo["clave"]),
                                                    texto=trabajo["texto"])
        opciones = [_op(ETIQUETA_SI, SENT_SI), _op(ETIQUETA_ES_OTRA, SENT_OTRA)]
        _pendiente(sesion, "confirmar", texto, opciones, trabajo=trabajo)
        return _resp(prefijo + texto, opciones, estado=estado)
    if trabajo["tipo"] == "elegir" and trabajo.get("opciones"):
        return _preguntar_opciones(sesion, trabajo, prefijo)
    return _registrar_especial(sesion, trabajo, preguntar=True, prefijo=prefijo)


def _verbo_dicho(trabajo: dict, detalles: dict) -> str:
    """G27 (B4): el verbo de obra del trabajo («pintar las paredes») o, si no
    trae otro, el que dijo antes en la conversación («quiero pintarla»)."""
    from . import detalles_obra
    propio = detalles_obra.extraer(trabajo.get("texto") or "").get("verbo")
    return propio or (detalles.get("verbo") or "")


def _preguntar_opciones(sesion, trabajo: dict, prefijo: str = "", repregunta: bool = False) -> dict:
    from . import detalles_obra, siguiente_pregunta as sp
    detalles = detalles_obra.de_capa(getattr(sesion, "capa", None))
    destinos = list(trabajo.get("opciones") or [])[:MAX_POR_PANTALLA - 2]
    verbo = "" if repregunta else _verbo_dicho(trabajo, detalles)
    if verbo and not trabajo.get("verbo_usado"):
        # G27 (B4): ya dijo qué hacer («pintarla»): esa opción se elige sola y
        # no se pregunta «¿Qué le quieres hacer a las paredes?».
        destino = _destino_escrito({"destinos": destinos}, verbo)
        if destino is not None and not destino.get("todas"):
            # Sin acuse propio: el paso siguiente ya dice «Entendido: la pintura
            # de las paredes» (no «Entendido: las paredes. Entendido: …»).
            return _aplicar_destino(sesion, {**trabajo, "verbo_usado": True}, destino, prefijo=prefijo)
    todo = sp.etiqueta_todo(trabajo, detalles)
    if todo and len(destinos) > 1:
        # G26 (Parte 1c): «Toda la casa» elige todas las opciones a la vez.
        destinos = destinos[:MAX_POR_PANTALLA - 3] + [{"etiqueta": todo, "todas": True}]
    # Con el inmueble anotado, la pregunta de alcance lo nombra (G26).
    pregunta = (sp.pregunta_alcance(trabajo, detalles) or trabajo.get("pregunta")
                or "¿Cuál de estas se parece más a lo que necesitas?")
    if repregunta:
        texto = _variante(REPREGUNTA_ELEGIR, sesion).format(pregunta=pregunta)
    else:
        acuse = _variante(ACUSE_ELEGIR, sesion).format(nombre=trabajo.get("nombre") or "eso")
        texto = f"{acuse} {pregunta}"
    opciones = [_op(d.get("etiqueta") or lexico.nombre_servicio(d.get("servicio", "")), f"{SENT_OPCION}{i}__")
                for i, d in enumerate(destinos)] + [_op(ETIQUETA_OTRA, SENT_OTRA)]
    _pendiente(sesion, "elegir", pregunta, opciones, trabajo=trabajo, destinos=destinos,
               intentos=int((sesion.pregunta_pendiente or {}).get("intentos") or 0) if repregunta else 0)
    return _resp(prefijo + texto, opciones, estado="arbol" if sesion.en_arbol else "ai")


def _trabajo_de_destino(trabajo: dict, destino: dict) -> dict:
    """El trabajo al que lleva una opción, sin aplicarlo (para la cola)."""
    r = lexico.resolver_destino(destino, set(lexico.tokens(trabajo.get("texto") or "")), set())
    return {**trabajo, "tipo": r.tipo, "clave": r.clave, "especial": r.especial, "familia": r.familia,
            "nombre": r.nombre or trabajo.get("nombre"), "opciones": list(r.opciones or []),
            "pregunta": r.pregunta, "confirmado": True}


def _elegir_todas(sesion, pendiente: dict) -> dict:
    """G26 (Parte 1c): «todas esas» / «toda la casa» frente a las opciones del
    turno anterior: se anotan TODAS; la primera sigue ya y las demás quedan en
    la cola (nada se pierde)."""
    trabajo = pendiente.get("trabajo") or {}
    destinos = [d for d in pendiente.get("destinos") or [] if not d.get("todas")]
    trabajos = [_trabajo_de_destino(trabajo, d) for d in destinos]
    if not trabajos:
        return _retomar(sesion, "")
    sesion.pregunta_pendiente = None
    sesion.trabajos = trabajos[1:] + [t for t in sesion.trabajos or [] if isinstance(t, dict)]
    nombres = [_nombre_corto(t) for t in trabajos]
    # N18 (Parte 2.3): sin anunciar ni listar los servicios que siguen (los
    # demás quedan en la cola); el paso del primero ya lo nombra.
    prefijo = ""
    primero = trabajos[0]
    if primero.get("tipo") == "servicio" and primero.get("clave"):
        return _aplicar_servicio(sesion, primero, primero["clave"], prefijo)
    if primero.get("tipo") == "elegir" and primero.get("opciones"):
        return _preguntar_opciones(sesion, primero, prefijo)
    return _registrar_especial(sesion, primero, preguntar=True, prefijo=prefijo)


def _aplicar_destino(sesion, trabajo: dict, destino: dict, prefijo: str = "", respuesta: str = "") -> dict:
    """Lo que eligió (botón o con sus palabras). Lo que respondió también
    cuenta: "en pvc de 2 por 1.5" elige el material y da la medida."""
    if destino.get("todas"):
        return _elegir_todas(sesion, sesion.pregunta_pendiente or {"trabajo": trabajo, "destinos": []})
    if respuesta:
        trabajo = {**trabajo, "respuestas": list(trabajo.get("respuestas") or []) + [respuesta.strip()[:150]]}
    texto_total = " ".join([trabajo["texto"]] + list(trabajo.get("respuestas") or []))
    servicios_texto = lexico._servicios_del_texto(lexico.buscar(respuesta)) if respuesta else set()
    r = lexico.resolver_destino(destino, set(lexico.tokens(texto_total)), servicios_texto)
    if r.tipo == "servicio":
        return _aplicar_servicio(sesion, trabajo, r.clave, prefijo)
    nuevo = {**trabajo, "tipo": r.tipo, "clave": r.clave, "especial": r.especial, "familia": r.familia,
             "nombre": r.nombre or trabajo.get("nombre"), "opciones": list(r.opciones or []),
             "pregunta": r.pregunta}
    if r.tipo == "elegir" and r.opciones:
        return _preguntar_opciones(sesion, nuevo, prefijo)
    return _registrar_especial(sesion, nuevo, preguntar=True, prefijo=prefijo)


def _aplicar_servicio(sesion, trabajo: dict, clave: str, prefijo: str) -> dict:
    """El servicio del catálogo entra al árbol como si lo hubiera elegido en
    el menú: el árbol sigue con sus pasos (medidas, materiales, precio)."""
    cm = _manager()
    sesion.pregunta_pendiente = None
    sesion.idea = None
    _asegurar_arbol(sesion)
    previa = sesion.idea_aplicada or {}
    area = idea_cliente.area_por_regla(" ".join([trabajo.get("texto") or ""] + list(trabajo.get("respuestas") or [])))
    texto_idea = " / ".join(sesion.idea_texto or [])
    sesion.idea_aplicada = {
        "area": (area or {}).get("valor"),
        "plazo_dias": previa.get("plazo_dias") or idea_cliente.plazo_por_regla(texto_idea),
        "detalles": texto_idea[:300],
        "pendientes": [],
    }
    r = cm._resolver_servicio_de_idea(sesion, clave, prefijo)
    nombre = lexico.nombre_servicio(clave)
    if nombre not in (r.get("respuesta") or ""):
        # El árbol se saltó la pregunta del área: se nombra el servicio igual.
        r["respuesta"] = f"{prefijo}Listo: *{nombre}*. " + (r.get("respuesta") or "")[len(prefijo):]
    return r


def _registrar_especial(sesion, trabajo: dict, preguntar: bool, prefijo: str = "", acuse: str = "") -> dict:
    """Trabajo especial con las palabras del cliente: se agrega YA a la
    solicitud (sin precio; lo cotiza el dueño tras la visita) y, si aporta,
    UNA pregunta útil (tamaño)."""
    cm = _manager()
    sesion.pregunta_pendiente = None
    texto_cliente = trabajo.get("texto") or ""
    previo = _ya_anotado(sesion, texto_cliente)
    if previo is not None:
        # Lo repite o lo cuenta con más detalle: no se agrega dos veces.
        if len(texto_cliente) > len(previo.get("descripcion_cliente") or ""):
            previo["descripcion_cliente"] = texto_cliente[:300]
            previo["nombre"] = cm._nombre_trabajo_especial(texto_cliente)
            return _continuar(sesion, f"{prefijo}Actualicé ese trabajo especial con lo que me cuentas. ")
        return _continuar(sesion, f"{prefijo}Ese trabajo ya lo tengo anotado como trabajo especial. ")
    _asegurar_arbol(sesion)
    esp = lexico.especial(trabajo.get("especial") or "") or {}
    nombre_especial = trabajo.get("proyecto") or cm._nombre_trabajo_especial(texto_cliente)
    sesion.idea = {"etapa": "personalizado", "nombre": nombre_especial,
                   "texto": texto_cliente[:300], "categoria": None, "especial": False}
    cm._agregar_servicio_personalizado(sesion)
    servicio_id = (sesion.arbol_resultado or {}).get("servicio_id")
    # Sus palabras también van a las observaciones de la solicitud.
    previa = sesion.idea_aplicada or {}
    sesion.idea_aplicada = {**previa, "detalles": " / ".join(sesion.idea_texto or [])[:300] or texto_cliente,
                            "pendientes": list(previa.get("pendientes") or [])}
    acuse = acuse or _variante(ESPECIAL, sesion)
    tiene_medidas = bool(idea_cliente.area_por_regla(texto_cliente) or re.search(r"\d", texto_cliente))
    if preguntar and not tiene_medidas:
        pregunta = esp.get("pregunta_tamano") or "¿Más o menos de qué tamaño es? Por ejemplo, 3 por 4 metros."
        opciones = [_op(ETIQUETA_NO_SE, SENT_NOSE)]
        _pendiente(sesion, "especial_detalle", pregunta, opciones, trabajo=trabajo, servicio_id=servicio_id)
        return _resp(f"{prefijo}{acuse} {pregunta}", opciones)
    return _continuar(sesion, f"{prefijo}{acuse} ")


def _nucleo(texto: str) -> tuple:
    """(objetos especiales nombrados, verbos de obra): "pintar una reja" y
    "una reja de 12 metros" no son el mismo trabajo; "reja de 12 metros" y
    "reja en hierro forjado de 12 por 3" sí."""
    objetos = frozenset(c.entrada.partes for c in lexico.buscar(texto) if c.entrada.tipo == "especial")
    verbos = frozenset(m.group(0) for m in re.finditer(
        r"\b(pintar|arreglar|reparar|cambiar|instalar|poner|quitar|soldar|remodelar|construir|hacer|levantar|"
        r"tumbar|demoler|limpiar|mantenimiento)\b", lexico.normalizar(texto)))
    return objetos, verbos


def _ya_anotado(sesion, texto: str) -> Optional[dict]:
    """El trabajo especial ya anotado que es este mismo (o None)."""
    nuevas = set(lexico.tokens(texto))
    if not nuevas:
        return None
    objetos, verbos = _nucleo(texto)
    for servicio in sesion.servicios_acumulados or []:
        if not servicio.get("personalizado"):
            continue
        previo = servicio.get("descripcion_cliente") or servicio.get("nombre") or ""
        previas = set(lexico.tokens(previo))
        if previas and len(nuevas & previas) / len(nuevas | previas) >= 0.6:
            return servicio
        objetos_previos, verbos_previos = _nucleo(previo)
        if objetos and objetos == objetos_previos and verbos == verbos_previos:
            return servicio
    return None


def _continuar(sesion, prefijo: str = "") -> dict:
    """Siguiente trabajo pendiente o, si no hay, el paso de siempre."""
    cm = _manager()
    sesion.pregunta_pendiente = None
    siguiente = siguiente_trabajo(sesion, prefijo)
    if siguiente is not None:
        return siguiente
    if sesion.arbol_paso == "mas_info":
        r = cm._avanzar_arbol_mas_info(sesion, cmod.SENTINEL_SEGUIMOS)
    else:
        texto, opciones = cm._render_menu_actual(sesion)
        r = _resp(texto, opciones)
    r["respuesta"] = prefijo + (r.get("respuesta") or "")
    return r


def siguiente_trabajo(sesion, prefijo: str = "") -> Optional[dict]:
    """El siguiente trabajo que contó el cliente (o None si no queda)."""
    if not sesion.trabajos:
        return None
    trabajo = sesion.trabajos.pop(0)
    luego = [_nombre_corto(t) for t in sesion.trabajos]
    progreso = f"Ahora vamos con {_nombre_corto(trabajo)}" + (f"; luego {_lista(luego)}. " if luego else ". ")
    return _resolver_trabajo(sesion, trabajo, prefijo + progreso)


def _otra_cosa(sesion, trabajo: dict) -> dict:
    texto = _variante(OTRA_COSA, sesion)
    opciones = [_op(ETIQUETA_ESPECIAL, SENT_ESPECIAL), _op(ETIQUETA_LISTA, SENT_LISTA)]
    _pendiente(sesion, "otra_cosa", texto, opciones, trabajo=trabajo)
    return _resp(texto, opciones, estado="arbol" if sesion.en_arbol else "ai")


# ---------------------------------------------------------------------------
# Respuesta corta a la pregunta pendiente
# ---------------------------------------------------------------------------
def _responder_pendiente(sesion, pendiente: dict, texto: str) -> Optional[Callable]:
    tipo = pendiente.get("tipo")
    trabajo = pendiente.get("trabajo")
    norm = lexico.normalizar(texto)
    no_se = rv.es_no_se(texto) or norm in ("no se", "nose", "ni idea", "no estoy seguro", "no tengo idea")
    from . import pregunta_empresa
    if pregunta_empresa.es_pregunta_empresa(texto):
        return None  # Parte 2a: una pregunta de la empresa nunca abre un trabajo
    if tipo == "tipeo" and trabajo:
        si_no = preguntas_turno.si_o_no(texto)
        if si_no == "si" or (si_no is None and rv.si_corto(texto)):
            return lambda: _resolver_trabajo(sesion, {**trabajo, "confirmado": True}, "")
        if si_no == "no" or rv.no_corto(texto):
            return lambda: _pregunta_abierta(sesion, "Entendido. ")
        if describe_trabajo(texto):
            return lambda: _idea(sesion, texto)
        return None
    if tipo == "abierta":
        if _NIEGA_TRABAJO.match(norm):
            return lambda: _sin_avance(sesion, texto)
        if describe_trabajo(texto) or lexico.resolver(texto).tipo != "nada":
            return lambda: _idea(sesion, texto)
        if faq_aprobada.es_pregunta(texto) and len(norm.split()) > 2:
            return None  # una duda: la responde el asesor ("¿qué?" solo: se explica otra vez)
        return lambda: _sin_avance(sesion, texto)
    if tipo == "confirmar" and trabajo:
        # Solo "sí" y "no" se resuelven contra la pregunta (preguntas_turno.si_o_no);
        # lo demás sigue el flujo normal con el contexto del turno.
        si_no = preguntas_turno.si_o_no(texto)
        if si_no == "si" or (si_no is None and rv.si_corto(texto)):
            return lambda: _aplicar_servicio(sesion, trabajo, trabajo["clave"], "")
        if si_no == "no" or re.search(r"\b(otra cosa|no es eso|ninguno|ninguna)\b", norm) or (
                rv.no_corto(texto)):
            return lambda: _otra_cosa(sesion, trabajo)
        if describe_trabajo(texto):
            return lambda: _idea(sesion, texto)
        return None
    if tipo == "elegir" and trabajo:
        destino = _destino_escrito(pendiente, texto)
        if destino is not None:
            return lambda: _aplicar_destino(sesion, trabajo, destino, respuesta=texto)
        if no_se:
            return lambda: _registrar_especial(sesion, trabajo, preguntar=False,
                                               acuse=_variante(NO_SE_ELEGIR, sesion))
        if rv.no_corto(texto) or re.search(r"\b(otra cosa|ninguno|ninguna|ningun)\b", norm):
            return lambda: _otra_cosa(sesion, trabajo)
        if _mismo_trabajo(trabajo, texto):
            # G27: «Pintarlas» con la pregunta de la pintura a la vista: es el
            # mismo trabajo (no se reinicia ni se duplica en la cola).
            return lambda: _repreguntar(sesion, pendiente, texto)
        if describe_trabajo(texto) and lexico.resolver(texto).tipo != "nada":
            return lambda: _idea(sesion, texto)
        if faq_aprobada.es_pregunta(texto):
            return None
        return lambda: _repreguntar(sesion, pendiente, texto)
    if tipo == "otra_cosa" and trabajo:
        if rv.no_corto(texto):
            return lambda: _registrar_especial(sesion, trabajo, preguntar=True)
        if faq_aprobada.es_pregunta(texto) and not describe_trabajo(texto):
            return None
        return lambda: _otra_cosa_texto(sesion, trabajo, texto)
    if tipo == "especial_detalle":
        if no_se or rv.no_corto(texto):
            return lambda: _continuar(sesion, "Tranquilo, eso se mide en la visita. ")
        if describe_trabajo(texto) and lexico.resolver(texto).tipo != "nada" and not re.search(r"\d", norm):
            return lambda: _idea(sesion, texto, prefijo="")
        if re.search(r"\d|\b(metros?|mts?|grande|pequen[oa]|mediano|largo|ancho|alto|por)\b", norm) \
                or len(norm.split()) <= 3:
            return lambda: _detalle_especial(sesion, pendiente, texto)
        return None  # no es una medida: lo atiende la capa de siempre
    return None


def _mismo_trabajo(trabajo: dict, texto: str) -> bool:
    """G27: ¿el texto nombra el MISMO trabajo que se está precisando? («pintar»
    / «pintarlas» frente a «¿empaste o solo pintura?»: la familia de la
    pregunta o una que lleva a ella)."""
    familia = (trabajo or {}).get("familia")
    if not familia:
        return False
    r = lexico.resolver(texto)
    if r.tipo != "elegir" or not r.familia:
        return False
    return r.familia == familia or any(o.get("familia") == familia for o in r.opciones or [])


def _destino_escrito(pendiente: dict, texto: str) -> Optional[dict]:
    """La opción que escribió con sus palabras ("en granito", "pintarlas")."""
    destinos = pendiente.get("destinos") or []
    palabras = set(lexico.tokens(texto))
    familia = {"opciones": [{**d, "verbos": list(d.get("verbos") or []) + [d.get("etiqueta") or ""]}
                            for d in destinos]}
    elegido = lexico.destino_por_palabras(familia, palabras)
    if elegido is not None:
        return destinos[familia["opciones"].index(elegido)]
    # Por los servicios a los que lleva cada opción ("porcelanato" en la de pisos).
    servicios_texto = lexico._servicios_del_texto(lexico.buscar(texto))
    if servicios_texto:
        candidatos = [d for d in destinos if lexico.alcanzables(d) & servicios_texto]
        if len(candidatos) == 1:
            return candidatos[0]
    m = re.search(r"\b(primer[ao]?|1|segund[ao]|2|tercer[ao]?|3|cuart[ao]|4)\b", lexico.normalizar(texto))
    if m and len(lexico.normalizar(texto).split()) <= 3:
        indice = {"primer": 0, "primero": 0, "primera": 0, "1": 0, "segundo": 1, "segunda": 1, "2": 1,
                  "tercer": 2, "tercero": 2, "tercera": 2, "3": 2, "cuarto": 3, "cuarta": 3, "4": 3}[m.group(1)]
        if indice < len(destinos):
            return destinos[indice]
    return None


def _repreguntar(sesion, pendiente: dict, texto: str) -> dict:
    """No se entendió la elección: otra forma de preguntar; a la segunda vez,
    se anota con sus palabras (nunca un callejón)."""
    intentos = int(pendiente.get("intentos") or 0) + 1
    trabajo = dict(pendiente["trabajo"])
    if intentos >= 2:
        trabajo["texto"] = f"{trabajo['texto']} ({texto.strip(' .')})"[:200]
        return _registrar_especial(sesion, trabajo, preguntar=False,
                                   acuse=_variante(NO_SE_ELEGIR, sesion))
    sesion.pregunta_pendiente = {**pendiente, "intentos": intentos}
    return _preguntar_opciones(sesion, trabajo, repregunta=True)


def _otra_cosa_texto(sesion, trabajo: dict, texto: str) -> dict:
    """Después de "es otra cosa": lo nuevo se entiende si se puede; si no (o
    vuelve a lo mismo), se anota con sus palabras como trabajo especial."""
    _guardar_idea_texto(sesion, texto)
    nuevos = entender(texto)
    mismos = [t for t in nuevos if (t["tipo"], t["clave"], t["familia"]) ==
              (trabajo["tipo"], trabajo["clave"], trabajo["familia"]) and t["tipo"] != "especial"]
    if nuevos and not mismos:
        sesion.trabajos = nuevos[1:] + list(sesion.trabajos or [])
        return _resolver_trabajo(sesion, nuevos[0], "")
    especial = {**trabajo, "tipo": "especial", "especial": None,
                "texto": f"{texto.strip(' .')} ({trabajo['texto']})"[:200]}
    return _registrar_especial(sesion, especial, preguntar=True)


def _detalle_especial(sesion, pendiente: dict, texto: str) -> dict:
    """Tamaño (u otro detalle) del trabajo especial: se suma a su descripción."""
    servicio_id = pendiente.get("servicio_id")
    detalle = idea_cliente.quitar_datos_de_contacto(texto).strip(" .")[:150]
    for servicio in sesion.servicios_acumulados:
        if servicio.get("servicio_id") == servicio_id:
            base = servicio.get("descripcion_cliente") or ""
            servicio["descripcion_cliente"] = f"{base} (medidas: {detalle})"[:400] if base else detalle
    return _continuar(sesion, "Anotado. ")


def _sin_avance(sesion, texto: str) -> dict:
    """Pregunta abierta sin trabajo reconocible: otra forma de pedirlo; a la
    segunda, la lista de servicios (el árbol solo sale así o si lo pide)."""
    pendiente = sesion.pregunta_pendiente or {}
    intentos = int(pendiente.get("intentos") or 0) + 1
    if len(lexico.normalizar(texto).split()) >= 3:
        _guardar_idea_texto(sesion, texto)
    if intentos >= 2:
        return _mostrar_lista(sesion, "Te muestro la lista para que ubiques tu trabajo más fácil. ")
    espacio = extraer_espacio(texto)
    reconocimiento = frase_reconocimiento(texto, espacio)
    lista = PIDE_TRABAJO_EN_ESPACIO if reconocimiento else PIDE_MAS
    pregunta = _variante(lista, sesion)
    opciones = [_op(ETIQUETA_LISTA, SENT_LISTA)]
    _pendiente(sesion, "abierta", pregunta, opciones, intentos=0 if reconocimiento else intentos)
    return _resp(((reconocimiento + " ") if reconocimiento else "") + pregunta, opciones,
                 estado="arbol" if sesion.en_arbol else "ai")


# ---------------------------------------------------------------------------
# Toma de datos: "Servicio por definir" + el cliente describe su trabajo
# ---------------------------------------------------------------------------
def anotar_en_contacto(sesion, texto: str) -> Optional[str]:
    """Si la solicitud solo tiene "Servicio por definir" y el cliente cuenta
    su trabajo, ese servicio toma sus palabras (y el nombre del catálogo, si
    se reconoce). Devuelve la frase de acuse o None. No cambia el paso."""
    from .capa_intencion import NOMBRE_POR_DEFINIR
    if not (sesion.en_contacto or (sesion.en_arbol and sesion.arbol_paso == "autorizacion_datos")):
        return None
    por_definir = [s for s in sesion.servicios_acumulados if s.get("nombre") == NOMBRE_POR_DEFINIR]
    if not por_definir or not describe_trabajo(texto):
        return None
    from . import preguntas_turno
    campo = preguntas_turno._campo_contacto(sesion)
    if campo in ("direccion", "referencia") and not trabajo_en_dato(texto, campo):
        return None  # "Carrera 9 # 4-35, barrio Valencia" es la dirección, no una idea
    limpio = idea_cliente.quitar_datos_de_contacto(texto).strip(" .")[:300]
    trabajos = entender(limpio)
    nombre = _manager()._nombre_trabajo_especial(limpio)
    if trabajos and trabajos[0]["tipo"] == "servicio" and trabajos[0].get("clave"):
        nombre = f"{lexico.nombre_servicio(trabajos[0]['clave'])} — {nombre}"[:120]
    elif trabajos and trabajos[0]["tipo"] == "elegir" and trabajos[0].get("nombre"):
        nombre = f"{nombre} ({trabajos[0]['nombre']}, por definir en la visita)"[:120]
    servicio = por_definir[0]
    servicio["nombre"] = nombre
    servicio["descripcion_cliente"] = limpio
    _guardar_idea_texto(sesion, limpio)
    reconocimiento = frase_reconocimiento(limpio, extraer_espacio(limpio))
    if reconocimiento:
        # "Entiendo, una casa de dos pisos con cuatro cuartos...": lo que entendí, en corto.
        return f"{reconocimiento} Lo dejo anotado en tu solicitud; lo revisa el dueño en la visita."
    return "Anotado: tu idea queda en tu solicitud, con tus palabras. La revisa el dueño en la visita."


# ---------------------------------------------------------------------------
# Paso de dirección o referencia: un trabajo no es una dirección
# ---------------------------------------------------------------------------
# Señales de dirección real (Colombia): nomenclatura, barrio/vereda, "frente a".
_SENAL_DIRECCION = re.compile(
    r"\b(calle|cll?|carrera|cra|kra?|cr|avenida|av|diagonal|dg|transversal|tv|manzana|mz|lote|barrio|vereda|"
    r"corregimiento|sector|urbanizacion|conjunto|edificio|apartamento|apto|bloque|torre|casa \d|km|kilometro|"
    r"finca|hacienda|parcela|via a|frente (a|al)|junto (a|al)|al lado (de|del)|cerca (de|del)|diagonal (a|al)|"
    r"detras (de|del)|esquina|en toda la esquina|a media cuadra|a una cuadra|a dos cuadras|por la entrada)\b"
    r"|#|\bno\.? ?\d|\d+ ?- ?\d+|\d+[a-z]? ?(#|n|no) ?\d")
PIDE_DIRECCION_OTRA_VEZ = ("Ahora sí, escríbeme la dirección de la obra (por ejemplo, «Carrera 9 # 4-35, barrio "
                           "Valencia»).")
PIDE_REFERENCIA_OTRA_VEZ = ("Ahora sí, ¿alguna referencia para llegar? (por ejemplo, «frente al parque "
                            "principal»).")


_DESEO_OBRA = re.compile(r"\b(quiero|quisiera|necesito|me gustaria|deseo|busco|tengo pensado)\b")
_VERBO_OBRA = re.compile(
    r"\b(arreglar|reparar|pintar|cambiar|instalar|enchapar|construir|remodelar|resanar|impermeabilizar|"
    r"demoler|tumbar|ampliar|adecuar|hacer|poner|montar|levantar|cotizar|renovar|reformar)\b")
_MEDIDA_OBRA = re.compile(r"\b\d+([.,]\d+)? ?(m|mts|metros)? ?(x|por) ?\d")


def parece_direccion(texto: str) -> bool:
    return bool(_SENAL_DIRECCION.search(lexico.normalizar(texto or "")))


def trabajo_en_dato(texto: str, campo: Optional[str]) -> bool:
    """En el paso de dirección o referencia: ¿el texto cuenta un trabajo en
    vez del dato? Una dirección real (nomenclatura, barrio, "frente a...")
    nunca. En la referencia ("casa de rejas verdes") hace falta un deseo o
    un verbo de obra ("quiero...", "es para arreglar...")."""
    from .rules.comprension_turno import parece_pregunta
    norm = lexico.normalizar(texto or "")
    if not norm or parece_direccion(texto) or parece_pregunta(texto):
        return False  # una pregunta la responde el flujo de siempre
    deseo_o_verbo = bool(_DESEO_OBRA.search(norm) or _VERBO_OBRA.search(norm))
    if campo == "referencia":
        return deseo_o_verbo
    return deseo_o_verbo or bool(_MEDIDA_OBRA.search(norm)) or describe_trabajo(texto)


def idea_en_direccion(sesion, texto: str) -> Optional[str]:
    """En el paso de dirección o referencia, un texto que describe un trabajo
    ("quiero arreglar el techo de la cocina") y no parece una dirección no se
    guarda como dirección: se anota como idea y se vuelve a pedir el dato con
    una frase corta. Devuelve el texto de la respuesta o None."""
    from . import preguntas_turno
    campo = preguntas_turno._campo_contacto(sesion)
    if campo not in ("direccion", "referencia") or not trabajo_en_dato(texto, campo):
        return None
    acuse = anotar_en_contacto(sesion, texto)
    if not acuse:
        limpio = idea_cliente.quitar_datos_de_contacto(texto).strip(" .")[:300]
        _guardar_idea_texto(sesion, limpio)
        acuse = "Anotado: esa idea queda en tu solicitud y la revisan en la visita."
    otra_vez = PIDE_DIRECCION_OTRA_VEZ if campo == "direccion" else PIDE_REFERENCIA_OTRA_VEZ
    return f"{acuse}\n\n{otra_vez}"


# ---------------------------------------------------------------------------
# Menús del árbol: máximo 6 opciones por pantalla
# ---------------------------------------------------------------------------
def _valores_quitados() -> set:
    return {cmod.SENTINEL_CONTAR_IDEA, cmod.catalogo.SENTINEL_IR_A_RAG, cmod.catalogo.ID_NO_SEGURO}


def _es_volver(opcion: dict) -> bool:
    return opcion.get("label") == cmod.ETIQUETA_VOLVER or str(opcion.get("value", "")).startswith("__volver")


def _pagina(items: list, inicio: int) -> tuple:
    """(items de esta pantalla, hay_mas). Con "Otra cosa" siempre y "Ver
    más" si quedan: máximo MAX_POR_PANTALLA opciones (sin contar Volver)."""
    restantes = items[inicio:]
    if len(restantes) + 1 <= MAX_POR_PANTALLA:
        return restantes, False
    return restantes[:MAX_POR_PANTALLA - 2], True


def paginar(sesion, resultado: dict, capa: dict) -> dict:
    """Menús del árbol con más de 6 opciones: primera pantalla + "Ver más" +
    "Otra cosa". También quita "Tengo una duda" y "Contar mi idea" de los
    menús: "Otra cosa" lleva a la pregunta abierta y cualquier duda escrita
    se responde igual."""
    if resultado.get("_paginado") or not resultado.get("options"):
        return resultado
    if not (sesion.en_arbol and not sesion.en_contacto and sesion.arbol_paso in cmod.PASOS_MENU_ARBOL
            and not sesion.idea and not sesion.pregunta_pendiente):
        return resultado
    opciones = resultado["options"]
    if any(str(o.get("value", "")).startswith(PREFIJO) for o in opciones):
        return resultado
    from . import capa_intencion
    quitar = _valores_quitados()
    # "Que una persona me contacte" (anti-bucle) no es del menú: se conserva siempre.
    propias = {capa_intencion.SENTINEL_CAPA_PERSONA, capa_intencion.SENTINEL_CAPA_SEGUIR}
    extras = [o for o in opciones if o.get("value") in propias]
    items = [o for o in opciones if not _es_volver(o) and o.get("value") not in quitar | propias]
    volver = [o for o in opciones if _es_volver(o)]
    if not items:
        return resultado  # "¿Prefieres que una persona te contacte?": no es un menú del árbol
    visibles, hay_mas = _pagina(items, 0)
    capa["menu"] = {"paso": f"{sesion.arbol_paso}:{sesion.arbol_categoria}:{sesion.arbol_grupo}:"
                            f"{sesion.arbol_subgrupo}", "inicio": len(visibles)}
    nuevas = list(visibles) + ([_op(ETIQUETA_VER_MAS, SENT_VER_MAS)] if hay_mas else []) + \
        [_op(ETIQUETA_OTRA, SENT_OTRA_MENU)] + extras + volver
    return {**resultado, "options": nuevas}


def _nombra_opciones_del_menu(texto: str, opciones: Optional[list]) -> bool:
    """¿Unas pocas palabras que salen en alguna opción del menú que se ve?"""
    palabras = lexico.tokens(texto)
    if not palabras or len(palabras) > 3:
        return False
    for o in opciones or []:
        if _es_volver(o) or str(o.get("value", "")).startswith(PREFIJO):
            continue
        de_la_opcion = lexico.tokens(o.get("label") or "")
        if all(any(lexico.parecida(p, w) for w in de_la_opcion) for p in palabras):
            return True
    return False


def _pagina_siguiente(sesion) -> dict:
    from . import capa_intencion
    capa = dict(sesion.capa or {})
    menu = capa.get("menu") or {}
    if not (sesion.en_arbol and sesion.arbol_paso in cmod.PASOS_MENU_ARBOL):
        return _retomar(sesion, "")
    _, opciones, _ = capa_intencion.paso_actual(sesion)
    quitar = _valores_quitados()
    items = [o for o in opciones or [] if not _es_volver(o) and o.get("value") not in quitar]
    volver = [o for o in opciones or [] if _es_volver(o)]
    inicio = int(menu.get("inicio") or 0)
    if inicio >= len(items):
        inicio = 0
    visibles, hay_mas = _pagina(items, inicio)
    menu["inicio"] = inicio + len(visibles) if hay_mas else 0
    capa["menu"] = menu
    sesion.capa = capa
    nuevas = list(visibles) + ([_op(ETIQUETA_VER_MAS, SENT_VER_MAS)] if hay_mas else []) + \
        [_op(ETIQUETA_OTRA, SENT_OTRA_MENU)] + volver
    r = _resp(_variante(SEGUNDA_PAGINA, sesion), nuevas)
    r["_paginado"] = True
    return r
