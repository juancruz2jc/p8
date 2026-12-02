# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/rules/municipios.py
# -----------------------------------------------------------------------------
# Municipios de Colombia (DIVIPOLA) para validar el municipio sin IA.
# Datos en rules/data/divipola.json (se regenera con tools/generar_divipola.py).
# Alias nuevos (apodos de municipios): ver ALIAS en este archivo.
# =============================================================================
"""
municipios.py
=============
Catálogo DIVIPOLA (DANE) y resolución DETERMINÍSTICA del municipio que el
cliente escribe en Fase 3 — nunca pasa por el LLM: el municipio decide la
política de viáticos (implicación económica) y la dirección de la visita.

Datos: `data/divipola.json`, generado con `python tools/generar_divipola.py`
(municipios gdxc-w37w y centros poblados xaxy-8nri de datos.gov.co).

Orden de resolución de un texto libre (ver `resolver`):
    1. Valor de botón/selector (`__municipio__<código>`) -> exacto.
    2. Nombre de MUNICIPIO (o alias de uso común) dentro del texto, sin
       tildes ni mayúsculas ("vivo en Popayán") -> exacto o, si el nombre
       se repite en varios departamentos, ambiguo. Un departamento escrito
       aparte ("La Unión, Nariño") desambigua.
    3. Nombre de CENTRO POBLADO, solo si el texto no trae nada más que
       palabras de relleno ("vereda", "en", ...) -> su municipio.
    4. Parecido (difflib, ratio >= 0.8) -> "¿Quisiste decir...?".
    5. Nada -> inexistente. No hay respaldo que acepte texto arbitrario.
"""

import difflib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Optional

RUTA_DATOS = Path(__file__).resolve().parent / "data" / "divipola.json"

CODIGO_POPAYAN = "19001"
COD_DPTO_CAUCA = "19"  # primero en el selector: la sede de p8 está en el Cauca
PREFIJO_VALOR = "__municipio__"
UMBRAL_PARECIDO = 0.8
MAX_SUGERENCIAS = 4

# Alias de uso común -> código DANE. El nombre oficial también se reconoce.
ALIAS = {
    "cali": "76001",
    "cucuta": "54001",
    "cartagena": "13001",
    "bogota": "11001",
    "tumaco": "52835",
    "buga": "76111",
    "quilichao": "19698",
}
# Formas cortas de departamentos, solo para desambiguar ("La Unión, Valle").
ALIAS_DEPARTAMENTO = {"valle": "76", "guajira": "44"}

# Nombre con el que se guarda y se muestra (el cliente y el equipo dicen
# "Cali", no "Santiago de Cali"); el código DANE evita cualquier ambigüedad.
NOMBRE_COMUN = {
    "76001": "Cali",
    "54001": "Cúcuta",
    "13001": "Cartagena",
    "11001": "Bogotá",
    "52835": "Tumaco",
    "76111": "Buga",
}

# Palabras que pueden acompañar al nombre del lugar sin cambiar su sentido.
# Un centro poblado solo se acepta si TODO lo demás del mensaje es esto (o
# un departamento): sus nombres suelen ser palabras comunes ("La Playa").
PALABRAS_RELLENO = frozenset({
    "yo", "vivo", "vivimos", "estoy", "estamos", "esta", "es", "seria", "sera", "queda",
    "quedaria", "el", "la", "los", "las", "proyecto", "obra", "trabajo", "casa", "en", "de",
    "del", "municipio", "ciudad", "pueblo", "vereda", "corregimiento", "caserio", "inspeccion",
    "centro", "poblado", "departamento", "dpto", "por", "aqui", "aca", "mi", "un", "una", "que",
    "se", "realizaria", "haria", "colombia", "sector", "zona", "rural", "urbana", "cerca",
})


@dataclass
class ResultadoMunicipio:
    # "exacto" | "ambiguo" | "parecido" | "inexistente"
    estado: str
    codigos: list = field(default_factory=list)
    centro_poblado: Optional[str] = None


def normalizar_lugar(texto: str) -> str:
    """minúsculas, sin tildes, sin puntuación, espacios simples."""
    texto = unicodedata.normalize("NFKD", (texto or "").lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", texto).strip()


@dataclass
class _Catalogo:
    por_codigo: dict
    nombres: dict        # nombre normalizado -> [códigos]
    centros: dict        # nombre normalizado -> [(nombre CP, código municipio)]
    departamentos: dict  # nombre normalizado -> cod_dpto
    max_palabras: int
    puntos: list = field(default_factory=list)  # [(lat, lon, código municipio, nombre del lugar)]


def _agregar(indice: dict, clave: str, valor) -> None:
    lista = indice.setdefault(clave, [])
    if valor not in lista:
        lista.append(valor)


@lru_cache(maxsize=1)
def _catalogo() -> _Catalogo:
    datos = json.loads(RUTA_DATOS.read_text(encoding="utf-8"))
    por_codigo, nombres, centros, departamentos = {}, {}, {}, {}
    for m in datos["municipios"]:
        por_codigo[m["codigo"]] = m
        _agregar(nombres, normalizar_lugar(m["nombre"]), m["codigo"])
        departamentos[normalizar_lugar(m["departamento"])] = m["cod_dpto"]
    for alias, codigo in ALIAS.items():
        _agregar(nombres, alias, codigo)
    departamentos.update(ALIAS_DEPARTAMENTO)
    puntos = [(m["lat"], m["lon"], m["codigo"], m["nombre"]) for m in datos["municipios"]
              if m.get("lat") is not None and m.get("lon") is not None]
    for nombre_cp, codigo, _tipo, lat, lon in datos["centros_poblados"]:
        if codigo in por_codigo:
            _agregar(centros, normalizar_lugar(nombre_cp), (nombre_cp, codigo))
            if lat is not None and lon is not None:
                puntos.append((lat, lon, codigo, nombre_cp))
    max_palabras = max(len(k.split()) for k in list(nombres) + list(centros))
    return _Catalogo(por_codigo, nombres, centros, departamentos, max_palabras, puntos)


def distancia_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distancia en línea recta (haversine), en km."""
    import math
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def lugar_mas_cercano(lat: float, lon: float) -> tuple[str, str, float]:
    """(código del municipio, nombre del lugar, km) del centro poblado o
    cabecera de DIVIPOLA más cercano al punto. Estimación sin polígonos: el
    cliente siempre confirma el municipio."""
    mejor = min(_catalogo().puntos, key=lambda p: (p[0] - lat) ** 2 + ((p[1] - lon) * 0.9998) ** 2)
    return mejor[2], mejor[3], distancia_km(lat, lon, mejor[0], mejor[1])


# ---------------------------------------------------------------------------
# Consultas sobre un código
# ---------------------------------------------------------------------------
def existe(codigo: Optional[str]) -> bool:
    return bool(codigo) and codigo in _catalogo().por_codigo


def nombre(codigo: str) -> str:
    return NOMBRE_COMUN.get(codigo) or _catalogo().por_codigo[codigo]["nombre"]


def departamento(codigo: str) -> str:
    return _catalogo().por_codigo[codigo]["departamento"]


def etiqueta(codigo: str) -> str:
    """'La Unión (Nariño)'; Bogotá no repite el departamento."""
    if codigo == "11001":
        return nombre(codigo)
    return f"{nombre(codigo)} ({departamento(codigo)})"


def datos_para_ficha(codigo: str) -> dict:
    return {
        "ubicacion_municipio": nombre(codigo),
        "municipio_codigo": codigo,
        "departamento": departamento(codigo),
    }


def valor_boton(codigo: str) -> str:
    return f"{PREFIJO_VALOR}{codigo}"


def _orden(codigo: str) -> tuple:
    m = _catalogo().por_codigo[codigo]
    return (m["cod_dpto"] != COD_DPTO_CAUCA, normalizar_lugar(m["departamento"]), normalizar_lugar(nombre(codigo)))


def opciones(codigos: list) -> list:
    """Botones {label, value}, Cauca primero y luego por departamento."""
    validos = [c for c in codigos if existe(c)]
    return [{"label": etiqueta(c), "value": valor_boton(c)} for c in sorted(validos, key=_orden)]


def selector() -> dict:
    """Selector de dos niveles (departamento -> municipio o centro poblado) con
    buscador. Mismo protocolo `selector`, con `tipo: "municipio"`: el widget
    carga el catálogo estático `static/data/divipola_selector.json`
    (generado por tools/generar_divipola.py) en vez de recibir ~1.100
    opciones en cada respuesta. Cada opción manda `__municipio__<código>`."""
    return {
        "tipo": "municipio",
        "placeholder": "Busca tu municipio o centro poblado",
        "confirm_label": "Elegir este lugar",
        "aria_label": "Municipios y centros poblados de Colombia por departamento",
        "groups": [],
    }


def catalogo_selector() -> dict:
    """Contenido de static/data/divipola_selector.json: departamentos (Cauca
    primero) -> municipios -> centros poblados (veredas, corregimientos)."""
    cat = _catalogo()
    centros_por_municipio = {}
    for nombre_cp, codigo in (par for pares in cat.centros.values() for par in pares):
        centros_por_municipio.setdefault(codigo, set()).add(nombre_cp)
    departamentos = {}
    for codigo in sorted(cat.por_codigo, key=_orden):
        m = cat.por_codigo[codigo]
        cps = sorted((c for c in centros_por_municipio.get(codigo, ())
                      if normalizar_lugar(c) != normalizar_lugar(m["nombre"])), key=normalizar_lugar)
        departamentos.setdefault(m["departamento"], []).append({"c": codigo, "n": nombre(codigo), "cp": cps})
    return {"departamentos": [{"n": d, "m": ms} for d, ms in departamentos.items()],
            "valor_prefijo": PREFIJO_VALOR}


# ---------------------------------------------------------------------------
# Resolución de texto libre
# ---------------------------------------------------------------------------
def _buscar(tokens: list, indice: dict, excluir: set = frozenset()) -> list:
    """Coincidencias más largas primero, sin solaparse: [(inicio, fin, clave)]."""
    encontrados, usados = [], set(excluir)
    max_n = min(_catalogo().max_palabras, len(tokens))
    for n in range(max_n, 0, -1):
        for i in range(len(tokens) - n + 1):
            span = set(range(i, i + n))
            if span & usados:
                continue
            clave = " ".join(tokens[i:i + n])
            if clave in indice:
                encontrados.append((i, i + n, clave))
                usados |= span
    return encontrados


def _filtrar_por_departamento(codigos: list, tokens: list, usados: set) -> tuple[list, set]:
    """Si el texto nombra un departamento (fuera del nombre del lugar) y
    alguno de los candidatos es de ahí, se queda solo con esos."""
    cat = _catalogo()
    deptos = _buscar(tokens, cat.departamentos, excluir=usados)
    if not deptos:
        return codigos, set()
    cods_dpto = {cat.departamentos[clave] for _, _, clave in deptos}
    span_deptos = {i for ini, fin, _ in deptos for i in range(ini, fin)}
    filtrados = [c for c in codigos if cat.por_codigo[c]["cod_dpto"] in cods_dpto]
    return (filtrados or codigos), span_deptos


def _resultado(codigos: list, centro_poblado: Optional[str] = None) -> ResultadoMunicipio:
    codigos = list(dict.fromkeys(codigos))
    estado = "exacto" if len(codigos) == 1 else "ambiguo"
    return ResultadoMunicipio(estado, sorted(codigos, key=_orden), centro_poblado)


def resolver(texto: str) -> ResultadoMunicipio:
    cat = _catalogo()
    valor = (texto or "").strip()
    if valor.startswith(PREFIJO_VALOR):
        codigo = valor[len(PREFIJO_VALOR):]
        return ResultadoMunicipio("exacto", [codigo]) if existe(codigo) else ResultadoMunicipio("inexistente")

    tokens = normalizar_lugar(valor).split()
    if not tokens:
        return ResultadoMunicipio("inexistente")

    # 2. Municipios (y alias): la coincidencia más larga gana. Si hay varias
    #    y alguna también es nombre de departamento ("La Unión, Nariño"),
    #    esa se usa como departamento y no como otro municipio candidato.
    coincidencias = _buscar(tokens, cat.nombres)
    if len(coincidencias) > 1:
        sin_deptos = [c for c in coincidencias if c[2] not in cat.departamentos]
        if sin_deptos:
            coincidencias = sin_deptos
    if coincidencias:
        usados = {i for ini, fin, _ in coincidencias for i in range(ini, fin)}
        codigos = [c for _, _, clave in coincidencias for c in cat.nombres[clave]]
        codigos, _ = _filtrar_por_departamento(codigos, tokens, usados)
        return _resultado(codigos)

    # 3. Centros poblados: solo si el resto del mensaje es relleno/departamento.
    for ini, fin, clave in _buscar(tokens, cat.centros):
        span = set(range(ini, fin))
        codigos = [codigo for _, codigo in cat.centros[clave]]
        codigos, span_deptos = _filtrar_por_departamento(codigos, tokens, span)
        resto = [t for i, t in enumerate(tokens) if i not in span and i not in span_deptos]
        if all(t in PALABRAS_RELLENO for t in resto):
            return _resultado(codigos, centro_poblado=cat.centros[clave][0][0])

    # 4. Parecidos: sobre el texto completo y sobre su núcleo sin relleno.
    nucleo = " ".join(t for t in tokens if t not in PALABRAS_RELLENO)
    puntajes = {}
    for candidato in {" ".join(tokens), nucleo} - {""}:
        for clave in difflib.get_close_matches(candidato, cat.nombres, n=MAX_SUGERENCIAS, cutoff=UMBRAL_PARECIDO):
            ratio = difflib.SequenceMatcher(None, candidato, clave).ratio()
            puntajes[clave] = max(puntajes.get(clave, 0), ratio)
    if puntajes:
        claves = sorted(puntajes, key=lambda k: -puntajes[k])
        codigos = list(dict.fromkeys(c for clave in claves for c in cat.nombres[clave]))
        return ResultadoMunicipio("parecido", codigos[:MAX_SUGERENCIAS])

    # 5. Parte de un nombre oficial ("Indias" -> Cartagena de Indias): palabras
    #    completas de 4+ letras, consecutivas dentro del nombre.
    codigos = _contenido_en_nombre(nucleo.split())
    if codigos:
        return ResultadoMunicipio("parecido", codigos)

    return ResultadoMunicipio("inexistente")


def _contenido_en_nombre(palabras: list) -> list:
    if not palabras or any(len(p) < 4 for p in palabras):
        return []
    n = len(palabras)
    codigos = []
    for clave, cods in _catalogo().nombres.items():
        tokens = clave.split()
        if len(tokens) > n and any(tokens[i:i + n] == palabras for i in range(len(tokens) - n + 1)):
            codigos.extend(cods)
    codigos = sorted(dict.fromkeys(codigos), key=_orden)
    # Demasiadas coincidencias ("Santa") no ayudan a elegir: mejor el selector.
    return codigos if len(codigos) <= MAX_SUGERENCIAS else []
