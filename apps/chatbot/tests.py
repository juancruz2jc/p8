# -*- coding: utf-8 -*-
"""
Pruebas del motor de reglas (regex_validators, nlp_engine,
conversation_manager) que arranca la conversación antes de escalar a la
IA. No requieren base de datos: son lógica pura de Python.
"""

import unittest

from apps.chatbot.engine.rules import regex_validators as rv
from apps.chatbot.engine.rules.nlp_engine import clasificar_intencion
from apps.chatbot.engine.rules.conversation_manager import ConversationManager, SesionChat


class TestRegexValidators(unittest.TestCase):

    def test_email_valido(self):
        self.assertTrue(rv.validar_email("juan.perez@gmail.com"))
        self.assertTrue(rv.validar_email("maria+p8@empresa.com.co"))

    def test_email_invalido(self):
        self.assertFalse(rv.validar_email("no-es-correo"))
        self.assertFalse(rv.validar_email("falta@arroba"))
        self.assertFalse(rv.validar_email("@sinusuario.com"))

    def test_celular_valido(self):
        self.assertEqual(rv.extraer_celular("3001234567"), "+573001234567")
        self.assertEqual(rv.extraer_celular("+57 300 123 4567"), "+573001234567")
        self.assertEqual(rv.extraer_celular("300-123-4567"), "+573001234567")

    def test_celular_invalido(self):
        self.assertIsNone(rv.extraer_celular("12345"))
        self.assertIsNone(rv.extraer_celular("6011234567"))  # fijo, no celular

    def test_nombre_completo(self):
        self.assertTrue(rv.validar_nombre("Juan Pérez"))
        self.assertTrue(rv.validar_nombre("María José Gómez López"))
        self.assertFalse(rv.validar_nombre("juan"))  # falta mayúscula/apellido
        self.assertFalse(rv.validar_nombre("Juan123"))

    def test_area_m2(self):
        self.assertEqual(rv.extraer_area_m2("tengo 45 m2"), 45.0)
        self.assertEqual(rv.extraer_area_m2("son 80 metros cuadrados"), 80.0)
        self.assertEqual(rv.extraer_area_m2("32.5m2"), 32.5)
        self.assertIsNone(rv.extraer_area_m2("no tengo idea"))

    def test_presupuesto(self):
        self.assertEqual(rv.extraer_presupuesto("mi presupuesto es 15 millones"), 15_000_000)
        self.assertEqual(rv.extraer_presupuesto("tengo $50.000.000"), 50_000_000)
        self.assertEqual(rv.extraer_presupuesto("unos 800 mil pesos"), 800_000)
        self.assertIsNone(rv.extraer_presupuesto("somos 3 personas en la casa"))

    def test_tipo_proyecto(self):
        self.assertEqual(rv.extraer_tipo_proyecto("quiero remodelar mi baño"), "remodelacion")
        self.assertEqual(rv.extraer_tipo_proyecto("quiero construir desde cero"), "obra_nueva")
        self.assertIsNone(rv.extraer_tipo_proyecto("hola buenas tardes"))

    def test_plazo_dias(self):
        self.assertEqual(rv.extraer_plazo_dias("en 2 meses"), 60)
        self.assertEqual(rv.extraer_plazo_dias("unos 15 dias"), 15)
        self.assertEqual(rv.extraer_plazo_dias("en 3 semanas"), 21)

    def test_zona_y_municipio(self):
        self.assertEqual(rv.extraer_zona("es zona rural"), "rural")
        self.assertEqual(rv.extraer_zona("vivo en el casco urbano"), "urbana")
        self.assertEqual(rv.extraer_municipio("el proyecto es en Cali"), "Cali")

    def test_email_longitud_maxima(self):
        correo_largo = "a" * 250 + "@x.com"  # > 254 caracteres
        self.assertFalse(rv.validar_email(correo_largo))

    def test_formatear_cop(self):
        self.assertEqual(rv.formatear_cop(15000000), "$15.000.000")
        self.assertEqual(rv.formatear_cop(800000, con_simbolo=False), "800.000")


class TestNlpEngine(unittest.TestCase):

    def test_saludo(self):
        self.assertEqual(clasificar_intencion("Hola, buenas tardes").nombre, "saludo")

    def test_iniciar_entrevista(self):
        self.assertEqual(
            clasificar_intencion("quiero cotizar una remodelacion").nombre,
            "iniciar_entrevista",
        )

    def test_faq_garantia(self):
        intent = clasificar_intencion("¿cuánto dura la garantía?")
        self.assertEqual(intent.nombre, "faq")
        self.assertEqual(intent.faq_id, "garantia")

    def test_pregunta_de_precio_no_matchea_faq(self):
        # Las preguntas de precio deliberadamente no tienen match en la
        # FAQ del motor de reglas: el router las escala a la IA, que
        # consulta la lista de precios completa por RAG.
        intent = clasificar_intencion("cuánto cuesta cambiar la cerámica de un baño")
        self.assertEqual(intent.nombre, "desconocido")

    def test_modo_estructurado_no_intercepta_respuesta_normal(self):
        # Esta frase, en medio de la entrevista, debe tratarse como una
        # respuesta de campo (descripción), no como pregunta sobre pisos.
        intent = clasificar_intencion(
            "quiero cambiar el piso de la cocina", modo_estructurado=True
        )
        self.assertEqual(intent.nombre, "respuesta_campo")


class TestConversationFlow(unittest.TestCase):

    def test_flujo_completo_genera_ficha(self):
        cm = ConversationManager()
        sesion = SesionChat()

        pasos = [
            "hola",
            "quiero cotizar",
            "remodelacion de mi apartamento",
            "quiero cambiar pisos y pintar toda la sala",
            "35 m2",
            "Popayan",
            "urbana",
            "10 millones",
            "1 mes",
            "sin observaciones",
            "Ana Torres",
            "3109876543",
            "ana@correo.com",
        ]
        resultado = None
        for paso in pasos:
            resultado = cm.procesar_mensaje(sesion, paso)

        self.assertTrue(sesion.finalizada)
        self.assertIsNotNone(resultado["ficha_proyecto"])
        ficha = resultado["ficha_proyecto"]
        self.assertEqual(ficha["cliente_nombre"], "Ana Torres")
        self.assertEqual(ficha["cliente_email"], "ana@correo.com")
        self.assertEqual(ficha["tipo_proyecto"], "remodelacion")
        self.assertEqual(ficha["area_m2"], 35.0)

    def test_cancelar_entrevista(self):
        cm = ConversationManager()
        sesion = SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        resultado = cm.procesar_mensaje(sesion, "cancelar")
        self.assertFalse(sesion.en_entrevista)
        self.assertIn("cancel", resultado["respuesta"].lower())


if __name__ == "__main__":
    unittest.main(verbosity=2)
