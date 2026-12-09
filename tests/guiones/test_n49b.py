# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n49b.py
# -----------------------------------------------------------------------------
# Pruebas N49b (batería 20261208_202135). Sin red ni modelo real.
# 1a. El comodín del modelo («Eso lo define el equipo en la visita técnica»)
#     se rechaza (comodin_del_modelo) salvo que el cliente preguntara por algo
#     que se define en la visita (precio exacto, material, diseño, duración).
# 1b. «¿Solo eso?», «¿nada más?», «¿eso es todo?» tras cualquier lista de
#     servicios (de las reglas o del modelo).
# 2.  La pregunta pendiente reutilizada, sin «¡Claro!», «¡Perfecto!»,
#     «Entendido.» (conductor.sin_arranque).
# 3.  «¿Hacen X?» sin trabajos: la oferta del estimado; se anota solo con «sí»
#     o con la medida.
# Correr: python manage.py test tests.guiones.test_n49b --parallel 1
# =============================================================================
from django.test import SimpleTestCase

from apps.chatbot.engine import conductor
from apps.chatbot.engine import conductor_validador as vd
from apps.chatbot.engine import preguntas_reglas as pr
from tests.guiones.test_n30 import _Conversacion, _ids

COMODIN = "Eso lo define el equipo en la visita técnica. ¿Qué trabajo quieres hacer?"
LISTA_MODELO = "Ofrecemos pintura, enchapes de pisos y paredes, drywall, cielos rasos y construcción de obra nueva."


class ComodinTests(SimpleTestCase):
    def test_sin_motivo_se_rechaza(self):
        for mensaje in ("Solo eso ?", "y hacen techos?", "ok"):
            self.assertTrue(vd.comodin_del_modelo(COMODIN, mensaje), mensaje)
        self.assertTrue(vd.comodin_del_modelo("Esto lo decide el equipo en la visita.", "y qué más?"))

    def test_con_motivo_vale(self):
        for mensaje in ("y cuál sería el precio exacto?", "qué material usan?", "cuánto se demora?",
                        "el diseño cómo sería?"):
            self.assertIsNone(vd.comodin_del_modelo(COMODIN, mensaje), mensaje)

    def test_texto_aprobado_no(self):
        self.assertIsNone(vd.comodin_del_modelo("Sí lo hacemos; el alcance se define en la visita técnica.", "ok"))

    def test_responden_las_reglas(self):
        self.assertIn((vd.COMODIN_DEL_MODELO, conductor.POR_REGLAS, False), conductor._TEXTO_MOTIVO)


class SoloEsoTests(SimpleTestCase):
    def test_tras_lista_del_modelo(self):
        for frase in ("Solo eso ?", "¿nada más?", "¿eso es todo?", "no tienen más servicios?"):
            self.assertTrue(pr.solo_eso(frase, LISTA_MODELO), frase)

    def test_sin_lista_no(self):
        self.assertFalse(pr.solo_eso("Solo eso ?", "¿Más o menos cuánto mide?"))
        self.assertFalse(pr.es_lista_servicios("Sí hacemos pintura interior."))


class SoloEsoConversacionTests(_Conversacion):
    def test_eso_es_todo(self):
        conv = self.charla(["qué servicios tienen?", "¿eso es todo?"])
        self.assertIn(pr.SOLO_ESO, conv.turnos[-1]["reply"])


class ArranqueTests(SimpleTestCase):
    def test_sin_arranque(self):
        for texto in ("¡Claro! ¿De qué tamaño aproximado lo necesitas?", "¡Claro que sí! ¿De qué tamaño aproximado lo necesitas?",
                      "¡Perfecto! ¿De qué tamaño aproximado lo necesitas?", "Entendido. ¿De qué tamaño aproximado lo necesitas?",
                      "¡Qué bien! ¿De qué tamaño aproximado lo necesitas?"):
            self.assertEqual(conductor.sin_arranque(texto), "¿De qué tamaño aproximado lo necesitas?", texto)
        self.assertEqual(conductor.sin_arranque("¿Cuántos son?"), "¿Cuántos son?")
        self.assertEqual(conductor.sin_arranque("¡Claro!"), "¡Claro!")


class OfertaEstimadoTests(_Conversacion):
    def test_oferta_sin_anotar(self):
        conv = self.charla(["hacen muros de contención?"])
        respuesta = conv.turnos[-1]["reply"]
        self.assertTrue(respuesta.endswith(conductor.OFRECE_ESTIMADO_M2), respuesta)
        self.assertNotIn("¿Qué trabajo quieres hacer?", respuesta)
        self.assertIn("Ver el servicio", conv.turnos[-1].get("botones") or [])
        self.assertEqual(_ids(conv), [])

    def test_si_anota(self):
        conv = self.charla(["hacen enchape de pisos en cerámica?", "sí"])
        self.assertEqual(_ids(conv), ["familia:ceramica"])
        self.assertIn("mide", conv.turnos[-1]["reply"])

    def test_medida_da_el_estimado(self):
        conv = self.charla(["hacen enchape de pisos en cerámica?", "30"])
        self.assertEqual(_ids(conv), ["familia:ceramica"])
        self.assertIn("Con 30 m²", conv.turnos[-1]["reply"])

    def test_otra_cosa_no_anota(self):
        conv = self.charla(["hacen muros de contención?", "y dónde están ubicados?"])
        self.assertEqual(_ids(conv), [])

    def test_con_trabajo_anotado_no_ofrece(self):
        conv = self.charla(["quiero pintar la sala, son 40 m2", "hacen muros de contención?"])
        self.assertNotIn(conductor.OFRECE_ESTIMADO_M2, conv.turnos[-1]["reply"])


class FraseSeguraTests(SimpleTestCase):
    def test_politica_segura_no_es_comodin(self):
        from apps.chatbot.engine import conductor_config as cfg
        self.assertIsNone(vd.comodin_del_modelo(cfg.POLITICA_SEGURA, "¿tienen garantía?"))
