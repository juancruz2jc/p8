# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_reparacion_ficha.py
# -----------------------------------------------------------------------------
# Pruebas unitarias de lo agregado para G25 (dic-2026):
#   TipeoTests        Parte 2b: el corrector solo corrige con 5 letras o más, a
#                     distancia 1; las palabras comunes nunca se vuelven un
#                     servicio («varios» no es «baño»); un trabajo hallado
#                     solo por tipeo pide confirmación.
#   PreguntaEmpresaTests Parte 2a: qué es pregunta de la empresa y qué es pedido.
#   LimpioTests       Parte 3: un trabajo claro (verbo + objeto, ≤ 14 palabras,
#                     sin «?» ni duda) se resuelve sin llamar al modelo.
#   SocialTests       Parte 4: qué frases son charla social.
#   FrioTests         Parte 7: keep_alive configurable, plazo en frío y el
#                     plazo vencido en frío no cuenta para el cortacircuitos.
# Las conversaciones completas (G25 y las matrices) están en
# tests/guiones/test_g25_reparacion.py. Nunca la nube ni Ollama.
# Correr: python manage.py test apps.chatbot.test_reparacion_ficha
# =============================================================================
from django.test import SimpleTestCase, TestCase, override_settings

from apps.chatbot.engine import circuito_modelo, decision_modelo as dm, entendimiento_modelo as em
from apps.chatbot.engine import idea_primero, lexico, llm_cliente, pregunta_empresa, reparacion
from tests.guiones import motor


class TipeoTests(SimpleTestCase):

    def test_palabras_comunes_no_son_servicios(self):
        for frase in ("ustedes hacen varios servicios", "hay varias cosas", "lo mismo de siempre",
                      "el tema de cotización", "cómo se maneja", "todos los trabajos"):
            with self.subTest(frase=frase):
                self.assertEqual([c.entrada.ident for c in lexico.buscar(frase)
                                  if c.entrada.tipo in ("familia", "servicio", "espacio")], [])

    def test_varios_no_es_bano(self):
        self.assertFalse(lexico.parecida("vario", "banio"))
        self.assertEqual(idea_primero.entender(
            "Quisiera saber si ustedes hacen varios servicios o solo uno"), [])

    def test_distancia_uno_y_cinco_letras(self):
        self.assertTrue(lexico.es_tipeo("pintra", "pintar"))       # dos letras trocadas
        self.assertTrue(lexico.es_tipeo("ventama", "ventana"))      # una letra cambiada
        self.assertFalse(lexico.es_tipeo("pinrta", "pintar"))       # dos errores: no
        self.assertFalse(lexico.es_tipeo("inpermiabilisar", "impermeabilizar"))  # largo, dos errores: no
        self.assertFalse(lexico.es_tipeo("tech", "teca"))           # menos de 5 letras: no
        self.assertFalse(lexico.parecida("hecho", "techo"))         # palabra común protegida

    def test_suena_igual_no_es_tipeo(self):
        for palabra, objetivo in (("bentana", "ventana"), ("estuko", "estuco"), ("serámica", "ceramica"),
                                  ("repeyo", "repello"), ("paredez", "pared")):
            with self.subTest(palabra=palabra):
                self.assertTrue(lexico.parecida(lexico.normalizar(palabra), objetivo)
                                or lexico.parecida(lexico.singular(lexico.normalizar(palabra)), objetivo))

    def test_coincidencia_marca_tipeo(self):
        exacta = [c for c in lexico.buscar("cambiar la ventana") if c.entrada.tipo != "espacio"]
        self.assertTrue(exacta and not any(c.tipeo for c in exacta))
        con_tipeo = [c for c in lexico.buscar("cambiar la ventama") if "ventana" in " ".join(c.entrada.partes)]
        self.assertTrue(con_tipeo and all(c.tipeo for c in con_tipeo))
        self.assertIn("ventama", con_tipeo[0].palabras)

    def test_trabajo_por_tipeo_lleva_disparador(self):
        trabajos = idea_primero.entender("quiero cambiar la ventama de la sala")
        self.assertTrue(trabajos)
        self.assertTrue(trabajos[0]["disparador"]["tipeo"])
        exacto = idea_primero.entender("quiero cambiar la ventana de la sala")
        self.assertFalse(exacto[0]["disparador"]["tipeo"])


class TipeoConfirmaTests(TestCase):

    def test_pide_confirmacion_y_sigue_con_si(self):
        with motor.entorno("ninguno") as modelo:
            cliente = motor.Cliente(self, modelo)
            cliente.di("Hola")
            turno = cliente.di("quiero cambiar la ventama de la sala")
            self.assertRegex(turno["reply"], r"¿Te refieres a .+\?")
            self.assertEqual(turno["botones"], [idea_primero.ETIQUETA_TIPEO_SI, idea_primero.ETIQUETA_TIPEO_NO])
            sigue = cliente.di(idea_primero.ETIQUETA_TIPEO_SI)
            self.assertNotRegex(sigue["reply"], r"¿Te refieres a")
            self.assertTrue(any(i.startswith(("pendiente:", "en_curso:")) for i in sigue["ficha"]))

    def test_no_es_eso(self):
        with motor.entorno("ninguno") as modelo:
            cliente = motor.Cliente(self, modelo)
            cliente.di("Hola")
            cliente.di("quiero cambiar la ventama de la sala")
            turno = cliente.di(idea_primero.ETIQUETA_TIPEO_NO)
            self.assertFalse([i for i in turno["ficha"] if i.startswith(("pendiente:", "cola:"))])


class PreguntaEmpresaTests(SimpleTestCase):

    def test_preguntas(self):
        for texto in ("Quisiera saber si ustedes hacen varios servicios o solo uno y el tema de cotización cómo se "
                      "maneja?", "¿Ustedes hacen baños?", "cuanto cobran por pintar", "como se maneja la visita",
                      "¿Hacen pisos en porcelanato?"):
            with self.subTest(texto=texto):
                self.assertTrue(pregunta_empresa.es_pregunta_empresa(texto))

    def test_pedidos_no_son_preguntas(self):
        for texto in ("Pintar las paredes de mi casa", "¿Me pueden pintar la sala?", "quiero cotizar el piso",
                      "Quisiera cambiar el piso de la cocina", "necesito arreglar el techo",
                      "ya te dije que quiero saber porcuanto me sale arreglar las canaletas de mi casa"):
            with self.subTest(texto=texto):
                self.assertFalse(pregunta_empresa.es_pregunta_empresa(texto))

    def test_dos_partes_dos_entradas(self):
        cuerpo, ids = pregunta_empresa.respuesta(
            "Quisiera saber si ustedes hacen varios servicios o solo uno y el tema de cotización cómo se maneja?")
        self.assertEqual(ids, ["servicios_ofrecidos", "como_cotizar"])
        self.assertLessEqual(len(cuerpo.split()), pregunta_empresa.MAX_PALABRAS_KB)


class LimpioTests(TestCase):
    """Parte 3: cuenta las llamadas al modelo (proveedor local falso). Un
    trabajo fuera del catálogo («impermeabilizar la terraza», trabajo
    especial) sí va al modelo: no es «limpio»."""

    LIMPIOS = ("Pintar las paredes de mi casa", "quiero cambiar el piso de la cocina",
               "cambiar las ventanas del cuarto principal",
               "quiero arreglar el techo de la casa que tiene goteras en la sala")
    NO_LIMPIOS = ("no sé si pintar o cambiar el piso de la sala", "¿pintan paredes?",
                  "creo que quiero algo con las paredes")

    def test_trabajo_limpio_sin_modelo(self):
        for frase in self.LIMPIOS:
            with self.subTest(frase=frase), motor.entorno("local_falso") as modelo:
                cliente = motor.Cliente(self, modelo)
                cliente.di("Hola")
                turno = cliente.di(frase)
                self.assertLessEqual(len(frase.split()), dm.MAX_PALABRAS_TRABAJO_REGLAS)
                self.assertEqual(modelo.llamadas, 0, turno["reply"])
                self.assertFalse(turno["decision"]["llamada_modelo"])

    def test_con_duda_o_pregunta_no_es_limpio(self):
        for frase in self.NO_LIMPIOS:
            with self.subTest(frase=frase):
                self.assertFalse(dm._trabajo_limpio(dm.Turno(texto=frase), "inicio"))


class SocialTests(SimpleTestCase):

    def test_tipos(self):
        casos = {"como estas?": "como_estas", "Qué tal": "como_estas", "cmo estas": "como_estas",
                 "gracias!!": "gracias", "grasias": "gracias", "ok": "acuse", "okey": "acuse", "listo": "acuse",
                 "perfecto": "acuse", "jajaja": "risa", "buenas": "saludo", "ok gracias": "gracias"}
        for texto, tipo in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(reparacion.tipo_social(texto), tipo)

    def test_no_son_charla(self):
        for texto in ("ok quiero pintar la sala", "gracias, ¿cuánto vale?", "Pintar las paredes", "no"):
            with self.subTest(texto=texto):
                self.assertIsNone(reparacion.tipo_social(texto))

    def test_reparaciones(self):
        for texto in ("Ya te lo dije", "No me entiendes", "Nada que ver", "otra vez lo mismo", "eso no"):
            with self.subTest(texto=texto):
                self.assertTrue(reparacion.es_reparacion(texto))


class FrioTests(TestCase):

    def tearDown(self):
        em.fijar_cliente_local(None)
        em.marcar_contacto_local()
        circuito_modelo.reiniciar()

    @override_settings(LLM_LOCAL_KEEP_ALIVE="45m", OLLAMA_KEEP_ALIVE="10m")
    def test_keep_alive_configurable(self):
        self.assertEqual(llm_cliente.keep_alive(), "45m")
        self.assertEqual(em.keep_alive_s(), 45 * 60)

    @override_settings(LLM_LOCAL_KEEP_ALIVE="", OLLAMA_KEEP_ALIVE="10m")
    def test_keep_alive_por_defecto_ollama(self):
        self.assertEqual(llm_cliente.keep_alive(), "10m")

    @override_settings(**motor.LOCAL, LLM_LOCAL_TIMEOUT_FRIO=40)
    def test_primera_llamada_en_frio_no_cuenta(self):
        plazos = []

        class Lento:
            def llamar(self, sistema, usuario, *, modelo, plazo_s, max_tokens):
                plazos.append(plazo_s)
                raise llm_cliente.PlazoVencido("simulado")

        em.fijar_cliente_local(Lento())
        em.reiniciar_frio()
        circuito_modelo.reiniciar()
        capa = {}
        self.assertTrue(em.llamada_en_frio())
        self.assertIsNone(em.entender("texto", {}, capa=capa))
        # G27 (B1): un turno nunca espera el plazo en frío (40 s): sin
        # precalentamiento posible (pruebas) se llama con el de siempre (12 s)
        # y el vencimiento en frío sigue sin contar.
        self.assertEqual(plazos[0], 12)
        self.assertEqual(capa["n3"].get("timeout_frio"), 1)
        self.assertFalse(circuito_modelo.abierto(capa["n3"]))
        # Las dos siguientes ya no son en frío: cuentan y abren el circuito.
        self.assertFalse(em.llamada_en_frio())
        em.entender("texto", {}, capa=capa)
        em.entender("texto", {}, capa=capa)
        self.assertTrue(circuito_modelo.abierto(capa["n3"]))
        self.assertLessEqual(plazos[1], 12)

    @override_settings(**motor.NINGUNO)
    def test_precalentar_sin_local_no_llama(self):
        self.assertFalse(em.precalentar_local())

    def test_precalentar_solo_con_local_y_fuera_de_las_pruebas(self):
        """2b: solo LLM_PROVEEDOR=local, nunca nube ni ninguno, nunca en pruebas."""
        casos = (("local", False, True), ("nube", False, False), ("ninguno", False, False),
                 ("local", True, False))
        for proveedor, en_pruebas, esperado in casos:
            with self.subTest(proveedor=proveedor, en_pruebas=en_pruebas), \
                    override_settings(LLM_PROVEEDOR=proveedor, EN_PRUEBAS=en_pruebas, CHATBOT_PRECALENTAR_LOCAL=True):
                self.assertEqual(em.debe_precalentar(), esperado)
        with override_settings(LLM_PROVEEDOR="local", EN_PRUEBAS=False, CHATBOT_PRECALENTAR_LOCAL=False):
            self.assertFalse(em.debe_precalentar(), "se puede apagar")

    def test_en_las_pruebas_no_precalienta_ni_con_local(self):
        from unittest.mock import MagicMock, patch
        from apps.chatbot.apps import ChatbotConfig
        falso = MagicMock()
        em.fijar_cliente_local(falso)
        with override_settings(LLM_PROVEEDOR="local", CHATBOT_PRECALENTAR_LOCAL=True):
            self.assertFalse(em.precalentar_local())
            with patch.object(em, "precalentar_local") as precalentar:
                ChatbotConfig._precalentar_local()
        falso.llamar.assert_not_called()
        precalentar.assert_not_called()

    def test_con_local_fuera_de_las_pruebas_si_precalienta(self):
        from unittest.mock import MagicMock
        falso = MagicMock()
        em.fijar_cliente_local(falso)
        em.reiniciar_frio()
        with override_settings(LLM_PROVEEDOR="local", EN_PRUEBAS=False, CHATBOT_PRECALENTAR_LOCAL=True):
            self.assertTrue(em.precalentar_local())
        falso.llamar.assert_called_once()
        self.assertFalse(em.llamada_en_frio(), "queda caliente")
