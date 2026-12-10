# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n50.py
# -----------------------------------------------------------------------------
# N50 (sin red, modelo simulado): CUÁNDO aparece la encuesta de satisfacción,
# conversando por la API real del widget (tests/guiones/caminos/motor_caminos.py
# devuelve turno["encuesta"]).
# - Después del envío: «Eso es todo, gracias», «no», «gracias», el cierre
#   tras «Ningún horario me sirve» -> momento «despues_de_envio», una vez.
# - Sin envío: «solo quería información», «ya no quiero cotizar», abandono
#   en la toma de datos -> «cierre_sin_envio» solo con 3+ mensajes del cliente.
# - No aparece si la sesión ya respondió ni dos veces en la misma sesión.
# - Guion completo: envío, cierre, tarjeta y respuesta de la encuesta.
# Probar: python manage.py test tests.guiones.test_n50 --parallel 1
# =============================================================================
import json

from apps.chatbot.models import ChatSession, EncuestaSatisfaccion
from tests.guiones.caminos import escenarios as e
from tests.guiones.caminos import motor_caminos as mc
from tests.guiones.test_n30 import _Conversacion

HASTA_ENVIO = [e.SALA, "Sí, sigamos"] + list(mc.PASOS_DATOS) + [mc.VISITA]
DESPUES = "despues_de_envio"
SIN_ENVIO = "cierre_sin_envio"


def _ofertas(conv) -> list:
    return [(i, t["encuesta"]["momento"]) for i, t in enumerate(conv.turnos) if t.get("encuesta")]


class TrasElEnvioTests(_Conversacion):
    def test_cierres_tras_el_envio(self):
        for cierre in ("Eso es todo, gracias", "no", "gracias", "__fin_conversacion__"):
            with self.subTest(cierre=cierre):
                conv = self.charla(HASTA_ENVIO + [cierre])
                self.assertTrue(conv.turnos[-2]["reply"])
                self.assertEqual(_ofertas(conv), [(len(conv.turnos) - 1, DESPUES)], conv.turnos[-1]["reply"])

    def test_cierre_tras_ningun_horario(self):
        for cierre in ("no ya bien", "gracias, eso era todo", "Eso es todo, gracias"):
            with self.subTest(cierre=cierre):
                conv = self.charla([e.SALA, "Sí, sigamos"] + list(mc.PASOS_DATOS) + ["__sin_horario__", cierre])
                self.assertTrue(ChatSession.objects.get(session_id=conv.session_id).inquiries.exists())
                self.assertEqual(_ofertas(conv), [(len(conv.turnos) - 1, DESPUES)], conv.turnos[-1]["reply"])

    def test_una_sola_vez_por_sesion(self):
        conv = self.charla(HASTA_ENVIO + ["Eso es todo, gracias", "gracias", "quiero pintar también la fachada",
                                          "no, eso es todo", "chao"])
        self.assertEqual([m for _, m in _ofertas(conv)], [DESPUES])

    def test_la_tarjeta_va_aparte_del_cierre(self):
        conv = self.charla(HASTA_ENVIO + ["Eso es todo, gracias"])
        ultimo = conv.turnos[-1]
        # La respuesta de cierre no trae la pregunta de la encuesta ni otra pregunta pendiente.
        self.assertNotIn("calificar", ultimo["reply"].lower())
        self.assertNotIn("?", ultimo["reply"].split("\n")[-1])
        self.assertEqual(ultimo["encuesta"], {"momento": DESPUES})


class SinEnvioTests(_Conversacion):
    def test_solo_queria_informacion_con_tres_mensajes(self):
        conv = self.charla(["hola", e.SALA, "solo quería información"])
        self.assertEqual(_ofertas(conv), [(2, SIN_ENVIO)], conv.turnos[-1]["reply"])

    def test_ya_no_quiero_cotizar(self):
        conv = self.charla(["hola", e.SALA, "ya no quiero cotizar"])
        self.assertEqual(_ofertas(conv), [(2, SIN_ENVIO)], conv.turnos[-1]["reply"])

    def test_abandono_en_la_toma_de_datos(self):
        conv = self.charla([e.SALA, "Sí, sigamos", "Acepto", mc.NOMBRE, "ya no quiero seguir"])
        self.assertFalse(ChatSession.objects.get(session_id=conv.session_id).inquiries.exists())
        self.assertEqual(_ofertas(conv), [(4, SIN_ENVIO)], conv.turnos[-1]["reply"])

    def test_menos_de_tres_mensajes_no(self):
        for mensajes in ([e.SALA, "solo quería información"], [e.SALA, "ya no quiero cotizar"], ["chao"]):
            with self.subTest(mensajes=mensajes):
                conv = self.charla(mensajes)
                self.assertEqual(_ofertas(conv), [])

    def test_conversacion_normal_no(self):
        conv = self.charla([e.SALA, "Sí, sigamos", "Acepto", mc.NOMBRE, mc.CELULAR])
        self.assertEqual(_ofertas(conv), [])


class YaRespondidaTests(_Conversacion):
    def test_por_el_enlace_antes_del_cierre(self):
        conv = self.charla(["hola", e.SALA])
        r = self.client.post("/chatbot/api/encuesta/", json.dumps({
            "session_id": conv.session_id, "calificacion": 8, "recomendaria": "si", "momento": "enlace_del_pie"}),
            content_type="application/json")
        self.assertEqual(r.status_code, 201)
        with mc_entorno(self) as charla:
            charla(conv, "solo quería información")
        self.assertIsNone(conv.turnos[-1]["encuesta"])
        estado = self.client.get(f"/chatbot/api/estado/?session_id={conv.session_id}").json()
        self.assertTrue(estado["encuesta_respondida"])


class GuionCompletoTests(_Conversacion):
    def test_envio_cierre_tarjeta_y_respuesta(self):
        conv = self.charla(HASTA_ENVIO + ["Eso es todo, gracias"])
        self.assertEqual(conv.turnos[-1]["encuesta"], {"momento": DESPUES})
        r = self.client.post("/chatbot/api/encuesta/", json.dumps({
            "session_id": conv.session_id, "calificacion": 9, "recomendaria": "si",
            "observaciones": "Muy claro <b>todo</b>", "momento": DESPUES}), content_type="application/json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["reply"], "¡Gracias por tu opinión! Nos ayuda a mejorar.")
        encuesta = EncuestaSatisfaccion.objects.get(sesion__session_id=conv.session_id)
        self.assertEqual((encuesta.calificacion, encuesta.recomendaria, encuesta.momento), (9, "si", DESPUES))
        self.assertIsNotNone(encuesta.solicitud)
        self.assertEqual(encuesta.mensajes_cliente, len(conv.turnos))
        # Segunda encuesta para la misma sesión: rechazada.
        r2 = self.client.post("/chatbot/api/encuesta/", json.dumps({
            "session_id": conv.session_id, "calificacion": 2, "recomendaria": "no", "momento": DESPUES}),
            content_type="application/json")
        self.assertEqual(r2.status_code, 409)


class mc_entorno:
    """Sigue una conversación ya empezada con el mismo entorno de _Conversacion."""

    def __init__(self, test):
        self.test = test

    def __enter__(self):
        from tests.guiones import motor
        from tests.guiones.conductor_falso import activo
        self._m = motor.entorno("ninguno")
        self._m.__enter__()
        self._a = activo({})
        self._a.__enter__()
        return lambda conv, texto: conv.di(texto)

    def __exit__(self, *exc):
        self._a.__exit__(*exc)
        self._m.__exit__(*exc)
