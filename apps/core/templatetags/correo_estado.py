# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/templatetags/correo_estado.py  (N57B)
# -----------------------------------------------------------------------------
# {% load correo_estado %}{% correo_estado objeto1 objeto2 ... %} (o querysets)
# Muestra «Correo no enviado» con el motivo y el botón «Reenviar» por cada
# tipo de correo cuyo ÚLTIMO intento falló (apps/core/correo.fallidos).
# Nada si todo salió. La cotización no aparece: tiene su propio reenvío.
# =============================================================================
from django import template

from apps.core import correo

register = template.Library()


@register.inclusion_tag('components/_correo_estado.html', takes_context=True)
def correo_estado(context, *objetos):
    request = context.get('request')
    fallidos = []
    for grupo in objetos:
        # Un registro o un queryset / lista de registros (solicitud.citas.all).
        for objeto in (grupo if hasattr(grupo, '__iter__') and not hasattr(grupo, 'pk') else [grupo]):
            fallidos += [e for e in correo.fallidos(objeto) if e.tipo != 'cotizacion']
    return {
        'fallidos': [{'envio': e, 'etiqueta': correo.etiqueta(e.tipo)} for e in fallidos],
        'volver': request.get_full_path() if request is not None else '',
        'csrf_token': context.get('csrf_token'),
    }
