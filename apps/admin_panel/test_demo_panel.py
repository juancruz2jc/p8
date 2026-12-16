# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/admin_panel/test_demo_panel.py
# -----------------------------------------------------------------------------
# Pruebas del comando generar_datos_demo_panel (datos de demostración del
# panel) y del inicio rediseñado por rol:
# - El comando se NIEGA con db.sqlite3, con ajustes de producción, con bases
#   que no empiezan por db.mejoras y con la base de pruebas (en memoria).
#   N53: en PostgreSQL solo p8_desarrollo (nunca producción, ensayo ni tesis).
# - Lo que genera es variado y lleva la marca; --limpiar borra solo eso.
# - El inicio muestra a cada rol solo las tarjetas que su matriz permite.
# Correr: python manage.py test apps.admin_panel.test_demo_panel
# =============================================================================
import random
from io import StringIO

from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse

from apps.admin_panel.management.commands import generar_datos_demo_panel as demo
from apps.admin_panel.roles import ADMIN_GROUP, ASESOR_GROUP, EXPERTO_GROUP
from apps.agenda.models import Appointment
from apps.chatbot.models import AlertaConversacion, ChatMessage, ChatSession, ConsumoNubeDia
from apps.portal.models import ProjectInquiry

SQLITE = 'django.db.backends.sqlite3'
PG = 'django.db.backends.postgresql'
DEV = 'config.settings.development'


class CandadosTests(TestCase):

    def test_se_niega_en_db_sqlite3(self):
        motivo = demo.motivo_rechazo(r'C:\p8\Web_p8\db.sqlite3', DEV, SQLITE)
        self.assertIn('db.sqlite3', motivo)

    def test_se_niega_con_ajustes_de_produccion(self):
        for modulo in ('config.settings.production', 'config.settings.produccion'):
            self.assertIn('producción', demo.motivo_rechazo('/x/db.mejoras.sqlite3', modulo, SQLITE))
        self.assertIsNotNone(demo.motivo_rechazo('p8', DEV, PG))
        self.assertIn('producción', demo.motivo_rechazo('p8_desarrollo', 'config.settings.production', PG))

    def test_postgres_solo_p8_desarrollo(self):
        # N53 (D13): p8_desarrollo sí; producción, ensayo y el archivo de la tesis nunca.
        self.assertIsNone(demo.motivo_rechazo('p8_desarrollo', DEV, PG))
        for nombre in ('p8_produccion', 'p8_produccion_ensayo', 'p8_pruebas_usuarios_2026_12', 'p8_piloto',
                       'test_p8', 'postgres', '', None):
            with self.subTest(nombre=nombre):
                self.assertIsNotNone(demo.motivo_rechazo(nombre, DEV, PG))

    def test_solo_bases_db_mejoras(self):
        self.assertIsNone(demo.motivo_rechazo(r'C:\p8\Web_p8\db.mejoras.sqlite3', DEV, SQLITE))
        self.assertIsNone(demo.motivo_rechazo('/p8/db.mejoras2.sqlite3', DEV, SQLITE))
        for nombre in ('/p8/otra.sqlite3', '/p8/db.sqlite3.bak', ':memory:', '', None):
            with self.subTest(nombre=nombre):
                self.assertIsNotNone(demo.motivo_rechazo(nombre, DEV, SQLITE))

    def test_el_comando_se_niega_en_la_base_de_pruebas(self):
        with self.assertRaises(CommandError):
            call_command('generar_datos_demo_panel', stdout=StringIO())
        with self.assertRaises(CommandError):
            call_command('generar_datos_demo_panel', '--limpiar', stdout=StringIO())
        self.assertFalse(ChatSession.objects.exists())


class GeneracionTests(TestCase):
    """La generación misma (sin el candado, que la base de pruebas no pasa)."""

    def test_datos_variados_marcados_y_limpieza(self):
        real = ChatSession.objects.create(user_agent='navegador real')
        cmd = demo.Command(stdout=StringIO())
        cuenta = cmd.generar(4, random.Random(3))
        self.assertGreater(cuenta['sesiones'], 40)
        sesiones = ChatSession.objects.filter(user_agent=demo.PREFIJO)
        self.assertEqual(sesiones.count(), cuenta['sesiones'])
        dias = {s.created_at.date() for s in sesiones}
        horas = {s.created_at.hour for s in sesiones}
        self.assertGreater(len(dias), 20)
        self.assertGreater(len(horas), 6)
        origenes = set(ChatMessage.objects.filter(role='assistant').values_list('origen', flat=True))
        self.assertTrue({'reglas', 'llm_nube', 'llm_local', 'respaldo'} <= origenes)
        tipos = set(ChatMessage.objects.filter(es_queja=True).values_list('tipo_queja', flat=True))
        self.assertGreaterEqual(len(tipos), 6)
        self.assertTrue(AlertaConversacion.objects.exists())
        self.assertTrue(ProjectInquiry.objects.filter(descripcion__startswith='[DEMO-PANEL]').exists())
        self.assertTrue(ConsumoNubeDia.objects.filter(modelo=demo.MODELO_NUBE).exists())
        borrados = cmd.limpiar()
        self.assertEqual(borrados['visitas'], cuenta['visitas'])
        self.assertFalse(ChatSession.objects.filter(user_agent=demo.PREFIJO).exists())
        self.assertFalse(Appointment.objects.filter(titulo__startswith='[DEMO-PANEL]').exists())
        self.assertFalse(ConsumoNubeDia.objects.filter(modelo=demo.MODELO_NUBE).exists())
        self.assertTrue(ChatSession.objects.filter(pk=real.pk).exists(), 'lo que no es demo no se toca')


class InicioPorRolTests(TestCase):

    def _entrar(self, rol):
        u = User.objects.create_user(f'i_{rol.split()[0].lower()}', password='pass12345')
        u.groups.add(Group.objects.get(name=rol))
        self.client.force_login(u)
        return self.client.get(reverse('admin_panel:dashboard'))

    def test_tarjetas_segun_el_rol(self):
        esperado = {
            ADMIN_GROUP: ['solicitudes', 'alertas', 'cotizaciones', 'apu', 'agenda'],
            ASESOR_GROUP: ['solicitudes', 'alertas', 'agenda', 'conversaciones'],
            EXPERTO_GROUP: ['solicitudes', 'cotizaciones', 'apu'],
        }
        for rol, claves in esperado.items():
            with self.subTest(rol=rol):
                r = self._entrar(rol)
                self.assertEqual(r.status_code, 200)
                self.assertEqual([c['clave'] for c in r.context['tarjetas_rol']], claves)
                self.assertContains(r, 'Resumen del día')
                self.assertContains(r, f'pd-chip pd-chip--oscuro ml-1 align-middle">{rol}<')

    def test_nada_de_lo_que_el_rol_no_ve(self):
        r = self._entrar(ASESOR_GROUP)
        self.assertNotContains(r, 'Cotizaciones recientes')
        self.assertNotContains(r, reverse('admin_panel:cotizaciones'))
        self.assertNotContains(r, reverse('admin_panel:apu'))
        r = self._entrar(EXPERTO_GROUP)
        self.assertNotContains(r, reverse('admin_panel:alertas'))
        self.assertNotContains(r, reverse('admin_panel:agenda'))
        self.assertNotContains(r, 'Agenda de hoy y mañana')
        self.assertNotContains(r, reverse('admin_panel:tablero'))

    def test_menu_lateral_con_rol_y_colapsable(self):
        r = self._entrar(ADMIN_GROUP)
        self.assertContains(r, 'data-colapsar-menu')
        self.assertContains(r, 'class="pd-usuario"')
        self.assertContains(r, 'panel_graficos.js')
