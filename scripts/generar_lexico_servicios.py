# =============================================================================
# GUÍA DE MANTENIMIENTO — scripts/generar_lexico_servicios.py
# -----------------------------------------------------------------------------
# Regenera la sección "servicios" de apps/chatbot/engine/data/lexico_servicios.json
# desde el catálogo vigente (chatbot_p8/data/arbol_servicios.json): por cada
# servicio, las palabras de su nombre, los sinónimos generales que ya existen
# en idea_cliente.SINONIMOS y las palabras propias de su descripción (sin las
# líneas de precio). Las secciones "familias", "ambiguos", "especiales" y
# "espacios" NO se tocan: las revisa el dueño a mano.
# También VALIDA que toda clave "categoria:id" usada a mano exista en el
# catálogo (si no, falla y no escribe nada): así el léxico nunca inventa un
# servicio.
# Cuándo correrlo: después de cambiar arbol_servicios.json.
# Uso (desde Web_p8): python scripts/generar_lexico_servicios.py [--tabla]
#   --tabla imprime la tabla servicio -> palabras para revisarla.
# =============================================================================
import argparse
import json
import os
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")

import django  # noqa: E402

django.setup()

from apps.chatbot.engine import lexico  # noqa: E402
from apps.chatbot.engine.rules import idea_cliente  # noqa: E402

ARCHIVO = lexico.RUTA_LEXICO
# Palabras del nombre que no identifican un servicio (conectores, adjetivos
# genéricos): las mismas que ya ignora idea_cliente, más unas pocas.
IGNORAR = set(idea_cliente._STOPWORDS) | set(idea_cliente._GENERICAS) | {
    "opcion", "mas", "economica", "buen", "estado", "sola", "mano", "manos", "acumulado", "otros",
    "servicio", "trabajos", "trabajo", "partir", "cero", "base", "etapa", "vez", "polvo", "superficie",
    "solida", "agua", "aguas", "seguridad", "sintetica", "red", "redes", "caras", "control", "calidad",
    "entrega", "gris", "limpieza", "tradicional", "liviana", "panel", "existente", "tratado",
    "dentro", "interior", "interiores", "exterior", "exteriores", "espacio", "espacios", "cliente", "empresa",
}
_LINEA_PRECIO = re.compile(r"\*\*precio|\$|por m²|\bcodigo\b|\blista de precios\b|\bcotizacion del dueno\b",
                           re.IGNORECASE)


def _palabras(texto: str) -> list:
    return [p for p in lexico.normalizar(texto).split()
            if len(p) >= 3 and p not in IGNORAR and not p.isdigit() and not re.fullmatch(r"\d+[a-z]?", p)]


def _descripcion_limpia(texto: str) -> str:
    oraciones = re.split(r"(?<=[.!?])\s+|\n", texto or "")
    return " ".join(o for o in oraciones if o and not _LINEA_PRECIO.search(lexico.normalizar(o)))


def generar() -> dict:
    datos = json.loads(ARCHIVO.read_text(encoding="utf-8"))
    catalogo = idea_cliente.catalogo_servicios()
    # Palabras de descripción: solo las que aparecen en 1 o 2 servicios.
    por_servicio_desc = {c: set(_palabras(_descripcion_limpia(s.get("descripcion")))) for c, s in catalogo.items()}
    conteo_desc = Counter(p for palabras in por_servicio_desc.values() for p in palabras)
    servicios = {}
    for clave, servicio in catalogo.items():
        nombre = servicio["nombre"]
        palabras = list(dict.fromkeys(_palabras(nombre)))
        normalizadas = set(palabras)
        sinonimos = sorted({raiz + "*" for raiz, destinos in idea_cliente.SINONIMOS.items()
                            if any(d in normalizadas for d in destinos) and raiz not in normalizadas})
        descripcion = sorted(p for p in por_servicio_desc[clave]
                             if conteo_desc[p] <= 2 and len(p) >= 6 and p not in normalizadas)
        servicios[clave] = {"nombre": nombre, "palabras": palabras, "sinonimos": sinonimos,
                            "palabras_descripcion": descripcion[:12]}
    datos["servicios"] = servicios
    datos["_meta"]["generado"] = date.today().isoformat()
    errores = lexico.validar_referencias(datos, set(catalogo))
    if errores:
        raise SystemExit("Claves que no existen en el catálogo:\n  " + "\n  ".join(errores))
    return datos


def imprimir_tabla(datos: dict) -> None:
    for clave, s in datos["servicios"].items():
        print(f"{clave:<28} {s['nombre'][:50]:<50} | {', '.join(s['palabras'] + s['sinonimos'])}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tabla", action="store_true")
    args = parser.parse_args()
    datos = generar()
    ARCHIVO.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Léxico regenerado: {len(datos['servicios'])} servicios -> {ARCHIVO}")
    if args.tabla:
        imprimir_tabla(datos)


if __name__ == "__main__":
    main()
