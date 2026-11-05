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

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'apps.portal',
    'apps.chatbot',
    'apps.core',
    'apps.admin_panel',
    'apps.catalog',
    'apps.apu',
    'apps.quotations',
    'apps.agenda',
    'apps.requests_mgmt',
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

# Flag de debug TEMPORAL para el Paso 2 del rediseño (protocolo de
# opciones/botones backend->frontend). Habilita un menú hardcodeado de
# prueba disparado por el mensaje "test menu" (ver router.py). False por
# defecto — se enciende explícitamente en development.py. Quitar junto con
# el menú de prueba una vez el árbol de servicios real (Paso 3) esté
# conectado.
CHATBOT_TEST_MENU_ENABLED = os.getenv('CHATBOT_TEST_MENU_ENABLED', 'False') == 'True'

# WhatsApp
WHATSAPP_NUMBER = os.getenv('WHATSAPP_NUMBER', '+573000000000')

# Email (preparado para uso futuro)
EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
EMAIL_HOST = os.getenv('EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT = int(os.getenv('EMAIL_PORT', 587))
EMAIL_USE_TLS = True
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')

# Bandeja del equipo de p8 que recibe las notificaciones de Agenda (cita
# nueva por revisar, confirmación de cita) — ver apps/agenda/email.py.
# Por defecto reutiliza la misma cuenta que envía (no hay una bandeja
# administrativa separada configurada todavía).
NOTIFICACIONES_ADMIN_EMAIL = os.getenv('NOTIFICACIONES_ADMIN_EMAIL', EMAIL_HOST_USER)
