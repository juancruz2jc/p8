# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/diagnostico/test_respaldo_pg.py  (N53, Fase 2)
# -----------------------------------------------------------------------------
# operacion\postgres\respaldo_pg.py sin servidor: retención (14 diarios + 6
# mensuales), aviso con RESPALDO_DESTINO_EXTERNO vacía, copia externa
# verificada, comparación de huellas, zip de media/ (Fase 3), línea de pgpass.conf (escapes) y, en
# Windows, permisos reales de un pgpass.conf temporal (solo el usuario, sin
# herencia). La prueba de respaldo y restauración con el servidor se hace con
# la tarea programada (docs/migracion_postgres.md).
# Probar: python manage.py test tests.diagnostico.test_respaldo_pg --parallel 1
# =============================================================================
import importlib.util
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path

from django.test import SimpleTestCase

_RUTA = Path(__file__).resolve().parents[2] / 'operacion' / 'postgres' / 'respaldo_pg.py'
_spec = importlib.util.spec_from_file_location('respaldo_pg', _RUTA)
rp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rp)


def nombres_diarios(inicio: datetime, dias: int, base: str = 'p8_desarrollo') -> list:
    return [f'{base}-{(inicio + timedelta(days=i)):%Y%m%d}-020000.dump' for i in range(dias)]


class RetencionTests(SimpleTestCase):

    def test_catorce_diarios_y_seis_mensuales(self):
        nombres = nombres_diarios(datetime(2026, 1, 1), 365)  # todo 2026, uno por día
        conservar = rp.a_conservar(nombres)
        ultimos = nombres[-14:]
        self.assertTrue(set(ultimos) <= conservar)
        mensuales = conservar - set(ultimos)
        # El primero de cada uno de los últimos 6 meses (jul–dic): el 1-dic no está entre los 14 diarios.
        self.assertEqual(sorted(n.split('-')[1] for n in mensuales),
                         ['20260701', '20260801', '20260901', '20261001', '20261101', '20261201'])
        self.assertEqual(len(conservar), 14 + 6)

    def test_pocos_respaldos_no_borra_nada(self):
        nombres = nombres_diarios(datetime(2026, 12, 15), 3)
        self.assertEqual(rp.a_conservar(nombres), set(nombres))

    def test_nombres_ajenos_no_se_tocan(self):
        nombres = nombres_diarios(datetime(2026, 1, 1), 60) + ['nota.txt', 'p8_desarrollo-manual.dump']
        conservar = rp.a_conservar(nombres)
        self.assertIn('nota.txt', conservar)
        self.assertIn('p8_desarrollo-manual.dump', conservar)

    def test_aplicar_borra_dump_y_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            carpeta = Path(tmp)
            nombres = nombres_diarios(datetime(2026, 11, 1), 40)
            for n in nombres:
                (carpeta / n).write_bytes(b'x')
                (carpeta / n).with_suffix('.json').write_text('{}')
            borrados = rp.aplicar_retencion(carpeta, 'dump', lambda _m: None)
            restantes = sorted(p.name for p in carpeta.glob('*.dump'))
            self.assertEqual(len(restantes), 40 - len(borrados))
            # 1-nov a 10-dic: 14 diarios (27-nov a 10-dic, incluye el 1-dic) + el 1-nov.
            self.assertEqual(len(restantes), 14 + 1)
            self.assertEqual(sorted(p.with_suffix('.dump').name for p in carpeta.glob('*.json')), restantes)


class ConfiguracionTests(SimpleTestCase):

    def test_externo_desde_el_entorno_o_vacio(self):
        self.assertEqual(rp.configuracion({'RESPALDO_DESTINO_EXTERNO': ''})['externo'], '')
        self.assertEqual(rp.configuracion({'RESPALDO_DESTINO_EXTERNO': r' E:\p8 '})['externo'], r'E:\p8')

    def test_valor_de_un_env_sin_cargar_lo_demas(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp) / '.env.produccion'
            ruta.write_text('\ufeff# c\nDJANGO_SECRET_KEY=no-se-lee\nRESPALDO_DESTINO_EXTERNO="F:\\copia"\n',
                            encoding='utf-8')
            self.assertEqual(rp.valor_env_archivo(ruta, 'RESPALDO_DESTINO_EXTERNO'), 'F:\\copia')
            self.assertEqual(rp.valor_env_archivo(ruta, 'NO_EXISTE'), '')
            self.assertEqual(rp.valor_env_archivo(Path(tmp) / 'falta', 'X'), '')

    def test_externo_vacio_avisa_y_sigue(self):
        avisos = []
        self.assertTrue(rp.copiar_externo({'externo': ''}, [], avisos.append))
        self.assertIn('RESPALDO_DESTINO_EXTERNO está vacía', avisos[0])

    def test_copia_externa_verificada_con_retencion(self):
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / 'local' / 'p8_piloto'
            local.mkdir(parents=True)
            dump = local / 'p8_piloto-20261215-020000.dump'
            dump.write_bytes(b'datos')
            dump.with_suffix('.json').write_text('{}')
            externo = Path(tmp) / 'externo'
            avisos = []
            self.assertTrue(rp.copiar_externo({'externo': str(externo)}, [dump], avisos.append))
            self.assertEqual((externo / 'p8_piloto' / dump.name).read_bytes(), b'datos')
            self.assertTrue((externo / 'p8_piloto' / 'p8_piloto-20261215-020000.json').exists())


class MediaTests(SimpleTestCase):
    """Fase 3: media/ (PDF de cotizaciones) entra al respaldo diario."""

    def test_zip_verificado_con_manifiesto_y_copia_externa(self):
        import json
        import zipfile
        with tempfile.TemporaryDirectory() as tmp:
            media = Path(tmp) / 'media'
            (media / 'cotizaciones' / '2026').mkdir(parents=True)
            (media / 'cotizaciones' / '2026' / 'COT-2026-0001.pdf').write_bytes(b'%PDF-1.4 prueba')
            (media / 'projects').mkdir()
            (media / 'projects' / 'foto ñandú.jpg').write_bytes(b'jpg')
            conf = {'media': media, 'carpeta': Path(tmp) / 'respaldos', 'externo': str(Path(tmp) / 'externo')}
            avisos = []
            final = rp.respaldar_media(conf, '20261216-023000', avisos.append)
            self.assertEqual(final.name, 'media-20261216-023000.zip')
            self.assertEqual(final.parent.name, rp.CARPETA_MEDIA)
            with zipfile.ZipFile(final) as z:
                self.assertEqual(sorted(z.namelist()),
                                 ['cotizaciones/2026/COT-2026-0001.pdf', 'projects/foto ñandú.jpg'])
            manifiesto = json.loads(final.with_suffix('.json').read_text(encoding='utf-8'))
            self.assertEqual((manifiesto['archivos'], manifiesto['sha256']), (2, rp.sha256(final)))
            self.assertFalse(list(final.parent.glob('*.tmp')))
            self.assertIn('2 archivos', avisos[0])
            self.assertTrue(rp.copiar_externo(conf, [final], avisos.append))
            self.assertEqual(rp.sha256(Path(tmp) / 'externo' / rp.CARPETA_MEDIA / final.name), rp.sha256(final))
            self.assertIsNotNone(rp.fecha_de(final.name))  # entra en la retención 14 + 6
            self.assertEqual(rp.revisar_media(conf)['archivos'], 2)  # prueba de restauración
            final.write_bytes(final.read_bytes()[:-10])  # dañado: ya no coincide con su .json
            with self.assertRaises(RuntimeError):
                rp.revisar_media(conf)

    def test_sin_carpeta_media_avisa_y_sigue(self):
        with tempfile.TemporaryDirectory() as tmp:
            avisos = []
            conf = {'media': Path(tmp) / 'no_existe', 'carpeta': Path(tmp) / 'respaldos'}
            self.assertIsNone(rp.respaldar_media(conf, '20261216-023000', avisos.append))
            self.assertIn('se omite', avisos[0])


class BorrarTemporalTests(SimpleTestCase):
    """El DROP de la base temporal se reintenta si el autovacuum la está usando."""

    def test_reintenta_y_luego_borra(self):
        import contextlib
        from unittest import mock

        import psycopg
        llamadas = []

        @contextlib.contextmanager
        def conectar(*_a, **_k):
            con = mock.MagicMock()
            def ejecutar(sql):
                llamadas.append(sql)
                if len(llamadas) < 3:
                    raise psycopg.errors.InsufficientPrivilege('autovacuum')
            con.execute.side_effect = ejecutar
            yield con

        with mock.patch.object(rp, '_conectar', conectar):
            rp.borrar_base_temporal({}, 'p8_pruebas', 'x', intentos=5, espera=0)
            self.assertEqual(len(llamadas), 3)
            self.assertIn('WITH (FORCE)', llamadas[-1])
            llamadas.clear()
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                rp.borrar_base_temporal({}, 'p8_pruebas', 'x', intentos=2, espera=0)


class BaseSinTablasTests(SimpleTestCase):
    """p8_produccion existe vacía hasta el corte: se omite con aviso, sin error."""

    def test_base_vacia_no_es_error(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            conf = {'carpeta': Path(tmp), 'registro': Path(tmp) / 'r.log', 'externo': ''}
            def respaldar_base(_conf, base, _sello, _avisar):
                if base == 'p8_produccion':
                    raise rp.BaseSinTablas(base)
                return Path(tmp) / base / f'{base}-20261216-023000.dump'
            with mock.patch.object(rp, 'bases_existentes', return_value=['p8_produccion', 'p8_desarrollo']), \
                    mock.patch.object(rp, 'respaldar_base', side_effect=respaldar_base), \
                    mock.patch.object(rp, 'respaldar_globales', return_value=Path(tmp) / 'g.sql'), \
                    mock.patch.object(rp, 'respaldar_media', return_value=None), \
                    mock.patch.object(rp, 'archivo_pgpass', return_value=Path(__file__)), \
                    redirect_stdout(io.StringIO()):
                self.assertEqual(rp.respaldar(conf), 0)
            registro = conf['registro'].read_text(encoding='utf-8')
            self.assertIn('p8_produccion: existe pero no tiene tablas todavía, se omite', registro)
            self.assertIn('Resultado: OK (1 bases respaldadas)', registro)


class HuellaTests(SimpleTestCase):

    def test_comparar(self):
        e = {'a': {'filas': 2, 'md5': 'x'}, 'b': {'filas': 1, 'md5': 'y'}}
        self.assertEqual(rp.comparar_huellas(e, dict(e)), [])
        problemas = rp.comparar_huellas(e, {'a': {'filas': 2, 'md5': 'z'}, 'c': {'filas': 0, 'md5': ''}})
        self.assertEqual(len(problemas), 3)
        self.assertIn('mismo número, distinto contenido', problemas[0])


class PgpassTests(SimpleTestCase):

    def test_linea_con_escapes(self):
        self.assertEqual(rp.linea_pgpass('127.0.0.1', '5432', r'a:b\c'), r'127.0.0.1:5432:*:p8_respaldo:a\:b\\c')

    @unittest.skipUnless(os.name == 'nt', 'permisos de Windows (icacls)')
    def test_escribe_conserva_otras_y_deja_solo_al_usuario(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp) / 'postgresql' / 'pgpass.conf'
            ruta.parent.mkdir()
            ruta.write_text('otro:5432:*:p8_respaldo:vieja\nlocalhost:5433:*:otro_rol:x\n', encoding='utf-8')
            avisos = rp.escribir_pgpass(ruta, '127.0.0.1', '5432', 'Clave-De-Prueba-123')
            lineas = ruta.read_text(encoding='utf-8').splitlines()
            self.assertEqual(lineas, ['localhost:5433:*:otro_rol:x', '127.0.0.1:5432:*:p8_respaldo:Clave-De-Prueba-123'])
            self.assertTrue(avisos and 'otros roles' in avisos[0])
            self.assertEqual(rp.revisar_permisos(ruta), [])
            entradas = rp.permisos(ruta)
            self.assertEqual(len(entradas), 1)
            self.assertNotIn('(I)', entradas[0])
            # Que no deja la clave en pantalla: la orden «permisos» solo lista permisos.
            salida = io.StringIO()
            with redirect_stdout(salida):
                os.environ['PGPASSFILE'] = str(ruta)
                try:
                    self.assertEqual(rp.main(['permisos']), 0)
                finally:
                    del os.environ['PGPASSFILE']
            self.assertNotIn('Clave-De-Prueba-123', salida.getvalue())
            self.assertIn('OK: solo el usuario actual', salida.getvalue())

    def test_rechaza_clave_vacia_o_con_salto(self):
        for clave in ('', 'a\nb'):
            with self.subTest(clave=clave), self.assertRaises(ValueError):
                rp.escribir_pgpass(Path(tempfile.gettempdir()) / 'no_se_escribe.conf', 'h', '5432', clave)
