# =============================================================================
# GUÍA DE MANTENIMIENTO — operacion/postgres/respaldo_pg.py  (N53, Fase 2, D9 y D12)
# -----------------------------------------------------------------------------
# Respaldo diario de las bases PostgreSQL de p8, sin Django.
#   python operacion/postgres/respaldo_pg.py respaldar      # lo corre la tarea programada
#   python operacion/postgres/respaldo_pg.py restaurar [--base B]  # prueba de restauración
#   python operacion/postgres/respaldo_pg.py pgpass          # lo usa configurar_pgpass.ps1
#   python operacion/postgres/respaldo_pg.py permisos        # revisa los permisos de pgpass.conf
# respaldar:
#   - Rol p8_respaldo (pg_read_all_data), clave en %APPDATA%\postgresql\pgpass.conf
#     (D12; este script nunca recibe ni escribe la clave).
#   - Cada base de BASES que exista: en una transacción REPEATABLE READ de solo
#     lectura se exporta la instantánea, se toma la huella (filas y md5 de cada
#     tabla) y pg_dump --format=custom --snapshot copia exactamente esa misma
#     instantánea. El .dump se escribe como .tmp, se revisa con
#     pg_restore --list (debe tener TABLE DATA) y solo entonces toma su nombre.
#     Al lado queda el .json (huella, tamaño y SHA-256; sin datos).
#   - pg_dumpall --globals-only --no-role-passwords (roles y permisos, sin claves).
#   - Fase 3: la carpeta media/ (PDF de cotizaciones, fotos) en _media\media-<sello>.zip
#     (se revisa con zipfile.testzip antes de tomar su nombre; .json con archivos,
#     bytes y SHA-256). RESPALDO_MEDIA_DIR cambia la carpeta de origen.
#   - Retención (D9): los DIARIOS más recientes y el primero de cada uno de los
#     últimos MENSUALES meses; lo demás se borra.
#   - RESPALDO_DESTINO_EXTERNO (variable de entorno o línea de .env.produccion):
#     si está vacía, avisa en el registro y sigue; si no, copia ahí lo nuevo y
#     aplica la misma retención.
#   Registro: logs_produccion\respaldo_postgres.log. Código de salida 1 si algo falló.
# restaurar: crea p8_restauracion_prueba (rol p8_pruebas, de .env), restaura el
#   último .dump de cada base, compara la huella con la del .json y borra la base.
#   Sin --base, también revisa el último zip de media (SHA-256 y testzip).
# Carpeta: RESPALDO_PG_DIR (por defecto C:\p8_datos\respaldos\postgres).
# Pruebas: tests/diagnostico/test_respaldo_pg.py
# =============================================================================
import argparse
import getpass
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

PROYECTO = Path(__file__).resolve().parents[2]
BASES = ('p8_produccion', 'p8_desarrollo', 'p8_piloto', 'p8_pruebas_usuarios_2026_12')
ROL_RESPALDO = 'p8_respaldo'
BASE_RESTAURACION = 'p8_restauracion_prueba'
PLANTILLA = 'p8_plantilla_pruebas'
DIARIOS, MENSUALES = 14, 6
CARPETA_GLOBALES = '_globales'
CARPETA_RESTAURACIONES = '_restauraciones'
CARPETA_MEDIA = '_media'
PATRON = re.compile(r'^(?P<base>.+)-(?P<fecha>\d{8}-\d{6})\.(?P<ext>dump|sql|zip)$')
# Mismo formato de texto en las dos sesiones que comparan huellas.
AJUSTES_HUELLA = ("SET TimeZone = 'UTC'", "SET DateStyle = 'ISO, YMD'", "SET IntervalStyle = 'postgres'",
                  "SET extra_float_digits = 3", "SET bytea_output = 'hex'")


# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------
def valor_env_archivo(ruta: Path, clave: str) -> str:
    """El valor de `clave` en un archivo .env, sin cargar las demás líneas."""
    if not ruta.is_file():
        return ''
    for linea in ruta.read_text(encoding='utf-8-sig').splitlines():
        linea = linea.strip()
        if linea.startswith('#') or '=' not in linea:
            continue
        nombre, valor = linea.split('=', 1)
        if nombre.strip() == clave:
            return valor.strip().strip('"').strip("'")
    return ''


def configuracion(entorno=None) -> dict:
    entorno = os.environ if entorno is None else entorno
    externo = entorno.get('RESPALDO_DESTINO_EXTERNO')
    if externo is None:
        externo = valor_env_archivo(PROYECTO / '.env.produccion', 'RESPALDO_DESTINO_EXTERNO')
    return {
        'host': entorno.get('RESPALDO_PG_HOST') or '127.0.0.1',
        'puerto': entorno.get('RESPALDO_PG_PUERTO') or '5432',
        'bin': Path(entorno.get('DB_PG_BIN') or r'C:\Program Files\PostgreSQL\18\bin'),
        'carpeta': Path(entorno.get('RESPALDO_PG_DIR') or r'C:\p8_datos\respaldos\postgres'),
        'externo': (externo or '').strip(),
        'registro': Path(entorno.get('RESPALDO_PG_REGISTRO') or PROYECTO / 'logs_produccion' / 'respaldo_postgres.log'),
        'media': Path(entorno.get('RESPALDO_MEDIA_DIR') or PROYECTO / 'media'),
    }


def archivo_pgpass(entorno=None) -> Path:
    entorno = os.environ if entorno is None else entorno
    if entorno.get('PGPASSFILE'):
        return Path(entorno['PGPASSFILE'])
    return Path(entorno.get('APPDATA') or Path.home()) / 'postgresql' / 'pgpass.conf'


class Registro:
    """Escribe en pantalla y en el registro. Nunca recibe claves."""

    def __init__(self, ruta: Path):
        self.ruta = ruta
        ruta.parent.mkdir(parents=True, exist_ok=True)

    def __call__(self, texto: str) -> None:
        linea = f"{datetime.now():%Y-%m-%d %H:%M:%S} {texto}"
        print(linea, flush=True)
        with open(self.ruta, 'a', encoding='utf-8') as f:
            f.write(linea + '\n')


def _entorno_hijo(clave: str = '') -> dict:
    """Entorno de pg_dump/pg_restore: sin PGPASSWORD heredada (manda pgpass.conf)
    salvo que se pase una clave (prueba de restauración con p8_pruebas)."""
    entorno = {k: v for k, v in os.environ.items() if k != 'PGPASSWORD'}
    entorno['PGCONNECT_TIMEOUT'] = '10'
    if clave:
        entorno['PGPASSWORD'] = clave
    return entorno


def _programa(conf: dict, nombre: str) -> str:
    ruta = conf['bin'] / (nombre + ('.exe' if os.name == 'nt' else ''))
    return str(ruta) if ruta.exists() else nombre


def sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, 'rb') as f:
        for bloque in iter(lambda: f.read(1 << 20), b''):
            h.update(bloque)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Retención
# ---------------------------------------------------------------------------
def fecha_de(nombre: str):
    m = PATRON.match(nombre)
    return datetime.strptime(m.group('fecha'), '%Y%m%d-%H%M%S') if m else None


def a_conservar(nombres, diarios: int = DIARIOS, mensuales: int = MENSUALES) -> set:
    """Los `diarios` más recientes y el primero de cada uno de los últimos
    `mensuales` meses. Los nombres que no siguen el patrón no se tocan."""
    fechados = sorted(((fecha_de(n), n) for n in nombres if fecha_de(n)), reverse=True)
    conservar = {n for _f, n in fechados[:diarios]}
    primeros = {}
    for fecha, n in sorted(fechados):
        primeros.setdefault((fecha.year, fecha.month), n)
    for mes in sorted(primeros, reverse=True)[:mensuales]:
        conservar.add(primeros[mes])
    return conservar | {n for n in nombres if not fecha_de(n)}


def aplicar_retencion(carpeta: Path, extension: str, avisar) -> list:
    if not carpeta.is_dir():
        return []
    nombres = [p.name for p in carpeta.iterdir() if p.is_file() and p.name.endswith('.' + extension)]
    conservar = a_conservar(nombres)
    borrados = []
    for nombre in sorted(set(nombres) - conservar):
        for ruta in (carpeta / nombre, (carpeta / nombre).with_suffix('.json')):
            ruta.unlink(missing_ok=True)
        borrados.append(nombre)
    if borrados:
        avisar(f'  retención en {carpeta.name}: borrados {len(borrados)} ({", ".join(borrados)})')
    return borrados


# ---------------------------------------------------------------------------
# Huella (filas y md5 por tabla) — misma consulta al respaldar y al restaurar
# ---------------------------------------------------------------------------
def huella(cursor) -> dict:
    for ajuste in AJUSTES_HUELLA:
        cursor.execute(ajuste)
    cursor.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename")
    tablas = [r[0] for r in cursor.fetchall()]
    salida = {}
    for tabla in tablas:
        nombre = '"' + tabla.replace('"', '""') + '"'
        cursor.execute(f"SELECT count(*), md5(coalesce(string_agg(md5(t::text), '' ORDER BY md5(t::text)), '')) "
                       f"FROM public.{nombre} t")
        filas, md5 = cursor.fetchone()
        salida[tabla] = {'filas': filas, 'md5': md5}
    return salida


def comparar_huellas(esperada: dict, obtenida: dict) -> list:
    problemas = []
    for tabla in sorted(set(esperada) | set(obtenida)):
        e, o = esperada.get(tabla), obtenida.get(tabla)
        if e is None or o is None:
            problemas.append(f'{tabla}: {"sobra" if e is None else "falta"} en la restauración')
        elif e != o:
            problemas.append(f"{tabla}: filas {e['filas']} -> {o['filas']}"
                             + ('' if e['filas'] != o['filas'] else ' (mismo número, distinto contenido)'))
    return problemas


# ---------------------------------------------------------------------------
# respaldar
# ---------------------------------------------------------------------------
def _conectar(conf: dict, base: str, usuario: str, clave: str = ''):
    import psycopg
    return psycopg.connect(host=conf['host'], port=conf['puerto'], dbname=base, user=usuario,
                           password=clave or None, connect_timeout=10, application_name='p8_respaldo')


def bases_existentes(conf: dict) -> list:
    """Las de BASES que existen (pg_database se puede leer desde cualquier base)."""
    ultimo_error = None
    for base in BASES:
        try:
            with _conectar(conf, base, ROL_RESPALDO) as c:
                nombres = {r[0] for r in c.execute('SELECT datname FROM pg_database').fetchall()}
                return [b for b in BASES if b in nombres]
        except Exception as exc:  # noqa: BLE001  (la base puede no existir todavía)
            ultimo_error = exc
    raise RuntimeError(f'No se pudo entrar con {ROL_RESPALDO} a ninguna base: {_sin_clave(ultimo_error)}')


def _sin_clave(exc) -> str:
    """El mensaje del error en una línea (libpq no incluye la clave)."""
    return ' '.join(str(exc).split())[:300]


class BaseSinTablas(Exception):
    """La base existe pero todavía no tiene tablas (p. ej. p8_produccion antes del corte)."""


def respaldar_base(conf: dict, base: str, sello: str, avisar) -> Path:
    import psycopg
    carpeta = conf['carpeta'] / base
    carpeta.mkdir(parents=True, exist_ok=True)
    final = carpeta / f'{base}-{sello}.dump'
    tmp = final.with_name(final.name + '.tmp')
    with _conectar(conf, base, ROL_RESPALDO) as c:
        c.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ
        c.read_only = True
        with c.transaction():
            with c.cursor() as cur:
                cur.execute('SELECT pg_export_snapshot(), version()')
                instantanea, version = cur.fetchone()
                tablas = huella(cur)
                if not tablas:
                    raise BaseSinTablas(base)
            r = subprocess.run([_programa(conf, 'pg_dump'), '--format=custom', '--no-password',
                                f'--snapshot={instantanea}', '-h', conf['host'], '-p', str(conf['puerto']),
                                '-U', ROL_RESPALDO, '-d', base, '-f', str(tmp)],
                               env=_entorno_hijo(), capture_output=True, text=True, encoding='utf-8',
                               errors='replace', timeout=3600)
    if r.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f'pg_dump terminó con {r.returncode}: {" ".join(r.stderr.split())[:400]}')
    lista = subprocess.run([_programa(conf, 'pg_restore'), '--list', str(tmp)], capture_output=True, text=True,
                           encoding='utf-8', errors='replace', timeout=600)
    if lista.returncode != 0 or 'TABLE DATA' not in lista.stdout:
        tmp.unlink(missing_ok=True)
        raise RuntimeError('pg_restore --list no reconoce el respaldo (o no tiene datos).')
    os.replace(tmp, final)
    manifiesto = {'base': base, 'fecha': sello, 'archivo': final.name, 'bytes': final.stat().st_size,
                  'sha256': sha256(final), 'servidor': version.split(',')[0], 'tablas': tablas}
    final.with_suffix('.json').write_text(json.dumps(manifiesto, ensure_ascii=False, indent=1), encoding='utf-8')
    filas = sum(t['filas'] for t in tablas.values())
    avisar(f'  {base}: {final.name} ({final.stat().st_size:,} bytes, {len(tablas)} tablas, {filas:,} filas, '
           f'SHA-256 {manifiesto["sha256"][:16]}…)')
    return final


def respaldar_globales(conf: dict, base_conexion: str, sello: str, avisar) -> Path:
    carpeta = conf['carpeta'] / CARPETA_GLOBALES
    carpeta.mkdir(parents=True, exist_ok=True)
    final = carpeta / f'globales-{sello}.sql'
    tmp = final.with_name(final.name + '.tmp')
    r = subprocess.run([_programa(conf, 'pg_dumpall'), '--globals-only', '--no-role-passwords', '--no-password',
                        '-h', conf['host'], '-p', str(conf['puerto']), '-U', ROL_RESPALDO, '-l', base_conexion,
                        '-f', str(tmp)], env=_entorno_hijo(), capture_output=True, text=True, encoding='utf-8',
                       errors='replace', timeout=600)
    if r.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f'pg_dumpall terminó con {r.returncode}: {" ".join(r.stderr.split())[:400]}')
    texto = tmp.read_text(encoding='utf-8', errors='replace')
    if re.search(r"PASSWORD\s+'", texto, re.IGNORECASE) or 'SCRAM-SHA-256$' in texto:
        tmp.unlink(missing_ok=True)
        raise RuntimeError('El volcado de roles trae claves: se descarta.')
    os.replace(tmp, final)
    avisar(f'  roles y permisos (sin claves): {final.name}')
    return final


def respaldar_media(conf: dict, sello: str, avisar):
    """media/ comprimida. None (con aviso) si la carpeta no existe."""
    import zipfile
    origen = conf['media']
    if not origen.is_dir():
        avisar(f'  media: no existe {origen}, se omite')
        return None
    carpeta = conf['carpeta'] / CARPETA_MEDIA
    carpeta.mkdir(parents=True, exist_ok=True)
    final = carpeta / f'media-{sello}.zip'
    tmp = final.with_name(final.name + '.tmp')
    archivos = 0
    try:
        with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as z:
            for ruta in sorted(origen.rglob('*')):
                if ruta.is_file():
                    z.write(ruta, ruta.relative_to(origen).as_posix())
                    archivos += 1
        with zipfile.ZipFile(tmp) as z:
            if z.testzip() is not None or len(z.namelist()) != archivos:
                raise RuntimeError('el zip de media no pasa la revisión')
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    os.replace(tmp, final)
    manifiesto = {'carpeta': str(origen), 'fecha': sello, 'archivo': final.name, 'archivos': archivos,
                  'bytes': final.stat().st_size, 'sha256': sha256(final)}
    final.with_suffix('.json').write_text(json.dumps(manifiesto, ensure_ascii=False, indent=1), encoding='utf-8')
    avisar(f'  media: {final.name} ({archivos} archivos, {final.stat().st_size:,} bytes, '
           f'SHA-256 {manifiesto["sha256"][:16]}…)')
    return final


def copiar_externo(conf: dict, nuevos: list, avisar) -> bool:
    if not conf['externo']:
        avisar('AVISO: RESPALDO_DESTINO_EXTERNO está vacía: los respaldos quedan solo en este equipo (D9).')
        return True
    destino = Path(conf['externo'])
    try:
        for ruta in nuevos:
            carpeta = destino / ruta.parent.name
            carpeta.mkdir(parents=True, exist_ok=True)
            for archivo in (ruta, ruta.with_suffix('.json')):
                if archivo.exists():
                    shutil.copy2(archivo, carpeta / archivo.name)
            if ruta.suffix in ('.dump', '.zip') and sha256(carpeta / ruta.name) != sha256(ruta):
                raise RuntimeError(f'la copia de {ruta.name} no coincide')
            aplicar_retencion(carpeta, ruta.suffix.lstrip('.'), avisar)
        avisar(f'Copia externa: {len(nuevos)} archivos en {destino}')
        return True
    except Exception as exc:  # noqa: BLE001
        avisar(f'ERROR en la copia externa ({destino}): {_sin_clave(exc)}')
        return False


def respaldar(conf: dict) -> int:
    avisar = Registro(conf['registro'])
    avisar(f'--- Respaldo PostgreSQL en {conf["carpeta"]}')
    sello = datetime.now().strftime('%Y%m%d-%H%M%S')
    errores, nuevos = 0, []
    if not archivo_pgpass().is_file():
        avisar(f'AVISO: no existe {archivo_pgpass()} (operacion\\postgres\\configurar_pgpass.ps1).')
    try:
        existentes = bases_existentes(conf)
    except Exception as exc:  # noqa: BLE001
        avisar(f'ERROR: {exc}')
        avisar('Resultado: FALLÓ (0 bases respaldadas)')
        return 1
    for base in BASES:
        if base not in existentes:
            avisar(f'  {base}: no existe todavía, se omite')
            continue
        try:
            nuevos.append(respaldar_base(conf, base, sello, avisar))
        except BaseSinTablas:
            avisar(f'  {base}: existe pero no tiene tablas todavía, se omite')
            continue
        except Exception as exc:  # noqa: BLE001
            errores += 1
            avisar(f'ERROR en {base}: {_sin_clave(exc)}')
        aplicar_retencion(conf['carpeta'] / base, 'dump', avisar)
    try:
        nuevos.append(respaldar_globales(conf, existentes[0], sello, avisar))
    except Exception as exc:  # noqa: BLE001
        errores += 1
        avisar(f'ERROR en roles y permisos: {_sin_clave(exc)}')
    aplicar_retencion(conf['carpeta'] / CARPETA_GLOBALES, 'sql', avisar)
    try:
        media = respaldar_media(conf, sello, avisar)
        if media:
            nuevos.append(media)
    except Exception as exc:  # noqa: BLE001
        errores += 1
        avisar(f'ERROR en media: {_sin_clave(exc)}')
    aplicar_retencion(conf['carpeta'] / CARPETA_MEDIA, 'zip', avisar)
    if not copiar_externo(conf, nuevos, avisar):
        errores += 1
    avisar(f'Resultado: {"OK" if not errores else f"{errores} ERRORES"} '
           f'({sum(1 for n in nuevos if n.suffix == ".dump")} bases respaldadas)')
    return 1 if errores else 0


# ---------------------------------------------------------------------------
# restaurar (prueba)
# ---------------------------------------------------------------------------
def credenciales_pruebas() -> tuple:
    usuario = os.environ.get('DB_USUARIO_PRUEBAS') or valor_env_archivo(PROYECTO / '.env', 'DB_USUARIO_PRUEBAS')
    clave = os.environ.get('DB_CLAVE_PRUEBAS') or valor_env_archivo(PROYECTO / '.env', 'DB_CLAVE_PRUEBAS')
    if not usuario or not clave:
        raise RuntimeError('Faltan DB_USUARIO_PRUEBAS y DB_CLAVE_PRUEBAS (en .env) para la base temporal.')
    return usuario, clave


def ultimo_respaldo(conf: dict, base: str):
    carpeta = conf['carpeta'] / base
    dumps = sorted((p for p in carpeta.glob(f'{base}-*.dump') if fecha_de(p.name)), key=lambda p: fecha_de(p.name))
    return dumps[-1] if dumps else None


def borrar_base_temporal(conf: dict, usuario: str, clave: str, intentos: int = 20, espera: float = 3.0) -> None:
    """DROP DATABASE ... WITH (FORCE) de la base temporal. Justo después de una
    restauración grande, el autovacuum de PostgreSQL suele estar trabajando en
    ella y el rol de pruebas no puede detenerlo (PostgreSQL 18 lo reserva a
    pg_signal_autovacuum_worker): se reintenta hasta que el autovacuum termine."""
    import time
    import psycopg
    for intento in range(intentos):
        try:
            with _conectar(conf, 'postgres', usuario, clave) as c:
                c.autocommit = True
                c.execute(f'DROP DATABASE IF EXISTS {BASE_RESTAURACION} WITH (FORCE)')
            return
        except psycopg.errors.InsufficientPrivilege:
            if intento == intentos - 1:
                raise
            time.sleep(espera)


def restaurar_uno(conf: dict, dump: Path, usuario: str, clave: str, avisar) -> dict:
    manifiesto = json.loads(dump.with_suffix('.json').read_text(encoding='utf-8'))
    if sha256(dump) != manifiesto['sha256']:
        raise RuntimeError(f'{dump.name}: el SHA-256 no coincide con su .json')
    borrar_base_temporal(conf, usuario, clave)
    with _conectar(conf, 'postgres', usuario, clave) as c:
        c.autocommit = True
        c.execute(f'CREATE DATABASE {BASE_RESTAURACION} TEMPLATE {PLANTILLA}')
    try:
        r = subprocess.run([_programa(conf, 'pg_restore'), '--no-owner', '--no-acl', '--exit-on-error',
                            '--single-transaction', '--no-password', '-h', conf['host'], '-p', str(conf['puerto']),
                            '-U', usuario, '-d', BASE_RESTAURACION, str(dump)],
                           env=_entorno_hijo(clave), capture_output=True, text=True, encoding='utf-8',
                           errors='replace', timeout=3600)
        if r.returncode != 0:
            raise RuntimeError(f'pg_restore terminó con {r.returncode}: {" ".join(r.stderr.split())[:400]}')
        with _conectar(conf, BASE_RESTAURACION, usuario, clave) as c, c.cursor() as cur:
            obtenida = huella(cur)
    finally:
        borrar_base_temporal(conf, usuario, clave)
    problemas = comparar_huellas(manifiesto['tablas'], obtenida)
    filas = sum(t['filas'] for t in obtenida.values())
    avisar(f"  {manifiesto['base']}: {dump.name} -> {len(obtenida)} tablas, {filas:,} filas: "
           + ('idéntico a la huella del respaldo' if not problemas else 'DIFERENCIAS: ' + '; '.join(problemas)))
    return {'base': manifiesto['base'], 'archivo': dump.name, 'tablas': len(obtenida), 'filas': filas,
            'problemas': problemas}


def revisar_media(conf: dict):
    """El último zip de media: SHA-256 igual al de su .json y sin errores al leerlo (testzip)."""
    import zipfile
    carpeta = conf['carpeta'] / CARPETA_MEDIA
    zips = sorted((p for p in carpeta.glob('media-*.zip') if fecha_de(p.name)), key=lambda p: fecha_de(p.name))
    if not zips:
        return None
    ultimo = zips[-1]
    manifiesto = json.loads(ultimo.with_suffix('.json').read_text(encoding='utf-8'))
    if sha256(ultimo) != manifiesto['sha256']:
        raise RuntimeError(f'{ultimo.name}: el SHA-256 no coincide con su .json')
    with zipfile.ZipFile(ultimo) as z:
        if z.testzip() is not None or len(z.namelist()) != manifiesto['archivos']:
            raise RuntimeError(f'{ultimo.name}: el zip no pasa la revisión')
    return {'base': 'media', 'archivo': ultimo.name, 'archivos': manifiesto['archivos'], 'problemas': []}


def restaurar(conf: dict, base=None) -> int:
    avisar = Registro(conf['registro'])
    avisar(f'--- Prueba de restauración en {BASE_RESTAURACION} (temporal; se borra al terminar)')
    usuario, clave = credenciales_pruebas()
    resultados, errores = [], 0
    for b in ([base] if base else BASES):
        dump = ultimo_respaldo(conf, b)
        if dump is None:
            if base:
                avisar(f'ERROR: no hay respaldos de {b}')
                errores += 1
            continue
        try:
            resultado = restaurar_uno(conf, dump, usuario, clave, avisar)
            errores += bool(resultado['problemas'])
            resultados.append(resultado)
        except Exception as exc:  # noqa: BLE001
            errores += 1
            avisar(f'ERROR al restaurar {dump.name}: {_sin_clave(exc)}')
            resultados.append({'base': b, 'archivo': dump.name, 'error': _sin_clave(exc)})
    if not base:
        try:
            media = revisar_media(conf)
            if media:
                resultados.append(media)
                avisar(f'  media: {media["archivo"]} íntegro ({media["archivos"]} archivos, SHA-256 igual al .json)')
        except Exception as exc:  # noqa: BLE001
            errores += 1
            avisar(f'ERROR en el respaldo de media: {_sin_clave(exc)}')
            resultados.append({'base': 'media', 'error': _sin_clave(exc)})
    carpeta = conf['carpeta'] / CARPETA_RESTAURACIONES
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f'restauracion-{datetime.now():%Y%m%d-%H%M%S}.json'
    ruta.write_text(json.dumps(resultados, ensure_ascii=False, indent=1), encoding='utf-8')
    avisar(f'Resultado de la restauración: {"OK" if not errores and resultados else "FALLÓ"} '
           f'({len(resultados)} bases; detalle en {ruta})')
    return 0 if resultados and not errores else 1


# ---------------------------------------------------------------------------
# pgpass.conf (D12)
# ---------------------------------------------------------------------------
def escapar_pgpass(valor: str) -> str:
    return valor.replace('\\', '\\\\').replace(':', '\\:')


def linea_pgpass(host: str, puerto: str, clave: str) -> str:
    return f'{escapar_pgpass(host)}:{puerto}:*:{ROL_RESPALDO}:{escapar_pgpass(clave)}'


def usuario_windows() -> str:
    dominio = os.environ.get('USERDOMAIN')
    usuario = os.environ.get('USERNAME') or getpass.getuser()
    return f'{dominio}\\{usuario}' if dominio else usuario


def fijar_permisos(ruta: Path) -> None:
    """Sin herencia y con control total solo para el usuario actual."""
    r = subprocess.run(['icacls', str(ruta), '/inheritance:r', '/grant:r', f'{usuario_windows()}:(F)'],
                       capture_output=True, text=True, errors='replace')
    if r.returncode != 0:
        raise RuntimeError(f'icacls no pudo fijar los permisos: {" ".join((r.stdout + r.stderr).split())[:300]}')
    for ace in permisos(ruta):
        if ace.lower() != f'{usuario_windows()}:(F)'.lower():
            subprocess.run(['icacls', str(ruta), '/remove:g', ace.split(':(')[0]], capture_output=True)


def permisos(ruta: Path) -> list:
    """Las entradas de la lista de control de acceso (["DOMINIO\\usuario:(F)", ...])."""
    r = subprocess.run(['icacls', str(ruta)], capture_output=True, text=True, errors='replace')
    if r.returncode != 0:
        raise RuntimeError('icacls no pudo leer los permisos.')
    entradas = []
    for i, linea in enumerate(r.stdout.splitlines()):
        linea = linea.strip()
        if not linea or linea.startswith(('Se procesaron', 'Successfully', 'Procesados')):
            continue
        if i == 0:
            linea = linea[len(str(ruta)):].strip()
        if ':(' in linea:
            entradas.append(linea)
    return entradas


def revisar_permisos(ruta: Path) -> list:
    """Problemas de permisos de pgpass.conf ([] si solo el usuario tiene acceso)."""
    if not ruta.is_file():
        return [f'no existe {ruta}']
    entradas = permisos(ruta)
    propias = [e for e in entradas if e.lower().startswith(usuario_windows().lower() + ':')]
    ajenas = [e for e in entradas if e not in propias]
    problemas = [f'otra cuenta tiene acceso: {e}' for e in ajenas]
    if not propias:
        problemas.append(f'{usuario_windows()} no tiene acceso')
    if any('(I)' in e for e in entradas):
        problemas.append('hereda permisos de la carpeta')
    return problemas


def escribir_pgpass(ruta: Path, host: str, puerto: str, clave: str) -> list:
    """Escribe (o reemplaza) la línea de p8_respaldo, conserva las demás y fija
    los permisos. Devuelve avisos (sin la clave)."""
    if not clave or any(c in clave for c in '\r\n'):
        raise ValueError('Clave vacía o con saltos de línea.')
    avisos = []
    ruta.parent.mkdir(parents=True, exist_ok=True)
    otras = []
    if ruta.is_file():
        for linea in ruta.read_text(encoding='utf-8').splitlines():
            campos = re.split(r'(?<!\\):', linea)
            if len(campos) >= 4 and campos[3] == ROL_RESPALDO:
                continue
            if linea.strip():
                otras.append(linea)
    if otras:
        avisos.append(f'{ruta.name} ya tenía {len(otras)} líneas de otros roles: se conservan (D12 pide solo '
                      f'{ROL_RESPALDO}; revíselas).')
    tmp = ruta.with_name(ruta.name + '.tmp')
    tmp.write_text('\n'.join(otras + [linea_pgpass(host, puerto, clave)]) + '\n', encoding='utf-8')
    fijar_permisos(tmp)
    os.replace(tmp, ruta)
    fijar_permisos(ruta)
    return avisos


# ---------------------------------------------------------------------------
def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Respaldo de las bases PostgreSQL de p8.')
    sub = p.add_subparsers(dest='orden', required=True)
    sub.add_parser('respaldar')
    r = sub.add_parser('restaurar')
    r.add_argument('--base', choices=BASES)
    sub.add_parser('pgpass')
    sub.add_parser('permisos')
    a = p.parse_args(argv)
    conf = configuracion()
    if a.orden == 'respaldar':
        return respaldar(conf)
    if a.orden == 'restaurar':
        return restaurar(conf, a.base)
    ruta = archivo_pgpass()
    if a.orden == 'pgpass':
        clave = os.environ.pop('P8_CLAVE_RESPALDO', '')
        for aviso in escribir_pgpass(ruta, conf['host'], conf['puerto'], clave):
            print('AVISO:', aviso)
        print(f'Escrito: {ruta} (línea de {ROL_RESPALDO}; la clave no se muestra)')
    problemas = revisar_permisos(ruta)
    print(f'Permisos de {ruta}:')
    for entrada in (permisos(ruta) if ruta.is_file() else []):
        print('  ' + entrada)
    print('OK: solo el usuario actual tiene acceso, sin herencia.' if not problemas
          else 'PROBLEMAS: ' + '; '.join(problemas))
    return 1 if problemas else 0


if __name__ == '__main__':
    sys.exit(main())
