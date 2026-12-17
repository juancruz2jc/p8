# =============================================================================
# GUÍA DE MANTENIMIENTO — config/settings/production.py
# -----------------------------------------------------------------------------
# Ajustes SOLO de producción (DEBUG=False, HTTPS, cookies seguras, HSTS,
# OpenAPI restringido). Lo usa operacion/start_produccion.ps1 con
# .env.produccion. Si agregas un ajuste de seguridad, pruébalo con
# python manage.py check --deploy --settings=config.settings.production
# N57B: correo con CORREO_ACTIVO (config/settings/correo.py).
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

# N55: hosts y orígenes del dominio propio (DOMINIO_PUBLICO en .env.produccion,
# túnel con nombre como servicio de Windows). El túnel rápido
# (*.trycloudflare.com) solo con PERMITIR_TRYCLOUDFLARE=1: apagado por defecto;
# start_produccion.ps1 lo enciende en su proceso con TUNEL_MODO=rapido.
# Detalle en config/settings/dominio.py. El comodín "*" de un .env de
# desarrollo no se hereda.
from .dominio import bandera, dominio_publico, hosts_y_origenes, url_publica

DOMINIO_PUBLICO = dominio_publico(os.getenv('DOMINIO_PUBLICO', ''))
PERMITIR_TRYCLOUDFLARE = bandera('PERMITIR_TRYCLOUDFLARE', False)
ALLOWED_HOSTS, _origenes_publicos = hosts_y_origenes(ALLOWED_HOSTS, DOMINIO_PUBLICO, PERMITIR_TRYCLOUDFLARE)
CSRF_TRUSTED_ORIGINS = [*CSRF_TRUSTED_ORIGINS, *_origenes_publicos]
# Base de los enlaces absolutos (correos, CSV, WhatsApp): apps/core/url_publica.py.
URL_PUBLICA = url_publica(os.getenv('URL_PUBLICA', ''))
# www.<dominio> -> https://<dominio> (301), antes que todo lo demás.
MIDDLEWARE = ['apps.core.middleware_dominio.RedirigirWwwMiddleware', *MIDDLEWARE]

SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'

# HTTPS: Cloudflare termina TLS y cloudflared reenvía por HTTP a Waitress con
# X-Forwarded-Proto. Waitress debe confiar en ese encabezado (ver
# operacion/start_produccion.ps1); si lo elimina, SECURE_SSL_REDIRECT entra en
# bucle. Con el túnel con nombre la petición llega igual (cloudflared local
# reenvía X-Forwarded-Proto y el Host original), así que no hace falta
# USE_X_FORWARDED_HOST. HSTS: DJANGO_SECURE_HSTS_SECONDS en .env.produccion
# (3600 por defecto); sin includeSubDomains ni preload (decisión del dueño;
# el TLD .dev ya obliga HTTPS en los navegadores).
SECURE_SSL_REDIRECT = True
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = int(os.getenv('DJANGO_SECURE_HSTS_SECONDS', 3600))
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False
USE_X_FORWARDED_HOST = False

# El sitio se publica detrás de Cloudflare: la IP del cliente del chat sale de
# Cf-Connecting-Ip (límites por IP y ChatSession.client_ip). Vale igual con el
# túnel con nombre: cloudflared corre en esta máquina (127.0.0.1).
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

# N57B: correo según CORREO_ACTIVO en .env.produccion (config/settings/correo.py).
# 1: Gmail SMTP con la contraseña de aplicación que pide start_produccion.ps1
# (solo en memoria); 0 o sin la línea: archivo en logs_produccion/correos.
# EMAIL_HOST_PASSWORD de un .env se ignora: la contraseña no vive en archivos.
from .correo import ajustes_correo

globals().update(ajustes_correo(os.environ, BASE_DIR))
