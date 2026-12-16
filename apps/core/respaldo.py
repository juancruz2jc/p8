# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/respaldo.py
# -----------------------------------------------------------------------------
# Respaldo consistente de SQLite (API de backup) y, desde N53, de PostgreSQL
# (pg_dump -Fc, verificado con pg_restore --list). Lo usan respaldar_bd y
# limpiar_agenda. La clave de PostgreSQL solo va en el entorno del proceso
# hijo (PGPASSWORD), nunca en la línea de comandos ni en el registro.
# Probar: python manage.py test apps.core.tests
# =============================================================================
"""Respaldo en línea de la base SQLite. Con WAL, copiar el archivo no sirve: las
últimas transacciones pueden estar solo en `-wal`. La API de respaldo de SQLite
entrega una copia consistente aunque el sistema esté en uso."""
import os
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path
from typing import Mapping, Optional


class RespaldoInvalido(Exception):
    pass


def respaldar_sqlite(origen: Path, destino: Path) -> Path:
    """Copia `origen` en `destino`. Trabaja sobre un archivo temporal y solo le
    da el nombre final si la copia pasa la verificación de integridad."""
    origen, destino = Path(origen), Path(destino)
    if not origen.is_file():
        raise RespaldoInvalido(f'No existe la base de datos: {origen}')

    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_name(destino.name + '.tmp')
    try:
        with closing(sqlite3.connect(origen, timeout=20)) as fuente, closing(sqlite3.connect(temporal)) as copia:
            fuente.backup(copia)
            # Un solo archivo, sin -wal ni -shm al lado.
            copia.execute('PRAGMA journal_mode=DELETE')
            resultado = copia.execute('PRAGMA integrity_check').fetchone()[0]
            tablas = copia.execute("SELECT count(*) FROM sqlite_master WHERE type = 'table'").fetchone()[0]
        if resultado != 'ok' or not tablas:
            raise RespaldoInvalido(f'La copia no es válida: integridad={resultado}, tablas={tablas}')
        os.replace(temporal, destino)
    finally:
        temporal.unlink(missing_ok=True)
    return destino


def _programa_pg(nombre: str, carpeta_bin: Optional[str]) -> str:
    if carpeta_bin:
        ruta = Path(carpeta_bin) / (nombre + ('.exe' if os.name == 'nt' else ''))
        if ruta.is_file():
            return str(ruta)
    return nombre  # en el PATH


def entorno_pg(conf: Mapping) -> dict:
    """Variables PG* para pg_dump/pg_restore a partir de settings_dict. La
    clave queda solo en el entorno del proceso hijo."""
    entorno = {**os.environ, 'PGHOST': str(conf.get('HOST') or '127.0.0.1'),
               'PGPORT': str(conf.get('PORT') or '5432'), 'PGUSER': str(conf.get('USER') or ''),
               'PGDATABASE': str(conf.get('NAME') or ''), 'PGCONNECT_TIMEOUT': '10'}
    if conf.get('PASSWORD'):
        entorno['PGPASSWORD'] = str(conf['PASSWORD'])
    else:
        entorno.pop('PGPASSWORD', None)  # usará pgpass.conf
    return entorno


def respaldar_postgres(conf: Mapping, destino: Path, carpeta_bin: Optional[str] = None) -> Path:
    """pg_dump -Fc de la base de conf en destino. Solo le da el nombre final
    si pg_restore --list lee el archivo y trae los datos de alguna tabla."""
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_name(destino.name + '.tmp')
    entorno = entorno_pg(conf)
    try:
        r = subprocess.run([_programa_pg('pg_dump', carpeta_bin), '--format=custom', '--file', str(temporal)],
                           env=entorno, capture_output=True, text=True, encoding='utf-8', errors='replace',
                           timeout=3600)
        if r.returncode != 0:
            raise RespaldoInvalido(f'pg_dump falló (código {r.returncode}): {r.stderr.strip()[-500:]}')
        lista = subprocess.run([_programa_pg('pg_restore', carpeta_bin), '--list', str(temporal)], env=entorno,
                               capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600)
        if lista.returncode != 0 or 'TABLE DATA' not in lista.stdout:
            raise RespaldoInvalido(f'La copia no es válida: pg_restore --list devolvió {lista.returncode}.')
        os.replace(temporal, destino)
    finally:
        temporal.unlink(missing_ok=True)
    return destino
