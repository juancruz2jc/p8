# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_calificacion.py
# -----------------------------------------------------------------------------
# PRUEBAS de: prioridad/perfil de la solicitud.
# Correr: python manage.py test apps.chatbot.test_calificacion
# (las marcadas pytest: python -m pytest apps/chatbot/test_calificacion.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
"""
test_calificacion.py
====================
P4: perfilamiento medible (prioridad interna de atención) con reglas fijas,
sin LLM. Y la corrección "todo o nada" de la ubicación (municipio escrito
viniendo del mapa).

    python manage.py test apps.chatbot.test_calificacion
"""
import json
import unittest
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase

from apps.chatbot.agenda_falsa import PRIMERA_FRANJA, AgendaFalsa
from apps.chatbot.engine import router as chatbot_router
from apps.chatbot.engine.rules import municipios as mun
from apps.chatbot.engine.rules.calificacion import MAXIMOS, PESOS, calificar, nivel_de
from apps.chatbot.engine.rules.conversation_manager import (
    CAMPOS_CONTACTO, SENTINEL_ACEPTO_DATOS, SENTINEL_CONFIRMAR_RESUMEN, SENTINEL_CORREGIR_CANCELAR,
    SENTINEL_CORREGIR_DATO, SENTINEL_IR_COTIZACION, SENTINEL_SEGUIMOS, SENTINEL_SIN_MAPA,
    ConversationManager, SesionChat,
)
from apps.chatbot.models import ChatSession
from apps.portal.models import ProjectInquiry

CENTRO_POPAYAN = "ubicacion:2.441900,-76.606300"
GEO_POPAYAN = {"direccion": "Calle 5, Centro, Popayán, Cauca, Colombia",
               "nombres_municipio": ["Popayán"], "departamento": "Cauca"}

CASO_1 = {}  # nada todavía -> 0 puntos -> mínimo 1
CASO_50 = {  # 15 + (8+3) + 10 + 4 + 10 + 0 = 50
    "llego_a_contacto": True, "eligio_servicio": True, "plazo_dias": 60, "celular": True, "perfil": "propietario",
}
CASO_100 = {
    "eligio_franja": True, "eligio_servicio": True, "area": True, "plazo_dias": 20, "detalles": True,
    "punto_en_mapa": True, "celular": True, "correo": True, "perfil": "profesional",
    "relacion": "cotizacion_aprobada",
}


class TestCalificarFuncionPura(unittest.TestCase):

    def test_tres_casos_1_50_100(self):
        self.assertEqual(calificar(CASO_1)[:2], (1, "Curioso"))
        self.assertEqual(calificar(CASO_50)[:2], (50, "Explorador"))
        self.assertEqual(calificar(CASO_100)[:2], (100, "Prioritario"))

    def test_pesos_en_un_solo_diccionario_y_maximos(self):
        self.assertEqual(MAXIMOS, {"intencion": 25, "definicion": 20, "urgencia": 15, "datos": 15,
                                   "perfil": 15, "relacion": 10})
        self.assertEqual(sum(MAXIMOS.values()), 100)
        self.assertEqual(PESOS["intencion"]["eligio_franja"], 25)

    def test_intencion_cuenta_solo_el_paso_mas_avanzado(self):
        _, _, d = calificar({"eligio_servicio": True, "llego_a_contacto": True, "eligio_franja": True})
        self.assertEqual(d["intencion"]["puntos"], 25)

    def test_urgencia_por_plazo(self):
        for plazo, esperado in ((30, 15), (31, 10), (90, 10), (91, 5), (180, 5), (181, 0), (None, 0)):
            self.assertEqual(calificar({"plazo_dias": plazo})[2]["urgencia"]["puntos"], esperado, plazo)
        self.assertEqual(calificar({"urgente": True, "plazo_dias": 365})[2]["urgencia"]["puntos"], 15)

    def test_niveles(self):
        for puntaje, nivel in ((1, "Curioso"), (25, "Curioso"), (26, "Explorador"), (50, "Explorador"),
                               (51, "Calificado"), (75, "Calificado"), (76, "Prioritario"), (100, "Prioritario")):
            self.assertEqual(nivel_de(puntaje), nivel, puntaje)

    def test_no_usa_ubicacion_ni_presupuesto(self):
        con_ubicacion = dict(CASO_50, municipio="Cali", zona="rural", distancia_km=500, presupuesto=10**9)
        self.assertEqual(calificar(con_ubicacion), calificar(CASO_50))

    def test_desglose_explicable(self):
        _, _, d = calificar(CASO_50)
        self.assertEqual(d["perfil"], {"puntos": 10, "maximo": 15, "motivos": ["propietario"]})
        self.assertIn("plazo de 60 días (31 a 90)", d["urgencia"]["motivos"])


def _manager(**kwargs):
    return ConversationManager(geocodificador=lambda lat, lng: GEO_POPAYAN, **kwargs)


def _hasta_autorizacion(cm, sesion):
    r = None
    for paso in ("quiero cotizar", "plomeria_electricidad", "13a", SENTINEL_SEGUIMOS, SENTINEL_IR_COTIZACION,
                 SENTINEL_ACEPTO_DATOS):
        r = cm.procesar_mensaje(sesion, paso)
    return r


class TestPerfilEnElFlujo(unittest.TestCase):

    # Dic-2026: el perfil ya NO se pregunta (un cliente lo leyó como
    # discriminación). Se infiere de la conversación desde el primer mensaje
    # y nunca se le muestra al cliente.
    def test_el_perfil_ya_no_se_pregunta_tras_la_autorizacion_va_el_mapa(self):
        cm, sesion = _manager(), SesionChat()
        r = _hasta_autorizacion(cm, sesion)
        self.assertNotIn("te describe mejor", r["respuesta"])
        self.assertNotIn("Propietario", [o["label"] for o in r["options"]])
        self.assertEqual(r["selector"]["tipo"], "mapa")
        self.assertNotIn("perfil", dict(CAMPOS_CONTACTO))

    def test_perfil_inferido_de_lo_que_dice_y_no_sale_en_el_resumen(self):
        cm, sesion = _manager(), SesionChat()
        cm.analizar_mensaje_cliente(sesion, "Buenas, soy maestro de obra y necesito cotizar", "iniciar_entrevista")
        _hasta_autorizacion(cm, sesion)
        r = None
        for paso in (SENTINEL_SIN_MAPA, "Popayán", "urbana", "Carrera 9 # 4-35", "no", "80 m2",
                     "2 meses", "no", "Ana Torres", "3109876543", "ana@correo.com", "__perfil__propietario_vivienda"):
            r = cm.procesar_mensaje(sesion, paso)
        self.assertNotIn("Perfil", r["respuesta"])  # el cliente nunca lo ve
        self.assertEqual(sesion.perfil_inferido["valor"], "profesional")
        self.assertEqual(cm.actualizar_calificacion(sesion)["desglose"]["perfil"]["puntos"], 15)

    def test_sin_senales_de_perfil_al_llegar_a_contacto_cuenta_como_neutro(self):
        cm, sesion = _manager(), SesionChat()
        _hasta_autorizacion(cm, sesion)
        d = cm.actualizar_calificacion(sesion)["desglose"]["perfil"]
        self.assertEqual(d["puntos"], 10)
        self.assertIn("valor neutro", d["motivos"][0])

    def test_varios_mensajes_fuera_de_tema_lo_marcan_como_explorando(self):
        cm, sesion = _manager(), SesionChat()
        for _ in range(3):
            cm.analizar_mensaje_cliente(sesion, "y quién ganó el partido de fútbol", "off_topic")
        self.assertEqual(sesion.perfil_inferido["valor"], "explorando")

    def test_vocabulario_tecnico_lo_marca_como_experto(self):
        cm, sesion = _manager(), SesionChat()
        cm.analizar_mensaje_cliente(sesion, "necesito zapatas, vigas de amarre y mampostería en bloque", None)
        self.assertEqual(sesion.perfil_inferido["valor"], "profesional")

    def test_progresivo_aunque_no_haya_solicitud(self):
        cm, sesion = _manager(), SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "plomeria_electricidad")
        cm.procesar_mensaje(sesion, "13a")
        calificacion = cm.actualizar_calificacion(sesion)
        self.assertEqual((calificacion["puntaje"], calificacion["nivel"]), (18, "Curioso"))  # 10 + 8


class TestCasoCienEnElFlujo(unittest.TestCase):

    def test_flujo_completo_da_100_prioritario_y_cierre_preferente_sin_puntaje(self):
        cm = _manager(agenda=AgendaFalsa(), consultar_relacion=lambda cel, correo: "cotizacion_aprobada")
        sesion = SesionChat()
        cm.analizar_mensaje_cliente(sesion, "soy ingeniero civil", None)  # perfil inferido
        _hasta_autorizacion(cm, sesion)
        respuestas = []
        for paso in (CENTRO_POPAYAN, mun.valor_boton("19001"), "urbana", "no", "80 m2",
                     "15 días", "cambiar el sanitario del baño principal", "Ana Torres", "3109876543",
                     "ana@correo.com", "__perfil__propietario_vivienda", SENTINEL_CONFIRMAR_RESUMEN, PRIMERA_FRANJA):
            respuestas.append(cm.procesar_mensaje(sesion, paso))
        final = respuestas[-1]
        self.assertTrue(sesion.finalizada)
        ficha = final["ficha_proyecto"]
        self.assertEqual((ficha["puntaje"], ficha["nivel"], ficha["perfil"]), (100, "Prioritario", "profesional"))
        self.assertEqual(ficha["desglose"]["relacion"]["puntos"], 10)
        self.assertIn("de forma preferente", final["respuesta"])
        # El cliente nunca ve el puntaje ni el nivel; sin descuentos.
        for r in respuestas:
            texto = r["respuesta"].lower()
            for prohibido in ("puntaje", "/100", "prioritario", "calificado", "explorador", "curioso", "descuento"):
                self.assertNotIn(prohibido, texto)


class TestPrimeroCorreccionTodoONada(unittest.TestCase):

    def test_cancelar_la_direccion_restaura_municipio_punto_distancia_y_viaticos(self):
        cm, sesion = _manager(), SesionChat()
        _hasta_autorizacion(cm, sesion)
        # Los datos ya dados se corrigen en el resumen final.
        for paso in (CENTRO_POPAYAN, mun.valor_boton("19001"), "urbana", "no", "80 m2", "2 meses", "no",
                     "Ana Torres", "3109876543", "ana@correo.com", "__perfil__propietario_vivienda"):
            cm.procesar_mensaje(sesion, paso)
        self.assertTrue(sesion.en_resumen)
        antes = {k: sesion.datos.get(k) for k in ("ubicacion_municipio", "municipio_codigo", "latitud", "longitud",
                                                   "distancia_km", "direccion", "aplica_viaticos", "fuente_ubicacion")}
        indice_antes = sesion.indice_contacto
        cm.procesar_mensaje(sesion, "quiero corregir el municipio")
        cm.procesar_mensaje(sesion, SENTINEL_SIN_MAPA)
        cm.procesar_mensaje(sesion, "Cali")                       # se aplica a medias...
        self.assertTrue(sesion.datos["aplica_viaticos"])
        self.assertNotIn("latitud", sesion.datos)
        r = cm.procesar_mensaje(sesion, SENTINEL_CORREGIR_CANCELAR)  # ...y cancela la dirección
        despues = {k: sesion.datos.get(k) for k in antes}
        self.assertEqual(despues, antes, "la corrección se aplica completa o no se aplica")
        self.assertEqual(sesion.indice_contacto, indice_antes)
        self.assertIn("dejé la ubicación como estaba", r["respuesta"])
        self.assertTrue(sesion.en_resumen, "vuelve al resumen")
        self.assertIn("revisa tus datos", r["respuesta"])


class TestPersistenciaYPanel(TestCase):

    def setUp(self):
        usuario = get_user_model().objects.create_user("admin_p4", password="clave-segura-123")
        usuario.groups.add(Group.objects.get(name="Administrador Principal"))
        self.client.force_login(usuario)

    def _enviar(self, session_id, mensaje):
        r = self.client.post('/chatbot/api/mensaje/', content_type='application/json',
                             data=json.dumps({'message': mensaje, 'display': mensaje, 'session_id': session_id}))
        return r.json()

    def test_solicitud_copia_calificacion_y_sesion_guarda_nivel(self):
        with patch.object(chatbot_router._manager, "geocodificador", lambda lat, lng: GEO_POPAYAN):
            session_id = ''
            # El perfil se infiere de lo que dice ("somos una empresa"), no se pregunta.
            for paso in ['somos una empresa y queremos cotizar', 'plomeria_electricidad', '13a', '__seguimos__',
                         '__ir_cotizacion__', '__acepto_datos__', CENTRO_POPAYAN, mun.valor_boton('19001'), 'urbana', 'no',
                         '80 m2', '2 meses', 'no', 'Ana Torres', '3109876543', 'ana.p4@correo.com', '__perfil__propietario_vivienda',
                         '__confirmar_resumen__']:
                data = self._enviar(session_id, paso)
                session_id = data['session_id']
            if data.get('selector'):
                self._enviar(session_id, data['selector']['groups'][0]['options'][0]['value'])
        inquiry = ProjectInquiry.objects.get(cliente_email='ana.p4@correo.com')
        self.assertEqual(inquiry.perfil, 'empresa')
        self.assertGreaterEqual(inquiry.puntaje, 76)
        self.assertEqual(inquiry.nivel, 'Prioritario')
        self.assertEqual(set(inquiry.desglose), set(PESOS))
        self.assertEqual(ChatSession.objects.get(session_id=session_id).nivel, 'Prioritario')

        r = self.client.get(f'/admin-p8/solicitudes/{inquiry.pk}/')
        self.assertContains(r, 'Prioridad de atención')
        self.assertContains(r, 'Definición del proyecto')
        self.assertContains(r, 'explicarle al cliente cómo se calculó su prioridad')
        self.assertContains(r, 'No prometas descuentos ni fechas')

    def test_franja_perdida_no_cuenta_los_25_puntos(self):
        with patch.object(chatbot_router._manager, "geocodificador", lambda lat, lng: GEO_POPAYAN):
            session_id = ''
            # El perfil se infiere de lo que dice ("somos una empresa"), no se pregunta.
            for paso in ['somos una empresa y queremos cotizar', 'plomeria_electricidad', '13a', '__seguimos__',
                         '__ir_cotizacion__', '__acepto_datos__', CENTRO_POPAYAN, mun.valor_boton('19001'), 'urbana', 'no',
                         '80 m2', '2 meses', 'no', 'Ana Torres', '3109876543', 'ana.perdida@correo.com', '__perfil__propietario_vivienda',
                         '__confirmar_resumen__']:
                data = self._enviar(session_id, paso)
                session_id = data['session_id']
            franja = data['selector']['groups'][0]['options'][0]['value']
            # Otra conversación la toma justo entre la validación y la creación.
            with patch('apps.agenda.services.franja_esta_disponible', return_value=False):
                self._enviar(session_id, franja)
        inquiry = ProjectInquiry.objects.get(cliente_email='ana.perdida@correo.com')
        self.assertIsNone(inquiry.citas.first().fecha_hora)
        self.assertEqual(inquiry.desglose['intencion']['puntos'], 15, "llegó a contacto, sin franja")
        # 15 + (8+5+3) + 10 + (8+4+3) + 15 = 71 (con la franja habrían sido 81)
        self.assertEqual((inquiry.puntaje, inquiry.nivel), (71, "Calificado"))
        sesion = ChatSession.objects.get(session_id=session_id)
        self.assertEqual((sesion.puntaje, sesion.nivel), (71, "Calificado"))

    def test_listado_ordena_por_puntaje_entre_pendientes_y_lo_urgente_primero(self):
        ProjectInquiry.objects.create(cliente_nombre='Antigua')  # sin calificar
        ProjectInquiry.objects.create(cliente_nombre='Baja', puntaje=30, nivel='Explorador')
        ProjectInquiry.objects.create(cliente_nombre='Alta', puntaje=90, nivel='Prioritario')
        ProjectInquiry.objects.create(cliente_nombre='Urgente', puntaje=10, nivel='Curioso',
                                      urgencia_detectada=ProjectInquiry.Urgencia.CRITICA)
        r = self.client.get('/admin-p8/solicitudes/')
        html = r.content.decode()
        orden = sorted(('Urgente', 'Alta', 'Baja', 'Antigua'), key=html.index)
        self.assertEqual(orden, ['Urgente', 'Alta', 'Baja', 'Antigua'])
        self.assertContains(r, 'Sin calificar')
        self.assertContains(r, '90/100')

    def test_tablero_solo_cuenta_sesiones_por_nivel(self):
        ChatSession.objects.create(nivel='Curioso', puntaje=5,
                                   intake_state={'datos': {'nombre': 'Persona Secreta'}})
        ChatSession.objects.create(nivel='Curioso', puntaje=8)
        ChatSession.objects.create(nivel='Prioritario', puntaje=90)
        r = self.client.get('/admin-p8/')
        self.assertContains(r, 'Conversaciones del chatbot por nivel')
        conteos = {item['nivel']: item['conteo'] for item in r.context['sesiones_por_nivel']}
        self.assertEqual(conteos, {'Prioritario': 1, 'Calificado': 0, 'Explorador': 0, 'Curioso': 2})
        self.assertNotContains(r, 'Persona Secreta')


class TestRelacionPrevia(TestCase):

    def test_por_celular_o_correo_sin_contar_la_actual(self):
        self.assertIsNone(chatbot_router._relacion_previa('+573109876543', 'ana@correo.com'))
        ProjectInquiry.objects.create(cliente_telefono='+573109876543')
        self.assertEqual(chatbot_router._relacion_previa('+573109876543', None), 'solicitud_anterior')
        self.assertEqual(chatbot_router._relacion_previa(None, 'ANA@correo.com'), None)
        ProjectInquiry.objects.create(cliente_email='ana@correo.com')
        self.assertEqual(chatbot_router._relacion_previa(None, 'ANA@correo.com'), 'solicitud_anterior')

    def test_cotizacion_aprobada_o_ya_enviada_cuenta_como_aprobada(self):
        # Al enviarse, la cotización pasa de "aprobada" a "enviada": antes solo
        # contaba "aprobada" y un cliente con cotización enviada sumaba 5, no 10.
        from django.contrib.auth.models import User

        from apps.apu.models import APU
        from apps.quotations.models import Quotation

        usuario = User.objects.create_user('apu_rel', password='x')
        for i, estado in enumerate(('pendiente_aprobacion', 'rechazada', 'aprobada', 'enviada')):
            celular = f'+57310000000{i}'
            solicitud = ProjectInquiry.objects.create(cliente_telefono=celular)
            apu = APU.objects.create(creado_por=usuario, proyecto_inquiry=solicitud,
                                     nombre_proyecto='Baño', cliente_nombre='Ana')
            Quotation.objects.create(numero_cotizacion=f'COT-2026-90{i}', apu=apu, estado=estado,
                                     cliente_email='ana@correo.com', pdf_file='x.pdf')
            esperado = 'cotizacion_aprobada' if estado in ('aprobada', 'enviada') else 'solicitud_anterior'
            self.assertEqual(chatbot_router._relacion_previa(celular, None), esperado, estado)
