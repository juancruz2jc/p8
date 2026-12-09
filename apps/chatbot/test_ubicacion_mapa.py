# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_ubicacion_mapa.py
# -----------------------------------------------------------------------------
# PRUEBAS de: punto en el mapa y textos de privacidad.
# Correr: python manage.py test apps.chatbot.test_ubicacion_mapa
# (las marcadas pytest: python -m pytest apps/chatbot/test_ubicacion_mapa.py -q).
# Si cambias a propósito un texto o un paso que se prueba aquí, actualiza la
# aserción; si una prueba falla sin que hayas querido cambiar eso, el error
# está en el código, no en la prueba.
# =============================================================================
"""
test_ubicacion_mapa.py
======================
P3: ubicación de la obra con un punto en el mapa (paso "ubicacion" de
Fase 3, después de la autorización de datos). El geocodificador SIEMPRE va
simulado: estas pruebas nunca llaman a Nominatim.

    python manage.py test apps.chatbot.test_ubicacion_mapa
"""
import json
import socket
import unittest
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.test import TestCase, override_settings

from apps.chatbot.engine import geocodificador as geo
from apps.chatbot.engine import router as chatbot_router
from apps.chatbot.engine.rules import municipios as mun
from apps.chatbot.engine.rules import ubicacion as ub
from apps.chatbot.engine.rules.conversation_manager import (
    AVISO_POLITICA_VIATICOS, AVISO_VIATICOS_RURAL, CAMPOS_CONTACTO, MENSAJE_UBICACION_INVALIDA, MENSAJE_UBICACION_USAR_MAPA,
    SENTINEL_ACEPTO_DATOS, SENTINEL_CONFIRMAR_RESUMEN, SENTINEL_CORREGIR_DATO, SENTINEL_GUARDAR_OBSERVACION,
    SENTINEL_IR_COTIZACION, SENTINEL_OTRO_MUNICIPIO, SENTINEL_SEGUIMOS, SENTINEL_SIN_MAPA,
    ConversationManager, SesionChat,
)
from apps.portal.models import ProjectInquiry

PREGUNTA = dict(CAMPOS_CONTACTO)
CENTRO_POPAYAN = "ubicacion:2.441900,-76.606300"
CAJETE = "ubicacion:2.477784,-76.670680"     # centro poblado de Popayán (DIVIPOLA)
CENTRO_CALI = "ubicacion:3.451600,-76.532000"
# Punto en Popayán y el resto de datos: termina en el resumen (donde se corrige).
HASTA_RESUMEN_CON_MAPA = (CENTRO_POPAYAN, mun.valor_boton("19001"), "urbana", "no", "80 m2", "2 meses", "no",
                          "Ana Torres", "3109876543", "ana@correo.com", "__perfil__propietario_vivienda")

GEO_POPAYAN = {"direccion": "Calle 5, Centro, Popayán, Cauca, Colombia",
               "nombres_municipio": ["Popayán"], "departamento": "Cauca"}
GEO_VEREDA = {"direccion": "Vía a Cajete, Cauca, Colombia",
              "nombres_municipio": ["Cajete"], "departamento": "Cauca"}  # no es un municipio
GEO_CALI = {"direccion": "Carrera 1, San Antonio, Cali, Valle del Cauca, Colombia",
            "nombres_municipio": ["Santiago de Cali"], "departamento": "Valle del Cauca"}


class GeoFalso:
    def __init__(self, salida=None, error=None):
        self.salida, self.error, self.llamadas = salida, error, []

    def __call__(self, lat, lng):
        self.llamadas.append((lat, lng))
        if self.error:
            raise self.error
        return self.salida


class _Base(unittest.TestCase):
    geo_salida = GEO_POPAYAN
    geo_error = None

    def setUp(self):
        self.geo = GeoFalso(self.geo_salida, self.geo_error)
        self.cm = ConversationManager(geocodificador=self.geo)
        self.sesion = SesionChat()
        r = None
        for paso in ("quiero cotizar", "plomeria_electricidad", "13a",
                     SENTINEL_SEGUIMOS, SENTINEL_IR_COTIZACION, SENTINEL_ACEPTO_DATOS):
            r = self.cm.procesar_mensaje(self.sesion, paso)
        self.r_inicio = r

    def di(self, m):
        return self.cm.procesar_mensaje(self.sesion, m)

    def varios(self, *ms):
        r = None
        for m in ms:
            r = self.di(m)
        return r

    @property
    def campo(self):
        return self.cm._campo_pendiente(self.sesion)

    @staticmethod
    def valores(r):
        return [o["value"] for o in (r.get("options") or [])]


class TestPasoUbicacion(_Base):

    def test_el_mapa_va_justo_despues_de_la_autorizacion(self):
        r = self.r_inicio
        self.assertEqual(self.campo, "ubicacion")
        self.assertEqual(r["selector"]["tipo"], "mapa")
        self.assertEqual(r["selector"]["confirm_label"], "Confirmar punto")
        self.assertEqual(self.valores(r), [SENTINEL_SIN_MAPA, "__volver__"])
        self.assertEqual(self.geo.llamadas, [], "no se geocodifica nada antes de confirmar el punto")

    def test_coordenadas_invalidas_no_avanzan(self):
        for valor in ("ubicacion:abc", "ubicacion:2.44", "ubicacion:40.7128,-74.0060",  # Nueva York
                      "ubicacion:2.44,-76.6;DROP", "ubicacion:95,-76"):
            r = self.di(valor)
            self.assertEqual(r["respuesta"], MENSAJE_UBICACION_INVALIDA, valor)
            self.assertEqual(self.campo, "ubicacion", valor)
            self.assertEqual(r["selector"]["tipo"], "mapa", valor)
        r = self.di("en el barrio de mi tía")
        self.assertEqual(r["respuesta"], MENSAJE_UBICACION_USAR_MAPA)
        self.assertEqual(self.geo.llamadas, [])
        self.assertNotIn("latitud", self.sesion.datos)

    def test_popayan_urbano(self):
        r = self.di(CENTRO_POPAYAN)
        self.assertEqual(self.geo.llamadas, [(2.4419, -76.6063)])
        self.assertIn("Calle 5, Centro, Popayán", r["respuesta"])
        self.assertIn("© OpenStreetMap", r["respuesta"])
        self.assertIn("Según el punto que marcaste, la obra queda en Popayán (Cauca). ¿Es correcto?", r["respuesta"])
        self.assertEqual(self.valores(r)[:2], [mun.valor_boton("19001"), SENTINEL_OTRO_MUNICIPIO])
        self.di(mun.valor_boton("19001"))  # "Sí, es correcto"
        r = self.di("urbana")
        self.assertFalse(self.sesion.datos["aplica_viaticos"])
        self.assertEqual(self.campo, "referencia", "con mapa no se pregunta la dirección")
        self.assertIn(PREGUNTA["referencia"], r["respuesta"])
        r = self.varios("casa esquinera de rejas verdes", "80 m2", "2 meses", "no",
                        "Ana Torres", "3109876543", "ana@correo.com", "__perfil__propietario_vivienda")
        self.assertIn("• Ubicación: punto marcado en el mapa (Calle 5, Centro, Popayán, Cauca, Colombia)",
                      r["respuesta"])
        self.assertIn("• Referencia: casa esquinera de rejas verdes", r["respuesta"])
        ficha = self.di(SENTINEL_CONFIRMAR_RESUMEN)["ficha_proyecto"]
        self.assertEqual((ficha["latitud"], ficha["longitud"]), (2.4419, -76.6063))
        self.assertEqual(ficha["fuente_ubicacion"], "mapa")
        self.assertEqual(ficha["municipio_codigo"], "19001")
        self.assertEqual(ficha["direccion"], GEO_POPAYAN["direccion"])
        self.assertEqual(ficha["referencia"], "casa esquinera de rejas verdes")
        self.assertLess(ficha["distancia_km"], 2)


class TestVereda(_Base):
    geo_salida = GEO_VEREDA

    def test_vereda_se_estima_con_el_centro_poblado_mas_cercano(self):
        r = self.di(CAJETE)
        self.assertIn("cerca de Cajete, municipio de Popayán (Cauca). ¿Es correcto?", r["respuesta"])
        self.di(mun.valor_boton("19001"))
        r = self.di("rural")
        self.assertTrue(self.sesion.datos["aplica_viaticos"])
        self.assertIn(AVISO_VIATICOS_RURAL, r["respuesta"])  # N49 (4): zona rural de Popayán


class TestOtroMunicipio(_Base):
    geo_salida = GEO_CALI

    def test_otro_municipio_aplica_viaticos(self):
        r = self.di(CENTRO_CALI)
        self.assertIn("la obra queda en Cali (Valle del Cauca)", r["respuesta"])
        self.di(mun.valor_boton("76001"))
        self.di("urbana")
        self.assertTrue(self.sesion.datos["aplica_viaticos"])
        self.assertGreater(self.sesion.datos["distancia_km"], 100)

    def test_el_cliente_cambia_el_municipio_con_el_catalogo(self):
        self.di(CENTRO_CALI)
        r = self.di(SENTINEL_OTRO_MUNICIPIO)
        self.assertIn(PREGUNTA["ubicacion_municipio"], r["respuesta"])
        self.assertEqual(self.sesion.reintentos_campo_actual, 0)
        self.di("Jamundí")
        self.assertEqual(mun.nombre(self.sesion.datos["municipio_codigo"]), "Jamundí")
        self.assertEqual(self.campo, "ubicacion_zona")


class TestGeocodificadorCaido(_Base):
    geo_error = socket.timeout("timed out")

    def test_el_flujo_continua_y_el_municipio_se_estima(self):
        r = self.di(CENTRO_POPAYAN)
        self.assertEqual(self.campo, "ubicacion_municipio")
        self.assertEqual(self.sesion.datos["direccion"], "")
        self.assertIn("Listo, guardé el punto del mapa.", r["respuesta"])
        self.assertIn("Popayán (Cauca)", r["respuesta"])
        self.di(mun.valor_boton("19001"))
        self.assertEqual(self.sesion.datos["municipio_codigo"], "19001")


class TestCaminoEscrito(_Base):

    def test_no_puedo_usar_el_mapa(self):
        r = self.di(SENTINEL_SIN_MAPA)
        self.assertIn(PREGUNTA["ubicacion_municipio"], r["respuesta"])
        r = self.varios("Popayán", "urbana")
        self.assertIn(PREGUNTA["direccion"], r["respuesta"], "en el camino escrito sí se pide la dirección")
        r = self.di("Carrera 9 # 4-35, barrio Valencia")
        self.assertIn(PREGUNTA["referencia"], r["respuesta"])
        r = self.varios("no", "80 m2", "2 meses", "no", "Ana Torres", "3109876543", "ana@correo.com", "__perfil__propietario_vivienda")
        self.assertNotIn("Ubicación:", r["respuesta"])
        self.assertIn("• Dirección: Carrera 9 # 4-35, barrio Valencia", r["respuesta"])
        ficha = self.di(SENTINEL_CONFIRMAR_RESUMEN)["ficha_proyecto"]
        self.assertEqual(ficha["fuente_ubicacion"], "escrito")
        self.assertIsNone(ficha["latitud"])
        self.assertEqual(ficha["referencia"], "")
        self.assertEqual(self.geo.llamadas, [])


class TestReferenciaComoObservacion(_Base):

    def test_pregunta_en_la_referencia_ofrece_guardarla_tal_cual(self):
        self.varios(CENTRO_POPAYAN, mun.valor_boton("19001"), "urbana")
        texto = "¿sirve si pongo que es la casa al lado de la iglesia?"
        r = self.di(texto)
        self.assertIn("Guardar como referencia", [o["label"] for o in r["options"]])
        self.di(SENTINEL_GUARDAR_OBSERVACION)
        self.assertEqual(self.sesion.datos["referencia"], texto)
        self.assertEqual(self.campo, "area_m2")

    def test_volver_o_cancelar_dentro_de_la_referencia_no_ejecutan_comandos(self):
        self.varios(CENTRO_POPAYAN, mun.valor_boton("19001"), "urbana")
        self.di("hay que volver a la izquierda en la tienda")
        self.assertEqual(self.sesion.datos["referencia"], "hay que volver a la izquierda en la tienda")
        self.assertEqual(self.campo, "area_m2")


class TestCorreccionDeUbicacion(_Base):

    def test_desde_el_resumen_corregir_la_ubicacion_vuelve_al_mapa(self):
        self.varios(CENTRO_POPAYAN, mun.valor_boton("19001"), "urbana", "no", "80 m2", "2 meses", "no",
                    "Ana Torres", "3109876543", "ana@correo.com", "__perfil__propietario_vivienda")
        r = self.di(SENTINEL_CORREGIR_DATO)
        self.assertIn("__corregir__ubicacion", self.valores(r))
        r = self.di("__corregir__ubicacion")
        self.assertEqual(r["selector"]["tipo"], "mapa")
        self.assertEqual(r["selector"]["punto"], [2.4419, -76.6063], "el mapa abre en el punto actual")
        self.assertIn(SENTINEL_SIN_MAPA, self.valores(r))
        self.geo.salida = GEO_CALI
        r = self.di(CENTRO_CALI)
        self.assertIn("Cali (Valle del Cauca)", r["respuesta"])
        r = self.di(mun.valor_boton("76001"))
        self.assertTrue(self.sesion.en_resumen, "vuelve al resumen")
        self.assertEqual(self.sesion.datos["latitud"], 3.4516)
        self.assertTrue(self.sesion.datos["aplica_viaticos"], "recalcula viáticos")
        self.assertIn(AVISO_POLITICA_VIATICOS, r["respuesta"])
        self.assertEqual(self.sesion.datos["nombre"], "Ana Torres", "no borra lo demás")

    def test_a_mitad_de_los_datos_se_deja_para_el_resumen(self):
        self.varios(CENTRO_POPAYAN, mun.valor_boton("19001"), "urbana")
        r = self.di("quiero cambiar el municipio")
        self.assertIsNone(self.sesion.correccion)
        self.assertIn("ahí podrás cambiar el municipio", r["respuesta"])
        self.assertEqual(self.campo, "referencia")
        self.assertEqual(self.sesion.datos["latitud"], 2.4419, "no se borra nada")

    def test_corregir_municipio_ofrece_el_camino_escrito(self):
        self.varios(*HASTA_RESUMEN_CON_MAPA)
        r = self.di("quiero cambiar el municipio")
        self.assertEqual(self.sesion.correccion["campo"], "ubicacion")
        self.assertIn(SENTINEL_SIN_MAPA, self.valores(r))
        self.di(SENTINEL_SIN_MAPA)
        self.di("Timbío")
        self.assertEqual(mun.nombre(self.sesion.datos["municipio_codigo"]), "Timbío")
        self.assertEqual(self.sesion.correccion["campo"], "direccion", "sin el punto, pide la dirección")


class TestValidacionYEstimacion(unittest.TestCase):

    def test_parsear(self):
        self.assertEqual(ub.parsear("ubicacion:2.4419,-76.6063"), (2.4419, -76.6063))
        self.assertEqual(ub.parsear("ubicacion:12.5781,-81.7072"), (12.5781, -81.7072))  # San Andrés
        for malo in ("ubicacion:2.44,-60.0", "ubicacion:-5,-75", "2.44,-76.6", "ubicacion:", "ubicacion:1e3,2"):
            self.assertIsNone(ub.parsear(malo), malo)

    def test_municipio_del_geocodificador_se_valida_contra_divipola(self):
        self.assertEqual(ub.estimar_municipio(3.4516, -76.532, GEO_CALI).codigo, "76001")
        inventado = {"nombres_municipio": ["Ciudad Gótica"], "departamento": "Cauca"}
        estimado = ub.estimar_municipio(2.4419, -76.6063, inventado)
        self.assertEqual((estimado.codigo, estimado.origen), ("19001", "centro_poblado"))

    def test_distancia_haversine(self):
        self.assertAlmostEqual(mun.distancia_km(2.4448, -76.6147, 3.4516, -76.532), 112, delta=2)


class TestNominatim(TestCase):
    """Cliente real con la red simulada: política de uso de Nominatim."""

    def setUp(self):
        cache.clear()

    def _respuesta(self, cuerpo: dict):
        r = MagicMock()
        r.read.return_value = json.dumps(cuerpo).encode()
        r.__enter__.return_value = r
        return r

    def test_envia_solo_coordenadas_con_user_agent_y_timeout_y_usa_cache(self):
        cuerpo = {"display_name": "Calle 5, Popayán, Cauca, Colombia",
                  "address": {"city": "Popayán", "state": "Cauca", "country_code": "co"}}
        with patch("urllib.request.urlopen", return_value=self._respuesta(cuerpo)) as urlopen:
            cliente = geo.Nominatim("contacto@p8.example")
            r1 = cliente(2.4419, -76.6063)
            r2 = cliente(2.4419, -76.6063)
        self.assertEqual(urlopen.call_count, 1, "la segunda consulta sale de la caché")
        peticion = urlopen.call_args.args[0]
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 5)
        self.assertIn("contacto@p8.example", peticion.get_header("User-agent"))
        consulta = peticion.full_url.split("?", 1)[1]
        claves = {par.split("=")[0] for par in consulta.split("&")}
        self.assertEqual(claves, {"format", "lat", "lon", "zoom", "addressdetails", "accept-language"})
        self.assertEqual(r1, r2)
        self.assertEqual(r1["nombres_municipio"], ["Popayán"])

    def test_timeout_devuelve_none_sin_datos_en_el_log(self):
        with patch("urllib.request.urlopen", side_effect=socket.timeout("timed out")), \
                self.assertLogs("apps.chatbot.engine.geocodificador", level="INFO") as logs:
            self.assertIsNone(geo.Nominatim("contacto@p8.example")(2.4419, -76.6063))
        self.assertNotIn("2.44", "\n".join(logs.output))

    @override_settings(GEOCODER="nominatim", GEOCODER_CONTACTO="")
    def test_sin_contacto_no_se_usa_nominatim(self):
        self.assertIsInstance(geo.obtener_geocodificador(), geo.SinGeocodificador)

    @override_settings(GEOCODER="ninguno", GEOCODER_CONTACTO="x@y.co")
    def test_geocoder_ninguno(self):
        self.assertIsInstance(geo.obtener_geocodificador(), geo.SinGeocodificador)


class TestViaHTTPYReconstruccion(TestCase):

    def _enviar(self, session_id, mensaje):
        r = self.client.post('/chatbot/api/mensaje/', content_type='application/json',
                             data=json.dumps({'message': mensaje, 'display': mensaje, 'session_id': session_id}))
        self.assertEqual(r.status_code, 200)
        return r.json()

    # Sin depender de .env: destinatario y backend de correo de prueba.
    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
                       EMAIL_HOST_USER='equipo@prueba.p8', NOTIFICACIONES_ADMIN_EMAIL='equipo@prueba.p8')
    def test_mapa_por_el_endpoint_actual_y_estado_reconstruido(self):
        with patch.object(chatbot_router._manager, "geocodificador", GeoFalso(GEO_POPAYAN)):
            session_id, data = '', {}
            for paso in ['quiero cotizar', 'plomeria_electricidad', '13a', '__seguimos__',
                         '__ir_cotizacion__', '__acepto_datos__']:
                data = self._enviar(session_id, paso)
                session_id = data['session_id']
            self.assertEqual(data['selector']['tipo'], 'mapa')
            estado = self.client.get(f'/chatbot/api/estado/?session_id={session_id}').json()
            self.assertEqual(estado['selector']['tipo'], 'mapa', 'el mapa se reconstruye al reabrir')

            for paso in [CENTRO_POPAYAN, mun.valor_boton('19001'), 'urbana', 'frente a la cancha', '80 m2',
                         '2 meses', 'no', 'Ana Torres', '3109876543', 'ana.mapa@correo.com', '__perfil__propietario_vivienda', '__confirmar_resumen__']:
                data = self._enviar(session_id, paso)
            if data.get('selector'):
                self._enviar(session_id, data['selector']['groups'][0]['options'][0]['value'])
        inquiry = ProjectInquiry.objects.get(cliente_email='ana.mapa@correo.com')
        self.assertEqual(inquiry.fuente_ubicacion, 'mapa')
        self.assertEqual(f"{inquiry.latitud:.4f},{inquiry.longitud:.4f}", "2.4419,-76.6063")
        self.assertEqual(inquiry.referencia, 'frente a la cancha')
        self.assertEqual(inquiry.departamento, 'Cauca')
        self.assertIsNotNone(inquiry.distancia_km)
        self.assertIn('Ref.: frente a la cancha', inquiry.citas.first().ubicacion)
        # Correo al dueño con los enlaces del punto.
        from django.core import mail
        cuerpo = "\n".join(m.body for m in mail.outbox)
        self.assertIn('https://www.google.com/maps/search/?api=1&query=2.441900,-76.606300', cuerpo)
        self.assertIn('https://www.google.com/maps/dir/?api=1&destination=2.441900,-76.606300', cuerpo)
        self.assertIn('km en línea recta', cuerpo)


# ---------------------------------------------------------------------------
# Ajustes a P3: camino escrito en correcciones, fuera de Colombia, celular
# obligatorio, textos.
# ---------------------------------------------------------------------------
from apps.chatbot.engine.rules.conversation_manager import (  # noqa: E402
    MENSAJE_CELULAR_OBLIGATORIO, MENSAJE_MUNICIPIO_INEXISTENTE, MENSAJE_PUNTO_FUERA_DE_COLOMBIA,
    MENSAJE_SOLO_COLOMBIA, SENTINEL_CANCELAR_SOLICITUD, SENTINEL_CORREGIR_CANCELAR,
)

CLAVES_PUNTO = ("latitud", "longitud", "distancia_km")


class TestCorreccionPorCaminoEscrito(_Base):

    """Corrección de la ubicación desde el resumen final (los datos ya dados
    se corrigen ahí, no a mitad de la toma de datos)."""

    def _hasta_resumen_con_mapa(self):
        self.varios(*HASTA_RESUMEN_CON_MAPA)
        self.assertTrue(self.sesion.en_resumen)

    def test_municipio_escrito_borra_el_punto_y_pide_la_direccion(self):
        self._hasta_resumen_con_mapa()
        self.di("quiero corregir el municipio")
        self.di(SENTINEL_SIN_MAPA)
        r = self.di("Cali")
        for clave in CLAVES_PUNTO:
            self.assertNotIn(clave, self.sesion.datos, clave)
        self.assertEqual(self.sesion.datos["fuente_ubicacion"], "escrito")
        self.assertNotIn("direccion", self.sesion.datos, "la geocodificada se borra")
        self.assertTrue(self.sesion.datos["aplica_viaticos"], "recalcula viáticos (Cali)")
        self.assertIn("escríbeme la dirección", r["respuesta"])
        self.assertEqual(self.sesion.correccion["campo"], "direccion")
        r = self.di("Carrera 1 # 2-3, barrio San Antonio")
        self.assertIsNone(self.sesion.correccion)
        self.assertTrue(self.sesion.en_resumen, "vuelve al resumen")
        self.assertIn("• Dirección: Carrera 1 # 2-3, barrio San Antonio", r["respuesta"])
        ficha = self.di(SENTINEL_CONFIRMAR_RESUMEN)["ficha_proyecto"]
        self.assertIsNone(ficha["latitud"])
        self.assertIsNone(ficha["distancia_km"])
        self.assertEqual(ficha["fuente_ubicacion"], "escrito")
        self.assertEqual(ficha["direccion"], "Carrera 1 # 2-3, barrio San Antonio")

    def test_direccion_escrita_borra_el_punto_y_conserva_el_municipio(self):
        self._hasta_resumen_con_mapa()
        self.di("cambiar la dirección")
        self.assertEqual(self.sesion.correccion["objetivo"], "direccion")
        self.di(SENTINEL_SIN_MAPA)
        self.di("Carrera 9 # 4-35, barrio Valencia")
        for clave in CLAVES_PUNTO:
            self.assertNotIn(clave, self.sesion.datos, clave)
        self.assertEqual(self.sesion.datos["direccion"], "Carrera 9 # 4-35, barrio Valencia")
        self.assertEqual(self.sesion.datos["municipio_codigo"], "19001")
        self.assertFalse(self.sesion.datos["aplica_viaticos"])
        self.assertTrue(self.sesion.en_resumen)

    def test_cancelar_la_correccion_conserva_el_punto(self):
        self._hasta_resumen_con_mapa()
        self.di("quiero corregir el municipio")
        self.di(SENTINEL_SIN_MAPA)
        self.di(SENTINEL_CORREGIR_CANCELAR)  # "No era una corrección"
        self.assertEqual(self.sesion.datos["latitud"], 2.4419)
        self.assertEqual(self.sesion.datos["fuente_ubicacion"], "mapa")
        self.assertTrue(self.sesion.en_resumen)

    def test_del_escrito_al_mapa_no_se_salta_ni_repite_pasos(self):
        self.varios(SENTINEL_SIN_MAPA, "Popayán", "urbana", "Carrera 9 # 4-35, barrio Valencia",
                    "no", "80 m2", "2 meses", "no", "Ana Torres", "3109876543", "ana@correo.com", "__perfil__propietario_vivienda")
        self.assertTrue(self.sesion.en_resumen)
        self.di("quiero corregir el municipio")
        self.di(CENTRO_POPAYAN)
        r = self.di(mun.valor_boton("19001"))
        self.assertEqual(self.sesion.datos["fuente_ubicacion"], "mapa")
        self.assertTrue(self.sesion.en_resumen, "vuelve al resumen")
        self.assertIsNone(self.cm._campo_pendiente(self.sesion))
        r = self.di(SENTINEL_CONFIRMAR_RESUMEN)
        self.assertTrue(self.sesion.finalizada, "no vuelve a pedir datos ya dados")


GEO_ECUADOR = {"fuera_de_colombia": True}
QUITO = "ubicacion:-0.180653,-78.467834"   # dentro del rectángulo de parsear()


class TestFueraDeColombia(_Base):
    geo_salida = GEO_ECUADOR

    def test_punto_en_ecuador_se_rechaza(self):
        r = self.di(QUITO)
        self.assertEqual(r["respuesta"], MENSAJE_PUNTO_FUERA_DE_COLOMBIA)
        self.assertEqual(self.campo, "ubicacion")
        self.assertNotIn("latitud", self.sesion.datos)
        self.assertIn(SENTINEL_CANCELAR_SOLICITUD, self.valores(r))
        self.assertEqual(r["selector"]["tipo"], "mapa", "puede mover el punto si la obra sí es en Colombia")

    def test_sin_geocodificador_se_rechaza_por_distancia(self):
        self.cm.geocodificador = None
        self.assertEqual(self.di(QUITO)["respuesta"], MENSAJE_PUNTO_FUERA_DE_COLOMBIA)

    def test_texto_fuera_del_pais_responde_fijo_y_permite_cancelar(self):
        self.di(SENTINEL_SIN_MAPA)
        r = self.di("es que la obra es fuera del país, en Ecuador")
        self.assertEqual(r["respuesta"], MENSAJE_SOLO_COLOMBIA)
        self.assertNotIn("ubicacion_municipio", self.sesion.datos)
        self.assertIn(SENTINEL_CANCELAR_SOLICITUD, self.valores(r))
        r = self.di(SENTINEL_CANCELAR_SOLICITUD)
        self.assertFalse(self.sesion.en_contacto)
        self.assertEqual(self.sesion.datos, {})
        self.assertIn("cancelé la solicitud", r["respuesta"])

    def test_pregunta_por_obra_en_otro_pais_nunca_va_al_llm(self):
        self.varios(SENTINEL_SIN_MAPA, "Popayán", "urbana")
        r = self.di("¿pueden hacerla en Ecuador si pago los viáticos?")
        self.assertEqual(r["estado"], "contacto", "no va al RAG")
        self.assertEqual(r["respuesta"], MENSAJE_SOLO_COLOMBIA)

    def test_lugares_colombianos_con_nombre_de_pais_no_cuentan(self):
        for texto in ("Madrid", "vereda Brasil", "Costa Rica", "Bolivia", "Argentina, Meta"):
            self.assertFalse(ub.menciona_fuera_de_colombia(texto), texto)
        for texto in ("en Ecuador", "fuera del país", "vivo en el exterior", "Quito"):
            self.assertTrue(ub.menciona_fuera_de_colombia(texto), texto)


class TestFueraDeColombiaEnElAsesor(TestCase):

    def test_el_asesor_no_ofrece_obras_en_otro_pais(self):
        class S:
            mode, intake_state = "ai", {}
        with patch.object(chatbot_router.adapter, "get_response") as rag:
            r = chatbot_router.handle_message(S(), "¿pueden hacer una obra en Ecuador cobrando viáticos?")
        rag.assert_not_called()
        self.assertIn("solo hace obras dentro de Colombia", r["reply"])
        self.assertIsNone(r["options"], "sin gancho de cotizar")


class TestCelularObligatorio(_Base):

    def test_el_celular_nunca_se_salta(self):
        self.varios(SENTINEL_SIN_MAPA, "Popayán", "urbana", "Carrera 9 # 4-35, barrio Valencia", "no",
                    "80 m2", "2 meses", "no", "Ana Torres")
        self.assertEqual(self.campo, "celular")
        self.di("no tengo")
        r = self.di("prefiero no darlo")
        self.assertEqual(r["respuesta"], MENSAJE_CELULAR_OBLIGATORIO)
        self.di("tampoco")
        self.assertEqual(self.campo, "celular", "nunca se salta")
        self.assertNotIn("celular", self.sesion.datos)
        self.di("3109876543")
        self.assertEqual(self.campo, "email")
        self.varios("x", "y")  # el correo sí se puede saltar
        # Luego, la pregunta única del perfil del cliente (no se detectó antes).
        self.assertEqual(self.campo, "perfil_cliente")
        self.di("__perfil__no_decir")
        self.assertTrue(self.sesion.en_resumen)


class TestTextosAjustados(TestCase):

    def test_mensaje_y_selector(self):
        self.assertEqual(MENSAJE_MUNICIPIO_INEXISTENTE, "No encuentro ese lugar en mi listado. ¿Me lo escribes "
                                                        "de otra forma? Si es una vereda, escribe su municipio.")
        self.assertEqual(mun.selector()["placeholder"], "Busca tu municipio o centro poblado")

    def test_autorizacion_y_politica(self):
        # N14: consentimiento corto; el detalle (clasificación, servicios
        # externos fuera de Colombia, coordenadas sin datos de contacto) pasó
        # a la Política de privacidad.
        texto = ConversationManager()._texto_autorizacion_datos()
        for fragmento in ("la ubicación de la obra", "el uso del mapa y de servicios externos",
                          "[Política de privacidad](/politica-privacidad/)", "para estos fines?"):
            self.assertIn(fragmento, texto)
        r = self.client.get("/politica-privacidad/")
        for fragmento in ("Ubicación de la obra", "Perfil y priorización", "revocar en cualquier momento",
                          "reglas fijas", "Nominatim", "312 319 8088", "CLL 13 NRO 11A 06",
                          "con lo que nos cuentes en la conversación", "priorizar su atención", "fuera de Colombia",
                          "nunca tu nombre ni tus datos de contacto", "OpenStreetMap"):
            self.assertContains(r, fragmento)
