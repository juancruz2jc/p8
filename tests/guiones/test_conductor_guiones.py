# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_conductor_guiones.py
# -----------------------------------------------------------------------------
# GUIONES DEL MODO CONDUCTOR (docs/modo_conductor.md, 9b). Conversaciones
# completas por la API del widget, con LLM_MODO="conductor" y salidas
# simuladas realistas del modelo en cada turno de texto libre
# (tests/guiones/conductor_falso.py; sin red). Las tres conversaciones salen
# de docs/evidencias: el canal de 6 m (canaletas), las puertas (repello) y
# la C27 (tests/guiones/test_g27_conversacion.py).
# Cada guion afirma: un dato dicho una vez no se pregunta de nuevo; ninguna
# pregunta se repite seguida; sin bucle tras pedir una persona o despedirse;
# una queja no se consume como respuesta de un paso; el pin del mapa es un
# evento (no llega al modelo). Además, el arnés (motor.Cliente) verifica
# I1–I4 en CADA turno.
# Probar: python manage.py test tests.guiones.test_conductor_guiones --parallel 1
# =============================================================================
from django.test import TestCase

from apps.chatbot.engine import conductor_estado as ce
from apps.chatbot.engine import conductor_modos as modos
from apps.chatbot.engine import conductor_validador as vd
from apps.chatbot.engine import router
from apps.chatbot.models import ChatSession
from tests.guiones import motor
from tests.guiones.conductor_falso import act, activo, salida

PIDE_MEDIDA = vd.PIDE_CAMPO["medida"]


def _estado(cliente) -> dict:
    sesion = router._cargar_sesion_fsm(ChatSession.objects.get(session_id=cliente.session_id))
    return ce.de_capa(sesion.capa)


def _sesion(cliente):
    return router._cargar_sesion_fsm(ChatSession.objects.get(session_id=cliente.session_id))


def _franja(cliente):
    """El valor de la primera franja del selector de la agenda (o None)."""
    selector = cliente.selector or {}
    for grupo in selector.get("groups") or []:
        for opcion in grupo.get("options") or []:
            if opcion.get("value"):
                return opcion["value"]
    return None


def transcripcion(turnos) -> str:
    salto = chr(10)
    return salto + salto.join(f"  C: {t['cliente'][:70]}{salto}  A: {t['reply'][:160]}" for t in turnos)


class Afirmaciones:
    def sin_pregunta_repetida(self, turnos):
        for antes, despues in zip(turnos, turnos[1:]):
            a, b = vd.pregunta_final(antes["reply"]), vd.pregunta_final(despues["reply"])
            self.assertFalse(vd.misma_pregunta(a, b), f"pregunta repetida: «{despues['reply']}»"
                             + transcripcion(turnos))

    def no_vuelve_a_pedir_medida(self, turnos, desde: int):
        for t in turnos[desde:]:
            pregunta = vd.pregunta_final(t["reply"])
            self.assertFalse(PIDE_MEDIDA.search(pregunta), f"volvió a pedir la medida: «{t['reply']}»")
            self.assertNotIn("área aproximada", t["reply"])

    def sin_preguntas_tras(self, turnos, desde: int):
        for t in turnos[desde:]:
            self.assertFalse(vd.campos_preguntados(vd.pregunta_final(t["reply"])),
                             f"resurgió una pregunta de datos: «{t['reply']}»")


# ---------------------------------------------------------------------------
# Guion 1: el canal de 6 m (docs/evidencias/mas_conversaciones_molestias.txt)
# ---------------------------------------------------------------------------
CANAL = {
    "hola necesito saber cuanto cuesta arreglar la canal de mi casa": salida(
        "Claro, te ayudo con el arreglo de la canal de tu casa. El valor exacto lo da la visita técnica, que es "
        "gratis.", "preguntar_dato", "medida", [act("servicio", "arreglar la canal", "arreglar la canal")]),
    "son como 6 metros": [
        # Primero la mide en m² (una canal es lineal): el validador la descarta
        # y el reintento NO hace falta (la respuesta es válida); la segunda vez
        # ya llega en metros lineales.
        salida("Perfecto, anoto la canal.", "responder", "", [act("medida", 6, "6 metros", unidad="m2")]),
    ],
    "son 6 metros de canal": salida(
        "Perfecto, anoto unos 6 metros lineales de canal.", "pedir_consentimiento", "",
        [act("medida", 6, "6 metros", unidad="ml")]),
    "ya te dije": salida(
        "Tienes razón, perdona: ya tengo la canal de unos 6 metros.", "pedir_consentimiento", "",
        [act("medida", 8, "ya te dije", unidad="ml")]),
    "¿El día de la visita tengo que estar en la casa?": salida(
        "Sí, lo ideal es que estés o que alguien abra para que el técnico vea la canal; tu visita ya quedó "
        "agendada.", "responder"),
}


class GuionCanalTests(Afirmaciones, TestCase):
    def test_canal_de_6_metros(self):
        with motor.entorno("ninguno") as modelo, activo(CANAL) as falso:
            c = motor.Cliente(self, modelo)
            c.di("Hola")
            t = c.di("hola necesito saber cuanto cuesta arreglar la canal de mi casa")
            # Canal: la medida se pide en metros de largo, nunca en m².
            self.assertIn("metros de largo", t["reply"])
            self.assertNotIn("m²", t["reply"])
            c.di("son como 6 metros")
            self.assertIn(vd.LINEAL_EN_M2, [r["motivo"] for r in _estado(c)["rechazos"]])
            t = c.di("son 6 metros de canal")
            medida = ce.servicio_actual(_estado(c))["medida"]
            self.assertEqual(medida["valor"], {"valor": 6.0, "unidad": "ml"})
            self.assertEqual(medida["origen"], ce.DICHO)
            desde_medida = len(c.turnos) - 1
            # Queja: no se consume como paso (el modelo intentó cambiar la medida).
            antes = _estado(c)
            t = c.di("ya te dije")
            despues = _estado(c)
            self.assertEqual(ce.servicio_actual(despues)["medida"], ce.servicio_actual(antes)["medida"])
            self.assertIn(vd.QUEJA_NO_AVANZA, [r["motivo"] for r in despues["rechazos"]])
            c.di("Cotizar ese trabajo")
            c.di("Ir a la cotización")
            c.di("Acepto")
            # El pin del mapa es un evento: no llega al modelo.
            llamadas = falso.llamadas
            c.di("ubicacion:2.4448,-76.6147")
            self.assertEqual(falso.llamadas, llamadas, "el pin del mapa no va al modelo")
            for mensaje in ("Sí, es correcto", "Urbana", "no", "en 20 dias", "Alisson Becker", "3134576802",
                            "alisson@example.com", "Confirmar mis datos"):
                c.di(mensaje)
            franja = _franja(c)
            if franja:
                c.di(franja)
                self.assertTrue(_sesion(c).finalizada)
                self.assertEqual(_estado(c)["modo"], modos.ENVIADA)
                # Escrito igual que el botón a la vista: es el clic (cifras del sistema).
                llamadas = falso.llamadas
                c.di("¿Cuánto saldría todo?")
                self.assertEqual(falso.llamadas, llamadas)
                t = c.di("¿El día de la visita tengo que estar en la casa?")
                self.assertEqual(falso.mensajes[-1], "¿El día de la visita tengo que estar en la casa?")
                # El modelo conoce la visita agendada y su fecha; no pide datos.
                solicitud = falso.entradas[-1]["ESTADO"]["solicitud"]
                self.assertTrue(solicitud["visita_agendada"]["valor"])
                self.assertTrue(solicitud["visita_fecha"]["valor"])
            despedida = len(c.turnos)
            c.di("Eso es todo, gracias")
            c.di("ok")
            self.assertEqual(_estado(c)["modo"], modos.CERRADA)
            self.sin_preguntas_tras(c.turnos, despedida)
            self.no_vuelve_a_pedir_medida(c.turnos, desde_medida)
            self.sin_pregunta_repetida(c.turnos)
            self.assertEqual(falso.sin_guion, [])


# ---------------------------------------------------------------------------
# Guion 2: las puertas (repello; docs/evidencias/mas_conversaciones_molestias.txt)
# ---------------------------------------------------------------------------
PUERTAS = {
    "quiero saber por cuanto me sale repellar las paredes de mi casa": salida(
        "Con gusto: el repello de las paredes de tu casa se cotiza en la visita técnica, que es gratis.",
        "preguntar_dato", "medida", [act("servicio", "repellar las paredes", "repellar las paredes")]),
    "no se las medidas": salida(
        "Tranquilo, no hace falta: las medidas las tomamos en la visita.", "responder", "",
        [act("medida", "no_se", "no se las medidas")]),
    "pero ya te dije que no se las medidas y por que me preguntas de puertas ventanas y eso si no te pregunte "
    "nada de eso": salida(
        "Tienes razón, perdona: no te pregunto más por medidas ni por puertas o ventanas. Lo que quieres es el "
        "repello de las paredes de tu casa.", "responder"),
    "bueno y ya te dije que es lo que quiiero": salida(
        "Sí: el repello de las paredes de tu casa. Si quieres, dejo lista tu solicitud de visita.",
        "pedir_consentimiento"),
    "yo no quiero eso": salida(
        "Entendido, no te lo vuelvo a ofrecer. Aquí sigo si quieres saber algo más del repello.", "responder"),
}


class GuionPuertasTests(Afirmaciones, TestCase):
    def test_puertas_y_repello(self):
        with motor.entorno("ninguno") as modelo, activo(PUERTAS) as falso:
            c = motor.Cliente(self, modelo)
            c.di("Hola")
            c.di("quiero saber por cuanto me sale repellar las paredes de mi casa")
            c.di("no se las medidas")
            medida = ce.servicio_actual(_estado(c))["medida"]
            self.assertTrue(medida["valor"]["pendiente_visita"])
            desde_medida = len(c.turnos) - 1
            t = c.di("pero ya te dije que no se las medidas y por que me preguntas de puertas ventanas y eso si no "
                     "te pregunte nada de eso")
            self.assertNotIn("puertas", vd.pregunta_final(t["reply"]))
            c.di("bueno y ya te dije que es lo que quiiero")
            c.di("yo no quiero eso")
            self.assertEqual(len(_estado(c)["servicios"]), 1, "una respuesta nunca duplica el servicio")
            # Pedir una persona: la escalera de contacto (reglas); después, sin bucle.
            persona = len(c.turnos)
            c.di("quiero hablar con una persona")
            self.assertEqual(_estado(c)["modo"], modos.CONTACTO)
            c.di("gracias")
            c.di("ok")
            self.sin_preguntas_tras(c.turnos, persona + 1)
            self.no_vuelve_a_pedir_medida(c.turnos, desde_medida)
            self.sin_pregunta_repetida(c.turnos)
            self.assertEqual(falso.sin_guion, [])


# ---------------------------------------------------------------------------
# Guion 4: conversación real del 5-dic (canal en Popayán, nube)
# ---------------------------------------------------------------------------
REAL = {
    "Quiero arreglar el canal de mi casa": salida(
        "¡Claro! Te ayudo con el arreglo del canal.", "preguntar_dato", "medida",
        [act("servicio", "arreglar el canal", "arreglar el canal")]),
    # El modelo real pidió aquí el barrio: el código quita esa pregunta y
    # sigue el paso obligatorio (la autorización, con el botón «Cotizar»).
    "de 6 metros de largo": salida(
        "¡Perfecto! ¿En qué barrio o ciudad está la propiedad?", "preguntar_dato", "ubicacion",
        [act("medida", 6, "6 metros de largo", unidad="ml")]),
    "no": salida("Listo, sin problema.", "pedir_consentimiento"),
    "pero si ya te dije, no entiendo de que hablas": salida(
        "Disculpa la confusión: solo falta que marques en el mapa dónde es la obra.", "responder"),
}


class GuionRealTests(Afirmaciones, TestCase):
    def test_canal_en_popayan_sin_pedir_datos_antes_de_tiempo(self):
        with motor.entorno("ninguno") as modelo, activo(REAL) as falso:
            c = motor.Cliente(self, modelo)
            c.di("hi")
            c.di("Quiero arreglar el canal de mi casa")
            t = c.di("de 6 metros de largo")
            self.assertNotIn("barrio", t["reply"])
            self.assertIn("Cotizar ese trabajo", t["botones"])
            # «no» responde a la pregunta del modelo: lo entiende el modelo,
            # sin «¿Qué trabajo tienes en mente?».
            t = c.di("no")
            self.assertEqual(falso.mensajes[-1], "no")
            self.assertNotIn("trabajo tienes en mente", t["reply"])
            c.di("Cotizar ese trabajo")
            c.di("Ir a la cotización")
            t = c.di("Acepto")
            # En el paso del mapa el modelo responde, sin volver a pedir la
            # autorización y con el mapa a la vista.
            t = c.di("pero si ya te dije, no entiendo de que hablas")
            self.assertNotIn("Autorizas", t["reply"])
            self.assertTrue(c.selector, "el mapa del paso sigue a la vista")
            self.sin_pregunta_repetida(c.turnos)
            self.no_vuelve_a_pedir_medida(c.turnos, 2)


# ---------------------------------------------------------------------------
# Guion 3: C27 (tests/guiones/test_g27_conversacion.py)
# ---------------------------------------------------------------------------
C27 = {
    "Tengo una casa de dos pisos y quiero pintarla, por cuanto me saldría eso?": salida(
        "Con gusto te ayudo con la pintura de tu casa de dos pisos. El precio exacto lo da la visita técnica, que "
        "es gratis.", "preguntar_dato", "medida", [act("servicio", "pintar la casa", "quiero pintarla")]),
    "Dame un esstimado": salida(
        "Te entiendo. Sin ver la obra no damos cifras: con las medidas aproximadas el equipo te prepara la "
        "cotización en la visita.", "responder"),
    "O sea, ustedes no me dan precios aquí?": salida(
        "Así es: por aquí no damos precios, porque cada obra cambia; en la visita técnica gratuita te dan el "
        "valor exacto.", "responder"),
    "Pues es una casa de dos pisos, las paredes miden de alto 4 metros y de ancho unos 15 metros, también "
    "quisiera la fachada que es de unos 8 metros de alto y 15 de ancho aprox": salida(
        "Perfecto, anoto paredes de unos 60 m² y fachada de unos 120 m², aproximados.", "pedir_consentimiento", "",
        [act("medida", 180, "4 metros y de ancho unos 15 metros", unidad="m2")]),
    "Pintarlas": salida(
        "Listo: pintura de paredes y fachada. El técnico define en la visita si hace falta estuco o resane.",
        "pedir_consentimiento"),
    "Explícame cada opción por favor": salida(
        "Claro: el estuco alisa la pared antes de pintar y el resane tapa grietas pequeñas. Si no sabes cuál, lo "
        "define el técnico en la visita.", "responder"),
    "No sé que es eso de las opciones": salida(
        "No te preocupes: no tienes que elegir nada técnico. El técnico lo define en la visita.", "responder"),
    "No puedo responder porque te digo que no sé que significa todo eso": salida(
        "Tienes razón, perdona. No necesitas responder eso: lo define el técnico en la visita. Si prefieres, una "
        "persona del equipo te contacta.", "ofrecer_persona"),
}


class GuionC27Tests(Afirmaciones, TestCase):
    def test_c27_en_modo_conductor(self):
        with motor.entorno("ninguno") as modelo, activo(C27) as falso:
            c = motor.Cliente(self, modelo)
            c.di("Quiero a un asesor")
            self.assertEqual(_estado(c)["modo"], modos.CONTACTO)
            c.di("Prefiero contarte aquí")
            for mensaje in list(C27)[:4]:
                c.di(mensaje)
            desde_medida = len(c.turnos) - 1
            self.assertTrue(ce.sabe(_estado(c), "medida"), transcripcion(c.turnos) + str(_estado(c)))
            for mensaje in list(C27)[4:]:
                c.di(mensaje)
            # La queja final no avanza nada y no repite la pregunta.
            self.assertEqual(len(_estado(c)["servicios"]), 1)
            self.no_vuelve_a_pedir_medida(c.turnos, desde_medida)
            self.sin_pregunta_repetida(c.turnos)
            self.assertEqual(falso.sin_guion, [])
            # Ningún turno espera de más: todo el texto libre fue al modelo (falso).
            self.assertTrue(all(t["segundos"] < 3 for t in c.turnos))
