# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n32.py
# -----------------------------------------------------------------------------
# Pruebas N32 (sin red; modelo simulado). Origen: la corrida con el modelo
# real del 7-dic-2026 (45/46; c62 fallaba).
# - Parte 1: un servicio libre («instalar una piscina») no hereda los m² de otro.
# - Parte 2: el precio en la toma de datos lo arman las reglas y se retoma el paso.
# - Parte 3: la pregunta del paso siempre al final; la guarda de molestia por
#   reglas antes del modelo (1.ª, 2.ª con persona, 3.ª con el texto fijo).
# - Parte 4: fuera de tema tras el envío y tras el cierre; la persona tras el
#   cierre con el WhatsApp.
# - Parte 5: pedir corregir un dato tras el envío deja la nota y «con cambios».
# - Parte 6: el acuse en el primer turno («Anoto: …») si quedó solo «¿Seguimos…?».
# Correr: python manage.py test tests.guiones.test_n32 --parallel 1
# =============================================================================
from django.test import SimpleTestCase, override_settings

from apps.chatbot.engine import conductor
from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import post_envio
from apps.chatbot.engine.rules import regex_validators as rv
from tests.guiones.caminos import escenarios as e
from tests.guiones.caminos import motor_caminos as mc
from tests.guiones.conductor_falso import act, salida
from tests.guiones.test_n30 import _Conversacion

DATOS_HASTA_NOMBRE = ["Sí, sigamos", "Acepto"]
NO_ENTIENDO = "no entiendo"
TRAS_ENVIO = "Tu solicitud ya está registrada; si necesitas algo sobre ella, dime."


class ServicioLibreTests(_Conversacion):
    """Parte 1."""

    def test_piscina_sin_los_m2_de_la_pintura(self):
        conv = self.charla([e.SALA, "y también quiero instalar una piscina", "Sí, sigamos"] + list(mc.PASOS_DATOS[:-1]))
        resumen = conv.turnos[-1]["reply"]
        self.assertIn("Instalar una piscina (por definir en la visita)", resumen)
        self.assertNotIn("piscina de unos", resumen)
        self.assertIn("• Área: 40 m²", resumen)
        piscina = next(s for s in conv.estado()["servicios"] if s.get("libre"))
        valor = ((piscina.get("medida") or {}).get("valor") or {})
        self.assertIsNone(valor.get("valor"))  # a lo sumo «por medir en la visita»

    def test_pergola_tampoco_hereda(self):
        conv = self.charla([e.SALA, "además una pérgola de madera", "Sí, sigamos"] + list(mc.PASOS_DATOS[:-1]))
        self.assertNotIn("pérgola de madera de unos", conv.turnos[-1]["reply"])


class PrecioEnDatosTests(_Conversacion):
    """Parte 2."""

    def test_con_area_el_total_y_el_paso(self):
        conv = self.charla([e.SALA] + DATOS_HASTA_NOMBRE + ["cuanto me va a costar?"])
        turno = conv.turnos[-1]
        self.assertIn("Con 40 m², serían aproximadamente", turno["reply"])
        self.assertIn("$", turno["reply"])
        self.assertTrue(turno["reply"].endswith("¿Cuál es tu nombre completo?") or
                        turno["reply"].endswith("¿cuál es tu nombre completo?"), turno["reply"])
        self.assertNotIn("exterior", turno["reply"])
        self.assertEqual(turno["conductor"], 0)
        self.assertNotIn("¿Seguimos con la cotización?", turno["reply"])

    def test_en_otro_paso_y_con_errores(self):
        conv = self.charla([e.SALA] + DATOS_HASTA_NOMBRE + ["Ana Prueba", "3001112233", "KUANTO VALE?"])
        turno = conv.turnos[-1]
        self.assertIn("$", turno["reply"])
        self.assertIn("correo", vd_pregunta(turno["reply"]))
        self.assertEqual(turno["conductor"], 0)

    def test_sin_area_la_referencia_por_variante(self):
        conv = self.charla([e.CASA, "No la sé", "Sí, sigamos", "Acepto", "cuanto cuesta?"])
        turno = conv.turnos[-1]
        self.assertIn("Como referencia", turno["reply"])
        self.assertIn("nombre completo", vd_pregunta(turno["reply"]))
        self.assertEqual(turno["conductor"], 0)

    def test_fachada_solo_exterior(self):
        conv = self.charla(["quiero pintar la fachada", "Sí, sigamos", "Acepto", "cuanto cuesta?"])
        turno = conv.turnos[-1]
        self.assertIn("exterior", turno["reply"])
        self.assertNotIn("a una mano", turno["reply"])

    @override_settings(CONDUCTOR_ESTIMADO_TOTAL_ACTIVO=False)
    def test_sin_el_interruptor_del_total_la_referencia(self):
        conv = self.charla([e.SALA] + DATOS_HASTA_NOMBRE + ["cuanto me va a costar?"])
        turno = conv.turnos[-1]
        self.assertNotIn("serían aproximadamente", turno["reply"])
        self.assertIn("Como referencia", turno["reply"])
        self.assertIn("nombre completo", vd_pregunta(turno["reply"]))

    @override_settings(CONDUCTOR_ESTIMADO_ACTIVO=False)
    def test_sin_rango_el_texto_sin_cifras(self):
        conv = self.charla([e.SALA] + DATOS_HASTA_NOMBRE + ["cuanto me va a costar?"])
        turno = conv.turnos[-1]
        self.assertIn(cfg.PRECIO_EN_DATOS_SIN_CIFRAS, turno["reply"])
        self.assertNotIn("$", turno["reply"])
        self.assertEqual(turno["conductor"], 0)

    def test_precio_de_otra_cosa_no(self):
        conv = self.charla([e.SALA] + DATOS_HASTA_NOMBRE + ["Cuanto cuesta un computador?"])
        self.assertIn("con ese tema no puedo ayudarte", conv.turnos[-1]["reply"])
        self.assertNotIn("$", conv.turnos[-1]["reply"])


def vd_pregunta(texto: str) -> str:
    from apps.chatbot.engine import conductor_validador as vd
    return vd.pregunta_final(texto)


class PasoSinSalidaTests(_Conversacion):
    """Parte 3."""

    def test_escalera_de_molestia(self):
        conv = self.charla([e.SALA] + DATOS_HASTA_NOMBRE + [NO_ENTIENDO] * 4)
        respuestas = [t["reply"] for t in conv.turnos[3:]]
        for i, r in enumerate(respuestas):
            if i != 2:  # N34: la 3.ª es el texto fijo solo
                self.assertIn("nombre completo", vd_pregunta(r), r)
            self.assertNotIn("Lo siento, no entiendo", r)
        self.assertTrue(respuestas[0].startswith(cfg.MOLESTIA_PRIMERA))
        self.assertIn(cfg.OFRECE_PERSONA, respuestas[1])
        self.assertEqual(respuestas[2], cfg.MOLESTIA_TERCERA)
        self.assertTrue(respuestas[3].startswith(cfg.MOLESTIA_INSISTE), respuestas[3])  # no repite el texto
        self.assertIn("Prefiero hablar con una persona", conv.turnos[5]["botones"])  # la 3.ª, con el botón
        self.assertEqual(sum(t["conductor"] for t in conv.turnos[3:]), 0)

    def test_en_el_celular_no_ofrece_persona(self):
        conv = self.charla([e.SALA] + DATOS_HASTA_NOMBRE + ["Ana Prueba", NO_ENTIENDO, NO_ENTIENDO, NO_ENTIENDO])
        for t in conv.turnos[4:]:
            self.assertNotIn("una persona", t["reply"])
            self.assertIn("celular", vd_pregunta(t["reply"]), t["reply"])

    def test_la_pregunta_del_modelo_sin_paso_se_completa(self):
        lo_siento = salida("Lo siento, no entiendo.")
        dudas = ["¿y eso por qué?", "¿y luego qué?", "¿y entonces?"]
        conv = self.charla([e.SALA] + DATOS_HASTA_NOMBRE + dudas, {d: lo_siento for d in dudas})
        for t in conv.turnos[3:]:
            self.assertIn("nombre completo", vd_pregunta(t["reply"]), t["reply"])

    def test_tiene_pregunta_del_paso(self):
        paso = "Para que nuestro equipo te contacte, ¿cuál es tu nombre completo?"
        self.assertTrue(conductor._tiene_pregunta_del_paso("Claro. " + paso, paso))
        self.assertFalse(conductor._tiene_pregunta_del_paso("Lo siento, no entiendo.", paso))
        self.assertTrue(conductor._tiene_pregunta_del_paso(cfg.RETOMA_HORARIO, cfg.RETOMA_HORARIO))


class FueraDeTemaTrasEnvioTests(_Conversacion):
    """Parte 4."""

    def test_tras_enviar(self):
        conv = self.charla(e.ENVIADA + ["Cuanto cuesta un computador?"])
        turno = conv.turnos[-1]
        self.assertEqual(turno["reply"], cfg.FUERA_DE_ALCANCE_TRAS_ENVIO)
        self.assertIn(TRAS_ENVIO, turno["reply"])
        self.assertNotIn("No te preocupes", turno["reply"])
        self.assertEqual(turno["origen"], "reglas")

    def test_tras_cerrar(self):
        conv = self.charla(e.CERRADA + ["Cuanto cuesta un computador?", "Pero necesito que me busques eso"])
        self.assertEqual(conv.turnos[-2]["reply"], cfg.FUERA_DE_ALCANCE_TRAS_ENVIO)
        self.assertEqual(conv.turnos[-1]["reply"], post_envio.TEXTO_CERRADA)  # el resto, como estaba

    def test_persona_tras_cerrar(self):
        conv = self.charla(e.CERRADA + ["quiero hablar con una persona"])
        reply = conv.turnos[-1]["reply"]
        self.assertIn("WhatsApp", reply)
        self.assertNotIn("no puedo modificarla", reply)
        self.assertEqual(conv.turnos[-1]["conductor"], 0)

    def test_tras_enviar_el_precio_sigue_igual(self):
        conv = self.charla(e.ENVIADA + ["cuanto me saldría todo más o menos?"])
        self.assertIn("Con 40 m², serían aproximadamente", conv.turnos[-1]["reply"])


class CorreccionTrasEnvioTests(_Conversacion):
    """Parte 5."""

    def _revisar(self, mensajes, dato):
        conv = self.charla(e.ENVIADA + mensajes)
        solicitud = conv.solicitud()
        solicitud.refresh_from_db()
        self.assertIn(f"El cliente pidió corregir: {dato}", solicitud.notas_internas)
        self.assertTrue(solicitud.con_cambios_cliente)
        return conv, solicitud

    def test_correo_y_luego_no(self):
        _, solicitud = self._revisar(["me equivoqué en el correo, lo puedo corregir?", "no gracias"], "correo")
        self.assertEqual(solicitud.cambios_cliente.count(), 1)

    def test_fecha_de_la_visita(self):
        self._revisar(["puedo cambiar la fecha de la visita?", "no"], "fecha de la visita")

    def test_celular_y_direccion(self):
        self._revisar(["quiero cambiar mi celular"], "celular")
        self._revisar(["quiero corregir la dirección"], "dirección")


class DatoACorregirTests(SimpleTestCase):
    def test_dato(self):
        casos = {"me equivoque en el correo": "correo", "quiero cambiar mi celular": "celular",
                 "puedo cambiar la fecha de la visita": "fecha de la visita",
                 "quiero corregir la direccion": "dirección", "cambiar mi nombre": "nombre",
                 "quiero corregir algo": "datos"}
        for texto, dato in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(post_envio.dato_a_corregir(rv.normalizar(texto)), dato)


class AcuseTests(_Conversacion):
    """Parte 6."""

    SOLO_SEGUIR = salida("¿Seguimos con la cotización?", "proponer_cotizacion", "",
                         [act("servicio", "pintar la sala", "pintar la sala"),
                          act("medida", 40, "40 metros cuadrados", unidad="m2")])

    def test_primer_turno(self):
        conv = self.charla([e.SALA], {e.SALA: self.SOLO_SEGUIR})
        # N47 (1c): después del acuse, el total con la medida.
        self.assertTrue(conv.turnos[0]["reply"].startswith(
            "Anoto: pintura interior de la sala, 40 m². Con 40 m², serían aproximadamente"), conv.turnos[0]["reply"])
        self.assertTrue(conv.turnos[0]["reply"].endswith("¿Seguimos con la cotización?"))

    def test_con_saludo(self):
        modelo = {e.SALA: salida("¡Hola! ¿Seguimos con la cotización?", "proponer_cotizacion", "")}
        conv = self.charla([e.SALA], modelo)
        self.assertIn("Anoto: pintura interior de la sala, 40 m². Con 40 m²", conv.turnos[0]["reply"])

    def test_enchape_del_bano(self):
        texto = "quiero enchapar el baño de 12 m2"
        conv = self.charla([texto], {texto: salida("¿Seguimos con la cotización?", "proponer_cotizacion", "")})
        self.assertTrue(conv.turnos[0]["reply"].startswith("Anoto: enchape de cerámica del baño, 12 m²."),
                        conv.turnos[0]["reply"])

    def test_no_si_el_modelo_dijo_algo(self):
        # N38: SALA_MODELO explícito («Listo: la pintura de la sala, unos 40 m².»).
        # Antes charla([e.SALA]) no pasaba salida y el falso respondía «Te
        # entiendo.», que desde N37 es RESPUESTA_VACIA (y entonces sí va el acuse).
        conv = self.charla([e.SALA], {e.SALA: e.SALA_MODELO})
        self.assertIn("pintura de la sala", conv.turnos[0]["reply"])
        self.assertNotIn("Anoto:", conv.turnos[0]["reply"])

    def test_si_el_modelo_solo_dijo_relleno(self):
        # N38: «Te entiendo.» es vacía: responden las reglas y va el acuse.
        conv = self.charla([e.SALA], {e.SALA: salida("Te entiendo.", "responder", "",
                                                     [act("servicio", "pintar la sala", "pintar la sala"),
                                                      act("medida", 40, "40 metros cuadrados", unidad="m2")])})
        self.assertIn("Anoto: pintura interior de la sala, 40 m².", conv.turnos[0]["reply"])

    def test_no_sin_medida(self):
        modelo = {e.CASA: salida("¿Seguimos con la cotización?", "proponer_cotizacion", "")}
        conv = self.charla([e.CASA], modelo)
        self.assertNotIn("m²", conv.turnos[0]["reply"])

    def test_no_en_el_segundo_turno(self):
        modelo = {"una pregunta": salida("¿Seguimos con la cotización?", "proponer_cotizacion", "")}
        conv = self.charla([e.SALA, "una pregunta"], modelo)
        self.assertNotIn("Anoto:", conv.turnos[1]["reply"])
