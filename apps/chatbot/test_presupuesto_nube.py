"""Presupuesto de la nube por modelo, prompt amigable con la caché, registro
de tokens, versiones de las instrucciones y la estimación de evaluar_modelo.

Todo con el cliente SIMULADO (o la red bloqueada): ninguna prueba llama a la
nube ni a un modelo local."""

import contextlib
import json
import re
from unittest.mock import patch

import httpx
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from apps.chatbot.engine import entendimiento_modelo as em
from apps.chatbot.engine import llm_cliente, presupuesto_nube as pn, traza_turno
from apps.chatbot.models import ChatMessage, ConsumoNubeDia
from apps.chatbot.test_entendimiento_modelo import NUBE, J, Simulado, _ConNube, _sin_red

TRES = dict(LLM_NUBE_MODELOS="modelo-a, modelo-b,modelo-c")
LLAMAR_NUBE = llm_cliente.llamar_nube  # la real (las pruebas de _ConNube la bloquean)


def _uso(entrada=2000, salida=100, cache=0):
    return pn.Uso(entrada=entrada, salida=salida, cache=cache)


def _estado(paso="nombre", historial=(), faq=(), catalogo=("Pintura de paredes", "Pisos en cerámica")):
    return {"paso": paso, "pregunta_pendiente": "¿Cuál es tu nombre completo?", "dato_esperado": "nombre",
            "acciones_permitidas": ["aclarar", "responder_y_retomar"], "datos_recogidos": {},
            "trabajo_actual": [], "historial": list(historial), "faq": list(faq),
            "servicios_catalogo": list(catalogo)}


class _Base(_ConNube):
    ajustes = {**NUBE, "LLM_NUBE_TPM_MAX": 10 ** 9, "LLM_NUBE_TPD_MAX": 10 ** 9}

    def setUp(self):
        super().setUp()
        pn.reiniciar()
        self.addCleanup(pn.fijar_reloj, None)


# ---------------------------------------------------------------------------
# PARTE 1. Prompt: parte estática idéntica y registro de tokens
# ---------------------------------------------------------------------------
class PromptEstaticoTests(_Base, SimpleTestCase):

    def test_parte_estatica_identica_entre_llamadas_distintas(self):
        cliente = self.simulado(defecto=J("saludo", "responder_y_retomar", "¡Hola!"))
        em.entender("hola buenas", _estado("nombre"), capa={})
        em.entender("y cuanto vale eso? mi correo es ana@correo.com",
                    _estado("plazo", historial=[{"cliente": "x", "asistente": "y"}], faq=["Respuesta aprobada."]),
                    capa={})
        (sistema_1, usuario_1), (sistema_2, usuario_2) = cliente.recibido
        self.assertEqual(sistema_1.encode("utf-8"), sistema_2.encode("utf-8"), "byte a byte")
        self.assertEqual(sistema_1, em.instrucciones())
        self.assertNotEqual(usuario_1, usuario_2)
        # Lo dinámico va en el mensaje, nunca en la parte estática.
        self.assertNotIn("Paso plazo", sistema_1.split("Ejemplos:")[0])
        self.assertNotIn("ana@", sistema_1 + usuario_2)
        self.assertIn("[CORREO]", usuario_2)

    def test_sin_fechas_identificadores_ni_contadores_en_la_parte_estatica(self):
        for version in ("completa", "corta"):
            texto = em.instrucciones(version)
            with self.subTest(version=version):
                self.assertIsNone(re.search(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}/\d{1,2}/\d{2,4}\b", texto))
                self.assertIsNone(re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-", texto))
                self.assertNotIn("{", texto.replace('{"intencion"', ""), "plantillas sin rellenar")

    def test_mensaje_de_lo_estable_a_lo_cambiante(self):
        mensaje = em.armar_mensaje(_estado("area", historial=[{"cliente": "a", "asistente": "b"}]), "hola")
        claves = list(json.loads(mensaje))
        self.assertEqual(claves[0], "servicios_catalogo")
        self.assertEqual(claves[-1], "mensaje_cliente")
        self.assertLess(claves.index("faq"), claves.index("paso"))
        self.assertLess(claves.index("paso"), claves.index("historial"))
        # Dos turnos distintos con el mismo catálogo comparten el comienzo.
        otro = em.armar_mensaje(_estado("plazo"), "otra cosa")
        comun = len(_prefijo_comun(mensaje, otro))
        self.assertGreater(comun, len('{"servicios_catalogo":["Pintura de paredes","Pisos en cerámica"]'))


def _prefijo_comun(a: str, b: str) -> str:
    n = 0
    while n < min(len(a), len(b)) and a[n] == b[n]:
        n += 1
    return a[:n]


class RegistroDeTokensTests(_Base, SimpleTestCase):

    def test_uso_del_proveedor_con_cache(self):
        self.simulado(em.RespuestaNube(J("saludo", "responder_y_retomar", "¡Hola!"), _uso(2000, 90, 900)))
        traza = traza_turno.iniciar()
        capa = {}
        with self.assertLogs("apps.chatbot.engine.presupuesto_nube", "INFO") as registro:
            ent = em.entender("hola", _estado(), capa=capa)
        traza_turno.terminar(traza)
        consumo = traza_turno.consumo_del_turno()
        self.assertEqual((ent.tokens_entrada, ent.tokens_salida, ent.tokens_cache, ent.tokens), (2000, 90, 900, 1190))
        self.assertEqual(ent.modelo, "modelo-simulado")
        self.assertEqual(consumo, {"entrada": 2000, "salida": 90, "cache": 900, "contados": 1190, "llamadas": 1,
                                   "modelo": "modelo-simulado", "estimado": False})
        self.assertEqual(capa["n3"]["tokens"], 1190)
        linea = " ".join(registro.output)
        for parte in ("tokens_entrada=2000", "tokens_salida=90", "tokens_cache=900", "tokens_contados=1190"):
            self.assertIn(parte, linea)

    def test_sin_uso_del_proveedor_se_estima(self):
        self.simulado(J())
        traza = traza_turno.iniciar()
        ent = em.entender("hola", _estado(), capa={})
        traza_turno.terminar(traza)
        consumo = traza_turno.consumo_del_turno()
        self.assertTrue(consumo["estimado"])
        self.assertEqual(consumo["cache"], 0)
        self.assertGreater(ent.tokens, 0)

    def test_varias_llamadas_del_turno_se_suman(self):
        self.simulado(em.RespuestaNube("no es json", _uso(1000, 20, 0)),
                      em.RespuestaNube(J(), _uso(1000, 50, 800)))
        traza = traza_turno.iniciar()
        ent = em.entender("hola", _estado(), capa={})
        traza_turno.terminar(traza)
        consumo = traza_turno.consumo_del_turno()
        self.assertEqual((consumo["llamadas"], consumo["contados"]), (2, 1020 + 250))
        self.assertEqual(ent.tokens, 1270)

    def test_llamar_nube_lee_usage_y_cached_tokens(self):
        datos = {"choices": [{"message": {"content": "ok"}}],
                 "usage": {"prompt_tokens": 1800, "completion_tokens": 60,
                           "prompt_tokens_details": {"cached_tokens": 1024}}}
        with patch.object(llm_cliente, "_post_con_plazo", return_value=datos):
            texto = LLAMAR_NUBE("s", "u", url_base="https://nube.invalid", clave="c", modelo="m")
        self.assertEqual(texto, "ok")
        uso = llm_cliente.tomar_ultimo_uso()
        self.assertEqual((uso.entrada, uso.salida, uso.cache, uso.contados), (1800, 60, 1024, 836))
        self.assertIsNone(llm_cliente.tomar_ultimo_uso(), "se entrega una sola vez")

    def test_limite_diario_se_reconoce_en_el_429(self):
        def error(cuerpo, encabezados=None):
            peticion = httpx.Request("POST", "https://nube.invalid")
            return httpx.HTTPStatusError("429", request=peticion, response=httpx.Response(
                429, text=cuerpo, headers=encabezados or {}, request=peticion))
        diario = error('{"error": {"message": "Rate limit reached for model `x` on tokens per day (TPD): '
                       'Limit 200000, Used 199000"}}')
        minuto = error('{"error": {"message": "Rate limit reached on tokens per minute (TPM)"}}',
                       {"retry-after": "7"})
        self.assertTrue(llm_cliente.es_limite_diario(diario))
        self.assertFalse(llm_cliente.es_limite_diario(minuto))
        self.assertEqual(llm_cliente.espera_sugerida(minuto), 7.0)


class TokensEnElMensajeTests(_Base, TestCase):

    def test_chatmessage_guarda_tokens_contados(self):
        self.simulado(em.RespuestaNube(J("describir_trabajo", "aceptar_y_avanzar", "Entendido.",
                                         trabajo="arreglar las canaletas"), _uso(1900, 80, 1000)))
        r = self.client.post(reverse("chat_api"), content_type="application/json",
                             data=json.dumps({"message": "tengo las canaletas tapadas y se rebosan con la lluvia"}))
        self.assertEqual(r.status_code, 200)
        m = ChatMessage.objects.filter(role="assistant").latest("id")
        self.assertEqual((m.modelo_nube, m.tokens_entrada, m.tokens_salida, m.tokens_cache, m.tokens_contados),
                         ("modelo-simulado", 1900, 80, 1000, 980))
        dia = ConsumoNubeDia.objects.get(modelo="modelo-simulado")
        self.assertEqual((dia.llamadas, dia.tokens_contados, dia.tokens_cache), (1, 980, 1000))

    def test_sin_nube_los_tokens_quedan_nulos(self):
        self.simulado(RuntimeError("caído"))
        self.client.post(reverse("chat_api"), content_type="application/json",
                         data=json.dumps({"message": "tengo las canaletas tapadas y se rebosan con la lluvia"}))
        m = ChatMessage.objects.filter(role="assistant").latest("id")
        self.assertEqual((m.modelo_nube, m.tokens_contados), ("", None))


# ---------------------------------------------------------------------------
# PARTE 2. Cupos por modelo, por día (persistentes), rotación y agotamiento
# ---------------------------------------------------------------------------
class ConfiguracionTests(SimpleTestCase):

    @override_settings(LLM_NUBE_MODELOS="", LLM_NUBE_MODELO="principal", LLM_NUBE_MODELO_RESPALDO="respaldo")
    def test_compatible_con_modelo_y_respaldo(self):
        self.assertEqual(pn.modelos(), ["principal", "respaldo"])

    @override_settings(LLM_NUBE_MODELOS=" a ,b,, a ,c", LLM_NUBE_MODELO="x")
    def test_lista_ordenada_sin_repetidos(self):
        self.assertEqual(pn.modelos(), ["a", "b", "c"])

    @override_settings(LLM_NUBE_TPM_MAX=6500, LLM_NUBE_TPD_MAX=180000, LLM_NUBE_RPM_MAX=25, LLM_NUBE_RPD_MAX=950,
                       LLM_NUBE_LIMITES_POR_MODELO='{"b": {"tpd": 90000, "rpm": 10}}')
    def test_cupos_generales_y_por_modelo(self):
        self.assertEqual(pn.limites("a"), pn.Limites(tpm=6500, tpd=180000, rpm=25, rpd=950))
        self.assertEqual(pn.limites("b"), pn.Limites(tpm=6500, tpd=90000, rpm=10, rpd=950))

    def test_valores_por_defecto_prudentes(self):
        from django.conf import settings
        base = (settings.BASE_DIR / "config" / "settings" / "base.py").read_text(encoding="utf-8")
        self.assertIn("os.getenv('LLM_NUBE_TPM_MAX', 6500)", base)
        self.assertIn("os.getenv('LLM_NUBE_TPD_MAX', 180000)", base)

    @override_settings(LLM_NUBE_LIMITES_POR_MODELO="{no es json")
    def test_json_malo_usa_los_generales(self):
        self.assertEqual(pn.limites("a").tpd, pn.limites("z").tpd)


@override_settings(**{**NUBE, **TRES, "LLM_NUBE_TPM_MAX": 5000, "LLM_NUBE_TPD_MAX": 10 ** 9})
class CupoPorMinutoTests(SimpleTestCase):

    def setUp(self):
        self.reloj = [0.0]
        pn.fijar_reloj(lambda: self.reloj[0])
        self.addCleanup(pn.fijar_reloj, None)

    def test_cada_modelo_tiene_su_cupo_por_minuto(self):
        reserva, _ = pn.reservar("modelo-a", 4000)
        self.assertIsNotNone(reserva)
        self.assertEqual(pn.reservar("modelo-a", 1000), (None, "tokens_por_minuto"), "90 % de 5000")
        self.assertIsNotNone(pn.reservar("modelo-b", 4000)[0], "otro modelo, otro cupo")
        self.reloj[0] = 60.0
        self.assertIsNotNone(pn.reservar("modelo-a", 4000)[0], "pasado el minuto se libera")

    def test_la_reserva_se_cambia_por_lo_contado(self):
        reserva, _ = pn.reservar("modelo-a", 4000)
        pn.registrar(reserva, _uso(2000, 100, 1500))  # contados: 600
        self.assertEqual(pn.en_uso_minuto("modelo-a"), 600)
        self.assertIsNotNone(pn.reservar("modelo-a", 3500)[0])

    @override_settings(LLM_NUBE_RPM_MAX=2)
    def test_llamadas_por_minuto_por_modelo(self):
        self.assertIsNotNone(pn.reservar("modelo-a", 1)[0])
        self.assertIsNotNone(pn.reservar("modelo-a", 1)[0])
        self.assertEqual(pn.reservar("modelo-a", 1), (None, "llamadas_por_minuto"))
        self.assertIsNotNone(pn.reservar("modelo-b", 1)[0])

    def test_la_estimacion_usa_la_cache_vista(self):
        self.assertEqual(pn.estimar_contados("modelo-a", 2000, 100), 2100)
        reserva, _ = pn.reservar("modelo-a", 2100)
        pn.registrar(reserva, _uso(2000, 100, 1000))
        self.assertEqual(pn.estimar_contados("modelo-a", 2000, 100), 1100)


@override_settings(**{**NUBE, **TRES, "LLM_NUBE_TPM_MAX": 10 ** 9, "LLM_NUBE_TPD_MAX": 5000})
class CupoDiarioTests(TestCase):

    def setUp(self):
        pn.reiniciar()

    def test_cupo_diario_persiste_al_reiniciar(self):
        reserva, _ = pn.reservar("modelo-a", 4000)
        pn.registrar(reserva, _uso(4800, 100, 900))  # contados: 4000
        pn.reiniciar()  # como si se reiniciara el servidor: la memoria se borra
        self.assertEqual(pn.consumo_dia("modelo-a")["tokens_contados"], 4000)
        self.assertEqual(pn.reservar("modelo-a", 1500), (None, "tokens_por_dia"))
        self.assertIsNotNone(pn.reservar("modelo-b", 1500)[0], "el cupo diario es por modelo")
        fila = ConsumoNubeDia.objects.get(modelo="modelo-a", fecha=pn.hoy())
        self.assertEqual((fila.llamadas, fila.tokens_entrada, fila.tokens_salida, fila.tokens_cache),
                         (1, 4800, 100, 900))

    @override_settings(LLM_NUBE_RPD_MAX=2)
    def test_llamadas_por_dia(self):
        for _ in range(2):
            reserva, _ = pn.reservar("modelo-a", 10)
            pn.registrar(reserva, _uso(5, 5, 0))
        self.assertEqual(pn.reservar("modelo-a", 10), (None, "llamadas_por_dia"))

    def test_otro_dia_otro_cupo(self):
        reserva, _ = pn.reservar("modelo-a", 4000)
        pn.registrar(reserva, _uso(5000, 0, 0))
        self.assertEqual(pn.reservar("modelo-a", 10)[1], "tokens_por_dia")
        import datetime
        manana = pn.hoy() + datetime.timedelta(days=1)
        with patch.object(pn, "hoy", return_value=manana):
            self.assertIsNotNone(pn.reservar("modelo-a", 10)[0])

    def test_aviso_al_80_por_ciento_una_vez(self):
        reserva, _ = pn.reservar("modelo-a", 100)
        with self.assertLogs("apps.chatbot.engine.presupuesto_nube", "WARNING") as registro:
            pn.registrar(reserva, _uso(4100, 0, 0))  # 82 %
            pn.reiniciar()
            reserva, _ = pn.reservar("modelo-a", 10)
            pn.registrar(reserva, _uso(10, 0, 0))
            pn.registrar(pn.Reserva("modelo-b", 1), _uso(10, 0, 0))  # otro modelo: sin aviso
        avisos = [linea for linea in registro.output if "cupo_diario=" in linea]
        self.assertEqual(len(avisos), 1, registro.output)
        self.assertIn("modelo=modelo-a cupo_diario=82%", avisos[0])
        self.assertTrue(ConsumoNubeDia.objects.get(modelo="modelo-a").aviso_80)

    def test_limite_diario_del_proveedor_agota_el_modelo_hasta_manana(self):
        pn.marcar_limite("modelo-a", diario=True)
        pn.reiniciar()
        self.assertEqual(pn.reservar("modelo-a", 1), (None, "agotado_hoy"))
        self.assertFalse(pn.todos_agotados_hoy())
        pn.marcar_limite("modelo-b", diario=True)
        pn.marcar_limite("modelo-c", diario=True)
        self.assertTrue(pn.todos_agotados_hoy())


class RotacionTests(_Base, TestCase):
    ajustes = {**_Base.ajustes, **TRES}

    def test_sin_cupo_diario_salta_al_siguiente(self):
        ConsumoNubeDia.objects.create(fecha=pn.hoy(), modelo="modelo-a", tokens_contados=10 ** 9)
        cliente = self.simulado(J("saludo", "responder_y_retomar", "¡Hola!"))
        ent = em.entender("hola", _estado(), capa={})
        self.assertEqual(cliente.modelos, ["modelo-b"])
        self.assertEqual((ent.origen, ent.modelo), (traza_turno.LLM_NUBE, "modelo-b"))

    def test_limite_por_minuto_reintento_corto_y_siguiente(self):
        cliente = self.simulado(em.LimiteExcedido(), em.LimiteExcedido(), J("saludo", "responder_y_retomar", "¡Hola!"))
        ent = em.entender("hola", _estado(), capa={})
        self.assertEqual(cliente.modelos, ["modelo-a", "modelo-a", "modelo-b"])
        self.assertEqual(len(self.esperas), 1)
        self.assertEqual(ent.modelo, "modelo-b")
        # modelo-a descansa: el turno siguiente empieza por modelo-b.
        cliente = self.simulado(J())
        em.entender("hola", _estado(), capa={})
        self.assertEqual(cliente.modelos, ["modelo-b"])

    def test_limite_diario_no_reintenta_y_agota_el_modelo(self):
        cliente = self.simulado(em.LimiteExcedido(diario=True), J("saludo", "responder_y_retomar", "¡Hola!"))
        ent = em.entender("hola", _estado(), capa={})
        self.assertEqual(cliente.modelos, ["modelo-a", "modelo-b"])
        self.assertEqual(self.esperas, [], "sin reintento corto")
        self.assertEqual(ent.modelo, "modelo-b")
        self.assertTrue(ConsumoNubeDia.objects.get(modelo="modelo-a", fecha=pn.hoy()).agotado)
        pn.reiniciar()  # reinicio del servidor: sigue agotado
        cliente = self.simulado(J())
        em.entender("hola", _estado(), capa={})
        self.assertEqual(cliente.modelos, ["modelo-b"])

    def test_todos_agotados_va_al_respaldo_sin_error(self):
        for modelo in ("modelo-a", "modelo-b", "modelo-c"):
            ConsumoNubeDia.objects.create(fecha=pn.hoy(), modelo=modelo, agotado=True)
        cliente = self.simulado(J())
        self.assertIsNone(em.entender("hola", _estado(), capa={}))
        self.assertEqual(cliente.recibido, [])
        r = self.client.post(reverse("chat_api"), content_type="application/json",
                             data=json.dumps({"message": "tengo las canaletas tapadas y se rebosan con la lluvia"}))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["reply"])
        m = ChatMessage.objects.filter(role="assistant").latest("id")
        # 4d: sin cupo en ningún modelo = modelo no disponible -> respaldo (cupo).
        # G27 (B8): el motivo dice también proveedor y fase.
        self.assertEqual((m.origen, m.motivo_descarte, m.tokens_contados),
                         ("respaldo", "cupo:nube:entendimiento", None))

    def test_todos_con_limite_excedido_pausan_la_nube(self):
        cliente = self.simulado(*[em.LimiteExcedido(diario=True)] * 3)
        self.assertIsNone(em.entender("hola", _estado(), capa={}))
        self.assertEqual(cliente.modelos, ["modelo-a", "modelo-b", "modelo-c"])
        self.assertTrue(llm_cliente.nube_en_pausa())
        self.assertTrue(pn.todos_agotados_hoy())

    def test_las_otras_tareas_de_la_nube_tambien_rotan(self):
        ConsumoNubeDia.objects.create(fecha=pn.hoy(), modelo="modelo-a", agotado=True)
        with patch.object(llm_cliente, "llamar_nube", return_value='{"x": 1}') as nube, \
                patch.object(llm_cliente, "llamar_local", side_effect=_sin_red):
            r = llm_cliente.completar("s", "u", tarea="prueba", sistema_nube="FIJO", mensaje_nube="hola",
                                      esquema={})
        self.assertEqual(r.origen, traza_turno.LLM_NUBE)
        self.assertEqual(nube.call_args.kwargs["modelo"], "modelo-b")
        self.assertEqual(ConsumoNubeDia.objects.get(modelo="modelo-b").llamadas, 1)


# ---------------------------------------------------------------------------
# PARTE 3. Instrucciones completa y corta
# ---------------------------------------------------------------------------
def _ejemplos(texto: str) -> list:
    return [linea for linea in texto.splitlines() if linea.startswith("{\"intencion\"") and "..." not in linea]


class VersionesInstruccionesTests(_Base, SimpleTestCase):

    def test_completa_por_defecto(self):
        self.assertEqual(em.version_instrucciones(), "completa")
        self.assertEqual(em.instrucciones(), em.instrucciones("completa"))
        self.assertEqual(len(_ejemplos(em.instrucciones())), 6)

    def test_corta_tres_ejemplos_y_menos_de_600_tokens(self):
        corta = em.instrucciones("corta")
        ejemplos = _ejemplos(corta)
        self.assertEqual(len(ejemplos), 3)
        for ejemplo in ejemplos:
            self.assertIsNotNone(em.validar_salida(ejemplo), ejemplo)
        # Conservador: 3 caracteres por token (el estimador del código usa 3,5).
        self.assertLess(len(corta) / 3.0, 600)
        self.assertLess(em.estimar_tokens(corta), 600)
        for prohibido in ("http", "clave", "$", "pesos"):
            self.assertNotIn(prohibido, corta.lower())

    @override_settings(ENTENDIMIENTO_INSTRUCCIONES="corta")
    def test_la_variable_elige_la_corta(self):
        cliente = self.simulado(J())
        em.entender("hola", _estado(), capa={})
        self.assertEqual(cliente.recibido[0][0], em.instrucciones("corta"))

    @override_settings(ENTENDIMIENTO_INSTRUCCIONES="otra-cosa")
    def test_valor_desconocido_usa_la_completa(self):
        self.assertEqual(em.version_instrucciones(), "completa")


# ---------------------------------------------------------------------------
# PARTE 4. evaluar_modelo.py --estimar sin llamadas
# ---------------------------------------------------------------------------
@override_settings(**{**NUBE, "LLM_NUBE_TPD_MAX": 180000, "LLM_NUBE_RPD_MAX": 950})
class EstimarTests(TestCase):

    def test_estimar_no_llama_a_ningun_modelo(self):
        from scripts import evaluar_modelo as ev

        cliente = Simulado(J())
        em.fijar_cliente(cliente)
        self.addCleanup(em.fijar_cliente, None)
        with contextlib.ExitStack() as pila:
            for objeto, nombre in ((llm_cliente, "_post_con_plazo"), (llm_cliente, "llamar_nube"),
                                   (llm_cliente, "llamar_local")):
                pila.enter_context(patch.object(objeto, nombre, side_effect=_sin_red))
            filas, tabla, texto = ev.estimar(("frases", "matriz"), limite=4)
        self.assertEqual(cliente.recibido, [])
        self.assertFalse(ConsumoNubeDia.objects.exists())
        por_fuente = {f["fuente"]: f for f in tabla}
        self.assertEqual(set(por_fuente), {"frases", "matriz", "TOTAL"})
        frases = por_fuente["frases"]
        self.assertEqual(frases["turnos"], 4)
        self.assertGreater(frases["llamadas"], 0)
        self.assertGreater(frases["prompt_medio"], 500)
        self.assertLess(frases["tokens_con_cache"], frases["tokens_sin_cache"])
        esperado = sum(int(f["prompt_estimado"]) + ev.SALIDA_TOKENS for f in filas
                       if f["fuente"] == "frases_N1" and f["necesita_modelo"] == "sí")
        self.assertEqual(frases["tokens_sin_cache"], esperado)
        self.assertGreater(frases["llamadas_dia_con"], frases["llamadas_dia_sin"])
        self.assertAlmostEqual(frases["dias_3_sin"] * 3, frases["dias_1_sin"])
        total = por_fuente["TOTAL"]
        self.assertEqual(total["llamadas"], frases["llamadas"] + por_fuente["matriz"]["llamadas"])
        for parte in ("días 1 modelo", "días 3 modelos", "tokens con caché", "llamadas/día/modelo"):
            self.assertIn(parte, texto)

    def test_se_detiene_limpio_si_se_agota_el_dia(self):
        from scripts import evaluar_modelo as ev

        control = ev.Control(vigilar_cupo=True)
        with patch.object(pn, "todos_agotados_hoy", return_value=True), \
                override_settings(LLM_PROVEEDOR="ninguno", ENTENDIMIENTO_CON_MODELO=False):
            control.despues_del_turno(llamadas=1)
            self.assertTrue(control.detener.is_set())
            filas = ev.evaluar_frases(limite=5, control=control)
        self.assertEqual(filas, [], "detenida: no procesa más")
        self.assertIn("sin cupo diario", control.motivo)
