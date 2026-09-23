# -*- coding: utf-8 -*-
"""
test_appointment_integration.py
================================
Addendum (preferencias de horario): fin a fin vía HTTP real
(POST /chatbot/api/mensaje/, igual que el widget del sitio) — confirma que
la preferencia de horario capturada en Fase 3 llega tal cual hasta la
Appointment creada automáticamente al completar la solicitud (ver
apps/chatbot/views.py, ConversationManager.CAMPOS_CONTACTO).

Requiere base de datos (crea ChatSession/ProjectInquiry/Appointment
reales) — se corre con:
    python manage.py test apps.chatbot
"""
import json

from django.test import TestCase

from apps.agenda.models import Appointment
from apps.portal.models import ProjectInquiry


class ChatbotAppointmentIntegrationTests(TestCase):

    def _enviar(self, session_id: str, mensaje: str) -> dict:
        r = self.client.post(
            '/chatbot/api/mensaje/',
            data=json.dumps({'message': mensaje, 'session_id': session_id or ''}),
            content_type='application/json',
        )
        self.assertEqual(r.status_code, 200)
        return r.json()

    def test_flujo_completo_guarda_la_preferencia_en_la_cita_automatica(self):
        session_id = ''
        preferencia = 'Lunes en la mañana, martes a las 3pm, o cualquier día de esta semana en la tarde'
        pasos = [
            'quiero cotizar', 'plomeria_electricidad', '13a',
            '__seguimos__', '__ir_cotizacion__',
            'Popayán', 'urbana', '80 m2', '2 meses', 'no',
            preferencia,
            'Ana Torres', '3109876543', 'ana.preferenciahorario.test@correo.com',
        ]
        for paso in pasos:
            data = self._enviar(session_id, paso)
            session_id = data['session_id']

        inquiry = ProjectInquiry.objects.get(cliente_email='ana.preferenciahorario.test@correo.com')
        cita = Appointment.objects.get(proyecto_inquiry=inquiry)
        self.assertEqual(cita.preferencia_horario_cliente, preferencia)
        self.assertEqual(cita.estado, Appointment.Estado.PROPUESTA)
        self.assertIsNone(cita.fecha_hora)  # el admin la asigna después

    def test_respuesta_no_util_se_salta_con_gracia_y_queda_vacia_en_la_cita(self):
        # Validación 2 del addendum: "no sé" dos veces -> se salta con
        # gracia (mismo mecanismo que cualquier otro campo de Fase 3), sin
        # bloquear el resto de la conversación.
        session_id = ''
        pasos = [
            'quiero cotizar', 'plomeria_electricidad', '13a',
            '__seguimos__', '__ir_cotizacion__',
            'Popayán', 'urbana', '80 m2', '2 meses', 'no',
            'no sé', 'no tengo idea',
            'Juan Diaz', '3007654321', 'juan.preferenciahorario.test@correo.com',
        ]
        for paso in pasos:
            data = self._enviar(session_id, paso)
            session_id = data['session_id']

        inquiry = ProjectInquiry.objects.get(cliente_email='juan.preferenciahorario.test@correo.com')
        cita = Appointment.objects.get(proyecto_inquiry=inquiry)
        self.assertEqual(cita.preferencia_horario_cliente, '')

    def test_appointment_creada_a_mano_sin_solicitud_queda_con_el_campo_vacio(self):
        # Validación 4 del addendum: el campo es EXCLUSIVO del flujo del
        # chatbot — una cita creada a mano desde el panel (sin
        # ProjectInquiry de origen, ver AppointmentCreateView) simplemente
        # lo deja vacío, sin romper nada.
        cita = Appointment.objects.create(
            titulo='Visita manual', ubicacion='Popayán', cliente_nombre='Cliente Manual',
        )
        self.assertIsNone(cita.proyecto_inquiry)
        self.assertEqual(cita.preferencia_horario_cliente, '')
