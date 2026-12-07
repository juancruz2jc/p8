# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/requests_mgmt/test_cambios_cliente.py
# -----------------------------------------------------------------------------
# N23 (2.3): cambios del cliente por el chat después del envío
# (apps/requests_mgmt/cambios.py).
# - Solicitud sin revisar (pendiente y sin el evento REVISADA): el área se
#   sobrescribe y queda en el historial (campo, anterior, nuevo, fecha,
#   origen «Cliente por el chat»).
# - Ya revisada (se abrió en el panel) o en otro estado: NO se sobrescribe;
#   queda la nota «El cliente indicó después del envío: área 55 m²» y la marca
#   «con cambios del cliente».
# - El comentario siempre queda como nota.
# - El panel muestra la sección «Cambios del cliente después del envío».
# Probar: python manage.py test apps.requests_mgmt.test_cambios_cliente --parallel 1
# =============================================================================
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.test import TestCase

from apps.requests_mgmt import cambios
from apps.requests_mgmt.eventos import registrar_evento
from apps.requests_mgmt.models import CambioSolicitud, EventoSolicitud
from apps.requests_mgmt.tests import _solicitud


class CambiarAreaTests(TestCase):
    def test_sin_revisar_se_sobrescribe_con_historial(self):
        solicitud = _solicitud(area_m2=Decimal("30"), area_o_longitud=30.0)
        self.assertEqual(cambios.cambiar_area(solicitud, 55), cambios.APLICADO)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.area_m2, Decimal("55"))
        self.assertEqual(solicitud.area_o_longitud, 55.0)
        self.assertFalse(solicitud.con_cambios_cliente)
        cambio = CambioSolicitud.objects.get(solicitud=solicitud)
        self.assertEqual((cambio.campo, cambio.valor_anterior, cambio.valor_nuevo, cambio.aplicado),
                         ("area_m2", "30 m²", "55 m²", True))
        self.assertEqual(cambio.get_origen_display(), "Cliente por el chat")
        self.assertIsNotNone(cambio.fecha)
        self.assertTrue(solicitud.eventos.filter(tipo=EventoSolicitud.Tipo.CAMBIO_CLIENTE).exists())

    def test_revisada_queda_como_nota(self):
        solicitud = _solicitud(area_m2=Decimal("30"))
        registrar_evento(solicitud, EventoSolicitud.Tipo.REVISADA, detalle="Panel")
        self.assertEqual(cambios.cambiar_area(solicitud, 55), cambios.NOTA)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.area_m2, Decimal("30"), "no se sobrescribe")
        self.assertIn("El cliente indicó después del envío: área 55 m²", solicitud.notas_internas)
        self.assertTrue(solicitud.con_cambios_cliente)
        self.assertFalse(CambioSolicitud.objects.get(solicitud=solicitud).aplicado)

    def test_contactada_queda_como_nota(self):
        solicitud = _solicitud(area_m2=Decimal("30"), estado="contactado")
        self.assertEqual(cambios.cambiar_area(solicitud, 40), cambios.NOTA)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.area_m2, Decimal("30"))

    def test_comentario_como_nota(self):
        solicitud = _solicitud(notas_internas="Nota previa del equipo.")
        cambios.agregar_comentario(solicitud, "Llamen después de las 5 pm")
        solicitud.refresh_from_db()
        self.assertTrue(solicitud.notas_internas.startswith("Nota previa del equipo."), "no se borra lo anterior")
        self.assertIn("Comentario del cliente después del envío: Llamen después de las 5 pm",
                      solicitud.notas_internas)
        self.assertFalse(solicitud.con_cambios_cliente, "sin revisar todavía: solo la nota")


class PanelCambiosTests(TestCase):
    def setUp(self):
        admin = User.objects.create_user("admin_cambios", password="pass12345")
        admin.groups.add(Group.objects.get(name="Administrador Principal"))
        self.client.login(username="admin_cambios", password="pass12345")

    def test_el_panel_muestra_el_historial(self):
        solicitud = _solicitud(area_m2=Decimal("30"))
        cambios.cambiar_area(solicitud, 55)
        r = self.client.get(f"/admin-p8/solicitudes/{solicitud.pk}/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Cambios del cliente después del envío")
        self.assertContains(r, "Cliente por el chat")
        self.assertContains(r, "55 m²")
        # Abrir el panel la marca como revisada: el siguiente cambio ya es una nota.
        self.assertEqual(cambios.cambiar_area(solicitud, 70), cambios.NOTA)
        r = self.client.get(f"/admin-p8/solicitudes/{solicitud.pk}/")
        self.assertContains(r, "Con cambios del cliente")
