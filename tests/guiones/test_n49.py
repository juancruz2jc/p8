# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n49.py
# -----------------------------------------------------------------------------
# Pruebas N49 (respuestas más cortas y enlaces a las secciones de la página).
# Sin red ni modelo real.
# 1. Las anclas del portal que usan los botones existen en las plantillas.
# 2. Servicios: la explicación corta, el detalle en 3 puntos como máximo y el
#    botón «Ver el servicio» (enlace a su sección, misma pestaña).
# 3. Portafolio: dos frases, tres ejemplos y «Ver nuestros proyectos».
# 4. Aviso de viáticos en una frase.
# 5. Textos menores: concordancia, nombre corto, «¡Hola de nuevo!».
# 6. Ninguna respuesta de reglas sobre un servicio pasa de 350 caracteres sin
#    contar los precios (todas las entradas srv_ de la base de conocimiento).
# 8. Batería 20261208_190310: área por trabajo en el resumen, orden del
#    cierre, minúscula tras la coma.
# Correr: python manage.py test tests.guiones.test_n49 --parallel 1
# =============================================================================
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from apps.chatbot.engine import conductor
from apps.chatbot.engine import conductor_memoria as cm
from apps.chatbot.engine import conocimiento as kb
from apps.chatbot.engine import enlaces_servicios as es
from apps.chatbot.engine import respuesta_servicios as rs
from apps.chatbot.engine.rules import conversation_manager as cmg
from tests.guiones.caminos.motor_caminos import CELULAR, CORREO, NOMBRE, PIN
from tests.guiones.test_n30 import _Conversacion

SALA = "quiero pintar la sala, son 40 m2"
HASTA_RESUMEN = [SALA, "Sí, sigamos", "Acepto", NOMBRE, CELULAR, CORREO, PIN, "Sí, es correcto", "Urbana", "no"]
PREGUNTAS_DETALLE = ("qué incluye exactamente {n}?", "en qué consiste {n}?", "qué tipos de {n} tienen?", "hacen {n}?")


def _servicios():
    return [e for e in kb.entradas() if str(e.get("id", "")).startswith("srv_") and e.get("estado") == kb.APROBADO]


def _botones(turno):
    return turno.get("botones") or []


class AnclasTests(SimpleTestCase):
    """1: cada ancla de SECCIONES existe en su plantilla."""

    def test_anclas_existen(self):
        plantillas = {es.REMODELACION: "services_remodeling.html", es.CONSTRUCCION: "services_construction.html"}
        for ident, (nombre, ancla) in es.SECCIONES.items():
            if not ancla:
                continue
            html = (Path(settings.BASE_DIR) / "templates" / "portal" / plantillas[nombre]).read_text(encoding="utf-8")
            self.assertIn(f'id="{ancla}"', html, ident)

    def test_todos_los_servicios_tienen_destino(self):
        for entrada in _servicios():
            self.assertIn(entrada["id"], es.SECCIONES, entrada["id"])
            self.assertTrue(es.href(entrada["id"]).startswith("/servicios/"))

    def test_href(self):
        self.assertEqual(es.href("srv_pisos_ceramica"), "/servicios/remodelacion/#pisos")
        self.assertEqual(es.href("srv_cimentacion"), "/servicios/construccion/#cimentacion")
        self.assertEqual(es.href("srv_closets"), "/servicios/remodelacion/")
        self.assertEqual(es.href("srv_que_no_existe"), "/servicios/")
        boton = es.boton("srv_closets")
        self.assertEqual(boton["label"], "Ver el servicio")
        self.assertEqual(boton["href"], boton["value"])


class LargoTests(SimpleTestCase):
    """6: tope de 350 caracteres (sin precios) en toda respuesta de reglas de un servicio."""

    def test_todas_las_entradas(self):
        for entrada in _servicios():
            nombre = str(entrada.get("nombre") or "").lower()
            for plantilla in PREGUNTAS_DETALLE:
                pregunta = plantilla.format(n=nombre)
                for texto in (kb.texto_respuesta(entrada, pregunta),
                              rs.texto_respuesta([rs.Mencion(nombre=nombre, entrada=entrada, clave_ficha=None, del_detector=False)], pregunta)
                              ):
                    largo = len(es.sin_precios(texto))
                    self.assertLessEqual(largo, es.MAX_CARACTERES, f"{entrada['id']} «{pregunta}»: {largo}\n{texto}")
                    self.assertNotIn(kb.PREFIJO_DETALLE, texto)

    def test_detalle_en_tres_puntos(self):
        closets = next(e for e in _servicios() if e["id"] == "srv_closets")
        texto = kb.texto_respuesta(closets, "qué incluye exactamente el closet?")
        self.assertIn("Incluye, en resumen:", texto)
        lista = texto.split("Incluye, en resumen:")[1].split(".")[0]
        self.assertLessEqual(lista.count(";") + 1, 3)
        self.assertTrue(texto.startswith("Sí hacemos closets"))

    def test_sin_detalle_la_respuesta_corta(self):
        muros = next(e for e in _servicios() if e["id"] == "srv_muros_contencion")
        self.assertEqual(kb.texto_respuesta(muros, "hacen muros de contención?"), kb.texto_aprobado(muros))

    def test_servicio_en_texto(self):
        ceramica = next(e for e in _servicios() if e["id"] == "srv_pisos_ceramica")
        self.assertEqual(es.servicio_en_texto(kb.texto_aprobado(ceramica) + " ¿Seguimos?"), "srv_pisos_ceramica")
        self.assertEqual(es.servicio_en_texto(kb.texto_respuesta(ceramica, "qué incluye el enchape?")),
                         "srv_pisos_ceramica")
        self.assertIsNone(es.servicio_en_texto("¿Qué trabajo tienes en mente?"))
        self.assertIsNone(es.servicio_en_texto("Sí lo hacemos; el alcance se define en la visita técnica."))


class ServicioConversacionTests(_Conversacion):
    def test_ceramica_con_boton(self):
        conv = self.charla(["hacen enchape de pisos en cerámica?"])
        turno = conv.turnos[-1]
        self.assertIn("Ver el servicio", _botones(turno))
        self.assertNotIn("Qué incluye:", turno["reply"])

    def test_que_incluye_exactamente(self):
        conv = self.charla(["quiero un closet", "qué incluye exactamente?"])
        respuesta = conv.turnos[-1]["reply"]
        self.assertIn("Incluye, en resumen:", respuesta)
        self.assertLessEqual(len(es.sin_precios(respuesta)), es.MAX_CARACTERES + 80)  # + la pregunta del paso
        self.assertIn("Ver el servicio", _botones(conv.turnos[-1]))

    def test_sin_boton_en_datos(self):
        conv = self.charla([SALA, "Sí, sigamos", "Acepto", NOMBRE, "y qué incluye la pintura?"])
        self.assertNotIn("Ver el servicio", _botones(conv.turnos[-1]))


class PortafolioTests(_Conversacion):
    def test_corta_con_boton(self):
        conv = self.charla(["quisiera saber si son confiables"])
        turno = conv.turnos[-1]
        self.assertIn(cm.CONFIANZA_CORTA, turno["reply"])
        self.assertNotIn("Cárcel de Mujeres y el INPEC", turno["reply"])
        self.assertIn("Ver nuestros proyectos", _botones(turno))

    def test_texto(self):
        self.assertEqual(cm.CONFIANZA_CORTA.count(". "), 1)  # dos frases
        for ejemplo in ("La Estación", "SENA", "Batallón Popayán"):
            self.assertIn(ejemplo, cm.CONFIANZA_CORTA)
        experiencia = next(e for e in kb.entradas() if e.get("id") == "experiencia")
        self.assertEqual(kb.texto_respuesta(experiencia, "qué experiencia tienen"), cm.CONFIANZA_CORTA)


class ViaticosTests(SimpleTestCase):
    def test_una_frase(self):
        self.assertEqual(cmg.AVISO_POLITICA_VIATICOS,
                         "Como la obra queda fuera de Popayán y sus municipios cercanos, los viáticos de la visita "
                         "se acuerdan contigo antes de confirmarla.")
        self.assertEqual(cmg.texto_aviso_viaticos("76520", "urbana"), cmg.AVISO_POLITICA_VIATICOS)  # Palmira
        self.assertEqual(cmg.texto_aviso_viaticos("19001", "rural"), cmg.AVISO_VIATICOS_RURAL)
        self.assertEqual(cmg.texto_aviso_viaticos("76520", "rural"), cmg.AVISO_POLITICA_VIATICOS)


class TextosMenoresTests(SimpleTestCase):
    def test_nombre_corto(self):
        self.assertEqual(conductor.nombre_corto("la instalación/cambio de ventana en PVC"), "la ventana en PVC")
        self.assertEqual(conductor.nombre_corto("los closets y muebles a medida"), "el closet")
        self.assertEqual(conductor.nombre_corto("la instalación de lavamanos"), "el lavamanos")
        self.assertEqual(conductor.nombre_corto("la pintura interior"), "la pintura interior")

    def test_concordancia(self):
        self.assertIn("¿Más o menos cuánto miden los muros", conductor._pregunta_medida_de("los muros en drywall"))
        self.assertIn("¿Más o menos cuánto mide el closet?", conductor._pregunta_medida_de("el closet"))

    def test_minuscula_tras_coma(self):
        self.assertEqual(conductor.minuscula_tras_coma("Para la habitación adicional, ¿Qué dimensiones tiene?"),
                         "Para la habitación adicional, ¿qué dimensiones tiene?")
        self.assertEqual(conductor.minuscula_tras_coma("Listo. ¿Qué trabajo?"), "Listo. ¿Qué trabajo?")


class HolaTests(_Conversacion):
    def test_sin_arranque_repetido(self):
        conv = self.charla(["quiero un closet", "hola"])
        respuesta = conv.turnos[-1]["reply"]
        self.assertTrue(respuesta.startswith("¡Hola de nuevo! ¿"), respuesta)
        self.assertNotIn("los closets y muebles a medida", respuesta)


class BateriaTests(_Conversacion):
    def test_area_por_trabajo(self):
        conv = self.charla(HASTA_RESUMEN + ["Y lo de la cerámica?", "Agregar a mi solicitud"])
        self.assertIn("• Área: 40 m² para la pintura", conv.turnos[-1]["reply"])
        self.assertIn("por medir en la visita para el enchape de cerámica", conv.turnos[-1]["reply"])

    def test_orden_del_cierre(self):
        conv = self.charla(["quiero pintar la fachada, son 120 m2", "no quiero seguir entonces"])
        respuesta = conv.turnos[-1]["reply"]
        self.assertTrue(respuesta.startswith("Con gusto. Antes de irte: la pintura exterior de 120 m²"), respuesta)
        self.assertTrue(respuesta.endswith("Si más adelante necesitas algo, aquí estoy."), respuesta)
