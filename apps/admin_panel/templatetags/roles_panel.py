# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/admin_panel/templatetags/roles_panel.py
# -----------------------------------------------------------------------------
# Filtros para mostrar u ocultar botones según el rol (matriz de
# apps/admin_panel/roles.py). Ocultar es solo comodidad: la vista igual
# exige el permiso.
#   {% load roles_panel %}
#   {% if request.user|puede:'cotizacion_aprobar' %} ... {% endif %}
#   {% if request.user|puede_ir:paso.url %} ... {% endif %}   (una URL del panel)
#   {{ request.user|rol_panel|default:"Sin rol del panel" }}
# =============================================================================
from django import template
from django.urls import Resolver404, resolve

from apps.admin_panel import roles

register = template.Library()


@register.filter
def puede(user, permiso: str) -> bool:
    return roles.puede(user, permiso)


@register.filter
def puede_ir(user, url: str) -> bool:
    """¿Puede abrir esa URL del panel? Se mira el nombre de la ruta en la
    matriz; una URL que no es del panel no se restringe aquí."""
    if not url:
        return False
    try:
        match = resolve(str(url).split('?')[0].split('#')[0])
    except Resolver404:
        return True
    if match.namespace != 'admin_panel':
        return True
    return roles.puede(user, match.url_name)


@register.filter
def rol_panel(user) -> str:
    return roles.rol_del_usuario(user) or ''
