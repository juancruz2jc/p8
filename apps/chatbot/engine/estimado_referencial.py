# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/estimado_referencial.py
# -----------------------------------------------------------------------------
# N19/N21: RANGO REFERENCIAL cuando el cliente no sabe las medidas (o pide
# precio sin medidas). Lo calcula ESTE código con los precios del árbol
# (chatbot_p8/data/arbol_servicios.json, que sale del documento 04); el modelo
# nunca ve ni dice cifras (su política de cifras no cambia).
# - QUÉ servicios lo muestran: SOLO los listados en
#   engine/data/estimado_referencial.json (familias de superficie por m²,
#   closets por m² del mueble, ventanas por unidad; N24/N26: mesones por m²,
#   solo mano de obra). Se cambia en ese archivo, sin
#   tocar código. Todo lo demás: sin rango.
# - N22, dos tipos de rango (tipo_de_rango):
#     * "con_materiales": precio con materiales y de mano de obra (TEXTO,
#       TEXTO_UNIDAD);
#     * "solo_mano_obra": solo precio de mano de obra, unidad m² (lista de
#       julio 31–39, demoliciones 1 y 5): TEXTO_SOLO_MO, sin ejemplo.
# - precio_oculto(clave): servicios cuyo precio NO se muestra al cliente en el
#   árbol («precio_pendiente_del_dueno» del archivo de datos; N24: vacío):
#   se pregunta la cantidad y se dice que el precio se confirma tras la visita.
# - calcular(servicio_de_la_ficha) -> dict con el texto, o None si no aplica:
#     * el servicio no está en una familia del archivo de datos;
#     * su unidad no es la de la familia (o es un sobrecosto);
#     * no tiene precio de mano de obra (sin él no hay ningún rango), o
#       solo tiene mano de obra y no se cobra por m²;
#     * es INCOHERENTE: la mano de obra sola supera el mínimo con materiales
#       (hoy: remodelación 2 y 10b; construcción 1, 7 y 18). Se calcula de
#       los datos, no de una lista fija.
# - Textos: por m² (TEXTO, con ejemplo del tamaño de la familia: paredes y
#   pintura 50 m², pisos y cielo raso 20 m², closets 4 m²; sin ejemplo si la
#   familia no tiene uno) y por unidad o por mesón (TEXTO_UNIDAD, sin ejemplo).
#   Máximo 55 palabras.
# - Variantes (p. ej. pintura 8a–8c): si el trabajo del cliente es un solo
#   servicio, ese; si no hay coincidencia clara, el mínimo y el máximo de
#   todas las variantes que aplican, con la frase «segun» de la familia
#   («según el número de manos») o «según el tipo de acabado». Las variantes
#   con materiales tienen prioridad; las de solo mano de obra se juntan solo
#   si no hay ninguna con materiales (nunca se mezclan los dos tipos).
# - Nombres al cliente: «nombres_cliente» del archivo de datos (pintura a una,
#   dos, tres manos o más).
# - Interruptor: CONDUCTOR_ESTIMADO_ACTIVO (True en development, False en
#   base). Una sola vez por conversación (conductor: estado["estimado"]).
# - N23: por variante, no mezclado (texto de variantes, máximo 70 palabras:
#   «a una mano: $6.000–$9.000; a dos manos: …»), con la mano de obra en una
#   frase corta; si no cabe, el rango junto de antes.
# - N23: para_ficha(servicios): la referencia de TODOS los servicios de la
#   ficha que la tengan, diciendo cuáles cubre y cuáles se cotizan aparte.
# - N23: total_para_ficha(servicios): con la medida en m² conocida, el total
#   aproximado («Con 30 m², serían aproximadamente…»). Interruptor
#   CONDUCTOR_ESTIMADO_TOTAL_ACTIVO (True en development, False en base).
# - N23: cada cálculo trae «resumen» (una frase, «Como te conté, …») para
#   cuando el cliente vuelve a pedir el precio.
# - N24 (mesones, sexta ronda del dueño): familia «mesones» en m² con
#   "solo_mano_obra" (se ignora el precio con materiales del catálogo) y
#   "material_aparte" (TEXTO_SOLO_MO_APARTE / TOTAL_SOLO_MO_APARTE: «el
#   material va aparte»). Si las variantes cuestan lo mismo (los tres
#   mesones, $37.000 por m²), no se dice «según el material».
#   (N25 lo ocultó por error; N26 lo restableció.)
# - N26: los totales y ejemplos se redondean al millar con la mitad hacia
#   arriba (redondear_millar: $92.500 -> $93.000), no con round() (que
#   redondea la mitad al par).
# Quién lo usa: conductor.py (_medida_pendiente, «no sé» en el área del
# árbol, precio sin medidas y con medidas). docs/modo_conductor.md, «Rango referencial».
# Probar: python manage.py test apps.chatbot.test_estimado_n19 apps.chatbot.test_unidades_n21
#         apps.chatbot.test_rango_n22 --parallel 1
# =============================================================================
"""Rango referencial (por m², por unidad o por mesón) con los precios del catálogo."""

import json
import re
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from pathlib import Path
from typing import Optional

from django.conf import settings

from . import lexico
from .rules import regex_validators as rv
from .rules import servicios_catalogo

DATOS = Path(__file__).resolve().parent / "data" / "estimado_referencial.json"
EJEMPLO_M2 = 50  # por defecto (el archivo de datos puede cambiarlo)
MAX_PALABRAS = 55
TEXTO = ("Como referencia, {servicio} en p8 {verbo}{acabado} {rango} por {unidad} con materiales (solo mano de obra: "
         "{mo} por m²).{ejemplo} El valor final lo confirmamos en la visita técnica, que es gratuita. "
         "¿Seguimos con la cotización?")
EJEMPLO = " Por ejemplo, {ejemplo} m² serían {total}."
# N21: por unidad o por mesón, sin ejemplo multiplicado.
TEXTO_UNIDAD = ("Como referencia, {servicio} en p8 {verbo}{acabado} {rango} por {unidad} con materiales (solo mano "
                "de obra: {mo}). El valor final lo confirmamos en la visita técnica, que es gratuita. "
                "¿Seguimos con la cotización?")
# N22: solo mano de obra (por m², sin ejemplo multiplicado).
TEXTO_SOLO_MO = ("Como referencia, {servicio} en p8 {verbo}{acabado} {mo} por m² solo en mano de obra; si también "
                 "ponemos los materiales, se define en la visita técnica, que es gratuita. ¿Seguimos con la "
                 "cotización?")
# N24: solo mano de obra con el material aparte (mesones).
TEXTO_SOLO_MO_APARTE = ("Como referencia, {servicio} en p8 {verbo}{acabado} {mo} por m² solo en mano de obra; el "
                        "material va aparte. El valor final lo confirmamos en la visita técnica, que es gratuita. "
                        "¿Seguimos con la cotización?")
CON_MATERIALES, SOLO_MANO_OBRA = "con_materiales", "solo_mano_obra"
SEGUN_ACABADO = ", según el tipo de acabado,"
# N23: por variante (máximo 70 palabras).
MAX_PALABRAS_VARIANTES = 70
TEXTO_VARIANTES = ("Como referencia, {servicio} en p8 {verbo} por {unidad} con materiales: {lista} (solo mano de "
                   "obra: {mo}{mo_unidad}). El valor final lo confirmamos en la visita técnica, que es gratuita. "
                   "¿Seguimos con la cotización?")
CIERRE_CON_MATERIALES = " El valor final lo confirmamos en la visita técnica, que es gratuita. ¿Seguimos con la cotización?"
CIERRE_SEGUIR = " ¿Seguimos con la cotización?"
COBERTURA = "Esta referencia es solo de {cubiertos}; {otros} se {verbo} aparte en la visita."
COBERTURA_TOTAL = "Este estimado es solo de {cubiertos}; {otros} se {verbo} aparte en la visita."
TOTAL_CON_MATERIALES = "{inicio} serían aproximadamente {total} con materiales (solo mano de obra: {mo})."
TOTAL_VARIANTES = "{inicio} serían aproximadamente, con materiales: {lista} (solo mano de obra: {mo})."
TOTAL_SOLO_MO = ("{inicio} serían aproximadamente {mo} solo en mano de obra; si también ponemos los materiales, se "
                 "define en la visita técnica, que es gratuita.")
TOTAL_SOLO_MO_APARTE = "{inicio} serían aproximadamente {mo} solo en mano de obra; el material va aparte."
CIERRE_TOTAL = " El valor final se confirma en la visita técnica, que es gratuita."
FINAL_RESUMEN = "; el valor final se confirma en la visita técnica, que es gratuita."
# Lo que queda en el historial que ve el modelo (sin cifras).
TEXTO_HISTORIAL = ("Le di al cliente un rango de referencia (el valor final se confirma en la visita "
                   "técnica gratuita). ¿Seguimos con la cotización?")
_ES_ESTIMADO = re.compile(r"^(?:Como referencia, .+ por (?:(?:m²|m² del mueble|unidad|mesón) con materiales"
                          r"|m² solo en mano de obra)|(?:Con|Para .{1,80}, con) \d[\d.,]* m², serían aproximadamente"
                          r"|Como te conté, )")


def es_texto_estimado(texto: str) -> bool:
    return bool(_ES_ESTIMADO.search(texto or ""))


@lru_cache(maxsize=1)
def configuracion() -> dict:
    """El archivo de datos: {"por_clave": {clave: familia}, "familias", "nombres", "ejemplo"}."""
    datos = json.loads(DATOS.read_text(encoding="utf-8"))
    familias = datos.get("familias") or {}
    por_clave = {}
    for nombre, familia in familias.items():
        for clave in familia.get("servicios") or []:
            por_clave[clave] = dict(familia, nombre=nombre)
    return {"por_clave": por_clave, "familias": familias, "nombres": datos.get("nombres_cliente") or {},
            "ejemplo": datos.get("ejemplo_por_defecto", EJEMPLO_M2),
            "precio_oculto": frozenset(datos.get("precio_pendiente_del_dueno") or [])}


def precio_oculto(clave: Optional[str]) -> bool:
    """N22: el árbol no muestra el precio de este servicio (pendiente del dueño)."""
    return bool(clave) and clave in configuracion()["precio_oculto"]


def familia_de(clave: str) -> Optional[dict]:
    return configuracion()["por_clave"].get(clave)


def _clave_de(servicio: dict) -> str:
    return f"{servicio.get('categoria')}:{servicio.get('id')}"


def activo() -> bool:
    return bool(getattr(settings, "CONDUCTOR_ESTIMADO_ACTIVO", False))


def total_activo() -> bool:
    """N23: el total aproximado con la medida conocida."""
    return bool(getattr(settings, "CONDUCTOR_ESTIMADO_TOTAL_ACTIVO", False))


def _por_clave(clave: str) -> Optional[dict]:
    categoria, _, ident = (clave or "").partition(":")
    return servicios_catalogo.obtener_servicio(categoria, ident) if ident else None


def es_m2(servicio: dict) -> bool:
    unidad = str(servicio.get("unidad_cobro") or "").strip().lower()
    return unidad.startswith(("m²", "m2")) and not servicio.get("es_sobrecosto")


def _unidad_coincide(servicio: dict, familia: dict) -> bool:
    if servicio.get("es_sobrecosto"):
        return False
    if familia.get("unidad", "m2") == "m2":
        return es_m2(servicio)
    return str(servicio.get("unidad_cobro") or "").strip().lower() == familia["unidad"]


def es_incoherente(servicio: dict) -> bool:
    """La mano de obra sola supera el mínimo con materiales."""
    mo, cm = servicio.get("precio_solo_mano_obra") or {}, servicio.get("precio_con_materiales") or {}
    return bool(mo.get("min") and cm.get("min") and mo["min"] > cm["min"])


def _completo(rango: Optional[dict]) -> bool:
    rango = rango or {}
    return all(isinstance(rango.get(k), (int, float)) and rango.get(k) > 0 for k in ("min", "max"))


def tipo_de_rango(servicio: Optional[dict], clave: Optional[str] = None) -> Optional[str]:
    """CON_MATERIALES, SOLO_MANO_OBRA o None (sin rango). Solo si su familia
    está en el archivo de datos, con la unidad de la familia, coherente y con
    precio de mano de obra; sin precio con materiales, solo si es por m²."""
    if not servicio:
        return None
    clave = clave or _clave_de(servicio)
    familia = familia_de(clave)
    if familia is None or precio_oculto(clave) or not _unidad_coincide(servicio, familia) \
            or es_incoherente(servicio) or not _completo(servicio.get("precio_solo_mano_obra")):
        return None
    if familia.get("solo_mano_obra"):
        return SOLO_MANO_OBRA if familia.get("unidad", "m2") == "m2" else None  # N24: mesones
    if _completo(servicio.get("precio_con_materiales")):
        return CON_MATERIALES
    return SOLO_MANO_OBRA if familia.get("unidad", "m2") == "m2" else None


def apto(servicio: Optional[dict], clave: Optional[str] = None) -> bool:
    """¿Se puede mostrar un rango (de cualquiera de los dos tipos) de este servicio?"""
    return tipo_de_rango(servicio, clave) is not None


def incoherentes() -> list:
    """Claves «categoria:id» de los servicios incoherentes del catálogo."""
    datos = servicios_catalogo._cargar()["servicios_por_categoria"]
    return sorted(f"{c}:{i}" for c, servicios in datos.items() for i, s in servicios.items() if es_incoherente(s))


def claves_del_servicio(servicio_ficha: dict) -> tuple:
    """(claves del catálogo, claro, nombre) del servicio de la ficha. Claro:
    un solo servicio; si no, las variantes a las que puede llevar."""
    flujo_id, categoria = servicio_ficha.get("flujo_id"), servicio_ficha.get("flujo_categoria")
    if flujo_id and categoria:
        clave = f"{categoria}:{flujo_id}"
        return [clave], True, lexico.nombre_servicio(clave)
    # N30: el servicio canónico trae el texto con el que se resuelven sus
    # variantes (pintura interior: sin exterior; fachada: solo exterior).
    tipo = servicio_ficha.get("consulta") or ((servicio_ficha.get("tipo") or {}).get("valor") or "")
    resolucion = lexico.resolver(str(tipo))
    if resolucion.tipo == "servicio" and resolucion.clave:
        return [resolucion.clave], True, resolucion.nombre or lexico.nombre_servicio(resolucion.clave)
    if resolucion.tipo == "elegir" and resolucion.opciones:
        claves = sorted(set().union(*[lexico.alcanzables(o) for o in resolucion.opciones]))
        return claves, False, resolucion.nombre or str(tipo)
    return [], False, ""


def _nombre(nombre: str) -> str:
    """El nombre al cliente con artículo (ver nombre_cliente)."""
    return _nombre_con_articulo(nombre)


def nombre_cliente(clave: Optional[str], nombre: str) -> str:
    """«nombres_cliente» del archivo de datos o el nombre del catálogo con artículo."""
    return configuracion()["nombres"].get(clave or "") or _nombre_con_articulo(nombre)


def _nombre_con_articulo(nombre: str) -> str:
    """«Pintura — 2ª mano (acumulado)» -> «la pintura de 2ª mano»;
    «Muros en drywall (2 caras)» -> «los muros en drywall»."""
    limpio = re.sub(r"\s*\([^)]*\)", "", nombre or "")
    limpio = re.sub(r" — (?=\d)", " de ", limpio).replace(" — ", ", ").strip()
    if not limpio:
        return "este trabajo"
    limpio = limpio[:1].lower() + limpio[1:]
    if re.match(r"(?:el|la|los|las|este|esta|un|una|unos|unas)\b", limpio):
        return limpio
    primera = re.split(r"[\s/,]", limpio)[0]
    if primera.endswith("as"):
        articulo = "las"
    elif primera.endswith("s"):
        articulo = "los"
    elif primera.endswith(("a", "ión", "ion", "dad")):
        articulo = "la"
    else:
        articulo = "el"
    return f"{articulo} {limpio}"


def _verbo(servicio: str) -> str:
    """«va» o «van» (los muros en drywall van entre...)."""
    return "van" if re.match(r"(?:los|las)\s", servicio) else "va"


def _verbo_costar(servicio: str) -> str:
    """«cuesta» o «cuestan»."""
    return "cuestan" if re.match(r"(?:los|las)\s", servicio) else "cuesta"


def _rango(minimo: int, maximo: int) -> str:
    """«entre $15.000 y $25.000» (o «de $15.000» si es un solo valor)."""
    if int(minimo) == int(maximo):
        return f"de {rv.formatear_cop(int(minimo))}"
    return rv.formatear_rango_cop({"min": int(minimo), "max": int(maximo)})


def _valor(minimo: int, maximo: int) -> str:
    """«$12.000» o «entre $6.000 y $18.000» (la mano de obra)."""
    return rv.formatear_rango_cop({"min": int(minimo), "max": int(maximo)})


def _ejemplo_de(familias: list) -> Optional[float]:
    """El tamaño del ejemplo (m²) si todas las variantes coinciden; None: sin ejemplo."""
    defecto = configuracion()["ejemplo"]
    tamanos = {f.get("ejemplo_m2", defecto) if "ejemplo_m2" in f else defecto for f in familias}
    if len(tamanos) != 1:
        return None
    tamano = tamanos.pop()
    return float(tamano) if tamano else None


def calcular(servicio_ficha: Optional[dict]) -> Optional[dict]:
    """{"texto", "claves", "tipo", "min", "max", "mo_min", "mo_max", "ejemplo_min",
    "ejemplo_max", "variantes", "unidad"} o None si no aplica (ver la guía).
    Solo mano de obra: "min" y "max" (con materiales) quedan en None."""
    if not servicio_ficha:
        return None
    claves, claro, nombre = claves_del_servicio(servicio_ficha)
    servicios = [(c, _por_clave(c)) for c in claves]
    if claro:
        if not servicios or not apto(servicios[0][1], servicios[0][0]):
            return None
        tipo = tipo_de_rango(servicios[0][1], servicios[0][0])
    else:
        tipos = {c: tipo_de_rango(s, c) for c, s in servicios}
        tipo = CON_MATERIALES if CON_MATERIALES in tipos.values() else SOLO_MANO_OBRA
        servicios = [(c, s) for c, s in servicios if tipos[c] == tipo]
        if not servicios:
            return None
        # Las variantes se juntan solo si se cobran igual (todas por m², o todas por unidad).
        unidad = familia_de(servicios[0][0]).get("unidad", "m2")
        servicios = [(c, s) for c, s in servicios if familia_de(c).get("unidad", "m2") == unidad]
        claro = len(servicios) == 1
    familias = [familia_de(c) for c, _ in servicios]
    unidad = familias[0].get("unidad", "m2")
    unidad_texto = familias[0].get("unidad_texto") or ("m²" if unidad == "m2" else unidad)
    con_mat = tipo == CON_MATERIALES
    cm_min = min(s["precio_con_materiales"]["min"] for _, s in servicios) if con_mat else None
    cm_max = max(s["precio_con_materiales"]["max"] for _, s in servicios) if con_mat else None
    mo_min = min(s["precio_solo_mano_obra"]["min"] for _, s in servicios)
    mo_max = max(s["precio_solo_mano_obra"]["max"] for _, s in servicios)
    segunes = {f.get("segun") or SEGUN_ACABADO for f in familias}
    acabado = "" if claro else (segunes.pop() if len(segunes) == 1 else SEGUN_ACABADO)
    # N24: si todas las variantes cuestan lo mismo, no se dice «según…».
    mismo_precio = not con_mat and mo_min == mo_max
    if mismo_precio:
        acabado = ""
    aparte = not con_mat and all(f.get("material_aparte") for f in familias)
    tamano = _ejemplo_de(familias) if unidad == "m2" and con_mat else None
    ej_min = redondear_millar(cm_min * tamano) if tamano else None
    ej_max = redondear_millar(cm_max * tamano) if tamano else None
    nombre_al_cliente = nombre_cliente(servicios[0][0], nombre) if claro else _nombre_con_articulo(nombre)

    def armar(servicio: str) -> str:
        if tipo == SOLO_MANO_OBRA:
            return (TEXTO_SOLO_MO_APARTE if aparte else TEXTO_SOLO_MO).format(servicio=servicio, verbo=_verbo_costar(servicio), acabado=acabado,
                                        mo=_valor(mo_min, mo_max))
        if unidad != "m2":
            return TEXTO_UNIDAD.format(servicio=servicio, verbo=_verbo(servicio), acabado=acabado,
                                       rango=_rango(cm_min, cm_max), unidad=unidad_texto, mo=_valor(mo_min, mo_max))
        ejemplo = EJEMPLO.format(ejemplo=f"{tamano:g}", total=_rango(ej_min, ej_max)) if tamano else ""
        return TEXTO.format(servicio=servicio, verbo=_verbo(servicio), acabado=acabado, rango=_rango(cm_min, cm_max),
                            unidad=unidad_texto, mo=_valor(mo_min, mo_max), ejemplo=ejemplo)

    texto = armar(nombre_al_cliente)
    cortos = {f.get("nombre_corto") for f in familias}
    corto = cortos.pop() if len(cortos) == 1 and None not in cortos else None
    if len(texto.split()) > MAX_PALABRAS and corto:
        texto = armar(corto)  # «la pintura», «los closets»
    if len(texto.split()) > MAX_PALABRAS:
        texto = armar("este trabajo")
    detalle = [{"clave": c, "etiqueta": e, "cm_min": (s.get("precio_con_materiales") or {}).get("min"),
                "cm_max": (s.get("precio_con_materiales") or {}).get("max"),
                "mo_min": s["precio_solo_mano_obra"]["min"], "mo_max": s["precio_solo_mano_obra"]["max"]}
               for (c, s), e in zip(servicios, _etiquetas([nombre_cliente(c, s.get("nombre") or "")
                                                          for c, s in servicios]))]
    mo_unidad = " por m²" if unidad == "m2" else ""
    if not claro and con_mat and 2 <= len(servicios) <= 4:
        # N23 (4.1): por variante, no mezclado.
        lista = "; ".join(f"{d['etiqueta']}: {_guion(d['cm_min'], d['cm_max'])}" for d in detalle)
        for nombre_var in (nombre_al_cliente, corto):
            if not nombre_var:
                continue
            candidato = TEXTO_VARIANTES.format(servicio=nombre_var, verbo=_verbo(nombre_var), unidad=unidad_texto,
                                               lista=lista, mo=_valor(mo_min, mo_max), mo_unidad=mo_unidad)
            if len(candidato.split()) <= MAX_PALABRAS_VARIANTES:
                texto = candidato
                break
    usado = nombre_al_cliente if nombre_al_cliente in texto else (corto if corto and corto in texto
                                                                  else "este trabajo")
    segun = "" if claro or mismo_precio else (acabado.rstrip(",") if acabado else "")
    if con_mat:
        resumen = (f"Como te conté, {usado} {_verbo(usado)} {_rango(cm_min, cm_max)} por {unidad_texto} con "
                   f"materiales{segun}" + FINAL_RESUMEN)
    else:
        resumen = (f"Como te conté, {usado} {_verbo_costar(usado)} {_valor(mo_min, mo_max)} por m² solo en mano "
                   f"de obra{segun}" + (" (el material va aparte)" if aparte else "") + FINAL_RESUMEN)
    return {"texto": texto, "claves": [c for c, _ in servicios], "variantes": not claro, "unidad": unidad,
            "tipo": tipo, "nombre": usado, "material_aparte": aparte, "detalle": detalle, "resumen": resumen, "unidad_texto": unidad_texto,
            "min": cm_min, "max": cm_max, "mo_min": mo_min, "mo_max": mo_max,
            "ejemplo_min": int(ej_min) if ej_min else None, "ejemplo_max": int(ej_max) if ej_max else None,
            "ejemplo_m2": tamano}


# ---------------------------------------------------------------------------
# N23: etiquetas de variantes, varios servicios y total con la medida
# ---------------------------------------------------------------------------
_PREPOSICIONES = {"a", "de", "en", "con", "para", "del"}


def _etiquetas(nombres: list) -> list:
    """«la pintura a una mano», «la pintura a dos manos» -> «a una mano», «a
    dos manos» (se quita lo común, sin dejar colgada una preposición)."""
    partidos = [n.split() for n in nombres]
    comun = 0
    while all(len(p) > comun + 1 for p in partidos) and len({p[comun].lower() for p in partidos}) == 1:
        comun += 1
    while comun and partidos[0][comun - 1].lower() in _PREPOSICIONES:
        comun -= 1
    if len(nombres) < 2 or comun == 0:
        return list(nombres)
    return [" ".join(p[comun:]) for p in partidos]


def _guion(minimo, maximo) -> str:
    """«$6.000–$9.000» (o «$6.000» si es un solo valor)."""
    if minimo is None:
        return ""
    if int(minimo) == int(maximo):
        return rv.formatear_cop(int(minimo))
    return f"{rv.formatear_cop(int(minimo))}–{rv.formatear_cop(int(maximo))}"


def _lista_y(nombres: list) -> str:
    nombres = [n for n in nombres if n]
    if len(nombres) <= 1:
        return "".join(nombres)
    return ", ".join(nombres[:-1]) + " y " + nombres[-1]


def _de(nombre: str) -> str:
    return re.sub(r"^de el\b", "del", f"de {nombre}")


def _nucleo(texto: str) -> str:
    for cierre in (CIERRE_CON_MATERIALES, CIERRE_SEGUIR):
        if texto.endswith(cierre):
            return texto[:-len(cierre)].strip()
    return texto.strip()


def _nombre_ficha(servicio_ficha: dict) -> str:
    nombre = str((servicio_ficha.get("tipo") or {}).get("valor") or "").strip()
    if servicio_ficha.get("libre") or re.match(r"\w+(?:ar|er|ir)\b", nombre.lower()):
        return nombre  # «instalar una piscina» (un verbo no lleva artículo)
    return _nombre_con_articulo(nombre)


def _cobertura(plantilla: str, cubiertos: list, otros: list) -> str:
    return plantilla.format(cubiertos=_lista_y(cubiertos).replace("de el ", "del "),
                            otros=_lista_y(otros), verbo="cotizan" if len(otros) > 1 else "cotiza").replace(
        "solo de el ", "solo del ")


def para_ficha(servicios_ficha: list) -> Optional[dict]:
    """N23 (4.2): la referencia de los servicios de la ficha que la tengan y,
    si hay otros, cuáles se cotizan aparte. Un solo servicio: calcular()."""
    # Un servicio guardado como texto libre (N23, «por definir en la visita») nunca lleva referencia.
    calculos = [(s, None if s.get("libre") else calcular(s)) for s in servicios_ficha if s]
    con = [(s, c) for s, c in calculos if c]
    sin = [_nombre_ficha(s) for s, c in calculos if not c]
    if not con:
        return None
    if len(con) == 1 and not sin:
        return dict(con[0][1], cubre=[con[0][1]["nombre"]], sin_referencia=[])
    partes = []
    for i, (_, c) in enumerate(con):
        nucleo = _nucleo(c["texto"])
        if i:
            nucleo = nucleo.replace("Como referencia, ", "", 1)
            nucleo = nucleo[:1].upper() + nucleo[1:]
        partes.append(nucleo)
    cubiertos = [c["nombre"] for _, c in con]
    if sin:
        partes.append(_cobertura(COBERTURA, cubiertos, sin))
    hay_materiales = any(c["tipo"] == CON_MATERIALES for _, c in con)
    texto = " ".join(partes) + (CIERRE_CON_MATERIALES if hay_materiales else CIERRE_SEGUIR)
    primero = con[0][1]
    resumen = "; ".join(c["resumen"][:-len(FINAL_RESUMEN)].replace("Como te conté, ", "", 1) if i else
                        c["resumen"][:-len(FINAL_RESUMEN)] for i, (_, c) in enumerate(con)) + FINAL_RESUMEN
    return dict(primero, texto=texto, claves=[k for _, c in con for k in c["claves"]], cubre=cubiertos,
                sin_referencia=sin, resumen=resumen)


def _m2_de(servicio_ficha: dict) -> Optional[float]:
    medida = servicio_ficha.get("medida") or {}
    valor = medida.get("valor") if isinstance(medida, dict) else None
    if not isinstance(valor, dict) or valor.get("pendiente_visita") or valor.get("unidad") != "m2":
        return None
    try:
        numero = float(valor.get("valor"))
    except (TypeError, ValueError):
        return None
    return numero if numero > 0 else None


def redondear_millar(valor: float) -> int:
    """N26: al millar más cercano, con la mitad hacia arriba ($92.500 ->
    $93.000). round() de Python redondea la mitad al par ($92.000)."""
    return int((Decimal(str(valor)) / 1000).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * 1000)


def _por(rango_min, rango_max, m2: float) -> tuple:
    return redondear_millar(rango_min * m2), redondear_millar(rango_max * m2)


def total_para_ficha(servicios_ficha: list) -> Optional[dict]:
    """N23 (4.3): con la medida en m² conocida, el total aproximado de cada
    servicio de la ficha que tenga referencia por m²; los demás se cotizan
    aparte. None si ninguno tiene medida y referencia."""
    partes, cubiertos, otros, resumenes = [], [], [], []
    hay_materiales = False
    varios = len([s for s in servicios_ficha if s]) > 1
    claves = []
    for s in servicios_ficha:
        if not s:
            continue
        c = None if s.get("libre") else calcular(s)
        m2 = _m2_de(s)
        if not c or not m2 or c["unidad"] != "m2":
            otros.append(_nombre_ficha(s))
            continue
        m2_txt = f"{m2:g}".replace(".", ",")  # N24: «2,5 m²»
        inicio = f"Para {c['nombre']}, con {m2_txt} m²," if varios else f"Con {m2_txt} m²,"
        mo = _valor(*_por(c["mo_min"], c["mo_max"], m2))
        if c["tipo"] == CON_MATERIALES and c["variantes"] and len(c["detalle"]) > 1:
            lista = "; ".join(f"{d['etiqueta']}: {_guion(*_por(d['cm_min'], d['cm_max'], m2))}" for d in c["detalle"])
            parte = TOTAL_VARIANTES.format(inicio=inicio, lista=lista, mo=mo)
        elif c["tipo"] == CON_MATERIALES:
            parte = TOTAL_CON_MATERIALES.format(inicio=inicio, total=_rango(*_por(c["min"], c["max"], m2)), mo=mo)
        elif c.get("material_aparte"):
            parte = TOTAL_SOLO_MO_APARTE.format(inicio=inicio, mo=mo)  # N24: mesones
        else:
            parte = TOTAL_SOLO_MO.format(inicio=inicio, mo=mo)
        hay_materiales = hay_materiales or c["tipo"] == CON_MATERIALES or bool(c.get("material_aparte"))
        partes.append(parte)
        cubiertos.append(c["nombre"])
        claves += c["claves"]
        # El resumen, en una frase: el total de punta a punta.
        if c["tipo"] == CON_MATERIALES:
            corto = f"{inicio} serían aproximadamente {_rango(*_por(c['min'], c['max'], m2))} con materiales"
        else:
            corto = (f"{inicio} serían aproximadamente {mo} solo en mano de obra"
                     + (" (el material va aparte)" if c.get("material_aparte") else ""))
        resumenes.append(corto[0].lower() + corto[1:])
    if not partes:
        return None
    if otros:
        partes.append(_cobertura(COBERTURA_TOTAL, cubiertos, otros))
    texto = " ".join(partes) + (CIERRE_TOTAL if hay_materiales else "") + CIERRE_SEGUIR
    resumen = "Como te conté, " + "; ".join(resumenes) + FINAL_RESUMEN
    return {"texto": texto, "claves": claves, "cubre": cubiertos, "sin_referencia": otros, "resumen": resumen}
