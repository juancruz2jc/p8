# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n29.py
# -----------------------------------------------------------------------------
# Pruebas N29 (sin red; modelo simulado). Origen: batería de caminos con el
# modelo real (6-dic-2026, tanda c61–c70).
# - Parte 1: una sola pregunta por paso en cada respuesta del conductor
#   (vd.sin_preguntas_duplicadas, en conductor.despues): «¿Seguimos con la
#   cotización?» dos veces, el nombre (modelo + regla), el teléfono y el correo.
# - Parte 2: «hola» con un paso pendiente: «¡Hola de nuevo! Seguimos con tu
#   solicitud: » + la pregunta del paso, por regla (sin modelo); el validador
#   quita «¿En qué podemos ayudarte hoy?» después del primer turno.
# - Parte 3: en el contacto con una persona (autorización, nombre, celular),
#   agregar un servicio o preguntar un precio se atiende y se vuelve a hacer la
#   pregunta del flujo, nunca «¿Seguimos con la cotización?».
# - Parte 4: la afirmación «pregunta_con» de motor_caminos (redacción libre).
# Correr: python manage.py test tests.guiones.test_n29 --parallel 1
# =============================================================================
from django.test import SimpleTestCase, TestCase

from apps.chatbot.engine import conductor
from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import conductor_datos as cd
from apps.chatbot.engine import conductor_validador as vd
from tests.guiones import motor
from tests.guiones.caminos import escenarios as e
from tests.guiones.caminos import motor_caminos as mc
from tests.guiones.conductor_falso import act, activo, salida
from tests.guiones.test_sin_eco import eco

PIDE_NOMBRE = "Para que nuestro equipo te contacte, ¿cuál es tu nombre completo?"
PIDE_CELULAR = "¿Cuál es tu número de celular de contacto?"
PIDE_CORREO = "¿Cuál es tu correo electrónico?"
DUDA_NOMBRE = "y eso para que lo necesitan?"
DUDA_CELULAR = "y el celular para que?"
DUDA_CORREO = "y el correo para que?"
FACHADA = "también quiero pintar la fachada"
PRECIO = "cuanto cuesta pintar una casa?"
MODELO = {
    e.SALA: e.SALA_MODELO,
    DUDA_NOMBRE: salida("Entiendo, ¿puedes decirme tu nombre completo?"),
    DUDA_CELULAR: salida("Claro, ¿me das tu número de celular?"),
    DUDA_CORREO: salida("Por supuesto, ¿me compartes tu correo electrónico?"),
    FACHADA: salida("Listo, la fachada.", "responder", "", [act("servicio", "pintar la fachada", "pintar la fachada")]),
}


class PreguntasDuplicadasTests(SimpleTestCase):
    def test_casos_reales(self):
        self.assertEqual(vd.sin_preguntas_duplicadas("¿Seguimos con la cotización? ¿Seguimos con la cotización?"),
                         "¿Seguimos con la cotización?")
        self.assertEqual(vd.sin_preguntas_duplicadas(
            "Entiendo, ¿puedes decirme tu nombre completo? Para que nuestro equipo te contacte, ¿cuál es tu "
            "nombre completo?"), "Entiendo. " + PIDE_NOMBRE)

    def test_telefono_correo_y_ubicacion(self):
        casos = {
            "Es para coordinar. ¿Me das tu celular? " + PIDE_CELULAR: "Es para coordinar. " + PIDE_CELULAR,
            "Claro, ¿me compartes tu correo? " + PIDE_CORREO: "Claro. " + PIDE_CORREO,
            "Listo. ¿En qué barrio queda? ¿En qué municipio queda la obra?": "Listo. ¿En qué municipio queda la obra?",
            "Perfecto. ¿Seguimos con tu cotización? ¿Seguimos con la cotización?": "Perfecto. ¿Seguimos con la "
                                                                                 "cotización?",
        }
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(vd.sin_preguntas_duplicadas(texto), esperado)

    def test_sin_cambios(self):
        for texto in ("Listo: la pintura de la sala. ¿Seguimos con la cotización?",
                      "¿Porcelanato o cerámica? Te explico. " + PIDE_NOMBRE,
                      "¿Cuántos m² tiene? ¿Para cuándo lo necesitas?", "Sin preguntas.", ""):
            with self.subTest(texto=texto):
                self.assertEqual(vd.sin_preguntas_duplicadas(texto), texto)

    def test_la_entrada_de_la_pregunta_se_va_con_ella(self):
        self.assertEqual(vd.sin_preguntas_duplicadas("Para avanzar, ¿cuál es tu correo? " + PIDE_CORREO), PIDE_CORREO)

    def test_pasos_de_pregunta(self):
        self.assertEqual(vd.pasos_de_pregunta("¿Seguimos con la cotización?"), {"seguir"})
        self.assertEqual(vd.pasos_de_pregunta("¿cuál es tu nombre completo?"), {"nombre"})
        self.assertEqual(vd.pasos_de_pregunta("¿Cuál es tu número de celular?"), {"telefono"})


class SaludoTests(SimpleTestCase):
    def test_solo_saludo(self):
        for texto in ("hola", "Hola!", "buenas tardes", "hola, ¿cómo estás?", "buenos días"):
            with self.subTest(texto=texto):
                self.assertTrue(conductor.es_solo_saludo(texto))
        for texto in ("hola, quiero pintar la sala", "Ana Prueba", "3001112233", "sí", "__contacto_si__", ""):
            with self.subTest(texto=texto):
                self.assertFalse(conductor.es_solo_saludo(texto))

    def test_validador_quita_ayuda_hoy(self):
        self.assertEqual(vd.quitar_saludo("Listo, anotado. ¿En qué podemos ayudarte hoy?"), "Listo, anotado.")
        self.assertEqual(vd.quitar_saludo("Claro. ¿En qué te puedo ayudar hoy?"), "Claro.")

    def test_validar_lo_quita_tras_el_primer_turno(self):
        import json
        salida_modelo = json.dumps(salida("Con gusto te cuento. ¿En qué podemos ayudarte hoy?"))
        from apps.chatbot.engine import conductor_estado as ce
        estado = {**ce.nuevo(), "turnos": 2}
        revision = vd.validar(salida_modelo, estado, "gracias", {"acciones": ("responder",)})
        self.assertEqual(revision.plan["respuesta"], "Con gusto te cuento.")
        self.assertIn(vd.SALUDO_A_MITAD, revision.descartadas)


class ConversacionTests(TestCase):
    def setUp(self):
        cd.reiniciar()
        self.addCleanup(cd.reiniciar)

    def _conv(self, previos: list):
        ctx, falso_ctx = motor.entorno("ninguno"), activo(MODELO)
        ctx.__enter__()
        falso = falso_ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        self.addCleanup(falso_ctx.__exit__, None, None, None)
        conv = mc.Conversador(self.client, contador=lambda: falso.llamadas)
        for m in previos:
            conv.di(m)
        return conv

    # -- Parte 1 -----------------------------------------------------------
    def test_nombre_una_sola_vez(self):
        conv = self._conv([e.SALA, "Sí, sigamos", "Acepto"])
        t = conv.di(DUDA_NOMBRE)
        self.assertEqual(t["reply"], "Entiendo. " + PIDE_NOMBRE)

    def test_telefono_y_correo_una_sola_vez(self):
        conv = self._conv([e.SALA, "Sí, sigamos", "Acepto", "Ana Prueba"])
        t = conv.di(DUDA_CELULAR)
        self.assertEqual(t["reply"], "Claro. " + PIDE_CELULAR)
        conv.di("3001112233")
        t = conv.di(DUDA_CORREO)
        self.assertEqual(t["reply"], "Por supuesto. " + PIDE_CORREO)

    # -- Parte 2 -----------------------------------------------------------
    def test_saludo_retoma_el_paso_sin_modelo(self):
        conv = self._conv([e.SALA, "Sí, sigamos", "Acepto"])
        t = conv.di("hola")
        self.assertEqual(t["reply"], cfg.SALUDO_EN_DATOS + "para que nuestro equipo te contacte, ¿cuál es tu nombre "
                                                           "completo?")
        self.assertEqual(t["conductor"], 0)
        conv.di("Ana Prueba")
        t = conv.di("buenas tardes")
        self.assertEqual(t["reply"], cfg.SALUDO_EN_DATOS + "¿cuál es tu número de celular de contacto?")
        self.assertEqual(conv.sesion().datos["nombre"], "Ana Prueba")  # «buenas tardes» no es un nombre

    def test_saludo_repetido_siempre_retoma(self):
        conv = self._conv([e.SALA, "Sí, sigamos", "Acepto"])
        for _ in range(2):
            t = conv.di("hola")
            self.assertTrue(t["reply"].endswith("¿cuál es tu nombre completo?"), t["reply"])

    # -- Parte 3 -----------------------------------------------------------
    def test_contacto_agrega_servicio_y_retoma_la_autorizacion(self):
        conv = self._conv([e.SALA, e.PERSONA, "Que me contacten"])
        t = conv.di(FACHADA)
        self.assertIn("lo agregué a tu solicitud", t["reply"])
        self.assertIn("¿me autorizas a guardar tu nombre y tu celular?", t["reply"])
        self.assertNotIn(cfg.PREGUNTA_SEGUIR, t["reply"])
        self.assertEqual(t["botones"], ["Acepto", "No acepto"])
        t = conv.di("Acepto")
        self.assertIn("nombre y apellido", t["reply"])

    def test_contacto_precio_y_retoma_el_nombre(self):
        conv = self._conv([e.SALA, e.PERSONA, "Que me contacten", "Acepto"])
        t = conv.di(PRECIO)
        self.assertIn("$", t["reply"])
        self.assertTrue(t["reply"].endswith("¿cuál es tu nombre y apellido?"), t["reply"])
        self.assertNotIn(cfg.PREGUNTA_SEGUIR, t["reply"])
        self.assertEqual(t["botones"], ["Ya no, gracias"])
        t = conv.di("Ana Prueba")
        self.assertIn("¿A qué número de celular te pueden llamar?", t["reply"])  # el flujo siguió abierto

    def test_contacto_servicio_ya_anotado_retoma_el_celular(self):
        conv = self._conv([e.SALA, e.PERSONA, "Que me contacten", FACHADA, "Acepto", "Ana Prueba"])
        t = conv.di(FACHADA)
        self.assertEqual(t["reply"], "Eso ya lo tengo anotado en tu solicitud: la pintura exterior. ¿A qué número "
                                     "de celular te pueden llamar?")
        t = conv.di("3001112233")
        self.assertIn("te va a contactar", t["reply"])

    def test_sin_eco(self):
        conv = self._conv([e.SALA, e.PERSONA, "Que me contacten"])
        t = conv.di(FACHADA)
        self.assertEqual(eco(FACHADA, t["reply"]), set())


class _Conv:
    """Lo mínimo de Conversador para revisar_final."""

    def __init__(self, turnos):
        self.turnos = turnos

    def estado(self):
        return {}

    def solicitud(self):
        return None

    def enviada(self):
        return False


class PreguntaConTests(SimpleTestCase):
    def test_cualquier_redaccion(self):
        espera = {"pregunta_con": {"no entiendo#2": "nombre completo"}}
        for reply in ("¿Me dices tu nombre completo?", "Te explico. ¿Cuál es tu Nombre Completo?",
                      "Sigo aquí. Para avanzar, ¿me compartes tu nombre completo, por favor?"):
            with self.subTest(reply=reply):
                turnos = [{"cliente": "no entiendo", "reply": "x"}, {"cliente": "no entiendo", "reply": reply}]
                self.assertEqual(mc.revisar_final(espera, _Conv(turnos)), [])

    def test_falla_si_no_lo_pregunta(self):
        espera = {"pregunta_con": {"no entiendo": "nombre completo"}}
        for reply in ("Te entiendo.", "Tu nombre completo es importante. ¿Seguimos?"):
            with self.subTest(reply=reply):
                fallas = mc.revisar_final(espera, _Conv([{"cliente": "no entiendo", "reply": reply}]))
                self.assertEqual(len(fallas), 1, fallas)
