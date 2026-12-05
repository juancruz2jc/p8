# =============================================================================
# GUÍA DE MANTENIMIENTO — generar_informe_semanal
# -----------------------------------------------------------------------------
# python manage.py generar_informe_semanal [--semana AAAA-MM-DD]
# Calcula las métricas de la semana (por defecto, la última completa), guarda
# las sugerencias (idempotente por semana y regla) e imprime un resumen. La
# versión para imprimir está en /admin-p8/tablero/informe/?semana=...
# No usa el modelo de lenguaje ni la nube.
# =============================================================================
from django.core.management.base import BaseCommand, CommandError

from apps.chatbot import sugerencias as sg
from apps.chatbot import tablero as t


class Command(BaseCommand):
    help = 'Calcula el informe semanal del chat y guarda sus sugerencias.'

    def add_arguments(self, parser):
        parser.add_argument('--semana', default='', help='Cualquier día de la semana (AAAA-MM-DD).')

    def handle(self, *args, **opciones):
        if opciones['semana'] and t._fecha(opciones['semana']) is None:
            raise CommandError('Fecha inválida: usa AAAA-MM-DD.')
        rango = (t.rango_de({'semana': opciones['semana']}) if opciones['semana']
                 else t.semana_anterior_completa())
        m = t.calcular(rango)
        anterior = t.calcular(rango.anterior())
        guardadas = sg.generar(rango, m)
        self.stdout.write(f'Informe del {rango.etiqueta}')
        for f in t.resumen_comparado(m, anterior):
            variacion = f" ({f['variacion']:+} %)" if f['variacion'] is not None else ''
            self.stdout.write(f"  {f['nombre']}: {f['actual'] if f['actual'] is not None else '-'}"
                              f" (antes {f['anterior'] if f['anterior'] is not None else '-'}){variacion}")
        self.stdout.write(f'Sugerencias: {len(guardadas)}')
        for s in guardadas:
            self.stdout.write(f'  [{s.regla}] [{s.prioridad}] {s.texto}')
