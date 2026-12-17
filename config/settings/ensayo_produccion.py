# =============================================================================
# GUÍA DE MANTENIMIENTO — config/settings/ensayo_produccion.py  (N53, Fase 3)
# -----------------------------------------------------------------------------
# Ajustes del ENSAYO de producción: los de producción (DEBUG=False, HTTPS,
# cookies seguras, registro), pero
#   - solo con DB_MOTOR=postgres y DB_NOMBRE=p8_produccion_ensayo (si no, no arranca);
#   - sin enviar correos (backend en memoria: nada sale ni queda en disco);
#   - media/ en una carpeta aparte (P8_MEDIA_ENSAYO, por defecto
#     ..\respaldos\migracion_postgres\media_ensayo), para que el PDF de la
#     prueba de humo no caiga en la carpeta media/ real.
# Lo usan operacion\postgres\cargar_produccion.ps1 (-Base p8_produccion_ensayo)
# y humo_ensayo.ps1. Nunca lo usa start_produccion.ps1.
# =============================================================================
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from .production import *  # noqa: F401,F403

BASE_ENSAYO = 'p8_produccion_ensayo'

if DATABASES['default']['ENGINE'] != 'django.db.backends.postgresql' or \
        DATABASES['default']['NAME'] != BASE_ENSAYO:  # noqa: F405
    raise ImproperlyConfigured(f'Los ajustes del ensayo solo se usan con DB_MOTOR=postgres y DB_NOMBRE={BASE_ENSAYO}.')

EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
EMAIL_HOST_USER = ''
EMAIL_HOST_PASSWORD = ''
CORREO_ACTIVO = False  # N57B: nunca Gmail aunque .env.produccion lo active

MEDIA_ROOT = Path(os.getenv('P8_MEDIA_ENSAYO') or
                  BASE_DIR.parent / 'respaldos' / 'migracion_postgres' / 'media_ensayo')  # noqa: F405
