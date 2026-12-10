# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/preguntas_reglas.py  (N48)
# -----------------------------------------------------------------------------
# Preguntas que responden las REGLAS en cualquier paso (exploración, toma de
# datos, resumen, después de enviar), como el costo de la visita (N44, 7):
# primero la respuesta y luego la pregunta del paso (la pone el conductor,
# _responder_en_paso). Nunca el modelo, nunca «te respondo esa duda apenas
# confirmemos tus datos».
# - N51 (B4): «mesita de noche», «quiero poner una cama»; bombillo/foco solo si
#   los quiere comprar (OBJETOS_DE_COMPRA); errores de tipeo («labadora»,
#   «secadorra») por _variantes, antes de corregir el tipeo hacia un servicio.
# - fuera_de_alcance (1a): productos u objetos que no son obra (OBJETOS:
#   muebles sueltos, electrodomésticos, ropa, calzado, tecnología, vehículos,
#   comida): FUERA_DE_ALCANCE_CORTO. Nunca cantidad ni medida de eso. No se
#   activa con la obra alrededor del objeto («instalar la lavadora», «el punto
#   de la nevera», «mueble de cocina», «closet», «calentador»: _OBRA_DEL_OBJETO)
#   ni si el mensaje también nombra un trabajo. «Una gamer» tras «una silla»:
#   seguimiento corto del turno anterior fuera de alcance.
# - cobertura (2): «trabajan en X», «van hasta X», «si vivo en X», «llegan a
#   X», «solo trabajan en Popayán?», «trabajan fuera de Popayán?». Una sola
#   fuente: el 01 (sede en Popayán; visita gratis en la lista de
#   costo_visita.MUNICIPIOS_SIN_VIATICOS; fuera, si el proyecto es viable y con
#   viáticos acordados) y las ciudades donde ya se trabajó (CIUDADES_CON_OBRAS,
#   del 01 y del 03). X se reconoce con municipios.resolver (DIVIPOLA).
# - ubicacion_empresa (3a): «dónde están», «dirección de la empresa»: la sede
#   en Popayán y el WhatsApp oficial (no hay dirección aprobada en la base de
#   conocimiento). Nunca ofrecer visitas a la oficina.
# - quiere_visita (3b): «agendar una visita», «pueden venir mañana?» fuera del
#   paso de la visita: se agenda al final de la solicitud.
# - materiales_necesarios (5): «qué materiales necesito / debo comprar»: los
#   que nombran el 06 y el 07 para ese trabajo (MATERIALES), las cantidades en
#   la visita y la modalidad de N47. «¿los materiales los compran ustedes o
#   yo?» NO entra aquí (sigue la respuesta de modalidad).
# - estudio_suelos (6d): el texto aprobado (que_incluye de srv_muros_contencion).
# - solo_eso (4a): «Solo eso?» tras la lista de servicios. N49b (1b): también
#   «¿nada más?», «¿eso es todo?» y tras una lista del modelo (es_lista_servicios:
#   tres familias o más); ahí «¿eso es todo?» no es despedida.
# - que_incluye (4b): «qué trae / qué incluye / en qué consiste» de un trabajo
#   anotado: el «que_incluye» de la base de conocimiento (06/07): N49, la frase del servicio y 3 puntos cortos (enlaces_servicios.detalle_corto).
#   Habitación adicional o ampliación: AMPLIACION (contenido de construcción).
# - agregar en datos (6c): una pregunta por otro servicio en la toma de datos
#   o el resumen: se responde y se ofrece «Agregar a mi solicitud» / «No,
#   gracias» (SENT_AGREGAR / SENT_NO_AGREGAR, los atiende el conductor).
# Probar: python manage.py test tests.guiones.test_n48 --parallel 1
# =============================================================================
"""N48: preguntas que responden las reglas en cualquier paso."""

import re
from typing import Optional

from . import conductor_estado as ce

SENT_AGREGAR = "__n48_agregar__"
SENT_NO_AGREGAR = "__n48_no_agregar__"
BOTONES_AGREGAR = ({"label": "Agregar a mi solicitud", "value": SENT_AGREGAR},
                   {"label": "No, gracias", "value": SENT_NO_AGREGAR})
OFRECE_AGREGAR = "¿Quieres agregarlo a tu solicitud?"
AGREGADO = "Listo, agregué {servicio} a tu solicitud."
NO_AGREGADO = "Listo, no lo agrego."

# ---------------------------------------------------------------------------
# 1. Fuera de alcance
# ---------------------------------------------------------------------------
# Palabras sin tildes, en singular (también se prueban sin la «s» / «es» final).
OBJETOS = frozenset({
    # muebles sueltos
    "silla", "sillon", "sofa", "cama", "camarote", "colchon", "escritorio", "mesa",
    "mesita", "nochero", "comoda", "sofacama",  # N51 (B4): «mesita de noche»
    "butaca", "puff", "almohada", "cortina", "tapete", "alfombra",
    # electrodomésticos
    "nevera", "refrigerador", "lavadora", "secadora", "estufa", "horno", "microondas", "licuadora",
    "televisor", "tv", "television", "aspiradora", "freidora", "cafetera", "lavaplatos", "lavavajillas",
    "ventilador",
    # tecnología
    "computador", "computadora", "portatil", "laptop", "tablet", "impresora", "consola", "audifono",
    "parlante",
    # ropa y calzado
    "ropa", "blusa", "camisa", "camiseta", "pantalon", "vestido", "falda", "chaqueta", "zapato", "zapatilla",
    "bota", "sandalia", "uniforme", "gorra", "tenis",
    # vehículos
    "carro", "moto", "motocicleta", "bicicleta", "vehiculo", "llanta", "camioneta",
    # comida y otros
    "comida", "almuerzo", "pizza", "hamburguesa", "torta", "pastel", "perfume", "juguete", "maquillaje",
    "gafa", "reloj", "joya", "celulares", "mascota", "perro", "gato",
})
# N51 (B4): se venden hechos; solo cuentan cuando el cliente los quiere comprar
# («cuánto vale un bombillo»). Cambiar la instalación eléctrica sigue siendo obra.
OBJETOS_DE_COMPRA = frozenset({"bombillo", "bombilla", "foco"})
_COMPRA = re.compile(r"\b(?:compr\w*|venden|vende|venta|cuanto (?:vale|valen|cuesta|cuestan)|precio|valor)\b")
_GAMER = re.compile(r"\bgamer\b")
# La obra alrededor del objeto: entonces sí es un trabajo (punto hidráulico o
# eléctrico, mueble a medida, instalación).
_OBRA_DEL_OBJETO = re.compile(
    r"\b(?:instal\w*|conect\w*|conexion\w*|punto\w*|tomas?|tomacorriente\w*|salida\w*|desague\w*|tuberia\w*|"
    r"red\w*|empotr\w*|nicho\w*|espacio para|lugar para|hueco para|mueble\w* de cocina|closet\w*|a medida|"
    r"garaje|parqueadero|rampa\w*|calentador\w*|cocina integral|meson\w*|cancha\w*)\b")
# «pintar zapatos», «arreglar la silla»: el verbo de obra va sobre el objeto.
_VERBO_SOBRE = (r"\b(?:pint\w*|arregl\w*|repar\w*|limpi\w*|tapiz\w*|lav(?:ar|o|an|en)\b|enchap\w*|forr\w*|"
                r"restaur\w*|barniz\w*|lij\w*)\s+(?:(?:el|la|los|las|un|una|unos|unas|mi|mis|su|sus|de|del|este|"
                r"esta|estos|estas|par|viejo|vieja|viejos|viejas)\s+)*")
_PREGUNTA_OBJETO = re.compile(
    r"^(?:y\s+|pero\s+|oiga\s+|disculpe\s+)?(?:hacen|venden|tienen|arreglan|reparan|fabrican|consiguen|manejan|"
    r"cuanto|cuanta|cuantos|precio|valor|vale|cuesta|me venden|me hacen|me arreglan|me consiguen|"
    r"necesito|quiero comprar|busco|ustedes|una?|unos|unas|el|la|los|las|no|"
    r"quiero|quisiera|me interesa|me gustaria)\b")  # N51 (B4): «quiero una mesita de noche»


def _palabras(norm: str) -> list:
    return re.findall(r"[a-zñ]+", norm)


def _variantes(palabra: str) -> set:
    """N51 (B4): la palabra y sus errores de tipeo comunes (b/v, s/z, letras
    dobles: «labadora», «secadorra»). Se mira ANTES de cualquier corrección de
    tipeo que la acerque a un servicio (labadora -> lavamanos)."""
    base = {palabra, re.sub(r"(.)\1+", r"\1", palabra)}
    salida = set(base)
    for p in base:
        salida |= {p.replace("b", "v"), p.replace("v", "b"), p.replace("z", "s")}
    return salida


def _es_objeto(palabra: str, extra: frozenset = frozenset()) -> bool:
    conjunto = OBJETOS | extra
    for p in _variantes(palabra):
        if p in conjunto:
            return True
        for corte in ("es", "s"):
            if p.endswith(corte) and p[:-len(corte)] in conjunto:
                return True
    return False


def objeto_fuera(crudo: str, estado: dict, *, en_datos: bool = False) -> Optional[str]:
    """La palabra del objeto ajeno a la obra («silla», «lavadora»), o
    «seguimiento» para «Una gamer» tras un turno fuera de alcance; None si
    el mensaje es de obra o no es una pregunta por el objeto."""
    from . import conductor
    from . import servicios_reglas as sr
    from .rules import regex_validators as rv
    if not crudo or crudo.startswith("__"):
        return None
    norm = rv.normalizar(crudo)
    palabras = _palabras(norm)
    extra = OBJETOS_DE_COMPRA if _COMPRA.search(norm) else frozenset()
    objeto = next((p for p in palabras if len(p) >= 2 and _es_objeto(p, extra)), None)
    if objeto is None:
        turnos = int(estado.get("turnos") or 0)
        seguimiento = (estado.get("fuera_alcance_turno") == turnos - 1 and len(palabras) <= 4
                       and not rv.es_afirmacion(crudo) and not rv.es_negacion(crudo) and not en_datos)
        if seguimiento and (_GAMER.search(norm) or not sr.detectar(norm, exigir_pedido=False)):
            return "seguimiento"
        return None
    if _OBRA_DEL_OBJETO.search(norm):
        return None
    sin_objeto = re.sub(rf"\b{objeto}\w*", " ", norm)
    sin_objeto = re.sub(_VERBO_SOBRE + r"\s*$", " ", sin_objeto)  # «pintar [zapatos]»: el verbo era del objeto
    sin_objeto = re.sub(_VERBO_SOBRE + r"\s+(?=y\b|,|$)", " ", sin_objeto)
    if sr.detectar(sin_objeto, exigir_pedido=False):
        return None  # también nombra un trabajo: lo atiende el flujo
    pregunta = "?" in crudo or "¿" in crudo or conductor.pide_precio(norm)
    if en_datos:
        return objeto if pregunta else None
    if pregunta or _PREGUNTA_OBJETO.match(norm) or len(palabras) <= 4:
        return objeto
    return None


# La obra alrededor de un aparato («instalar la lavadora», «un punto para la
# nevera»): el punto hidráulico o eléctrico, que sí es trabajo. (palabras, punto)
PUNTOS_APARATO = (
    (("lavadora", "secadora", "lavaplatos", "lavavajillas"), "el punto hidráulico (toma de agua y desagüe)"),
    (("nevera", "refrigerador", "estufa", "horno", "microondas", "televisor", "tv", "television"),
     "el punto eléctrico (la toma)"),
)
_PIDE_PUNTO = re.compile(r"\b(?:instal\w*|conect\w*|conexion\w*|punto\w*|tomas?|tomacorriente\w*|salida\w*|"
                         r"desague\w*)\b")
PUNTO_APARATO = "Sí, hacemos {punto} para {aparato}; el aparato lo pones tú. Lo anoto y el valor se define en la visita técnica."


def punto_de_aparato(crudo: str) -> Optional[tuple]:
    """(texto, trabajo a anotar) para «instalar la lavadora», o None."""
    from .rules import regex_validators as rv
    if not crudo or crudo.startswith("__"):
        return None
    norm = rv.normalizar(crudo)
    if not _PIDE_PUNTO.search(norm):
        return None
    for palabra in _palabras(norm):
        for aparatos, punto in PUNTOS_APARATO:
            if palabra in aparatos or (palabra.endswith("s") and palabra[:-1] in aparatos):
                singular = palabra[:-1] if palabra not in aparatos else palabra
                articulo = "el" if singular in ("horno", "microondas", "televisor", "tv", "refrigerador",
                                                 "lavaplatos", "lavavajillas") else "la"
                aparato = f"{articulo} {singular}"
                trabajo = punto.split(" (")[0].replace("el ", "", 1) + f" para {aparato}"
                return PUNTO_APARATO.format(punto=punto, aparato=aparato), trabajo
    return None


# ---------------------------------------------------------------------------
# 2. Cobertura
# ---------------------------------------------------------------------------
# Ciudades donde ya se trabajó: el 01 (Cali, Medellín, Pereira) y el 03
# (Bogotá, Medellín, Santander de Quilichao, además de Popayán).
CIUDADES_CON_OBRAS = ("Cali", "Medellín", "Pereira", "Bogotá", "Santander de Quilichao")
_LUGAR = r"(?P<lugar>[a-zñ ]{3,40})"
_COBERTURA = (
    # Presente o condicional: «han trabajado en Bogotá?» es el portafolio (N46).
    re.compile(r"\b(?<!han )(?<!hemos )(?<!ha )(?:trabajan|trabaja|trabajamos|trabajarian|trabajaria|trabajen|"
               r"atiend\w*|atienden|cubren|operan|prestan (?:el )?servicio\w*|hacen obras?)\s+"
               r"(?:solo\s+|solamente\s+|unicamente\s+|tambien\s+)?(?:en|por|hasta|fuera de|por fuera de)\s+" + _LUGAR),
    re.compile(r"\b(?:van|iria\w*|irian|llega\w*|viaja\w*|vienen|vendrian|va|se desplaza\w*|se mueven|pueden ir)\s+"
               r"(?:hasta|a|al|para|por)\s+" + _LUGAR),
    re.compile(r"\b(?:vivo|viva|vivimos|vivamos|estoy|estamos|soy|somos|queda la obra|la obra queda|la obra es|"
               r"la casa queda|mi casa queda|el lote queda)\s+(?:de|en)\s+" + _LUGAR),
)
_MARCA_PREGUNTA = re.compile(r"^(?:y\s+|pero\s+|oiga\s+)?(?:si|ustedes|trabajan|van|llegan|hay|pueden|atienden|"
                             r"cubren|que pasa|tambien|solo|como|es posible|seria)\b")
_GENERICO = re.compile(r"\b(?:otras? ciudad\w*|otros? municipio\w*|otro departamento|todo el pais|nivel nacional|"
                       r"fuera del cauca|todo colombia|cualquier ciudad|el cauca|fuera de la ciudad)\b")
_SOLO_POPAYAN = re.compile(r"\b(?:solo|solamente|unicamente)\b.*\bpopayan\b|\bfuera de popayan\b|"
                           r"\bpor fuera de popayan\b")
_COLA_LUGAR = re.compile(r"\b(?:q|que|pasa|tambien|o no|no|si|entonces|ustedes|trabajan|me|la|visita|cobran|"
                         r"hay|algun|problema|para|una|obra|con|y|el|de)\b.*$")


def _municipio(lugar: str) -> Optional[str]:
    from .rules import municipios
    palabras = lugar.split()
    for n in (3, 2, 1):
        if len(palabras) < n:
            continue
        candidato = " ".join(palabras[:n])
        resultado = municipios.resolver(candidato)
        if resultado.estado == "exacto":
            return municipios.nombre(resultado.codigos[0])
    return None


def cobertura(crudo: str) -> Optional[dict]:
    """{"lugar": nombre o None, "solo_popayan": bool} si pregunta por la
    cobertura; None si no."""
    from .rules import regex_validators as rv
    if not crudo or crudo.startswith("__"):
        return None
    norm = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", rv.normalizar(crudo))).strip()
    pregunta = "?" in crudo or "¿" in crudo or bool(_MARCA_PREGUNTA.match(norm))
    if not pregunta:
        return None
    if _SOLO_POPAYAN.search(norm) and re.search(r"\b(?:trabaj\w*|atiend\w*|van|llegan|hacen|cubren)\b", norm):
        return {"lugar": None, "solo_popayan": True}
    for patron in _COBERTURA:
        m = patron.search(norm)
        if not m:
            continue
        lugar = m.group("lugar").strip()
        if _GENERICO.search(lugar):
            return {"lugar": None, "solo_popayan": True}
        nombre = _municipio(lugar) or _municipio(_COLA_LUGAR.sub("", lugar).strip())
        if nombre:
            return {"lugar": nombre, "solo_popayan": False}
    return None


def texto_cobertura(hallado: dict) -> str:
    from . import costo_visita
    gratis = list(costo_visita.MUNICIPIOS_SIN_VIATICOS.values())
    lista = ", ".join(gratis[:-1]) + " y " + gratis[-1]
    lugar = hallado.get("lugar")
    if lugar and costo_visita.nombre_sin_viaticos(lugar):
        if lugar.startswith("Popay"):
            return (f"Sí, nuestra sede está en Popayán y ahí la visita técnica es gratis. También trabajamos en "
                    f"otras ciudades cuando el proyecto es viable.")
        return f"Sí, trabajamos en {lugar} y ahí la visita técnica es gratis; nuestra sede está en Popayán."
    general = (f"Nuestra sede está en Popayán, y la visita técnica es gratis en {lista}. En otras ciudades "
               f"trabajamos si el proyecto es viable, y los viáticos del equipo se acuerdan contigo.")
    if lugar:
        conocida = next((c for c in CIUDADES_CON_OBRAS if _sin_tildes(c) == _sin_tildes(lugar.split("(")[0].strip())),
                        None)
        if conocida:
            return f"Sí, ya hemos trabajado en {conocida}. {general}"
        return f"Sí, podemos trabajar en {lugar} si el proyecto es viable. {general}"
    return (f"No solo en Popayán. {general} Ya hemos trabajado, por ejemplo, en Cali, Medellín, Pereira y "
            f"Bogotá.")


def _sin_tildes(texto: str) -> str:
    from .rules import regex_validators as rv
    return rv.normalizar(texto or "").strip()


# ---------------------------------------------------------------------------
# 3. Ubicación de la empresa y visitas fuera del flujo
# ---------------------------------------------------------------------------
_UBICACION = re.compile(
    r"\b(?:donde|en donde|en que parte|en que ciudad|en que sitio|por donde)\s+(?:esta|estan|queda|quedan|"
    r"se encuentra\w*|tienen|se ubica\w*|es|son|los encuentro|las encuentro|los ubico|esta ubicad\w*|"
    r"estan ubicad\w*)\b|"
    r"\b(?:la |su |cual es la |cual es su |me das la |me da la |me pasas la )?direccion de (?:la empresa|ustedes|"
    r"la oficina|su oficina|p8|la sede|su sede|el local|su local)\b|"
    r"^(?:y\s+)?(?:la |su |cual es la |cual es su )?direccion(?: de ustedes| de la empresa)?\s*$|"
    r"\b(?:tienen|hay) (?:oficina|oficinas|local|sede|punto de atencion)\b|\bdonde (?:es|queda) la oficina\b")
_NO_ES_LA_EMPRESA = re.compile(r"\b(?:obra|obras|proyecto\w*|trabajos|trabajado|la casa|el lote|mi casa|"
                               r"el bano|la cocina|el punto|la visita)\b")


# N51 (B6): «¿cómo calculan el costo de una remodelación?»: cómo se arma el
# precio (dos frases), nunca el rango de un servicio.
_COMO_SE_CALCULA = re.compile(
    r"\bcomo (?:(?:se )?calcula\w*|(?:se )?cobra\w*|sacan|(?:se )?saca|(?:se )?cotiza\w*|(?:se )?define\w*|"
    r"hacen (?:el|la) (?:calculo|cotizacion|presupuesto)|(?:se )?determina\w*)\b"
    r"(?:\s+\w+){0,2}\s*(?:el |la |los |las )?(?:costo|precio|valor|presupuesto|cotizacion|cobro)?")
_SOBRE_PRECIO = re.compile(r"\b(?:costo|costos|precio|precios|valor|presupuesto|cotizacion|cobran|cobra|calculan|"
                           r"calcula|cotizan)\b")
COMO_SE_CALCULA = ("Calculamos el valor por m², por unidad o por paquete, según el trabajo, y puede ser con materiales "
                   "o solo mano de obra. El valor exacto se confirma en la visita técnica, que es gratuita.")


def como_se_calcula(crudo: str) -> bool:
    from .rules import regex_validators as rv
    if not crudo or crudo.startswith("__"):
        return False
    norm = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", rv.normalizar(crudo))).strip()
    return bool(_COMO_SE_CALCULA.search(norm)) and bool(_SOBRE_PRECIO.search(norm))


def ubicacion_empresa(crudo: str) -> bool:
    from .rules import regex_validators as rv
    if not crudo or crudo.startswith("__"):
        return False
    norm = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", rv.normalizar(crudo))).strip()
    return bool(_UBICACION.search(norm)) and not _NO_ES_LA_EMPRESA.search(norm)


def texto_ubicacion() -> str:
    from . import conocimiento
    numero = conocimiento._whatsapp()
    canal = f"por WhatsApp al {numero}" if numero else "por WhatsApp"
    return (f"Nuestra sede está en Popayán, Cauca. Para coordinar algo en persona, escríbenos {canal}; "
            f"el equipo te atiende ahí.")


_QUIERE_VISITA = re.compile(
    r"\b(?:agend\w*|program\w*|separ\w*|reserv\w*|cuadr\w*|coordin\w*|apart\w*)\b.{0,25}\bvisita\b|"
    r"\bvisita\b.{0,25}\b(?:manana|hoy|pasado manana|lunes|martes|miercoles|jueves|viernes|sabado|domingo|"
    r"esta semana|la otra semana)\b|"
    r"\b(?:cuando|que dia|a que hora)\s+(?:me\s+)?(?:pueden|podrian|vienen|vendrian|me visitan|pasan|pasarian)"
    r"\s*(?:venir|visitar\w*|pasar|a ver|a medir)?\s*$|"
    r"\b(?:pueden|podrian|puede|podria) (?:venir|visitarme|pasar|ir) (?:a mi casa |a la casa |a la obra )?"
    r"(?:manana|hoy|esta semana|el \w+|a medir|a ver)\b|\bquiero que (?:me )?(?:visiten|vengan)\b")
VISITA_AL_FINAL = ("La visita técnica se agenda al final de la solicitud: cuando tenga tus datos, ahí eliges el "
                   "día.")


def quiere_visita(crudo: str) -> bool:
    from .rules import regex_validators as rv
    if not crudo or crudo.startswith("__"):
        return False
    norm = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", rv.normalizar(crudo))).strip()
    return bool(_QUIERE_VISITA.search(norm))


# ---------------------------------------------------------------------------
# 5. Materiales que necesita un trabajo
# ---------------------------------------------------------------------------
_MATERIALES_NECESARIOS = re.compile(
    r"\b(?:que|cuales|q)\s+materiale?s?\s+(?:necesit\w*|llev\w*|us\w*|requier\w*|se necesitan|se usan|debo|"
    r"tengo que|hay que|compro|toca|ocup\w*|son|serian|se requieren)\b|"
    r"\b(?:que|q) (?:debo|tengo que|hay que|toca|necesito|necesitaria) (?:comprar|conseguir)\b|"
    r"\bmateriale?s? (?:que )?(?:necesito|necesitaria|se necesitan|lleva|llevaria|debo comprar|tengo que comprar|"
    r"hay que comprar)\b|\blista de materiales\b")
# Del 06 y el 07 (lo que nombran para cada trabajo). (palabras, trabajo, materiales)
MATERIALES = (
    (("closet", "closets", "armario", "mueble", "muebles"), "un closet",
     "melamínico o madera, y los herrajes (bisagras, correderas y tiradores)"),
    (("porcelanato",), "el porcelanato", "el porcelanato, pegante especial de alto agarre y el fraguado"),
    (("ceramica", "enchape", "enchapar", "baldosa", "azulejo", "piso", "pisos"), "el enchape en cerámica",
     "la cerámica, el pegante y el fraguado"),
    (("fachada", "exterior", "afuera", "fuera"), "la pintura exterior",
     "estuco y pintura tipo caucho o elastomérica para exterior"),
    (("pintar", "pintura", "pinte", "pintado"), "pintar",
     "estuco y pintura tipo caucho (o elastomérica si es exterior)"),
    (("cielo", "drywall", "superboard", "pvc"), "el cielo raso",
     "la perfilería metálica o de madera y las láminas (PVC, drywall o superboard)"),
    (("repello", "repellar"), "el repello", "cemento y arena"),
    (("estuco", "estucar"), "el estuco", "estuco en polvo o acrílico"),
)
MATERIALES_CIERRE = ("Si quieres, en la visita el equipo te dice las cantidades exactas. Puedes comprarlos tú y "
                     "cotizamos solo la mano de obra, o incluirlos en la cotización.")
MATERIALES_SIN_TRABAJO = ("Los materiales dependen del trabajo y del acabado que elijas; en la visita el equipo te "
                          "dice cuáles y en qué cantidad. Puedes comprarlos tú y cotizamos solo la mano de obra, o "
                          "incluirlos en la cotización.")


def materiales_necesarios(crudo: str, estado: dict) -> Optional[str]:
    from .rules import regex_validators as rv
    if not crudo or crudo.startswith("__"):
        return None
    norm = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", rv.normalizar(crudo))).strip()
    if not _MATERIALES_NECESARIOS.search(norm):
        return None
    palabras = set(_palabras(norm))
    elegido = next((m for m in MATERIALES if palabras & set(m[0])), None)
    if elegido is None:
        for s in reversed(estado.get("servicios") or []):
            texto_s = rv.normalizar(f"{s.get('clave') or ''} {ce.texto_servicio(s) if ce.sabido(s.get('tipo')) else ''}")
            elegido = next((m for m in MATERIALES if set(_palabras(texto_s)) & set(m[0])), None)
            if elegido:
                break
    if elegido is None:
        return MATERIALES_SIN_TRABAJO
    _, trabajo, materiales = elegido
    return f"Para {trabajo} normalmente se necesita {materiales}. {MATERIALES_CIERRE}"


# ---------------------------------------------------------------------------
# 6d. Estudio de suelos
# ---------------------------------------------------------------------------
_ESTUDIO_SUELOS = re.compile(r"\bestudios? (?:de )?(?:suelos?|geotecnic\w*)\b|\bestudio geotecnico\b")
ESTUDIO_SUELOS = ("El estudio de suelos preferiblemente lo aporta el cliente; si no lo tienes, el terreno se "
                  "revisa en la visita técnica.")


def estudio_suelos(crudo: str) -> bool:
    from .rules import regex_validators as rv
    return bool(crudo) and not crudo.startswith("__") and bool(_ESTUDIO_SUELOS.search(rv.normalizar(crudo)))


# ---------------------------------------------------------------------------
# 4a0. N52b: «qué servicios tienen?»: la lista aprobada, por reglas
# ---------------------------------------------------------------------------
_PIDE_SERVICIOS = re.compile(
    r"\b(?:que|cuales|q)\s+(?:servicios|trabajos)\s+(?:tienen|ofrecen|prestan|hacen|manejan|brindan|dan|realizan)\b|"
    r"\b(?:que|q)\s+(?:hacen|ofrecen)\s*(?:ustedes)?\s*$|"
    r"\b(?:lista|listado|catalogo)\s+de\s+(?:servicios|trabajos)\b|"
    r"\ba\s+(?:que|q)\s+se\s+dedican\b|"
    r"\b(?:que|cuales)\s+son\s+(?:sus|los|tus)\s+servicios\b")
PREGUNTA_SERVICIOS = "¿Qué trabajo tienes en mente?"


def pide_servicios(crudo: str) -> bool:
    """«qué servicios tienen/ofrecen/prestan», «qué hacen», «lista de servicios»,
    «a qué se dedican» (sin nombrar un trabajo: «qué hacen en el baño» no)."""
    from .rules import regex_validators as rv
    if not crudo or crudo.startswith("__"):
        return False
    norm = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", rv.normalizar(crudo))).strip()
    return bool(_PIDE_SERVICIOS.search(norm))


def texto_servicios() -> Optional[str]:
    """La lista aprobada (faq «servicios_ofrecidos»); None si falta."""
    from . import faq_aprobada
    faq = faq_aprobada.buscar("qué servicios ofrecen")
    return faq.respuesta if faq is not None else None


# ---------------------------------------------------------------------------
# 4a. «Solo eso?» tras la lista de servicios
# ---------------------------------------------------------------------------
_SOLO_ESO = re.compile(r"^(?:y\s+|pero\s+)?(?:solo|solamente|nada mas|unicamente|no mas|nomas)\s+"
                       r"(?:eso|esos|esto|estos|hacen eso)(?:\s+(?:hacen|ofrecen|tienen))?$|"
                       r"^(?:y\s+)?(?:eso es todo|eso seria todo|es todo|nada mas|no mas|solo eso|"
                       r"no hacen (?:mas|nada mas|otra cosa)|no tienen (?:mas|otros?|otras?)(?: servicios)?|"
                       r"(?:y\s+)?que mas (?:hacen|tienen|ofrecen))$")
_LISTA_SERVICIOS = re.compile(r"Hacemos construcción, remodelación y acabados")
# N49b (1b): una lista de servicios dicha por el modelo: tres familias o más.
_FAMILIAS = (r"\bpintu\w*", r"\bpisos?\b|\benchap\w*|\bceramic\w*|\bporcelanat\w*", r"\bdrywall\b|\bsuperboard\b",
             r"\bcielos? rasos?\b|\bcielorras\w*", r"\bconstrucci\w*|\bobra negra\b|\bcimentaci\w*",
             r"\bremodelaci\w*", r"\bbanos?\b|\bcocinas?\b", r"\bcubierta\w*|\btechos?\b|\bteja\w*",
             r"\bestuco\w*|\brepell\w*|\bpanet\w*", r"\bhidrosanitari\w*|\belectric\w*|\binstalaci\w*",
             r"\bcloset\w*|\bmuebles?\b|\bcarpinteri\w*", r"\brejas?\b|\bportones?\b|\bventanas?\b|\bpuertas?\b",
             r"\bmuros?\b|\bmamposteri\w*|\bdemolici\w*", r"\bacabados?\b")


def es_lista_servicios(texto: str) -> bool:
    """N49b (1b): ¿el mensaje anterior fue una lista de servicios (de las
    reglas o del modelo)?"""
    from .rules import regex_validators as rv
    if _LISTA_SERVICIOS.search(texto or ""):
        return True
    norm = rv.normalizar(texto or "")
    return sum(1 for f in _FAMILIAS if re.search(f, norm)) >= 3
SOLO_ESO = ("Esos son los trabajos principales, y atendemos desde un arreglo pequeño hasta una construcción "
            "completa.")


# N51 (B3): sin signo de pregunta, estas frases son un cierre, no «¿solo eso?».
_ES_CIERRE_SIN_PREGUNTA = re.compile(r"^(?:y\s+)?(?:eso es todo|eso seria todo|es todo|nada mas|no mas|solo eso)$")


def solo_eso(crudo: str, ultima: str, enviada: bool = False) -> bool:
    """N49b (1b): «¿solo eso?» justo después de una lista de servicios. N51
    (B3): nunca después de enviar, y «nada más» / «eso es todo» sin signo de
    pregunta son cierre."""
    from .rules import regex_validators as rv
    if enviada:
        return False
    norm = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", rv.normalizar(crudo or ""))).strip()
    if "?" not in (crudo or "") and "¿" not in (crudo or "") and _ES_CIERRE_SIN_PREGUNTA.match(norm):
        return False
    return bool(_SOLO_ESO.match(norm)) and es_lista_servicios(ultima)


# ---------------------------------------------------------------------------
# 4b. «¿Qué trae ese servicio?» de un trabajo anotado
# ---------------------------------------------------------------------------
_QUE_INCLUYE = re.compile(r"\b(?:que|q|cual|cuales)\s+(?:trae|traen|incluye|incluyen|incluiria|lleva|llevan|"
                          r"comprende|abarca|cubre|tiene)\b|\ben (?:que|q) consiste\b|\bque (?:se hace|hacen) en\b|"
                          r"\bque (?:viene|va) incluido\b|\bque es lo que (?:incluye|trae|hacen)\b")
_AMPLIACION = re.compile(r"\b(?:habitacion\w* adicional\w*|cuarto adicional|cuarto extra|habitacion extra|"
                         r"ampliaci\w*|ampliar|un cuarto mas|una habitacion mas|segundo piso|otro piso|"
                         r"construir (?:un|una) (?:cuarto|habitacion|alcoba))\b")
AMPLIACION = ("Una habitación adicional se construye como una ampliación: cimentación, muros, placa o cubierta y "
              "las redes de agua y luz; los acabados (piso, enchape, pintura) se cotizan aparte. El alcance "
              "exacto se define en la visita técnica, y si quieres te doy los rangos de referencia por etapa.")


def que_incluye(crudo: str, estado: dict, anteriores: tuple = ()) -> Optional[str]:
    """El «qué incluye» del trabajo nombrado o anotado (N49: frase y 3 puntos cortos), o None."""
    from . import conocimiento
    from .rules import regex_validators as rv
    if not crudo or crudo.startswith("__"):
        return None
    norm = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", rv.normalizar(crudo))).strip()
    if not _QUE_INCLUYE.search(norm):
        return None
    servicios = [s for s in estado.get("servicios") or [] if ce.sabido(s.get("tipo"))]
    textos_ficha = [rv.normalizar(f"{s.get('clave') or ''} {ce.texto_servicio(s)} "
                                  f"{(s.get('tipo') or {}).get('evidencia') or ''}") for s in servicios]
    if not servicios and anteriores:
        textos_ficha = [rv.normalizar(anteriores[-1] or "")]  # «ese servicio» = lo que acaba de contar
    if _AMPLIACION.search(norm) or (not re.search(r"\b(?:pint|enchap|piso|cocina|bano|techo|closet)", norm)
                                    and any(_AMPLIACION.search(t) for t in textos_ficha)):
        return AMPLIACION
    consultas = [norm] + [t for t in reversed(textos_ficha)]
    for consulta in consultas:
        for r in conocimiento.buscar_conocimiento(consulta, k=2):
            entrada = r.entrada
            if not (str(entrada.get("id") or "").startswith("srv_") and r.fuerte and r.aprobada):
                continue
            if not entrada.get("que_incluye"):
                continue
            from . import enlaces_servicios
            return enlaces_servicios.detalle_corto(entrada, conocimiento.texto_aprobado(entrada))  # N49 (2)
    return None


# ---------------------------------------------------------------------------
# 6c. Otro servicio en la toma de datos o el resumen
# ---------------------------------------------------------------------------
_TAMBIEN = re.compile(r"\b(?:tambien|ademas|y lo de|lo de|y el|y la|hacen|cambian|instalan|ponen|arreglan)\b")


def otro_servicio_en_datos(crudo: str, estado: dict) -> Optional[dict]:
    """El servicio del catálogo que pregunta en la toma de datos y no está
    en la ficha, o None."""
    from . import servicios_reglas as sr
    from .rules import regex_validators as rv
    if not crudo or crudo.startswith("__"):
        return None
    norm = rv.normalizar(crudo)
    if not ("?" in crudo or "¿" in crudo or _TAMBIEN.search(norm)):
        return None
    detectados = sr.detectar(norm, exigir_pedido=False)
    if len(detectados) != 1:
        return None
    det = detectados[0]
    if sr.presente(estado, det["id"]) is not None:
        return None
    return det
