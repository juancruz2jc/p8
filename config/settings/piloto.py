# =============================================================================
# GUÍA DE MANTENIMIENTO — config/settings/piloto.py  (N42b)
# -----------------------------------------------------------------------------
# Ajustes del PILOTO por túnel (operacion/start_piloto.ps1): los de
# producción, pero sin enviar ningún correo. Todo correo (al dueño o a un
# participante) se escribe como archivo en logs_piloto/correos/.
# Solo lo usa start_piloto.ps1 (DJANGO_SETTINGS_MODULE dentro de su proceso).
# =============================================================================
from .production import *  # noqa: F401,F403

EMAIL_BACKEND = 'django.core.mail.backends.filebased.EmailBackend'
EMAIL_FILE_PATH = BASE_DIR / 'logs_piloto' / 'correos'  # noqa: F405
# Sin credenciales SMTP: aunque algo pidiera otro backend, no hay con qué enviar.
EMAIL_HOST_USER = ''
EMAIL_HOST_PASSWORD = ''
