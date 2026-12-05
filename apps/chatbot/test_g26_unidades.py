# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_g26_unidades.py
# -----------------------------------------------------------------------------
# Pruebas de unidad del G26 (dic-2026): detalles de la obra (3a), la regla
# «limpio» (3b), siguiente_pregunta (1a), invariantes (2), estimado (3c), la
# rotación de modelos de la nube ante 400 json_validate_failed / 429 / 5xx
# (4b), el validador calibrado (4a), el check y el arranque (4c, 4d, 4e).
# Ninguna prueba llama a la red: el modelo es siempre un falso.
# Correr: python manage.py test apps.chatbot.test_g26_unidades --parallel 1
# =============================================================================
import json

import httpx
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings

from apps.chatbot.engine import (
    circuito_modelo, decision_modelo, detalles_obra, entendimiento_modelo as em, llm_cliente, presupuesto_nube,
    siguiente_pregunta as sp,
)

NUBE = dict(LLM_PROVEEDOR="nube", LLM_NUBE_URL_BASE="http://simulado.invalid", LLM_NUBE_CLAVE="simulada",
            LLM_NUBE_MODELO="", LLM_NUBE_MODELO_RESPALDO="", LLM_NUBE_MODELOS="modelo-a,modelo-b,modelo-c",
            ENTENDIMIENTO_CON_MODELO=True, LLM_NUBE_RPM_MAX=1000, LLM_NUBE_TPM_MAX=10 ** 9,
            LLM_NUBE_TPD_MAX=10 ** 9, LLM_NUBE_RPD_MAX=10 ** 9, ENTENDIMIENTO_PLAZO_S=4,
            ENTENDIMIENTO_ESPERA_LIMITE_S=0, LLM_NUBE_AJUSTES_POR_MODELO="")
JSON_OK = json.dumps({"intencion": "afirmar", "accion": "aceptar_y_avanzar", "respuesta": "Listo.",
                      "trabajo": None, "campo_corregido": None, "campos_desconocidos": []})


def error_http(codigo: int, code: str = "") -> httpx.HTTPStatusError:
    req = httpx.Request("POST", "http://simulado.invalid/chat/completions")
    cuerpo = {"error": {"code": code, "message": "texto del proveedor", "failed_generation": ""}}
    return httpx.HTTPStatusError(str(codigo), request=req, response=httpx.Response(codigo, request=req, json=cuerpo))


class Guion:
    """Cliente de nube falso: por modelo, una lista de salidas o errores."""

    def __init__(self, por_modelo: dict):
        self.por_modelo = {m: list(v) for m, v in por_modelo.items()}
        self.llamados = []

    def llamar(self, sistema, usuario, *, modelo, plazo_s, max_tokens):
        self.llamados.append((modelo, max_tokens))
        cola = self.por_modelo.get(modelo) or [JSON_OK]
        salida = cola.pop(0) if len(cola) > 1 else cola[0]
        if isinstance(salida, Exception):
            raise salida
        return salida


class DetallesObraTests(SimpleTestCase):
    def test_extrae_inmueble_pisos_y_estimado(self):
        d = detalles_obra.extraer("Tengo una casa de dos pisos, quiero pintarla, dame un estimado")
        self.assertEqual((d["inmueble"], d["pisos"], d["pide_estimado"]), ("casa", 2, True))

    def test_dos_pisos_no_es_el_servicio_de_pisos(self):
        self.assertNotIn("pisos", detalles_obra.extraer("quiero cambiar los pisos de la casa"))

    def test_toda_la_casa_y_todas_esas(self):
        self.assertTrue(detalles_obra.extraer("Toda la casa")["toda"])
        self.assertTrue(detalles_obra.es_todas("Todas esas"))
        self.assertTrue(detalles_obra.es_todas("todas"))
        self.assertFalse(detalles_obra.es_todas("todas las paredes del cuarto"))

    def test_m2_y_espacio(self):
        d = detalles_obra.extraer("apartamento de 60 m2")
        self.assertEqual((d["inmueble"], d["m2"]), ("apartamento", 60.0))
        self.assertEqual(detalles_obra.extraer("solo el baño")["espacio"], "bano")

    def test_solo_detalles(self):
        self.assertTrue(detalles_obra.solo_detalles("la casa es de dos pisos"))
        self.assertTrue(detalles_obra.solo_detalles("Toda la casa"))
        self.assertFalse(detalles_obra.solo_detalles("quiero pintar la casa de dos pisos"))

    def test_acuse_con_valores_normalizados(self):
        self.assertEqual(detalles_obra.acuse(detalles_obra.extraer("mi CASITA de 2 pisos")), "Anoto: casa, 2 pisos.")


class LimpioTests(SimpleTestCase):
    def test_limpio_solo_si_todo_el_mensaje_se_consume(self):
        turno = decision_modelo.Turno("Tengo mi casa de dos pisos, quiero cambiarle la pintura", [], {}, None)
        self.assertTrue(decision_modelo._trabajo_limpio(turno, "inicio"))
        turno = decision_modelo.Turno("quiero pintar la casa con mi suegra barbara", [], {}, None)
        self.assertFalse(decision_modelo._trabajo_limpio(turno, "inicio"))


class SiguientePreguntaTests(SimpleTestCase):
    def test_sin_trabajo_pregunta_el_trabajo(self):
        self.assertEqual(sp.siguiente_pregunta({"trabajo": ""}).campo, "trabajo")

    def test_con_trabajo_nunca_pregunta_el_trabajo(self):
        ficha = {"trabajo": "la pintura en tu casa", "alcance": None, "inmueble": "casa"}
        pregunta = sp.siguiente_pregunta(ficha)
        self.assertEqual(pregunta.campo, "pisos")
        self.assertNotIn("Qué trabajo", pregunta.texto)

    def test_orden_y_evitar(self):
        ficha = {"trabajo": "x", "alcance": ("¿Qué quieres pintar?", [{"label": "A"}])}
        self.assertEqual(sp.siguiente_pregunta(ficha).campo, "alcance")
        self.assertEqual(sp.siguiente_pregunta(ficha, {"evitar": ["¿Qué quieres pintar?"]}).campo, "inmueble")

    def test_sin_trabajo_y_evitado_no_pregunta_otra_cosa(self):
        self.assertIsNone(sp.siguiente_pregunta({"trabajo": ""}, {"evitar": [sp.TEXTOS["trabajo"]]}))

    def test_todo_anotado(self):
        ficha = {"trabajo": "x", "inmueble": "local", "m2": 30, "ciudad": "Popayán", "plazo_dias": 30}
        self.assertIsNone(sp.siguiente_pregunta(ficha))


@override_settings(**NUBE)
class RotacionNubeTests(TestCase):
    def setUp(self):
        circuito_modelo.reiniciar()
        presupuesto_nube.reiniciar()
        em.reiniciar_fragiles()
        llm_cliente._nube_pausada_hasta[0] = 0

    def tearDown(self):
        em.fijar_cliente(None)
        em.reiniciar_fragiles()
        circuito_modelo.reiniciar()

    def _rotar(self, guion):
        em.fijar_cliente(guion)
        n3 = {}
        ent = em._llamar_rotando("sistema", "{}", 100, n3)
        circuito_modelo.registrar(n3, None if ent else em._motivo_circuito(n3))
        return ent, n3

    def _circuito_abierto(self, n3) -> bool:
        return circuito_modelo.abierto(n3)

    def test_400_json_validate_failed_rota_sin_abrir_el_circuito(self):
        for _ in range(3):
            em.reiniciar_fragiles()
            guion = Guion({"modelo-a": [error_http(400, "json_validate_failed")]})
            ent, n3 = self._rotar(guion)
            self.assertIsNotNone(ent)
            self.assertEqual(ent.modelo, "modelo-b")
            self.assertFalse(self._circuito_abierto(n3))
        self.assertEqual(n3.get("fallo_http"), "400:json_validate_failed")

    def test_429_y_5xx_rotan(self):
        for error in (error_http(429, "rate_limit_exceeded"), error_http(503), error_http(500)):
            guion = Guion({"modelo-a": [error]})
            ent, n3 = self._rotar(guion)
            self.assertEqual(ent.modelo, "modelo-b", error)
            self.assertFalse(self._circuito_abierto(n3))

    def test_todos_agotados_cuenta_como_falla_con_codigo(self):
        guion = Guion({m: [error_http(503)] for m in ("modelo-a", "modelo-b", "modelo-c")})
        ent, n3 = self._rotar(guion)
        self.assertIsNone(ent)
        self.assertEqual(n3.get("fallo"), "excepcion")
        self.assertEqual(n3.get("fallo_http"), "503")

    def test_otro_400_no_rota(self):
        guion = Guion({"modelo-a": [error_http(401, "invalid_api_key")]})
        ent, n3 = self._rotar(guion)
        self.assertIsNone(ent)
        self.assertEqual([m for m, _ in guion.llamados], ["modelo-a"])

    def test_modelo_fragil_se_salta(self):
        self._rotar(Guion({"modelo-a": [error_http(400, "json_validate_failed")]}))
        self.assertTrue(em.es_fragil("modelo-a"))
        guion = Guion({})
        ent, _ = self._rotar(guion)
        self.assertEqual([m for m, _ in guion.llamados], ["modelo-b"])

    def test_code_enmascarado(self):
        detalle = em.detalle_http(error_http(400, "Json Validate; DROP <b>"))
        self.assertEqual(detalle, {"http": 400, "code": "jsonvalidatedropb"})

    def test_la_llamada_fallida_cuenta_en_el_presupuesto(self):
        self._rotar(Guion({"modelo-a": [error_http(400, "json_validate_failed")]}))
        consumo = presupuesto_nube.consumo_dia("modelo-a")
        self.assertGreaterEqual(int(consumo.get("llamadas") or 0), 1)
        self.assertGreater(int(consumo.get("tokens_contados") or consumo.get("contados") or 0), 0)

    def test_tope_de_salida_triple_y_esfuerzo_por_modelo(self):
        guion = Guion({})
        self._rotar(guion)
        self.assertGreaterEqual(guion.llamados[0][1], 3 * em.MAX_TOKENS_SALIDA)
        ajustes = em.ajustes_modelo("openai/gpt-oss-120b")
        self.assertEqual(ajustes["extra"], {"reasoning_effort": "low", "include_reasoning": False})
        self.assertIsNone(em.ajustes_modelo("llama-3.1-8b-instant")["extra"])
        with override_settings(LLM_NUBE_AJUSTES_POR_MODELO=json.dumps(
                {"qwen/qwen3-32b": {"esfuerzo": "none", "ocultar": "reasoning_format", "max_tokens": 900}})):
            ajustes = em.ajustes_modelo("qwen/qwen3-32b")
        self.assertEqual(ajustes, {"max_tokens": 900, "extra": {"reasoning_effort": "none",
                                                                 "reasoning_format": "hidden"}})
        self.assertNotIn("include_reasoning", ajustes["extra"])  # excluyentes


class ValidadorVisitaTests(SimpleTestCase):
    def test_visita_gratis_si_pregunta_por_precio(self):
        frase = "Claro, el precio exacto te lo damos en la visita técnica gratuita."
        self.assertIsNone(em.motivo_guarda(frase, mensaje="Si, quisiera un precio, la casa es de dos pisos",
                                           intencion="afirmar"))

    def test_visita_sigue_fuera_de_lugar_sin_precio_ni_proceso(self):
        self.assertEqual(em.motivo_guarda("Lo vemos en la visita técnica.", mensaje="hola, buenas",
                                          intencion="saludo"), "visita_fuera_de_lugar")

    def test_otro_gratis_sigue_siendo_promesa(self):
        self.assertEqual(em.motivo_guarda("El material es gratis.", mensaje="cuánto cuesta",
                                          intencion="pregunta_precio"), "promesa")


class ConfiguracionNubeTests(SimpleTestCase):
    @override_settings(LLM_PROVEEDOR="nube", LLM_NUBE_CLAVE="", LLM_NUBE_URL_BASE="http://x.invalid",
                       LLM_NUBE_MODELO="m", LLM_NUBE_MODELOS="")
    def test_check_error_nombra_la_variable(self):
        from apps.chatbot.checks import errores_nube
        errores = errores_nube()
        self.assertEqual([e.id for e in errores], ["chatbot.E001"])
        self.assertIn("LLM_NUBE_CLAVE", errores[0].msg)

    @override_settings(LLM_PROVEEDOR="nube", LLM_NUBE_CLAVE="", LLM_NUBE_URL_BASE="", LLM_NUBE_MODELO="",
                       LLM_NUBE_MODELOS="", LLM_NUBE_MODELO_RESPALDO="", ENTENDIMIENTO_CON_MODELO=True)
    def test_sin_configuracion_no_cae_a_ollama(self):
        from unittest.mock import patch
        with patch.object(llm_cliente, "llamar_local", side_effect=AssertionError("no debe llamar a Ollama")):
            self.assertIsNone(llm_cliente.completar("s", "u", tarea="prueba", sistema_nube="s", mensaje_nube="u"))
        n3 = {}
        self.assertIsNone(em.entender("hola", {}, capa={"n3": n3}))
        self.assertEqual(n3.get("fallo"), "sin_clave")

    @override_settings(LLM_PROVEEDOR="nube", LLM_NUBE_CLAVE="secreta-123", LLM_NUBE_URL_BASE="",
                       LLM_NUBE_MODELO="m", LLM_NUBE_MODELOS="")
    def test_linea_de_arranque_sin_la_clave(self):
        from apps.chatbot.apps import linea_arranque
        linea = linea_arranque()
        self.assertIn("clave=presente", linea)
        self.assertNotIn("secreta-123", linea)
        self.assertIn("AVISO: FALTA LLM_NUBE_URL_BASE", linea)

    @override_settings(LLM_PROVEEDOR="ninguno")
    def test_diagnostico_sin_llamar(self):
        from io import StringIO
        salida = StringIO()
        call_command("diagnostico_nube", stdout=salida)
        self.assertIn("proveedor=ninguno", salida.getvalue())
