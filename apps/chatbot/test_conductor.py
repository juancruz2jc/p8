# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_conductor.py
# -----------------------------------------------------------------------------
# Pruebas unitarias del MODO CONDUCTOR (docs/modo_conductor.md, paso 9a):
# tabla de transiciones de modos, cada rechazo y descarte del validador,
# estado único (sin servicios duplicados, medida lineal nunca en m²),
# reintento y red de seguridad, rotación de modelos sin abrir el
# cortacircuitos, plazo de la nube, la lista cerrada de reglas y una prueba
# por invariante I1–I4 con el modo conductor activo. Sin red: el modelo es
# falso (tests/guiones/conductor_falso.py).
# Probar: python manage.py test apps.chatbot.test_conductor --parallel 1
# =============================================================================
import json
from unittest import mock

import httpx
from django.test import SimpleTestCase, TestCase, override_settings

from apps.chatbot.engine import circuito_modelo, conductor, llm_cliente
from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import conductor_datos as cd
from apps.chatbot.engine import conductor_estado as ce
from apps.chatbot.engine import conductor_modelo as cmod
from apps.chatbot.engine import conductor_modos as modos
from apps.chatbot.engine import conductor_validador as vd
from apps.chatbot.engine import router
from apps.chatbot.models import ChatSession
from tests.guiones import motor
from tests.guiones.conductor_falso import act, activo, salida


def _estado(modo: str = modos.EXPLORANDO) -> dict:
    estado = ce.nuevo()
    estado["modo"] = modo
    return estado


def _contexto(**extra) -> dict:
    base = {"datos_empresa": [], "ultima_pregunta": "", "es_queja": False, "nombres": [],
            "pregunta_para": lambda accion, campo: conductor.PREGUNTAS.get(campo or "", "")
            if accion == "preguntar_dato" else ""}
    base.update(extra)
    return base


def _validar(salida_modelo, estado=None, mensaje="quiero pintar la sala", **contexto):
    texto = salida_modelo if isinstance(salida_modelo, str) else json.dumps(salida_modelo, ensure_ascii=False)
    return vd.validar(texto, estado or _estado(), mensaje, _contexto(**contexto))


# ---------------------------------------------------------------------------
# Modos (tabla de transiciones)
# ---------------------------------------------------------------------------
class ModosTests(SimpleTestCase):
    def test_tabla_de_transiciones(self):
        casos = [
            (modos.EXPLORANDO, modos.PIDE_DATO, modos.RECOGIENDO),
            (modos.EXPLORANDO, modos.PIDE_PERSONA, modos.CONTACTO),
            (modos.EXPLORANDO, modos.SOLICITUD_CREADA, modos.ENVIADA),
            (modos.EXPLORANDO, modos.DESPEDIDA, modos.CERRADA),
            (modos.RECOGIENDO, modos.DATO_RECIBIDO, modos.RECOGIENDO),
            (modos.RECOGIENDO, modos.DESVIO, modos.RECOGIENDO),
            (modos.RECOGIENDO, modos.DESVIO_REPETIDO, modos.EXPLORANDO),
            (modos.RECOGIENDO, modos.PIDE_PERSONA, modos.CONTACTO),
            (modos.RECOGIENDO, modos.SOLICITUD_CREADA, modos.ENVIADA),
            (modos.RECOGIENDO, modos.DESPEDIDA, modos.CERRADA),
            (modos.CONTACTO, modos.TEMA_NUEVO, modos.EXPLORANDO),
            (modos.CONTACTO, modos.DESPEDIDA, modos.CERRADA),
            (modos.ENVIADA, modos.PIDE_PERSONA, modos.CONTACTO),
            (modos.ENVIADA, modos.DESPEDIDA, modos.CERRADA),
            (modos.CERRADA, modos.TEMA_NUEVO, modos.EXPLORANDO),
        ]
        for desde, evento, hacia in casos:
            with self.subTest(desde=desde, evento=evento):
                self.assertEqual(modos.siguiente(desde, evento), hacia)

    def test_sin_transicion_el_modo_no_cambia(self):
        # Tras despedirse, pedir un dato no reabre la toma de datos.
        self.assertEqual(modos.siguiente(modos.CERRADA, modos.PIDE_DATO), modos.CERRADA)
        self.assertEqual(modos.siguiente(modos.ENVIADA, modos.PIDE_DATO), modos.ENVIADA)
        self.assertEqual(modos.siguiente(modos.CONTACTO, modos.PIDE_DATO), modos.CONTACTO)

    def test_la_pendiente_solo_existe_en_recogiendo(self):
        estado = _estado(modos.RECOGIENDO)
        estado["pendiente"] = {"campo": "medida", "texto": "¿Cuánto mide?", "retomas": 0}
        modos.aplicar(estado, modos.DATO_RECIBIDO)
        self.assertIsNotNone(estado["pendiente"])
        modos.aplicar(estado, modos.DESVIO_REPETIDO)  # se retomó una vez y se suelta
        self.assertEqual(estado["modo"], modos.EXPLORANDO)
        self.assertIsNone(estado["pendiente"])


# ---------------------------------------------------------------------------
# Estado único
# ---------------------------------------------------------------------------
class EstadoTests(SimpleTestCase):
    def test_sin_servicios_duplicados(self):
        estado = _estado()
        ce.agregar_servicio(estado, "pintar la sala", ce.DICHO, "pintar la sala")
        ce.agregar_servicio(estado, "Pintar  la SALA", ce.DICHO, "pintar la sala")
        ce.agregar_servicio(estado, "pintura de la sala", ce.DICHO, "pintura de la sala")
        self.assertLessEqual(len(estado["servicios"]), 2)
        self.assertEqual(ce.clave_servicio("pintar la sala"), ce.clave_servicio("Pintar  la SALA"))

    def test_medida_lineal_se_reconoce(self):
        self.assertTrue(ce.es_lineal("arreglar la canal"))
        self.assertTrue(ce.es_lineal("cerca del lote"))
        self.assertFalse(ce.es_lineal("pintar la sala"))

    def test_texto_del_servicio_lineal_en_metros_de_largo(self):
        estado = _estado()
        s = ce.agregar_servicio(estado, "arreglar la canal", ce.DICHO, "canal")
        s["medida"] = ce.campo({"valor": 6.0, "unidad": "ml"}, ce.DICHO, "6 metros")
        texto = ce.texto_servicio(s)
        self.assertIn("6 metros de largo", texto)
        self.assertNotIn("m²", texto)
        self.assertNotIn(",", texto)  # una coma partiría el trabajo en dos en el flujo

    def test_para_modelo_sin_datos_de_contacto(self):
        estado = _estado()
        estado["general"]["telefono"] = ce.campo("+573001234567", ce.CONFIRMADO, "flujo")
        estado["general"]["correo"] = ce.campo("a@b.co", ce.CONFIRMADO, "flujo")
        carga = json.dumps(ce.para_modelo(estado))
        self.assertNotIn("3001234567", carga)
        self.assertNotIn("a@b.co", carga)
        self.assertEqual(ce.para_modelo(estado)["general"]["telefono"], "dado")


# ---------------------------------------------------------------------------
# Validador
# ---------------------------------------------------------------------------
class RespuestaVaciaN38Tests(SimpleTestCase):
    """N38: «vacía» = tras quitar relleno y cortesías no queda NINGUNA pregunta
    ni contenido. Se mide sobre el texto del modelo, antes de quitar la
    pregunta del flujo (ese descarte tiene su propio motivo)."""

    def test_definicion(self):
        from apps.chatbot.engine import registro_modelo as rm
        mensaje = "quiero pintar la sala"
        for texto in ("Perfecto.", "Te entiendo.", "¡Claro! Entendido, gracias.", "Hola."):
            with self.subTest(vacia=texto):
                self.assertTrue(rm.es_vacia(texto, mensaje))
        for texto in ("Perfecto. ¿Me compartes tu teléfono?", "Claro. ¿Cuántos metros mide?",
                      "Pintamos con vinilo lavable.", "Son unos 40 m²."):
            with self.subTest(no_vacia=texto):
                self.assertFalse(rm.es_vacia(texto, mensaje))

    def test_relleno_mas_pregunta_del_flujo_no_es_vacia(self):
        estado = _estado()
        estado["general"]["telefono"] = ce.campo("3001234567", ce.DICHO, "3001234567")
        for texto in ("Perfecto. ¿Me compartes tu teléfono?", "¡Perfecto! ¿En qué barrio o ciudad está la propiedad?"):
            with self.subTest(texto=texto):
                r = _validar(salida(texto), estado)
                self.assertNotIn(vd.RESPUESTA_VACIA, r.motivos)
                self.assertIn(vd.PREGUNTA_DEL_FLUJO, r.descartadas)
                self.assertTrue(r.ok, r.motivos)

    def test_solo_relleno_se_rechaza(self):
        r = _validar(salida("Perfecto."))
        self.assertEqual(r.motivos, [vd.RESPUESTA_VACIA])


class ValidadorRespuestaTests(SimpleTestCase):
    def test_salida_valida(self):
        r = _validar(salida("Con gusto te ayudo con la pintura de la sala.", "preguntar_dato", "medida",
                            [act("servicio", "pintar la sala", "pintar la sala")]))
        self.assertTrue(r.ok, r.motivos)
        self.assertEqual(r.actualizaciones[0]["valor"], "pintar la sala")

    def test_sin_json(self):
        self.assertEqual(_validar("No es JSON").motivos, [vd.SIN_JSON])

    def test_accion_no_permitida_se_corrige_y_al_final_se_normaliza(self):
        # N38: el texto lleva contenido; solo relleno («Hola.») sería
        # RESPUESTA_VACIA también tras normalizar (lo fija la última línea).
        con_contenido = "Hola. Te ayudo con la pintura de la sala."
        r = _validar(salida(con_contenido, "inventada"))
        self.assertFalse(r.ok)
        self.assertEqual(r.motivos, [vd.ACCION_INVALIDA])
        r = _validar(salida(con_contenido, "inventada"), ultimo_intento=True)
        self.assertTrue(r.ok, r.motivos)
        self.assertEqual(r.plan["accion"], "responder")
        self.assertIn(vd.ACCION_NORMALIZADA, r.descartadas)
        self.assertEqual(_validar(salida("Listo, te ayudo con la pintura de la sala.",
                                         "aceptar_y_avanzar")).plan["accion"], "responder")
        self.assertEqual(_validar(salida("Hola.", "inventada"), ultimo_intento=True).motivos, [vd.RESPUESTA_VACIA])
        self.assertEqual(_validar(salida("Chao.", "despedirse")).plan["accion"], "cerrar")
        # Las acciones de la ronda anterior (pedir_*) ya no existen: son proponer_cotizacion.
        for vieja in ("pedir_consentimiento", "pedir_ubicacion", "pedir_contacto"):
            self.assertNotIn(vieja, cmod.ACCIONES)
            self.assertEqual(vd.SINONIMOS_ACCION[vieja], "proponer_cotizacion")

    def test_acciones_del_modelo(self):
        self.assertEqual(set(cmod.ACCIONES),
                         {"responder", "preguntar_dato", "ofrecer_persona", "cerrar", "proponer_cotizacion"})
        self.assertEqual(set(cmod.CAMPOS_PREGUNTABLES),
                         {"servicio", "cantidad", "medida", "plazo", "espacio"})
        # En la fase de datos el modelo solo responde (el paso lo retoma la regla).
        self.assertEqual(cfg.acciones_permitidas(modos.EXPLORANDO, True), ("responder", "ofrecer_persona", "cerrar"))
        r = _validar(salida("Claro.", "preguntar_dato", "medida"), acciones=cfg.acciones_permitidas("x", True))
        self.assertIn(vd.ACCION_INVALIDA, r.motivos)

    def test_el_modelo_no_pregunta_barrio_ciudad_contacto_ni_referencia(self):
        # Conversación real (5-dic): pidió referencia y nombre antes de la
        # autorización. N14: el barrio o la ciudad tampoco se preguntan (se
        # anotan solo si el cliente los dice; el punto va en el mapa).
        estado = _estado()
        ce.agregar_servicio(estado, "arreglar el canal", ce.DICHO, "canal")
        r = _validar(salida("¡Perfecto! ¿En qué barrio o ciudad está la propiedad?"), estado)
        self.assertTrue(r.ok, r.motivos)
        self.assertNotIn("barrio", r.plan["respuesta"])
        self.assertIn(vd.PREGUNTA_DEL_FLUJO, r.descartadas)
        for campo in ("ubicacion", "telefono", "nombre", "correo", "referencia", "direccion"):
            with self.subTest(campo=campo):
                texto = "Perfecto, revisamos el canal en la visita."  # N38: con contenido (no relleno solo)
                r = _validar(salida(texto, "preguntar_dato", campo), estado)
                self.assertEqual(r.motivos, [vd.ACCION_INVALIDA])
                r = _validar(salida(texto, "preguntar_dato", campo), estado, ultimo_intento=True)
                self.assertTrue(r.ok, r.motivos)
                self.assertEqual(r.plan["accion"], "responder")
        for texto in ("Gracias. ¿Tienes alguna referencia cercana, como una calle?",
                      "Listo. ¿Me dejas tu nombre y número para que el técnico te contacte?",
                      "Bien. ¿Cuál es la dirección exacta?"):
            with self.subTest(texto=texto):
                r = _validar(salida(texto), estado)
                self.assertTrue(r.ok, r.motivos)
                self.assertNotIn("?", r.plan["respuesta"])
                self.assertIn(vd.PREGUNTA_DEL_FLUJO, r.descartadas)

    def test_proponer_cotizacion_exige_los_minimos(self):
        estado = _estado()
        r = _validar(salida("Listo.", "proponer_cotizacion"), estado)
        self.assertEqual(r.motivos, [vd.FALTAN_MINIMOS])
        # N14: el trabajo y la medida o la cantidad; el barrio o la ciudad, no.
        self.assertEqual(r.faltan, ["servicio", "medida"])
        correccion = vd.correccion(r.motivos, cfg.ACCIONES, r.faltan)
        self.assertNotIn("barrio", correccion)
        self.assertIn("proponer_cotizacion", correccion)
        s = ce.agregar_servicio(estado, "arreglar el canal", ce.DICHO, "canal")
        r = _validar(salida("Listo.", "proponer_cotizacion"), estado)
        self.assertEqual(r.faltan, ["medida"])
        # En el último intento, sin mínimos: se pregunta el que falta.
        r = _validar(salida("Listo.", "proponer_cotizacion"), estado, ultimo_intento=True)
        self.assertEqual((r.plan["accion"], r.plan["campo"]), ("preguntar_dato", "medida"))
        # Con la medida, sin barrio ni ciudad: válido.
        s["medida"] = ce.campo({"valor": 6.0, "unidad": "ml"}, ce.DICHO, "6 metros")
        r = _validar(salida("Listo.", "proponer_cotizacion"), estado)
        self.assertTrue(r.ok, r.motivos)
        self.assertNotIn("ubicacion", ce.para_modelo(estado)["ya_sabido"])
        # «No sé la medida» (pendiente de visita) cuenta como respondida.
        estado2 = _estado()
        s2 = ce.agregar_servicio(estado2, "repellar", ce.DICHO, "repellar")
        s2["medida"] = ce.campo({"valor": None, "unidad": None, "pendiente_visita": True}, ce.DICHO, "no se")
        self.assertTrue(_validar(salida("Listo.", "proponer_cotizacion"), estado2).ok)
        # Una cantidad también basta.
        estado3 = _estado()
        s3 = ce.agregar_servicio(estado3, "cambiar puertas", ce.DICHO, "puertas")
        s3["cantidad"] = ce.campo(3, ce.DICHO, "3 puertas")
        self.assertTrue(_validar(salida("Listo.", "proponer_cotizacion"), estado3).ok)

    def test_un_lugar_o_un_nombre_nunca_es_el_servicio(self):
        for valor, evidencia, mensaje in (("barrio alfonso lopez", "barrio alfonso lopez", "barrio alfonso lopez"),
                                          ("me llamo Ana", "me llamo Ana", "me llamo Ana")):
            with self.subTest(valor=valor):
                r = _validar(salida("Listo.", actualizaciones=[act("servicio", valor, evidencia)]), mensaje=mensaje)
                self.assertEqual(r.actualizaciones, [])
                self.assertIn(vd.TIPO_INVALIDO, r.descartadas)
        estado = _estado()
        estado["general"]["ubicacion"] = ce.campo("Francia Cauca", ce.DICHO, "Francia Cauca")
        r = _validar(salida("Listo.", actualizaciones=[act("servicio", "Francia Cauca", "Francia Cauca")]), estado,
                     mensaje="Francia Cauca")
        self.assertEqual(r.actualizaciones, [])

    def test_medida_en_metros_sin_asumir_m2(self):
        estado = _estado()
        ce.agregar_servicio(estado, "arreglar la puerta", ce.DICHO, "puerta")
        r = _validar(salida("Listo.", actualizaciones=[act("medida", 2, "dos metros", unidad="m")]), estado,
                     mensaje="es de dos metros")
        self.assertEqual(r.actualizaciones[0]["valor"], {"valor": 2.0, "unidad": "m"})

    def test_sin_respuesta(self):
        self.assertIn(vd.SIN_RESPUESTA, _validar(salida("")).motivos)
        self.assertIn(vd.SIN_RESPUESTA, _validar(salida("a" * 700)).motivos)

    def test_cifra_de_precio_no_aprobada(self):
        r = _validar(salida("Eso te sale en unos $ 350.000."))
        self.assertIn(vd.DATO_NO_APROBADO, r.motivos)

    def test_afirmacion_de_empresa_no_aprobada(self):
        r = _validar(salida("Tenemos garantía de 5 años en todo."))
        self.assertIn(vd.DATO_NO_APROBADO, r.motivos)
        r = _validar(salida("Tenemos garantía en todo."), datos_empresa=["Garantía: 3 meses sobre la mano de obra."])
        self.assertNotIn(vd.DATO_NO_APROBADO, r.motivos)

    def test_eco_de_datos_personales(self):
        for texto in ("Anoté tu celular 3001234567.", "Te escribo a ana@correo.com.", "Listo, [TELEFONO]."):
            with self.subTest(texto=texto):
                self.assertIn(vd.ECO_PERSONAL, _validar(salida(texto)).motivos)
        r = _validar(salida("Gracias, Mariana."), nombres=["Mariana"])
        self.assertIn(vd.ECO_PERSONAL, r.motivos)

    def test_pregunta_repetida(self):
        r = _validar(salida("Perdona. ¿Más o menos cuánto mide?"),
                     ultima_pregunta=vd.norm("¿Más o menos cuánto mide?"))
        self.assertIn(vd.PREGUNTA_REPETIDA, r.motivos)

    def test_pregunta_repetida_la_que_agrega_el_codigo(self):
        r = _validar(salida("Entendido.", "preguntar_dato", "medida"),
                     ultima_pregunta=vd.pregunta_final(conductor.PREGUNTAS["medida"]))
        self.assertIn(vd.PREGUNTA_REPETIDA, r.motivos)

    def test_dato_ya_sabido(self):
        estado = _estado()
        s = ce.agregar_servicio(estado, "pintar la sala", ce.DICHO, "pintar la sala")
        s["medida"] = ce.campo({"valor": 20.0, "unidad": "m2"}, ce.DICHO, "20 metros")
        r = _validar(salida("Bien.", "preguntar_dato", "medida"), estado)
        self.assertIn(vd.DATO_YA_SABIDO, r.motivos)
        r = _validar(salida("Bien. ¿Qué trabajo quieres hacer?"), estado)
        self.assertIn(vd.DATO_YA_SABIDO, r.motivos)

    def test_no_pregunta_lo_que_acaba_de_recibir(self):
        r = _validar(salida("Anoto 20 m². ¿Cuántos metros cuadrados son?", "responder", "",
                            [act("medida", 20, "20 metros", unidad="m2")]), mensaje="son 20 metros")
        self.assertIn(vd.DATO_YA_SABIDO, r.motivos)

    def test_pregunta_de_datos_sin_pendiente(self):
        for modo in (modos.CONTACTO, modos.ENVIADA, modos.CERRADA):
            with self.subTest(modo=modo):
                r = _validar(salida("Claro.", "preguntar_dato", "plazo"), _estado(modo))
                self.assertIn(vd.PREGUNTA_SIN_PENDIENTE, r.motivos)
                r = _validar(salida("Claro. ¿Más o menos cuánto mide?"), _estado(modo))
                self.assertIn(vd.PREGUNTA_SIN_PENDIENTE, r.motivos)
                # N14: una pregunta por el barrio o la ciudad la quita el validador.
                r = _validar(salida("Claro. ¿En qué barrio o ciudad es la obra?"), _estado(modo))
                self.assertIn(vd.PREGUNTA_DEL_FLUJO, r.descartadas)
                self.assertNotIn("barrio", r.plan["respuesta"])
                r = _validar(salida("Claro.", "proponer_cotizacion"), _estado(modo))
                self.assertIn(vd.PREGUNTA_SIN_PENDIENTE, r.motivos)

    def test_correccion_explica_cada_motivo(self):
        texto = vd.correccion([vd.PREGUNTA_REPETIDA, vd.DATO_NO_APROBADO])
        self.assertIn("rechazada", texto)
        self.assertIn(vd.EXPLICACIONES[vd.PREGUNTA_REPETIDA], texto)
        self.assertIn(vd.EXPLICACIONES[vd.DATO_NO_APROBADO], texto)


class ValidadorActualizacionesTests(SimpleTestCase):
    def test_sin_evidencia(self):
        r = _validar(salida("Bien.", actualizaciones=[act("medida", 30, "30 metros", unidad="m2")]),
                     mensaje="quiero pintar la sala")
        self.assertIn(vd.SIN_EVIDENCIA, r.descartadas)
        self.assertEqual(r.actualizaciones, [])

    def test_tipo_invalido(self):
        casos = [act("plazo", "mañana", "mañana"), act("zona", "centro", "centro"),
                 act("cantidad", 0.5, "media"), act("medida", "mucho", "mucho")]
        for a in casos:
            with self.subTest(campo=a["campo"]):
                r = _validar(salida("Bien.", actualizaciones=[a]), mensaje="mañana centro media mucho")
                self.assertIn(vd.TIPO_INVALIDO, r.descartadas)

    def test_medida_lineal_en_m2(self):
        estado = _estado()
        ce.agregar_servicio(estado, "arreglar la canal", ce.DICHO, "canal")
        r = _validar(salida("Bien.", actualizaciones=[act("medida", 6, "6 metros", unidad="m2")]), estado,
                     mensaje="son 6 metros")
        self.assertIn(vd.LINEAL_EN_M2, r.descartadas)
        r = _validar(salida("Bien.", actualizaciones=[act("medida", 6, "6 metros", unidad="ml")]), estado,
                     mensaje="son 6 metros")
        self.assertEqual(r.actualizaciones[0]["valor"], {"valor": 6.0, "unidad": "ml"})

    def test_no_se_las_medidas(self):
        r = _validar(salida("Tranquilo.", actualizaciones=[act("medida", "no_se", "no se")]),
                     mensaje="no se las medidas")
        self.assertTrue(r.actualizaciones[0]["valor"]["pendiente_visita"])

    def test_contacto_sin_consentimiento(self):
        r = _validar(salida("Bien.", actualizaciones=[act("nombre", "Ana Gómez", "Ana Gómez")]),
                     mensaje="me llamo Ana Gómez")
        self.assertIn(vd.SIN_CONSENTIMIENTO, r.descartadas)

    def test_consentimiento_solo_por_reglas(self):
        r = _validar(salida("Bien.", actualizaciones=[act("consentimiento", True, "acepto")]), mensaje="acepto")
        self.assertIn(vd.SOLO_REGLAS, r.descartadas)

    def test_queja_no_avanza(self):
        r = _validar(salida("Tienes razón, perdona.", actualizaciones=[act("medida", 8, "ya te dije", unidad="m2")]),
                     mensaje="ya te dije", es_queja=True)
        self.assertIn(vd.QUEJA_NO_AVANZA, r.descartadas)
        self.assertEqual(r.actualizaciones, [])
        self.assertTrue(r.ok)  # la respuesta sí sirve; solo no avanza el paso


# ---------------------------------------------------------------------------
# Cliente del modelo: plazo, rotación y cortacircuitos
# ---------------------------------------------------------------------------
def _http(codigo: int) -> httpx.HTTPStatusError:
    peticion = httpx.Request("POST", "https://ejemplo.invalid/v1")
    return httpx.HTTPStatusError("error", request=peticion, response=httpx.Response(codigo, request=peticion))


class ModeloTests(SimpleTestCase):
    def setUp(self):
        circuito_modelo.reiniciar()
        self.n3 = {}
        circuito_modelo.fijar_sesion(self.n3)
        self.addCleanup(circuito_modelo.fijar_sesion, None)
        self.addCleanup(cmod.fijar_cliente, None)
        parche = mock.patch.object(cmod, "_modelos", return_value=["modelo-1", "modelo-2"])
        parche.start()
        self.addCleanup(parche.stop)

    def _seguidos(self) -> int:
        return int((self.n3.get("circuito") or {}).get("seguidos") or 0)

    def test_plazo_de_la_nube_entre_10_y_12(self):
        for valor, esperado in ((4, 10.0), (11, 11.0), (30, 12.0), ("x", 11.0)):
            with self.subTest(valor=valor), override_settings(LLM_CONDUCTOR_TIMEOUT_S=valor):
                self.assertEqual(cmod.plazo_nube(), esperado)

    def test_429_rota_al_otro_modelo_sin_fallo_del_circuito(self):
        vistos = []

        def cliente(sistema, usuario, modelo, plazo_s):
            vistos.append((modelo, plazo_s))
            if modelo == "modelo-1":
                raise _http(429)
            return '{"respuesta": "ok"}'

        cmod.fijar_cliente(cliente)
        with mock.patch.object(llm_cliente, "proveedor", return_value=llm_cliente.PROVEEDOR_NUBE):
            texto, motivo = cmod.llamar("{}")
        self.assertEqual(texto, '{"respuesta": "ok"}')
        self.assertIsNone(motivo)
        self.assertEqual([m for m, _ in vistos], ["modelo-1", "modelo-2"])
        self.assertTrue(all(10 <= p <= 12 for _, p in vistos))
        self.assertEqual(self._seguidos(), 0)

    def test_400_y_5xx_no_abren_el_circuito(self):
        for codigo in (400, 500, 503):
            with self.subTest(codigo=codigo):
                cmod.fijar_cliente(lambda *a, c=codigo: (_ for _ in ()).throw(_http(c)))
                with mock.patch.object(llm_cliente, "proveedor", return_value=llm_cliente.PROVEEDOR_NUBE):
                    texto, motivo = cmod.llamar("{}")
                self.assertIsNone(texto)
                self.assertEqual(motivo, f"http_{codigo}")
                self.assertEqual(self._seguidos(), 0)

    def test_dos_plazos_vencidos_registran_un_fallo(self):
        def cliente(*_args):
            raise llm_cliente.PlazoVencido("plazo")

        cmod.fijar_cliente(cliente)
        with mock.patch.object(llm_cliente, "proveedor", return_value=llm_cliente.PROVEEDOR_NUBE):
            texto, motivo = cmod.llamar("{}")
        self.assertIsNone(texto)
        self.assertEqual(motivo, "timeout")
        self.assertEqual(self._seguidos(), 1)

    def test_la_correccion_no_rota(self):
        vistos = []

        def cliente(sistema, usuario, modelo, plazo_s):
            vistos.append(modelo)
            raise llm_cliente.PlazoVencido("plazo")

        cmod.fijar_cliente(cliente)
        with mock.patch.object(llm_cliente, "proveedor", return_value=llm_cliente.PROVEEDOR_NUBE):
            cmod.llamar("{}", intentos=1)
        self.assertEqual(vistos, ["modelo-1"])

    def test_entrada_enmascara_datos_personales(self):
        carga = json.loads(cmod.entrada(_estado(), "mi celular es 3001234567 y soy Ana", [], [], nombres=["Ana"]))
        self.assertNotIn("3001234567", carga["MENSAJE"])
        self.assertIn("[TELEFONO]", carga["MENSAJE"])

    def test_leer_json_tolera_texto_alrededor(self):
        self.assertEqual(cmod.leer_json('Claro: {"a": 1} listo'), {"a": 1})
        self.assertIsNone(cmod.leer_json("sin json"))


# ---------------------------------------------------------------------------
# Flag y lista cerrada de reglas
# ---------------------------------------------------------------------------
class FlagTests(SimpleTestCase):
    def test_reglas_por_defecto_en_pruebas(self):
        self.assertFalse(conductor.en_modo_conductor())

    @override_settings(LLM_MODO="conductor")
    def test_conductor_activo_con_cliente(self):
        self.assertTrue(conductor.en_modo_conductor())
        cmod.fijar_cliente(lambda *a: "{}")
        self.addCleanup(cmod.fijar_cliente, None)
        self.assertTrue(conductor.activo())


class ReglasTests(TestCase):
    def setUp(self):
        session = ChatSession.objects.create()
        self.sesion = router._cargar_sesion_fsm(session)

    def regla(self, texto: str, es_boton: bool = False, limpio: bool = False):
        return conductor.regla_del_turno(self.sesion, {}, texto, es_boton=es_boton, limpio=limpio)

    def test_lista_cerrada(self):
        self.assertEqual(self.regla("Cotizar", es_boton=True), "evento")
        self.assertEqual(self.regla("__franja__2026-12-07T08:00"), "evento")
        self.assertEqual(self.regla("ubicacion:2.4448,-76.6147"), "evento_mapa")
        self.assertEqual(self.regla("3001234567", limpio=True), "formato")
        self.assertEqual(self.regla("sí"), "si_no")
        self.assertEqual(self.regla("no"), "si_no")
        self.assertEqual(self.regla("quiero hablar con una persona"), "persona")
        self.assertEqual(self.regla("chao, gracias"), "despedida")
        # El saludo lo responde el modelo (la regla del saludo solo es red de seguridad).
        self.assertIsNone(self.regla("Hola"))

    def test_respuesta_corta_a_una_pregunta_del_modelo_va_al_modelo(self):
        capa = {"decision": {"intencion": "conductor"}}
        self.assertIsNone(conductor.regla_del_turno(self.sesion, capa, "no", es_boton=False, limpio=False))
        self.assertIsNone(conductor.regla_del_turno(self.sesion, capa, "barrio alfonso lopez", es_boton=False,
                                                    limpio=True))
        self.sesion.en_contacto = True  # pregunta del flujo: las reglas
        self.assertEqual(conductor.regla_del_turno(self.sesion, capa, "no", es_boton=False, limpio=False), "si_no")

    def test_no_hablo_mas_es_salida(self):
        self.assertEqual(self.regla("no hablo mas"), "salida")

    def test_texto_libre_va_al_modelo(self):
        for texto in ("ya te dije que son 6 metros", "¿y eso incluye la pintura?",
                      "no quiero que me llamen, sigamos por aquí", "son como 6 metros de canal"):
            with self.subTest(texto=texto):
                self.assertIsNone(self.regla(texto))


# ---------------------------------------------------------------------------
# Reintento, red de seguridad e invariantes I1–I4 (modo conductor)
# ---------------------------------------------------------------------------
PINTAR = "quiero pintar la sala de mi casa"
SERVICIO = salida("Con gusto te ayudo con la pintura de la sala.", "preguntar_dato", "medida",
                  [act("servicio", "pintar la sala", "pintar la sala")])


def _estado_cliente(cliente) -> dict:
    sesion = router._cargar_sesion_fsm(ChatSession.objects.get(session_id=cliente.session_id))
    return ce.de_capa(sesion.capa)


class TurnoConductorTests(TestCase):
    def test_reintento_con_la_correccion(self):
        guion = {PINTAR: [salida("Te sale en $ 400.000."), SERVICIO]}
        with motor.entorno("ninguno") as modelo, activo(guion) as falso:
            c = motor.Cliente(self, modelo)
            t = c.di(PINTAR)
        self.assertEqual(falso.llamadas, 2)
        self.assertIn("CORRECCION", falso.entradas[1])
        self.assertNotIn("400", t["reply"])
        self.assertIn("pintura de la sala", t["reply"])

    def test_dos_rechazos_van_a_la_red_de_seguridad(self):
        guion = {PINTAR: [salida("Te sale en $ 400.000."), salida("Son $ 500.000.")]}
        with motor.entorno("ninguno") as modelo, activo(guion) as falso:
            c = motor.Cliente(self, modelo)
            t = c.di(PINTAR)
        self.assertEqual(falso.llamadas, 2)
        # N14: un texto por motivo («no te entendí» solo si falló la comprensión).
        self.assertEqual(t["reply"], cfg.DATO_SIN_CONFIRMAR)
        motivos = {r["motivo"] for r in _estado_cliente(c)["rechazos"]}
        self.assertIn(vd.DATO_NO_APROBADO, motivos)

    def test_modelo_caido_va_a_la_red_de_seguridad(self):
        guion = {PINTAR: llm_cliente.PlazoVencido("plazo")}
        with motor.entorno("ninguno") as modelo, activo(guion) as falso:
            c = motor.Cliente(self, modelo)
            t = c.di(PINTAR)
        self.assertEqual(falso.llamadas, 2)  # un intento y un reintento (nube)
        # N18 (Parte 4.1): el turno sigue por las reglas; nunca «escríbelo de nuevo».
        self.assertNotEqual(t["reply"], cfg.RED_MODELO_CAIDO)
        self.assertIn("pintar", t["reply"].lower())
        self.assertTrue(t["motivo_detallado"].startswith("respaldo_por_timeout"))

    def test_i1_no_pide_lo_que_ya_sabe(self):
        pide_servicio = salida("Bien. ¿Qué trabajo quieres hacer?")
        # N45 (7): «¿cuánto tarda?» ya lo responden las reglas; otra pregunta libre va al modelo.
        guion = {PINTAR: SERVICIO, "y que colores manejan": [pide_servicio, pide_servicio]}
        with motor.entorno("ninguno") as modelo, activo(guion):
            c = motor.Cliente(self, modelo)  # el arnés verifica I1–I4 en cada turno
            c.di(PINTAR)
            t = c.di("y que colores manejan")
        self.assertFalse(vd.PIDE_CAMPO["servicio"].search(vd.pregunta_final(t["reply"])))
        self.assertIn(vd.DATO_YA_SABIDO, {r["motivo"] for r in _estado_cliente(c)["rechazos"]})

    def test_i2_no_repite_la_pregunta_seguida(self):
        repite = salida("Claro, es por la pintura.", "preguntar_dato", "medida")
        bien = salida("Claro, es por la pintura de la sala; las medidas se toman en la visita si no las sabes.")
        guion = {PINTAR: SERVICIO, "para que me preguntas eso": [repite, bien]}
        with motor.entorno("ninguno") as modelo, activo(guion) as falso:
            c = motor.Cliente(self, modelo)
            primera = c.di(PINTAR)
            t = c.di("para que me preguntas eso")
        self.assertEqual(falso.llamadas, 3)
        self.assertFalse(vd.misma_pregunta(vd.pregunta_final(primera["reply"]), vd.pregunta_final(t["reply"])))
        self.assertIn(vd.PREGUNTA_REPETIDA, {r["motivo"] for r in _estado_cliente(c)["rechazos"]})

    def test_i3_disculpa_sin_repetir_la_pregunta(self):
        disculpa = salida("Perdona. " + conductor.PREGUNTAS["medida"])
        bien = salida("Tienes razón, perdona. Si no sabes la medida, la tomamos en la visita.")
        guion = {PINTAR: SERVICIO, "ya te dije que no se": [disculpa, bien]}
        with motor.entorno("ninguno") as modelo, activo(guion):
            c = motor.Cliente(self, modelo)
            c.di(PINTAR)
            t = c.di("ya te dije que no se")
        self.assertIn("perdona", t["reply"].lower())
        self.assertFalse(vd.PIDE_CAMPO["medida"].search(vd.pregunta_final(t["reply"])))

    def test_i4_segunda_molestia_ofrece_una_persona(self):
        guion = {PINTAR: SERVICIO,
                 "no me estas entendiendo": salida("Perdona, te explico de otra forma: la medida la tomamos en "
                                                   "la visita."),
                 "no me entiendes nada": salida("Tienes razón, perdona.")}
        with motor.entorno("ninguno") as modelo, activo(guion):
            c = motor.Cliente(self, modelo)
            c.di(PINTAR)
            c.di("no me estas entendiendo")
            t = c.di("no me entiendes nada")
        con_persona = "persona" in t["reply"].lower() or any("persona" in (b or "").lower()
                                                              for b in t["botones"])
        self.assertTrue(con_persona, t)


class RedDeSeguridadTests(TestCase):
    def test_modelo_caido_sigue_por_las_reglas(self):
        # N18 (Parte 4.1): con el modelo caído el turno lo atienden las reglas
        # (antes: RED_MODELO_CAIDO «¿me lo escribes de nuevo?»).
        caido = llm_cliente.PlazoVencido("plazo")
        guion = {"barrio alfonso lopez": caido, "Francia Cauca": caido}
        with motor.entorno("ninguno") as modelo, activo(guion):
            c = motor.Cliente(self, modelo)
            for texto in ("barrio alfonso lopez", "Francia Cauca"):
                t = c.di(texto)
                self.assertNotEqual(t["reply"], cfg.RED_MODELO_CAIDO)
                self.assertNotIn("de nuevo", t["reply"].lower())
                self.assertTrue(t["motivo_detallado"].startswith("respaldo_por_timeout"))

    def test_saludo_con_el_modelo_caido(self):
        with motor.entorno("ninguno") as modelo, activo({"Hola": llm_cliente.PlazoVencido("plazo")}):
            t = motor.Cliente(self, modelo).di("Hola")
        self.assertNotEqual(t["reply"], cfg.RED_MODELO_CAIDO)
        self.assertIn("hola", t["reply"].lower())


class FaseDatosTests(TestCase):
    def setUp(self):
        cd.reiniciar()
        self.addCleanup(cd.reiniciar)

    def test_orden_consentimiento_nombre_telefono_correo_mapa(self):
        sesion = router._cargar_sesion_fsm(ChatSession.objects.create())
        with activo({}):
            campos = [c for c, _ in router._manager._campos_contacto_efectivos(sesion)]
        self.assertEqual(campos[:4], ["nombre", "celular", "email", "ubicacion"])
        for dato in ("area_m2", "plazo_dias", "observaciones", "perfil_cliente"):
            self.assertNotIn(dato, campos)
        # En modo «reglas» el orden de siempre no cambia.
        campos = [c for c, _ in router._manager._campos_contacto_efectivos(sesion)]
        self.assertEqual(campos[0], "ubicacion")

    def test_extraer_y_enmascarar_antes_del_consentimiento(self):
        texto, datos = cd.extraer("vivo en Villa Camila, me llamo Ana y mi celular es 3001112233")
        self.assertEqual(datos, {"nombre": "Ana", "celular": "+573001112233"})
        self.assertNotIn("Ana", texto)
        self.assertNotIn("3001112233", texto)
        self.assertIn("Villa Camila", texto)
        _, datos = cd.extraer("queda en la Carrera 9 # 4-35")
        self.assertEqual(datos, {"referencia": "Carrera 9 # 4-35"})

    def test_valor_del_paso_por_formato(self):
        self.assertEqual(cd.valor_del_paso(None, "nombre", "me llamo Ana Ruiz"), "Ana Ruiz")
        self.assertIsNone(cd.valor_del_paso(None, "nombre", "ana@ejemplo.com"))
        self.assertIsNone(cd.valor_del_paso(None, "nombre", "no tengo correo"))
        self.assertIsNone(cd.valor_del_paso(None, "telefono", "¿cuánto demora la visita?"))
        self.assertEqual(cd.valor_del_paso(None, "telefono", "es el 300 111 2233"), "+573001112233")
        self.assertEqual(cd.valor_del_paso(None, "correo", "ana@ejemplo.com"), "ana@ejemplo.com")
        self.assertEqual(cd.valor_del_paso(None, "referencia", "no"), "no")

    def test_campos_sin_preguntas_controla_los_pasos_cerrados(self):
        self.assertTrue(cd.es_cerrado("consentimiento"))
        self.assertTrue(cd.es_cerrado("ubicacion"))
        self.assertTrue(cd.es_cerrado("municipio"))  # la confirmación del punto va con el mapa
        self.assertFalse(cd.es_cerrado("telefono"))
        with mock.patch.object(cfg, "CAMPOS_SIN_PREGUNTAS", ("consentimiento", "telefono")):
            self.assertTrue(cd.es_cerrado("telefono"))
            self.assertFalse(cd.es_cerrado("ubicacion"))

    def test_retenidos_solo_en_memoria_y_se_descartan(self):
        cd.fijar_sesion("conversacion-falsa")
        cd.retener(nombre="Ana", celular="+573001112233")
        self.assertEqual(cd.retenidos()["nombre"], "Ana")
        cd.descartar()
        self.assertEqual(cd.retenidos(), {})
