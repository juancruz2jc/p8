# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_guiones.py
# -----------------------------------------------------------------------------
# Corre los GUIONES DE ACEPTACIÓN (tests/guiones/guiones.py) por la API real
# del widget, con la nube falsa y con LLM_PROVEEDOR=ninguno, y revisa cada
# turno (palabras, textos prohibidos, botones, origen y llamadas al modelo).
# - GUIONES_INFORME=<ruta.md>: además escribe la tabla de resultados (la que
#   se copia en docs/guiones_aceptacion.md).
# Correr: python manage.py test tests.guiones
# =============================================================================
import os
from pathlib import Path

from django.test import TestCase, override_settings

from apps.chatbot.engine import duda_segura
from tests.guiones import motor
from tests.guiones.guiones import GUIONES, PROHIBIDOS_SIEMPRE

MAX_PALABRAS = 45
RAIZ = Path(__file__).resolve().parent.parent.parent


class GuionesTests(TestCase):
    resultados: list = []

    def correr(self, guion: dict, proveedor: str) -> None:
        with motor.entorno(proveedor) as modelo:
            cliente = motor.Cliente(self, modelo)
            for n, paso in enumerate(guion["turnos"], 1):
                t = cliente.di(paso["di"])
                ctx = f"{guion['id']} {proveedor} turno {n} «{paso['di']}»: {t['reply'][:200]}"
                tope = paso.get("max_palabras", MAX_PALABRAS)
                if tope and not paso["di"].startswith("__"):
                    self.assertLessEqual(motor.palabras(t["reply"]), tope, ctx)
                for texto in paso.get("contiene", []):
                    self.assertIn(texto, t["reply"], ctx)
                for texto in tuple(paso.get("prohibido", [])) + PROHIBIDOS_SIEMPRE:
                    self.assertNotIn(texto, t["reply"], ctx)
                if "botones" in paso:
                    self.assertEqual(t["botones"], paso["botones"], ctx)
                for b in paso.get("con_boton", []):
                    self.assertIn(b, t["botones"], ctx)
                for b in paso.get("sin_boton", []):
                    self.assertNotIn(b, t["botones"], ctx)
                self._origen(paso, t, proveedor, ctx)
                if paso.get("verificar"):
                    paso["verificar"](self, cliente)
                if t["modo"] is not None:
                    self.assertNotEqual(t["reply"].strip(), "", ctx)
        return cliente

    def _origen(self, paso: dict, t: dict, proveedor: str, ctx: str) -> None:
        """origen: "reglas" (sin llamar al modelo, o con "llamadas"), "nivel3"
        (lo respondió el modelo) o "respaldo" (el modelo se consultó y no
        ayudó: lo que siguió es respaldo, nunca «reglas»)."""
        esperado = paso.get("origen")
        if esperado is None:
            return
        if proveedor == "ninguno":
            self.assertEqual(t["llamadas"], 0, ctx)
            if esperado == "nivel3":
                # Sin modelo: lo aprobado o el respaldo cálido, nunca un error.
                self.assertTrue(duda_segura.es_respaldo(t["reply"]) or motor.es_aprobado(t["reply"]),
                                f"{ctx} (sin modelo: dato aprobado o respaldo cálido)")
            return
        if esperado == "nivel3":
            self.assertGreaterEqual(t["llamadas"], 1, f"{ctx} (debía ir al modelo)")
            self.assertEqual(t["origen"], "llm_nube", ctx)
            self.assertTrue(motor.es_frase_modelo(t["reply"]), f"{ctx} (debía usar la frase del modelo)")
            self.assertIn("DATOS_EMPRESA", t["usuario_modelo"] or "", f"{ctx} (el modelo debía recibir DATOS_EMPRESA)")
        elif esperado == "respaldo":
            self.assertEqual(t["llamadas"], paso.get("llamadas", 1), ctx)
            self.assertEqual(t["origen"], "respaldo", f"{ctx} (un modelo que no ayudó no es «reglas»)")
            self.assertTrue(t["motivo"], ctx)
        else:
            self.assertEqual(t["origen"], esperado, ctx)
            self.assertEqual(t["llamadas"], paso.get("llamadas", 0), ctx)

    def test_guiones(self):
        filas = []
        for guion in GUIONES:
            for proveedor in ("nube_falsa", "ninguno"):
                with self.subTest(guion=guion["id"], proveedor=proveedor):
                    cliente = self.correr(guion, proveedor)
                    filas.append((guion, proveedor, cliente.turnos))
        type(self).resultados = filas
        destino = os.environ.get("GUIONES_INFORME")
        if destino:
            Path(destino).write_text(_informe(filas), encoding="utf-8")

    def test_al_menos_doce_guiones_y_ninguno_pendiente(self):
        self.assertGreaterEqual(len(GUIONES), 12)
        for guion in GUIONES:
            self.assertTrue(guion["turnos"], guion["id"])
            self.assertNotIn("pendiente", guion["titulo"].lower())

    def test_el_widget_no_muestra_el_cambio_de_motor(self):
        js = (RAIZ / "static" / "js" / "chat.js").read_text(encoding="utf-8")
        self.assertNotIn("AI_HANDOFF_MESSAGE", js)
        self.assertNotIn("addBubble('system', 'Te voy a conectar", js)
        self.assertNotIn("asistente de IA para ayudarte mejor", js.replace("/^Te voy a conectar con nuestro asistente/", ""))

    def test_respaldo_calido_sin_la_frase_antigua(self):
        self.assertNotIn("Ese dato no lo tengo a la mano", duda_segura.RESPUESTA_SEGURA)
        self.assertTrue(duda_segura.es_respaldo(duda_segura.RESPUESTA_SEGURA))


def _informe(filas) -> str:
    lineas = ["| Guion | Proveedor | Turnos | Llamadas al modelo | Orígenes | Resultado |", "|---|---|---|---|---|---|"]
    for guion, proveedor, turnos in filas:
        origenes = ", ".join(sorted({str(t["origen"]) for t in turnos}))
        lineas.append(f"| {guion['id']} {guion['titulo']} | {proveedor} | {len(turnos)} | "
                      f"{sum(t['llamadas'] for t in turnos)} | {origenes} | Pasa |")
    lineas.append("")
    for guion, proveedor, turnos in filas:
        if proveedor != "nube_falsa":
            continue
        lineas += ["", f"### {guion['id']}. {guion['titulo']}", ""]
        for n, t in enumerate(turnos, 1):
            respuesta = t["reply"].replace("\n", " ").replace("|", "/")
            lineas.append(f"{n}. **Cliente:** {t['cliente']}  \n   **Chat** ({t['origen']}, "
                          f"{t['llamadas']} llamadas): {respuesta}  \n   Botones: {', '.join(t['botones']) or '—'}")
    return "\n".join(lineas) + "\n"


class WhatsAppValidoTests(TestCase):
    """Parte 4: un número vacío o de relleno nunca se muestra."""

    def test_numeros_de_relleno(self):
        from apps.chatbot.engine.contacto_persona import whatsapp_relleno
        for numero in ("", "+573001112233", "3000000000", "+571234567", "+573111111111", "3001234567", "123"):
            with self.subTest(numero=numero):
                self.assertTrue(whatsapp_relleno(numero))
        for numero in ("+573123198088", "+57 310 555 1234", "3105551234"):
            with self.subTest(numero=numero):
                self.assertFalse(whatsapp_relleno(numero))

    def test_con_numero_de_relleno_la_escalera_sigue_sin_whatsapp(self):
        with motor.entorno("ninguno") as modelo, override_settings(WHATSAPP_NUMBER="+573001112233"):
            cliente = motor.Cliente(self, modelo)
            for texto in ("Quiero hablar con un asesor", "Que me contacten", "No acepto",
                          "quiero hablar con alguien", "¿tienen WhatsApp?"):
                t = cliente.di(texto)
                self.assertNotIn("+573001112233", t["reply"])
                self.assertNotIn("WhatsApp al", t["reply"])
            self.assertIn("Que me contacten", t["botones"])

    def test_check_avisa_en_produccion(self):
        from apps.chatbot.checks import revisar_whatsapp
        with override_settings(DEBUG=False, WHATSAPP_NUMBER="+573001112233"):
            self.assertEqual([a.id for a in revisar_whatsapp()], ["chatbot.W001"])
        with override_settings(DEBUG=False, WHATSAPP_NUMBER=""):
            self.assertEqual([a.id for a in revisar_whatsapp()], ["chatbot.W001"])
        with override_settings(DEBUG=False, WHATSAPP_NUMBER="+573123198088"):
            self.assertEqual(revisar_whatsapp(), [])
        with override_settings(DEBUG=True, WHATSAPP_NUMBER=""):
            self.assertEqual(revisar_whatsapp(), [])


class RespuestaLimpiaTests(TestCase):
    """Parte 1: solo es «sí»/«no» una respuesta corta de la lista."""

    def test_lista_estricta(self):
        from apps.chatbot.engine.rules import regex_validators as rv
        casos = {"sí": "si", "Si claro": "si", "dale": "si", "de una": "si", "sí por favor": "si", "ok": "si",
                 "Acepto": "si", "No": "no", "no gracias": "no", "No acepto": "no", "no no": "no",
                 "No, ahora mismo quiero tener ese contacto aquí": None, "no, mejor otro día": None,
                 "No, mejor la cocina": None, "si pero también la cocina": None, "gracias": None,
                 "no sé qué es eso de los datos": None, "No, quiero hablar con el asesor": None}
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(rv.respuesta_corta(texto), esperado)
