# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/test_proteccion_bd.py
# -----------------------------------------------------------------------------
# Pruebas de config/settings/proteccion_bd.py: en desarrollo no se puede
# escribir por accidente en db.sqlite3; producción sigue igual. Las pruebas
# de proceso arrancan Python aparte y NUNCA abren la base: los comandos
# protegidos se detienen al cargar la configuración, antes de conectarse.
# N53: PostgresReglasTests y las dos pruebas de proceso con DB_MOTOR=postgres.
# Correr: python manage.py test apps.core.test_proteccion_bd
# =============================================================================
import os
import subprocess
import sys
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from config.settings import proteccion_bd as pb

RAIZ = Path(settings.BASE_DIR)
REAL = str(RAIZ / 'db.sqlite3')
TRABAJO = str(RAIZ / 'db.mejoras.sqlite3')


class ReglasTests(SimpleTestCase):

    def test_sin_variable_se_detiene_con_el_mensaje(self):
        for entorno in ({}, {'DJANGO_SQLITE_PATH': ''}, {'DJANGO_SQLITE_PATH': '   '}):
            for argv in (['manage.py', 'runserver'], ['manage.py', 'check'], ['script.py']):
                with self.subTest(entorno=entorno, argv=argv):
                    nombre, problema = pb.revisar(entorno, argv, RAIZ, pruebas=False)
                    self.assertIsNone(nombre)
                    self.assertIn('Fije DJANGO_SQLITE_PATH a la base de trabajo', problema)

    def test_las_pruebas_funcionan_sin_variable_en_memoria(self):
        nombre, problema = pb.revisar({}, ['manage.py', 'test'], RAIZ, pruebas=True)
        self.assertEqual((nombre, problema), (pb.BASE_EN_MEMORIA, None))

    def test_deteccion_de_pruebas(self):
        self.assertTrue(pb.en_pruebas(['manage.py', 'test', 'apps.core'], {}))
        self.assertTrue(pb.en_pruebas(['x'], {'pytest': object()}))
        self.assertFalse(pb.en_pruebas(['manage.py', 'runserver'], {}))

    def test_base_real_con_comando_protegido_se_detiene(self):
        for comando in sorted(pb.COMANDOS_PROTEGIDOS):
            with self.subTest(comando=comando):
                nombre, problema = pb.revisar({'DJANGO_SQLITE_PATH': REAL}, ['manage.py', comando], RAIZ, False)
                self.assertIsNone(nombre)
                self.assertIn(comando, problema)
                self.assertIn('P8_CONFIRMO_BASE_REAL', problema)

    def test_base_real_con_confirmacion_sigue(self):
        entorno = {'DJANGO_SQLITE_PATH': REAL, 'P8_CONFIRMO_BASE_REAL': '1'}
        self.assertEqual(pb.revisar(entorno, ['manage.py', 'migrate'], RAIZ, False), (REAL, None))

    def test_confirmacion_distinta_de_1_no_vale(self):
        for valor in ('0', 'si', 'true', ''):
            with self.subTest(valor=valor):
                entorno = {'DJANGO_SQLITE_PATH': REAL, 'P8_CONFIRMO_BASE_REAL': valor}
                self.assertIsNone(pb.revisar(entorno, ['manage.py', 'runserver'], RAIZ, False)[0])

    def test_la_base_real_se_reconoce_escrita_de_otras_formas(self):
        for ruta in (str(RAIZ / '.' / 'db.sqlite3'), REAL.upper() if os.name == 'nt' else REAL,
                     str(RAIZ / 'apps' / '..' / 'db.sqlite3')):
            with self.subTest(ruta=ruta):
                self.assertTrue(pb.es_base_real(ruta, RAIZ))
        self.assertFalse(pb.es_base_real(TRABAJO, RAIZ))

    def test_base_real_con_comando_no_protegido_sigue(self):
        for comando in ('check', 'showmigrations', 'test', 'respaldar_bd'):
            with self.subTest(comando=comando):
                self.assertEqual(pb.revisar({'DJANGO_SQLITE_PATH': REAL}, ['manage.py', comando], RAIZ, False),
                                 (REAL, None))

    def test_base_de_trabajo_sigue_con_cualquier_comando(self):
        for comando in sorted(pb.COMANDOS_PROTEGIDOS):
            with self.subTest(comando=comando):
                self.assertEqual(pb.revisar({'DJANGO_SQLITE_PATH': TRABAJO}, ['manage.py', comando], RAIZ, False),
                                 (TRABAJO, None))


class PostgresReglasTests(SimpleTestCase):
    """N53: la guarda de desarrollo y pruebas con DB_MOTOR=postgres."""

    @staticmethod
    def _conf(base='p8_desarrollo', usuario='p8_app_dev', pruebas='test_p8'):
        return {'NAME': base, 'USER': usuario, 'TEST': {'NAME': pruebas}}

    def test_desarrollo_normal_sigue(self):
        for comando in ('runserver', 'migrate', 'shell', 'check', 'migrar_desde_sqlite'):
            with self.subTest(comando=comando):
                self.assertEqual(pb.revisar_postgres({}, ['manage.py', comando], self._conf(), False), ({}, None))

    def test_nunca_produccion(self):
        for base in ('p8_produccion', 'p8_produccion_ensayo', 'p8_produccion_x'):
            for argv in (['manage.py', 'runserver'], ['manage.py', 'check'], ['script.py']):
                with self.subTest(base=base, argv=argv):
                    cambios, problema = pb.revisar_postgres({}, argv, self._conf(base=base), False)
                    self.assertIn('producción', problema)

    def test_ensayo_solo_con_confirmacion(self):
        entorno = {'P8_CONFIRMO_BASE_REAL': '1'}
        self.assertEqual(pb.revisar_postgres(entorno, ['manage.py', 'runserver'],
                                             self._conf(base='p8_produccion_ensayo'), False), ({}, None))
        self.assertIsNotNone(pb.revisar_postgres(entorno, ['manage.py', 'runserver'],
                                                 self._conf(base='p8_produccion'), False)[1])

    def test_usuario_de_produccion_no(self):
        problema = pb.revisar_postgres({}, ['manage.py', 'check'], self._conf(usuario='p8_app_prod'), False)[1]
        self.assertIn('p8_app_prod', problema)

    def test_archivo_de_la_tesis_sin_comandos_que_escriben(self):
        conf = self._conf(base='p8_pruebas_usuarios_2026_12', usuario='p8_lectura')
        for comando in sorted(pb.COMANDOS_QUE_ESCRIBEN):
            with self.subTest(comando=comando):
                self.assertIn('solo lectura', pb.revisar_postgres({}, ['manage.py', comando], conf, False)[1])
        self.assertEqual(pb.revisar_postgres({}, ['manage.py', 'runserver'], conf, False), ({}, None))
        # Solo la carga inicial con P8_ESQUEMA_ARCHIVO=1: migrate y migrar_desde_sqlite sin --reemplazar.
        esquema = {'P8_ESQUEMA_ARCHIVO': '1'}
        self.assertEqual(pb.revisar_postgres(esquema, ['manage.py', 'migrate'], conf, False), ({}, None))
        copiar = ['manage.py', 'migrar_desde_sqlite', '--origen', 'db.piloto.corrida1.sqlite3', '--destino', 'default']
        self.assertEqual(pb.revisar_postgres(esquema, copiar, conf, False), ({}, None))
        self.assertIn('solo lectura', pb.revisar_postgres({}, copiar, conf, False)[1])
        for reemplazo in (['--reemplazar'], ['--reemplazar', '--confirmar', 'p8_pruebas_usuarios_2026_12']):
            with self.subTest(reemplazo=reemplazo):
                self.assertIn('solo lectura', pb.revisar_postgres(esquema, copiar + reemplazo, conf, False)[1])
        for comando in ('flush', 'loaddata', 'limpiar_agenda', 'generar_datos_demo_panel'):
            with self.subTest(comando=comando):
                self.assertIsNotNone(pb.revisar_postgres(esquema, ['manage.py', comando], conf, False)[1])

    def test_pruebas_usan_el_rol_de_pruebas(self):
        entorno = {'DB_USUARIO_PRUEBAS': 'p8_pruebas', 'DB_CLAVE_PRUEBAS': 'x'}
        self.assertEqual(pb.revisar_postgres(entorno, ['manage.py', 'test'], self._conf(), True),
                         ({'USER': 'p8_pruebas', 'PASSWORD': 'x'}, None))

    def test_pruebas_sin_rol_o_con_nombre_peligroso_no(self):
        self.assertIn('DB_USUARIO_PRUEBAS', pb.revisar_postgres({}, ['manage.py', 'test'], self._conf(), True)[1])
        entorno = {'DB_USUARIO_PRUEBAS': 'p8_pruebas'}
        for nombre in ('p8_desarrollo', 'p8_produccion', ''):
            with self.subTest(nombre=nombre):
                self.assertIn('test_', pb.revisar_postgres(entorno, ['manage.py', 'test'],
                                                           self._conf(pruebas=nombre), True)[1])
        self.assertIn('producción', pb.revisar_postgres(entorno, ['manage.py', 'test'],
                                                        self._conf(base='p8_produccion'), True)[1])


def _correr(argumentos: list, **variables) -> subprocess.CompletedProcess:
    entorno = {k: v for k, v in os.environ.items() if k not in ('DJANGO_SQLITE_PATH', 'P8_CONFIRMO_BASE_REAL')}
    entorno.update({'PYTHONIOENCODING': 'utf-8', 'CHATBOT_PRECARGAR': '0'})
    # Vacía (no ausente) para que un .env con la variable no la rellene.
    entorno['DJANGO_SQLITE_PATH'] = ''
    # N53: estas pruebas son del modo SQLite aunque la batería corra con postgres.
    entorno['DB_MOTOR'] = ''
    entorno.update(variables)
    return subprocess.run([sys.executable, *argumentos], cwd=RAIZ, env=entorno, capture_output=True,
                          text=True, encoding='utf-8', timeout=120)


_NOMBRE_BD = ("import django; django.setup(); from django.conf import settings; "
              "print('BD=' + str(settings.DATABASES['default']['NAME']))")


class ProcesoTests(SimpleTestCase):
    """Procesos reales con la configuración de desarrollo y de producción."""

    def test_desarrollo_sin_variable_no_arranca(self):
        r = _correr(['manage.py', 'check'], DJANGO_SETTINGS_MODULE='config.settings.development')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('Fije DJANGO_SQLITE_PATH a la base de trabajo', r.stderr)

    def test_desarrollo_con_la_base_real_y_shell_no_arranca(self):
        r = _correr(['manage.py', 'shell', '-c', 'print("ABRIO")'],
                    DJANGO_SETTINGS_MODULE='config.settings.development', DJANGO_SQLITE_PATH=REAL)
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn('ABRIO', r.stdout)
        self.assertIn('P8_CONFIRMO_BASE_REAL', r.stderr)

    def test_desarrollo_con_la_base_de_trabajo_arranca(self):
        r = _correr(['-c', _NOMBRE_BD], DJANGO_SETTINGS_MODULE='config.settings.development',
                    DJANGO_SQLITE_PATH=TRABAJO)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('BD=' + TRABAJO, r.stdout)

    def test_desarrollo_con_postgres_y_produccion_no_arranca(self):
        r = _correr(['manage.py', 'check'], DJANGO_SETTINGS_MODULE='config.settings.development',
                    DB_MOTOR='postgres', DB_NOMBRE='p8_produccion', DB_USUARIO='p8_app_dev')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('producción', r.stderr)

    def test_desarrollo_con_postgres_lee_las_variables(self):
        r = _correr(['-c', "import django; django.setup(); from django.conf import settings as s; "
                           "d = s.DATABASES['default']; print('BD=' + d['ENGINE'] + '|' + d['NAME'] + '|' + d['USER'])"],
                    DJANGO_SETTINGS_MODULE='config.settings.development', DB_MOTOR='postgres',
                    DB_NOMBRE='p8_desarrollo', DB_USUARIO='p8_app_dev')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('BD=django.db.backends.postgresql|p8_desarrollo|p8_app_dev', r.stdout)

    def test_produccion_sigue_usando_db_sqlite3_sin_variable(self):
        # Como operacion/_entorno.ps1 con .env.produccion (DJANGO_SQLITE_PATH vacío).
        r = _correr(['-c', "import sys; sys.argv = ['manage.py', 'migrate']; " + _NOMBRE_BD],
                    DJANGO_SETTINGS_MODULE='config.settings.production', DJANGO_SECRET_KEY='clave-de-prueba',
                    DJANGO_DEBUG='False')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(pb.es_base_real(r.stdout.strip().split('BD=')[-1], RAIZ), r.stdout)
