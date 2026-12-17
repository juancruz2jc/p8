# =============================================================================
# GUÍA DE MANTENIMIENTO — config/settings/piloto.py  (N42b)
# -----------------------------------------------------------------------------
# Ajustes del PILOTO por túnel (operacion/start_piloto.ps1): los de
# producción, pero sin enviar ningún correo. Todo correo (al dueño o a un
# participante) se escribe como archivo en logs_piloto/correos/.
# Solo lo usa start_piloto.ps1 (DJANGO_SETTINGS_MODULE dentro de su proceso).
# N55: el piloto sigue con el túnel rápido aunque .env.produccion traiga
# DOMINIO_PUBLICO / URL_PUBLICA / PERMITIR_TRYCLOUDFLARE: hosts como antes
# (locales + *.trycloudflare.com), sin redirección de www y enlaces absolutos
# con el host de la petición (nunca al dominio de producción).
# =============================================================================
import os

from .production import *  # noqa: F401,F403
from .dominio import hosts_y_origenes

DOMINIO_PUBLICO = ''
PERMITIR_TRYCLOUDFLARE = True
URL_PUBLICA = ''
ALLOWED_HOSTS, _origenes_piloto = hosts_y_origenes(
    os.getenv('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1').split(','), '', True)
CSRF_TRUSTED_ORIGINS = [o for o in os.getenv('DJANGO_CSRF_TRUSTED_ORIGINS', '').split(',') if o] + _origenes_piloto
MIDDLEWARE = [m for m in MIDDLEWARE if m != 'apps.core.middleware_dominio.RedirigirWwwMiddleware']  # noqa: F405

EMAIL_BACKEND = 'django.core.mail.backends.filebased.EmailBackend'
EMAIL_FILE_PATH = BASE_DIR / 'logs_piloto' / 'correos'  # noqa: F405
# Sin credenciales SMTP: aunque algo pidiera otro backend, no hay con qué enviar.
EMAIL_HOST_USER = ''
EMAIL_HOST_PASSWORD = ''
CORREO_ACTIVO = False  # N57B: nunca Gmail aunque .env.produccion lo active
