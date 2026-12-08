# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n44.py
# -----------------------------------------------------------------------------
# N44 (sin red, modelo simulado): bloqueantes del piloto interno (7–8 dic).
# Cada clase cubre un punto con las frases reales, variantes y casos que NO
# deben activar el cambio:
# - 1 RespuestaVaciaTests: la pregunta de medida sin trabajos anotados ya no
#   deja la respuesta en blanco; guarda final en la vista
#   (engine/guarda_final.py, motivo «respuesta_vacia_final»).
# - 2 MarcadoresTests: {nombre_cliente} se vuelve la marca {nombre} (el nombre
#   si se sabe; si no, se quita); [TELEFONO], {precio}… rechazan la respuesta
#   (MARCADOR_SIN_REEMPLAZAR); plantillas con contexto vacío; pedidos del
#   WhatsApp con y sin número configurado.
# - 3 RespaldoPasoActualTests: el respaldo pregunta el paso vigente.
# - 4 PreguntasNoSonDatosTests / 7 CostoVisitaTests: preguntas y reclamos
#   en los pasos de texto libre; «¿la visita tiene costo?» en cada paso.
# - 5 PromesasYDatosInventadosTests, 6 CelularYAbandonoTests,
#   8–10 ResumenCorreoVisitaTests, 11 CierresTests.
# Probar: python manage.py test tests.guiones.test_n44 --parallel 1
# =============================================================================
import collections
import json
import re
from unittest import mock

from django.test import SimpleTestCase, override_settings

from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import conductor_estado as ce
from apps.chatbot.engine import conductor_validador as vd
from apps.chatbot.engine import conocimiento, contacto_persona, faq_aprobada, guarda_final
from apps.chatbot.models import ChatMessage
from tests.guiones.conductor_falso import salida
from tests.guiones.test_n30 import _Conversacion


def _contexto(**extra) -> dict:
    return {"datos_empresa": [], "ultima_pregunta": "", "es_queja": False, "nombres": [],
            "pregunta_para": lambda accion, campo: "", **extra}


def _validar(texto: str, mensaje: str, estado=None, accion="responder", campo="", actualizaciones=None, **ctx):
    return vd.validar(json.dumps(salida(texto, accion, campo, actualizaciones), ensure_ascii=False),
                      estado or ce.nuevo(), mensaje, _contexto(**ctx))

# ---------------------------------------------------------------------------
# 1. Respuestas vacías
# ---------------------------------------------------------------------------
SEGUNDO_PISO = "Quiero saber si pueden construirme un segundo piso"
PLANCHA = "Pues necesito echar la plancha y construir desde cero ese segundo piso prácticamente"
TORRE = "Es la construcción de una torre de control nueva"
VARIANTES_OBRA = ("quiero construir una casa desde cero", "necesito levantar un segundo piso con plancha",
                  "quiero hacer una bodega", "es una obra grande, un edificio de 3 pisos",
                  "quiero ampliar mi casa hacia arriba")
# Lo que devolvía el modelo en el piloto: solo la pregunta de la medida (o con
# un saludo delante), sin anotar el trabajo.
PREGUNTA_M2 = salida("¿Cuántos metros cuadrados tendría?")
SALUDO_M2 = salida("¡Hola! ¿Cuántos metros cuadrados tendría?")


class RespuestaVaciaTests(_Conversacion):
    def _sin_vacias(self, conv):
        for turno in conv.turnos:
            self.assertFalse(guarda_final.es_vacia(turno["reply"]), turno)
            self.assertNotIn("HTTP", turno["reply"])

    def test_frases_del_piloto(self):
        modelo = {SEGUNDO_PISO: salida("¡Claro! ¿Qué tipo de segundo piso necesitas construir?"),
                  PLANCHA: PREGUNTA_M2, TORRE: SALUDO_M2, "hola": SALUDO_M2}
        self._sin_vacias(self.charla([SEGUNDO_PISO, PLANCHA, PLANCHA], modelo))
        self._sin_vacias(self.charla(["buenas quiero saber se me pueden hacer un segundo piso en mi casa",
                                      "hola"], {**modelo, "buenas quiero saber se me pueden hacer un segundo "
                                                           "piso en mi casa": SALUDO_M2}))
        self._sin_vacias(self.charla([TORRE], modelo))

    def test_variantes(self):
        for frase in VARIANTES_OBRA:
            with self.subTest(frase=frase):
                self._sin_vacias(self.charla([frase, "hola"], {frase: PREGUNTA_M2, "hola": SALUDO_M2}))

    def test_es_vacia(self):
        for texto in ("", "  ", "¡Hola!", "hola", "Hola.", "...", "¡Buenas tardes!", "¿?"):
            with self.subTest(texto=texto):
                self.assertTrue(guarda_final.es_vacia(texto))
        for texto in ("¡Hola! Cuéntame qué te gustaría arreglar.", "Hola, ¿en qué te ayudo?", "Listo.",
                      "¿Seguimos con la cotización?"):
            with self.subTest(texto=texto):
                self.assertFalse(guarda_final.es_vacia(texto))

    def test_guarda_en_la_vista(self):
        conv = self.charla(["hola"])
        for vacia in ("", "¡Hola!", " … "):
            with self.subTest(vacia=vacia), mock.patch("apps.chatbot.views.router.handle_message",
                                                        return_value={"reply": vacia, "mode": "intake"}):
                turno = conv.di("Es la construcción de una torre de control nueva")
                self.assertEqual(turno["reply"], guarda_final.EXPLORACION_SIGUE)
                ultimo = ChatMessage.objects.filter(role="assistant").order_by("-id").first()
                self.assertEqual(ultimo.motivo_descarte, guarda_final.MOTIVO)
                self.assertEqual(ultimo.content, guarda_final.EXPLORACION_SIGUE)

    def test_guarda_no_toca_respuestas_normales(self):
        conv = self.charla(["hola"])
        with mock.patch("apps.chatbot.views.router.handle_message",
                        return_value={"reply": "¡Hola! Cuéntame qué te gustaría arreglar.", "mode": "intake"}):
            turno = conv.di("hola")
        self.assertEqual(turno["reply"], "¡Hola! Cuéntame qué te gustaría arreglar.")
        ultimo = ChatMessage.objects.filter(role="assistant").order_by("-id").first()
        self.assertNotEqual(ultimo.motivo_descarte, guarda_final.MOTIVO)


# ---------------------------------------------------------------------------
# 2. Marcadores sin reemplazar
# ---------------------------------------------------------------------------
NOMBRE_DUDA = "Entiendo tu duda, {nombre_cliente}. Para darte un precio necesitamos ver la sala en la visita."
NOMBRE_OBRA = "Entiendo, {nombre_cliente}. ¿Podrías contarme un poco más sobre el tipo de obra?"
WHATSAPP_MARCA = "Puedes escribirnos por WhatsApp al [TELEFONO]."
PIDE_WHATSAPP = ("Dame el WhatsApp de P8", "¿a qué número los llamo?", "pásame el teléfono", "¿tienen WhatsApp?",
                 "¿cómo los contacto?")


class MarcadoresTests(_Conversacion):
    def test_validador(self):
        for texto in (WHATSAPP_MARCA, "Te llamamos al [CELULAR].", "El precio es {precio}.", "Hola %s.",
                      "Listo, {{ nombre }}."):
            with self.subTest(texto=texto):
                r = _validar(texto, "dame el whatsapp")
                self.assertFalse(r.ok)
                self.assertIn(vd.MARCADOR_SIN_REEMPLAZAR, r.motivos)
        for texto in (NOMBRE_DUDA, "Gracias, {nombre}.", "Lee la [Política de privacidad](/politica-privacidad/).",
                      "Son unos 30 m² (aprox.).", "Va del 10% al 20% según el material."):
            with self.subTest(texto=texto):
                self.assertNotIn(vd.MARCADOR_SIN_REEMPLAZAR, _validar(texto, "hola").motivos)
        self.assertEqual(vd.unificar_nombre(NOMBRE_DUDA)[:27], "Entiendo tu duda, {nombre}.")

    def test_nombre_del_cliente_en_conversacion(self):
        mensaje = "pero por que me preguntas cosas y no me responder"
        conv = self.charla(["quiero pintar la sala de 40 metros", mensaje], {mensaje: salida(NOMBRE_DUDA)})
        respuesta = conv.turnos[-1]["reply"]
        self.assertNotIn("{", respuesta)
        self.assertTrue(respuesta.startswith("Entiendo tu duda."), respuesta)
        conv = self.charla(["No me sirve"], {"No me sirve": salida(NOMBRE_OBRA)})
        self.assertNotIn("{", conv.turnos[-1]["reply"])

    def test_telefono_en_conversacion(self):
        mensaje = "y como les escribo"
        conv = self.charla(["hola", mensaje], {mensaje: [salida(WHATSAPP_MARCA), salida(WHATSAPP_MARCA)]})
        self.assertNotIn("[", conv.turnos[-1]["reply"])
        self.assertNotIn("TELEFONO", conv.turnos[-1]["reply"])

    def test_guarda_en_la_vista(self):
        conv = self.charla(["hola"])
        for marcado, esperado in (("Escríbenos al [TELEFONO].", guarda_final.EXPLORACION_SIGUE),
                                  ("Entiendo, {nombre_cliente}. ¿Qué obra tienes en mente?",
                                   "Entiendo. ¿Qué obra tienes en mente?")):
            with self.subTest(marcado=marcado), mock.patch("apps.chatbot.views.router.handle_message",
                                                           return_value={"reply": marcado, "mode": "intake"}):
                self.assertEqual(conv.di("hola")["reply"], esperado)
                ultimo = ChatMessage.objects.filter(role="assistant").order_by("-id").first()
                self.assertEqual(ultimo.motivo_descarte, guarda_final.MOTIVO_MARCADOR)

    def test_pide_whatsapp(self):
        for frase in PIDE_WHATSAPP:
            with self.subTest(frase=frase):
                respuesta = self.charla(["hola", frase]).turnos[-1]["reply"]
                self.assertIn("+57 312 319 8088", respuesta)  # N46 (5c): el número legible
                self.assertIsNone(vd.marcador_sin_reemplazar(respuesta))

    def test_sin_numero_configurado(self):
        with mock.patch.object(contacto_persona, "whatsapp_valido", return_value=None):
            for frase in PIDE_WHATSAPP:
                with self.subTest(frase=frase):
                    turno = self.charla(["hola", frase]).turnos[-1]
                    self.assertIsNone(vd.marcador_sin_reemplazar(turno["reply"]))
                    self.assertNotIn("+57", turno["reply"])
            turno = self.charla(["hola", "Dame el WhatsApp de P8"]).turnos[-1]
            etiquetas = " ".join(o.get("label", "") for o in turno.get("options") or [])
            self.assertTrue("contacten" in etiquetas.lower() or "persona" in etiquetas.lower()
                            or "contacten" in turno["reply"].lower(), turno)

    def test_no_es_pedido_de_canal(self):
        for frase in ("mi número es 3157895647", "mi whatsapp es 3001112233", "el teléfono de la casa no sirve",
                      "¿cuál es el precio?"):
            with self.subTest(frase=frase):
                self.assertFalse(contacto_persona.pide_canal(frase))


class PlantillasSinMarcadoresTests(SimpleTestCase):
    """Todas las plantillas de reglas, con contexto vacío, sin {…} ni […]."""

    def _textos(self, modulo):
        for nombre, valor in vars(modulo).items():
            if nombre.isupper() and isinstance(valor, str) and not nombre.endswith(("_REGEX", "_RE")):
                yield nombre, valor

    def test_constantes(self):
        vacio = collections.defaultdict(str)
        for modulo in (cfg, contacto_persona, guarda_final):
            for nombre, valor in self._textos(modulo):
                with self.subTest(modulo=modulo.__name__, nombre=nombre):
                    texto = valor.format_map(vacio) if "{" in valor else valor
                    self.assertIsNone(vd.marcador_sin_reemplazar(texto), texto)

    def test_conocimiento_y_faq(self):
        with mock.patch.object(contacto_persona, "whatsapp_valido", return_value=None):
            for entrada in conocimiento.entradas():
                with self.subTest(entrada=entrada.get("id")):
                    for texto in (conocimiento.texto_aprobado(entrada), conocimiento.texto_datos(entrada)):
                        self.assertIsNone(vd.marcador_sin_reemplazar(texto), texto)
            for entrada in faq_aprobada.datos().get("preguntas") or []:
                with self.subTest(faq=entrada.get("id")):
                    texto = str(entrada.get("respuesta") or "").replace("{whatsapp}", "el número de nuestra página")
                    self.assertIsNone(vd.marcador_sin_reemplazar(texto), texto)

    def test_nombre_sin_saber(self):
        self.assertEqual(guarda_final._sin_marca_de_nombre("Listo, {nombre}. ¿Seguimos?"), "Listo. ¿Seguimos?")
        self.assertEqual(guarda_final._sin_marca_de_nombre("{nombre_cliente}, ¿seguimos?"), "¿seguimos?")


# ---------------------------------------------------------------------------
# 3. El respaldo hace la pregunta del paso actual
# ---------------------------------------------------------------------------
from apps.chatbot.engine import conductor, llm_cliente, router  # noqa: E402
from apps.chatbot.engine import conductor_datos as cd  # noqa: E402
from tests.guiones import motor  # noqa: E402
from tests.guiones.caminos import escenarios as e  # noqa: E402
from tests.guiones.caminos import motor_caminos as mc  # noqa: E402
from tests.guiones.conductor_falso import activo  # noqa: E402

QUEJA_CELULAR = "ve pero usted que me dice que ya lo guardó pero me lo vuelve a pedir sea serio"
QUEJA_VISITA = "le estoy diciendo que no puedo"
# La idea de la pregunta de cada paso del conductor.
IDEA_DEL_PASO = {"nombre": "nombre", "telefono": "celular", "correo": "correo", "ubicacion": "mapa",
                 "municipio": "municipio", "zona": "urbana o rural", "direccion": "direcci",
                 "referencia": "referencia", "resumen": "revisa tus datos"}


class RespaldoPasoActualTests(_Conversacion):
    def test_pregunta_pendiente_con_corte_del_turno(self):
        """El flujo de reglas (respaldo) usa el mismo orden de datos que el
        conductor aunque el turno corte el modelo (fijar_sin_modelo). Antes:
        en el paso del celular preguntaba el municipio y en la visita, el celular."""
        vistos = set()
        with motor.entorno("ninguno"), activo({}) as falso:
            conv = mc.Conversador(self.client, contador=lambda: falso.llamadas)
            conv.di(e.SALA)
            conv.di("Sí, sigamos")
            for mensaje in mc.PASOS_DATOS:
                conv.di(mensaje)
                sesion = conv.sesion()
                paso = cd.paso_fase(sesion)
                if paso not in IDEA_DEL_PASO:
                    continue
                vistos.add(paso)
                # Como en producción: proveedor «nube» configurado y sin cliente
                # fijado; el respaldo corta el modelo del turno.
                llm_cliente.fijar_sin_modelo(True)
                try:
                    with override_settings(LLM_PROVEEDOR="nube"),                             mock.patch.object(conductor.cmod, "cliente_fijado", return_value=False):
                        self.assertFalse(conductor.activo())
                        self.assertTrue(conductor.activo_configurado())
                        pregunta = router._manager._pregunta_pendiente(sesion)
                finally:
                    llm_cliente.fijar_sin_modelo(False)
                with self.subTest(paso=paso):
                    self.assertIn(IDEA_DEL_PASO[paso], pregunta.lower(), pregunta)
        self.assertGreaterEqual(len(vistos), 6, vistos)

    def test_respaldo_por_tiempo_en_cada_paso(self):
        """Tiempo agotado en cada paso (consentimiento, nombre, celular, correo,
        mapa, municipio, zona, referencia, resumen, visita): la respuesta no trae
        la pregunta de OTRO paso."""
        from apps.chatbot.engine.rules.conversation_manager import CAMPOS_CONTACTO
        preguntas = {c: (re.search(r"¿[^?]*\?", t) or re.search(r"^.{20}", t)).group(0).lower()
                     for c, t in CAMPOS_CONTACTO}
        pasos = list(mc.PASOS_DATOS)
        for k in range(0, len(pasos) + 1):
            previos = [e.SALA, "Sí, sigamos"] + pasos[:k]
            for queja in (QUEJA_CELULAR, QUEJA_VISITA):
                conv = self.charla(previos + [queja], {queja: [TimeoutError("plazo"), TimeoutError("plazo")]})
                antes, despues = conv.turnos[-2]["reply"].lower(), conv.turnos[-1]["reply"].lower()
                for campo, pregunta in preguntas.items():
                    if pregunta in despues:
                        with self.subTest(k=k, queja=queja, campo=campo):
                            self.assertIn(pregunta, antes, (antes[-120:], despues[:160]))


# ---------------------------------------------------------------------------
# 4. Preguntas guardadas como datos / 7. Costo de la visita
# ---------------------------------------------------------------------------
from apps.chatbot.engine import costo_visita  # noqa: E402

# Hasta el paso de la dirección escrita («No puedo usar el mapa»).
HASTA_DIRECCION = [e.SALA, "Sí, sigamos", "Acepto", mc.NOMBRE, mc.CELULAR, mc.CORREO, "__sin_mapa__", "Popayán",
                   "Urbana"]
DIRECCIONES_OK = ("Carrera 9 # 4-35, barrio Valencia", "vereda La Laguna, finca El Recuerdo", "es un callejón",
                  "casa como medio gris", "al lado de la tienda de don Pedro", "no")
NO_SON_DATO = ("pero venga, osea que me van a cobrar", "pero respondame", "¿y eso para qué?",
               "no entiendo qué me pide", "cómo así", "¿me van a cobrar la visita?", "por qué me pide eso")
NO_SON_NOMBRE = ("Pero me estabas pidiendo unas medidas no?", "¿para qué quiere mi nombre?",
                 "no les daré mi nombre si no recibo un presupuesto")


class PreguntasNoSonDatosTests(_Conversacion):
    def test_valor_del_paso(self):
        for paso in ("direccion", "referencia"):
            for texto in DIRECCIONES_OK:
                with self.subTest(paso=paso, texto=texto):
                    self.assertFalse(cd.no_es_dato_libre(paso, texto))
                    self.assertIsNotNone(cd.valor_del_paso(None, paso, texto))
            for texto in NO_SON_DATO:
                with self.subTest(paso=paso, texto=texto):
                    self.assertTrue(cd.no_es_dato_libre(paso, texto))
                    self.assertIsNone(cd.valor_del_paso(None, paso, texto))
        self.assertEqual(cd.valor_del_paso(None, "direccion", "vea es carrera 8 con 45 en frente de la casa roja"),
                         "carrera 8 con 45 en frente de la casa roja")
        for texto in NO_SON_NOMBRE:
            with self.subTest(nombre=texto):
                self.assertTrue(cd.no_es_dato_libre("nombre", texto))
                self.assertIsNone(cd.valor_del_paso(None, "nombre", texto))
        for texto in ("Ana Gómez", "me llamo Alfonso Bravo"):
            with self.subTest(nombre=texto):
                self.assertFalse(cd.no_es_dato_libre("nombre", texto))

    def test_direccion_y_referencia_en_conversacion(self):
        conv = self.charla(HASTA_DIRECCION + ["pero venga, osea que me van a cobrar",
                                              "vea es carrera 8 con 45 en frente de la casa roja", "pero respondame",
                                              "¿y eso para qué?", "es una casa como medio gris"])
        datos = conv.sesion().datos
        self.assertEqual(datos.get("direccion"), "carrera 8 con 45 en frente de la casa roja")
        self.assertNotIn("respondame", str(datos.get("referencia")))
        self.assertIn("medio gris", str(datos.get("referencia")))
        cobrar = conv.turnos[len(HASTA_DIRECCION)]["reply"]
        self.assertTrue(cobrar.startswith("No, en Popayán la visita técnica es gratis."), cobrar)
        self.assertIn("dirección", cobrar)
        for i in (len(HASTA_DIRECCION) + 2, len(HASTA_DIRECCION) + 3):
            self.assertIn("referencia", conv.turnos[i]["reply"].lower())

    def test_nombre_en_conversacion(self):
        for texto in NO_SON_NOMBRE:
            with self.subTest(texto=texto):
                conv = self.charla([e.SALA, "Sí, sigamos", "Acepto", texto])
                self.assertFalse(conv.sesion().datos.get("nombre"))
                self.assertIn("nombre", conv.turnos[-1]["reply"].lower())


VISITA_COSTO = ("y la visita tiene costo", "Y la visita tiene costo", "Te pregunte que si la visita tiene costo",
                "venga y esa tal visita es cara", "si pero la visita cuesta algo", "y esa visita se me cobra?",
                "ah ya y la visita tecnica tiene algun costo", "venga pero entonces esa tal visita me la cobran")
COBRAN_EN_DATOS = ("entonces si me cobran", "pero venga, osea que me van a cobrar")
NO_ES_COSTO_VISITA = ("¿cuánto cuesta pintar la sala?", "¿qué cuesta la obra?", "¿la visita es el lunes?",
                      "entonces si me cobran")


class CostoVisitaTests(_Conversacion):
    def test_deteccion(self):
        for frase in VISITA_COSTO:
            with self.subTest(frase=frase):
                self.assertTrue(costo_visita.es_pregunta(frase))
        for frase in COBRAN_EN_DATOS:
            with self.subTest(frase=frase):
                self.assertTrue(costo_visita.es_pregunta(frase, en_datos=True))
        for frase in NO_ES_COSTO_VISITA:
            with self.subTest(frase=frase):
                self.assertFalse(costo_visita.es_pregunta(frase))
        self.assertFalse(costo_visita.es_pregunta("¿cuánto cuesta pintar la sala?", en_datos=True))

    def test_una_sola_fuente(self):
        self.assertTrue(costo_visita.texto().startswith("No, la visita técnica es gratis en Popayán"))
        self.assertEqual(costo_visita.aledanas(), ["Silvia", "Piendamó", "Timbío", "El Tambo"])
        self.assertEqual(costo_visita.texto("Piendamó (Cauca)"), "No, en Piendamó la visita técnica es gratis.")
        self.assertEqual(costo_visita.texto("Cali"),
                         "En Cali no hay una tarifa fija de visita: los viáticos se acuerdan contigo.")

    def test_en_cada_paso(self):
        sala = [e.SALA]
        for previos in (sala, sala + ["Sí, sigamos", "Acepto"], sala + ["Sí, sigamos"] + list(mc.PASOS_DATOS[:-1]),
                        sala + ["Sí, sigamos"] + list(mc.PASOS_DATOS)):
            for frase in ("y la visita tiene costo", "venga y esa tal visita es cara"):
                with self.subTest(n=len(previos), frase=frase):
                    conv = self.charla(previos + [frase])
                    respuesta = conv.turnos[-1]["reply"]
                    self.assertTrue(respuesta.startswith("No, "), respuesta)
                    self.assertIn("gratis", respuesta)
                    self.assertNotIn("depende de las medidas", respuesta)

    def test_no_se_activa_con_el_precio_de_la_obra(self):
        conv = self.charla([e.SALA, "¿cuánto cuesta pintar la sala?"])
        self.assertNotIn("visita técnica es gratis", conv.turnos[-1]["reply"])


# ---------------------------------------------------------------------------
# 5. Datos inventados y promesas
# ---------------------------------------------------------------------------
from apps.chatbot.engine import conductor as conductor_mod  # noqa: E402
from apps.chatbot.engine import conductor_datos as cdat  # noqa: E402
from apps.chatbot.engine import decision_modelo  # noqa: E402
from apps.chatbot.engine.rules.conversation_manager import ConversationManager  # noqa: E402

PROMESAS_PILOTO = ("Vamos a preparar la cotización con esos datos. En breve te la envío.",
                   "El tiempo depende de la visita y la cotización, normalmente se agenda pronto.",
                   "Si prefieres, podemos continuar sin correo y te enviaremos la información por otro medio.",
                   "¡Perfecto! Quedó todo registrado.", "Quedó todo confirmado.",
                   "Tu número ya está registrado.", "Lo revisamos enseguida.", "Te lo mandamos en unos días.",
                   "Tu información ha sido registrada.", "Todo quedó guardado.")
NO_SON_PROMESA = ("¿Qué tan pronto quieres empezar?", "¿Quieres que una persona te contacte?",
                  "Normalmente se usa pintura tipo 1 en interiores.")
SOBRE_EMPRESA = ("Hemos trabajado en Pasto y en Ipiales.", "Tenemos más de 10 años de experiencia.",
                 "Llevamos más de 200 obras realizadas.", "Damos garantía de un año en la pintura.",
                 "Aceptamos Nequi y tarjeta de crédito.", "Con ese presupuesto te alcanza para la sala.",
                 "Podemos hacerlo con ese presupuesto.", "Las visitas también se hacen los sábados.",
                 "La pintura se ajusta a tu presupuesto.")


def _estado_con_30m2() -> dict:
    estado = ce.nuevo()
    estado["servicios"] = [{"clave": "pintura_interior", "tipo": ce.campo("pintura interior", ce.CONFIRMADO),
                            "medida": ce.campo({"valor": 30.0, "unidad": "m2"}, ce.CONFIRMADO)}]
    return estado


class PromesasYDatosInventadosTests(_Conversacion):
    def test_promesas(self):
        for texto in PROMESAS_PILOTO:
            with self.subTest(texto=texto):
                self.assertIsNotNone(vd.promesa_de_proceso(texto))
                self.assertIn(vd.PROMESA_DE_PROCESO, _validar(texto, "listo").motivos)
        for texto in NO_SON_PROMESA:
            with self.subTest(texto=texto):
                self.assertIsNone(vd.promesa_de_proceso(texto))
        self.assertIsNotNone(vd.promesa_de_envio("Tu solicitud está lista y será enviada a nuestro equipo.",
                                                 ce.nuevo()))

    def test_dato_guardado_falso(self):
        texto = "¡Gracias! Tu número de celular ha sido registrado correctamente."
        self.assertIn(vd.DATO_GUARDADO_FALSO, _validar(texto, "es 345678909").motivos)
        estado = ce.nuevo()
        estado["general"]["telefono"] = ce.campo("+573001112233", ce.CONFIRMADO)
        self.assertIsNone(vd.dato_guardado_falso("Anotado, tu celular quedó guardado.", estado))
        self.assertIsNotNone(vd.dato_guardado_falso("Anotado, tu celular quedó guardado.", ce.nuevo()))
        self.assertIsNone(vd.dato_guardado_falso("Anoté 30 m² para la pintura.", _estado_con_30m2()))
        self.assertIsNotNone(vd.dato_guardado_falso("Anoté 30 m² para la pintura.", ce.nuevo()))
        self.assertNotIn(vd.DATO_GUARDADO_FALSO,
                         _validar("Anoté 30 m² para la pintura.", "son 30 m2", _estado_con_30m2()).motivos)

    def test_afirmaciones_sobre_la_empresa(self):
        for texto in SOBRE_EMPRESA:
            with self.subTest(texto=texto):
                self.assertIsNotNone(vd.afirmacion_sobre_empresa(texto))
                self.assertIn(vd.AFIRMACION_SOBRE_EMPRESA, _validar(texto, "y eso?").motivos)
        for texto in ("Trabajamos en Popayán y alrededores.", "¿Quieres que una persona te contacte?",
                      "¿Qué tan pronto quieres empezar?"):
            with self.subTest(texto=texto):
                self.assertIsNone(vd.afirmacion_sobre_empresa(texto))
        self.assertEqual(conductor_mod.texto_por_motivo([vd.AFIRMACION_SOBRE_EMPRESA])[0], cfg.CONFIRMA_EL_EQUIPO)
        self.assertTrue(cfg.CONFIRMA_EL_EQUIPO.startswith("Eso te lo confirma el equipo de p8"))

    def test_en_conversacion(self):
        conv = self.charla([e.SALA, "Sí, sigamos", "Acepto", mc.NOMBRE, "es 345678909"],
                           {"es 345678909": salida("¡Gracias! Tu número de celular ha sido registrado "
                                                   "correctamente.")})
        self.assertNotIn("registrado", conv.turnos[-1]["reply"])
        conv = self.charla([e.SALA, "y en cuánto tiempo me responden?"],
                           {"y en cuánto tiempo me responden?": salida("En breve te la envío.")})
        self.assertNotIn("en breve", conv.turnos[-1]["reply"].lower())
        conv = self.charla([e.SALA, "ya han hecho obras en Pasto?"],
                           {"ya han hecho obras en Pasto?": salida("Sí, hemos trabajado en Pasto varias veces.")})
        # N45 (11): responde la entrada aprobada «experiencia»; nunca «hemos trabajado en Pasto».
        self.assertNotIn("hemos trabajado en pasto", conv.turnos[-1]["reply"].lower())
        self.assertNotIn("varias veces", conv.turnos[-1]["reply"].lower())

    def test_tras_el_envio_tambien_pasa_por_las_guardas(self):
        conv = self.charla([e.SALA, "Sí, sigamos"] + list(mc.PASOS_DATOS) + ["__sin_horario__"])
        sesion = conv.sesion()
        self.assertTrue(sesion.finalizada)
        for texto in ("El tiempo depende de la visita, normalmente se agenda pronto.",
                      "Lo que me contaste queda guardado; cuando vuelvas, seguimos donde íbamos."):
            with self.subTest(texto=texto):
                motivo, seguro = decision_modelo._guardas_del_conductor(sesion, sesion.capa, texto, [])
                self.assertEqual(motivo, vd.PROMESA_DE_PROCESO)
                self.assertEqual(seguro, cfg.PROCESO_ENVIADA)
        self.assertEqual(decision_modelo._guardas_del_conductor(sesion, sesion.capa, "Con gusto.", []), (None, None))


# ---------------------------------------------------------------------------
# 6. Celular inválido y abandono
# ---------------------------------------------------------------------------
HASTA_CELULAR = [e.SALA, "Sí, sigamos", "Acepto", mc.NOMBRE]


def _paso(conv):
    """El paso con el orden de datos del conductor (dentro de su entorno)."""
    with motor.entorno("ninguno"), activo({}):
        return cdat.paso_fase(conv.sesion())
CELULARES_OK = ("3001112233", "300 111 2233", "+57 300 111 2233", "mi número es 3157895647", "es el 3233435363")
ABANDONOS = ("ya no quiero cotizar", "ya no", "déjelo así", "mejor no", "no quiero seguir",
             "sabe qué, mejor dejemos así", "ya no estamos interesados", "chao")


class CelularYAbandonoTests(_Conversacion):
    def test_razon_concreta(self):
        self.assertEqual(cdat.celular_invalido("34560137")["digitos"], 8)
        self.assertEqual(cdat.texto_celular_invalido(cdat.celular_invalido("34560137")),
                         "El número que me diste (34560137) tiene 8 dígitos; un celular en Colombia tiene 10. "
                         "¿Me lo escribes completo? Por ejemplo 3001234567 o +57 300 123 4567.")
        self.assertEqual(cdat.celular_invalido("+56 9 1234 5678")["razon"], "extranjero")
        self.assertEqual(cdat.celular_invalido("+1 305 555 1234")["indicativo"], "1")
        for texto in CELULARES_OK:
            with self.subTest(texto=texto):
                self.assertIsNone(cdat.celular_invalido(texto))

    def test_en_conversacion(self):
        conv = self.charla(HASTA_CELULAR + ["es 345678909", "pero ese es mi número"],
                           {"es 345678909": salida("¡Gracias! Tu número quedó registrado."),
                            "pero ese es mi número": salida("Tu número ya está registrado.")})
        for turno in conv.turnos[-2:]:
            self.assertIn("tiene 9 dígitos; un celular en Colombia tiene 10", turno["reply"])
            self.assertEqual(turno["conductor"], 0)
        self.assertFalse(conv.sesion().datos.get("celular"))

    def test_extranjero_ofrece_persona(self):
        conv = self.charla(HASTA_CELULAR + ["+56 9 1234 5678"])
        self.assertIn("+56", conv.turnos[-1]["reply"])
        self.assertIn("persona", " ".join(conv.turnos[-1].get("botones") or []).lower())

    def test_tercer_intento_pasa_al_correo(self):
        conv = self.charla(HASTA_CELULAR + ["34560137", "3456013", "300111223"])
        self.assertTrue(conv.turnos[-1]["reply"].startswith(cfg.CELULAR_TERCER_INTENTO))
        self.assertEqual(_paso(conv), "correo")

    def test_validos_siguen_funcionando(self):
        for texto in CELULARES_OK:
            with self.subTest(texto=texto):
                conv = self.charla(HASTA_CELULAR + [texto])
                self.assertTrue(conv.sesion().datos.get("celular"))

    def test_abandono_en_cada_paso(self):
        previos = [e.SALA, "Sí, sigamos"]
        for n in (1, 2, 3, 4, 8):
            for frase in ABANDONOS:
                with self.subTest(paso=n, frase=frase):
                    conv = self.charla(previos + list(mc.PASOS_DATOS[:n]) + [frase])
                    respuesta = conv.turnos[-1]["reply"]
                    self.assertIn("queda guardado; tu solicitud todavía no se ha enviado", respuesta)
                    self.assertNotIn("?", respuesta)


# ---------------------------------------------------------------------------
# 8. «Sí» natural en el resumen / 9. Correo opcional / 10. Visita
# ---------------------------------------------------------------------------
HASTA_RESUMEN = [e.SALA, "Sí, sigamos"] + list(mc.PASOS_DATOS[:-1])
CONFIRMA = ("sí", "si", "si está bien", "sí, todo bien", "está bien", "todo correcto", "correcto", "así es",
            "perfecto", "listo", "dale", "de una", "ok", "confirmo", "sí señor", "todo está correcto",
            "sí, envíala", "si señor todo esta correcto")
NO_CONFIRMA = ("sí pero cambia el correo", "no", "casi, falta algo", "está mal el nombre")
PIDE_DATOS = ("cuáles datos", "¿qué datos?", "muéstrame lo que tienes", "repíteme todo", "a ver los datos")
HASTA_CORREO = [e.SALA, "Sí, sigamos", "Acepto", mc.NOMBRE, mc.CELULAR]
SIN_CORREO = ("no sé", "no me lo sé", "no sé cuál es", "no lo recuerdo", "no me acuerdo", "no uso correo",
              "no tengo correo", "no manejo eso", "no", "ninguno", "después lo doy", "paso")
HASTA_HORARIO = [e.SALA, "Sí, sigamos"] + list(mc.PASOS_DATOS)
NO_PUEDE = ("no puedo", "esos días no puedo", "los lunes no puedo", "no me sirve ningún día", "ninguno me sirve",
            "trabajo los lunes", "no tengo tiempo esos días", "otro día", "¿no hay otro día?", "¿pueden un sábado?")


class ResumenCorreoVisitaTests(_Conversacion):
    def test_confirmaciones(self):
        for frase in CONFIRMA:
            with self.subTest(frase=frase):
                self.assertTrue(cdat.confirma_resumen(frase))
        for frase in NO_CONFIRMA + ("sí, pero ¿cuánto cuesta?",):
            with self.subTest(frase=frase):
                self.assertFalse(cdat.confirma_resumen(frase))
        for frase in ("si señor todo esta correcto", "sí, envíala", "dale"):
            with self.subTest(conversacion=frase):
                conv = self.charla(HASTA_RESUMEN + [frase])
                self.assertEqual(_paso(conv), "horario")
                self.assertNotIn("será enviada", conv.turnos[-1]["reply"])
        for frase in NO_CONFIRMA:
            with self.subTest(no=frase):
                conv = self.charla(HASTA_RESUMEN + [frase])
                self.assertNotEqual(_paso(conv), "horario")

    def test_muestra_el_resumen(self):
        for frase in PIDE_DATOS:
            with self.subTest(frase=frase):
                conv = self.charla(HASTA_RESUMEN + [frase])
                resumen = ConversationManager()._texto_resumen(conv.sesion())
                self.assertTrue(conv.turnos[-1]["reply"].startswith(resumen.split("¿")[0].strip()))
                self.assertEqual(conv.turnos[-1]["conductor"], 0)

    def test_si_pero_cuanto_cuesta(self):
        conv = self.charla(HASTA_RESUMEN + ["sí, pero ¿cuánto cuesta?"])
        self.assertEqual(_paso(conv), "resumen")
        self.assertIn("$", conv.turnos[-1]["reply"])

    def test_sin_correo(self):
        for frase in SIN_CORREO:
            with self.subTest(frase=frase):
                self.assertTrue(cdat.sin_correo(frase))
                conv = self.charla(HASTA_CORREO + [frase], {frase: salida("No te preocupes, sin correo.")})
                self.assertTrue(conv.turnos[-1]["reply"].startswith("Listo, sin correo."), conv.turnos[-1]["reply"])
                self.assertEqual(conv.turnos[-1]["conductor"], 0)
                self.assertFalse(conv.sesion().datos.get("email"))
        for frase in ("no sé si es con hotmail o gmail", "ana@ejemplo.com", "no sé, ana@ejemplo"):
            with self.subTest(no=frase):
                self.assertFalse(cdat.sin_correo(frase))

    def test_no_puedo_esos_dias(self):
        for frase in NO_PUEDE:
            with self.subTest(frase=frase):
                conv = self.charla(HASTA_HORARIO + [frase])
                sesion = conv.sesion()
                self.assertTrue(sesion.finalizada)
                self.assertTrue(sesion.datos.get("visita_por_coordinar"))
                self.assertNotIn("agendad", conv.turnos[-1]["reply"].lower())
        conv = self.charla(HASTA_HORARIO + ["¿pueden un sábado en la mañana?"])
        notas = ce.de_capa(conv.sesion().capa).get("notas_solicitud") or []
        self.assertIn("El cliente prefiere: sábado en la mañana", notas)
        self.assertTrue(conv.sesion().finalizada)

    def test_sin_retoma_duplicada(self):
        doble = ("Entendido. Cuando tengas disponibilidad, elige el día y hora que te convenga en el menú de abajo. "
                 + cfg.RETOMA_HORARIO)
        self.assertEqual(guarda_final._sin_retoma_duplicada(doble).count("menú"), 1)
        self.assertEqual(guarda_final._sin_retoma_duplicada("Entendido. " + cfg.RETOMA_HORARIO),
                         "Entendido. " + cfg.RETOMA_HORARIO)


# ---------------------------------------------------------------------------
# 11. Cierres
# ---------------------------------------------------------------------------
CIERRES_INFORMACION = ("solo quería información", "solo era una pregunta", "gracias, eso era todo", "no por ahora",
                       "después les escribo", "ya no, gracias", "que no")


class CierresTests(_Conversacion):
    def test_solo_queria_informacion(self):
        for frase in CIERRES_INFORMACION:
            with self.subTest(frase=frase):
                conv = self.charla([e.SALA, frase], {frase: salida("¿Quieres cotizar la pintura de la sala?")})
                self.assertEqual(conv.turnos[-1]["reply"], cfg.DESPEDIDA_SOLO_PREGUNTO)
                self.assertEqual(conv.turnos[-1]["conductor"], 0)

    def test_tras_el_envio(self):
        for frase in ("no ya bien", "chao", "gracias, eso era todo", "sabe que mejor dejemos asi"):
            with self.subTest(frase=frase):
                conv = self.charla(HASTA_HORARIO + ["__sin_horario__", frase])
                respuesta = conv.turnos[-1]["reply"]
                self.assertNotIn("seguimos donde", respuesta)
                self.assertNotIn("queda guardado", respuesta)
        estado = ce.nuevo()
        estado["solicitud"] = {"enviada": ce.campo(True, ce.CONFIRMADO)}
        for texto in ("Lo que me contaste queda guardado.", "Cuando vuelvas, seguimos donde íbamos.",
                      "Retomamos cuando quieras."):
            with self.subTest(texto=texto):
                self.assertIsNotNone(vd.promesa_de_envio(texto, estado))

    def test_no_es_cierre(self):
        for frase in ("no", "si", "no sé", "quiero pintar la fachada", "no, solo la sala"):
            with self.subTest(frase=frase):
                self.assertFalse(conductor_mod.es_cierre(frase, None))
        self.assertFalse(conductor_mod.es_cierre("no por ahora", "correo"))
        self.assertTrue(conductor_mod.es_cierre("chao", "correo"))
