# =============================================================================
# GUÍA DE MANTENIMIENTO — operacion/postgres/postgres_admin.py  (N53)
# -----------------------------------------------------------------------------
# Ayudante de operacion\postgres\crear_bases.ps1 (no se usa solo). Crea, de
# forma idempotente, los roles y las bases PostgreSQL de p8 con sus permisos.
# Sin Django: psycopg directo, conectado como superusuario.
#   python postgres_admin.py faltan  --bases p8_desarrollo           # roles nuevos que piden clave
#   python postgres_admin.py aplicar --bases p8_desarrollo [--seco] [--guardar-env] [--cambiar-clave rol ...]
# Claves (nunca en la línea de comandos ni en pantalla):
#   - superusuario: variable P8_PG_ADMIN_CLAVE (la pone crear_bases.ps1);
#   - roles: P8_CLAVE_<ROL> (p. ej. P8_CLAVE_P8_PROPIETARIO), o generadas si
#     el rol es de desarrollo (p8_app_dev, p8_pruebas) y se pasa
#     --guardar-env: entonces se escriben en .env (ignorado por git).
#   - al servidor llega el verificador SCRAM-SHA-256, no la clave: ni el
#     registro de PostgreSQL ni un error pueden mostrarla.
# Roles (D3) y bases: ROLES y BASES. Intercalación: ICU es-CO (D2); si el
# servidor no la tiene, se detiene sin crear nada.
# Pruebas: tests/diagnostico/test_postgres_admin.py
# Documentación: docs/migracion_postgres.md
# =============================================================================
import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path

PROYECTO = Path(__file__).resolve().parents[2]
ICU_LOCALE = 'es-CO'

# rol: (atributos, descripción)
ROLES = {
    'p8_propietario': ('LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE', 'dueño de las bases; corre migrate'),
    'p8_app_prod': ('LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE', 'aplicación en producción'),
    'p8_app_dev': ('LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE', 'aplicación en desarrollo'),
    'p8_app_piloto': ('LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE', 'aplicación en el piloto'),
    'p8_lectura': ('LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE', 'solo lectura del archivo de las pruebas con usuarios'),
    'p8_respaldo': ('LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE', 'pg_dump: solo lectura de todas las bases'),
    'p8_pruebas': ('LOGIN NOSUPERUSER CREATEDB NOCREATEROLE', 'pruebas automáticas (crea y borra test_p8)'),
}
PROPIETARIO = 'p8_propietario'
RESPALDO = 'p8_respaldo'
PRUEBAS = 'p8_pruebas'
ROLES_DESARROLLO = ('p8_app_dev', PRUEBAS)  # sus claves pueden ir a .env

# base: (rol de escritura de datos, roles de solo lectura)
BASES = {
    'p8_desarrollo': ('p8_app_dev', ()),
    'p8_piloto': ('p8_app_piloto', ()),
    'p8_produccion_ensayo': ('p8_app_prod', ()),
    'p8_produccion': ('p8_app_prod', ()),
    'p8_pruebas_usuarios_2026_12': (None, ('p8_lectura',)),
}
# Plantilla de la base de pruebas (Django crea test_p8 copiándola): ICU es-CO
# como las reales, dueña p8_pruebas, marcada como plantilla y sin datos.
PLANTILLA_PRUEBAS = 'p8_plantilla_pruebas'
MIN_CLAVE = 12


class ErrorAdmin(Exception):
    pass


# ---------------------------------------------------------------------------
# Claves
# ---------------------------------------------------------------------------
def validar_clave(clave: str) -> None:
    if len(clave) < MIN_CLAVE:
        raise ErrorAdmin(f'La clave debe tener al menos {MIN_CLAVE} caracteres.')
    if not re.fullmatch(r'[\x21-\x7e]+', clave):
        # Solo ASCII visible: así el verificador coincide con lo que calcula
        # libpq (SASLprep no cambia nada) y no hay problemas de comillas.
        raise ErrorAdmin('La clave solo puede tener letras sin tilde, números y signos (sin espacios).')


def verificador_scram(clave: str, sal: bytes = None, iteraciones: int = 4096) -> str:
    """SCRAM-SHA-256$<iter>:<sal>$<StoredKey>:<ServerKey> (RFC 5802/7677), el
    formato que PostgreSQL guarda en pg_authid."""
    validar_clave(clave)
    sal = sal or secrets.token_bytes(16)
    salada = hashlib.pbkdf2_hmac('sha256', clave.encode('utf-8'), sal, iteraciones)
    clave_cliente = hmac.new(salada, b'Client Key', hashlib.sha256).digest()
    clave_guardada = hashlib.sha256(clave_cliente).digest()
    clave_servidor = hmac.new(salada, b'Server Key', hashlib.sha256).digest()
    b64 = lambda b: base64.b64encode(b).decode('ascii')  # noqa: E731
    return f'SCRAM-SHA-256${iteraciones}:{b64(sal)}${b64(clave_guardada)}:{b64(clave_servidor)}'


def generar_clave() -> str:
    return secrets.token_urlsafe(24)


def actualizar_env(ruta: Path, valores: dict) -> None:
    """Reemplaza o agrega VARIABLE=valor en .env sin tocar las demás líneas."""
    lineas = ruta.read_text(encoding='utf-8').splitlines() if ruta.exists() else []
    pendientes = dict(valores)
    salida = []
    for linea in lineas:
        nombre = linea.split('=', 1)[0].strip() if '=' in linea and not linea.lstrip().startswith('#') else None
        if nombre in pendientes:
            salida.append(f'{nombre}={pendientes.pop(nombre)}')
        else:
            salida.append(linea)
    if pendientes:
        salida += ['', '# N53: PostgreSQL de desarrollo (escrito por operacion\\postgres\\crear_bases.ps1).',
                   '# DB_MOTOR no se define aquí: por defecto sigue sqlite.']
        salida += [f'{k}={v}' for k, v in pendientes.items()]
    ruta.write_text('\n'.join(salida) + '\n', encoding='utf-8')


def env_ignorado(ruta: Path) -> bool:
    r = subprocess.run(['git', 'check-ignore', '-q', str(ruta)], cwd=PROYECTO, capture_output=True)
    return r.returncode == 0


# ---------------------------------------------------------------------------
# Plan
# ---------------------------------------------------------------------------
def roles_de(bases) -> list:
    necesarios = [PROPIETARIO, RESPALDO, PRUEBAS]
    for b in bases:
        escritura, lectura = BASES[b]
        if escritura:
            necesarios.append(escritura)
        necesarios += list(lectura)
    vistos = []
    for r in necesarios:
        if r not in vistos:
            vistos.append(r)
    return vistos


def sql_base(base: str) -> list:
    """Pasos dentro de la base (conectado a ella como superusuario)."""
    escritura, lectura = BASES[base]
    q = lambda n: '"' + n + '"'  # noqa: E731 (nombres fijos de ROLES/BASES)
    pasos = [
        (f'{base}: nadie más se conecta', f'REVOKE ALL ON DATABASE {q(base)} FROM PUBLIC'),
        (f'{base}: sin crear objetos en public salvo el dueño', 'REVOKE CREATE ON SCHEMA public FROM PUBLIC'),
        (f'{base}: {RESPALDO} puede conectarse (lee con pg_read_all_data)',
         f'GRANT CONNECT ON DATABASE {q(base)} TO {q(RESPALDO)}'),
    ]
    if escritura:
        pasos += [
            (f'{base}: {escritura} se conecta', f'GRANT CONNECT, TEMPORARY ON DATABASE {q(base)} TO {q(escritura)}'),
            (f'{base}: {escritura} usa el esquema', f'GRANT USAGE ON SCHEMA public TO {q(escritura)}'),
            (f'{base}: {escritura} lee y escribe datos (sin cambiar el esquema)',
             f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {q(escritura)}'),
            (f'{base}: {escritura} usa las secuencias',
             f'GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO {q(escritura)}'),
            (f'{base}: lo mismo para las tablas futuras de {PROPIETARIO}',
             f'ALTER DEFAULT PRIVILEGES FOR ROLE {q(PROPIETARIO)} IN SCHEMA public '
             f'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {q(escritura)}'),
            (f'{base}: lo mismo para las secuencias futuras',
             f'ALTER DEFAULT PRIVILEGES FOR ROLE {q(PROPIETARIO)} IN SCHEMA public '
             f'GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO {q(escritura)}'),
        ]
    for rol in lectura:
        pasos += [
            (f'{base}: {rol} se conecta', f'GRANT CONNECT ON DATABASE {q(base)} TO {q(rol)}'),
            (f'{base}: {rol} usa el esquema', f'GRANT USAGE ON SCHEMA public TO {q(rol)}'),
            (f'{base}: {rol} solo lee', f'GRANT SELECT ON ALL TABLES IN SCHEMA public TO {q(rol)}'),
            (f'{base}: {rol} lee las tablas futuras',
             f'ALTER DEFAULT PRIVILEGES FOR ROLE {q(PROPIETARIO)} IN SCHEMA public GRANT SELECT ON TABLES TO {q(rol)}'),
        ]
    return pasos


# ---------------------------------------------------------------------------
# Servidor
# ---------------------------------------------------------------------------
def conectar(args, base='postgres'):
    import psycopg
    clave = os.environ.get('P8_PG_ADMIN_CLAVE', '')
    return psycopg.connect(host=args.servidor, port=args.puerto, user=args.superusuario, password=clave,
                           dbname=base, autocommit=True, connect_timeout=10, application_name='p8-crear-bases')


def estado(con) -> dict:
    roles = {r[0]: r for r in con.execute(
        "SELECT rolname, rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolpassword IS NOT NULL "
        "FROM pg_authid WHERE rolname LIKE 'p8\\_%'").fetchall()}
    bases = {r[0]: r for r in con.execute(
        "SELECT d.datname, pg_get_userbyid(d.datdba), pg_encoding_to_char(d.encoding), d.datlocprovider, "
        "d.datlocale, d.datcollate FROM pg_database d WHERE d.datname LIKE 'p8\\_%'").fetchall()}
    return {'roles': roles, 'bases': bases}


def revisar_icu(con) -> None:
    fila = con.execute("SELECT count(*) FROM pg_collation WHERE collprovider = 'i' AND "
                       "(collname = 'es-CO-x-icu' OR colllocale = 'es-CO')").fetchone()
    if not fila[0]:
        raise ErrorAdmin('El servidor no ofrece la intercalación ICU es-CO. No se creó nada: '
                         'avise antes de elegir otra (decisión D2 de docs/migracion_postgres.md).')


def comando_faltan(args) -> int:
    with conectar(args) as con:
        existentes = estado(con)['roles']
    cambiar = set(args.cambiar_clave or [])
    for rol in roles_de(args.bases):
        if (rol not in existentes or rol in cambiar) and not (args.guardar_env and rol in ROLES_DESARROLLO):
            print(rol)
    return 0


def comando_aplicar(args) -> int:
    imprimir = print
    if args.seco and not os.environ.get('P8_PG_ADMIN_CLAVE'):
        imprimir('MODO SECO sin conexión: pasos posibles (no se revisó qué existe).')
        for rol in roles_de(args.bases):
            imprimir(f'  rol {rol}: CREATE ROLE ... {ROLES[rol][0]}  ({ROLES[rol][1]})')
        for b in args.bases:
            imprimir(f'  base {b}: CREATE DATABASE OWNER {PROPIETARIO} ENCODING UTF8 '
                     f'LOCALE_PROVIDER icu ICU_LOCALE {ICU_LOCALE} TEMPLATE template0')
            for desc, _ in sql_base(b):
                imprimir(f'    {desc}')
        imprimir(f'  base {PLANTILLA_PRUEBAS}: plantilla de las pruebas (ICU {ICU_LOCALE}, dueño {PRUEBAS}, IS_TEMPLATE)')
        return 0
    env_valores = {}
    ruta_env = PROYECTO / '.env'
    if args.guardar_env and not env_ignorado(ruta_env):
        raise ErrorAdmin('.env no está ignorado por git: no se escriben claves ahí.')
    with conectar(args) as con:
        revisar_icu(con)
        actual = estado(con)
        cambiar = set(args.cambiar_clave or [])
        pasos = []  # (descripción, sql, parámetros, base o None)
        for rol in roles_de(args.bases):
            atributos = ROLES[rol][0]
            nuevo = rol not in actual['roles']
            if nuevo or rol in cambiar:
                if args.guardar_env and rol in ROLES_DESARROLLO:
                    clave = generar_clave()
                    if rol == 'p8_app_dev':
                        env_valores.update({'DB_NOMBRE': 'p8_desarrollo', 'DB_USUARIO': rol, 'DB_CLAVE': clave,
                                            'DB_HOST': args.servidor, 'DB_PUERTO': str(args.puerto)})
                    else:
                        env_valores.update({'DB_USUARIO_PRUEBAS': rol, 'DB_CLAVE_PRUEBAS': clave})
                else:
                    clave = os.environ.get('P8_CLAVE_' + rol.upper(), '')
                    if not clave and not args.seco:
                        raise ErrorAdmin(f'Falta la clave de {rol}.')
                verificador = verificador_scram(clave) if clave else 'SCRAM-SHA-256$(se calcularía)'
                verbo = 'CREATE' if nuevo else 'ALTER'
                pasos.append((f'rol {rol}: {"crear" if nuevo else "cambiar la clave"} ({ROLES[rol][1]})',
                              f'{verbo} ROLE "{rol}" {atributos} PASSWORD %s', [verificador], None))
            else:
                pasos.append((f'rol {rol}: ya existe; atributos {atributos}', f'ALTER ROLE "{rol}" {atributos}',
                              [], None))
        pasos.append((f'rol {RESPALDO}: lectura de todas las tablas (pg_read_all_data)',
                      f'GRANT pg_read_all_data TO "{RESPALDO}"', [], None))
        for b in args.bases:
            if b in actual['bases']:
                pasos.append((f'base {b}: ya existe (dueño {actual["bases"][b][1]})',
                              f'ALTER DATABASE "{b}" OWNER TO "{PROPIETARIO}"', [], None))
            else:
                pasos.append((f'base {b}: crear (UTF8, ICU {ICU_LOCALE}, dueño {PROPIETARIO})',
                              f'CREATE DATABASE "{b}" OWNER "{PROPIETARIO}" ENCODING \'UTF8\' '
                              f'LOCALE_PROVIDER icu ICU_LOCALE \'{ICU_LOCALE}\' LOCALE \'C\' TEMPLATE template0',
                              [], None))
            pasos += [(d, s, [], b) for d, s in sql_base(b)]
        if PLANTILLA_PRUEBAS not in actual['bases']:
            pasos.append((f'base {PLANTILLA_PRUEBAS}: crear la plantilla de las pruebas (ICU {ICU_LOCALE}, dueño {PRUEBAS})',
                          f'CREATE DATABASE "{PLANTILLA_PRUEBAS}" OWNER "{PRUEBAS}" ENCODING \'UTF8\' '
                          f'LOCALE_PROVIDER icu ICU_LOCALE \'{ICU_LOCALE}\' LOCALE \'C\' TEMPLATE template0 '
                          f'IS_TEMPLATE true', [], None))
        pasos.append((f'base {PLANTILLA_PRUEBAS}: solo {PRUEBAS} la usa',
                      f'REVOKE ALL ON DATABASE "{PLANTILLA_PRUEBAS}" FROM PUBLIC', [], None))
        for descripcion, sentencia, parametros, base in pasos:
            imprimir(('[seco] ' if args.seco else '') + descripcion)
            if args.seco:
                continue
            if base is None:
                if parametros:
                    # El verificador va como literal (CREATE ROLE no admite parámetros).
                    from psycopg import sql
                    con.execute(sql.SQL(sentencia.replace('%s', '{}')).format(sql.Literal(parametros[0])))
                else:
                    con.execute(sentencia)
            else:
                with conectar(args, base) as con_base:
                    con_base.execute(sentencia)
        if env_valores and not args.seco:
            actualizar_env(ruta_env, env_valores)
            imprimir(f'.env: se guardaron {", ".join(sorted(env_valores))} (las claves no se muestran).')
        imprimir('')
        imprimir(resumen(con, args.bases))
    return 0


def resumen(con, bases) -> str:
    e = estado(con)
    lineas = ['== Resumen (sin claves)', 'Roles:']
    for nombre, fila in sorted(e['roles'].items()):
        _, login, sup, cdb, crol, clave = fila
        lineas.append(f'  {nombre:<16} login={"sí" if login else "no"} superusuario={"sí" if sup else "no"} '
                      f'createdb={"sí" if cdb else "no"} createrole={"sí" if crol else "no"} '
                      f'clave={"definida" if clave else "SIN CLAVE"}')
    lineas.append('Bases:')
    for nombre, fila in sorted(e['bases'].items()):
        _, dueno, cod, prov, loc, coll = fila
        proveedor = {'i': 'icu', 'c': 'libc', 'b': 'builtin'}.get(prov, prov)
        lineas.append(f'  {nombre:<28} dueño={dueno} codificación={cod} proveedor={proveedor} locale={loc or coll}')
    lineas.append('Conexión permitida (CONNECT):')
    for b in sorted(e['bases']):
        quienes = [r for r in sorted(e['roles']) if con.execute(
            'SELECT has_database_privilege(%s, %s, %s)', [r, b, 'CONNECT']).fetchone()[0]]
        lineas.append(f'  {b:<28} {", ".join(quienes)}')
    try:
        reglas = con.execute("SELECT type, database, user_name, address, auth_method FROM pg_hba_file_rules "
                             "WHERE error IS NULL ORDER BY rule_number").fetchall()
        lineas.append('pg_hba.conf (reglas activas):')
        for tipo, base, usuario, direccion, metodo in reglas:
            lineas.append(f'  {tipo:<6} {",".join(base or []):<12} {",".join(usuario or []):<10} '
                          f'{direccion or "":<16} {metodo}')
    except Exception:  # noqa: BLE001
        pass
    return '\n'.join(lineas)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Roles y bases PostgreSQL de p8 (N53).')
    p.add_argument('orden', choices=('faltan', 'aplicar'))
    p.add_argument('--bases', nargs='+', default=['p8_desarrollo'])
    p.add_argument('--servidor', default='127.0.0.1')
    p.add_argument('--puerto', type=int, default=5432)
    p.add_argument('--superusuario', default='postgres')
    p.add_argument('--seco', action='store_true')
    p.add_argument('--guardar-env', action='store_true')
    p.add_argument('--cambiar-clave', nargs='*', default=[])
    args = p.parse_args(argv)
    desconocidas = [b for b in args.bases if b not in BASES]
    if desconocidas:
        print('Bases desconocidas: ' + ', '.join(desconocidas) + '. Válidas: ' + ', '.join(BASES), file=sys.stderr)
        return 2
    try:
        return comando_faltan(args) if args.orden == 'faltan' else comando_aplicar(args)
    except ErrorAdmin as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 (p. ej. clave del superusuario incorrecta)
        print(f'ERROR: {type(exc).__name__}: {str(exc).splitlines()[0] if str(exc) else ""}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
