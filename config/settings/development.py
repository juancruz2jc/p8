# =============================================================================
# GUÍA DE MANTENIMIENTO — config/settings/development.py
# -----------------------------------------------------------------------------
# Ajustes SOLO de desarrollo (DEBUG=True, hosts locales). Hereda base.py.
# Lo que deba valer también en producción va en base.py, no aquí.
# Exige DJANGO_SQLITE_PATH y protege db.sqlite3 (ver proteccion_bd.py).
# N53: con DB_MOTOR=postgres, protege p8_produccion* y el archivo de la tesis.
# =============================================================================
import os
import sys

from .base import *

DEBUG = True

# Base de trabajo obligatoria: en desarrollo nunca se cae en db.sqlite3 (la
# base real) por omisión. Reglas y mensajes en proteccion_bd.py.
from . import proteccion_bd  # noqa: E402

_EN_PRUEBAS = proteccion_bd.en_pruebas(sys.argv, sys.modules)
if DB_MOTOR == motor_bd.MOTOR_POSTGRES:
    # N53: nunca producción ni el usuario de producción; el archivo de la
    # tesis sin comandos que escriben; pruebas con el rol p8_pruebas.
    _CAMBIOS_BD, _PROBLEMA_BD = proteccion_bd.revisar_postgres(
        os.environ, sys.argv, DATABASES['default'], _EN_PRUEBAS)
    if _PROBLEMA_BD:
        raise SystemExit(f'\n[p8] {_PROBLEMA_BD}\n')
    DATABASES['default'].update(_CAMBIOS_BD)
else:
    _NOMBRE_BD, _PROBLEMA_BD = proteccion_bd.revisar(os.environ, sys.argv, BASE_DIR, _EN_PRUEBAS)
    if _PROBLEMA_BD:
        raise SystemExit(f'\n[p8] {_PROBLEMA_BD}\n')
    DATABASES['default']['NAME'] = _NOMBRE_BD

# N53 (Fase 3): las pruebas automáticas escriben PDF de cotizaciones; antes
# caían en media/, la carpeta real de producción (y de su respaldo diario).
# Ahora van a una carpeta temporal que se borra al terminar.
if _EN_PRUEBAS:
    import atexit
    import shutil
    import tempfile
    MEDIA_ROOT = Path(tempfile.mkdtemp(prefix='p8_media_pruebas_'))
    atexit.register(shutil.rmtree, MEDIA_ROOT, True)

# Menú de prueba del protocolo de opciones/botones (Paso 2) — ver base.py.
CHATBOT_TEST_MENU_ENABLED = True

INTERNAL_IPS = ['127.0.0.1']

# Sin manifiesto en desarrollo: el corredor de pruebas pone DEBUG=False y,
# con el almacenamiento de base.py, {% static %} exigiría un staticfiles.json
# al día (falla con cualquier estático nuevo sin collectstatic).
STORAGES = {
    **STORAGES,
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}

# Pruebas automáticas (manage.py test): muchas recorren conversaciones enteras
# en segundos desde la misma IP, y los límites por minuto del chat las
# cortarían. Esos límites se prueban aparte, con override_settings
# (apps/chatbot/test_limites.py). Fuera de las pruebas valen los de base.py.
if len(sys.argv) > 1 and sys.argv[1] == 'test':
    CHATBOT_LIMITE_SESION_MIN = CHATBOT_LIMITE_IP_MIN = 100_000
    # N52: igual con los topes nuevos (test_seguridad los prueba con override_settings).
    SEGURIDAD_IP_SESIONES_HORA = SEGURIDAD_REPETIDOS_MIN = 100_000
    # Los caminos usan el mismo celular de prueba en decenas de solicitudes.
    SEGURIDAD_SOLICITUDES_CONTACTO_DIA = SEGURIDAD_SOLICITUDES_IP_DIA = 100_000
# En pruebas (manage.py test o pytest) la capa de intención no llama al modelo
# real: cada prueba que lo necesita lo simula con salidas fijas.
if (len(sys.argv) > 1 and sys.argv[1] == 'test') or 'pytest' in sys.modules:
    INTENCION_CON_MODELO = False
    # El entendimiento por modelo tampoco: sus pruebas usan un cliente simulado
    # (apps/chatbot/test_entendimiento_modelo.py) y nunca la nube real.
    ENTENDIMIENTO_CON_MODELO = False

# Modo conductor (docs/modo_conductor.md): por defecto en desarrollo. Las
# pruebas automáticas corren en "reglas" de forma explícita (la batería de
# siempre); las del conductor lo activan con override_settings(LLM_MODO=...).
if (len(sys.argv) > 1 and sys.argv[1] == 'test') or 'pytest' in sys.modules:
    LLM_MODO = 'reglas'
else:
    LLM_MODO = os.getenv('LLM_MODO', 'conductor').strip().lower() or 'conductor'
# N19: el rango referencial por m² está encendido en desarrollo (también en
# las pruebas); en base.py, apagado.
CONDUCTOR_ESTIMADO_ACTIVO = os.getenv('CONDUCTOR_ESTIMADO_ACTIVO', 'True').strip().lower() in ('1', 'true', 'si', 'sí')
CONDUCTOR_ESTIMADO_TOTAL_ACTIVO = os.getenv('CONDUCTOR_ESTIMADO_TOTAL_ACTIVO', 'True').strip().lower() in (
    '1', 'true', 'si', 'sí')
