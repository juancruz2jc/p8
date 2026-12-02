# =============================================================================
# GUÍA DE MANTENIMIENTO — conftest.py
# -----------------------------------------------------------------------------
# Configura Django para correr pruebas con pytest (python -m pytest ...).
# Si cambias DJANGO_SETTINGS_MODULE aquí, revisa también manage.py.
# Las pruebas con base de datos (TestCase) se corren con manage.py test.
# =============================================================================
"""
conftest.py
===========
Configura Django antes de que pytest recolecte tests. Sin esto, cualquier
módulo que toque `django.conf.settings` en tiempo de import o de ejecución
(ej. `apps/chatbot/engine/router.py`, que lee `settings.CHATBOT_TEST_MENU_ENABLED`,
o `servicios_catalogo.py`, que lee `settings.CHATBOT_PATH`) falla con
`ImproperlyConfigured` al correr `pytest` directamente — `manage.py test`
lo hace automáticamente, pero un `pytest apps/chatbot -q` suelto no.

No se agregó `pytest-django` como dependencia nueva a propósito: para los
tests actuales (lógica pura del motor de reglas, sin fixtures de BD) basta
con configurar Django una vez al arrancar la colección.
"""

import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")
django.setup()
