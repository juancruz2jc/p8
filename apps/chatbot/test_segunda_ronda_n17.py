# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_segunda_ronda_n17.py
# -----------------------------------------------------------------------------
# Pruebas N17-A (respuestas del dueño, segunda ronda, 6-dic-2026; fuente:
# docs/fuentes_p8_2026-12/respuestas_dueno_2026-12-06_segunda_ronda.md), sin
# red ni modelo:
# - la entrada factura se recupera y el tema de pagos la reconoce;
# - el horario de atención es de lunes a sábado (sin domingos);
# - obra gris conserva las redes embebidas y excluye aparatos y acabados;
# - la duración no se activa con el reclamo de garantía ni con la cotización;
# - duda_segura deja pasar los nombres del documento 03 que están en textos
#   aprobados y sigue bloqueando cualquier otro nombre de organización;
# - el borrador de servicios (docs/conocimiento_propuesto/): desde N25 está
#   cargado y aprobado (apps/chatbot/test_conocimiento_n25.py).
# Correr: python manage.py test apps.chatbot.test_segunda_ronda_n17 --parallel 1
# =============================================================================
import json
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from apps.chatbot.engine import conductor_politicas as pol
from apps.chatbot.engine import conocimiento, duda_segura


def _ids(texto: str) -> list:
    return [r.entrada["id"] for r in conocimiento.buscar_conocimiento(texto, k=4)]


def _entrada(ident: str) -> dict:
    return next(e for e in conocimiento.entradas() if e["id"] == ident)


class FacturaTests(SimpleTestCase):
    def test_aprobada_y_recuperada(self):
        e = _entrada("factura")
        self.assertEqual(e["estado"], conocimiento.APROBADO)
        self.assertIn("factura correspondiente a cada pago", conocimiento.texto_aprobado(e))
        for pregunta in ("¿dan factura electrónica?", "¿me facturan la obra?"):
            with self.subTest(pregunta=pregunta):
                self.assertIn("factura", _ids(pregunta))
                self.assertEqual(pol.tema_de(pregunta), "pagos")

    def test_no_se_mete_en_otras_preguntas_de_pagos(self):
        for pregunta in ("si cancelo me devuelven el anticipo", "trabajan con subsidio de vivienda"):
            with self.subTest(pregunta=pregunta):
                self.assertNotIn("factura", _ids(pregunta))


class HorarioYObraGrisTests(SimpleTestCase):
    def test_horario_lunes_a_sabado(self):
        texto = conocimiento.texto_aprobado(_entrada("horario_atencion"))
        self.assertIn("lunes a sábado", texto)
        self.assertIn("7 a. m. a 8 p. m.", texto)
        self.assertIn("domingos no", texto)

    def test_obra_gris_con_redes_embebidas(self):
        texto = conocimiento.texto_aprobado(_entrada("obra_gris_vs_acabados"))
        self.assertIn("redes embebidas", texto)
        self.assertIn("sin aparatos, acabados ni mobiliario", texto)

    def test_duracion_no_responde_reclamos_ni_cotizacion(self):
        for pregunta in ("en cuanto tiempo me atienden un reclamo de garantia",
                         "cuanto se demora la cotizacion"):
            with self.subTest(pregunta=pregunta):
                self.assertNotIn("duracion_obra", _ids(pregunta))
        self.assertIn("duracion_obra", _ids("cuanto se demora construir una casa"))


class NombresDocumento03Tests(SimpleTestCase):
    def test_nombres_aprobados_pasan(self):
        permitidos = duda_segura.nombres_permitidos()
        for nombre in ("batallon popayan", "batallon girardot", "carcel de mujeres", "inpec"):
            with self.subTest(nombre=nombre):
                self.assertIn(nombre, permitidos)
        texto = conocimiento.texto_aprobado(_entrada("experiencia"))
        self.assertIsNone(duda_segura.motivo_rechazo(texto))

    def test_otros_nombres_siguen_bloqueados(self):
        for texto in ("Trabajamos en el Batallón Pichincha el año pasado.",
                      "Hicimos la remodelación de la Cárcel de Palmira."):
            with self.subTest(texto=texto):
                self.assertEqual(duda_segura.motivo_rechazo(texto), "organizacion")

    def test_solo_nombres_del_documento_03(self):
        for nombre in duda_segura.nombres_permitidos():
            self.assertIn(nombre, duda_segura.NOMBRES_DOCUMENTO_03)


class BorradorServiciosCargadoTests(SimpleTestCase):
    """N17 lo dejó fuera del chat; N25 lo cargó tal cual (mismo texto corto)."""
    RUTA = Path(settings.BASE_DIR) / "docs" / "conocimiento_propuesto" / "servicios_borrador.json"

    def test_borrador_cargado_sin_cifras(self):
        borrador = json.loads(self.RUTA.read_text(encoding="utf-8"))["entradas"]
        cargadas = {e["id"]: e for e in conocimiento.entradas()}
        self.assertTrue(borrador)
        for e in borrador:
            with self.subTest(id=e["id"]):
                self.assertEqual(cargadas[e["id"]]["estado"], conocimiento.APROBADO)
                self.assertEqual(cargadas[e["id"]]["respuesta_corta"], e["respuesta_corta"])
                self.assertLessEqual(len(e["respuesta_corta"].split()), 35)
                self.assertNotRegex(e["respuesta_corta"] + e["detalle"], r"\$|%|\d")
