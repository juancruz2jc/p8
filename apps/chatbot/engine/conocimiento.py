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
UMBRAL_TIPEO = 0.8
PUNTAJE_FUERTE = 2.0
LARGO_ESPECIFICA = 6  # una sola palabra clave de este largo ya es específica
MAX_TOKENS_DATOS = 220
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
    if len(a) < 4 or len(b) < 4 or a[0] != b[0]:
        return False  # el error de tipeo casi nunca está en la primera letra
    return difflib.SequenceMatcher(None, a, b).ratio() >= UMBRAL_TIPEO


def _palabras(texto: str) -> list:
    base = normalizar(texto).split()
    salida = list(base)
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


def puntaje(entrada: dict, palabras: list) -> float:
    pesos = [p for p in (_frase_en(f, palabras) for f in entrada.get("palabras_clave") or []) if p]
    if not pesos:
        return 0.0
    # La mejor frase más medio punto por cada otra frase distinta que coincida.
    return max(pesos) + 0.5 * (len(pesos) - 1)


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
    return primero.entrada if primero.aprobada else None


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
    Lista vacía si nada se relaciona con el mensaje."""
    from . import llm_cliente
    salida, usados = [], llm_cliente.estimar_tokens(ENCABEZADO_DATOS)
    for entrada in aprobadas_para(texto):
        respuesta = str(entrada.get("respuesta_aprobada") or "").replace("{whatsapp}", _whatsapp())
        costo = llm_cliente.estimar_tokens(respuesta)
        if usados + costo > max_tokens:
            if salida:
                break
            respuesta = respuesta[: max(80, (max_tokens - usados) * 4)].rsplit(" ", 1)[0] + "…"
            costo = llm_cliente.estimar_tokens(respuesta)
        salida.append(respuesta)
        usados += costo
    return salida


def _whatsapp() -> str:
    from .contacto_persona import whatsapp_valido
    return whatsapp_valido() or "el WhatsApp de p8"


def texto_aprobado(entrada: dict) -> str:
    return str(entrada.get("respuesta_aprobada") or "").replace("{whatsapp}", _whatsapp())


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
