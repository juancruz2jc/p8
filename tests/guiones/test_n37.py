# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n37.py
# -----------------------------------------------------------------------------
# Pruebas N37 (sin red; modelo simulado). Origen: el recorrido manual del
# 7-dic-2026 tras N36 (pintura 30 m², enchape sin medida, mesón y rejas).
# - Parte 1: precio por servicio nombrado (precio_servicio): sobre TODOS los
#   servicios de la base de conocimiento, la respuesta nombra el servicio
#   preguntado y no trae ninguna cifra de otro (la pintura de la ficha).
#   «¿y las rejas?» tras un precio; «eso»; sin rango: «se cotizan en la visita».
# - Parte 2: mensajes con dato + pregunta (conductor.partir_mensaje): primero
#   el dato y luego la pregunta, nunca se descarta.
# - Parte 3: alta de varios servicios (catálogo y libres) en un mensaje; el
#   mesón sin espacio no se llama «de la cocina».
# - Parte 4: respuestas vacías (registro_modelo.es_vacia) y la corrección de
#   referente («eso es de pintura, quiero saber de las rejas»).
# - Parte 5: tuteo (registro_modelo.a_tuteo).
# Correr: python manage.py test tests.guiones.test_n37 --parallel 1
# =============================================================================
import re

from django.test import SimpleTestCase

from apps.chatbot.engine import conductor, conocimiento
from apps.chatbot.engine import precio_servicio as ps
from apps.chatbot.engine import registro_modelo as rm
from apps.chatbot.engine import servicios_reglas as sr
from apps.chatbot.engine.rules import regex_validators as rv
from tests.guiones.conductor_falso import salida
from tests.guiones.test_n30 import _Conversacion, _ids

INICIO = "Tengo una casa, la quiero pintar y enchapar"
FICHA = [INICIO, "30m2"]  # 30 m² de la pintura (la pregunta de reglas es de la pintura)
VACIA = salida("Entiendo que buscas información sobre las rejas.")
USTED = salida("¿Cuántos metros cuadrados necesita pintar y enchapar?")
_CIFRA = re.compile(r"\$\s?[\d.]+")
# Una cifra de un servicio es su rango completo («$420.000–$660.000»): dos
# servicios pueden compartir un extremo sin que sea el precio del otro.
_RANGO = re.compile(r"\$[\d.]+–\$[\d.]+")
_PINTURA = {"srv_pintura_interior", "srv_pintura_exterior", "srv_fachadas"}


def _servicios_kb() -> list:
    return [e for e in conocimiento.entradas() if str(e.get("id", "")).startswith("srv_")]


def _raices(texto: str) -> set:
    return {p[:5] for p in re.findall(r"[a-zñ]{4,}", rv.normalizar(texto))}


class PrecioPorServicioTests(_Conversacion):
    def _estado(self):
        conv = self.charla(FICHA)
        return conv.estado()

    def test_todos_los_servicios_del_catalogo(self):
        """Parte 1: «¿cuánto cuesta X?» nombra X y nunca trae la cifra de la pintura."""
        estado = self._estado()
        pintura = set(_RANGO.findall(ps.texto(estado, ps.menciones("¿cuánto cuesta la pintura?", estado))))
        self.assertTrue(pintura)
        for entrada in _servicios_kb():
            palabra = entrada["palabras_clave"][0]
            with self.subTest(servicio=entrada["id"], palabra=palabra):
                pregunta = f"¿cuánto cuesta {palabra}?"
                self.assertTrue(conductor.pide_precio(rv.normalizar(pregunta)))
                menciones = ps.menciones(pregunta, estado)
                self.assertTrue(menciones, pregunta)
                texto = ps.texto(estado, menciones)
                # El nombre que dijo o el canónico del catálogo («enchape de pared» -> «la cerámica»).
                nombres = _raices(palabra) | _raices(entrada["nombre"]) | \
                    set().union(*(_raices(ps.nombre_de(m)) for m in menciones))
                self.assertTrue(nombres & _raices(texto), texto)
                if entrada["id"] not in _PINTURA:
                    self.assertFalse(pintura & set(_RANGO.findall(texto)), texto)

    def test_sin_rango_se_cotiza_en_la_visita(self):
        estado = self._estado()
        for palabra in ("las rejas", "los portones", "las tejas", "los canales"):
            with self.subTest(palabra=palabra):
                texto = ps.texto(estado, ps.menciones(f"¿cuánto valen {palabra}?", estado))
                self.assertIn("en la visita técnica, según el diseño y la medida", texto)
                self.assertFalse(_CIFRA.search(texto), texto)
        # N47 (3c): las goteras dependen de la causa.
        texto = ps.texto(estado, ps.menciones("¿cuánto valen las goteras?", estado))
        self.assertIn("no tenemos un precio de referencia, porque depende de la causa", texto)
        self.assertFalse(_CIFRA.search(texto), texto)

    def test_en_conversacion_cada_pregunta_su_servicio(self):
        casos = {
            "Pero cuanto cuesta el enchape?": ("cerámica", None),
            "El enchape solamente a cómo está?": ("cerámica", None),
            "Quisiera saber cual es el precio de las rejas aproximadamente": ("rejas", "en la visita técnica"),
            "cuánto cuesta el piso": ("piso", None),
        }
        for mensaje, (nombre, frase) in casos.items():
            with self.subTest(mensaje=mensaje):
                conv = self.charla(FICHA + [mensaje])
                r = conv.turnos[-1]["reply"]
                self.assertIn(nombre, r.lower())
                self.assertNotIn("Para la pintura", r)
                self.assertEqual(conv.turnos[-1]["conductor"], 0)
                if frase:
                    self.assertIn(frase, r)

    def test_y_las_rejas_tras_un_precio(self):
        conv = self.charla(FICHA + ["Pero cuanto cuesta el enchape?", "y las rejas?"])
        r = conv.turnos[-1]["reply"]
        self.assertIn("Las rejas se cotizan en la visita técnica", r)
        self.assertNotIn("$", r)

    def test_eso_es_el_ultimo_servicio_nombrado(self):
        conv = self.charla(FICHA + ["y el enchape lo hacen?", "¿cuánto cuesta eso?"])
        r = conv.turnos[-1]["reply"]
        self.assertIn("cerámica", r)
        self.assertNotIn("Para la pintura", r)

    def test_varios_servicios_cada_uno(self):
        conv = self.charla(FICHA + ["cuánto cuestan la pintura y las rejas?"])
        r = conv.turnos[-1]["reply"]
        self.assertIn("pintura", r)
        self.assertIn("Las rejas se cotizan en la visita técnica", r)

    def test_sin_servicio_nombrado_como_antes(self):
        conv = self.charla(FICHA + ["¿cuánto me saldría?"])
        self.assertIn("pintura", conv.turnos[-1]["reply"])


class VariasIntencionesTests(SimpleTestCase):
    def test_partir_mensaje(self):
        casos = {
            "no lo sé, son muy caras?": ("no lo sé", "son muy caras?"),
            "30m2, y cuánto sale?": ("30m2", "cuánto sale?"),
            "no sé. ¿cuánto cuesta el enchape?": ("no sé", "¿cuánto cuesta el enchape?"),
            "unos 20 m2 pero cuánto vale la pintura?": ("unos 20 m2", "cuánto vale la pintura?"),
        }
        for mensaje, esperado in casos.items():
            with self.subTest(mensaje=mensaje):
                self.assertEqual(conductor.partir_mensaje(mensaje), esperado)
        for mensaje in ("cuánto cuesta pintar y enchapar?", "30m2", "quiero pintar y enchapar"):
            with self.subTest(mensaje=mensaje):
                self.assertIsNone(conductor.partir_mensaje(mensaje)[1])

    def test_insertar_antes_de_la_pregunta(self):
        self.assertEqual(conductor.insertar_antes_de_la_pregunta("Listo. ¿Seguimos?", "Dato."),
                         "Listo. Dato. ¿Seguimos?")
        self.assertEqual(conductor.insertar_antes_de_la_pregunta("Listo.", "Dato."), "Listo. Dato.")


class VariasIntencionesConversacionTests(_Conversacion):
    def test_no_se_y_pregunta(self):
        conv = self.charla(FICHA + ["Tambien quiero ponerle un mesón y unas rejas a mi casa", "y las rejas?",
                                    "no lo sé, son muy caras?"])
        r = conv.turnos[-1]["reply"]
        self.assertIn("las tomamos en la visita", r)
        self.assertIn("Las rejas se cotizan en la visita técnica", r)
        self.assertLess(r.index("las tomamos en la visita"), r.index("Las rejas se cotizan"))

    def test_medida_y_pregunta_de_precio(self):
        for frase in ("30m2, y cuánto sale?", "son 30 m2, cuánto me sale?"):
            with self.subTest(frase=frase):
                conv = self.charla(["quiero pintar mi casa", frase])
                r = conv.turnos[-1]["reply"]
                self.assertIn("30 m²", r)
                self.assertTrue(_CIFRA.search(r), r)

    def test_si_pero_antes_el_precio(self):
        conv = self.charla(FICHA + ["de la pintura", "sí, pero antes dime el precio"])
        r = conv.turnos[-1]["reply"]
        self.assertTrue(_CIFRA.search(r), r)


class AltaVariosTests(_Conversacion):
    def test_catalogo_y_libre_reconocidos(self):
        for frase in ("Tambien quiero ponerle un mesón y unas rejas a mi casa",
                      "además quiero un mesón y unas rejas"):
            with self.subTest(frase=frase):
                conv = self.charla(FICHA + [frase])
                r = conv.turnos[-1]["reply"]
                self.assertIn("el mesón; lo agregué", r)
                self.assertIn("Las rejas las anoté; se revisan en la visita técnica.", r)
                self.assertNotIn("de la cocina", r)
                self.assertIn("familia:mesones", _ids(conv))

    def test_otro_libre(self):
        conv = self.charla(FICHA + ["también quiero un portón"])
        self.assertIn("anoté; se revisa en la visita técnica", conv.turnos[-1]["reply"])

    def test_meson_sin_espacio_inventado(self):
        self.assertEqual(sr._sin_espacio_no_dicho("Mesón de la cocina", "quiero un mesón"), "Mesón")
        self.assertEqual(sr._sin_espacio_no_dicho("Mesón de la cocina", "un mesón para la cocina"),
                         "Mesón de la cocina")
        self.assertEqual(sr._sin_espacio_no_dicho("Pintura", "quiero pintar"), "Pintura")


class RespuestaVaciaTests(SimpleTestCase):
    def test_vacias(self):
        casos = [("Entiendo que buscas información sobre las rejas.", "Eso es de pintura, quiero saber de las rejas"),
                 ("Te entiendo.", "hola"), ("Claro, entiendo lo de las rejas.", "y las rejas?"),
                 ("Perfecto, quieres pintar tu casa.", "quiero pintar mi casa")]
        for respuesta, mensaje in casos:
            with self.subTest(respuesta=respuesta):
                self.assertTrue(rm.es_vacia(respuesta, mensaje))

    def test_no_vacias(self):
        casos = [("Las rejas las revisa el equipo en la visita.", "y las rejas?"),
                 ("¿Cuántos m² tiene la sala?", "quiero pintar"),
                 ("Son 30 m² anotados.", "30 m2")]
        for respuesta, mensaje in casos:
            with self.subTest(respuesta=respuesta):
                self.assertFalse(rm.es_vacia(respuesta, mensaje))


class RespuestaVaciaConversacionTests(_Conversacion):
    def test_vacia_se_reemplaza(self):
        conv = self.charla(FICHA + ["y las rejas?"], {"y las rejas?": VACIA})
        r = conv.turnos[-1]["reply"]
        self.assertNotIn("Entiendo que buscas", r)
        self.assertIn("?", r)

    def test_correccion_de_referente(self):
        previos = FICHA + ["Quisiera saber cual es el precio de las rejas aproximadamente"]
        for frase in ("Eso es de pintura, quiero saber de las rejas",
                      "eso era de la pintura, yo pregunté por las rejas"):
            with self.subTest(frase=frase):
                conv = self.charla(previos + [frase], {frase: VACIA})
                r = conv.turnos[-1]["reply"]
                self.assertTrue(r.startswith("Tienes razón, disculpa."), r)
                self.assertIn("rejas", r)
                self.assertNotIn("Entiendo que buscas", r)


class TuteoTests(SimpleTestCase):
    def test_a_tuteo(self):
        casos = {
            "¿Cuántos metros cuadrados necesita pintar y enchapar?": "¿Cuántos metros cuadrados necesitas pintar y enchapar?",
            "Usted puede elegir el color.": "Puedes elegir el color.",
            "Le ayudo con su casa.": "Te ayudo con tu casa.",
            "¿Qué tipo de piso quiere?": "¿Qué tipo de piso quieres?",
            "Si tiene las medidas, mejor.": "Si tienes las medidas, mejor.",
            "Esto es para usted.": "Esto es para ti.",
        }
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(rm.a_tuteo(texto), esperado)

    def test_sin_cambios(self):
        for texto in ("El equipo puede ir el lunes.", "Se puede hacer.", "Te entiendo.",
                      "¿Cuántos m² tiene la sala?", "p8 tiene garantía de 3 meses."):
            with self.subTest(texto=texto):
                self.assertEqual(rm.a_tuteo(texto), texto)


class TuteoConversacionTests(_Conversacion):
    def test_el_modelo_tutea(self):
        conv = self.charla(["quiero remodelar mi casa"], {"quiero remodelar mi casa": USTED})
        r = conv.turnos[-1]["reply"]
        self.assertNotIn("necesita ", r)
        self.assertNotIn("usted", r.lower())
