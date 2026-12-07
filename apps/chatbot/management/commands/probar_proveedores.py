# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/management/commands/probar_proveedores.py
# -----------------------------------------------------------------------------
# N20 (Parte 3.2): prueba cada proveedor CONFIGURADO de la cadena del modo
# conductor (Groq -> Gemini -> local) con dos peticiones:
#   1. un mensaje inofensivo («Responde solo: listo»);
#   2. una petición real del conductor (conductor_modelo.SISTEMA + entrada()
#      con un mensaje de ejemplo), y revisa si la salida es JSON válido.
# Muestra por fila: proveedor, modelo, prueba, estado, latencia, JSON válido y
# el motivo si falló. NUNCA muestra claves ni URLs con credenciales.
# N21: si la respuesta del segundo proveedor termina por límite de longitud
# (finish_reason «length»), lo indica (cortada_por_longitud).
# - Se niega a correr si no hay ningún proveedor configurado.
# - SÍ llama a los proveedores reales: lo corre el desarrollador (por ejemplo
#   desde operacion\probar.ps1). Las pruebas automáticas usan simulados.
# Probar: python manage.py test apps.chatbot.test_cadena_n20 --parallel 1
# =============================================================================
"""Prueba cada proveedor configurado de la cadena del modo conductor."""

import time

from django.core.management.base import BaseCommand, CommandError

from apps.chatbot.engine import conductor_estado as ce
from apps.chatbot.engine import conductor_modelo as cmod
from apps.chatbot.engine import llm_cliente

SISTEMA_SIMPLE = "Responde solo con la palabra: listo"
MENSAJE_SIMPLE = "Hola"
MENSAJE_CONDUCTOR = "Hola, quiero pintar una pared de la sala"


def proveedores_configurados() -> list:
    """[(proveedor, modelo)] de lo que está configurado (sin llamar a nada)."""
    filas = []
    elegido = llm_cliente.proveedor_configurado()
    if elegido == llm_cliente.PROVEEDOR_NUBE and not llm_cliente.motivo_configuracion():
        filas += [("nube", m) for m in cmod._modelos() if m != "nube"]
    if elegido == llm_cliente.PROVEEDOR_NUBE and llm_cliente.nube2_activa():
        filas += [(cmod.NUBE2, m) for m in llm_cliente.nube2_modelos()]
    if elegido == llm_cliente.PROVEEDOR_LOCAL or (elegido == llm_cliente.PROVEEDOR_NUBE
                                                  and llm_cliente.respaldo_local()):
        filas.append(("local", llm_cliente.modelo_local()))
    return filas


def _llamar(proveedor: str, modelo: str, sistema: str, usuario: str, json_salida: bool) -> str:
    if proveedor == "local":
        plazo = llm_cliente.plazo_local_frio_conductor() if llm_cliente.local_en_frio() else \
            llm_cliente.plazo_local_tibio()
        return llm_cliente.llamar_local(sistema, usuario, plazo_s=plazo, esquema="json" if json_salida else None,
                                        max_tokens=cmod.MAX_TOKENS, temperatura=0.2)
    if proveedor == cmod.NUBE2:
        return llm_cliente.llamar_nube2(sistema, usuario, modelo=modelo, plazo_s=llm_cliente.nube2_plazo(),
                                        max_tokens=llm_cliente.nube2_max_tokens(), temperatura=0.2)
    ajustes = cmod.ajustes_nube(modelo)  # los mismos de la llamada del conductor
    return llm_cliente.llamar_nube(sistema, usuario, modelo=modelo, plazo_s=cmod.plazo_nube(),
                                   json_salida=json_salida, max_tokens=ajustes["max_tokens"], temperatura=0.2,
                                   extra=ajustes["extra"])


class Command(BaseCommand):
    help = "Prueba cada proveedor configurado (mensaje simple y JSON del conductor), sin mostrar claves."

    def handle(self, *args, **opciones):
        filas = proveedores_configurados()
        if not filas:
            raise CommandError("No hay proveedores configurados (LLM_PROVEEDOR, LLM_NUBE_* o LLM_NUBE2_*).")
        usuario_conductor = cmod.entrada(ce.nuevo(), MENSAJE_CONDUCTOR, [], [], acciones=cmod.ACCIONES)
        self.stdout.write("proveedor  modelo                          prueba     estado  ms      json   motivo")
        fallos = 0
        detalles = []
        for proveedor, modelo in filas:
            for prueba, sistema, usuario, es_json in (("simple", SISTEMA_SIMPLE, MENSAJE_SIMPLE, False),
                                                      ("conductor", cmod.SISTEMA, usuario_conductor, True)):
                inicio = time.monotonic()
                estado, motivo, json_ok = "ok", "", "-"
                try:
                    texto = _llamar(proveedor, modelo, sistema, usuario, es_json)
                    if es_json:
                        json_ok = "si" if cmod.leer_json(texto) is not None else "no"
                except Exception as exc:  # se informa y se sigue con el siguiente
                    estado, motivo = "fallo", cmod._motivo(exc)[0]
                    detalles.append(f"{proveedor} {modelo} {prueba}: {motivo} — {llm_cliente.mensaje_de_error(exc)}")
                    fallos += 1
                rechazado = llm_cliente.tomar_parametro_rechazado() if proveedor == cmod.NUBE2 else None
                if rechazado:
                    motivo = (motivo + " " if motivo else "") + f"parametro_rechazado={rechazado}"
                final = llm_cliente.tomar_ultimo_final() if proveedor == cmod.NUBE2 else None
                if final == "length":  # N21: cortada por LLM_NUBE2_MAX_TOKENS
                    motivo = (motivo + " " if motivo else "") +                         f"cortada_por_longitud (sube LLM_NUBE2_MAX_TOKENS, hoy {llm_cliente.nube2_max_tokens()})"
                ms = int((time.monotonic() - inicio) * 1000)
                self.stdout.write(f"{proveedor:<10} {modelo[:31]:<31} {prueba:<10} {estado:<7} {ms:<7} "
                                  f"{json_ok:<6} {motivo}")
        self.stdout.write("")
        if detalles:
            self.stdout.write("Detalle de los fallos (mensaje del proveedor, sin claves):")
            for linea in detalles:
                self.stdout.write(f"  {linea}")
        self.stdout.write(f"Proveedores probados: {len(filas)}; pruebas fallidas: {fallos}.")
