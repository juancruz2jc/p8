# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/diagnostico/test_postgres_admin.py  (N53)
# -----------------------------------------------------------------------------
# El ayudante de operacion\postgres\crear_bases.ps1 sin servidor: verificador
# SCRAM (vector de la RFC 7677), validación de claves, roles por base, pasos
# de permisos, escritura de .env sin tocar las demás líneas y modo seco.
# Probar: python manage.py test tests.diagnostico.test_postgres_admin --parallel 1
# =============================================================================
import base64
import importlib.util
import io
import os
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase

_RUTA = Path(__file__).resolve().parents[2] / 'operacion' / 'postgres' / 'postgres_admin.py'
_spec = importlib.util.spec_from_file_location('postgres_admin', _RUTA)
pa = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pa)


class ScramTests(SimpleTestCase):

    def test_vector_de_la_rfc_7677(self):
        # RFC 7677 §3: usuario "user", clave "pencil", sal W22ZaJ0SNY7soEsUEjb6gQ==, 4096 iteraciones.
        # La RFC trae la prueba del cliente; aquí se comprueba que StoredKey = H(ClientKey).
        import hashlib
        import hmac
        sal = base64.b64decode('W22ZaJ0SNY7soEsUEjb6gQ==')
        with patch.object(pa, 'validar_clave', lambda c: None):  # "pencil" es corta a propósito
            v = pa.verificador_scram('pencil', sal)
        cabeza, claves = v.rsplit('$', 1)
        self.assertEqual(cabeza, 'SCRAM-SHA-256$4096:W22ZaJ0SNY7soEsUEjb6gQ==')
        guardada, servidor = (base64.b64decode(x) for x in claves.split(':'))
        salada = hashlib.pbkdf2_hmac('sha256', b'pencil', sal, 4096)
        self.assertEqual(guardada, hashlib.sha256(hmac.new(salada, b'Client Key', hashlib.sha256).digest()).digest())
        # ServerSignature de la RFC: 6rriTRBi23WpRR/wtup+mMhUZUn/dB5nLTJRsjl95G4=
        auth = (b'n=user,r=rOprNGfwEbeRWgbNEkqO,r=rOprNGfwEbeRWgbNEkqO%hvYDpWUa2RaTCAfuxFIlj)hNlF$k0,'
                b's=W22ZaJ0SNY7soEsUEjb6gQ==,i=4096,c=biws,r=rOprNGfwEbeRWgbNEkqO%hvYDpWUa2RaTCAfuxFIlj)hNlF$k0')
        firma = hmac.new(servidor, auth, hashlib.sha256).digest()
        self.assertEqual(base64.b64encode(firma).decode(), '6rriTRBi23WpRR/wtup+mMhUZUn/dB5nLTJRsjl95G4=')

    def test_la_clave_no_aparece_en_el_verificador(self):
        clave = 'Una-Clave-Larga-2026'
        self.assertNotIn(clave, pa.verificador_scram(clave))

    def test_claves_invalidas(self):
        for mala in ('corta', 'con espacios dentro', 'contraseñaconeñe1'):
            with self.subTest(mala=mala), self.assertRaises(pa.ErrorAdmin):
                pa.validar_clave(mala)


class PlanTests(SimpleTestCase):

    def test_roles_de_desarrollo(self):
        self.assertEqual(pa.roles_de(['p8_desarrollo']), ['p8_propietario', 'p8_respaldo', 'p8_pruebas', 'p8_app_dev'])

    def test_archivo_solo_lectura(self):
        roles = pa.roles_de(['p8_pruebas_usuarios_2026_12'])
        self.assertIn('p8_lectura', roles)
        sql = ' '.join(s for _, s in pa.sql_base('p8_pruebas_usuarios_2026_12'))
        self.assertNotIn('INSERT', sql)
        self.assertIn('GRANT SELECT ON ALL TABLES IN SCHEMA public TO "p8_lectura"', sql)

    def test_app_sin_ddl_y_publico_sin_conexion(self):
        pasos = [s for _, s in pa.sql_base('p8_desarrollo')]
        self.assertIn('REVOKE ALL ON DATABASE "p8_desarrollo" FROM PUBLIC', pasos)
        texto = ' '.join(pasos)
        self.assertNotIn('GRANT CREATE ON SCHEMA', texto)
        self.assertNotIn('TRUNCATE', texto)
        self.assertIn('FOR ROLE "p8_propietario"', texto)

    def test_seco_sin_conexion_no_conecta(self):
        salida = io.StringIO()
        with patch.dict(os.environ, {'P8_PG_ADMIN_CLAVE': ''}), patch.object(pa, 'conectar') as conectar, \
                redirect_stdout(salida):
            self.assertEqual(pa.main(['aplicar', '--bases', 'p8_desarrollo', '--seco']), 0)
        conectar.assert_not_called()
        self.assertIn('ICU_LOCALE es-CO', salida.getvalue())

    def test_base_desconocida(self):
        with redirect_stdout(io.StringIO()), patch('sys.stderr', io.StringIO()):
            self.assertEqual(pa.main(['aplicar', '--bases', 'p8_otra', '--seco']), 2)


class EnvTests(SimpleTestCase):

    def test_reemplaza_y_agrega_sin_tocar_lo_demas(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / '.env'
            ruta.write_text('DJANGO_DEBUG=True\n# comentario\nDB_CLAVE=vieja\n', encoding='utf-8')
            pa.actualizar_env(ruta, {'DB_CLAVE': 'nueva', 'DB_USUARIO': 'p8_app_dev'})
            lineas = ruta.read_text(encoding='utf-8').splitlines()
        self.assertEqual(lineas[:3], ['DJANGO_DEBUG=True', '# comentario', 'DB_CLAVE=nueva'])
        self.assertIn('DB_USUARIO=p8_app_dev', lineas)
        self.assertFalse(any(x.startswith('DB_MOTOR') for x in lineas))
