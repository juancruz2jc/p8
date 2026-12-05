# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_g25_reparacion.py
# -----------------------------------------------------------------------------
# Guion G25 (dic-2026): la conversación real en que el modelo local agotó el
# plazo, el cortacircuitos se abrió y el chat inventó un «baño», perdió la
# pintura y repitió «¿Qué trabajo tienes en mente?» ante cada queja.
#   G25Tests              el guion con el falso "local_vence_2" (vence el plazo
#                         en las 2 primeras llamadas) y con el modelo caído y
#                         el circuito abierto desde el inicio. Afirma la
#                         DECISIÓN de cada turno (nivel, intención, acción,
#                         llamada al modelo) y la ficha, no solo el texto.
#   MatrizPreguntasTests  20 preguntas de la empresa con palabras de servicios:
#                         ninguna abre un trabajo ni toca la ficha.
#   MatrizCorreccionesTests 15 correcciones: quitan SOLO lo corregido.
#   MatrizSocialTests     15 frases sociales: al instante (sin modelo), cortas,
#                         sin repetir la pregunta del turno anterior; a mitad
#                         de un paso, la pregunta y sus botones quedan igual.
# Todo con proveedores falsos (tests/guiones/motor.py): nunca la nube ni Ollama.
# Frase nueva para una matriz: agrégala a su tupla (y, si falla, la regla en
# engine/reparacion.py o engine/pregunta_empresa.py).
# =============================================================================
import re

from django.test import TestCase

from apps.chatbot.engine import ayuda_turno, circuito_modelo, conocimiento, idea_primero
from tests.guiones import motor
from tests.guiones.test_sin_eco import eco

PREGUNTA_T8 = ("Quisiera saber si ustedes hacen varios servicios o solo uno y el tema de cotización cómo "
               "se maneja?")
G25 = ["Hola", "como estas?", "Tengo una idea", "Pintar las paredes de mi casa", "ok",
       "Quiero hablar con un asesor", "Prefiero contarte aquí", PREGUNTA_T8,
       "No te hablé de ningún baño", "ok", "Nada que ver", "No me entiendes", "Ya te lo dije",
       "No me entiendes", "Nada que ver"]
PINTURA = "pendiente:pintura_interior"
TRABAJO_ABIERTO = ("pendiente:", "cola:", "servicio:", "en_curso:")


def _preguntas(texto: str) -> list:
    return re.findall(r"¿[^?¿]*\?", texto or "")


def _trabajos(ficha: list) -> list:
    return [i for i in ficha if i.startswith(TRABAJO_ABIERTO)]


class G25Tests(TestCase):

    def correr(self, proveedor: str, abrir_circuito: bool = False) -> list:
        with motor.entorno(proveedor) as modelo:
            cliente = motor.Cliente(self, modelo)
            if abrir_circuito:
                circuito_modelo._global.update(abierto_hasta=circuito_modelo.ahora() + 600)
            for m in G25:
                cliente.di(m)
            return cliente.turnos

    def _verificar(self, turnos: list):
        t = {i + 1: turno for i, turno in enumerate(turnos)}
        # Cada turno deja su decisión registrada.
        for n, turno in t.items():
            with self.subTest(turno=n):
                d = turno["decision"]
                self.assertTrue({"nivel", "intencion", "accion", "llamada_modelo"} <= set(d), d)
                self.assertEqual(d["llamada_modelo"], turno["llamadas"] > 0)
                self.assertFalse(eco(turno["cliente"], turno["reply"]), turno["reply"])
        # T2: charla social al instante, nivel 1, sin modelo y sin la bienvenida.
        self.assertEqual(t[2]["llamadas"], 0)
        self.assertEqual((t[2]["decision"]["nivel"], t[2]["decision"]["intencion"]), (1, "charla_social"))
        self.assertNotEqual(t[2]["reply"], t[1]["reply"])
        self.assertFalse(set(_preguntas(t[2]["reply"])) & set(_preguntas(t[1]["reply"])))
        # T4: trabajo limpio por reglas (sin modelo); la pintura queda en la ficha.
        self.assertEqual(t[4]["llamadas"], 0)
        self.assertFalse(t[4]["decision"]["llamada_modelo"])
        self.assertIn(PINTURA, t[4]["ficha"])
        self.assertIn("Empaste y pintura", t[4]["botones"])
        # T5: «ok» a mitad del paso: acuse, la pregunta y sus botones quedan.
        self.assertEqual(t[5]["decision"]["intencion"], "charla_social")
        self.assertEqual(t[5]["botones"], t[4]["botones"])
        # T8: la pregunta de la empresa se responde con la base de conocimiento
        # (servicios + cómo se cotiza), sin «baño» en la ficha ni flujo nuevo.
        self.assertEqual((t[8]["decision"]["nivel"], t[8]["decision"]["accion"]), (2, "responder_kb"))
        self.assertEqual(set(t[8]["decision"]["entradas"]), {"servicios_ofrecidos", "como_cotizar"})
        self.assertTrue(motor.es_aprobado(t[8]["reply"]))
        self.assertNotIn("vamos con el baño", t[8]["reply"].lower())
        self.assertEqual(_trabajos(t[8]["ficha"]), [PINTURA])
        self.assertLessEqual(motor.palabras(t[8]["reply"]), 75)
        self.assertEqual(t[8]["botones"][:len(t[4]["botones"])], t[4]["botones"], "la pregunta de la pintura sigue")
        # T9: «no te hablé de ningún baño»: no hay baño; la pintura sigue.
        self.assertEqual(t[9]["decision"]["intencion"], "correccion")
        self.assertEqual(_trabajos(t[9]["ficha"]), [PINTURA])
        self.assertIn("pintura de las paredes", t[9]["reply"])
        self.assertNotIn("¿Qué tienes en mente?", t[9]["reply"])
        # T11-15: responden con lo anotado, sin repetir la misma pregunta; la
        # 2.ª queja seguida ofrece una persona; la 3.ª, el último recurso.
        quejas = [t[n] for n in range(11, 16)]
        for turno in quejas:
            self.assertEqual(turno["llamadas"], 0)
            self.assertEqual(turno["decision"]["intencion"], "reparacion")
            self.assertNotIn("¿Qué trabajo tienes en mente?", turno["reply"])
            self.assertIn("pintura de las paredes", turno["reply"])
            self.assertEqual(_trabajos(turno["ficha"]), [PINTURA])
        self.assertIn("¿Seguimos con eso o prefieres cambiarlo?", t[11]["reply"])
        self.assertEqual(t[12]["decision"]["accion"], "ofrecer_persona")
        self.assertIn("Que me contacten", t[12]["botones"])
        self.assertEqual(t[13]["decision"]["accion"], "ultimo_recurso")
        self.assertIn("WhatsApp", t[13]["reply"])
        todas = [p for turno in quejas for p in _preguntas(turno["reply"])]
        self.assertEqual(len(todas), len(set(todas)), "la misma pregunta no se repite")
        respuestas = [turno["reply"] for turno in quejas]
        self.assertEqual(len(respuestas), len(set(respuestas)))

    def test_g25_modelo_vence_dos_veces(self):
        turnos = self.correr("local_vence_2")
        self._verificar(turnos)
        # Ningún turno espera al modelo: los que antes gastaban la espera (T2,
        # T4) son reglas y la pregunta de T8 la responde la base de
        # conocimiento ANTES del modelo (nivel 2 antes del 3). Así una
        # respuesta genérica del modelo tampoco puede tapar la pregunta de la
        # pintura (pasaba cuando el falso ya respondía).
        self.assertEqual([i + 1 for i, t in enumerate(turnos) if t["llamadas"]], [])
        self.assertFalse(turnos[7]["decision"]["llamada_modelo"])

    def test_g25_circuito_abierto_desde_el_inicio(self):
        turnos = self.correr("local_lento", abrir_circuito=True)
        self._verificar(turnos)
        self.assertEqual(sum(t["llamadas"] for t in turnos), 0)

    def test_g25_sin_proveedor(self):
        self._verificar(self.correr("ninguno"))

    def test_circuito_se_abre_tras_dos_plazos(self):
        """El falso de G25 sí abre el cortacircuitos con dos textos libres
        seguidos que necesitan modelo, y el turno siguiente no espera."""
        with motor.entorno("local_vence_2") as modelo:
            cliente = motor.Cliente(self, modelo)
            for m in ("Hola", "Tengo una casa vieja y quisiera ver qué se le puede hacer, no sé por dónde empezar",
                      "La verdad está bastante deteriorada por dentro y por fuera, con humedad en varias partes"):
                cliente.di(m)
            self.assertTrue(cliente.turnos[-1]["circuito_abierto"])
            siguiente = cliente.di("Me gustaría arreglar lo que esté peor primero, no tengo mucho presupuesto")
            self.assertEqual(siguiente["llamadas"], 0)
            self.assertEqual(siguiente["motivo"], circuito_modelo.MOTIVO)


# ---------------------------------------------------------------------------
# Matrices (8c)
# ---------------------------------------------------------------------------
PREGUNTAS_EMPRESA = (
    "¿Ustedes hacen baños completos?",
    "¿Hacen pintura de fachadas?",
    "¿Cómo se maneja la cotización de un techo?",
    "¿Ustedes trabajan con drywall?",
    "¿Qué incluye la remodelación de una cocina?",
    "¿Hacen pisos en porcelanato?",
    "Quisiera saber si ustedes instalan ventanas",
    "¿Tienen garantía en los enchapes?",
    "¿Cuánto se demoran en pintar una casa?",
    "¿Trabajan impermeabilización de terrazas?",
    "¿Ustedes hacen cielos rasos en PVC?",
    "¿Cómo es el proceso para cambiar el piso?",
    "¿Hacen varios servicios o solo uno?",
    "¿La visita para ver el baño tiene costo?",
    "¿Ustedes llevan los materiales para el estuco?",
    "¿Qué servicios de plomería ofrecen?",
    "¿Hacen trabajos de soldadura en rejas?",
    "¿En cuánto tiempo entregan una cocina?",
    "¿Atienden en Timbío para arreglar techos?",
    "Quiero saber cómo manejan la cotización de las paredes y el piso",
)


class MatrizPreguntasTests(TestCase):
    """Ninguna pregunta de la empresa abre un trabajo por reglas (2a)."""

    def test_preguntas_no_abren_trabajo(self):
        for proveedor in ("ninguno", "local_caido"):
            for pregunta in PREGUNTAS_EMPRESA:
                with self.subTest(proveedor=proveedor, pregunta=pregunta), motor.entorno(proveedor) as modelo:
                    cliente = motor.Cliente(self, modelo)
                    cliente.di("Hola")
                    turno = cliente.di(pregunta)
                    self.assertEqual(_trabajos(turno["ficha"]), [], turno["reply"])
                    self.assertNotEqual(turno["decision"].get("intencion"), "idea_proyecto", turno["decision"])
                    self.assertFalse(re.search(r"\b(vamos con|listo, el|entendido: el|perfecto, vamos)\b",
                                               turno["reply"].lower()), turno["reply"])
                    self.assertFalse(eco(pregunta, turno["reply"]))

    def test_pregunta_a_mitad_de_un_trabajo_no_lo_cambia(self):
        with motor.entorno("ninguno") as modelo:
            cliente = motor.Cliente(self, modelo)
            for m in ("Hola", "Pintar las paredes de mi casa"):
                cliente.di(m)
            antes = cliente.turnos[-1]
            for pregunta in PREGUNTAS_EMPRESA[:6]:
                with self.subTest(pregunta=pregunta):
                    turno = cliente.di(pregunta)
                    self.assertEqual(_trabajos(turno["ficha"]), [PINTURA], turno["reply"])
                    self.assertEqual(turno["botones"][:len(antes["botones"])], antes["botones"])


BASE_DOS = ["Hola", "Quiero pintar las paredes de mi casa y remodelar el baño"]
BANO = "cola:bano_cocina_integral:22"
# (mensajes tras la base, lo que debe quedar, lo que debe salir)
CORRECCIONES = (
    (["quita el baño"], [PINTURA], BANO),
    (["No te hablé de ningún baño"], [PINTURA], BANO),
    (["no pedí el baño"], [PINTURA], BANO),
    (["borra lo del baño"], [PINTURA], BANO),
    (["elimina el baño"], [PINTURA], BANO),
    (["no quiero el baño"], [PINTURA], BANO),
    (["de dónde sacaste el baño"], [PINTURA], BANO),
    (["yo no dije nada del baño"], [PINTURA], BANO),
    (["sácale el baño"], [PINTURA], BANO),
    (["eso no", "Sí, quítalo"], [PINTURA], BANO),
    (["no era eso", "No, déjalo"], [PINTURA, BANO], None),
    (["quita la pintura"], ["pendiente:bano_cocina_integral:22"], PINTURA),
    (["no te hablé de pintura"], ["pendiente:bano_cocina_integral:22"], PINTURA),
    (["quítame la pintura por favor"], ["pendiente:bano_cocina_integral:22"], PINTURA),
)
CORRECCION_RESTAURA = (["Hola", "Pintar las paredes de mi casa", "también cambiar el piso de la cocina",
                        "no te pedí el piso"], [PINTURA], "pendiente:pisos")


class MatrizCorreccionesTests(TestCase):
    """Cada corrección quita SOLO lo que nombra (Parte 1)."""

    def _correr(self, mensajes: list) -> list:
        with motor.entorno("ninguno") as modelo:
            cliente = motor.Cliente(self, modelo)
            for m in mensajes:
                cliente.di(m)
            return cliente.turnos

    def test_quince_correcciones(self):
        casos = [(BASE_DOS + extra, queda, sale) for extra, queda, sale in CORRECCIONES] + [CORRECCION_RESTAURA]
        self.assertEqual(len(casos), 15)
        for mensajes, queda, sale in casos:
            with self.subTest(mensajes=mensajes[2:]):
                turnos = self._correr(mensajes)
                final = turnos[-1]
                self.assertEqual(sorted(_trabajos(final["ficha"])), sorted(queda), final["reply"])
                if sale:
                    self.assertNotIn(sale, final["ficha"])
                    self.assertTrue(any(h.get("accion") == "deshecho" for h in final["historial"]))
                self.assertIn(final["decision"]["intencion"], ("correccion",))
                self.assertEqual(sum(t["llamadas"] for t in turnos), 0)
                self.assertFalse(eco(mensajes[-1], final["reply"]))

    def test_sin_claridad_pregunta_antes(self):
        turnos = self._correr(BASE_DOS + ["eso no"])
        self.assertEqual(turnos[-1]["decision"]["accion"], "preguntar_cual")
        self.assertRegex(turnos[-1]["reply"], r"^¿Quitamos .+ y seguimos con .+\?$")
        self.assertEqual(turnos[-1]["botones"], ["Sí, quítalo", "No, déjalo"])

    def test_historial_con_origen_y_disparador(self):
        turnos = self._correr(BASE_DOS)
        entradas = {h["id"]: h for h in turnos[-1]["historial"]}
        pintura = entradas[PINTURA]
        self.assertEqual((pintura["turno"], pintura["origen"]), (2, "reglas"))
        self.assertEqual(pintura["disparador"]["regla"], "lexico")
        self.assertIn("pintar", pintura["disparador"]["palabras"])
        self.assertFalse(pintura["disparador"]["tipeo"])


SOCIALES = ("como estas", "qué tal", "buenas", "gracias", "ok", "jaja", "perfecto", "listo", "cmo estas",
            "grasias", "okey", "jajaja", "muchas gracias", "q tal", "chao")


class MatrizSocialTests(TestCase):
    """Charla social: nivel 1, sin modelo, corta y sin repetir (Parte 4)."""

    def test_quince_frases_sin_modelo(self):
        for frase in SOCIALES:
            with self.subTest(frase=frase), motor.entorno("local_lento") as modelo:
                cliente = motor.Cliente(self, modelo)
                primero = cliente.di("Hola")
                turno = cliente.di(frase)
                self.assertEqual(turno["llamadas"], 0, turno["reply"])
                self.assertLess(turno["segundos"], 2)
                self.assertLessEqual(motor.palabras(turno["reply"]), 30)
                self.assertNotEqual(turno["reply"], primero["reply"])
                self.assertFalse(set(_preguntas(turno["reply"])) & set(_preguntas(primero["reply"])))
                self.assertIn(turno["decision"]["intencion"], ("charla_social", "charla"))

    def test_a_mitad_de_paso_solo_acuse(self):
        with motor.entorno("local_lento") as modelo:
            cliente = motor.Cliente(self, modelo)
            cliente.di("Hola")
            paso = cliente.di("Pintar las paredes de mi casa")
            vistas = []
            for frase in ("ok", "jaja", "gracias", "como estas", "perfecto"):
                with self.subTest(frase=frase):
                    turno = cliente.di(frase)
                    self.assertEqual(turno["llamadas"], 0)
                    self.assertEqual(turno["botones"], paso["botones"])
                    self.assertEqual(_preguntas(turno["reply"]), [])
                    self.assertEqual(_trabajos(turno["ficha"]), [PINTURA])
                    vistas.append(turno["reply"])
            for a, b in zip(vistas, vistas[1:]):
                self.assertNotEqual(a, b, "sin la misma respuesta dos veces seguidas")

    def test_ok_en_pregunta_de_si_o_no_es_respuesta(self):
        """«ok» a «¿es lo que necesitas?» (Sí / Es otra cosa) no es charla."""
        with motor.entorno("ninguno") as modelo:
            cliente = motor.Cliente(self, modelo)
            cliente.di("Hola")
            confirmar = cliente.di("quiero instalar un sanitario nuevo")
            if "Sí, es eso" not in confirmar["botones"]:
                self.skipTest("el léxico no confirma este servicio con Sí/No")
            turno = cliente.di("ok")
            self.assertNotEqual(turno["decision"]["intencion"], "charla_social")


# ---------------------------------------------------------------------------
# Arreglos menores (dic-2026): despedida y una pregunta de una sola parte
# ---------------------------------------------------------------------------
class DespedidaYPreguntaSimpleTests(TestCase):

    def test_chao_no_borra_la_pregunta_pendiente(self):
        """2a: «chao» a mitad de un trabajo: se despide y, al volver, la
        pregunta de la pintura sigue donde iba."""
        for despedida in ("chao", "bueno chao, gracias", "hasta luego"):
            with self.subTest(despedida=despedida), motor.entorno("ninguno") as modelo:
                cliente = motor.Cliente(self, modelo)
                cliente.di("Hola")
                antes = cliente.di("Pintar las paredes de mi casa")
                adios = cliente.di(despedida)
                self.assertIn(adios["reply"], idea_primero.DESPEDIDAS + ayuda_turno.DESPEDIDAS)
                self.assertIn(PINTURA, adios["ficha"], "la pregunta pendiente no se borra")
                vuelve = cliente.di(antes["botones"][0])  # contesta la pregunta de antes
                self.assertNotIn(PINTURA, vuelve["ficha"], "la respuesta se aplicó al trabajo")
                self.assertTrue([i for i in vuelve["ficha"] if i.startswith(("servicio:", "en_curso:"))],
                                vuelve["ficha"])

    def test_pregunta_simple_con_circuito_abierto_va_a_la_base(self):
        """2c: con el circuito abierto, una pregunta de UNA parte con
        respuesta aprobada sale de la base de conocimiento, sin el modelo."""
        for pregunta, ident in (("¿Ustedes dan garantía por los trabajos?", "garantia"),
                                ("¿La visita técnica tiene costo?", "visita_costo"),
                                ("¿Trabajan también en Timbío?", "cobertura_popayan")):
            with self.subTest(pregunta=pregunta), motor.entorno("local_lento") as modelo:
                circuito_modelo._global.update(abierto_hasta=circuito_modelo.ahora() + 600)
                cliente = motor.Cliente(self, modelo)
                cliente.di("Hola")
                turno = cliente.di(pregunta)
                self.assertEqual(modelo.llamadas, 0, turno["reply"])
                self.assertFalse(turno["decision"]["llamada_modelo"])
                self.assertGreater(circuito_modelo._global["abierto_hasta"], circuito_modelo.ahora(),
                                   "el circuito sigue abierto")
                self.assertIn(conocimiento.texto_aprobado(next(e for e in conocimiento.entradas() if e.get("id") == ident)), turno["reply"])
