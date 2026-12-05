# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA RÁPIDA DE ESTE ARCHIVO (para quien lo mantenga)
# -----------------------------------------------------------------------------
# Pruebas de la capa de intención (engine/capa_intencion.py,
# engine/rules/intencion_turno.py, engine/duda_segura.py,
# engine/rules/reconocimiento.py) y del aviso de la nube en el widget.
#   1. Las 4 conversaciones de conversaciones_molestias.txt (mensajes del
#      cliente, ya anonimizados) con el modelo SIMULADO y solo con reglas.
#   2. Validador de la salida del modelo (inválida, ids inexistentes, error,
#      plazo vencido) y plazo total real de la llamada.
#   3. Lo que sale a la nube (sin precios ni datos de contacto) y respaldo
#      ante 429 (nube -> local -> reglas), con modelos simulados.
#   4. Aviso inicial con y sin nube; contador anti-bucle; cierre comercial
#      según el tema; frase de reconocimiento; ruta segura de dudas.
# Ninguna prueba llama a un modelo real.
# Cómo correrlas:
#   python manage.py test apps.chatbot.test_intencion_turno
# Si cambias un texto que ve el cliente, ajusta la aserción que lo busca aquí
# (se buscan fragmentos, no el texto completo).
# =============================================================================
"""Pruebas de la capa de intención por turno. Ver guía arriba."""

import json
import time
import unittest
from unittest.mock import patch

import httpx
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from apps.chatbot import context_processors
from apps.chatbot.engine import capa_intencion as capa
from apps.chatbot.engine import duda_segura, idea_primero, llm_cliente
from apps.chatbot.engine import router as chatbot_router
from apps.chatbot.engine.respuesta_rag import OBJETO_CATEGORIA
from apps.chatbot.engine.rules import intencion_turno as it
from apps.chatbot.engine.rules import reconocimiento as rec
from apps.chatbot.engine.rules.conversation_manager import SENTINEL_ACEPTO_DATOS
from apps.chatbot.models import ChatSession
from apps.chatbot.test_mejoras_conversacion import Chat

# ---------------------------------------------------------------------------
# Conversaciones reales (solo los mensajes del cliente) con la intención que
# YO le asigné a cada uno, mirando lo que había pasado antes en esa
# conversación. Se usan aquí y en scripts/medir_intencion_turno.py.
# ---------------------------------------------------------------------------
R, P, I, F, H, X, V, C, A = (it.RESPUESTA_AL_PASO, it.PREGUNTA, it.IDEA_PROYECTO, it.FRUSTRACION,
                              it.PEDIR_HUMANO, it.FUERA_DE_CATALOGO, it.VOLVER_O_CORREGIR, it.CHARLA, it.AMBIGUA)
CASA = ("resuelveme esto sin que yo tenga que navegar en las opciones, mi casa de 10x20 mts 2 de dos pisos, tiene "
        "cuatro cuartos, en cada una ventana, dos baños, quiero que me propongas una cotización de los interiores "
        "que apliquen para lo descrito")
CASA_4 = ("Si mi casa de 10x20 mts 2 de dos pisos, tiene cuatro cuartos, en cada una ventana, dos baños, quiero que "
          "me propongas una cotización de los interiores que apliquen para lo descrito")
CONVERSACIONES = [
    [("hola como estás", C), ("necesito comunicarme con un asesor", H), ("Quiero cotizar", R),
     ("no entiendo que debo hacer", F), ("Contar mi idea con mis palabras", R), ("estoy confundido", F),
     (CASA, I),
     ("eres un chatbot conversacional, porque no analizas lo que te he escrito para que me entregues la "
      "información que te pedí en mis propias palabras sin tener que desplegarme menúes de navegación ?", F)],
    [("que me ofrecen", P), ("Quiero cotizar", R), ("Pisos, paredes y pintura", R), ("pintar una reja exterior", X),
     ("que necesito para pintar una reja exterior", P), ("Tengo una duda, hablar con el asesor", R),
     ("que necesito para pintar una reja y me puedes hacer la cotizacion", P), ("no me entiendes", F),
     ("Tengo una duda, hablar con el asesor", R), ("Quiero pintar una reja exterior", X),
     ("Pero no me respondes a lo que quiero y ninguna me sirve", F), ("Tengo una duda, hablar con el asesor", R),
     ("quiero otro servicio", V), ("Quiero cotizar", R), ("Tengo una duda, hablar con el asesor", R),
     ("cuanto se me va para hacer un techo en la zona de ropas", I),
     ("En pvc de 2 metros por 1.5 cual es el precio", R),
     ("quiero saber el precio para el techo de pvc de 2 metros por 1.5", I), ("Quiero cotizar", R),
     ("entonces quiero el techo de pvc", R), ("Tengo una duda, hablar con el asesor", R),
     ("en los servicios no veo el techo de pvc que mencionamos antes", I)],
    [("hola me puedes cotizar en hierro una reja de 12 metros", X), ("Contar mi idea con mis palabras", R),
     ("una reja en hiero forjado de 12 metros largo por 3 metros de ancho", X), ("Agregarlo a mi solicitud", R),
     ("Seguimos", R), ("Agregar otro servicio", R), ("Puertas, ventanas o muebles a medida", R), ("← Volver", V),
     ("necesito precio para pintar una reja en hierro color negro", X), ("← Volver", V),
     ("Baño o cocina completos", R), ("Remodelación integral de cocina (paquete)", R),
     ("Mano de obra + materiales", R), ("Más información", P), ("en que material trabajan", P),
     ("las cocinas con que material las trabajan", P), ("quiero saber en que material trabajan las cocinas", P),
     ("← Volver", V), ("Solo mano de obra", R), ("¿Qué materiales necesito?", P),
     ("solo necesito la cocina integral", R), ("Seguimos", R), ("Ir a la cotización", R)],
    [("hola necesito informacion de los que ofercen", P), (CASA_4, I),
     ("No me estas respondiendo a lo que te pedi", F), ("no entinedo", F),
     ("no me respondes a lo que te pido, por que me dices esas obciones", F), ("no quiero eso", F),
     ("me sigues dando opciones pero no lo que te pregunte", F)],
]
ETIQUETA = {mensaje: etiqueta for conversacion in CONVERSACIONES for mensaje, etiqueta in conversacion}
FRASES_PROHIBIDAS = ("No reconocí esa opción", "Elige una de las opciones", "dime 'quiero cotizar'")


class ModeloSimulado:
    """Hace de modelo: devuelve la intención que le asigné al mensaje."""

    def __init__(self):
        self.llamadas = []

    def __call__(self, texto, ctx, anteriores):
        self.llamadas.append((texto, ctx, list(anteriores)))
        return {"intencion": ETIQUETA.get(texto, it.AMBIGUA), "servicios": [], "datos": {},
                "_origen": "llm_local"}


def _reproducir(chat: Chat, conversacion):
    """Cada mensaje: si es la etiqueta de un botón a la vista, se manda su
    valor (clic); si no, el texto tal cual. Devuelve [(mensaje, era_texto, r, estado)]."""
    turnos, opciones = [], []
    for mensaje, _ in conversacion:
        valor = next((o["value"] for o in opciones if o["label"] == mensaje), mensaje)
        r = chat.di(valor)
        turnos.append((mensaje, valor == mensaje, r, json.loads(json.dumps(chat.st))))
        opciones = r.get("options") or []
    return turnos


class _Conversaciones:
    """Comprobaciones de las 4 conversaciones (con y sin modelo)."""
    con_modelo = False

    def setUp(self):
        self.chat = Chat()
        self.modelo = ModeloSimulado()
        self.parches = [patch.object(capa, "_usar_modelo", return_value=self.con_modelo),
                        patch.object(capa, "clasificador",
                                     return_value=it.ClasificadorIntencion(cliente_llm=self.modelo))]
        for p in self.parches:
            p.start()

    def tearDown(self):
        for p in self.parches:
            p.stop()
        self.chat.cerrar()

    def _turnos(self, n):
        return _reproducir(self.chat, CONVERSACIONES[n])

    def _comunes(self, turnos):
        anterior = None
        for mensaje, _, r, _ in turnos:
            self.assertNotEqual(r["reply"], anterior, f"texto repetido tras: {mensaje!r}")
            for frase in FRASES_PROHIBIDAS:
                self.assertNotIn(frase, r["reply"], mensaje)
            anterior = r["reply"]
        if not self.con_modelo:
            self.assertEqual(self.modelo.llamadas, [], "solo reglas: el modelo no se consulta")

    def _molestias(self, turnos):
        # Ajuste (6B, P1): antes cada molestia ofrecía una persona. Ahora la
        # molestia sola no la ofrece: primero se ayuda (explicación, ejemplo o
        # retomar lo pedido) y la oferta queda para una petición explícita o
        # tras 3 turnos sin avance, con su tope (P2) y nunca si ya la pidió (P3).
        ofertas, pidio = [], False
        for i, (mensaje, era_texto, r, estado) in enumerate(turnos):
            valores = [o["value"] for o in r.get("options") or []]
            self.assertNotIn("no logro ayudarte", r["reply"], mensaje)
            if ETIQUETA[mensaje] == it.PEDIR_HUMANO:
                pidio = True
            if ETIQUETA[mensaje] == it.FRUSTRACION and era_texto and not estado.get("en_contacto"):
                # Desde diciembre de 2026 (nivel 1): reconoce + la pregunta del
                # paso en una frase (sin eco de la ficha), máximo 45 palabras.
                self.assertRegex(r["reply"], r"Por ejemplo|por ejemplo|Quieres|Te entendí así|en una frase|"
                                 r"con tus palabras|¿", mensaje)
                self.assertNotIn("Lo que me pediste", r["reply"], mensaje)
                self.assertLessEqual(len(r["reply"].split()), 45, mensaje)
            # La oferta con texto (P2/P3). Desde diciembre de 2026 una queja
            # trae además el botón «Prefiero hablar con una persona» (nivel 1).
            if "prefieres que una persona" in r["reply"].lower():
                self.assertFalse(pidio, f"persona ofrecida otra vez tras pedirla: {mensaje!r}")
                ofertas.append(i)
            elif capa.SENTINEL_CAPA_PERSONA in valores:
                self.assertFalse(pidio and ETIQUETA[mensaje] != it.FRUSTRACION,
                                 f"botón de persona tras pedirla: {mensaje!r}")
        self.assertLessEqual(len(ofertas), 2)
        for a, b in zip(ofertas, ofertas[1:]):
            self.assertGreaterEqual(b - a, 8)
        return ofertas

    def test_conversacion_1(self):
        turnos = self._turnos(0)
        self._comunes(turnos)
        self._molestias(turnos)
        # "necesito comunicarme con un asesor" -> escalera de contacto SIN
        # cotización (E1: conversa primero; docs/escalera_contacto.md).
        _, _, r, estado = turnos[1]
        self.assertIn("Cuéntame en una frase qué necesitas", r["reply"])
        self.assertEqual([o["label"] for o in r["options"]], ["Que me contacten", "Prefiero contarte aquí"])
        self.assertFalse(estado.get("servicios_acumulados"))
        # "Quiero cotizar": cambió de idea; el contacto se cierra y sigue la cotización.
        _, _, r, estado = turnos[2]
        self.assertEqual(estado["capa"]["contacto_persona"]["paso"], "cerrado")
        # La descripción de la casa: reconocimiento + UNA pregunta.
        _, _, r, estado = turnos[6]
        self.assertIn("una casa de dos pisos", r["reply"])
        self.assertIn("cuatro cuartos", r["reply"])
        self.assertEqual(r["reply"].count("?"), 1)

    def test_conversacion_2(self):
        turnos = self._turnos(1)
        self._comunes(turnos)
        self._molestias(turnos)
        # Pregunta a mitad del árbol: respuesta + el mismo paso con sus opciones.
        # Ajuste: la reja ya quedó anotada como trabajo especial en el turno
        # anterior (se registra de una vez), así que se comprueba que siga ahí.
        _, _, r, estado = turnos[4]
        self.assertIn("Respuesta simulada.", r["reply"])
        especiales = [s for s in estado["servicios_acumulados"] if s.get("personalizado")]
        self.assertEqual([s["nombre"] for s in especiales], ["Pintar una reja exterior"])
        self.assertTrue(r["options"])
        # "... y me puedes hacer la cotización": trabajo especial con nombre
        # limpio. Ajuste: es el mismo de antes, así que no se agrega otra vez.
        _, _, r, estado = turnos[6]
        # Parte 1 (dic-2026): sin eco; se dice que ya está anotado.
        self.assertIn("ya lo tengo anotado como trabajo especial", r["reply"])
        self.assertEqual(sum(1 for s in estado["servicios_acumulados"] if s.get("personalizado")), 1)
        # "En pvc de 2 metros por 1.5": elige el cielo raso en PVC con su medida.
        # Ajuste: el texto ya no es "Entendí esto:"; se nombra el servicio.
        _, _, r, estado = turnos[16]
        self.assertIn("Cielo raso en PVC", r["reply"])
        self.assertIn("3 m²", r["reply"])
        for _, _, r, _ in turnos:
            self.assertNotIn("no está incluido", r["reply"].lower())

    def test_conversacion_3(self):
        turnos = self._turnos(2)
        self._comunes(turnos)
        _, _, r, _ = turnos[0]
        self.assertIn("trabajo especial", r["reply"])
        # Parte 1 (dic-2026): sin eco del cliente en el acuse del trabajo especial.
        self.assertNotIn("«", r["reply"])
        # Preguntas con el paquete a la vista: se responden y se retoma el paquete.
        for i in (14, 15, 16):
            _, _, r, estado = turnos[i]
            self.assertIn("Respuesta simulada.", r["reply"])
            self.assertEqual(estado["idea"]["etapa"], "paquete")
            self.assertIn("Sí, el paquete completo", [o["label"] for o in r["options"]])

    def test_conversacion_4(self):
        turnos = self._turnos(3)
        self._comunes(turnos)
        self._molestias(turnos)
        _, _, r, _ = turnos[1]
        self.assertIn("una casa de dos pisos", r["reply"])
        self.assertIn("interiores", r["reply"])
        # Ajuste (6B, P1 b y P6): antes, a la tercera molestia, "no logro
        # ayudarte por aquí" + persona primero. Ahora la persona se ofrece al
        # tercer turno seguido sin avance (turno 4), con una frase constructiva
        # y una sola vez en esta conversación (P2).
        # Desde diciembre de 2026 cada queja ya trae el botón «Prefiero hablar
        # con una persona» (nivel 1), así que no hace falta la oferta con texto.
        ofertas = self._molestias(turnos)
        self.assertLessEqual(len(ofertas), 1)
        _, _, r, _ = turnos[4]
        self.assertIn(capa.SENTINEL_CAPA_PERSONA, [o["value"] for o in r.get("options") or []])
        # "No me estás respondiendo" retoma lo que pidió (A3).
        _, _, r, _ = turnos[2]
        self.assertRegex(r["reply"], r"^(Perdona|Tienes razón)")
        self.assertNotIn("Lo que me pediste", r["reply"])


class TestConversacionesSoloReglas(_Conversaciones, unittest.TestCase):
    con_modelo = False


class TestConversacionesConModeloSimulado(_Conversaciones, unittest.TestCase):
    con_modelo = True

    def test_el_modelo_recibe_paso_y_opciones_sin_precios(self):
        self._turnos(2)
        for texto, ctx, anteriores in self.modelo.llamadas:
            self.assertLessEqual(len(anteriores), 2)
            for etiqueta in ctx.etiquetas:
                self.assertNotIn("$", etiqueta)


# ---------------------------------------------------------------------------
# Reglas sueltas del clasificador
# ---------------------------------------------------------------------------
class TestReglas(SimpleTestCase):

    def _c(self, texto, **ctx):
        return it.ClasificadorIntencion().clasificar(texto, it.ContextoPaso(**ctx))

    def test_intenciones_basicas(self):
        casos = {
            "no me entiendes": F, "estoy confundido": F, "necesito comunicarme con un asesor": H,
            "qué necesito para pintar una reja": P, "en qué trabajan": P, "cuánto tiempo demora": P,
            "hola": C, "muchas gracias": C, "quiero otro servicio": V, "← Volver": V,
            "pintar una reja exterior": X, "una casa de 10x20 de dos pisos con tres baños": I,
        }
        for texto, esperada in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(self._c(texto).intencion, esperada)

    def test_opcion_escrita_y_palabra_propia(self):
        etiquetas = ["Cielo raso en Drywall", "Cielo raso en PVC", "Cielo raso en Superboard"]
        r = self._c("cielo raso en pvc", etiquetas=etiquetas)
        self.assertEqual((r.intencion, r.datos["opcion"]), (R, 1))
        r = self._c("en pvc de 2 metros por 1.5 cuál es el precio", etiquetas=etiquetas)
        self.assertEqual((r.intencion, r.datos["opcion"]), (R, 1))
        # Una pregunta (que no es de precio) no elige nada.
        self.assertEqual(self._c("el pvc es mejor que el drywall?", etiquetas=etiquetas).intencion, P)

    def test_no_reconoci_solo_si_parece_un_intento(self):
        etiquetas = ["Pisos, paredes y pintura", "Plomería o electricidad"]
        self.assertTrue(it.parece_intento_de_opcion("plomeria o electricida", etiquetas))
        self.assertFalse(it.parece_intento_de_opcion("no quiero nada de eso, quiero algo distinto", etiquetas))

    def test_sin_modelo_lo_que_no_decide_una_regla_es_ambigua(self):
        r = self._c("mmm puede ser")
        self.assertEqual((r.intencion, r.origen), (A, "sin_llm"))


# ---------------------------------------------------------------------------
# Validador de la salida del modelo, errores y plazo
# ---------------------------------------------------------------------------
class TestValidadorDelModelo(SimpleTestCase):
    ids = set(it.lista_servicios_catalogo())

    def _modelo(self, salida=None, error=None):
        def cliente(texto, ctx, anteriores):
            if error:
                raise error
            return salida
        return it.ClasificadorIntencion(cliente_llm=cliente)

    def test_salidas_invalidas_son_ambigua(self):
        invalidas = [None, "pregunta", [], {"intencion": "comprar"}, {"intencion": P, "servicios": "x"},
                     {"intencion": I, "servicios": ["no_existe:99"]},
                     {"intencion": I, "servicios": [], "datos": {"ancho": -3}},
                     {"intencion": I, "servicios": [], "datos": {"area_m2": 10 ** 9}},
                     {"intencion": I, "servicios": [], "datos": {"ancho": "diez"}},
                     {"intencion": I, "servicios": [], "datos": []}]
        for salida in invalidas:
            with self.subTest(salida=salida):
                r = self._modelo(salida).clasificar("mmm puede ser", it.ContextoPaso())
                self.assertEqual((r.intencion, r.origen), (A, "llm_fallo"))

    def test_salida_valida_conserva_solo_lo_permitido(self):
        clave = sorted(self.ids)[0]
        r = self._modelo({"intencion": I, "servicios": [clave, clave], "datos": {"ancho": 3, "largo": 4,
                          "precio": 500000}, "_origen": "llm_local"}).clasificar("mmm puede ser", it.ContextoPaso())
        self.assertEqual((r.intencion, r.servicios, r.datos), (I, [clave], {"ancho": 3.0, "largo": 4.0}))
        self.assertEqual(r.origen, "llm_local")

    def test_error_y_plazo_son_ambigua(self):
        for error in (RuntimeError("caído"), TimeoutError(), it.SinRespuestaModelo(), ValueError("json")):
            with self.subTest(error=type(error).__name__):
                r = self._modelo(error=error).clasificar("mmm puede ser", it.ContextoPaso())
                self.assertEqual((r.intencion, r.origen), (A, "llm_fallo"))

    def test_los_botones_nunca_llaman_al_modelo(self):
        modelo = ModeloSimulado()
        chat = Chat()
        try:
            with patch.object(capa, "_usar_modelo", return_value=True), \
                    patch.object(capa, "clasificador", return_value=it.ClasificadorIntencion(cliente_llm=modelo)):
                chat.di("quiero cotizar", "pisos_paredes_pintura", "__volver__", "__contar_idea__")
        finally:
            chat.cerrar()
        self.assertEqual(modelo.llamadas, [])

    @override_settings(LLM_PROVEEDOR="local", LLM_TIMEOUT_CLASIFICADOR_S=0.2)
    def test_plazo_total_real_no_se_pasa(self):
        """Un servidor que tarda 2 s: el clasificador responde "ambigua" en ~0,2 s."""
        def lento(*args, **kwargs):
            time.sleep(2)
            return {"message": {"content": "{}"}}
        with patch.object(llm_cliente, "_post_con_plazo_directo", side_effect=lento):
            inicio = time.monotonic()
            r = it.ClasificadorIntencion(cliente_llm=it.ClienteLLMIntencion()).clasificar(
                "mmm puede ser", it.ContextoPaso())
            duracion = time.monotonic() - inicio
        self.assertEqual(r.intencion, A)
        self.assertLess(duracion, 1.0)

    def test_plazo_vencido_en_el_chat_pide_aclarar_con_naturalidad(self):
        chat = Chat()
        try:
            with patch.object(capa, "_usar_modelo", return_value=True), \
                    patch.object(capa, "clasificador", return_value=it.ClasificadorIntencion(
                        cliente_llm=lambda *a: (_ for _ in ()).throw(it.SinRespuestaModelo()))):
                chat.di("quiero cotizar")
                r = chat.di("mmm puede ser")
        finally:
            chat.cerrar()
        self.assertIn("?", r["reply"])
        self.assertNotIn("No reconocí", r["reply"])
        self.assertNotIn("¿Qué tipo de proyecto tienes en mente?", r["reply"])


# ---------------------------------------------------------------------------
# Nube: qué sale y respaldo ante 429 (modelos simulados)
# ---------------------------------------------------------------------------
NUBE = dict(LLM_PROVEEDOR="nube", LLM_NUBE_URL_BASE="https://nube.invalid/v1", LLM_NUBE_CLAVE="clave-de-prueba",
            LLM_NUBE_MODELO="modelo-prueba", LLM_NUBE_RPM_MAX=1000, LLM_NUBE_MODELOS="", LLM_NUBE_MODELO_RESPALDO="")


@override_settings(**NUBE)
class TestNube(SimpleTestCase):

    def setUp(self):
        llm_cliente._nube_pausada_hasta[0] = 0.0
        llm_cliente.cupo_nube.reiniciar()  # también los cupos por modelo

    def tearDown(self):
        llm_cliente._nube_pausada_hasta[0] = 0.0

    def test_lo_que_sale_a_la_nube_no_lleva_contacto_ni_precios(self):
        enviado = {}

        def nube(sistema, usuario, **kwargs):
            enviado.update(sistema=sistema, usuario=usuario)
            return json.dumps({"intencion": P, "servicios": [], "datos": {}})

        ctx = it.ContextoPaso(paso="grupo", etiquetas=["Pisos — enchape y cerámica", "Pintura de paredes"])
        texto = "soy Ana, mi cel 3001234567 y ana@correo.com, cuánto vale pintar?"
        with patch.object(llm_cliente, "llamar_nube", side_effect=nube):
            r = it.ClienteLLMIntencion()(texto, ctx, ["quiero pintar la sala"])
        self.assertEqual(r["_origen"], "llm_nube")
        for dato in ("3001234567", "ana@correo.com"):
            self.assertNotIn(dato, enviado["usuario"])
        self.assertNotIn("$", enviado["sistema"] + enviado["usuario"])
        self.assertIn("pisos_paredes_pintura:", enviado["sistema"])  # ids públicos del catálogo

    def test_duda_segura_a_la_nube_solo_la_pregunta_enmascarada(self):
        enviado = {}

        def nube(sistema, usuario, **kwargs):
            enviado.update(sistema=sistema, usuario=usuario)
            return "Se lija, se aplica anticorrosivo y luego esmalte."
        with patch.object(llm_cliente, "llamar_nube", side_effect=nube):
            r = duda_segura.responder("¿qué necesito para pintar una reja? mi correo es ana@correo.com")
        self.assertEqual(enviado["sistema"], duda_segura.INSTRUCCIONES_DUDA_NUBE)
        self.assertNotIn("ana@correo.com", enviado["usuario"])
        self.assertNotIn("informacion_p8", enviado["usuario"])
        self.assertIn("anticorrosivo", r)

    def test_429_pausa_la_nube_sin_caer_al_local(self):
        # G26 (4d): con la nube elegida, el 429 no pasa en silencio a Ollama.
        error = httpx.HTTPStatusError("cupo", request=httpx.Request("POST", "https://nube.invalid"),
                                      response=httpx.Response(429))
        local = json.dumps({"intencion": P, "servicios": [], "datos": {}})
        with patch.object(llm_cliente, "llamar_nube", side_effect=error) as nube, \
                patch.object(llm_cliente, "llamar_local", return_value=local) as llamada_local:
            r1 = it.ClasificadorIntencion(cliente_llm=it.ClienteLLMIntencion()).clasificar("mmm", it.ContextoPaso())
            r2 = it.ClasificadorIntencion(cliente_llm=it.ClienteLLMIntencion()).clasificar("mmm", it.ContextoPaso())
        self.assertNotEqual(r1.origen, "llm_local")
        self.assertNotEqual(r2.origen, "llm_local")
        llamada_local.assert_not_called()
        self.assertEqual(nube.call_count, 1, "tras el 429 la nube queda en pausa")

    def test_429_y_local_caido_quedan_en_reglas_con_aclaracion(self):
        error = httpx.HTTPStatusError("cupo", request=httpx.Request("POST", "https://nube.invalid"),
                                      response=httpx.Response(429))
        chat = Chat()
        try:
            with patch.object(capa, "_usar_modelo", return_value=True), \
                    patch.object(capa, "clasificador",
                                 return_value=it.ClasificadorIntencion(cliente_llm=it.ClienteLLMIntencion())), \
                    patch.object(llm_cliente, "llamar_nube", side_effect=error), \
                    patch.object(llm_cliente, "llamar_local", side_effect=llm_cliente.PlazoVencido("x")):
                chat.di("quiero cotizar")
                r = chat.di("mmm puede ser")
        finally:
            chat.cerrar()
        self.assertIn("?", r["reply"])
        self.assertNotIn("No reconocí", r["reply"])

    def test_concurrencia_separada_por_proveedor(self):
        with override_settings(LLM_MAX_CONCURRENTES_NUBE=1, LLM_MAX_CONCURRENTES_LOCAL=1):
            with llm_cliente.ranura_modelo(llm_cliente.PROVEEDOR_NUBE) as hay_nube:
                self.assertTrue(hay_nube)
                with llm_cliente.ranura_modelo(llm_cliente.PROVEEDOR_LOCAL) as hay_local:
                    self.assertTrue(hay_local, "la nube llena no ocupa el cupo del local")
                with llm_cliente.ranura_modelo(llm_cliente.PROVEEDOR_NUBE) as otra:
                    self.assertFalse(otra)


# ---------------------------------------------------------------------------
# Aviso de la nube en el widget (N5)
# ---------------------------------------------------------------------------
class TestAvisoNube(TestCase):

    @override_settings(**NUBE)
    def test_con_nube_se_muestra_al_inicio_con_la_politica(self):
        html = self.client.get(reverse("home")).content.decode()
        self.assertIn(context_processors.AVISO_NUBE_WIDGET, html)
        inicio = html.index('id="chat-aviso-nube"')
        self.assertLess(inicio, html.index('id="chat-messages"'), "antes del primer mensaje")
        self.assertIn(reverse("privacy_policy"), html[inicio:inicio + 600])

    def test_sin_nube_no_se_muestra(self):
        for proveedor in ("local", "ninguno"):
            with self.subTest(proveedor=proveedor), override_settings(LLM_PROVEEDOR=proveedor):
                html = self.client.get(reverse("home")).content.decode()
                self.assertNotIn("chat-aviso-nube", html)
                self.assertNotIn(context_processors.AVISO_NUBE_WIDGET, html)


# ---------------------------------------------------------------------------
# Anti-bucle, molestia registrada, cierre comercial y "no ofrecemos"
# ---------------------------------------------------------------------------
class TestAntiBucle(unittest.TestCase):

    def setUp(self):
        self.chat = Chat()

    def tearDown(self):
        self.chat.cerrar()

    def test_tres_textos_sin_resolver_en_el_mismo_paso(self):
        # Ajuste (E2): "quiero cotizar" ahora abre la pregunta abierta; la
        # lista de servicios sale cuando la pide. El anti-bucle se prueba
        # igual, en el menú del árbol.
        menu = self.chat.di("quiero cotizar", idea_primero.SENT_LISTA)["reply"]
        r1 = self.chat.di("mmm puede ser")
        self.assertEqual(self.chat.st["capa"]["bucle"]["n"], 1)
        r2 = self.chat.di("ajá, eso mismo pues")
        self.assertEqual(self.chat.st["capa"]["bucle"]["n"], 2)
        valores = [o["value"] for o in r2["options"]]
        # Cambia de estrategia. Ajuste (E3): en los menús "Contar mi idea" se
        # reemplazó por "Otra cosa", que lleva a la misma pregunta abierta.
        self.assertIn(idea_primero.SENT_OTRA_MENU, valores)
        # Ajuste (6B, P1): la segunda aclaración ya no ofrece una persona.
        self.assertNotIn(capa.SENTINEL_CAPA_PERSONA, valores)
        r3 = self.chat.di("pues como le digo")
        # Ajuste (6B, P1 b y P6): a la tercera, explicación con ejemplo y, por
        # ser el tercer turno sin avance, la oferta constructiva de persona
        # (antes: "Veo que no logro ayudarte por aquí...").
        self.assertIn("Por ejemplo", r3["reply"])
        self.assertIn("¿O prefieres que una persona del equipo te contacte?", r3["reply"])
        self.assertNotIn("no logro ayudarte", r3["reply"])
        self.assertIn(capa.SENTINEL_CAPA_PERSONA, [o["value"] for o in r3["options"]])
        self.assertEqual(len({menu, r1["reply"], r2["reply"], r3["reply"]}), 4)

    def test_al_avanzar_de_paso_el_contador_vuelve_a_cero(self):
        self.chat.di("quiero cotizar", "mmm puede ser")
        self.chat.di("pisos_paredes_pintura")
        self.assertNotIn("bucle", self.chat.st["capa"])

    def test_nunca_el_mismo_texto_dos_veces_seguidas(self):
        self.chat.di("quiero cotizar", "bano_cocina_integral")
        valores = [o["value"] for o in self.chat.ultimo["options"]]
        r1 = self.chat.di(valores[0])  # un paquete
        r2 = self.chat.di("Seguimos")
        r3 = self.chat.di("Ir a la cotización")
        self.assertNotEqual(r2["reply"], r3["reply"])
        self.assertNotEqual(r1["reply"], r2["reply"])

    def test_la_molestia_queda_registrada_en_la_sesion(self):
        self.chat.di("quiero cotizar", "no me estás respondiendo lo que te pedí")
        self.assertEqual(self.chat.st["capa"]["frustracion"]["nivel"], 2)
        self.assertEqual(self.chat.session.frustracion_nivel, 2)
        self.assertEqual(self.chat.session.frustracion_motivo, "no_responde_lo_pedido")

    def test_persona_desde_la_molestia(self):
        r = self.chat.di("quiero cotizar", "no entiendo nada", capa.SENTINEL_CAPA_PERSONA)
        # Desde diciembre de 2026: contacto con una persona SIN cotización.
        self.assertEqual(self.chat.st["capa"]["contacto_persona"]["motivo"], "persona")
        self.assertIn("Para que una persona del equipo te contacte", r["reply"])
        self.assertNotIn("Resumen de tu solicitud", r["reply"])

    def test_tengo_una_duda_no_exige_frases_especiales(self):
        self.chat.di("quiero cotizar", "plomeria_electricidad")
        r = self.chat.di("__ir_a_rag__")
        self.assertNotIn("quiero cotizar", r["reply"].lower())
        self.assertEqual([o["value"] for o in r["options"]], ["__seguir_solicitud__"])


class TestCierreComercial(unittest.TestCase):

    def setUp(self):
        self.chat = Chat()

    def tearDown(self):
        self.chat.cerrar()

    def test_el_cierre_no_arrastra_un_tema_anterior(self):
        self.chat.di("qué tipo de cerámica recomiendan para un baño")   # tema: pisos/paredes/pintura
        r = self.chat.di("aceptan pagos con tarjeta de crédito")
        self.assertNotIn(OBJETO_CATEGORIA["pisos_paredes_pintura"], r["reply"])

    def test_sin_cierre_comercial_tras_una_molestia(self):
        self.chat.di("no me estás respondiendo lo que te pedí")
        r = self.chat.di("aceptan pagos con tarjeta de crédito")
        self.assertEqual(r["reply"], "Respuesta simulada.")


class TestNoOfrecidos(SimpleTestCase):

    def _ultima(self, texto):
        chat = Chat()
        try:
            return chat.di("quiero cotizar", texto)["reply"]
        finally:
            chat.cerrar()

    def test_por_defecto_nunca_dice_no_ofrecemos(self):
        r = self._ultima("quiero una piscina de 4 por 8")
        self.assertIn("trabajo especial", r)
        self.assertNotIn("no lo ofrecemos", r)

    @override_settings(CHATBOT_NO_OFRECIDOS=["piscina"])
    def test_solo_lo_que_esta_en_la_lista(self):
        self.assertIn("no lo ofrecemos", self._ultima("quiero una piscina de 4 por 8"))


# ---------------------------------------------------------------------------
# "Pedir una persona" registra la solicitud con "Servicio por definir"
# ---------------------------------------------------------------------------
class TestPedirHumanoCreaSolicitud(unittest.TestCase):
    """Cambio de diciembre de 2026 (captura C1): pedir una persona ya NO arma
    una solicitud con «Servicio por definir»; abre el contacto sin cotización
    (engine/contacto_persona.py). Ver apps/chatbot/test_meta_intencion.py."""

    def test_pedir_persona_no_crea_solicitud(self):
        chat = Chat()
        try:
            chat.di("hola, quiero hablar con una persona")
            from apps.chatbot.engine import contacto_persona
            chat.di(contacto_persona.CONTACTEN)
            r = chat.di(contacto_persona.ACEPTO)
            self.assertFalse(chat.st.get("en_contacto"))
            self.assertFalse(chat.st.get("servicios_acumulados"))
            self.assertEqual(chat.st["capa"]["contacto_persona"]["paso"], "nombre")
            self.assertNotIn("Servicio por definir", r["reply"])
        finally:
            chat.cerrar()


class TestFrustracionEnLaBase(TestCase):

    def test_la_vista_guarda_nivel_y_motivo(self):
        r = self.client.post(reverse("chat_api"), data=json.dumps({"message": "no me entiendes"}),
                             content_type="application/json")
        self.assertEqual(r.status_code, 200)
        sesion = ChatSession.objects.get(session_id=r.json()["session_id"])
        self.assertEqual((sesion.frustracion_nivel, sesion.frustracion_motivo), (2, "no_responde_lo_pedido"))


# ---------------------------------------------------------------------------
# Reconocimiento y ruta segura
# ---------------------------------------------------------------------------
class TestReconocimiento(SimpleTestCase):

    def test_plantilla_de_la_casa(self):
        datos = rec.extraer_espacio(CASA_4)
        self.assertEqual((datos["tipo"], datos["pisos"], datos["cuartos"], datos["banos"], datos["ventanas"]),
                         ("una casa", 2, 4, 2, 4))
        frase = rec.frase_reconocimiento(CASA_4)
        self.assertTrue(frase.startswith("Entiendo, una casa de dos pisos"))
        self.assertLessEqual(len(frase.split()), rec.MAX_PALABRAS)

    def test_solo_medidas_no_genera_frase(self):
        self.assertIsNone(rec.frase_reconocimiento("una reja de 12 por 3"))

    def test_validador_de_la_version_con_modelo(self):
        for mala in ("Entiendo, te sale en $2.000.000.", "Entiendo, te garantizamos el mejor precio.",
                     "Entiendo, escríbenos al 3001234567.", "¿Entiendo?", " ".join(["palabra"] * 30), ""):
            with self.subTest(frase=mala):
                self.assertFalse(rec.frase_valida(mala))
        self.assertTrue(rec.frase_valida("Entiendo, una casa de dos pisos con dos baños."))

    @override_settings(RECONOCIMIENTO_CON_MODELO=True)
    def test_con_modelo_si_la_frase_no_pasa_no_se_dice_nada(self):
        respuesta = llm_cliente.Respuesta(texto="Entiendo, eso te cuesta $3.000.000.", origen="llm_local", duracion_ms=5)
        with patch.object(llm_cliente, "completar", return_value=respuesta):
            self.assertIsNone(rec.frase_reconocimiento(CASA_4))


class TestDudaSegura(SimpleTestCase):

    def test_el_validador_rechaza_lo_prohibido(self):
        malas = {"dinero": "Cuesta $45.000 el metro.", "plazo": "Eso tarda 3 días.",
                 "legal": "Necesitas licencia de construcción.", "no_incluido": "Eso no está incluido.",
                 "contacto": "Escríbenos a ventas@p8.co"}
        for motivo, texto in malas.items():
            with self.subTest(motivo=motivo):
                self.assertEqual(duda_segura.motivo_rechazo(texto), motivo)
                self.assertEqual(duda_segura.validar(texto), duda_segura.RESPUESTA_SEGURA)
        self.assertIsNone(duda_segura.motivo_rechazo("Se lija la reja y se aplica anticorrosivo."))

    def test_los_pasajes_no_traen_precios(self):
        for pasaje in duda_segura.pasajes_locales("precio del porcelanato y la pintura de muros", k=20):
            self.assertNotIn("$", pasaje)

    @override_settings(LLM_PROVEEDOR="local")
    def test_sin_respuesta_del_modelo_va_el_texto_fijo(self):
        with patch.object(llm_cliente, "llamar_local", side_effect=llm_cliente.PlazoVencido("x")):
            from apps.chatbot.engine import adapter
            self.assertEqual(adapter.get_response("¿qué pintura usan?", segura=True), duda_segura.RESPUESTA_SEGURA)
