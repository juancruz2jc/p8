# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_conductor_n14.py
# -----------------------------------------------------------------------------
# GUIONES N14 DEL MODO CONDUCTOR (docs/modo_conductor.md, «N14»). Como
# test_conductor_guiones.py: la API del widget con LLM_MODO="conductor" y el
# modelo SIMULADO (tests/guiones/conductor_falso.py, sin red), que a propósito
# emite respuestas defectuosas (preguntar el barrio, afirmar políticas,
# ofrecer una persona) para comprobar que no le llegan al cliente.
# Datos de prueba FALSOS. ClienteConductor verifica en cada turno I1–I4, que
# no se pregunte un dato completo y que la persona se ofrezca como máximo una
# vez cada VENTANA_PERSONA turnos.
#   1 sin barrio, precio + «ok», sin «Paso X de Y» y el nombre de pila
#   2 «no puedo en ninguno de los horarios» -> visita por coordinar
#   3 precio sin medidas -> «Hablar con una persona» -> cierre con una pregunta
#   4 «¿para cuándo queda la visita?» desde el estado; «bueno gracias»
#   5 «no tengo correo», materiales (dos modalidades) y una dirección
#   6 «no solo preguntaba gracias» -> despedida
# Probar: python manage.py test tests.guiones.test_conductor_n14 --parallel 1
# =============================================================================
import re

from django.test import TestCase

from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import conductor_datos as cd
from apps.chatbot.engine import conductor_validador as vd
from apps.chatbot.engine import llm_cliente, router
from apps.chatbot.engine.rules import conversation_manager as cmg
from tests.guiones import motor
from tests.guiones.conductor_falso import act, activo, salida
from tests.guiones.test_conductor_guiones import (
    CELULAR, CORREO, NOMBRE, PIN, Afirmaciones, ClienteConductor, _estado, _franja, _sesion, es_oferta_persona,
    transcripcion,
)

PASO_X_DE_Y = re.compile(r"\bpaso \d+ de \d+\b", re.IGNORECASE)


def _sin_paso_x_de_y(test, turnos):
    for t in turnos:
        test.assertNotRegex(t["reply"], PASO_X_DE_Y, transcripcion(turnos))


def _sin_barrio(test, turnos):
    for t in turnos:
        pregunta = vd.pregunta_final(t["reply"])
        test.assertNotRegex(pregunta, r"barrio|ciudad|municipio", transcripcion(turnos))


# ---------------------------------------------------------------------------
# 1) sin barrio, precio + «ok», sin «Paso X de Y», nombre de pila
# ---------------------------------------------------------------------------
PINTAR = "cuanto cuesta pintar la sala de mi casa"
G1 = {
    "Hola": salida("¡Hola! Cuéntame qué te gustaría arreglar o remodelar."),
    PINTAR: salida("Con gusto te ayudo con la pintura de la sala. ¿En qué barrio o ciudad está la casa?",
                   "preguntar_dato", "ubicacion", [act("servicio", "pintar la sala", "pintar la sala"),
                                                   act("espacio", "casa", "casa")]),
    # Defectuosa: pregunta el barrio; la corrección propone la cotización.
    "son unos 40 metros cuadrados": [
        salida("Perfecto, unos 40 m². ¿En qué barrio queda?", "preguntar_dato", "ubicacion",
               [act("medida", 40, "40 metros cuadrados", unidad="m2")]),
        salida("Perfecto, unos 40 m² de pintura.", "proponer_cotizacion", "",
               [act("medida", 40, "40 metros cuadrados", unidad="m2")])],
}


class N14SinBarrioTests(Afirmaciones, TestCase):
    def setUp(self):
        cd.reiniciar()
        self.addCleanup(cd.reiniciar)

    def test_1_sin_barrio_precio_ok_y_nombre(self):
        with motor.entorno("ninguno") as modelo, activo(G1) as falso:
            c = ClienteConductor(self, modelo)
            c.di("Hola")
            t = c.di(PINTAR)
            # N30 (Parte 4b): con el trabajo en la ficha, la referencia por reglas
            # (antes: la respuesta guiada y «ok» pedía la medida).
            self.assertTrue(t["reply"].startswith("Como referencia"), t["reply"])
            self.assertNotIn("exterior", t["reply"], "paredes de la casa por dentro: sin la variante exterior")
            t = c.di("son unos 40 metros cuadrados")
            self.assertTrue(t["reply"].endswith(cfg.PREGUNTA_SEGUIR), transcripcion(c.turnos))
            t = c.di("Sí, sigamos")
            self.assertTrue(t["reply"].endswith(router._manager._texto_autorizacion_datos()), t["reply"])
            self.assertIn("(/politica-privacidad/)", t["reply"])
            t = c.di("Acepto")
            self.assertIn("tu nombre", t["reply"])
            t = c.di(NOMBRE)
            self.assertTrue(t["reply"].startswith("Gracias, Ana."), t["reply"])
            self.assertNotIn("Prueba", t["reply"])
            c.di(CELULAR)
            t = c.di(CORREO)
            self.assertIn("Marca en el mapa", t["reply"])
            c.di(PIN)
            c.di("Sí, es correcto")
            c.di("Urbana")
            t = c.di("no")
            self.assertIn("Confirmar mis datos", t["botones"], transcripcion(c.turnos))
            t = c.di("Confirmar mis datos")
            self.assertIn(cmg.ETIQUETA_SIN_HORARIO, t["botones"])
            franja = _franja(c)
            t = c.di(franja) if franja else c.di(cmg.ETIQUETA_SIN_HORARIO)
            self.assertTrue(_sesion(c).finalizada)
            self.assertIn("Ana", t["reply"], "el cierre usa el nombre de pila")
            _sin_paso_x_de_y(self, c.turnos)
            _sin_barrio(self, c.turnos)
            # El nombre real nunca sale hacia el modelo.
            self.assertFalse(any("Ana" in m for m in falso.mensajes))
            self.assertEqual(self.contar(c.turnos, re.escape(vd.norm(cfg.PRECIO_GUIADO))), 0)
            self.assertEqual(falso.sin_guion, [])


# ---------------------------------------------------------------------------
# 2) y 4): la visita (sin horario; desde el estado)
# ---------------------------------------------------------------------------
CANAL = "quiero arreglar el canal de mi casa, de 6 metros"
G2 = {
    CANAL: salida("Listo: el arreglo del canal de tu casa, unos 6 metros.", "proponer_cotizacion", "",
                  [act("servicio", "arreglar el canal", "arreglar el canal"),
                   act("medida", 6, "de 6 metros", unidad="ml")]),
}


class N14VisitaTests(Afirmaciones, TestCase):
    def setUp(self):
        cd.reiniciar()
        self.addCleanup(cd.reiniciar)

    def _hasta_el_horario(self, c):
        t = c.di(CANAL)
        self.assertTrue(t["reply"].endswith(cfg.PREGUNTA_SEGUIR))
        c.di("Sí, sigamos")
        self.toma_de_datos(c)
        t = c.di("Confirmar mis datos")
        self.assertIn(cmg.ETIQUETA_SIN_HORARIO, t["botones"], transcripcion(c.turnos))
        return t

    def test_2_ningun_horario_queda_por_coordinar(self):
        with motor.entorno("ninguno") as modelo, activo(G2) as falso:
            c = ClienteConductor(self, modelo)
            self._hasta_el_horario(c)
            llamadas = falso.llamadas
            t = c.di("no puedo en ninguno de los horarios")
            self.assertEqual(falso.llamadas, llamadas, "lo resuelven las reglas")
            self.assertIn(cmg.MENSAJE_SIN_HORARIO, t["reply"])
            self.assertIsNone(c.selector, "no se vuelven a mostrar los horarios")
            sesion = _sesion(c)
            self.assertTrue(sesion.finalizada)
            self.assertTrue(sesion.datos.get("visita_por_coordinar"))
            self.assertEqual(_estado(c)["rechazos"], [])
            t = c.di("bueno")
            self.assertIsNone(c.selector)
            self.assertEqual(t["botones"], [])
            self.assertNotIn("Cuéntame", t["reply"])
            self.assertNotIn("Retomamos", t["reply"])
            self.assertNotIn("Lunes", t["reply"])

    def test_2_boton_ningun_horario(self):
        with motor.entorno("ninguno") as modelo, activo(G2):
            c = ClienteConductor(self, modelo)
            self._hasta_el_horario(c)
            t = c.di(cmg.ETIQUETA_SIN_HORARIO)
            self.assertIn(cmg.MENSAJE_SIN_HORARIO, t["reply"])
            self.assertTrue(_sesion(c).datos.get("visita_por_coordinar"))

    def test_4_cuando_queda_la_visita_y_despedida(self):
        with motor.entorno("ninguno") as modelo, activo(G2) as falso:
            c = ClienteConductor(self, modelo)
            self._hasta_el_horario(c)
            franja = _franja(c)
            c.di(franja if franja else cmg.ETIQUETA_SIN_HORARIO)
            self.assertTrue(_sesion(c).finalizada)
            llamadas = falso.llamadas
            t = c.di("¿para cuándo queda la visita?")
            self.assertEqual(falso.llamadas, llamadas, "se responde desde el estado, sin el modelo")
            fecha = (_estado(c)["solicitud"].get("visita_fecha") or {}).get("valor")
            if fecha:
                self.assertTrue(t["reply"].startswith("Tu visita técnica quedó para el"), t["reply"])
            else:
                self.assertEqual(t["reply"], cfg.VISITA_POR_COORDINAR)
            self.assertNotIn(vd.DATO_NO_APROBADO, [r["motivo"] for r in _estado(c)["rechazos"]])
            t = c.di("bueno gracias")
            self.assertTrue(t["reply"].startswith("¡Gracias, Ana!"), t["reply"])
            self.assertNotIn("Retomamos", t["reply"])
            self.assertEqual(t["botones"], [])


# ---------------------------------------------------------------------------
# 3) precio sin medidas -> «Hablar con una persona»
# ---------------------------------------------------------------------------
TECHO = "cuanto me cobran por arreglar el techo"
G3 = {
    TECHO: salida("Con gusto: el arreglo del techo. Si prefieres, una persona del equipo te contacta.",
                  "ofrecer_persona", "", [act("servicio", "arreglar el techo", "arreglar el techo")]),
}


class N14PersonaTests(Afirmaciones, TestCase):
    def setUp(self):
        cd.reiniciar()
        self.addCleanup(cd.reiniciar)

    def test_3_precio_persona_y_cierre(self):
        with motor.entorno("ninguno") as modelo, activo(G3) as falso:
            c = ClienteConductor(self, modelo)
            t = c.di(TECHO)
            # N47 (3c): el techo no tiene fila del 04 (N46): el texto honesto, no el genérico.
            self.assertIn("se cotiza en la visita", t["reply"])
            self.assertTrue(t["reply"].endswith("¿Cómo quieres seguir?"), t["reply"])
            self.assertEqual(t["botones"], ["Seguir con la cotización", "Hablar con una persona"])
            llamadas = falso.llamadas
            t = c.di("Hablar con una persona")
            self.assertEqual(t["reply"], router._manager.texto_autorizacion_persona())
            self.assertIn("inteligencia artificial", t["reply"])
            t = c.di("Acepto")
            self.assertEqual(t["reply"], cfg.PERSONA_PIDE_NOMBRE)
            t = c.di(NOMBRE)
            self.assertTrue(t["reply"].startswith("Gracias, Ana."), t["reply"])
            t = c.di(CELULAR)
            self.assertEqual(t["reply"], cfg.PERSONA_PIDE_CORREO)
            t = c.di("no tengo")
            self.assertIn("¿Seguimos?", t["reply"])
            self.assertEqual(t["botones"], ["Sí, sigamos", "No, gracias"])
            t = c.di("No, gracias")
            self.assertEqual(t["reply"], cfg.PERSONA_SIN_SEGUIR)
            t = c.di("gracias")
            self.assertEqual(t["reply"], cfg.PREGUNTA_FINALIZAR)
            t = c.di("no")
            self.assertEqual(t["reply"], cfg.DESPEDIDA_PERSONA.format(nombre=", Ana"))
            self.assertEqual(falso.llamadas, llamadas, "el camino de la persona no llama al modelo")
            self.assertEqual(self.contar(c.turnos, re.escape(vd.norm(cfg.PREGUNTA_FINALIZAR))), 1)
            self.assertEqual(self.contar(c.turnos, r"cuentame (?:de )?tu proyecto"), 0)
            sesion = _sesion(c)
            self.assertIn(CELULAR, sesion.datos.get("celular") or "")
            self.assertTrue(sesion.datos.get("email_no_tiene"))
            self.assertFalse(sesion.finalizada)
            # La frase «Si prefieres, una persona…» del modelo no llegó al cliente.
            self.assertFalse(any("Si prefieres" in t["reply"] for t in c.turnos))

    def test_3_sin_telefono_ni_correo_pide_uno(self):
        with motor.entorno("ninguno") as modelo, activo(G3):
            c = ClienteConductor(self, modelo)
            c.di(TECHO)
            c.di("Hablar con una persona")
            c.di("Acepto")
            c.di(NOMBRE)
            c.di("no tengo")
            t = c.di("no tengo")
            self.assertEqual(t["reply"], cfg.PERSONA_PIDE_UNO)
            t = c.di(CORREO)
            self.assertIn("¿Seguimos?", t["reply"])


# ---------------------------------------------------------------------------
# 5) «no tengo correo», materiales y una dirección
# ---------------------------------------------------------------------------
FACHADA = "quiero pintar la fachada de mi casa, queda en la calle 5 # 10-20"
MATERIALES = "¿qué materiales me toca comprar?"
G5 = {
    # Defectuosa: toma la dirección como barrio. El validador la quita.
    cd.enmascarar(FACHADA): [
        salida("Listo, la pintura de la fachada de tu casa.", "preguntar_dato", "medida",
               [act("servicio", "pintar la fachada", "pintar la fachada"),
                act("ubicacion", "[DIRECCION]", "[DIRECCION]")]),
        salida("Listo, la pintura de la fachada de tu casa.", "preguntar_dato", "medida",
               [act("servicio", "pintar la fachada", "pintar la fachada")])],
    # Defectuosa: inventa quién pone los materiales; la corrección da las dos modalidades.
    MATERIALES: [salida("Tranquilo, nosotros nos encargamos de los materiales."),
                 salida(cfg.RESPUESTA_MATERIALES)],
    "son unos 30 metros cuadrados": salida(
        "Perfecto, unos 30 m².", "proponer_cotizacion", "", [act("medida", 30, "30 metros cuadrados", unidad="m2")]),
}


class N14DatosTests(Afirmaciones, TestCase):
    def setUp(self):
        cd.reiniciar()
        self.addCleanup(cd.reiniciar)

    def test_5_sin_correo_materiales_y_direccion(self):
        with motor.entorno("ninguno") as modelo, activo(G5) as falso:
            c = ClienteConductor(self, modelo)
            c.di(FACHADA)
            estado = _estado(c)
            self.assertFalse((estado["general"].get("ubicacion") or {}).get("valor"),
                             "una dirección nunca es el barrio")
            self.assertIn(vd.DIRECCION_NO_ES_BARRIO, [r["motivo"] for r in estado["rechazos"]])
            t = c.di(MATERIALES)
            self.assertIn("solo mano de obra", t["reply"])
            self.assertIn("mano de obra más materiales", t["reply"])
            self.assertNotIn("nos encargamos", t["reply"])
            self.assertTrue({vd.MATERIALES_UNA_MODALIDAD, vd.POLITICA_SIN_RESPALDO}
                            & {r["motivo"] for r in _estado(c)["rechazos"]})
            t = c.di("son unos 30 metros cuadrados")
            self.assertTrue(t["reply"].endswith(cfg.PREGUNTA_SEGUIR))
            c.di("Sí, sigamos")
            c.di("Acepto")
            c.di(NOMBRE)
            t = c.di(CELULAR)
            self.assertIn("correo", t["reply"])
            desde = len(c.turnos)
            t = c.di("no tengo correo")
            self.assertTrue(t["reply"].startswith(cfg.SIN_CORREO.strip()), t["reply"])
            self.assertIn("Marca en el mapa", t["reply"])
            self.assertTrue(_sesion(c).datos.get("email_no_tiene"))
            self.assertNotIn("teléfono", t["reply"])
            c.di(PIN)
            c.di("Sí, es correcto")
            t = c.di("Urbana")
            # La dirección dicha al inicio quedó como referencia tentativa: no se vuelve a pedir.
            self.assertNotIn("alguna referencia para llegar", vd.norm(t["reply"]))
            self.assertIn("calle 5", (_sesion(c).datos.get("referencia") or "").lower())
            for turno in c.turnos[desde:]:
                self.assertNotIn("correo", vd.norm(vd.pregunta_final(turno["reply"])))
                self.assertFalse(es_oferta_persona(turno), turno["reply"])
                self.assertNotRegex(turno["reply"], r"te (?:contactar|llamar)\w* por tel")
            _sin_barrio(self, c.turnos)
            self.assertEqual(falso.sin_guion, [])


# ---------------------------------------------------------------------------
# 6) «no solo preguntaba gracias»
# ---------------------------------------------------------------------------
BANOS = "¿hacen remodelaciones de baños?"
G6 = {
    BANOS: salida("Sí, remodelamos baños: pisos, enchapes, aparatos y acabados.", "responder", "",
                  [act("servicio", "remodelar el baño", "remodelaciones de baños")]),
}


class N14DespedidaTests(Afirmaciones, TestCase):
    def test_6_solo_preguntaba(self):
        with motor.entorno("ninguno") as modelo, activo(G6) as falso:
            c = ClienteConductor(self, modelo)
            c.di(BANOS)
            llamadas = falso.llamadas
            t = c.di("no solo preguntaba gracias")
            self.assertEqual(t["reply"], cfg.DESPEDIDA_SOLO_PREGUNTO)
            self.assertEqual(falso.llamadas, llamadas)
            self.assertNotIn("Retomamos", t["reply"])
            self.assertEqual(t["botones"], [])
            t = c.di("gracias")
            self.assertNotIn("Cuéntame", t["reply"])
            self.assertEqual(t["botones"], [])
            self.assertEqual(falso.sin_guion, [])


# El texto del modelo que se envía nunca lleva datos de contacto.
_ = llm_cliente
