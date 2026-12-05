# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_autorizacion_datos.py
# -----------------------------------------------------------------------------
# PRUEBAS de: autorización de datos (Ley 1581).
# Correr: python manage.py test apps.chatbot.test_autorizacion_datos
# (las marcadas pytest: python -m pytest apps/chatbot/test_autorizacion_datos.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
"""
test_autorizacion_datos.py
==========================
Autorización de tratamiento de datos (Ley 1581 de 2012) fin a fin vía HTTP
real (POST /chatbot/api/mensaje/, igual que el widget): aceptar registra la
fecha en la solicitud; rechazar no crea ninguna solicitud ni guarda datos
personales. La lógica de botones y "← Volver" del paso está en
test_volver_arbol.py (TestAutorizacionDatos).

Requiere base de datos — se corre con:
    python manage.py test apps.chatbot.test_autorizacion_datos
"""
import json
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from apps.chatbot.agenda_falsa import PRIMERA_FRANJA, AgendaFalsa
from apps.chatbot.engine import router as chatbot_router
from apps.chatbot.models import ChatSession
from apps.portal.models import ProjectInquiry

HASTA_AUTORIZACION = ['quiero cotizar', 'plomeria_electricidad', '13a', '__seguimos__', '__ir_cotizacion__']
FASE3 = ['__sin_mapa__', 'Popayán', 'urbana', 'Carrera 9 # 4-35, barrio Valencia', 'no', '80 m2', '2 meses', 'no',
         'Ana Torres', '3109876543', 'ana.autoriza@correo.com', '__perfil__propietario_vivienda', '__confirmar_resumen__', PRIMERA_FRANJA]


class AutorizacionDatosTests(TestCase):

    def _conversar(self, pasos: list) -> tuple[str, dict]:
        session_id, data = '', None
        with patch.object(chatbot_router._manager, 'agenda', AgendaFalsa()):
            for paso in pasos:
                r = self.client.post(
                    '/chatbot/api/mensaje/',
                    data=json.dumps({'message': paso, 'session_id': session_id}),
                    content_type='application/json',
                )
                self.assertEqual(r.status_code, 200)
                data = r.json()
                session_id = data['session_id']
        return session_id, data

    def test_aceptar_crea_la_solicitud_con_fecha_de_autorizacion(self):
        antes = timezone.now()
        self._conversar(HASTA_AUTORIZACION + ['__acepto_datos__'] + FASE3)
        inquiry = ProjectInquiry.objects.get(cliente_email='ana.autoriza@correo.com')
        self.assertIsNotNone(inquiry.autorizacion_datos_fecha)
        self.assertGreaterEqual(inquiry.autorizacion_datos_fecha, antes)
        self.assertLessEqual(inquiry.autorizacion_datos_fecha, inquiry.fecha_creacion)

    def test_rechazar_no_crea_la_solicitud_ni_guarda_datos(self):
        session_id, data = self._conversar(HASTA_AUTORIZACION + ['__no_acepto_datos__'])
        self.assertEqual(data['mode'], 'ai')
        self.assertIn('https://wa.me/', data['reply'])
        self.assertEqual(ProjectInquiry.objects.count(), 0)
        estado = ChatSession.objects.get(session_id=session_id).intake_state
        self.assertEqual(estado['datos'], {})
        self.assertFalse(estado['en_contacto'])
