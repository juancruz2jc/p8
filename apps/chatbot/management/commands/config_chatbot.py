# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/management/commands/config_chatbot.py (N54)
# -----------------------------------------------------------------------------
#   python manage.py config_chatbot          lista legible
#   python manage.py config_chatbot --json   lo mismo en JSON (lo lee el banner
#                                            de operacion/start_produccion.ps1)
# Configuración efectiva del chat en este proceso (apps/chatbot/config_efectiva.py)
# y cómo sale el correo. Nunca muestra claves ni llama a ningún servicio.
# =============================================================================
"""Muestra la configuración efectiva del chatbot (sin claves)."""

import json

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Configuración efectiva del chatbot y del correo (sin claves; no llama a ningún servicio).'
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument('--json', action='store_true', help='Salida en JSON.')

    def handle(self, *args, **opciones):
        from apps.chatbot.config_efectiva import correo, efectiva

        datos = {'chatbot': efectiva(), 'correo': correo()}
        if opciones['json']:
            self.stdout.write(json.dumps(datos))
            return
        for seccion, valores in datos.items():
            self.stdout.write(f'[{seccion}]')
            for nombre, valor in valores.items():
                self.stdout.write(f'  {nombre} = {valor}')
