# =============================================================================
# GUÍA DE MANTENIMIENTO — scripts/bench_llm.py
# -----------------------------------------------------------------------------
# Mide los proveedores de modelo de lenguaje con dos tareas y 20 frases
# inventadas cada una:
#   (a) ¿el mensaje expresa molestia o queja? (verdadero/falso, con aciertos)
#   (b) responder una duda de remodelación en una frase.
# Proveedores: local 7b (LLM_LOCAL_MODELO), local 3b (si qwen2.5:3b está
# instalado) y nube (solo si LLM_NUBE_URL_BASE, LLM_NUBE_CLAVE y
# LLM_NUBE_MODELO están en el entorno). Usa las mismas funciones de llamada
# que el chat (apps/chatbot/engine/llm_cliente.py).
# Salida: tabla en consola y dos CSV en scripts/resultados/ (detalle y
# resumen). Nunca escribe claves ni URLs de la nube; las frases son inventadas.
# Uso (desde Web_p8, con el entorno activado):
#   $env:DJANGO_SETTINGS_MODULE="config.settings.development"
#   python scripts/bench_llm.py [--repeticiones 1] [--plazo 60]
# =============================================================================
import argparse
import csv
import json
import os
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")
os.environ.setdefault("CHATBOT_PRECARGAR", "0")  # no cargar el RAG al iniciar Django

import django  # noqa: E402

django.setup()

import httpx  # noqa: E402
from django.conf import settings  # noqa: E402

from apps.chatbot.engine import llm_cliente  # noqa: E402

# (frase, ¿es molestia o queja?)
FRASES_QUEJA = [
    ("Llevo media hora en este chat y nadie me da un precio, qué falta de seriedad", True),
    ("Ya les escribí tres veces y nadie me contesta, esto es el colmo", True),
    ("El maestro dejó el baño a medias y no volvió, estoy muy molesta", True),
    ("Qué pereza este formulario, pregunta lo mismo una y otra vez", True),
    ("Me prometieron la visita el lunes y nunca llegaron", True),
    ("Pésimo servicio, la pintura se peló a la semana", True),
    ("No entiendo nada de lo que me pide, esto está muy enredado", True),
    ("Uy no, eso está carísimo, me parece un abuso", True),
    ("Estoy cansado de esperar, ¿me van a atender o no?", True),
    ("Dejaron todo lleno de escombros y nadie limpió", True),
    ("Quiero cambiar el piso de la sala por porcelanato", False),
    ("¿Trabajan los sábados en Popayán?", False),
    ("El baño mide más o menos 2 por 3 metros", False),
    ("Me gustaría pintar la fachada de color blanco", False),
    ("Gracias, muy amable por la información", False),
    ("¿Cuánto se demoran en instalar un cielo raso en drywall?", False),
    ("Es una casa de dos pisos en el barrio Modelo", False),
    ("Necesito impermeabilizar la terraza antes del invierno", False),
    ("Perfecto, quedo atento a la visita", False),
    ("¿Ustedes ponen los materiales o los compro yo?", False),
]

DUDAS_REMODELACION = [
    "¿Qué es mejor para un baño, cerámica o porcelanato?",
    "¿Se puede poner piso nuevo encima del viejo?",
    "¿Cuánto tiempo hay que esperar para pintar después de estucar?",
    "¿El drywall aguanta la humedad de una cocina?",
    "¿Qué pintura sirve para una fachada que le da mucho sol?",
    "¿Hay que quitar el enchape viejo antes de poner uno nuevo?",
    "¿Qué hago si la pared tiene salitre?",
    "¿Es necesario impermeabilizar la ducha antes de enchapar?",
    "¿Cuántas manos de pintura necesita una pared nueva?",
    "¿Qué diferencia hay entre estuco y pañete?",
    "¿Sirve el piso laminado para un primer piso?",
    "¿Se puede cambiar la cocina sin romper el piso?",
    "¿Qué tan grueso debe ser el mortero para pegar baldosa?",
    "¿Conviene poner cielo raso en PVC en el baño?",
    "¿Qué se hace primero, el piso o la pintura?",
    "¿Cómo sé si una grieta en la pared es peligrosa?",
    "¿Se puede pintar sobre pintura de aceite con vinilo?",
    "¿Cada cuánto hay que sellar las juntas del enchape?",
    "¿Qué es una lámina de drywall resistente a la humedad?",
    "¿Vale la pena cambiar las tuberías al remodelar el baño?",
]

SISTEMA_QUEJA = (
    "Clasificas UN mensaje de un cliente de una empresa de construcción y remodelación. "
    "Responde solo con un objeto JSON con la clave queja: true si el mensaje expresa molestia, "
    "queja, impaciencia o insatisfacción; false en cualquier otro caso."
)
ESQUEMA_QUEJA = {"type": "object", "properties": {"queja": {"type": "boolean"}}, "required": ["queja"]}
SISTEMA_DUDA = (
    "Eres el asistente de una empresa de construcción y remodelación en Colombia. Responde la "
    "duda del cliente en UNA sola frase corta, clara y en español. No des precios."
)


def proveedores_disponibles(plazo: float) -> list:
    lista = [("local_7b", "local", llm_cliente.modelo_local())]
    try:
        modelos = {m["name"] for m in httpx.get(f"{settings.OLLAMA_BASE_URL.rstrip('/')}/api/tags",
                                                 timeout=5).json().get("models", [])}
    except Exception:
        modelos = set()
        print("Aviso: Ollama no respondió; los proveedores locales van a fallar.")
    if "qwen2.5:3b" in modelos:
        lista.append(("local_3b", "local", "qwen2.5:3b"))
    else:
        print("qwen2.5:3b no está instalado: se omite (ollama pull qwen2.5:3b).")
    if llm_cliente.nube_configurada():
        lista.append(("nube", "nube", str(settings.LLM_NUBE_MODELO)))
    else:
        print("Sin LLM_NUBE_URL_BASE / LLM_NUBE_CLAVE / LLM_NUBE_MODELO en el entorno: se omite la nube.")
    return lista


def llamar(tipo: str, modelo: str, sistema: str, mensaje: str, *, json_salida: bool, plazo: float) -> str:
    if tipo == "nube":
        return llm_cliente.llamar_nube(sistema, llm_cliente.preparar_para_nube(mensaje), modelo=modelo,
                                       plazo_s=plazo, json_salida=json_salida, max_tokens=80)
    return llm_cliente.llamar_local(sistema, mensaje, modelo=modelo, plazo_s=plazo,
                                    esquema=ESQUEMA_QUEJA if json_salida else None, max_tokens=80)


def es_queja(texto: str):
    try:
        valor = json.loads(texto).get("queja")
    except Exception:
        return None
    return valor if isinstance(valor, bool) else None


def medir(nombre, tipo, modelo, plazo, repeticiones) -> list:
    filas = []
    # Calentamiento (no cuenta): carga el modelo en memoria.
    try:
        llamar(tipo, modelo, SISTEMA_DUDA, "Hola", json_salida=False, plazo=max(plazo, 120))
    except Exception as exc:
        print(f"  calentamiento de {nombre} falló: {type(exc).__name__}")
    tareas = [("a_queja", SISTEMA_QUEJA, FRASES_QUEJA, True),
              ("b_duda", SISTEMA_DUDA, [(d, None) for d in DUDAS_REMODELACION], False)]
    for _ in range(repeticiones):
        for tarea, sistema, frases, json_salida in tareas:
            for i, (frase, esperado) in enumerate(frases, start=1):
                inicio = time.perf_counter()
                error, salida = "", ""
                try:
                    salida = llamar(tipo, modelo, sistema, frase, json_salida=json_salida, plazo=plazo)
                except Exception as exc:
                    error = type(exc).__name__
                segundos = time.perf_counter() - inicio
                acierto = ""
                if tarea == "a_queja":
                    acierto = int(es_queja(salida) == esperado) if not error else 0
                filas.append({"proveedor": nombre, "modelo": modelo, "tarea": tarea, "frase": i,
                              "segundos": round(segundos, 3), "acierto": acierto, "error": error,
                              "palabras_respuesta": len(salida.split()) if tarea == "b_duda" else ""})
                # Respeta el cupo por minuto del plan gratuito de la nube.
                if tipo == "nube":
                    time.sleep(max(0.0, 60 / max(1, settings.LLM_NUBE_RPM_MAX) - segundos))
            print(f"  {nombre} {tarea}: {len(frases)} frases")
    return filas


def percentil(valores: list, p: float) -> float:
    ordenados = sorted(valores)
    k = max(0, min(len(ordenados) - 1, int(round(p * len(ordenados) + 0.5)) - 1))
    return ordenados[k]


def resumir(filas: list) -> list:
    resumen = []
    for clave in dict.fromkeys((f["proveedor"], f["modelo"], f["tarea"]) for f in filas):
        grupo = [f for f in filas if (f["proveedor"], f["modelo"], f["tarea"]) == clave]
        tiempos = [f["segundos"] for f in grupo]
        limite = settings.LLM_TIMEOUT_NUBE_S if clave[0] == "nube" else settings.LLM_TIMEOUT_LOCAL_S
        fila = {"proveedor": clave[0], "modelo": clave[1], "tarea": clave[2], "n": len(grupo),
                "mediana_s": round(statistics.median(tiempos), 2), "p95_s": round(percentil(tiempos, 0.95), 2),
                "max_s": round(max(tiempos), 2), "errores": sum(1 for f in grupo if f["error"]),
                "sobre_plazo_config": sum(1 for t in tiempos if t > limite), "aciertos_pct": ""}
        if clave[2] == "a_queja":
            fila["aciertos_pct"] = round(100 * sum(f["acierto"] for f in grupo) / len(grupo), 1)
        resumen.append(fila)
    return resumen


def guardar(filas: list, resumen: list) -> Path:
    carpeta = RAIZ / "scripts" / "resultados"
    carpeta.mkdir(parents=True, exist_ok=True)
    marca = datetime.now().strftime("%Y%m%d-%H%M%S")
    for nombre, datos in ((f"bench_llm_{marca}_detalle.csv", filas), (f"bench_llm_{marca}_resumen.csv", resumen)):
        with open(carpeta / nombre, "w", newline="", encoding="utf-8") as archivo:
            escritor = csv.DictWriter(archivo, fieldnames=list(datos[0]))
            escritor.writeheader()
            escritor.writerows(datos)
    return carpeta / f"bench_llm_{marca}_resumen.csv"


def main():
    parser = argparse.ArgumentParser(description="Mide los proveedores de modelo de lenguaje del chat.")
    parser.add_argument("--repeticiones", type=int, default=1)
    parser.add_argument("--plazo", type=float, default=60.0,
                        help="Plazo por llamada en segundos (alto, para medir la latencia real).")
    args = parser.parse_args()
    filas = []
    for nombre, tipo, modelo in proveedores_disponibles(args.plazo):
        print(f"Midiendo {nombre} ({modelo})...")
        filas += medir(nombre, tipo, modelo, args.plazo, args.repeticiones)
    if not filas:
        print("No hubo proveedores para medir.")
        return
    resumen = resumir(filas)
    print()
    print(f"{'proveedor':10} {'modelo':16} {'tarea':8} {'n':>3} {'mediana':>8} {'p95':>7} {'max':>7} "
          f"{'err':>4} {'>plazo':>7} {'aciertos':>9}")
    for r in resumen:
        aciertos = f"{r['aciertos_pct']}%" if r["aciertos_pct"] != "" else "-"
        print(f"{r['proveedor']:10} {r['modelo'][:16]:16} {r['tarea']:8} {r['n']:>3} {r['mediana_s']:>8} "
              f"{r['p95_s']:>7} {r['max_s']:>7} {r['errores']:>4} {r['sobre_plazo_config']:>7} {aciertos:>9}")
    print(f"\nCSV: {guardar(filas, resumen)}")


if __name__ == "__main__":
    main()
