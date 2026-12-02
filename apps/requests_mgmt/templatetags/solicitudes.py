# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/requests_mgmt/templatetags/solicitudes.py
# -----------------------------------------------------------------------------
# Filtros de plantilla del panel ({% load solicitudes %}): rango_cop,
# nombre_categoria, clase_nivel... Filtro nuevo: @register.filter def f(v).
# =============================================================================
"""Filtros para mostrar en el panel, en lenguaje claro, los datos que guarda
el chatbot (ids de categoría del árbol, rangos de precio en JSON)."""
import html
from decimal import Decimal, InvalidOperation

from django import template
from django.utils.html import strip_tags

from apps.chatbot.engine.rules import servicios_catalogo

register = template.Library()

# Distintivo de nivel de la calificación (solo clases ya compiladas en
# static/css/tailwind.css). Las solicitudes antiguas: "Sin calificar".
_CLASES_NIVEL = {
    'Prioritario': 'bg-primary text-white',
    'Calificado': 'bg-green-100 text-green-800',
    'Explorador': 'bg-amber-100 text-amber-900',
    'Curioso': 'bg-gray-200 text-gray-700',
}


@register.filter
def clase_nivel(nivel) -> str:
    return _CLASES_NIVEL.get(nivel or '', 'bg-gray-100 text-gray-700 border border-gray-300')


@register.filter
def cop(valor) -> str:
    """12345.6 -> "$12.346" (pesos colombianos, sin decimales)."""
    if valor in (None, ''):
        return '—'
    try:
        numero = Decimal(str(valor))
    except InvalidOperation:
        return str(valor)
    return '$' + f'{numero:,.0f}'.replace(',', '.')


@register.filter
def rango_cop(rango) -> str:
    """{"min": 150000, "max": 250000} -> "$150.000 – $250.000"."""
    if not rango or not isinstance(rango, dict):
        return '—'
    minimo, maximo = rango.get('min'), rango.get('max')
    if minimo is None and maximo is None:
        return '—'
    if minimo == maximo or maximo is None:
        return cop(minimo)
    if minimo is None:
        return cop(maximo)
    return f'{cop(minimo)} – {cop(maximo)}'


@register.filter
def nombre_categoria(categoria_ids: str) -> str:
    """"plomeria_electricidad, carpinteria" -> nombres legibles del árbol."""
    if not categoria_ids:
        return '—'
    try:
        return ', '.join(
            servicios_catalogo.nombre_categoria(cid.strip())
            for cid in str(categoria_ids).split(',') if cid.strip()
        )
    except Exception:  # árbol no disponible: mejor el id crudo que un 500
        return str(categoria_ids)


@register.filter
def clave(diccionario, nombre):
    """{{ datos|clave:campo.clave }}: un valor de un dict por clave variable
    (los templates de Django no permiten datos[campo])."""
    try:
        return diccionario.get(nombre, '')
    except AttributeError:
        return ''


@register.filter
def texto_chat(contenido) -> str:
    """Texto plano de un mensaje guardado del chat. Las respuestas del asesor
    RAG se guardan ya como HTML (enlaces del glosario, comillas como
    `&quot;`): en el panel se veían las etiquetas y entidades literales. El
    template lo vuelve a escapar al pintarlo, así que no se inyecta HTML."""
    return html.unescape(strip_tags(contenido or ''))
