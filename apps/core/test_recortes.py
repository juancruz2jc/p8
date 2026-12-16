# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/test_recortes.py  (N53)
# -----------------------------------------------------------------------------
# Ningún texto del cliente se recorta en silencio: 600 caracteres (el tope de un
# mensaje) en cada campo corto quedan en su max_length con «…», cada recorte
# deja una línea en el registro SIN el texto, y la fila se guarda (también en
# PostgreSQL, que rechaza lo que no cabe). Los campos de opciones no se
# recortan: un valor que no cabe es un error visible.
# Correr: python manage.py test apps.core.test_recortes   (con DB_MOTOR=postgres
# también, para el guardado real en PostgreSQL)
# =============================================================================
from django.contrib.auth.models import User
from django.db import DataError, connection, transaction
from django.test import SimpleTestCase, TestCase

from apps.agenda.services import crear_cita_desde_solicitud
from apps.apu.models import APU, APUItem
from apps.apu.sugerencias import agregar_sugerencia, sugerencias_chatbot
from apps.apu.views import APUCreateView
from apps.chatbot.engine.rules import regex_validators as rv
from apps.core.utils import MARCA_RECORTE, marcar_recorte, recortar_a_max_length, recortar_con_aviso
from apps.portal.models import ProjectInquiry
from apps.requests_mgmt import cambios
from apps.requests_mgmt.models import CambioSolicitud, EventoSolicitud

LARGO = 600  # tope de un mensaje del chat (N52)
SECRETO = 'Zqxñ'  # marca para comprobar que el texto nunca llega al registro
REGISTRO = 'apps.core.utils'


def largo_de(n: int = LARGO) -> str:
    return (SECRETO + ' ') * (n // len(SECRETO + ' ')) + 'x' * (n % len(SECRETO + ' '))


class _Registro:
    """Comprueba las líneas del registro de recortes."""

    def assertSinTexto(self, registro):
        for linea in registro.output:
            self.assertNotIn(SECRETO, linea)

    def assertRecorte(self, registro, modelo, campo, largo, limite, ref):
        esperado = f'recorte modelo={modelo} campo={campo} largo={largo} limite={limite} {ref}'
        self.assertTrue(any(esperado in linea for linea in registro.output), (esperado, registro.output))


class MarcaTests(SimpleTestCase, _Registro):

    def test_marca_y_largo(self):
        texto = largo_de()
        self.assertEqual(len(texto), LARGO)
        corto = marcar_recorte(texto, 150)
        self.assertLessEqual(len(corto), 150)
        self.assertTrue(corto.endswith(MARCA_RECORTE))
        self.assertEqual(marcar_recorte('cabe', 150), 'cabe')
        self.assertEqual(marcar_recorte(None, 10), '')

    def test_aviso_sin_texto(self):
        with self.assertLogs(REGISTRO, 'WARNING') as registro:
            recortar_con_aviso(largo_de(), 255, 'referencia', modelo='portal.ProjectInquiry', ref='sesion=7')
        self.assertRecorte(registro, 'portal.ProjectInquiry', 'referencia', LARGO, 255, 'sesion=7')
        self.assertSinTexto(registro)

    def test_sin_recorte_sin_registro(self):
        with self.assertNoLogs(REGISTRO, 'WARNING'):
            self.assertEqual(recortar_con_aviso('Ana Prueba', 150, 'cliente_nombre'), 'Ana Prueba')

    def test_validadores_devuelven_el_texto_entero(self):
        direccion = 'Calle ' + largo_de(LARGO - 6)
        self.assertEqual(rv.extraer_direccion(direccion), direccion)
        referencia = largo_de()
        resultado = rv.validar_y_normalizar('referencia', referencia)
        self.assertTrue(resultado.valido)
        self.assertEqual(resultado.valor_normalizado, referencia.strip())  # solo quita espacios de los extremos


class GuardadoTests(TestCase, _Registro):
    """Se guarda de verdad en la base de la batería (SQLite o PostgreSQL)."""

    CORTOS = {'cliente_nombre': 150, 'referencia': 255, 'direccion': 255, 'ubicacion_municipio': 100,
              'departamento': 100, 'categoria_servicio': 60}

    def test_solicitud_del_chat(self):
        datos = {campo: largo_de() for campo in self.CORTOS}
        datos.update(descripcion=largo_de(), tipo_proyecto='otro')
        with self.assertLogs(REGISTRO, 'WARNING') as registro:
            salida, recortados = recortar_a_max_length(ProjectInquiry, datos, ref='sesion=42')
        self.assertEqual(sorted(recortados), sorted(self.CORTOS))
        solicitud = ProjectInquiry.objects.create(**salida)
        solicitud.refresh_from_db()
        for campo, limite in self.CORTOS.items():
            with self.subTest(campo=campo):
                valor = getattr(solicitud, campo)
                self.assertLessEqual(len(valor), limite)
                self.assertTrue(valor.endswith(MARCA_RECORTE))
                self.assertRecorte(registro, 'portal.ProjectInquiry', campo, LARGO, limite, 'sesion=42')
        self.assertEqual(solicitud.descripcion, datos['descripcion'])  # TextField: entero
        self.assertSinTexto(registro)

    def test_campos_de_opciones_no_se_recortan(self):
        datos = {'tipo_proyecto': 'x' * 30, 'perfil_cliente': 'y' * 40, 'cliente_nombre': 'Ana Prueba'}
        with self.assertNoLogs(REGISTRO, 'WARNING'):
            salida, recortados = recortar_a_max_length(ProjectInquiry, datos)
        self.assertEqual(recortados, [])
        self.assertEqual(salida, datos)
        if connection.vendor == 'postgresql':
            # El error se ve: PostgreSQL no lo guarda.
            with self.assertRaises(DataError), transaction.atomic():
                ProjectInquiry.objects.create(**salida)

    def test_cita(self):
        solicitud = ProjectInquiry.objects.create(descripcion=largo_de(), direccion='Calle ' + largo_de(249),
                                                  referencia=largo_de(255), ubicacion_municipio='Popayán')
        with self.assertLogs(REGISTRO, 'WARNING') as registro:
            cita = crear_cita_desde_solicitud(solicitud)
        cita.refresh_from_db()
        self.assertEqual(len(cita.titulo), 200)
        self.assertTrue(cita.titulo.endswith(MARCA_RECORTE))
        self.assertLessEqual(len(cita.ubicacion), 255)
        self.assertTrue(cita.ubicacion.endswith(MARCA_RECORTE))
        ref = f'solicitud={solicitud.pk}'
        self.assertRecorte(registro, 'agenda.Appointment', 'titulo', len('Visita técnica — ') + LARGO, 200, ref)
        self.assertTrue(any('campo=ubicacion' in linea and ref in linea for linea in registro.output))
        self.assertSinTexto(registro)

    def test_apu(self):
        admin = User.objects.create_user('admin_recortes')
        solicitud = ProjectInquiry.objects.create(descripcion=largo_de(), tipo_proyecto='otro')
        vista = APUCreateView()
        vista.inquiry, vista.request = solicitud, None
        with self.assertLogs(REGISTRO, 'WARNING') as registro:
            inicial = vista.get_initial()
        self.assertEqual(len(inicial['nombre_proyecto']), 200)
        self.assertTrue(inicial['nombre_proyecto'].endswith(MARCA_RECORTE))
        self.assertRecorte(registro, 'apu.APU', 'nombre_proyecto', LARGO, 200, f'solicitud={solicitud.pk}')
        apu = APU.objects.create(creado_por=admin, nombre_proyecto=inicial['nombre_proyecto'], cliente_nombre='Ana',
                                 proyecto_inquiry=solicitud)
        sugerencia = sugerencias_chatbot(apu)[0]
        self.assertEqual(len(sugerencia['servicio']), 200)
        self.assertTrue(sugerencia['servicio'].endswith(MARCA_RECORTE))
        with self.assertLogs(REGISTRO, 'WARNING') as registro:
            item = agregar_sugerencia(apu, sugerencia['indice'])
        item.refresh_from_db()
        self.assertEqual(APUItem.objects.filter(apu=apu).count(), 1)
        self.assertLessEqual(len(item.descripcion_libre), 255)
        self.assertTrue(item.descripcion_libre.endswith(MARCA_RECORTE))
        ref = f'apu={apu.pk} solicitud={solicitud.pk}'
        self.assertTrue(any('campo=servicio ' in l and ref in l for l in registro.output), registro.output)
        self.assertTrue(any('campo=descripcion_libre ' in l and ref in l for l in registro.output), registro.output)
        self.assertSinTexto(registro)

    def test_cambio_pedido_por_el_cliente(self):
        solicitud = ProjectInquiry.objects.create(tipo_proyecto='otro')
        with self.assertLogs(REGISTRO, 'WARNING') as registro:
            cambios._registrar(solicitud, 'referencia', largo_de(), largo_de(), True)
        cambio = CambioSolicitud.objects.get(solicitud=solicitud)
        self.assertEqual((len(cambio.valor_anterior), len(cambio.valor_nuevo)), (255, 500))
        self.assertTrue(cambio.valor_anterior.endswith(MARCA_RECORTE) and cambio.valor_nuevo.endswith(MARCA_RECORTE))
        evento = EventoSolicitud.objects.get(solicitud=solicitud)
        self.assertEqual(len(evento.detalle), 255)
        self.assertTrue(evento.detalle.endswith(MARCA_RECORTE))
        ref = f'solicitud={solicitud.pk}'
        for campo in ('valor_anterior', 'valor_nuevo', 'detalle'):
            self.assertTrue(any(f'campo={campo} ' in l and ref in l for l in registro.output), (campo, registro.output))
        self.assertSinTexto(registro)
