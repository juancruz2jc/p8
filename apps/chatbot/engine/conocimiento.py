# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/conocimiento.py
# -----------------------------------------------------------------------------
# Base de conocimiento de p8 (data/conocimiento_p8.json): búsqueda tolerante a
# errores de tipeo, sin modelo (funciona con LLM_PROVEEDOR=ninguno).
# - buscar_conocimiento(texto, k=2): las entradas más parecidas con su puntaje.
# - aprobada_fuerte(texto): la entrada APROBADA con coincidencia fuerte (para
#   responder sin modelo, 4c), o None.
# - bloque_datos_empresa(texto): el bloque DATOS_EMPRESA de la parte dinámica
#   del prompt del nivel 3 (máx. ~220 tokens, solo entradas aprobadas).
# - corregir_tipeo(norm): corrige errores pequeños SOLO para las reglas
#   ("holas", "otra vex", "Popaán"); nunca se muestra al cliente. Corrige solo
#   con coincidencia fuerte (difflib >= 0.8); si duda, deja la palabra igual y
#   el turno lo entiende el modelo.
# - Agregar una entrada o un sinónimo: docs/base_conocimiento.md. Los textos
#   aprobados NO se editan aquí: se copian tal cual del dueño.
# - N16 (dic-2026): campos opcionales por entrada (compatibles con el JSON
#   anterior): «sinonimos» (más frases clave, cuentan igual que
#   palabras_clave para recuperar, pero solas no llegan a coincidencia
#   fuerte: TOPE_SOLO_SINONIMOS), «palabras_excluyentes» (si alguna está en el mensaje, la
#   entrada no se recupera: «alturas» saca la cobertura) y «respuesta_corta»
#   (la que entra a DATOS_EMPRESA; sin ella, la respuesta aprobada; en una
#   entrada por confirmar es el texto seguro de su política, ver
#   conductor_politicas.texto_seguro). SINONIMOS trae verbos de servicio y
#   jerga; FRASES_SINONIMOS, los de varias palabras («tabla roca»). «Pañete» NO
#   es repello: tiene su propia entrada (paniete_yeso). La tolerancia de tipeo
#   no se aplica a palabras de 4 letras o menos ni si el largo difiere en más
#   de 1 letra («esta» ya no es «estafa»).
# - N25 (dic-2026): entradas de SERVICIOS (tema «servicio», ids srv_*; borrador
#   N17 aprobado). Campos: «respuesta_corta» (= respuesta_aprobada), «que_incluye»
#   (el detalle) o «sin_detalle»: true (8 servicios sin contenido general).
#   DATOS_EMPRESA: la respuesta corta de cada resultado SIEMPRE; el «qué incluye»
#   solo si el mensaje lo pide (pide_detalle) y solo del PRIMER resultado, dentro
#   del tope de MAX_TOKENS_DATOS (se recorta el detalle, nunca las cortas). Con
#   «sin_detalle», ante «¿qué incluye?»: SIN_DETALLE (el alcance se define en la
#   visita técnica). Respuestas fijas (aprobada_fuerte): texto_respuesta(); una
#   entrada de servicio solo da respuesta fija a «¿hacen X?» / «¿qué incluye X?»
#   (servicio_responde_fijo: no a «¿qué es…?», «¿por qué…?», «¿A o B?», ni si dos
#   servicios empatan). Sin precios en ninguna entrada.
# - N27: el «qué incluye» se entrega sin las oraciones que la respuesta corta ya
#   dice (_sin_lo_ya_dicho), para no repetir frases en la misma respuesta.
# =============================================================================
import difflib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

from . import lexico

RUTA = Path(__file__).resolve().parent / "data" / "conocimiento_p8.json"
APROBADO = "aprobado"
POR_CONFIRMAR = "por_confirmar"
# N16: 0.82 y no 0.8: con 0.8 «pintada» se tomaba por «pañetada» y «arena» por
# «abren»; «vicita» (0.83) y «popaan» (0.92) siguen tolerados.
UMBRAL_TIPEO = 0.82
LARGO_MIN_TIPEO = 5      # palabras más cortas solo coinciden exactas (N16)
DIFERENCIA_MAX_TIPEO = 1  # letras de diferencia máxima entre las dos palabras (N16)
PUNTAJE_FUERTE = 2.0
LARGO_ESPECIFICA = 6  # una sola palabra clave de este largo ya es específica
MAX_TOKENS_DATOS = 220
# N25: detalle de los servicios.
SIN_DETALLE = "El alcance exacto de ese trabajo se define en la visita técnica."
PREFIJO_DETALLE = "Qué incluye: "
MIN_TOKENS_DETALLE = 12  # menos que esto no vale la pena: se omite el detalle
TEMA_SERVICIO = "servicio"
# Preguntas de explicación: una entrada de servicio («Sí hacemos X…») no las responde.
_PREGUNTA_CONCEPTO = re.compile(
    r"\b(?:que es|que son|por que|porque|cual es mejor|cual es la diferencia|diferencia entre|hay que)\b"
    r"|^\W*como (?!lo |la |los |las |es el )\w+"
    r"|^\W*\w+ o \w+\W*$")
_PIDE_DETALLE = re.compile(
    r"\b(?:que|qu) (?:incluye|incluyen|trae|traen|comprende|abarca|cubre|lleva|implica)\b"
    r"|\bincluye(?:n)?\b|\bincluido\b|\ben que consiste\b|\bconsiste\b|\balcance\b"
    r"|\bque (?:hacen|trabajos hacen) en\b|\bque le hacen\b|\bpaso a paso\b"
    r"|\bcomo (?:lo|la|los|las) hacen\b|\bcomo es el (?:proceso|trabajo)\b")
ENCABEZADO_DATOS = ("Datos aprobados de la empresa (úsalos para responder; si no alcanzan, dilo y ofrece "
                    "anotar la pregunta; no inventes):")

# Palabras que no cuentan como contenido en una frase clave.
_VACIAS = {"a", "al", "de", "del", "el", "la", "las", "los", "en", "y", "o", "un", "una", "que", "por", "con",
           "se", "su", "sus", "mi", "me", "es", "lo", "le", "para", "hasta", "como", "cual", "cuales", "donde",
           "x", "q", "ustedes", "tienen", "hay", "son"}
# Sinónimos: palabra del cliente -> palabra canónica que también se busca.
SINONIMOS = {
    "unicamente": "solo", "solamente": "solo", "nomas": "solo", "tambien": "solo",
    "garantizan": "garantia", "garantizado": "garantia",
    "demoran": "demoran", "demora": "demoran", "tardan": "demoran", "tarda": "demoran", "demoras": "demoran",
    "plazos": "plazo", "tiempo": "plazo",
    "seria": "seriedad", "serios": "seriedad", "serio": "seriedad", "confiables": "confiable",
    "trayectoria": "seriedad", "legales": "legal",
    "rural": "campo", "vereda": "campo", "veredas": "campo", "finca": "campo", "rurales": "campo",
    "abren": "horario", "cierran": "horario", "horarios": "horario",
    "ciudad": "popayan", "municipio": "municipios", "pueblo": "municipios", "pueblos": "municipios",
    "x": "por", "q": "que", "k": "que",
    # N16: verbos de servicio (respuestas del dueño, 6-dic-2026; docs/diagnostico_conocimiento.md).
    "instalan": "instalar", "instalen": "instalar", "instala": "instalar", "ponen": "instalar",
    "poner": "instalar", "pongan": "instalar", "colocan": "instalar", "colocar": "instalar",
    "coloquen": "instalar",
    "cambian": "cambiar", "cambien": "cambiar", "cambio": "cambiar",
    "arreglan": "arreglar", "arreglen": "arreglar", "arreglo": "arreglar", "reparan": "arreglar",
    "reparar": "arreglar",
    "pintan": "pintura", "pintar": "pintura", "pinten": "pintura", "pintada": "pintura", "pintado": "pintura",
    "enchapan": "enchape", "enchapar": "enchape", "enchapen": "enchape", "enchapado": "enchape",
    "enchapes": "enchape",
    "tumban": "demolicion", "tumbar": "demolicion", "tumben": "demolicion", "tumbarlo": "demolicion",
    "demuelen": "demolicion", "demoler": "demolicion",
    "desmontan": "desmonte", "desmontar": "desmonte", "desmonten": "desmonte",
    "funden": "fundir", "fundan": "fundir",
    "nivelan": "nivelacion", "nivelar": "nivelacion", "nivelen": "nivelacion",
    # N16: jerga y nombres regionales -> término de los documentos.
    "baldosa": "ceramica", "baldosas": "ceramica", "ceramicas": "ceramica", "azulejo": "ceramica",
    "azulejos": "ceramica",
    "mesones": "meson", "mezon": "meson",
    "tubo": "tuberia", "tubos": "tuberia", "tuberias": "tuberia", "caneria": "tuberia",
    "empaste": "estuco", "masilla": "estuco", "estucar": "estuco", "estucado": "estuco",
    "canal": "canales", "canaleta": "canales", "canaletas": "canales",
    "bajantes": "bajante",
    "goteras": "gotera", "gotea": "gotera", "filtracion": "gotera", "filtraciones": "gotera",
    "filtra": "gotera", "humedad": "gotera", "humedades": "gotera",
    "tejas": "teja", "tejado": "teja", "tejados": "teja",
    "panetar": "panete", "panetada": "panete", "empanete": "panete", "panetes": "panete",
}
# N16: sinónimos de varias palabras (texto normalizado) -> palabras que también se buscan.
FRASES_SINONIMOS = {
    "tabla roca": ("cielo", "raso", "drywall"),
    "techo falso": ("cielo", "raso", "drywall"),
    "la placa": ("placa", "entrepiso"),
}

# Vocabulario de las reglas para corregir_tipeo (palabras y pares).
VOCABULARIO_REGLAS = (
    "hola", "buenas", "buenos", "gracias", "chao", "adios", "quiero", "necesito", "cotizar", "cotizacion",
    "popayan", "remodelar", "remodelacion", "construir", "construccion", "garantia", "horario", "servicio",
    "servicios", "asesor", "persona", "ayuda", "ayudame", "explicame", "repiteme", "entiendo", "cancelar",
)
# Errores frecuentes que difflib no alcanza (cambian la primera letra).
FIJAS_REGLAS = {"kiero": "quiero", "kiere": "quiere", "kisiera": "quisiera", "q": "que", "xq": "porque",
                "pq": "porque", "x": "por", "ola": "hola", "olas": "hola"}
FRASES_REGLAS = ("otra vez", "de nuevo", "buenas tardes", "buenos dias", "buenas noches", "muchas gracias",
                 "no entiendo", "no entendi")


@dataclass(frozen=True)
class Resultado:
    entrada: dict
    puntaje: float
    fuerte: bool

    @property
    def aprobada(self) -> bool:
        return self.entrada.get("estado") == APROBADO and bool(self.entrada.get("respuesta_aprobada"))


@lru_cache(maxsize=1)
def _cargar(ruta: str, _marca: float) -> tuple:
    datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    return tuple(datos.get("entradas") or [])


def entradas() -> tuple:
    """Las entradas de conocimiento_p8.json (se recargan si el archivo cambia)."""
    return _cargar(str(RUTA), RUTA.stat().st_mtime)


def normalizar(texto: str) -> str:
    """Sin tildes, minúsculas, sin signos y sin letras repetidas de más
    ("holaaa" -> "hola"; "ll" y "rr" se conservan)."""
    norm = lexico.normalizar(texto)
    return re.sub(r"([a-z])\1{2,}", r"\1", norm)


def _parecida(a: str, b: str) -> bool:
    if a == b:
        return True
    if len(a) < LARGO_MIN_TIPEO or len(b) < LARGO_MIN_TIPEO or a[0] != b[0]:
        return False  # el error de tipeo casi nunca está en la primera letra
    from .preguntas_reglas import _es_objeto
    if _es_objeto(a) or _es_objeto(b):
        return False  # N48 (1b): «zapatos» no es «zapatas»
    if abs(len(a) - len(b)) > DIFERENCIA_MAX_TIPEO:
        return False  # «esta» no es «estafa»
    return difflib.SequenceMatcher(None, a, b).ratio() >= UMBRAL_TIPEO


def _palabras(texto: str) -> list:
    norm = normalizar(texto)
    base = norm.split()
    salida = list(base)
    relleno = f" {norm} "
    for frase, canones in FRASES_SINONIMOS.items():
        if f" {frase} " in relleno:
            salida += [c for c in canones if c not in salida]
    for p in base:
        canon = SINONIMOS.get(p)
        if canon and canon not in salida:
            salida.append(canon)
    return salida


def _frase_en(frase: str, palabras: list) -> Optional[float]:
    """Peso de la frase clave si todas sus palabras están en el mensaje."""
    partes = normalizar(frase).split()
    if not partes:
        return None
    usadas = set()
    for parte in partes:
        indice = next((i for i, p in enumerate(palabras) if i not in usadas and (
            p == parte if parte in _VACIAS or len(parte) < 4 else _parecida(p, parte))), None)
        if indice is None:
            return None
        usadas.add(indice)
    contenido = [p for p in partes if p not in _VACIAS]
    peso = float(len(contenido) or 0.5)
    if len(contenido) == 1 and (len(contenido[0]) >= LARGO_ESPECIFICA
                                or (len(partes) >= 2 and len(contenido[0]) >= 5)):
        peso = max(peso, PUNTAJE_FUERTE)  # "garantia", "popayan", "el tambo", "en el campo"
    return peso


def frases_clave(entrada: dict) -> list:
    """palabras_clave más los «sinonimos» opcionales de la entrada (N16)."""
    return list(entrada.get("palabras_clave") or []) + list(entrada.get("sinonimos") or [])


def excluida(entrada: dict, palabras: list) -> bool:
    """¿El mensaje trae alguna de las «palabras_excluyentes» de la entrada?
    (palabra o frase exacta, sin tolerancia de tipeo)."""
    relleno = f" {' '.join(palabras)} "
    return any(f" {normalizar(x)} " in relleno for x in entrada.get("palabras_excluyentes") or [] if normalizar(x))


# Solo con «sinonimos» de la entrada (sin ninguna palabra_clave) el puntaje no
# llega a fuerte: amplían lo que recibe el modelo (DATOS_EMPRESA) pero no
# disparan una respuesta fija («cuánto vale pintar» no es la lista de servicios).
TOPE_SOLO_SINONIMOS = PUNTAJE_FUERTE - 0.5


def puntaje(entrada: dict, palabras: list) -> float:
    if excluida(entrada, palabras):
        return 0.0
    pesos = [p for p in (_frase_en(f, palabras) for f in entrada.get("palabras_clave") or []) if p]
    extra = [p for p in (_frase_en(f, palabras) for f in entrada.get("sinonimos") or []) if p]
    if not pesos:
        return min(max(extra) + 0.5 * (len(extra) - 1), TOPE_SOLO_SINONIMOS) if extra else 0.0
    # La mejor frase más medio punto por cada otra frase distinta que coincida.
    return max(pesos) + 0.5 * (len(pesos) - 1 + len(extra))


def buscar_conocimiento(texto: str, k: int = 2) -> list:
    """Las k entradas más parecidas al mensaje (aprobadas o por confirmar),
    de mayor a menor puntaje. Lista vacía si nada coincide."""
    palabras = _palabras(texto)
    if not palabras:
        return []
    resultados = []
    for entrada in entradas():
        valor = puntaje(entrada, palabras)
        if valor > 0:
            resultados.append(Resultado(entrada, valor, valor >= PUNTAJE_FUERTE))
    resultados.sort(key=lambda r: (-r.puntaje, r.entrada.get("estado") != APROBADO))
    return resultados[:k]


def aprobada_fuerte(texto: str) -> Optional[dict]:
    """La entrada aprobada con coincidencia fuerte que gana, o None (también si
    gana una por confirmar: ese dato no se responde)."""
    resultados = buscar_conocimiento(texto, k=2)
    if not resultados or not resultados[0].fuerte:
        return None
    primero = resultados[0]
    if primero.entrada.get("tema") == TEMA_SERVICIO and not servicio_responde_fijo(texto, resultados):
        return None  # N25: el modelo (o el respaldo) responde; la entrada sigue en DATOS_EMPRESA
    return primero.entrada if primero.aprobada else None


def servicio_responde_fijo(texto: str, resultados: list) -> bool:
    """N25: una entrada de servicio da respuesta fija solo a «¿hacen X?» o
    «¿qué incluye X?»: no a explicaciones («¿qué es…?», «¿por qué…?», «¿cómo
    hago…?», «¿A o B?») ni cuando dos servicios empatan (no hay uno claro)."""
    if _PREGUNTA_CONCEPTO.search(normalizar(texto)) and not pide_detalle(texto):
        return False
    if len(resultados) > 1 and resultados[1].entrada.get("tema") == TEMA_SERVICIO \
            and resultados[1].puntaje >= resultados[0].puntaje:
        return False
    return True


def confirma_faq(texto: str, ident_faq: str) -> bool:
    """¿La base de conocimiento confirma, con coincidencia fuerte, el mismo
    tema que encontró la FAQ por reglas? Si no coinciden, no es una entrada
    limpia y decide el modelo ("¿me mandan fotos de obras?" no es «cotizar
    sin visita» aunque diga «mandar fotos»)."""
    resultados = buscar_conocimiento(texto, k=2)
    if not resultados or not resultados[0].fuerte:
        return False
    if len(resultados) > 1 and resultados[1].puntaje >= resultados[0].puntaje:
        return False  # empate entre dos temas: no es una entrada limpia
    entrada = resultados[0].entrada
    return entrada.get("id") == ident_faq or f"faq_aprobada.json#{ident_faq} " in (entrada.get("fuente") or "")


def pregunta_sin_dato(texto: str) -> Optional[dict]:
    """La entrada POR CONFIRMAR que gana con coincidencia fuerte, o None."""
    resultados = buscar_conocimiento(texto, k=1)
    if resultados and resultados[0].fuerte and not resultados[0].aprobada:
        return resultados[0].entrada
    return None


def aprobadas_para(texto: str, k: int = 2) -> list:
    """Hasta k entradas aprobadas relacionadas con el mensaje (para el modelo)."""
    return [r.entrada for r in buscar_conocimiento(texto, k=6) if r.aprobada][:k]


def bloque_datos_empresa(texto: str, max_tokens: int = MAX_TOKENS_DATOS) -> list:
    """Los textos aprobados para DATOS_EMPRESA (máx. `max_tokens` en total).
    Lista vacía si nada se relaciona con el mensaje. N25: primero las
    respuestas cortas; luego, si el mensaje lo pide, el «qué incluye» del
    primer resultado en lo que quede del tope."""
    from . import llm_cliente
    salida, usados = [], llm_cliente.estimar_tokens(ENCABEZADO_DATOS)
    entradas_ = aprobadas_para(texto)
    for entrada in entradas_:
        respuesta = texto_datos(entrada)
        costo = llm_cliente.estimar_tokens(respuesta)
        if usados + costo > max_tokens:
            if salida:
                break
            respuesta = respuesta[: max(80, (max_tokens - usados) * 4)].rsplit(" ", 1)[0] + "…"
            costo = llm_cliente.estimar_tokens(respuesta)
        salida.append(respuesta)
        usados += costo
    if salida and not salida[0].endswith("…"):
        detalle = detalle_para(entradas_[0], texto)
        if detalle:
            extra = " " + detalle
            libres = max_tokens - usados
            if llm_cliente.estimar_tokens(extra) > libres:
                extra = extra[: int(libres * 3.5) - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"
            if libres >= MIN_TOKENS_DETALLE and llm_cliente.estimar_tokens(extra) <= libres:
                salida[0] += extra
    return salida


def pide_detalle(texto: str) -> bool:
    """N25: ¿el mensaje pregunta qué incluye el trabajo (alcance, en qué consiste)?"""
    return bool(_PIDE_DETALLE.search(normalizar(texto)))


def _clave_del_detalle(entrada: dict, texto: str) -> bool:
    """N25: el mensaje coincide con una palabra clave que solo está en el «qué
    incluye» (p. ej. «escombros»): la respuesta corta no contesta eso."""
    palabras = _palabras(texto)
    corta, incluye = normalizar(texto_datos(entrada)), normalizar(entrada.get("que_incluye") or "")
    return any(_frase_en(f, palabras) is not None and normalizar(f) in incluye and normalizar(f) not in corta
               for f in entrada.get("palabras_clave") or ())


def detalle_para(entrada: Optional[dict], texto: str) -> str:
    """N25: el «qué incluye» de una entrada de servicio, solo si el mensaje lo
    pide (o si coincidió por una palabra clave que solo está en el detalle):
    «Qué incluye: …» o, con «sin_detalle», SIN_DETALLE (si la respuesta
    corta no lo dice ya). Vacío si no aplica."""
    if not entrada or entrada.get("estado") != APROBADO:
        return ""
    if not pide_detalle(texto) and not _clave_del_detalle(entrada, texto):
        return ""
    incluye = _sin_lo_ya_dicho(str(entrada.get("que_incluye") or "").strip(), texto_datos(entrada))
    if incluye:
        return PREFIJO_DETALLE + incluye
    if entrada.get("sin_detalle"):
        return "" if "alcance" in normalizar(texto_datos(entrada)) else SIN_DETALLE
    return ""


def _sin_lo_ya_dicho(incluye: str, corta: str) -> str:
    """N27: el «qué incluye» sin las oraciones que la respuesta corta ya dice
    (p. ej. srv_rampas): ninguna frase se repite en la misma respuesta."""
    dicho = normalizar(corta)
    oraciones = [o.strip() for o in re.split(r"(?<=\.)\s+", incluye) if o.strip()]
    return " ".join(o for o in oraciones if normalizar(o.rstrip(".")) not in dicho)


def texto_respuesta(entrada: dict, texto: str) -> str:
    """N25: la respuesta fija de una entrada aprobada para este mensaje: el
    texto aprobado y, si pregunta qué incluye, el detalle (o SIN_DETALLE)."""
    if entrada.get("id") == "experiencia":
        from .conductor_memoria import CONFIANZA_CORTA
        return CONFIANZA_CORTA  # N49 (3): nunca el bloque largo del portafolio en el chat
    base = texto_aprobado(entrada)
    detalle = detalle_para(entrada, texto)
    if detalle.startswith(PREFIJO_DETALLE):
        from . import enlaces_servicios
        return enlaces_servicios.detalle_corto(entrada, base)  # N49 (2): 3 puntos cortos como máximo
    return f"{base} {detalle}" if detalle else base


def _whatsapp() -> str:
    from .contacto_persona import whatsapp_legible
    return whatsapp_legible() or "el WhatsApp de p8"  # N46 (5c): «+57 312 319 8088»


# N51 (B5): de las formas de pago se dice solo lo del anticipo y los pagos;
# «Recibimos todas las formas de pago» no se muestra (sonaba a cualquier medio).
_SIN_TODAS_LAS_FORMAS = re.compile(r"\s*(?:Recibimos|Aceptamos) todas las formas de pago\.\s*")


def texto_aprobado(entrada: dict) -> str:
    texto = str(entrada.get("respuesta_aprobada") or "").replace("{whatsapp}", _whatsapp())
    return _SIN_TODAS_LAS_FORMAS.sub(" ", texto).strip() if entrada.get("id") == "formas_pago" else texto


def texto_pagos() -> str:
    """N51 (B5): el texto aprobado del anticipo y los pagos ("" si no hay)."""
    entrada = next((e for e in entradas() if e.get("id") == "formas_pago" and e.get("estado") == APROBADO), None)
    return texto_aprobado(entrada) if entrada else ""


def texto_datos(entrada: dict) -> str:
    """El texto que entra a DATOS_EMPRESA: «respuesta_corta» si la entrada la
    trae; si no, la respuesta aprobada (N16)."""
    corta = str(entrada.get("respuesta_corta") or "") if entrada.get("estado") == APROBADO else ""
    return corta.replace("{whatsapp}", _whatsapp()) if corta else texto_aprobado(entrada)


def texto_seguro(entrada: dict) -> str:
    """Texto seguro de una entrada POR CONFIRMAR (su «respuesta_corta»): dice
    lo que sí se sabe sin afirmar el dato que falta. Vacío si no tiene (N16)."""
    if entrada.get("estado") != POR_CONFIRMAR:
        return ""
    return str(entrada.get("respuesta_corta") or "")


# ---------------------------------------------------------------------------
# Corrección de tipeo SOLO para las reglas
# ---------------------------------------------------------------------------
@lru_cache(maxsize=2048)
def _corregir_palabra(palabra: str) -> str:
    if palabra in FIJAS_REGLAS:
        return FIJAS_REGLAS[palabra]
    if len(palabra) < 4 or palabra in VOCABULARIO_REGLAS:
        return palabra
    try:
        if palabra in lexico.vocabulario() or palabra in lexico.PROTEGIDAS:
            return palabra  # palabra conocida del catálogo: no se toca
    except Exception:
        pass
    cercanas = [c for c in difflib.get_close_matches(palabra, VOCABULARIO_REGLAS, n=2, cutoff=UMBRAL_TIPEO)
                if c[0] == palabra[0]]
    if len(cercanas) == 1 or (len(cercanas) == 2 and difflib.SequenceMatcher(None, palabra, cercanas[0]).ratio()
                              > difflib.SequenceMatcher(None, palabra, cercanas[1]).ratio()):
        return cercanas[0]
    return palabra  # sin candidata clara: se deja igual


def corregir_tipeo(norm: str) -> str:
    """Texto normalizado con errores pequeños corregidos (solo para comparar
    con las reglas; nunca se muestra). "holas" -> "hola", "otra vex" -> "otra
    vez", "popaan" -> "popayan"."""
    palabras = re.sub(r"([a-z])\1{2,}", r"\1", norm or "").split()
    palabras = [_corregir_palabra(p) for p in palabras]
    # Pares de palabras ("otra vex"): la frase entera, con umbral un poco más alto.
    i = 0
    while i < len(palabras) - 1:
        par = f"{palabras[i]} {palabras[i + 1]}"
        if par not in FRASES_REGLAS:
            cercana = difflib.get_close_matches(par, FRASES_REGLAS, n=1, cutoff=0.85)
            if cercana and cercana[0].split()[0] == palabras[i]:
                palabras[i:i + 2] = cercana[0].split()
        i += 1
    return " ".join(palabras)
