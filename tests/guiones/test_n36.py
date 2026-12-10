# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n36.py
# -----------------------------------------------------------------------------
# Pruebas N36 (sin red; modelo simulado). Origen: el recorrido manual del
# 7-dic-2026 (tres conversaciones). Cada regla con varias frases:
# - Parte 2: anclaje.fuera_de_anclaje (los dos textos reales y 12 sintéticos)
#   y la respuesta de reemplazo (base de conocimiento o «lo define el equipo
#   en la visita técnica» + la pregunta siguiente), sin reintento.
# - Parte 3: la medida antes de los servicios queda pendiente; un trabajo la
#   recibe; con varios, «¿de cuál?» o «de todo» / «en total».
# - Parte 4: «nueva» deja la sesión igual a una nueva, campo por campo; el
#   precio sin medida, «la medida no la sé» y «no quiero usar esa medida».
# - Parte 5: las variantes nunca recortan el cuerpo (lista, cifras, pregunta).
# - Parte 6: las preguntas sobre servicios se responden (base de conocimiento),
#   nunca «Eso ya lo tengo anotado», en exploración, datos y tras el envío.
# - Parte 7: el precio tras el envío es el mismo de antes; los m² dentro de la
#   pregunta de precio sirven para el total y no se guardan.
# Correr: python manage.py test tests.guiones.test_n36 --parallel 1
# =============================================================================
import copy
import importlib
import re
from unittest import mock

from django.test import SimpleTestCase

from apps.chatbot.engine import anclaje, capa_intencion, conductor
from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import conductor_estado as ce
from apps.chatbot.engine import conductor_validador as vd
from apps.chatbot.engine import respuesta_servicios as rs
from apps.chatbot.engine import servicios_reglas as sr
from apps.chatbot.engine.rules import conversation_manager as cmg
from tests.guiones.caminos import motor_caminos as mc
from tests.guiones.conductor_falso import salida
from tests.guiones.caminos import escenarios
from tests.guiones.test_n30 import _Conversacion as _ConversacionBase
from tests.guiones.test_n30 import _ids, _medida

CASA = "Tengo una casa de dos pisos, la quiero pintar y enchapar"
VARIANTES_INICIO = (CASA, "Tengo una casa y quiero pintarla y enchaparla", "la quiero pintar y enchapar",
                    "quiero enchapar y pintar mi casa")
HASTA_ENVIO = [CASA, "30m2", "Solo la quiero pintar y enchapar", "Sí, sigamos", mc.DATOS, mc.VISITA]
# Los dos textos reales del recorrido manual (resumidos por el dueño del caso).
REAL_1 = ("Perfecto, con 30 m² podemos incluir la demolición, el refuerzo de la estructura, los trabajos "
          "eléctricos y la fontanería de tu casa.")
REAL_2 = ("Manejamos enchapes de diferentes texturas y colores; tenemos una gran variedad para que elijas el "
          "que más te guste.")


class _Conversacion(_ConversacionBase):
    """N37: la primera frase recibe la pregunta de los metros que hizo el
    modelo real (antes el modelo simulado decía «Te entiendo.», que ahora se
    descarta por vacía)."""
    def charla(self, mensajes, modelo=None):
        base = {frase: escenarios.CASA_PE_MODELO for frase in VARIANTES_INICIO}
        return super().charla(mensajes, {**base, **(modelo or {})})


def _ficha(texto: str) -> dict:
    estado = ce.nuevo()
    for det in sr.detectar(texto):
        sr.agregar(estado, det)
    return estado


# ---------------------------------------------------------------------------
# Parte 2: anclaje
# ---------------------------------------------------------------------------
class AnclajeTests(SimpleTestCase):
    def setUp(self):
        self.servicios = _ficha("quiero pintar y enchapar la casa")["servicios"]

    def test_textos_reales(self):
        self.assertEqual(anclaje.fuera_de_anclaje(REAL_1, "30m2", self.servicios)[:4],
                         ["demolicion", "estructura", "electricos", "fontaneria"])
        fuera = anclaje.fuera_de_anclaje(REAL_2, "Que tipos de enchape tienen o como funciona eso?", self.servicios)
        self.assertIn("texturas", fuera)
        self.assertIn("colores", fuera)

    def test_sinteticos_rechazados(self):
        casos = {
            "Incluiremos también la cimentación y las columnas.": "cimentacion",
            "Además revisamos la plomería del baño.": "plomeria",
            "Te cambiamos la tubería y el desagüe.": "tuberia",
            "Podemos impermeabilizar la terraza de una vez.": "impermeabilizar",
            "Claro, también cambiamos las ventanas y el techo.": "ventanas",
            "Usamos pintura Pintuco de primera.": "pintuco",
            "Lo terminamos en una semana.": "en una semana",
            "Tenemos un catálogo de diseños para elegir.": "catalogo de",
            "Hay muchos estilos y tonos disponibles.": "estilos",
            "Primero tumbamos las paredes y luego repellamos.": "tumbamos",
            "Haremos el cableado nuevo de toda la casa.": "cableado",
            "Le instalamos drywall en las divisiones.": "drywall",
        }
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                self.assertIn(esperado, anclaje.fuera_de_anclaje(texto, "30m2", self.servicios))

    def test_anclados_pasan(self):
        casos = [
            ("Listo, anoté la pintura y el enchape de 30 m². ¿Seguimos con la cotización?", "30m2"),
            ("Con gusto: el enchape de cerámica lo coordinamos en la visita técnica.", "ok"),
            ("Te entiendo. ¿En qué espacio es: casa, apartamento, local...?", "hola"),
            ("Claro, revisamos la demolición en la visita.", "también quiero demoler una pared"),
            ("Pintamos con la pintura que elijas.", "¿qué pintura usan?"),
        ]
        for texto, mensaje in casos:
            with self.subTest(texto=texto):
                self.assertEqual(anclaje.fuera_de_anclaje(texto, mensaje, self.servicios), [])

    def test_lo_aprobado_ancla(self):
        aprobado = "Damos 3 meses de garantía en mano de obra; los colores los eliges tú."
        self.assertEqual(anclaje.fuera_de_anclaje("Los colores los eliges tú.", "x", self.servicios, aprobado), [])

    def test_el_validador_lo_marca(self):
        estado = _ficha("quiero pintar y enchapar la casa")
        revision = vd.validar('{"actualizaciones": [], "accion": "responder", "campo": "", "respuesta": "%s"}'
                              % REAL_1, estado, "30m2", {})
        self.assertFalse(revision.ok)
        self.assertIn(vd.SIN_ANCLAJE, revision.motivos)


class AnclajeEnConversacionTests(_Conversacion):
    def test_obras_inventadas_sin_reintento(self):
        pregunta = "¿y eso cómo sería?"
        conv = self.charla([CASA, pregunta], {pregunta: [salida(REAL_1), salida("Listo.")]})
        turno = conv.turnos[-1]
        self.assertEqual(turno["conductor"], 1)  # sin reintento
        for palabra in ("demolición", "estructura", "eléctricos", "fontanería"):
            self.assertNotIn(palabra, turno["reply"])
        # N51 (B2): ya no «Eso lo define el equipo…»: «No te entendí bien.» y la pregunta del paso.
        self.assertTrue(turno["reply"].startswith(cfg.NO_TE_ENTENDI), turno["reply"])
        self.assertNotIn("Eso lo define el equipo", turno["reply"])
        self.assertIn("¿", turno["reply"])  # la pregunta siguiente de las reglas

    def test_rasgos_inventados_con_base_de_conocimiento(self):
        pregunta = "¿y qué mesones tienen?"
        conv = self.charla(["quiero un mesón para la cocina", pregunta],
                           {pregunta: salida("Tenemos una gran variedad de colores y texturas.")})
        reply = conv.turnos[-1]["reply"]
        self.assertNotIn("textura", reply)
        self.assertIn("granito", reply)  # respuesta aprobada de srv_mesones


# ---------------------------------------------------------------------------
# Parte 3: la medida antes de los servicios
# ---------------------------------------------------------------------------
class MedidaAntesTests(_Conversacion):
    def test_dos_servicios_pregunta_de_cual(self):
        for inicio in VARIANTES_INICIO:
            with self.subTest(inicio=inicio):
                conv = self.charla([inicio, "30m2"])
                self.assertIn("¿Esos 30 m² son de", conv.turnos[-1]["reply"])
                self.assertEqual(_ids(conv), ["familia:ceramica", "pintura"])

    def test_de_todo_y_en_total(self):
        for respuesta in ("de todo", "en total", "Solo la quiero pintar y enchapar", "los dos"):
            with self.subTest(respuesta=respuesta):
                conv = self.charla([CASA, "30m2", respuesta])
                self.assertEqual(_medida(conv, "pintura").get("valor"), 30.0)
                self.assertEqual(_medida(conv, "familia:ceramica").get("valor"), 30.0)

    def test_un_servicio_la_recibe(self):
        conv = self.charla(["quiero pintar la sala", "25 m2"])
        self.assertEqual(_medida(conv, "pintura_interior").get("valor") or _medida(conv, "pintura").get("valor"), 25.0)

    def test_misma_frase(self):
        conv = self.charla(["quiero pintar y enchapar unos 30m2"])
        self.assertIn("¿Esos 30 m² son de", conv.turnos[-1]["reply"])

    def test_medida_sin_servicio_queda_pendiente(self):
        conv = self.charla(["30m2", "quiero pintar y enchapar"])
        self.assertIn("¿Qué trabajo quieres hacer", conv.turnos[0]["reply"])
        self.assertIn("¿Esos 30 m² son de", conv.turnos[-1]["reply"])
        conv = self.charla(["40 metros cuadrados", "quiero pintar la sala"])
        servicio = conv.estado()["servicios"][0]
        self.assertEqual(servicio["medida"]["valor"]["valor"], 40.0)

    def test_la_medida_no_queda_en_la_propiedad(self):
        conv = self.charla(HASTA_ENVIO)
        self.assertNotIn("por medir", conv.turnos[-2]["reply"].split("Área")[-1][:30])


# ---------------------------------------------------------------------------
# Parte 4: «nueva»
# ---------------------------------------------------------------------------
class NuevaTests(_Conversacion):
    def test_sesion_igual_a_una_nueva(self):
        from apps.chatbot.engine import router
        conv = self.charla(HASTA_ENVIO + ["nueva"])
        sesion = conv.sesion()
        fresca = cmg.SesionChat()
        # Lo que escribe el propio turno de «nueva» (contador y calificación del turno).
        bookkeeping = {"contador_turnos", "capa", "calificacion"}
        for campo in router._ESTADO_FIELDS:
            if campo in bookkeeping:
                continue
            with self.subTest(campo=campo):
                self.assertEqual(getattr(sesion, campo), getattr(fresca, campo))
        estado = conv.estado()
        nuevo = ce.nuevo()
        for clave in ("servicios", "general", "solicitud", "rechazos"):
            with self.subTest(clave=clave):
                self.assertEqual(estado.get(clave), nuevo[clave])
        for clave in ("medida_sin_asignar", "medida_ambigua", "estimado_total", "post_envio", "oferta"):
            self.assertFalse(estado.get(clave), clave)

    def test_conversacion_3(self):
        conv = self.charla(HASTA_ENVIO + ["nueva", "Quiero poner unos mesones y unas rejas a mi casa, lo hacen?",
                                          "Quisiera antes saber el precio", "Ah no, pero la medida no la sé",
                                          "No, no quiero usar esa medida"])
        t = conv.turnos
        self.assertNotIn("Eso ya lo tengo anotado", t[-4]["reply"])
        self.assertIn("mesones", t[-4]["reply"])
        self.assertIn("Rejas", t[-4]["reply"])
        self.assertIn("por mesón", t[-3]["reply"])  # N46: como el 04
        self.assertNotIn("30", t[-3]["reply"])  # nada de la solicitud anterior
        self.assertNotIn("30", t[-2]["reply"])
        self.assertIn("en la visita", t[-2]["reply"])
        for s in conv.estado()["servicios"]:
            self.assertTrue(s["medida"]["valor"].get("pendiente_visita"), s)
        self.assertNotIn("Seguimos…", t[-1]["reply"][:10])
        self.assertIn("en la visita", t[-1]["reply"])

    def test_descarta_medida_anotada(self):
        for frase in ("No, no quiero usar esa medida", "olvida esos metros", "esa medida no es"):
            with self.subTest(frase=frase):
                conv = self.charla(["quiero pintar la sala de 20 m2", frase])
                self.assertIn(cfg.MEDIDA_DESCARTADA, conv.turnos[-1]["reply"])
                servicio = conv.estado()["servicios"][0]
                self.assertTrue(servicio["medida"]["valor"].get("pendiente_visita"))

    def test_no_se_no_es_descartar(self):
        for frase in ("la medida no la sé", "esa medida no la tengo"):
            with self.subTest(frase=frase):
                self.assertIsNone(conductor._DESCARTA_MEDIDA.search(frase.replace("é", "e")))


# ---------------------------------------------------------------------------
# Parte 5: variantes
# ---------------------------------------------------------------------------
MODULOS_VARIANTES = ("ayuda_turno", "meta_intencion", "contacto_persona", "idea_primero", "conductor_config",
                     "post_envio", "conductor", "invariantes", "duda_segura", "capa_intencion", "preguntas_turno")


def _elementos(texto: str) -> dict:
    return {"pregunta": "?" in texto, "lista": "•" in texto, "cifra": bool(re.search(r"\$|(?<!p)\d", texto))}


class _SesionFalsa:
    pass


class VariantesTests(SimpleTestCase):
    def test_tuplas_de_variantes_con_los_mismos_elementos(self):
        for nombre_mod in MODULOS_VARIANTES:
            modulo = importlib.import_module("apps.chatbot.engine." + nombre_mod)
            for nombre, valor in vars(modulo).items():
                if not (isinstance(valor, tuple) and len(valor) > 1 and all(isinstance(x, str) for x in valor)
                        and any(len(x) > 25 for x in valor)):
                    continue
                elementos = [_elementos(x) for x in valor]
                if nombre == "ACLARACIONES":
                    elementos = elementos[:-1]  # la última es ACLARACION_CON_TRABAJO (va con el paso)
                for clave in ("pregunta", "lista", "cifra"):
                    with self.subTest(modulo=nombre_mod, tupla=nombre, elemento=clave):
                        self.assertEqual(len({e[clave] for e in elementos}), 1, valor)

    def test_variante_conserva_el_cuerpo(self):
        textos = [
            "Tu solicitud se cotiza tras la visita técnica:\n\n• Pintura de unos 30 m²: $180.000\n"
            "• Enchape: se cotiza en la visita\n\n¿Te ayudo con algo más? Si no, ya terminamos.",
            "Como referencia, la pintura cuesta $15.000 por m². ¿Seguimos con la cotización?",
            "Sigo aquí contigo. Puedes tocar una opción.",
            "Listo, anoté 30 m² para la pintura y el enchape de cerámica.",
        ]
        with mock.patch.object(capa_intencion, "paso_actual", lambda _s: (None, None, None)):
            for texto in textos:
                for opciones in (None, [{"label": "x", "value": "x"}]):
                    with self.subTest(texto=texto[:30], opciones=bool(opciones)):
                        variante = capa_intencion._variante(texto, _SesionFalsa(), {"options": opciones})
                        # N45 (4c): sin la frase de apoyo delante; a lo sumo se quita el acuse
                        # corto inicial cuando sigue una pregunta. El resto, completo.
                        self.assertTrue(texto.endswith(variante), variante)
                        self.assertFalse(variante.startswith("Sigo aquí contigo") and variante != texto)
                        self.assertFalse(variante.rstrip().endswith(":"))


class VarianteEnConversacionTests(_Conversacion):
    def test_conversacion_2_el_precio_repetido_no_se_corta(self):
        conv = self.charla(HASTA_ENVIO + ["¿Cuánto saldría todo?"] * 3)
        respuestas = [t["reply"] for t in conv.turnos[-3:]]
        for r in respuestas:
            self.assertIn("Para la pintura, con 30 m²", r)
            self.assertIn("Para la cerámica, con 30 m²", r)
            self.assertNotIn("no tiene un precio automático", r)
            self.assertFalse(r.rstrip().endswith(":"))


# ---------------------------------------------------------------------------
# Parte 6: preguntas sobre servicios
# ---------------------------------------------------------------------------
class PreguntaServiciosTests(_Conversacion):
    def test_deteccion(self):
        estado = _ficha("quiero pintar y enchapar la casa")
        casos = {
            "¿Qué tipos de enchape tienen o cómo funciona eso?": 1,
            "¿hacen pintura y enchape?": 2,
            "Quiero poner unos mesones y unas rejas a mi casa, lo hacen?": 2,
            "¿Ustedes hacen demolición?": 1,
            "¿qué incluye la pintura?": 1,
        }
        for texto, n in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(len(rs.pregunta_de_servicios(texto, estado)), n)
        for texto in ("¿cuánto cuesta el enchape?", "¿tienen garantía?", "¿qué es el pañete?",
                      "pinto yo y ustedes enchapan", "quiero pintar"):
            with self.subTest(texto=texto):
                self.assertEqual(rs.pregunta_de_servicios(texto, estado), [])

    def test_en_exploracion(self):
        for pregunta in ("Que tipos de enchape tienen o como funciona eso?", "¿qué incluye la pintura?",
                         "¿hacen pintura y enchape?"):
            with self.subTest(pregunta=pregunta):
                conv = self.charla([CASA, "30m2", "de todo", pregunta])
                turno = conv.turnos[-1]
                self.assertNotIn("Eso ya lo tengo anotado", turno["reply"])
                self.assertNotIn("textura", turno["reply"])
                self.assertEqual(turno["conductor"], 0)
                self.assertIn("visita", turno["reply"])

    def test_varios_servicios_uno_por_uno(self):
        conv = self.charla(["Quiero poner unos mesones y unas rejas a mi casa, lo hacen?"])
        reply = conv.turnos[-1]["reply"]
        self.assertIn("Mesón:", reply)  # N37: sin inventar «de la cocina»
        self.assertIn("Rejas y portones:", reply)
        self.assertIn("¿Cuántos mesones son?", reply)  # N46: por mesón (el 04)
        self.assertIn("familia:mesones", _ids(conv))

    def test_en_la_toma_de_datos(self):
        conv = self.charla([CASA, "30m2", "de todo", "Sí, sigamos", "Acepto", "¿qué incluye la pintura?"])
        reply = conv.turnos[-1]["reply"]
        self.assertIn("Incluye, en resumen:", reply)  # N49 (2): 3 puntos cortos
        self.assertIn("nombre", reply.lower())  # se retoma el paso

    def test_tras_el_envio(self):
        conv = self.charla(HASTA_ENVIO + ["¿hacen también cielos rasos?"])
        reply = conv.turnos[-1]["reply"]
        self.assertIn("cielos rasos", reply)
        self.assertTrue(reply.endswith("Si no, ya terminamos."), reply)
        self.assertEqual(_ids(conv), ["familia:ceramica", "pintura"])  # la solicitud enviada no cambia


# ---------------------------------------------------------------------------
# Parte 7: precio coherente
# ---------------------------------------------------------------------------
class PrecioTests(_Conversacion):
    def test_tras_envio_igual_que_antes(self):
        conv = self.charla([CASA, "de todo", "¿Cuánto saldría todo?"])
        antes = conv.turnos[-1]["reply"]
        conv = self.charla([CASA, "No sé las medidas", "Sí, sigamos", mc.DATOS, mc.VISITA, "¿Cuánto saldría todo?"])
        despues = conv.turnos[-1]["reply"]
        self.assertNotIn("no tiene un precio automático", despues)
        self.assertIn("por m²", despues)
        self.assertIn("por m²", antes)

    def test_medida_dentro_de_la_pregunta(self):
        for pregunta, total in (("cuanto saldria si es de unos 50m2?", "con 50 m²"),
                                ("¿y si fueran 20 m2 cuánto cuesta?", "con 20 m²")):
            with self.subTest(pregunta=pregunta):
                conv = self.charla([CASA, "30m2", "de todo", pregunta])
                self.assertIn(total, conv.turnos[-1]["reply"])
                self.assertEqual(_medida(conv, "pintura").get("valor"), 30.0)  # no se guarda

    def test_medida_en_pregunta_tras_envio(self):
        conv = self.charla(HASTA_ENVIO + ["¿cuánto saldría si fueran 50 m2?"])
        self.assertIn("con 50 m²", conv.turnos[-1]["reply"])
        self.assertEqual(_medida(conv, "pintura").get("valor"), 30.0)

    def test_medida_supuesta_unitaria(self):
        self.assertEqual(conductor.medida_en_pregunta_de_precio("cuanto saldria si es de unos 30m2?"), 30.0)
        self.assertIsNone(conductor.medida_en_pregunta_de_precio("son 30m2"))
        self.assertIsNone(conductor.medida_en_pregunta_de_precio("¿cuánto cuesta?"))
        copias = conductor._con_medida_supuesta(copy.deepcopy(_ficha("quiero pintar")["servicios"]), 12)
        self.assertEqual(copias[0]["medida"]["valor"]["valor"], 12.0)
