# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_preguntas_turno.py
# -----------------------------------------------------------------------------
# PRUEBAS de engine/preguntas_turno.py: preguntas de precio, "¿por qué me
# piden este dato?", referencias ("eso", "lo de antes") y respuestas cortas a
# una pregunta pendiente. Todo con reglas: el asesor (RAG) está simulado y
# ninguna de estas respuestas debe llamarlo.
# Correr: python manage.py test apps.chatbot.test_preguntas_turno
# - Las frases son variantes PROPIAS (diez o más por caso), no las de las
#   conversaciones de evidencia. Si una prueba falla sin que hayas querido
#   cambiar ese comportamiento, el error está en el código.
# - Prueba de humo con frases etiquetadas: tests/frases_independientes_N1.csv
#   (FrasesIndependientesTests). El conjunto oficial lo escribe el equipo.
# =============================================================================
"""
test_preguntas_turno.py
=======================
Casos rojos de la entrega N1:
  a) una pregunta de precio no es la descripción de un trabajo;
  b) "necesito el precio de eso" se refiere al servicio del que se habló;
  c) "¿por qué mi correo?" explica para qué se pide el dato y retoma.

    python manage.py test apps.chatbot.test_preguntas_turno
"""
import csv
import re
import unittest
from pathlib import Path

from django.conf import settings

from apps.chatbot.engine import capa_intencion, idea_primero, meta_intencion, preguntas_turno
from apps.chatbot.test_mejoras_conversacion import Chat

CSV_FRASES = Path(settings.BASE_DIR) / "tests" / "frases_independientes_N1.csv"
# Una cifra de dinero en la respuesta ("$120.000", "80 mil pesos").
_CIFRA = re.compile(r"\$\s*\d|\d[\d.]*\s*(mil|millones|pesos)\b", re.IGNORECASE)

PREGUNTAS_PRECIO = [
    ("¿cuánto cuestan las ventanas en aluminio?", "aluminio"),
    ("cuánto vale cambiar el piso de la sala", "piso"),
    ("precio de un mesón en granito", "granito"),
    ("¿me sale caro poner porcelanato en la cocina?", "porcelanato"),
    ("cuánto cobran por pintar una habitación", "pint"),
    ("qué precio tiene el estuco", "estuco"),
    ("¿cuánto me costaría instalar un sanitario?", "sanitario"),
    ("valor de la instalación de una puerta metálica", "puerta"),
    # Parte 1 (dic-2026): sin eco; el nombre sale del léxico («la cerámica»).
    ("¿cuánto sale enchapar un baño?", "cer"),
    ("y el cielo raso en pvc cuánto vale?", "cielo raso"),
    ("¿a cómo está el metro de cerámica?", "cer"),
    ("¿es muy costoso hacer un muro en drywall?", "drywall"),
]
INSISTENCIAS = [
    "necesito el precio de eso", "dame un estimado de eso", "pero cuánto vale eso más o menos",
    "¿y eso cuánto sería?", "solo quiero saber el precio de lo mismo", "dime un aproximado de lo de antes",
    "necesito un valor aproximado de eso", "¿cuánto me saldría eso?", "ya, pero dame un número",
    "¿y lo que te pregunté cuánto vale?",
]
POR_QUE_CORREO = [
    "Por qué mi correo?", "para qué necesitan mi correo", "¿para qué el correo?", "y eso para qué",
    "porque me piden el correo?", "¿es necesario el correo?", "¿para qué quieren mi email?",
    "por qué tengo que dar mi correo", "¿qué van a hacer con mi correo?", "pa qué el correo",
    "¿para qué sirve que les dé el correo?",
]

# Camino hasta la toma de datos con un servicio (cerámica, 20 m², solo mano de obra).
_HASTA_DATOS = ["quiero cotizar", "pisos_paredes_pintura", "1", "2", "20", "solo la mano de obra", "__seguimos__",
                "__ir_cotizacion__", "__acepto_datos__", "__sin_mapa__", "Popayán", "urbana"]
_HASTA_CORREO = _HASTA_DATOS + ["Carrera 9 # 4-35, barrio Valencia", "no", "2 meses", "no", "Ana Torres",
                                "3109876543"]


def _etiquetas(r) -> list:
    return [o["label"] for o in r.get("options") or []]


def _valores(r) -> list:
    return [o["value"] for o in r.get("options") or []]


class _ConChat(unittest.TestCase):
    def setUp(self):
        self.chat = Chat()

    def tearDown(self):
        self.chat.cerrar()

    def nuevo(self):
        self.chat.cerrar()
        self.chat = Chat()
        return self.chat


# ---------------------------------------------------------------------------
# a) Pregunta de precio
# ---------------------------------------------------------------------------
class PreguntaPrecioTests(_ConChat):

    def _revisar_respuesta_de_precio(self, r, palabra):
        reply = r["reply"]
        self.assertNotIn("¿Es lo que necesitas?", reply)
        self.assertNotIn(idea_primero.ETIQUETA_ES_OTRA, _etiquetas(r))
        self.assertIn("visita técnica", reply)
        self.assertIsNone(_CIFRA.search(reply), "nunca una cifra sin ver el sitio")
        self.assertIn(palabra, reply.lower())
        self.assertEqual(self.chat.ia.call_count, 0, "respuesta fija, sin el modelo")

    def test_desde_el_inicio(self):
        for texto, palabra in PREGUNTAS_PRECIO:
            with self.subTest(texto=texto):
                chat = self.nuevo()
                self._revisar_respuesta_de_precio(chat.di(texto), palabra)
                self.assertTrue(preguntas_turno.servicio_actual(chat.st), "queda como tema actual")

    def test_despues_del_saludo_y_de_quiero_cotizar(self):
        for inicio in ("hola", "quiero cotizar"):
            for texto, palabra in PREGUNTAS_PRECIO:
                with self.subTest(inicio=inicio, texto=texto):
                    chat = self.nuevo()
                    chat.di(inicio)
                    self._revisar_respuesta_de_precio(chat.di(texto), palabra)

    def test_ofrece_avanzar_con_un_dato_util(self):
        r = self.chat.di("¿cuánto cuestan las ventanas en aluminio?")
        self.assertIn("Si me cuentas", r["reply"])
        self.assertIn("dejo lista tu solicitud", r["reply"])

    def test_sin_servicio_pide_que_cuente_el_trabajo(self):
        r = self.chat.di("¿cuánto cobran?")
        # Acortada (docs/plantillas_largas.md): pide el trabajo, sin cifras.
        self.assertRegex(r["reply"], r"(?i)cu[eé]ntame|qu[eé] trabajo")
        self.assertIsNone(_CIFRA.search(r["reply"]))
        self.assertNotIn("¿Es lo que necesitas?", r["reply"])

    def test_no_es_precio(self):
        for texto in ("¿cuánto se demora la obra?", "vale la pena cambiar el piso", "cuántos metros tiene la sala",
                      "vale, listo", "quiero cambiar el piso", "¿cuánto tiempo dura la garantía?",
                      "tengo 3 baños", "¿cuántas visitas hacen?", "no vale", "¿hacen techos?"):
            with self.subTest(texto=texto):
                self.assertFalse(preguntas_turno.es_pregunta_precio(texto))

    def test_en_medio_del_arbol_responde_y_retoma(self):
        r = self.chat.di("quiero cotizar", "pisos_paredes_pintura", "1", "2")
        paso = self.chat.st["arbol_paso"]
        r = self.chat.di("¿y cuánto me sale eso?")
        self.assertIn("visita técnica", r["reply"])
        self.assertEqual(self.chat.st["arbol_paso"], paso, "no pierde el paso")
        self.assertIsNone(_CIFRA.search(r["reply"].split("\n\n")[0]))

    def test_variantes_sin_repetir(self):
        r1 = self.chat.di("¿cuánto vale el estuco?")["reply"]
        r2 = self.chat.di("¿y el estuco cuánto cuesta?")["reply"]
        self.assertNotEqual(r1, r2)

    def test_boton_cotizar_esto_arranca_con_el_servicio(self):
        r = self.chat.di("¿cuánto cuestan las ventanas en aluminio?")
        self.assertIn(preguntas_turno.SENT_COTIZAR_TEMA, _valores(r))
        r = self.chat.di(preguntas_turno.SENT_COTIZAR_TEMA)
        self.assertIn("aluminio", r["reply"].lower())
        self.assertNotIn("¿Qué trabajo", r["reply"])


# ---------------------------------------------------------------------------
# b) Insistir en el precio y referencias ("eso")
# ---------------------------------------------------------------------------
class InsistenciaYReferenciasTests(_ConChat):

    def test_eso_es_el_servicio_del_que_se_hablo(self):
        for texto in INSISTENCIAS:
            with self.subTest(texto=texto):
                chat = self.nuevo()
                primero = chat.di("¿cuánto cuestan las ventanas en aluminio?")["reply"]
                r = chat.di(texto)
                self.assertNotIn("¿Qué trabajo", r["reply"])
                self.assertIn("aluminio", r["reply"].lower())
                self.assertIn("correo", r["reply"], "la cotización formal llega al correo")
                self.assertNotEqual(r["reply"], primero)
                self.assertIsNone(_CIFRA.search(r["reply"]))
                self.assertNotIn(capa_intencion.SENTINEL_CAPA_PERSONA, _valores(r), "sin ofrecer una persona")
                self.assertEqual(chat.ia.call_count, 0)

    def test_insistir_despues_del_saludo(self):
        self.chat.di("hola", "¿cuánto cuestan las ventanas en aluminio?")
        r = self.chat.di("necesito el precio de eso")
        self.assertNotIn("¿Qué trabajo", r["reply"])
        self.assertIn("aluminio", r["reply"].lower())

    def test_cambio_de_tema_reinicia_la_referencia(self):
        self.chat.di("¿cuánto cuestan las ventanas en aluminio?")
        self.chat.di("¿y cuánto vale el estuco?")
        r = self.chat.di("necesito el precio de eso")
        self.assertIn("estuco", r["reply"].lower())
        self.assertNotIn("aluminio", r["reply"].lower())

    def test_referencia_sin_tema_no_inventa(self):
        r = self.chat.di("necesito el precio de eso")
        self.assertNotIn("aluminio", r["reply"].lower())
        self.assertIn("?", r["reply"])  # pregunta qué trabajo es

    def test_resolver_referencia(self):
        contexto = {"servicio_actual": {"nombre": "Estuco", "texto": "el estuco"}}
        for texto in ("eso", "lo mismo", "lo de antes", "ese trabajo", "esa obra", "lo que te dije",
                      "lo anterior", "eso mismo", "esto", "lo que te pregunté"):
            with self.subTest(texto=texto):
                self.assertTrue(preguntas_turno.tiene_referencia(texto))
        self.assertEqual(preguntas_turno.servicio_actual({"capa": {"contexto": contexto}})["nombre"], "Estuco")
        self.assertFalse(preguntas_turno.tiene_referencia("quiero cambiar el piso"))

    def test_contexto_guarda_pregunta_y_peticion(self):
        self.chat.di("¿cuánto cuestan las ventanas en aluminio?")
        contexto = self.chat.st["capa"]["contexto"]
        self.assertEqual(contexto["ultima_peticion"]["intencion"], preguntas_turno.PREGUNTA_PRECIO)
        self.assertIn("aluminio", contexto["ultima_peticion"]["texto"])
        self.assertIn("tipo", contexto["ultima_pregunta"])
        self.assertIn("opciones", contexto["ultima_pregunta"])


# ---------------------------------------------------------------------------
# c) ¿Por qué me piden este dato?
# ---------------------------------------------------------------------------
class PorQueDatoTests(_ConChat):

    def test_por_que_el_correo(self):
        for texto in POR_QUE_CORREO:
            with self.subTest(texto=texto):
                chat = self.nuevo()
                for paso in _HASTA_CORREO:
                    chat.di(paso)
                indice = chat.st["indice_contacto"]
                r = chat.di(texto)
                self.assertIn(preguntas_turno.EXPLICACIONES["email"], r["reply"])
                self.assertTrue(r["reply"].rstrip().endswith("¿Cuál es tu correo electrónico?"))
                self.assertNotIn("No estoy seguro", r["reply"])
                self.assertEqual(chat.st["indice_contacto"], indice, "sigue en el mismo paso")
                self.assertEqual(chat.ia.call_count, 0)

    def test_otro_dato_nombrado_en_el_paso_del_correo(self):
        for paso in _HASTA_CORREO:
            self.chat.di(paso)
        r = self.chat.di("¿y para qué el celular que ya les di?")
        self.assertIn(preguntas_turno.EXPLICACIONES["celular"], r["reply"])
        self.assertTrue(r["reply"].rstrip().endswith("¿Cuál es tu correo electrónico?"))

    def test_por_que_en_otros_pasos(self):
        casos = (
            (_HASTA_DATOS + ["Carrera 9 # 4-35, barrio Valencia", "no", "2 meses", "no"],
             "¿para qué el nombre?", "nombre"),
            (_HASTA_DATOS + ["Carrera 9 # 4-35, barrio Valencia", "no", "2 meses", "no", "Ana Torres"],
             "por qué el celular", "celular"),
            (_HASTA_DATOS, "¿para qué necesitan la dirección?", "direccion"),
            (["quiero cotizar", "pisos_paredes_pintura", "1", "2"], "¿y para qué las medidas?", "medidas"),
            (_HASTA_DATOS + ["Carrera 9 # 4-35, barrio Valencia", "no"], "¿por qué me preguntan la fecha?",
             "fecha"),
        )
        for pasos, texto, campo in casos:
            with self.subTest(texto=texto):
                chat = self.nuevo()
                for paso in pasos:
                    chat.di(paso)
                antes = chat.ultimo["reply"].split("\n\n")[-1]
                r = chat.di(texto)
                self.assertIn(preguntas_turno.EXPLICACIONES[campo], r["reply"])
                self.assertNotIn("No estoy seguro", r["reply"])
                pregunta = antes.split(": ", 1)[-1] if antes.startswith("Paso ") else antes
                # Retoma la pregunta: completa o, si la respuesta pasaría de 45
                # palabras, en una frase (docs/plantillas_largas.md).
                self.assertTrue(pregunta.strip()[-40:] in r["reply"]
                                or meta_intencion.palabras(r["reply"]) <= meta_intencion.MAX_PALABRAS, r["reply"])

    def test_cada_campo_tiene_explicacion_corta_y_coherente(self):
        for campo in ("nombre", "celular", "email", "direccion", "descripcion", "medidas", "fecha", "presupuesto"):
            with self.subTest(campo=campo):
                texto = preguntas_turno.EXPLICACIONES[campo]
                self.assertLessEqual(len(re.findall(r"[.!?](\s|$)", texto)), 2)
                self.assertNotIn("modalidad", texto.lower())

    def test_la_respuesta_generica_solo_sin_explicacion(self):
        self.assertIsNone(preguntas_turno.campo_por_que("¿por qué es tan caro?", None))
        self.assertEqual(preguntas_turno.campo_por_que("¿por qué mi correo?", None), "email")


# ---------------------------------------------------------------------------
# Pregunta pendiente: sí, no o una intención nueva
# ---------------------------------------------------------------------------
class PreguntaPendienteTests(_ConChat):

    SI = ["sí", "si señor", "claro", "claro que sí", "exacto", "eso es", "dale", "correcto", "sí, eso", "ajá"]
    NO = ["no", "nop", "no señor", "no es eso", "para nada", "negativo", "no, otra cosa", "nada que ver",
          "no exactamente", "no no"]

    def test_si_y_no_se_resuelven_contra_la_pregunta(self):
        for texto in self.SI:
            with self.subTest(texto=texto):
                self.assertEqual(preguntas_turno.si_o_no(texto), "si")
        for texto in self.NO:
            with self.subTest(texto=texto):
                self.assertEqual(preguntas_turno.si_o_no(texto), "no")
        for texto in ("¿cuánto vale?", "también quiero pintar", "la de aluminio", "no sé", "ok, ¿y el precio?"):
            with self.subTest(texto=texto):
                self.assertIsNone(preguntas_turno.si_o_no(texto))

    def test_pregunta_de_precio_ante_una_confirmacion(self):
        self.chat.di("quiero instalar un sanitario nuevo")
        r = self.chat.di("¿y eso cuánto vale?")
        self.assertIn("sanitario", r["reply"].lower())
        self.assertIn("visita técnica", r["reply"])
        self.assertNotIn("No estoy seguro", r["reply"])
        self.assertIsNotNone(self.chat.st.get("pregunta_pendiente"), "la confirmación sigue abierta")
        self.assertIn(idea_primero.ETIQUETA_SI, _etiquetas(r))

    def test_intencion_nueva_ante_una_confirmacion(self):
        self.chat.di("quiero instalar un sanitario nuevo")
        r = self.chat.di("también quiero pintar la sala")
        self.assertNotIn("No estoy seguro", r["reply"])
        self.assertIn("pint", r["reply"].lower())

    def test_respuesta_no_valida_en_la_toma_de_datos_no_cae_en_no_estoy_seguro(self):
        for texto in ("ahorita no me acuerdo", "después se lo mando", "mejor otro día le doy eso",
                      "uy no sé cuál es", "es el mismo de siempre"):
            with self.subTest(texto=texto):
                chat = self.nuevo()
                for paso in _HASTA_CORREO:
                    chat.di(paso)
                r = chat.di(texto)
                self.assertNotIn("No estoy seguro de haberte entendido", r["reply"])
                self.assertIn("correo", r["reply"].lower())


# ---------------------------------------------------------------------------
# Paso X de N y datos solo con una idea registrada
# ---------------------------------------------------------------------------
class TomaDeDatosTests(_ConChat):

    def test_paso_x_de_n(self):
        r = None
        for paso in _HASTA_CORREO:
            r = self.chat.di(paso)
        self.assertRegex(r["reply"], r"Paso \d+ de \d+")
        m = re.search(r"Paso (\d+) de (\d+)", r["reply"])
        self.assertLessEqual(int(m.group(1)), int(m.group(2)))

    def test_sin_idea_no_pide_datos(self):
        r = self.chat.di("__ir_cotizacion__")
        self.assertNotIn("Autorizas el tratamiento", r["reply"])
        self.assertFalse(self.chat.st.get("en_contacto"))


# ---------------------------------------------------------------------------
# Prueba de humo: frases etiquetadas (las oficiales las escribe el equipo)
# ---------------------------------------------------------------------------
class FrasesIndependientesTests(unittest.TestCase):

    def test_frases_etiquetadas(self):
        with CSV_FRASES.open(encoding="utf-8") as archivo:
            filas = list(csv.DictReader(archivo))
        self.assertGreaterEqual(len(filas), 40)
        fallas = []
        for fila in filas:
            obtenida = preguntas_turno.intencion_de_frase(fila["frase"], fila.get("campo_actual") or None)
            if obtenida != fila["intencion_esperada"]:
                fallas.append(f"{fila['frase']!r}: esperada {fila['intencion_esperada']}, obtenida {obtenida}")
        self.assertEqual(fallas, [], "\n".join(fallas))
