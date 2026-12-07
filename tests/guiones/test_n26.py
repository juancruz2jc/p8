# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n26.py
# -----------------------------------------------------------------------------
# Pruebas N26 (sin red; modelo simulado o ninguno) de la toma de datos:
# - Parte 3: una pregunta fuera de alcance («¿cuánto cuesta un computador?»)
#   recibe el texto de fuera de alcance (nunca el de precios) y se retoma la
#   pregunta pendiente: en el nombre y el celular de la cotización, y en el
#   contacto con una persona (oferta, nombre y celular).
# - Parte 4: mientras se pide el teléfono, «me llamo X», «mi nombre es X» o
#   «corrijo: X» actualizan el nombre, lo confirman en una frase y vuelven a
#   pedir el teléfono; el nombre corregido es el que queda en la solicitud.
# Correr: python manage.py test tests.guiones.test_n26 --parallel 1
# =============================================================================
from django.test import SimpleTestCase, TestCase

from apps.chatbot.engine import conductor
from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import conductor_datos as cd
from tests.guiones import motor
from tests.guiones.caminos import escenarios as e
from tests.guiones.caminos import motor_caminos as mc
from tests.guiones.conductor_falso import activo
from tests.guiones.test_sin_eco import eco

COMPUTADOR = "¿cuánto cuesta un computador?"
PRECIOS = ("El valor depende", "Como referencia", "serían aproximadamente", "$")
PIDE_CELULAR = "¿Cuál es tu número de celular de contacto?"
PIDE_NOMBRE = "¿cuál es tu nombre completo?"


class DeteccionTests(SimpleTestCase):
    def test_fuera_de_alcance(self):
        for texto in (COMPUTADOR, "cuanto vale un celular?", "¿cuánto cuesta un carro?"):
            with self.subTest(texto=texto):
                self.assertTrue(conductor.es_fuera_de_alcance(texto))
        for texto in ("¿cuánto cuesta pintar la sala?", "cuanto vale el enchape del baño", "3001112233",
                      "Ana Prueba", "¿para qué necesitan mi celular?"):
            with self.subTest(texto=texto):
                self.assertFalse(conductor.es_fuera_de_alcance(texto))

    def test_nombre_corregido(self):
        casos = {"me llamo Ana Pérez": "Ana Pérez", "mi nombre es ana maría gómez": "Ana María Gómez",
                 "corrijo: Ana Gómez": "Ana Gómez", "No, me llamo Luis Díaz": "Luis Díaz",
                 "perdón, mi nombre es Carlos Ruiz.": "Carlos Ruiz"}
        for texto, nombre in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(cd.nombre_corregido(texto), nombre)
        for texto in ("Ana Pérez", "me llamo Ana", "3001112233", "¿cómo me llamo?", "corrijo el celular",
                      "corrijo: mi celular 3001112233", "mi nombre es el correo"):
            with self.subTest(texto=texto):
                self.assertIsNone(cd.nombre_corregido(texto))


class ConversacionTests(TestCase):
    def setUp(self):
        cd.reiniciar()
        self.addCleanup(cd.reiniciar)

    def _conv(self, previos: list):
        self._ctx = motor.entorno("ninguno")
        self._ctx.__enter__()
        self._falso = activo({e.SALA: e.SALA_MODELO})
        falso = self._falso.__enter__()
        self.addCleanup(self._ctx.__exit__, None, None, None)
        self.addCleanup(self._falso.__exit__, None, None, None)
        conv = mc.Conversador(self.client, contador=lambda: falso.llamadas)
        for m in previos:
            conv.di(m)
        return conv

    def _sin_precio(self, reply: str):
        for texto in PRECIOS:
            self.assertNotIn(texto, reply)

    # -- Parte 3 -----------------------------------------------------------
    def test_fuera_de_alcance_al_pedir_el_celular(self):
        conv = self._conv([e.SALA, "Sí, sigamos", "Acepto", "Ana Prueba"])
        t = conv.di(COMPUTADOR)
        self.assertTrue(t["reply"].startswith(cfg.FUERA_DE_ALCANCE_CORTO), t["reply"])
        self.assertTrue(t["reply"].endswith(PIDE_CELULAR), t["reply"])
        self._sin_precio(t["reply"])
        self.assertEqual(t["conductor"], 0)  # sin modelo: lo resuelven las reglas
        t = conv.di("3001112233")
        self.assertIn("correo", t["reply"])  # el paso se retoma normalmente

    def test_fuera_de_alcance_al_pedir_el_nombre(self):
        conv = self._conv([e.SALA, "Sí, sigamos", "Acepto"])
        t = conv.di(COMPUTADOR)
        self.assertTrue(t["reply"].startswith(cfg.FUERA_DE_ALCANCE_CORTO), t["reply"])
        self.assertTrue(t["reply"].endswith(PIDE_NOMBRE), t["reply"])
        self._sin_precio(t["reply"])

    def test_fuera_de_alcance_tras_pedir_una_persona(self):
        conv = self._conv([e.PERSONA])
        t = conv.di(COMPUTADOR)
        self.assertTrue(t["reply"].startswith(cfg.FUERA_DE_ALCANCE_CORTO), t["reply"])
        self.assertIn("prefieres que te contacten", t["reply"])
        self.assertIn("Que me contacten", t["botones"])
        self._sin_precio(t["reply"])

    def test_fuera_de_alcance_en_el_celular_de_la_persona(self):
        conv = self._conv([e.PERSONA, "Que me contacten", "Acepto", "Ana Prueba"])
        t = conv.di(COMPUTADOR)
        self.assertEqual(t["reply"], f"{cfg.FUERA_DE_ALCANCE_CORTO} ¿A qué número de celular te pueden llamar?")

    # -- Parte 4 -----------------------------------------------------------
    def test_corrige_el_nombre_al_pedir_el_telefono(self):
        conv = self._conv([e.SALA, "Sí, sigamos", "Acepto", "Ana Prueba"])
        for frase, nombre in (("me llamo Ana Pérez", "Ana Pérez"), ("mi nombre es Ana María Gómez", "Ana María Gómez"),
                              ("corrijo: Ana Gómez", "Ana Gómez")):
            with self.subTest(frase=frase):
                t = conv.di(frase)
                self.assertEqual(t["reply"], f"Listo, corregí tu nombre: {nombre}. {PIDE_CELULAR}")
                self.assertEqual(conv.sesion().datos["nombre"], nombre)
        t = conv.di("3001112233")
        self.assertIn("correo", t["reply"])
        for m in mc.PASOS_DATOS[3:]:
            conv.di(m)
        conv.di(conv.opciones[0]["label"] if conv.opciones else "Ninguno me sirve")
        self.assertEqual(conv.solicitud().cliente_nombre, "Ana Gómez")

    def test_corrige_el_nombre_en_el_contacto_con_una_persona(self):
        conv = self._conv([e.PERSONA, "Que me contacten", "Acepto", "Ana Prueba"])
        t = conv.di("me llamo Ana Pérez")
        self.assertEqual(t["reply"], "Listo, corregí tu nombre: Ana Pérez. ¿A qué número de celular te pueden llamar?")
        t = conv.di("3001112233")
        self.assertIn("Ana", t["reply"])
        self.assertEqual(conv.sesion().datos["nombre"], "Ana Pérez")

    def test_sin_eco_mas_alla_del_nombre_validado(self):
        conv = self._conv([e.SALA, "Sí, sigamos", "Acepto", "Ana Prueba"])
        t = conv.di("corrijo: Ana Gómez")
        self.assertEqual(eco("corrijo: Ana Gómez", t["reply"]) - {"corrijo ana gomez"}, set())
        t = conv.di(COMPUTADOR)
        self.assertEqual(eco(COMPUTADOR, t["reply"]), set())
