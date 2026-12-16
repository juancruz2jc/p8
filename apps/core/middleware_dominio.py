# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/middleware_dominio.py  (N55)
# -----------------------------------------------------------------------------
# www.<DOMINIO_PUBLICO> -> https://<DOMINIO_PUBLICO> con 301, conservando la
# ruta y la consulta. Va PRIMERO en MIDDLEWARE (settings/production.py), antes
# de SecurityMiddleware, para que http://www... llegue en un solo salto.
# Sin settings.DOMINIO_PUBLICO (desarrollo, piloto) no hace nada.
# =============================================================================
from django.conf import settings
from django.http import HttpResponsePermanentRedirect


class RedirigirWwwMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        dominio = getattr(settings, 'DOMINIO_PUBLICO', '')
        if dominio:
            host = request.META.get('HTTP_HOST', '').split(':')[0].strip().lower().rstrip('.')
            if host == f'www.{dominio}':
                return HttpResponsePermanentRedirect(f'https://{dominio}{request.get_full_path()}')
        return self.get_response(request)
