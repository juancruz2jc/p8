# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_idea_cliente.py
# -----------------------------------------------------------------------------
# PRUEBAS de: 'Contar mi idea con mis palabras'.
# Correr: python manage.py test apps.chatbot.test_idea_cliente
# (las marcadas pytest: python -m pytest apps/chatbot/test_idea_cliente.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
"""
test_idea_cliente.py
====================
P5: "Contar mi idea con mis palabras". Extracción con reglas + LLM
(SIEMPRE simulado aquí), verificación de citas en el servidor, confirmación
y aplicación. Nada inventado pasa; nada sin confirmar se aplica.

    python manage.py test apps.chatbot.test_idea_cliente
"""
import json
import logging
import unittest
from unittest.mock import patch

from django.apps import apps as django_apps
from django.core import serializers
from django.test import TestCase, override_settings

from apps.chatbot import privacidad
from apps.chatbot.engine import router as chatbot_router

from apps.chatbot.engine.rules import idea_cliente as ic
from apps.chatbot.engine.rules.calificacion import calificar  # noqa: F401  (ver test de puntaje)
from apps.chatbot.engine.rules.conversation_manager import (
    CAMPOS_CONTACTO, MENSAJE_PIDE_AREA_IDEA, MENSAJE_PIDE_IDEA, SENTINEL_IDEA_CORREGIR_AREA, SENTINEL_IDEA_VER_MAS, SENTINEL_ACEPTO_DATOS, SENTINEL_CONFIRMAR_RESUMEN, SENTINEL_CONTAR_IDEA,
    SENTINEL_IDEA_CONFIRMAR, SENTINEL_IDEA_CORREGIR, SENTINEL_IR_COTIZACION, SENTINEL_SEGUIMOS, SENTINEL_SIN_MAPA,
    ConversationManager, SesionChat,
)
from apps.chatbot.engine.rules.servicios_catalogo import SENTINEL_VOLVER

SANITARIO = "plomeria_electricidad:13a"
DUCHA = "plomeria_electricidad:13c"
PINTURA = "pisos_paredes_pintura:8a"
EMPASTE_PINTURA_MUROS = "pisos_paredes_pintura:37"
PORCELANATO = "pisos_paredes_pintura:14"
BANO_INTEGRAL = "bano_cocina_integral:22"
APARATOS_BANO = "plomeria_electricidad:40"
IDEA = ("necesito instalar un sanitario nuevo y cambiar la ducha del baño, el baño mide 3 por 4 metros "
        "y lo quiero en dos meses, mi celular es 3001234567 y mi correo ana@correo.com")


class LLMFalso:
    def __init__(self, salida=None, error=None):
        self.salida, self.error, self.llamadas = salida, error, []

    def __call__(self, texto, servicios):
        self.llamadas.append(texto)
        self.candidatos = list(servicios)
        if self.error:
            raise self.error
        return self.salida


VACIO = {"servicios": [], "area": None, "plazo": None}


class _Base(unittest.TestCase):
    llm_salida = VACIO
    llm_error = None
    # El LLM de la idea está apagado por defecto (ic.IDEA_USAR_LLM); las
    # pruebas que lo simulan lo activan explícitamente.
    usar_llm = False

    def setUp(self):
        if self.usar_llm:
            activar = patch.object(ic, "IDEA_USAR_LLM", True)
            activar.start()
            self.addCleanup(activar.stop)
        self.llm = LLMFalso(self.llm_salida, self.llm_error)
        self.cm = ConversationManager(extractor_idea=self.llm)
        self.sesion = SesionChat()
        self.r_menu = self.di("quiero cotizar")

    def di(self, m):
        return self.cm.procesar_mensaje(self.sesion, m)

    def contar(self, texto):
        self.di(SENTINEL_CONTAR_IDEA)
        return self.di(texto)

    @staticmethod
    def valores(r):
        return [o["value"] for o in (r.get("options") or [])]


class TestEntrada(_Base):

    def test_boton_en_el_menu_y_el_menu_sigue_disponible(self):
        self.assertIn(SENTINEL_CONTAR_IDEA, self.valores(self.r_menu))
        self.assertIn("plomeria_electricidad", self.valores(self.r_menu))
        r = self.di(SENTINEL_CONTAR_IDEA)
        self.assertEqual(r["respuesta"], MENSAJE_PIDE_IDEA)

    def test_descripcion_larga_en_el_arbol_se_entiende_sin_boton(self):
        r = self.di(IDEA)
        self.assertTrue(r["respuesta"].startswith("Entendí esto:"))

    def test_pregunta_larga_no_se_trata_como_idea(self):
        r = self.di("¿ustedes también hacen instalaciones de sanitarios en apartamentos de dos pisos?")
        self.assertEqual(r["estado"], "pregunta_rag")
        self.assertIsNone(self.sesion.idea)


class TestReglasYPrivacidad(_Base):

    def test_dos_servicios_medidas_por_regla_y_sin_datos_de_contacto(self):
        r = self.contar(IDEA)
        self.assertIn("• Servicio: Instalación de sanitario (inodoro)", r["respuesta"])
        self.assertIn("• Servicio: Instalación de ducha / grifería", r["respuesta"])
        self.assertIn("• Área: 3 × 4 = 12 m²", r["respuesta"])
        self.assertIn("• Plazo: 60 días", r["respuesta"])
        guardado = json.dumps({"idea": self.sesion.idea}, ensure_ascii=False)
        self.assertNotIn("3001234567", guardado, "el celular no se guarda en la sesión")
        self.assertNotIn("ana@correo.com", guardado)
        self.assertNotIn("3001234567", r["respuesta"])
        self.assertEqual(self.valores(r), [SENTINEL_IDEA_CONFIRMAR, SENTINEL_IDEA_CORREGIR, SENTINEL_VOLVER])

    def test_plazo_exige_la_palabra_completa(self):
        self.assertIsNone(ic.plazo_por_regla("quisiera un mesón nuevo en granito"))
        self.assertEqual(ic.plazo_por_regla("para dentro de un mes"), 30)
        self.assertEqual(ic.plazo_por_regla("en unas 6 semanas"), 42)

    def test_quitar_datos_de_contacto(self):
        self.assertEqual(ic.quitar_datos_de_contacto("llámame al 300 123 4567 o a +57 3001234567"),
                         "llámame al [número omitido] o a [número omitido]")


class TestLLMVerificado(_Base):
    usar_llm = True
    llm_salida = {
        "servicios": [
            {"clave": PINTURA, "cita": "pintar las paredes de la sala"},
            {"clave": "pisos_paredes_pintura:999", "cita": "pintar las paredes de la sala"},  # fuera del catálogo
            {"clave": SANITARIO, "cita": "instalar un jacuzzi"},                          # cita inventada
        ],
        "area": {"valor": 50, "cita": "una sala grande"},  # número inventado: no está en el texto
        "plazo": {"cita": "antes de diciembre"},           # cita que no está en el texto
    }

    def test_lo_inventado_se_descarta(self):
        r = self.contar("quiero pintar las paredes de la sala que es una sala grande y bonita")
        # La regla decide "empaste y pintura de muros"; el LLM agrega la 1ª mano
        # (candidato con cita válida). Lo de fuera de los candidatos se descarta.
        self.assertEqual(self.sesion.idea["servicios"], [EMPASTE_PINTURA_MUROS, PINTURA])
        self.assertNotIn(SANITARIO, self.llm.candidatos)
        self.assertIsNone(self.sesion.idea["area"], "área inventada se descarta")
        self.assertIsNone(self.sesion.idea["plazo_dias"])
        self.assertNotIn("Área", r["respuesta"])
        self.assertNotIn("Instalación de sanitario", r["respuesta"])

    def test_medidas_las_calcula_la_regla_no_el_llm(self):
        self.llm.salida = {"servicios": [], "plazo": None, "area": {"valor": 13, "cita": "3 por 4 metros"}}
        self.contar("quiero pintar las paredes de la sala, es de 3 por 4 metros más o menos")
        self.assertEqual(self.sesion.idea["area"], {"valor": 12.0, "texto": "3 × 4 = 12 m²"})


class TestDudoso(_Base):
    usar_llm = True
    llm_salida = {"servicios": [{"clave": BANO_INTEGRAL, "cita": "arreglar el baño"},
                                {"clave": APARATOS_BANO, "cita": "arreglar el baño"}], "area": None, "plazo": None}

    def test_servicio_dudoso_se_elige_con_botones(self):
        r = self.contar("quiero arreglar el baño de la casa que ya está muy viejo")
        self.assertIn("__idea_servicio__" + BANO_INTEGRAL, self.valores(r))
        self.assertIn("__idea_servicio__" + APARATOS_BANO, self.valores(r))
        r = self.di("__idea_servicio__" + APARATOS_BANO)
        self.assertEqual(self.sesion.idea["servicios"], [APARATOS_BANO])
        self.assertTrue(r["respuesta"].startswith("Entendí esto:"))


class TestConfirmarYAplicar(_Base):

    def test_volver_deshace(self):
        self.contar(IDEA)
        r = self.di(SENTINEL_VOLVER)
        self.assertIsNone(self.sesion.idea)
        self.assertIsNone(self.sesion.idea_aplicada)
        self.assertEqual(self.sesion.servicios_acumulados, [])
        self.assertIn("no apliqué nada", r["respuesta"])
        self.assertIn("plomeria_electricidad", self.valores(r), "vuelve al menú")

    def test_corregir_pide_contarlo_de_nuevo(self):
        self.contar(IDEA)
        self.di(SENTINEL_IDEA_CORREGIR)
        self.assertEqual(self.sesion.idea, {"etapa": "esperando"})

    def test_confirmar_aplica_y_omite_preguntas_ya_respondidas(self):
        self.contar(IDEA)
        self.di(SENTINEL_IDEA_CONFIRMAR)
        self.assertEqual(self.sesion.arbol_resultado["servicio_id"], "13a")
        self.di(SENTINEL_SEGUIMOS)  # siguiente servicio de la idea, sin preguntar
        self.assertEqual(self.sesion.arbol_resultado["servicio_id"], "13c")
        self.di(SENTINEL_SEGUIMOS)  # ya no quedan: "¿agregar otro o ir a la cotización?"
        self.assertEqual(self.sesion.arbol_paso, "agregar_servicio")
        self.assertEqual([s["servicio_id"] for s in self.sesion.servicios_acumulados], ["13a", "13c"])
        self.di(SENTINEL_IR_COTIZACION)
        self.di(SENTINEL_ACEPTO_DATOS)
        preguntas = []
        for paso in (SENTINEL_SIN_MAPA, "Popayán", "urbana", "Carrera 9 # 4-35", "no",
                     "Ana Torres", "3109876543", "ana@correo.com", "__perfil__propietario_vivienda"):
            preguntas.append(self.di(paso)["respuesta"])
        todas = "\n".join(preguntas)
        for campo in ("area_m2", "plazo_dias", "observaciones"):
            self.assertNotIn(dict(CAMPOS_CONTACTO)[campo], todas, f"no vuelve a preguntar {campo}")
        self.assertTrue(self.sesion.en_resumen)
        self.assertIn("• Área: 12 m²", preguntas[-1])
        self.assertIn("• Plazo: 60 días", preguntas[-1])
        ficha = self.di(SENTINEL_CONFIRMAR_RESUMEN)["ficha_proyecto"]
        self.assertEqual((ficha["area_m2"], ficha["plazo_dias"]), (12.0, 60))
        self.assertIn("instalar un sanitario nuevo", ficha["observaciones"])
        self.assertNotIn("3001234567", ficha["observaciones"])

    def test_puntaje_solo_con_datos_confirmados(self):
        self.contar(IDEA)
        antes = self.cm.actualizar_calificacion(self.sesion)
        self.assertEqual(antes["puntaje"], 1, "una extracción sin confirmar no suma")
        self.di(SENTINEL_IDEA_CONFIRMAR)
        despues = self.cm.actualizar_calificacion(self.sesion)
        # servicio 10 + definición (8 + 5 + 3 + 4) + urgencia 60 días 10 = 40
        self.assertEqual((despues["puntaje"], despues["nivel"]), (40, "Explorador"))


class TestFallosYFueraDeColombia(_Base):
    usar_llm = True
    llm_error = TimeoutError("timed out")

    def test_timeout_sigue_con_el_menu_sin_error(self):
        r = self.contar("quiero arreglar el techo de la casa de mi mamá porque ya está muy viejo")
        self.assertEqual(len(self.llm.llamadas), 1)
        self.assertNotIn("error", r["respuesta"].lower())
        # Dic-2026: "techo" es ambiguo (cubierta o cielo raso): en vez de
        # perderlo y volver al menú, se le muestran esos servicios para elegir.
        self.assertEqual(self.sesion.idea["etapa"], "elegir")
        self.assertIn("__idea_servicio__construccion_nueva:12", self.valores(r))

    def test_timeout_con_reglas_igual_entiende(self):
        r = self.contar(IDEA)
        self.assertTrue(r["respuesta"].startswith("Entendí esto:"))

    def test_obra_fuera_de_colombia(self):
        r = self.contar("quiero remodelar la cocina de mi casa en Quito, Ecuador, en dos meses")
        self.assertIn("solo hace obras dentro de Colombia", r["respuesta"])
        self.assertEqual(self.llm.llamadas, [], "no va al LLM")
        self.assertIsNone(self.sesion.idea)


class TestLogSinTexto(_Base):
    usar_llm = True

    def test_el_log_no_lleva_el_texto(self):
        with self.assertLogs("apps.chatbot.engine.rules.idea_cliente", level="INFO") as logs:
            self.contar("arreglar el techo de la casa, mi celular es 3001234567, ojalá pronto")
        registro = "\n".join(logs.output)
        self.assertIn("duracion_ms=", registro)
        self.assertNotIn("techo", registro)
        self.assertNotIn("3001234567", registro)


class TestCandidatosYSinonimos(_Base):
    usar_llm = True

    def test_el_llm_solo_recibe_hasta_8_candidatos_de_las_reglas(self):
        self.contar("quiero arreglar el techo de la casa de mi mamá porque ya está muy viejo")
        self.assertEqual(len(self.llm.llamadas), 1)
        self.assertLessEqual(len(self.llm.candidatos), ic.MAX_CANDIDATOS_LLM)
        self.assertIn("construccion_nueva:12", self.llm.candidatos, "techo = cubierta")
        self.assertIn("pisos_paredes_pintura:10a", self.llm.candidatos, "techo = cielo raso")

    def test_sin_candidatos_no_se_llama_al_llm(self):
        r = self.contar("quiero hacer algo bonito en la casa de mi mamá para que quede como nueva")
        self.assertEqual(self.llm.llamadas, [])
        self.assertIsNone(self.sesion.idea)
        self.assertIn("plomeria_electricidad", self.valores(r))

    def test_reglas_resuelven_todo_y_no_se_llama_al_llm(self):
        self.contar("cambiar el inodoro y que quede listo en 2 semanas, el baño es de 2 por 2")
        self.assertEqual(self.llm.llamadas, [])
        self.assertEqual(self.sesion.idea["servicios"], [SANITARIO])

    def test_sinonimos_del_catalogo(self):
        casos = {
            "cambiar el inodoro": [SANITARIO],
            "poner un mesón de granito": ["bano_cocina_integral:24a"],
            "cambiar el portón metálico de la entrada": ["carpinteria:25b"],
            "remodelación integral de la cocina": ["bano_cocina_integral:23"],
            "enchapar el piso con porcelanato": [PORCELANATO],
        }
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(ic.servicios_por_regla(texto)[0], esperado)

    def test_techo_es_ambiguo_y_no_lo_decide_la_regla(self):
        self.assertEqual(ic.servicios_por_regla("arreglar el techo"), ([], []))

    def test_cliente_ollama_acotado(self):
        self.assertEqual(ic.ClienteOllamaIdea().timeout, 15)
        self.assertEqual(ic.NUM_PREDICT_IDEA, 120)


class TestAreaCompartida(_Base):
    TEXTO = "quiero poner porcelanato en la sala y empastar y pintar los muros, son 30 m2 en total"

    def test_area_para_ambos_y_se_puede_corregir(self):
        r = self.contar(self.TEXTO)
        self.assertEqual(self.sesion.idea["servicios"], [PORCELANATO, EMPASTE_PINTURA_MUROS])
        self.assertIn("• Área: 30 m² para ambos", r["respuesta"])
        self.assertIn(SENTINEL_IDEA_CORREGIR_AREA, self.valores(r))
        r = self.di(SENTINEL_IDEA_CORREGIR_AREA)
        self.assertEqual(r["respuesta"], MENSAJE_PIDE_AREA_IDEA)
        r = self.di("no sé")
        self.assertIn("No te entendí el área", r["respuesta"])
        r = self.di("3 por 5")
        self.assertIn("• Área: 3 × 5 = 15 m² para ambos", r["respuesta"])
        self.di(SENTINEL_IDEA_CORREGIR_AREA)
        r = self.di(SENTINEL_VOLVER)  # vuelve a la confirmación sin cambiar el área
        self.assertIn("15 m² para ambos", r["respuesta"])
        self.di(SENTINEL_IDEA_CONFIRMAR)
        self.assertEqual(self.sesion.idea_aplicada["area"], 15.0)

    def test_un_solo_servicio_por_m2_no_dice_para_ambos(self):
        r = self.contar("quiero poner porcelanato en la sala de la casa, son 30 m2 en total")
        self.assertIn("• Área: 30 m²\n", r["respuesta"])
        self.assertNotIn(SENTINEL_IDEA_CORREGIR_AREA, self.valores(r))


@override_settings(LLM_PROVEEDOR="ninguno")
class TestCelularEnNingunaTabla(TestCase):
    """Un celular o correo escrito en la descripción, antes de autorizar,
    no queda en ninguna tabla de la base de datos. Sin modelo (N16): con el
    proveedor por defecto («local») la ruta de dudas intentaba llamar a Ollama."""

    def test_celular_escrito_en_la_descripcion_no_queda_en_ninguna_tabla(self):
        session_id = ""
        with patch.object(chatbot_router._manager, "extractor_idea", LLMFalso(VACIO)):
            for paso in ["quiero cotizar", SENTINEL_CONTAR_IDEA, IDEA, SENTINEL_IDEA_CONFIRMAR]:
                r = self.client.post("/chatbot/api/mensaje/",
                                     data=json.dumps({"message": paso, "session_id": session_id}),
                                     content_type="application/json")
                self.assertEqual(r.status_code, 200)
                session_id = r.json()["session_id"]
        filas = 0
        for modelo in django_apps.get_models():
            volcado = serializers.serialize("json", modelo.objects.all())
            filas += volcado.count('"model"')
            self.assertNotIn("3001234567", volcado, modelo._meta.label)
            self.assertNotIn("ana@correo.com", volcado, modelo._meta.label)
        self.assertGreater(filas, 0)

    def test_tras_autorizar_la_transcripcion_guarda_el_dato_normal(self):
        class S:
            intake_state = {"datos": {"autorizacion_datos_fecha": "2026-12-01T10:00:00+00:00"}}
        self.assertEqual(privacidad.texto_para_transcripcion(S, "3109876543"), "3109876543")
        S.intake_state = {}
        self.assertEqual(privacidad.texto_para_transcripcion(S, "mi cel 3109876543"), "mi cel [número omitido]")

    def test_logs_enmascaran_celular_y_correo(self):
        registro = logging.LogRecord("apps.chatbot", logging.WARNING, __file__, 1,
                                     "fallo con %s y %s", ("3001234567", "ana@correo.com"), None)
        privacidad.FiltroDatosContacto().filter(registro)
        self.assertEqual(registro.getMessage(), "fallo con [número omitido] y [correo omitido]")


class TestLLMApagadoPorDefecto(_Base):

    def test_por_defecto_no_se_llama_al_llm(self):
        self.assertFalse(ic.IDEA_USAR_LLM)
        r = self.contar("quiero arreglar el techo de la casa de mi mamá porque ya está muy viejo")
        self.assertEqual(self.llm.llamadas, [])
        # Sin LLM y sin error: los servicios de "techo" para elegir (ver arriba).
        self.assertIn("__idea_servicio__construccion_nueva:12", self.valores(r))

    def test_las_reglas_siguen_igual(self):
        r = self.contar(IDEA)
        self.assertEqual(self.llm.llamadas, [])
        self.assertEqual(self.sesion.idea["servicios"], [SANITARIO, DUCHA])
        self.assertIn("• Área: 3 × 4 = 12 m²", r["respuesta"])


class TestOrdenYVerMas(_Base):

    def test_servicios_en_el_orden_en_que_el_cliente_los_menciono(self):
        self.contar("primero cambiar la ducha del baño y después instalar un sanitario nuevo")
        self.assertEqual(self.sesion.idea["servicios"], [DUCHA, SANITARIO])

    def test_dudoso_con_mas_de_5_opciones_muestra_5_y_ver_mas(self):
        r = self.contar("quiero pintura para toda la casa de mi mamá que ya está fea")
        servicios = [v for v in self.valores(r) if v.startswith("__idea_servicio__")]
        self.assertEqual(len(servicios), 5)
        self.assertIn(SENTINEL_IDEA_VER_MAS, self.valores(r))
        grupo = self.sesion.idea["dudosos"][0]
        self.assertGreater(len(grupo), 5)
        self.assertEqual(servicios, ["__idea_servicio__" + c for c in grupo[:5]], "las 5 más probables primero")
        r = self.di(SENTINEL_IDEA_VER_MAS)
        servicios = [v for v in self.valores(r) if v.startswith("__idea_servicio__")]
        self.assertEqual(len(servicios), len(grupo))
        self.assertNotIn(SENTINEL_IDEA_VER_MAS, self.valores(r))
        r = self.di(servicios[-1])
        self.assertEqual(self.sesion.idea["servicios"], [grupo[-1]])
        self.assertTrue(r["respuesta"].startswith("Entendí esto:"))
