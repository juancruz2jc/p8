# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/evidencia_piloto.py  (N56)
# -----------------------------------------------------------------------------
# Lógica del comando `evidencia_piloto` (apps/core/management/commands/):
#   1) LIMPIEZA: borra de la base de destino solo los ids aprobados (archivo
#      JSON con "borrar" y "demo"), con sus dependientes (mensajes, eventos,
#      encuestas, alertas, partidas del APU). Antes exporta todo lo que se
#      borra a JSON (con datos; va a ..\respaldos\n56, fuera del repo) y
#      comprime los PDF de las cotizaciones en ..\respaldos\media_pruebas_*.zip;
#      los dos se verifican antes de borrar. Los PDF salen de media/ solo
#      después del commit.
#   2) DEMO: marca origen=demo en las conversaciones, solicitudes y citas
#      listadas en "demo" (solo cambia `origen`).
#   3) IMPORTACIÓN: copia cruda (INSERT ... jsonb_populate_record, sin
#      señales ni auto_now) de la ventana de la base de origen: conversaciones,
#      mensajes, solicitudes, encuestas, citas (canceladas, notas con
#      «Prueba piloto»), eventos y cambios de solicitud, alertas y sus eventos.
#      Claves nuevas con remapeo de FK (usuarios por nombre de usuario),
#      origen=piloto e id_origen en conversación, solicitud y cita. Al final
#      ajusta las secuencias.
#   4) VERIFICACIÓN dentro de la transacción: conteos de la ventana
#      (--esperado), SHA-256 del texto de los mensajes por conversación
#      (origen contra destino), restricciones de FK (SET CONSTRAINTS ALL
#      IMMEDIATE) y huella de todo lo que no está en la lista (filas que se
#      quedan y tablas que no se tocan). Cualquier diferencia: rollback.
# --simular hace todas las comprobaciones en una transacción de SOLO LECTURA
# y muestra lo que haría; no escribe en la base ni en disco.
# La base de origen se lee con su propia conexión de solo lectura
# (default_transaction_read_only=on; rol p8_respaldo por pgpass).
# Solo PostgreSQL. Pruebas: tests/diagnostico/test_evidencia_piloto.py
# Paso a paso en producción: docs/despliegue_checklist.md («Evidencia del piloto»).
# =============================================================================
import hashlib
import json
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import connections, transaction

from apps.core.origen import Origen

SES = 'chatbot_chatsession'
MSG = 'chatbot_chatmessage'
INQ = 'portal_projectinquiry'
CITA = 'agenda_appointment'
ENC = 'chatbot_encuestasatisfaccion'
EV = 'requests_mgmt_eventosolicitud'
CAMB = 'requests_mgmt_cambiosolicitud'
ALE = 'chatbot_alertaconversacion'
EVA = 'chatbot_eventoalerta'
APU = 'apu_apu'
APU_HIJOS = ('apu_apuitem', 'apu_apumedicion', 'apu_apucostparameter')
COT = 'quotations_quotation'
USUARIOS = 'auth_user'

CON_ORIGEN = (SES, INQ, CITA)
# Orden de inserción (padres primero) y de borrado (hijos primero).
ORDEN_IMPORTACION = (SES, MSG, INQ, ENC, CITA, EV, CAMB, ALE, EVA)
ORDEN_BORRADO = (EVA, ALE, ENC, EV, CAMB, COT, *APU_HIJOS, APU, CITA, INQ, MSG, SES)
TABLAS_TOCADAS = tuple(dict.fromkeys(ORDEN_BORRADO + ORDEN_IMPORTACION))

CLAVES_LISTA = {'conversaciones': SES, 'solicitudes': INQ, 'citas': CITA, 'apu': APU, 'cotizaciones': COT}
CLAVES_DEMO = {'conversaciones': SES, 'solicitudes': INQ, 'citas': CITA}
NOTA_PILOTO = 'Prueba piloto'
NOMBRES = {SES: 'conversaciones', MSG: 'mensajes', INQ: 'solicitudes', ENC: 'encuestas', CITA: 'citas',
           EV: 'eventos de solicitud', CAMB: 'cambios de solicitud', ALE: 'alertas', EVA: 'eventos de alerta',
           APU: 'APU', COT: 'cotizaciones', 'apu_apuitem': 'partidas de APU',
           'apu_apumedicion': 'mediciones de APU', 'apu_apucostparameter': 'parámetros de APU'}


class ErrorEvidencia(Exception):
    """Algo no cuadra: no se escribe nada (o se deshace la transacción)."""


class _FinSimulacion(Exception):
    """Cierra la transacción de solo lectura de --simular deshaciéndola."""


# ---------------------------------------------------------------------------
# Base de origen (solo lectura)
# ---------------------------------------------------------------------------
class FuentePostgres:
    """Conexión propia a la base de origen, de solo lectura y en UTC."""

    def __init__(self, base: str, usuario: str, host: str, puerto: str):
        import psycopg
        self.base = base
        self.conexion = psycopg.connect(host=host, port=puerto, user=usuario, dbname=base,
                                        options='-c default_transaction_read_only=on -c TimeZone=UTC',
                                        connect_timeout=10)
        self.conexion.read_only = True
        with self.conexion.cursor() as cur:
            cur.execute('show default_transaction_read_only')
            if cur.fetchone()[0] != 'on':
                raise ErrorEvidencia('La conexión a la base de origen no quedó en solo lectura.')

    def filas(self, sql: str, params=None) -> list:
        with self.conexion.cursor() as cur:
            cur.execute(sql, params or [])
            return [_json(r[0]) for r in cur.fetchall()]

    def cerrar(self):
        self.conexion.close()


class FuenteDjango:
    """Para las pruebas: lee con un alias de Django (puede ser el mismo destino)."""

    def __init__(self, alias: str = 'default'):
        self.base = connections[alias].settings_dict['NAME']
        self.alias = alias

    def filas(self, sql: str, params=None) -> list:
        with connections[self.alias].cursor() as cur:
            cur.execute(sql, params or [])
            return [_json(r[0]) for r in cur.fetchall()]

    def cerrar(self):
        pass


def _json(valor):
    return json.loads(valor) if isinstance(valor, (str, bytes)) else valor


# ---------------------------------------------------------------------------
# Parámetros y resultado
# ---------------------------------------------------------------------------
@dataclass
class Parametros:
    desde: date
    hasta: date
    lista: dict
    aplicar: bool
    respaldos: Path
    esperado: tuple | None = None   # (conversaciones, mensajes, solicitudes, encuestas)
    zona: str = 'America/Bogota'
    alias: str = 'default'
    marca: str = field(default_factory=lambda: datetime.now().strftime('%Y%m%d-%H%M%S'))


@dataclass
class Resultado:
    lineas: list = field(default_factory=list)
    borrado: dict = field(default_factory=dict)        # tabla -> [ids]
    demo: dict = field(default_factory=dict)           # tabla -> [ids]
    importado: dict = field(default_factory=dict)      # tabla -> n
    ventana: dict = field(default_factory=dict)
    pdf: list = field(default_factory=list)
    pdf_faltantes: list = field(default_factory=list)
    archivos: dict = field(default_factory=dict)
    correspondencia: dict = field(default_factory=dict)
    verificaciones: list = field(default_factory=list)

    def decir(self, texto: str):
        self.lineas.append(texto)


def leer_lista(ruta: Path) -> dict:
    try:
        datos = json.loads(Path(ruta).read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise ErrorEvidencia(f'No se pudo leer la lista de ids {ruta}: {exc}')
    lista = {'borrar': {}, 'demo': {}}
    for seccion, claves in (('borrar', CLAVES_LISTA), ('demo', CLAVES_DEMO)):
        bloque = datos.get(seccion) or {}
        extra = set(bloque) - set(claves)
        if extra:
            raise ErrorEvidencia(f'Claves desconocidas en "{seccion}": {sorted(extra)}')
        for clave, tabla in claves.items():
            ids = bloque.get(clave) or []
            if not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
                raise ErrorEvidencia(f'"{seccion}.{clave}" debe ser una lista de enteros.')
            lista[seccion][tabla] = sorted(set(ids))
    return lista


def rangos(ids) -> str:
    ids = sorted(ids)
    if not ids:
        return '—'
    partes, ini, ant = [], ids[0], ids[0]
    for i in ids[1:] + [None]:
        if i is not None and i == ant + 1:
            ant = i
            continue
        partes.append(str(ini) if ini == ant else f'{ini}–{ant}')
        if i is not None:
            ini = ant = i
    return ', '.join(partes)


# ---------------------------------------------------------------------------
# Utilidades sobre el destino
# ---------------------------------------------------------------------------
def _cur(p: Parametros):
    return connections[p.alias].cursor()


def _q(p: Parametros, nombre: str) -> str:
    return connections[p.alias].ops.quote_name(nombre)


def _valores(p, sql, params=None) -> list:
    with _cur(p) as c:
        c.execute(sql, params or [])
        return [r[0] for r in c.fetchall()]


def _filas_json(p, tabla, donde='true', params=None) -> list:
    with _cur(p) as c:
        c.execute(f'SELECT to_jsonb(t) FROM {_q(p, tabla)} t WHERE {donde} ORDER BY t.id', params or [])
        return [_json(r[0]) for r in c.fetchall()]


def _ids(p, tabla, columna, valores) -> set:
    if not valores:
        return set()
    return set(_valores(p, f'SELECT id FROM {_q(p, tabla)} WHERE {_q(p, columna)} = ANY(%s)', [list(valores)]))


def _llaves_foraneas(p) -> list:
    """(tabla, columna, tabla referida) de todas las FK de una columna en public."""
    with _cur(p) as c:
        c.execute("""
            SELECT cl.relname, a.attname, rf.relname
              FROM pg_constraint k
              JOIN pg_class cl ON cl.oid = k.conrelid
              JOIN pg_class rf ON rf.oid = k.confrelid
              JOIN pg_namespace n ON n.oid = cl.relnamespace
              JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = k.conkey[1]
             WHERE k.contype = 'f' AND n.nspname = 'public' AND array_length(k.conkey, 1) = 1""")
        return c.fetchall()


def _tablas(p) -> list:
    return _valores(p, "SELECT table_name FROM information_schema.tables "
                       "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY 1")


def _columnas(p, tabla) -> list:
    return _valores(p, "SELECT column_name FROM information_schema.columns "
                       "WHERE table_schema = 'public' AND table_name = %s ORDER BY ordinal_position", [tabla])


def _huella_tabla(p, tabla, excluir=(), sin_origen=()) -> tuple:
    """(filas, md5) de la tabla sin los ids de `excluir`; en los ids de
    `sin_origen` no cuenta la columna origen (las que se marcan como demo)."""
    with _cur(p) as c:
        if tabla in TABLAS_TOCADAS:
            c.execute(f"""
                SELECT count(*), md5(coalesce(string_agg(h, '' ORDER BY h), ''))
                  FROM (SELECT md5(CASE WHEN t.id = ANY(%s) THEN (to_jsonb(t) - 'origen')::text
                                        ELSE to_jsonb(t)::text END) h
                          FROM {_q(p, tabla)} t WHERE NOT (t.id = ANY(%s))) x""",
                      [list(sin_origen), list(excluir)])
        else:
            c.execute(f"""SELECT count(*), md5(coalesce(string_agg(h, '' ORDER BY h), ''))
                            FROM (SELECT md5(to_jsonb(t)::text) h FROM {_q(p, tabla)} t) x""")
        n, h = c.fetchone()
        return int(n), h


def _huella(p, tablas, excluir: dict, sin_origen: dict) -> dict:
    return {t: _huella_tabla(p, t, excluir.get(t, ()), sin_origen.get(t, ())) for t in tablas}


# ---------------------------------------------------------------------------
# 1) Qué se borra
# ---------------------------------------------------------------------------
def calcular_borrado(p: Parametros, r: Resultado) -> dict:
    borrar = p.lista['borrar']
    demo = p.lista['demo']
    for tabla in set(borrar) | set(demo):
        pedidos = set(borrar.get(tabla, [])) | set(demo.get(tabla, []))
        existentes = set(_valores(p, f'SELECT id FROM {_q(p, tabla)} WHERE id = ANY(%s)', [sorted(pedidos)]))
        faltan = pedidos - existentes
        if faltan:
            raise ErrorEvidencia(f'{NOMBRES[tabla]}: {len(faltan)} ids de la lista no existen en la base '
                                 f'({rangos(faltan)}).')
        cruce = set(borrar.get(tabla, [])) & set(demo.get(tabla, []))
        if cruce:
            raise ErrorEvidencia(f'{NOMBRES[tabla]}: ids en "borrar" y en "demo" a la vez ({rangos(cruce)}).')

    ses, inq, cita = set(borrar[SES]), set(borrar[INQ]), set(borrar[CITA])
    apu, cot = set(borrar[APU]), set(borrar[COT])
    # Lo que depende de un registro que se borra y es "de primer nivel" tiene
    # que estar en la lista: el comando no decide borrarlo por su cuenta.
    for hijo, col, padres, lista_hijo in ((INQ, 'session_id', ses, inq), (CITA, 'proyecto_inquiry_id', inq, cita),
                                          (APU, 'proyecto_inquiry_id', inq, apu), (COT, 'apu_id', apu, cot)):
        sueltos = _ids(p, hijo, col, padres) - lista_hijo
        if sueltos:
            raise ErrorEvidencia(f'{NOMBRES[hijo]} {rangos(sueltos)} dependen de registros que se borran, '
                                 'pero no están en la lista. Agréguelos o quite a sus padres.')
    plan = {SES: ses, INQ: inq, CITA: cita, APU: apu, COT: cot}
    plan[MSG] = _ids(p, MSG, 'session_id', ses)
    plan[ENC] = _ids(p, ENC, 'sesion_id', ses) | _ids(p, ENC, 'solicitud_id', inq)
    plan[EV] = _ids(p, EV, 'solicitud_id', inq)
    plan[CAMB] = _ids(p, CAMB, 'solicitud_id', inq)
    plan[ALE] = _ids(p, ALE, 'sesion_id', ses)
    plan[EVA] = _ids(p, EVA, 'alerta_id', plan[ALE])
    for hija in APU_HIJOS:
        plan[hija] = _ids(p, hija, 'apu_id', apu)

    # Ninguna otra fila de la base puede quedar apuntando a algo que se borra.
    for tabla, col, ref in _llaves_foraneas(p):
        if ref in plan and plan[ref]:
            quedan = _ids(p, tabla, col, plan[ref]) - plan.get(tabla, set())
            if quedan:
                raise ErrorEvidencia(f'{tabla}.{col}: {len(quedan)} filas fuera de la lista apuntan a '
                                     f'{NOMBRES.get(ref, ref)} que se borran ({rangos(quedan)}).')
    r.borrado = {t: sorted(ids) for t, ids in plan.items()}
    r.demo = {t: list(ids) for t, ids in demo.items()}
    return plan


def archivos_pdf(p: Parametros, cotizaciones) -> list:
    if not cotizaciones:
        return []
    return [v for v in _valores(p, f'SELECT pdf_file FROM {_q(p, COT)} WHERE id = ANY(%s) ORDER BY id',
                                [sorted(cotizaciones)]) if v]


# ---------------------------------------------------------------------------
# 2) Respaldos (solo con --aplicar): JSON de lo que se borra y zip de los PDF
# ---------------------------------------------------------------------------
def _canon(filas) -> str:
    return hashlib.sha256(json.dumps(filas, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


def exportar_borrado(p: Parametros, plan: dict, base: str) -> Path:
    datos = {t: _filas_json(p, t, 't.id = ANY(%s)', [sorted(ids)]) for t, ids in plan.items() if ids}
    ruta = p.respaldos / f'eliminados_{base}_{p.marca}.json'
    ruta.parent.mkdir(parents=True, exist_ok=True)
    if ruta.exists():
        raise ErrorEvidencia(f'Ya existe {ruta}: no se sobrescribe.')
    ruta.write_text(json.dumps({'base': base, 'generado': p.marca, 'tablas': datos}, ensure_ascii=False,
                               default=str), encoding='utf-8')
    leido = json.loads(ruta.read_text(encoding='utf-8'))['tablas']
    for t, filas in datos.items():
        if sorted(f['id'] for f in leido.get(t, [])) != sorted(plan[t]) or _canon(leido[t]) != _canon(filas):
            raise ErrorEvidencia(f'El respaldo JSON no coincide en {t}.')
    if set(leido) != set(datos):
        raise ErrorEvidencia('El respaldo JSON tiene tablas de más o de menos.')
    return ruta


def _sha256_archivo(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, 'rb') as f:
        for bloque in iter(lambda: f.read(1 << 20), b''):
            h.update(bloque)
    return h.hexdigest()


def comprimir_pdf(p: Parametros, nombres: list, r: Resultado) -> Path | None:
    raiz = Path(settings.MEDIA_ROOT)
    presentes = [n for n in nombres if (raiz / n).is_file()]
    r.pdf_faltantes = [n for n in nombres if n not in presentes]
    if not presentes:
        return None
    ruta = p.respaldos.parent / f'media_pruebas_{p.marca}.zip'
    if ruta.exists():
        raise ErrorEvidencia(f'Ya existe {ruta}: no se sobrescribe.')
    ruta.parent.mkdir(parents=True, exist_ok=True)
    esperados = {n: _sha256_archivo(raiz / n) for n in presentes}
    with zipfile.ZipFile(ruta, 'x', compression=zipfile.ZIP_DEFLATED) as z:
        for n in presentes:
            z.write(raiz / n, arcname=n)
    with zipfile.ZipFile(ruta) as z:
        if z.testzip() is not None or sorted(z.namelist()) != sorted(presentes):
            raise ErrorEvidencia(f'El zip {ruta} no pasó la verificación.')
        for n in presentes:
            if hashlib.sha256(z.read(n)).hexdigest() != esperados[n]:
                raise ErrorEvidencia(f'El zip {ruta} no coincide con {n}.')
    return ruta


# ---------------------------------------------------------------------------
# 3) Lo que se importa (base de origen)
# ---------------------------------------------------------------------------
def leer_ventana(fuente, p: Parametros) -> dict:
    zona = ZoneInfo(p.zona)
    ini = datetime.combine(p.desde, time.min, tzinfo=zona)
    fin = datetime.combine(p.hasta + timedelta(days=1), time.min, tzinfo=zona)
    rango = [ini, fin]
    sel = 'SELECT to_jsonb(t) FROM {} t WHERE {} ORDER BY t.id'
    datos = {SES: fuente.filas(sel.format(SES, 't.created_at >= %s AND t.created_at < %s'), rango)}
    ses = [f['id'] for f in datos[SES]]
    datos[MSG] = fuente.filas(sel.format(MSG, 't.session_id = ANY(%s)'), [ses])
    datos[INQ] = fuente.filas(sel.format(INQ, 't.fecha_creacion >= %s AND t.fecha_creacion < %s'), rango)
    inq = [f['id'] for f in datos[INQ]]
    datos[ENC] = fuente.filas(sel.format(ENC, 't.fecha >= %s AND t.fecha < %s'), rango)
    datos[CITA] = fuente.filas(sel.format(CITA, 't.proyecto_inquiry_id = ANY(%s)'), [inq])
    datos[EV] = fuente.filas(sel.format(EV, 't.solicitud_id = ANY(%s)'), [inq])
    datos[CAMB] = fuente.filas(sel.format(CAMB, 't.solicitud_id = ANY(%s)'), [inq])
    datos[ALE] = fuente.filas(sel.format(ALE, 't.sesion_id = ANY(%s)'), [ses])
    datos[EVA] = fuente.filas(sel.format(EVA, 't.alerta_id = ANY(%s)'), [[f['id'] for f in datos[ALE]]])
    # Lo que se importa no puede depender de algo que queda fuera de la ventana.
    ses_set, inq_set = set(ses), set(inq)
    for f in datos[INQ]:
        if f.get('session_id') is not None and f['session_id'] not in ses_set:
            raise ErrorEvidencia(f'La solicitud {f["id"]} es de la ventana, pero su conversación no.')
    for f in datos[ENC]:
        if f['sesion_id'] not in ses_set or (f.get('solicitud_id') is not None and f['solicitud_id'] not in inq_set):
            raise ErrorEvidencia(f'La encuesta {f["id"]} es de la ventana, pero su conversación o solicitud no.')
    datos[USUARIOS] = fuente.filas('SELECT jsonb_build_object(\'id\', id, \'username\', username) '
                                   'FROM auth_user ORDER BY id')
    # Avisos: filas del origen que apuntan a lo importado y que no se importan.
    datos['_no_importa'] = {
        'apu (de solicitudes importadas)': len(fuente.filas(sel.format(APU, 't.proyecto_inquiry_id = ANY(%s)'), [inq])),
    }
    return datos


def huella_mensajes(mensajes) -> dict:
    """SHA-256 por conversación del texto de sus mensajes, en orden (hora, id):
    rol, contenido, contenido mostrado y hora (UTC)."""
    por_sesion = {}
    for m in sorted(mensajes, key=lambda m: (_utc(m['timestamp']), m['id'])):
        por_sesion.setdefault(m['session_id'], []).append(
            [m['role'], m['content'], m.get('display_content'), _utc(m['timestamp']).isoformat()])
    return {s: hashlib.sha256(json.dumps(v, ensure_ascii=False).encode('utf-8')).hexdigest()
            for s, v in por_sesion.items()}


def _utc(valor) -> datetime:
    if isinstance(valor, datetime):
        d = valor
    else:
        d = datetime.fromisoformat(str(valor))
    return d.astimezone(dt_timezone.utc)


def importar(p: Parametros, datos: dict, r: Resultado) -> dict:
    fks = {}
    for tabla, col, ref in _llaves_foraneas(p):
        fks.setdefault(tabla, []).append((col, ref))
    usuarios_dest = {u: i for i, u in _pares(p, 'SELECT id, username FROM auth_user')}
    usuarios = {}
    for u in datos[USUARIOS]:
        if u['username'] in usuarios_dest:
            usuarios[u['id']] = usuarios_dest[u['username']]
    mapas = {t: {} for t in ORDEN_IMPORTACION}
    for tabla in ORDEN_IMPORTACION:
        columnas = set(_columnas(p, tabla)) - {'id'}
        for fila in datos[tabla]:
            nueva = dict(fila)
            viejo = nueva.pop('id')
            for col, ref in fks.get(tabla, []):
                valor = nueva.get(col)
                if valor is None:
                    continue
                if ref in mapas:
                    if valor not in mapas[ref]:
                        raise ErrorEvidencia(f'{tabla} {viejo}: {col}={valor} apunta a algo que no se importa.')
                    nueva[col] = mapas[ref][valor]
                elif ref == USUARIOS:
                    if valor not in usuarios:
                        raise ErrorEvidencia(f'{tabla} {viejo}: el usuario {valor} del origen no existe en el destino.')
                    nueva[col] = usuarios[valor]
                else:
                    raise ErrorEvidencia(f'{tabla}.{col} apunta a {ref}, que el comando no sabe remapear.')
            if tabla in CON_ORIGEN:
                nueva['origen'] = Origen.PILOTO
                nueva['id_origen'] = viejo
            if tabla == CITA:
                nueva['estado'] = 'cancelada'
                notas = (nueva.get('notas') or '').strip()
                nueva['notas'] = NOTA_PILOTO + (f'\n\n{notas}' if notas else '')
            faltan = columnas - set(nueva)
            if faltan:
                raise ErrorEvidencia(f'{tabla}: el origen no trae {sorted(faltan)} (¿esquemas distintos?).')
            cols = sorted(columnas)
            lista = ', '.join(_q(p, c) for c in cols)
            with _cur(p) as c:
                c.execute(f'INSERT INTO {_q(p, tabla)} ({lista}) SELECT {lista} '
                          f'FROM jsonb_populate_record(NULL::{_q(p, tabla)}, %s::jsonb) RETURNING id',
                          [json.dumps(nueva, ensure_ascii=False)])
                mapas[tabla][viejo] = c.fetchone()[0]
        r.importado[tabla] = len(mapas[tabla])
    for tabla in ORDEN_IMPORTACION:
        if mapas[tabla]:
            with _cur(p) as c:
                c.execute(f"SELECT setval(pg_get_serial_sequence(%s, 'id'), "
                          f"(SELECT max(id) FROM {_q(p, tabla)}))", [tabla])
    return mapas


def _pares(p, sql, params=None) -> list:
    with _cur(p) as c:
        c.execute(sql, params or [])
        return c.fetchall()


# ---------------------------------------------------------------------------
# Comprobaciones previas comunes
# ---------------------------------------------------------------------------
def comprobar_esquema(p: Parametros):
    for tabla in CON_ORIGEN:
        cols = set(_columnas(p, tabla))
        if not {'origen', 'id_origen'} <= cols:
            raise ErrorEvidencia(f'{tabla} no tiene origen/id_origen: aplique antes las migraciones '
                                 '(operacion\\postgres\\migrar_esquema.ps1).')


def comprobar_ventana(datos: dict, p: Parametros, r: Resultado):
    r.ventana = {'conversaciones': len(datos[SES]), 'mensajes': len(datos[MSG]),
                 'solicitudes': len(datos[INQ]), 'encuestas': len(datos[ENC]), 'citas': len(datos[CITA]),
                 'eventos': len(datos[EV]), 'cambios': len(datos[CAMB]), 'alertas': len(datos[ALE]),
                 'eventos_alerta': len(datos[EVA])}
    if p.esperado is not None:
        obtenido = (r.ventana['conversaciones'], r.ventana['mensajes'], r.ventana['solicitudes'],
                    r.ventana['encuestas'])
        if tuple(obtenido) != tuple(p.esperado):
            raise ErrorEvidencia('La ventana no cuadra: se esperaba {} y salió {} (conversaciones/mensajes/'
                                 'solicitudes/encuestas).'.format('/'.join(map(str, p.esperado)),
                                                                  '/'.join(map(str, obtenido))))


def comprobar_choques(p: Parametros, datos: dict):
    uuids = [f['session_id'] for f in datos[SES]]
    if uuids:
        repetidos = _valores(p, f'SELECT session_id::text FROM {_q(p, SES)} WHERE session_id = ANY(%s::uuid[])',
                             [uuids])
        if repetidos:
            raise ErrorEvidencia(f'{len(repetidos)} conversaciones del origen ya están en el destino '
                                 '(mismo session_id): ¿ya se importó?')
    ya = _valores(p, f'SELECT count(*) FROM {_q(p, SES)} WHERE origen = %s', [Origen.PILOTO])[0]
    if ya:
        raise ErrorEvidencia(f'El destino ya tiene {ya} conversaciones de piloto: no se importa dos veces.')
    usuarios_dest = set(_valores(p, 'SELECT username FROM auth_user'))
    usados = {f.get('usuario_id') for f in datos[EV] + datos[EVA]} | {f.get('creado_por_id') for f in datos[CITA]} \
        | {f.get('atendida_por_id') for f in datos[ALE]}
    usados.discard(None)
    faltan = [u['username'] for u in datos[USUARIOS] if u['id'] in usados and u['username'] not in usuarios_dest]
    if faltan:
        raise ErrorEvidencia(f'{len(faltan)} usuarios del origen no existen en el destino.')


# ---------------------------------------------------------------------------
# Verificación después de escribir (dentro de la transacción)
# ---------------------------------------------------------------------------
def verificar(p: Parametros, datos: dict, mapas: dict, plan: dict, antes: dict, r: Resultado):
    # Conteos importados
    for tabla in ORDEN_IMPORTACION:
        nuevos = list(mapas[tabla].values())
        n = _valores(p, f'SELECT count(*) FROM {_q(p, tabla)} WHERE id = ANY(%s)', [nuevos])[0] if nuevos else 0
        if n != len(datos[tabla]):
            raise ErrorEvidencia(f'{tabla}: se esperaban {len(datos[tabla])} filas importadas y hay {n}.')
    for tabla in CON_ORIGEN:
        n = _valores(p, f'SELECT count(*) FROM {_q(p, tabla)} WHERE origen = %s', [Origen.PILOTO])[0]
        if n != len(datos[tabla]):
            raise ErrorEvidencia(f'{tabla}: {n} filas con origen=piloto; se esperaban {len(datos[tabla])}.')
    r.verificaciones.append('conteos importados = conteos de la ventana')
    # SHA-256 de los mensajes por conversación
    origen = huella_mensajes(datos[MSG])
    destino = huella_mensajes(_filas_json(p, MSG, 't.session_id = ANY(%s)', [list(mapas[SES].values())]))
    inverso = {v: k for k, v in mapas[SES].items()}
    destino = {inverso[s]: h for s, h in destino.items()}
    if origen != destino:
        distintas = sorted(set(origen) ^ set(destino) | {s for s in origen if origen.get(s) != destino.get(s)})
        raise ErrorEvidencia(f'SHA-256 de mensajes distinto en {len(distintas)} conversaciones ({rangos(distintas)}).')
    r.verificaciones.append(f'SHA-256 de los mensajes igual en {len(origen)} conversaciones con mensajes')
    # Integridad referencial ya, no al commit
    with _cur(p) as c:
        c.execute('SET CONSTRAINTS ALL IMMEDIATE')
        c.execute('SET CONSTRAINTS ALL DEFERRED')
    r.verificaciones.append('llaves foráneas válidas (SET CONSTRAINTS ALL IMMEDIATE)')
    # Nada fuera de la lista cambió
    excluir = {t: set(ids) | set(mapas.get(t, {}).values()) for t, ids in plan.items()}
    for t, m in mapas.items():
        excluir.setdefault(t, set()).update(m.values())
    sin_origen = {t: set(ids) for t, ids in p.lista['demo'].items()}
    despues = _huella(p, list(antes), excluir, sin_origen)
    distintas = [t for t in antes if antes[t] != despues[t]]
    if distintas:
        raise ErrorEvidencia(f'Cambiaron filas fuera de la lista en: {", ".join(distintas)}.')
    r.verificaciones.append(f'huella igual en {len(antes)} tablas (filas fuera de la lista y tablas no tocadas)')
    # Las demo solo cambiaron de origen
    for tabla, ids in p.lista['demo'].items():
        if ids:
            n = _valores(p, f'SELECT count(*) FROM {_q(p, tabla)} WHERE id = ANY(%s) AND origen = %s',
                         [list(ids), Origen.DEMO])[0]
            if n != len(ids):
                raise ErrorEvidencia(f'{tabla}: {len(ids) - n} filas de la lista demo no quedaron en demo.')
    r.verificaciones.append('lista demo con origen=demo')


# ---------------------------------------------------------------------------
# Flujo
# ---------------------------------------------------------------------------
def ejecutar(p: Parametros, fuente) -> Resultado:
    r = Resultado()
    conexion = connections[p.alias]
    if conexion.vendor != 'postgresql':
        raise ErrorEvidencia('evidencia_piloto solo funciona con PostgreSQL.')
    base = conexion.settings_dict['NAME']
    if fuente.base == base and not isinstance(fuente, FuenteDjango):
        raise ErrorEvidencia('La base de origen y la de destino son la misma.')
    datos = leer_ventana(fuente, p)
    comprobar_ventana(datos, p, r)
    zip_creado = export = correspondencia = None
    try:
        with transaction.atomic(using=p.alias):
            if not p.aplicar:
                with _cur(p) as c:
                    c.execute('SET TRANSACTION READ ONLY')
            comprobar_esquema(p)
            comprobar_choques(p, datos)
            plan = calcular_borrado(p, r)
            r.pdf = archivos_pdf(p, plan[COT])
            if not p.aplicar:
                raiz = Path(settings.MEDIA_ROOT)
                r.pdf_faltantes = [n for n in r.pdf if not (raiz / n).is_file()]
                _resumen(r, p, base, datos, simulado=True)
                raise _FinSimulacion()
            excluir = {t: ids for t, ids in plan.items()}
            sin_origen = {t: set(ids) for t, ids in p.lista['demo'].items()}
            antes = _huella(p, _tablas(p), excluir, sin_origen)
            export = exportar_borrado(p, plan, base)
            r.archivos['eliminados'] = str(export)
            zip_creado = comprimir_pdf(p, r.pdf, r)
            if zip_creado:
                r.archivos['zip_pdf'] = str(zip_creado)
            for tabla in ORDEN_BORRADO:
                if plan.get(tabla):
                    with _cur(p) as c:
                        c.execute(f'DELETE FROM {_q(p, tabla)} WHERE id = ANY(%s)', [sorted(plan[tabla])])
                        if c.rowcount != len(plan[tabla]):
                            raise ErrorEvidencia(f'{tabla}: se borraron {c.rowcount} filas y se esperaban '
                                                 f'{len(plan[tabla])}.')
            for tabla, ids in p.lista['demo'].items():
                if ids:
                    with _cur(p) as c:
                        c.execute(f'UPDATE {_q(p, tabla)} SET origen = %s WHERE id = ANY(%s)',
                                  [Origen.DEMO, list(ids)])
            mapas = importar(p, datos, r)
            verificar(p, datos, mapas, plan, antes, r)
            r.correspondencia = {t: {str(k): v for k, v in m.items()} for t, m in mapas.items()}
            correspondencia = p.respaldos / f'correspondencia_{base}_{p.marca}.json'
            correspondencia.write_text(json.dumps({
                'base': base, 'origen': fuente.base, 'ventana': [str(p.desde), str(p.hasta)],
                'tablas': r.correspondencia}, ensure_ascii=False, indent=1), encoding='utf-8')
            r.archivos['correspondencia'] = str(correspondencia)
            transaction.on_commit(lambda: _quitar_pdf(r), using=p.alias)
    except _FinSimulacion:
        return r
    except Exception:
        # Lo que se escribió en disco para una transacción que no quedó:
        # el respaldo JSON y el zip se conservan (son copias), la
        # correspondencia no (describe algo que no existe).
        if correspondencia and correspondencia.exists():
            correspondencia.unlink()
        raise
    _resumen(r, p, base, datos, simulado=False)
    resumen = p.respaldos / f'resumen_{base}_{p.marca}.json'
    resumen.write_text(json.dumps({
        'base': base, 'origen': fuente.base, 'ventana': r.ventana,
        'borrado': {t: len(v) for t, v in r.borrado.items()},
        'ids_borrados': {t: v for t, v in r.borrado.items() if t in (SES, INQ, CITA, APU, COT)},
        'demo': {t: len(v) for t, v in r.demo.items()}, 'importado': r.importado,
        'pdf_en_zip': len(r.pdf) - len(r.pdf_faltantes), 'pdf_faltantes': len(r.pdf_faltantes),
        'archivos': r.archivos, 'verificaciones': r.verificaciones}, ensure_ascii=False, indent=1),
        encoding='utf-8')
    r.archivos['resumen'] = str(resumen)
    return r


def _quitar_pdf(r: Resultado):
    raiz = Path(settings.MEDIA_ROOT)
    for n in r.pdf:
        ruta = raiz / n
        if ruta.is_file():
            try:
                ruta.unlink()
            except OSError as exc:
                r.decir(f'AVISO: no se pudo quitar {n} de media/ ({exc}); está en el zip.')


def _resumen(r: Resultado, p: Parametros, base: str, datos: dict, simulado: bool):
    d = r.decir
    d(f'== {"SIMULACIÓN (no se escribe nada)" if simulado else "APLICADO"} en {base}')
    d(f'Ventana {p.desde} a {p.hasta} ({p.zona}): ' + ', '.join(f'{k} {v}' for k, v in r.ventana.items()))
    if datos.get('_no_importa'):
        for k, v in datos['_no_importa'].items():
            if v:
                d(f'  no se importan: {v} {k}')
    d('-- Se borran (con sus dependientes):')
    for tabla in ORDEN_BORRADO[::-1]:
        ids = r.borrado.get(tabla, [])
        if ids:
            detalle = f': {rangos(ids)}' if tabla in (SES, INQ, CITA, APU, COT) else ''
            d(f'  {NOMBRES.get(tabla, tabla)}: {len(ids)}{detalle}')
    d('-- Pasan a demo (solo cambia origen):')
    for tabla, ids in r.demo.items():
        if ids:
            d(f'  {NOMBRES[tabla]}: {len(ids)}: {rangos(ids)}')
    d(f'-- PDF de cotizaciones que se borran: {len(r.pdf)} (faltan en media/: {len(r.pdf_faltantes)})')
    if simulado:
        d(f'   irían a {p.respaldos.parent / ("media_pruebas_" + p.marca + ".zip")} y el JSON de lo borrado a '
          f'{p.respaldos / ("eliminados_" + base + "_" + p.marca + ".json")}')
        d('-- Se importarían con origen=piloto (claves nuevas): ' + ', '.join(
            f'{NOMBRES[t]} {len(datos[t])}' for t in ORDEN_IMPORTACION))
        d('   citas como canceladas, con «Prueba piloto» al inicio de las notas.')
    else:
        d('-- Importado con origen=piloto: ' + ', '.join(f'{NOMBRES[t]} {n}' for t, n in r.importado.items()))
        for v in r.verificaciones:
            d(f'   OK {v}')
        for k, v in r.archivos.items():
            d(f'   {k}: {v}')
