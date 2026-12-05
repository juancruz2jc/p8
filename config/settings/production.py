# =============================================================================
# GUÍA DE MANTENIMIENTO — config/settings/production.py
# -----------------------------------------------------------------------------
# Ajustes SOLO de producción (DEBUG=False, HTTPS, cookies seguras, HSTS,
# OpenAPI restringido). Lo usa operacion/start_produccion.ps1 con
# .env.produccion. Si agregas un ajuste de seguridad, pruébalo con
# python manage.py check --deploy --settings=config.settings.production
# =============================================================================
from .base import *
import os

from django.core.exceptions import ImproperlyConfigured

DEBUG = False

# Sin valor por defecto en producción: base.py trae uno de desarrollo que
# está en el repositorio y no puede firmar sesiones reales.
SECRET_KEY = os.getenv('DJANGO_SECRET_KEY')
if not SECRET_KEY:
    raise ImproperlyConfigured('Falta la variable de entorno DJANGO_SECRET_KEY.')

ES_PRODUCCION = True

# Túnel rápido de Cloudflare: la URL cambia en cada reinicio, así que se aceptan
# todos los subdominios. El comodín "*" de un .env de desarrollo no se hereda.
ALLOWED_HOSTS = [
    *(host.strip() for host in ALLOWED_HOSTS if host.strip() and host.strip() != '*'),
    '127.0.0.1', 'localhost', '.trycloudflare.com',
]
CSRF_TRUSTED_ORIGINS = [*CSRF_TRUSTED_ORIGINS, 'https://*.trycloudflare.com']

SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'

# HTTPS: Cloudflare termina TLS y cloudflared reenvía por HTTP a Waitress con
# X-Forwarded-Proto. Waitress debe confiar en ese encabezado (ver
# operacion/start_produccion.ps1); si lo elimina, SECURE_SSL_REDIRECT entra en
# bucle. HSTS corto y sin includeSubDomains ni preload: trycloudflare.com no es
# un dominio propio.
SECURE_SSL_REDIRECT = True
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = int(os.getenv('DJANGO_SECURE_HSTS_SECONDS', 3600))

# El sitio se publica detrás de Cloudflare: la IP del cliente del chat sale de
# Cf-Connecting-Ip (límites por IP y ChatSession.client_ip).
CHATBOT_CONFIAR_PROXY = True

# Registro de errores en consola (start_produccion.ps1 la guarda en un archivo).
# Sin esto, con DEBUG=False las excepciones no controladas de las vistas solo
# iban a mail_admins, y sin ADMINS definidos no quedaban registradas.
# Reemplaza al LOGGING de base.py: por eso repite el filtro que enmascara
# celulares y correos (apps.chatbot.privacidad.FiltroDatosContacto).
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {
        'sin_datos_contacto': {'()': 'apps.chatbot.privacidad.FiltroDatosContacto'},
    },
    'formatters': {
        'simple': {'format': '{asctime} {levelname} {name}: {message}', 'style': '{'},
    },
    'handlers': {
        'console': {'class': 'logging.StreamHandler', 'formatter': 'simple', 'filters': ['sin_datos_contacto']},
    },
    'loggers': {
        'django': {'handlers': ['console'], 'level': 'ERROR', 'propagate': False},
        'django.request': {'handlers': ['console'], 'level': 'ERROR', 'propagate': False},
        # Loggers propios: todos usan logging.getLogger(__name__) bajo "apps.".
        'apps': {'handlers': ['console'], 'level': 'WARNING', 'propagate': False},
    },
}

# Documentación OpenAPI (/api/schema/ y /api/docs/): solo usuarios del panel
# con sesión iniciada. Solo autenticación por sesión: con los valores por
# defecto de DRF, /api/schema/ también aceptaría Basic Auth, lo que permitiría
# probar contraseñas sin pasar por el login del panel.
SPECTACULAR_SETTINGS = {
    **SPECTACULAR_SETTINGS,
    'SERVE_PERMISSIONS': ['apps.admin_panel.permissions.EsUsuarioDelPanel'],
    'SERVE_AUTHENTICATION': ['rest_framework.authentication.SessionAuthentication'],
}

# base.py deja EMAIL_BACKEND en consola (imprime, no envía) — en producción
# sí se manda de verdad. EMAIL_HOST/USER/PASSWORD ya vienen de base.py via
# variables de entorno.
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
