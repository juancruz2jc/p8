# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_meta_intencion.py
# -----------------------------------------------------------------------------
# PRUEBAS del orden de decisión del turno (docs/orden_decision_turno.md):
# nivel 1 (pedir persona, queja, no entiendo) antes de cualquier paso,
# contacto con una persona sin cotización, repetición, respaldo honesto,
# aviso de la nube y texto legal. Regresión de las capturas C1 a C5.
# Cliente simulado: nunca llama a la nube (proveedor falso que cuenta).
# Correr: python manage.py test apps.chatbot.test_meta_intencion
# =============================================================================
import contextlib
import copy
import json
from unittest.mock import patch

from django.core import mail
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase, override_settings

from apps.chatbot import context_processors
from apps.chatbot.engine import (capa_intencion, contacto_persona, duda_segura, entendimiento_modelo as em,
                                 llm_cliente, meta_intencion as mi, router)
from apps.chatbot.engine.rules import conversation_manager as cmod
from apps.chatbot.engine.rules.conversation_manager import (
    SENTINEL_ACEPTO_DATOS, SENTINEL_IR_COTIZACION, SENTINEL_SEGUIMOS)
from apps.chatbot.models import AlertaConversacion, ChatSession, EventoAlerta

NUBE = dict(LLM_PROVEEDOR="nube", LLM_NUBE_URL_BASE="http://simulado.invalid", LLM_NUBE_CLAVE="simulada",
            LLM_NUBE_MODELO="modelo-simulado", LLM_NUBE_MODELO_RESPALDO="", ENTENDIMIENTO_CON_MODELO=True,
            LLM_NUBE_RPM_MAX=1000, LLM_NUBE_TPM_MAX=10 ** 9, ENTENDIMIENTO_MAX_LLAMADAS_SESION=1000,
            LLM_NUBE_TPD_MAX=10 ** 9, LLM_NUBE_RPD_MAX=10 ** 9, LLM_NUBE_MODELOS="")
NINGUNO = dict(LLM_PROVEEDOR="ninguno", ENTENDIMIENTO_CON_MODELO=False, INTENCION_CON_MODELO=False)
CORREO = dict(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
              NOTIFICACIONES_ADMIN_EMAIL="admin@p8.test")

PIDE_PERSONA = [
    "quiero hablar con un asesor", "Quiero hablar con el asesor", "necesito un asesor", "kiero hablar con alguien",
    "me pasas con un humano", "quiero que me llamen", "hablar con una persona real", "pásame con el dueño",
    "No, quiero hablar con el asesor", "me comunicas con algún asesor", "¿puedo hablar con mi asesor?",
    "quiero hablar con una persona", "necesito hablar con alguien del equipo", "que me contacten por favor",
    "¿me puede atender un asesor?", "asesor por favor", "quiero hablar con un asesr", "kiero ablar con una persna",
    "páseme con un humano", "no quiero hablar con un robot", "pásame con el gerente",
    "deseo comunicarme con un asesor",
]
QUEJAS = [
    "no me entiendes", "No me estás entendiendo", "no me entiende nada", "ya te lo dije", "ya te dije",
    "otra vez lo mismo", "pareces disco rayado", "esto es una porquería", "pésimo servicio", "NO ME ENTIENDES!!!",
    "no me respondiste", "nada que ver", "cuántas veces te lo tengo que decir",
    "me vuelves a preguntar lo mismo", "no entiendes nada", "no me pones atención",
]
# Dic-2026: «eso no tiene sentido» habla del mensaje anterior del chat:
# sobre_mensaje_previo (tests/guiones/test_mensaje_previo.py), no queja.
NO_ENTIENDO = ["no entiendo", "no entendí", "¿qué?", "¿cómo así?", "no entiendo nada", "no sé qué hacer",
               "explícame", "no entiendo la pregunta"]
NO_SON = ["quiero pintar la sala", "3001234567", "Ana Torres", "no", "sí", "quiero cotizar", "Carrera 9 # 4-35",
          "ya te dije que quiero pintar la sala", "me llamo Ana", "cuánto cuesta una cocina", "Acepto",
          "¿la visita tiene costo?"]

# Falsos positivos (N4, ajuste 3 y 4): mencionan «asesor», «persona»,
# «llamar» o «ayuda», o traen palabras fuertes, y NO son nivel 1.
NO_PIDEN_PERSONA = [
    "el asesor que me atendió ayer fue muy amable", "mi asesor de seguros me recomendó remodelar",
    "necesito ayuda para elegir el piso", "me pueden llamar mañana después de las 5",
    "quiero una persona de confianza para la obra", "mi asesora de la constructora dijo que era caro",
    "una persona del conjunto me recomendó a ustedes", "el asesor de ventas del almacén me vendió la cerámica",
    "me ayudas a escoger el color de la pared", "necesito ayuda con la humedad del baño",
    "pueden llamar al celular que les di", "llamar antes de llegar por favor, el portero no abre",
    "me llamo Ana Torres", "llámame Juan", "la persona que vive ahí es mi mamá",
    "somos dos personas en la casa", "necesito un maestro de obra que sepa enchapar",
    "quiero que el trabajo lo haga una persona con experiencia", "mi esposo es el que va a estar en la visita",
    "el dueño de la casa es mi papá", "ayuda con la cotización de la cocina, por favor",
    "busco ayuda para remodelar el baño", "me recomendó un asesor inmobiliario",
    "quiero hablar del piso de la sala", "mejor llámenme en la tarde",
    "la persona encargada de la obra soy yo", "el asesor del banco me pidió la cotización",
]
NO_SON_QUEJA = [
    "no entiendo cómo funciona el APU", "no me gusta el color verde para la sala", "odio la cerámica blanca",
    "el piso está horrible, quiero cambiarlo", "la pared está pésima por la humedad", "el baño es un desastre",
    "esto está muy feo, quiero remodelar", "qué fastidio la gotera del techo", "estoy cansada de la humedad",
    "no sirve el sanitario", "la ducha no funciona", "el anterior maestro hizo un trabajo terrible",
    "no me gusta como quedó la pintura de la otra empresa", "es horrible el olor de la humedad",
    "la puerta no cierra, es un problema", "no entiendo por qué se agrieta la pared", "ya no aguanto el piso roto",
]
RECHAZA_PERSONA = ["No quiero hablar con un asesor", "no necesito un asesor", "prefiero seguir por aquí",
                   "no quiero que me llamen", "no necesito que me contacten", "sigamos por aquí",
                   "no quiero hablar con ninguna persona"]

BASE = ["quiero cotizar", "plomeria_electricidad", "13a", SENTINEL_SEGUIMOS, SENTINEL_IR_COTIZACION]
PASOS = {
    "inicio": [],
    "idea": ["quiero cotizar"],
    "menu": ["quiero cotizar", "__ip_lista__"],
    "autorizacion": BASE,
    "datos_mapa": BASE + [SENTINEL_ACEPTO_DATOS],
    "datos_texto": BASE + [SENTINEL_ACEPTO_DATOS, "__sin_mapa__", "Cali", "urbana", "Carrera 9 # 4-35, barrio Valencia",
                           "no", "80 m2", "2 meses", "no", "Ana Torres"],
    "resumen": BASE + [SENTINEL_ACEPTO_DATOS, "__sin_mapa__", "Cali", "urbana", "Carrera 9 # 4-35, barrio Valencia",
                       "no", "80 m2", "2 meses", "no", "Ana Torres", "3109876543", "ana@correo.com",
                       "__perfil__propietario_vivienda"],
}
LEGAL = "te pediré datos personales"  # N14: consentimiento corto


def _sin_red(*args, **kwargs):
    raise AssertionError("las pruebas no llaman a la nube ni al asesor")


class ModeloFalso:
    """Proveedor de nube simulado: cuenta las llamadas."""

    def __init__(self):
        self.llamadas = 0

    def llamar(self, sistema, usuario, **kwargs):
        self.llamadas += 1
        return json.dumps({"intencion": "otra", "trabajo": None, "campo_corregido": None, "campos_desconocidos": [],
                           "respuesta": "Te sigo.", "accion": "aclarar"})


class Sesion:
    """Sesión sin base de datos (el motor solo usa estos campos)."""

    def __init__(self, estado=None):
        self.mode = "intake"
        self.intake_state = copy.deepcopy(estado or {})
        self.ultimo_paso = ""
        self.resultado = "en_curso"
        self.frustracion_nivel = 0
        self.frustracion_motivo = ""
        self.pk = None


class _Motor(TestCase):
    """Conduce el router real con un proveedor (ninguno o nube simulada)."""
    ajustes = NINGUNO

    def setUp(self):
        super().setUp()
        self.modelo = ModeloFalso()
        self._pila = contextlib.ExitStack()
        self._pila.enter_context(override_settings(**self.ajustes))
        self._pila.enter_context(patch.object(llm_cliente, "llamar_nube", _sin_red))
        self._pila.enter_context(patch.object(llm_cliente, "_post_con_plazo", _sin_red))
        self.rag = self._pila.enter_context(patch.object(router.adapter, "get_response",
                                                         return_value=duda_segura.RESPUESTA_SEGURA))
        em.fijar_cliente(self.modelo)
        llm_cliente.cupo_nube.reiniciar()
        em.tokens_nube.reiniciar()
        self.addCleanup(self._pila.close)
        self.addCleanup(em.fijar_cliente, None)

    def di(self, sesion, mensaje):
        sesion.intake_state = json.loads(json.dumps(sesion.intake_state))
        return router.handle_message(sesion, mensaje)

    def llegar(self, paso):
        sesion = Sesion()
        for m in PASOS[paso]:
            self.di(sesion, m)
        return sesion


def _sin_problemas(test, r, contexto=""):
    """Las aserciones de la parte 7 para un mensaje libre de nivel 1."""
    texto = r.get("reply") or ""
    test.assertLessEqual(mi.palabras(texto), mi.MAX_PALABRAS, f"{contexto}: {texto}")
    test.assertNotIn("Resumen de tu solicitud", texto, contexto)
    test.assertNotIn("resolvemos mejor en la visita", texto, contexto)
    test.assertNotIn("Lo que me pediste es", texto, contexto)
    test.assertNotIn("Tienes toda la razón", texto, contexto)
    test.assertNotIn(LEGAL, texto, contexto)
    test.assertNotIn("Por ejemplo, si estás de acuerdo", texto, contexto)
    test.assertNotIn("Servicio por definir", texto, contexto)
    test.assertNotIn("$", texto, contexto)
    test.assertTrue(r.get("options"), f"{contexto}: sin salida (botón): {texto}")


# ---------------------------------------------------------------------------
# Detección (nivel 1)
# ---------------------------------------------------------------------------
class DeteccionTests(TestCase):

    def test_pedir_persona_con_articulos_y_errores(self):
        self.assertGreaterEqual(len(PIDE_PERSONA), 20)
        for texto in PIDE_PERSONA:
            with self.subTest(texto=texto):
                self.assertEqual(mi.detectar(texto)[0], mi.PEDIR_PERSONA)

    def test_quejas_y_no_entiendo(self):
        self.assertGreaterEqual(len(QUEJAS), 15)
        for texto in QUEJAS:
            with self.subTest(texto=texto):
                self.assertEqual(mi.detectar(texto)[0], mi.QUEJA)
        for texto in NO_ENTIENDO:
            with self.subTest(texto=texto):
                self.assertEqual(mi.detectar(texto)[0], mi.NO_ENTIENDO)

    def test_no_son_meta_intenciones(self):
        for texto in NO_SON:
            with self.subTest(texto=texto):
                self.assertIsNone(mi.detectar(texto))

    def test_no_quiero_un_asesor_sin_coma_no_es_pedirlo(self):
        self.assertFalse(mi.pide_persona("no quiero hablar con un asesor"))
        self.assertTrue(mi.pide_persona("No, quiero hablar con el asesor"))
        self.assertFalse(mi.pide_persona("¿para qué sirves si me vas a mandar con un asesor?"))

    def test_cancelar(self):
        self.assertEqual(mi.detectar("cancelar")[0], mi.CANCELAR)
        self.assertEqual(mi.detectar("ya no quiero")[0], mi.CANCELAR)


# ---------------------------------------------------------------------------
# Matriz: cada variante en cada paso, con proveedor ninguno y nube simulada
# ---------------------------------------------------------------------------
class MatrizTests(_Motor):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.estados = {}

    def estado(self, paso):
        if paso not in self.estados:
            self.estados[paso] = copy.deepcopy(self.llegar(paso).intake_state)
        return Sesion(self.estados[paso])

    def recorrer(self, proveedor):
        with override_settings(**proveedor):
            self.estados.clear()
            antes = self.modelo.llamadas
            for paso in PASOS:
                for grupo, variantes in (("persona", PIDE_PERSONA), ("queja", QUEJAS), ("no_entiendo", NO_ENTIENDO)):
                    for texto in variantes:
                        sesion = self.estado(paso)
                        llamadas = self.modelo.llamadas
                        r = self.di(sesion, texto)
                        contexto = f"[{proveedor['LLM_PROVEEDOR']}] {paso} / {grupo}: {texto!r}"
                        self.assertEqual(self.modelo.llamadas, llamadas, f"{contexto}: el nivel 1 llamó al modelo")
                        _sin_problemas(self, r, contexto)
                        if grupo == "persona":
                            capa = sesion.intake_state["capa"]
                            self.assertEqual(capa["contacto_persona"]["motivo"], "persona", contexto)
                            self.assertTrue(capa["pidio_persona"], contexto)
                        elif grupo == "queja":
                            # Queja: siempre la salida a una persona (parte 3).
                            valores = [o["value"] for o in r["options"]]
                            self.assertIn(capa_intencion.SENTINEL_CAPA_PERSONA, valores, contexto)
            return self.modelo.llamadas - antes

    def test_matriz_con_proveedor_ninguno(self):
        self.recorrer(NINGUNO)

    def test_matriz_con_nube_simulada_sin_llamar_al_modelo(self):
        self.recorrer(NUBE)
        self.rag.assert_not_called()


# ---------------------------------------------------------------------------
# Falsos positivos y rechazo de la persona (N4)
# ---------------------------------------------------------------------------
class FalsosPositivosTests(_Motor):

    def test_detector_no_las_toma(self):
        self.assertGreaterEqual(len(NO_PIDEN_PERSONA), 25)
        self.assertGreaterEqual(len(NO_SON_QUEJA), 15)
        for texto in NO_PIDEN_PERSONA + NO_SON_QUEJA:
            with self.subTest(texto=texto):
                self.assertNotIn((mi.detectar(texto) or (None,))[0], (mi.PEDIR_PERSONA, mi.QUEJA, mi.RECHAZA_PERSONA))

    def test_siguen_su_camino_normal_en_idea_y_datos(self):
        for paso in ("idea", "datos_mapa", "datos_texto"):
            base = copy.deepcopy(self.llegar(paso).intake_state)
            for texto in NO_PIDEN_PERSONA + NO_SON_QUEJA:
                with self.subTest(paso=paso, texto=texto):
                    sesion = Sesion(base)
                    r = self.di(sesion, texto)
                    capa = sesion.intake_state.get("capa") or {}
                    self.assertFalse(capa.get("pidio_persona"), r["reply"])
                    self.assertNotEqual((capa.get("contacto_persona") or {}).get("motivo"), "persona", r["reply"])
                    self.assertFalse((capa.get("contacto_persona") or {}).get("paso") == "autorizacion"
                                     and "contacto_persona" not in (base.get("capa") or {}), r["reply"])
                    self.assertNotIn(mi.ETIQUETA_PREFIERO_PERSONA, [o["label"] for o in r.get("options") or []],
                                     r["reply"])
                    self.assertNotIn("Para que una persona del equipo te contacte", r["reply"])


class RechazoPersonaTests(_Motor):

    def test_detecta_el_rechazo(self):
        for texto in RECHAZA_PERSONA:
            with self.subTest(texto=texto):
                self.assertEqual(mi.detectar(texto)[0], mi.RECHAZA_PERSONA)
        # Pedir a una persona (aunque empiece con «no») no es rechazo.
        for texto in ("No, quiero hablar con el asesor", "no quiero hablar con un robot"):
            self.assertEqual(mi.detectar(texto)[0], mi.PEDIR_PERSONA)

    def test_respuesta_corta_con_la_pregunta_del_paso_sin_boton_de_persona(self):
        for paso in PASOS:
            for texto in RECHAZA_PERSONA:
                with self.subTest(paso=paso, texto=texto):
                    r = self.di(self.llegar(paso), texto)
                    self.assertTrue(r["reply"].startswith(mi.RECHAZO_PERSONA_TEXTO), r["reply"])
                    resto = r["reply"][len(mi.RECHAZO_PERSONA_TEXTO):].strip()
                    self.assertLessEqual(mi.palabras(mi.RECHAZO_PERSONA_TEXTO), 20)
                    self.assertLessEqual(mi.palabras(r["reply"]), mi.MAX_PALABRAS, r["reply"])
                    self.assertTrue(resto, "trae la pregunta del paso")
                    valores = [o["value"] for o in r.get("options") or []]
                    self.assertNotIn(capa_intencion.SENTINEL_CAPA_PERSONA, valores, r["reply"])
                    self.assertNotIn(LEGAL, r["reply"])

    def test_cancela_el_contacto_en_curso_sin_pedir_datos(self):
        for paso_contacto in ("autorizacion", "nombre", "celular"):
            with self.subTest(paso=paso_contacto):
                sesion = self.llegar("idea")
                self.di(sesion, "quiero hablar con un asesor")
                self.di(sesion, contacto_persona.CONTACTEN)
                if paso_contacto != "autorizacion":
                    self.di(sesion, contacto_persona.ACEPTO)
                if paso_contacto == "celular":
                    self.di(sesion, "Ana Gómez")
                self.assertEqual(sesion.intake_state["capa"]["contacto_persona"]["paso"], paso_contacto)
                r = self.di(sesion, "no quiero que me llamen")
                self.assertEqual(sesion.intake_state["capa"]["contacto_persona"]["paso"], "rechazado")
                self.assertTrue(r["reply"].startswith(mi.RECHAZO_PERSONA_TEXTO), r["reply"])
                self.assertNotIn("nombre", r["reply"].lower())
                self.assertNotIn("celular", r["reply"].lower())


# ---------------------------------------------------------------------------
# Regresión de las capturas C1 a C5
# ---------------------------------------------------------------------------
class ExperienciaTests(_Motor):
    """Ajuste N4.1: la respuesta frecuente de experiencia conserva los
    nombres de los proyectos (texto aprobado de FAQ_BASE). N16 (respuesta 13
    del dueño, 6-dic-2026): se nombran clientes del portafolio, pero no las
    instalaciones militares ni penitenciarias («instalaciones institucionales»)."""
    # N17-A (segunda ronda): también los clientes institucionales del documento 03.
    NOMBRES = ("La Estación", "SENA", "Batallón Popayán", "Batallón Girardot", "Cárcel de Mujeres", "INPEC")
    PROHIBIDOS = ()

    def test_faq_base_conserva_los_nombres(self):
        from apps.chatbot.engine.rules.knowledge_base import FAQ_BASE
        texto = next(f["respuesta"] for f in FAQ_BASE if f["id"] == "portafolio_general")
        for nombre in self.NOMBRES:
            self.assertIn(nombre, texto)
        for nombre in self.PROHIBIDOS:
            self.assertNotIn(nombre, texto)

    def test_la_respuesta_del_chat_conserva_los_nombres(self):
        r = self.di(self.llegar("datos_mapa"), "¿qué experiencia tienen?")
        for nombre in self.NOMBRES:
            self.assertIn(nombre, r["reply"])
        for nombre in self.PROHIBIDOS:
            self.assertNotIn(nombre, r["reply"])


class CapturasTests(_Motor):
    ajustes = NUBE

    def test_c1_pedir_asesor_no_abre_la_cotizacion(self):
        for texto in ("Quiero hablar con un asesor", "quiero hablar con el asesor", "quiero hablar con mi asesor"):
            with self.subTest(texto=texto):
                sesion = self.llegar("idea")
                antes = self.modelo.llamadas
                r = self.di(sesion, texto)
                self.assertEqual(self.modelo.llamadas, antes, "el nivel 1 no llama al modelo")
                _sin_problemas(self, r, texto)
                # Escalera de contacto, E1: conversa primero (sin pedir datos).
                self.assertEqual(r["reply"], contacto_persona.E1_TEXTOS[0])
                self.assertEqual([o["label"] for o in r["options"]],
                                 [contacto_persona.ETIQUETA_CONTACTEN, contacto_persona.ETIQUETA_CONTAR])
                self.assertNotIn("visita técnica", r["reply"])

    def test_c2_no_quiero_hablar_con_el_asesor_no_es_eco_ni_no_acepto(self):
        sesion = self.llegar("idea")
        self.di(sesion, "Quiero hablar con un asesor")
        r = self.di(sesion, "No, quiero hablar con el asesor")
        _sin_problemas(self, r, "C2")
        # Insiste (E2): la autorización, no un «no acepto» ni un eco.
        self.assertIn("¿Me autorizas?", r["reply"])
        self.assertEqual(sesion.intake_state["capa"]["contacto_persona"]["paso"], "autorizacion")
        r = self.di(sesion, "No, quiero hablar con el asesor")
        _sin_problemas(self, r, "C2 dentro de la autorización")
        self.assertIn(contacto_persona.EN_ESO_ESTAMOS, r["reply"])
        self.assertEqual(sesion.intake_state["capa"]["contacto_persona"]["paso"], "autorizacion")
        # Sin el 6C activo (paso de autorización de la cotización), tampoco hay eco.
        r = self.di(self.llegar("autorizacion"), "No, quiero hablar con el asesor")
        _sin_problemas(self, r, "C2 autorización")

    def test_c3_no_me_entiendes_en_la_autorizacion(self):
        r = self.di(self.llegar("autorizacion"), "No me entiendes")
        _sin_problemas(self, r, "C3")
        self.assertIn(mi.REFORMULA_AUTORIZACION, r["reply"])
        self.assertNotIn("(Ley 1581", r["reply"])
        self.assertEqual([o["label"] for o in r["options"]][-1], mi.ETIQUETA_PREFIERO_PERSONA)
        self.assertIn("Acepto", [o["label"] for o in r["options"]])

    def test_c4_aviso_corto_que_se_cierra_y_una_sola_vez_en_el_texto_legal(self):
        request = RequestFactory().get("/")
        html = render_to_string("components/chat_widget.html", context_processors.chatbot_context(request))
        self.assertIn('id="chat-aviso-cerrar"', html)
        self.assertIn('id="chat-ver-aviso"', html)
        self.assertEqual(html.count(cmod.AVISO_NUBE_AUTORIZACION), 1)
        self.assertLessEqual(mi.palabras(cmod.AVISO_NUBE_AUTORIZACION), 25)
        legal = router._manager._texto_autorizacion_datos()
        self.assertEqual(legal.count("inteligencia artificial"), 1)
        corta = capa_intencion._autorizacion_corta()
        self.assertNotIn("inteligencia artificial", corta)
        self.assertLessEqual(mi.palabras(corta), 12)

    def test_c5_no_me_estas_entendiendo_sin_visita_tecnica(self):
        with override_settings(**NINGUNO):
            for paso in ("inicio", "idea", "datos_mapa", "resumen"):
                r = self.di(self.llegar(paso), "No me estás entendiendo")
                _sin_problemas(self, r, f"C5 {paso}")
                self.assertNotIn("visita técnica", r["reply"], paso)


# ---------------------------------------------------------------------------
# Contacto con una persona (parte 2)
# ---------------------------------------------------------------------------
class ContactoPersonaTests(_Motor):

    def test_ya_autorizo_pasa_al_nombre_o_al_celular(self):
        r = self.di(self.llegar("datos_mapa"), capa_intencion.SENTINEL_CAPA_PERSONA)
        self.assertEqual(r["reply"], contacto_persona.PIDE_NOMBRE_PERSONA)
        r = self.di(self.llegar("datos_texto"), capa_intencion.SENTINEL_CAPA_PERSONA)
        self.assertIn("¿A qué número de celular", r["reply"])
        self.assertNotIn("Acepto", [o["label"] for o in r["options"]])

    def test_no_acepto_no_ofrece_whatsapp_y_deja_la_conversacion_abierta(self):
        sesion = self.llegar("autorizacion")
        self.di(sesion, "quiero hablar con una persona")
        self.di(sesion, contacto_persona.CONTACTEN)
        with override_settings(WHATSAPP_NUMBER="+573123198088"):
            r = self.di(sesion, contacto_persona.NO_ACEPTO)
        # E3: no guarda nada, sigue la conversación; el WhatsApp no va primero.
        self.assertEqual(r["reply"], contacto_persona.E3_TEXTO)
        self.assertNotIn("WhatsApp", r["reply"])
        self.assertEqual([o["label"] for o in r["options"]], [contacto_persona.ETIQUETA_SEGUIR_COTIZACION])
        r = self.di(sesion, capa_intencion.SENTINEL_CAPA_SEGUIR)
        self.assertEqual(sesion.intake_state["arbol_paso"], "autorizacion_datos")
        self.assertIn("Acepto", [o["label"] for o in r["options"]])

    def test_confirmacion_sin_plazo_y_con_plazo_configurado(self):
        sesion = self.llegar("idea")
        for m in ("quiero hablar con un asesor", contacto_persona.CONTACTEN, contacto_persona.ACEPTO, "Ana Gómez"):
            self.di(sesion, m)
        r = self.di(sesion, "3001234567")
        self.assertEqual(r["reply"], "Listo, Ana. Una persona del equipo de p8 te va a contactar al +573001234567.")
        self.assertNotIn("Resumen de tu solicitud", r["reply"])
        with override_settings(CONTACTO_PERSONA_TIEMPO="Te llamamos hoy mismo."):
            r = self.di(self.llegar("resumen"), capa_intencion.SENTINEL_CAPA_PERSONA)
        self.assertTrue(r["reply"].endswith("Te llamamos hoy mismo."))
        self.assertEqual([o["label"] for o in r["options"]], [contacto_persona.ETIQUETA_SEGUIR_COTIZACION])

    def test_seguir_con_mi_cotizacion_vuelve_al_paso(self):
        sesion = self.llegar("resumen")
        self.di(sesion, "me pasas con un humano")
        r = self.di(sesion, capa_intencion.SENTINEL_CAPA_SEGUIR)
        self.assertTrue(sesion.intake_state["en_resumen"])
        self.assertIn("Confirmar mis datos", [o["label"] for o in r["options"]])

    def test_boton_prefiero_persona_y_enlace_del_pie_hacen_lo_mismo(self):
        r = self.di(self.llegar("autorizacion"), capa_intencion.SENTINEL_CAPA_PERSONA)
        # Ya vio el texto legal de la cotización: la autorización corta.
        self.assertIn("¿Autorizas el tratamiento de tus datos?", r["reply"])
        self.assertNotIn(LEGAL, r["reply"])
        self.assertNotIn("Resumen de tu solicitud", r["reply"])


@override_settings(**NINGUNO, **CORREO)
class ContactoPersonaVistaTests(TestCase):
    """Por la API del widget: alerta pidio_persona, aviso y «Terminó en contacto»."""

    def enviar(self, mensaje, session_id=None):
        datos = {"message": mensaje, **({"session_id": session_id} if session_id else {})}
        with patch.object(router.adapter, "get_response", side_effect=_sin_red):
            r = self.client.post("/chatbot/api/mensaje/", data=json.dumps(datos), content_type="application/json")
        self.assertEqual(r.status_code, 200)
        return r.json()

    def test_flujo_completo(self):
        sid = self.enviar("hola")["session_id"]
        r = self.enviar("kiero hablar con alguien", sid)
        self.assertEqual(r["reply"], contacto_persona.E1_TEXTOS[0])
        r = self.enviar(contacto_persona.CONTACTEN, sid)
        self.assertIn("¿Me autorizas?", r["reply"])
        self.enviar(contacto_persona.ACEPTO, sid)
        self.enviar("Ana Gómez", sid)
        r = self.enviar("3001234567", sid)
        self.assertIn("te va a contactar al +573001234567", r["reply"])
        sesion = ChatSession.objects.get(session_id=sid)
        self.assertEqual(sesion.resultado, ChatSession.Resultado.CONTACTO)
        alerta = AlertaConversacion.objects.get(sesion=sesion, tipo="pidio_persona")
        self.assertTrue(alerta.eventos.filter(tipo=EventoAlerta.Tipo.CONTACTO, detalle__contains="3001234567").exists())
        self.assertFalse(AlertaConversacion.objects.filter(sesion=sesion, tipo="reclamo_empresa").exists())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Contactar a Ana Gómez", mail.outbox[0].body)


# ---------------------------------------------------------------------------
# Repetición (parte 4) y respaldo honesto (parte 5)
# ---------------------------------------------------------------------------
class RepeticionTests(_Motor):

    def test_repetir_no_vuelve_al_paso_y_a_la_segunda_ofrece_persona(self):
        sesion = self.llegar("datos_mapa")
        texto = "la casa de mi tía en el barrio"
        self.di(sesion, texto)
        r = self.di(sesion, texto + ".")
        _sin_problemas(self, r, "primera repetición")
        self.assertTrue(r["reply"].startswith("Perdona, creo que no te entendí bien."))
        r = self.di(sesion, "la casa de mi tia en el barrio!")
        self.assertIn("¿Prefieres que una persona del equipo te contacte?", r["reply"])
        self.assertEqual(r["options"][0]["value"], capa_intencion.SENTINEL_CAPA_PERSONA)

    def test_otro_mensaje_o_paso_distinto_no_es_repeticion(self):
        sesion = self.llegar("autorizacion")
        self.di(sesion, "la casa de mi tía en el barrio")
        r = self.di(sesion, SENTINEL_ACEPTO_DATOS)
        self.assertTrue(sesion.intake_state["en_contacto"])
        r = self.di(sesion, "la casa de mi tía en el barrio")
        self.assertFalse(r["reply"].startswith("Perdona, creo que no te entendí bien."))

    def test_sin_eco_de_la_ficha(self):
        from apps.chatbot.engine import ayuda_turno
        self.assertFalse(hasattr(ayuda_turno, "RETOMA_IDEA_ANOTADA"))
        r = self.di(self.llegar("resumen"), "ya te lo dije")
        self.assertNotIn("Lo que me pediste es", r["reply"])
        self.assertNotIn("Carrera 9", r["reply"])


class RespaldoHonestoTests(_Motor):

    def test_respuesta_segura_sin_visita_y_con_boton_de_persona(self):
        self.assertNotIn("visita", duda_segura.RESPUESTA_SEGURA.lower())
        # Parte 6: el respaldo cálido (equipo + pregunta anotada), no «Ese dato no lo tengo a la mano».
        self.assertIn("equipo", duda_segura.RESPUESTA_SEGURA)
        self.assertIn("anotada", duda_segura.RESPUESTA_SEGURA)
        r = self.di(self.llegar("resumen"), "cuánto cuesta una cocina")
        self.assertTrue(duda_segura.es_respaldo(r["reply"]), r["reply"])
        valores = [o["value"] for o in r["options"]]
        self.assertIn(capa_intencion.SENTINEL_CAPA_PERSONA, valores)
        self.assertIn(cmod.SENTINEL_CONFIRMAR_RESUMEN, valores)

    def test_texto_legal_completo_una_vez_luego_una_linea(self):
        sesion = self.llegar("autorizacion")
        self.assertTrue(sesion.intake_state["capa"]["legal_visto"])
        self.di(sesion, "__volver__")
        r = self.di(sesion, SENTINEL_IR_COTIZACION)
        self.assertNotIn(LEGAL, r["reply"])
        self.assertIn("¿Autorizas el tratamiento de tus datos?", r["reply"])


# ---------------------------------------------------------------------------
# Widget: aviso solo con nube y enlace «Hablar con una persona»
# ---------------------------------------------------------------------------
class WidgetTests(TestCase):
    """El JS (cerrar el aviso, sessionStorage) no se ejecuta aquí: no hay un
    navegador en las pruebas. Se verifica el HTML que lo hace posible."""

    def html(self):
        request = RequestFactory().get("/")
        return render_to_string("components/chat_widget.html", context_processors.chatbot_context(request))

    def test_aviso_solo_con_nube(self):
        with override_settings(LLM_PROVEEDOR="nube"):
            self.assertIn('id="chat-aviso-nube"', self.html())
        for proveedor in ("ninguno", "local"):
            with override_settings(LLM_PROVEEDOR=proveedor):
                html = self.html()
                self.assertNotIn('id="chat-aviso-nube"', html)
                self.assertNotIn('id="chat-ver-aviso"', html)

    def test_enlace_hablar_con_una_persona(self):
        with override_settings(LLM_PROVEEDOR="ninguno"):
            html = self.html()
        self.assertIn('id="chat-hablar-persona"', html)
        self.assertIn(f'data-valor="{capa_intencion.SENTINEL_CAPA_PERSONA}"', html)
        self.assertIn("Hablar con una persona", html)
