from .base import *
import os

DEBUG = False

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': os.getenv('DB_NAME', 'p8_web'),
        'USER': os.getenv('DB_USER', 'p8_user'),
        'PASSWORD': os.getenv('DB_PASSWORD', ''),
        'HOST': os.getenv('DB_HOST', 'localhost'),
        'PORT': os.getenv('DB_PORT', '5432'),
    }
}

SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'

# base.py deja EMAIL_BACKEND en consola (imprime, no envía) — en producción
# sí se manda de verdad. EMAIL_HOST/USER/PASSWORD ya vienen de base.py via
# variables de entorno.
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
