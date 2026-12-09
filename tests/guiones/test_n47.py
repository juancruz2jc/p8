# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n47.py
# -----------------------------------------------------------------------------
# Pruebas N47 (volver a dar estimados en la mayoría de los casos). Sin red ni
# modelo real (el modelo falso de conductor_falso cuando hace falta).
# 0. El piloto enciende los estimados (operacion/start_piloto.ps1).
# 1. Varias filas del 04: variantes con su rango (pintura por manos y
#    exterior), fachada con la alternativa de remodelación (28), más de 4
#    variantes (pisos) con botones; techo y goteras sin la fila de otro trabajo.
# 2. Modalidad: «ya compré los materiales», «tengo la pintura», «solo la mano
#    de obra»: por reglas, rango de mano de obra, en la ficha, la solicitud y
#    observaciones; los estimados siguientes la usan.
# 3. Nunca el texto genérico cuando hay precio (barrido de todo el catálogo),
#    repetir la pregunta no repite el texto, goteras con honestidad, precio
#    tras enviar, modelo rechazado y casa desde cero.
# 4. La medida de un trabajo no pasa al que se agrega después.
# Conversaciones del piloto del 8-dic: 2 (goteras + pintura), 6 (fachada),
# 9 (materiales de la cocina) y la casa desde cero.
# Correr: python manage.py test tests.guiones.test_n47 --parallel 1
# =============================================================================
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from apps.chatbot.engine import conductor
from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import estimado_referencial as er
from apps.chatbot.engine import estimado_siempre as es
from apps.chatbot.engine.rules import regex_validators as rv
from apps.chatbot.engine.rules import servicios_catalogo
from tests.guiones.caminos.motor_caminos import DATOS, VISITA
from tests.guiones.conductor_falso import salida
from tests.guiones.test_n30 import _Conversacion

GENERICO = "El valor depende de las medidas y del estado de la obra"
GOTERAS = ["Quiero tapar una goteras de mi casa", "Unos 6x5m2"]


def _sin_generico(prueba, texto):
    prueba.assertNotIn(GENERICO, texto)


class PilotoTests(SimpleTestCase):
    """0: el lanzador del piloto enciende el rango y el total (base.py los deja apagados)."""

    def test_estimados_encendidos(self):
        guion = (Path(settings.BASE_DIR) / "operacion" / "start_piloto.ps1").read_text(encoding="utf-8-sig")
        self.assertIn("$env:CONDUCTOR_ESTIMADO_ACTIVO = 'True'", guion)
        self.assertIn("$env:CONDUCTOR_ESTIMADO_TOTAL_ACTIVO = 'True'", guion)


class ConversacionGoterasPinturaTests(_Conversacion):
    """Conversación 2 del piloto: goteras de 30 m² y después la pintura."""

    def test_completa(self):
        conv = self.charla(GOTERAS + ["Me puedes decir cuanto vale ?", "Ni un estimado me puedes dar ?",
                                      "También quiero pintar mi casa", "De eso me puedes decir el precio ?"])
        vale, otra, pintar, precio = (t["reply"] for t in conv.turnos[2:])
        # Goteras: sin fila del 04, dicho con honestidad, con seguir o una persona; nunca el cielo raso.
        self.assertIn("Para las goteras no tenemos un precio de referencia, porque depende de la causa", vale)
        self.assertIn("Hablar con una persona", conv.turnos[2]["botones"])
        self.assertTrue(otra.startswith("Como te conté, para las goteras"), otra)
        for texto in (vale, otra):
            _sin_generico(self, texto)
            self.assertNotIn("PVC", texto)
            self.assertNotIn("$", texto)
        # La pintura no hereda los 30 m²: se pregunta su medida.
        self.assertIn("¿Más o menos cuánto mide lo que quieres pintar?", pintar)
        pintura = next(s for s in conv.estado()["servicios"] if "pintura" in s["clave"])
        self.assertIsNone(pintura.get("medida"))
        # «De eso»: las variantes de la pintura (interior por manos y exterior).
        for parte in ("exterior: $14.000–$22.000", "a una mano: $6.000–$9.000", "a dos manos: $15.000–$25.000"):
            self.assertIn(parte, precio)
        self.assertNotIn("30 m²", precio)

    def test_lo_mismo(self):
        conv = self.charla(GOTERAS + ["También quiero pintar mi casa", "lo mismo"])
        respuesta = conv.turnos[-1]["reply"]
        self.assertIn("Listo, anoté la misma medida, unos 30 m², para la pintura.", respuesta)
        self.assertIn("Con 30 m², serían aproximadamente", respuesta)
        pintura = next(s for s in conv.estado()["servicios"] if "pintura" in s["clave"])
        self.assertEqual(pintura["medida"]["valor"]["valor"], 30.0)

    def test_resumen_sin_area_heredada(self):
        conv = self.charla(GOTERAS + ["También quiero pintar mi casa", "Sí, sigamos", DATOS])
        resumen = next(t["reply"] for t in conv.turnos if "revisa tus datos" in t["reply"])
        self.assertIn("Goteras de unos 30 m²", resumen)
        self.assertNotIn("Pintura de unos 30 m²", resumen)


class ConversacionFachadaTests(_Conversacion):
    """Conversación 6 del piloto: pintar la fachada."""

    def test_precios_que_manejan(self):
        conv = self.charla(["QUiero pintar la fachada de mi casa, pero quisiera saber los precios que manejan"])
        respuesta = conv.turnos[-1]["reply"]
        self.assertIn("la pintura exterior en p8 va entre $14.000 y $22.000 por m² con materiales", respuesta)
        self.assertIn("Remodelación con reparación y estuco: entre $40.000 y $70.000 por m².", respuesta)
        self.assertLessEqual(len(respuesta.split()), 70)
        _sin_generico(self, respuesta)

    def test_con_medida_y_tras_enviar(self):
        conv = self.charla(["QUiero pintar la fachada de mi casa que mide unos 20 de ancho por 6 de alto",
                            "Sí, sigamos", DATOS, VISITA, "Pero me prometieron un presupuesto inicial"])
        medida = conv.turnos[0]["reply"]
        self.assertIn("Con 120 m², serían aproximadamente entre $1.680.000 y $2.640.000 con materiales", medida)
        self.assertIn("la remodelación de la fachada sería entre $4.800.000 y $8.400.000", medida)
        self.assertTrue(medida.endswith(cfg.PREGUNTA_SEGUIR))
        self.assertTrue(conv.enviada())
        despues = conv.turnos[-1]["reply"]
        self.assertIn("$1.680.000", despues)
        _sin_generico(self, despues)

    def test_costo_total_tras_enviar(self):
        conv = self.charla(["QUiero pintar la fachada de mi casa que mide unos 20 de ancho por 6 de alto",
                            "Sí, sigamos", DATOS, VISITA, "¿Cuánto saldría todo?"])
        self.assertIn("$1.680.000", conv.turnos[-1]["reply"])
        self.assertNotIn("se cotiza en la visita técnica", conv.turnos[-1]["reply"])


class ConversacionMaterialesCocinaTests(_Conversacion):
    """Conversación 9 del piloto: ya tiene los materiales de la cocina."""

    MENSAJE = ("Ya compré todos los materiales para remodelar mi cocina. Solamente necesito que ustedes realicen el "
               "trabajo. ¿Es posible contratar únicamente la mano de obra?\"")

    def test_solo_mano_de_obra(self):
        conv = self.charla(["Puedo comenzar la obra sin pagar ningún anticipo?", self.MENSAJE])
        turno = conv.turnos[-1]
        self.assertTrue(turno["reply"].startswith(es.SI_SOLO_MANO_OBRA), turno["reply"])
        self.assertIn("entre $2.500.000 y $5.500.000 por paquete solo en mano de obra", turno["reply"])
        self.assertNotIn("$6.000.000", turno["reply"])
        self.assertEqual(turno["conductor"], 0)
        estado = conv.estado()
        self.assertEqual(estado["modalidad"], es.SOLO_MANO_OBRA)
        self.assertIn(es.NOTA_MATERIALES, estado["notas_solicitud"])
        self.assertIn(es.NOTA_MODALIDAD[es.SOLO_MANO_OBRA], estado["notas_solicitud"])

    def test_llega_a_la_solicitud(self):
        conv = self.charla([self.MENSAJE, "El paquete completo", "Sí, sigamos", DATOS, VISITA])
        solicitud = conv.solicitud()
        self.assertIsNotNone(solicitud)
        self.assertIn(es.NOTA_MATERIALES, solicitud.observaciones)
        self.assertIn("solo mano de obra", solicitud.observaciones.lower())


class ModalidadTests(_Conversacion):
    """2: la modalidad dicha por el cliente; variantes y casos que no la activan."""

    def test_frases(self):
        for frase in ("Ya compré todos los materiales para remodelar mi cocina", "ya tengo la cerámica",
                      "yo pongo los materiales", "tengo la pintura", "los materiales los pongo yo",
                      "¿Es posible contratar únicamente la mano de obra?", "solo la mano de obra",
                      "quiero cotizar solo mano de obra"):
            self.assertEqual(es.modalidad_dicha(frase), es.SOLO_MANO_OBRA, frase)
        for frase in ("que ustedes pongan los materiales", "a todo costo", "mano de obra y materiales"):
            self.assertEqual(es.modalidad_dicha(frase), es.CON_MATERIALES, frase)
        for frase in ("Los materiales los debe comprar uno o los compran ustedes??", "no tengo los materiales",
                      "quiero pintar la sala", "¿incluye los materiales?", "no tengo la pintura todavía",
                      "¿el precio es solo mano de obra?", "__seguir_cotizacion_si__"):
            self.assertIsNone(es.modalidad_dicha(frase), frase)

    def test_enchape_solo_mano_de_obra(self):
        conv = self.charla(["quiero enchapar el baño, solo la mano de obra del enchape, cuánto sería"])
        respuesta = conv.turnos[-1]["reply"]
        self.assertIn("solo en mano de obra, con el material que tú pones", respuesta)
        self.assertNotIn("$110.000", respuesta)  # el precio con materiales no sale

    def test_los_estimados_siguientes_la_usan(self):
        conv = self.charla(["quiero pintar la sala, tengo la pintura", "son unos 40 m2", "cuánto sale?"])
        # Al dar la medida, el total solo en mano de obra; al pedir el precio, su resumen.
        for turno in conv.turnos[-2:]:
            self.assertIn("40 m², serían aproximadamente entre $160.000 y $720.000 solo en mano de obra",
                          turno["reply"])
            self.assertNotIn("con materiales", turno["reply"])

    def test_pregunta_de_materiales_no_la_activa(self):
        conv = self.charla(["quiero pintar la sala", "Los materiales los debe comprar uno o los compran ustedes??"])
        self.assertIsNone(conv.estado().get("modalidad"))


class VariantesTests(_Conversacion):
    """1: varias filas del 04 para un mismo trabajo."""

    def test_pintar_por_fuera(self):
        respuesta = self.charla(["cuánto cuesta pintar la casa por fuera"]).turnos[-1]["reply"]
        self.assertIn("la pintura exterior en p8 va entre $14.000 y $22.000 por m²", respuesta)
        self.assertIn("Remodelación con reparación y estuco", respuesta)

    def test_pintar_el_interior(self):
        respuesta = self.charla(["cuánto cuesta pintar el interior"]).turnos[-1]["reply"]
        self.assertIn("a una mano: $6.000–$9.000", respuesta)
        self.assertNotIn("exterior", respuesta)

    def test_piso_con_medida_y_botones(self):
        conv = self.charla(["cuánto cuesta cambiar el piso de la sala de 20 m²", "Porcelanato"])
        turno = conv.turnos[0]
        self.assertIn("Para el piso, con 20 m², serían aproximadamente entre $900.000 y $3.000.000 con materiales",
                      turno["reply"])
        self.assertNotIn("se cotiza en la visita técnica", turno["reply"])
        self.assertTrue(turno["reply"].endswith(er.ELEGIR_VARIANTE), turno["reply"])
        self.assertEqual(turno["botones"][:4], ["Cerámica o baldosa", "Porcelanato", "Laminado o vinílico",
                                                "Epóxico, antideslizante o concreto"])
        elegida = conv.turnos[-1]["reply"]
        self.assertIn("Con 20 m², serían aproximadamente entre $1.400.000 y $2.000.000 con materiales", elegida)
        self.assertIn("Variante elegida: Porcelanato", conv.estado()["notas_solicitud"])

    def test_bano_completo(self):
        respuesta = self.charla(["cuánto vale un baño completo"]).turnos[-1]["reply"]
        self.assertIn("entre $4.500.000 y $9.000.000 por paquete con materiales", respuesta)

    def test_techo_sigue_sin_cielo_raso(self):
        respuesta = self.charla(["cuánto cuesta cambiar el techo"]).turnos[-1]["reply"]
        self.assertNotIn("PVC", respuesta)
        self.assertNotIn("$", respuesta)

    def test_goteras_con_medida_sin_cielo_raso(self):
        conv = self.charla(GOTERAS + ["Ni un estimado me puedes dar ?"])
        self.assertNotIn("techo", conv.turnos[-1]["reply"])
        self.assertNotIn("PVC", conv.turnos[-1]["reply"])


class NuncaGenericoTests(_Conversacion):
    """3: el texto genérico solo sin ningún trabajo con fila del 04."""

    def test_todo_el_catalogo_tiene_estimado(self):
        datos = servicios_catalogo._cargar()["servicios_por_categoria"]
        aptos = [(c, i, s) for c, ss in datos.items() for i, s in ss.items() if er.apto(s, f"{c}:{i}")]
        self.assertGreater(len(aptos), 50)
        for categoria, ident, _ in aptos:
            calculo = er.calcular({"flujo_id": ident, "flujo_categoria": categoria, "tipo": {"valor": ident}})
            self.assertIsNotNone(calculo, f"{categoria}:{ident}")
            self.assertIn("$", calculo["texto"], f"{categoria}:{ident}")

    def test_preguntas_de_precio_del_catalogo(self):
        datos = servicios_catalogo._cargar()["servicios_por_categoria"]
        fallas = []
        for categoria, servicios in datos.items():
            for ident, servicio_ in servicios.items():
                if not er.apto(servicio_, f"{categoria}:{ident}"):
                    continue
                nombre = er._nombre_con_articulo(servicio_["nombre"])
                conv = self.charla([f"cuánto cuesta {nombre}"])
                respuesta = conv.turnos[-1]["reply"]
                if GENERICO in respuesta or cfg.PRECIO_EN_DATOS_SIN_CIFRAS in respuesta:
                    fallas.append(f"{categoria}:{ident} {nombre}: {respuesta[:90]}")
        self.assertEqual(fallas, [])

    def test_repetir_la_pregunta(self):
        conv = self.charla(["quiero pintar la fachada de mi casa", "cuánto sale?", "Ni un estimado me puedes dar?",
                            "Quisiera una cifra", "cuánto saldría más o menos"])
        respuestas = [t["reply"] for t in conv.turnos[1:]]
        for texto in respuestas:
            self.assertIn("$", texto)
            _sin_generico(self, texto)
        for a, b in zip(respuestas, respuestas[1:]):
            self.assertNotEqual(a, b)

    def test_pide_precio(self):
        for frase in ("Ni un estimado me puedes dar?", "Quisiera una cifra", "Pero me prometieron un presupuesto inicial",
                      "cuánto saldría más o menos"):
            self.assertTrue(conductor.pide_precio(rv.normalizar(frase)), frase)
        self.assertFalse(conductor.pide_precio(rv.normalizar("mi presupuesto es de 5 millones")))

    def test_casa_desde_cero(self):
        conv = self.charla(["Cuanto tiempo se demoraría en hacer una casa desde cero ?", "Y cuanto costaría??"])
        respuesta = conv.turnos[-1]["reply"]
        self.assertIn("se cotiza por etapas, con materiales: la cimentación", respuesta)
        _sin_generico(self, respuesta)

    def test_modelo_rechazado_por_negar_precios(self):
        modelo = {"Y cuanto costaría??": salida("No damos precios por aquí, eso se define en la visita.")}
        conv = self.charla(["Quiero construir una casa desde cero", "Y cuanto costaría??"], modelo)
        respuesta = conv.turnos[-1]["reply"]
        self.assertIn("se cotiza por etapas", respuesta)
        _sin_generico(self, respuesta)

    def test_sin_trabajo_sigue_la_respuesta_general(self):
        respuesta = self.charla(["qué precios manejan?"]).turnos[-1]["reply"]
        self.assertNotIn("Para las goteras", respuesta)

    def test_goteras_precio_directo(self):
        turno = self.charla(["cuánto cuesta arreglar unas goteras"]).turnos[-1]
        self.assertTrue(turno["reply"].startswith("Para las goteras no tenemos un precio de referencia"))
        self.assertEqual(turno["botones"], ["Seguir con la cotización", "Hablar con una persona"])
        self.assertTrue(turno["reply"].endswith(es.PREGUNTA_SIN_FILA))
