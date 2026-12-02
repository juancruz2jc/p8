# =============================================================================
# GUÍA DE MANTENIMIENTO — tools/generar_divipola.py
# -----------------------------------------------------------------------------
# Descarga DIVIPOLA (DANE) y regenera rules/data/divipola.json. Solo si cambia
# el listado oficial de municipios.
# =============================================================================
"""
generar_divipola.py
===================
Descarga el catálogo DIVIPOLA (DANE) desde datos.gov.co y lo guarda como
JSON en el repo, para que el chatbot valide municipios sin red y sin LLM
(ver apps/chatbot/engine/rules/municipios.py).

Fuentes (API Socrata de datos.gov.co):
    - Municipios:        gdxc-w37w
    - Centros poblados:  xaxy-8nri

Uso (desde Web_p8/):
    python tools/generar_divipola.py

Solo usa la librería estándar. Sobrescribe
apps/chatbot/engine/rules/data/divipola.json; revisar el diff antes de
versionarlo.
"""

import json
import re
import sys
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

BASE_URL = "https://www.datos.gov.co/resource/{dataset}.json"
DATASET_MUNICIPIOS = "gdxc-w37w"
DATASET_CENTROS_POBLADOS = "xaxy-8nri"
LIMITE = 50000  # muy por encima de ambos conjuntos (1.122 y ~8.200 filas)

SALIDA = Path(__file__).resolve().parent.parent / "apps" / "chatbot" / "engine" / "rules" / "data" / "divipola.json"

# Palabras que van en minúscula dentro de un nombre propio ("Valle del Cauca").
_PARTICULAS = {"de", "del", "la", "las", "los", "y", "el", "en"}


def descargar(dataset: str) -> list:
    consulta = urllib.parse.urlencode({"$limit": LIMITE, "$order": ":id"})
    url = f"{BASE_URL.format(dataset=dataset)}?{consulta}"
    peticion = urllib.request.Request(url, headers={"User-Agent": "generar-divipola/1.0"})
    with urllib.request.urlopen(peticion, timeout=60) as respuesta:
        filas = json.loads(respuesta.read().decode("utf-8"))
    if not isinstance(filas, list) or not filas:
        raise RuntimeError(f"Respuesta vacía o inesperada de {dataset}")
    if len(filas) >= LIMITE:
        raise RuntimeError(f"{dataset} llegó al límite de {LIMITE} filas: subir LIMITE")
    return filas


def nombre_propio(texto: str) -> str:
    """'VALLE DEL CAUCA' -> 'Valle del Cauca'; 'BOGOTÁ, D.C.' -> 'Bogotá, D.C.'."""
    palabras = (texto or "").strip().split()
    resultado = []
    for i, palabra in enumerate(palabras):
        minuscula = palabra.lower()
        if re.fullmatch(r"(?:[a-z]\.)+,?", minuscula):  # siglas: "D.C."
            resultado.append(palabra.upper())
        elif i > 0 and minuscula in _PARTICULAS:
            resultado.append(minuscula)
        else:
            resultado.append(minuscula[:1].upper() + minuscula[1:])
    return " ".join(resultado)


def coordenada(valor) -> float | None:
    try:
        return round(float(str(valor).replace(",", ".")), 6)
    except (TypeError, ValueError):
        return None


def main() -> int:
    try:
        filas_mpio = descargar(DATASET_MUNICIPIOS)
        filas_cp = descargar(DATASET_CENTROS_POBLADOS)
    except Exception as exc:  # red caída, API cambiada, etc.
        print(f"ERROR al descargar DIVIPOLA: {exc}", file=sys.stderr)
        return 1

    municipios = sorted(
        (
            {
                "codigo": f["cod_mpio"],
                "nombre": nombre_propio(f["nom_mpio"]),
                "cod_dpto": f["cod_dpto"],
                "departamento": nombre_propio(f["dpto"]),
                "lat": coordenada(f.get("latitud")),
                "lon": coordenada(f.get("longitud")),
            }
            for f in filas_mpio
        ),
        key=lambda m: m["codigo"],
    )
    codigos = {m["codigo"] for m in municipios}

    # [nombre, codigo_municipio, tipo, lat, lon] — lista compacta.
    centros = sorted(
        (
            [nombre_propio(f["nombre_centro_poblado"]), f["codigo_municipio"],
             f.get("tipo_centro_poblado") or "", coordenada(f.get("latitud")), coordenada(f.get("longitud"))]
            for f in filas_cp
            if f.get("codigo_municipio") in codigos and f.get("nombre_centro_poblado")
        ),
        key=lambda c: (c[1], c[0]),
    )

    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    lineas = [
        "{",
        f'"fuente": {json.dumps({"municipios": DATASET_MUNICIPIOS, "centros_poblados": DATASET_CENTROS_POBLADOS, "portal": "datos.gov.co", "descargado": date.today().isoformat()}, ensure_ascii=False)},',
        '"municipios": [',
        ",\n".join(json.dumps(m, ensure_ascii=False) for m in municipios),
        "],",
        '"centros_poblados": [',
        ",\n".join(json.dumps(c, ensure_ascii=False) for c in centros),
        "]",
        "}",
    ]
    SALIDA.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print(f"OK: {len(municipios)} municipios y {len(centros)} centros poblados -> {SALIDA}")
    return generar_selector()


SALIDA_SELECTOR = Path(__file__).resolve().parent.parent / "static" / "data" / "divipola_selector.json"


def generar_selector() -> int:
    """Catálogo estático del selector de municipios del chat (departamento ->
    municipio -> veredas), a partir de divipola.json. Sin red:
        python tools/generar_divipola.py --solo-selector"""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from apps.chatbot.engine.rules import municipios
    municipios._catalogo.cache_clear()
    contenido = municipios.catalogo_selector()
    SALIDA_SELECTOR.parent.mkdir(parents=True, exist_ok=True)
    SALIDA_SELECTOR.write_text(json.dumps(contenido, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"OK: selector -> {SALIDA_SELECTOR}")
    return 0


if __name__ == "__main__":
    sys.exit(generar_selector() if "--solo-selector" in sys.argv else main())
