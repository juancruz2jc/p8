# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_idea_primero.py
# -----------------------------------------------------------------------------
# PRUEBAS de: la idea primero (engine/idea_primero.py), la FAQ aprobada
# (engine/faq_aprobada.py + data/faq_aprobada.json) y el filtro del asesor
# (engine/duda_segura.py). Todo con reglas: el asesor (RAG) está simulado.
# Correr: python manage.py test apps.chatbot.test_idea_primero
# - Las frases de las pruebas de intención, FAQ y trabajos son variantes
#   PROPIAS (cinco o más por intención), no las de las conversaciones de
#   evidencia. Las 9 conversaciones de docs/evidencias se repasan aparte
#   (ConversacionesEvidenciaTests) solo con reglas de conducta generales.
# - Si cambias a propósito un texto que se prueba aquí, actualiza la
#   aserción; si una prueba falla sin que hayas querido cambiar eso, el error
#   está en el código, no en la prueba.
# =============================================================================
"""
test_idea_primero.py
====================
E (bienvenida, pregunta abierta, menús de máximo 6, "Contar mi idea"),
I (trabajos desde el texto libre, varios trabajos, pregunta pendiente,
trabajo especial, "Tu idea:" en el resumen), F (FAQ con respuesta fija) y
T (las 9 conversaciones de evidencia, solo con reglas).

    python manage.py test apps.chatbot.test_idea_primero
"""
import json
import re
import unittest
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase

from apps.chatbot.engine import capa_intencion, duda_segura, faq_aprobada, idea_primero, lexico
from apps.chatbot.engine import router as chatbot_router
from apps.chatbot.test_mejoras_conversacion import Chat

# Lo que nunca debe salir en una respuesta.
PROHIBIDAS = ("modalidad", "No reconocí esa opción", "Elige una de las opciones", "Para entenderte bien")
# Textos de los menús del árbol (lista de servicios).
_MENU_ARBOL = re.compile(r"qué tipo de proyecto tienes en mente|elige la opción que mejor describa|"
                         r"cuál de estos servicios se parece", re.IGNORECASE)


def _etiquetas(r) -> list:
    return [o["label"] for o in r.get("options") or []]


def _es_menu_arbol(r) -> bool:
    utiles = [e for e in _etiquetas(r) if "Volver" not in e]
    return bool(_MENU_ARBOL.search(r.get("reply") or "")) or len(utiles) > 6


class _ConChat(unittest.TestCase):
    def setUp(self):
        self.chat = Chat()

    def tearDown(self):
        self.chat.cerrar()

    def etiquetas(self):
        return _etiquetas(self.chat.ultimo)


# ---------------------------------------------------------------------------
# Intenciones (variantes propias: cinco o más por intención)
# ---------------------------------------------------------------------------
class IntencionesTests(SimpleTestCase):

    SALUDOS = ["hola", "buenas tardes", "buenos días, ¿cómo va?", "quiubo", "hola, ¿qué tal?", "buenas noches",
               "ey hola", "saludos"]
    COTIZAR = ["quiero cotizar", "Quiero una cotización", "necesito cotizar", "me pueden cotizar?",
               "quisiera una cotización", "cotizar"]
    TRABAJOS = ["quiero cambiar el piso de la sala", "necesito pintar la fachada", "arreglar el baño de arriba",
                "hacer un mesón en la cocina", "me pueden instalar un sanitario", "poner cielo raso en pvc",
                "quiero remodelar la cocina"]
    PREGUNTAS = ["¿qué es el estuco?", "que diferencia hay entre porcelanato y ceramica",
                 "¿cuánto se demora una visita?", "el porcelanato es mejor que la cerámica para un baño",
                 "que tipo de pintura usan", "necesito la informacion de los materiales del baño"]
    NO_TRABAJO = ["no es eso", "no es construcción nueva", "ok", "gracias", "Tengo una duda",
                  "seguimos", "volver"]

    def test_saludo_o_charla(self):
        for texto in self.SALUDOS:
            with self.subTest(texto=texto):
                self.assertTrue(idea_primero.es_saludo_o_charla(texto))
        for texto in self.TRABAJOS:
            with self.subTest(texto=texto):
                self.assertFalse(idea_primero.es_saludo_o_charla(texto))

    def test_pedido_de_cotizar_a_secas(self):
        for texto in self.COTIZAR:
            with self.subTest(texto=texto):
                self.assertTrue(idea_primero.es_pedido_de_cotizar(texto))
        for texto in self.TRABAJOS:
            with self.subTest(texto=texto):
                self.assertFalse(idea_primero.es_pedido_de_cotizar(texto))

    def test_describe_un_trabajo(self):
        for texto in self.TRABAJOS:
            with self.subTest(texto=texto):
                self.assertTrue(idea_primero.describe_trabajo(texto))
        for texto in self.PREGUNTAS + self.NO_TRABAJO + self.SALUDOS:
            with self.subTest(texto=texto):
                self.assertFalse(idea_primero.describe_trabajo(texto))

    def test_preguntas_sin_signos(self):
        for texto in self.PREGUNTAS:
            with self.subTest(texto=texto):
                self.assertTrue(faq_aprobada.es_pregunta(texto))


class EntenderTests(SimpleTestCase):

    def test_varios_trabajos_en_orden(self):
        casos = {
            "quiero pintar la sala y cambiar el piso de la cocina": ["pintura", "pisos"],
            "necesito arreglar unas paredes y unos baños": ["paredes", "banos"],
            "cambiar la ducha, el lavamanos y el sanitario": ["13c", "13b", "13a"],
            "poner cielo raso en pvc y después pintar la casa": ["10a", "pintura"],
            "un mesón de granito, además estucar la sala": ["24a", "estuco"],
        }
        for texto, esperados in casos.items():
            with self.subTest(texto=texto):
                trabajos = idea_primero.entender(texto)
                obtenidos = [(t["clave"] or "").split(":")[-1] if t["tipo"] == "servicio" else t["familia"]
                             for t in trabajos]
                self.assertEqual(obtenidos, esperados)

    def test_el_lugar_no_es_un_trabajo(self):
        for texto in ("mi casa es de dos pisos y tiene tres baños, quiero que me coticen",
                      "el apartamento tiene dos piezas y un baño",
                      "remodelar mi casa", "vivo en un segundo piso"):
            with self.subTest(texto=texto):
                self.assertEqual(idea_primero.entender(texto), [])

    def test_fuera_del_catalogo_con_sus_palabras(self):
        for texto, palabra in (("quiero una piscina de 4 por 8", "piscina"),
                               ("hacer un kiosco en el patio", "kiosco"),
                               ("me pueden soldar una reja", "reja"),
                               ("construir el segundo piso de la casa", "segundo piso"),
                               ("arreglar el antejardín", "antejard")):
            with self.subTest(texto=texto):
                trabajos = idea_primero.entender(texto)
                self.assertEqual([t["tipo"] for t in trabajos], ["especial"])
                self.assertIn(palabra, lexico.normalizar(trabajos[0]["texto"]))

    def test_el_eco_no_lleva_saludo_ni_cotizacion(self):
        trabajos = idea_primero.entender("hola, me puedes cotizar una reja de 6 metros y me haces la cotización")
        self.assertEqual(len(trabajos), 1)
        self.assertNotIn("hola", trabajos[0]["texto"].lower())
        self.assertNotIn("cotiz", trabajos[0]["texto"].lower())


# ---------------------------------------------------------------------------
# FAQ aprobada (F)
# ---------------------------------------------------------------------------
class FaqTests(SimpleTestCase):

    VARIANTES = {
        "cobertura": ["¿trabajan fuera de Popayán?", "hasta dónde llegan ustedes", "¿atienden en Cali?",
                      "en qué ciudades trabajan", "¿van a municipios cercanos?"],
        "garantia": ["¿tienen garantía?", "cuánto dura la garantía", "el trabajo tiene garantía",
                     "qué garantía dan", "¿me dan garantía por la obra?"],
        "visita_costo": ["¿la visita tiene costo?", "cuánto cobran por la visita", "la visita es gratis?",
                         "hay que pagar la visita técnica", "¿cobran la visita?"],
        "materiales": ["¿ustedes ponen los materiales?", "quién compra los materiales",
                       "puedo poner yo el material?", "¿incluyen materiales?", "¿Qué materiales necesito?"],
        "contacto": ["¿cuál es su whatsapp?", "a qué número los llamo", "tienen whatsapp?",
                     "cómo los contacto", "me das su número de teléfono"],
    }

    def test_variantes_propias(self):
        for ident, frases in self.VARIANTES.items():
            for frase in frases:
                with self.subTest(frase=frase):
                    r = faq_aprobada.buscar(frase)
                    self.assertIsNotNone(r, frase)
                    self.assertEqual(r.ident, ident)

    def test_entre_12_y_15_con_fuente_y_por_confirmar(self):
        datos = faq_aprobada.datos()
        self.assertTrue(12 <= len(datos["preguntas"]) <= 15)
        for entrada in datos["preguntas"]:
            with self.subTest(ident=entrada["id"]):
                self.assertTrue(entrada["fuente"])
                self.assertTrue(entrada["patrones"])
        self.assertTrue(datos["por_confirmar"])

    def test_respuestas_sin_clientes_ni_modalidades(self):
        for entrada in faq_aprobada.datos()["preguntas"]:
            with self.subTest(ident=entrada["id"]):
                self.assertNotRegex(lexico.normalizar(entrada["respuesta"]), r"modalidad")
                if entrada["id"] == "experiencia":
                    # N16 y N17-A (respuestas del dueño, 6-dic-2026): se nombran los clientes del
                    # documento 03, incluidos los institucionales; ninguno fuera de ese documento.
                    resto = duda_segura.sin_nombres_permitidos(lexico.normalizar(entrada["respuesta"]))
                    self.assertIsNone(duda_segura._ORGANIZACIONES.search(resto))
                    continue
                self.assertIsNone(duda_segura._ORGANIZACIONES.search(lexico.normalizar(entrada["respuesta"])))

    def test_whatsapp_de_la_configuracion(self):
        r = faq_aprobada.buscar("¿cuál es su whatsapp?")
        # N46 (5c): el número legible («+57 312 319 8088») sale de la configuración.
        from apps.chatbot.engine import contacto_persona
        self.assertIn(contacto_persona.whatsapp_legible() or settings.WHATSAPP_NUMBER, r.respuesta)

    def test_una_duda_de_un_trabajo_no_es_la_faq_general(self):
        # "¿con qué material trabajan las cocinas?" es de ese trabajo: la responde el asesor.
        for texto in ("las cocinas con qué material las trabajan", "qué servicios tienen para baños",
                      "qué ofrecen para el segundo piso de una casa"):
            with self.subTest(texto=texto):
                r = faq_aprobada.buscar(texto)
                self.assertTrue(r is None or r.ident not in ("servicios_ofrecidos", "materiales"))


class DudaSeguraTests(SimpleTestCase):

    def test_no_nombra_clientes_ni_modalidades(self):
        for texto in ("Hicimos obras para el INPEC y la Universidad Autónoma.",
                      "Trabajamos en el Batallón de Popayán.",
                      "Tenemos dos modalidades de cotización."):
            with self.subTest(texto=texto):
                self.assertIsNotNone(duda_segura.motivo_rechazo(texto))

    def test_maximo_dos_oraciones(self):
        texto = "Primera idea. Segunda idea. Tercera idea que sobra. Cuarta."
        self.assertEqual(duda_segura.recortar_oraciones(texto), "Primera idea. Segunda idea.")


# ---------------------------------------------------------------------------
# Flujo (E, I)
# ---------------------------------------------------------------------------
class BienvenidaYPreguntaAbiertaTests(_ConChat):

    def test_saludo_bienvenida_fija_con_dos_atajos(self):
        for saludo in ("hola", "buenas tardes", "quiubo, ¿cómo va?", "buenos días", "hola, ¿qué tal?"):
            with self.subTest(saludo=saludo):
                chat = Chat()
                try:
                    r = chat.di(saludo)
                finally:
                    chat.cerrar()
                self.assertEqual(_etiquetas(r), [idea_primero.ETIQUETA_VER_SERVICIOS, idea_primero.ETIQUETA_TENGO_IDEA])
                self.assertEqual(r["reply"].count("?"), 0)

    def test_quiero_cotizar_pregunta_abierta_con_dos_ejemplos(self):
        r = self.chat.di("quiero cotizar")
        self.assertEqual(r["reply"].count("«"), 2)
        self.assertEqual(self.etiquetas(), [idea_primero.ETIQUETA_LISTA])
        self.assertFalse(_es_menu_arbol(r))
        self.assertEqual(self.chat.st["pregunta_pendiente"]["tipo"], "abierta")

    def test_la_lista_solo_si_la_pide_o_tras_dos_intentos(self):
        self.chat.di("quiero cotizar")
        r1 = self.chat.di("eh pues no sé bien")
        self.assertFalse(_es_menu_arbol(r1))
        r2 = self.chat.di("mmm")
        self.assertTrue(_es_menu_arbol(r2))

    def test_un_lugar_cuenta_como_avance(self):
        # "algo de la casa" no es un trabajo, pero sí avanza: se pregunta qué hacer ahí.
        self.chat.di("quiero cotizar", "eh pues no sé bien")
        r = self.chat.di("algo de la casa")
        self.assertFalse(_es_menu_arbol(r))
        self.assertIn("casa", r["reply"])

    def test_contar_mi_idea_en_lugar_de_quiero_cotizar(self):
        self.chat.di("qué tipos de pintura manejan")
        self.assertIn("Contar mi idea", self.etiquetas())
        self.assertNotIn("Quiero cotizar", self.etiquetas())


class MenusTests(_ConChat):

    def test_maximo_seis_por_pantalla_con_ver_mas_y_otra_cosa(self):
        self.chat.di("quiero cotizar", idea_primero.SENT_LISTA)
        utiles = [e for e in self.etiquetas() if "Volver" not in e]
        self.assertLessEqual(len([e for e in utiles if e not in ("Ver más", "Otra cosa")]), 6)
        self.assertIn("Ver más", utiles)
        self.assertIn("Otra cosa", utiles)
        primera = set(utiles)
        r = self.chat.di(idea_primero.SENT_VER_MAS)
        segunda = {e for e in _etiquetas(r) if "Volver" not in e} - {"Ver más", "Otra cosa"}
        self.assertTrue(segunda)
        self.assertFalse(segunda & primera)

    def test_otra_cosa_lleva_a_la_pregunta_abierta(self):
        self.chat.di("quiero cotizar", idea_primero.SENT_LISTA)
        r = self.chat.di(idea_primero.SENT_OTRA_MENU)
        self.assertFalse(_es_menu_arbol(r))
        self.assertEqual(self.chat.st["pregunta_pendiente"]["tipo"], "abierta")


class TrabajosTests(_ConChat):

    def test_un_servicio_claro_se_confirma(self):
        r = self.chat.di("quiero instalar un sanitario nuevo")
        self.assertIn("Instalación de sanitario (inodoro)", r["reply"])
        self.assertEqual(self.etiquetas(), [idea_primero.ETIQUETA_SI, idea_primero.ETIQUETA_ES_OTRA])
        self.assertEqual(self.chat.st["pregunta_pendiente"]["tipo"], "confirmar")

    def test_varias_opciones_una_pregunta_y_otra_cosa(self):
        r = self.chat.di("necesito arreglar las paredes")
        self.assertEqual(r["reply"].count("?"), 1)
        self.assertLessEqual(len(self.etiquetas()), 5)
        self.assertEqual(self.etiquetas()[-1], "Otra cosa")
        self.assertEqual(self.chat.st["pregunta_pendiente"]["tipo"], "elegir")

    def test_no_pregunta_que_prefiere(self):
        self.chat.di("quiero instalar un sanitario nuevo")
        r = self.chat.di("no")
        self.assertFalse(_es_menu_arbol(r))
        # Parte 1 (dic-2026): pide contarlo con otras palabras, sin repetir su frase.
        self.assertIn("otras palabras", r["reply"])
        self.assertNotIn("instalar un sanitario nuevo", r["reply"])
        self.assertEqual(self.chat.st["pregunta_pendiente"]["tipo"], "otra_cosa")

    def test_pregunta_pendiente_se_guarda_en_la_sesion(self):
        self.chat.di("necesito arreglar las paredes")
        pendiente = self.chat.st["pregunta_pendiente"]
        self.assertEqual(pendiente["tipo"], "elegir")
        self.assertTrue(pendiente["texto"])
        r = self.chat.di("pintarlas")
        # Respondida: no se repite la pregunta (sigue la siguiente, si la hay).
        self.assertNotEqual(r["reply"], pendiente["texto"])
        siguiente = self.chat.st.get("pregunta_pendiente")
        self.assertTrue(siguiente is None or siguiente["texto"] != pendiente["texto"])

    def test_varios_trabajos_con_progreso(self):
        r = self.chat.di("quiero cambiar el sanitario y poner un lavamanos")
        self.assertIn("Vamos por partes", r["reply"])
        self.assertEqual(len(self.chat.st["trabajos"]), 1)
        self.chat.di(idea_primero.SENT_SI)  # sanitario confirmado
        # (paso del servicio: área / preferencia; se avanza hasta "seguimos")
        for _ in range(4):
            if self.chat.st.get("arbol_paso") == "mas_info":
                break
            valores = self.chat.valores()
            self.chat.di(valores[0])
        r = self.chat.di("__seguimos__")
        self.assertIn("lavamanos", r["reply"].lower())
        self.assertEqual(self.chat.st["trabajos"], [])

    def test_trabajo_especial_con_sus_palabras_y_una_pregunta(self):
        r = self.chat.di("quiero que me hagan una pérgola en el patio")
        self.assertIn("trabajo especial", r["reply"])
        self.assertEqual(r["reply"].count("?"), 1)
        especiales = [s for s in self.chat.st["servicios_acumulados"] if s.get("personalizado")]
        self.assertEqual(len(especiales), 1)
        self.assertIn("pergola", lexico.normalizar(especiales[0]["descripcion_cliente"]))
        self.assertNotIn("que me hagan", especiales[0]["descripcion_cliente"])
        r = self.chat.di(idea_primero.SENT_NOSE)
        self.assertFalse(_es_menu_arbol(r))

    def test_el_mismo_trabajo_no_se_anota_dos_veces(self):
        self.chat.di("quiero pintar una reja de la casa", idea_primero.SENT_NOSE)
        self.chat.di("Quiero pintar una reja de la casa")
        especiales = [s for s in self.chat.st["servicios_acumulados"] if s.get("personalizado")]
        self.assertEqual(len(especiales), 1)

    def test_tu_idea_en_el_resumen(self):
        self.chat.di("quiero que me hagan una pérgola en el patio", "de 3 por 4 metros", "__ir_cotizacion__")
        self.assertIn("Tu idea:", self.chat.ultimo["reply"])
        self.assertIn("pérgola", self.chat.ultimo["reply"])

    def test_variantes_no_repite_la_misma_frase(self):
        respuestas = [self.chat.di(m)["reply"] for m in ("quiero cotizar", "eh pues", "mmm",
                                                         idea_primero.SENT_IDEA, "mmm")]
        for anterior, actual in zip(respuestas, respuestas[1:]):
            self.assertNotEqual(anterior, actual)

    def test_variante_cambia_de_un_turno_al_otro(self):
        class S:
            contador_turnos = 3
        for lista in (idea_primero.ESPECIAL, idea_primero.OTRA_COSA, idea_primero.NO_SE_MENU):
            uno = idea_primero._variante(lista, S)
            S.contador_turnos += 1
            self.assertNotEqual(uno, idea_primero._variante(lista, S))


# ---------------------------------------------------------------------------
# Las 9 conversaciones de evidencia (T): solo reglas de conducta generales
# ---------------------------------------------------------------------------
@unittest.skipUnless((Path(settings.BASE_DIR) / "docs" / "evidencias").exists(), "sin docs/evidencias")
class ConversacionesEvidenciaTests(unittest.TestCase):
    """Cada conversación se reproduce por el motor real con el asesor
    simulado y sin modelo: no se repite una respuesta, no sale un menú del
    árbol justo después de que describe su trabajo, lo que cuenta queda
    anotado y sale en el resumen, y nunca se nombran clientes ni
    "modalidades"."""

    @classmethod
    def setUpClass(cls):
        from scripts import reproducir_conversaciones as repro
        cls.repro = repro
        cls.conversaciones = repro.leer_conversaciones()

    def _reproducir(self, mensajes):
        with patch.object(chatbot_router.adapter, "get_response", return_value="Respuesta simulada."), \
                patch.object(capa_intencion, "_usar_modelo", return_value=False):
            return self.repro.reproducir(mensajes)

    def test_son_catorce(self):
        # Ajuste N3: las evidencias son 14 conversaciones (4 + 10), incluidas
        # «Cotización 8» y «Cotización 9», que el lector antes no separaba.
        self.assertEqual(len(self.conversaciones), 14)

    def test_reglas_de_conducta(self):
        for archivo, numero, mensajes in self.conversaciones:
            turnos = self._reproducir(mensajes)
            anterior = None
            for i, t in enumerate(turnos, 1):
                with self.subTest(conversacion=f"{archivo}#{numero}", turno=i, cliente=t["cliente"][:60]):
                    respuesta = t["reply"]
                    self.assertNotEqual(respuesta, anterior, "respuesta repetida")
                    for frase in PROHIBIDAS:
                        self.assertNotIn(frase.lower(), respuesta.lower())
                    self.assertIsNone(duda_segura._ORGANIZACIONES.search(lexico.normalizar(respuesta)))
                    if not t["clic"] and idea_primero.describe_trabajo(t["cliente"])                             and not idea_primero._categoria_escrita(lexico.normalizar(t["cliente"])):
                        self.assertFalse(_es_menu_arbol({"reply": respuesta, "options": t["opciones"]}),
                                         "menú del árbol justo después de describir el trabajo")
                    self.assertNotIn("[ERROR", respuesta)
                anterior = respuesta

    def test_lo_que_cuenta_sale_en_el_resumen(self):
        for archivo, numero, mensajes in self.conversaciones:
            turnos = self._reproducir(mensajes)
            describio = False
            for t in turnos:
                describio = describio or (not t["clic"] and idea_primero.describe_trabajo(t["cliente"]))
                if describio and "Resumen de tu solicitud" in t["reply"]:
                    with self.subTest(conversacion=f"{archivo}#{numero}", cliente=t["cliente"][:60]):
                        self.assertIn("Tu idea:", t["reply"])
