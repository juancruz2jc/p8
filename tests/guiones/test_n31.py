# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n31.py
# -----------------------------------------------------------------------------
# Pruebas N31 (sin red; modelo simulado). Origen: repetición de la batería con
# el modelo real (6-dic-2026, 37/37 ok).
# - Parte 1: la medida sin asignar entre dos trabajos se pregunta otra vez al
#   avanzar; si sigue sin respuesta, queda como nota de la solicitud.
# - Parte 2: «Área: por medir en la visita» en el resumen, la solicitud y el panel.
# - Parte 3: en la toma de datos, las preguntas del modelo se quitan (queda la
#   del paso, por la regla).
# - Parte 4: tercer desvío en el consentimiento: el texto corto, sin «Sigo aquí contigo».
# - Parte 5: probar_caminos con la columna «modelo_usado» y el resumen por proveedor.
# Correr: python manage.py test tests.guiones.test_n31 --parallel 1
# =============================================================================
from django.test import SimpleTestCase

from apps.chatbot.engine import conductor
from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.management.commands import probar_caminos as prc
from apps.portal.models import ProjectInquiry
from tests.guiones.caminos import escenarios as e
from tests.guiones.caminos import motor_caminos as mc
from tests.guiones.conductor_falso import salida
from tests.guiones.test_n30 import _Conversacion

PREGUNTA_30 = "¿Esos 30 m² son de la pintura o del enchape de cerámica?"
NOTA_30 = "El cliente mencionó unos 30 m² sin precisar a qué servicio pertenecen"  # N39: texto del dueño
# N47 (4): «también enchaparla» ahora pregunta la medida del enchape (la de 30 m²
# ya no queda suelta): la medida ambigua sale de «pintar y enchapar» en un solo mensaje.
ANTES = list(e.N37_INICIO) + ["Pero quisiera antes el precio"]
MODELO = e.MODELO_N39


class MedidaSinAsignarTests(_Conversacion):
    """Parte 1."""

    # N39 (tope estricto, decisión del dueño): ANTES ya muestra la pregunta dos
    # veces (al dar los 30 m² y al cerrar «Pero quisiera antes el precio»): el
    # «Sí, sigamos» siguiente la deja como nota y pasa a los datos.
    def test_repregunta_y_nota(self):
        conv = self.charla(ANTES + ["Sí, sigamos", "no sé", mc.DATOS, mc.VISITA], MODELO)
        self.assertIn("30 m² que me dijiste", conv.turnos[2]["reply"])
        self.assertIn("dejo los 30 m² anotados", conv.turnos[3]["reply"])
        self.assertIn("datos personales", conv.turnos[3]["reply"])
        solicitud = conv.solicitud()
        self.assertIsNotNone(solicitud)
        self.assertIn(NOTA_30, solicitud.observaciones)

    def test_repregunta_y_sigue_sin_responder(self):
        conv = self.charla(ANTES + ["Sí, sigamos", "Sí, sigamos"], MODELO)
        self.assertIn("datos personales", conv.turnos[3]["reply"])
        self.assertEqual(conv.estado().get("notas_solicitud"), [NOTA_30])

    def test_repregunta_una_sola_vez(self):
        conv = self.charla(ANTES + ["Sí, sigamos", "no sé", "Acepto"], MODELO)
        veces = sum(1 for t in conv.turnos if "30 m² son de la pintura" in t["reply"] or "30 m² que me dijiste" in t["reply"])
        self.assertEqual(veces, 2)

    def test_al_avanzar_la_asigna(self):
        # Sin la pregunta de precio de por medio: «Sí, sigamos» la pregunta por
        # segunda vez y el nombre de un trabajo la asigna y sigue a los datos.
        conv = self.charla(ANTES[:-1] + ["Sí, sigamos", "La pintura"], MODELO)
        # La segunda vez, con la otra forma (no repite el texto del turno anterior).
        self.assertEqual(conv.turnos[2]["reply"], "Y los 30 m² que me dijiste, ¿son de la pintura o del enchape de cerámica?")
        self.assertTrue(conv.turnos[3]["reply"].startswith("Listo, anoté 30 m² para la pintura."),
                        conv.turnos[3]["reply"])
        self.assertIn("datos personales", conv.turnos[3]["reply"])
        self.assertFalse(conv.estado().get("notas_solicitud"))


class AreaPorMedirTests(_Conversacion):
    """Parte 2."""

    def test_resumen_y_solicitud(self):
        conv = self.charla([e.CASA, "No la sé", "Si, también enchaparla, se puede?", "Sí, sigamos",
                            mc.DATOS, mc.VISITA])
        resumen = next(t["reply"] for t in conv.turnos if t["reply"].startswith("Antes de enviar"))
        self.assertIn("• Área: por medir en la visita", resumen)
        self.assertTrue(conv.solicitud().area_por_medir)

    def test_un_servicio_no_se(self):
        conv = self.charla([e.CASA, "No la sé", "Sí, sigamos", mc.DATOS])
        resumen = next(t["reply"] for t in conv.turnos if t["reply"].startswith("Antes de enviar"))
        self.assertIn("Área: por medir en la visita", resumen)
        self.assertNotIn("pendiente para la visita técnica", resumen)

    def test_con_medida_no_dice_por_medir(self):
        conv = self.charla([e.SALA, "Sí, sigamos", mc.DATOS])
        resumen = next(t["reply"] for t in conv.turnos if t["reply"].startswith("Antes de enviar"))
        self.assertNotIn("por medir", resumen)

    def test_panel(self):
        conv = self.charla([e.CASA, "No la sé", "Si, también enchaparla, se puede?", "Sí, sigamos",
                            mc.DATOS, mc.VISITA])
        from django.contrib.auth.models import Group, User
        from apps.admin_panel.roles import ADMIN_GROUP
        usuario = User.objects.create_user("admin_n31")
        usuario.groups.add(Group.objects.get_or_create(name=ADMIN_GROUP)[0])
        self.client.force_login(usuario)
        from django.urls import reverse
        r = self.client.get(reverse("admin_panel:solicitud_detalle", args=[conv.solicitud().pk]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Por medir en la visita")

    def test_propiedad(self):
        s = ProjectInquiry(area_m2=None, servicios_detalle=[{"area_pendiente": True}])
        self.assertTrue(s.area_por_medir)
        s = ProjectInquiry(area_m2=40, servicios_detalle=[{"area_pendiente": True}])
        self.assertFalse(s.area_por_medir)
        s = ProjectInquiry(area_m2=None, servicios_detalle=[{"area_pendiente": False}])
        self.assertFalse(s.area_por_medir)


class PreguntaDelModeloEnDatosTests(_Conversacion):
    """Parte 3."""

    def test_quita_la_pregunta_ajena(self):
        modelo = {"¿y ustedes venden seguros?": salida(
            "No, nosotros no vendemos seguros. ¿Te puedo ayudar con algo de tu obra?", "responder")}
        conv = self.charla([e.SALA, "Sí, sigamos", "Acepto", "Ana Prueba", "¿y ustedes venden seguros?"], modelo)
        respuesta = conv.turnos[-1]["reply"]
        self.assertIn("No, nosotros no vendemos seguros.", respuesta)
        self.assertNotIn("Te puedo ayudar", respuesta)
        self.assertTrue(respuesta.endswith("¿Cuál es tu número de celular de contacto?"), respuesta)
        self.assertEqual(respuesta.count("?"), 1)

    def test_solo_pregunta(self):
        modelo = {"¿y ustedes venden seguros?": salida("¿Te interesa algún seguro?", "responder")}
        conv = self.charla([e.SALA, "Sí, sigamos", "Acepto", "Ana Prueba", "¿y ustedes venden seguros?"], modelo)
        self.assertEqual(conv.turnos[-1]["reply"], cfg.TE_ENTIENDO + " ¿Cuál es tu número de celular de contacto?")


class SinPreguntasTests(SimpleTestCase):
    def test_sin_preguntas(self):
        casos = {
            "Te entiendo. ¿Cuál es tu correo?": "Te entiendo.",
            "Claro, ¿me das tu correo?": "Claro.",
            "Perfecto. Y tu barrio cuál es? Gracias.": "Perfecto. Gracias.",
            "¿Seguro?": "",
            "Listo, anotado.": "Listo, anotado.",
        }
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(conductor.sin_preguntas(texto), esperado)


class ConsentimientoInsisteTests(_Conversacion):
    """Parte 4."""

    def test_tercera_respuesta(self):
        conv = self.charla([e.SALA, "Sí, sigamos", "no sé", "Sí, sigamos", "no sé", "Sí, sigamos"])
        tercera, cuarta = conv.turnos[4]["reply"], conv.turnos[5]["reply"]
        self.assertEqual(tercera, cfg.CONSENTIMIENTO_INSISTE)
        self.assertNotIn("Sigo aquí contigo", tercera + cuarta)
        self.assertNotIn("Política de privacidad", tercera + cuarta)
        self.assertNotEqual(tercera, cuarta)


class ModeloUsadoTests(SimpleTestCase):
    """Parte 5."""

    def test_modelo_usado(self):
        self.assertEqual(prc.modelo_usado({"conductor": 0, "llamadas": []}), "")
        self.assertEqual(prc.modelo_usado({"conductor": 1, "llamadas": [
            {"proveedor": "nube", "resultado": "timeout", "modelo": "a"},
            {"proveedor": "nube2", "resultado": "ok", "modelo": "gemini-x"}]}), "Gemini gemini-x")
        self.assertEqual(prc.modelo_usado({"conductor": 1, "llamadas": [
            {"proveedor": "nube", "resultado": "ok", "modelo": "openai/gpt-oss-20b"}]}), "Groq openai/gpt-oss-20b")
        self.assertEqual(prc.modelo_usado({"conductor": 1, "llamadas": [
            {"proveedor": "local", "resultado": "ok", "modelo": None}]}), "local")
        self.assertEqual(prc.modelo_usado({"conductor": 1, "llamadas": [
            {"proveedor": "nube", "resultado": "429"}]}), prc.RESPALDO_REGLAS)

    def test_resumen_por_proveedor(self):
        filas = [{"turno": 1, "modelo_usado": "Groq m", "latencia_ms": str(ms), "fallas": ""}
                 for ms in (100, 200, 300, 400)]
        filas += [{"turno": 2, "modelo_usado": "respaldo de reglas", "latencia_ms": "50", "fallas": "x"},
                  {"turno": 3, "modelo_usado": "", "latencia_ms": "5", "fallas": ""},
                  {"turno": "final", "modelo_usado": "", "latencia_ms": "", "fallas": ""}]
        texto = "\n".join(prc.resumen_proveedores(filas))
        self.assertIn("| Groq m | 4 | 0 | 300 | 400 |", texto)
        self.assertIn("| respaldo de reglas | 1 | 1 | 50 | 50 |", texto)
        informe = prc.informe([dict(f, camino="c1", titulo="t", cliente="", respuesta="", proveedor="simulado",
                                    origen="", llamadas_modelo=0, juicio="") for f in filas], "simulado")
        self.assertIn("## Resumen por proveedor", informe)
        self.assertIn("| modelo_usado |", informe)
        self.assertIn("modelo_usado", prc.COLUMNAS)
