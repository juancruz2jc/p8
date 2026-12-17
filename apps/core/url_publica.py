# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/url_publica.py  (N55)
# -----------------------------------------------------------------------------
# Enlaces ABSOLUTOS del sitio (correos al equipo, CSV del panel, mensaje de
# WhatsApp con la cotización, og:image). Con settings.URL_PUBLICA
# (.env.produccion: URL_PUBLICA=https://p8construcciones.dev) siempre salen
# con ese dominio, aunque la petición haya llegado por 127.0.0.1 o por un
# túnel rápido de emergencia. Sin URL_PUBLICA (desarrollo, piloto, pruebas):
# el host de la petición, como antes (request.build_absolute_uri).
# Regla: no uses request.build_absolute_uri ni request.get_host para armar un
# enlace que sale del sitio; usa url_absoluta(request, ruta).
# N57B: sin petición (correos tras el commit, comandos): url_externa(ruta).
# Los enlaces del chat (botón de proyectos, política de privacidad) son
# relativos a propósito: se abren en la misma página donde está el chat.
# =============================================================================
from contextvars import ContextVar

from django.conf import settings

# N57B: host de la petición que originó un correo (túnel rápido sin
# URL_PUBLICA). Lo fija apps/core/correo.enviar mientras arma el mensaje.
BASE_PETICION: ContextVar[str] = ContextVar('base_peticion', default='')


def base_publica() -> str:
    return (getattr(settings, 'URL_PUBLICA', '') or '').rstrip('/')


def url_absoluta(request, ruta: str) -> str:
    """`ruta` empieza por «/» (lo que devuelve reverse o static)."""
    base = base_publica()
    if base:
        return base + (ruta if ruta.startswith('/') else '/' + ruta)
    return request.build_absolute_uri(ruta)


def url_sitio(request) -> dict:
    """Context processor: {{ url_sitio }} = https://dominio (sin barra final)."""
    base = base_publica()
    if not base and request is not None:
        try:
            base = f'{request.scheme}://{request.get_host()}'
        except Exception:  # noqa: BLE001 — host no permitido: sin base
            base = ''
    return {'url_sitio': base}


def url_externa(ruta: str, request=None) -> str:
    """N57B: enlace absoluto sin petición (correos enviados tras el commit o
    desde un comando). Con URL_PUBLICA, ese dominio; si no, el host de la
    petición si la hay; si tampoco, la ruta relativa (solo desarrollo)."""
    base = base_publica()
    if base:
        return base + (ruta if ruta.startswith('/') else '/' + ruta)
    if request is not None:
        return request.build_absolute_uri(ruta)
    base = BASE_PETICION.get().rstrip('/')
    return (base + (ruta if ruta.startswith('/') else '/' + ruta)) if base else ruta


def base_de_peticion(request) -> str:
    """scheme://host de la petición ('' si el host no es válido o no hay)."""
    if request is None:
        return ''
    try:
        return f'{request.scheme}://{request.get_host()}'
    except Exception:  # noqa: BLE001 — host no permitido
        return ''
