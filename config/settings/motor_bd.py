# =============================================================================
# GUÍA DE MANTENIMIENTO — config/settings/motor_bd.py  (N53)
# -----------------------------------------------------------------------------
# Arma DATABASES['default'] según DB_MOTOR:
#   sqlite   (por defecto) — igual que antes de N53: DJANGO_SQLITE_PATH o
#            db.sqlite3, transacciones IMMEDIATE y WAL.
#   postgres — DB_NOMBRE, DB_USUARIO, DB_CLAVE, DB_HOST, DB_PUERTO,
#            DB_CONN_MAX_AGE, DB_CONNECT_TIMEOUT, DB_NOMBRE_PRUEBAS,
#            DB_PLANTILLA_PRUEBAS (base plantilla ICU es-CO de la que se crea
#            la de pruebas, para ordenar igual que las bases reales).
# Lo usa base.py. La guarda de desarrollo y pruebas está en proteccion_bd.py.
# La clave (DB_CLAVE) nunca va al repositorio: .env (ignorado por git) o una
# variable del proceso. Documentación: docs/migracion_postgres.md.
# Probar: python manage.py test apps.core.test_motor_bd
# =============================================================================
"""Configuración de la base de datos según el motor elegido."""

from pathlib import Path
from typing import Mapping

MOTOR_SQLITE = 'sqlite'
MOTOR_POSTGRES = 'postgres'
MOTORES = (MOTOR_SQLITE, MOTOR_POSTGRES)

NOMBRE_PRUEBAS_POR_DEFECTO = 'test_p8'
PLANTILLA_PRUEBAS_POR_DEFECTO = 'p8_plantilla_pruebas'


class ConfiguracionInvalida(Exception):
    """DB_MOTOR o las variables de PostgreSQL están mal definidas."""


def motor(entorno: Mapping[str, str]) -> str:
    valor = (entorno.get('DB_MOTOR') or MOTOR_SQLITE).strip().lower()
    if valor not in MOTORES:
        raise ConfiguracionInvalida(f'DB_MOTOR="{valor}" no es válido: use sqlite o postgres.')
    return valor


def _entero(entorno: Mapping[str, str], nombre: str, defecto: int) -> int:
    valor = (entorno.get(nombre) or '').strip()
    if not valor:
        return defecto
    try:
        return int(valor)
    except ValueError:
        raise ConfiguracionInvalida(f'{nombre}="{valor}" debe ser un número entero.') from None


def sqlite(entorno: Mapping[str, str], base_dir: Path) -> dict:
    """La configuración de siempre (N53 no la cambia).
    - IMMEDIATE: cada transacción toma el bloqueo de escritura al empezar.
    - WAL: los lectores no bloquean al escritor ni al revés.
    - synchronous=NORMAL: seguro con WAL.
    - timeout/busy_timeout: cuánto espera un escritor a que se libere el bloqueo."""
    return {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': entorno.get('DJANGO_SQLITE_PATH') or base_dir / 'db.sqlite3',
        'OPTIONS': {
            'transaction_mode': 'IMMEDIATE',
            'timeout': 20,
            'init_command': 'PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA busy_timeout=20000;',
        },
    }


def postgres(entorno: Mapping[str, str]) -> dict:
    """PostgreSQL. CONN_MAX_AGE: cada hilo de Waitress reutiliza su conexión
    hasta 60 s (CONN_HEALTH_CHECKS la revisa antes de usarla)."""
    nombre = (entorno.get('DB_NOMBRE') or '').strip()
    usuario = (entorno.get('DB_USUARIO') or '').strip()
    faltan = [v for v, x in (('DB_NOMBRE', nombre), ('DB_USUARIO', usuario)) if not x]
    if faltan:
        raise ConfiguracionInvalida('Con DB_MOTOR=postgres faltan: ' + ', '.join(faltan) + '.')
    return {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': nombre,
        'USER': usuario,
        # N56: DB_USAR_PGPASS=1 -> sin clave aquí, la toma libpq de pgpass.conf
        # (lecturas con p8_respaldo); así no se cuela la DB_CLAVE del .env.
        'PASSWORD': '' if (entorno.get('DB_USAR_PGPASS') or '').strip() == '1' else (entorno.get('DB_CLAVE') or ''),
        'HOST': (entorno.get('DB_HOST') or '127.0.0.1').strip(),
        'PORT': (entorno.get('DB_PUERTO') or '5432').strip(),
        'CONN_MAX_AGE': _entero(entorno, 'DB_CONN_MAX_AGE', 60),
        'CONN_HEALTH_CHECKS': True,
        'OPTIONS': {
            'connect_timeout': _entero(entorno, 'DB_CONNECT_TIMEOUT', 5),
            'application_name': 'p8',
        },
        'TEST': {'NAME': (entorno.get('DB_NOMBRE_PRUEBAS') or NOMBRE_PRUEBAS_POR_DEFECTO).strip(),
                 'TEMPLATE': (entorno.get('DB_PLANTILLA_PRUEBAS') or PLANTILLA_PRUEBAS_POR_DEFECTO).strip()},
    }


def configurar(entorno: Mapping[str, str], base_dir: Path) -> dict:
    """DATABASES['default'] para el motor de DB_MOTOR."""
    if motor(entorno) == MOTOR_POSTGRES:
        return postgres(entorno)
    return sqlite(entorno, base_dir)
