# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/test_motor_bd.py  (N53)
# -----------------------------------------------------------------------------
# Pruebas de config/settings/motor_bd.py: DB_MOTOR elige sqlite (por defecto,
# igual que antes) o postgres (variables DB_*). No abre ninguna base.
# Correr: python manage.py test apps.core.test_motor_bd
# =============================================================================
from pathlib import Path

from django.test import SimpleTestCase

from config.settings import motor_bd

RAIZ = Path('C:/p8')


class MotorTests(SimpleTestCase):

    def test_por_defecto_sqlite_como_antes(self):
        for entorno in ({}, {'DB_MOTOR': ''}, {'DB_MOTOR': ' SQLite '}):
            with self.subTest(entorno=entorno):
                conf = motor_bd.configurar(entorno, RAIZ)
                self.assertEqual(conf['ENGINE'], 'django.db.backends.sqlite3')
                self.assertEqual(conf['NAME'], RAIZ / 'db.sqlite3')
                self.assertEqual(conf['OPTIONS']['transaction_mode'], 'IMMEDIATE')
                self.assertIn('journal_mode=WAL', conf['OPTIONS']['init_command'])

    def test_sqlite_respeta_django_sqlite_path(self):
        conf = motor_bd.configurar({'DJANGO_SQLITE_PATH': 'C:/p8/db.mejoras.sqlite3'}, RAIZ)
        self.assertEqual(conf['NAME'], 'C:/p8/db.mejoras.sqlite3')

    def test_motor_invalido(self):
        with self.assertRaises(motor_bd.ConfiguracionInvalida):
            motor_bd.motor({'DB_MOTOR': 'mysql'})

    def test_postgres_con_variables(self):
        conf = motor_bd.configurar({'DB_MOTOR': 'postgres', 'DB_NOMBRE': 'p8_desarrollo', 'DB_USUARIO': 'p8_app_dev',
                                    'DB_CLAVE': 'secreta', 'DB_PUERTO': '5432'}, RAIZ)
        self.assertEqual(conf['ENGINE'], 'django.db.backends.postgresql')
        self.assertEqual((conf['NAME'], conf['USER'], conf['PASSWORD']), ('p8_desarrollo', 'p8_app_dev', 'secreta'))
        self.assertEqual((conf['HOST'], conf['PORT']), ('127.0.0.1', '5432'))
        self.assertEqual(conf['CONN_MAX_AGE'], 60)
        self.assertTrue(conf['CONN_HEALTH_CHECKS'])
        self.assertEqual(conf['OPTIONS']['connect_timeout'], 5)
        self.assertEqual(conf['TEST']['NAME'], 'test_p8')
        self.assertEqual(conf['TEST']['TEMPLATE'], 'p8_plantilla_pruebas')  # ICU es-CO, como las reales

    def test_postgres_valores_propios(self):
        conf = motor_bd.postgres({'DB_NOMBRE': 'a', 'DB_USUARIO': 'b', 'DB_HOST': 'otro', 'DB_CONN_MAX_AGE': '0',
                                  'DB_CONNECT_TIMEOUT': '9', 'DB_NOMBRE_PRUEBAS': 'test_x'})
        self.assertEqual((conf['HOST'], conf['CONN_MAX_AGE'], conf['OPTIONS']['connect_timeout'],
                          conf['TEST']['NAME']), ('otro', 0, 9, 'test_x'))

    def test_postgres_sin_nombre_o_usuario(self):
        for entorno in ({}, {'DB_NOMBRE': 'x'}, {'DB_USUARIO': 'y'}):
            with self.subTest(entorno=entorno), self.assertRaises(motor_bd.ConfiguracionInvalida):
                motor_bd.postgres(entorno)

    def test_entero_invalido(self):
        with self.assertRaises(motor_bd.ConfiguracionInvalida):
            motor_bd.postgres({'DB_NOMBRE': 'a', 'DB_USUARIO': 'b', 'DB_CONN_MAX_AGE': 'mucho'})
