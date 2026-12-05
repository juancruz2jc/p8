# =============================================================================
# GUÍA DE MANTENIMIENTO — config/settings/proteccion_bd.py
# -----------------------------------------------------------------------------
# Evita que en DESARROLLO se escriba por accidente en la base real
# (db.sqlite3). Solo lo usa development.py; producción no pasa por aquí y
# sigue usando db.sqlite3 como siempre.
#   1. Sin DJANGO_SQLITE_PATH: el programa se detiene (no cae en db.sqlite3).
#      Excepción: las pruebas (manage.py test o pytest) usan una base en
#      memoria, así que funcionan sin la variable.
#   2. Con DJANGO_SQLITE_PATH apuntando a db.sqlite3 y un comando que escribe
#      o deja escribir (COMANDOS_PROTEGIDOS): se detiene, salvo que
#      P8_CONFIRMO_BASE_REAL=1 (decisión consciente, solo para esa terminal).
# Agregar un comando a proteger: COMANDOS_PROTEGIDOS.
# Probar: python manage.py test apps.core.test_proteccion_bd
# =============================================================================
"""
proteccion_bd.py
================
Decide qué base usa desarrollo, o por qué no debe arrancar.
"""

import os
from pathlib import Path
from typing import Mapping, Optional, Sequence, Tuple

NOMBRE_BASE_REAL = 'db.sqlite3'
BASE_EN_MEMORIA = ':memory:'
COMANDOS_PROTEGIDOS = frozenset({
    'runserver', 'migrate', 'shell', 'loaddata', 'flush', 'createsuperuser', 'asignar_rol',
})
VARIABLE_CONFIRMACION = 'P8_CONFIRMO_BASE_REAL'

MENSAJE_SIN_VARIABLE = (
    'Fije DJANGO_SQLITE_PATH a la base de trabajo antes de usar la configuración de desarrollo. '
    'Ejemplo en PowerShell: $env:DJANGO_SQLITE_PATH = "<ruta>\\db.mejoras.sqlite3". '
    'En desarrollo ya no se usa db.sqlite3 (la base real) por omisión.'
)
MENSAJE_BASE_REAL = (
    'DJANGO_SQLITE_PATH apunta a la base real (db.sqlite3) y "{comando}" puede modificarla. '
    'Fije DJANGO_SQLITE_PATH a la base de trabajo. Si de verdad quiere usar la base real, '
    'defina $env:P8_CONFIRMO_BASE_REAL = "1" en esta terminal y vuelva a intentarlo.'
)


def comando_de(argv: Sequence[str]) -> str:
    """El subcomando de manage.py ("runserver", "migrate"...) o ""."""
    if len(argv) > 1 and not str(argv[1]).startswith('-'):
        return str(argv[1])
    return ''


def en_pruebas(argv: Sequence[str], modulos: Mapping) -> bool:
    """manage.py test o pytest."""
    return comando_de(argv) == 'test' or 'pytest' in modulos


def _misma_ruta(a, b) -> bool:
    return os.path.normcase(os.path.abspath(str(a))) == os.path.normcase(os.path.abspath(str(b)))


def es_base_real(ruta, base_dir: Path) -> bool:
    return _misma_ruta(ruta, Path(base_dir) / NOMBRE_BASE_REAL)


def revisar(entorno: Mapping[str, str], argv: Sequence[str], base_dir: Path,
            pruebas: bool) -> Tuple[Optional[str], Optional[str]]:
    """(nombre de la base, None) si se puede seguir; (None, mensaje) si no."""
    ruta = (entorno.get('DJANGO_SQLITE_PATH') or '').strip()
    if not ruta:
        if pruebas:
            return BASE_EN_MEMORIA, None
        return None, MENSAJE_SIN_VARIABLE
    comando = comando_de(argv)
    if (es_base_real(ruta, base_dir) and comando in COMANDOS_PROTEGIDOS
            and (entorno.get(VARIABLE_CONFIRMACION) or '').strip() != '1'):
        return None, MENSAJE_BASE_REAL.format(comando=comando)
    return ruta, None
