# =============================================================================
# GUÍA DE MANTENIMIENTO — config/wsgi.py
# -----------------------------------------------------------------------------
# Entrada WSGI (Waitress en producción). Normalmente no se edita.
# =============================================================================
import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.development')
application = get_wsgi_application()
