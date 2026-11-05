from .base import *

DEBUG = True

# Menú de prueba del protocolo de opciones/botones (Paso 2) — ver base.py.
CHATBOT_TEST_MENU_ENABLED = True

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

INTERNAL_IPS = ['127.0.0.1']

# Sin manifiesto en desarrollo: el corredor de pruebas pone DEBUG=False y,
# con el almacenamiento de base.py, {% static %} exigiría un staticfiles.json
# al día (falla con cualquier estático nuevo sin collectstatic).
STORAGES = {
    **STORAGES,
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}
