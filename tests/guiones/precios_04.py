# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/precios_04.py  (N46, punto 1c)
# -----------------------------------------------------------------------------
# Los precios que usan las pruebas salen del 04
# (chatbot_p8/data/documentos/04_Precios_Remodelacion_y_Construccion_P8.txt),
# nunca escritos a mano: si el dueño cambia una fila y se recarga el árbol
# (python chatbot_p8/scripts/parse_arbol_servicios.py), las pruebas siguen.
# - servicio(clave): el servicio del árbol («pisos_paredes_pintura:8a»).
# - pesos(n): «$6.000». valor(min, max): «$6.000» o «entre $6.000 y $9.000».
# - guion(clave): «$6.000–$9.000» (con materiales).
# - mano_de_obra(*claves): (mínimo, máximo) de solo mano de obra.
# - filas_04(): las filas del 04 tal cual (para la prueba de congruencia).
# Pruebas que lo usan: test_n46.py, apps/chatbot/test_estimado_n19.py,
# apps/chatbot/test_n23.py, tests/guiones/test_n39.py.
# =============================================================================
import re
from pathlib import Path

from django.conf import settings

RUTA_04 = (Path(settings.BASE_DIR) / "chatbot_p8" / "data" / "documentos"
           / "04_Precios_Remodelacion_y_Construccion_P8.txt")


def servicio(clave: str) -> dict:
    from apps.chatbot.engine.rules import servicios_catalogo as sc
    categoria, _, ident = clave.partition(":")
    return sc.obtener_servicio(categoria, ident)


def pesos(numero) -> str:
    return "$" + f"{int(numero):,}".replace(",", ".")


def valor(minimo, maximo) -> str:
    return pesos(minimo) if minimo == maximo else f"entre {pesos(minimo)} y {pesos(maximo)}"


def guion(clave: str) -> str:
    cm = servicio(clave)["precio_con_materiales"]
    return f"{pesos(cm['min'])}–{pesos(cm['max'])}"


def mano_de_obra(*claves: str) -> tuple:
    rangos = [servicio(c)["precio_solo_mano_obra"] for c in claves]
    return min(r["min"] for r in rangos), max(r["max"] for r in rangos)


# ---------------------------------------------------------------------------
# Lectura directa del 04 (sin el árbol)
# ---------------------------------------------------------------------------
_CABECERA = re.compile(r"^(REMODELACIÓN|CONSTRUCCIÓN) — SERVICIO (\w+)\.\s*(.*)$")
_CIFRA = re.compile(r"\$\s*([\d.]+)")


def _cifras(texto: str) -> list:
    return [int(n.replace(".", "")) for n in _CIFRA.findall(texto or "")]


def filas_04() -> list:
    """[{"id": "R7d", "nombre", "mo": texto, "cm": texto}] de todas las filas."""
    filas, actual = [], None
    for linea in RUTA_04.read_text(encoding="utf-8").splitlines():
        cabecera = _CABECERA.match(linea.strip())
        if cabecera:
            actual = {"id": ("R" if cabecera.group(1).startswith("REMO") else "C") + cabecera.group(2),
                      "nombre": cabecera.group(3), "mo": None, "cm": None}
            filas.append(actual)
            continue
        if actual is None:
            continue
        if linea.startswith("- Solo mano de obra:"):
            actual["mo"] = linea.split(":", 1)[1].strip()
        elif linea.startswith("- Mano de obra + materiales:"):
            actual["cm"] = linea.split(":", 1)[1].strip()
    return filas


# Lo que no se compara (punto 1b): sin cifra o relativo a otra fila.
_SIN_COMPARAR = re.compile(r"\bN/?A\b|similar a|sin costo adicional|seg[uú]n proporci[oó]n", re.IGNORECASE)


def incongruentes_04() -> list:
    """Las filas donde la mano de obra (o el máximo de su rango) es mayor o
    igual que el mínimo con materiales. 7c y 7d (sobrecostos «+$…») con la
    misma regla."""
    malas = []
    for fila in filas_04():
        mo, cm = fila["mo"], fila["cm"]
        if not mo or not cm or _SIN_COMPARAR.search(mo) or _SIN_COMPARAR.search(cm):
            continue
        cifras_mo, cifras_cm = _cifras(mo), _cifras(cm)
        if not cifras_mo or not cifras_cm:
            continue
        if max(cifras_mo) >= min(cifras_cm):
            malas.append(fila["id"])
    return malas


def sin_notas_del_04(texto: str) -> str:
    """N46 (2a, 2c): el texto sin las notas que vienen del 04 (advertencia de
    construcción, tamaño del paquete, acometida): el tope de palabras cuenta
    solo lo que redacta el sistema."""
    import json
    from apps.chatbot.engine import estimado_referencial as er
    datos = json.loads(er.DATOS.read_text(encoding="utf-8"))
    notas = [f.get("advertencia") for f in datos["familias"].values()] + list(datos.get("notas", {}).values())
    for nota in filter(None, notas):
        texto = texto.replace(nota, "")
    return re.sub(r"\s{2,}", " ", texto).strip()
