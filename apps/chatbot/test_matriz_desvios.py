"""Matriz de desvíos (N3): en cada paso de la toma de datos, el cliente se
sale del guion. Con un modelo SIMULADO que entiende bien, se verifica que el
CÓDIGO toma la acción correcta, no cambia de paso (salvo "no sé" o "ya te
dije" en un dato que puede quedar pendiente, o una corrección), retoma la
pregunta pendiente en corto y sin el texto legal largo, no repite la misma
respuesta dos veces seguidas y no guarda quejas en la ficha.

Las frases son propias, con errores de tipeo (scripts/matriz_desvios.py);
la misma matriz la usa scripts/evaluar_modelo.py con el modelo real."""

import copy
import re
import json
from unittest.mock import patch

from django.test import TestCase, override_settings

from apps.chatbot.engine import decision_modelo as dm
from apps.chatbot.engine import entendimiento_modelo as em
from apps.chatbot.engine import llm_cliente, router
from apps.chatbot.engine import meta_intencion as mi
from apps.chatbot.test_mejoras_conversacion import Chat
from scripts import matriz_desvios as md

NUBE = dict(LLM_PROVEEDOR="nube", LLM_NUBE_URL_BASE="http://simulado.invalid", LLM_NUBE_CLAVE="simulada",
            LLM_NUBE_MODELO="modelo-simulado", LLM_NUBE_MODELO_RESPALDO="", ENTENDIMIENTO_CON_MODELO=True,
            LLM_NUBE_RPM_MAX=100000, LLM_NUBE_TPM_MAX=10 ** 9,
            LLM_NUBE_TPD_MAX=10 ** 9, LLM_NUBE_RPD_MAX=10 ** 9, LLM_NUBE_MODELOS="")  # los cupos tienen su propia prueba
LEGAL = "te pediré datos personales"  # N14: consentimiento corto


def _sin_red(*args, **kwargs):
    raise AssertionError("las pruebas no llaman a la nube")


class ModeloMatriz:
    """Responde lo que respondería un modelo que entendió el desvío."""

    def __init__(self):
        self.paso, self.tipo, self.llamadas = None, None, 0

    def llamar(self, sistema, usuario, **kwargs):
        self.llamadas += 1
        datos = json.loads(usuario)
        texto = next((v for v in md.MATRIZ[self.paso][self.tipo]
                      if em.enmascarar(v, (), datos["paso"]) == datos["mensaje_cliente"]), "")
        return md.salida_simulada(self.paso, self.tipo, texto)


class MatrizDesviosTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        # Una foto del estado al llegar a cada paso (solo reglas).
        cls.fotos = {}
        for paso, ruta in md.RUTAS.items():
            chat = Chat()
            try:
                chat.di(*ruta)
                cls.fotos[paso] = (copy.deepcopy(chat.st), chat.ultimo)
            finally:
                chat.cerrar()

    def setUp(self):
        self.modelo = ModeloMatriz()
        em.fijar_cliente(self.modelo)
        em.tokens_nube.reiniciar()
        llm_cliente.cupo_nube.reiniciar()
        llm_cliente._nube_pausada_hasta[0] = 0.0
        self.parches = [override_settings(**NUBE), patch.object(llm_cliente, "llamar_nube", _sin_red),
                        patch.object(llm_cliente, "_post_con_plazo", _sin_red)]
        for p in self.parches:
            p.enable() if hasattr(p, "enable") else p.start()

    def tearDown(self):
        for p in reversed(self.parches):
            p.disable() if hasattr(p, "disable") else p.stop()
        em.fijar_cliente(None)

    def _chat_en(self, paso):
        estado, ultimo = self.fotos[paso]
        chat = Chat()
        chat.session.intake_state = copy.deepcopy(estado)
        chat.ultimo = ultimo
        self.addCleanup(chat.cerrar)
        return chat

    def _paso(self, chat):
        return dm.paso_de(router._cargar_sesion_fsm(chat.session))

    def test_las_rutas_llegan_a_cada_paso(self):
        for paso in md.PASOS:
            with self.subTest(paso=paso):
                self.assertEqual(self._paso(self._chat_en(paso)), paso)

    def test_la_matriz_tiene_tres_variantes_propias_por_celda(self):
        for paso in md.PASOS:
            for tipo in md.TIPOS:
                variantes = md.MATRIZ[paso][tipo]
                self.assertGreaterEqual(len(set(variantes)), 3, (paso, tipo))

    def test_accion_y_paso(self):
        for paso, tipo, variante in md.celdas():
            with self.subTest(paso=paso, tipo=tipo, cliente=variante):
                chat = self._chat_en(paso)
                self.modelo.paso, self.modelo.tipo = paso, tipo
                r = chat.di(variante)
                reply = r.get("reply") or ""
                esperado = md.ESPERADO[(paso, tipo)]
                despues = self._paso(chat)
                self.assertNotIn(LEGAL, reply, "el texto legal largo no se repite")
                if esperado == "mismo_paso":
                    self.assertEqual(despues, paso, reply)
                    # La pregunta corta del paso o, para quejas del nivel 1, su
                    # reformulación en una frase (autorización: el permiso).
                    cortas = dm.PREGUNTAS_CORTAS[paso] + (mi.REFORMULA_AUTORIZACION,)
                    for variante_paso in dm.PREGUNTAS_CORTAS[paso]:
                        # docs/orden_decision_turno.md («Si una respuesta pasa
                        # de 45 palabras, el cierre largo queda en su
                        # pregunta»): si con la pregunta completa del paso la
                        # respuesta pasaría de 45 palabras (un dato aprobado
                        # largo), la pregunta va sola, sin «Paso N de M:» ni
                        # la ayuda («Si no sabes…», «Toca Acepto…»). La
                        # pregunta del paso sigue siendo obligatoria.
                        for pregunta in re.findall(r"¿[^?¿]*\?", variante_paso):
                            completa = mi.palabras(reply) - mi.palabras(pregunta) + mi.palabras(variante_paso)
                            if reply.rstrip().endswith(pregunta) and completa > mi.MAX_PALABRAS:
                                cortas += (pregunta,)
                    self.assertTrue(any(p in reply for p in cortas), reply)
                    self.assertTrue(reply.rstrip().endswith(cortas), "la pregunta del paso cierra la respuesta")
                elif esperado == "avanza":
                    self.assertNotEqual(despues, paso, reply)
                else:
                    self.assertTrue(chat.st.get("correccion") or despues == "correccion"
                                    or "escríbelo de nuevo" in reply.lower(), reply)
                ficha = " ".join(chat.st.get("idea_texto") or []) + json.dumps(
                    chat.st.get("servicios_acumulados") or [], ensure_ascii=False)
                if tipo in ("queja", "ya_te_dije"):
                    self.assertNotIn(variante, ficha, "la ficha no guarda quejas")

    def test_dos_desvios_seguidos_no_repiten_la_respuesta(self):
        for paso in md.PASOS:
            for tipo in ("pregunta_empresa", "por_que_dato", "precio", "queja"):
                with self.subTest(paso=paso, tipo=tipo):
                    chat = self._chat_en(paso)
                    self.modelo.paso, self.modelo.tipo = paso, tipo
                    primera = chat.di(md.MATRIZ[paso][tipo][0])["reply"]
                    segunda = chat.di(md.MATRIZ[paso][tipo][1])["reply"]
                    self.assertNotEqual(primera, segunda)
                    self.assertEqual(self._paso(chat), paso)
                    preguntas = [p for p in dm.PREGUNTAS_CORTAS[paso] if p in primera]
                    self.assertTrue(preguntas and preguntas[0] not in segunda,
                                    "la pregunta pendiente no se repite con el mismo texto")

    def test_cambio_de_tema_queda_en_la_solicitud(self):
        for paso in md.PASOS:
            with self.subTest(paso=paso):
                chat = self._chat_en(paso)
                self.modelo.paso, self.modelo.tipo = paso, "cambio_de_tema"
                variante = md.MATRIZ[paso]["cambio_de_tema"][0]
                chat.di(variante)
                ficha = (" ".join(chat.st.get("idea_texto") or []) + json.dumps(
                    chat.st.get("servicios_acumulados") or [], ensure_ascii=False)).lower()
                trabajo = md._TRABAJO[variante].split()[-1]
                self.assertIn(trabajo[:5], ficha)
