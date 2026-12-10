# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n51.py
# -----------------------------------------------------------------------------
# N51 (8-dic, noche): bloqueantes del piloto v3 (parte B). Las conversaciones
# completas están en los caminos c187–c196 (caminos/escenarios.py); aquí, las
# piezas sueltas:
# - B1: el número de la empresa no se enmascara; «WhatsApp al [TELEFONO]» se
#   repara en la guarda final; otro marcador en una respuesta de reglas también
#   pasa por la guarda.
# - B2: ningún motivo de rechazo devuelve «Eso lo define el equipo».
# - B3–B10: cierre, objetos, validador, porcelanato, paquete, varias medidas,
#   correo y saludo a mitad.
# Probar: python manage.py test tests.guiones.test_n51 --parallel 1
# =============================================================================
from unittest import mock

from django.test import SimpleTestCase

from apps.chatbot.engine import conductor
from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import conductor_estado as ce
from apps.chatbot.engine import conductor_validador as vd
from apps.chatbot.engine import conocimiento
from apps.chatbot.engine import guarda_final
from apps.chatbot.engine import llm_cliente
from apps.chatbot.engine import preguntas_reglas as pr
from apps.chatbot.engine.rules import regex_validators as rv
from tests.guiones.caminos import escenarios as e
from tests.guiones.caminos import motor_caminos as mc
from tests.guiones.conductor_falso import salida
from tests.guiones.test_n30 import _Conversacion

NUMERO = "+57 312 319 8088"
HASTA_ENVIO = [e.SALA, "Sí, sigamos"] + list(mc.PASOS_DATOS) + [mc.VISITA]


class WhatsappSinMarcador(SimpleTestCase):
    """B1."""

    def test_nube_conserva_el_numero_de_la_empresa(self):
        with mock.patch("apps.chatbot.engine.contacto_persona.whatsapp_valido", return_value=NUMERO):
            texto = llm_cliente.preparar_para_nube(f"Escríbenos al {NUMERO}; el mío es 3225044548")
        self.assertIn(NUMERO, texto)
        self.assertIn("[TELEFONO]", texto)
        self.assertNotIn("3225044548", texto)

    def test_guarda_repara_whatsapp_con_marcador(self):
        with mock.patch("apps.chatbot.engine.contacto_persona.whatsapp_valido", return_value=NUMERO):
            reparado = guarda_final.reparar_whatsapp("Estamos en Popayán. Escríbenos por WhatsApp al [TELEFONO].")
        self.assertNotIn("[TELEFONO]", reparado)
        self.assertIn("WhatsApp al", reparado)

    def test_marcador_detectado(self):
        self.assertTrue(vd.marcador_sin_reemplazar("Te llamamos al [CELULAR]."))


class SinEsoLoDefineElEquipo(SimpleTestCase):
    """B2: recorre todos los motivos de rechazo."""

    # Marcas internas: red_de_seguridad las lleva a respuesta_sin_anclaje
    # (nunca se muestran tal cual); su texto lo pone _respaldo_sin_anclaje.
    ENRUTADOS = (cfg.SIN_ANCLAJE, conductor.POR_REGLAS, conductor.POR_REGLAS_PROCESO)
    MENSAJES = ("¿y eso cómo sería?", "que más", "Quiero una mesita de noche", "¿qué incluye?", "ok",
                "¿cómo es el proceso?", "no sé", "jajaja", "y la garantía?")

    def test_ningun_motivo(self):
        for motivo, _texto, _fallo in conductor._TEXTO_MOTIVO:
            for tema in (None, "pagos", "materiales", "garantia"):
                texto, _ = conductor.texto_por_motivo([motivo], tema)
                if texto in self.ENRUTADOS:
                    for mensaje in self.MENSAJES:
                        for estado in (ce.nuevo(), dict(ce.nuevo(), fase_datos=True)):
                            texto = conductor._respaldo_sin_anclaje(estado, mensaje)
                            self.assertNotIn("Eso lo define el equipo", texto, (motivo, tema, mensaje))
                    continue
                self.assertNotIn("Eso lo define el equipo", texto, (motivo, tema))
        self.assertNotIn("Eso lo define el equipo", cfg.POLITICA_SEGURA)

    def test_respaldo_segun_el_caso(self):
        estado = ce.nuevo()
        self.assertEqual(conductor._respaldo_sin_anclaje(estado, "Quiero una mesita de noche"),
                         cfg.FUERA_DE_ALCANCE_CORTO)
        self.assertEqual(conductor._respaldo_sin_anclaje(estado, "¿y eso cómo sería?"), cfg.NO_TE_ENTENDI)


class SinAnclajeEnConversacion(_Conversacion):
    def test_obras_inventadas(self):
        pregunta = "¿y eso cómo sería?"
        inventada = salida("Haremos demolición, estructura y redes eléctricas nuevas.")
        conv = self.charla([e.SALA, pregunta], {pregunta: [inventada, inventada]})
        self.assertNotIn("Eso lo define el equipo", conv.turnos[-1]["reply"])


class Cierres(SimpleTestCase):
    """B3."""

    def test_nada_mas_sin_pregunta_no_es_solo_eso(self):
        lista = "Hacemos construcción, remodelación y acabados: pisos, paredes, techos."
        self.assertFalse(pr.solo_eso("nada más", lista))
        self.assertFalse(pr.solo_eso("eso es todo", lista))
        self.assertTrue(pr.solo_eso("¿eso es todo?", lista))
        self.assertFalse(pr.solo_eso("¿eso es todo?", lista, enviada=True))


class CierreTrasEnviar(_Conversacion):
    def test_nada_mas(self):
        for cierre in ("nada más", "nada más gracias", "eso es todo"):
            conv = self.charla(HASTA_ENVIO + [cierre])
            reply = conv.turnos[-1]["reply"]
            self.assertNotIn("trabajos principales", reply, cierre)
            self.assertNotIn("prefiero que te lo confirme", reply, cierre)


class Objetos(SimpleTestCase):
    """B4."""

    def test_fuera_de_alcance(self):
        for texto in ("Cuanto vale una labadora", "Quiero una mesita de noche", "quiero poner una cama en mi pieza",
                      "cuánto vale un sofá", "necesito un colchón", "cuanto vale un bombillo", "precio de un foco"):
            self.assertIsNotNone(pr.objeto_fuera(texto, ce.nuevo()), texto)

    def test_sigue_siendo_obra(self):
        for texto in ("quiero un closet a medida", "tengo un foco de humedad en la pared",
                      "quiero los muebles de cocina a medida", "instalar la lavadora"):
            self.assertIsNone(pr.objeto_fuera(texto, ce.nuevo()), texto)


class Validador(SimpleTestCase):
    """B5."""

    def test_pagos_y_productos(self):
        for texto in ("Aceptamos Nequi y Daviplata.", "Recibimos todas las formas de pago.",
                      "Puedes pagar con tarjeta de crédito.", "Vendemos porcelanato de varias marcas."):
            self.assertIsNotNone(vd.afirmacion_sobre_empresa(texto), texto)
        self.assertIsNone(vd.afirmacion_sobre_empresa("No, nosotros no vendemos seguros."))

    def test_texto_de_pagos(self):
        texto = conocimiento.texto_pagos()
        self.assertIn("anticipo", texto)
        self.assertNotIn("todas las formas", texto)
        respuesta, fallo = conductor.texto_por_motivo([vd.AFIRMACION_SOBRE_EMPRESA], "pagos")
        self.assertEqual(respuesta, texto)
        self.assertFalse(fallo)


class Precios(_Conversacion):
    """B6, B7."""

    def test_porcelanato(self):
        reply = self.charla(["¿Cuánto cobran por instalar porcelanato?"]).turnos[-1]["reply"]
        self.assertIn("$70.000", reply)
        self.assertNotIn("se cotiza en la visita técnica, según", reply)

    def test_como_calculan(self):
        reply = self.charla(["¿Cómo calculan el costo de una remodelación?"]).turnos[-1]["reply"]
        self.assertIn(pr.COMO_SE_CALCULA, reply)

    def test_paquete(self):
        conv = self.charla(["¿Trabajan en remodelaciones de baños?", "__paquete_parte__"])
        self.assertIn("¿Quieres cotizar el paquete completo o solo una parte?", conv.turnos[0]["reply"])
        self.assertNotIn("cuántos necesitas", conv.turnos[0]["reply"])
        self.assertIn("¿Qué parte quieres hacer?", conv.turnos[-1]["reply"])


class VariasMedidas(_Conversacion):
    """B8."""

    def test_pares(self):
        conv = self.charla(["quiero pintar la sala y enchapar el baño",
                            "Para la pintura son unos 20m2 y para el enchape unos 10m2"])
        reply = conv.turnos[-1]["reply"]
        self.assertIn("20 m²", reply)
        self.assertIn("10 m²", reply)
        self.assertNotIn("¿Esos", reply)

    def test_medida_falsa(self):
        estado = ce.nuevo()
        self.assertIsNotNone(vd.dato_guardado_falso("He anotado 20 m² para la pintura y 10 m² para el enchape.",
                                                    estado))


class Correo(SimpleTestCase):
    """B9."""

    def test_ese_no_es_mi_correo(self):
        self.assertEqual(rv.detectar_correccion("ese no es mi correo"), "email")
        self.assertIsNone(rv.detectar_correccion("no es la sala"))


class SaludoAMitad(SimpleTestCase):
    """B10."""

    def test_charla_de_saludo(self):
        self.assertTrue(vd._CHARLA_DE_SALUDO.search(vd.norm("¡Todo marcha bien por aquí! ¿Seguimos?")))
        self.assertFalse(vd._CHARLA_DE_SALUDO.search(vd.norm("Listo, anoté la pintura.")))
