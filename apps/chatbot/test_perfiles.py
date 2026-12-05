# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_perfiles.py
# -----------------------------------------------------------------------------
# PRUEBAS de: perfil del cliente (detección por palabras clave y respuesta a
# la pregunta única) y prioridad estratégica (función pura y umbrales).
# Correr: python manage.py test apps.chatbot.test_perfiles
# Si cambias a propósito una palabra clave o el texto de la pregunta,
# actualiza la aserción; si una prueba falla sin que hayas querido cambiar
# eso, el error está en el código, no en la prueba.
# =============================================================================
import unittest
from decimal import Decimal

from django.test import TestCase, override_settings

from apps.chatbot.engine.rules import perfiles as pf
from apps.chatbot.engine.rules.conversation_manager import (
    SENTINEL_ACEPTO_DATOS, SENTINEL_CONFIRMAR_RESUMEN, SENTINEL_IR_COTIZACION, SENTINEL_SEGUIMOS, SENTINEL_SIN_MAPA,
    ConversationManager, SesionChat,
)
from apps.requests_mgmt.prioridad import prioridad_de_ficha, prioridad_de_solicitud


class TestDeteccionPorPalabrasClave(unittest.TestCase):

    def test_un_solo_perfil(self):
        casos = {
            "Es para la Alcaldía de Timbío, el salón comunal": pf.ENTIDAD_PUBLICA,
            "necesito arreglar el techo de la gobernación": pf.ENTIDAD_PUBLICA,
            "el colegio público de la vereda tiene goteras": pf.ENTIDAD_PUBLICA,
            "somos del hospital San José": pf.ENTIDAD_PUBLICA,
            "pintar las zonas comunes del conjunto residencial": pf.EMPRESA_PRIVADA,
            "remodelar las habitaciones del hotel": pf.EMPRESA_PRIVADA,
            "piso para una bodega de 300 m2": pf.EMPRESA_PRIVADA,
            "quiero remodelar mi restaurante": pf.PROPIETARIO_NEGOCIO,
            "el baño de mi local": pf.PROPIETARIO_NEGOCIO,
            "soy de una inmobiliaria y tenemos tres apartamentos": pf.INTERMEDIARIO,
            "trabajo en una constructora": pf.INTERMEDIARIO,
            "soy arquitecto y tengo un cliente": pf.INTERMEDIARIO,
            "soy el administrador del edificio": pf.INTERMEDIARIO,
            "quiero enchapar el piso de mi casa": pf.PROPIETARIO_VIVIENDA,
            "pintar mi apartamento": pf.PROPIETARIO_VIVIENDA,
        }
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                d = pf.detectar_perfil(texto)
                self.assertEqual(d.perfil, esperado)
                self.assertFalse(d.ambiguo)

    def test_sin_senales(self):
        for texto in ("quiero cotizar un piso", "hola", "", "13a", "ese piso está feo", "hágame una seña"):
            with self.subTest(texto=texto):
                d = pf.detectar_perfil(texto)
                self.assertIsNone(d.perfil)
                self.assertEqual(d.senales, ())

    def test_dos_perfiles_es_ambiguo(self):
        d = pf.detectar_perfil("soy arquitecto y es para mi casa")
        self.assertIsNone(d.perfil)
        self.assertTrue(d.ambiguo)
        self.assertEqual(set(d.senales), {pf.INTERMEDIARIO, pf.PROPIETARIO_VIVIENDA})

    def test_acumular_entre_mensajes(self):
        estado = pf.acumular(None, "hola, buenas")
        self.assertIsNone(estado)
        estado = pf.acumular(estado, "es para la alcaldía")
        self.assertEqual((estado["valor"], estado["origen"]), (pf.ENTIDAD_PUBLICA, pf.ORIGEN_DETECTADO))
        estado = pf.acumular(estado, "otra vez la alcaldía")
        self.assertEqual(estado["valor"], pf.ENTIDAD_PUBLICA)
        # Señal de otro perfil en un mensaje posterior: ambiguo -> por definir.
        estado = pf.acumular(estado, "y también mi casa")
        self.assertEqual(estado["valor"], pf.POR_DEFINIR)
        self.assertEqual(estado["senales"], sorted([pf.ENTIDAD_PUBLICA, pf.PROPIETARIO_VIVIENDA]))


class TestMapeoDeLaRespuesta(unittest.TestCase):

    def test_botones(self):
        for opcion in pf.OPCIONES_PERFIL:
            esperado = opcion["value"].removeprefix(pf.PREFIJO_BOTON)
            esperado = pf.POR_DEFINIR if esperado == "no_decir" else esperado
            with self.subTest(boton=opcion["label"]):
                self.assertTrue(opcion["value"].startswith("__"), "nunca pasa por el perfil del puntaje")
                self.assertEqual(pf.mapear_respuesta(opcion["value"]), esperado)

    def test_texto_libre(self):
        casos = {
            "casa": pf.PROPIETARIO_VIVIENDA, "En mi casa": pf.PROPIETARIO_VIVIENDA,
            "un apartamento": pf.PROPIETARIO_VIVIENDA, "en un negocio": pf.PROPIETARIO_NEGOCIO,
            "es una panadería": pf.PROPIETARIO_NEGOCIO, "para una empresa": pf.EMPRESA_PRIVADA,
            "es un hotel": pf.EMPRESA_PRIVADA, "una entidad": pf.ENTIDAD_PUBLICA,
            "la alcaldía": pf.ENTIDAD_PUBLICA, "Pública": pf.ENTIDAD_PUBLICA,
            "para un cliente mío": pf.INTERMEDIARIO, "soy el contratista": pf.INTERMEDIARIO,
        }
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(pf.mapear_respuesta(texto), esperado)

    def test_no_entendido_o_ambiguo_queda_por_definir(self):
        for texto in ("no sé", "Prefiero no decirlo.", "otro", "mmm", "", "en mi casa y también la empresa",
                      "__perfil__inventado"):
            with self.subTest(texto=texto):
                self.assertEqual(pf.mapear_respuesta(texto), pf.POR_DEFINIR)

    def test_la_pregunta_habla_de_la_obra_no_de_la_persona(self):
        pregunta = pf.PREGUNTA_PERFIL.lower()
        self.assertIn("el trabajo es en tu casa", pregunta)
        for palabra in ("describe", "eres", "perfil", "tipo de cliente"):
            self.assertNotIn(palabra, pregunta)


class TestPrioridadEstrategica(unittest.TestCase):

    def test_por_perfil(self):
        for perfil in (pf.EMPRESA_PRIVADA, pf.ENTIDAD_PUBLICA):
            self.assertEqual(pf.prioridad_estrategica(perfil), pf.PRIORIDAD_ALTA)
        for perfil in (pf.PROPIETARIO_VIVIENDA, pf.PROPIETARIO_NEGOCIO, pf.INTERMEDIARIO, pf.POR_DEFINIR, None):
            self.assertEqual(pf.prioridad_estrategica(perfil, 5000, 10 ** 9), pf.PRIORIDAD_NORMAL,
                             "sin umbrales (None) el tamaño no sube la prioridad")

    def test_umbral_de_area(self):
        p = pf.PROPIETARIO_VIVIENDA
        self.assertEqual(pf.prioridad_estrategica(p, 301, umbral_m2=300), pf.PRIORIDAD_ALTA)
        self.assertEqual(pf.prioridad_estrategica(p, Decimal("300"), umbral_m2="300"), pf.PRIORIDAD_NORMAL,
                         "igual al umbral no lo supera")
        self.assertEqual(pf.prioridad_estrategica(p, None, umbral_m2=300), pf.PRIORIDAD_NORMAL)

    def test_umbral_de_presupuesto(self):
        p = pf.INTERMEDIARIO
        self.assertEqual(pf.prioridad_estrategica(p, presupuesto=50_000_001, umbral_presupuesto=50_000_000),
                         pf.PRIORIDAD_ALTA)
        self.assertEqual(pf.prioridad_estrategica(p, presupuesto=10_000_000, umbral_presupuesto=50_000_000),
                         pf.PRIORIDAD_NORMAL)
        self.assertEqual(pf.prioridad_estrategica(p, 1000, 10 ** 9, umbral_m2=None, umbral_presupuesto=None),
                         pf.PRIORIDAD_NORMAL)

    def test_presupuesto_de_usa_el_minimo_del_estimado(self):
        self.assertEqual(pf.presupuesto_de(None, {"min": 100, "max": 900}), Decimal(100))
        self.assertEqual(pf.presupuesto_de(None, None, {"min": 50, "max": 60}), Decimal(50))
        self.assertEqual(pf.presupuesto_de(Decimal("7000"), {"min": 100, "max": 900}), Decimal(7000))
        self.assertIsNone(pf.presupuesto_de())

    def test_desde_settings(self):
        ficha = {"perfil_cliente": pf.PROPIETARIO_VIVIENDA, "area_m2": 500,
                 "precio_total_con_materiales": {"min": 80_000_000, "max": 90_000_000}}
        self.assertEqual(prioridad_de_ficha(ficha), pf.PRIORIDAD_NORMAL, "por defecto los umbrales son None")
        with override_settings(OPORTUNIDAD_GRANDE_M2="400"):
            self.assertEqual(prioridad_de_ficha(ficha), pf.PRIORIDAD_ALTA)
        with override_settings(OPORTUNIDAD_GRANDE_PRESUPUESTO="70000000"):
            self.assertEqual(prioridad_de_ficha(ficha), pf.PRIORIDAD_ALTA)
        with override_settings(OPORTUNIDAD_GRANDE_PRESUPUESTO="85000000"):
            self.assertEqual(prioridad_de_ficha(ficha), pf.PRIORIDAD_NORMAL, "se compara con el mínimo")

        class Solicitud:
            perfil_cliente, area_m2, presupuesto_cliente = pf.ENTIDAD_PUBLICA, None, None
            precio_total_con_materiales = precio_total_solo_mano_obra = None
        self.assertEqual(prioridad_de_solicitud(Solicitud()), pf.PRIORIDAD_ALTA)


# Datos de contacto completos, con punto escrito (sin mapa): hasta el correo.
HASTA_EL_CORREO = (SENTINEL_SIN_MAPA, "Popayán", "urbana", "Carrera 9 # 4-35, barrio Valencia", "no",
                   "80 m2", "2 meses", "no", "Ana Torres", "3109876543", "ana@correo.com")


class TestPreguntaEnElChatbot(unittest.TestCase):
    """El chatbot como lo usa el router: cada mensaje pasa primero por
    `analizar_mensaje_cliente` y luego por `procesar_mensaje`."""

    def setUp(self):
        self.cm = ConversationManager()
        self.sesion = SesionChat()
        self.respuestas = []

    def di(self, mensaje):
        self.cm.analizar_mensaje_cliente(self.sesion, mensaje)
        r = self.cm.procesar_mensaje(self.sesion, mensaje)
        self.respuestas.append(r["respuesta"])
        return r

    def hasta_el_correo(self, primer_mensaje="quiero cotizar"):
        for paso in (primer_mensaje, "plomeria_electricidad", "13a", SENTINEL_SEGUIMOS, SENTINEL_IR_COTIZACION,
                     SENTINEL_ACEPTO_DATOS) + HASTA_EL_CORREO:
            r = self.di(paso)
        return r

    @property
    def campo(self):
        return self.cm._campo_pendiente(self.sesion)

    def veces_preguntado(self):
        return sum("el trabajo es en tu casa" in r for r in self.respuestas)

    def test_sin_senales_se_pregunta_una_vez_tras_el_correo(self):
        r = self.hasta_el_correo()
        self.assertEqual(self.campo, "perfil_cliente")
        self.assertIn(pf.PREGUNTA_PERFIL, r["respuesta"])
        self.assertEqual([o["value"] for o in r["options"]][:6], [o["value"] for o in pf.OPCIONES_PERFIL])
        r = self.di("__perfil__propietario_negocio")
        self.assertTrue(self.sesion.en_resumen)
        self.assertEqual(self.sesion.perfil_cliente, {"valor": pf.PROPIETARIO_NEGOCIO,
                                                      "origen": pf.ORIGEN_PREGUNTADO})
        self.assertNotIn("Tipo de cliente", r["respuesta"], "no va en el resumen: lo corrige el equipo")
        r = self.di(SENTINEL_CONFIRMAR_RESUMEN)
        self.assertEqual(r["ficha_proyecto"]["perfil_cliente"], pf.PROPIETARIO_NEGOCIO)
        self.assertEqual(r["ficha_proyecto"]["perfil_origen"], pf.ORIGEN_PREGUNTADO)
        self.assertEqual(self.veces_preguntado(), 1)

    def test_detectado_antes_no_se_pregunta(self):
        self.hasta_el_correo("hola, quiero cotizar un arreglo para la alcaldía de Timbío")
        self.assertTrue(self.sesion.en_resumen, "tras el correo va directo al resumen")
        self.assertEqual(self.veces_preguntado(), 0)
        r = self.di(SENTINEL_CONFIRMAR_RESUMEN)
        self.assertEqual(r["ficha_proyecto"]["perfil_cliente"], pf.ENTIDAD_PUBLICA)
        self.assertEqual(r["ficha_proyecto"]["perfil_origen"], pf.ORIGEN_DETECTADO)

    def test_ambiguo_se_pregunta_una_sola_vez(self):
        self.hasta_el_correo("soy arquitecto y quiero cotizar para mi casa")
        self.assertEqual(self.campo, "perfil_cliente")
        self.assertEqual(self.sesion.perfil_cliente["valor"], pf.POR_DEFINIR)
        r = self.di("pues la verdad no sé qué poner")
        self.assertTrue(self.sesion.en_resumen, "respuesta no entendida: no se vuelve a preguntar")
        self.assertEqual(self.sesion.perfil_cliente["valor"], pf.POR_DEFINIR)
        self.assertNotIn(pf.PREGUNTA_PERFIL, r["respuesta"])
        r = self.di(SENTINEL_CONFIRMAR_RESUMEN)
        self.assertEqual(self.veces_preguntado(), 1)
        self.assertEqual(r["ficha_proyecto"]["perfil_cliente"], pf.POR_DEFINIR)

    def test_respondido_no_se_detecta_ni_pregunta_otra_vez(self):
        self.hasta_el_correo()
        self.di("una empresa")
        self.assertEqual(self.sesion.perfil_cliente["valor"], pf.EMPRESA_PRIVADA)
        # Lo que escriba después no lo cambia (es la respuesta del cliente).
        self.cm.analizar_mensaje_cliente(self.sesion, "bueno, en realidad es mi casa")
        self.assertEqual(self.sesion.perfil_cliente["valor"], pf.EMPRESA_PRIVADA)

    def test_la_direccion_no_detecta_perfil(self):
        # Durante la toma de datos no se detecta: "frente al hospital" es una
        # referencia para llegar, no quién es el cliente.
        for paso in ("quiero cotizar", "plomeria_electricidad", "13a", SENTINEL_SEGUIMOS, SENTINEL_IR_COTIZACION,
                     SENTINEL_ACEPTO_DATOS, SENTINEL_SIN_MAPA, "Popayán", "urbana",
                     "Calle 5 # 10-20 frente al hospital", "al lado de la alcaldía"):
            self.di(paso)
        self.assertIsNone(self.sesion.perfil_cliente)

    def test_la_respuesta_no_cambia_el_perfil_del_puntaje(self):
        self.hasta_el_correo()
        antes = self.sesion.perfil_inferido
        self.di("para una empresa")
        self.assertEqual(self.sesion.perfil_inferido, antes, "B7: el puntaje no depende de esta pregunta")
        r = self.di(SENTINEL_CONFIRMAR_RESUMEN)
        self.assertEqual(r["ficha_proyecto"]["perfil"], (antes or {}).get("valor") or "")


class TestPersistenciaEnElRouter(TestCase):
    """El perfil del cliente se guarda entre mensajes (router._ESTADO_FIELDS)."""

    def test_se_guarda_y_se_carga(self):
        from apps.chatbot.engine import router
        from apps.chatbot.models import ChatSession
        session = ChatSession.objects.create()
        sesion = SesionChat()
        sesion.perfil_cliente = {"valor": pf.EMPRESA_PRIVADA, "origen": pf.ORIGEN_DETECTADO, "senales": [pf.EMPRESA_PRIVADA], "palabras": ["hotel"]}
        router._guardar_sesion_fsm(session, sesion)  # deja el estado en intake_state
        session.save()
        session.refresh_from_db()
        self.assertEqual(router._cargar_sesion_fsm(session).perfil_cliente, sesion.perfil_cliente)
