# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_unidades_n21.py
# -----------------------------------------------------------------------------
# Pruebas N21 (sin red, sin modelo real):
# - Validador: detecta cuando el modelo pide el teléfono (con y sin tilde,
#   WhatsApp) y lo rechaza si ya se tiene (expresión regular corregida).
# - Unidades de cobro (cuarta ronda del dueño): ventanas por unidad, closets
#   por m² del mueble; el árbol pregunta «¿cuántas?» de las ventanas. N46: los
#   mesones «por mesón», como dice el 04 (apps/chatbot/test_mesones_n24.py).
# - Rango referencial: por unidad sin ejemplo multiplicado (la mano de obra
#   también «por unidad»); closet con ejemplo de 4 m²; pintura con el nombre
#   nuevo; N46: puertas, aparatos (instalación, el aparato aparte) y las filas
#   corregidas del 04 con rango; la lista de familias se lee de los datos.
#   Valores del 04: tests/guiones/precios_04.py.
# - Conductor (guiones): ventanas, mesón y puerta con «no sé».
# - LLM_NUBE2_MAX_TOKENS y el aviso de respuesta cortada por longitud.
# Correr: python manage.py test apps.chatbot.test_unidades_n21 --parallel 1
# =============================================================================
import io
import json
import re
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings

from apps.chatbot.engine import conductor_estado as ce
from apps.chatbot.engine import conductor_modelo as cmod
from apps.chatbot.engine import conductor_validador as vd
from apps.chatbot.engine import estimado_referencial as er
from tests.guiones import precios_04 as p04
from apps.chatbot.engine import llm_cliente
from apps.chatbot.engine.rules import servicios_catalogo as sc
from apps.chatbot.engine.rules.conversation_manager import (ConversationManager, SENTINEL_AREA_NO_SE,
                                                            SesionChat)
from tests.guiones import motor
from tests.guiones.conductor_falso import act, activo, salida
from tests.guiones.test_conductor_guiones import ClienteConductor

CIFRA = re.compile(r"\$\s?\d")


def _ficha(clave: str) -> dict:
    categoria, _, ident = clave.partition(":")
    return {"flujo_id": ident, "flujo_categoria": categoria, "tipo": {"valor": clave}}


def _texto(trabajo: str) -> dict:
    return {"tipo": {"valor": trabajo}}


# ---------------------------------------------------------------------------
# Parte 1: expresiones regulares del validador
# ---------------------------------------------------------------------------
class TelefonoTests(SimpleTestCase):
    def test_detecta_la_pregunta_del_telefono(self):
        for pregunta in ("¿Me compartes tu número de teléfono?", "¿Me das tu telefono?",
                         "¿Tienes WhatsApp para escribirte?", "¿Cuál es tu celular?"):
            with self.subTest(pregunta=pregunta):
                self.assertIn("telefono", vd.campos_preguntados(vd.pregunta_final(pregunta)))

    def test_whatsapp_solo_como_palabra(self):
        self.assertNotIn("telefono", vd.campos_preguntados("whatsappear no es una palabra"))

    def test_sin_caracteres_de_control(self):
        for regex in vd.PIDE_CAMPO.values():
            self.assertFalse(re.search(r"[\x00-\x08]", regex.pattern), regex.pattern)
        from apps.chatbot.engine import explica_opciones
        self.assertFalse(re.search(r"[\x00-\x08]", explica_opciones._DUDA_DE_OBRA.pattern))
        self.assertTrue(explica_opciones._DUDA_DE_OBRA.search("la verdad no entiendo por que"))

    def test_rechaza_pedir_el_telefono_si_ya_se_tiene(self):
        estado = ce.nuevo()
        estado["general"]["telefono"] = ce.campo("3001234567", ce.DICHO, "3001234567")
        contexto = {"datos_empresa": [], "ultima_pregunta": "", "es_queja": False, "nombres": [],
                    "pregunta_para": lambda accion, campo: ""}
        # El teléfono lo piden las reglas: la pregunta del modelo se quita
        # (PREGUNTA_DEL_FLUJO) y nunca llega al cliente, ni con WhatsApp
        # (antes de N21 la expresión de «whatsapp» no coincidía con nada).
        for pregunta in ("Perfecto. ¿Me compartes tu teléfono?", "Perfecto. ¿Me compartes tu telefono?",
                         "Perfecto. ¿Me pasas tu WhatsApp?"):
            with self.subTest(pregunta=pregunta):
                r = vd.validar(json.dumps(salida(pregunta), ensure_ascii=False), estado, "listo", contexto)
                self.assertIn(vd.PREGUNTA_DEL_FLUJO, r.descartadas)
                self.assertTrue(r.ok)
                self.assertNotIn("?", r.plan["respuesta"])


# ---------------------------------------------------------------------------
# Parte 2: unidades de cobro en el catálogo y en el árbol
# ---------------------------------------------------------------------------
class CatalogoTests(SimpleTestCase):
    def test_unidades_confirmadas_por_el_dueno(self):
        for clave, unidad in (("carpinteria:26a", "unidad"), ("carpinteria:26b", "unidad"),
                              ("bano_cocina_integral:24a", "mesón"),  # N46: como el 04
                              ("bano_cocina_integral:24b", "mesón"),
                              ("bano_cocina_integral:24c", "mesón"), ("carpinteria:27", "m² de mueble")):
            categoria, _, ident = clave.partition(":")
            with self.subTest(clave=clave):
                self.assertEqual(sc.obtener_servicio(categoria, ident)["unidad_cobro"], unidad)


class ArbolTests(SimpleTestCase):
    def _hasta(self, categoria: str, sid: str):
        cm, sesion = ConversationManager(), SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, categoria)
        r = cm.procesar_mensaje(sesion, sid)
        self.assertEqual(sesion.arbol_paso, "area")
        return cm, sesion, r

    def test_ventanas_pregunta_cuantas(self):
        cm, sesion, r = self._hasta("carpinteria", "26a")
        self.assertIn("¿cuántas ventanas son?", r["respuesta"])
        self.assertNotIn("m²", r["respuesta"])
        self.assertNotIn("m²", " ".join(o["label"] for o in r["options"]))
        self.assertIn("No sé las medidas", " ".join(o["label"] for o in r["options"]))
        r = cm.procesar_mensaje(sesion, "dos ventanas")
        resultado = sesion.arbol_resultado
        self.assertEqual(resultado["area_o_longitud"], 2.0)
        self.assertEqual(resultado["precio_total_con_materiales"], {"min": 360000, "max": 560000})

    def test_ventanas_total_por_unidad(self):
        cm, sesion, _ = self._hasta("carpinteria", "26b")
        cm.procesar_mensaje(sesion, "3")
        texto = cm._formatear_precio_resultado(sesion.arbol_resultado)
        self.assertIn("Con 3 unidades", texto)
        self.assertNotIn("m²", texto)

    def test_ventanas_no_se(self):
        for valor in (SENTINEL_AREA_NO_SE, "no sé"):
            with self.subTest(valor=valor):
                cm, sesion, _ = self._hasta("carpinteria", "26a")
                r = cm.procesar_mensaje(sesion, valor)
                self.assertNotEqual(sesion.arbol_paso, "area")
                self.assertTrue(sesion.arbol_resultado["area_pendiente"])
                self.assertIn("la cantidad queda pendiente", r["respuesta"])
                self.assertNotIn("m²", r["respuesta"])

    def test_meson_por_meson_sin_pregunta_de_m2(self):
        # N46: «por mesón» (el 04): el árbol no pregunta m²; pasa a la preferencia de precio.
        cm, sesion = ConversationManager(), SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "bano_cocina_integral")
        r = cm.procesar_mensaje(sesion, "24a")
        self.assertNotIn("m²", r["respuesta"])
        self.assertEqual(sesion.arbol_paso, "preferencia_precio")

    def test_closet_m2_del_mueble(self):
        cm, sesion, r = self._hasta("carpinteria", "27")
        self.assertIn("¿cuántos m² tendrá el mueble?", r["respuesta"])
        cm.procesar_mensaje(sesion, "4 m2")
        self.assertEqual(sesion.arbol_resultado["area_o_longitud"], 4.0)

    def test_puertas_sin_pregunta_de_cantidad(self):
        cm, sesion = ConversationManager(), SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "carpinteria")
        cm.procesar_mensaje(sesion, "25a")
        self.assertNotEqual(sesion.arbol_paso, "area")


# ---------------------------------------------------------------------------
# Parte 3: rango referencial por unidad
# ---------------------------------------------------------------------------
class RangoTests(SimpleTestCase):
    def test_ventana_por_unidad_sin_ejemplo(self):
        r = er.calcular(_ficha("carpinteria:26a"))
        cm = p04.servicio("carpinteria:26a")["precio_con_materiales"]
        self.assertIn(f"{p04.valor(cm['min'], cm['max'])} por unidad con materiales", r["texto"])
        self.assertIn(f"(solo mano de obra: {p04.valor(*p04.mano_de_obra('carpinteria:26a'))} por unidad)",
                      r["texto"])
        self.assertNotIn("Por ejemplo", r["texto"])
        self.assertNotIn("m²", r["texto"])
        self.assertIsNone(r["ejemplo_min"])
        self.assertTrue(r["texto"].endswith("El valor final lo confirmamos en la visita técnica, que es "
                                            "gratuita. ¿Seguimos con la cotización?"))
        self.assertTrue(er.es_texto_estimado(r["texto"]))

    def test_meson_por_meson(self):
        # N46: como el 04: por mesón, con materiales, sin ejemplo.
        for sid in ("24a", "24b", "24c"):
            with self.subTest(sid=sid):
                r = er.calcular(_ficha(f"bano_cocina_integral:{sid}"))
                self.assertEqual(r["tipo"], er.CON_MATERIALES)
                self.assertIn("por mesón con materiales", r["texto"])
                self.assertNotIn("Por ejemplo", r["texto"])

    def test_closet_ejemplo_de_4_m2(self):
        r = er.calcular(_ficha("carpinteria:27"))
        self.assertIn("por m² del mueble con materiales", r["texto"])
        self.assertIn("Por ejemplo, 4 m² serían entre $2.000.000 y $3.800.000", r["texto"])
        self.assertEqual(r["ejemplo_m2"], 4)

    def test_tamano_del_ejemplo_por_familia(self):
        self.assertIn("Por ejemplo, 20 m²", er.calcular(_ficha("pisos_paredes_pintura:14"))["texto"])  # piso
        self.assertIn("Por ejemplo, 20 m²", er.calcular(_ficha("pisos_paredes_pintura:10a"))["texto"])  # cielo
        self.assertIn("Por ejemplo, 50 m²", er.calcular(_ficha("pisos_paredes_pintura:6a"))["texto"])  # paredes

    def test_nombres_de_la_pintura(self):
        for sid, nombre in (("8a", "la pintura a una mano"), ("8b", "la pintura a dos manos"),
                            ("8c", "la pintura a tres manos o más")):
            with self.subTest(sid=sid):
                texto = er.calcular(_ficha(f"pisos_paredes_pintura:{sid}"))["texto"]
                self.assertIn(nombre, texto)
                self.assertNotRegex(texto, r"\dª")

    def test_pintura_sin_decir_manos(self):
        r = er.calcular(_texto("pintar las paredes"))
        self.assertEqual(r["claves"], ["pisos_paredes_pintura:8a", "pisos_paredes_pintura:8b",
                                       "pisos_paredes_pintura:8c"])
        self.assertIn("a una mano: $6.000–$9.000", r["texto"])  # N23 (4.1): por variante
        self.assertIn("según el número de manos", r["resumen"])
        self.assertIn("entre $6.000 y $30.000 por m²", r["resumen"])

    def test_puertas_y_aparatos_con_rango(self):  # N46 (2a)
        for clave in ("carpinteria:25a", "carpinteria:25b"):
            with self.subTest(clave=clave):
                self.assertIn("por unidad con materiales", er.calcular(_ficha(clave))["texto"])
        for clave in ("plomeria_electricidad:13a", "plomeria_electricidad:13b", "plomeria_electricidad:13c",
                      "plomeria_electricidad:13d", "plomeria_electricidad:40"):
            with self.subTest(clave=clave):
                texto = er.calcular(_ficha(clave))["texto"]
                self.assertIn("es el precio de instalación", texto)
                self.assertRegex(texto, r"(el aparato va|los aparatos van) aparte")

    def test_filas_corregidas_con_rango(self):  # N46 (1): el dueño corrigió el 04
        for clave in ("pisos_paredes_pintura:2", "pisos_paredes_pintura:10b", "construccion_nueva:1",
                      "construccion_nueva:7", "construccion_nueva:18"):
            with self.subTest(clave=clave):
                texto = er.calcular(_ficha(clave))["texto"]
                self.assertIn(f"solo mano de obra: {p04.valor(*p04.mano_de_obra(clave))}", texto)

    def test_maximo_55_palabras(self):
        for categoria, servicios in sc._cargar()["servicios_por_categoria"].items():
            for ident in servicios:
                r = er.calcular(_ficha(f"{categoria}:{ident}"))
                if r is not None:
                    with self.subTest(clave=f"{categoria}:{ident}"):
                        self.assertLessEqual(len(p04.sin_notas_del_04(r["texto"]).split()), er.MAX_PALABRAS,
                                             r["texto"])

    def test_la_lista_se_lee_de_los_datos(self):
        original = er.configuracion()
        sin_ventanas = {**original, "por_clave": {k: v for k, v in original["por_clave"].items()
                                                  if v["nombre"] != "ventanas"}}
        with mock.patch.object(er, "configuracion", return_value=sin_ventanas):
            self.assertIsNone(er.calcular(_ficha("carpinteria:26a")))
        self.assertIsNotNone(er.calcular(_ficha("carpinteria:26a")))


# ---------------------------------------------------------------------------
# Conductor (guiones con el modelo simulado)
# ---------------------------------------------------------------------------
def _guion(trabajo: str, servicio: str) -> dict:
    return {trabajo: salida(f"Listo, {servicio}. ¿Cuántas son, más o menos?", "preguntar_dato", "medida",
                            [act("servicio", servicio, servicio)])}


class ConductorTests(TestCase):
    def _no_se(self, trabajo: str, servicio: str) -> dict:
        with motor.entorno("ninguno") as modelo, activo(_guion(trabajo, servicio)):
            c = ClienteConductor(self, modelo)
            c.di(trabajo)
            return c.di("no sé")

    def test_ventanas_rango_por_unidad(self):
        t = self._no_se("quiero cambiar las ventanas de la sala", "cambiar las ventanas")
        self.assertTrue(er.es_texto_estimado(t["reply"]), t["reply"])
        self.assertIn("por unidad con materiales", t["reply"])
        self.assertNotIn("Por ejemplo", t["reply"])

    def test_meson_referencia_por_meson_sin_total(self):  # N46: como el 04
        t = self._no_se("quiero cambiar el mesón de la cocina", "cambiar el mesón")
        self.assertTrue(er.es_texto_estimado(t["reply"]), t["reply"])
        self.assertEqual(t["reply"].count("por mesón con materiales"), 1, t["reply"])
        self.assertNotIn("serían aproximadamente", t["reply"])

    def test_puerta_con_rango_por_unidad(self):  # N46 (2a)
        t = self._no_se("quiero cambiar la puerta del baño", "cambiar la puerta")
        self.assertTrue(er.es_texto_estimado(t["reply"]), t["reply"])
        self.assertIn("por unidad con materiales", t["reply"])
        self.assertNotIn("Por ejemplo", t["reply"])


# ---------------------------------------------------------------------------
# Parte 5: límite de tokens de Gemini
# ---------------------------------------------------------------------------
CADENA = dict(LLM_PROVEEDOR="nube", LLM_NUBE_URL_BASE="https://groq.invalid/v1", LLM_NUBE_CLAVE="clave-groq-prueba",
              LLM_NUBE_MODELOS="groq-a", LLM_NUBE2_CLAVE="clave-2-prueba", LLM_NUBE2_MODELOS="flash-prueba",
              LLM_NUBE2_URL_BASE="https://gemini.invalid/v1beta/openai/", LLM_RESPALDO_LOCAL="0")


@override_settings(**CADENA)
class TokensNube2Tests(SimpleTestCase):
    def test_max_tokens_configurable(self):
        self.assertEqual(llm_cliente.nube2_max_tokens(), 500)
        with override_settings(LLM_NUBE2_MAX_TOKENS=1500), \
                mock.patch.object(llm_cliente, "_post_con_plazo",
                                  return_value={"choices": [{"message": {"content": "{}"},
                                                             "finish_reason": "stop"}]}) as post:
            cmod._llamada_real("S", "u", cmod.PREFIJO_NUBE2 + "flash-prueba", 5)
        self.assertEqual(post.call_args.args[1]["max_tokens"], 1500)

    def test_probar_proveedores_avisa_corte_por_longitud(self):
        cortada = {"choices": [{"message": {"content": '{"accion": "respon'}, "finish_reason": "length"}]}
        salida_cmd = io.StringIO()
        with mock.patch.object(llm_cliente, "llamar_nube", return_value="{}"), \
                mock.patch.object(llm_cliente, "_post_con_plazo", return_value=cortada):
            call_command("probar_proveedores", stdout=salida_cmd)
        filas = [f for f in salida_cmd.getvalue().splitlines() if f.startswith(cmod.NUBE2)]
        self.assertEqual(len(filas), 2)
        self.assertTrue(all("cortada_por_longitud" in f for f in filas))
        self.assertNotIn("clave-2-prueba", salida_cmd.getvalue())


# ---------------------------------------------------------------------------
# Prueba en vivo (6-dic-2026): errores comprimidos y ajustes por modelo
# ---------------------------------------------------------------------------
class ErroresDelProveedorTests(SimpleTestCase):
    def _con_respuesta(self, respuesta):
        import httpx
        original = httpx.Client
        transporte = httpx.MockTransport(lambda request: respuesta)
        return mock.patch.object(httpx, "Client", lambda **kw: original(transport=transporte, **kw))

    def test_error_comprimido_conserva_el_codigo_http(self):
        import gzip
        import httpx
        cuerpo = gzip.compress(json.dumps({"error": {"message": "reasoning_effort no es válido"}}).encode())
        respuesta = httpx.Response(400, headers={"content-encoding": "gzip", "content-type": "application/json"},
                                   content=cuerpo)
        with self._con_respuesta(respuesta), self.assertRaises(httpx.HTTPStatusError) as ctx:
            llm_cliente._post_con_plazo_directo("https://proveedor.invalid/v1/chat/completions", {}, 5)
        self.assertEqual(ctx.exception.response.status_code, 400)
        self.assertIn("reasoning_effort", llm_cliente.mensaje_de_error(ctx.exception))

    def test_mensaje_de_error_sin_claves(self):
        import httpx
        peticion = httpx.Request("POST", "https://proveedor.invalid/v1")
        exc = httpx.HTTPStatusError("x", request=peticion, response=httpx.Response(
            401, request=peticion, json={"error": {"message": "Invalid API Key gsk_abcdefghijklmnopqrstuvwxyz123456"}}))
        mensaje = llm_cliente.mensaje_de_error(exc)
        self.assertIn("Invalid API Key", mensaje)
        self.assertNotIn("abcdefghijklmnopqrstuvwxyz", mensaje)

    @override_settings(LLM_NUBE_URL_BASE="https://groq.invalid/v1", LLM_NUBE_CLAVE="clave-groq-prueba",
                       LLM_NUBE_MODELO="openai/gpt-oss-20b", LLM_NUBE_MODELOS="openai/gpt-oss-20b",
                       LLM_PROVEEDOR="nube", LLM_NUBE_ESFUERZO="low",
                       LLM_NUBE_OCULTAR_RAZONAMIENTO="include_reasoning", LLM_NUBE_MAX_TOKENS=600)
    def test_conductor_usa_los_ajustes_por_modelo(self):
        with mock.patch.object(llm_cliente, "llamar_nube", return_value="{}") as nube:
            cmod._llamada_real("S", "u", "openai/gpt-oss-20b", 5)
        kwargs = nube.call_args.kwargs
        self.assertEqual(kwargs["extra"], {"reasoning_effort": "low", "include_reasoning": False})
        self.assertEqual(kwargs["max_tokens"], 600)
