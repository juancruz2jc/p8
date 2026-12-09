# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_municipio_correccion.py
# -----------------------------------------------------------------------------
# PRUEBAS de: municipio y corrección de datos.
# Correr: python manage.py test apps.chatbot.test_municipio_correccion
# (las marcadas pytest: python -m pytest apps/chatbot/test_municipio_correccion.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
"""
test_municipio_correccion.py
============================
P1: municipio validado contra DIVIPOLA (DANE) y corrección dirigida de un
dato ya dado en Fase 3. Lógica determinística: ni el LLM ni la red
intervienen (el catálogo es apps/chatbot/engine/rules/data/divipola.json).

    python manage.py test apps.chatbot.test_municipio_correccion
"""
import json
import unittest

from django.test import TestCase

from apps.chatbot.engine.rules import municipios as mun
from apps.chatbot.engine.rules import regex_validators as rv
from apps.chatbot.engine.rules.conversation_manager import (
    AVISO_POLITICA_VIATICOS, AVISO_SIN_VIATICOS, AVISO_VIATICOS_RURAL, CAMPOS_CONTACTO, ETIQUETA_SEGUIR_SIN_CAMBIOS,
    ETIQUETAS_CAMPO, INDICACION_SELECTOR_TRAS_SUGERENCIA, MENSAJE_HORARIO_USAR_MENU,
    MENSAJE_MUNICIPIO_AMBIGUO, MENSAJE_MUNICIPIO_INEXISTENTE, MENSAJE_MUNICIPIO_SELECTOR,
    SENTINEL_ACEPTO_DATOS, SENTINEL_CORREGIR_CANCELAR, SENTINEL_IR_COTIZACION, SENTINEL_SEGUIMOS,
    ConversationManager, SesionChat,
)
from apps.portal.models import ProjectInquiry

DIRECCION = "Carrera 9 # 4-35, barrio Valencia"
ME_EQUIVOQUE = "es que ese nombre no existe, me equivoqué"


def _campo_actual(cm: ConversationManager, sesion: SesionChat) -> str:
    return cm._campos_contacto_efectivos(sesion)[sesion.indice_contacto][0]


def _valores(r: dict) -> list:
    return [o["value"] for o in (r.get("options") or [])]


class _BaseFase3(unittest.TestCase):

    def setUp(self):
        self.cm = ConversationManager()  # sin agenda: Fase 3 termina en el correo
        self.sesion = SesionChat()
        for paso in ("quiero cotizar", "plomeria_electricidad", "13a",
                     SENTINEL_SEGUIMOS, SENTINEL_IR_COTIZACION, SENTINEL_ACEPTO_DATOS,
                     "__sin_mapa__"):  # camino escrito (sin mapa)
            self.cm.procesar_mensaje(self.sesion, paso)
        assert self.sesion.en_contacto and _campo_actual(self.cm, self.sesion) == "ubicacion_municipio"

    def di(self, mensaje: str) -> dict:
        return self.cm.procesar_mensaje(self.sesion, mensaje)

    def varios(self, *mensajes) -> dict:
        r = None
        for m in mensajes:
            r = self.di(m)
        return r

    @property
    def campo(self) -> str:
        return _campo_actual(self.cm, self.sesion)

    def hasta_resumen(self, municipio: str = "Cali", zona: str = "urbana") -> dict:
        """Todos los datos dados: los datos se corrigen aquí, al final."""
        r = self.varios(municipio, zona, DIRECCION, "no", "80 m2", "2 meses", "no",
                        "Ana Torres", "3109876543", "ana@correo.com", "__perfil__propietario_vivienda")
        assert self.sesion.en_resumen
        return r


class TestMunicipioDivipola(_BaseFase3):

    def test_popatrust_no_avanza_y_tras_2_intentos_muestra_el_selector(self):
        r = self.di("Popatrust")
        self.assertEqual(self.campo, "ubicacion_municipio")
        self.assertNotIn("ubicacion_municipio", self.sesion.datos)
        self.assertEqual(r["respuesta"], MENSAJE_MUNICIPIO_INEXISTENTE)
        self.assertIsNone(r["selector"])

        r = self.di("Popatrust")
        self.assertEqual(self.campo, "ubicacion_municipio", "no se salta")
        self.assertEqual(r["respuesta"], MENSAJE_MUNICIPIO_SELECTOR)
        self.assertIn("primero elige el departamento y luego tu municipio o centro poblado", r["respuesta"])
        self.assertIn("Si es una vereda, elige su municipio.", r["respuesta"])
        self.assertNotIn("DANE", MENSAJE_MUNICIPIO_INEXISTENTE)
        self.assertIn("No encuentro ese lugar en mi listado.", MENSAJE_MUNICIPIO_INEXISTENTE)
        # Selector de dos niveles: el widget carga el catálogo estático.
        self.assertEqual(r["selector"]["tipo"], "municipio")
        catalogo = mun.catalogo_selector()
        self.assertEqual(catalogo["departamentos"][0]["n"], "Cauca", "Cauca primero")
        self.assertEqual(sum(len(d["m"]) for d in catalogo["departamentos"]), 1122)
        popayan = next(m for m in catalogo["departamentos"][0]["m"] if m["c"] == "19001")
        self.assertIn("Cajete", popayan["cp"], "veredas/centros poblados bajo su municipio")

        r = self.di("Popatrust")  # sigue sin saltarse ni aceptarse
        self.assertEqual(self.campo, "ubicacion_municipio")
        self.assertIsNotNone(r["selector"])
        # El selector del estado reconstruido también está (widget reabierto).
        self.assertIsNotNone(self.cm.selector_estado_actual(self.sesion))

        r = self.di(mun.valor_boton("19001"))  # elige Popayán en el menú
        self.assertEqual(self.campo, "ubicacion_zona")
        self.assertEqual(self.sesion.datos["municipio_codigo"], "19001")

    def test_exacto_con_frase_y_sin_tildes(self):
        self.di("vivo en popayan")
        self.assertEqual(self.campo, "ubicacion_zona")
        self.assertEqual(self.sesion.datos["ubicacion_municipio"], "Popayán")
        self.assertEqual(self.sesion.datos["departamento"], "Cauca")

    def test_cali_alias(self):
        self.di("Cali")
        self.assertEqual(self.sesion.datos["ubicacion_municipio"], "Cali")
        self.assertEqual(self.sesion.datos["municipio_codigo"], "76001")
        self.assertEqual(self.sesion.datos["departamento"], "Valle del Cauca")

    def test_la_union_repetido_ofrece_botones_por_departamento_sin_contar_intento(self):
        r = self.di("La Unión")
        self.assertEqual(r["respuesta"], MENSAJE_MUNICIPIO_AMBIGUO)
        self.assertEqual(self.campo, "ubicacion_municipio")
        self.assertEqual(self.sesion.reintentos_campo_actual, 0)
        valores = _valores(r)
        for codigo in ("05400", "52399", "70400", "76400"):
            self.assertIn(mun.valor_boton(codigo), valores)
        self.assertIn("La Unión (Nariño)", [o["label"] for o in r["options"]])

        self.di(mun.valor_boton("52399"))
        self.assertEqual(self.sesion.datos["ubicacion_municipio"], "La Unión")
        self.assertEqual(self.sesion.datos["departamento"], "Nariño")
        self.di("urbana")
        self.assertTrue(self.sesion.datos["aplica_viaticos"])

    def test_la_union_con_departamento_es_exacto(self):
        self.di("La Unión, Nariño")
        self.assertEqual(self.sesion.datos["municipio_codigo"], "52399")

    def test_parecido_pregunta_quisiste_decir(self):
        r = self.di("Popayam")
        self.assertIn("¿Quisiste decir Popayán (Cauca)?", r["respuesta"])
        self.assertIn(mun.valor_boton("19001"), _valores(r))
        self.assertEqual(self.campo, "ubicacion_municipio")
        self.assertEqual(self.sesion.reintentos_campo_actual, 1)

    def test_centro_poblado_se_registra_en_su_municipio(self):
        r = self.di("vereda Cajete")
        self.assertEqual(self.sesion.datos["municipio_codigo"], "19001")
        self.assertIn("Cajete pertenece al municipio de Popayán (Cauca)", r["respuesta"])

    def test_viaticos_por_codigo(self):
        casos = [("Popayán", "urbana", False), ("Popayán", "rural", True),
                 # N45 (12): Timbío urbano está en la lista sin viáticos; Cajibío no.
                 ("Timbío", "urbana", False), ("Timbío", "rural", True), ("Cajibío", "urbana", True),
                 ("Cali", "urbana", True)]
        for municipio, zona, esperado in casos:
            self.setUp()
            r = self.varios(municipio, zona)
            self.assertEqual(self.sesion.datos["aplica_viaticos"], esperado, (municipio, zona))
            # N49 (4): en zona rural de un municipio cercano, la variante rural.
            aviso = AVISO_POLITICA_VIATICOS in r["respuesta"] or AVISO_VIATICOS_RURAL in r["respuesta"]
            self.assertEqual(aviso, esperado, (municipio, zona))

    def test_volver_desde_zona_borra_codigo_y_departamento(self):
        self.varios("Cali", "← Volver")
        self.assertEqual(self.campo, "ubicacion_municipio")
        for clave in ("ubicacion_municipio", "municipio_codigo", "departamento"):
            self.assertNotIn(clave, self.sesion.datos)


class TestCorreccionDirigida(_BaseFase3):

    def test_me_equivoque_en_municipio_no_se_guarda_ni_cuenta(self):
        r = self.di(ME_EQUIVOQUE)
        self.assertEqual(self.campo, "ubicacion_municipio")
        self.assertNotIn("ubicacion_municipio", self.sesion.datos)
        self.assertEqual(self.sesion.reintentos_campo_actual, 0)
        # Aún no hay datos capturados (el perfil ya no se pregunta): se pide
        # escribir de nuevo el dato del paso, con sus controles de siempre.
        self.assertEqual(_valores(r), ["__volver__"])

    def test_me_equivoque_en_zona_se_deja_para_el_resumen(self):
        self.di("Cali")
        r = self.di(ME_EQUIVOQUE)
        self.assertEqual(self.campo, "ubicacion_zona")
        self.assertNotIn("ubicacion_zona", self.sesion.datos)
        self.assertEqual(self.sesion.reintentos_campo_actual, 0)
        self.assertIsNone(self.sesion.correccion)
        self.assertIn("ahí podrás corregir lo que necesites. Por ahora sigamos:", r["respuesta"])
        self.assertEqual(_valores(r), ["urbana", "rural", "__volver__"])

    def test_cambiar_un_dato_nombrado_se_recuerda_en_el_resumen(self):
        self.varios("Cali", "urbana", DIRECCION, "no")
        r = self.di("quiero cambiar la dirección")
        self.assertIn("ahí podrás cambiar la dirección", r["respuesta"])
        self.assertEqual(self.campo, "area_m2")
        self.assertEqual(self.sesion.datos["direccion"], DIRECCION, "no se borra")
        r = self.varios("80 m2", "2 meses", "no", "Ana Torres", "3109876543", "ana@correo.com", "__perfil__propietario_vivienda")
        self.assertTrue(self.sesion.en_resumen)
        self.assertIn("Me dijiste que querías cambiar la dirección", r["respuesta"])
        self.di("__corregir_dato__")
        self.di("__corregir__direccion")
        self.di("__sin_mapa__")  # corregir la dirección pasa por el mapa
        r = self.di("Calle 5 # 10-20, barrio Centro")
        self.assertEqual(self.sesion.datos["direccion"], "Calle 5 # 10-20, barrio Centro")
        self.assertNotIn("Me dijiste", r["respuesta"], "ya la corrigió")

    def test_me_equivoque_en_el_resumen_ofrece_el_ultimo_dato_primero(self):
        self.hasta_resumen()
        r = self.di(ME_EQUIVOQUE)
        valores = _valores(r)
        self.assertEqual(valores[0], "__corregir__email")
        self.assertIn("__corregir__area_m2", valores, "las medidas también se corrigen")
        self.assertEqual(valores[-2:], ["__corregir__ubicacion_municipio", SENTINEL_CORREGIR_CANCELAR])
        self.assertEqual(r["options"][-1]["label"], ETIQUETA_SEGUIR_SIN_CAMBIOS)

    def test_me_equivoque_en_observaciones_no_se_guarda_como_observacion(self):
        self.varios("Popayán", "urbana", DIRECCION, "no", "80 m2", "2 meses")
        self.assertEqual(self.campo, "observaciones")
        r = self.di(ME_EQUIVOQUE)
        self.assertEqual(self.campo, "observaciones")
        self.assertNotIn("observaciones", self.sesion.datos)
        self.assertIsNone(self.sesion.correccion)
        self.assertIn(dict(CAMPOS_CONTACTO)["observaciones"], r["respuesta"])
        self.assertEqual(_valores(r)[0], "__guardar_observacion__", "o guardarlo tal cual")

    def test_corregir_municipio_en_el_resumen(self):
        self.hasta_resumen("Cali")
        self.assertTrue(self.sesion.datos["aplica_viaticos"])

        r = self.di("quiero corregir el municipio")
        # Corregir el municipio vuelve al paso del mapa, con el camino escrito.
        self.assertEqual(self.sesion.correccion["campo"], "ubicacion")
        self.assertEqual(r["selector"]["tipo"], "mapa")
        self.assertIn("__sin_mapa__", _valores(r))
        self.di("__sin_mapa__")
        self.assertEqual(self.sesion.correccion["campo"], "ubicacion_municipio")

        r = self.di("Popayán")
        self.assertIsNone(self.sesion.correccion)
        self.assertTrue(self.sesion.en_resumen, "vuelve al resumen")
        self.assertEqual(self.sesion.datos["municipio_codigo"], "19001")
        self.assertEqual(self.sesion.datos["ubicacion_zona"], "urbana", "no borra lo demás")
        self.assertEqual(self.sesion.datos["direccion"], DIRECCION)
        self.assertFalse(self.sesion.datos["aplica_viaticos"], "recalcula viáticos")
        self.assertIn(AVISO_SIN_VIATICOS, r["respuesta"])
        self.assertIn("• Municipio: Popayán (Cauca)", r["respuesta"])

    def test_corregir_por_botones_recalcula_viaticos_al_salir_de_popayan(self):
        self.hasta_resumen("Popayán")
        self.assertFalse(self.sesion.datos["aplica_viaticos"])
        self.di("__corregir_dato__")
        self.di("__corregir__ubicacion_municipio")
        self.di("__sin_mapa__")
        r = self.di("Cajibío")  # N45 (12): Timbío urbano ya no lleva viáticos
        self.assertTrue(self.sesion.datos["aplica_viaticos"])
        self.assertIn(AVISO_POLITICA_VIATICOS, r["respuesta"])
        self.assertEqual(self.sesion.datos["direccion"], DIRECCION)
        self.assertTrue(self.sesion.en_resumen)

    def test_corregir_las_medidas_en_el_resumen(self):
        self.hasta_resumen()
        self.di("__corregir__area_m2")
        r = self.di("6 por 10")
        self.assertEqual(self.sesion.datos["area_m2"], 60)
        self.assertIn("• Área: 60 m²", r["respuesta"])
        # "no sé": quedan pendientes para la visita técnica.
        self.di("__corregir__area_m2")
        r = self.di("no sé")
        self.assertIsNone(self.sesion.datos["area_m2"])
        self.assertIn("area_m2", self.sesion.datos["pendientes_visita"])
        self.assertIn("• Área: por medir en la visita", r["respuesta"])

    def test_correccion_de_municipio_inexistente_no_se_salta(self):
        self.hasta_resumen("Cali")
        self.di("cambiar el municipio")
        self.di("__sin_mapa__")
        self.di("Popatrust")
        r = self.di("Popatrust")
        self.assertEqual(self.sesion.correccion["campo"], "ubicacion_municipio")
        self.assertIsNotNone(r["selector"])
        self.assertEqual(self.sesion.datos["municipio_codigo"], "76001", "conserva el dato anterior")
        self.di(mun.valor_boton("19001"))
        self.assertIsNone(self.sesion.correccion)
        self.assertEqual(self.sesion.datos["municipio_codigo"], "19001")

    def test_quiero_cambiar_el_piso_es_una_observacion_valida(self):
        self.varios("Popayán", "urbana", DIRECCION, "no", "80 m2", "2 meses")
        self.di("quiero cambiar el piso")
        self.assertEqual(self.sesion.datos["observaciones"], "quiero cambiar el piso")
        self.assertEqual(self.campo, "nombre")
        self.assertIsNone(self.sesion.correccion)

    def test_estado_reconstruido_muestra_los_botones_de_correccion(self):
        self.hasta_resumen()
        r = self.di("me equivoqué")
        self.assertEqual(self.cm.opciones_estado_actual(self.sesion), r["options"])


class TestDeteccionYTextos(unittest.TestCase):

    def test_detectar_correccion(self):
        casos = {
            "me equivoqué": "", "escribí mal": "", "quiero corregir": "", "ese no es": "",
            "cambiar mi correo": "email", "corregir el municipio": "ubicacion_municipio",
            "cambiar la dirección": "direccion", "me equivoqué en el municipio": "ubicacion_municipio",
            "quiero cambiar el piso": None, "cambiar": None, "no existe": None, "está mal": None,
            "Popayán": None,
        }
        for texto, esperado in casos.items():
            self.assertEqual(rv.detectar_correccion(texto), esperado, texto)

    def test_frases_de_correccion_nunca_son_valor_de_campo(self):
        for campo in ("ubicacion_municipio", "direccion", "observaciones"):
            self.assertFalse(rv.validar_y_normalizar(campo, ME_EQUIVOQUE).valido, campo)

    def test_es_popayan_usa_el_codigo(self):
        self.assertTrue(rv.es_popayan("19001"))
        self.assertFalse(rv.es_popayan("Popayán"))
        self.assertFalse(rv.es_popayan(None))

    def test_textos_nuevos_sin_terminos_prohibidos(self):
        # Mismo criterio que tests.py (TestArbolServicios, términos fuera de alcance).
        textos = [MENSAJE_MUNICIPIO_AMBIGUO, MENSAJE_MUNICIPIO_INEXISTENTE, MENSAJE_MUNICIPIO_SELECTOR,
                  INDICACION_SELECTOR_TRAS_SUGERENCIA, AVISO_SIN_VIATICOS, ETIQUETA_SEGUIR_SIN_CAMBIOS,
                  *ETIQUETAS_CAMPO.values()]
        for texto in textos:
            for termino in ("cedula", "arl", "certificado", "pago"):
                self.assertNotIn(termino, rv.normalizar(texto), texto)

    def test_horario_de_8_a_6(self):
        self.assertIn("de 8 a. m. a 6 p. m.", dict(CAMPOS_CONTACTO)["horario_visita"])
        self.assertIn("de 8 a. m. a 6 p. m.", MENSAJE_HORARIO_USAR_MENU)


class TestFichaLlegaAlModelo(TestCase):
    """El código DANE y el departamento llegan a ProjectInquiry vía HTTP."""

    def _enviar(self, session_id: str, mensaje: str) -> dict:
        r = self.client.post('/chatbot/api/mensaje/', content_type='application/json',
                             data=json.dumps({'message': mensaje, 'display': mensaje, 'session_id': session_id}))
        self.assertEqual(r.status_code, 200)
        return r.json()

    def test_municipio_codigo_y_departamento_en_la_solicitud(self):
        session_id = ''
        pasos = ['quiero cotizar', 'plomeria_electricidad', '13a', '__seguimos__', '__ir_cotizacion__',
                 '__acepto_datos__', '__sin_mapa__', 'La Unión', mun.valor_boton('76400'), 'urbana', DIRECCION, 'no', '80 m2',
                 '2 meses', 'no', 'Ana Torres', '3109876543', 'ana.divipola@correo.com', '__perfil__propietario_vivienda', '__confirmar_resumen__']
        data = {}
        for paso in pasos:
            data = self._enviar(session_id, paso)
            session_id = data['session_id']
        if data.get('selector'):  # paso del horario: se elige la primera franja libre
            primera = data['selector']['groups'][0]['options'][0]
            self._enviar(session_id, primera['value'])
        inquiry = ProjectInquiry.objects.get(cliente_email='ana.divipola@correo.com')
        self.assertEqual(inquiry.ubicacion_municipio, 'La Unión')
        self.assertEqual(inquiry.municipio_codigo, '76400')
        self.assertEqual(inquiry.departamento, 'Valle del Cauca')
        self.assertTrue(inquiry.aplica_viaticos)
