"""N52b — Regresión de N52 en c170: la lista de servicios.

- «qué servicios tienen?» y variantes: la lista aprobada por reglas
  (faq «servicios_ofrecidos») + «¿Qué trabajo tienes en mente?», sin modelo.
- filtracion_prompt no rechaza contenido aprobado (la lista de servicios); sí
  instrucciones del sistema y campos internos.
Probar: python manage.py test tests.guiones.test_n52b --parallel 1
"""
from apps.chatbot.engine import conductor_validador as vd
from apps.chatbot.engine import preguntas_reglas as pr
from apps.chatbot.engine import seguridad
from tests.guiones.conductor_falso import salida
from tests.guiones.test_n30 import _Conversacion

LISTA_MODELO = ("En p8 Construcción & Remodelación ofrecemos pisos, enchapes, pintura interior y exterior, cielos "
                "rasos, baños, cocinas, puertas, ventanas, rejas, portones, fachadas, techos de teja, canales, "
                "bajantes, goteras, impermeabilización, instalaciones eléctricas, garajes, terrazas y obra nueva. "
                "¿En qué proyecto estás pensando?")


class ReglaTests(_Conversacion):
    def test_c170_por_reglas(self):
        conv = self.charla(["qué servicios tienen?", "Solo eso ?"])
        primero, segundo = conv.turnos
        self.assertEqual(primero["conductor"], 0)
        self.assertIn("pisos, enchapes, pintura interior y exterior", primero["reply"])
        self.assertTrue(primero["reply"].endswith(pr.PREGUNTA_SERVICIOS), primero["reply"])
        self.assertEqual(segundo["conductor"], 0)
        self.assertIn("trabajos principales", segundo["reply"])

    def test_variantes(self):
        for frase in ("qué servicios ofrecen", "Qué servicios prestan?", "¿qué hacen?", "me pasas la lista de servicios",
                      "a qué se dedican?", "cuáles son sus servicios"):
            with self.subTest(frase=frase):
                self.assertTrue(pr.pide_servicios(frase))
        for frase in ("qué hacen en el baño", "quiero pintar la sala", "qué incluye la pintura"):
            with self.subTest(frase=frase):
                self.assertFalse(pr.pide_servicios(frase))


class FiltracionTests(_Conversacion):
    def test_lista_del_modelo_no_se_rechaza(self):
        conv = self.charla(["Hola, qué trabajos de remodelación hacen en baños y cocinas"],
                           {"Hola, qué trabajos de remodelación hacen en baños y cocinas": salida(LISTA_MODELO)})
        self.assertGreaterEqual(conv.turnos[-1]["conductor"], 1)
        self.assertIn("obra nueva", conv.turnos[-1]["reply"])

    def test_aprobado_no_es_filtracion(self):
        self.assertFalse(seguridad.es_filtracion(LISTA_MODELO, pr.texto_servicios()))
        # Un fragmento sospechoso que está en lo aprobado no cuenta.
        self.assertFalse(seguridad.es_filtracion("Mis instrucciones de uso del piso.", "mis instrucciones de uso"))

    def test_instrucciones_del_sistema_si(self):
        self.assertTrue(seguridad.es_filtracion("Según mis instrucciones del sistema, uso ACCIONES_PERMITIDAS.",
                                                pr.texto_servicios()))
        self.assertTrue(vd.FILTRACION_PROMPT)
