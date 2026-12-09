# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n39.py
# -----------------------------------------------------------------------------
# N39 (sin red, modelo simulado):
# - Punto 4: el validador descarta las respuestas con ejemplos copiados del
#   prompt («(ej.: sala, cocina, baño)», «etc.)», listas entre paréntesis);
#   responden las reglas y las actualizaciones validadas se aplican.
# - Punto 5: «portón» con tilde (respuesta_servicios._palabra_del_cliente) y
#   el «¡Hola!» del modelo se quita si el cliente no saludó.
# - Punto 1–3 (medida ambigua, acuse, nota): caminos c98–c100 y c01
#   (tests/guiones/caminos/escenarios.py).
# - Decisiones N39: TopeAmbiguaTests (tope de 2 veces: «sí, sigamos» ×3 y
#   cambios de tema terminan en nota «por medir» y en el consentimiento).
# Probar: python manage.py test tests.guiones.test_n39 --parallel 1
# =============================================================================
import json

from django.test import SimpleTestCase

from apps.chatbot.engine import conductor_estado as ce
from apps.chatbot.engine import conductor_validador as vd
from apps.chatbot.engine import respuesta_servicios as rs
from tests.guiones.conductor_falso import act, salida
from tests.guiones.test_n30 import _Conversacion

SALA = "quiero pintar la sala, son 40 metros cuadrados"
ACTS_SALA = [act("servicio", "pintar la sala", "pintar la sala"),
             act("medida", 40, "40 metros cuadrados", unidad="m2")]


def _contexto() -> dict:
    return {"datos_empresa": [], "ultima_pregunta": "", "es_queja": False, "nombres": [],
            "pregunta_para": lambda accion, campo: ""}


class EjemploDelPromptTests(SimpleTestCase):
    def test_detecta_los_ejemplos(self):
        for texto in ("¡Claro! (ej.: sala, dormitorio, oficina, etc.) ¿Seguimos con la cotización?",
                      "(ej.: sala, cocina, baño) ¿Seguimos con la cotización?",
                      "Dime el espacio (p. ej. la sala).", "Pintamos muros, techos, etc.)",
                      "Indícame el lugar, ej.: la cocina.", "Elige el espacio (sala, cocina, baño)."):
            with self.subTest(texto=texto):
                self.assertTrue(vd.ejemplo_del_prompt(texto))

    def test_no_toca_texto_normal(self):
        for texto in ("Como referencia, va entre $6.000 y $18.000 por m² (solo mano de obra).",
                      "Hacemos el enchape (piso y paredes) del baño.", "Listo: la pintura de la sala, unos 40 m².",
                      "El tejado del ejército queda listo."):
            with self.subTest(texto=texto):
                self.assertFalse(vd.ejemplo_del_prompt(texto))

    def test_el_validador_la_rechaza(self):
        r = vd.validar(json.dumps(salida("¡Claro! (ej.: sala, dormitorio, oficina, etc.) ¿Seguimos con la "
                                         "cotización?", "proponer_cotizacion", "", ACTS_SALA), ensure_ascii=False),
                       ce.nuevo(), SALA, _contexto())
        self.assertFalse(r.ok)
        self.assertIn(vd.EJEMPLO_DEL_PROMPT, r.motivos)


class EjemploEnConversacionTests(_Conversacion):
    def test_responden_las_reglas_con_los_datos_del_modelo(self):
        for texto in ("¡Claro! (ej.: sala, dormitorio, oficina, etc.) ¿Seguimos con la cotización?",
                      "(ej.: sala, cocina, baño) ¿Seguimos con la cotización?"):
            with self.subTest(texto=texto):
                conv = self.charla([SALA], {SALA: salida(texto, "proponer_cotizacion", "", ACTS_SALA)})
                reply = conv.turnos[0]["reply"]
                self.assertNotIn("ej.", reply)
                self.assertNotIn("etc.", reply)
                self.assertNotIn("(ej", reply)  # N47: el total sí lleva «(solo mano de obra: …)»
                self.assertIn("40 m²", reply)
                self.assertTrue(reply.endswith("¿Seguimos con la cotización?"), reply)


class PalabraConTildeTests(SimpleTestCase):
    def test_porton_con_tilde(self):
        entrada = {"palabras_clave": ["porton", "portones"]}
        self.assertEqual(rs._palabra_del_cliente(entrada, "también quiero un mesón y un portón"), "portón")
        self.assertEqual(rs._palabra_del_cliente({"palabras_clave": ["portón"]}, "quiero un porton"), "portón")
        self.assertEqual(rs._palabra_del_cliente({"palabras_clave": ["rejas"]}, "y unas REJAS"), "rejas")


class SaludoDelModeloTests(SimpleTestCase):
    TEXTO = "¡Hola! Para poder avanzar, ¿cuántos metros cuadrados quieres pintar y enchapar?"

    def _validar(self, mensaje):
        return vd.validar(json.dumps(salida(self.TEXTO, "preguntar_dato", "medida"), ensure_ascii=False),
                          ce.nuevo(), mensaje, _contexto())

    def test_sin_saludo_del_cliente_se_quita(self):
        r = self._validar("Tengo una casa de dos pisos, la quiero pintar y enchapar")
        self.assertTrue(r.ok, r.motivos)
        self.assertNotIn("Hola", r.plan["respuesta"])
        self.assertTrue(r.plan["respuesta"].startswith("Para poder avanzar"), r.plan["respuesta"])

    def test_si_el_cliente_saluda_se_conserva(self):
        r = self._validar("Hola, tengo una casa y la quiero pintar y enchapar")
        self.assertTrue(r.ok, r.motivos)
        self.assertTrue(r.plan["respuesta"].startswith("¡Hola!"))


# ---------------------------------------------------------------------------
# N39 (decisiones): tope contra el bucle de la medida ambigua
# ---------------------------------------------------------------------------
NOTA_30 = "El cliente mencionó unos 30 m² sin precisar a qué servicio pertenecen"


class TopeAmbiguaTests(_Conversacion):
    """Tras la segunda vez que se pregunta «¿Esos 30 m² son…?» sin respuesta,
    queda como nota «por medir» y el flujo sigue a los datos (nunca un bucle)."""

    def _veces_preguntada(self, conv) -> int:
        return sum(1 for t in conv.turnos if "30 m² son de la pintura o del enchape" in t["reply"]
                   or "30 m² que me dijiste" in t["reply"])

    def _cerrada_como_nota(self, conv):
        estado = conv.estado()
        self.assertIsNone(estado.get("medida_ambigua"))
        self.assertIn(NOTA_30, estado.get("notas_solicitud") or [])
        self.assertLessEqual(self._veces_preguntada(conv), 2, [t["reply"][-120:] for t in conv.turnos])

    def test_si_sigamos_tres_veces_llega_al_consentimiento(self):
        from tests.guiones.caminos import escenarios as e
        conv = self.charla(e.N37_INICIO + ["Sí, sigamos", "Sí, sigamos", "Sí, sigamos"], e.MODELO_N39)
        self._cerrada_como_nota(conv)
        respuestas = [t["reply"] for t in conv.turnos]
        llega = next(i for i, r in enumerate(respuestas) if "autorizas" in r.lower())
        self.assertLessEqual(llega, 3, respuestas)  # a más tardar el segundo «Sí, sigamos»
        self.assertIn("dejo los 30 m² anotados en tu solicitud", respuestas[llega])

    def test_cambia_de_tema_y_luego_sigue(self):
        from tests.guiones.caminos import escenarios as e
        conv = self.charla(e.N37_INICIO + ["cuánto cuesta el piso", "precio del drywall", "¿y las tejas cuánto valen?",
                                           "Sí, sigamos"], e.MODELO_N39)
        self._cerrada_como_nota(conv)
        # Al cerrar como nota se le dice al cliente, y la pregunta final ya no es la ambigua.
        cierre = conv.turnos[3]["reply"]
        self.assertIn("Dejo los 30 m² anotados en tu solicitud", cierre)
        self.assertNotIn("¿Esos 30 m²", cierre)
        self.assertIn("autorizas", conv.turnos[-1]["reply"].lower())
