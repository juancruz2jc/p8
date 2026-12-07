# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/management/commands/medir_modelo_local.py
# -----------------------------------------------------------------------------
# N18 (Parte 5): mide el modelo LOCAL (Ollama) con el mensaje de sistema REAL
# del modo conductor (conductor_modelo.SISTEMA y conductor_modelo.entrada) y
# 5 mensajes de ejemplo, repetidos 3 veces (--repeticiones). Por llamada:
# tiempo total, tokens de entrada y de salida, tokens por segundo y si fue
# fría o tibia; al final p50 y p95 (del tiempo total, y de las tibias).
# - Se niega a correr si LLM_PROVEEDOR no es «local». Nunca llama a la nube.
# - Lo corre el desarrollador con Ollama encendido:
#     LLM_PROVEEDOR=local python manage.py medir_modelo_local
# - Para medir una llamada fría: `ollama stop <modelo>` antes de correrlo.
# - Elegir LLM_LOCAL_TIMEOUT_S a partir del p95 tibio (docs/modo_conductor.md,
#   «Medir el modelo local»).
# Probar: python manage.py test apps.chatbot.test_timeouts_n18 --parallel 1
# =============================================================================
"""Mide la latencia del modelo local con el mensaje real del modo conductor."""

import math
import time

from django.core.management.base import BaseCommand, CommandError

from apps.chatbot.engine import conductor_estado as ce
from apps.chatbot.engine import conductor_modelo as cmod
from apps.chatbot.engine import entendimiento_modelo as em
from apps.chatbot.engine import llm_cliente

MENSAJES = (
    "Quiero pintar mi casa de dos pisos, por dentro y la fachada",
    "¿Qué garantía tienen los trabajos?",
    "Hola, buenas tardes",
    "No sé las medidas",
    "Quiero hablar con un asesor",
)


def percentil(valores: list, p: float) -> float:
    """Percentil por el método del rango más cercano (0 si no hay valores)."""
    if not valores:
        return 0.0
    ordenados = sorted(valores)
    k = max(0, math.ceil(p / 100 * len(ordenados)) - 1)
    return ordenados[k]


class Command(BaseCommand):
    help = "Mide el modelo local con el mensaje real del modo conductor (p50 y p95)."

    def add_arguments(self, parser):
        parser.add_argument("--repeticiones", type=int, default=3)

    def handle(self, *args, **opciones):
        if llm_cliente.proveedor_configurado() != llm_cliente.PROVEEDOR_LOCAL:
            raise CommandError("medir_modelo_local solo corre con LLM_PROVEEDOR=local (nunca usa la nube).")
        repeticiones = max(1, int(opciones["repeticiones"]))
        filas = []
        self.stdout.write(f"Modelo: {llm_cliente.modelo_local()}  keep_alive: {llm_cliente.keep_alive()}")
        self.stdout.write("n  marca  total_ms  tokens_in  tokens_out  tokens/s  resultado  mensaje")
        for vuelta in range(repeticiones):
            for mensaje in MENSAJES:
                filas.append(self._medir(len(filas) + 1, mensaje))
        self._resumen(filas)

    def _medir(self, n: int, mensaje: str) -> dict:
        frio = llm_cliente.local_en_frio()
        marca = "frio" if frio else "tibio"
        plazo = llm_cliente.plazo_local_frio_conductor() if frio else llm_cliente.plazo_local_tibio()
        usuario = cmod.entrada(ce.nuevo(), mensaje, [], [], acciones=cmod.ACCIONES)
        inicio = time.monotonic()
        resultado = "ok"
        try:
            llm_cliente.llamar_local(cmod.SISTEMA, usuario, plazo_s=plazo, esquema="json",
                                     max_tokens=cmod.MAX_TOKENS, temperatura=0.2)
            em.marcar_contacto_local()
        except llm_cliente.PlazoVencido:
            resultado = "timeout"
        except Exception as exc:  # Ollama apagado u otro error: se informa y se sigue
            resultado = type(exc).__name__
        ms = int((time.monotonic() - inicio) * 1000)
        uso = llm_cliente.tomar_ultimo_local() or {}
        entrada, salida = uso.get("prompt_eval_count"), uso.get("eval_count")
        duracion_eval = (uso.get("eval_duration") or 0) / 1e9
        por_segundo = round(salida / duracion_eval, 1) if salida and duracion_eval else None
        fila = {"n": n, "marca": marca, "ms": ms, "entrada": entrada, "salida": salida,
                "por_segundo": por_segundo, "resultado": resultado, "mensaje": mensaje}
        self.stdout.write(f"{n:<2} {marca:<6} {ms:>8}  {entrada if entrada is not None else '-':>9}  "
                          f"{salida if salida is not None else '-':>10}  "
                          f"{por_segundo if por_segundo is not None else '-':>8}  {resultado:<9}  {mensaje[:40]}")
        return fila

    def _resumen(self, filas: list) -> None:
        tiempos = [f["ms"] for f in filas if f["resultado"] == "ok"]
        tibias = [f["ms"] for f in filas if f["resultado"] == "ok" and f["marca"] == "tibio"]
        velocidades = [f["por_segundo"] for f in filas if f["por_segundo"]]
        self.stdout.write("")
        self.stdout.write(f"Llamadas: {len(filas)}  ok: {len(tiempos)}  frías: "
                          f"{sum(1 for f in filas if f['marca'] == 'frio')}")
        self.stdout.write(f"Total ms   p50: {percentil(tiempos, 50):.0f}  p95: {percentil(tiempos, 95):.0f}")
        self.stdout.write(f"Tibias ms  p50: {percentil(tibias, 50):.0f}  p95: {percentil(tibias, 95):.0f}")
        if velocidades:
            self.stdout.write(f"Tokens/s   p50: {percentil(velocidades, 50):.1f}")
        if tibias:
            sugerido = min(llm_cliente.TECHO_PLAZO_S, math.ceil(percentil(tibias, 95) / 1000 * 1.5))
            self.stdout.write(f"Sugerencia: LLM_LOCAL_TIMEOUT_S={sugerido:.0f} (p95 tibio x 1,5; techo "
                              f"{llm_cliente.TECHO_PLAZO_S:.0f} s)")
