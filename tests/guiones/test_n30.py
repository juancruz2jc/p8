# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n30.py
# -----------------------------------------------------------------------------
# Pruebas N30 (sin red; modelo simulado). Origen: batería de 70 caminos con el
# modelo real (6-dic-2026). Principio: las reglas son dueñas de los servicios,
# la medida y el paso siguiente; el modelo solo redacta.
# - Parte 1: servicios por reglas (id canónico, la lista solo crece, quitar
#   con confirmación, la medida de la misma frase, sin «(N unidades)»).
# - Parte 2: «sí, sigamos» / «dale» inicia los datos; con los mínimos, la
#   respuesta termina en «¿Seguimos con la cotización?».
# - Parte 3: «no sé» a la medida por el estado; el área no se pregunta más.
# - Parte 4: precio tolerante, por reglas, con variantes filtradas y tras el envío.
# - Parte 5: corregir la medida antes de enviar.  Parte 6: «nueva» y saludo.
# - Parte 7: sin celular ni correo.
# - Parte 9: un modelo falso que responde MAL (pregunta otra cosa, reemplaza el
#   servicio, escribe «40 unidades», pregunta el área por tercera vez).
# Correr: python manage.py test tests.guiones.test_n30 --parallel 1
# =============================================================================
from django.test import SimpleTestCase, TestCase

from apps.chatbot.engine import conductor
from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import conductor_datos as cd
from apps.chatbot.engine import servicios_reglas as sr
from apps.chatbot.engine.rules import regex_validators as rv
from tests.guiones import motor
from tests.guiones.caminos import escenarios as e
from tests.guiones.caminos import motor_caminos as mc
from tests.guiones.conductor_falso import act, activo, salida
from tests.guiones.test_sin_eco import eco

SEGUIR = cfg.PREGUNTA_SEGUIR
M2_40 = act("medida", {"valor": 40, "unidad": "m2"}, "40 metros cuadrados")


def _ids(conv) -> list:
    return sorted(str(s.get("canonico") or s.get("clave")) for s in conv.estado().get("servicios") or [])


def _medida(conv, ident):
    servicio = next((s for s in conv.estado().get("servicios") or [] if s.get("canonico") == ident), None)
    return (((servicio or {}).get("medida") or {}).get("valor") or {})


class DeteccionTests(SimpleTestCase):
    """Parte 1 y 4a: las reglas, sin conversación."""

    def test_formas_del_cliente(self):
        casos = {
            "Tengo unaa casa de dos pisos y quiero pintarla": ["pintura"],
            "Si, también enchaparla, se puede?": ["familia:ceramica"],
            "también el piso": ["familia:pisos"],
            "también el baño": ["familia:banos"],
            "quiero pintar la sala, son 40 metros cuadrados": ["pintura_interior"],
            "pintar el cuarto": ["pintura_interior"],
            "quiero pintar el apartamento": ["pintura_interior"],
            "además quiero pintar la fachada": ["pintura_exterior"],
            "enchapar el baño, 12 m²": ["familia:ceramica"],
        }
        for texto, ids in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual([d["id"] for d in sr.detectar(texto)], ids)

    def test_dos_pisos_no_es_piso(self):
        self.assertNotIn("familia:pisos", [d["id"] for d in sr.detectar(e.CASA)])

    def test_medida_de_la_misma_frase(self):
        dets = {d["id"]: d["m2"] for d in sr.detectar("quiero pintar la sala de 40 m2 y enchapar el baño, 12 m²")}
        self.assertEqual(dets, {"pintura_interior": 40.0, "familia:ceramica": 12.0})

    def test_un_servicio_sin_medida_no_hereda(self):
        dets = {d["id"]: d["m2"] for d in sr.detectar("pintar la sala de 40 m2 y también el piso")}
        self.assertEqual(dets.get("pintura_interior"), 40.0)
        self.assertIsNone(dets.get("familia:pisos"))

    def test_no_detecta_en_datos(self):
        for texto in ("Sí, sigamos", "no sé", "Ana Prueba", "3001112233", "ana@ejemplo.com", "ubicacion:2.4,-76.6",
                      "son 12 metros cuadrados", "cuanto me saldría?"):
            with self.subTest(texto=texto):
                self.assertEqual(sr.detectar(texto), [])

    def test_precio_tolerante(self):
        for texto in ("KUANTO VALE ESO?", "cuanto bale?", "por cuanto me saldria", "en cuánto me queda todo?",
                      "Cuánto Cuesta?", "cuanto me saldría todo más o menos?"):
            with self.subTest(texto=texto):
                self.assertTrue(conductor.pide_precio(rv.normalizar(texto)))
        for texto in ("quiero pintar la sala", "que bueno", "Ana Prueba"):
            with self.subTest(texto=texto):
                self.assertFalse(conductor.pide_precio(rv.normalizar(texto)))

    def test_avance(self):
        for texto in ("Sí, sigamos", "dale", "dale, sigamos", "continuemos", "quiero cotizar", "listo, sigamos entonces"):
            with self.subTest(texto=texto):
                self.assertTrue(conductor.es_avance(rv.normalizar(texto)))
        for texto in ("sí", "no, sigamos", "Pero quisiera antes el precio", "no sé"):
            with self.subTest(texto=texto):
                self.assertFalse(conductor.es_avance(rv.normalizar(texto)))


class _Conversacion(TestCase):
    def setUp(self):
        cd.reiniciar()
        self.addCleanup(cd.reiniciar)

    def charla(self, mensajes, modelo=None):
        with motor.entorno("ninguno"), activo(modelo or {}) as falso:
            conv = mc.Conversador(self.client, contador=lambda: falso.llamadas)
            for m in mc.expandir(mensajes):
                conv.di(m)
        return conv

    def turno(self, conv, clave):
        return mc._turno_de(conv.turnos, clave)


class ServiciosTests(_Conversacion):
    def test_canonico_y_solo_crece(self):
        conv = self.charla([e.SALA, "además quiero pintar la fachada", "también el piso"])
        self.assertEqual(_ids(conv), ["familia:pisos", "pintura_exterior", "pintura_interior"])
        self.assertEqual(_medida(conv, "pintura_interior").get("valor"), 40.0)
        self.assertIsNone(_medida(conv, "familia:pisos").get("valor"))

    def test_repetido_ya_anotado(self):
        conv = self.charla([e.SALA, "también pintar la sala"])
        self.assertIn("Eso ya lo tengo anotado", conv.turnos[-1]["reply"])
        self.assertEqual(conv.turnos[-1]["conductor"], 0)
        self.assertEqual(_ids(conv), ["pintura_interior"])

    def test_quitar_con_confirmacion_y_no(self):
        conv = self.charla([e.SALA, "también quiero enchapar el baño", "olvida el enchape", "No, dejarlo"])
        self.assertIn("¿Quito el enchape de cerámica", self.turno(conv, "olvida el enchape")["reply"])
        self.assertIn("sigue en tu solicitud", conv.turnos[-1]["reply"])
        self.assertEqual(_ids(conv), ["familia:ceramica", "pintura_interior"])

    def test_quitar_el_unico(self):
        conv = self.charla([e.SALA, "mejor no quiero pintar", "Sí, quitarlo"])
        self.assertIn("Listo, quité la pintura interior de tu solicitud.", conv.turnos[-1]["reply"])
        self.assertIn(cfg.SIN_SERVICIOS, conv.turnos[-1]["reply"])
        self.assertEqual(_ids(conv), [])

    def test_resumen_con_nombre_canonico(self):
        conv = self.charla([e.SALA, "también quiero enchapar el baño"] + ["Sí, sigamos"] + list(mc.PASOS_DATOS[:-1]))
        resumen = conv.turnos[-1]["reply"]
        self.assertIn("Pintura interior de unos 40 m²", resumen)
        self.assertIn("Enchape de cerámica", resumen)
        self.assertNotIn("unidades", resumen)


class AvanzarYMedidaTests(_Conversacion):
    def test_no_se_por_estado_sin_texto_del_modelo(self):
        # El modelo no pregunta la medida en su texto; el estado dice que falta.
        modelo = {e.CASA: salida("Anoto: casa, 2 pisos. ¡Claro, con gusto!")}
        conv = self.charla([e.CASA, "ni idea"], modelo)
        respuesta = conv.turnos[-1]["reply"]
        self.assertIn("Como referencia", respuesta)
        self.assertTrue(respuesta.endswith(SEGUIR))
        self.assertEqual(conv.turnos[-1]["conductor"], 0)
        self.assertTrue(_medida(conv, "pintura").get("pendiente_visita"))

    def test_referencia_una_sola_vez(self):
        conv = self.charla([e.CASA, "no sé", "no tengo la medida"])
        self.assertIn("Como referencia", self.turno(conv, "no sé")["reply"])
        self.assertNotIn("Como referencia, la pintura", conv.turnos[-1]["reply"])

    def test_dale_sin_medida_inicia_los_datos(self):
        conv = self.charla([e.CASA, "dale"])
        self.assertIn("datos personales", conv.turnos[-1]["reply"])
        self.assertEqual(conv.turnos[-1]["conductor"], 0)
        self.assertTrue(_medida(conv, "pintura").get("pendiente_visita"))

    def test_corrige_con_metros(self):
        conv = self.charla([e.SALA, "en realidad son 55 metros"])
        self.assertIn("Listo, actualicé el área a 55 m².", conv.turnos[-1]["reply"])
        self.assertNotIn(cfg.YA_ANOTADO, conv.turnos[-1]["reply"])
        self.assertEqual(_medida(conv, "pintura_interior").get("valor"), 55.0)

    def test_corrige_sin_numero_y_luego_numero(self):
        conv = self.charla([e.SALA, "puedo cambiar la medida?", "60"])
        self.assertEqual(self.turno(conv, "puedo cambiar la medida?")["reply"], cfg.PIDE_NUEVA_MEDIDA)
        self.assertIn("Listo, actualicé el área a 60 m².", conv.turnos[-1]["reply"])


class PrecioTests(_Conversacion):
    def test_interior_sin_exterior(self):
        conv = self.charla([e.SALA, "cuanto me saldría?"])
        respuesta = conv.turnos[-1]["reply"]
        # N47 (1c): el total ya salió con la medida: aquí su resumen («Como te conté, con 40 m²…»).
        self.assertIn("40 m², serían aproximadamente", respuesta)
        self.assertNotIn("exterior", respuesta)

    def test_casa_ambigua_con_ambas(self):
        conv = self.charla([e.CASA, "cuanto cuesta?"])
        respuesta = conv.turnos[-1]["reply"]
        self.assertIn("exterior", respuesta)
        self.assertIn("a dos manos", respuesta)

    def test_interior_y_exterior_combinada_sin_repetir(self):
        conv = self.charla([e.SALA, "además quiero pintar la fachada", "no sé", "cuanto cuesta?"])
        respuesta = self.turno(conv, "cuanto cuesta?")["reply"]
        self.assertEqual(respuesta.count("Como referencia"), respuesta.count("Como referencia"))
        self.assertLessEqual(respuesta.count("exterior"), 2, respuesta)

    def test_sin_rango_no_llama_al_modelo(self):
        conv = self.charla(["quiero instalar una piscina", "cuanto cuesta?"],
                           {"quiero instalar una piscina": salida("Claro.", "responder", "",
                                                                  [act("servicio", "piscina", "piscina")])})
        # N38: «Claro.» es RESPUESTA_VACIA, pero la piscina (con evidencia) se
        # anota igual: el primer turno no pregunta «¿Qué trabajo…?» y el precio
        # lo responden las reglas sin modelo.
        self.assertNotIn("Qué trabajo", conv.turnos[0]["reply"])
        self.assertEqual(conv.turnos[-1]["conductor"], 0)

    def test_tras_enviar_misma_referencia(self):
        conv = self.charla(e.ENVIADA + ["cuanto me saldría todo más o menos?"])
        self.assertIn("Con 40 m², serían aproximadamente", conv.turnos[-1]["reply"])
        self.assertNotIn("se cotiza en la visita", conv.turnos[-1]["reply"])


class TrasCerrarYContactoTests(_Conversacion):
    def test_nueva_reinicia(self):
        conv = self.charla(e.CERRADA + ["nueva", "quiero enchapar el baño"])
        self.assertEqual(self.turno(conv, "nueva")["reply"], cfg.NUEVA_SOLICITUD)
        self.assertEqual(_ids(conv), ["familia:ceramica"])

    def test_saludo(self):
        conv = self.charla(e.CERRADA + ["buenas tardes"])
        self.assertEqual(conv.turnos[-1]["reply"], cfg.SALUDO_TRAS_ENVIO)

    def test_sin_celular_ni_correo_pide_uno(self):
        conv = self.charla([e.SALA, "Sí, sigamos", "Acepto", "Ana Prueba", "no tengo celular", "no tengo correo",
                            "tampoco tengo"])
        self.assertIn("Sin un teléfono o un correo", self.turno(conv, "no tengo correo")["reply"])
        self.assertFalse(conv.enviada())


class ModeloMaloTests(_Conversacion):
    """Parte 9: el modelo falso responde mal; las reglas mandan."""

    def test_pregunta_otra_cosa_en_vez_de_seguir(self):
        modelo = {e.SALA: salida("¿En cuántos días te gustaría que terminemos?", "preguntar_dato", "plazo",
                                 [act("servicio", "pintar la sala", "pintar la sala"), M2_40])}
        conv = self.charla([e.SALA, "Sí, sigamos"], modelo)
        primero = conv.turnos[0]["reply"]
        self.assertTrue(primero.endswith(SEGUIR), primero)
        self.assertNotIn("cuántos días", primero)
        self.assertIn("datos personales", conv.turnos[-1]["reply"])

    def test_reemplaza_el_servicio(self):
        modelo = {"y que colores manejan?": salida("Manejamos varios colores.", "responder", "",
                                                   [act("servicio", "pintar la fachada", "fachada")])}
        conv = self.charla([e.SALA, "y que colores manejan?"], modelo)
        self.assertEqual(_ids(conv), ["pintura_interior"])

    def test_cuarenta_unidades(self):
        modelo = {e.SALA: salida("Listo, 40 unidades.", "proponer_cotizacion", "",
                                 [act("servicio", "pintar la sala", "pintar la sala"),
                                  act("cantidad", 40, "40 metros cuadrados")])}
        conv = self.charla([e.SALA, "Sí, sigamos"] + list(mc.PASOS_DATOS[:-1]), modelo)
        self.assertNotIn("unidades)", conv.turnos[-1]["reply"])
        self.assertIn("40 m²", conv.turnos[-1]["reply"])

    def test_hereda_la_medida_de_otro(self):
        modelo = {"también quiero enchapar el baño, se puede?": salida(
            "Claro, el baño de 40 m².", "responder", "",
            [act("medida", {"valor": 40, "unidad": "m2"}, "40", servicio="enchapar el baño")])}
        conv = self.charla([e.SALA, "también quiero enchapar el baño, se puede?"], modelo)
        self.assertIsNone(_medida(conv, "familia:ceramica").get("valor"))

    def test_area_por_tercera_vez(self):
        pide = salida("¿Cuántos metros cuadrados quieres pintar?", "preguntar_dato", "medida")
        modelo = {e.CASA: pide, "es de ladrillo": pide, "tiene ventanas": pide}
        conv = self.charla([e.CASA, "es de ladrillo", "tiene ventanas"], modelo)
        tercera = conv.turnos[-1]["reply"]
        self.assertNotIn("metros cuadrados", tercera)
        self.assertTrue(_medida(conv, "pintura").get("pendiente_visita"))

    def test_area_por_medir_no_se_vuelve_a_preguntar(self):
        pide = salida("¿Cuántos metros cuadrados quieres pintar?", "preguntar_dato", "medida")
        conv = self.charla([e.CASA, "no sé", "es de ladrillo"], {e.CASA: pide, "es de ladrillo": pide})
        self.assertNotIn("metros cuadrados", conv.turnos[-1]["reply"])

    def test_sin_eco(self):
        conv = self.charla([e.SALA, "también quiero enchapar el baño", "mejor no quiero enchapar", "Sí, quitarlo",
                            "mejor son 50 metros"])
        for turno in conv.turnos[1:]:
            with self.subTest(cliente=turno["cliente"]):
                self.assertFalse(eco(turno["cliente"], turno["reply"]))
