# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_llm_cliente.py
# -----------------------------------------------------------------------------
# PRUEBAS de: proveedor de modelo (nube -> local -> reglas), plazos que
# cortan de verdad, cupo por minuto, llamadas simultáneas, keep_alive,
# protección de datos antes de la nube y textos legales con la nube.
# Ningún caso llama a un servicio real: los servidores lentos son locales
# (127.0.0.1) y la nube se simula.
# Correr: python manage.py test apps.chatbot.test_llm_cliente
# =============================================================================
import json
import re
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase, TestCase, override_settings

from apps.chatbot.engine import adapter, llm_cliente as lc, traza_turno
from apps.chatbot.engine.rules import comprension_turno as ct
from apps.chatbot.engine.rules.conversation_manager import (
    AVISO_NUBE_AUTORIZACION, SENTINEL_IR_COTIZACION, SENTINEL_SEGUIMOS, ConversationManager, SesionChat,
)

NUBE = dict(LLM_PROVEEDOR="nube", LLM_NUBE_URL_BASE="https://nube.invalid/v1", LLM_NUBE_CLAVE="clave-de-prueba",
            LLM_NUBE_MODELO="modelo-nube", LLM_NUBE_MODELOS="", LLM_NUBE_MODELO_RESPALDO="")


class TestPrepararParaNube(unittest.TestCase):

    def test_celulares_con_espacios_guiones_y_prefijo(self):
        for texto in ("310 987 6543", "310-987-6543", "+57 310 987 6543", "3109876543", "300.123.4567",
                      "+573001234567", "57 315 123 45 67", "602 8234567"):
            with self.subTest(texto=texto):
                limpio = lc.preparar_para_nube(f"mi número es {texto}, llámenme")
                self.assertNotRegex(limpio, r"\d{3}", limpio)
                self.assertIn("[TELEFONO]", limpio)

    def test_correos(self):
        limpio = lc.preparar_para_nube("escríbanme a Ana.Torres_88@correo.com.co o a juan+obra@gmail.com")
        self.assertEqual(limpio.count("[CORREO]"), 2)
        self.assertNotIn("@", limpio)

    def test_cedulas_y_nit(self):
        casos = ("mi cédula es 1.061.234.567", "CC 10612345", "c.c. 1061234567", "documento: 94 123 456",
                 "el NIT 900.123.456-7", "1061234567")
        for texto in casos:
            with self.subTest(texto=texto):
                limpio = lc.preparar_para_nube(texto)
                self.assertNotRegex(limpio, r"\d{3}", limpio)

    def test_direcciones(self):
        casos = ("Calle 5 # 10-20", "Cra 9 No. 4-35", "carrera 9 4 35", "Av. 6N #23-45", "Diagonal 12 sur # 3-14",
                 "cll 18 n° 7-50", "Transversal 9A # 64-23", "Mz 4 casa 12", "manzana B lote 7")
        for direccion in casos:
            with self.subTest(direccion=direccion):
                limpio = lc.preparar_para_nube(f"la obra queda en la {direccion}, barrio Centro")
                self.assertIn("[DIRECCION]", limpio)
                self.assertNotRegex(limpio, r"\d", limpio)

    def test_nombres_dados_en_el_motor_y_me_llamo(self):
        limpio = lc.preparar_para_nube("hola, soy ana torres y el apto es de Martínez", nombres=["Ana Torres",
                                                                                          "Pedro Martinez"])
        self.assertEqual(limpio, "hola, soy [NOMBRE] [NOMBRE] y el apto es de [NOMBRE]")
        self.assertEqual(lc.preparar_para_nube("Me llamo Juan Pérez y quiero pintar"),
                         "Me llamo [NOMBRE] y quiero pintar")
        token = lc.fijar_nombres_del_turno("Luz Mar Ortega")
        try:
            # "luz" y "mar" también son palabras comunes: solo el apellido.
            self.assertEqual(lc.preparar_para_nube("la luz del baño; Ortega"), "la luz del baño; [NOMBRE]")
        finally:
            lc.limpiar_nombres_del_turno(token)
        self.assertEqual(lc.preparar_para_nube("Ortega"), "Ortega", "fuera del turno no queda el nombre")

    def test_no_toca_lo_que_no_es_dato_personal(self):
        texto = "quiero 80 m2 de porcelanato en la sala para dentro de 2 meses, ¿cuánto se demoran?"
        self.assertEqual(lc.preparar_para_nube(texto), texto)


class _Servidor:
    """Servidor HTTP local que responde tarde o a goteo."""

    def __init__(self, espera_s=0.0, goteo_s=0.0, cuerpo=None):
        cuerpo = cuerpo or {"message": {"content": '{"tipo": "pregunta"}'}}

        class Manejador(BaseHTTPRequestHandler):
            def do_POST(self):
                largo = int(self.headers.get("Content-Length", 0))
                self.server.recibido = json.loads(self.rfile.read(largo) or b"{}")
                time.sleep(espera_s)
                datos = json.dumps(cuerpo).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(datos)))
                self.end_headers()
                try:
                    for byte in datos:
                        self.wfile.write(bytes([byte]))
                        self.wfile.flush()
                        time.sleep(goteo_s)
                except OSError:
                    pass  # el cliente cortó

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
        self.http.recibido = None
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def cerrar(self):
        self.http.shutdown()
        self.http.server_close()


class TestPlazosReales(SimpleTestCase):

    def test_respuesta_lenta_se_corta_en_el_plazo(self):
        servidor = _Servidor(espera_s=4)
        try:
            inicio = time.monotonic()
            with self.assertRaises(lc.PlazoVencido):
                lc.llamar_local("s", "u", url_base=servidor.url, plazo_s=0.5)
            self.assertLess(time.monotonic() - inicio, 1.5)
        finally:
            servidor.cerrar()

    def test_respuesta_a_goteo_se_corta_en_el_plazo_total(self):
        servidor = _Servidor(goteo_s=0.1)  # ~50 bytes -> ~5 s en total
        try:
            inicio = time.monotonic()
            with self.assertRaises(lc.PlazoVencido):
                lc.llamar_local("s", "u", url_base=servidor.url, plazo_s=1.0)
            self.assertLess(time.monotonic() - inicio, 2.0)
        finally:
            servidor.cerrar()

    def test_nube_lenta_no_rompe_el_turno_ni_cae_al_local(self):
        # G26 (4d): con la nube elegida, nunca se pasa en silencio a Ollama.
        nube, local = _Servidor(espera_s=4), _Servidor(cuerpo={"message": {"content": "local ok"}})
        try:
            with override_settings(**{**NUBE, "LLM_NUBE_URL_BASE": nube.url, "OLLAMA_BASE_URL": local.url,
                                      "LLM_TIMEOUT_NUBE_S": 0.5}):
                lc.cupo_nube.reiniciar()
                inicio = time.monotonic()
                r = lc.completar("s", "u", tarea="prueba", sistema_nube="fijo", mensaje_nube="hola")
            self.assertIsNone(r)
            self.assertIsNone(getattr(local.http, "recibido", None), "el local no recibe nada")
            self.assertLess(time.monotonic() - inicio, 2.0)
        finally:
            nube.cerrar()
            local.cerrar()

    def test_keep_alive_y_modelo_en_la_peticion_local(self):
        servidor = _Servidor(cuerpo={"message": {"content": "ok"}})
        try:
            with override_settings(OLLAMA_KEEP_ALIVE="45m", LLM_LOCAL_MODELO="qwen2.5:3b"):
                lc.llamar_local("s", "u", url_base=servidor.url, plazo_s=5)
            self.assertEqual(servidor.http.recibido["keep_alive"], "45m")
            self.assertEqual(servidor.http.recibido["model"], "qwen2.5:3b")
            with override_settings(OLLAMA_KEEP_ALIVE=""):
                lc.llamar_local("s", "u", url_base=servidor.url, plazo_s=5)
            self.assertEqual(servidor.http.recibido["keep_alive"], "30m", "sin valor: 30m")
            base = (Path(settings.BASE_DIR) / "config" / "settings" / "base.py").read_text(encoding="utf-8")
            self.assertIn("os.getenv('OLLAMA_KEEP_ALIVE', '30m')", base)
        finally:
            servidor.cerrar()


class TestCadenaDeRespaldo(SimpleTestCase):

    def setUp(self):
        lc.cupo_nube.reiniciar()

    def completar(self, **kwargs):
        kwargs.setdefault("sistema_nube", "PROMPT FIJO")
        kwargs.setdefault("mensaje_nube", "mi celular es 310 987 6543")
        return lc.completar("sistema local", "usuario local", tarea="prueba", **kwargs)

    @override_settings(**NUBE)
    def test_nube_responde_y_marca_el_origen(self):
        traza = traza_turno.iniciar()
        with patch.object(lc, "llamar_nube", return_value="hola") as nube, patch.object(lc, "llamar_local") as local:
            r = self.completar()
        self.assertEqual(traza_turno.terminar(traza), traza_turno.LLM_NUBE)
        self.assertEqual(r.origen, traza_turno.LLM_NUBE)
        local.assert_not_called()
        sistema, mensaje = nube.call_args.args
        self.assertEqual(sistema, "PROMPT FIJO")
        self.assertEqual(mensaje, "mi celular es [TELEFONO]", "a la nube solo el mensaje enmascarado")

    @override_settings(**NUBE)
    def test_nube_falla_no_pasa_al_local(self):
        # G26 (4d): el modelo local solo con LLM_PROVEEDOR=local.
        with patch.object(lc, "llamar_nube", side_effect=lc.PlazoVencido("x")), \
                patch.object(lc, "llamar_local", return_value="local") as local:
            r = self.completar()
        self.assertIsNone(r)
        local.assert_not_called()

    @override_settings(**NUBE)
    def test_todo_falla_devuelve_none(self):
        with patch.object(lc, "llamar_nube", side_effect=OSError), patch.object(lc, "llamar_local",
                                                                              side_effect=ValueError):
            self.assertIsNone(self.completar())

    @override_settings(LLM_PROVEEDOR="ninguno")
    def test_ninguno_no_llama_a_nadie(self):
        with patch.object(lc, "llamar_nube") as nube, patch.object(lc, "llamar_local") as local:
            self.assertIsNone(self.completar())
        nube.assert_not_called()
        local.assert_not_called()

    @override_settings(**NUBE)
    def test_tarea_sin_prompt_fijo_nunca_sale_a_la_nube(self):
        with patch.object(lc, "llamar_nube") as nube, patch.object(lc, "llamar_local", return_value="x") as local:
            r = lc.completar("s", "u", tarea="idea")
        nube.assert_not_called()
        local.assert_not_called()  # G26 (4d): tampoco al local con la nube elegida
        self.assertIsNone(r)

    @override_settings(LLM_PROVEEDOR="nube", LLM_NUBE_CLAVE="")
    def test_nube_sin_configurar_no_usa_el_local(self):
        # G26 (4d): respaldo con motivo sin_clave; nunca Ollama.
        with patch.object(lc, "llamar_nube") as nube, patch.object(lc, "llamar_local", return_value="x") as local:
            self.assertIsNone(self.completar())
        nube.assert_not_called()
        local.assert_not_called()
        self.assertEqual(lc.motivo_configuracion(), "sin_clave")

    @override_settings(LLM_PROVEEDOR="local", **{k: v for k, v in NUBE.items() if k != "LLM_PROVEEDOR"})
    def test_local_no_usa_la_nube_aunque_este_configurada(self):
        with patch.object(lc, "llamar_nube") as nube, patch.object(lc, "llamar_local", return_value="x"):
            self.completar()
        nube.assert_not_called()

    @override_settings(**{**NUBE, "LLM_NUBE_RPM_MAX": 3})
    def test_cupo_por_minuto_no_espera_ni_cae_al_local(self):
        with patch.object(lc, "llamar_nube", return_value="n") as nube, \
                patch.object(lc, "llamar_local", return_value="l") as local:
            origenes = [getattr(self.completar(), "origen", None) for _ in range(5)]
        self.assertEqual(origenes, ["llm_nube"] * 3 + [None] * 2)
        self.assertEqual(nube.call_count, 3)
        local.assert_not_called()

    def test_ventana_de_un_minuto(self):
        reloj = [0.0]
        ventana = lc.VentanaMinuto(reloj=lambda: reloj[0])
        self.assertTrue(all(ventana.tomar(2) for _ in range(2)))
        self.assertFalse(ventana.tomar(2))
        reloj[0] = 60.0
        self.assertTrue(ventana.tomar(2), "pasado el minuto se libera")

    # Proveedor fijado por la prueba (local, con llamar_local simulado): con
    # LLM_PROVEEDOR=ninguno en el entorno el adaptador contestaba «no
    # disponible» antes de mirar las ranuras.
    @override_settings(LLM_MAX_CONCURRENTES=1, LLM_PROVEEDOR="local")
    def test_concurrencia_llena_va_a_reglas_sin_cola(self):
        with lc.ranura_modelo() as hay:
            self.assertTrue(hay)
            with patch.object(lc, "llamar_local") as local:
                inicio = time.monotonic()
                self.assertIsNone(self.completar())
                self.assertLess(time.monotonic() - inicio, 0.1)
            local.assert_not_called()
            self.assertEqual(adapter.get_response("¿qué es el drywall?"), adapter.MENSAJE_OCUPADO)
        self.assertEqual(lc.ranuras.ocupadas, 0)

    @override_settings(LLM_PROVEEDOR="ninguno")
    def test_rag_con_ninguno_no_llama_al_modelo(self):
        with patch.object(adapter, "_get_chatbot") as rag:
            self.assertEqual(adapter.get_response("hola"), adapter.MENSAJE_NO_DISPONIBLE)
        rag.assert_not_called()


class TestComprensionConLaNube(SimpleTestCase):

    def setUp(self):
        lc.cupo_nube.reiniciar()

    @override_settings(**NUBE)
    def test_a_la_nube_va_solo_el_mensaje_con_el_prompt_fijo(self):
        salida = '{"tipo": "correccion", "campo": "celular", "valor_nuevo": "[TELEFONO]"}'
        traza = traza_turno.iniciar()
        texto = "eso depende de varias cosas, mejor llámenme al 310 987 6543 y lo hablamos"
        with patch.object(lc, "llamar_nube", return_value=salida) as nube, patch.object(lc, "llamar_local") as local:
            c = ct.ComprensionTurno(ct.ClienteLLMTurno()).comprender(texto, "email", ["celular", "nombre"])
        self.assertEqual(traza_turno.terminar(traza), traza_turno.LLM_NUBE)
        local.assert_not_called()
        sistema, mensaje = nube.call_args.args
        self.assertEqual(sistema, ct.INSTRUCCIONES_LLM_NUBE)
        self.assertEqual(mensaje, "eso depende de varias cosas, mejor llámenme al [TELEFONO] y lo hablamos")
        self.assertEqual((c.tipo, c.campo, c.valor_nuevo), ("correccion", "celular", None),
                         "un valor oculto no se usa")

    @override_settings(LLM_PROVEEDOR="local")
    def test_salida_invalida_no_marca_el_turno(self):
        traza = traza_turno.iniciar()
        with patch.object(lc, "llamar_local", return_value='{"tipo": "inventado"}'):
            c = ct.ComprensionTurno(ct.ClienteLLMTurno()).comprender(
                "eso depende de varias cosas del trabajo", "email", [])
        self.assertEqual(traza_turno.terminar(traza), traza_turno.REGLAS)
        # Ajuste (N1): con el proveedor local el modelo no se consulta en la
        # toma de datos; eso ya no se marca como falla ("llm_fallo" mostraba
        # "No estoy seguro de haberte entendido"), sino como "sin_llm", y el
        # campo repregunta con su propio texto.
        self.assertEqual(c.origen, "sin_llm")
        self.assertEqual(c.tipo, "no_entendido")

    def test_el_modelo_sale_de_settings(self):
        fuente_ct = Path(ct.__file__).read_text(encoding="utf-8")
        self.assertNotRegex(fuente_ct, r"qwen2\.5:\d+b", "sin modelo fijo en comprension_turno.py")
        rag = (Path(settings.BASE_DIR) / "chatbot_p8" / "src" / "rag_pipeline.py").read_text(encoding="utf-8")
        self.assertIn("_config('LLM_LOCAL_MODELO'", rag)
        self.assertIn("keep_alive=OLLAMA_KEEP_ALIVE", rag)
        self.assertEqual(int(re.search(r"num_ctx=(\d+)", rag).group(1)), lc.NUM_CTX)
        self.assertEqual(lc.modelo_local(), settings.LLM_LOCAL_MODELO)


class TestTextosLegalesConLaNube(TestCase):

    def autorizacion(self, en_nube: bool) -> str:
        cm = ConversationManager(procesa_en_nube=lambda: en_nube)
        sesion = SesionChat()
        for paso in ("quiero cotizar", "plomeria_electricidad", "13a", SENTINEL_SEGUIMOS):
            cm.procesar_mensaje(sesion, paso)
        return cm.procesar_mensaje(sesion, SENTINEL_IR_COTIZACION)["respuesta"]

    def test_autorizacion(self):
        # N14: un solo texto corto con y sin nube (menciona la inteligencia
        # artificial y remite a la Política); el detalle de la nube («fuera de
        # Colombia», «sin tus datos de contacto») va en la Política, sección 6.
        self.assertIn("fuera de Colombia", AVISO_NUBE_AUTORIZACION)
        self.assertIn("sin tus datos de contacto", AVISO_NUBE_AUTORIZACION)
        con_nube, sin_nube = self.autorizacion(True), self.autorizacion(False)
        for texto in (con_nube, sin_nube):
            self.assertNotIn(AVISO_NUBE_AUTORIZACION, texto)
            self.assertIn("También usamos inteligencia artificial en esta conversación.", texto)
            self.assertIn("[Política de privacidad](/politica-privacidad/)", texto)
        with self.settings(LLM_PROVEEDOR="nube"):
            r = self.client.get("/politica-privacidad/")
        self.assertContains(r, "fuera de Colombia")
        self.assertContains(r, "Inteligencia artificial y servicios externos")

    def test_el_router_lo_activa_solo_con_nube(self):
        from apps.chatbot.engine import router
        for proveedor, esperado in (("nube", True), ("local", False), ("ninguno", False)):
            with self.subTest(proveedor=proveedor), override_settings(LLM_PROVEEDOR=proveedor):
                self.assertIs(router._manager.procesa_en_nube(), esperado)

    def test_politica_de_privacidad(self):
        frase_nube = "servicio externo de inteligencia artificial ubicado fuera de Colombia"
        frase_local = "Las conversaciones con el asistente no se envían a servicios externos"
        with override_settings(LLM_PROVEEDOR="nube"):
            r = self.client.get("/politica-privacidad/")
        self.assertContains(r, frase_nube)
        self.assertNotContains(r, frase_local)
        for proveedor in ("local", "ninguno"):
            with self.subTest(proveedor=proveedor), override_settings(LLM_PROVEEDOR=proveedor):
                r = self.client.get("/politica-privacidad/")
                self.assertContains(r, frase_local)
                self.assertNotContains(r, frase_nube)
