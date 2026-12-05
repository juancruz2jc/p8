# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/management/commands/diagnostico_nube.py
# -----------------------------------------------------------------------------
# G26 (4f). Diagnóstico de la configuración de la nube, SIN llamarla:
#   python manage.py diagnostico_nube
# muestra la línea de arranque (apps.linea_arranque), las variables que
# faltan (checks.errores_nube) y, por modelo de LLM_NUBE_MODELOS, los ajustes
# que se enviarían (esfuerzo, tope de salida, cómo se oculta el razonamiento)
# y si está marcado como frágil. Nunca muestra la clave.
#   python manage.py diagnostico_nube --llamar
# hace UNA llamada corta de prueba por modelo (JSON) y muestra el código HTTP,
# el `code` del error (enmascarado) y los tokens. Esa opción la ejecuta el
# dueño del proyecto a mano: las pruebas automáticas nunca la usan (la guarda
# de red las haría fallar).
# =============================================================================
"""Diagnóstico de la nube: configuración y (opcional) una llamada de prueba."""

import time

from django.core.management.base import BaseCommand

SISTEMA_PRUEBA = 'Responde solo con este JSON: {"ok": true}'
USUARIO_PRUEBA = "prueba"


class Command(BaseCommand):
    help = "Revisa la configuración de la nube (y con --llamar, una llamada de prueba por modelo)."
    requires_system_checks = []  # muestra los errores de la nube él mismo (no se detiene antes)

    def add_arguments(self, parser):
        parser.add_argument("--llamar", action="store_true",
                            help="Hace UNA llamada corta de prueba a cada modelo (consume cupo).")

    def handle(self, *args, **opciones):
        from apps.chatbot.apps import linea_arranque
        from apps.chatbot.checks import errores_nube
        from apps.chatbot.engine import entendimiento_modelo as em, llm_cliente, presupuesto_nube

        self.stdout.write(linea_arranque())
        errores = errores_nube()
        for error in errores:
            self.stdout.write(self.style.ERROR(f"ERROR {error.id}: {error.msg}"))
        if llm_cliente.proveedor() != llm_cliente.PROVEEDOR_NUBE:
            self.stdout.write("La nube no está elegida (LLM_PROVEEDOR); no hay nada más que revisar.")
            return
        for modelo in presupuesto_nube.modelos():
            ajustes = em.ajustes_modelo(modelo)
            fragil = " FRÁGIL" if em.es_fragil(modelo) else ""
            self.stdout.write(f"- {modelo}: max_tokens={ajustes['max_tokens']} extra={ajustes['extra'] or {}}{fragil}")
        if not opciones["llamar"]:
            self.stdout.write("Sin llamadas (usa --llamar para una prueba real por modelo).")
            return
        if errores:
            self.stdout.write(self.style.ERROR("No se llama: falta configuración."))
            return
        for modelo in presupuesto_nube.modelos():
            ajustes = em.ajustes_modelo(modelo)
            inicio = time.monotonic()
            try:
                llm_cliente.tomar_ultimo_uso()
                texto = llm_cliente.llamar_nube(SISTEMA_PRUEBA, USUARIO_PRUEBA, modelo=modelo, json_salida=True,
                                                max_tokens=ajustes["max_tokens"], extra=ajustes["extra"])
                uso = llm_cliente.tomar_ultimo_uso()
                ms = int((time.monotonic() - inicio) * 1000)
                valido = em._JSON.search(texto or "") is not None
                tokens = f"entrada={uso.entrada} salida={uso.salida}" if uso else "uso=-"
                self.stdout.write(self.style.SUCCESS(f"OK {modelo}: {ms} ms, json={'sí' if valido else 'NO'}, {tokens}"))
            except Exception as exc:  # se informa el código, nunca el cuerpo
                detalle = em.detalle_http(exc)
                if detalle:
                    self.stdout.write(self.style.ERROR(
                        f"FALLA {modelo}: HTTP {detalle['http']} code={detalle['code'] or '-'}"))
                else:
                    self.stdout.write(self.style.ERROR(f"FALLA {modelo}: {type(exc).__name__}"))
