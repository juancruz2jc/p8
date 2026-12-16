# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/diagnostico/test_preparar_piloto.py  (N42)
# -----------------------------------------------------------------------------
# El ayudante del piloto (operacion/preparar_piloto.py) sobre bases sqlite
# temporales: se niega con otro nombre, limpia las tablas de pruebas, deja el
# APU sin su solicitud y conserva el resto; detecta migraciones faltantes.
# N53: variantes PostgreSQL (solo p8_piloto). PrepararPilotoPostgresTests corre
# con DB_MOTOR=postgres sobre la base de pruebas (datos inventados).
# Probar: python manage.py test tests.diagnostico.test_preparar_piloto --parallel 1
# =============================================================================
import importlib.util
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from django.db import connection
from django.test import SimpleTestCase, TransactionTestCase

_RUTA = Path(__file__).resolve().parents[2] / "operacion" / "preparar_piloto.py"
_spec = importlib.util.spec_from_file_location("preparar_piloto", _RUTA)
pp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pp)


def _base(ruta: str, migraciones=pp.MIGRACIONES_EXIGIDAS) -> None:
    c = sqlite3.connect(ruta)
    for tabla, _ in pp.TABLAS_A_LIMPIAR:
        c.execute(f'create table "{tabla}" (id integer primary key)')
        c.executemany(f'insert into "{tabla}" (id) values (?)', [(1,), (2,)])
    c.execute("create table apu_apu (id integer primary key, proyecto_inquiry_id integer)")
    c.execute("insert into apu_apu values (1, 1)")
    c.execute("create table catalog_catalogitem (id integer primary key)")
    c.execute("insert into catalog_catalogitem values (1)")
    c.execute("create table django_migrations (app text, name text)")
    c.executemany("insert into django_migrations values (?, ?)", [(a, n + "_x") for a, n in migraciones])
    c.commit()
    c.close()


class PrepararPilotoTests(SimpleTestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.piloto = os.path.join(self.dir, pp.NOMBRE_PILOTO)
        _base(self.piloto)

    def test_se_niega_con_otro_nombre(self):
        otra = os.path.join(self.dir, "db.sqlite3")
        _base(otra)
        with self.assertRaises(ValueError):
            pp.limpiar(otra)

    def test_limpia_y_conserva(self):
        self.assertEqual(sum(n for *_, n in pp.contar(self.piloto)), 2 * len(pp.TABLAS_A_LIMPIAR))
        borrados = pp.limpiar(self.piloto)
        self.assertEqual(sum(n for *_, n in borrados), 2 * len(pp.TABLAS_A_LIMPIAR))
        c = sqlite3.connect(self.piloto)
        try:
            self.assertEqual(c.execute("select count(*) from portal_projectinquiry").fetchone()[0], 0)
            self.assertEqual(c.execute("select proyecto_inquiry_id from apu_apu").fetchone()[0], None)
            self.assertEqual(c.execute("select count(*) from catalog_catalogitem").fetchone()[0], 1)
        finally:
            c.close()

    def test_contar_no_modifica(self):
        pp.contar(self.piloto)
        self.assertEqual(sum(n for *_, n in pp.contar(self.piloto)), 2 * len(pp.TABLAS_A_LIMPIAR))

    def test_copia_solo_hacia_el_piloto(self):
        origen = os.path.join(self.dir, "db.mejoras.sqlite3")
        _base(origen)
        destino = os.path.join(self.dir, "otra", pp.NOMBRE_PILOTO)
        os.makedirs(os.path.dirname(destino))
        pp.copiar(origen, destino)
        self.assertEqual(sum(n for *_, n in pp.contar(destino)), 2 * len(pp.TABLAS_A_LIMPIAR))
        with self.assertRaises(ValueError):
            pp.copiar(origen, os.path.join(self.dir, "db.sqlite3"))
        self.assertEqual(sum(n for *_, n in pp.contar(origen)), 2 * len(pp.TABLAS_A_LIMPIAR))  # intacto

    def test_migraciones(self):
        self.assertEqual(pp.migraciones_faltantes(self.piloto), [])
        incompleta = os.path.join(self.dir, "incompleta.sqlite3")
        _base(incompleta, migraciones=pp.MIGRACIONES_EXIGIDAS[:-1])
        self.assertEqual(pp.migraciones_faltantes(incompleta), ["chatbot 0014"])


class PilotoPostgresNombreTests(SimpleTestCase):

    def test_se_niega_con_otra_base(self):
        for base in ('', 'p8_desarrollo', 'p8_produccion', 'p8_pruebas_usuarios_2026_12'):
            with self.subTest(base=base), patch.dict(os.environ, {'DB_NOMBRE': base}):
                with self.assertRaises(ValueError):
                    pp.contar_pg()
                with self.assertRaises(ValueError):
                    pp.limpiar_pg()
                self.assertEqual(pp.main(['preparar_piloto.py', 'limpiar-pg']), 2)


@unittest.skipUnless(os.environ.get('DB_MOTOR') == 'postgres', 'solo con DB_MOTOR=postgres')
class PrepararPilotoPostgresTests(TransactionTestCase):
    """Limpieza real en PostgreSQL (la base de pruebas hace de p8_piloto)."""

    def _entorno(self):
        conf = connection.settings_dict
        return {'DB_NOMBRE': conf['NAME'], 'DB_HOST': str(conf['HOST']), 'DB_PUERTO': str(conf['PORT']),
                'DB_USUARIO': conf['USER'], 'DB_CLAVE': conf['PASSWORD']}

    def test_limpia_encuestas_desvincula_apu_y_conserva(self):
        from django.contrib.auth.models import User
        from apps.apu.models import APU
        from apps.catalog.models import CatalogItem
        from apps.chatbot.models import ChatMessage, ChatSession, EncuestaSatisfaccion
        from apps.portal.models import ProjectInquiry
        s = ChatSession.objects.create()
        ChatMessage.objects.create(session=s, role='user', content='Hola ñandú 😀')
        solicitud = ProjectInquiry.objects.create(tipo_proyecto='otro', descripcion='prueba')
        EncuestaSatisfaccion.objects.create(sesion=s, solicitud=solicitud, calificacion=9, recomendaria='si',
                                            momento=EncuestaSatisfaccion.Momento.choices[0][0])
        apu = APU.objects.create(creado_por=User.objects.create_user('piloto_pg'), nombre_proyecto='x',
                                 cliente_nombre='y', proyecto_inquiry=solicitud)
        catalogo = CatalogItem.objects.count()
        with patch.object(pp, 'BASE_PILOTO_PG', connection.settings_dict['NAME']), \
                patch.dict(os.environ, self._entorno()):
            antes = dict((t, n) for t, _d, n in pp.contar_pg())
            self.assertEqual(antes['chatbot_encuestasatisfaccion'], 1)
            borrados = dict((t, n) for t, _d, n in pp.limpiar_pg())
            self.assertEqual(pp.migraciones_faltantes_pg(), [])
        self.assertEqual(borrados['chatbot_encuestasatisfaccion'], 1)
        self.assertEqual((ChatSession.objects.count(), ChatMessage.objects.count(), ProjectInquiry.objects.count(),
                          EncuestaSatisfaccion.objects.count()), (0, 0, 0, 0))
        apu.refresh_from_db()
        self.assertIsNone(apu.proyecto_inquiry_id)
        self.assertEqual(CatalogItem.objects.count(), catalogo)
