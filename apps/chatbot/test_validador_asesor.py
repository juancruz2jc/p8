# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_validador_asesor.py
# -----------------------------------------------------------------------------
# Pruebas de engine/validador_asesor.py y de su uso en duda_segura.validar y
# adapter._consultar_rag:
#   V1 cifras: toda cifra de la respuesta debe salir del mensaje del cliente o
#      de lo consultado; si no, respuesta segura fija.
#   V2 tema: una respuesta de otro tema (caso real: rejas en medio del paquete
#      de cocina) se descarta.
#   V3 casos reales y variantes propias: cifra inventada, otro tema y
#      respuesta correcta.
# Correr: python manage.py test apps.chatbot.test_validador_asesor
# =============================================================================
"""Pruebas del validador de la respuesta del asesor."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from apps.chatbot.engine import adapter, duda_segura, validador_asesor as va

PASAJE_COCINA = ("La remodelación integral de cocina puede incluir demolición, redes nuevas, muebles, mesón y "
                 "enchape. Los mesones se trabajan en granito, cuarzo o mármol.")
TEMA_COCINA = {"bano_cocina_integral"}


class CifrasTests(unittest.TestCase):

    def test_extrae_y_normaliza(self):
        self.assertEqual(va.cifras("Una pared de 3x4, 12 m², 1.500 unidades, 2,5 metros, 30% en 2024"),
                         {"3", "4", "12", "1500", "2.5", "30", "2024"})
        self.assertEqual(va.cifras("12 m2 y 8 m³"), {"12", "8"}, "el exponente de m2/m³ no es una cifra")

    def test_cifras_inventadas(self):
        casos = [
            ("Una cocina de 8 a 12 m² queda bien con este paquete.", "quiero remodelar la cocina", {"8", "12"}),
            ("El enchape dura unos 15 años.", "¿cuánto dura el enchape?", {"15"}),
            ("Se recomienda dejar un 10% de material de más.", "¿qué material necesito?", {"10"}),
            ("Para 20 m² se usan 3 galones de pintura.", "voy a pintar 20 m²", {"3"}),
            ("Desde 2019 trabajamos en Popayán.", "¿desde cuándo trabajan?", {"2019"}),
        ]
        for respuesta, pregunta, esperadas in casos:
            with self.subTest(respuesta=respuesta):
                self.assertEqual(va.cifras_inventadas(respuesta, [pregunta, PASAJE_COCINA]), esperadas)
                self.assertEqual(va.motivo(respuesta, pregunta, [PASAJE_COCINA], None), "cifra_inventada")

    def test_cifras_del_cliente_o_de_lo_consultado_pasan(self):
        casos = [
            ("Para tu baño de 2 por 3 metros se revisa el estado del piso en la visita.", "mi baño es de 2 por 3"),
            ("Con 12 m² de cocina se mide todo en la visita.", "la cocina tiene 12 metros cuadrados"),
            ("La garantía es de 3 meses.", "¿qué garantía tienen?"),
        ]
        consultado = "Garantía: 3 meses sobre la mano de obra."
        for respuesta, pregunta in casos:
            with self.subTest(respuesta=respuesta):
                self.assertIsNone(va.motivo(respuesta, pregunta, [consultado], None))


class TemaTests(unittest.TestCase):

    def test_caso_real_rejas_en_el_paquete_de_cocina(self):
        respuesta = "Para pintar una reja exterior se lija, se aplica anticorrosivo y luego esmalte."
        self.assertTrue(va.fuera_de_tema(respuesta, "en qué material trabajan", TEMA_COCINA))
        self.assertEqual(va.motivo(respuesta, "en qué material trabajan", [PASAJE_COCINA], TEMA_COCINA),
                         "otro_tema")

    def test_variantes_de_otro_tema(self):
        casos = [
            ("La piscina se impermeabiliza con manto y se enchapa con venecita.", TEMA_COCINA),
            ("Las rejas de seguridad se fabrican en hierro.", {"pisos_paredes_pintura"}),
            ("Para el cielo raso en PVC se instala una estructura metálica.", {"plomeria_electricidad"}),
            ("El enchape del baño se hace con cerámica.", {"especial:herreria", "objeto:reja"}),
            ("Una pérgola en madera necesita mantenimiento.", TEMA_COCINA),
        ]
        for respuesta, tema in casos:
            with self.subTest(respuesta=respuesta):
                self.assertTrue(va.fuera_de_tema(respuesta, "¿y eso cómo se hace?", tema), va.temas_de_texto(respuesta))

    def test_mismo_tema_o_lo_que_pregunta_el_cliente_pasa(self):
        casos = [
            ("Los mesones de cocina se trabajan en granito, cuarzo o mármol.", "en qué material trabajan", TEMA_COCINA),
            ("El paquete de cocina puede incluir muebles y enchape.", "qué incluye", TEMA_COCINA),
            # Pregunta por otro tema a propósito: la respuesta sigue al cliente.
            ("Las rejas se pintan con anticorrosivo y esmalte.", "y para pintar una reja qué se usa", TEMA_COCINA),
            ("La visita técnica es gratuita en Popayán.", "cómo es la visita", TEMA_COCINA),
            ("Se revisa todo en la visita.", "ok", set()),
        ]
        for respuesta, pregunta, tema in casos:
            with self.subTest(respuesta=respuesta):
                self.assertFalse(va.fuera_de_tema(respuesta, pregunta, tema))

    def test_tema_de_sesion(self):
        sesion = SimpleNamespace(
            servicios_acumulados=[{"nombre": "Remodelación integral de cocina (paquete)", "categoria": "bano_cocina_integral"}],
            arbol_categoria=None, idea={"etapa": "paquete"}, arbol_resultado=None, necesidad=None, idea_texto=[],
            capa={}, intake_state=None)
        self.assertIn("bano_cocina_integral", va.tema_de_sesion(sesion))


class UsoEnElAsesorTests(unittest.TestCase):

    def test_duda_segura_descarta_y_usa_la_respuesta_fija(self):
        self.assertEqual(duda_segura.validar("Una cocina de 8 a 12 m² es lo normal.", pregunta="mi cocina",
                                             consultados=[PASAJE_COCINA]), duda_segura.RESPUESTA_SEGURA)
        self.assertEqual(duda_segura.validar("Las rejas se pintan con esmalte.", pregunta="qué material",
                                             consultados=[PASAJE_COCINA], tema=TEMA_COCINA),
                         duda_segura.RESPUESTA_SEGURA)
        buena = "Los mesones se trabajan en granito, cuarzo o mármol."
        self.assertEqual(duda_segura.validar(buena, pregunta="qué material", consultados=[PASAJE_COCINA],
                                             tema=TEMA_COCINA), buena)

    def test_ruta_rag_descarta_cifras_inventadas_y_otro_tema(self):
        casos = [
            ("Una cocina de 8 a 12 m² queda bien.", TEMA_COCINA, duda_segura.RESPUESTA_SEGURA),
            ("Para pintar una reja exterior se usa anticorrosivo.", TEMA_COCINA, duda_segura.RESPUESTA_SEGURA),
            ("Los mesones se trabajan en granito, cuarzo o mármol.", TEMA_COCINA,
             "Los mesones se trabajan en granito, cuarzo o mármol."),
        ]
        for respuesta, tema, esperada in casos:
            with self.subTest(respuesta=respuesta):
                rag = SimpleNamespace(consultar=lambda *a, r=respuesta, **k: {
                    "respuesta": r, "fuentes": [], "fragmentos": [], "textos": [PASAJE_COCINA]})
                with patch.object(adapter, "_get_chatbot", return_value=rag):
                    self.assertEqual(adapter._consultar_rag("qué material usan", None, None, tema), esperada)
