# =============================================================================
# GUÍA DE MANTENIMIENTO — config/asgi.py
# -----------------------------------------------------------------------------
# Entrada ASGI (no se usa hoy; producción usa WSGI/Waitress). No se edita.
# =============================================================================
import os
from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings.development')
application = get_asgi_application()
