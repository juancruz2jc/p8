# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/portal/sitemaps.py
# -----------------------------------------------------------------------------
# N57: sitemap.xml (django.contrib.sitemaps) de las páginas públicas.
# - Las direcciones salen de URL_PUBLICA (https://p8construcciones.dev en
#   producción); sin URL_PUBLICA (desarrollo, piloto) salen del host de la
#   petición, como cualquier enlace absoluto (apps/core/url_publica.py).
# - Página pública nueva: agrega su name a PaginasPublicasSitemap.items().
# - Artículos de Aprende: solo los publicados (los mismos que muestra el sitio).
# - El panel, el chat, la API y las descargas de cotizaciones NO van aquí.
# =============================================================================
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from .models import ArticuloEducativo


class _DominioPublicoMixin:
    """Dominio y esquema de URL_PUBLICA cuando está definida."""

    def get_domain(self, site=None):
        url = getattr(settings, 'URL_PUBLICA', '')
        if url:
            return urlsplit(url).netloc
        return super().get_domain(site)

    def get_protocol(self, protocol=None):
        url = getattr(settings, 'URL_PUBLICA', '')
        if url:
            return urlsplit(url).scheme
        return super().get_protocol(protocol)


class PaginasPublicasSitemap(_DominioPublicoMixin, Sitemap):
    changefreq = 'monthly'

    def items(self) -> list[str]:
        return ['home', 'services', 'services_remodeling', 'services_construction',
                'projects', 'process', 'learn', 'coverage', 'about', 'contact',
                'privacy_policy', 'terms']

    def location(self, item: str) -> str:
        return reverse(item)

    def priority(self, item: str) -> float:
        return 1.0 if item == 'home' else 0.6


class ArticulosSitemap(_DominioPublicoMixin, Sitemap):
    changefreq = 'monthly'
    priority = 0.5

    def items(self):
        return ArticuloEducativo.objects.filter(publicado=True)

    def location(self, obj) -> str:
        return reverse('learn_detail', kwargs={'slug': obj.slug})

    def lastmod(self, obj):
        return obj.actualizado


SITEMAPS = {'paginas': PaginasPublicasSitemap, 'aprende': ArticulosSitemap}
