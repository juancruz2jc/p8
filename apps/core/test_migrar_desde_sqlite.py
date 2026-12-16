# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/test_migrar_desde_sqlite.py  (N53)
# -----------------------------------------------------------------------------
# Pruebas de apps/core/migracion_sqlite.py y del comando migrar_desde_sqlite.
# - ReglasTests: sin base PostgreSQL (corren con cualquier motor).
# - MigracionPostgresTests: solo con DB_MOTOR=postgres. Arman, en otro
#   proceso, una base SQLite de prueba en una carpeta temporal (migrate +
#   datos inventados con tildes, ñ, emojis, JSON anidado, decimales, fechas
#   con microsegundos, IPv6, muchos a muchos, claves foráneas nulas y un hueco
#   en la numeración) y la migran a la base de pruebas.
#   También verificar_archivo_pruebas (cifras D6 y CSV D7) sobre esa misma base.
# Ningún dato real: la base de prueba se crea y se borra aquí.
# Correr: python manage.py test apps.core.test_migrar_desde_sqlite
#   (con $env:DB_MOTOR = "postgres" para las de PostgreSQL)
# =============================================================================
import datetime as dt
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.core.management import CommandError, call_command
from django.db import connection
from django.test import SimpleTestCase, TestCase

from apps.core import migracion_sqlite as ms

DATOS = r'''
import datetime as dt
from decimal import Decimal
import django
django.setup()
from django.contrib.auth.models import Group, Permission, User
from django.contrib.sessions.models import Session
from django.utils import timezone
from apps.agenda.models import Appointment
from apps.catalog.models import CatalogItem, CategoriaItem
from apps.chatbot.models import AlertaConversacion, ChatMessage, ChatSession, ConsumoNubeDia, EncuestaSatisfaccion
from apps.portal.models import ProjectInquiry

def opcion(modelo, campo):
    return modelo._meta.get_field(campo).choices[0][0]

def crear(modelo, **datos):
    nombres = {f.name for f in modelo._meta.get_fields()}
    return modelo.objects.create(**{k: v for k, v in datos.items() if k in nombres})

u = User.objects.create_user('nandu', 'x@example.com', 'clave-de-prueba-123', first_name='José Ñúñez 👷')
u.user_permissions.add(*Permission.objects.order_by('pk')[:5])
u.groups.add(Group.objects.order_by('pk').first())
s = ChatSession.objects.create(client_ip='2001:db8::1', user_agent='Prueba/1.0 «áéíóú»',
                               intake_state={'datos': {'nombre': 'María José 🏗️', 'area': 12.5,
                                                       'lista': [1, None, True], 'anidado': {'ñ': 'sí'}}})
s2 = ChatSession.objects.create(client_ip=None)
for t in ('Hola, ¿cuánto cuesta?', 'Emoji 😀👍 y tildes: acción, pingüino'):
    ChatMessage.objects.create(session=s, role='user', content=t)
ChatMessage.objects.create(session=s2, role='assistant',
                           content='Línea 1\nLínea 2\t«comillas» "dobles" \'simples\' \\ barra')
ChatMessage.objects.create(session=s, role='user', content='x' * 5000).delete()  # id 4: sqlite_sequence=4, max(id)=3
crear(EncuestaSatisfaccion, sesion=s, calificacion=10, recomendaria=opcion(EncuestaSatisfaccion, 'recomendaria'),
      momento=opcion(EncuestaSatisfaccion, 'momento'), comentario='¡Excelente! 👌')
AlertaConversacion.objects.create(sesion=s, tipo=opcion(AlertaConversacion, 'tipo'))
ConsumoNubeDia.objects.create(fecha=dt.date(2026, 12, 10), modelo='m/1')
p = crear(ProjectInquiry, cliente_nombre='Ñoño Pérez', descripcion='Enchape de baño — 3×2 m',
          area_m2=Decimal('123.45'), presupuesto_cliente=Decimal('123456789012.99'),
          latitud=Decimal('2.444814'), longitud=Decimal('-76.614739'))
crear(Appointment, titulo='Visita técnica', ubicacion='Popayán', cliente_nombre='Ñoño',
      fecha_hora=dt.datetime(2026, 12, 10, 14, 30, 15, 123456, tzinfo=dt.timezone.utc), proyecto_inquiry=p)
crear(Appointment, titulo='Sin horario', ubicacion='Timbío', cliente_nombre='Ana', fecha_hora=None)
cat = CategoriaItem.objects.create(nombre='Pintura y acabados ñ')
CatalogItem.objects.create(nombre='Estuco', unidad_medida=opcion(CatalogItem, 'unidad_medida'),
                           tipo=opcion(CatalogItem, 'tipo'), categoria=cat, precio_base=Decimal('45000.50'))
Session.objects.create(session_key='sesionprueba123', session_data='datos', expire_date=timezone.now())
print('DATOS_OK')
'''


def _correr(argumentos: list, base: Path) -> subprocess.CompletedProcess:
    entorno = {**os.environ, 'DJANGO_SETTINGS_MODULE': 'config.settings.development', 'DB_MOTOR': '',
               'DJANGO_SQLITE_PATH': str(base), 'CHATBOT_PRECARGAR': '0', 'LLM_PROVEEDOR': 'ninguno',
               'PYTHONIOENCODING': 'utf-8'}
    return subprocess.run([sys.executable, *argumentos], cwd=settings.BASE_DIR, env=entorno, capture_output=True,
                          text=True, encoding='utf-8', timeout=900)


def _sin_wal(base: Path) -> None:
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(base)) as c:
        c.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        c.execute('PRAGMA journal_mode=DELETE')


class ReglasTests(SimpleTestCase):

    def test_normalizar(self):
        from django.db import models
        dec = models.DecimalField(max_digits=10, decimal_places=2)
        self.assertEqual(ms.normalizar(Decimal('10.5'), dec), '10.50')
        self.assertEqual(ms.normalizar(None, dec), ms.NULO)
        self.assertEqual(ms.normalizar(True, models.BooleanField()), '1')
        bogota = dt.timezone(dt.timedelta(hours=-5))
        self.assertEqual(ms.normalizar(dt.datetime(2026, 12, 10, 9, 0, 0, 5, tzinfo=bogota), models.DateTimeField()),
                         '2026-12-10T14:00:00.000005+00:00')
        js = models.JSONField()
        self.assertEqual(ms.normalizar({'b': 1, 'a': 'ñ'}, js), ms.normalizar({'a': 'ñ', 'b': 1}, js))
        self.assertEqual(ms.normalizar('2001:0db8:0000::1', models.GenericIPAddressField()), '2001:db8::1')

    def test_uri_solo_lectura(self):
        with tempfile.TemporaryDirectory() as carpeta:
            base = Path(carpeta) / 'x.sqlite3'
            base.write_bytes(b'')
            self.assertTrue(ms.uri_solo_lectura(base).endswith('?mode=ro&immutable=1'))
            Path(str(base) + '-wal').write_bytes(b'datos')
            with self.assertRaises(ms.ErrorMigracion):
                ms.uri_solo_lectura(base)
            self.assertTrue(ms.uri_solo_lectura(base, inmutable=False).endswith('?mode=ro'))

    def test_nunca_escribe_en_sqlite(self):
        with tempfile.TemporaryDirectory() as carpeta:
            archivo = Path(carpeta) / 'destino.sqlite3'
            ms.registrar_alias('n53_prueba', {'ENGINE': 'django.db.backends.sqlite3', 'NAME': str(archivo)})
            try:
                with self.assertRaisesRegex(ms.ErrorMigracion, 'nunca escribe en SQLite'):
                    ms.resolver_destino('n53_prueba')
            finally:
                ms.quitar_alias('n53_prueba')
            self.assertFalse(archivo.exists())

    def test_orden_de_dependencias(self):
        modelos = ms.modelos_a_copiar()
        tablas = [m._meta.db_table for m in modelos]
        self.assertEqual(tablas[0], 'django_migrations')
        for padre, hija in (('auth_user', 'auth_user_groups'), ('django_content_type', 'auth_permission'),
                            ('chatbot_chatsession', 'chatbot_chatmessage'), ('apu_apu', 'quotations_quotation'),
                            ('catalog_catalogitem', 'catalog_pricehistory')):
            with self.subTest(padre=padre):
                self.assertLess(tablas.index(padre), tablas.index(hija))
        self.assertEqual(len(tablas), len(set(tablas)))


@unittest.skipUnless(connection.vendor == 'postgresql', 'solo con DB_MOTOR=postgres')
class MigracionPostgresTests(TestCase):

    @classmethod
    def setUpClass(cls):
        cls.carpeta = Path(tempfile.mkdtemp(prefix='n53_prueba_'))
        cls.origen = cls.carpeta / 'origen.sqlite3'
        for paso in (['manage.py', 'migrate', '--noinput'], ['-c', DATOS]):
            r = _correr(paso, cls.origen)
            assert r.returncode == 0, r.stderr[-3000:]
        _sin_wal(cls.origen)
        # Segunda base: la misma, sin la última migración de chatbot (pendiente).
        cls.atrasada = cls.carpeta / 'atrasada.sqlite3'
        shutil.copyfile(cls.origen, cls.atrasada)
        r = _correr(['manage.py', 'migrate', 'chatbot', '0014', '--noinput'], cls.atrasada)
        assert r.returncode == 0, r.stderr[-3000:]
        _sin_wal(cls.atrasada)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(cls.carpeta, ignore_errors=True)

    def _migrar(self, origen=None, **opciones):
        salida = io.StringIO()
        # El comando registra sus alias (origen SQLite y destino) solo mientras
        # corre, y Django 6 solo deja conectar en una prueba a los alias de
        # `databases`. Se permiten durante la llamada y nada más: antes y
        # después de cada prueba Django abre todos los alias de `databases`,
        # y estos ya no existen.
        cls = type(self)
        permitidos = cls.databases
        cls.databases = frozenset(permitidos | {ms.ALIAS_ORIGEN, ms.ALIAS_DESTINO})
        try:
            call_command('migrar_desde_sqlite', origen=str(origen or self.origen), destino='default',
                         reporte=str(self.carpeta / 'reportes'), semilla=7, stdout=salida, **opciones)
        finally:
            cls.databases = permitidos
        return salida.getvalue()

    def test_migra_todo_y_verifica(self):
        from django.contrib.auth.models import User
        from django.contrib.sessions.models import Session
        from apps.agenda.models import Appointment
        from apps.catalog.models import CatalogItem, PriceHistory
        from apps.chatbot.models import ChatMessage, ChatSession, EncuestaSatisfaccion
        from apps.portal.models import ProjectInquiry
        antes = ms.sha256_archivo(self.origen)
        salida = self._migrar()
        self.assertIn('todas coinciden con el origen', salida)
        self.assertEqual(ms.sha256_archivo(self.origen), antes)
        u = User.objects.get(username='nandu')
        self.assertEqual(u.first_name, 'José Ñúñez 👷')
        self.assertTrue(u.check_password('clave-de-prueba-123'))
        self.assertEqual(u.user_permissions.count(), 5)
        self.assertEqual(u.groups.count(), 1)
        s = ChatSession.objects.get(client_ip='2001:db8::1')
        self.assertEqual(s.intake_state['datos']['anidado'], {'ñ': 'sí'})
        self.assertEqual(s.intake_state['datos']['lista'], [1, None, True])
        self.assertEqual(ChatMessage.objects.count(), 3)
        self.assertTrue(ChatMessage.objects.filter(content__contains='😀👍').exists())
        self.assertTrue(ChatMessage.objects.filter(content__contains='\\ barra').exists())
        self.assertEqual(EncuestaSatisfaccion.objects.get().calificacion, 10)
        p = ProjectInquiry.objects.get()
        self.assertEqual((p.area_m2, p.presupuesto_cliente, p.longitud),
                         (Decimal('123.45'), Decimal('123456789012.99'), Decimal('-76.614739')))
        visita = Appointment.objects.get(titulo='Visita técnica')
        self.assertEqual(visita.fecha_hora, dt.datetime(2026, 12, 10, 14, 30, 15, 123456, tzinfo=dt.timezone.utc))
        self.assertEqual(visita.proyecto_inquiry_id, p.pk)
        self.assertIsNone(Appointment.objects.get(titulo='Sin horario').fecha_hora)
        self.assertEqual(CatalogItem.objects.get().precio_base, Decimal('45000.50'))
        self.assertEqual(PriceHistory.objects.count(), 1)  # el de la base; la copia no crea otro
        self.assertTrue(Session.objects.filter(session_key='sesionprueba123').exists())
        # La secuencia salta el id borrado (max(sqlite_sequence, max(id))).
        self.assertEqual(sorted(ChatMessage.objects.values_list('pk', flat=True)), [1, 2, 3])
        self.assertEqual(ChatMessage.objects.create(session=s, role='user', content='nuevo').pk, 5)

    def test_seco_no_deja_nada(self):
        from apps.chatbot.models import ChatSession
        salida = self._migrar(seco=True)
        self.assertIn('MODO SECO', salida)
        self.assertEqual(ChatSession.objects.count(), 0)

    def test_destino_con_datos(self):
        from apps.chatbot.models import ChatSession
        ChatSession.objects.create()
        with self.assertRaisesRegex(CommandError, 'ya tiene datos'):
            self._migrar()
        with self.assertRaisesRegex(CommandError, 'no confirmado'):
            self._migrar(reemplazar=True, confirmar='otra_base')
        self.assertEqual(ChatSession.objects.count(), 1)
        self._migrar(reemplazar=True, confirmar=connection.settings_dict['NAME'])
        self.assertEqual(ChatSession.objects.count(), 2)

    def test_una_diferencia_deshace_todo(self):
        from apps.chatbot.models import ChatMessage, ChatSession
        real = ms.copiar_modelo

        def con_perdida(modelo, destino):
            total = real(modelo, destino)
            if modelo is ChatMessage:
                ChatMessage.objects.using(destino).order_by('pk').first().delete()
            return total

        with patch.object(ms, 'copiar_modelo', side_effect=con_perdida):
            with self.assertRaisesRegex(CommandError, 'chatbot_chatmessage'):
                self._migrar()
        self.assertEqual(ChatSession.objects.count(), 0)
        self.assertTrue(list((self.carpeta / 'reportes').glob('*_FALLO.md')))

    def test_origen_con_migracion_pendiente(self):
        from apps.chatbot.models import ChatSession, EncuestaSatisfaccion
        antes = ms.sha256_archivo(self.atrasada)
        salida = self._migrar(origen=self.atrasada)
        self.assertIn('chatbot 0015_encuesta_satisfaccion', salida)
        self.assertEqual(ms.sha256_archivo(self.atrasada), antes)
        self.assertEqual(ChatSession.objects.count(), 2)
        self.assertEqual(EncuestaSatisfaccion.objects.count(), 0)  # la tabla no existía en el origen
        self.assertFalse(list((Path(settings.BASE_DIR).parent / 'respaldos' / 'migracion_postgres' / 'tmp')
                              .glob('atrasada.n53tmp*')))

    def _verificar_archivo(self, cifras):
        """verificar_archivo_pruebas sobre la base de pruebas (en vez del archivo real)."""
        from apps.core.management.commands import verificar_archivo_pruebas as va
        salida = io.StringIO()
        cls = type(self)
        permitidos = cls.databases
        cls.databases = frozenset(permitidos | {ms.ALIAS_ORIGEN})
        try:
            with patch.object(va, 'BASE_ARCHIVO', connection.settings_dict['NAME']), \
                    patch.object(va, 'CIFRAS', cifras):
                call_command('verificar_archivo_pruebas', origen=str(self.origen), csv=str(self.carpeta / 'csv'),
                             reporte=str(self.carpeta / 'reportes'), stdout=salida)
        finally:
            cls.databases = permitidos
        return salida.getvalue()

    def test_verificar_archivo_cifras_y_csv(self):
        from apps.chatbot.models import ChatMessage, ChatSession, EncuestaSatisfaccion
        from apps.core.management.commands import verificar_archivo_pruebas as va
        self._migrar()
        antes = ms.sha256_archivo(self.origen)
        # Fechas de la prueba: sin cifra fija en la ventana; el total sí se exige.
        cifras = tuple((n, m, c, None, None) for n, m, c, _v, _t in va.CIFRAS)
        cifras = tuple((n, m, c, None, {'conversaciones': 2, 'encuestas': 1}.get(n)) for n, m, c, _v, _t in cifras)
        salida = self._verificar_archivo(cifras)
        self.assertIn('idénticos byte a byte', salida)
        self.assertIn('Archivo de las pruebas con usuarios verificado.', salida)
        self.assertEqual(ms.sha256_archivo(self.origen), antes)
        (csv_pg,) = (self.carpeta / 'csv').glob('encuestas_*.csv')
        lineas = csv_pg.read_text(encoding='utf-8-sig').splitlines()
        self.assertEqual(lineas[0].split(','), ['fecha', 'calificacion', 'recomendaria', 'observaciones', 'momento',
                                                'mensajes_cliente', 'solicitud', 'conversacion'])
        self.assertEqual(len(lineas), 1 + EncuestaSatisfaccion.objects.count())
        # Una cifra esperada que no coincide termina con error y reporte _FALLO.
        malas = tuple((n, m, c, v, 999 if n == 'conversaciones' else t) for n, m, c, v, t in cifras)
        with self.assertRaisesRegex(CommandError, 'conversaciones'):
            self._verificar_archivo(malas)
        self.assertTrue(list((self.carpeta / 'reportes').glob('verificacion_*_FALLO.json')))
        # Una diferencia entre las bases también (aquí, un mensaje menos en PostgreSQL).
        ChatMessage.objects.order_by('pk').first().delete()
        with self.assertRaisesRegex(CommandError, 'mensajes'):
            self._verificar_archivo(cifras)
        self.assertEqual(ChatSession.objects.count(), 2)

    def test_verificar_archivo_exige_la_base_del_archivo(self):
        with self.assertRaisesRegex(CommandError, 'p8_pruebas_usuarios_2026_12'):
            call_command('verificar_archivo_pruebas', origen=str(self.origen), stdout=io.StringIO())
