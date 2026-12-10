# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_conductor_n14.py
# -----------------------------------------------------------------------------
# PRUEBAS UNITARIAS N14 del modo conductor (docs/modo_conductor.md, «N14»):
# políticas sin respaldo (entrada y salida), materiales (las dos
# modalidades), mínimos sin barrio, la visita desde el estado, las ofertas de
# persona (guarda), un texto por motivo de rechazo, la marca {nombre}, el
# «no tengo» del correo o el teléfono y el consentimiento corto.
# Sin red ni modelo: el validador y las funciones del conductor directo.
# Correr: python manage.py test apps.chatbot.test_conductor_n14 --parallel 1
# =============================================================================
import json
from types import SimpleNamespace

from django.test import SimpleTestCase, TestCase

from apps.chatbot.engine import conductor
from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import conductor_datos as cd
from apps.chatbot.engine import conductor_estado as ce
from apps.chatbot.engine import conductor_modos as modos
from apps.chatbot.engine import conductor_persona as cp
from apps.chatbot.engine import conductor_politicas as pol
from apps.chatbot.engine import conductor_validador as vd
from apps.chatbot.engine import meta_intencion
from apps.chatbot.engine.rules import conversation_manager as cmg
from tests.guiones import motor
from tests.guiones.conductor_falso import activo, salida


def _estado(modo: str = modos.EXPLORANDO) -> dict:
    estado = ce.nuevo()
    estado["modo"] = modo
    return estado


def _validar(respuesta, mensaje: str, estado=None, **contexto):
    base = {"datos_empresa": [], "ultima_pregunta": "", "es_queja": False, "nombres": [],
            "pregunta_para": lambda accion, campo: ""}
    base.update(contexto)
    texto = json.dumps(respuesta if isinstance(respuesta, dict) else salida(respuesta), ensure_ascii=False)
    return vd.validar(texto, estado or _estado(), mensaje, base)


# Pregunta del cliente, tema esperado y una respuesta INVENTADA del modelo.
CASOS = (
    ("¿qué materiales me toca comprar?", "materiales", "Nosotros ponemos todos los materiales."),
    ("¿cuánto es el anticipo?", "pagos", "Se paga un anticipo del 50% y el resto al terminar."),
    ("¿tienen garantía?", "garantia", "Sí, te damos garantía de un año."),
    ("¿cuánto se demora la obra?", "plazo_obra", "Eso tarda unos 5 días."),
    ("¿trabajan en zonas rurales?", "cobertura", "Sí, cubrimos zonas rurales sin costo adicional."),
    ("¿me hacen un descuento?", "descuentos", "Claro, te hacemos un descuento del 10%."),
    ("¿necesito licencia de construcción?", "licencias", "No te preocupes, nosotros tramitamos la licencia."),
)


class PoliticasTests(SimpleTestCase):
    def test_tema_de_la_pregunta(self):
        for mensaje, tema, _ in CASOS:
            with self.subTest(mensaje=mensaje):
                self.assertEqual(pol.tema_de(mensaje), tema)
        # La visita y la cotización no son la política de plazos.
        self.assertIsNone(pol.tema_de("¿cuánto demora la visita?"))
        self.assertIsNone(pol.tema_de("quiero pintar la sala"))

    def test_salida_sin_respaldo_se_rechaza(self):
        for mensaje, _, inventada in CASOS:
            with self.subTest(mensaje=mensaje):
                r = _validar(inventada, mensaje)
                self.assertFalse(r.ok, inventada)
                self.assertTrue({vd.DATO_NO_APROBADO, vd.MATERIALES_UNA_MODALIDAD} & set(r.motivos), r.motivos)

    def test_entrada_sin_respaldo_exige_la_frase_segura(self):
        for mensaje, tema, _ in CASOS[1:]:
            with self.subTest(mensaje=mensaje):
                r = _validar("Claro, con gusto te cuento.", mensaje, tema=tema, tema_sin_respaldo=True)
                self.assertIn(vd.POLITICA_SIN_RESPALDO, r.motivos)
                r = _validar(cfg.POLITICA_SEGURA, mensaje, tema=tema, tema_sin_respaldo=True)
                self.assertTrue(r.ok, r.motivos)

    def test_con_respaldo_aprobado_pasa(self):
        textos = pol.respaldo("garantia")
        self.assertTrue(textos, "la entrada aprobada de garantía existe")
        r = _validar(textos[0], "¿tienen garantía?", datos_empresa=textos, tema="garantia")
        self.assertTrue(r.ok, r.motivos)
        # Con respaldo, una cifra que no está en lo aprobado sigue sin pasar.
        r = _validar("Te damos garantía de 7 años.", "¿tienen garantía?", datos_empresa=textos, tema="garantia")
        self.assertIn(vd.DATO_NO_APROBADO, r.motivos)

    def test_la_visita_del_estado_cuenta_como_aprobada(self):
        r = _validar("Tu visita quedó para el lunes 14 de diciembre a las 8 a. m.", "¿para cuándo es la visita?",
                     estado=_estado(modos.ENVIADA),
                     aprobados_estado=["Visita: lunes 14 de diciembre, 8:00 a. m. a 10:00 a. m."])
        self.assertNotIn(vd.DATO_NO_APROBADO, r.motivos)


class MaterialesTests(SimpleTestCase):
    MENSAJE = "¿quién pone los materiales?"

    def test_nos_encargamos_se_rechaza(self):
        for texto in ("Nosotros nos encargamos de los materiales.", "Los materiales los pones tú.",
                      "Solo cobramos la mano de obra; los materiales los compras tú."):
            with self.subTest(texto=texto):
                r = _validar(texto, self.MENSAJE, tema="materiales")
                self.assertFalse(r.ok)
                self.assertIn(vd.MATERIALES_UNA_MODALIDAD, r.motivos)

    def test_las_dos_modalidades_pasan(self):
        r = _validar(cfg.RESPUESTA_MATERIALES, self.MENSAJE, tema="materiales")
        self.assertTrue(r.ok, r.motivos)
        self.assertTrue(pol.ambas_modalidades(vd.norm(cfg.RESPUESTA_MATERIALES)))

    def test_texto_exacto(self):
        self.assertEqual(cfg.RESPUESTA_MATERIALES, (
            "En p8 puedes elegir cómo cotizamos: solo mano de obra, o mano de obra más materiales. Si es solo "
            "mano de obra, el precio no incluye los materiales. En la visita técnica definimos contigo cuál "
            "conviene y queda detallado en la cotización."))
        self.assertEqual(cfg.POLITICA_SEGURA, (
            "Ese punto queda por escrito en la cotización, después de la visita técnica; no quiero darte un "
            "dato que no esté confirmado."))  # N51 (B2)
        self.assertIn("materiales", pol.instruccion("materiales"))
        self.assertIn(cfg.POLITICA_SEGURA, pol.instruccion("pagos") if not pol.respaldo("pagos") else
                      cfg.POLITICA_SEGURA)


class MinimosTests(SimpleTestCase):
    def test_minimos_sin_barrio(self):
        estado = _estado()
        self.assertEqual(vd.faltan_minimos(estado), ["servicio", "medida"])
        s = ce.agregar_servicio(estado, "pintar la sala", ce.DICHO, "pintar la sala")
        self.assertEqual(vd.faltan_minimos(estado), ["medida"])
        s["medida"] = ce.campo({"valor": None, "unidad": None, "pendiente_visita": True}, ce.DICHO, "no se")
        self.assertEqual(vd.faltan_minimos(estado), [])
        self.assertNotIn("ubicacion", cfg.CAMPOS_PREGUNTABLES)

    def test_una_direccion_no_es_barrio(self):
        estado = _estado()
        mensaje = "queda en la calle 5 # 10-20"
        r = _validar(salida("Listo.", "responder", "", [{"campo": "ubicacion", "valor": "calle 5 # 10-20",
                                                          "evidencia": "calle 5 # 10-20"}]), mensaje, estado)
        self.assertIn(vd.DIRECCION_NO_ES_BARRIO, r.motivos + r.descartadas)
        self.assertFalse(any(a.get("campo") == "ubicacion" for a in r.actualizaciones))


class VisitaTests(SimpleTestCase):
    def test_texto_de_la_visita_desde_el_estado(self):
        estado = _estado(modos.ENVIADA)
        estado["solicitud"] = {"visita_fecha": ce.campo("Lunes 14 de diciembre", ce.CONFIRMADO, "flujo")}
        self.assertEqual(conductor._texto_visita(estado), "Tu visita técnica quedó para el lunes 14 de diciembre. "
                                                          "El equipo te contactará para confirmarla.")
        estado["solicitud"] = {"visita_por_coordinar": ce.campo(True, ce.CONFIRMADO, "flujo")}
        self.assertEqual(conductor._texto_visita(estado), cfg.VISITA_POR_COORDINAR)
        estado["solicitud"] = {}
        self.assertEqual(conductor._texto_visita(estado), cfg.VISITA_SIN_SOLICITUD)

    def test_ningun_horario(self):
        self.assertTrue(conductor._SIN_HORARIO.search("no puedo en ninguno de los horarios"))
        self.assertTrue(conductor._SIN_HORARIO.search("ningun horario me sirve"))
        self.assertIn("lunes", cmg.TEXTO_DIAS_VISITA)
        self.assertEqual(cmg.MENSAJE_SIN_HORARIO, "Listo, registré tu solicitud sin fecha de visita. Las visitas "
                                                  "técnicas son los lunes; como ese día no te sirve, el equipo "
                                                  "acuerda otra fecha contigo.")  # N46 (5b)


class OfertaPersonaTests(SimpleTestCase):
    def setUp(self):
        conductor.abrir_turno()
        self.addCleanup(conductor.abrir_turno)

    def _resultado(self):
        return {"reply": "Claro, te ayudo con eso. Si prefieres, una persona del equipo te contacta.",
                "options": [{"label": "Sí, sigamos", "value": "x"}, meta_intencion.boton_persona()]}

    def test_sin_permiso_se_quita(self):
        estado = {"turnos": 3}
        r = conductor._guarda_persona(estado, {}, None, self._resultado())
        self.assertNotIn("persona", r["reply"])
        self.assertEqual([o["label"] for o in r["options"]], ["Sí, sigamos"])
        self.assertNotIn("persona_turno", estado)

    def test_con_permiso_una_vez_por_ventana(self):
        estado = {"turnos": 3}
        conductor._persona_ok.set(True)
        r = conductor._guarda_persona(estado, {}, None, self._resultado())
        self.assertIn(cfg.OFRECE_PERSONA, r["reply"])
        self.assertNotIn("Si prefieres", r["reply"])
        self.assertEqual(estado["persona_turno"], 3)
        # Al turno siguiente (aun con permiso) no se repite.
        estado["turnos"] = 4
        r = conductor._guarda_persona(estado, {}, None, self._resultado())
        self.assertEqual(r["options"], [{"label": "Sí, sigamos", "value": "x"}])
        estado["turnos"] = 3 + cfg.VENTANA_PERSONA
        r = conductor._guarda_persona(estado, {}, None, self._resultado())
        self.assertEqual(len(r["options"]), 2)

    def test_el_texto_viejo_ya_no_existe(self):
        self.assertNotIn("Si prefieres", cfg.OFRECE_PERSONA)


class TextoPorMotivoTests(SimpleTestCase):
    def test_un_texto_por_motivo(self):
        casos = (
            ([vd.MATERIALES_UNA_MODALIDAD], cfg.RESPUESTA_MATERIALES, False),
            ([vd.POLITICA_SIN_RESPALDO], cfg.POLITICA_SEGURA, False),
            ([vd.DATO_NO_APROBADO], cfg.DATO_SIN_CONFIRMAR, False),
            ([vd.PREGUNTA_REPETIDA], cfg.YA_ANOTADO, False),
            (["modelo_timeout"], cfg.RED_MODELO_CAIDO, True),
            ([vd.JSON_INVALIDO] if hasattr(vd, "JSON_INVALIDO") else ["otro"], cfg.RED_SEGURIDAD, True),
        )
        for motivos, texto, fallo in casos:
            with self.subTest(motivos=motivos):
                self.assertEqual(conductor.texto_por_motivo(motivos), (texto, fallo))
        # «No te entendí» solo cuando falló la comprensión.
        for motivos, texto, fallo in casos:
            if not fallo:
                self.assertNotIn("no te entendí", texto.lower())
        self.assertEqual(conductor.texto_por_motivo([], "materiales"), (cfg.RESPUESTA_MATERIALES, False))


class NombreTests(SimpleTestCase):
    def test_marca_nombre(self):
        sesion = SimpleNamespace(datos={"nombre": "ana prueba", "autorizacion_datos_fecha": "2026-12-05"})
        estado = {"turnos": 1}
        self.assertEqual(conductor.con_nombre(sesion, estado, "Claro, {nombre}, te ayudo."), "Claro, Ana, te ayudo.")
        estado["turnos"] = 2
        self.assertEqual(conductor.con_nombre(sesion, estado, "Claro, {nombre}, te ayudo."), "Claro, te ayudo.")
        self.assertEqual(conductor.con_nombre(sesion, estado, "¡Listo {nombre}!"), "¡Listo!")
        estado["turnos"] = 1 + cfg.USO_NOMBRE
        self.assertEqual(conductor.con_nombre(sesion, estado, "{nombre}, ya quedó."), "Ana, ya quedó.")
        # Sin la autorización no se usa el nombre.
        sin = SimpleNamespace(datos={"nombre": "Ana"})
        self.assertEqual(conductor.con_nombre(sin, {"turnos": 9}, "Gracias, {nombre}."), "Gracias.")

    def test_el_modelo_solo_ve_la_marca(self):
        estado = _estado()
        estado["puede_usar_nombre"] = True
        estado["general"]["nombre"] = ce.campo("Ana", ce.DICHO, "Ana")
        carga = json.dumps(ce.para_modelo(estado), ensure_ascii=False)
        self.assertNotIn("Ana", carga)


class SinDatoTests(SimpleTestCase):
    def test_no_tengo(self):
        for texto in ("no tengo correo", "no tengo", "no uso correo", "sin celular"):
            with self.subTest(texto=texto):
                self.assertTrue(cp.no_tiene(texto))
        self.assertFalse(cp.no_tiene("ana.prueba@ejemplo.com"))


class ConsentimientoTests(SimpleTestCase):
    def test_texto_corto_exacto(self):
        self.assertEqual(cmg.TEXTO_AUTORIZACION.format(url="/politica-privacidad/"), (
            "Para registrar tu solicitud te pediré datos personales (nombre, celular, correo y la ubicación de la "
            "obra) para contactarte, agendar tu visita técnica y preparar tu cotización. También usamos "
            "inteligencia artificial en esta conversación. Los detalles de cómo tratamos tus datos, el uso del "
            "mapa y de servicios externos están en nuestra [Política de privacidad](/politica-privacidad/) (Ley "
            "1581 de 2012). ¿Autorizas el tratamiento de tus datos personales para estos fines?"))
        self.assertIn("inteligencia artificial", cmg.TEXTO_AUTORIZACION_PERSONA)
        self.assertIn("Ley 1581 de 2012", cmg.TEXTO_AUTORIZACION_PERSONA)


# ---------------------------------------------------------------------------
# N14b: la FAQ «tipos_cotizacion» y las preguntas por materiales
# ---------------------------------------------------------------------------
PREGUNTAS_MATERIALES = ("¿qué incluye la cotización?", "¿ustedes ponen los materiales?",
                        "¿qué materiales me toca comprar?")
# Respuestas DEFECTUOSAS del modelo simulado: una sola modalidad.
UNA_MODALIDAD = salida("La cotización incluye los materiales y la mano de obra; nosotros nos encargamos de todo.")


def _una_sola_modalidad(texto: str) -> bool:
    n = vd.norm(texto)
    afirma = any(tema in ("materiales", "tramites") for tema, _ in pol.afirmaciones(n))
    return (afirma and not pol.ambas_modalidades(n)) or "suministramos todo" in n


class MaterialesEnAmbosModosTests(TestCase):
    def test_la_faq_da_las_dos_modalidades(self):
        from apps.chatbot.engine.rules import knowledge_base
        faq = next(f for f in knowledge_base.FAQ_BASE if f["id"] == "tipos_cotizacion")
        self.assertTrue(pol.ambas_modalidades(vd.norm(faq["respuesta"])))
        self.assertNotIn("suministramos", faq["respuesta"])
        self.assertIn("visita técnica", faq["respuesta"])

    def test_modo_reglas(self):
        for pregunta in PREGUNTAS_MATERIALES:
            with self.subTest(pregunta=pregunta), motor.entorno("ninguno") as modelo:
                t = motor.Cliente(self, modelo).di(pregunta)
                self.assertFalse(_una_sola_modalidad(t["reply"]), t["reply"])

    def test_modo_conductor(self):
        cd.reiniciar()
        self.addCleanup(cd.reiniciar)
        for pregunta in PREGUNTAS_MATERIALES:
            with self.subTest(pregunta=pregunta), motor.entorno("ninguno") as modelo, \
                    activo({pregunta: UNA_MODALIDAD}) as falso:
                t = motor.Cliente(self, modelo).di(pregunta)
                self.assertGreaterEqual(falso.llamadas, 1, "la pregunta va al modelo")
                self.assertFalse(_una_sola_modalidad(t["reply"]), t["reply"])
                self.assertNotIn("nos encargamos", t["reply"])
