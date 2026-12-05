# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/templatetags/graficos.py
# -----------------------------------------------------------------------------
# Etiquetas de plantilla para los gráficos SVG del panel (apps/core/
# graficos_svg.py) y filtros de formato del sistema de diseño.
#   {% load graficos %}
#   {% sparkline valores "Conversaciones por día" %}
#   {% anillo 42.5 "Abandono" %}
#   {% medidor 2.1 3 "Tiempo p50" "s" %}
#   {% donut segmentos "Quejas por tipo" centro="12" centro_sub="quejas" %}
#   {{ 1234|numero_co }} -> 1.234 · {{ 2150|ms_a_s }} -> 2,2
# Los datos con forma (listas de dicts) conviene armarlos en la vista; ver
# apps/chatbot/tablero_graficos.py como ejemplo.
# =============================================================================
from django import template

from apps.core import graficos_svg as g

register = template.Library()


@register.simple_tag
def sparkline(valores, titulo='Tendencia', etiquetas=None, clase='pd-s1'):
    return g.sparkline(valores, titulo, etiquetas, clase)


@register.simple_tag
def mini_barras(valores, titulo='Tendencia', etiquetas=None, clase='pd-s1'):
    return g.mini_barras(valores, titulo, etiquetas, clase)


@register.simple_tag
def anillo(porcentaje, titulo, centro=None, clase='pd-s1'):
    return g.anillo(porcentaje, titulo, centro, clase)


@register.simple_tag
def medidor(valor, meta, titulo, unidad='s'):
    return g.medidor(valor, meta, titulo, unidad)


@register.simple_tag
def donut(segmentos, titulo, centro='', centro_sub=''):
    return g.donut(segmentos, titulo, centro, centro_sub)


@register.simple_tag
def barras_h(filas, titulo, clase='pd-s1'):
    return g.barras_h(filas, titulo, clase)


@register.simple_tag
def barras_apiladas(filas, titulo):
    return g.barras_apiladas(filas, titulo)


@register.simple_tag
def embudo(etapas, titulo):
    return g.embudo(etapas, titulo)


@register.simple_tag
def mapa_calor(matriz, filas, columnas, titulo):
    return g.mapa_calor(matriz, filas, columnas, titulo)


@register.simple_tag
def estado_vacio(texto=g.VACIO, titulo=''):
    return g.vacio(titulo, texto)


@register.filter
def numero_co(valor, decimales=0):
    """1234 -> 1.234; 12.5 con decimales=1 -> 12,5."""
    return g.numero(valor, int(decimales or 0))


@register.filter
def ms_a_s(valor):
    """Milisegundos a segundos con un decimal (2150 -> 2,2)."""
    if valor in (None, ''):
        return '—'
    return g.numero(float(valor) / 1000, 1)


@register.filter
def absoluto(valor):
    try:
        return abs(valor)
    except TypeError:
        return valor


@register.filter
def iniciales(texto):
    partes = [p for p in str(texto or '').split() if p[:1].isalpha()]
    return ''.join(p[0] for p in partes[:2]).upper() or '?'
