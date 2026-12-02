# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/respaldo.py
# -----------------------------------------------------------------------------
# Respaldo consistente de SQLite (API de backup). Lo usa respaldar_bd.
# =============================================================================
"""Respaldo en línea de la base SQLite. Con WAL, copiar el archivo no sirve: las
últimas transacciones pueden estar solo en `-wal`. La API de respaldo de SQLite
entrega una copia consistente aunque el sistema esté en uso."""
import os
import sqlite3
from contextlib import closing
from pathlib import Path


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
