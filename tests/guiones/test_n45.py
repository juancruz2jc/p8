# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n45.py
# -----------------------------------------------------------------------------
# N45 (sin red, modelo simulado): memoria y respuestas del piloto interno,
# segunda parte. Una clase por punto, con las frases reales del piloto,
# variantes y casos que NO deben activar el cambio:
# - 1 TrabajoConocidoTests: el trabajo dicho sin verbo, el motivo
#   «pregunta_trabajo_ya_conocido», la guarda final y «sí» tras «¿Seguimos…?».
# - 2 MedidasTests / 3 PocoCreibleTests: medidas_cliente.py y las reglas de
#   conductor_memoria.py (cantidad, lineales, reclamos, «no entiendo»).
# - 4 RespaldosTests: textos de respaldo según la situación; sin «Sigo aquí
#   contigo.»; ningún respaldo afirma algo que el estado no respalda.
# - 5 ExplicaPasoTests, 6 UnContactoTests, 7 PresupuestoPlazoTests,
#   8 ServicioCorrectoTests, 9 ProyectoGrandeTests, 10 VolverAlProyectoTests,
#   11 ConfianzaTests, 12 ViaticosTests, 13 TextosMenoresTests.
# - LocalLentoTests: las reglas nuevas responden sin el modelo.
# Probar: python manage.py test tests.guiones.test_n45 --parallel 1
# =============================================================================
import inspect
import json
import re

from django.test import SimpleTestCase

from apps.chatbot.engine import conductor, conductor_memoria as cm, conductor_validador as vd
from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import conductor_estado as ce
from apps.chatbot.engine import costo_visita, estimado_referencial, guarda_final
from apps.chatbot.engine import medidas_cliente as mc
from apps.chatbot.engine import servicios_reglas as sr
from apps.chatbot.engine.rules import conversation_manager as cmg
from tests.guiones import motor
from tests.guiones.caminos import motor_caminos as mcam
from tests.guiones.conductor_falso import salida
from tests.guiones.test_n30 import _Conversacion
from tests.guiones.test_sin_eco import eco

ACEPTO_DATOS = ["quiero cambiar el techo", "3 por 3", "si"]
HASTA_CELULAR = ACEPTO_DATOS + ["Acepto", "Juan Pérez"]
PIN_PIENDAMO = "ubicacion:2.6423,-76.5286"


def _contexto(**extra) -> dict:
    return {"datos_empresa": [], "ultima_pregunta": "", "es_queja": False, "nombres": [],
            "pregunta_para": lambda accion, campo: "", **extra}


def _validar(texto: str, mensaje: str, estado=None, **ctx):
    return vd.validar(json.dumps(salida(texto), ensure_ascii=False), estado or ce.nuevo(), mensaje,
                      _contexto(**ctx))


def _con_servicio() -> dict:
    estado = ce.nuevo()
    ce.agregar_servicio(estado, "Pintura interior", ce.DICHO, "pintar la sala")
    return estado


def _servicios(conv) -> list:
    return conv.estado().get("servicios") or []


def _ultimo(conv) -> str:
    return conv.turnos[-1]["reply"]


# ---------------------------------------------------------------------------
# 1. No volver a pedir el trabajo
# ---------------------------------------------------------------------------
NOMINALES = ("enchape para la cocina", "enchapar la cocina", "quiero enchape en el baño", "cerámica para el piso",
             "pintura para la fachada")


class TrabajoConocidoTests(_Conversacion):
    def test_pide_trabajo_sin_verbo(self):
        for frase in NOMINALES:
            with self.subTest(frase=frase):
                self.assertTrue(sr.pide_trabajo(frase))
        for frase in ("el piso es de madera", "la cocina es pequeña", "para la cocina"):
            with self.subTest(frase=frase):
                self.assertFalse(sr.pide_trabajo(frase))

    def test_conversacion_anota_y_no_vuelve_a_pedir(self):
        for frase in NOMINALES:
            with self.subTest(frase=frase):
                conv = self.charla([frase], {frase: salida("¿Qué trabajo tienes en mente?")})
                self.assertTrue(_servicios(conv))
                self.assertEqual(vd.pregunta_de_trabajo(_ultimo(conv)), "", _ultimo(conv))

    def test_no_activa_sin_trabajo(self):
        conv = self.charla(["el piso es de madera"])
        self.assertFalse(_servicios(conv))

    def test_mensaje_con_trabajo_y_pregunta(self):
        frase = "Quiero remodelar mi baño, tengo un presupuesto de 1 millón de pesos, me alcanza?"
        conv = self.charla([frase])
        self.assertTrue(_servicios(conv))
        self.assertIn(cm.PRESUPUESTO_ANOTADO, _ultimo(conv))
        self.assertEqual(vd.pregunta_de_trabajo(_ultimo(conv)), "")

    def test_validador(self):
        for texto in ("¿Qué trabajo tienes en mente?", "Perfecto. ¿Qué trabajo quieres hacer?",
                      "¿Qué tipo de proyecto tienes?", "Cuéntame qué trabajo necesitas."):
            with self.subTest(texto=texto):
                self.assertIn(vd.PREGUNTA_TRABAJO_YA_CONOCIDO, _validar(texto, "hola", _con_servicio()).motivos)
                self.assertNotIn(vd.PREGUNTA_TRABAJO_YA_CONOCIDO, _validar(texto, "hola").motivos)
        self.assertNotIn(vd.PREGUNTA_TRABAJO_YA_CONOCIDO,
                         _validar("¿Más o menos cuánto mide?", "hola", _con_servicio()).motivos)

    def test_guarda_final_quita_la_pregunta(self):
        modelo = {"quiero pintar la sala": salida("Claro. ¿Qué trabajo tienes en mente?"),
                  "gracias": salida("Con gusto. Si tienes un trabajo en mente, cuéntamelo con tus palabras.")}
        conv = self.charla(["quiero pintar la sala", "gracias"], modelo)
        for turno in conv.turnos:
            self.assertEqual(vd.pregunta_de_trabajo(turno["reply"]), "", turno["reply"])

    def test_si_tras_seguimos_avanza(self):
        for si in ("si", "sí", "dale", "Sí, claro"):
            with self.subTest(si=si):
                conv = self.charla(["quiero cambiar el techo", "3 por 3", si])
                self.assertIn("Autorizas", _ultimo(conv))

    def test_si_con_pregunta_no_avanza(self):
        conv = self.charla(["quiero cambiar el techo", "3 por 3", "sí pero cuánto cuesta"])
        self.assertNotIn("Autorizas", _ultimo(conv))


# ---------------------------------------------------------------------------
# 2. Medidas y cantidades que el cliente ya dio
# ---------------------------------------------------------------------------
class MedidasTests(_Conversacion):
    def test_lecturas(self):
        casos = {
            "Por ahí 1 metro de alto por 1 y medio de largo": 1.5,
            "mide unos 6 metros de ancho por 3 de alto}": 18.0,
            "Mide unos 10x20": 200.0,
            "creo que mide por ahi unos 3 metros por 3": 9.0,
            "unos 1,5 x 2": 3.0,
            "30 m2": 30.0,
        }
        for frase, m2 in casos.items():
            with self.subTest(frase=frase):
                self.assertAlmostEqual(mc.leer(frase).m2, m2)
        lectura = mc.leer("Unas 4 de unos 2 metros de alto y unos 6 de ancho")
        self.assertEqual((lectura.cantidad, lectura.m2), (4, 12.0))
        self.assertEqual(mc.cantidad_suelta("4, ya te lo había dicho"), 4)
        self.assertIsNone(mc.leer("quiero pintar la sala"))

    def test_ventanas_cantidad_y_area_por_unidad(self):
        conv = self.charla(["Quiero poner unas ventanas en mi casa", "4"])
        self.assertIn("¿Cuántas ventanas son?", conv.turnos[0]["reply"])
        self.assertEqual(_servicios(conv)[0]["cantidad"]["valor"], 4)

    def test_cantidad_en_el_pedido(self):
        conv = self.charla(["Quiero cambiar 3 puertas"])
        self.assertEqual(_servicios(conv)[0]["cantidad"]["valor"], 3)
        self.assertNotIn("¿Cuántas puertas", _ultimo(conv))

    def test_lineal_largo_y_alto(self):
        conv = self.charla(["Hola por cuanto me sale pintar una reja", "mide unos 6 metros de ancho por 3 de alto}"])
        servicio = _servicios(conv)[0]
        self.assertEqual(servicio["medida"]["valor"], {"valor": 6.0, "unidad": "ml"})
        self.assertEqual(servicio["dimension"], {"alto": 3.0})
        self.assertIn("6 m de largo", _ultimo(conv))
        for turno in conv.turnos:
            self.assertNotIn("metros lineales", turno["reply"].lower())

    def test_por_unidad_pregunta_cantidad(self):
        conv = self.charla(["Hola quiero saber cuanto cuesta reparar un sanitario"])
        self.assertIn("¿Cuántos sanitarios son?", _ultimo(conv))
        self.assertNotIn("cuánto mide", _ultimo(conv))

    def test_reclamo_devuelve_lo_anotado(self):
        conv = self.charla(["Quiero poner unas ventanas en mi casa", "4", "Ya te dije las medidas"])
        self.assertIn("Tengo anotado: 4 ventanas", _ultimo(conv))

    def test_no_entiende_no_borra(self):
        conv = self.charla(["quiero cambiar el techo", "3 por 3", "no sé qué es eso"])
        self.assertEqual(_servicios(conv)[0]["medida"]["valor"]["valor"], 9.0)
        conv = self.charla(["Quiero remodelar mi baño", "No sé qué es eso"])
        self.assertIn("ancho por el largo", _ultimo(conv))

    def test_validador_metros_lineales(self):
        self.assertIn(vd.PIDE_METROS_LINEALES, _validar("¿Cuántos metros lineales son?", "reja").motivos)
        self.assertNotIn(vd.PIDE_METROS_LINEALES, _validar("¿Cuántos metros de largo son?", "reja").motivos)


# ---------------------------------------------------------------------------
# 3. Medidas poco creíbles
# ---------------------------------------------------------------------------
class PocoCreibleTests(_Conversacion):
    def test_tabla(self):
        self.assertTrue(mc.poco_creible(200, "bano"))
        self.assertFalse(mc.poco_creible(6, "bano"))
        self.assertTrue(mc.poco_creible(12, "ventana"))
        self.assertFalse(mc.poco_creible(120, "fachada"))
        self.assertEqual(mc.UMBRALES["bano"], 40)
        self.assertEqual(mc.UMBRALES["cocina"], 60)
        self.assertEqual(mc.UMBRALES["ventana"], 8)

    def test_confirma_una_vez_y_si_conserva(self):
        conv = self.charla(["Quiero remodelar mi baño", "Mide unos 10x20", "si"])
        self.assertIn("bastante grande", conv.turnos[1]["reply"])
        self.assertIn("quedan anotados unos 200 m²", _ultimo(conv))
        self.assertEqual(_servicios(conv)[0]["medida"]["valor"]["valor"], 200.0)

    def test_otra_medida_reemplaza(self):
        conv = self.charla(["Quiero remodelar mi baño", "Mide unos 10x20", "perdón, son 2 por 3"])
        self.assertEqual(_servicios(conv)[0]["medida"]["valor"]["valor"], 6.0)

    def test_no_se_queda_por_medir(self):
        conv = self.charla(["Quiero remodelar mi baño", "Mide unos 10x20", "no sé"])
        self.assertTrue(_servicios(conv)[0]["medida"]["valor"].get("pendiente_visita"))
        self.assertTrue(any("10 × 20" in n for n in conv.estado().get("notas_solicitud") or []))

    def test_medida_normal_no_pregunta(self):
        conv = self.charla(["Quiero remodelar mi baño", "son 2 por 3"])
        self.assertNotIn("bastante grande", _ultimo(conv))


# ---------------------------------------------------------------------------
# 4. Respuestas de respaldo
# ---------------------------------------------------------------------------
class RespaldosTests(_Conversacion):
    def test_texto_segun_la_situacion(self):
        estado = self.charla(["quiero pintar la sala"]).estado()
        self.assertEqual(cm.texto_de_respaldo(estado, "pintar la sala"), cfg.YA_ANOTADO_CORTO)
        self.assertEqual(cm.texto_de_respaldo(estado, "¿trabajan los domingos?"), cfg.LO_CONFIRMA_EL_EQUIPO)
        self.assertEqual(cm.texto_de_respaldo(estado, "asdf qwer"), cfg.NO_TE_ENTENDI)
        self.assertNotEqual(cm.texto_de_respaldo(ce.nuevo(), "pintar la sala"), cfg.YA_ANOTADO_CORTO)

    def test_ningun_respaldo_afirma_sin_respaldo(self):
        """4d: cada texto de respaldo del conductor; con la ficha vacía,
        ninguno dice que algo quedó anotado o registrado."""
        afirma = re.compile(r"anotad|registr|guard|qued[oó]", re.I)
        for motivo, texto, _fallo in conductor._TEXTO_MOTIVO:
            if texto in (conductor.POR_REGLAS, conductor.POR_REGLAS_PROCESO):
                continue  # responden las reglas (la pregunta siguiente)
            with self.subTest(motivo=motivo):
                if texto == cfg.YA_ANOTADO:
                    # Pasa por _tras_pregunta_repetida -> texto_de_respaldo.
                    for frase in ("hola", "¿cuánto cuesta?", "asdf"):
                        self.assertFalse(afirma.search(cm.texto_de_respaldo(ce.nuevo(), frase)))
                else:
                    self.assertFalse(afirma.search(texto), texto)
        for texto in (cfg.RED_SEGURIDAD, cfg.RED_MODELO_CAIDO, cfg.NO_TE_ENTENDI, cfg.LO_CONFIRMA_EL_EQUIPO):
            self.assertFalse(afirma.search(texto), texto)

    def test_sin_sigo_aqui_contigo(self):
        conv = self.charla(["Quiero remodelar mi baño", "asdf", "asdf", "asdf"])
        for turno in conv.turnos:
            self.assertNotIn("Sigo aquí contigo", turno["reply"])

    def test_ejemplo_solo_con_ejemplo(self):
        fuente = inspect.getsource(__import__("apps.chatbot.engine.ayuda_turno", fromlist=["x"]).responder_meta)
        self.assertIn('and (ejemplo or "").strip()', fuente)


# ---------------------------------------------------------------------------
# 5. Explicar el paso
# ---------------------------------------------------------------------------
class ExplicaPasoTests(_Conversacion):
    def test_consentimiento(self):
        for frase in ("cómo así", "qué es eso", "no entiendo", "explíqueme"):
            with self.subTest(frase=frase):
                conv = self.charla(ACEPTO_DATOS + [frase])
                self.assertIn(cm.EXPLICA_PASO["consentimiento"], _ultimo(conv))
                self.assertIn("Acepto", conv.turnos[-1].get("botones") or [])

    def test_acepta_escrito(self):
        for frase in ("ah bueno sí", "sí, acepto", "sí autorizo", "listo, sí", "Acepto"):
            with self.subTest(frase=frase):
                self.assertTrue(cmg.acepta_escrito(frase))
                conv = self.charla(ACEPTO_DATOS + [frase])
                self.assertIn("nombre completo", _ultimo(conv))
        for frase in ("no acepto", "sí pero primero una pregunta", "no sé", "cómo así"):
            with self.subTest(frase=frase):
                self.assertFalse(cmg.acepta_escrito(frase))

    def test_celular_y_mapa(self):
        conv = self.charla(HASTA_CELULAR + ["explíqueme"])
        self.assertIn(cm.EXPLICA_PASO["telefono"], _ultimo(conv))
        self.assertIn("celular", _ultimo(conv).split(".")[-1].lower() + _ultimo(conv).lower())
        conv = self.charla(HASTA_CELULAR + [mcam.CELULAR, mcam.CORREO, "qué es eso"])
        self.assertIn(cm.EXPLICA_PASO["ubicacion"], _ultimo(conv))
        self.assertEqual(_ultimo(conv).count("Marca"), 1, _ultimo(conv))

    def test_no_activa_con_el_dato(self):
        conv = self.charla(ACEPTO_DATOS + ["Acepto", "Juan Pérez"])
        self.assertIn("celular", _ultimo(conv))
        self.assertIsNone(cm.explicar_paso(None, {}, {}, "nombre", "Juan Pérez"))
        self.assertIsNone(cm.explicar_paso(None, {}, {}, "telefono", "3001234567"))


# ---------------------------------------------------------------------------
# 6. Siempre un medio de contacto (de punta a punta)
# ---------------------------------------------------------------------------
class UnContactoTests(_Conversacion):
    def test_sin_celular_ni_correo(self):
        conv = self.charla(HASTA_CELULAR + ["no tengo celular", "no tengo correo", "tampoco"])
        for turno in conv.turnos[-2:]:
            # N46 (8): la segunda vez, «Como te decía, sin un teléfono…» (no idéntica).
            self.assertIn(cfg.PERSONA_PIDE_UNO[1:], turno["reply"])
            self.assertIn(cfg.ETIQUETA_REINTENTAR_CELULAR, str(turno.get("botones")))
            self.assertIn(cfg.ETIQUETA_HABLAR_PERSONA, str(turno.get("botones")))
            self.assertNotIn("Confirmar mis datos", str(turno.get("botones")))
        self.assertFalse(conv.enviada())

    def test_reintentar_celular_y_enviar(self):
        conv = self.charla(HASTA_CELULAR + ["no tengo celular", "no tengo correo", cfg.SENT_REINTENTAR_CELULAR,
                                            mcam.CELULAR, "no tengo correo", mcam.PIN, "Sí, es correcto",
                                            "Urbana", "no", "Confirmar mis datos"])
        self.assertIn("celular", conv.turnos[-8]["reply"].lower())
        self.assertTrue(conv.enviada() or "horario" in _ultimo(conv).lower() or "visita" in _ultimo(conv).lower())
        self.assertIn(mcam.CELULAR, conv.sesion().datos.get("celular") or "")

    def test_persona(self):
        conv = self.charla(HASTA_CELULAR + ["no tengo celular", "no tengo correo", "__capa_persona__"])
        self.assertIn("celular", _ultimo(conv))
        self.assertFalse(conv.enviada())

    def test_guarda_del_resumen(self):
        class S:
            datos = {"celular": "123", "email": "no-es-correo"}
        self.assertFalse(cmg.ConversationManager._tiene_contacto(S()))
        S.datos = {"email": "ana@ejemplo.com"}
        self.assertTrue(cmg.ConversationManager._tiene_contacto(S()))


# ---------------------------------------------------------------------------
# 7. Presupuesto y plazo a observaciones
# ---------------------------------------------------------------------------
class PresupuestoPlazoTests(_Conversacion):
    def test_presupuesto(self):
        conv = self.charla(["Quiero remodelar mi baño, tengo un presupuesto de 1 millón de pesos, me alcanza?"])
        self.assertIn("El cliente mencionó un presupuesto de $1.000.000", conv.estado().get("notas_solicitud"))
        self.assertNotIn("alcanza", _ultimo(conv).lower())
        for frase in ("tengo como 2 millones", "mi presupuesto es de $500.000"):
            with self.subTest(frase=frase):
                conv = self.charla(["quiero pintar la sala", frase])
                self.assertIn(cm.PRESUPUESTO_ANOTADO, _ultimo(conv))

    def test_plazo(self):
        conv = self.charla(["cuanto se demorarian y cuanto me va a costar enchapar una cocina",
                            "lo necesito para diciembre"])
        self.assertIn("la define el equipo en la visita técnica", conv.turnos[0]["reply"])
        self.assertFalse(re.search(r"\d+\s*d[ií]as", conv.turnos[0]["reply"]))
        self.assertIn("El cliente lo necesita para diciembre", conv.estado().get("notas_solicitud"))

    def test_no_activa(self):
        conv = self.charla(["quiero pintar la sala", "tengo 2 baños también"])
        self.assertFalse(any("presupuesto" in n for n in conv.estado().get("notas_solicitud") or []))


# ---------------------------------------------------------------------------
# 8. Entender bien el servicio
# ---------------------------------------------------------------------------
class ServicioCorrectoTests(_Conversacion):
    def test_reparar_sanitario(self):
        conv = self.charla(["Hola quiero saber cuanto cuesta reparar un sanitario"])
        self.assertTrue(any("reparar" in n for n in conv.estado().get("notas_solicitud") or []))

    def test_pintar_estructura_metalica(self):
        # N46 (7): un solo servicio adicional para todas las variantes.
        nombre_n46 = "Pintura de rejas, portones y estructuras metálicas"
        casos = {"pintar una reja": nombre_n46, "quiero pintar el portón": nombre_n46,
                 "necesito pintar la baranda": nombre_n46}
        for frase, nombre in casos.items():
            with self.subTest(frase=frase):
                self.assertEqual(cm.pintura_de_metal(frase), nombre)
                conv = self.charla([frase])
                tipos = [s["tipo"]["valor"] for s in _servicios(conv)]
                self.assertIn(nombre, tipos)

    def test_no_activa(self):
        self.assertIsNone(cm.pintura_de_metal("quiero una reja nueva"))
        self.assertIsNone(cm.pintura_de_metal("pintar la sala"))


# ---------------------------------------------------------------------------
# 9. Proyectos grandes o institucionales
# ---------------------------------------------------------------------------
class ProyectoGrandeTests(_Conversacion):
    def test_aeropuerto(self):
        frase = ("Quiero hacer una obra en un aeropuerto, ya tengo el contrato pero estoy buscando una empresa que "
                 "contratar para que yo sea el mediador")
        conv = self.charla([frase, "Es la construcción de una torre de control nueva"])
        self.assertIn("lo revisa directamente el dueño de p8", conv.turnos[0]["reply"])
        for turno in conv.turnos:
            self.assertNotIn("mide", turno["reply"])
            self.assertIn("Seguir con mis datos", str(turno.get("botones")))

    def test_variantes(self):
        for frase in ("es para una licitación pública", "es una obra en el batallón", "un edificio de 6 pisos",
                      "remodelación de un hospital"):
            with self.subTest(frase=frase):
                conv = self.charla([frase])
                self.assertIn("dueño de p8", _ultimo(conv))

    def test_no_activa(self):
        for frase in ("quiero pintar mi casa de 2 pisos", "quiero remodelar mi baño"):
            with self.subTest(frase=frase):
                conv = self.charla([frase])
                self.assertNotIn("dueño de p8", _ultimo(conv))


# ---------------------------------------------------------------------------
# 10. Volver al proyecto desde el contacto con una persona
# ---------------------------------------------------------------------------
class VolverAlProyectoTests(_Conversacion):
    def test_frases(self):
        for frase in ("me equivoqué", "por error", "quiero seguir con la cotización", "no quería hablar con una persona",
                      "volver"):
            with self.subTest(frase=frase):
                conv = self.charla(["quiero cambiar el techo", "3 por 3", "quiero hablar con una persona", frase])
                self.assertIn(cm.VUELVE_AL_PROYECTO, _ultimo(conv))
                self.assertEqual(_servicios(conv)[0]["medida"]["valor"]["valor"], 9.0)

    def test_trabajo_nuevo(self):
        conv = self.charla(["quiero cambiar el techo", "3 por 3", "quiero hablar con una persona",
                            "también quiero pintar la sala de 4 por 5"])
        self.assertEqual(len(_servicios(conv)), 2)

    def test_no_activa(self):
        from apps.chatbot.engine import contacto_persona
        for frase in ("Juan Pérez", "3001234567", "que me llamen"):
            self.assertFalse(contacto_persona.vuelve_al_proyecto(frase))


# ---------------------------------------------------------------------------
# 11. Confianza y experiencia
# ---------------------------------------------------------------------------
class ConfianzaTests(_Conversacion):
    def test_enlaces_y_textos_aprobados(self):
        conv = self.charla(["Cuantas obras han realizado ustedes?", "Han trabajado en Bogotá?",
                            "quisiera saber si son confiables"])
        # N46 (4): decisión del dueño del 8-dic: Bogotá y los ejemplos del 03
        # sí se dicen; respuestas cortas; el bloque completo una sola vez; el
        # botón «Ver nuestros proyectos» en cada respuesta; nunca cifras.
        for turno in conv.turnos:
            self.assertIn("Ver nuestros proyectos", turno["botones"] or [])
            self.assertFalse(re.search(r"\b\d+\s*(?:obras|proyectos|años)\b", turno["reply"]), turno["reply"])
        self.assertIn("/proyectos/", conv.turnos[0]["reply"])
        self.assertIn("Sí, hemos trabajado en Bogotá: pintura en la Cárcel de Mujeres", conv.turnos[1]["reply"])
        bloque = "Hemos trabajado en conjuntos como La Estación"
        self.assertEqual(sum(bloque in t["reply"] for t in conv.turnos), 1)
        self.assertIn("gratuita", conv.turnos[2]["reply"])
        from apps.chatbot.engine import conductor_memoria
        self.assertEqual(conductor_memoria.boton_proyectos()["href"], "/proyectos/#projects-grid")


# ---------------------------------------------------------------------------
# 12. Viáticos
# ---------------------------------------------------------------------------
class ViaticosTests(_Conversacion):
    def test_regla(self):
        for codigo in ("19001", "19743", "19548", "19807", "19256"):
            with self.subTest(codigo=codigo):
                self.assertFalse(cmg._requiere_aviso_viaticos(codigo, "urbana"))
                self.assertTrue(cmg._requiere_aviso_viaticos(codigo, "rural"))
        self.assertTrue(cmg._requiere_aviso_viaticos("76001", "urbana"))
        self.assertTrue(cmg._requiere_aviso_viaticos("19001", None))

    def test_una_sola_lista(self):
        self.assertIn("costo_visita.sin_viaticos", inspect.getsource(cmg._requiere_aviso_viaticos))
        self.assertIn("Piendamó - Tunía la visita técnica es gratis", costo_visita.texto("Piendamó - Tunía"))
        self.assertIn("no hay una tarifa fija", costo_visita.texto("Cali"))

    def test_conversacion(self):
        base = ACEPTO_DATOS + ["Acepto", "Juan Pérez", mcam.CELULAR, mcam.CORREO, PIN_PIENDAMO, "Sí, es correcto"]
        urbana = self.charla(base + ["Urbana"])
        self.assertNotIn("viáticos de la visita", _ultimo(urbana))  # N49 (4): el aviso en una frase
        rural = self.charla(base + ["Rural"])
        self.assertIn("Como la obra queda en zona rural", _ultimo(rural))


# ---------------------------------------------------------------------------
# 13. Textos menores
# ---------------------------------------------------------------------------
class TextosMenoresTests(SimpleTestCase):
    def test_doble_punto(self):
        self.assertEqual(guarda_final.sin_doble_punto("el lunes a las 12:00 m.. Gracias"),
                         "el lunes a las 12:00 m. Gracias")
        self.assertEqual(guarda_final.sin_doble_punto("6:00 p. m.."), "6:00 p. m.")
        self.assertEqual(guarda_final.sin_doble_punto("Espera..."), "Espera...")

    def test_sin_articulo_ante_infinitivo(self):
        self.assertEqual(estimado_referencial._nombre_con_articulo("Cambiar techo"), "cambiar techo")
        self.assertEqual(estimado_referencial._nombre_con_articulo("Pintura exterior"), "la pintura exterior")

    def test_sin_pronto_y_nota_condicional(self):
        fuente = inspect.getsource(cmg)
        self.assertNotIn("contactará pronto", fuente)
        for m in re.finditer(r"\n(.*)\n.*_Precio de referencia; se confirma", fuente):
            self.assertIn("if ", m.group(1))


# ---------------------------------------------------------------------------
# Sin el modelo (local lento): las reglas nuevas responden solas y sin eco
# ---------------------------------------------------------------------------
class LocalLentoTests(_Conversacion):
    FRASES = ("Quiero remodelar mi baño, tengo un presupuesto de 1 millón de pesos, me alcanza?",
              "Cuantas obras han realizado ustedes?", "Quiero hacer una obra en un aeropuerto")

    def test_sin_modelo_y_sin_eco(self):
        for frase in self.FRASES:
            with self.subTest(frase=frase), motor.entorno("local_lento") as modelo:
                cliente = motor.Cliente(self, modelo)
                turno = cliente.di(frase)
                self.assertFalse(eco(frase, turno["reply"]), turno["reply"])
        # En el modo conductor (modelo simulado), las reglas responden sin llamarlo.
        for frase in self.FRASES:
            with self.subTest(conductor=frase):
                conv = self.charla([frase])
                self.assertEqual(conv.turnos[-1]["conductor"], 0, conv.turnos[-1]["reply"])
                self.assertFalse(eco(frase, conv.turnos[-1]["reply"]), conv.turnos[-1]["reply"])
