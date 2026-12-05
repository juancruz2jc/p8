# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_appointment_integration.py
# -----------------------------------------------------------------------------
# PRUEBAS de: chat -> solicitud -> cita.
# Correr: python manage.py test apps.chatbot.test_appointment_integration
# (las marcadas pytest: python -m pytest apps/chatbot/test_appointment_integration.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
"""
test_appointment_integration.py
================================
Agendamiento de la visita desde el chatbot, fin a fin vía HTTP real
(POST /chatbot/api/mensaje/, igual que el widget del sitio) contra la
agenda real del panel: el último paso de Fase 3 ofrece un menú desplegable
(`selector`) con las franjas de lunes libres, y la franja elegida llega
hasta la Appointment creada automáticamente (ver apps/chatbot/views.py,
apps/agenda/disponibilidad.py).

Requiere base de datos (crea ChatSession/ProjectInquiry/Appointment
reales) — se corre con:
    python manage.py test apps.chatbot
"""
import json
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from apps.agenda.disponibilidad import (
    franjas_disponibles, parsear_valor_franja, valor_franja,
)
from apps.agenda.models import Appointment
from apps.chatbot.engine.rules.conversation_manager import PREGUNTA_DUDAS_FINAL
from apps.chatbot.views import MENSAJE_FRANJA_PERDIDA
from apps.portal.models import ProjectInquiry

PASOS_HASTA_HORARIO = [
    'quiero cotizar', 'plomeria_electricidad', '13a',
    '__seguimos__', '__ir_cotizacion__', '__acepto_datos__',
    '__sin_mapa__', 'Popayán', 'urbana', 'Carrera 9 # 4-35, barrio Valencia', 'no', '80 m2', '2 meses', 'no',
    'Ana Torres', '3109876543',
]


class ChatbotAppointmentIntegrationTests(TestCase):

    def _enviar(self, session_id: str, mensaje: str, display: str = '') -> dict:
        r = self.client.post(
            '/chatbot/api/mensaje/',
            data=json.dumps({'message': mensaje, 'display': display or mensaje, 'session_id': session_id or ''}),
            content_type='application/json',
        )
        self.assertEqual(r.status_code, 200)
        return r.json()

    def _hasta_horario(self, email: str) -> tuple[str, dict]:
        session_id = ''
        for paso in PASOS_HASTA_HORARIO + [email, '__perfil__propietario_vivienda', '__confirmar_resumen__']:
            data = self._enviar(session_id, paso)
            session_id = data['session_id']
        return session_id, data

    @staticmethod
    def _valores(selector: dict) -> list[str]:
        return [o['value'] for g in selector['groups'] for o in g['options']]

    def test_flujo_completo_agenda_la_franja_elegida_en_la_cita(self):
        session_id, data = self._hasta_horario('ana.horario.test@correo.com')
        self.assertIsNotNone(data['selector'])
        primera = data['selector']['groups'][0]['options'][0]
        self.assertTrue(data['selector']['groups'][0]['label'].startswith('Lunes'))

        final = self._enviar(session_id, primera['value'], primera['display'])
        self.assertIn('separé tu visita técnica para el lunes', final['reply'])
        self.assertIsNone(final['selector'])

        inquiry = ProjectInquiry.objects.get(cliente_email='ana.horario.test@correo.com')
        cita = Appointment.objects.get(proyecto_inquiry=inquiry)
        self.assertEqual(cita.fecha_hora, parsear_valor_franja(primera['value']))
        self.assertEqual(timezone.localtime(cita.fecha_hora).weekday(), 0)
        self.assertEqual(cita.estado, Appointment.Estado.PROPUESTA)  # el admin la confirma
        self.assertEqual(cita.preferencia_horario_cliente, primera['display'])
        # La transcripción guardada incluye el cierre (se decide tras crear la cita).
        self.assertEqual(inquiry.conversacion_chatbot[-1]['content'], final['reply'])

    def test_franjas_ocupadas_en_la_agenda_del_admin_no_se_ofrecen(self):
        libres = franjas_disponibles()
        # Cita manual a las 9:00 del primer lunes: se cruza con 8-10 y 10-12.
        Appointment.objects.create(
            titulo='Visita manual', ubicacion='Popayán', cliente_nombre='Otro cliente',
            fecha_hora=libres[0] + timedelta(hours=1), estado=Appointment.Estado.CONFIRMADA,
        )
        _, data = self._hasta_horario('ocupadas.test@correo.com')
        valores = self._valores(data['selector'])
        self.assertNotIn(valor_franja(libres[0]), valores)
        self.assertNotIn(valor_franja(libres[1]), valores)
        self.assertIn(valor_franja(libres[2]), valores)

    def test_cita_cancelada_libera_la_franja(self):
        libres = franjas_disponibles()
        Appointment.objects.create(
            titulo='Visita cancelada', ubicacion='Popayán', cliente_nombre='Otro cliente',
            fecha_hora=libres[0], estado=Appointment.Estado.CANCELADA,
        )
        _, data = self._hasta_horario('cancelada.test@correo.com')
        self.assertIn(valor_franja(libres[0]), self._valores(data['selector']))

    def test_franja_tomada_mientras_decidia_se_vuelve_a_ofrecer_el_menu(self):
        session_id, data = self._hasta_horario('tomada.test@correo.com')
        elegida = data['selector']['groups'][0]['options'][0]['value']
        Appointment.objects.create(
            titulo='Otra visita', ubicacion='Popayán', cliente_nombre='Otro cliente',
            fecha_hora=parsear_valor_franja(elegida),
        )
        r = self._enviar(session_id, elegida)
        self.assertIn('se acaba de ocupar', r['reply'])
        self.assertNotIn(elegida, self._valores(r['selector']))
        self.assertFalse(ProjectInquiry.objects.filter(cliente_email='tomada.test@correo.com').exists())

    def test_franja_perdida_al_crear_la_cita_queda_sin_fecha_y_se_avisa(self):
        session_id, data = self._hasta_horario('perdida.test@correo.com')
        elegida = data['selector']['groups'][0]['options'][0]['value']
        # Otra conversación la toma justo entre la validación y la creación.
        with patch('apps.agenda.services.franja_esta_disponible', return_value=False):
            r = self._enviar(session_id, elegida)
        # La franja perdida se avisa y, como en todo cierre, se invita a preguntar.
        self.assertEqual(r['reply'], MENSAJE_FRANJA_PERDIDA + '\n\n' + PREGUNTA_DUDAS_FINAL)
        cita = Appointment.objects.get(proyecto_inquiry__cliente_email='perdida.test@correo.com')
        self.assertIsNone(cita.fecha_hora)

    def test_estado_al_reabrir_el_widget_trae_el_selector(self):
        session_id, _ = self._hasta_horario('estado.test@correo.com')
        r = self.client.get('/chatbot/api/estado/', {'session_id': session_id})
        self.assertEqual(r.status_code, 200)
        self.assertIsNotNone(r.json()['selector'])

    def test_appointment_creada_a_mano_sin_solicitud_queda_con_el_campo_vacio(self):
        # El campo de preferencia es EXCLUSIVO del flujo del chatbot — una
        # cita creada a mano desde el panel (sin ProjectInquiry de origen,
        # ver AppointmentCreateView) simplemente lo deja vacío.
        cita = Appointment.objects.create(
            titulo='Visita manual', ubicacion='Popayán', cliente_nombre='Cliente Manual',
        )
        self.assertIsNone(cita.proyecto_inquiry)
        self.assertEqual(cita.preferencia_horario_cliente, '')
