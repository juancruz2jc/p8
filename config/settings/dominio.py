# =============================================================================
# GUÍA DE MANTENIMIENTO — config/settings/dominio.py  (N55)
# -----------------------------------------------------------------------------
# Hosts y orígenes públicos de producción, armados a partir de .env.produccion:
#   DOMINIO_PUBLICO=p8construcciones.dev  -> p8construcciones.dev y
#       www.p8construcciones.dev (con https:// para CSRF).
#   PERMITIR_TRYCLOUDFLARE=1  -> además acepta *.trycloudflare.com (túnel
#       rápido, solo para emergencias; apagado por defecto en producción).
#       start_produccion.ps1 lo enciende solo dentro de su proceso cuando
#       TUNEL_MODO=rapido; el piloto (settings/piloto.py) lo deja siempre.
#   URL_PUBLICA=https://p8construcciones.dev  -> base de los enlaces
#       absolutos (correos, CSV, WhatsApp): apps/core/url_publica.py.
# Lo usan settings/production.py y settings/piloto.py. Funciones puras: se
# prueban en tests/diagnostico/test_dominio.py.
# =============================================================================
import os

from django.core.exceptions import ImproperlyConfigured

TRYCLOUDFLARE_HOST = '.trycloudflare.com'
TRYCLOUDFLARE_ORIGEN = 'https://*.trycloudflare.com'
HOSTS_LOCALES = ('127.0.0.1', 'localhost')


def bandera(nombre: str, defecto: bool = False) -> bool:
    valor = os.getenv(nombre)
    if valor is None or not valor.strip():
        return defecto
    return valor.strip().lower() in ('1', 'true', 'si', 'sí', 'yes')


def dominio_publico(valor: str) -> str:
    """Normaliza DOMINIO_PUBLICO: sin esquema, sin barra, sin «www.»."""
    dominio = (valor or '').strip().lower()
    for prefijo in ('https://', 'http://'):
        if dominio.startswith(prefijo):
            dominio = dominio[len(prefijo):]
    dominio = dominio.split('/')[0].strip('.')
    if dominio.startswith('www.'):
        dominio = dominio[4:]
    if dominio and ('.' not in dominio or ' ' in dominio or '*' in dominio or ':' in dominio):
        raise ImproperlyConfigured(f'DOMINIO_PUBLICO={valor!r} no es un dominio válido (ej. p8construcciones.dev).')
    return dominio


def url_publica(valor: str, exigir_https: bool = True) -> str:
    url = (valor or '').strip().rstrip('/')
    if url and exigir_https and not url.startswith('https://'):
        raise ImproperlyConfigured(f'URL_PUBLICA={valor!r} debe empezar por https://.')
    if url and '/' in url.split('://', 1)[-1]:
        raise ImproperlyConfigured(f'URL_PUBLICA={valor!r}: solo esquema y dominio, sin ruta.')
    return url


def hosts_y_origenes(hosts_entorno, dominio: str, permitir_trycloudflare: bool) -> tuple[list, list]:
    """ALLOWED_HOSTS y CSRF_TRUSTED_ORIGINS públicos. El comodín «*» de un
    .env de desarrollo nunca pasa a producción."""
    hosts = [h.strip() for h in hosts_entorno if h.strip() and h.strip() != '*']
    origenes = []
    for local in HOSTS_LOCALES:
        if local not in hosts:
            hosts.append(local)
    if dominio:
        for host in (dominio, f'www.{dominio}'):
            if host not in hosts:
                hosts.append(host)
            origenes.append(f'https://{host}')
    if permitir_trycloudflare:
        hosts.append(TRYCLOUDFLARE_HOST)
        origenes.append(TRYCLOUDFLARE_ORIGEN)
    return hosts, origenes
