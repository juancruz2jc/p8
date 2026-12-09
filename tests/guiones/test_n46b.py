# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n46b.py
# -----------------------------------------------------------------------------
# Pruebas N46b (ajustes finales antes del piloto v2). Sin red ni modelo real.
# 1. Costo de la visita en el 05 (y el 01) alineado con la regla del dueño:
#    gratis en Popayán, Silvia, Piendamó, Timbío y El Tambo; más lejos o en
#    zona rural, viáticos acordados.
# 2. Pregunta de precio con el trabajo y la cantidad («cuánto cuestan 4
#    ventanas», «una puerta», «3 sanitarios», «un mesón»): anota, da el total
#    con el 04 y nunca termina en «¿Qué trabajo quieres hacer?».
# 3. c132: «cuánto cuestan 2 sanitarios» guarda la cantidad (no la repregunta).
# 4. Saludo a mitad de conversación: «¡Hola de nuevo!» y la pregunta del paso,
#    por reglas, sin marcar nada «por medir».
# 6. Casa desde cero (c134): tras los rangos por etapa, la recomendación de
#    hablar con una persona con los botones de N45.
# 7. Revisión por sentido de los caminos (pregunta_alguna, sentido).
# Correr: python manage.py test tests.guiones.test_n46b --parallel 1
# =============================================================================
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from apps.chatbot.engine import conductor
from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import conductor_memoria as cm
from tests.guiones import precios_04 as p04
from tests.guiones.caminos import motor_caminos as mc
from tests.guiones.test_n30 import _Conversacion

DOCS = Path(settings.BASE_DIR) / "chatbot_p8" / "data" / "documentos"
CERCANOS = ("Silvia", "Piendamó", "Timbío", "El Tambo")


def _cantidad(conv, indice: int = 0):
    servicio = conv.estado()["servicios"][indice]
    return (servicio.get("cantidad") or {}).get("valor")


class CostoVisitaDocumentosTests(SimpleTestCase):
    """1: ningún texto del 05 dice que la visita es gratis SOLO en Popayán."""

    def test_05_alineado(self):
        texto = (DOCS / "05_Proceso_Trabajo_P8.txt").read_text(encoding="utf-8")
        for linea in texto.splitlines():
            if "visita de inspección" in linea and ("gratuita" in linea or "ningún costo" in linea):
                for municipio in CERCANOS:
                    self.assertIn(municipio, linea, linea)
        self.assertIn("los viáticos se acuerdan con el cliente", texto)

    def test_01_viaticos_con_los_municipios(self):
        texto = (DOCS / "01_Cobertura_Geografica_P8.txt").read_text(encoding="utf-8")
        self.assertIn("antes de confirmar cualquier visita o proyecto fuera de Popayán, Silvia, Piendamó, Timbío y "
                      "El Tambo, o en zona rural", texto)


class PrecioConCantidadTests(_Conversacion):
    """2 y 3: la pregunta de precio con el trabajo y la cantidad."""

    def _turno(self, *mensajes):
        conv = self.charla(list(mensajes))
        return conv, conv.turnos[-1]

    def _sigue(self, turno):
        self.assertNotIn("¿Qué trabajo quieres hacer?", turno["reply"])
        self.assertTrue(turno["reply"].endswith(cfg.PREGUNTA_SEGUIR), turno["reply"])
        self.assertEqual(turno["conductor"], 0)

    def test_cuatro_ventanas(self):
        conv, turno = self._turno("cuánto cuestan 4 ventanas")
        self.assertIn("Con 4 unidades", turno["reply"])
        self.assertIn("en aluminio:", turno["reply"])
        self.assertEqual(_cantidad(conv), 4)
        self._sigue(turno)

    def test_una_puerta(self):
        conv, turno = self._turno("cuánto vale una puerta")
        self.assertIn("por unidad con materiales", turno["reply"])
        self.assertEqual(_cantidad(conv), 1)
        self._sigue(turno)

    def test_tres_sanitarios(self):
        conv, turno = self._turno("precio de 3 sanitarios")
        mo = p04.servicio("plomeria_electricidad:13a")["precio_solo_mano_obra"]["min"]
        self.assertIn(f"{p04.pesos(mo * 3)} de instalación", turno["reply"])
        self.assertEqual(_cantidad(conv), 3)
        self._sigue(turno)

    def test_un_meson(self):
        conv, turno = self._turno("cuánto cuesta un mesón")
        self.assertIn("por mesón con materiales", turno["reply"])
        self.assertEqual(_cantidad(conv), 1)
        self._sigue(turno)

    def test_ventanas_en_aluminio_guarda_la_cantidad(self):
        conv, turno = self._turno("cuánto cuestan 4 ventanas en aluminio")
        self.assertIn("Para la ventana en aluminio, con 4 unidades", turno["reply"])
        self.assertEqual(_cantidad(conv), 4)
        self._sigue(turno)

    def test_c132_no_repregunta_la_cantidad(self):
        conv, turno = self._turno("cuánto cuesta reparar un sanitario", "cuánto cuestan 2 sanitarios")
        self.assertIn("Con 2 unidades", turno["reply"])
        self.assertNotIn("¿Cuántos sanitarios son?", turno["reply"])
        self.assertEqual(_cantidad(conv), 2)
        self._sigue(turno)

    def test_plural_con_barra(self):
        servicio = {"tipo": {"valor": "Instalación/cambio de ventana en aluminio", "origen": "dicho"}}
        self.assertEqual(cm.plural(servicio), "ventanas en aluminio")
        self.assertEqual(cm.pregunta_cantidad(servicio), "¿Cuántas ventanas en aluminio son?")


class SaludoEnProyectoTests(_Conversacion):
    """4: «hola», «buenas», «hola?» con un trabajo anotado."""

    def test_hola_repite_la_pregunta_pendiente(self):
        for saludo in ("hola", "buenas"):
            conv = self.charla(["quiero cambiar el piso", saludo])
            previa, turno = conv.turnos[-2], conv.turnos[-1]
            self.assertTrue(turno["reply"].startswith(cfg.SALUDO_EN_PROYECTO), turno["reply"])
            self.assertIn(previa["reply"].split("?")[0].split("¿")[-1], turno["reply"])
            self.assertNotIn("No te entendí", turno["reply"])
            self.assertEqual(turno["conductor"], 0)
            # Saludar no marca la medida «por medir en la visita».
            self.assertIsNone(conv.estado()["servicios"][0].get("medida"))

    def test_hola_con_la_oferta(self):
        conv = self.charla(["quiero cambiar el piso", "son 20 m2", "hola?"])
        turno = conv.turnos[-1]
        self.assertEqual(turno["reply"], f"{cfg.SALUDO_EN_PROYECTO} {cfg.PREGUNTA_SEGUIR}")
        self.assertEqual(turno["botones"], ["Sí, sigamos", "Todavía no"])
        self.assertEqual(turno["conductor"], 0)

    def test_regla_exenta_de_la_invariante(self):
        self.assertIn("saludo_en_proyecto", conductor.REGLAS_DATOS_PROPIAS)


class ObraNuevaConPersonaTests(_Conversacion):
    """6, c134: la casa desde cero, como la bodega."""

    def test_casa_con_recomendacion(self):
        conv = self.charla(["cuánto cuesta construir una casa"])
        turno = conv.turnos[-1]
        self.assertIn("se cotiza por etapas", turno["reply"])
        self.assertTrue(turno["reply"].endswith(cm.OBRA_NUEVA_PERSONA), turno["reply"])
        self.assertNotIn(cfg.PREGUNTA_SEGUIR, turno["reply"])
        self.assertEqual(turno["botones"], ["Prefiero hablar con una persona", "Seguir con mis datos"])

    def test_tras_la_pregunta_del_proyecto(self):
        conv = self.charla(["quiero construir una casa", "cuánto cuesta?"])
        self.assertTrue(conv.turnos[-1]["reply"].endswith(cm.OBRA_NUEVA_PERSONA))

    def test_seguir_con_mis_datos(self):
        conv = self.charla(["cuánto cuesta construir una casa", "Seguir con mis datos"])
        self.assertIn("datos personales", conv.turnos[-1]["reply"])


class _ConvFalsa:
    def __init__(self, reply: str):
        self.turnos = [{"cliente": "m", "reply": reply, "conductor": 1}]

    def estado(self):
        return {"servicios": []}

    def solicitud(self):
        return None


class RevisionPorSentidoTests(SimpleTestCase):
    """7: c120 y c142 aceptan otra redacción con el mismo sentido."""

    def test_pregunta_alguna(self):
        espera = {"pregunta_alguna": {"m": ["cuántas", "tamaño"]}}
        self.assertEqual(mc.revisar_final(espera, _ConvFalsa("¡Claro! ¿De qué tamaño son las ventanas?")), [])
        self.assertTrue(mc.revisar_final(espera, _ConvFalsa("¡Claro! ¿En qué ciudad es la obra?")))

    def test_sentido(self):
        espera = {"sentido": {"m": [["lunes"], ["otra fecha", "otro día"], ["equipo", "acuerd"]]}}
        bien = "Nuestras visitas técnicas son los lunes; si ese día no te sirve, el equipo acuerda otra fecha contigo."
        self.assertEqual(mc.revisar_final(espera, _ConvFalsa(bien)), [])
        self.assertTrue(mc.revisar_final(espera, _ConvFalsa("Las visitas son los lunes.")))
