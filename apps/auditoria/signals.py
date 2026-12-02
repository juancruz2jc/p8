# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/auditoria/signals.py
# -----------------------------------------------------------------------------
# Guarda cada intento de login (panel y /admin/).
# =============================================================================
"""Registra cada intento de inicio de sesión. Las señales de
django.contrib.auth cubren a la vez el login del panel (PanelLoginView) y
el del admin de Django, sin tocar esas vistas."""
import ipaddress
import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.dispatch import receiver
from django.urls import NoReverseMatch, reverse

from apps.auditoria.models import RegistroAcceso

logger = logging.getLogger(__name__)


def ip_cliente(request) -> str | None:
    """IP de origen: REMOTE_ADDR o, si hay un proxy de confianza delante
    (settings.AUDITORIA_CONFIAR_X_FORWARDED_FOR), la primera de
    X-Forwarded-For. Lo que no sea una IP válida se descarta."""
    ip = request.META.get('REMOTE_ADDR', '')
    reenviada = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if settings.AUDITORIA_CONFIAR_X_FORWARDED_FOR and reenviada:
        ip = reenviada.split(',')[0].strip()
    try:
        return str(ipaddress.ip_address(ip))
    except ValueError:
        return None


def _origen(request) -> str:
    try:
        if request.path.startswith(reverse('admin:index')):
            return RegistroAcceso.Origen.ADMIN_DJANGO
        if request.path.startswith(reverse('admin_panel:login')):
            return RegistroAcceso.Origen.PANEL
    except NoReverseMatch:
        pass
    return RegistroAcceso.Origen.OTRO


def _registrar(request, username: str, usuario, exito: bool) -> None:
    datos = {'username': (username or '')[:150], 'usuario': usuario, 'exito': exito}
    if request is not None:
        datos.update(ip=ip_cliente(request), user_agent=request.META.get('HTTP_USER_AGENT', '')[:1000],
                     origen=_origen(request))
    try:
        RegistroAcceso.objects.create(**datos)
    except Exception:
        # Un fallo del log nunca debe impedir (ni romper) el inicio de sesión.
        logger.exception('No se pudo registrar el acceso de %s', username)


@receiver(user_logged_in)
def registrar_login(sender, request, user, **kwargs):
    _registrar(request, user.get_username(), user, exito=True)


@receiver(user_login_failed)
def registrar_login_fallido(sender, credentials, request=None, **kwargs):
    username = credentials.get(get_user_model().USERNAME_FIELD, '') or credentials.get('username', '')
    usuario = get_user_model()._default_manager.filter(**{get_user_model().USERNAME_FIELD: username}).first() \
        if username else None
    _registrar(request, username, usuario, exito=False)
