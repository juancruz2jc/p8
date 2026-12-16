# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/migracion_sqlite.py  (N53)
# -----------------------------------------------------------------------------
# Copia una base SQLite de p8 a PostgreSQL sin tocar el archivo de origen y
# verifica que no se perdió ni cambió nada. Lo usa el comando
# `manage.py migrar_desde_sqlite` (apps/core/management/commands/).
#   1. El origen se abre con file:...?mode=ro&immutable=1 (alias n53_origen).
#      Si le faltan migraciones, se copia con la API de respaldo a una carpeta
#      temporal fuera del repositorio y ahí se corre `migrate` EN OTRO PROCESO
#      (las RunPython del proyecto usan el gestor por defecto, sin .using():
#      en este mismo proceso escribirían en la base por defecto).
#   2. El destino (PostgreSQL) debe tener el esquema completo y no tener más
#      filas que las sembradas por las migraciones (SEMBRADAS), salvo
#      `reemplazar`.
#   3. Todo en UNA transacción del destino: borra lo sembrado, copia cada
#      modelo con sus claves primarias en modo raw (sin save(), sin señales,
#      sin auto_now), copia django_migrations, fija las secuencias en
#      max(sqlite_sequence, max(id)) y verifica: conteos, SHA-256 de todas las
#      filas por tabla, muestra campo por campo (y valores crudos de texto y
#      enteros), restricciones (SET CONSTRAINTS ALL IMMEDIATE), secuencias y
#      migraciones. Cualquier diferencia: ErrorVerificacion y se deshace todo.
#   4. El reporte solo tiene cifras y hashes (ningún dato personal).
# Nunca escribe en un .sqlite3: el destino tiene que ser PostgreSQL.
# Pruebas: apps/core/test_migrar_desde_sqlite.py
# Documentación: docs/migracion_postgres.md
# =============================================================================
"""Copia verificada de SQLite a PostgreSQL."""

import datetime as dt
import hashlib
import ipaddress
import json
import os
import random
import sqlite3
import subprocess
import sys
import uuid
from contextlib import closing
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Callable, Dict, List, Optional

from django.apps import apps
from django.conf import settings
from django.db import connections, models, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.recorder import MigrationRecorder

ALIAS_ORIGEN = 'n53_origen'
ALIAS_DESTINO = 'n53_destino'
# Tablas que `migrate` llena en una base vacía (post_migrate y migraciones de
# datos como admin_panel 0001/0003, que crean los roles).
SEMBRADAS = frozenset({'django_content_type', 'auth_permission', 'auth_group', 'auth_group_permissions',
                       'django_migrations'})
TABLAS_INTERNAS_SQLITE = frozenset({'sqlite_sequence'})
TAMANO_BLOQUE = 1000
MUESTRA_POR_TABLA = 25
NULO = '\x00NULL'


class ErrorMigracion(Exception):
    """Algo impide empezar (origen, destino o esquema)."""


class ErrorVerificacion(ErrorMigracion):
    """La copia no coincide con el origen: se deshizo todo. esultado trae
    las cifras para el reporte."""

    def __init__(self, mensaje: str, resultado=None):
        super().__init__(mensaje)
        self.resultado = resultado


@dataclass
class ResultadoTabla:
    tabla: str
    filas_origen: int = 0
    filas_destino: int = 0
    sha_origen: str = ''
    sha_destino: str = ''
    muestra: int = 0
    diferencias_muestra: List[str] = field(default_factory=list)
    secuencia: Optional[int] = None

    @property
    def coincide(self) -> bool:
        return (self.filas_origen == self.filas_destino and self.sha_origen == self.sha_destino
                and not self.diferencias_muestra)


@dataclass
class Resultado:
    origen: str
    destino: str
    sha256_origen_antes: str = ''
    sha256_origen_despues: str = ''
    migraciones_aplicadas_en_copia: List[str] = field(default_factory=list)
    tablas: List[ResultadoTabla] = field(default_factory=list)
    semilla: int = 0
    seco: bool = False
    confirmado: bool = False
    problemas: List[str] = field(default_factory=list)

    def como_dict(self) -> dict:
        return {
            'origen': self.origen, 'destino': self.destino,
            'sha256_origen_antes': self.sha256_origen_antes, 'sha256_origen_despues': self.sha256_origen_despues,
            'migraciones_aplicadas_en_copia': self.migraciones_aplicadas_en_copia,
            'semilla_muestra': self.semilla, 'seco': self.seco, 'confirmado': self.confirmado,
            'problemas': self.problemas,
            'tablas': [{'tabla': t.tabla, 'filas_origen': t.filas_origen, 'filas_destino': t.filas_destino,
                        'sha256_origen': t.sha_origen, 'sha256_destino': t.sha_destino, 'muestra': t.muestra,
                        'diferencias_muestra': t.diferencias_muestra, 'secuencia': t.secuencia,
                        'coincide': t.coincide} for t in self.tablas],
        }


# ---------------------------------------------------------------------------
# Archivos y alias
# ---------------------------------------------------------------------------
def sha256_archivo(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, 'rb') as f:
        for bloque in iter(lambda: f.read(1 << 20), b''):
            h.update(bloque)
    return h.hexdigest()


def uri_solo_lectura(ruta: Path, inmutable: bool = True) -> str:
    """file:///...?mode=ro[&immutable=1]. immutable solo si el -wal está vacío:
    con datos en el -wal, immutable los ignoraría."""
    ruta = Path(ruta).resolve()
    wal = Path(str(ruta) + '-wal')
    if inmutable and wal.exists() and wal.stat().st_size > 0:
        raise ErrorMigracion(f'{ruta.name}: el archivo -wal tiene datos. Detenga el servidor que usa esa base '
                             f'o haga una copia con la API de respaldo y migre la copia.')
    return ruta.as_uri() + ('?mode=ro&immutable=1' if inmutable else '?mode=ro')


def registrar_alias(alias: str, configuracion: dict) -> None:
    conf = dict(configuracion)
    for clave, valor in (('ATOMIC_REQUESTS', False), ('AUTOCOMMIT', True), ('CONN_MAX_AGE', 0),
                         ('CONN_HEALTH_CHECKS', False), ('OPTIONS', {}), ('TIME_ZONE', None), ('NAME', ''),
                         ('USER', ''), ('PASSWORD', ''), ('HOST', ''), ('PORT', '')):
        conf.setdefault(clave, valor)
    conf['TEST'] = {'CHARSET': None, 'COLLATION': None, 'MIGRATE': True, 'MIRROR': None, 'NAME': None,
                    **(conf.get('TEST') or {})}
    quitar_alias(alias)
    connections.settings[alias] = conf


def quitar_alias(alias: str) -> None:
    if alias in connections.settings:
        try:
            connections[alias].close()
        except Exception:  # noqa: BLE001
            pass
        try:
            del connections[alias]
        except (AttributeError, KeyError):
            pass
        del connections.settings[alias]


def registrar_origen(uri: str) -> None:
    # Sin init_command (cambiar journal_mode escribe) ni transaction_mode
    # IMMEDIATE (pide el bloqueo de escritura): solo lectura.
    registrar_alias(ALIAS_ORIGEN, {'ENGINE': 'django.db.backends.sqlite3', 'NAME': uri, 'OPTIONS': {}})


def resolver_destino(destino: str) -> str:
    """Alias existente, o nombre de base con la conexión de `default`."""
    if destino in connections.settings and destino not in (ALIAS_ORIGEN,):
        alias = destino
    else:
        base = dict(connections.settings['default'])
        if 'postgresql' not in base.get('ENGINE', ''):
            raise ErrorMigracion('Para nombrar el destino por su base, la conexión por defecto debe ser '
                                 'PostgreSQL (DB_MOTOR=postgres).')
        base['NAME'] = destino
        registrar_alias(ALIAS_DESTINO, base)
        alias = ALIAS_DESTINO
    conexion = connections[alias]
    if conexion.vendor != 'postgresql':
        raise ErrorMigracion(f'El destino "{destino}" no es PostgreSQL ({conexion.vendor}): '
                             'este comando nunca escribe en SQLite.')
    return alias


# ---------------------------------------------------------------------------
# Modelos, migraciones y orden
# ---------------------------------------------------------------------------
def modelos_a_copiar() -> list:
    """Todos los modelos con tabla propia, más django_migrations, en orden de
    dependencias (padres antes que hijos)."""
    candidatos = [m for m in apps.get_models(include_auto_created=True)
                  if m._meta.managed and not m._meta.proxy and not m._meta.swapped]
    por_tabla = {m._meta.db_table: m for m in candidatos}
    orden, visitados = [], set()

    def visitar(modelo, pila=()):
        if modelo in visitados or modelo in pila:
            return
        for f in modelo._meta.concrete_fields:
            if f.is_relation and f.related_model is not None and f.related_model is not modelo:
                padre = por_tabla.get(f.related_model._meta.db_table)
                if padre is not None:
                    visitar(padre, pila + (modelo,))
        visitados.add(modelo)
        orden.append(modelo)

    for m in sorted(candidatos, key=lambda x: x._meta.db_table):
        visitar(m)
    return [MigrationRecorder.Migration] + orden


def migraciones_del_codigo() -> set:
    loader = MigrationLoader(None, ignore_no_migrations=True)
    return set(loader.graph.nodes)


def migraciones_aplicadas(alias: str) -> set:
    with connections[alias].cursor() as c:
        c.execute('SELECT app, name FROM django_migrations')
        return {(a, n) for a, n in c.fetchall()}


def tablas_de(alias: str) -> set:
    return set(connections[alias].introspection.table_names())


def igualar_esquema(ruta: Path, carpeta_tmp: Path, avisar: Callable[[str], None]) -> tuple:
    """Si al origen le faltan migraciones, copia a carpeta_tmp y corre
    `migrate` en otro proceso. Devuelve (ruta a leer, inmutable, migraciones aplicadas)."""
    registrar_origen(uri_solo_lectura(ruta))
    try:
        if 'django_migrations' not in tablas_de(ALIAS_ORIGEN):
            raise ErrorMigracion('El origen no tiene django_migrations: no es una base de p8.')
        aplicadas = migraciones_aplicadas(ALIAS_ORIGEN)
    finally:
        quitar_alias(ALIAS_ORIGEN)
    codigo = migraciones_del_codigo()
    sobran = sorted(aplicadas - codigo)
    if sobran:
        raise ErrorMigracion('El origen tiene migraciones que el código no conoce: '
                             + ', '.join(f'{a} {n}' for a, n in sobran))
    faltan = sorted(codigo - aplicadas)
    if not faltan:
        return ruta, True, []
    carpeta_tmp.mkdir(parents=True, exist_ok=True)
    copia = carpeta_tmp / f'{ruta.stem}.n53tmp.sqlite3'
    for sufijo in ('', '-wal', '-shm'):
        Path(str(copia) + sufijo).unlink(missing_ok=True)
    avisar(f'El origen tiene {len(faltan)} migraciones pendientes: se aplican en una copia temporal.')
    with closing(sqlite3.connect(uri_solo_lectura(ruta), uri=True)) as fuente, \
            closing(sqlite3.connect(copia)) as destino:
        fuente.backup(destino)
    entorno = {**os.environ, 'DJANGO_SETTINGS_MODULE': 'config.settings.development', 'DB_MOTOR': '',
               'DJANGO_SQLITE_PATH': str(copia), 'CHATBOT_PRECARGAR': '0', 'LLM_PROVEEDOR': 'ninguno',
               'PYTHONIOENCODING': 'utf-8'}
    r = subprocess.run([sys.executable, 'manage.py', 'migrate', '--noinput'], cwd=settings.BASE_DIR, env=entorno,
                       capture_output=True, text=True, encoding='utf-8', timeout=900)
    if r.returncode != 0:
        raise ErrorMigracion('Falló migrate en la copia temporal:\n' + (r.stderr or r.stdout)[-3000:])
    with closing(sqlite3.connect(copia)) as c:  # deja todo en el archivo principal
        c.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        c.execute('PRAGMA journal_mode=DELETE')
    return copia, True, [f'{a} {n}' for a, n in faltan]


# ---------------------------------------------------------------------------
# Normalización y lectura
# ---------------------------------------------------------------------------
def normalizar(valor, campo) -> str:
    if valor is None:
        return NULO
    if isinstance(valor, bool):
        return '1' if valor else '0'
    if isinstance(campo, models.JSONField):
        return json.dumps(valor, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    if isinstance(valor, Decimal):
        lugares = getattr(campo, 'decimal_places', None)
        return str(valor.quantize(Decimal(1).scaleb(-lugares)) if lugares is not None else valor.normalize())
    if isinstance(valor, dt.datetime):
        if valor.tzinfo is not None:
            valor = valor.astimezone(dt.timezone.utc)
        return valor.isoformat()
    if isinstance(valor, (dt.date, dt.time, dt.timedelta)):
        return str(valor) if isinstance(valor, dt.timedelta) else valor.isoformat()
    if isinstance(valor, uuid.UUID):
        return str(valor)
    if isinstance(campo, models.GenericIPAddressField):
        try:
            return ipaddress.ip_address(str(valor)).compressed
        except ValueError:
            return str(valor)
    if isinstance(valor, float):
        return repr(valor)
    if isinstance(valor, (bytes, bytearray, memoryview)):
        return bytes(valor).hex()
    return str(valor)


def _campos(modelo) -> list:
    return list(modelo._meta.concrete_fields)


def filas_normalizadas(modelo, alias: str) -> Dict[str, tuple]:
    """{pk normalizada: fila normalizada}. El orden se fija después en Python
    (la intercalación de cada motor ordena distinto los textos)."""
    campos = _campos(modelo)
    nombres = [f.attname for f in campos]
    pk = modelo._meta.pk
    indice_pk = campos.index(pk)
    salida = {}
    for fila in modelo._base_manager.using(alias).values_list(*nombres).iterator(chunk_size=TAMANO_BLOQUE):
        normal = tuple(normalizar(v, f) for v, f in zip(fila, campos))
        salida[normal[indice_pk]] = normal
    return salida


def sha_de(filas: Dict[str, tuple]) -> str:
    h = hashlib.sha256()
    for clave in sorted(filas):
        h.update('\x1f'.join(filas[clave]).encode('utf-8'))
        h.update(b'\x1e')
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Copia
# ---------------------------------------------------------------------------
def _contar(alias: str, tabla: str) -> int:
    conexion = connections[alias]
    with conexion.cursor() as c:
        c.execute(f'SELECT COUNT(*) FROM {conexion.ops.quote_name(tabla)}')
        return c.fetchone()[0]


def revisar_destino(alias: str, modelos: list, reemplazar: bool) -> List[str]:
    """Esquema completo y sin datos (salvo SEMBRADAS). Devuelve las tablas con datos."""
    conexion = connections[alias]
    ejecutor = MigrationExecutor(conexion)
    plan = ejecutor.migration_plan(ejecutor.loader.graph.leaf_nodes())
    if plan:
        raise ErrorMigracion(f'Al destino le faltan {len(plan)} migraciones: aplíquelas primero con el rol '
                             'propietario (operacion\\postgres\\migrar_esquema.ps1).')
    existentes = tablas_de(alias)
    con_datos = []
    for m in modelos:
        tabla = m._meta.db_table
        if tabla not in existentes:
            raise ErrorMigracion(f'El destino no tiene la tabla {tabla}.')
        if _contar(alias, tabla):
            con_datos.append(tabla)
    ajenas = [t for t in con_datos if t not in SEMBRADAS]
    if ajenas and not reemplazar:
        raise ErrorMigracion('El destino ya tiene datos en: ' + ', '.join(ajenas)
                             + '. Use --reemplazar si de verdad quiere borrarlos.')
    return con_datos


def _secuencia_sqlite(tabla: str) -> int:
    with connections[ALIAS_ORIGEN].cursor() as c:
        c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='sqlite_sequence'")
        if not c.fetchone():
            return 0
        c.execute('SELECT seq FROM sqlite_sequence WHERE name = %s', [tabla])
        fila = c.fetchone()
        return int(fila[0]) if fila and fila[0] is not None else 0


def _pk_autoincremental(modelo) -> bool:
    return isinstance(modelo._meta.pk, (models.AutoField, models.BigAutoField, models.SmallAutoField))


def copiar_modelo(modelo, destino: str) -> int:
    campos = _campos(modelo)
    nombres = [f.attname for f in campos]
    gestor = modelo._base_manager
    bloque, total = [], 0
    for fila in gestor.using(ALIAS_ORIGEN).values_list(*nombres).iterator(chunk_size=TAMANO_BLOQUE):
        bloque.append(modelo(*fila))
        if len(bloque) >= TAMANO_BLOQUE:
            gestor.using(destino)._insert(bloque, fields=campos, using=destino, raw=True)
            total += len(bloque)
            bloque = []
    if bloque:
        gestor.using(destino)._insert(bloque, fields=campos, using=destino, raw=True)
        total += len(bloque)
    return total


def fijar_secuencia(modelo, destino: str) -> Optional[int]:
    """max(sqlite_sequence, max(id)): nunca se reutiliza un id."""
    if not _pk_autoincremental(modelo):
        return None
    conexion = connections[destino]
    tabla, columna = modelo._meta.db_table, modelo._meta.pk.column
    with conexion.cursor() as c:
        c.execute(f'SELECT COALESCE(MAX({conexion.ops.quote_name(columna)}), 0) '
                  f'FROM {conexion.ops.quote_name(tabla)}')
        maximo = c.fetchone()[0]
        valor = max(int(maximo), _secuencia_sqlite(tabla))
        c.execute('SELECT pg_get_serial_sequence(%s, %s)', [tabla, columna])
        secuencia = c.fetchone()[0]
        if not secuencia:
            raise ErrorMigracion(f'{tabla}.{columna} no tiene secuencia en el destino.')
        c.execute('SELECT setval(%s, %s, %s)', [secuencia, max(valor, 1), valor > 0])
    return valor


def _ultimo_valor(destino: str, modelo) -> int:
    conexion = connections[destino]
    with conexion.cursor() as c:
        c.execute('SELECT pg_get_serial_sequence(%s, %s)', [modelo._meta.db_table, modelo._meta.pk.column])
        secuencia = c.fetchone()[0]
        c.execute(f'SELECT last_value, is_called FROM {secuencia}')
        ultimo, llamado = c.fetchone()
        return int(ultimo) if llamado else 0


# ---------------------------------------------------------------------------
# Verificación
# ---------------------------------------------------------------------------
def _crudo(alias: str, modelo, columnas: list, pk_valor):
    conexion = connections[alias]
    sel = ', '.join(conexion.ops.quote_name(c) for c in columnas)
    with conexion.cursor() as c:
        c.execute(f'SELECT {sel} FROM {conexion.ops.quote_name(modelo._meta.db_table)} '
                  f'WHERE {conexion.ops.quote_name(modelo._meta.pk.column)} = %s', [pk_valor])
        return c.fetchone()


def comparar_muestra(modelo, destino: str, filas_o: dict, filas_d: dict, azar: random.Random) -> tuple:
    """Campo por campo sobre una muestra: valores normalizados y, para textos y
    enteros, también los valores crudos de cada motor. Devuelve (n, diferencias),
    con nombres de campo, nunca valores."""
    claves = sorted(filas_o)
    muestra = azar.sample(claves, min(MUESTRA_POR_TABLA, len(claves)))
    campos = _campos(modelo)
    crudos = [f for f in campos if isinstance(f, (models.CharField, models.TextField))
              or (isinstance(f, models.IntegerField) and not isinstance(f, models.BooleanField))]
    diferencias = []
    pk = modelo._meta.pk
    for clave in muestra:
        o, d = filas_o[clave], filas_d.get(clave)
        if d is None:
            diferencias.append(f'falta la fila con clave #{claves.index(clave)}')
            continue
        for f, vo, vd in zip(campos, o, d):
            if vo != vd:
                diferencias.append(f'{f.name} (normalizado)')
        if crudos:
            pk_real = _desnormalizar_pk(pk, clave)
            ro = _crudo(ALIAS_ORIGEN, modelo, [f.column for f in crudos], pk_real)
            rd = _crudo(destino, modelo, [f.column for f in crudos], pk_real)
            for f, a, b in zip(crudos, ro or (), rd or ()):
                if a != b:
                    diferencias.append(f'{f.name} (crudo)')
    return len(muestra), sorted(set(diferencias))


def _desnormalizar_pk(pk, clave: str):
    destino = pk.target_field if pk.is_relation else pk  # OneToOne como clave primaria
    if isinstance(destino, (models.AutoField, models.BigAutoField, models.SmallAutoField, models.IntegerField)):
        return int(clave)
    pk = destino
    if isinstance(pk, models.UUIDField):
        return uuid.UUID(clave)
    return clave


def verificar(modelos: list, destino: str, resultado: Resultado, avisar: Callable[[str], None]) -> None:
    azar = random.Random(resultado.semilla)
    conexion = connections[destino]
    with conexion.cursor() as c:  # claves foráneas diferidas: se comprueban ya
        c.execute('SET CONSTRAINTS ALL IMMEDIATE')
    for modelo in modelos:
        tabla = modelo._meta.db_table
        rt = next(t for t in resultado.tablas if t.tabla == tabla)
        filas_o = filas_normalizadas(modelo, ALIAS_ORIGEN)
        filas_d = filas_normalizadas(modelo, destino)
        rt.filas_origen, rt.filas_destino = _contar(ALIAS_ORIGEN, tabla), _contar(destino, tabla)
        if rt.filas_origen != len(filas_o) or rt.filas_destino != len(filas_d):
            resultado.problemas.append(f'{tabla}: claves primarias repetidas al leer')
        rt.sha_origen, rt.sha_destino = sha_de(filas_o), sha_de(filas_d)
        if filas_o:
            rt.muestra, rt.diferencias_muestra = comparar_muestra(modelo, destino, filas_o, filas_d, azar)
        if _pk_autoincremental(modelo):
            esperado = max([0, _secuencia_sqlite(tabla)] + [int(k) for k in filas_o])
            if _ultimo_valor(destino, modelo) != esperado:
                resultado.problemas.append(f'{tabla}: la secuencia no quedó en {esperado}')
        if not rt.coincide:
            resultado.problemas.append(f'{tabla}: no coincide')
    if migraciones_aplicadas(ALIAS_ORIGEN) != migraciones_aplicadas(destino):
        resultado.problemas.append('django_migrations: el origen y el destino no tienen las mismas migraciones')
    avisar(f'Verificadas {len(modelos)} tablas.')


# ---------------------------------------------------------------------------
# Orquestación
# ---------------------------------------------------------------------------
def migrar(origen: Path, destino: str, *, seco: bool = False, reemplazar: bool = False,
           confirmar: Optional[Callable[[str], bool]] = None, carpeta_tmp: Optional[Path] = None,
           semilla: Optional[int] = None, avisar: Callable[[str], None] = lambda _m: None) -> Resultado:
    origen = Path(origen).resolve()
    if not origen.is_file():
        raise ErrorMigracion(f'No existe el origen: {origen}')
    resultado = Resultado(origen=str(origen), destino=destino, seco=seco,
                          semilla=semilla if semilla is not None else random.SystemRandom().randrange(1, 10 ** 9))
    resultado.sha256_origen_antes = sha256_archivo(origen)
    carpeta_tmp = carpeta_tmp or Path(settings.BASE_DIR).parent / 'respaldos' / 'migracion_postgres' / 'tmp'
    alias_destino = resolver_destino(destino)
    resultado.destino = str(connections[alias_destino].settings_dict['NAME'])
    lectura, inmutable, aplicadas = igualar_esquema(origen, carpeta_tmp, avisar)
    resultado.migraciones_aplicadas_en_copia = aplicadas
    try:
        registrar_origen(uri_solo_lectura(lectura, inmutable))
        modelos = modelos_a_copiar()
        tablas_modelo = {m._meta.db_table for m in modelos}
        sin_modelo = sorted(tablas_de(ALIAS_ORIGEN) - tablas_modelo - TABLAS_INTERNAS_SQLITE)
        if sin_modelo:
            raise ErrorMigracion('El origen tiene tablas sin modelo (no se copiarían): ' + ', '.join(sin_modelo))
        faltan = sorted(tablas_modelo - tablas_de(ALIAS_ORIGEN))
        if faltan:
            raise ErrorMigracion('Al origen le faltan tablas del código: ' + ', '.join(faltan))
        con_datos = revisar_destino(alias_destino, modelos, reemplazar)
        ajenas = [t for t in con_datos if t not in SEMBRADAS]
        if ajenas:
            if confirmar is None or not confirmar(resultado.destino):
                raise ErrorMigracion('Reemplazo no confirmado: no se tocó el destino.')
        conexion = connections[alias_destino]
        with transaction.atomic(using=alias_destino):
            with conexion.cursor() as c:
                for m in reversed(modelos):
                    c.execute(f'DELETE FROM {conexion.ops.quote_name(m._meta.db_table)}')
            for m in modelos:
                rt = ResultadoTabla(tabla=m._meta.db_table)
                copiar_modelo(m, alias_destino)
                rt.secuencia = fijar_secuencia(m, alias_destino)
                resultado.tablas.append(rt)
            avisar(f'Copiadas {len(modelos)} tablas; verificando...')
            verificar(modelos, alias_destino, resultado, avisar)
            if resultado.problemas:
                raise ErrorVerificacion('La verificación encontró diferencias: ' + '; '.join(resultado.problemas),
                                        resultado)
            if seco:
                transaction.set_rollback(True, using=alias_destino)
            else:
                resultado.confirmado = True
    finally:
        quitar_alias(ALIAS_ORIGEN)
        if alias_destino == ALIAS_DESTINO:
            quitar_alias(ALIAS_DESTINO)
        if lectura != origen:
            for sufijo in ('', '-wal', '-shm', '-journal'):
                Path(str(lectura) + sufijo).unlink(missing_ok=True)
        resultado.sha256_origen_despues = sha256_archivo(origen)
        from django.contrib.contenttypes.models import ContentType
        ContentType.objects.clear_cache()
    if resultado.sha256_origen_despues != resultado.sha256_origen_antes:
        raise ErrorMigracion('El archivo de origen cambió durante la migración (no debería pasar nunca).')
    return resultado


def reporte_markdown(r: Resultado) -> str:
    lineas = [
        f'# Migración {Path(r.origen).name} → {r.destino}',
        '',
        f'- Fecha: {dt.datetime.now().isoformat(timespec="seconds")}',
        f'- Modo: {"SECO (se deshizo al final)" if r.seco else ("CONFIRMADO" if r.confirmado else "sin confirmar")}',
        f'- SHA-256 del origen antes:   `{r.sha256_origen_antes}`',
        f'- SHA-256 del origen después: `{r.sha256_origen_despues}`',
        f'- Migraciones aplicadas en la copia temporal: {", ".join(r.migraciones_aplicadas_en_copia) or "ninguna"}',
        f'- Semilla de la muestra: {r.semilla}',
        '',
        '| Tabla | Filas origen | Filas destino | SHA-256 origen | SHA-256 destino | Muestra | Secuencia | ¿Coincide? |',
        '|---|---:|---:|---|---|---:|---:|---|',
    ]
    for t in r.tablas:
        lineas.append(f'| {t.tabla} | {t.filas_origen} | {t.filas_destino} | `{t.sha_origen[:16]}` | '
                      f'`{t.sha_destino[:16]}` | {t.muestra} | {"" if t.secuencia is None else t.secuencia} | '
                      f'{"sí" if t.coincide else "NO: " + ", ".join(t.diferencias_muestra)} |')
    lineas += ['', f'Total: {sum(t.filas_origen for t in r.tablas)} filas en el origen, '
                   f'{sum(t.filas_destino for t in r.tablas)} en el destino; '
                   f'{sum(1 for t in r.tablas if t.coincide)} de {len(r.tablas)} tablas coinciden.']
    if r.problemas:
        lineas += ['', 'Problemas:', *[f'- {p}' for p in r.problemas]]
    return '\n'.join(lineas) + '\n'
