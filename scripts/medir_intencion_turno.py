# =============================================================================
# GUÍA DE MANTENIMIENTO — scripts/medir_intencion_turno.py
# -----------------------------------------------------------------------------
# Mide el clasificador de intención por turno (engine/rules/intencion_turno.py)
# reproduciendo los mensajes del cliente de las 4 conversaciones de
# conversaciones_molestias.txt por el chat completo (router + capa).
# Las conversaciones y la intención esperada de cada mensaje están en
# apps/chatbot/test_intencion_turno.py (CONVERSACIONES): si cambian allá,
# esta medición las toma solas.
# Mide, por modelo local (y una pasada solo con reglas):
#   - llamadas al clasificador por conversación y dudas enviadas a la ruta
#     segura (en esta medición la respuesta de la duda es simulada; en real
#     cada una es UNA llamada más al modelo),
#   - latencia del clasificador (mediana y máxima),
#   - acierto de la intención contra la etiqueta esperada (solo mensajes
#     escritos; los clics de botón no pasan por el clasificador),
#   - % de mensajes escritos resueltos solo por reglas.
# Siempre con LLM_PROVEEDOR=local. No usa la nube.
# Salida: tabla en consola y un CSV en scripts/resultados/.
# Uso (desde Web_p8, con el entorno activado y Ollama corriendo):
#   $env:DJANGO_SETTINGS_MODULE="config.settings.development"
#   python scripts/medir_intencion_turno.py [--modelos qwen2.5:7b qwen2.5:3b]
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
os.environ.setdefault("CHATBOT_PRECARGAR", "0")

import django  # noqa: E402

django.setup()

from unittest.mock import patch  # noqa: E402

from django.test import override_settings  # noqa: E402

from apps.chatbot.engine import llm_cliente  # noqa: E402
from apps.chatbot.engine.rules import intencion_turno as it  # noqa: E402
from apps.chatbot.test_intencion_turno import CONVERSACIONES, _reproducir  # noqa: E402
from apps.chatbot.test_mejoras_conversacion import Chat  # noqa: E402


def calentar(modelo: str) -> int:
    """Carga el modelo y deja en la caché de Ollama las instrucciones del
    clasificador (con keep_alive quedan así). Mismo prompt que en el chat."""
    servicios = it.lista_servicios_catalogo()
    entrada = json.dumps(it.entrada_modelo("hola", it.ContextoPaso(), []), ensure_ascii=False)
    inicio = time.monotonic()
    try:
        llm_cliente.llamar_local(it.instrucciones_con_catalogo(servicios), entrada, modelo=modelo, plazo_s=180,
                                 esquema=it._esquema(list(servicios)), max_tokens=it.MAX_TOKENS_CLASIFICADOR)
    except Exception as exc:  # noqa: BLE001
        print(f"  calentamiento falló: {type(exc).__name__}")
    return int((time.monotonic() - inicio) * 1000)


def medir(modelo: str | None):
    """Reproduce las 4 conversaciones. modelo=None: solo reglas."""
    filas = []
    original = it.ClasificadorIntencion.clasificar

    def espia(self, texto, ctx, anteriores=None, usar_modelo=True):
        r = original(self, texto, ctx, anteriores, usar_modelo)
        espia.ultimo = r
        espia.entrada = (ctx, list(anteriores or []))
        return r

    ajustes = dict(LLM_PROVEEDOR="local", INTENCION_CON_MODELO=modelo is not None,
                   RECONOCIMIENTO_CON_MODELO=False)
    if modelo:
        ajustes["LLM_LOCAL_MODELO_CLASIFICADOR"] = modelo
    with override_settings(**ajustes), patch.object(it.ClasificadorIntencion, "clasificar", espia):
        for n, conversacion in enumerate(CONVERSACIONES, 1):
            chat = Chat()
            try:
                vistos = []
                original_di = chat.di

                def di(*mensajes):
                    espia.ultimo, espia.entrada = None, None
                    r = original_di(*mensajes)
                    vistos.append((espia.ultimo, espia.entrada))
                    return r
                chat.di = di
                turnos = _reproducir(chat, conversacion)
                dudas = sum(1 for c in chat.ia.call_args_list if c.kwargs.get("segura"))
            finally:
                chat.cerrar()
            for (mensaje, era_texto, _, _), (_, esperada), (r, entrada) in zip(turnos, conversacion, vistos):
                filas.append({
                    "conversacion": n, "mensaje": mensaje, "escrito": era_texto, "esperada": esperada,
                    "obtenida": r.intencion if r else "(botón)", "origen": r.origen if r else "boton",
                    "regla": r.regla if r else "", "ms": r.duracion_ms if r else 0, "dudas_conv": dudas, "_entrada": entrada,
                })
    return filas


def solo_modelo(modelo: str, filas: list) -> list:
    """El modelo clasifica TODOS los mensajes escritos (sin reglas delante),
    con el mismo paso, botones y mensajes anteriores que tuvo el chat."""
    salida = []
    with override_settings(LLM_PROVEEDOR="local", LLM_LOCAL_MODELO_CLASIFICADOR=modelo):
        clasificador = it.ClasificadorIntencion(cliente_llm=it.ClienteLLMIntencion())
        for f in filas:
            if not f["escrito"] or f["_entrada"] is None:
                continue
            ctx, anteriores = f["_entrada"]
            r = clasificador.consultar_modelo(f["mensaje"], ctx, anteriores)
            salida.append(dict(f, obtenida=r.intencion, origen=r.origen, regla=r.regla, ms=r.duracion_ms))
    return salida


def resumir(nombre: str, filas: list) -> dict:
    escritos = [f for f in filas if f["escrito"] and f["origen"] != "boton"]
    del_modelo = [f for f in escritos if f["origen"].startswith("llm")]
    tiempos = [f["ms"] for f in del_modelo]
    por_conv = {}
    for f in del_modelo:
        por_conv[f["conversacion"]] = por_conv.get(f["conversacion"], 0) + 1
    dudas = {f["conversacion"]: f["dudas_conv"] for f in filas}
    aciertos = sum(1 for f in escritos if f["obtenida"] == f["esperada"])
    aciertos_modelo = sum(1 for f in del_modelo if f["obtenida"] == f["esperada"])
    return {
        "nombre": nombre,
        "escritos": len(escritos),
        "acierto": f"{aciertos}/{len(escritos)} ({100 * aciertos / max(len(escritos), 1):.0f} %)",
        "acierto_modelo": f"{aciertos_modelo}/{len(del_modelo)}" if del_modelo else "-",
        "solo_reglas": f"{100 * (len(escritos) - len(del_modelo)) / max(len(escritos), 1):.0f} %",
        "llamadas_clasificador": [por_conv.get(i, 0) for i in range(1, len(CONVERSACIONES) + 1)],
        "dudas_ruta_segura": [dudas.get(i, 0) for i in range(1, len(CONVERSACIONES) + 1)],
        "mediana_ms": int(statistics.median(tiempos)) if tiempos else 0,
        "max_ms": max(tiempos) if tiempos else 0,
        "fallos_modelo": sum(1 for f in del_modelo if f["origen"] == "llm_fallo"),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--modelos", nargs="*", default=["qwen2.5:7b", "qwen2.5:3b"])
    parser.add_argument("--solo-modelo", action="store_true",
                        help="además, el modelo clasifica todos los mensajes escritos sin reglas delante")
    args = parser.parse_args()

    resultados, detalle, detalle_sm = [], [], []
    filas = medir(None)
    resultados.append(resumir("solo reglas", filas))
    detalle += [dict(f, corrida="solo reglas") for f in filas]
    for modelo in args.modelos:
        print(f"Calentando {modelo}... {calentar(modelo)} ms")
        filas = medir(modelo)
        resultados.append(resumir(modelo, filas))
        detalle += [dict(f, corrida=modelo) for f in filas]
        if args.solo_modelo:
            sm = solo_modelo(modelo, filas)
            resultados.append(resumir(f"{modelo} sin reglas", sm))
            detalle_sm.append((f"{modelo} sin reglas", sm))

    print()
    for r in resultados:
        print(f"== {r['nombre']}")
        for clave, valor in r.items():
            if clave != "nombre":
                print(f"   {clave}: {valor}")
    print("\nMensajes escritos (esperada -> obtenida por corrida):")
    corridas = [r["nombre"] for r in resultados if not r["nombre"].endswith("sin reglas")]
    base = [f for f in detalle if f["corrida"] == corridas[0]]
    for i, f in enumerate(base):
        if not f["escrito"] or f["origen"] == "boton":
            continue
        obtenidas = []
        for c in corridas:
            g = [x for x in detalle if x["corrida"] == c][i]
            marca = "" if g["obtenida"] == g["esperada"] else "*"
            obtenidas.append(f"{c}={g['obtenida']}{marca}({g['origen']},{g['ms']}ms)")
        print(f"  C{f['conversacion']} {f['mensaje'][:60]!r} esperada={f['esperada']} | " + " | ".join(obtenidas))

    for nombre, sm in detalle_sm:
        print(f"\n{nombre}: mensaje -> obtenida (origen, ms)")
        for f in sm:
            marca = "" if f["obtenida"] == f["esperada"] else f"  <- esperada {f['esperada']}"
            print(f"  C{f['conversacion']} {f['mensaje'][:55]!r} -> {f['obtenida']} ({f['origen']}, {f['ms']} ms){marca}")
        detalle += [dict(f, corrida=nombre) for f in sm]

    salida = RAIZ / "scripts" / "resultados" / f"intencion_turno_{datetime.now():%Y%m%d-%H%M%S}.csv"
    salida.parent.mkdir(exist_ok=True)
    with salida.open("w", newline="", encoding="utf-8") as fh:
        campos = ["corrida", "conversacion", "mensaje", "escrito", "esperada", "obtenida", "origen", "regla", "ms",
                  "dudas_conv"]
        escritor = csv.DictWriter(fh, fieldnames=campos, extrasaction="ignore")
        escritor.writeheader()
        escritor.writerows(detalle)
    print(f"\nDetalle: {salida}")


if __name__ == "__main__":
    main()
