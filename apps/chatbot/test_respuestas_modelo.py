# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_respuestas_modelo.py
# -----------------------------------------------------------------------------
# PRUEBAS de la segunda ronda de correcciones (dic-2026, pruebas con jurado):
#   1. "Necesito una reja..." al iniciar -> trabajo especial directo.
#   2. "Hola, ¿qué servicios ofreces?" -> se responde la pregunta, no solo
#      la bienvenida.
#   3. Rangos "entre $X y $Y" (no "$X – $Y", se leía como resta).
#   4. Botones que se entienden solos ("No, quiero otro servicio").
#   5. Segundo piso: pregunta -> asesor con contexto; "solo quiero..." ->
#      trabajo especial sin menús.
#   6. Lo que no es una opción lo responde el MODELO con el contexto del
#      paso (antes "No reconocí esa opción" / el menú otra vez).
#   7. Paquetes (cocina/baño integral): ¿completo o solo una parte?
#   8. Datos (y medidas) corregibles solo al final, en el resumen.
#   9. El asesor responde con el contexto de la cotización y, si no cuadra,
#      "eso se cuadra en la visita" (revisor de coherencia).
# El asesor IA se simula (no necesita Ollama).
# Correr: python manage.py test apps.chatbot.test_respuestas_modelo
#         python -m pytest apps/chatbot/test_respuestas_modelo.py -q
# =============================================================================
"""Pruebas de la segunda ronda de correcciones del chatbot. Ver guía arriba."""

import unittest

from apps.chatbot.engine import idea_primero, preguntas_turno
from apps.chatbot.engine.rules import regex_validators as rv
from apps.chatbot.engine.rules.conversation_manager import (
    PREFERENCIA_SOLO_MANO_OBRA, SENTINEL_ACEPTO_DATOS, SENTINEL_CONFIRMAR_RESUMEN, SENTINEL_CORREGIR_DATO,
    SENTINEL_IR_COTIZACION, SENTINEL_PAQUETE_COMPLETO, SENTINEL_PAQUETE_PARTE, SENTINEL_SEGUIMOS,
    SENTINEL_TEMA_NO, SENTINEL_TEMA_SI, ConversationManager, SesionChat,
)
from apps.chatbot.engine.rules.nlp_engine import clasificar_intencion
from apps.chatbot.test_mejoras_conversacion import Chat


class _ConChat(unittest.TestCase):
    def setUp(self):
        self.chat = Chat()

    def tearDown(self):
        self.chat.cerrar()

    def etiquetas(self):
        return [o["label"] for o in (self.chat.ultimo.get("options") or [])]

    def contexto_ia(self):
        return self.chat.ia.call_args.kwargs.get("contexto") or ""


class TestRangosEnPalabras(unittest.TestCase):

    def test_rango_del_sistema(self):
        self.assertEqual(rv.formatear_rango_cop({"min": 1000000, "max": 2000000}),
                         "entre $1.000.000 y $2.000.000")
        self.assertEqual(rv.formatear_rango_cop({"min": 70000, "max": 70000}), "$70.000")

    def test_rango_escrito_por_el_modelo(self):
        self.assertEqual(rv.rangos_en_palabras("Cuesta $1.000.000 - $2.000.000."),
                         "Cuesta entre $1.000.000 y $2.000.000.")
        self.assertEqual(rv.rangos_en_palabras("de 55.000 – 80.000 por m²"), "entre $55.000 y $80.000 por m²")
        for intacto in ("Carrera 9 # 4-35", "de 3-4 días", "entre 2025-2026"):
            self.assertEqual(rv.rangos_en_palabras(intacto), intacto)


class TestSaludoConPregunta(unittest.TestCase):

    def test_saludo_mas_pregunta_no_es_solo_saludo(self):
        self.assertNotEqual(clasificar_intencion("Hola que servicios me ofreces").nombre, "saludo")
        self.assertNotEqual(clasificar_intencion("Buenas tardes, ¿cuánto cuesta el estuco?").nombre, "saludo")

    def test_saludo_solo_o_cortesia_sigue_siendo_saludo(self):
        for texto in ("hola", "Hola, buenas tardes", "hola como estas", "buenos días, qué tal"):
            self.assertEqual(clasificar_intencion(texto).nombre, "saludo", texto)

    def test_gracias_con_pregunta_no_es_despedida(self):
        self.assertNotEqual(clasificar_intencion("gracias, ¿y cuánto cuesta el estuco?").nombre, "despedida")
        self.assertEqual(clasificar_intencion("muchas gracias").nombre, "despedida")


class TestRespuestaAlSaludoConPregunta(_ConChat):

    def test_responde_el_asesor_no_la_bienvenida(self):
        r = self.chat.di("Hola que servicios me ofreces")
        self.assertTrue(r["reply"].startswith("Respuesta simulada."))
        self.assertNotIn("Soy el asistente virtual", r["reply"])


class TestDescripcionDirecta(_ConChat):

    def test_reja_al_iniciar_va_directo_a_trabajo_especial(self):
        r = self.chat.di("Necesito un reja en hierro de 12 metros")
        self.assertIn("trabajo especial", r["reply"])
        # Ajuste: el trabajo especial se anota de una vez con sus palabras
        # (antes pedía "Agregarlo a mi solicitud"); se sigue con el paso de
        # agregar otro servicio o ir a la cotización.
        especiales = [s for s in self.chat.st["servicios_acumulados"] if s.get("personalizado")]
        self.assertEqual(len(especiales), 1)
        self.assertIn("reja", especiales[0]["descripcion_cliente"].lower())
        self.assertIn("Ir a la cotización", self.etiquetas())
        self.assertNotIn("¿Qué tipo de proyecto", r["reply"])
        self.chat.ia.assert_not_called()

    def test_segundo_piso_pregunta_la_responde_el_asesor_con_contexto(self):
        r = self.chat.di("que me puedes ofrecer para el segundo piso de una casa")
        self.assertIn("piso adicional", self.contexto_ia())
        self.assertIn("trabajo especial", r["reply"])
        self.assertNotIn("pisos, paredes o pintura", r["reply"])  # "segundo PISO" no es pisos

    def test_solo_quiero_el_segundo_piso_no_muestra_el_menu(self):
        self.chat.di("que me puedes ofrecer para el segundo piso de una casa")
        r = self.chat.di("Solo quiero construir el segundo piso de mi casa")
        self.assertIn("trabajo especial", r["reply"])
        self.assertNotIn("¿Qué tipo de proyecto", r["reply"])

    def test_servicio_del_catalogo_descrito_va_a_lo_que_entendi(self):
        r = self.chat.di("quiero instalar un mesón en granito en la cocina")
        # Ajuste: la confirmación tiene variantes ("Entendí esto:" / "Esto es
        # lo que entendí:"); se comprueba el servicio y los botones.
        self.assertIn("Instalación de mesón en granito", r["reply"])
        self.assertEqual(self.etiquetas(), ["Sí, es eso", "Es otra cosa"])

    def test_quiero_cotizar_a_secas_abre_la_pregunta_abierta(self):
        # Ajuste (E2): "Quiero cotizar" ya no muestra el árbol: pregunta qué
        # quiere hacer, con dos ejemplos y el atajo a la lista.
        r = self.chat.di("quiero cotizar")
        self.assertNotIn("¿Qué tipo de proyecto", r["reply"])
        self.assertEqual(r["reply"].count("«"), 2)
        self.assertEqual(self.etiquetas(), ["Ver lista de servicios"])
        r = self.chat.di(idea_primero.SENT_LISTA)
        self.assertIn("¿Qué tipo de proyecto", r["reply"])


class TestEtiquetasClaras(_ConChat):

    def test_confirmacion_de_tema(self):
        self.chat.di("qué tipo de cerámica recomiendan para un baño")
        self.chat.di("quiero cotizarlo")
        self.assertEqual(self.etiquetas(), ["Sí, es eso", "No, quiero otro servicio"])

    def test_confirmacion_de_lo_que_conto(self):
        self.chat.di("cuánto me cuesta cambiar la cerámica de un baño de 3 por 2?")
        self.chat.di("quiero cotizarlo")
        self.assertEqual(self.etiquetas(), ["Sí, cotizar eso", "No, quiero otro servicio"])
        self.assertEqual([o["value"] for o in self.chat.ultimo["options"]], [SENTINEL_TEMA_SI, SENTINEL_TEMA_NO])


class TestLoQueNoEsUnaOpcionLoRespondeElModelo(_ConChat):

    def test_no_es_eso_en_el_menu_de_categorias(self):
        # dic-2026 (capa de intención, N2): un texto que no es pregunta ni
        # idea ni una opción es "ambigua": se responde con UNA pregunta de
        # aclaración (sin repetir el menú ni "No reconocí") en vez de pasarlo
        # al asesor, que contestaba sin saber qué buscaba el cliente.
        # Ajuste (E2): al menú de categorías se llega con "Ver lista de servicios".
        menu = self.chat.di("quiero cotizar", idea_primero.SENT_LISTA)["reply"]
        r = self.chat.di("no es construccion nueva de cero")
        self.assertNotIn("No reconocí", r["reply"])
        self.assertNotIn("¿Qué tipo de proyecto tienes en mente?", r["reply"])
        self.assertNotEqual(r["reply"], menu)
        self.assertIn("?", r["reply"])  # pregunta de aclaración
        # Las opciones siguen a la mano. Ajuste (E3): máximo 6 por pantalla,
        # el resto con "Ver más"; "Otra cosa" lleva a la pregunta abierta.
        self.assertIn("Pisos, paredes y pintura", self.etiquetas())
        self.assertIn("Ver más", self.etiquetas())
        self.assertIn("Otra cosa", self.etiquetas())
        self.chat.ia.assert_not_called()
        self.assertTrue(self.chat.st["en_arbol"])

    def test_texto_libre_en_mas_info_va_al_modelo_con_el_servicio(self):
        self.chat.di("quiero cotizar", "plomeria_electricidad", "13a")
        self.assertEqual(self.chat.st["arbol_paso"], "mas_info")
        r = self.chat.di("solo necesito la informacion de los materiales para el baño en si")
        self.assertTrue(r["reply"].startswith("Respuesta simulada."))
        self.assertNotIn("No reconocí", r["reply"])
        self.assertIn("Instalación de sanitario", self.contexto_ia())
        self.assertEqual(self.chat.st["arbol_paso"], "mas_info")

    def test_seguimos_escrito_avanza(self):
        self.chat.di("quiero cotizar", "plomeria_electricidad", "13a")
        self.chat.di("sí, sigamos")
        self.assertEqual(self.chat.st["arbol_paso"], "agregar_servicio")

    def test_preferencia_escrita(self):
        self.chat.di("quiero cotizar", "pisos_paredes_pintura", "1", "2", "20")
        self.assertEqual(self.chat.st["arbol_paso"], "preferencia_precio")
        self.chat.di("solo la mano de obra")
        self.assertEqual(self.chat.st["arbol_resultado"]["preferencia_precio"], "solo_mano_obra")

    def test_pregunta_en_autorizacion_la_responde_el_modelo(self):
        self.chat.di("quiero cotizar", "plomeria_electricidad", "13a", "__seguimos__", "__ir_cotizacion__")
        # Ajuste (N1): "¿para qué mi correo?" tiene una explicación fija
        # (preguntas_turno.EXPLICACIONES); el modelo responde las preguntas
        # que no la tienen.
        r = self.chat.di("para que necesitan mi correo")
        self.assertTrue(r["reply"].startswith(preguntas_turno.EXPLICACIONES["email"]))
        self.assertEqual(self.chat.ia.call_count, 0)
        self.assertIn("¿Autorizas", r["reply"])
        r = self.chat.di("¿qué marcas de grifería manejan?")
        self.assertTrue(r["reply"].startswith("Respuesta simulada."))
        self.assertIn("¿Autorizas", r["reply"])
        self.assertEqual(self.chat.st["arbol_paso"], "autorizacion_datos")


class TestPaquetes(_ConChat):

    def _hasta_paquete_cocina(self):
        return self.chat.di("quiero cotizar", "bano_cocina_integral", "23")

    def test_paquete_pregunta_si_es_completo_y_dice_que_puede_incluir(self):
        r = self._hasta_paquete_cocina()
        self.assertIn("Puede incluir", r["reply"])
        self.assertIn("muebles", r["reply"])
        self.assertEqual(self.etiquetas()[:2], ["Sí, el paquete completo", "Solo una parte del paquete"])
        self.assertIsNone(self.chat.st["arbol_resultado"])  # todavía no se agregó

    def test_paquete_completo_sigue_como_siempre(self):
        self._hasta_paquete_cocina()
        self.chat.di(SENTINEL_PAQUETE_COMPLETO)
        self.assertEqual(self.chat.st["arbol_paso"], "preferencia_precio")

    def test_solo_una_parte_busca_ese_servicio(self):
        self._hasta_paquete_cocina()
        self.chat.di(SENTINEL_PAQUETE_PARTE)
        r = self.chat.di("solo los muebles")
        # Ajuste: la confirmación tiene variantes; se comprueban el servicio y los botones.
        self.assertIn("muebles a medida", r["reply"])
        self.assertEqual(self.etiquetas(), ["Sí, es eso", "Es otra cosa"])
        self.assertNotIn("Remodelación integral de cocina", r["reply"])

    def test_escribir_la_parte_directamente(self):
        self._hasta_paquete_cocina()
        r = self.chat.di("solo los muebles de la cocina")
        self.assertIn("muebles a medida", r["reply"])

    def test_volver_desde_el_paquete_regresa_al_menu(self):
        self._hasta_paquete_cocina()
        self.chat.di("__volver__")
        self.assertEqual(self.chat.st["arbol_paso"], "servicio")
        self.assertIsNone(self.chat.st["idea"])


# ---------------------------------------------------------------------------
# Tercera ronda (dic-2026): datos corregibles al final y respuestas con el
# contexto de la cotización (o "eso se cuadra en la visita").
# ---------------------------------------------------------------------------
DIRECCION = "Carrera 9 # 4-35, barrio Valencia"


class TestCorregirAlFinal(unittest.TestCase):
    """Cerámica por m² (20 m², solo mano de obra) hasta el resumen."""

    def setUp(self):
        self.cm, self.sesion = ConversationManager(), SesionChat()
        self.di("quiero cotizar", "pisos_paredes_pintura", "1", "2", "20", PREFERENCIA_SOLO_MANO_OBRA)

    def di(self, *mensajes):
        r = None
        for m in mensajes:
            r = self.cm.procesar_mensaje(self.sesion, m)
        return r

    def test_cambiar_las_medidas_en_la_cotizacion_se_deja_para_el_final(self):
        r = self.di("quiero cambiar las medidas")
        self.assertIn("ahí podrás cambiar el área", r["respuesta"])
        self.assertNotEqual(r["estado"], "pregunta_rag", "respuesta fija, sin el modelo")
        self.assertEqual(self.sesion.arbol_paso, "mas_info", "sigue en el mismo paso")

    def test_medidas_del_arbol_se_corrigen_en_el_resumen_y_recalculan_el_precio(self):
        r = self.di(SENTINEL_SEGUIMOS, SENTINEL_IR_COTIZACION, SENTINEL_ACEPTO_DATOS, "__sin_mapa__",
                    "Popayán", "urbana", DIRECCION, "no", "2 meses", "no",
                    "Ana Torres", "3109876543", "ana@correo.com", "__perfil__propietario_vivienda")
        self.assertTrue(self.sesion.en_resumen)
        self.assertIn("• Área: 20 m²", r["respuesta"])
        r = self.di(SENTINEL_CORREGIR_DATO)
        self.assertIn("__corregir__area_m2", [o["value"] for o in r["options"]])
        self.di("__corregir__area_m2")
        r = self.di("30")
        servicio = self.sesion.servicios_acumulados[0]
        self.assertEqual(servicio["area_o_longitud"], 30)
        tarifa = servicio["precio_solo_mano_obra"]
        self.assertEqual(servicio["precio_total_solo_mano_obra"],
                         {"min": tarifa["min"] * 30, "max": tarifa["max"] * 30})
        self.assertIn("Con la nueva medida", r["respuesta"])
        self.assertIn("• Área: 30 m²", r["respuesta"])
        ficha = self.di(SENTINEL_CONFIRMAR_RESUMEN)["ficha_proyecto"]
        self.assertEqual(ficha["area_m2"], 30)

    def test_menu_de_ayuda_ya_no_ofrece_corregir(self):
        self.di(SENTINEL_SEGUIMOS, SENTINEL_IR_COTIZACION, SENTINEL_ACEPTO_DATOS, "__sin_mapa__", "Popayán")
        r = self.di("no te entiendo")
        self.assertNotIn("Corregir un dato", [o["label"] for o in r["options"]])
        self.assertIn("lo corriges al final", r["respuesta"])


class TestModeloConContextoDeLaCotizacion(_ConChat):

    def _hasta_fase3(self):
        self.chat.di("quiero cotizar", "pisos_paredes_pintura", "1", "2", "20", "solo la mano de obra",
                     "__seguimos__", "__ir_cotizacion__", "__acepto_datos__", "__sin_mapa__", "Popayán", "urbana")

    def test_materiales_en_la_toma_de_datos_con_el_contexto(self):
        self._hasta_fase3()
        r = self.chat.di("¿qué materiales necesito comprar?")
        self.assertTrue(r["reply"].startswith("Respuesta simulada."))
        pregunta = self.chat.ia.call_args.args[0]
        self.assertIn("Cambio de cerámica", pregunta, "pregunta por SU servicio")
        contexto = self.contexto_ia()
        self.assertIn("20 m²", contexto)
        self.assertIn("los materiales los compra el cliente", contexto)
        self.assertNotIn("Ana", contexto)

    def test_boton_materiales_con_el_contexto(self):
        self.chat.di("quiero cotizar", "pisos_paredes_pintura", "1", "2", "20", "solo la mano de obra")
        self.chat.di("__materiales__")
        self.assertIn("los materiales los compra el cliente", self.contexto_ia())

    def test_mas_informacion_con_el_contexto(self):
        self.chat.di("quiero cotizar", "pisos_paredes_pintura", "1", "2", "20", "solo la mano de obra")
        self.chat.di("__mas_info__")
        self.assertIn("Cambio de cerámica", self.contexto_ia())


class _LLMFalso:
    def __init__(self, salida=None, error=None):
        self.salida, self.error = salida, error

    def invoke(self, _prompt):
        if self.error:
            raise self.error
        return type("Msg", (), {"content": self.salida})()


class TestRevisorDeCoherencia(unittest.TestCase):
    """chatbot_p8/src/rag_pipeline._revisar_coherencia (el modelo simulado)."""

    @classmethod
    def setUpClass(cls):
        import importlib
        import sys
        from django.conf import settings
        ruta = str(settings.BASE_DIR / "chatbot_p8")
        if ruta not in sys.path:
            sys.path.insert(0, ruta)
        cls.rag = importlib.import_module("src.rag_pipeline")

    def revisar(self, llm, respuesta="Necesitas cerámica, pegante y boquilla."):
        return self.rag._revisar_coherencia(llm, "Cambio de cerámica, solo mano de obra.", "docs",
                                            "¿qué materiales necesito?", respuesta)

    def test_mal_responde_que_se_cuadra_en_la_visita(self):
        self.assertEqual(self.revisar(_LLMFalso("MAL")), self.rag.MENSAJE_SE_CUADRA_EN_VISITA)
        self.assertIn("visita técnica", self.rag.MENSAJE_SE_CUADRA_EN_VISITA)

    def test_bien_deja_la_respuesta(self):
        self.assertEqual(self.revisar(_LLMFalso("BIEN")), "Necesitas cerámica, pegante y boquilla.")

    def test_si_el_revisor_falla_deja_la_respuesta(self):
        self.assertEqual(self.revisar(_LLMFalso(error=TimeoutError())), "Necesitas cerámica, pegante y boquilla.")

    def test_la_instruccion_pide_coherencia_y_el_mensaje_de_la_visita(self):
        self.assertIn("no te contradigas", self.rag.INSTRUCCION_CONTEXTO)
        self.assertIn(self.rag.MENSAJE_SE_CUADRA_EN_VISITA, self.rag.INSTRUCCION_CONTEXTO)


if __name__ == "__main__":
    unittest.main()
