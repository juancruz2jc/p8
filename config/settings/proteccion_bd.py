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
#   3. N53, con DB_MOTOR=postgres (revisar_postgres):
#      - nunca p8_produccion ni p8_produccion_ensayo, ni el usuario
#        p8_app_prod (excepción: p8_produccion_ensayo con
#        P8_CONFIRMO_BASE_REAL=1, para la prueba de humo del ensayo);
#      - p8_pruebas_usuarios_2026_12 (archivo de la tesis): los
#        comandos que escriben (COMANDOS_QUE_ESCRIBEN) se detienen siempre,
#        salvo la carga inicial con P8_ESQUEMA_ARCHIVO=1: migrate (esquema)
#        y migrar_desde_sqlite SIN --reemplazar (que además se niega si el
#        destino ya tiene datos). Lo ponen operacion\postgres\migrar_esquema.ps1
#        y cargar_archivo_pruebas.ps1;
#      - pruebas: usuario DB_USUARIO_PRUEBAS (con CREATEDB) y base de pruebas
#        que empiece por test_ (DB_NOMBRE_PRUEBAS, por defecto test_p8).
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


# --- N53: PostgreSQL ---------------------------------------------------------
PREFIJO_PRODUCCION = 'p8_produccion'
BASE_ENSAYO = 'p8_produccion_ensayo'
USUARIO_PRODUCCION = 'p8_app_prod'
BASES_SOLO_LECTURA = frozenset({'p8_pruebas_usuarios_2026_12'})
COMANDOS_QUE_ESCRIBEN = frozenset({'migrate', 'loaddata', 'flush', 'createsuperuser', 'asignar_rol',
                                   'migrar_desde_sqlite', 'generar_datos_demo_panel', 'limpiar_agenda'})
PREFIJO_PRUEBAS = 'test_'

MENSAJE_PG_PRODUCCION = (
    'La configuración de desarrollo no se conecta a "{base}" (producción). '
    'Use DB_NOMBRE=p8_desarrollo. Para la prueba de humo del ensayo, solo p8_produccion_ensayo '
    'con $env:P8_CONFIRMO_BASE_REAL = "1".'
)
MENSAJE_PG_USUARIO_PRODUCCION = 'La configuración de desarrollo no usa el usuario de producción (p8_app_prod).'
MENSAJE_PG_SOLO_LECTURA = '"{base}" es un archivo de solo lectura: "{comando}" no se ejecuta ahí.'
MENSAJE_PG_PRUEBAS_USUARIO = ('Las pruebas con DB_MOTOR=postgres necesitan DB_USUARIO_PRUEBAS y '
                              'DB_CLAVE_PRUEBAS (el rol p8_pruebas, con CREATEDB).')
MENSAJE_PG_PRUEBAS_NOMBRE = 'La base de pruebas debe empezar por "test_" (DB_NOMBRE_PRUEBAS="{base}").'


def revisar_postgres(entorno: Mapping[str, str], argv: Sequence[str], configuracion: Mapping,
                     pruebas: bool) -> Tuple[dict, Optional[str]]:
    """(cambios para DATABASES['default'], None) si se puede seguir; ({}, mensaje) si no.
    configuracion es la que armó motor_bd.postgres()."""
    base = str(configuracion.get('NAME') or '')
    comando = comando_de(argv)
    confirmado = (entorno.get(VARIABLE_CONFIRMACION) or '').strip() == '1'
    if pruebas:
        nombre_pruebas = str((configuracion.get('TEST') or {}).get('NAME') or '')
        if not nombre_pruebas.startswith(PREFIJO_PRUEBAS):
            return {}, MENSAJE_PG_PRUEBAS_NOMBRE.format(base=nombre_pruebas)
        usuario = (entorno.get('DB_USUARIO_PRUEBAS') or '').strip()
        if not usuario:
            return {}, MENSAJE_PG_PRUEBAS_USUARIO
        if base.startswith(PREFIJO_PRODUCCION) or usuario == USUARIO_PRODUCCION:
            return {}, MENSAJE_PG_PRODUCCION.format(base=base)
        return {'USER': usuario, 'PASSWORD': entorno.get('DB_CLAVE_PRUEBAS') or ''}, None
    if base.startswith(PREFIJO_PRODUCCION) and not (base == BASE_ENSAYO and confirmado):
        return {}, MENSAJE_PG_PRODUCCION.format(base=base)
    if str(configuracion.get('USER') or '') == USUARIO_PRODUCCION:
        return {}, MENSAJE_PG_USUARIO_PRODUCCION
    # Única excepción: la carga inicial del archivo (Fase 2): crear el esquema y copiar los datos una vez.
    # Sin --reemplazar: con datos ya cargados, migrar_desde_sqlite se niega a escribir.
    carga_inicial = (entorno.get('P8_ESQUEMA_ARCHIVO') or '').strip() == '1'
    esquema_inicial = carga_inicial and (comando == 'migrate' or (
        comando == 'migrar_desde_sqlite' and not any(a.startswith('--reemplazar') for a in argv)))
    if base in BASES_SOLO_LECTURA and comando in COMANDOS_QUE_ESCRIBEN and not esquema_inicial:
        return {}, MENSAJE_PG_SOLO_LECTURA.format(base=base, comando=comando)
    return {}, None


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
