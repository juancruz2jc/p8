# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA RÁPIDA DE ESTE ARCHIVO (para quien lo mantenga)
# -----------------------------------------------------------------------------
# Pruebas de las mejoras de conversación de diciembre de 2026 (reporte de
# pruebas con clientes). Cada clase corresponde a un punto del reporte:
#   1. Medidas en lenguaje natural ("6 metros de ancho por 12 de largo").
#   2. "No sé" en medidas/plazo -> pendiente para la visita técnica.
#   3. Preguntas abiertas en cualquier punto (no se convierten en menú).
#   4. Servicios que no están en el catálogo -> "trabajo especial".
#   5. Memoria de lo que el cliente contó al asesor ("necesidad").
#   6. Gancho del asesor cuando ya hay una solicitud en pausa.
#   7. Materiales cuando se elige "solo mano de obra".
#   8. Dudas después de registrar la solicitud.
#   9. Perfil inferido (ya no se pregunta).
# Cómo correrlas (no necesitan Ollama: el asesor se simula con un mock):
#   python manage.py test apps.chatbot.test_mejoras_conversacion
#   python -m pytest apps/chatbot/test_mejoras_conversacion.py -q
# Si cambias un texto que ve el cliente en conversation_manager.py, ajusta la
# aserción que lo busca aquí (se buscan fragmentos, no el texto completo).
# =============================================================================
"""Pruebas de las mejoras de conversación (dic-2026). Ver guía arriba."""

import json
import unittest
from unittest.mock import patch

from apps.chatbot.engine import capa_intencion
from apps.chatbot.engine import router as chatbot_router
from apps.chatbot.engine.rules import regex_validators as rv
from apps.chatbot.engine.rules.comprension_turno import parece_pregunta
from apps.chatbot.engine.rules.conversation_manager import (
    CAMPOS_CONTACTO, SENTINEL_AREA_NO_SE, SENTINEL_COSTO_TOTAL, SENTINEL_FIN_CONVERSACION,
    SENTINEL_IR_COTIZACION, SENTINEL_MATERIALES, SENTINEL_PERSONALIZADO_LISTA, SENTINEL_PERSONALIZADO_SI,
    SENTINEL_SEGUIMOS, SENTINEL_SEGUIR_SOLICITUD, SENTINEL_TEMA_SI, ConversationManager, SesionChat,
)
from apps.chatbot.engine.rules.nlp_engine import clasificar_intencion

SIN_MAPA = "__sin_mapa__"
DIRECCION = "Carrera 9 # 4-35, barrio Valencia"


class FakeSession:
    def __init__(self):
        self.mode = "intake"
        self.intake_state = {}
        self.puntaje = None
        self.nivel = ""


class Chat:
    """Conversación por el router con el asesor RAG simulado."""

    def __init__(self):
        self.session = FakeSession()
        self.parche = patch.object(chatbot_router.adapter, "get_response", return_value="Respuesta simulada.")
        self.ia = self.parche.start()
        self.ultimo = None

    def cerrar(self):
        self.parche.stop()

    def di(self, *mensajes):
        for mensaje in mensajes:
            self.session.intake_state = json.loads(json.dumps(self.session.intake_state))
            self.ultimo = chatbot_router.handle_message(self.session, mensaje)
        return self.ultimo

    @property
    def st(self):
        return self.session.intake_state

    def valores(self):
        return [o["value"] for o in (self.ultimo.get("options") or [])]


class _ConChat(unittest.TestCase):
    def setUp(self):
        self.chat = Chat()

    def tearDown(self):
        self.chat.cerrar()


def _manager():
    return ConversationManager()


def _hasta_area_ceramica(cm, sesion):
    for paso in ("quiero cotizar", "pisos_paredes_pintura", "1", "2"):  # cambio de cerámica, por m²
        r = cm.procesar_mensaje(sesion, paso)
    assert sesion.arbol_paso == "area"
    return r


# ---------------------------------------------------------------------------
# 1. Medidas en lenguaje natural
# ---------------------------------------------------------------------------
class TestMedidas(unittest.TestCase):

    def test_interpretar_medidas(self):
        casos = {
            "es una casa de 6 metros de ancho por 12 de largo": 72.0,
            "Un techo de 2 metros por 1.5": 3.0,
            "3x4": 12.0,
            "6 de ancho y 12 de largo": 72.0,
            "tres por cuatro": 12.0,
            "40 m2": 40.0,
        }
        for texto, area in casos.items():
            medidas = rv.interpretar_medidas(texto)
            self.assertEqual((medidas["tipo"], medidas["valor"]), ("area", area), texto)
        self.assertEqual(rv.interpretar_medidas("6 metros de ancho")["tipo"], "lado")
        self.assertEqual(rv.interpretar_medidas("un techo de 3 metros")["tipo"], "metros_sueltos")
        self.assertIsNone(rv.interpretar_medidas("2 baños y 3 cuartos"))
        self.assertIsNone(rv.interpretar_medidas("dentro de 2 meses"))

    def test_ancho_por_largo_en_el_arbol_no_es_el_primer_numero(self):
        cm, sesion = _manager(), SesionChat()
        _hasta_area_ceramica(cm, sesion)
        r = cm.procesar_mensaje(sesion, "es una casa de 6 metros de ancho por 12 de largo")
        self.assertEqual(sesion.arbol_resultado["area_o_longitud"], 72.0)  # antes daba 6
        self.assertIn("Calculé el área: 6 × 12 = 72 m²", r["respuesta"])

    def test_un_solo_lado_pide_el_otro(self):
        cm, sesion = _manager(), SesionChat()
        _hasta_area_ceramica(cm, sesion)
        r = cm.procesar_mensaje(sesion, "6 metros de ancho")
        self.assertEqual(sesion.arbol_paso, "area")
        self.assertIn("¿Y cuánto mide de largo?", r["respuesta"])
        cm.procesar_mensaje(sesion, "12")
        self.assertEqual(sesion.arbol_resultado["area_o_longitud"], 72.0)

    def test_metros_a_secas_pregunta_si_son_m2_o_un_lado(self):
        cm, sesion = _manager(), SesionChat()
        _hasta_area_ceramica(cm, sesion)
        r = cm.procesar_mensaje(sesion, "unos 6 metros")
        self.assertIn("¿Esos 6 metros son el área total", r["respuesta"])
        self.assertIn("__area__6", [o["value"] for o in r["options"]])  # "Son 6 m² en total"
        cm.procesar_mensaje(sesion, "4")
        self.assertEqual(sesion.arbol_resultado["area_o_longitud"], 24.0)

    def test_metro_lineal_no_multiplica(self):
        cm, sesion = _manager(), SesionChat()
        for paso in ("quiero cotizar", "plomeria_electricidad", "11"):  # tubería, por ml
            cm.procesar_mensaje(sesion, paso)
        r = cm.procesar_mensaje(sesion, "6 por 2")
        self.assertIn("metro lineal", r["respuesta"])
        cm.procesar_mensaje(sesion, "15 metros")
        self.assertEqual(sesion.arbol_resultado["area_o_longitud"], 15.0)

    def test_fase3_acepta_ancho_por_largo_y_un_lado(self):
        self.assertEqual(rv.validar_y_normalizar("area_m2", "6 por 12").valor_normalizado, 72.0)
        self.assertEqual(rv.validar_y_normalizar("area_m2", "45").valor_normalizado, 45.0)


# ---------------------------------------------------------------------------
# 2. "No sé" -> pendiente para la visita técnica
# ---------------------------------------------------------------------------
def _hasta_fase3(cm, sesion, servicio=("plomeria_electricidad", "13a")):
    for paso in ("quiero cotizar", *servicio, SENTINEL_SEGUIMOS, SENTINEL_IR_COTIZACION, "__acepto_datos__",
                 SIN_MAPA, "Popayán", "urbana", DIRECCION, "no"):
        r = cm.procesar_mensaje(sesion, paso)
    return r


class TestNoSe(unittest.TestCase):

    def test_no_se_en_el_arbol_deja_las_medidas_pendientes_y_no_da_total(self):
        cm, sesion = _manager(), SesionChat()
        _hasta_area_ceramica(cm, sesion)
        r = cm.procesar_mensaje(sesion, "no lo sé, ¿cuánto me costaría?")
        self.assertTrue(sesion.arbol_resultado["area_pendiente"])
        self.assertIn("las medidas quedan pendientes", r["respuesta"])
        self.assertIn("sin las medidas no puedo calcular un total", r["respuesta"])
        r = cm.procesar_mensaje(sesion, "solo_mano_obra")
        self.assertIn("todavía no tenemos las medidas", r["respuesta"])
        self.assertNotIn("total estimado es", r["respuesta"])

    def test_boton_no_se_las_medidas(self):
        cm, sesion = _manager(), SesionChat()
        r = _hasta_area_ceramica(cm, sesion)
        self.assertIn(SENTINEL_AREA_NO_SE, [o["value"] for o in r["options"]])
        cm.procesar_mensaje(sesion, SENTINEL_AREA_NO_SE)
        self.assertTrue(sesion.arbol_resultado["area_pendiente"])

    def test_pregunta_de_costo_sin_medidas_explica_por_que_no_hay_estimado(self):
        cm, sesion = _manager(), SesionChat()
        _hasta_area_ceramica(cm, sesion)
        cm.procesar_mensaje(sesion, "no sé")
        cm.procesar_mensaje(sesion, "solo_mano_obra")
        texto = cm.texto_costo_solicitud(sesion)
        self.assertIn("no te puedo dar un estimado del total", texto)
        self.assertIn("las medidas", texto)

    def test_no_se_area_y_plazo_en_fase3(self):
        cm, sesion = _manager(), SesionChat()
        _hasta_fase3(cm, sesion)
        r = cm.procesar_mensaje(sesion, "no tengo las medidas")
        self.assertIsNone(sesion.datos["area_m2"])
        self.assertIn("las medidas quedan pendientes", r["respuesta"])
        r = cm.procesar_mensaje(sesion, "no lo sé, ¿y cuánto me saldría?")
        self.assertIsNone(sesion.datos["plazo_dias"])
        self.assertEqual(sesion.datos["pendientes_visita"], ["area_m2", "plazo_dias"])
        self.assertIn("el plazo queda pendiente", r["respuesta"])
        self.assertIn("Instalación de sanitario", r["respuesta"])  # respondió el costo de su solicitud
        for paso in ("no", "Ana Torres", "3109876543", "ana@correo.com", "__perfil__propietario_vivienda"):
            r = cm.procesar_mensaje(sesion, paso)
        self.assertIn("• Área: pendiente para la visita técnica", r["respuesta"])
        self.assertIn("• Plazo: pendiente para la visita técnica", r["respuesta"])

    def test_un_lado_en_fase3_pide_el_otro(self):
        cm, sesion = _manager(), SesionChat()
        _hasta_fase3(cm, sesion)
        r = cm.procesar_mensaje(sesion, "6 metros de ancho")
        self.assertIn("¿Y cuánto mide de largo?", r["respuesta"])
        r = cm.procesar_mensaje(sesion, "12")
        self.assertEqual(sesion.datos["area_m2"], 72.0)
        self.assertIn("Calculé el área: 6 × 12 = 72 m²", r["respuesta"])

    def test_es_no_se_no_confunde_dudas(self):
        self.assertTrue(rv.es_no_se("la verdad no sé las medidas"))
        self.assertFalse(rv.es_no_se("no sé si el piso aguanta humedad"))
        self.assertFalse(rv.es_no_se("lo necesito cuanto antes"))


# ---------------------------------------------------------------------------
# 3. Preguntas abiertas en cualquier punto
# ---------------------------------------------------------------------------
class TestPreguntasAbiertas(_ConChat):

    def test_quiero_saber_no_abre_el_menu(self):
        self.assertNotEqual(clasificar_intencion("necesito saber si hacen pisos en porcelanato").nombre,
                            "iniciar_entrevista")
        self.assertEqual(clasificar_intencion("necesito cambiar el piso de la sala").nombre, "iniciar_entrevista")

    def test_parece_pregunta_sin_signos(self):
        self.assertTrue(parece_pregunta("y el porcelanato es mejor que la ceramica"))
        self.assertTrue(parece_pregunta("me puedes decir que materiales necesito"))
        self.assertFalse(parece_pregunta("lo necesito cuanto antes"))

    def test_pregunta_sin_signos_en_un_menu_la_responde_el_asesor_y_retoma(self):
        r = self.chat.di("quiero cotizar", "pisos_paredes_pintura",
                         "y el porcelanato es mejor que la ceramica para un baño")
        self.assertEqual(self.chat.ia.call_count, 1)
        self.assertIn("Respuesta simulada.", r["reply"])
        # Parte 3 (dic-2026): la pregunta del paso ya cerró el mensaje anterior;
        # en su lugar, una invitación abierta (los botones siguen a la vista).
        self.assertTrue("seguimos con tu cotización" in r["reply"]
                        or any(i in r["reply"] for i in capa_intencion.INVITACIONES), r["reply"])
        self.assertEqual(self.chat.st["arbol_paso"], "grupo")  # no perdió el hilo

    def test_pregunta_de_costo_con_servicios_usa_los_numeros_del_sistema(self):
        r = self.chat.di("quiero cotizar", "plomeria_electricidad", "13a", "¿y cuánto me saldría todo?")
        self.assertEqual(self.chat.ia.call_count, 0)  # nunca del LLM
        self.assertIn("Instalación de sanitario", r["reply"])
        # Parte 3 (dic-2026): la pregunta del paso ya cerró el mensaje anterior;
        # en su lugar, una invitación abierta (los botones siguen a la vista).
        self.assertTrue("seguimos con tu cotización" in r["reply"]
                        or any(i in r["reply"] for i in capa_intencion.INVITACIONES), r["reply"])


# ---------------------------------------------------------------------------
# 4. Trabajo especial (no está en el catálogo)
# ---------------------------------------------------------------------------
class TestTrabajoEspecial(unittest.TestCase):

    def test_reja_se_ofrece_como_trabajo_especial_y_se_agrega(self):
        cm, sesion = _manager(), SesionChat()
        for paso in ("quiero cotizar", "pisos_paredes_pintura"):
            cm.procesar_mensaje(sesion, paso)
        r = cm.procesar_mensaje(sesion, "pintar una reja")
        self.assertIn("no está en nuestra lista de precios", r["respuesta"])
        self.assertIn("WhatsApp", r["respuesta"])  # la cotización automática no aplica
        self.assertEqual([o["value"] for o in r["options"]][:2],
                         [SENTINEL_PERSONALIZADO_SI, SENTINEL_PERSONALIZADO_LISTA])
        r = cm.procesar_mensaje(sesion, SENTINEL_PERSONALIZADO_SI)
        self.assertIn("agregué a tu solicitud: *Pintar una reja*", r["respuesta"])
        servicio = sesion.servicios_acumulados[-1]
        self.assertTrue(servicio["personalizado"])
        r = cm.procesar_mensaje(sesion, SENTINEL_SEGUIMOS)
        r = cm.procesar_mensaje(sesion, SENTINEL_IR_COTIZACION)
        self.assertIn("Pintar una reja: se cotiza en la visita técnica", r["respuesta"])
        detalle = cm._generar_ficha_proyecto(sesion)["servicios_detalle"][0]
        self.assertTrue(detalle["personalizado"] and detalle["cotizacion_tras_visita"])
        self.assertEqual(detalle["descripcion_cliente"], "pintar una reja")

    def test_segundo_piso_explica_y_ofrece_ver_construccion(self):
        cm, sesion = _manager(), SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        cm.procesar_mensaje(sesion, "construccion_nueva")
        r = cm.procesar_mensaje(sesion, "quiero hacer un segundo piso")
        self.assertIn("combina varios trabajos", r["respuesta"])
        self.assertIn("Ver servicios de construcción", [o["label"] for o in r["options"]])
        r = cm.procesar_mensaje(sesion, SENTINEL_PERSONALIZADO_LISTA)
        self.assertEqual((sesion.arbol_categoria, sesion.arbol_paso), ("construccion_nueva", "grupo"))

    def test_volver_quita_el_trabajo_especial(self):
        cm, sesion = _manager(), SesionChat()
        for paso in ("quiero cotizar", "pisos_paredes_pintura", "pintar una reja", SENTINEL_PERSONALIZADO_SI):
            cm.procesar_mensaje(sesion, paso)
        cm.procesar_mensaje(sesion, "__volver__")
        self.assertEqual(sesion.servicios_acumulados, [])

    def test_idea_vaga_no_se_ofrece_como_trabajo(self):
        cm, sesion = _manager(), SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        r = cm.procesar_mensaje(sesion, "quiero hacer algo bonito en la casa de mi mamá para que quede como nueva")
        self.assertNotIn("trabajo especial", r["respuesta"])

    def test_texto_que_no_es_opcion_en_un_menu_ya_no_repite_el_menu_en_ciclo(self):
        cm, sesion = _manager(), SesionChat()
        cm.procesar_mensaje(sesion, "quiero cotizar")
        r = cm.procesar_mensaje(sesion, "cambiar el inodoro")
        self.assertNotIn("No reconocí esa opción", r["respuesta"])
        self.assertTrue(r["respuesta"].startswith("Entendí esto:"))


# ---------------------------------------------------------------------------
# 5. Necesidad: lo que el cliente contó al asesor se usa para cotizar
# ---------------------------------------------------------------------------
class TestNecesidad(_ConChat):

    def test_techo_de_3_por_4_se_recuerda_y_se_cotiza_sin_volver_a_elegir(self):
        r = self.chat.di("Cuanto me cuesta un techo para una zona de ropas de 3 metros por 4")
        # Ajuste (N1): una pregunta de precio se responde con la política de
        # precios (sin cifras) en vez de "Anoté lo que me contaste"; la medida
        # se sigue reconociendo y recordando para cotizar.
        self.assertIn("visita técnica", r["reply"])
        self.assertIn("Cotizar ese trabajo", r["reply"])
        self.assertIn("3 × 4 = 12 m²", r["reply"])
        r = self.chat.di("quiero cotizar")
        # Parte 1 (dic-2026): sin eco de la frase del cliente.
        self.assertIn("el trabajo que me contaste", r["reply"])
        r = self.chat.di(SENTINEL_TEMA_SI)
        self.assertIn("Retomo lo que me contaste", r["reply"])
        self.assertIn("__idea_servicio__construccion_nueva:12", self.chat.valores())  # cubierta
        self.chat.di("__idea_servicio__construccion_nueva:12")
        r = self.chat.di("__idea_confirmar__")
        self.assertIn("Usé el área que me diste (12 m²)", r["reply"])
        self.assertEqual(self.chat.st["arbol_resultado"]["area_o_longitud"], 12.0)

    def test_una_medida_suelta_pide_aclarar(self):
        r = self.chat.di("cuanto me cuesta poner un techo de 3 metros")
        self.assertIn("¿esos 3 metros son de ancho, de largo o el área total?", r["reply"])
        self.chat.di("y de 4 de largo")
        self.assertEqual(self.chat.st["necesidad"]["medida"]["valor"], 12.0)

    def test_no_repite_lo_anotado_en_cada_pregunta(self):
        self.chat.di("cuánto me cuesta cambiar la cerámica del baño")
        r = self.chat.di("aceptan pagos con tarjeta de crédito")
        self.assertNotIn("Anoté lo que me contaste", r["reply"])
        self.assertIsNotNone(self.chat.st["necesidad"])  # sigue guardada para cotizar

    def test_pregunta_informativa_no_crea_necesidad(self):
        self.chat.di("qué tipos de pintura manejan")
        self.assertIsNone(self.chat.st.get("necesidad"))


# ---------------------------------------------------------------------------
# 6. Gancho del asesor con una solicitud en pausa
# ---------------------------------------------------------------------------
class TestSolicitudEnPausa(_ConChat):

    def test_con_servicio_elegido_se_ofrece_seguir_y_no_se_pierde(self):
        self.chat.di("quiero cotizar", "plomeria_electricidad", "13a", SENTINEL_SEGUIMOS,
                     "__agregar_servicio__", "no_seguro")
        r = self.chat.di("qué tipo de sanitario me recomiendan")
        self.assertNotIn("¿Quieres saber cuánto te costaría", r["reply"])
        self.assertIn("seguimos con tu solicitud de *Instalación de sanitario (inodoro)*", r["reply"])
        self.assertEqual(self.chat.valores(), [SENTINEL_SEGUIR_SOLICITUD])
        r = self.chat.di("quiero cotizar")  # antes reiniciaba el árbol y borraba el servicio
        self.assertIn("Retomamos donde quedamos", r["reply"])
        self.assertEqual(len(self.chat.st["servicios_acumulados"]), 1)


# ---------------------------------------------------------------------------
# 7. Materiales con "solo mano de obra"
# ---------------------------------------------------------------------------
class TestMateriales(_ConChat):

    def test_solo_mano_de_obra_ofrece_materiales_y_pregunta_al_asesor(self):
        r = self.chat.di("quiero cotizar", "pisos_paredes_pintura", "1", "2", "20", "solo_mano_obra")
        self.assertIn("los materiales los consigues tú", r["reply"])
        self.assertIn(SENTINEL_MATERIALES, self.chat.valores())
        r = self.chat.di(SENTINEL_MATERIALES)
        pregunta = self.chat.ia.call_args.args[0]
        self.assertIn("materiales", pregunta)
        self.assertIn("Cambio de cerámica", pregunta)
        self.assertNotIn(SENTINEL_MATERIALES, self.chat.valores())  # una sola vez

    def test_con_materiales_no_lo_ofrece(self):
        self.chat.di("quiero cotizar", "pisos_paredes_pintura", "1", "2", "20", "con_materiales")
        self.assertNotIn(SENTINEL_MATERIALES, self.chat.valores())


# ---------------------------------------------------------------------------
# 8. Dudas después de registrar la solicitud
# ---------------------------------------------------------------------------
class TestTrasLaSolicitud(unittest.TestCase):

    def _finalizada(self):
        cm, sesion = _manager(), SesionChat()
        for paso in ("quiero cotizar", "pisos_paredes_pintura", "1", "2", "20", "solo_mano_obra", SENTINEL_SEGUIMOS,
                     SENTINEL_IR_COTIZACION, "__acepto_datos__", SIN_MAPA, "Popayán", "urbana", DIRECCION, "no",
                     "2 meses", "no", "Ana Torres", "3109876543", "ana@correo.com", "__perfil__propietario_vivienda", "__confirmar_resumen__"):
            r = cm.procesar_mensaje(sesion, paso)
        self.assertTrue(sesion.finalizada)
        return cm, sesion, r

    def test_al_registrar_invita_a_preguntar(self):
        _, _, r = self._finalizada()
        self.assertIn("¿Te queda alguna duda?", r["respuesta"])
        self.assertEqual([o["value"] for o in r["options"]],
                         [SENTINEL_COSTO_TOTAL, SENTINEL_MATERIALES, SENTINEL_FIN_CONVERSACION])

    def test_costo_total_materiales_faq_y_despedida(self):
        cm, sesion, _ = self._finalizada()
        r = cm.procesar_mensaje(sesion, SENTINEL_COSTO_TOTAL)
        self.assertIn("el total estimado de tu solicitud es", r["respuesta"])
        r = cm.procesar_mensaje(sesion, "¿qué materiales necesito?")
        self.assertEqual(r["estado"], "pregunta_rag")
        self.assertIn("Cambio de cerámica", r["pregunta_rag"])
        r = cm.procesar_mensaje(sesion, "¿qué garantía tienen?")
        self.assertIn("garantía", r["respuesta"].lower())
        self.assertNotIn("Tu solicitud ya fue registrada", r["respuesta"])
        r = cm.procesar_mensaje(sesion, SENTINEL_FIN_CONVERSACION)
        self.assertIn("Gracias por confiar en p8", r["respuesta"])
        self.assertIsNone(cm.opciones_estado_actual(sesion))
        r = cm.procesar_mensaje(sesion, "nueva")
        self.assertFalse(sesion.finalizada)

    def test_por_el_router_la_duda_va_al_asesor(self):
        chat = Chat()
        try:
            session = chat.session
            cm, sesion, _ = self._finalizada()
            session.intake_state = {campo: getattr(sesion, campo) for campo in chatbot_router._ESTADO_FIELDS}
            r = chat.di("y eso cuánto se demora en secar")
            self.assertEqual(chat.ia.call_count, 1)
            self.assertTrue(r["reply"].startswith("Respuesta simulada."))
            self.assertIn("¿Te ayudo con algo más?", r["reply"])
        finally:
            chat.cerrar()


# ---------------------------------------------------------------------------
# 9. Perfil inferido (no se pregunta)
# ---------------------------------------------------------------------------
class TestPerfilInferido(unittest.TestCase):

    def test_no_esta_en_la_fase3(self):
        self.assertNotIn("perfil", dict(CAMPOS_CONTACTO))

    def test_inferir_perfil(self):
        self.assertEqual(rv.inferir_perfil("soy maestro de obra")[0], "profesional")
        self.assertEqual(rv.inferir_perfil("somos una empresa de vigilancia")[0], "empresa")
        self.assertEqual(rv.inferir_perfil("es para mi casa")[0], "propietario")
        self.assertEqual(rv.inferir_perfil("solo estoy mirando precios")[0], "explorando")
        # Mencionar un colegio o un ingeniero NO es hablar de sí mismo.
        self.assertIsNone(rv.inferir_perfil("el ingeniero del colegio dijo que hay humedad"))

    def test_el_router_lo_infiere_en_cualquier_mensaje(self):
        chat = Chat()
        try:
            chat.di("hola, soy contratista y necesito precios de enchape")
            self.assertEqual(chat.st["perfil_inferido"]["valor"], "profesional")
        finally:
            chat.cerrar()
