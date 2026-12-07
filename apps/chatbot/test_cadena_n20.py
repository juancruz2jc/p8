# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_cadena_n20.py
# -----------------------------------------------------------------------------
# Pruebas N20: cadena de proveedores del modo conductor (Groq -> Gemini ->
# local -> reglas), SIEMPRE con proveedores simulados (sin red):
# - Groq bien; Groq 429 y Gemini bien; Groq y Gemini fallan y local bien;
#   todos fallan -> reglas sin pedir que reescriba; local ocupado;
#   interruptor abierto y cierre tras el tiempo; 429 por minuto (60 s) y por
#   día (15 min); presupuesto del turno agotado antes del local; respuesta
#   vacía y JSON inválido de Gemini; Gemini apagado sin clave; un fallo por
#   proveedor por turno; enmascarado idéntico en todos los proveedores;
# - llamar_nube2: JSON por prompt o response_format, reasoning_effort solo,
#   reintento sin el parámetro rechazado, respuesta bloqueada;
# - manage.py probar_proveedores (simulado; nunca muestra la clave).
# Correr: python manage.py test apps.chatbot.test_cadena_n20 --parallel 1
# =============================================================================
import io
import json
from unittest import mock

import httpx
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings

from apps.chatbot.engine import circuito_modelo
from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import conductor_modelo as cmod
from apps.chatbot.engine import interruptor, llm_cliente, traza_turno
from apps.chatbot.models import ChatMessage
from tests.guiones import motor

CLAVE2 = "clave-secreta-de-prueba-2"
CADENA = dict(LLM_PROVEEDOR="nube", LLM_NUBE_URL_BASE="https://groq.invalid/v1", LLM_NUBE_CLAVE="clave-groq-prueba",
              LLM_NUBE_MODELOS="groq-a,groq-b", LLM_NUBE2_CLAVE=CLAVE2, LLM_NUBE2_MODELOS="flash-prueba",
              LLM_NUBE2_URL_BASE="https://gemini.invalid/v1beta/openai/", LLM_RESPALDO_LOCAL="1",
              LLM_PRESUPUESTO_TURNO_S=85)
BIEN = json.dumps({"actualizaciones": [], "accion": "responder", "campo": "",
                   "respuesta": "¡Hola! Cuéntame qué te gustaría arreglar o construir."})


def _http(codigo: int, texto: str = "") -> httpx.HTTPStatusError:
    peticion = httpx.Request("POST", "https://proveedor.invalid/v1")
    return httpx.HTTPStatusError("error", request=peticion,
                                 response=httpx.Response(codigo, request=peticion, text=texto))


def proveedor_de(modelo: str) -> str:
    if modelo == "local":
        return "local"
    return cmod.NUBE2 if modelo.startswith(cmod.PREFIJO_NUBE2) else "nube"


class Simulado:
    """Cliente por proveedor: {"nube": salida o excepción, "nube2": ..., "local": ...}."""

    def __init__(self, por_proveedor: dict, al_llamar=None):
        self.por_proveedor = por_proveedor
        self.vistos = []  # (proveedor, modelo, plazo)
        self.usuarios = {}
        self.al_llamar = al_llamar

    def __call__(self, sistema, usuario, modelo, plazo_s):
        proveedor = proveedor_de(modelo)
        self.vistos.append((proveedor, modelo, plazo_s))
        self.usuarios.setdefault(proveedor, []).append(usuario)
        if self.al_llamar:
            self.al_llamar(proveedor)
        valor = self.por_proveedor.get(proveedor, llm_cliente.PlazoVencido("simulado"))
        if isinstance(valor, list):
            valor = valor.pop(0) if len(valor) > 1 else valor[0]
        if isinstance(valor, BaseException):
            raise valor
        return valor

    def proveedores(self) -> list:
        return [p for p, _, _ in self.vistos]


@override_settings(**CADENA)
class CadenaTests(SimpleTestCase):
    def setUp(self):
        circuito_modelo.reiniciar()
        circuito_modelo._n3_actual.set(None)
        llm_cliente.fijar_sin_modelo(False)  # sin lo que dejó otro turno en este hilo
        self.addCleanup(traza_turno.iniciar)  # sin dejar motivos de respaldo a la prueba siguiente
        self.addCleanup(llm_cliente.fijar_sin_modelo, False)
        self.addCleanup(circuito_modelo.reiniciar)
        self.addCleanup(cmod.fijar_cliente, None)
        self.reloj = [1000.0]
        interruptor.fijar_reloj(lambda: self.reloj[0])
        self.addCleanup(interruptor.fijar_reloj, None)

    def _llamar(self, sim: Simulado, turno: bool = True):
        if cmod._cliente[0] is not sim:
            cmod.fijar_cliente(sim)  # (fijar_cliente cierra los interruptores)
        if turno:
            cmod.iniciar_turno()
        traza_turno.iniciar()
        return cmod.llamar(json.dumps({"MENSAJE": "hola"}))

    def test_orden_de_la_cadena(self):
        self.assertEqual([p for p, _ in cmod.cadena()], ["nube", cmod.NUBE2, "local"])
        self.assertEqual(cmod.cadena()[1][1], [cmod.PREFIJO_NUBE2 + "flash-prueba"])

    def test_groq_bien(self):
        sim = Simulado({"nube": BIEN})
        self.assertEqual(self._llamar(sim), (BIEN, None))
        self.assertEqual(sim.proveedores(), ["nube"])
        self.assertEqual(cmod.proveedor_que_respondio(), "nube")

    def test_groq_429_y_gemini_bien(self):
        sim = Simulado({"nube": _http(429, "Rate limit reached: tokens per minute"), cmod.NUBE2: BIEN})
        self.assertEqual(self._llamar(sim), (BIEN, None))
        self.assertEqual(sim.proveedores(), ["nube", "nube", cmod.NUBE2])  # rota sus 2 modelos
        self.assertEqual(interruptor.de("nube").estado(), interruptor.ABIERTO)
        self.reloj[0] += 61  # 429 por minuto: 60 s
        self.assertTrue(interruptor.de("nube").permite())

    def test_429_diario_abre_15_minutos(self):
        sim = Simulado({"nube": _http(429, "Quota exceeded: GenerateRequestsPerDayPerProjectPerModel"),
                        cmod.NUBE2: BIEN})
        self._llamar(sim)
        self.reloj[0] += 61
        self.assertFalse(interruptor.de("nube").permite())
        self.reloj[0] += 840
        self.assertTrue(interruptor.de("nube").permite())

    def test_groq_y_gemini_fallan_y_local_bien(self):
        sim = Simulado({"nube": _http(503, "overloaded"), cmod.NUBE2: llm_cliente.PlazoVencido("x"), "local": BIEN})
        self.assertEqual(self._llamar(sim), (BIEN, None))
        self.assertEqual(sim.proveedores(), ["nube", "nube", cmod.NUBE2, "local"])
        llamadas = traza_turno.llamadas_del_turno()
        self.assertEqual([(x["proveedor"], x["resultado"]) for x in llamadas],
                         [("nube", "http_503"), ("nube", "http_503"), (cmod.NUBE2, "timeout"), ("local", "ok")])
        self.assertEqual(llamadas[0]["modelo"], "groq-a")
        self.assertEqual(llamadas[2]["modelo"], "flash-prueba")

    def test_todos_fallan(self):
        sim = Simulado({})
        self.assertEqual(self._llamar(sim), (None, "timeout"))
        self.assertEqual(sim.proveedores(), ["nube", "nube", cmod.NUBE2, "local"])

    def test_local_ocupado_no_espera(self):
        sim = Simulado({"nube": _http(500), cmod.NUBE2: _http(500), "local": BIEN})
        self.assertTrue(cmod._candado_local.acquire(blocking=False))
        try:
            texto, motivo = self._llamar(sim)
        finally:
            cmod._candado_local.release()
        self.assertIsNone(texto)
        self.assertNotIn("local", sim.proveedores())

    def test_interruptor_abierto_y_cierre(self):
        sim = Simulado({"nube": llm_cliente.PlazoVencido("x"), cmod.NUBE2: BIEN})
        self._llamar(sim)
        self._llamar(sim)
        self.assertEqual(interruptor.de("nube").estado(), interruptor.ABIERTO)
        sim.vistos.clear()
        self._llamar(sim)
        self.assertEqual(sim.proveedores(), [cmod.NUBE2], "Groq abierto: se salta")
        self.reloj[0] += 181
        sim.por_proveedor["nube"] = BIEN
        sim.vistos.clear()
        self._llamar(sim)
        self.assertEqual(sim.proveedores(), ["nube"])  # la prueba responde: cerrado
        self.assertEqual(interruptor.de("nube").estado(), interruptor.CERRADO)

    def test_presupuesto_agotado_antes_del_local(self):
        def gastar(proveedor):
            if proveedor == cmod.NUBE2:
                cmod._turno.get()["inicio"] -= 78  # el turno ya lleva 78 s
        sim = Simulado({"nube": _http(500), cmod.NUBE2: llm_cliente.PlazoVencido("x"), "local": BIEN},
                       al_llamar=gastar)
        texto, motivo = self._llamar(sim)
        self.assertIsNone(texto)
        self.assertNotIn("local", sim.proveedores())
        resultados = [x["resultado"] for x in traza_turno.llamadas_del_turno()]
        self.assertIn("sin_presupuesto", resultados)

    def test_plazo_recortado_por_el_presupuesto(self):
        sim = Simulado({"nube": BIEN})
        cmod.fijar_cliente(sim)
        cmod.iniciar_turno()
        cmod._turno.get()["inicio"] -= 70  # quedan 15 s: plazo = 15 - 5 = 10
        cmod.llamar("{}")
        self.assertAlmostEqual(sim.vistos[0][2], 10, delta=0.5)

    @override_settings(LLM_PRESUPUESTO_TURNO_S=300)
    def test_presupuesto_maximo_85(self):
        self.assertEqual(cmod.presupuesto_turno(), 85)

    def test_respuesta_vacia_de_gemini(self):
        sim = Simulado({"nube": _http(500), cmod.NUBE2: "  ", "local": BIEN})
        self.assertEqual(self._llamar(sim), (BIEN, None))
        resultados = [(x["proveedor"], x["resultado"]) for x in traza_turno.llamadas_del_turno()]
        self.assertIn((cmod.NUBE2, "vacia"), resultados)

    def test_un_fallo_por_proveedor_por_turno(self):
        sim = Simulado({"nube": llm_cliente.PlazoVencido("x"), cmod.NUBE2: BIEN})
        cmod.fijar_cliente(sim)
        cmod.iniciar_turno()
        cmod.llamar("{}")
        cmod.llamar("{}", intentos=1)  # la corrección, en el mismo turno
        self.assertEqual(sim.proveedores(), ["nube", "nube", cmod.NUBE2, cmod.NUBE2])
        self.assertEqual(interruptor.de("nube")._seguidos, 1)

    @override_settings(LLM_NUBE2_CLAVE="")
    def test_gemini_apagado_sin_clave(self):
        self.assertEqual([p for p, _ in cmod.cadena()], ["nube", "local"])
        sim = Simulado({"nube": _http(500), "local": BIEN})
        self.assertEqual(self._llamar(sim), (BIEN, None))
        self.assertNotIn(cmod.NUBE2, sim.proveedores())

    @override_settings(LLM_NUBE2_MODELOS="", LLM_RESPALDO_LOCAL="0")
    def test_solo_groq_como_antes(self):
        self.assertEqual([p for p, _ in cmod.cadena()], ["nube"])

    @override_settings(LLM_PROVEEDOR="local")
    def test_proveedor_local_sin_nube(self):
        self.assertEqual(cmod.cadena(), [("local", ["local"])])


class EnmascaradoTests(SimpleTestCase):
    @override_settings(**CADENA)
    def test_identico_en_todos_los_proveedores(self):
        from apps.chatbot.engine import conductor_estado as ce
        circuito_modelo.reiniciar()
        circuito_modelo._n3_actual.set(None)
        llm_cliente.fijar_sin_modelo(False)
        self.addCleanup(traza_turno.iniciar)
        self.addCleanup(cmod.fijar_cliente, None)
        mensaje = "Soy Marcela Ríos, mi celular es 3104567890, correo marce@ejemplo.com, vivo en la calle 5 # 10-20"
        usuario = cmod.entrada(ce.nuevo(), mensaje, [{"rol": "cliente", "texto": "me llamo Marcela"}], [],
                               nombres=["Marcela Ríos"])
        sim = Simulado({})
        cmod.fijar_cliente(sim)
        cmod.iniciar_turno()
        cmod.llamar(usuario)
        self.assertEqual(set(sim.usuarios), {"nube", cmod.NUBE2, "local"})
        enviados = [u for lista in sim.usuarios.values() for u in lista]
        self.assertEqual(len(set(enviados)), 1, "todos reciben exactamente lo mismo")
        for dato in ("Marcela", "Ríos", "3104567890", "marce@ejemplo.com", "calle 5"):
            self.assertNotIn(dato, enviados[0])


def _respuesta(contenido, final="stop"):
    return {"choices": [{"message": {"content": contenido}, "finish_reason": final}]}


@override_settings(**CADENA)
class LlamarNube2Tests(SimpleTestCase):
    def test_json_por_prompt_y_esfuerzo(self):
        with mock.patch.object(llm_cliente, "_post_con_plazo", return_value=_respuesta("{}")) as post:
            llm_cliente.llamar_nube2("SISTEMA", "u", modelo="flash-prueba", plazo_s=5)
        url, cuerpo, plazo, encabezados = post.call_args.args
        self.assertEqual(url, "https://gemini.invalid/v1beta/openai/chat/completions")
        self.assertEqual(cuerpo["reasoning_effort"], "low")
        self.assertNotIn("response_format", cuerpo)
        self.assertNotIn("extra_body", cuerpo)  # nada de otros parámetros de razonamiento
        self.assertTrue(cuerpo["messages"][0]["content"].endswith(llm_cliente.INSTRUCCION_JSON))
        self.assertEqual(cuerpo["model"], "flash-prueba")

    @override_settings(LLM_NUBE2_JSON_MODO="response_format")
    def test_json_por_response_format(self):
        with mock.patch.object(llm_cliente, "_post_con_plazo", return_value=_respuesta("{}")) as post:
            llm_cliente.llamar_nube2("SISTEMA", "u", modelo="flash-prueba", plazo_s=5)
        cuerpo = post.call_args.args[1]
        self.assertEqual(cuerpo["response_format"], {"type": "json_object"})
        self.assertEqual(cuerpo["messages"][0]["content"], "SISTEMA")

    def test_parametro_rechazado_se_reintenta_sin_el(self):
        respuestas = [_http(400, '{"error": {"message": "Unknown name reasoning_effort"}}'), _respuesta("{}")]

        def post(url, cuerpo, plazo, encabezados):
            valor = respuestas.pop(0)
            if isinstance(valor, Exception):
                raise valor
            return valor
        with mock.patch.object(llm_cliente, "_post_con_plazo", side_effect=post) as falso:
            self.assertEqual(llm_cliente.llamar_nube2("S", "u", modelo="flash-prueba", plazo_s=5), "{}")
        self.assertNotIn("reasoning_effort", falso.call_args_list[1].args[1])
        self.assertEqual(llm_cliente.tomar_parametro_rechazado(), "reasoning_effort")

    def test_vacia_y_bloqueada(self):
        with mock.patch.object(llm_cliente, "_post_con_plazo", return_value=_respuesta(None, "stop")):
            with self.assertRaises(llm_cliente.RespuestaVacia):
                llm_cliente.llamar_nube2("S", "u", modelo="m", plazo_s=5)
        with mock.patch.object(llm_cliente, "_post_con_plazo", return_value=_respuesta("", "content_filter")):
            with self.assertRaises(llm_cliente.RespuestaBloqueada):
                llm_cliente.llamar_nube2("S", "u", modelo="m", plazo_s=5)
        with mock.patch.object(llm_cliente, "_post_con_plazo", return_value={"promptFeedback": {}}):
            with self.assertRaises(llm_cliente.RespuestaBloqueada):
                llm_cliente.llamar_nube2("S", "u", modelo="m", plazo_s=5)

    @override_settings(LLM_NUBE2_MODELOS=" a , b ,a")
    def test_configuracion(self):
        self.assertEqual(llm_cliente.nube2_modelos(), ["a", "b"])
        self.assertTrue(llm_cliente.nube2_activa())
        self.assertEqual(llm_cliente.nube2_plazo(), 15)
        self.assertEqual(llm_cliente.nube2_json_modo(), "prompt")


class ConversacionTests(TestCase):
    """El turno completo por el chat, con la cadena simulada."""

    def setUp(self):
        # Sin dejar estado del turno (sin modelo, motivos) a la prueba siguiente.
        self.addCleanup(llm_cliente.fijar_sin_modelo, False)
        self.addCleanup(traza_turno.iniciar)
        self.addCleanup(circuito_modelo.reiniciar)

    def test_todos_fallan_responde_por_reglas(self):
        sim = Simulado({})
        with motor.entorno("ninguno") as modelo, override_settings(**{**CADENA, "LLM_PROVEEDOR": "ninguno"},
                                                                     LLM_MODO="conductor"):
            cmod.fijar_cliente(sim)
            self.addCleanup(cmod.fijar_cliente, None)
            c = motor.Cliente(self, modelo)
            t = c.di("quiero pintar la fachada de mi casa")
        self.assertNotEqual(t["reply"], cfg.RED_MODELO_CAIDO)
        self.assertNotIn("de nuevo", t["reply"].lower())
        self.assertTrue(t["motivo_detallado"].startswith("respaldo_por_timeout"), t["motivo_detallado"])
        m = ChatMessage.objects.filter(session__session_id=c.session_id, role="assistant").last()
        self.assertEqual([x["proveedor"] for x in m.llamadas_modelo], ["nube", "nube", cmod.NUBE2, "local"])
        self.assertEqual(m.origen, ChatMessage.Origen.RESPALDO)

    def test_json_invalido_de_gemini_cuenta_como_fallo(self):
        sim = Simulado({"nube": _http(429, "tokens per minute"), cmod.NUBE2: "esto no es json", "local": BIEN})
        with motor.entorno("ninguno") as modelo, override_settings(**{**CADENA, "LLM_PROVEEDOR": "ninguno"},
                                                                     LLM_MODO="conductor"):
            cmod.fijar_cliente(sim)
            self.addCleanup(cmod.fijar_cliente, None)
            c = motor.Cliente(self, modelo)
            t = c.di("hola")
            # Gemini respondió dos veces sin JSON (intento y corrección): un fallo.
            self.assertEqual(sim.proveedores().count(cmod.NUBE2), 2)
            self.assertEqual(interruptor.de(cmod.NUBE2)._seguidos, 1)
        self.assertNotIn("de nuevo", t["reply"].lower())
        m = ChatMessage.objects.filter(session__session_id=c.session_id, role="assistant").last()
        self.assertIn({"proveedor": cmod.NUBE2, "resultado": "json_invalido"},
                      [{"proveedor": x["proveedor"], "resultado": x["resultado"]} for x in m.llamadas_modelo])

    def test_groq_429_y_gemini_responde_el_turno(self):
        sim = Simulado({"nube": _http(429, "tokens per minute"), cmod.NUBE2: BIEN})
        with motor.entorno("ninguno") as modelo, override_settings(**{**CADENA, "LLM_PROVEEDOR": "ninguno"},
                                                                     LLM_MODO="conductor"):
            cmod.fijar_cliente(sim)
            self.addCleanup(cmod.fijar_cliente, None)
            c = motor.Cliente(self, modelo)
            t = c.di("hola")
        self.assertIn("Cuéntame qué te gustaría", t["reply"])
        m = ChatMessage.objects.filter(session__session_id=c.session_id, role="assistant").last()
        ok = [x for x in m.llamadas_modelo if x["resultado"] == "ok"]
        self.assertEqual((ok[0]["proveedor"], ok[0]["modelo"]), (cmod.NUBE2, "flash-prueba"))
        self.assertEqual([x["resultado"] for x in m.llamadas_modelo if x["proveedor"] == "nube"],
                         ["http_429", "http_429"])


class ProbarProveedoresTests(SimpleTestCase):
    @override_settings(LLM_PROVEEDOR="ninguno")
    def test_se_niega_sin_proveedores(self):
        with self.assertRaises(CommandError):
            call_command("probar_proveedores")

    @override_settings(**CADENA)
    def test_prueba_cada_proveedor_sin_mostrar_claves(self):
        salida = io.StringIO()
        with mock.patch.object(llm_cliente, "llamar_nube", return_value=BIEN), \
                mock.patch.object(llm_cliente, "llamar_nube2", side_effect=llm_cliente.PlazoVencido("x")), \
                mock.patch.object(llm_cliente, "llamar_local", return_value="no json"):
            call_command("probar_proveedores", stdout=salida)
        texto = salida.getvalue()
        self.assertNotIn(CLAVE2, texto)
        self.assertNotIn("clave-groq-prueba", texto)
        filas = [f for f in texto.splitlines()  # las de la tabla (el detalle de fallos va con sangría)
                 if f[:1].strip() and f.split()[0] in ("nube", cmod.NUBE2, "local")]
        self.assertEqual(len(filas), 8)  # 2 de Groq, 1 de Gemini y el local, x 2 pruebas
        self.assertTrue(any("groq-a" in f and "conductor" in f and " si " in f for f in filas))
        self.assertTrue(any(f.startswith(cmod.NUBE2) and "timeout" in f for f in filas))
        self.assertTrue(any(f.startswith("local") and "conductor" in f and " no " in f for f in filas))
