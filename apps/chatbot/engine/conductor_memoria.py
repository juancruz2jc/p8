# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/conductor_memoria.py  (N45)
# -----------------------------------------------------------------------------
# Reglas del modo conductor para que el chat RECUERDE lo que el cliente ya
# dijo (piloto interno, 7–8 dic). Todas corren ANTES del modelo, en
# conductor._decidir_turno, solo en la exploración (antes de la toma de datos)
# y con valores validados (nunca la frase del cliente: test_sin_eco).
# - atender_exploracion(...) -> respuesta o None. En orden:
#   1. Proyecto grande o institucional (punto 9): aeropuerto, torre, edificio
#      de más de 3 pisos, licitación, contrato público, entidad, batallón,
#      hospital, colegio, «soy el mediador/contratista» -> se anota la idea,
#      PROYECTO_GRANDE y los botones «Hablar con una persona» / «Seguir con mis
#      datos». No se piden medidas técnicas.
#   2. Confianza y experiencia (punto 11): «¿cuántas obras han hecho?», «¿son
#      confiables?», «¿han trabajado en Bogotá?» -> la entrada aprobada
#      «experiencia» (y «cobertura_popayan» si pregunta por una ciudad), los
#      enlaces /proyectos/ y /sobre-nosotros/, la visita gratuita y el botón
#      de persona. Ni cifras ni lugares no aprobados.
#   3. Confirmación de una medida poco creíble pendiente (punto 3): «sí»
#      guarda, otras medidas reemplazan (las lee el paso 6), «no sé» deja la
#      medida por confirmar en la visita (nota en observaciones).
#   4. «No sé qué es eso», «no entiendo» tras una pregunta de medida o de
#      «¿Seguimos…?» (punto 2e): se explica en palabras simples; nunca borra
#      una medida ya dada.
#   5. Presupuesto y plazo (punto 7): «tengo un presupuesto de 1 millón»,
#      «¿cuánto se demoran?», «lo necesito para diciembre» -> nota en
#      observaciones y respuesta fija (nunca si alcanza, nunca días).
#   6. Medidas y cantidades (puntos 2a–2c y 3): medidas_cliente.leer; m² al
#      trabajo por m², largo a los lineales (el alto queda en la idea),
#      cantidad a los de unidad (y la medida por unidad en «dimension»).
#   7. Reclamo «ya te dije» (punto 2d) con lo anotado: lo que está en la
#      ficha y la pregunta siguiente, sin volver a pedirlo.
#   (Entre 4 y 5, _si_a_medida: «sí, por favor» a «¿cuánto mide?» repite la
#   pregunta con un ejemplo.)
# - Decisión del punto 2a: con una cantidad, la ficha guarda la cantidad y en
#   servicio["dimension"] = {"lados", "m2", "por_unidad": True} el área POR
#   UNIDAD (la ventana de 2 × 6 m); los trabajos por m² guardan el área TOTAL.
#   Umbrales de medida poco creíble: medidas_cliente.UMBRALES.
# - Fuera de atender_exploracion (las llama conductor.py):
#   · quitar_pregunta_de_trabajo (1c): guarda final de despues(); con trabajo
#     en la ficha ninguna respuesta vuelve a pedir el trabajo.
#   · texto_de_respaldo (4a): «Eso ya lo tengo anotado.» solo si lo repetido
#     está en la ficha; una pregunta -> «Eso te lo confirma el equipo de p8.»;
#     si no, «No te entendí bien.».
#   · explicar_paso / EXPLICA_PASO (5): explicación de cada paso de la toma de
#     datos (consentimiento, nombre, celular, correo, mapa, municipio, zona,
#     dirección, referencia, horario).
#   · pintura_de_metal / anotar_pintura_de_metal (8): el catálogo no tiene
#     pintura de estructuras metálicas: N46 (7) la anota como un solo
#     servicio adicional, «Pintura de rejas, portones y estructuras
#     metálicas» (NOMBRE_PINTURA_METAL), libre, lineal y sin precio. nota_reparacion: «reparar un sanitario» (el
#     catálogo solo tiene la instalación) va a observaciones.
#     cantidad_del_pedido: «cambiar 3 puertas» anota la cantidad.
#   · retomar_proyecto (10): desde el contacto con una persona («me
#     equivoqué», «volver»), la pregunta siguiente con la ficha intacta.
# - siguiente(...): la pregunta siguiente de las reglas (conductor).
# - resumen_ficha(estado): «Tengo anotadas 4 ventanas de unos 2 × 6 m.».
# Pruebas: tests/guiones/test_n45.py.
# N46 (8-dic):
#   · confianza (4): ciudad del portafolio (01/03) con respuesta corta
#     (texto_ciudad), batallones, «¿cuántas obras?»; N49 (3): CONFIANZA_CORTA
#     (dos frases, tres ejemplos), nunca el bloque «experiencia»; repetida,
#     CONFIANZA_OTRA_VEZ (confianza_dicha); botón «Ver nuestros proyectos»
#     (boton_proyectos, enlace a /proyectos/#projects-grid, misma pestaña).
#   · proyecto grande (6): texto explicativo (obra gris por etapas, planos y
#     licencia, hablar con una persona); «bodega» (_BODEGA) también.
#   · pintura de metal (7): un solo servicio adicional
#     NOMBRE_PINTURA_METAL, sin precio (METAL_SIN_PRECIO); «anticorrosivo».
#   · paquete (2g): baño/cocina integral con el rango y PREGUNTA_PAQUETE.
#   · precios en general (2d): «¿cuáles son sus precios?», «cuánto cobran?».
#   · _con_precio_si_pidio (2): medida + «¿cuánto cuesta?» en el mismo
#     mensaje: se anota y se da el total aproximado.
# N46b: obra_nueva_con_persona (casa desde cero, c134): tras los rangos por
# etapa, OBRA_NUEVA_PERSONA y los botones de N45 (como la bodega), una vez;
# plural() entiende «Instalación/cambio de …» («ventanas en aluminio»).
# =============================================================================
"""Memoria del proyecto por reglas (N45)."""

import re
from typing import Optional

from . import conductor_config as cfg
from . import conductor_estado as ce
from . import conductor_validador as vd
from . import medidas_cliente as mc
from . import traza_turno

# ---------------------------------------------------------------------------
# Textos fijos
# ---------------------------------------------------------------------------
CONFIRMA_MEDIDA = ("Anoté {cuantas}{lados}unos {m2} m²{cada}. Es {espacio} bastante grande; ¿es correcto o eran "
                   "otras medidas?")
MEDIDA_CONFIRMADA = "Listo, quedan anotados unos {m2} m²{cada}."
MEDIDA_POR_CONFIRMAR = "Listo, la medida queda por confirmar en la visita técnica."
NOTA_MEDIDA_DUDOSA = "El cliente dio {lados}unos {m2} m²{cada}; no estaba seguro: confirmar en la visita"
PIDE_OTRA_MEDIDA = "¿Cuánto mide entonces, más o menos? Si no lo sabes, lo medimos en la visita."
EXPLICA_MEDIDA_M2 = ("Me refiero al tamaño del espacio: el ancho por el largo, en metros. Por ejemplo, «3 por 4». "
                     "Si no lo sabes, lo medimos en la visita técnica.")
EXPLICA_MEDIDA_LINEAL = ("Me refiero al largo de {trabajo}, de punta a punta, en metros. Por ejemplo, «6 metros». "
                         "Si no lo sabes, lo medimos en la visita técnica.")
EXPLICA_CANTIDAD = "Me refiero a cuántas unidades son. Por ejemplo, «2». Si no lo sabes, lo vemos en la visita técnica."
EXPLICA_SEGUIR = ("Te pregunto si quieres que preparemos tu solicitud: te pido unos datos de contacto y el equipo "
                  "agenda la visita técnica gratuita, donde se define el precio.")
PREGUNTA_LINEAL_DE = ("¿Cuánto mide de largo {trabajo}, de punta a punta, en metros? Si no lo sabes, lo medimos en "
                      "la visita.")
PREGUNTA_CANTIDAD_DE = "¿{cuantos} {trabajo} son?"
PIDE_MEDIDA_EJEMPLO = ("¿Más o menos cuánto mide? Por ejemplo, «3 por 4 metros». Si no lo sabes, lo medimos en la "
                       "visita.")
ANOTADA_LINEAL = "Listo, anoté {largo} m de largo para {trabajo}{alto}."
ANOTADA_CANTIDAD = "Listo, anoté {cantidad} {trabajo}{dimension}."
ANOTADA_DIMENSION = "Listo, anoté que {trabajo} mide unos {lados}{cada}."
ANOTADA_M2 = "Listo, anoté {lados}{m2} m² para {trabajo}."
NO_ALCANCE_MEDIDA = ("Disculpa, no alcancé a anotar las medidas. ¿Me las repites? Por ejemplo, «3 por 4 metros». "
                     "Si no las sabes, las tomamos en la visita.")
PRESUPUESTO_ANOTADO = "Anoto tu presupuesto para que el equipo lo tenga en cuenta en la visita."
NOTA_PRESUPUESTO = "El cliente mencionó un presupuesto de {valor}"
PLAZO_RESPUESTA = ("La duración depende del trabajo y la define el equipo en la visita técnica; queda escrita en la "
                   "cotización.")
FECHA_ANOTADA = "Anoto que lo necesitas para {fecha}, para que el equipo lo tenga en cuenta."
NOTA_FECHA = "El cliente lo necesita para {fecha}"
# N46 (6): más explicativo, con el contenido del 06 (obra gris por etapas;
# acabados aparte; planos y licencia antes de empezar). Nunca dice que p8
# tramita los planos o la licencia (el 06 lo deja por confirmar).
PROYECTO_GRANDE = ("Un proyecto de ese tamaño lo revisa directamente el dueño de p8. En una obra nueva hacemos la "
                   "obra gris por etapas: preparación del terreno, cimentación, estructura (tradicional, liviana o "
                   "mixta), placas, cubierta y redes; los acabados se cotizan aparte. Antes de empezar, por lo "
                   "general se necesitan los planos arquitectónicos y estructurales y la licencia de construcción. "
                   "Te recomiendo hablar con una persona del equipo; si prefieres, seguimos con tus datos para que "
                   "te contacten.")
NOTA_PROYECTO_GRANDE = "Proyecto grande o institucional: lo revisa directamente el dueño de p8"
CONFIANZA_ENLACES = ("Puedes ver algunos de nuestros trabajos en [Proyectos](/proyectos/) y conocer la empresa en "
                     "[Sobre nosotros](/sobre-nosotros/). En la visita técnica, que es gratuita, el equipo te muestra "
                     "trabajos anteriores.")
# N49 (3): la respuesta de confianza o experiencia, corta (dos frases, tres
# ejemplos del 03) y con el botón «Ver nuestros proyectos»; nunca el bloque
# largo de la entrada «experiencia». Repetida, CONFIANZA_OTRA_VEZ.
CONFIANZA_CORTA = ("Hemos trabajado en conjuntos como La Estación, en el SENA y en el Batallón Popayán. En la visita "
                   "técnica, que es gratuita, el equipo te muestra trabajos anteriores.")
CONFIANZA_OTRA_VEZ = ("Con el botón de abajo ves algunos de nuestros trabajos; en la visita técnica, que es gratuita, "
                      "el equipo te muestra otros.")
CIUDAD_SIN_CONFIRMAR = "Si hemos trabajado en esa ciudad te lo confirma el equipo de p8."
# N46 (4b): respuestas cortas por reglas, con lo que dicen el 01 y el 03
# (decisión del dueño del 8-dic: se puede decir). Nunca un número de obras,
# años de experiencia ni garantías.
CIUDADES_PORTAFOLIO = {
    "popayan": ("Popayán", "conjuntos residenciales como La Estación, el SENA, el ITC Comfacauca y el Batallón "
                           "Popayán"),
    "santander de quilichao": ("Santander de Quilichao", "la sede del SENA"),
    "cali": ("Cali", ""),
    "medellin": ("Medellín", "retoques de pintura en el Batallón Girardot"),
    "pereira": ("Pereira", ""),
    "bogota": ("Bogotá", "pintura en la Cárcel de Mujeres y en el edificio del INPEC"),
}
CIUDAD_SI = "Sí, hemos trabajado en {ciudad}{ejemplo}."
CIUDAD_CASO_A_CASO = "Para una obra en {ciudad}, el equipo de p8 evalúa cada caso según el proyecto."
BATALLONES = ("Sí: hicimos la adecuación del alojamiento de oficiales del Batallón Popayán y retoques de pintura "
              "en el Batallón Girardot, en Medellín.")
CUANTAS_OBRAS = ("No tengo un conteo de obras para darte; en [Proyectos](/proyectos/) ves algunos de nuestros "
                 "trabajos: conjuntos residenciales, sedes educativas, batallones e instituciones.")
ETIQUETA_PROYECTOS = "Ver nuestros proyectos"
ANCLA_PROYECTOS = "#projects-grid"  # templates/portal/projects.html (la cuadrícula de proyectos)

# ---------------------------------------------------------------------------
# Patrones
# ---------------------------------------------------------------------------
RECLAMO = re.compile(r"\b(?:ya te (?:lo |la |las |los )?(?:dije|habia dicho|he dicho|di|escribi|conte|explique)|"
                     r"ya (?:lo |la |las |los )?(?:dije|habia dicho|he dicho)|te lo (?:dije|acabo de decir)|"
                     r"como te dije|eso ya te lo dije)\b")
NO_ENTIENDE = re.compile(r"^(?:y |pero |ah |ay |uy |bueno |o sea |osea )*(?:no se (?:que|q) (?:es|son|significa|"
                         r"quiere decir)(?: eso| esto)?|no (?:te )?entiendo|no entendi|no le entiendo|que es eso|"
                         r"que son esos?|que significa(?: eso)?|como asi(?: que)?(?: es eso| que es eso)?|explicame|"
                         r"expliqueme|explicame mejor|a que te refieres|a que se refiere|que quiere decir|"
                         r"y eso como se usa|eso como se usa|como se usa|como lo uso|como hago(?: eso)?|"
                         r"no se que es eso de \w+(?: \w+)?)(?: eso| esto| que no entiendo| porfa| por favor)?\s*$")
_PRESUPUESTO = re.compile(
    r"\b(?:tengo|tenemos|cuento con|contamos con|dispongo de|mi presupuesto es(?: de)?|el presupuesto es(?: de)?|"
    r"presupuesto de|maximo|hasta|solo tengo|tengo solo|tengo como|tengo unos|alcanzo a pagar|puedo pagar|"
    r"puedo gastar)\s+(?:un presupuesto de\s+|como\s+|unos\s+|apenas\s+|maximo\s+|solo\s+)*\$?\s*"
    r"(\d[\d.,]*\s*(?:millones|millon|mil|k|m|palos)?(?:\s+y medio)?|un millon(?: y medio)?|medio millon|"
    r"(?:dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|veinte|cincuenta|cien|doscientos|trescientos|"
    r"quinientos) (?:millones|mil))(?:\s+de pesos|\s+pesos)?")
_PIDE_PLAZO = re.compile(r"\bcuanto (?:tiempo )?(?:se )?(?:demora\w*|tarda\w*|dura\w*|se tarda\w*)\b|"
                         r"\bcuanto tiempo (?:tarda\w*|toma\w*|lleva\w*|dura\w*|se demora\w*|se tarda\w*|seria)\b|"
                         r"\bpara cuando (?:estaria|estarian|lo tienen|lo tendrian|queda\w*|lo entregan|estaria listo)\b|"
                         r"\ben cuanto tiempo\b|\bcuantos dias (?:se demora\w*|tarda\w*|dura\w*|son|seria\w*)\b|"
                         r"\bque tan rapido\b")
_MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre")
_FECHAS_FIJAS = {"navidad": "Navidad", "fin de ano": "fin de año", "semana santa": "Semana Santa",
                 "fin de mes": "fin de mes", "la otra semana": "la próxima semana",
                 "la proxima semana": "la próxima semana", "el proximo mes": "el próximo mes",
                 "el otro mes": "el próximo mes"}
_FECHA_DESEADA = re.compile(r"\b(?:lo necesito|la necesito|las necesito|los necesito|lo quiero|la quiero|"
                            r"lo necesitamos|que este listo|que quede listo|listo|lista)\s+(?:para|antes de|en)\s+"
                            r"(?:el mes de\s+|mediados de\s+|finales de\s+|inicios de\s+)?"
                            r"(" + "|".join(_MESES) + r"|navidad|fin de ano|semana santa|fin de mes|la otra semana|"
                            r"la proxima semana|el proximo mes|el otro mes)\b")
_GRANDE = re.compile(r"\b(?:aeropuerto\w*|torre de control|torres?|edificio\w* de (?:[4-9]|\d{2,}|cuatro|cinco|seis|"
                     r"siete|ocho|nueve|diez|doce|quince|veinte) (?:pisos|plantas|niveles)|licitaci\w*|"
                     r"contrato (?:publico|estatal|con el estado|con la alcaldia|con la gobernacion)|"
                     r"ya tengo el contrato|entidad (?:publica|del estado)|alcaldia|gobernacion|batallon\w*|"
                     r"hospital\w*|clinica\w*|colegio\w*|escuela\w*|universidad\w*|"
                     r"(?:soy|seria|sere|quiero ser) (?:el |la )?(?:mediador\w*|intermediari\w*|contratista|"
                     r"interventor\w*)|subcontrat\w*)\b")
# «Han hecho proyectos en batallones?» es experiencia, no un proyecto grande.
_PREGUNTA_EXPERIENCIA = re.compile(
    r"\b(?:cuantas (?:obras|proyectos|casas|trabajos)|(?:son|serian|es una empresa) (?:confiables?|serios?|"
    r"seguros?|de confianza)|que (?:tan )?(?:confiables?|serios?)|(?:su|tu|la) experiencia|que experiencia|(?:tienen|tiene|tienes|hay) experiencia|"
    r"cuanta experiencia|cuantos anos (?:llevan|tienen)|trayectoria|referencias|"
    r"(?:han|habian|ya han) (?:trabajado|hecho|realizado|construido|estado)|lo han hecho|antes lo han hecho|"
    r"han hecho (?:obras|proyectos|trabajos)|obras (?:anteriores|realizadas)|trabajos anteriores|"
    r"no (?:voy a|te voy a) (?:decir|contar)\w* .{0,40}experiencia)\b")
_CIUDAD = re.compile(r"\ben (bogota|medellin|cali|pereira|barranquilla|cartagena|bucaramanga|manizales|pasto|"
                     r"neiva|ibague|armenia|villavicencio|tunja|santa marta|cucuta|monteria|popayan|"
                     r"santander de quilichao|quilichao)\b")
# N46 (4b): «¿han trabajado en batallones?», «¿cuántas obras han hecho?».
_BATALLON = re.compile(r"\b(?:batallon\w*|militar\w*|ejercito)\b")
_CUANTAS_OBRAS = re.compile(r"\bcuant[oa]s (?:obras|proyectos|trabajos|casas|clientes)\b")
_EN_LUGAR = re.compile(r"\ben ([a-z ]{3,30}?)\s*$")
_SI = re.compile(r"^(?:si|sii+|sip|claro|correcto|exacto|asi es|eso es|es correcto|esta bien|ok|okey|dale|"
                 r"afirmativo|si senor|si senora|si es correcto|si correcto|si asi es|si esa|si esas|si son)"
                 r"(?:\s+(?:senor|senora|correcto|asi es|es correcto|esas son|son esas|esa es))*[.!\s]*$")
_NO = re.compile(r"^(?:no|nop|no no|no es correcto|no son esas|no esa no|esas no|no eran esas)[.!\s]*$")
_HABLA_MEDIDA = re.compile(r"^(?:\s|y|pues|bueno|creo que|mide|miden|son|seria|serian|es de|es|unas?|unos|como|"
                           r"aprox\w*|mas o menos|por ahi|exacto no lo se pero|no se exacto pero|la verdad)*"
                           r"(?:\d|metro|medio|un |una |dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)")


def _norm(texto: str) -> str:
    from .rules import regex_validators as rv
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", rv.normalizar(texto or ""))).strip()


def _turno(estado: dict) -> int:
    return int(estado.get("turnos") or 0)


def anotar_nota(estado: dict, nota: str) -> None:
    """Una nota de la solicitud (va a observaciones; ver conversation_manager)."""
    notas = list(estado.get("notas_solicitud") or [])
    if nota not in notas:
        notas.append(nota)
    estado["notas_solicitud"] = notas


# ---------------------------------------------------------------------------
# Lo que hay en la ficha
# ---------------------------------------------------------------------------
def _medida_numerica(servicio_: dict) -> Optional[dict]:
    medida = servicio_.get("medida")
    if ce.sabido(medida) and (medida["valor"] or {}).get("valor") and not medida["valor"].get("pendiente_visita"):
        return medida["valor"]
    return None


def _tiene_dato(servicio_: dict) -> bool:
    return bool(_medida_numerica(servicio_) or ce.sabido(servicio_.get("cantidad")) or servicio_.get("dimension"))


def _nombre(servicio_: dict) -> str:
    from . import conductor
    nombre = conductor._nombre_trabajo(servicio_)
    if servicio_.get("libre") and not re.match(r"\w+(?:ar|er|ir)\b", nombre.lower()):
        return conductor._con_articulo(servicio_)  # «la reja» (un verbo no lleva artículo)
    return nombre


def pregunta_cantidad(servicio_: dict) -> str:
    """«¿Cuántas ventanas son?», «¿Cuántos sanitarios son?» (concordancia por
    la terminación del plural)."""
    nombre = plural(servicio_)
    primera = nombre.split(" ")[0] if nombre else ""
    return PREGUNTA_CANTIDAD_DE.format(cuantos="Cuántas" if primera.endswith(("as", "es")) and not
                                       primera.endswith(("ores", "ones")) and primera not in _MASCULINOS_ES
                                       else "Cuántos", trabajo=nombre)


_MASCULINOS_ES = frozenset({"lavamanos", "mesones", "muebles", "closets", "tanques", "calentadores", "inodoros",
                            "pisos", "techos", "baños", "lavaplatos", "gabinetes", "postes", "puentes"})


def plural(servicio_: dict) -> str:
    """«ventanas», «puertas», «instalaciones de sanitario»: el nombre sin
    artículo, con la primera palabra en plural (para «4 ventanas»)."""
    from . import estimado_referencial as er
    nombre = re.sub(r"\s*\([^)]*\)", "", er._nombre_ficha(servicio_))
    nombre = re.sub(r"^(?:el|la|los|las)\s+", "", nombre.strip())
    # «Instalación de sanitario» -> «sanitarios» (lo que se cuenta es la pieza).
    # N46b: también «Instalación/cambio de ventana en aluminio» -> «ventanas en aluminio».
    nombre = re.sub(r"^(?:instalaci[oó]n|cambio|reparaci[oó]n|arreglo|suministro)"
                    r"(?:\s*/\s*(?:instalaci[oó]n|cambio|reparaci[oó]n|arreglo|suministro))?\s+de(?:l| la| el)?\s+",
                    "", nombre, flags=re.IGNORECASE)
    if not nombre:
        return "unidades"
    primera, _, resto = nombre.partition(" ")
    if primera.endswith("s"):
        plural_ = primera
    elif primera.endswith("ión"):
        plural_ = primera[:-3] + "iones"
    elif primera.endswith("ón"):
        plural_ = primera[:-2] + "ones"  # N46: «mesón» -> «mesones»
    elif primera[-1:] in "aeiouáéó":
        plural_ = primera + "s"
    else:
        plural_ = primera + "es"
    return f"{plural_} {resto}".strip()


def _firma_dato(servicio_: dict) -> str:
    medida = _medida_numerica(servicio_) or {}
    cantidad = (servicio_.get("cantidad") or {}).get("valor") if ce.sabido(servicio_.get("cantidad")) else None
    return f"{medida.get('valor')}|{medida.get('unidad')}|{cantidad}|{(servicio_.get('dimension') or {}).get('lados')}"


def _reconocer(estado: dict, servicio_: dict) -> None:
    """Lo anotado por estas reglas (o ya dicho al cliente): un «ya te dije»
    lo repite; una medida que puso otra capa sin decirla («detalles») no."""
    reconocidas = dict(estado.get("medidas_reconocidas") or {})
    reconocidas[servicio_["clave"]] = _firma_dato(servicio_)
    estado["medidas_reconocidas"] = reconocidas


def _reconocida(estado: dict, servicio_: dict) -> bool:
    medida = servicio_.get("medida") or {}
    if (estado.get("medidas_reconocidas") or {}).get(servicio_["clave"]) == _firma_dato(servicio_):
        return True
    # Una medida de otra regla del conductor (con la frase del cliente) cuenta;
    # la que dedujo la ficha de detalles en este mismo turno, no.
    return bool(_tiene_dato(servicio_)) and medida.get("evidencia") != "detalles"


def _cada(dimension: Optional[dict]) -> str:
    return " cada una" if (dimension or {}).get("por_unidad") else ""


def describir(servicio_: dict) -> str:
    """«4 de la ventana de unos 2 × 6 m (12 m² cada una)», «la reja, 6 m de
    largo (3 m de alto)», «el enchape de cerámica, unos 18 m²»."""
    nombre = _nombre(servicio_)
    medida = _medida_numerica(servicio_)
    dimension = servicio_.get("dimension") or {}
    cantidad = servicio_.get("cantidad")
    partes = []
    if ce.sabido(cantidad):
        n = int(cantidad["valor"])
        partes.append(f"{n} {plural(servicio_) if n > 1 else re.sub(r'^(?:el|la) ', '', nombre)}")
    else:
        partes.append(nombre)
    if dimension.get("lados"):
        lados = " × ".join(mc.num(x) for x in dimension["lados"])
        extra = f" ({mc.num(dimension['m2'])} m²{_cada(dimension)})" if dimension.get("m2") else ""
        partes.append(f"de unos {lados} m{extra}")
    elif medida and medida.get("unidad") == "m2":
        partes.append(f"unos {mc.num(medida['valor'])} m²")
    if medida and medida.get("unidad") == "ml":
        alto = f" ({mc.num(dimension['alto'])} m de alto)" if dimension.get("alto") else ""
        partes.append(f"{mc.num(medida['valor'])} m de largo{alto}")
    if len(partes) > 1 and not ce.sabido(cantidad):
        return f"{partes[0]}, {' '.join(partes[1:])}"
    return " ".join(partes)


def resumen_ficha(estado: dict) -> str:
    """«Tengo anotado: la reja, 6 m de largo (3 m de alto).»"""
    servicios = [s for s in estado["servicios"] if ce.sabido(s.get("tipo"))]
    if not servicios:
        return ""
    from . import conductor
    return "Tengo anotado: " + conductor._lista([describir(s) for s in servicios]) + "."


# La misma pregunta de medida con otra redacción (si la anterior ya era esa).
OTRA_FORMA = {
    "¿Más o menos cuánto mide? Si no lo sabes, lo medimos en la visita.":
        "¿Tienes una medida aproximada, por ejemplo «3 por 4 metros»? Si no, la tomamos en la visita.",
    "¿Más o menos cuántos metros de largo son? Si no lo sabes, lo medimos en la visita.":
        "¿Tienes el largo aproximado, por ejemplo «6 metros»? Si no, lo tomamos en la visita.",
}


def siguiente(sesion, capa: dict, estado: dict, texto: str) -> dict:
    """La respuesta con la pregunta siguiente de las reglas."""
    from . import conductor
    texto, botones = conductor._con_pregunta_siguiente(sesion, capa, estado, texto)
    if not texto.strip().endswith("?") and ce.sabe(estado, "servicio") and not vd.faltan_minimos(estado) \
            and (estado.get("oferta") or {}).get("estado") != "aceptada":
        texto = f"{texto.strip()} {cfg.PREGUNTA_SEGUIR}".strip()
        botones = conductor._ofrecer(estado)
        estado["oferta"] = {"estado": "pendiente", "firma": conductor._firma(estado), "turno": _turno(estado)}
    texto = texto.strip()
    ultima = vd.pregunta_final(capa.get("ultima") or "")
    if texto.endswith(cfg.PREGUNTA_SEGUIR) and ultima and vd.misma_pregunta(vd.norm(cfg.PREGUNTA_SEGUIR), ultima):
        texto = texto[: -len(cfg.PREGUNTA_SEGUIR)] + cfg.PREGUNTA_SEGUIR_OTRA
    for pregunta, otra in OTRA_FORMA.items():
        if texto.endswith(pregunta) and ultima and vd.misma_pregunta(vd.pregunta_final(pregunta), ultima):
            texto = texto[: -len(pregunta)] + otra  # nunca la misma pregunta dos turnos seguidos
            break
    conductor._guardar(sesion, capa, estado)
    return {"respuesta": texto, "options": botones, "selector": None}


# ---------------------------------------------------------------------------
# Entrada
# ---------------------------------------------------------------------------
def _marcar_molestia(sesion, capa: dict, estado: dict, crudo: str, norm: str) -> None:
    """Recuerda si el turno anterior también fue un reclamo: la segunda queja
    seguida la atiende la escalera de siempre (ofrece una persona)."""
    from . import conductor, invariantes
    molesto = bool(RECLAMO.search(norm)) or invariantes.es_molestia(crudo)
    estado["molestia_seguida"] = bool(molesto and estado.get("molestia_turno") == _turno(estado) - 1)
    if molesto:
        estado["molestia_turno"] = _turno(estado)
        conductor._guardar(sesion, capa, estado)


def atender_exploracion(sesion, capa: dict, estado: dict, crudo: str) -> Optional[dict]:
    """Las reglas N45 de la exploración (ver la guía). None: sigue el turno."""
    if not crudo or crudo.startswith("__") or getattr(sesion, "en_arbol", False) \
            or getattr(sesion, "en_contacto", False):
        return None
    norm = _norm(crudo)
    _marcar_molestia(sesion, capa, estado, crudo, norm)
    for regla in (_proyecto_grande, _confianza, _precios_en_general, _parte_del_paquete, _confirmacion_pendiente, _explicar, _si_a_medida,
                  _presupuesto_y_plazo, _medida_del_mensaje, _reclamo):
        respuesta = regla(sesion, capa, estado, crudo, norm)
        if respuesta is not None:
            return respuesta
    return None


# N46 (2d) -------------------------------------------------------------------
# «¿De qué servicios sí me pueden dar precio?», «¿qué precios manejan?»: sí,
# rangos de referencia de casi todos los trabajos (documento 04).
PRECIOS_EN_GENERAL = ("Sí: te damos rangos de referencia de casi todos nuestros trabajos, y el valor final lo "
                      "confirmamos en la visita técnica, que es gratuita. ¿Cuál trabajo te interesa? Por ejemplo, "
                      "pintura, enchape, pisos, cielo raso o remodelación de baño.")
PRECIOS_EN_GENERAL_FICHA = ("Sí: te damos rangos de referencia de casi todos nuestros trabajos. Para lo que me "
                            "contaste:")
_PRECIOS_GENERAL = re.compile(
    r"\b(?:de )?(?:que|cuales) (?:servicios|trabajos|cosas) (?:si )?(?:me |nos )?(?:pueden|puedes|podrian|dan|das|"
    r"tienen|manejan)\b.*\b(?:precios?|valor(?:es)?|cotizar)\b"
    r"|\b(?:que|cuales) precios (?:manejan|tienen|dan|hay|cobran)\b"
    r"|\b(?:me|nos) (?:dan|das|pueden dar|puedes dar|podrian dar|dan aqui) (?:los |unos |un |el )?"
    r"(?:precios?|valores|tarifas|rangos?)\b"
    r"|\b(?:dan|manejan|tienen|hay) (?:precios|tarifas|una lista de precios|lista de precios)"
    r"(?: aqui| por aqui| por aca| por el chat| en el chat| de referencia)?(?:$|\b)"
    r"|\blista de precios"
    # N46 (2d): «¿cuáles son sus precios?», «precios?», «¿cuánto cobran?»,
    # «¿cuánto cuestan sus servicios?» (sin nombrar un trabajo).
    r"|\bcuales son (?:sus|los|tus|las) (?:precios|tarifas|valores)\b"
    r"|^(?:y |hola |buenas )?(?:los |sus )?(?:precios|tarifas)\s*$"
    r"|\bcuanto cobran(?: ustedes)?\s*$"
    r"|\bcuanto (?:cuestan|valen|cobran por) (?:sus|los|tus) (?:servicios|trabajos)\b")


def _precios_en_general(sesion, capa, estado, crudo, norm) -> Optional[dict]:
    from . import conductor
    from . import precio_servicio as ps
    if not _PRECIOS_GENERAL.search(norm) or ps.menciones(crudo, estado, referente=False):
        return None
    traza_turno.marcar_decision(1, "precio", "precios_en_general", campos=[])
    texto, _ = conductor._texto_precio(estado)
    if texto:
        return siguiente(sesion, capa, estado, f"{PRECIOS_EN_GENERAL_FICHA} {texto}")
    conductor._marcar_precio(estado)
    conductor._guardar(sesion, capa, estado)
    return {"respuesta": PRECIOS_EN_GENERAL, "options": None, "selector": None}


# N46 (2g) -------------------------------------------------------------------
# Baño o cocina integral (paquetes 22 y 23 del 04): la primera respuesta da el
# rango del paquete y pregunta si lo quiere completo o solo una parte.
CLAVES_PAQUETE = frozenset({"bano_cocina_integral:22", "bano_cocina_integral:23"})
PREGUNTA_PAQUETE = "¿Quieres cotizar el paquete completo o solo una parte?"
SENT_PAQUETE_COMPLETO, SENT_PAQUETE_PARTE = "__paquete_completo__", "__paquete_parte__"
BOTONES_PAQUETE = ({"label": "El paquete completo", "value": SENT_PAQUETE_COMPLETO},
                   {"label": "Solo una parte", "value": SENT_PAQUETE_PARTE})
PAQUETE_COMPLETO = "Listo, el paquete completo; el tamaño exacto lo medimos en la visita."
PREGUNTA_PARTE = ("¿Qué parte quieres hacer? Por ejemplo, el enchape, el cambio del sanitario o la ducha, o los "
                  "muebles.")
PAQUETE_PARTE = f"Listo. {PREGUNTA_PARTE}"
_COMPLETO = re.compile(r"^(?:si|sí|claro|dale|listo|ok|bueno|de una)?[,\s]*(?:el |todo el )?(?:paquete )?"
                       r"(?:completo|todo|toda|entero|integral|todo completo)\b")
_PARTE = re.compile(r"\b(?:solo|solamente|nada mas|unicamente) (?:una |un )?(?:parte|pedazo|algo)\b|"
                    r"^(?:una|solo una) parte\b|\bno (?:todo|el paquete|completo)\b")


def _parte_del_paquete(sesion, capa, estado, crudo, norm) -> Optional[dict]:
    """Tras PREGUNTA_PARTE, «el enchape de las paredes» (sin verbo) es el
    trabajo que quiere: se detecta como si dijera «quiero …»."""
    from . import conductor
    from . import servicios_reglas as sr
    if not (capa.get("ultima") or "").rstrip().endswith(PREGUNTA_PARTE) or sr.detectar(crudo):
        return None
    texto = f"quiero {crudo}"
    if not sr.detectar(texto):
        return None
    deteccion = conductor._servicios_por_reglas(sesion, capa, estado, texto, _norm(texto))
    if deteccion.get("respuesta") is not None:
        return deteccion["respuesta"]
    return siguiente(sesion, capa, estado, "Listo.")


def es_paquete(servicio_: Optional[dict]) -> bool:
    from . import estimado_referencial as er
    if not servicio_ or servicio_.get("libre"):
        return False
    claves, claro, _ = er.claves_del_servicio(servicio_)
    return bool(claro and claves and claves[0] in CLAVES_PAQUETE)


def preguntar_paquete(estado: dict, servicio_: Optional[dict]) -> bool:
    """¿Toca la pregunta del paquete? Una sola vez por servicio."""
    return (es_paquete(servicio_) and servicio_.get("clave") not in (estado.get("paquetes") or {})
            and not ce.sabido(servicio_.get("medida")))


def pregunta_paquete(servicio_: dict, estado: Optional[dict] = None) -> str:
    """El rango del paquete (sin «¿Seguimos…?») y la pregunta. N51 (B7): si el
    cliente ya eligió en la oferta del estimado («¿paquete completo o solo una
    parte?»), su elección: completo -> el rango y la pregunta de seguir; parte
    -> «¿Qué parte quieres hacer?» (el paquete sale de la ficha)."""
    from . import estimado_referencial as er
    from . import formato_precios
    calculo = er.calcular(servicio_) if er.activo() else None
    rango = (formato_precios.texto([servicio_]) or er._nucleo(calculo["texto"])) if calculo else ""  # N51-A
    elegido = (estado or {}).pop("paquete_elegido", None)
    if elegido == "completo":
        estado.setdefault("paquetes", {})[servicio_["clave"]] = "completo"
        servicio_["medida"] = ce.campo({"valor": None, "unidad": None, "pendiente_visita": True}, ce.DICHO,
                                       "paquete completo")
        return f"{rango} {PAQUETE_COMPLETO} {cfg.PREGUNTA_SEGUIR}".strip()
    if elegido == "parte":
        estado.setdefault("paquetes", {})[servicio_["clave"]] = "parte"
        estado["servicios"] = [s for s in estado["servicios"] if s is not servicio_]
        return PREGUNTA_PARTE
    return f"{rango} {PREGUNTA_PAQUETE}".strip()


def respuesta_paquete(sesion, capa, estado, crudo, norm) -> Optional[dict]:
    """La respuesta a PREGUNTA_PAQUETE (escrita o con el botón)."""
    from . import conductor
    if not (capa.get("ultima") or "").rstrip().endswith(PREGUNTA_PAQUETE):
        return None
    servicio_ = next((s for s in estado["servicios"] if es_paquete(s)
                      and s.get("clave") not in (estado.get("paquetes") or {})), None)
    if servicio_ is None:
        return None
    limpio = norm.strip(" .!¡¿?")
    if crudo == SENT_PAQUETE_PARTE or _PARTE.search(limpio):
        estado.setdefault("paquetes", {})[servicio_["clave"]] = "parte"
        estado["servicios"] = [s for s in estado["servicios"] if s is not servicio_]
        estado["pendiente"] = None
        ce.espejo_idea(sesion, estado)
        conductor._guardar(sesion, capa, estado)
        traza_turno.marcar_decision(1, "paquete", "solo_una_parte", campos=["servicio"])
        return {"respuesta": PAQUETE_PARTE, "options": None, "selector": None}
    if crudo == SENT_PAQUETE_COMPLETO or _COMPLETO.search(limpio):
        estado.setdefault("paquetes", {})[servicio_["clave"]] = "completo"
        servicio_["medida"] = ce.campo({"valor": None, "unidad": None, "pendiente_visita": True}, ce.DICHO, crudo[:80])
        estado["pendiente"] = None
        ce.espejo_idea(sesion, estado)
        traza_turno.marcar_decision(1, "paquete", "completo", campos=["medida"])
        return siguiente(sesion, capa, estado, PAQUETE_COMPLETO)
    return None


# 8 -------------------------------------------------------------------------
# El objeto va justo después del verbo («pintar una reja», «pintarle el
# portón») o de «pintura de / para» («pintura de la reja»); «eso es de
# pintura, quiero saber de las rejas» no es pintar la reja.
_PINTA_METAL = re.compile(r"\b(?:pint(?:ar|arle|arles|en|e|o|amos|aria|arian|ada|ado)|pintura (?:de|para))\s+"
                          r"(?:la |el |las |los |una |un |unas |unos |mi |mis |esa |ese |esta |este )?"
                          r"(reja|rejas|porton|portones|baranda|barandas|barandal\w*|pasamanos|estructura metalica|"
                          r"estructuras metalicas)\b")
# N46 (7): decisión del dueño del 8-dic: UN servicio adicional, sin precio de
# referencia, para todas las variantes (reja, portón, baranda, reja de la
# ventana, anticorrosivo). No se activa con «instalar una reja nueva» ni
# «hacer un portón» (eso es fabricación: srv_rejas_portones).
NOMBRE_PINTURA_METAL = "Pintura de rejas, portones y estructuras metálicas"
METAL_SIN_PRECIO = ("La pintura de rejas, portones y estructuras metálicas es un servicio adicional: no tiene un "
                    "precio de referencia y se cotiza en la visita técnica, que es gratuita.")
_NOMBRE_METAL = {clave: NOMBRE_PINTURA_METAL for clave in (
    "reja", "rejas", "porton", "portones", "baranda", "barandas", "pasamanos", "estructura metalica",
    "estructuras metalicas")}
# «aplicar anticorrosivo a la reja», «pintura anticorrosiva para el portón».
_ANTICORROSIVO = re.compile(r"\b(?:anticorrosiv\w*|anti corrosiv\w*|antioxidante)\b")
CANONICO_PINTURA_METAL = "pintura_metal"
_REPARA = re.compile(r"\b(repar\w*|arregl\w*|cambi\w*)\b")
_VERBO_REPARA = {"repar": "reparar", "arregl": "arreglar", "cambi": "cambiar"}
NOTA_REPARAR = "El cliente pidió {verbo} (no una instalación nueva): {servicio}"


def pintura_de_metal(crudo: str) -> Optional[str]:
    """«pintar una reja», «pintar el portón», «pintar la baranda»: el
    catálogo no tiene pintura de estructuras metálicas, así que es un servicio
    libre «Pintura de reja» (nunca la reja, que es fabricación)."""
    norm = _norm(crudo)
    m = _PINTA_METAL.search(norm)
    if not m:
        return NOMBRE_PINTURA_METAL if _ANTICORROSIVO.search(norm) else None  # N46 (7)
    clave = m.group(1)
    if clave.startswith("barandal"):
        clave = "baranda"
    return _NOMBRE_METAL.get(clave)


def anotar_pintura_de_metal(estado: dict, crudo: str) -> Optional[dict]:
    nombre = pintura_de_metal(crudo)
    if not nombre or any(s.get("canonico_base") == CANONICO_PINTURA_METAL
                         and (s.get("tipo") or {}).get("valor") == nombre for s in estado["servicios"]):
        return None
    nuevo = ce.agregar_servicio(estado, nombre, ce.DICHO, crudo[:80])
    nuevo["libre"] = True
    nuevo["lineal"] = True
    nuevo["canonico_base"] = CANONICO_PINTURA_METAL
    estado["servicio_por_regla"] = estado.get("turnos")
    return nuevo


def nota_reparacion(estado: dict, nuevos: list, crudo: str) -> None:
    """«reparar un sanitario» cuando el catálogo solo tiene la instalación: el
    servicio del catálogo y, en observaciones, lo que pidió el cliente."""
    m = _REPARA.search(_norm(crudo))
    if not m:
        return
    verbo = next((v for k, v in _VERBO_REPARA.items() if m.group(1).startswith(k)), "reparar")
    for servicio_ in nuevos:
        nombre = str((servicio_.get("tipo") or {}).get("valor") or "")
        if re.match(r"instalaci[oó]n\b", nombre, re.IGNORECASE):
            servicio_["accion_cliente"] = verbo
            anotar_nota(estado, NOTA_REPARAR.format(verbo=verbo, servicio=nombre))


def cantidad_del_pedido(estado: dict, nuevos: list, crudo: str) -> None:
    """N45 (2c): «Quiero cambiar 3 puertas»: la cantidad del mismo mensaje
    para un trabajo por unidad (el número justo antes del nombre de la pieza).
    «un / una» no cuentan (es el artículo, no la cantidad)."""
    texto = mc.normalizar(crudo)
    for servicio_ in nuevos:
        if mc.unidad(servicio_) != "unidad" or ce.sabido(servicio_.get("cantidad")):
            continue
        raiz = _norm(plural(servicio_)).split(" ")[0][:5]
        if len(raiz) < 4:
            continue
        m = re.search(rf"\b(\d{{1,3}})\s+(?:\w+\s+)?{re.escape(raiz)}\w*", texto)
        if m and 1 <= int(m.group(1)) <= 200:
            servicio_["cantidad"] = ce.campo(int(m.group(1)), ce.DICHO, crudo[:80])
            servicio_["por_unidad"] = True
            _reconocer(estado, servicio_)


# 4 -------------------------------------------------------------------------
_PREGUNTA_CLIENTE = re.compile(r"\?|^(?:y\s+)?(?:que|como|cuando|cuanto|cuantos|cuantas|donde|cual|cuales|por que|"
                               r"quien|tienen|hacen|puedo|pueden|es|son|hay)\b")


def repite_lo_anotado(estado: dict, crudo: str) -> bool:
    """El mensaje repite algo que SÍ está en la ficha: un trabajo anotado o
    una medida o cantidad igual a la anotada."""
    from . import respuesta_servicios as rs
    if any(m.clave_ficha for m in rs.servicios_mencionados(crudo, estado)):
        return True
    lectura = mc.leer(crudo)
    cantidad = mc.cantidad_suelta(crudo) if lectura is None else lectura.cantidad
    return any(_tiene_dato(s) and _mismo_dato(s, lectura, cantidad) for s in estado["servicios"]
               if lectura is not None or cantidad)


def texto_de_respaldo(estado: dict, crudo: str) -> str:
    """N45 (4a): el texto del respaldo según la situación (nunca afirma algo
    que el estado no respalda)."""
    if repite_lo_anotado(estado, crudo):
        return cfg.YA_ANOTADO_CORTO
    if "?" in (crudo or "") or _PREGUNTA_CLIENTE.search(_norm(crudo)):
        return cfg.LO_CONFIRMA_EL_EQUIPO
    return cfg.NO_TE_ENTENDI


# 5 -------------------------------------------------------------------------
# Explicación de cada paso de la toma de datos (1-2 frases); después va la
# pregunta del paso (conductor._decidir_fase la agrega). Solo datos del flujo:
# ninguna promesa de plazos ni de canales.
EXPLICA_PASO = {
    "consentimiento": ("Te pido permiso para guardar tus datos de contacto (nombre, celular, correo y ubicación de "
                       "la obra) y usarlos solo para tu solicitud y la visita técnica. Si no aceptas, no guardamos "
                       "ningún dato."),
    "nombre": "Te pido tu nombre para saber a quién buscar cuando el equipo te contacte.",
    "telefono": ("El celular es para que el equipo te contacte y agende la visita técnica. Escríbelo con sus 10 "
                 "dígitos, por ejemplo 3001234567."),
    "correo": "El correo es para enviarte la cotización por escrito. Si no tienes, escribe «no tengo».",
    "ubicacion": "El mapa sirve para que el equipo sepa exactamente dónde queda la obra.",
    "municipio": "Te pregunto el municipio donde queda la obra, para saber a dónde va el equipo.",
    "zona": ("Te pregunto si la obra queda en la ciudad o en un pueblo (zona urbana) o en el campo, en una vereda "
             "(zona rural)."),
    "direccion": "Es la dirección de la obra, por ejemplo «Calle 5 # 10-20, barrio Centro».",
    "referencia": ("Una referencia es algo cerca de la obra que ayude a llegar, por ejemplo «frente al parque» o «casa "
                   "de rejas verdes»."),
    "horario": ("La visita técnica es cuando alguien del equipo va al lugar, toma medidas y revisa el estado para "
                "darte el precio exacto. Elige el horario que te sirva."),
}
_EXPLICAME = re.compile(r"^(?:ah\s+|y\s+|pero\s+|perdon\s+|disculpe?\s+)?(?:como asi|que es eso|que es esto|que es|"
                        r"no entiendo|no entendi|no le entiendo|no te entiendo|como se usa|como funciona|como hago|"
                        r"expli[cq]\w*|que significa|a que te refieres|a que se refiere|"
                        r"como es eso|que quiere decir|no se que es eso|no se como)\b")


def explicar_paso(sesion, capa: dict, estado: dict, paso: str, crudo: str) -> Optional[dict]:
    """N45 (5): «cómo así / qué es eso / no entiendo / cómo se usa /
    explíqueme» en un paso de la toma de datos: la explicación del paso (la
    pregunta del paso la agrega conductor._decidir_fase)."""
    norm = _norm(crudo)
    if paso not in EXPLICA_PASO or not crudo or crudo.startswith("__") or len(norm.split()) > 9 \
            or not _EXPLICAME.match(norm):
        return None
    traza_turno.marcar_decision(1, "explica_paso", paso, campos=[])
    return {"respuesta": EXPLICA_PASO[paso], "options": None, "selector": None}


# 10 ------------------------------------------------------------------------
VUELVE_AL_PROYECTO = "Listo, volvemos a tu proyecto; lo que me contaste sigue anotado."


def retomar_proyecto(sesion, capa: dict) -> dict:
    """N45 (10): desde el contacto con una persona, de vuelta al proyecto con
    la ficha intacta y la pregunta siguiente de las reglas."""
    from . import conductor
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    traza_turno.marcar_decision(1, "vuelve_al_proyecto", "contacto_persona", campos=[])
    if not estado["servicios"]:
        conductor._guardar(sesion, capa, estado)
        return {"respuesta": f"{VUELVE_AL_PROYECTO} {cfg.SIN_SERVICIOS}", "options": None, "selector": None}
    return siguiente(sesion, capa, estado, VUELVE_AL_PROYECTO)


# 9 -------------------------------------------------------------------------
# N46 (6, c109): «bodega» sola o con un verbo de construir («quiero hacer una
# bodega»); no «pintar la bodega» ni «arreglar el piso de la bodega».
_BODEGA = re.compile(r"^(?:una |la )?bodegas?\s*$|\b(?:hacer|construir|levantar|montar|edificar)\w*\s+"
                     r"(?:(?:una|un|la|el|mi|nuestra)\s+)?(?:nueva\s+)?bodegas?\b")


def es_proyecto_grande(norm: str) -> bool:
    if _PREGUNTA_EXPERIENCIA.search(norm):
        return False
    return bool(_GRANDE.search(norm) or _BODEGA.search(re.sub(r"[^\w\s]", " ", norm).strip()))


def _proyecto_grande(sesion, capa, estado, crudo, norm) -> Optional[dict]:
    from . import meta_intencion
    if not es_proyecto_grande(norm):
        return None
    from . import conductor
    conductor._persona_forzada.set(True)  # el cliente necesita al dueño: el botón va aunque se haya ofrecido
    if estado.get("proyecto_grande") is not None:
        # Ya se dijo: lo demás del mensaje no se pregunta (ni medidas técnicas).
        return {"respuesta": "Lo tengo anotado para que lo revise el dueño de p8. ¿Quieres hablar con una persona "
                             "del equipo o seguimos con tus datos?",
                "options": [meta_intencion.boton_persona(), {"label": "Seguir con mis datos",
                                                              "value": cfg.SENT_SEGUIR_DATOS}], "selector": None}
    estado["proyecto_grande"] = _turno(estado)
    if not ce.sabe(estado, "servicio"):
        nuevo = ce.agregar_servicio(estado, "Proyecto grande o institucional", ce.DICHO, "proyecto grande")
        nuevo["libre"] = True
        nuevo["medida"] = ce.campo({"valor": None, "unidad": None, "pendiente_visita": True}, ce.DICHO,
                                   "por definir con el dueño")
    anotar_nota(estado, NOTA_PROYECTO_GRANDE)
    from . import conductor
    conductor._persona_ok.set(True)
    estado["pendiente"] = None
    conductor._guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "proyecto_grande", "persona_o_datos", campos=["servicio"])
    return {"respuesta": PROYECTO_GRANDE,
            "options": [meta_intencion.boton_persona(), {"label": "Seguir con mis datos", "value": cfg.SENT_SEGUIR_DATOS}],
            "selector": None}


# N46b (6, c134): «cuánto cuesta construir una casa»: tras los rangos por
# etapa (estimado_referencial.POR_ETAPAS), la recomendación de hablar con una
# persona y los botones de N45, como la bodega. Una sola vez por conversación.
OBRA_NUEVA_PERSONA = ("Para un proyecto de ese tamaño te recomiendo hablar con una persona del equipo; si prefieres, "
                      "seguimos con tus datos para que te contacten.")
_MARCA_POR_ETAPAS = "se cotiza por etapas, con materiales"
_FIN_REFERENCIA = "que es gratuita."


def obra_nueva_con_persona(sesion, capa: dict, respuesta: dict) -> Optional[dict]:
    """La respuesta con la recomendación en lugar de la pregunta siguiente, o
    None si no trae los rangos por etapa o ya se recomendó."""
    from . import conductor, meta_intencion
    texto = (respuesta or {}).get("respuesta") or ""
    if _MARCA_POR_ETAPAS not in texto:
        return None
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    if estado.get("proyecto_grande") is not None:
        return None
    fin = texto.find(_FIN_REFERENCIA, texto.find(_MARCA_POR_ETAPAS))
    base = texto[:fin + len(_FIN_REFERENCIA)] if fin >= 0 else texto
    estado["proyecto_grande"] = _turno(estado)
    anotar_nota(estado, NOTA_PROYECTO_GRANDE)
    estado["pendiente"] = None
    conductor._persona_forzada.set(True)
    conductor._persona_ok.set(True)
    conductor._guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "obra_nueva_persona", "persona_o_datos", campos=[])
    return {**respuesta, "respuesta": f"{base} {OBRA_NUEVA_PERSONA}",
            "options": [meta_intencion.boton_persona(), {"label": "Seguir con mis datos",
                                                        "value": cfg.SENT_SEGUIR_DATOS}],
            "selector": None}


# 11 ------------------------------------------------------------------------
def es_pregunta_confianza(norm: str) -> bool:
    return bool(_PREGUNTA_EXPERIENCIA.search(norm))


def _aprobada(ident: str) -> str:
    from . import conocimiento
    for entrada in conocimiento.entradas():
        if entrada.get("id") == ident and entrada.get("estado") == conocimiento.APROBADO:
            return conocimiento.texto_aprobado(entrada)
    return ""


def ciudad_preguntada(norm: str) -> Optional[str]:
    """N46 (4b): la ciudad de «¿han trabajado en X?» (clave normalizada), o
    None. Primero la lista conocida; si no, el municipio exacto del DIVIPOLA."""
    ciudad = _CIUDAD.search(norm)
    if ciudad:
        clave = ciudad.group(1)
        return "santander de quilichao" if clave == "quilichao" else clave
    lugar = _EN_LUGAR.search(re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", norm)).strip())
    if not lugar:
        return None
    from .rules import municipios
    from .rules import regex_validators as rv
    texto_lugar = re.sub(r"^(?:el|la|los|las|un|una)\s+", "", lugar.group(1).strip())
    resultado = municipios.resolver(texto_lugar)
    if resultado.estado != "exacto":
        return None
    nombre = rv.normalizar(municipios.nombre(resultado.codigos[0]))
    # Solo el nombre mismo («pasto»), nunca un alias lejano («el sena»).
    return nombre if nombre.split(" (")[0] == texto_lugar else None


def texto_ciudad(clave: str) -> str:
    """«Sí, hemos trabajado en Bogotá: …» (01 y 03) o «se evalúa caso a caso»."""
    if clave in CIUDADES_PORTAFOLIO:
        nombre, ejemplo = CIUDADES_PORTAFOLIO[clave]
        return CIUDAD_SI.format(ciudad=nombre, ejemplo=f": {ejemplo}" if ejemplo else "")
    from .rules import municipios
    resultado = municipios.resolver(clave)
    nombre = municipios.nombre(resultado.codigos[0]) if resultado.estado == "exacto" else clave.title()
    return CIUDAD_CASO_A_CASO.format(ciudad=nombre)


def boton_proyectos() -> dict:
    """N46 (4d): botón-enlace a la página de proyectos (chat.js lo pinta como
    enlace y abre en la misma pestaña; la conversación se conserva)."""
    try:
        from django.urls import reverse
        ruta = reverse("projects")
    except Exception:  # noqa: BLE001 — sin URLconf (pruebas aisladas)
        ruta = "/proyectos/"
    href = ruta + ANCLA_PROYECTOS
    return {"label": ETIQUETA_PROYECTOS, "value": href, "href": href}


def texto_confianza(norm: str, ya_dicho: bool = False) -> str:
    """N46 (4b, 4c): la ciudad, los batallones o «¿cuántas obras?» con una
    respuesta corta; el bloque completo del portafolio (entrada aprobada
    «experiencia») sale UNA sola vez; después, solo los enlaces."""
    ciudad = ciudad_preguntada(norm)
    if ciudad:
        return texto_ciudad(ciudad)
    if _BATALLON.search(norm):
        return BATALLONES
    if _CUANTAS_OBRAS.search(norm):
        return CUANTAS_OBRAS
    if ya_dicho:
        return CONFIANZA_OTRA_VEZ
    return CONFIANZA_CORTA  # N49 (3)


def _confianza(sesion, capa, estado, crudo, norm) -> Optional[dict]:
    from . import conductor, meta_intencion
    if not es_pregunta_confianza(norm):
        return None
    texto = texto_confianza(norm, ya_dicho=bool(estado.get("confianza_dicha")))
    if CONFIANZA_CORTA in texto:
        estado["confianza_dicha"] = True  # N46 (4c): el bloque completo, una sola vez
    botones = [boton_proyectos()]  # N46 (4d)
    if not conductor.persona_reciente(capa):
        conductor._persona_ok.set(True)
        botones.append(meta_intencion.boton_persona())
    conductor._guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "confianza", "aprobada", campos=[])
    if ce.sabe(estado, "servicio"):
        respuesta = siguiente(sesion, capa, estado, texto)
        if botones:
            respuesta["options"] = (respuesta.get("options") or []) + botones
        return respuesta
    return {"respuesta": f"{texto} {cfg.SIN_SERVICIOS}", "options": botones, "selector": None}


# 3 -------------------------------------------------------------------------
def _confirmacion_pendiente(sesion, capa, estado, crudo, norm) -> Optional[dict]:
    pendiente = estado.get("confirma_medida") or {}
    if not pendiente:
        return None
    estado["confirma_medida"] = None  # una sola vez
    if int(pendiente.get("turno", -9)) != _turno(estado) - 1:
        return None
    servicio_ = next((s for s in estado["servicios"] if s["clave"] == pendiente.get("servicio")), None)
    if servicio_ is None:
        return None
    cada = " cada una" if pendiente.get("por_unidad") else ""
    if _SI.match(norm):
        traza_turno.marcar_decision(1, "medida_poco_creible", "confirmada", campos=["medida"])
        return siguiente(sesion, capa, estado, MEDIDA_CONFIRMADA.format(m2=mc.num(pendiente["m2"]), cada=cada))
    from .rules import regex_validators as rv
    if rv.es_no_se(crudo) and not mc.leer(crudo):
        lados = (" × ".join(mc.num(x) for x in pendiente.get("lados") or []) + " m, ") if pendiente.get("lados") else ""
        anotar_nota(estado, NOTA_MEDIDA_DUDOSA.format(lados=lados, m2=mc.num(pendiente["m2"]), cada=cada))
        servicio_["medida"] = ce.campo({"valor": None, "unidad": None, "pendiente_visita": True}, ce.DICHO,
                                       "por confirmar en la visita")
        servicio_.pop("dimension", None)
        traza_turno.marcar_decision(1, "medida_poco_creible", "por_confirmar", campos=["medida"])
        return siguiente(sesion, capa, estado, MEDIDA_POR_CONFIRMAR)
    if _NO.match(norm):
        servicio_["medida"] = None
        servicio_.pop("dimension", None)
        estado["pendiente"] = {"campo": "medida", "texto": PIDE_OTRA_MEDIDA, "retomas": 0,
                               "servicio": servicio_["clave"]}
        from . import conductor
        conductor._guardar(sesion, capa, estado)
        return {"respuesta": PIDE_OTRA_MEDIDA, "options": None, "selector": None}
    lectura = mc.leer(crudo)
    if lectura is not None:
        servicio_["medida"] = None  # otras medidas: reemplazan (las lee _medida_del_mensaje)
        servicio_.pop("dimension", None)
        if pendiente.get("por_unidad"):
            servicio_.pop("cantidad", None)
        estado["pendiente"] = {"campo": "medida", "texto": "", "retomas": 0, "servicio": servicio_["clave"]}
    return None


# 2e ------------------------------------------------------------------------
def _objetivo_de_la_pregunta(estado: dict, capa: dict) -> Optional[dict]:
    from . import conductor
    pendiente = estado.get("pendiente") or {}
    if pendiente.get("servicio"):
        encontrado = next((s for s in estado["servicios"] if s["clave"] == pendiente["servicio"]), None)
        if encontrado is not None:
            return encontrado
    nombrado = conductor._servicio_de_la_pregunta(estado, capa, estado["servicios"])
    if nombrado is not None:
        return nombrado
    sin_dato = [s for s in estado["servicios"] if not _tiene_dato(s)]
    if sin_dato:
        return sin_dato[0]
    return ce.servicio_actual(estado)


def pregunto_medida(estado: dict, capa: dict) -> bool:
    ultima = vd.pregunta_final(capa.get("ultima") or "")
    pendiente = (estado.get("pendiente") or {}).get("campo")
    return pendiente in ("medida", "cantidad") or bool(
        ultima and (vd.PIDE_CAMPO["medida"].search(ultima) or vd.PIDE_CAMPO["cantidad"].search(ultima)
                    or re.search(r"\b(?:cuant[oa]s?|medida|mide|largo|metros)\b", ultima)))


def _explicar(sesion, capa, estado, crudo, norm) -> Optional[dict]:
    if not NO_ENTIENDE.match(norm) or not estado["servicios"]:
        return None
    ultima = capa.get("ultima") or ""
    if cfg.PREGUNTA_SEGUIR in ultima or cfg.PREGUNTA_SEGUIR_OTRA in ultima:
        traza_turno.marcar_decision(1, "explica", "seguir", campos=[])
        from . import conductor
        estado["oferta"] = {"estado": "pendiente", "firma": conductor._firma(estado), "turno": _turno(estado)}
        conductor._guardar(sesion, capa, estado)
        return {"respuesta": f"{EXPLICA_SEGUIR} {cfg.PREGUNTA_SEGUIR}", "options": conductor._ofrecer(estado),
                "selector": None}
    if not pregunto_medida(estado, capa):
        return None
    objetivo = _objetivo_de_la_pregunta(estado, capa) or {}
    unidad = mc.unidad(objetivo)
    from . import conductor
    if unidad == "ml":
        texto = EXPLICA_MEDIDA_LINEAL.format(trabajo=_nombre(objetivo))
    elif unidad == "unidad":
        texto = EXPLICA_CANTIDAD
    else:
        texto = EXPLICA_MEDIDA_M2
    traza_turno.marcar_decision(1, "explica", "medida", campos=[])
    conductor._guardar(sesion, capa, estado)
    # La misma pregunta, otra vez al final (sin su cola «Si no lo sabes…», que
    # ya va en la explicación).
    preguntas = re.findall(r"¿[^¿?]*\?", ultima)
    final = preguntas[-1] if preguntas else ""
    return {"respuesta": f"{texto} {final}".strip(), "options": None, "selector": None}


def _si_a_medida(sesion, capa, estado, crudo, norm) -> Optional[dict]:
    """«Sí, por favor» a «¿Más o menos cuánto mide?»: la pregunta con un
    ejemplo (nunca el flujo antiguo, que volvía a pedir el trabajo)."""
    from . import conductor, preguntas_turno
    if preguntas_turno.si_o_no(crudo) != "si" or not estado["servicios"] or not pregunto_medida(estado, capa) \
            or conductor.es_avance(norm):
        return None  # «dale», «sigamos»: avanzar (la medida queda por medir en la visita)
    objetivo = _objetivo_de_la_pregunta(estado, capa)
    if objetivo is None or _tiene_dato(objetivo):
        return None
    unidad = mc.unidad(objetivo)
    campo = "cantidad" if unidad == "unidad" else "medida"
    if unidad == "unidad":
        pregunta = pregunta_cantidad(objetivo)
    elif unidad == "ml":
        pregunta = PREGUNTA_LINEAL_DE.format(trabajo=_nombre(objetivo))
    else:
        pregunta = PIDE_MEDIDA_EJEMPLO
    estado["pendiente"] = {"campo": campo, "texto": pregunta, "retomas": 0, "servicio": objetivo["clave"]}
    conductor._guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "si_a_medida", campo, campos=[])
    return {"respuesta": pregunta, "options": None, "selector": None}


def quitar_pregunta_de_trabajo(sesion, capa: dict, estado: dict, resultado: dict) -> dict:
    """N45 (1c), guarda final del turno (conductor.despues): con un trabajo en
    la ficha ninguna respuesta vuelve a pedir el trabajo, venga de donde venga
    (el modelo, el flujo antiguo, una variante); va la pregunta siguiente."""
    from . import contacto_persona
    from . import conductor_modos as modos
    reply = (resultado or {}).get("reply") or ""
    if not reply or not vd.pregunta_de_trabajo(reply) or not ce.sabe(estado, "servicio"):
        return resultado
    if contacto_persona.activo(capa) or getattr(sesion, "en_contacto", False):
        # En el contacto con una persona o la toma de datos: solo se quita la
        # frase (la pregunta del paso la pone su flujo).
        texto = vd.sin_pregunta_de_trabajo(reply)
        return {**resultado, "reply": texto} if texto else resultado
    if getattr(sesion, "finalizada", False) or getattr(sesion, "en_arbol", False) \
            or estado["modo"] in (modos.CONTACTO, modos.ENVIADA, modos.CERRADA):
        return resultado
    texto = vd.sin_pregunta_de_trabajo(reply)
    nuevo = siguiente(sesion, capa, estado, texto)
    traza_turno.marcar_decision(1, "pregunta_trabajo_ya_conocido", "pregunta_siguiente", campos=[])
    capa["ultima"] = nuevo["respuesta"]
    return {**resultado, "reply": nuevo["respuesta"], "options": nuevo.get("options")}


# 7 -------------------------------------------------------------------------
_PALABRA_MONTO = {"un": 1, "medio": 0.5, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
                  "ocho": 8, "nueve": 9, "diez": 10, "veinte": 20, "cincuenta": 50, "cien": 100, "doscientos": 200,
                  "trescientos": 300, "quinientos": 500}


def monto(texto: str) -> Optional[int]:
    """«1 millón» -> 1000000; «1.500.000» -> 1500000; «500 mil» -> 500000."""
    norm = _norm(texto).replace(" $", " ")
    while re.search(r"(\d) (\d{3})(?!\d)", norm):
        norm = re.sub(r"(\d) (\d{3})(?!\d)", r"\1\2", norm)  # «$500.000» -> «500 000» -> «500000»
    m = _PRESUPUESTO.search(norm)
    if not m:
        return None
    crudo = m.group(1).strip()
    medio = crudo.endswith("y medio")
    crudo = crudo.replace(" y medio", "")
    partes = crudo.split()
    numero_txt = partes[0]
    escala_txt = partes[1] if len(partes) > 1 else ""
    if numero_txt in _PALABRA_MONTO:
        numero = float(_PALABRA_MONTO[numero_txt])
    else:
        limpio = numero_txt.replace(".", "").replace(",", "") if re.search(r"[.,]\d{3}\b", numero_txt) \
            else numero_txt.replace(",", ".")
        mm = re.match(r"^(\d+(?:\.\d+)?)(millones|millon|mil|k|m|palos)?$", limpio)
        if not mm:
            return None
        numero = float(mm.group(1))
        escala_txt = escala_txt or (mm.group(2) or "")
    escala = {"millones": 1_000_000, "millon": 1_000_000, "palos": 1_000_000, "m": 1_000_000, "mil": 1_000,
              "k": 1_000}.get(escala_txt, 1)
    if medio:
        numero += 0.5
    valor = int(round(numero * escala))
    # Sin escala, solo cifras completas en pesos (nunca «tengo 2 baños»).
    if escala == 1 and valor < 50_000:
        return None
    return valor if 50_000 <= valor <= 50_000_000_000 else None


def pesos(valor: int) -> str:
    return "$" + f"{valor:,}".replace(",", ".")


def fecha_deseada(norm: str) -> Optional[str]:
    m = _FECHA_DESEADA.search(norm)
    if not m:
        return None
    clave = m.group(1)
    return _FECHAS_FIJAS.get(clave, clave)


def pide_plazo(norm: str) -> bool:
    return bool(_PIDE_PLAZO.search(norm))


def _presupuesto_y_plazo(sesion, capa, estado, crudo, norm) -> Optional[dict]:
    """Punto 7: el presupuesto y la fecha van a observaciones; la pregunta del
    plazo, por reglas. Antes, el trabajo del mismo mensaje ya quedó anotado
    (servicios_por_reglas corre primero)."""
    from . import conductor
    valor = monto(crudo)
    fecha = fecha_deseada(norm)
    plazo = pide_plazo(norm)
    if valor is None and fecha is None and not plazo:
        return None
    partes = []
    if plazo and not estado["servicios"] and not estado.get("fase_datos"):
        # N48 (7c): «¿cuánto se demora hacer una casa desde cero?» nombra UN
        # trabajo: se anota como la pregunta de precio (N46b, 2), y sigue su
        # pregunta (nunca «¿Qué trabajo tienes en mente?»).
        sin_plazo = re.sub(r"^\s*(?:en|para|de)\s+", "", _PIDE_PLAZO.sub(" ", norm)).strip(" ?")
        conductor._anotar_de_la_pregunta(estado, sin_plazo, crudo)
    if valor is not None:
        anotar_nota(estado, NOTA_PRESUPUESTO.format(valor=pesos(valor)))
        partes.append(PRESUPUESTO_ANOTADO)
    if plazo:
        partes.append(PLAZO_RESPUESTA)
    if fecha is not None:
        anotar_nota(estado, NOTA_FECHA.format(fecha=fecha))
        partes.append(FECHA_ANOTADA.format(fecha=fecha))
    texto = " ".join(partes)
    if conductor.pide_precio(norm) and not conductor._precio_de_otra_cosa(norm):
        # «¿cuánto se demoran y cuánto cuesta enchapar…?»: el precio también, por reglas.
        from . import precio_servicio as ps
        menciones = ps.menciones(crudo, estado)
        precio = ps.texto(estado, menciones) if menciones else (conductor._texto_precio(estado)[0] or "")
        texto = f"{precio or cfg.PRECIO_EN_DATOS_SIN_CIFRAS} {texto}".strip()
        conductor._marcar_precio(estado)
    traza_turno.marcar_decision(1, "presupuesto_plazo", "nota", campos=[])
    if estado.get("fase_datos") or not ce.sabe(estado, "servicio"):
        conductor._guardar(sesion, capa, estado)
        return {"respuesta": f"{texto} {cfg.SIN_SERVICIOS}".strip() if not ce.sabe(estado, "servicio") else texto,
                "options": None, "selector": None}
    return siguiente(sesion, capa, estado, texto)


# 2 y 3 ---------------------------------------------------------------------
def _habla_de_medida(estado: dict, capa: dict, norm: str, lectura) -> bool:
    if pregunto_medida(estado, capa):
        return True
    if lectura is not None and (len(lectura.lados) == 2 or lectura.cantidad):
        return bool(_HABLA_MEDIDA.match(norm)) or len(norm.split()) <= 14
    return False


def _destino(estado: dict, capa: dict, lectura) -> Optional[dict]:
    from . import conductor
    pendiente = estado.get("pendiente") or {}
    if pendiente.get("servicio"):
        encontrado = next((s for s in estado["servicios"] if s["clave"] == pendiente["servicio"]), None)
        if encontrado is not None:
            return encontrado
    if len(estado["servicios"]) == 1:
        return estado["servicios"][0]
    sin_dato = [s for s in estado["servicios"] if not _tiene_dato(s)]
    if len(sin_dato) == 1:
        return sin_dato[0]
    nombrado = conductor._servicio_de_la_pregunta(estado, capa, sin_dato or estado["servicios"])
    return nombrado


def _mismo_dato(servicio_: dict, lectura, cantidad: Optional[int]) -> bool:
    medida = _medida_numerica(servicio_) or {}
    dimension = servicio_.get("dimension") or {}
    actual_cantidad = (servicio_.get("cantidad") or {}).get("valor") if ce.sabido(servicio_.get("cantidad")) else None
    if cantidad and actual_cantidad and int(actual_cantidad) == int(cantidad) and (lectura is None or not lectura.lados
                                                                               or dimension.get("lados")):
        return True
    if lectura is None:
        return False
    if lectura.lados and dimension.get("lados") and sorted(lectura.lados) == sorted(dimension["lados"]):
        return True
    if lectura.m2 and medida.get("unidad") == "m2" and abs(float(medida["valor"]) - lectura.m2 * (
            lectura.cantidad or 1)) < 0.01:
        return True
    return bool(medida.get("unidad") == "ml" and (lectura.ml or lectura.largo)
                and abs(float(medida["valor"]) - float(lectura.ml or lectura.largo)) < 0.01)


def _confirmar(sesion, capa, estado, servicio_: dict, m2: float, lados: list, por_unidad: bool,
               evidencia: str) -> dict:
    from . import conductor
    espacio = mc.espacio_de(_nombre(servicio_), str((servicio_.get("tipo") or {}).get("evidencia") or ""),
                            servicio_.get("consulta") or "", evidencia)
    estado["confirma_medida"] = {"servicio": servicio_["clave"], "m2": m2, "lados": lados, "turno": _turno(estado),
                                 "por_unidad": por_unidad}
    confirmadas = list(estado.get("medidas_dudosas") or [])
    estado["medidas_dudosas"] = confirmadas + [servicio_["clave"]]
    estado["pendiente"] = None
    conductor._guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "medida_poco_creible", "pregunta", campos=["medida"])
    lados_txt = (" × ".join(mc.num(x) for x in lados) + " m, ") if lados else ""
    cantidad = (servicio_.get("cantidad") or {}).get("valor") if ce.sabido(servicio_.get("cantidad")) else None
    cuantas = f"{cantidad} {plural(servicio_)} de " if por_unidad and cantidad and int(cantidad) > 1 else ""
    texto = CONFIRMA_MEDIDA.format(cuantas=cuantas, lados=lados_txt, m2=mc.num(m2),
                                   cada=" cada una" if por_unidad else "",
                                   espacio=mc.NOMBRE_ESPACIO.get(espacio, "un espacio"))
    return {"respuesta": texto, "options": None, "selector": None}


def _dudosa(estado: dict, servicio_: dict, m2: Optional[float], evidencia: str) -> bool:
    if not m2 or servicio_["clave"] in (estado.get("medidas_dudosas") or []):
        return False
    espacio = mc.espacio_de(_nombre(servicio_), str((servicio_.get("tipo") or {}).get("evidencia") or ""),
                            servicio_.get("consulta") or "", evidencia)
    return mc.poco_creible(m2, espacio)


def _medida_del_mensaje(sesion, capa, estado, crudo, norm) -> Optional[dict]:
    from . import conductor
    if not estado["servicios"] or estado.get("medida_por_regla") == _turno(estado) or estado.get("medida_ambigua"):
        return None
    dato, _pregunta = conductor.partir_mensaje(crudo)
    if _varias_medidas_o_trabajo_nuevo(estado, dato):
        return None  # «paredes de 4 × 15 y la fachada de 8 × 15»: las reglas de siempre reparten
    lectura = mc.leer(dato)
    if lectura is None and pregunto_medida(estado, capa):
        # N46 (7): «son 6 metros» tras «¿cuántos metros de largo son?» de un
        # trabajo lineal (reja, baranda): es el largo (por m² seguiría ambiguo).
        destino = _destino(estado, capa, None)
        metros = mc._METROS.findall(mc.normalizar(dato))
        if destino is not None and mc.unidad(destino) == "ml" and len(metros) == 1 \
                and not re.search(r"\d\s*(?:x|por)\s*\d", mc.normalizar(dato)):
            lectura = mc.leer(f"{metros[0]} metros de largo")
    cantidad = mc.cantidad_suelta(dato) if lectura is None else lectura.cantidad
    if lectura is None and cantidad is None:
        return None
    if lectura is None and not pregunto_medida(estado, capa):
        return None  # un número suelto solo responde una pregunta de medida o cantidad
    if not _habla_de_medida(estado, capa, _norm(dato), lectura) and cantidad is None:
        return None
    if lectura is not None and not (lectura.m2 or lectura.ml or lectura.largo):
        return None
    servicio_ = _destino(estado, capa, lectura)
    if servicio_ is None:
        if lectura is not None and lectura.m2 and not lectura.cantidad:
            # Varios trabajos y no dice de cuál: la pregunta de cuál (N36/N39).
            return conductor._con_pregunta_contenida(sesion, capa, estado, crudo, conductor._ubicar_medida(
                sesion, capa, estado, lectura.m2, dato))
        return None
    if _reconocida(estado, servicio_) and _mismo_dato(servicio_, lectura, cantidad):
        return _reclamo(sesion, capa, estado, crudo, norm, forzar=True)
    if _reconocida(estado, servicio_) and not RECLAMO.search(norm) \
            and not (estado.get("pendiente") or {}).get("servicio"):
        return None  # ya tenía otra medida: la corrección la atienden las reglas de siempre
    unidad = mc.unidad(servicio_)
    respuesta = _guardar_medida(sesion, capa, estado, servicio_, unidad, lectura, cantidad, dato, norm)
    if respuesta is None:
        return None
    return conductor._con_pregunta_contenida(sesion, capa, estado, crudo, respuesta)


def _varias_medidas_o_trabajo_nuevo(estado: dict, dato: str) -> bool:
    """Más de una medida en el mensaje (más de 3 números) o un trabajo que no
    está en la ficha: no es la respuesta simple a «¿cuánto mide?»."""
    from . import respuesta_servicios as rs
    if len(re.findall(r"\d+(?:\.\d+)?", mc.normalizar(dato))) > 3:
        return True
    return any(m.clave_ficha is None and m.entrada is not None or m.del_detector and m.clave_ficha is None
               for m in rs.servicios_mencionados(dato, estado))


def _guardar_medida(sesion, capa, estado, servicio_: dict, unidad: Optional[str], lectura, cantidad: Optional[int],
                    evidencia: str, norm: str = "") -> Optional[dict]:
    from . import conductor
    nombre = _nombre(servicio_)
    turno = _turno(estado)
    estado["pendiente"] = None
    if unidad == "unidad":
        servicio_["por_unidad"] = True  # sincronizar ya no le pone los m² de la ficha de detalles
        texto_dim = ""
        if (servicio_.get("medida") or {}).get("evidencia") == "detalles":
            servicio_["medida"] = None  # los m² que dedujo la ficha de detalles no son de un trabajo por unidad
        if lectura is not None and lectura.lados:
            servicio_["dimension"] = {"lados": list(lectura.lados), "m2": lectura.m2, "por_unidad": True}
            texto_dim = f" de unos {' × '.join(mc.num(x) for x in lectura.lados)} m"
        if cantidad:
            servicio_["cantidad"] = ce.campo(int(cantidad), ce.DICHO, evidencia[:80])
        estado["medida_por_regla"] = turno
        ce.espejo_idea(sesion, estado)
        m2_unidad = lectura.m2 if lectura is not None and lectura.lados else None
        if _dudosa(estado, servicio_, m2_unidad, evidencia):
            return _confirmar(sesion, capa, estado, servicio_, m2_unidad, list(lectura.lados), True, evidencia)
        traza_turno.marcar_decision(1, "medida_reglas", "unidad", campos=["cantidad"])
        if cantidad:
            texto = ANOTADA_CANTIDAD.format(cantidad=cantidad, dimension=texto_dim, trabajo=plural(servicio_)
                                            if int(cantidad) > 1 else re.sub(r"^(?:el|la) ", "", nombre))
            _reconocer(estado, servicio_)
            return siguiente(sesion, capa, estado, texto)
        texto = ANOTADA_DIMENSION.format(trabajo=nombre, lados=texto_dim.replace(" de unos ", ""), cada="")
        pregunta = pregunta_cantidad(servicio_)
        estado["pendiente"] = {"campo": "cantidad", "texto": pregunta, "retomas": 0, "servicio": servicio_["clave"]}
        conductor._guardar(sesion, capa, estado)
        return {"respuesta": f"{texto} {pregunta}", "options": None, "selector": None}
    if unidad == "ml":
        if lectura is None:
            return None
        largo = lectura.ml or lectura.largo or (max(lectura.lados) if lectura.lados else None)
        if not largo:
            return None
        alto = lectura.alto or (min(lectura.lados) if len(lectura.lados) == 2 and not lectura.ejes else None)
        servicio_["medida"] = ce.campo({"valor": float(largo), "unidad": "ml"}, ce.DICHO, evidencia[:80])
        servicio_["lineal"] = True
        if alto:
            servicio_["dimension"] = {"alto": alto}
        servicio_.pop("cantidad", None)
        estado["medida_por_regla"] = turno
        ce.espejo_idea(sesion, estado)
        traza_turno.marcar_decision(1, "medida_reglas", "lineal", campos=["medida"])
        texto = ANOTADA_LINEAL.format(largo=mc.num(largo), trabajo=nombre,
                                      alto=f" ({mc.num(alto)} m de alto)" if alto else "")
        _reconocer(estado, servicio_)
        return _con_precio_si_pidio(sesion, capa, estado, norm, texto)
    # Por m² (o texto libre sin unidad): el área total.
    if lectura is None or not lectura.m2:
        return None
    total = round(lectura.m2 * (lectura.cantidad or 1), 2)
    servicio_["medida"] = ce.campo({"valor": float(total), "unidad": "m2"}, ce.DICHO, evidencia[:80])
    if lectura.lados:
        servicio_["dimension"] = {"lados": list(lectura.lados), "m2": lectura.m2,
                                  "por_unidad": bool(lectura.cantidad)}
    servicio_.pop("cantidad", None)
    estado["medida_por_regla"] = turno
    estado["medida_sin_asignar"] = None
    estado["estimado_total"] = None
    ce.espejo_idea(sesion, estado)
    if _dudosa(estado, servicio_, total, evidencia):
        return _confirmar(sesion, capa, estado, servicio_, total, list(lectura.lados), False, evidencia)
    traza_turno.marcar_decision(1, "medida_reglas", "m2", campos=["medida"])
    _reconocer(estado, servicio_)
    lados = (" × ".join(mc.num(x) for x in lectura.lados) + " m, unos ") if lectura.lados else ""
    return _con_precio_si_pidio(sesion, capa, estado, norm,
                                ANOTADA_M2.format(lados=lados, m2=mc.num(total), trabajo=nombre))


def _con_precio_si_pidio(sesion, capa, estado, norm, texto) -> dict:
    """N46 (2): «¿cuánto cuesta pintar una fachada de 6x20?»: se anota la
    medida y, como también pidió el precio, el total aproximado con ella."""
    from . import conductor
    if conductor.pide_precio(norm) and not conductor._precio_de_otra_cosa(norm):
        conductor._guardar(sesion, capa, estado)
        total = conductor._total_por_precio(sesion, capa)
        if total is not None:
            return {**total, "respuesta": f"{texto} {total['respuesta']}"}
    return siguiente(sesion, capa, estado, texto)


# 2d ------------------------------------------------------------------------
def _reclamo(sesion, capa, estado, crudo, norm, forzar: bool = False) -> Optional[dict]:
    """«Ya te dije», «ya te dije las medidas», «4, ya te lo había dicho»: lo
    anotado y la pregunta siguiente (nunca otra vez la misma pregunta)."""
    if not forzar and (not RECLAMO.search(norm) or not estado["servicios"] or estado.get("molestia_seguida")):
        return None
    if not forzar and re.search(r"\bno (?:se|lo se|las se|la se|tengo idea|me acuerdo|sabria)\b", norm):
        return None  # «ya te dije que no sé»: es «no sé» (lo atiende _no_sabe_medida), no un dato dado
    if not any(_tiene_dato(s) for s in estado["servicios"]):
        if re.search(r"\b(?:medidas?|mide|metros|tamano)\b", norm) or pregunto_medida(estado, capa):
            if any(ce.sabido(s.get("medida")) for s in estado["servicios"]):
                return None
            from . import conductor
            traza_turno.marcar_decision(1, "reclamo", "sin_medida", campos=[])
            estado["pendiente"] = {"campo": "medida", "texto": NO_ALCANCE_MEDIDA, "retomas": 0}
            conductor._guardar(sesion, capa, estado)
            return {"respuesta": NO_ALCANCE_MEDIDA, "options": None, "selector": None}
    anotado = resumen_ficha(estado)  # solo la ficha (valores validados), nunca la frase del cliente
    if not anotado:
        return None
    traza_turno.marcar_decision(1, "reclamo", "ficha", campos=[])
    return siguiente(sesion, capa, estado, f"Tienes razón. {anotado}" if not forzar else anotado)
