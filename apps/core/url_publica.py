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
# Los enlaces del chat (botón de proyectos, política de privacidad) son
# relativos a propósito: se abren en la misma página donde está el chat.
# =============================================================================
from django.conf import settings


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
