# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_conductor_guiones.py
# -----------------------------------------------------------------------------
# GUIONES DEL MODO CONDUCTOR (docs/modo_conductor.md, «Pruebas»).
# Conversaciones completas por la API del widget, con LLM_MODO="conductor" y
# salidas simuladas del modelo en cada turno de texto libre
# (tests/guiones/conductor_falso.py; sin red). Datos de prueba FALSOS.
# Reparto (N13): el modelo conduce el proyecto y propone la cotización; las
# reglas conducen la fase de datos (consentimiento → nombre → teléfono →
# correo → mapa → resumen → envío).
# - ClienteConductor (aquí): además de I1–I4 en cada turno (motor.Cliente),
#   verifica que la fase de datos nunca pregunte un dato ya completo (j).
# - Guiones: canal de 6 m, puertas, C27, la conversación real del 5-dic
#   (a), y los de N13: b) hola + oferta + orden de la fase de datos;
#   c) «todavía no»; d) pregunta en el paso del teléfono; e) preguntas en
#   el consentimiento y el mapa; f) datos dichos antes de tiempo; g) nombre y
#   celular antes del consentimiento; h) datos fuera de orden.
# Probar: python manage.py test tests.guiones.test_conductor_guiones --parallel 1
# =============================================================================
import json
import re

from django.test import TestCase

from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import conductor_datos as cd
from apps.chatbot.engine import conductor_estado as ce
from apps.chatbot.engine import conductor_modos as modos
from apps.chatbot.engine import conductor_validador as vd
from apps.chatbot.engine import llm_cliente, router
from apps.chatbot.models import ChatMessage, ChatSession
from tests.guiones import motor
from tests.guiones.conductor_falso import act, activo, salida

PIDE_MEDIDA = vd.PIDE_CAMPO["medida"]
NOMBRE = "Ana Prueba"
CELULAR = "3001112233"
CORREO = "ana.prueba@ejemplo.com"
PIN = "ubicacion:2.4448,-76.6147"


def _sesion(cliente):
    return router._cargar_sesion_fsm(ChatSession.objects.get(session_id=cliente.session_id))


def _estado(cliente) -> dict:
    sesion = _sesion(cliente)
    return ce.sincronizar(sesion, ce.de_capa(sesion.capa))


def _franja(cliente):
    """El valor de la primera franja del selector de la agenda (o None)."""
    selector = cliente.selector or {}
    for grupo in selector.get("groups") or []:
        for opcion in grupo.get("options") or []:
            if opcion.get("value"):
                return opcion["value"]
    return None


def transcripcion(turnos) -> str:
    salto = chr(10)
    return salto + salto.join(f"  C: {t['cliente'][:70]}{salto}  A: {t['reply'][:160]}" for t in turnos)


def _todo_lo_guardado(cliente) -> str:
    """Todo lo que la conversación dejó en la base (sesión y mensajes)."""
    sesion = ChatSession.objects.get(session_id=cliente.session_id)
    partes = [json.dumps(sesion.intake_state or {}, ensure_ascii=False, default=str)]
    for m in ChatMessage.objects.filter(session=sesion):
        partes += [m.content or "", m.display_content or ""]
    return chr(10).join(partes)


# Lo que pide cada paso de la fase de datos y el dato que lo completa.
_PASOS = {
    "nombre": (re.compile(r"tu nombre"), lambda d: d.get("nombre")),
    "celular": (re.compile(r"numero de celular|tu celular"), lambda d: d.get("celular")),
    "correo": (re.compile(r"correo electronico"), lambda d: d.get("email")),
    "mapa": (re.compile(r"marca en el mapa"), lambda d: d.get("fuente_ubicacion")),
    "referencia": (re.compile(r"alguna referencia para llegar"), lambda d: "referencia" in d),
    "autorizacion": (re.compile(r"autorizas el tratamiento"), lambda d: d.get("autorizacion_datos_fecha")),
}


def es_oferta_persona(turno: dict) -> bool:
    """¿El asistente ofrece hablar con una persona en este turno? (botón o frase)."""
    from apps.chatbot.engine import conductor
    reply = turno.get("reply") or ""
    return (any("persona" in (b or "").lower() for b in turno.get("botones") or [])
            or cfg.OFRECE_PERSONA in reply or bool(conductor._FRASE_PERSONA.search(reply)))


def _pidio_persona(turno: dict) -> bool:
    from apps.chatbot.engine import meta_intencion
    cliente = turno.get("cliente") or ""
    return "persona" in cliente.lower() or meta_intencion.pide_persona(cliente)


class ClienteConductor(motor.Cliente):
    """motor.Cliente + (j): la fase de datos no pregunta un dato ya completo,
    y (N14, c) en TODOS los guiones: como máximo una oferta de persona cada
    VENTANA_PERSONA turnos, nunca dos seguidas (salvo que el cliente la pida)."""

    def __init__(self, test, modelo):
        super().__init__(test, modelo)
        self.repetidos = []

    def di(self, texto: str) -> dict:
        antes = dict(_sesion(self).datos or {}) if self.session_id else {}
        turno = super().di(texto)
        reply = vd.norm(turno["reply"])
        pregunta = vd.pregunta_final(turno["reply"])
        for paso, (pide, dado) in _PASOS.items():
            pedido = pide.search(reply if paso == "mapa" else pregunta)
            if pedido and dado(antes) and "por ahora" not in reply:
                self.repetidos.append(f"{paso}: «{turno['reply'][:120]}»")
        self.test.assertEqual(self.repetidos, [], "pregunta por un dato ya completo" + transcripcion(self.turnos))
        if es_oferta_persona(turno) and not _pidio_persona(turno):
            previos = self.turnos[-cfg.VENTANA_PERSONA:-1]
            otra = [t for t in previos if es_oferta_persona(t) and not _pidio_persona(t)]
            self.test.assertEqual(otra, [], "dos ofertas de persona en menos de "
                                  f"{cfg.VENTANA_PERSONA} turnos" + transcripcion(self.turnos))
        return turno


class Afirmaciones:
    def sin_pregunta_repetida(self, turnos):
        """La misma pregunta dos veces seguidas, sin responder nada antes. Un
        paso de la fase de datos que se RETOMA tras responder la duda del
        cliente no cuenta (lo pide N13), y sí cuenta si se retoma dos veces."""
        retomas = 0
        for antes, despues in zip(turnos, turnos[1:]):
            a, b = vd.pregunta_final(antes["reply"]), vd.pregunta_final(despues["reply"])
            if not vd.misma_pregunta(a, b):
                retomas = 0
                continue
            previo = despues["reply"].split("?")[0].rsplit(".", 1)[0]
            responde = len(previo) > 20 and previo not in antes["reply"]
            retomas += 1
            self.assertTrue(responde and retomas == 1, f"pregunta repetida: «{despues['reply']}»"
                            + transcripcion(turnos))

    def no_vuelve_a_pedir_medida(self, turnos, desde: int):
        for t in turnos[desde:]:
            pregunta = vd.pregunta_final(t["reply"])
            self.assertFalse(PIDE_MEDIDA.search(pregunta), f"volvió a pedir la medida: «{t['reply']}»")
            self.assertNotIn("área aproximada", t["reply"])

    def sin_preguntas_tras(self, turnos, desde: int):
        for t in turnos[desde:]:
            self.assertFalse(vd.campos_preguntados(vd.pregunta_final(t["reply"])),
                             f"resurgió una pregunta de datos: «{t['reply']}»")

    def sin_pedir_lo_completo(self, cliente):
        self.assertEqual(cliente.repetidos, [], transcripcion(cliente.turnos))

    def contar(self, turnos, patron: str) -> int:
        return sum(1 for t in turnos if re.search(patron, vd.norm(t["reply"])))

    def toma_de_datos(self, c, *, nombre=True, celular=True, correo=True, referencia="no"):
        """Del «Acepto» al resumen confirmado, verificando el orden."""
        t = c.di("Acepto")
        if nombre:
            self.assertIn("tu nombre", t["reply"], transcripcion(c.turnos))
            t = c.di(NOMBRE)
        if celular:
            self.assertIn("celular", t["reply"], transcripcion(c.turnos))
            t = c.di(CELULAR)
        if correo:
            self.assertIn("correo", t["reply"], transcripcion(c.turnos))
            t = c.di(CORREO)
        self.assertIn("Marca en el mapa", t["reply"], transcripcion(c.turnos))
        self.assertEqual((c.selector or {}).get("tipo"), "mapa")
        c.di(PIN)
        c.di("Sí, es correcto")
        c.di("Urbana")
        t = c.di(referencia)
        self.assertIn("Confirmar mis datos", t["botones"], transcripcion(c.turnos))
        return t


# ---------------------------------------------------------------------------
# Guion 1: el canal de 6 m (docs/evidencias/mas_conversaciones_molestias.txt)
# ---------------------------------------------------------------------------
CANAL = {
    "Hola": salida("¡Hola! Con gusto te ayudo con lo que necesites arreglar o construir."),
    "hola necesito saber cuanto cuesta arreglar la canal de mi casa": salida(
        "Claro, te ayudo con el arreglo de la canal de tu casa. El valor exacto lo da la visita técnica, que es "
        "gratis.", "preguntar_dato", "medida", [act("servicio", "arreglar la canal", "arreglar la canal")]),
    # Primero la mide en m² (una canal es lineal): el validador la descarta.
    "son como 6 metros": salida("Perfecto, anoto la canal.", "responder", "",
                                [act("medida", 6, "6 metros", unidad="m2")]),
    "son 6 metros de canal": salida(
        "Perfecto, anoto unos 6 metros lineales de canal.", "responder", "",
        [act("medida", 6, "6 metros", unidad="ml")]),
    "ya te dije": salida(
        "Tienes razón, perdona: ya tengo la canal de unos 6 metros.", "responder", "",
        [act("medida", 8, "ya te dije", unidad="ml")]),
    "es en Popayán": salida("Listo, en Popayán.", "proponer_cotizacion", "",
                            [act("ubicacion", "Popayán", "Popayán")]),
    "¿El día de la visita tengo que estar en la casa?": salida(
        "Sí, lo ideal es que estés o que alguien abra para que el técnico vea la canal; tu visita ya quedó "
        "agendada.", "responder"),
}


class GuionCanalTests(Afirmaciones, TestCase):
    def test_canal_de_6_metros(self):
        with motor.entorno("ninguno") as modelo, activo(CANAL) as falso:
            c = ClienteConductor(self, modelo)
            c.di("Hola")
            t = c.di("hola necesito saber cuanto cuesta arreglar la canal de mi casa")
            # N37: el precio de ESE servicio (la canal no tiene rango: se cotiza
            # en la visita). N38: el trabajo pedido queda anotado y el cierre
            # es la pregunta del paso según el estado (la medida de la canal),
            # nunca «¿Qué trabajo quieres hacer?».
            self.assertTrue(t["reply"].startswith("El canal se cotiza en la visita técnica"), t["reply"])
            self.assertNotIn("Qué trabajo", t["reply"])
            self.assertEqual([s["clave"] for s in _estado(c)["servicios"]], ["canal"])
            # Canal: la medida se pide en metros de largo, nunca en m².
            self.assertIn("metros de largo", t["reply"])
            self.assertNotIn("m²", t["reply"])
            # N46 (7): tras «¿cuántos metros de largo?» de un trabajo lineal,
            # «son como 6 metros» es el largo por reglas (antes iba al modelo,
            # que lo pasaba a m² y el validador lo rechazaba: LINEAL_EN_M2, que
            # sigue probado en apps/chatbot/test_conductor.py).
            t = c.di("son como 6 metros")
            self.assertIn("anoté 6 m de largo", t["reply"])
            medida = ce.servicio_actual(_estado(c))["medida"]
            self.assertEqual(medida["valor"], {"valor": 6.0, "unidad": "ml"})
            self.assertEqual(medida["origen"], ce.DICHO)
            desde_medida = len(c.turnos) - 1
            # Queja: no se consume como paso (el modelo intentó cambiar la medida).
            antes = _estado(c)
            c.di("ya te dije")
            despues = _estado(c)
            self.assertEqual(ce.servicio_actual(despues)["medida"], ce.servicio_actual(antes)["medida"])
            # N45 (2d): «ya te dije» lo responden las reglas con lo anotado (sin el modelo).
            self.assertIn("6 m", c.turnos[-1]["reply"])
            t = c.di("es en Popayán")
            self.assertTrue(t["reply"].endswith(cfg.PREGUNTA_SEGUIR))
            t = c.di("Sí, sigamos")
            self.assertIn("Autorizas", t["reply"])
            llamadas = falso.llamadas
            self.toma_de_datos(c)
            self.assertEqual(falso.llamadas, llamadas, "la fase de datos (sin dudas) no llama al modelo")
            c.di("Confirmar mis datos")
            franja = _franja(c)
            if franja:
                c.di(franja)
                self.assertTrue(_sesion(c).finalizada)
                self.assertEqual(_estado(c)["modo"], modos.ENVIADA)
                antes = falso.llamadas
                t = c.di("¿El día de la visita tengo que estar en la casa?")
                # N23 (2.2): después del envío responden las reglas (el flujo
                # de siempre tras la solicitud), sin el modelo del conductor.
                self.assertEqual(falso.llamadas, antes)
                self.assertTrue(t["reply"])
                self.assertFalse(vd.campos_preguntados(vd.pregunta_final(t["reply"])), t["reply"])
            despedida = len(c.turnos)
            c.di("Eso es todo, gracias")
            c.di("ok")
            self.assertEqual(_estado(c)["modo"], modos.CERRADA)
            self.sin_preguntas_tras(c.turnos, despedida)
            self.no_vuelve_a_pedir_medida(c.turnos, desde_medida)
            self.sin_pregunta_repetida(c.turnos)
            self.sin_pedir_lo_completo(c)
            self.assertEqual(falso.sin_guion, [])


# ---------------------------------------------------------------------------
# Guion 2: las puertas (repello; docs/evidencias/mas_conversaciones_molestias.txt)
# ---------------------------------------------------------------------------
PUERTAS = {
    "Hola": salida("¡Hola! Cuéntame qué te gustaría arreglar o remodelar."),
    "quiero saber por cuanto me sale repellar las paredes de mi casa": salida(
        "Con gusto: el repello de las paredes de tu casa se cotiza en la visita técnica, que es gratis.",
        "preguntar_dato", "medida", [act("servicio", "repellar las paredes", "repellar las paredes")]),
    "no se las medidas": salida(
        "Tranquilo, no hace falta: las medidas las tomamos en la visita.", "responder", "",
        [act("medida", "no_se", "no se las medidas")]),
    "pero ya te dije que no se las medidas y por que me preguntas de puertas ventanas y eso si no te pregunte "
    "nada de eso": salida(
        "Tienes razón, perdona: no te pregunto más por medidas ni por puertas o ventanas. Lo que quieres es el "
        "repello de las paredes de tu casa.", "responder"),
    # N14: el trabajo y «no sé la medida» ya son los mínimos (sin barrio ni ciudad).
    "bueno y ya te dije que es lo que quiiero": salida("Sí: el repello de las paredes de tu casa.",
                                                     "proponer_cotizacion"),
}


class GuionPuertasTests(Afirmaciones, TestCase):
    def test_puertas_y_repello(self):
        with motor.entorno("ninguno") as modelo, activo(PUERTAS) as falso:
            c = ClienteConductor(self, modelo)
            c.di("Hola")
            t = c.di("quiero saber por cuanto me sale repellar las paredes de mi casa")
            # N30 (Parte 4b): con el trabajo en la ficha, la referencia por reglas (antes: la respuesta guiada).
            self.assertTrue(t["reply"].startswith("Como referencia, el repello"), t["reply"])
            t = c.di("no se las medidas")
            # N18 (Parte 2.1): «no sé las medidas» lo resuelve la regla (sin el
            # modelo) y, con los mínimos, ofrece seguir con la cotización.
            self.assertIn(cfg.PREGUNTA_SEGUIR, t["reply"])
            medida = ce.servicio_actual(_estado(c))["medida"]
            self.assertTrue(medida["valor"]["pendiente_visita"])
            desde_medida = len(c.turnos) - 1
            t = c.di("pero ya te dije que no se las medidas y por que me preguntas de puertas ventanas y eso si no "
                     "te pregunte nada de eso")
            self.assertNotIn("puertas", vd.pregunta_final(t["reply"]))
            t = c.di("bueno y ya te dije que es lo que quiiero")
            self.assertNotIn(vd.FALTAN_MINIMOS, [r["motivo"] for r in _estado(c)["rechazos"]])
            # La oferta ya está hecha (turno de «no sé»): siguen sus botones.
            self.assertIn("Sí, sigamos", t["botones"])
            self.assertNotIn("barrio", t["reply"])
            # N30: el precio ya no lleva el botón de persona (la referencia la dan
            # las reglas), así que la segunda molestia sí puede ofrecerla aquí.
            t = c.di("yo no quiero eso")
            self.assertEqual(t["reply"], cfg.TEXTO_TODAVIA_NO)
            self.assertEqual(len(_estado(c)["servicios"]), 1, "una respuesta nunca duplica el servicio")
            # Pedir una persona: la escalera de contacto (reglas); después, sin bucle.
            persona = len(c.turnos)
            c.di("quiero hablar con una persona")
            self.assertEqual(_estado(c)["modo"], modos.CONTACTO)
            c.di("gracias")
            c.di("ok")
            self.sin_preguntas_tras(c.turnos, persona + 1)
            self.no_vuelve_a_pedir_medida(c.turnos, desde_medida)
            self.sin_pregunta_repetida(c.turnos)
            self.assertEqual(falso.sin_guion, [])


# ---------------------------------------------------------------------------
# a) La conversación real del 5-dic (canal en Popayán; docs/modo_conductor.md,
#    «Diagnóstico N13»). El modelo simulado emite las acciones que se
#    rechazaron ese día (pedir la referencia, el celular, pedir_contacto).
# ---------------------------------------------------------------------------
REAL = {
    "hi": salida("¡Hola! Con gusto te ayudo. Cuéntame qué te gustaría arreglar."),
    "Quiero arreglar el canal de mi casa": salida(
        "¡Claro! Te ayudo con el arreglo del canal.", "preguntar_dato", "medida",
        [act("servicio", "arreglar el canal", "arreglar el canal")]),
    "de 6 metros de largo": [
        salida("¡Perfecto! ¿Tienes una referencia o el nombre de la calle?", "preguntar_dato", "referencia",
               [act("medida", 6, "6 metros de largo", unidad="ml")]),
        salida("¡Perfecto! Anoto unos 6 metros de canal.", "responder", "",
               [act("medida", 6, "6 metros de largo", unidad="ml")])],
    "En popayan": salida("Listo, en Popayán.", "pedir_contacto", "",
                         [act("ubicacion", "Popayán", "popayan")]),
    "te di mi nombre, de que hablas": [
        salida("Disculpa. ¿Me das tu celular?", "preguntar_dato", "telefono"),
        salida("Disculpa la confusión: tu nombre ya quedó anotado, solo falta tu número.", "responder")],
}


class GuionRealTests(Afirmaciones, TestCase):
    def test_conversacion_real_sin_pedir_datos_antes_de_tiempo(self):
        with motor.entorno("ninguno") as modelo, activo(REAL) as falso:
            c = ClienteConductor(self, modelo)
            c.di("hi")
            c.di("Quiero arreglar el canal de mi casa")
            t = c.di("de 6 metros de largo")
            # N45 (2): la medida la anotan las reglas (sin el modelo, que pedía la referencia).
            self.assertIn("6 m de largo", t["reply"])
            self.assertNotIn("referencia", t["reply"])
            self.assertNotIn("barrio", t["reply"])  # N14: el barrio o la ciudad no se preguntan
            t = c.di("En popayan")
            self.assertTrue(t["reply"].endswith(cfg.PREGUNTA_SEGUIR))
            c.di("sí")
            # Lo que en la prueba real se tomó como trabajo o idea: en el paso
            # cerrado del consentimiento recibe la respuesta fija.
            t = c.di("barrio alfonso lopez")
            self.assertIn(cfg.POR_AHORA["consentimiento"], t["reply"])
            t = c.di("Francia Cauca")
            # N14: segundo desvío (sin queja): sin persona y sin repetir la pregunta.
            self.assertIn(cfg.POR_AHORA_CORTO["consentimiento"], t["reply"])
            self.assertNotIn("persona", t["reply"])
            estado = _estado(c)
            # N38: desde N30 la ficha guarda el id canónico («canal»), no la frase.
            self.assertEqual([s["tipo"]["valor"] for s in estado["servicios"]], ["canal"])
            t = c.di("Acepto")
            self.assertIn("tu nombre", t["reply"])
            t = c.di(NOMBRE)
            self.assertIn("celular", t["reply"])
            t = c.di("te di mi nombre, de que hablas")
            self.assertIn("celular", t["reply"])  # el paso se retoma una vez
            c.di(CELULAR)
            c.di(CORREO)
            c.di(PIN)
            c.di("Sí, es correcto")
            c.di("Urbana")
            referencia = len(c.turnos)
            t = c.di("no")
            self.assertIn("Confirmar mis datos", t["botones"])
            t = c.di("no hablo mas")
            self.assertEqual(t["reply"], cfg.SALIDA_EN_DATOS)
            self.assertEqual(_estado(c)["modo"], modos.CERRADA)
            sesion = _sesion(c)
            # El nombre nunca es un servicio ni la idea; el barrio tampoco.
            self.assertEqual([s["nombre"] for s in sesion.servicios_acumulados],
                             # N38: id canónico (N30) y servicio libre (N37: no está en el catálogo).
                             ["Canal de unos 6 metros de largo (por definir en la visita)"])
            self.assertNotIn("Ana", json.dumps(sesion.idea_aplicada or {}))
            self.assertNotIn("alfonso", json.dumps(sesion.servicios_acumulados).lower())
            # Sin contacto antes del consentimiento; consentimiento una vez;
            # mapa una vez y después del consentimiento.
            consentimiento = next(i for i, t in enumerate(c.turnos) if t["cliente"] == "Acepto")
            for t in c.turnos[:consentimiento]:
                self.assertFalse({"nombre", "telefono", "correo", "referencia", "direccion"}
                                 & vd.campos_preguntados(vd.pregunta_final(t["reply"])), t["reply"])
            self.assertEqual(self.contar(c.turnos, r"tratamiento de tus datos personales para estos fines"), 1)
            mapas = [i for i, t in enumerate(c.turnos) if "Marca en el mapa" in t["reply"]]
            self.assertEqual(len(mapas), 1)
            self.assertGreater(mapas[0], consentimiento)
            # «No» a la referencia: no se repite y no sigue una pregunta del trabajo.
            for t in c.turnos[referencia:]:
                self.assertNotIn("referencia para llegar", t["reply"])
                self.assertNotIn("trabajo tienes en mente", t["reply"])
            self.no_vuelve_a_pedir_medida(c.turnos, 3)
            self.sin_pregunta_repetida(c.turnos)
            self.sin_pedir_lo_completo(c)
            self.assertEqual(falso.sin_guion, [])


# ---------------------------------------------------------------------------
# Guion 3: C27 (tests/guiones/test_g27_conversacion.py)
# ---------------------------------------------------------------------------
C27 = {
    "Tengo una casa de dos pisos y quiero pintarla, por cuanto me saldría eso?": salida(
        "Con gusto te ayudo con la pintura de tu casa de dos pisos. El precio exacto lo da la visita técnica, que "
        "es gratis.", "preguntar_dato", "medida", [act("servicio", "pintar la casa", "quiero pintarla")]),
    "Dame un esstimado": salida(
        "Te entiendo. Sin ver la obra no damos cifras: con las medidas aproximadas el equipo te prepara la "
        "cotización en la visita.", "responder"),
    "O sea, ustedes no me dan precios aquí?": salida(
        "Así es: por aquí no damos precios, porque cada obra cambia; en la visita técnica gratuita te dan el "
        "valor exacto.", "responder"),
    "Pues es una casa de dos pisos, las paredes miden de alto 4 metros y de ancho unos 15 metros, también "
    "quisiera la fachada que es de unos 8 metros de alto y 15 de ancho aprox": salida(
        "Perfecto, anoto paredes de unos 60 m² y fachada de unos 120 m², aproximados.", "responder", "",
        [act("medida", 180, "4 metros y de ancho unos 15 metros", unidad="m2")]),
    "Pintarlas": salida(
        "Listo: pintura de paredes y fachada. El técnico define en la visita si hace falta estuco o resane.",
        "preguntar_dato", "ubicacion"),
    "Explícame cada opción por favor": salida(
        "Claro: el estuco alisa la pared antes de pintar y el resane tapa grietas pequeñas. Si no sabes cuál, lo "
        "define el técnico en la visita.", "responder"),
    "No sé que es eso de las opciones": salida(
        "No te preocupes: no tienes que elegir nada técnico. El técnico lo define en la visita.", "responder"),
    "No puedo responder porque te digo que no sé que significa todo eso": salida(
        "Tienes razón, perdona. No necesitas responder eso: lo define el técnico en la visita. Si prefieres, una "
        "persona del equipo te contacta.", "ofrecer_persona"),
}


class GuionC27Tests(Afirmaciones, TestCase):
    def test_c27_en_modo_conductor(self):
        with motor.entorno("ninguno") as modelo, activo(C27) as falso:
            c = ClienteConductor(self, modelo)
            c.di("Quiero a un asesor")
            self.assertEqual(_estado(c)["modo"], modos.CONTACTO)
            c.di("Prefiero contarte aquí")
            for mensaje in list(C27)[:4]:
                c.di(mensaje)
            desde_medida = len(c.turnos) - 1
            self.assertTrue(ce.sabe(_estado(c), "medida"), transcripcion(c.turnos) + str(_estado(c)))
            for mensaje in list(C27)[4:]:
                c.di(mensaje)
            # La queja final no avanza nada y no repite la pregunta. N23 (3):
            # «también quisiera la fachada» agrega la fachada (dos servicios).
            self.assertEqual(len(_estado(c)["servicios"]), 2)
            self.no_vuelve_a_pedir_medida(c.turnos, desde_medida)
            self.sin_pregunta_repetida(c.turnos)
            self.assertEqual(falso.sin_guion, [])
            # Ningún turno espera de más: todo el texto libre fue al modelo (falso).
            self.assertTrue(all(t["segundos"] < 3 for t in c.turnos))


# ---------------------------------------------------------------------------
# b) y c): el saludo, la oferta y «todavía no»
# ---------------------------------------------------------------------------
CANAL_POPAYAN = "quiero arreglar el canal de mi casa, de 6 metros, en Popayán"
OFERTA = {
    "hola": salida("¡Hola! Qué gusto saludarte. Aquí estoy para ayudarte con tu proyecto."),
    CANAL_POPAYAN: salida(
        "Listo: el arreglo del canal de tu casa, unos 6 metros, en Popayán.", "proponer_cotizacion", "",
        [act("servicio", "arreglar el canal", "arreglar el canal"), act("medida", 6, "de 6 metros", unidad="ml"),
         act("ubicacion", "Popayán", "Popayán")]),
    "¿y el canal se cambia completo?": salida(
        "Depende de cómo esté: el técnico lo revisa en la visita.", "proponer_cotizacion"),
    "es para dentro de 15 dias": salida(
        "Perfecto, para dentro de unos 15 días.", "proponer_cotizacion", "", [act("plazo", 15, "15 dias")]),
}


class GuionOfertaTests(Afirmaciones, TestCase):
    def test_b_hola_oferta_y_orden_de_la_fase_de_datos(self):
        with motor.entorno("ninguno") as modelo, activo(OFERTA) as falso:
            c = ClienteConductor(self, modelo)
            t = c.di("hola")
            self.assertEqual(falso.mensajes, ["hola"], "el saludo lo responde el modelo")
            self.assertNotIn("?", t["reply"])
            t = c.di(CANAL_POPAYAN)
            self.assertTrue(t["reply"].endswith(cfg.PREGUNTA_SEGUIR))
            self.assertEqual(t["botones"], ["Sí, sigamos", "Todavía no"])
            t = c.di("sí")
            self.assertIn("Autorizas", t["reply"])
            self.assertEqual(t["botones"], ["Acepto", "No acepto"])
            self.toma_de_datos(c)
            self.sin_pedir_lo_completo(c)

    def test_c_todavia_no_sin_insistir(self):
        with motor.entorno("ninguno") as modelo, activo(OFERTA) as falso:
            c = ClienteConductor(self, modelo)
            c.di(CANAL_POPAYAN)
            t = c.di("todavía no")
            self.assertEqual(t["reply"], cfg.TEXTO_TODAVIA_NO)
            self.assertEqual(falso.llamadas, 1, "«todavía no» lo atiende la regla")
            # Sin información nueva el modelo vuelve a proponer: no se insiste.
            t = c.di("¿y el canal se cambia completo?")
            self.assertNotIn(cfg.PREGUNTA_SEGUIR, t["reply"])
            self.assertFalse(_sesion(c).en_arbol)
            # Con un dato nuevo del proyecto sí se puede ofrecer otra vez.
            t = c.di("es para dentro de 15 dias")
            self.assertTrue(t["reply"].endswith(cfg.PREGUNTA_SEGUIR))
            t = c.di("Todavía no")
            self.assertEqual(t["reply"], cfg.TEXTO_TODAVIA_NO)
            # Pedirlo por texto abre la fase de datos.
            t = c.di("quiero agendar la visita")
            self.assertIn("Autorizas", t["reply"])


# ---------------------------------------------------------------------------
# d) y e): preguntas durante la fase de datos
# ---------------------------------------------------------------------------
VISITA = "¿cuánto demora la visita?"
PREGUNTA_DATOS = "¿para qué quieren mis datos?"
PREGUNTA_MAPA = "¿el técnico es de p8?"
DUDAS = llm_cliente.preparar_para_nube(PREGUNTA_DATOS + " " + PREGUNTA_MAPA)
EN_DATOS = {
    CANAL_POPAYAN: OFERTA[CANAL_POPAYAN],
    VISITA: salida("La visita toma más o menos una hora, según la obra.", "responder"),
    "¿y quién va a ir?": salida("Va un técnico del equipo de p8.", "responder"),
    DUDAS: salida("Tus datos son solo para registrar y agendar la visita; el técnico es del equipo de p8.",
                  "responder"),
}


class GuionPreguntasEnDatosTests(Afirmaciones, TestCase):
    def _hasta_el_consentimiento(self, c):
        c.di(CANAL_POPAYAN)
        return c.di("Sí, sigamos")

    def test_d_pregunta_en_el_paso_del_telefono(self):
        with motor.entorno("ninguno") as modelo, activo(EN_DATOS) as falso:
            c = ClienteConductor(self, modelo)
            self._hasta_el_consentimiento(c)
            c.di("Acepto")
            c.di(NOMBRE)
            t = c.di(VISITA)
            self.assertEqual(falso.mensajes[-1], VISITA)
            self.assertIn("una hora", t["reply"])
            self.assertIn("celular", t["reply"], "el paso se retoma")
            # Segunda desviación en el mismo paso: N32 (Parte 3) la pregunta del
            # paso va siempre al final; sin queja, no se ofrece una persona
            # (N14, punto 7; nunca en el teléfono).
            t = c.di("¿y quién va a ir?")
            self.assertIn("celular", t["reply"])
            self.assertFalse(any("persona" in (b or "").lower() for b in t["botones"]))
            self.assertNotIn("persona", t["reply"])
            t = c.di(CELULAR)
            self.assertIn("correo", t["reply"])
            self.assertEqual(_sesion(c).datos["celular"], "+57" + CELULAR)

    def test_e_preguntas_en_el_consentimiento_y_el_mapa(self):
        with motor.entorno("ninguno") as modelo, activo(EN_DATOS) as falso:
            c = ClienteConductor(self, modelo)
            self._hasta_el_consentimiento(c)
            llamadas = falso.llamadas
            t = c.di(PREGUNTA_DATOS)
            self.assertEqual(falso.llamadas, llamadas, "paso cerrado: respuesta fija, sin el modelo")
            self.assertIn(cfg.DUDA_DESPUES, t["reply"])
            self.assertIn("autorizas el tratamiento", t["reply"])
            self.assertEqual(t["botones"], ["Acepto", "No acepto"])
            c.di("Acepto")
            c.di(NOMBRE)
            c.di(CELULAR)
            t = c.di(CORREO)
            self.assertIn("Marca en el mapa", t["reply"])
            t = c.di(PREGUNTA_MAPA)
            self.assertEqual(falso.llamadas, llamadas)
            self.assertIn(cfg.DUDA_DESPUES, t["reply"])
            self.assertIn(cfg.POR_AHORA["ubicacion"], t["reply"])
            self.assertEqual((c.selector or {}).get("tipo"), "mapa", "el mapa sigue a la vista")
            c.di(PIN)
            c.di("Sí, es correcto")
            c.di("Urbana")
            c.di("no")
            t = c.di("Confirmar mis datos")
            # Tras confirmar el resumen, el modelo responde las dudas guardadas.
            self.assertEqual(falso.mensajes[-1], DUDAS)
            self.assertIn("registrar y agendar", t["reply"])
            self.assertEqual(_estado(c).get("dudas"), [])
            self.assertEqual(falso.sin_guion, [])


# ---------------------------------------------------------------------------
# f), g) y h): datos dichos antes de tiempo o fuera de orden
# ---------------------------------------------------------------------------
PISO = "Quiero arreglar el piso de mi casa, vivo en Villa Camila"
PUERTA = "Quiero arreglar la puerta de la casa, es de dos metros"
PISO_ANA = ("Quiero arreglar el piso de mi casa, vivo en Villa Camila, me llamo Ana y mi celular es "
            + CELULAR)
PISO_ANA_ENMASCARADO = ("Quiero arreglar el piso de mi casa, vivo en Villa Camila, me llamo [NOMBRE] y mi "
                        "celular es [TELEFONO]")
ANTES = {
    PISO: salida("¡Claro! Te ayudo con el piso de tu casa en Villa Camila.", "preguntar_dato", "medida",
                 [act("servicio", "arreglar el piso", "arreglar el piso"),
                  act("ubicacion", "Villa Camila", "Villa Camila"), act("espacio", "casa", "casa")]),
    PUERTA: salida("Listo, la puerta de unos dos metros.", "preguntar_dato", "cantidad",
                   [act("servicio", "arreglar la puerta", "arreglar la puerta"),
                    act("medida", 2, "dos metros", unidad="m")]),
    PISO_ANA_ENMASCARADO: salida(
        "¡Claro! Te ayudo con el piso de tu casa en Villa Camila.", "preguntar_dato", "medida",
        [act("servicio", "arreglar el piso", "arreglar el piso"), act("ubicacion", "Villa Camila", "Villa Camila")]),
    "son unos 20 metros cuadrados": salida(
        "Perfecto, unos 20 m².", "proponer_cotizacion", "", [act("medida", 20, "20 metros cuadrados", unidad="m2")]),
}


class GuionDatosAntesDeTiempoTests(Afirmaciones, TestCase):
    def setUp(self):
        cd.reiniciar()
        self.addCleanup(cd.reiniciar)

    def test_f_barrio_y_medida_en_metros(self):
        with motor.entorno("ninguno") as modelo, activo(ANTES):
            c = ClienteConductor(self, modelo)
            t = c.di(PISO)
            self.assertEqual(self.contar([t], re.escape(vd.norm(cfg.AVISO_MAPA))), 1)
            self.assertTrue(PIDE_MEDIDA.search(vd.pregunta_final(t["reply"])), t["reply"])
            self.assertNotIn("barrio", vd.pregunta_final(t["reply"]))
            estado = _estado(c)
            self.assertEqual(estado["general"]["ubicacion"]["valor"], "Villa Camila")
            self.assertEqual(estado["general"]["espacio"]["valor"], "casa")
            # N30: el nombre canónico de las reglas (antes, el texto del modelo «arreglar el piso»).
            self.assertEqual([s["tipo"]["valor"] for s in estado["servicios"]], ["Piso"])
            t = c.di("son unos 20 metros cuadrados")
            self.assertNotIn(cfg.AVISO_MAPA, t["reply"], "el aviso del mapa sale una sola vez")
            self.assertTrue(t["reply"].endswith(cfg.PREGUNTA_SEGUIR))

    def test_f_puerta_de_dos_metros(self):
        with motor.entorno("ninguno") as modelo, activo(ANTES):
            c = ClienteConductor(self, modelo)
            t = c.di(PUERTA)
            medida = ce.servicio_actual(_estado(c))["medida"]["valor"]
            self.assertEqual(medida, {"valor": 2.0, "unidad": "m"})
            self.assertNotIn("m²", t["reply"])
            self.assertIn("Cuántas", t["reply"])

    def test_g_nombre_y_celular_antes_del_consentimiento(self):
        with motor.entorno("ninguno") as modelo, activo(ANTES) as falso:
            c = ClienteConductor(self, modelo)
            t = c.di(PISO_ANA)
            self.assertEqual(falso.mensajes[-1], PISO_ANA_ENMASCARADO)
            self.assertNotRegex(t["reply"], r"\bAna\b")
            self.assertNotIn(CELULAR, t["reply"])
            guardado = _todo_lo_guardado(c)
            self.assertNotRegex(guardado, r"\bAna\b")
            self.assertNotIn(CELULAR, guardado)
            c.di("son unos 20 metros cuadrados")
            t = c.di("Sí, sigamos")
            self.assertIn("Autorizas", t["reply"])
            self.assertNotRegex(_todo_lo_guardado(c), r"\bAna\b")
            t = c.di("Acepto")
            # Nombre y celular ya dados: solo se piden el correo y el mapa.
            self.assertIn("correo", t["reply"])
            self.assertNotIn("tu nombre", t["reply"])
            t = c.di(CORREO)
            self.assertIn("Marca en el mapa", t["reply"])
            c.di(PIN)
            c.di("Sí, es correcto")
            c.di("Urbana")
            t = c.di("no")
            self.assertIn("Ana", t["reply"], "el resumen muestra lo que dio antes")
            self.assertIn(CELULAR, t["reply"])
            self.assertEqual(_sesion(c).datos["nombre"], "Ana")
            self.sin_pedir_lo_completo(c)

    def test_g_sin_consentimiento_se_descarta(self):
        with motor.entorno("ninguno") as modelo, activo(ANTES):
            c = ClienteConductor(self, modelo)
            c.di(PISO_ANA)
            c.di("son unos 20 metros cuadrados")
            c.di("Sí, sigamos")
            cd.fijar_sesion(c.session_id)
            self.assertEqual(cd.retenidos()["nombre"], "Ana")
            c.di("No acepto")
            cd.fijar_sesion(c.session_id)
            self.assertEqual(cd.retenidos(), {})
            self.assertNotRegex(_todo_lo_guardado(c), r"\bAna\b")
            self.assertNotIn(CELULAR, _todo_lo_guardado(c))
            # Si vuelve y acepta, esos datos se piden en su paso.
            t = c.di("quiero cotizar")
            self.assertIn("Autorizas", t["reply"])
            t = c.di("Acepto")
            self.assertIn("tu nombre", t["reply"])

    def test_h_correo_en_el_paso_del_nombre_y_barrio_al_inicio(self):
        with motor.entorno("ninguno") as modelo, activo(ANTES):
            c = ClienteConductor(self, modelo)
            c.di(PISO)
            c.di("son unos 20 metros cuadrados")
            c.di("Sí, sigamos")
            t = c.di("Acepto")
            self.assertIn("tu nombre", t["reply"])
            t = c.di(CORREO)
            self.assertIn("Anoté tu correo", t["reply"])
            self.assertIn("tu nombre", t["reply"])
            self.assertEqual(_sesion(c).datos["email"], CORREO)
            t = c.di(NOMBRE)
            self.assertIn("celular", t["reply"])
            t = c.di(CELULAR)
            self.assertIn("Marca en el mapa", t["reply"], "el correo ya dado se salta")
            inicio_datos = next(i for i, t in enumerate(c.turnos) if t["cliente"] == "Acepto")
            for t in c.turnos[inicio_datos:]:
                self.assertNotIn("barrio", vd.norm(t["reply"]))
            self.sin_pedir_lo_completo(c)
