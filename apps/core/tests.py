# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/tests.py
# -----------------------------------------------------------------------------
# PRUEBAS de: respaldo de la base (SQLite y, desde N53, pg_dump simulado).
# Correr: python manage.py test apps.core.tests
# (las marcadas pytest: python -m pytest apps/core/tests.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
import os
import sqlite3
import subprocess
import tempfile
import zipfile
from contextlib import closing
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.apps import apps
from django.core.management import CommandError, call_command
from django.db import connection
from django.test import SimpleTestCase, override_settings

from apps.core.respaldo import RespaldoInvalido, entorno_pg, respaldar_postgres, respaldar_sqlite


class RespaldoTests(SimpleTestCase):
    """Sobre una base propia en un archivo temporal, en modo WAL como la real."""

    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.carpeta = Path(carpeta.name)
        self.base = self.carpeta / 'origen.sqlite3'
        self.respaldos = self.carpeta / 'respaldos'
        self.conexion = sqlite3.connect(self.base)
        self.addCleanup(self.conexion.close)
        self.conexion.execute('PRAGMA journal_mode=WAL')
        self.conexion.execute('PRAGMA wal_autocheckpoint=0')  # los datos quedan solo en -wal
        self.conexion.execute('CREATE TABLE solicitud (nombre TEXT)')
        self.conexion.execute("INSERT INTO solicitud VALUES ('Ana')")
        self.conexion.commit()

    def _respaldar(self, *args):
        # N53: el modo SQLite aunque la batería corra con DB_MOTOR=postgres.
        with patch.dict(connection.settings_dict, {'NAME': self.base}), \
                patch.object(connection, 'vendor', 'sqlite'), \
                override_settings(RESPALDOS_DIR=self.respaldos, RESPALDOS_CONSERVAR=14):
            call_command('respaldar_bd', *args, stdout=StringIO())

    def test_crea_un_sqlite_valido_con_los_datos_aunque_la_base_este_abierta(self):
        self._respaldar()
        archivos = list(self.respaldos.glob('db-*.sqlite3'))
        self.assertEqual(len(archivos), 1)
        with closing(sqlite3.connect(archivos[0])) as copia:
            self.assertEqual(copia.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertEqual(copia.execute('SELECT nombre FROM solicitud').fetchall(), [('Ana',)])
        self.assertEqual(sorted(p.name for p in self.respaldos.iterdir()), [archivos[0].name])

    def test_conserva_solo_los_ultimos_n(self):
        self.respaldos.mkdir()
        for dia in range(1, 6):
            (self.respaldos / f'db-2026010{dia}-020000.sqlite3').touch()
        ajeno = self.respaldos / 'notas.txt'
        ajeno.touch()
        self._respaldar('--conservar', '3')
        nombres = sorted(p.name for p in self.respaldos.glob('db-*.sqlite3'))
        self.assertEqual(len(nombres), 3)
        self.assertEqual(nombres[:2], ['db-20260104-020000.sqlite3', 'db-20260105-020000.sqlite3'])
        self.assertTrue(ajeno.exists())

    def test_si_el_respaldo_falla_no_borra_los_anteriores(self):
        self.respaldos.mkdir()
        anterior = self.respaldos / 'db-20260101-020000.sqlite3'
        anterior.touch()
        self.base = self.carpeta / 'no-existe.sqlite3'
        with self.assertRaises(CommandError):
            self._respaldar('--conservar', '1')
        self.assertTrue(anterior.exists())

    def test_una_copia_invalida_no_queda_como_respaldo(self):
        vacia = self.carpeta / 'vacia.sqlite3'
        vacia.touch()
        destino = self.respaldos / 'db.sqlite3'
        with self.assertRaises(RespaldoInvalido):
            respaldar_sqlite(vacia, destino)
        self.assertEqual(list(self.respaldos.iterdir()), [])

    def test_incluye_media_y_la_rota(self):
        media = self.carpeta / 'media'
        (media / 'cotizaciones').mkdir(parents=True)
        (media / 'cotizaciones' / 'COT-2026-0001.pdf').write_bytes(b'pdf')
        self.respaldos.mkdir()
        (self.respaldos / 'media-20260101-020000.zip').touch()
        with override_settings(MEDIA_ROOT=media):
            self._respaldar('--incluir-media', '--conservar', '1')
        archivos = list(self.respaldos.glob('media-*.zip'))
        self.assertEqual(len(archivos), 1)
        with zipfile.ZipFile(archivos[0]) as comprimido:
            self.assertIn('cotizaciones/COT-2026-0001.pdf', comprimido.namelist())


class PrecargaDelChatbotTests(SimpleTestCase):
    @override_settings(EN_PRUEBAS=False)
    def test_se_puede_apagar_para_los_comandos_de_gestion(self):
        configuracion = apps.get_app_config('chatbot')
        with patch('apps.chatbot.apps.threading.Thread') as hilo:
            with patch.dict(os.environ, {'CHATBOT_PRECARGAR': '0'}):
                configuracion.ready()
            hilo.assert_not_called()
            with patch.dict(os.environ, {'CHATBOT_PRECARGAR': '1'}):
                configuracion.ready()
            hilo.assert_called_once()

    @override_settings(EN_PRUEBAS=True)
    def test_nunca_precarga_en_las_pruebas(self):
        """G27 (A5): en las pruebas no se carga el RAG real (memoria)."""
        configuracion = apps.get_app_config('chatbot')
        with patch('apps.chatbot.apps.threading.Thread') as hilo,                 patch.dict(os.environ, {'CHATBOT_PRECARGAR': '1'}):
            configuracion.ready()
        hilo.assert_not_called()

    def test_las_pruebas_usan_el_rag_falso(self):
        from apps.chatbot.engine import adapter
        from apps.core import rag_falso
        self.assertIsInstance(adapter._get_chatbot(), rag_falso.RAGFalso)


class GuardaRedTests(SimpleTestCase):
    """Guarda de red (apps/core/guarda_red.py): ninguna prueba llama de verdad
    a la nube ni a Ollama, y la que lo intente falla con un mensaje claro."""

    def test_la_guarda_esta_activa_en_las_pruebas(self):
        from apps.core import guarda_red
        self.assertTrue(guarda_red.activa())

    def test_ollama_se_corta_y_queda_anotado(self):
        import socket
        from apps.core import guarda_red
        with guarda_red.bloqueo_esperado() as vistos:
            with socket.socket() as s, self.assertRaises(ConnectionRefusedError):
                s.connect(('127.0.0.1', guarda_red.PUERTO_OLLAMA))
        self.assertEqual(len(vistos), 1)
        self.assertIn('Ollama', vistos[0])
        self.assertIn('GUARDA DE PRUEBAS', vistos[0])

    def test_la_nube_se_corta_desde_el_dns(self):
        import socket
        from apps.core import guarda_red
        with guarda_red.bloqueo_esperado() as vistos:
            with self.assertRaises(socket.gaierror):
                socket.getaddrinfo('api.nube-de-prueba.example', 443)
        self.assertIn('la nube', vistos[0])

    @override_settings(LLM_PROVEEDOR='local')
    def test_el_cliente_real_de_ollama_no_sale(self):
        from django.conf import settings
        from apps.chatbot.engine import llm_cliente
        from apps.core import guarda_red
        with guarda_red.bloqueo_esperado() as vistos:
            with self.assertRaises(Exception):
                llm_cliente._post_con_plazo(settings.OLLAMA_BASE_URL.rstrip('/') + '/api/chat',
                                            {'model': 'x', 'messages': []}, 2)
        self.assertTrue(any('Ollama' in v for v in vistos), vistos)

    def test_un_servidor_falso_local_si_se_permite(self):
        import socket
        from apps.core import guarda_red
        with guarda_red.bloqueo_esperado() as vistos:
            with socket.socket() as servidor:
                servidor.bind(('127.0.0.1', 0))
                servidor.listen(1)
                with socket.create_connection(servidor.getsockname(), timeout=2):
                    pass
        self.assertEqual(vistos, [])

    def test_la_prueba_que_lo_intenta_falla_aunque_atrape_el_error(self):
        import socket
        import unittest
        from apps.core import guarda_red
        from apps.core.test_runner import _con_guarda

        class Interna(unittest.TestCase):
            def runTest(self):
                try:  # el código atrapa el error («modelo caído»)
                    with socket.socket() as s:
                        s.connect(('127.0.0.1', guarda_red.PUERTO_OLLAMA))
                except OSError:
                    pass

        resultado = _con_guarda(unittest.TestResult)()
        Interna().run(resultado)
        self.assertEqual(len(resultado.failures), 1)
        self.assertIn('GUARDA DE PRUEBAS', resultado.failures[0][1])
        self.assertFalse(resultado.wasSuccessful())

    def test_el_runner_de_manage_py_test_es_el_de_la_guarda(self):
        from django.conf import settings
        self.assertEqual(settings.TEST_RUNNER, 'apps.core.test_runner.RunnerSinRed')
        self.assertTrue(settings.EN_PRUEBAS)


class RespaldoPostgresTests(SimpleTestCase):
    """N53: pg_dump y pg_restore simulados (no hace falta el servidor)."""

    CONF = {'NAME': 'p8_desarrollo', 'USER': 'p8_app_dev', 'PASSWORD': 'clave-secreta', 'HOST': '127.0.0.1',
            'PORT': '5432'}

    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.destino = Path(carpeta.name) / 'db-p8_desarrollo-20261215-020000.dump'
        self.llamadas = []

    def _simular(self, lista_ok=True):
        def correr(argv, env=None, **_):
            self.llamadas.append((argv, env))
            if 'pg_dump' in Path(argv[0]).name:
                Path(argv[argv.index('--file') + 1]).write_bytes(b'PGDMP')
                return subprocess.CompletedProcess(argv, 0, '', '')
            return subprocess.CompletedProcess(argv, 0 if lista_ok else 1,
                                               '; 1 TABLE DATA public auth_user' if lista_ok else '', '')
        return patch('apps.core.respaldo.subprocess.run', side_effect=correr)

    def test_crea_el_archivo_y_la_clave_no_va_en_la_linea_de_comandos(self):
        with self._simular():
            self.assertEqual(respaldar_postgres(self.CONF, self.destino), self.destino)
        self.assertEqual(self.destino.read_bytes(), b'PGDMP')
        for argv, env in self.llamadas:
            self.assertNotIn('clave-secreta', ' '.join(argv))
            self.assertEqual(env['PGPASSWORD'], 'clave-secreta')
            self.assertEqual((env['PGUSER'], env['PGDATABASE']), ('p8_app_dev', 'p8_desarrollo'))
        self.assertIn('--format=custom', self.llamadas[0][0])

    def test_copia_ilegible_no_queda(self):
        with self._simular(lista_ok=False), self.assertRaises(RespaldoInvalido):
            respaldar_postgres(self.CONF, self.destino)
        self.assertFalse(self.destino.exists())
        self.assertFalse(list(self.destino.parent.glob('*.tmp')))

    def test_sin_clave_usa_pgpass(self):
        with patch.dict(os.environ, {'PGPASSWORD': 'vieja'}):
            self.assertNotIn('PGPASSWORD', entorno_pg({**self.CONF, 'PASSWORD': ''}))

class RecortarTests(SimpleTestCase):
    """N53: textos más largos que su campo se recortan con «…» antes de guardar (ver test_recortes)."""

    def test_recorta_solo_lo_que_pasa_del_largo(self):
        from apps.core.utils import recortar_a_max_length
        from apps.portal.models import ProjectInquiry
        datos = {'cliente_nombre': 'ñ' * 151, 'cliente_telefono': '3001234567', 'descripcion': 'x' * 9000,
                 'area_m2': None}
        with self.assertLogs('apps.core.utils', 'WARNING'):
            salida, recortados = recortar_a_max_length(ProjectInquiry, datos)
        self.assertEqual(recortados, ['cliente_nombre'])
        self.assertEqual(salida['cliente_nombre'], 'ñ' * 149 + '…')  # con marca, nunca en silencio
        self.assertEqual(salida['descripcion'], 'x' * 9000)  # TextField: sin límite
        self.assertEqual(datos['cliente_nombre'], 'ñ' * 151)  # no cambia el original
