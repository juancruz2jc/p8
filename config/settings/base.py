# =============================================================================
# GUÍA DE MANTENIMIENTO — config/settings/base.py
# -----------------------------------------------------------------------------
# Configuración COMPARTIDA (desarrollo y producción): apps instaladas,
# plantillas, base de datos SQLite, estáticos, correo, chatbot, idioma/hora.
# - Nueva app: agrégala a INSTALLED_APPS ('apps.<nombre>') y crea sus urls.
# - Nuevo context processor (variable disponible en TODAS las plantillas):
#   agrégalo en TEMPLATES[0]['OPTIONS']['context_processors'].
# - Nueva variable de entorno: léela con os.getenv(...) aquí y documéntala en
#   .env.example.
# - Tras tocar STATIC*/STORAGES: python manage.py collectstatic.
# Probar: python manage.py check  y  python manage.py test --parallel 1
# =============================================================================
from pathlib import Path
import os
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = os.getenv('DJANGO_SECRET_KEY', 'dev-key-p8-construccion-change-in-production')

ALLOWED_HOSTS = os.getenv('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')

# Necesario para exponer el sitio detrás de un túnel (ej. cloudflared quick
# tunnel): el navegador envía Origin/Host del dominio del túnel, distinto
# al host donde corre Django, y Django 4+ lo rechaza si no está aquí.
CSRF_TRUSTED_ORIGINS = [
    o for o in os.getenv('DJANGO_CSRF_TRUSTED_ORIGINS', '').split(',') if o
]

# El túnel (cloudflared) termina TLS y reenvía por HTTP en local; sin esto
# Django cree que la request es HTTP y rechaza el Origin https:// del túnel.
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
# Log de accesos (apps/auditoria): tomar la IP de X-Forwarded-For solo si hay
# un proxy de confianza delante que la escriba; si no, cualquiera la falsifica.
AUDITORIA_CONFIAR_X_FORWARDED_FOR = os.getenv('AUDITORIA_CONFIAR_X_FORWARDED_FOR', 'False').lower() == 'true'

# Sesión del panel: expira tras SESSION_COOKIE_AGE segundos SIN actividad.
# SESSION_SAVE_EVERY_REQUEST renueva el vencimiento en cada request, así que
# el límite cuenta desde la última acción, no desde el login. El chatbot no
# usa la sesión de Django (identifica la conversación con su propio
# session_id, ver apps/chatbot/views.py), así que no le afecta.
SESSION_COOKIE_AGE = int(os.getenv('DJANGO_SESSION_COOKIE_AGE', 1800))
SESSION_SAVE_EVERY_REQUEST = True

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'drf_spectacular',
    'apps.portal',
    'apps.chatbot',
    'apps.core',
    'apps.admin_panel',
    'apps.catalog',
    'apps.apu',
    'apps.quotations',
    'apps.agenda',
    'apps.requests_mgmt',
    'apps.auditoria',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'apps.portal.context_processors.site_context',
                'apps.chatbot.context_processors.chatbot_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# SQLite es el único motor, en desarrollo y en producción.
# - IMMEDIATE: cada transacción toma el bloqueo de escritura al empezar, así
#   que dos transacciones no chocan al pasar de leer a escribir (ese choque
#   falla de inmediato, sin esperar el timeout).
# - WAL: los lectores no bloquean al escritor ni al revés.
# - synchronous=NORMAL: seguro con WAL; un corte de luz puede perder las
#   últimas transacciones, pero no corrompe la base.
# - timeout/busy_timeout: cuánto espera un escritor a que se libere el bloqueo.
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': os.getenv('DJANGO_SQLITE_PATH') or BASE_DIR / 'db.sqlite3',
        'OPTIONS': {
            'transaction_mode': 'IMMEDIATE',
            'timeout': 20,
            'init_command': 'PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA busy_timeout=20000;',
        },
    }
}

# Respaldo diario (manage.py respaldar_bd). Solo protege contra una falla del
# disco si la carpeta está en otro medio.
RESPALDOS_DIR = os.getenv('DJANGO_RESPALDOS_DIR') or BASE_DIR / 'respaldos'
RESPALDOS_CONSERVAR = int(os.getenv('DJANGO_RESPALDOS_CONSERVAR') or 14)

# La redefine production.py; la usan los comandos que no deben correr sin
# confirmación sobre datos reales (ver limpiar_agenda).
ES_PRODUCCION = False

# Login del panel y de /admin/: bloqueo por intentos fallidos.
AUTHENTICATION_BACKENDS = ['apps.auditoria.backends.BackendConBloqueoDeIntentos']
LOGIN_MAX_INTENTOS_FALLIDOS = 5
LOGIN_VENTANA_BLOQUEO_MINUTOS = 15

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'es-co'
TIME_ZONE = 'America/Bogota'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
# STATICFILES_STORAGE se eliminó en Django 5.1: en Django 6 no tenía efecto.
# El manifiesto agrega un hash al nombre de cada estático (caché "immutable"
# de un año en WhiteNoise) y genera copias .gz y .br. Requiere collectstatic
# antes de arrancar con DEBUG=False. development.py lo reemplaza por el
# almacenamiento simple para que runserver y las pruebas no dependan de él.
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'},
}

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Chatbot
CHATBOT_PATH = os.getenv('CHATBOT_PATH', str(BASE_DIR / 'chatbot_p8'))
CHATBOT_MODEL = os.getenv('CHATBOT_MODEL', 'qwen2.5:7b')
OLLAMA_BASE_URL = os.getenv('OLLAMA_BASE_URL', 'http://localhost:11434')

# Ubicación de la obra (Fase 3, ver apps/chatbot/engine/geocodificador.py).
# GEOCODER: nominatim | ninguno. Nominatim exige un User-Agent con contacto:
# sin GEOCODER_CONTACTO (correo o URL de p8) no se llama al servicio.
GEOCODER = os.getenv('GEOCODER', 'nominatim')
GEOCODER_CONTACTO = os.getenv('GEOCODER_CONTACTO', '')
# Punto desde el que se mide la distancia en línea recta (sede, Popayán).
BASE_LAT = float(os.getenv('BASE_LAT', '2.4448'))
BASE_LNG = float(os.getenv('BASE_LNG', '-76.6147'))

# Flag de debug TEMPORAL para el Paso 2 del rediseño (protocolo de
# opciones/botones backend->frontend). Habilita un menú hardcodeado de
# prueba disparado por el mensaje "test menu" (ver router.py). False por
# defecto — se enciende explícitamente en development.py. Quitar junto con
# el menú de prueba una vez el árbol de servicios real (Paso 3) esté
# conectado.
CHATBOT_TEST_MENU_ENABLED = os.getenv('CHATBOT_TEST_MENU_ENABLED', 'False') == 'True'

# WhatsApp
WHATSAPP_NUMBER = os.getenv('WHATSAPP_NUMBER', '+573123198088')

# Email (preparado para uso futuro)
EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
EMAIL_HOST = os.getenv('EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT = int(os.getenv('EMAIL_PORT', 587))
EMAIL_USE_TLS = True
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')
EMAIL_TIMEOUT = 15  # el aviso del chatbot se envía dentro de la petición del cliente
DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL') or EMAIL_HOST_USER or 'webmaster@localhost'

# Bandeja del equipo de p8 que recibe las notificaciones de Agenda (cita
# nueva por revisar, confirmación de cita) — ver apps/agenda/email.py.
# Por defecto reutiliza la misma cuenta que envía (no hay una bandeja
# administrativa separada configurada todavía).
NOTIFICACIONES_ADMIN_EMAIL = os.getenv('NOTIFICACIONES_ADMIN_EMAIL', EMAIL_HOST_USER)

# Django REST Framework
REST_FRAMEWORK = {
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
}

# DRF Spectacular (OpenAPI 3)
SPECTACULAR_SETTINGS = {
    'TITLE': 'Web p8 API',
    'DESCRIPTION': (
        'API JSON del asistente conversacional de p8: envío de mensajes, consulta del estado '
        'de la conversación y creación de sesiones.'
    ),
    'VERSION': '1.0.0',
    'TAGS': [
        {
            'name': 'Chatbot',
            'description': (
                'Endpoints que usa el widget de chat del portal. Son anónimos; los dos POST están '
                'exentos de CSRF (RNF-SEG-03).'
            ),
        },
    ],
    'SERVE_INCLUDE_SCHEMA': False,
    'COMPONENT_SPLIT_REQUEST': True,
}


# Logs de las apps propias: celulares y correos enmascarados siempre
# (apps.chatbot.privacidad.FiltroDatosContacto). Nivel por variable de entorno.
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {
        'sin_datos_contacto': {'()': 'apps.chatbot.privacidad.FiltroDatosContacto'},
    },
    'handlers': {
        'consola_apps': {
            'class': 'logging.StreamHandler',
            'filters': ['sin_datos_contacto'],
        },
    },
    'loggers': {
        'apps': {
            'handlers': ['consola_apps'],
            'level': os.getenv('APPS_LOG_LEVEL', 'WARNING'),
            'propagate': False,
        },
    },
}
