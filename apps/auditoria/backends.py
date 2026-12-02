# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/auditoria/backends.py
# -----------------------------------------------------------------------------
# Bloqueo tras 5 intentos fallidos en 15 min. Cambiar límites: aquí.
# =============================================================================
"""Bloqueo por intentos fallidos, para el login del panel y el de /admin/.
Solo lee RegistroAcceso, que ya guarda cada intento (ver signals.py)."""
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.backends import ModelBackend
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from apps.auditoria.models import RegistroAcceso
from apps.auditoria.signals import ip_cliente


def login_bloqueado(username: str, ip: str | None) -> bool:
    """Cuenta por usuario + IP: quien insiste desde una IP no le bloquea el
    acceso al dueño de la cuenta desde otra. Un login exitoso reinicia la cuenta."""
    desde = timezone.now() - timedelta(minutes=settings.LOGIN_VENTANA_BLOQUEO_MINUTOS)
    intentos = RegistroAcceso.objects.filter(username=username, ip=ip, fecha__gte=desde)
    ultimo_exito = intentos.filter(exito=True).order_by('-fecha').values_list('fecha', flat=True).first()
    fallidos = intentos.filter(exito=False)
    if ultimo_exito:
        fallidos = fallidos.filter(fecha__gt=ultimo_exito)
    return fallidos.count() >= settings.LOGIN_MAX_INTENTOS_FALLIDOS


class BackendConBloqueoDeIntentos(ModelBackend):
    """Con PermissionDenied, `authenticate` no prueba la contraseña, registra un
    intento fallido más y el formulario muestra el error de credenciales de
    siempre: un atacante no sabe si acertó. La ventana corre desde el último fallo."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if request is not None and username and login_bloqueado(username, ip_cliente(request)):
            raise PermissionDenied
        return super().authenticate(request, username=username, password=password, **kwargs)
