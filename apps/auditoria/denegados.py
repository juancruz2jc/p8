# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/auditoria/denegados.py
# -----------------------------------------------------------------------------
# Guarda cada acceso denegado (403) del panel en AccesoDenegado. Lo llama
# apps/admin_panel/mixins.denegar(); un fallo aquí nunca cambia el 403.
# =============================================================================
import logging

from apps.auditoria.models import AccesoDenegado
from apps.auditoria.signals import ip_cliente

logger = logging.getLogger(__name__)


def registrar_denegado(request, rol: str | None, permiso: str = '') -> None:
    """Usuario, rol, ruta (sin query string), método y vista o acción
    pedida. Nada del cliente: ni la query string ni el cuerpo del POST."""
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated:
        return
    try:
        AccesoDenegado.objects.create(
            username=user.get_username()[:150], usuario=user, rol=rol or '',
            ruta=request.path[:255], metodo=request.method[:10], permiso=(permiso or '')[:60],
            ip=ip_cliente(request),
        )
    except Exception:
        logger.exception('No se pudo registrar el acceso denegado de %s a %s', user.get_username(), request.path)
