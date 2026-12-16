# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/management/commands/verificar_archivo_pruebas.py
# (N53, Fase 2, D6 y D7)
# -----------------------------------------------------------------------------
# Verifica el archivo de las pruebas con usuarios (p8_pruebas_usuarios_2026_12,
# la conexión por defecto) contra su origen SQLite (db.piloto.corrida1.sqlite3,
# abierto en solo lectura). Solo LEE las dos bases.
#   python manage.py verificar_archivo_pruebas --origen db.piloto.corrida1.sqlite3
#   --csv          carpeta del CSV de encuestas (por defecto ..\respaldos\pruebas_usuarios)
#   --reporte      carpeta del reporte (por defecto ..\respaldos\migracion_postgres)
#   --probar-lectura  además entra con p8_lectura (clave en P8_CLAVE_LECTURA) y
#                  comprueba que lee y que no puede escribir ni crear tablas.
# Qué comprueba:
#   1. D6: conversaciones, mensajes, solicitudes y encuestas en la ventana de
#      las pruebas (10-dic 05:00 a 13-dic 05:00 UTC, la de resultados/cap3) y
#      en total, en las dos bases, contra las cifras esperadas (ventana
#      49/1308/27/22; total 53/1384/29/22, las del inventario de la Fase 0).
#   2. D7: exporta el CSV de encuestas desde PostgreSQL (mismo código que el
#      panel: apps/chatbot/encuestas.escribir_csv) y lo compara byte a byte
#      con el que sale del SQLite. Solo se guarda el de PostgreSQL.
# El reporte tiene solo cifras y hashes. Termina con error si algo no coincide.
# Lo corre operacion\postgres\cargar_archivo_pruebas.ps1 al final de la carga.
# =============================================================================
import hashlib
import io
import json
import os
import tempfile
from datetime import datetime, timezone as tz
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from apps.chatbot import encuestas
from apps.chatbot.models import ChatMessage, ChatSession, EncuestaSatisfaccion
from apps.core import migracion_sqlite as ms
from apps.portal.models import ProjectInquiry

BASE_ARCHIVO = 'p8_pruebas_usuarios_2026_12'
VENTANA = (datetime(2026, 12, 10, 5, 0, tzinfo=tz.utc), datetime(2026, 12, 13, 5, 0, tzinfo=tz.utc))
# (cifra, modelo, campo de fecha, esperado en la ventana, esperado en total; None = sin cifra fija,
# solo se exige que SQLite y PostgreSQL coincidan)
CIFRAS = (
    ('conversaciones', ChatSession, 'created_at', 49, 53),
    ('mensajes', ChatMessage, 'timestamp', 1308, 1384),
    ('solicitudes', ProjectInquiry, 'fecha_creacion', 27, 29),
    ('encuestas', EncuestaSatisfaccion, 'fecha', 22, 22),
)


def contar(alias: str) -> dict:
    salida = {}
    for nombre, modelo, campo, _v, _t in CIFRAS:
        qs = modelo._base_manager.using(alias)
        salida[nombre] = {'ventana': qs.filter(**{f'{campo}__gte': VENTANA[0], f'{campo}__lt': VENTANA[1]}).count(),
                          'total': qs.count()}
    return salida


def csv_encuestas(alias: str) -> bytes:
    """El CSV del panel (sin el dominio en el enlace) de todas las encuestas de `alias`."""
    from django.urls import reverse
    texto = io.StringIO(newline='')
    qs = EncuestaSatisfaccion._base_manager.using(alias).order_by('fecha', 'pk')
    encuestas.escribir_csv(texto, qs, lambda sesion_id: reverse('admin_panel:conversacion_detalle', args=[sesion_id]))
    return texto.getvalue().encode('utf-8')


def probar_lectura(clave: str) -> list:
    """Entra con p8_lectura: debe leer y no poder escribir ni crear tablas."""
    import psycopg
    conf = connection.settings_dict
    resultados = []
    with psycopg.connect(host=conf['HOST'], port=conf['PORT'], dbname=conf['NAME'], user='p8_lectura',
                         password=clave, connect_timeout=5, application_name='p8_verificacion') as c:
        with c.cursor() as cur:
            cur.execute('SELECT count(*) FROM chatbot_encuestasatisfaccion')
            resultados.append(('lee las encuestas', cur.fetchone()[0] >= 0))
        for prueba, sql in (('no puede insertar', 'INSERT INTO chatbot_chatsession (session_id) VALUES (NULL)'),
                            ('no puede modificar', 'UPDATE chatbot_encuestasatisfaccion SET calificacion = 1'),
                            ('no puede borrar', 'DELETE FROM chatbot_chatmessage'),
                            ('no puede crear tablas', 'CREATE TABLE n53_prueba (x int)')):
            try:
                with c.transaction(), c.cursor() as cur:
                    cur.execute(sql)
                    raise psycopg.errors.Error('se ejecutó')
            except psycopg.errors.InsufficientPrivilege:
                resultados.append((prueba, True))
            except psycopg.errors.Error:
                resultados.append((prueba, False))
            c.rollback()
    return resultados


class Command(BaseCommand):
    help = 'Verifica el archivo de las pruebas con usuarios contra su origen SQLite (D6) y exporta el CSV (D7).'

    def add_arguments(self, parser):
        parser.add_argument('--origen', required=True, help='Archivo .sqlite3 de origen (solo lectura).')
        parser.add_argument('--csv', default='', help='Carpeta del CSV de encuestas.')
        parser.add_argument('--reporte', default='', help='Carpeta del reporte.')
        parser.add_argument('--probar-lectura', action='store_true', help='Probar el rol p8_lectura.')

    def handle(self, *args, **o):
        if connection.vendor != 'postgresql' or connection.settings_dict['NAME'] != BASE_ARCHIVO:
            raise CommandError(f'La conexión por defecto debe ser PostgreSQL, base {BASE_ARCHIVO}.')
        origen = Path(o['origen'])
        if not origen.is_absolute():
            origen = Path(settings.BASE_DIR) / origen
        padre = Path(settings.BASE_DIR).parent / 'respaldos'
        carpeta_csv = Path(o['csv'] or padre / 'pruebas_usuarios')
        carpeta_rep = Path(o['reporte'] or padre / 'migracion_postgres')
        sha_antes = ms.sha256_archivo(origen)
        problemas, filas = [], []

        with tempfile.TemporaryDirectory(prefix='n53_') as tmp:
            lectura, inmutable, _ = ms.igualar_esquema(origen, Path(tmp), lambda m: self.stdout.write(m))
            try:
                ms.registrar_origen(ms.uri_solo_lectura(lectura, inmutable))
                en_sqlite, en_pg = contar(ms.ALIAS_ORIGEN), contar('default')
                csv_sqlite = csv_encuestas(ms.ALIAS_ORIGEN)
            finally:
                ms.quitar_alias(ms.ALIAS_ORIGEN)
        csv_pg = csv_encuestas('default')

        self.stdout.write('Cifras (ventana 10-dic 05:00 a 13-dic 05:00 UTC | total):')
        for nombre, _m, _c, esp_v, esp_t in CIFRAS:
            s, p = en_sqlite[nombre], en_pg[nombre]
            ok = s == p and (esp_v is None or s['ventana'] == esp_v) and (esp_t is None or s['total'] == esp_t)
            if not ok:
                problemas.append(nombre)
            filas.append({'cifra': nombre, 'sqlite': s, 'postgres': p, 'esperado_ventana': esp_v,
                          'esperado_total': esp_t, 'coincide': ok})
            esperado = f"{'-' if esp_v is None else esp_v} | {'-' if esp_t is None else esp_t}"
            self.stdout.write(f"  {nombre:<15} SQLite {s['ventana']:>5} | {s['total']:<5}  PostgreSQL {p['ventana']:>5} "
                              f"| {p['total']:<5}  esperado {esperado}  {'OK' if ok else 'NO COINCIDE'}")

        carpeta_csv.mkdir(parents=True, exist_ok=True)
        sello = datetime.now().strftime('%Y%m%d-%H%M%S')
        ruta_csv = carpeta_csv / f'encuestas_{BASE_ARCHIVO}_{sello}.csv'
        ruta_csv.write_bytes(csv_pg)
        filas_csv = csv_pg.decode('utf-8-sig').count('\n') - 1
        csv_igual = csv_pg == csv_sqlite
        if not csv_igual:
            problemas.append('csv')
        self.stdout.write(f"CSV de encuestas: {filas_csv} filas; PostgreSQL y SQLite "
                          f"{'idénticos byte a byte' if csv_igual else 'DIFERENTES'}.")
        self.stdout.write(f'  {ruta_csv}')

        lectura_ok = None
        if o['probar_lectura']:
            clave = os.environ.get('P8_CLAVE_LECTURA', '')
            if not clave:
                raise CommandError('Falta P8_CLAVE_LECTURA para probar el rol p8_lectura.')
            lectura_ok = probar_lectura(clave)
            self.stdout.write('Rol p8_lectura:')
            for prueba, ok in lectura_ok:
                self.stdout.write(f"  {prueba:<22} {'OK' if ok else 'FALLA'}")
                if not ok:
                    problemas.append(f'p8_lectura: {prueba}')

        sha_despues = ms.sha256_archivo(origen)
        if sha_despues != sha_antes:
            problemas.append('el origen cambió')
        reporte = {
            'base': BASE_ARCHIVO, 'origen': origen.name, 'sha256_origen_antes': sha_antes,
            'sha256_origen_despues': sha_despues, 'ventana_utc': [v.isoformat() for v in VENTANA], 'cifras': filas,
            'csv': {'archivo': ruta_csv.name, 'filas': filas_csv, 'sha256_postgres': hashlib.sha256(csv_pg).hexdigest(),
                    'sha256_sqlite': hashlib.sha256(csv_sqlite).hexdigest(), 'identicos': csv_igual},
            'rol_lectura': [{'prueba': p, 'ok': ok} for p, ok in lectura_ok] if lectura_ok is not None else None,
            'problemas': problemas,
        }
        carpeta_rep.mkdir(parents=True, exist_ok=True)
        ruta_rep = carpeta_rep / f"verificacion_{BASE_ARCHIVO}_{sello}{'_FALLO' if problemas else ''}.json"
        ruta_rep.write_text(json.dumps(reporte, ensure_ascii=False, indent=1), encoding='utf-8')
        self.stdout.write(f'SHA-256 del origen sin cambios: {sha_despues == sha_antes}')
        self.stdout.write(f'Reporte: {ruta_rep}')
        if problemas:
            raise CommandError('La verificación del archivo encontró diferencias: ' + ', '.join(problemas))
        self.stdout.write(self.style.SUCCESS('Archivo de las pruebas con usuarios verificado.'))
