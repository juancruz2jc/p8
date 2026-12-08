# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/diagnostico/test_preparar_piloto.py  (N42)
# -----------------------------------------------------------------------------
# El ayudante del piloto (operacion/preparar_piloto.py) sobre bases sqlite
# temporales: se niega con otro nombre, limpia las tablas de pruebas, deja el
# APU sin su solicitud y conserva el resto; detecta migraciones faltantes.
# Probar: python manage.py test tests.diagnostico.test_preparar_piloto --parallel 1
# =============================================================================
import importlib.util
import os
import sqlite3
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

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
