# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n34.py
# -----------------------------------------------------------------------------
# Pruebas N34 (sin red; modelo simulado). La tercera «no entiendo» en la toma
# de datos: el texto fijo MOLESTIA_TERCERA va solo, con el botón de persona.
# En el turno inmediato: «sí» / «claro» / «que me contacten» -> el contacto
# con una persona (directo a sus datos, sin repetir el consentimiento); «no»
# -> «Listo, seguimos aquí.» + la pregunta del paso, sin modelo; cualquier
# otra cosa -> respuesta normal del paso. En el celular y el correo no se
# ofrece la persona (N14), así que ahí no aparece el texto fijo; en la
# referencia tampoco (texto libre, lo atiende el flujo de siempre).
# Correr: python manage.py test tests.guiones.test_n34 --parallel 1
# =============================================================================
from apps.chatbot.engine import conductor
from apps.chatbot.engine import conductor_config as cfg
from tests.guiones.caminos import escenarios as e
from tests.guiones.caminos import motor_caminos as mc
from tests.guiones.test_n30 import _Conversacion

INICIO = [e.SALA, "Sí, sigamos", "Acepto"]
TRES = ["no entiendo"] * 3
# Pasos abiertos donde se ofrece la persona: (lo que hay que decir antes, texto de su pregunta).
PASOS = {
    "nombre": ([], "nombre completo"),
    "zona": ([mc.NOMBRE, mc.CELULAR, mc.CORREO, mc.PIN, "Sí, es correcto"], "urbana o rural"),
}
# La referencia no está: es texto libre y «no entiendo» lo atiende el flujo de
# siempre («Perdón por la confusión…» + la pregunta), sin la guarda de molestia.


class TextoFijoTests(_Conversacion):
    def _hasta_el_texto_fijo(self, antes, extra):
        conv = self.charla(INICIO + antes + TRES + extra)
        fijo = conv.turnos[len(INICIO) + len(antes) + 2]
        self.assertEqual(fijo["reply"], cfg.MOLESTIA_TERCERA)
        self.assertEqual(fijo["botones"], ["Prefiero hablar con una persona"])
        return conv

    def test_si_lleva_al_contacto(self):
        for paso, (antes, _) in PASOS.items():
            for si in ("sí", "si", "sí por favor", "claro", "que me contacten"):
                with self.subTest(paso=paso, si=si):
                    conv = self._hasta_el_texto_fijo(antes, [si])
                    turno = conv.turnos[-1]
                    self.assertEqual(turno["modo"], "contacto_con_persona", turno["reply"])
                    self.assertNotIn("Autorizas", turno["reply"])
                    self.assertNotIn("Cuéntame en una frase", turno["reply"])  # directo, sin el paso intermedio
                    self.assertEqual(turno["conductor"], 0)

    def test_si_reutiliza_los_datos(self):
        antes, _ = PASOS["zona"]
        conv = self._hasta_el_texto_fijo(antes, ["sí"])
        self.assertIn("te va a contactar al +57" + mc.CELULAR, conv.turnos[-1]["reply"])

    def test_no_retoma_el_paso(self):
        for paso, (antes, pregunta) in PASOS.items():
            with self.subTest(paso=paso):
                conv = self._hasta_el_texto_fijo(antes, ["no"])
                turno = conv.turnos[-1]
                self.assertTrue(turno["reply"].startswith(conductor.SEGUIMOS_AQUI), turno["reply"])
                self.assertIn(pregunta, turno["reply"].lower())
                self.assertEqual(turno["conductor"], 0)
                self.assertEqual(turno["origen"], "reglas")

    def test_otra_respuesta_es_del_paso(self):
        conv = self._hasta_el_texto_fijo([], [mc.NOMBRE])
        self.assertIn("celular", conv.turnos[-1]["reply"])
        self.assertEqual(conv.sesion().datos.get("nombre"), mc.NOMBRE)

    def test_la_marca_vale_un_turno(self):
        conv = self._hasta_el_texto_fijo([], ["¿y eso por qué?", "sí"])
        self.assertNotEqual(conv.turnos[-1]["modo"], "contacto_con_persona", conv.turnos[-1]["reply"])

    def test_celular_y_correo_sin_texto_fijo(self):
        for antes in ([mc.NOMBRE], [mc.NOMBRE, mc.CELULAR]):
            with self.subTest(antes=antes):
                conv = self.charla(INICIO + antes + TRES)
                for t in conv.turnos[-3:]:
                    self.assertNotIn(cfg.MOLESTIA_TERCERA, t["reply"])
                    self.assertNotIn("una persona", t["reply"])
