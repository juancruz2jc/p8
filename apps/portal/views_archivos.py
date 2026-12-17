# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/portal/views_archivos.py
# -----------------------------------------------------------------------------
# N57: archivos de texto de la raíz del sitio.
# - /robots.txt: permite todo y anuncia el sitemap con URL_PUBLICA (sin ella,
#   con el host de la petición). No lista rutas privadas a propósito: un
#   Disallow las anunciaría.
# - /.well-known/security.txt (RFC 9116): Contact y Expires salen de
#   SECURITY_TXT_CONTACTO (correo) y SECURITY_TXT_EXPIRA (AAAA-MM-DD) en el
#   .env. Si falta alguno, o la fecha ya pasó, responde 404: un security.txt
#   vencido o sin contacto es peor que ninguno. Renovar la fecha antes de que
#   venza (el RFC recomienda menos de un año).
# =============================================================================
from datetime import date, datetime, time, timezone as dt_timezone

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from django.urls import reverse
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET

from apps.core.url_publica import url_absoluta

TIPO_TEXTO = 'text/plain; charset=utf-8'


@require_GET
@cache_control(max_age=3600, public=True)
def robots_txt(request: HttpRequest) -> HttpResponse:
    lineas = [
        'User-agent: *',
        'Allow: /',
        '',
        f"Sitemap: {url_absoluta(request, reverse('sitemap'))}",
    ]
    return HttpResponse('\n'.join(lineas) + '\n', content_type=TIPO_TEXTO)


def _expiracion() -> datetime | None:
    texto = (getattr(settings, 'SECURITY_TXT_EXPIRA', '') or '').strip()
    try:
        dia = date.fromisoformat(texto)
    except ValueError:
        return None
    vence = datetime.combine(dia, time(23, 59, 59), tzinfo=dt_timezone.utc)
    return vence if vence > datetime.now(dt_timezone.utc) else None


@require_GET
@cache_control(max_age=3600, public=True)
def security_txt(request: HttpRequest) -> HttpResponse:
    contacto = (getattr(settings, 'SECURITY_TXT_CONTACTO', '') or '').strip()
    vence = _expiracion()
    if not contacto or '@' not in contacto or vence is None:
        raise Http404
    if not contacto.startswith('mailto:'):
        contacto = 'mailto:' + contacto
    lineas = [
        f'Contact: {contacto}',
        f"Expires: {vence.strftime('%Y-%m-%dT%H:%M:%SZ')}",
        'Preferred-Languages: es, en',
        f"Canonical: {url_absoluta(request, reverse('security_txt'))}",
    ]
    return HttpResponse('\n'.join(lineas) + '\n', content_type=TIPO_TEXTO)
