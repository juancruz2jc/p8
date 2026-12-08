# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/medidas_cliente.py  (N45, 2 y 3)
# -----------------------------------------------------------------------------
# Las medidas que el cliente escribe, leídas SOLO por reglas (nunca el modelo).
# - leer(texto) -> Lectura o None. Formas: «6x20», «6 por 20», «10x20»,
#   «6 metros de ancho por 3 de alto}», «3 metros por 3», «1 y medio», «1,5»,
#   «metro y medio», «2 de alto y 6 de ancho», «unos 4 por 5», «30 m²»,
#   «15 metros lineales», «6 metros de largo». Con cantidad delante: «Unas 4
#   de unos 2 metros de alto y unos 6 de ancho» -> cantidad 4, lados 2 y 6.
#   El área la calcula el código (1 × 1,5 = 1,5 m²).
# - unidad(servicio) -> "m2" | "ml" | "unidad" | None (texto libre sin unidad):
#   la unidad del catálogo (unidad_cobro) o, si es lineal (canal, baranda,
#   reja…), "ml". RejAs y muebles se miden en metros lineales (pedido N45).
# - cantidad_suelta(texto) -> «4», «son 4», «4 ventanas», «4, ya te lo había
#   dicho» -> 4 (o None).
# - DECISIÓN (2a): con cantidad y medidas («4 ventanas de 2 × 6»), la ficha
#   guarda la CANTIDAD (4) y la medida POR UNIDAD (lados y m² de cada una) en
#   servicio["dimension"]; el resumen dice «4 de unos 2 × 6 m (12 m² cada
#   una)». En trabajos por m² sin cantidad se guarda el área total.
# - UMBRALES (punto 3): área máxima creíble por espacio o trabajo. Por encima,
#   las reglas confirman UNA vez («Es un baño bastante grande; ¿es correcto o
#   eran otras medidas?»). Conservadores a propósito: solo atrapan errores
#   claros (10x20 en un baño). Cambiar aquí y en docs/matriz_caminos.md (N45).
# - texto_lados / texto_anotado: las cifras normalizadas para las plantillas
#   (nunca la frase del cliente).
# Pruebas: tests/guiones/test_n45.py (MedidasTests, MedidaPocoCreibleTests).
# =============================================================================
"""Lectura de medidas y cantidades del cliente (N45)."""

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Optional

# Área máxima creíble (m²). Por unidad en ventanas y puertas.
UMBRALES = {
    "bano": 40.0,
    "cocina": 60.0,
    "cuarto": 60.0,
    "sala": 150.0,
    "patio": 400.0,
    "ventana": 8.0,   # por unidad
    "puerta": 6.0,    # por unidad
    "meson": 15.0,
    "techo": 400.0,
    "fachada": 800.0,
    "general": 2000.0,
}
ESPACIOS = (
    ("bano", r"bano|banos|sanitario|ducha"),
    ("cocina", r"cocina|cocinas"),
    ("cuarto", r"cuarto|cuartos|habitacion|habitaciones|alcoba|alcobas|pieza|piezas"),
    ("sala", r"sala|salas|comedor|sala comedor"),
    ("patio", r"patio|patios|terraza|terrazas|zona de ropas"),
    ("ventana", r"ventana|ventanas|ventanal|ventanales"),
    ("puerta", r"puerta|puertas"),
    ("meson", r"meson|mesones"),
    ("techo", r"techo|techos|tejado|cubierta|cielo raso|cielorraso"),
    ("fachada", r"fachada|fachadas|exterior"),
)
NOMBRE_ESPACIO = {"bano": "un baño", "cocina": "una cocina", "cuarto": "un cuarto", "sala": "una sala",
                  "patio": "un patio", "ventana": "una ventana", "puerta": "una puerta", "meson": "un mesón",
                  "techo": "un techo", "fachada": "una fachada", "general": "un espacio"}

_PALABRAS = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
             "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15,
             "dieciseis": 16, "veinte": 20, "treinta": 30, "cuarenta": 40, "cincuenta": 50}
_RELLENO = re.compile(r"\b(?:unos|unas|como|aprox|aproximadamente|mas o menos|por ahi|por ahi unos|cerca de|"
                      r"alrededor de|casi|mas bien|tal vez|quizas|creo que|creo)\b")
_NUM = r"(\d{1,4}(?:\.\d{1,2})?)"
_UNIDAD = r"(?:\s*(?:m|mt|mts|mtrs?|metros?)\b\.?)?"
_EJES = r"(ancho|largo|alto|altura|fondo|frente|profundidad|longitud)"
_EJE = r"(?:\s*(?:de\s+)?" + _EJES + r")?"
_POR = re.compile(_NUM + _UNIDAD + _EJE + r"\s*(?:x|por)\s*(?:de\s+)?" + _NUM + _UNIDAD + _EJE)
_CON_Y = re.compile(_NUM + _UNIDAD + r"\s*(?:de\s+)?" + _EJES + r"\s*(?:,|y|e)?\s*(?:de\s+)?" + _NUM + _UNIDAD
                    + r"\s*(?:de\s+)?" + _EJES
                    + r"|" + _EJES + r"\s*(?:de\s+)?" + _NUM + _UNIDAD + r"\s*(?:,|y|e)?\s*" + _EJES
                    + r"\s*(?:de\s+)?" + _NUM)
_AREA = re.compile(_NUM + r"\s*(?:m2|m 2|metros? cuadrados?|mts? cuadrados?|mt2|mts2)\b")
_LINEAL = re.compile(_NUM + r"\s*(?:ml|metros? lineales?|mts? lineales?)\b")
_UN_LADO = re.compile(_NUM + _UNIDAD + r"\s*(?:de\s+)?" + _EJES + r"\b|\b" + _EJES + r"\s*(?:de\s+)?" + _NUM)
_METROS = re.compile(_NUM + r"\s*(?:m|mt|mts|mtrs?|metros?)\b")
# La cantidad justo antes de las medidas: «4 de 2 por 6», «4 ventanas de…».
_CANTIDAD_ANTES = re.compile(r"(?:^|\s)(\d{1,3})\s+(?:[a-z]+\s+){0,2}?de\s*$")
_CANTIDAD_SUELTA = re.compile(r"^(?:son|serian|seria|como|unas?|tengo|necesito|quiero|pues|ya te dije|"
                              r"te dije|\s)*(\d{1,3})(?:\s+(?:ventanas?|puertas?|unidades|sanitarios?|"
                              r"inodoros?|lavamanos|piezas|de esas|de esos))?(?:\s*[,.]?\s*(?:ya .*|pues|"
                              r"nada mas|en total|son))*\s*$")


@dataclass
class Lectura:
    m2: Optional[float] = None          # área (total, o por unidad si hay cantidad)
    lados: list = field(default_factory=list)  # [a, b] en metros
    ejes: list = field(default_factory=list)   # ["ancho", "alto"] si los dijo
    cantidad: Optional[int] = None
    ml: Optional[float] = None          # metros lineales dichos como tales
    largo: Optional[float] = None       # el lado que es largo/ancho (para lineales)
    alto: Optional[float] = None

    @property
    def tiene_area(self) -> bool:
        return bool(self.m2)


def normalizar(texto: str) -> str:
    """Minúsculas sin tildes, decimales con punto y fracciones a número."""
    t = unicodedata.normalize("NFKD", (texto or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.replace("×", " x ").replace("*", " x ").replace("²", "2")
    t = re.sub(r"(\d),(\d)", r"\1.\2", t)
    t = re.sub(r"[^a-z0-9.\s]", " ", t)
    t = re.sub(r"(\d)\s*x\s*(\d)", r"\1 x \2", t)
    t = re.sub(r"(\d)(m2|mts2|mt2|m|mts|mt|metros?)\b", r"\1 \2", t)
    t = re.sub(r"\bmetro y medio\b", "1.5 metros", t)
    t = re.sub(r"\bmedio metro\b", "0.5 metros", t)
    t = re.sub(r"\b(\d+)\s+(metros?|mts?|m)\s+y medio\b", lambda m: f"{int(m.group(1)) + 0.5:g} {m.group(2)}", t)
    t = re.sub(r"\b(\d+)\s+y medio\b", lambda m: f"{int(m.group(1)) + 0.5:g}", t)
    palabras = t.split()
    salida = []
    for i, p in enumerate(palabras):
        siguiente = palabras[i + 1] if i + 1 < len(palabras) else ""
        anterior = palabras[i - 1] if i else ""
        if p in ("un", "una", "uno"):
            # «un metro», «por uno»: número; «un baño»: artículo.
            if re.match(r"^(?:m|mt|mts|metros?|y)$", siguiente) or anterior in ("por", "x"):
                salida.append("1")
                continue
        elif p in _PALABRAS:
            salida.append(str(_PALABRAS[p]))
            continue
        salida.append(p)
    t = " ".join(salida)
    t = re.sub(r"\b(\d+)\s+y medio\b", lambda m: f"{int(m.group(1)) + 0.5:g}", t)
    t = re.sub(r"\bmetros? y medio\b", "1.5 metros", t)
    return re.sub(r"\s+", " ", t).strip()


def _f(valor: str) -> Optional[float]:
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return numero if 0 < numero <= 1000 else None


def _cantidad_antes(texto: str, inicio: int) -> Optional[int]:
    m = _CANTIDAD_ANTES.search(texto[:inicio])
    if not m:
        return None
    n = int(m.group(1))
    return n if 1 <= n <= 200 else None


def _con_ejes(lectura: Lectura, ejes: list, lados: list) -> Lectura:
    lectura.ejes = [e for e in ejes if e]
    for eje, lado in zip(ejes, lados):
        if eje in ("alto", "altura"):
            lectura.alto = lado
        elif eje:
            lectura.largo = lectura.largo or lado
    if lectura.largo is None and lectura.alto is not None:
        otros = [l for e, l in zip(ejes, lados) if e not in ("alto", "altura")]
        lectura.largo = otros[0] if otros else None
    return lectura


def leer(texto: str) -> Optional[Lectura]:
    """Las medidas del mensaje (ver la guía). None si no dice ninguna."""
    t = _RELLENO.sub(" ", normalizar(texto))
    t = re.sub(r"\s+", " ", t)
    if not t:
        return None
    for regex in (_CON_Y, _POR):
        m = regex.search(t)
        if not m:
            continue
        grupos = m.groups()
        numeros = [g for g in grupos if g and re.fullmatch(r"[\d.]+", g)]
        ejes = [g for g in grupos if g and not re.fullmatch(r"[\d.]+", g)]
        if len(numeros) < 2:
            continue
        a, b = _f(numeros[0]), _f(numeros[1])
        if a is None or b is None:
            continue
        lectura = Lectura(m2=round(a * b, 2), lados=[a, b], cantidad=_cantidad_antes(t, m.start()))
        if regex is _CON_Y and grupos[0] is None:
            # «alto 2 y ancho 6»: los ejes van antes de cada número.
            ejes_orden = [grupos[4], grupos[6]] if len(grupos) > 6 else ejes
        elif regex is _CON_Y:
            ejes_orden = [grupos[1], grupos[3]]
        else:
            ejes_orden = [grupos[1], grupos[3]]
        return _con_ejes(lectura, list(ejes_orden), [a, b])
    m = _AREA.search(t)
    if m and _f(m.group(1)):
        return Lectura(m2=_f(m.group(1)), cantidad=_cantidad_antes(t, m.start()))
    m = _LINEAL.search(t)
    if m and _f(m.group(1)):
        valor = _f(m.group(1))
        return Lectura(ml=valor, largo=valor)
    m = _UN_LADO.search(t)
    if m:
        numero = m.group(1) or m.group(4)
        eje = m.group(2) or m.group(3)
        valor = _f(numero)
        if valor:
            lectura = Lectura(cantidad=_cantidad_antes(t, m.start()))
            return _con_ejes(lectura, [eje], [valor])
    return None


def cantidad_suelta(texto: str) -> Optional[int]:
    """«4», «son 4», «4 ventanas», «4, ya te lo había dicho»."""
    m = _CANTIDAD_SUELTA.match(normalizar(texto))
    if not m:
        return None
    n = int(m.group(1))
    return n if 1 <= n <= 200 else None


def num(valor) -> str:
    """1.5 -> «1,5»; 12.0 -> «12»."""
    return f"{float(valor):g}".replace(".", ",")


def texto_lados(lectura: Lectura) -> str:
    """«6 × 3 m» (o «6 m de largo»)."""
    if len(lectura.lados) == 2:
        return f"{num(lectura.lados[0])} × {num(lectura.lados[1])} m"
    if lectura.largo:
        return f"{num(lectura.largo)} m de largo"
    if lectura.m2:
        return f"{num(lectura.m2)} m²"
    return ""


# ---------------------------------------------------------------------------
# Unidad del trabajo de la ficha
# ---------------------------------------------------------------------------
_LINEAL_EXTRA = re.compile(r"\b(?:reja|rejas|mueble|muebles|closet|closets)\b")


def _norm(texto: str) -> str:
    t = unicodedata.normalize("NFKD", (texto or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def unidad(servicio_: Optional[dict]) -> Optional[str]:
    """"m2", "ml", "unidad" o None (texto libre sin unidad conocida)."""
    from . import conductor_estado as ce
    from . import estimado_referencial as er
    if not servicio_:
        return None
    nombre = _norm(str((servicio_.get("tipo") or {}).get("valor") or servicio_.get("clave") or ""))
    if servicio_.get("lineal") or ce.es_lineal(nombre) or _LINEAL_EXTRA.search(nombre):
        return "ml"
    if servicio_.get("libre"):
        return None
    try:
        claves, _, _ = er.claves_del_servicio(servicio_)
    except Exception:  # noqa: BLE001 — sin catálogo, se trata como m²
        return "m2"
    unidades = set()
    for clave in claves:
        cobro = _norm(str((er._por_clave(clave) or {}).get("unidad_cobro") or ""))
        if cobro.startswith(("m2", "m²")):
            unidades.add("m2")
        elif cobro.startswith("ml"):
            unidades.add("ml")
        elif cobro.startswith(("unidad", "und", "punto", "pieza", "meson")):  # N46: mesones por mesón
            unidades.add("unidad")
        elif cobro:
            unidades.add("otro")
    if unidades == {"unidad"}:
        return "unidad"
    if unidades == {"ml"}:
        return "ml"
    return "m2"


def espacio_de(*textos: str) -> str:
    """El espacio o el trabajo para el umbral (baño, cocina, ventana…)."""
    junto = " ".join(_norm(t) for t in textos if t)
    for clave, patron in ESPACIOS:
        if re.search(rf"\b(?:{patron})\b", junto):
            return clave
    return "general"


def poco_creible(m2: Optional[float], espacio: str) -> bool:
    return bool(m2) and float(m2) > UMBRALES.get(espacio, UMBRALES["general"])
