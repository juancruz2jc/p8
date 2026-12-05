# =============================================================================
# GUÍA DE MANTENIMIENTO — conftest.py
# -----------------------------------------------------------------------------
# Configura Django para correr pruebas con pytest (python -m pytest ...).
# Si cambias DJANGO_SETTINGS_MODULE aquí, revisa también manage.py.
# Las pruebas con base de datos (TestCase) se corren con manage.py test.
# Sin DJANGO_SQLITE_PATH las pruebas usan una base en memoria con las tablas.
# Al final: la guarda de red (apps/core/guarda_red.py), igual que manage.py test.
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

# Sin DJANGO_SQLITE_PATH, desarrollo da una base en memoria a las pruebas
# (config/settings/proteccion_bd.py): se le crean las tablas como hace
# manage.py test, así pytest nunca lee ni escribe db.sqlite3.
from django.conf import settings  # noqa: E402

if settings.DATABASES["default"]["NAME"] == ":memory:":
    from django.db import connection  # noqa: E402

    connection.creation.create_test_db(verbosity=0, autoclobber=True, keepdb=False)

# Guarda de red (apps/core/guarda_red.py): ninguna prueba llama de verdad a la
# nube ni a Ollama. Si una lo intenta, falla con el mensaje de la guarda
# aunque el código haya atrapado el error de conexión.
import pytest  # noqa: E402

from apps.core import guarda_red  # noqa: E402

guarda_red.activar()

# G27 (A5): RAG falso por defecto (nunca el modelo de embeddings real).
from apps.core import rag_falso  # noqa: E402

rag_falso.instalar()


@pytest.fixture(autouse=True)
def _sin_llamadas_reales_al_modelo():
    guarda_red.tomar_intentos()
    rag_falso.estado_limpio()  # G27: cortacircuitos cerrado y RAG falso
    yield
    intentos = guarda_red.tomar_intentos()
    if intentos:
        pytest.fail("\n".join(dict.fromkeys(intentos)), pytrace=False)
