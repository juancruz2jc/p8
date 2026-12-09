# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n48.py
# -----------------------------------------------------------------------------
# Pruebas N48 (comprensión y alcance, según el piloto del 8-dic). Sin red ni
# modelo real (el modelo falso de conductor_falso cuando hace falta).
# 1. Fuera de alcance: 30 objetos que no son obra y 30 frases de obra
#    parecidas, sin cruces; nunca cantidad ni medida de un objeto; «instalar la
#    lavadora» es el punto hidráulico. Léxico: lavadora≠lavamanos,
#    zapatos≠zapatas, «estudio de suelos»≠piso; _nombrados_en por palabra
#    entera o pares verbo–sustantivo.
# 2. Cobertura en cualquier paso (exploración y toma de datos), con la pregunta
#    del paso; nunca «te respondo esa duda apenas confirmemos tus datos» si hay
#    respuesta aprobada.
# 3. Dónde está la empresa (sede en Popayán + WhatsApp, nunca visitas a la
#    oficina); «agendar una visita» fuera del paso: al final de la solicitud;
#    el validador rechaza las ofertas de visita y de envíos del modelo.
# 4. «Solo eso?», «no quiero seguir entonces» (con el estimado), «qué trae ese
#    servicio» y el comodín repetido (la segunda vez, una persona).
# 5. Materiales que necesita un trabajo (no la modalidad).
# 6. Datos: «no quiero darlo» en el celular, referencias negativas, otro
#    servicio en los datos o el resumen, estudio de suelos.
# 7. Batería 20261208_175236: c54, c29/c72, c157 y «sería».
# Correr: python manage.py test tests.guiones.test_n48 --parallel 1
# =============================================================================
import json
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from apps.chatbot.engine import conductor
from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import conductor_validador as vd
from apps.chatbot.engine import lexico
from apps.chatbot.engine import preguntas_reglas as pr
from apps.chatbot.engine.rules import regex_validators as rv
from tests.guiones.caminos.motor_caminos import CELULAR, CORREO, NOMBRE, PIN
from tests.guiones.conductor_falso import salida
from tests.guiones.test_n30 import _Conversacion

SALA = "quiero pintar la sala, son 40 m2"
HASTA_CELULAR = [SALA, "Sí, sigamos", "Acepto", NOMBRE]
HASTA_REFERENCIA = HASTA_CELULAR + [CELULAR, CORREO, PIN, "Sí, es correcto", "Urbana"]
APLAZA = "apenas confirmemos tus datos"

FUERA = ["cuanto vale una silla", "venden zapatos?", "cuanto cuesta una lavadora", "pintar zapatos",
         "arreglan neveras?", "tienen televisores?", "cuanto cuesta un sofá", "me venden un colchón",
         "precio de una estufa", "reparan computadores?", "hacen pizzas?", "cuanto vale una moto", "venden ropa?",
         "arreglan celulares?", "tienen sillas gamer", "quiero comprar una cama", "necesito una impresora",
         "cuanto cuesta un carro", "venden bicicletas?", "arreglan licuadoras?", "tienen microondas?",
         "precio de un portatil", "cuanto vale un escritorio", "me arreglan la secadora?", "venden tenis?",
         "lavan alfombras?", "tapizan sillas?", "venden cortinas?", "hacen tortas?", "cuanto cuesta un perfume"]
OBRA = ["quiero instalar la lavadora", "necesito un punto para la nevera", "quiero un mueble de cocina",
        "quiero un closet", "instalar un calentador", "cuanto cuestan las zapatas", "cambiar el lavamanos",
        "pintar la sala", "quiero cambiar el piso", "enchapar el baño", "quiero un garaje para el carro",
        "hacer una rampa para la silla de ruedas", "pintar la fachada", "quiero un mesón para la estufa",
        "cuanto vale cambiar el suelo de la cocina", "construir un cuarto para la moto", "impermeabilizar el techo",
        "instalar la estufa", "cambiar las tejas", "hacer un muro", "quiero repellar", "necesito un estudio de suelos",
        "cielo raso en drywall", "cambiar la puerta", "poner cerámica en la cocina", "arreglar una gotera",
        "cambiar la ducha", "instalar el televisor en la pared", "quiero un nicho para la nevera",
        "una cancha de tenis"]


def _ultimo(conv) -> str:
    return conv.turnos[-1]["reply"]


def _con_pregunta(prueba, texto):
    prueba.assertTrue(texto.rstrip().endswith("?") or "¿" in texto, texto)


# ---------------------------------------------------------------------------
# 1. Fuera de alcance
# ---------------------------------------------------------------------------
class FueraDeAlcanceReglasTests(SimpleTestCase):
    def test_treinta_y_treinta_sin_cruces(self):
        self.assertEqual(len(FUERA), 30)
        self.assertEqual(len(OBRA), 30)
        for frase in FUERA:
            self.assertIsNotNone(pr.objeto_fuera(frase, {}), frase)
        for frase in OBRA:
            self.assertIsNone(pr.objeto_fuera(frase, {}), frase)

    def test_seguimiento_corto(self):
        estado = {"turnos": 3, "fuera_alcance_turno": 2}
        self.assertEqual(pr.objeto_fuera("Una gamer", estado), "seguimiento")
        self.assertIsNone(pr.objeto_fuera("Una gamer", {"turnos": 3}))  # sin turno anterior fuera de alcance
        self.assertIsNone(pr.objeto_fuera("sí", estado))
        self.assertIsNone(pr.objeto_fuera("pintar la sala", estado))

    def test_en_datos_solo_preguntas(self):
        self.assertIsNotNone(pr.objeto_fuera("venden sillas?", {}, en_datos=True))
        self.assertIsNone(pr.objeto_fuera("frente a la tienda de zapatos", {}, en_datos=True))

    def test_punto_de_aparato(self):
        texto, trabajo = pr.punto_de_aparato("quiero instalar la lavadora")
        self.assertIn("punto hidráulico", texto)
        self.assertEqual(trabajo, "punto hidráulico para la lavadora")
        self.assertIn("punto eléctrico", pr.punto_de_aparato("un punto para la nevera")[0])
        self.assertIsNone(pr.punto_de_aparato("cuanto cuesta una lavadora"))
        self.assertIsNone(pr.punto_de_aparato("instalar el lavamanos"))


class LexicoTests(SimpleTestCase):
    """1b: la coincidencia difusa nunca convierte un objeto en un trabajo."""

    def test_objetos_no_son_trabajos(self):
        for frase in ("lavadora", "zapatos", "unos zapatos", "la secadora"):
            self.assertEqual(lexico.resolver(frase).tipo, "nada", frase)

    def test_trabajos_parecidos_siguen(self):
        self.assertEqual(lexico.resolver("cambiar el lavamanos").clave, "plomeria_electricidad:13b")
        self.assertEqual(lexico.resolver("cuanto cuestan las zapatas").clave, "construccion_nueva:4")
        self.assertNotEqual(lexico.resolver("cambiar el suelo de la cocina").tipo, "nada")

    def test_estudio_de_suelos_no_es_piso(self):
        for frase in ("estudio de suelos", "un estudio de suelo", "el estudio geotécnico"):
            idents = [c.entrada.ident for c in lexico.buscar(frase)]
            self.assertNotIn("pisos", idents, frase)
            self.assertNotIn("sala", idents, frase)

    def test_nombrados_en(self):
        zapata = {"clave": "cimentacion zapata", "tipo": {"valor": "zapatas"}}
        pintura = {"clave": "interior pintura", "tipo": {"valor": "pintura interior"}}
        lavamanos = {"clave": "lavamano", "tipo": {"valor": "lavamanos"}}
        enchape = {"clave": "ceramica", "tipo": {"valor": "enchape de cerámica"}}
        servicios = [zapata, pintura, lavamanos, enchape]
        self.assertEqual(conductor._nombrados_en("los zapatos", servicios), [])
        self.assertEqual(conductor._nombrados_en("la lavadora", servicios), [])
        self.assertEqual(conductor._nombrados_en("no sé cuánto mide lo de pintar", servicios), [pintura])
        self.assertEqual(conductor._nombrados_en("el enchape", servicios), [enchape])
        self.assertEqual(conductor._nombrados_en("las zapatas", servicios), [zapata])
        self.assertEqual(conductor._nombrados_en("el lavamanos", servicios), [lavamanos])


class FueraDeAlcanceConversacionTests(_Conversacion):
    def test_silla_y_gamer(self):
        conv = self.charla(["cuanto vale una silla", "Una gamer"])
        for turno in conv.turnos:
            self.assertIn(cfg.FUERA_DE_ALCANCE_CORTO, turno["reply"])
            self.assertNotIn("mide", turno["reply"])
            self.assertNotIn("¿Cuánt", turno["reply"])
            _con_pregunta(self, turno["reply"])
        self.assertEqual(conv.estado()["servicios"], [])

    def test_lavadora_no_es_lavamanos(self):
        conv = self.charla(["cuanto cuesta una lavadora"])
        self.assertIn(cfg.FUERA_DE_ALCANCE_CORTO, _ultimo(conv))
        self.assertNotIn("lavamanos", _ultimo(conv))

    def test_instalar_la_lavadora(self):
        conv = self.charla(["quiero instalar la lavadora"])
        self.assertIn("punto hidráulico", _ultimo(conv))
        self.assertNotIn("lavamanos", _ultimo(conv))
        _con_pregunta(self, _ultimo(conv))
        self.assertEqual(len(conv.estado()["servicios"]), 1)

    def test_zapatos_y_zapatas(self):
        conv = self.charla(["venden zapatos?"])
        self.assertIn(cfg.FUERA_DE_ALCANCE_CORTO, _ultimo(conv))
        conv = self.charla(["cuanto cuestan las zapatas"])
        self.assertIn("zapatas", _ultimo(conv))

    def test_objeto_en_datos(self):
        conv = self.charla(HASTA_CELULAR + ["venden sillas?"])
        self.assertIn(cfg.FUERA_DE_ALCANCE_CORTO, _ultimo(conv))
        self.assertIn("celular", _ultimo(conv))


# ---------------------------------------------------------------------------
# 2. Cobertura
# ---------------------------------------------------------------------------
class CoberturaReglasTests(SimpleTestCase):
    def test_variantes(self):
        casos = {"trabajan en palmira?": "Palmira", "van hasta Timbío?": "Timbío", "si vivo en Cali": "Cali",
                 "llegan a Pasto?": "Pasto", "¿atienden en Bogotá?": "Bogotá",
                 "y si la obra queda en Santander de Quilichao?": "Santander de Quilichao"}
        for frase, lugar in casos.items():
            hallado = pr.cobertura(frase)
            self.assertIsNotNone(hallado, frase)
            self.assertIn(lugar, hallado["lugar"], frase)
        for frase in ("solo trabajan en Popayán?", "ustedes solo trabajan en Popayán?",
                      "trabajan fuera de Popayán?", "trabajan en otras ciudades?"):
            self.assertEqual(pr.cobertura(frase), {"lugar": None, "solo_popayan": True}, frase)

    def test_no_activa(self):
        for frase in ("trabajo en una oficina", "quiero pintar la sala", "trabajan con drywall?",
                      "vivo en una casa de dos pisos", "en cuánto tiempo trabajan?", "Popayán"):
            self.assertIsNone(pr.cobertura(frase), frase)

    def test_textos(self):
        self.assertIn("visita técnica es gratis", pr.texto_cobertura({"lugar": "Timbío"}))
        palmira = pr.texto_cobertura({"lugar": "Palmira"})
        self.assertIn("si el proyecto es viable", palmira)
        self.assertIn("viáticos", palmira)
        self.assertIn("ya hemos trabajado en Cali", pr.texto_cobertura({"lugar": "Cali"}))
        self.assertIn("No solo en Popayán", pr.texto_cobertura({"lugar": None, "solo_popayan": True}))


class CoberturaConversacionTests(_Conversacion):
    def test_exploracion(self):
        conv = self.charla(["trabajan en palmira?"])
        self.assertIn("Palmira", _ultimo(conv))
        _con_pregunta(self, _ultimo(conv))
        self.assertEqual(conv.turnos[-1]["conductor"], 0)

    def test_en_los_datos(self):
        conv = self.charla(HASTA_CELULAR + ["ustedes solo trabajan en Popayán?"])
        respuesta = _ultimo(conv)
        self.assertIn("No solo en Popayán", respuesta)
        self.assertIn("celular", respuesta)
        self.assertNotIn(APLAZA, respuesta)
        self.assertNotIn("Te entiendo", respuesta)

    def test_paso_cerrado_con_respuesta_aprobada(self):
        conv = self.charla([SALA, "Sí, sigamos", "qué garantía tienen?"])
        respuesta = _ultimo(conv)
        self.assertIn("3 meses", respuesta)
        self.assertNotIn(APLAZA, respuesta)
        self.assertIn("Acepto", conv.turnos[-1]["botones"])

    def test_paso_cerrado_sin_respuesta_conocida(self):
        conv = self.charla([SALA, "Sí, sigamos", "ustedes tienen seguro de vida?"])
        self.assertIn(APLAZA, _ultimo(conv))


# ---------------------------------------------------------------------------
# 3. Ubicación de la empresa y visitas fuera del flujo
# ---------------------------------------------------------------------------
class UbicacionTests(SimpleTestCase):
    def test_variantes(self):
        for frase in ("dónde están?", "dónde están ubicados?", "cuál es la dirección de la empresa?",
                      "dónde queda la oficina?", "tienen oficina?", "en qué ciudad están?", "la dirección"):
            self.assertTrue(pr.ubicacion_empresa(frase), frase)

    def test_no_activa(self):
        for frase in ("dónde queda la obra?", "mi casa queda en el centro", "dónde han hecho obras?",
                      "la dirección es calle 5 # 4-35", "donde está el baño se filtra el agua"):
            self.assertFalse(pr.ubicacion_empresa(frase), frase)

    def test_texto_sin_visitas_a_la_oficina(self):
        texto = pr.texto_ubicacion()
        self.assertIn("Popayán", texto)
        self.assertIn("WhatsApp", texto)
        self.assertNotIn("visítanos", texto.lower())
        self.assertNotIn("visitarnos", texto.lower())

    def test_quiere_visita(self):
        for frase in ("quiero agendar una visita", "pueden venir mañana?", "cuando me pueden visitar",
                      "quiero que me visiten", "programar la visita para el lunes"):
            self.assertTrue(pr.quiere_visita(frase), frase)
        for frase in ("la visita tiene costo?", "qué pasa en la visita técnica?", "cuánto vale la visita"):
            self.assertFalse(pr.quiere_visita(frase), frase)


class AgendaFueraDeFlujoTests(SimpleTestCase):
    def test_detecta(self):
        for texto in ("¿Te gustaría agendar una visita?", "¿Cuándo te conviene que vayamos?",
                      "¿A qué hora te queda bien?", "Te visitamos mañana sin problema.",
                      "Puedo enviarte fotos de obras anteriores.", "El equipo te la comparte por WhatsApp.",
                      "Si quieres te comparto unas fotos.", "¿Quieres que coordinemos la visita?"):
            self.assertIsNotNone(vd.agenda_fuera_de_flujo(texto), texto)

    def test_no_detecta(self):
        for texto in (pr.VISITA_AL_FINAL, cfg.PREGUNTA_SEGUIR, "La visita técnica es gratis en Popayán.",
                      "El valor final se confirma en la visita técnica, que es gratuita.",
                      "¿Más o menos cuánto mide? Si no lo sabes, lo medimos en la visita."):
            self.assertIsNone(vd.agenda_fuera_de_flujo(texto), texto)

    def test_exento_si_es_aprobado(self):
        frase = "Puedo enviarte fotos de obras anteriores."
        self.assertIsNone(vd.agenda_fuera_de_flujo(frase, aprobados=frase))

    def test_mapeado_a_las_reglas(self):
        self.assertIn((vd.AGENDA_FUERA_DE_FLUJO, conductor.POR_REGLAS, False), conductor._TEXTO_MOTIVO)


class UbicacionConversacionTests(_Conversacion):
    def test_donde_estan(self):
        conv = self.charla(["dónde están ubicados?"])
        self.assertIn("Popayán", _ultimo(conv))
        self.assertEqual(conv.turnos[-1]["conductor"], 0)

    def test_en_los_datos(self):
        conv = self.charla(HASTA_CELULAR + ["dónde queda la oficina?"])
        self.assertIn("Popayán", _ultimo(conv))
        self.assertIn("celular", _ultimo(conv))

    def test_quiere_visita(self):
        conv = self.charla([SALA, "quiero agendar una visita para mañana"])
        self.assertIn(pr.VISITA_AL_FINAL, _ultimo(conv))
        _con_pregunta(self, _ultimo(conv))

    def test_modelo_ofrece_visita(self):
        modelo = {"me interesa": salida("¡Claro! ¿Te gustaría agendar una visita para mañana?")}
        conv = self.charla([SALA, "me interesa"], modelo)
        self.assertNotIn("agendar una visita para mañana", _ultimo(conv))


# ---------------------------------------------------------------------------
# 4. Respuestas comodín
# ---------------------------------------------------------------------------
class ComodinesTests(_Conversacion):
    def test_solo_eso(self):
        conv = self.charla(["qué servicios tienen?", "Solo eso ?"])
        self.assertIn(pr.SOLO_ESO, _ultimo(conv))
        self.assertNotIn(cfg.SIN_ANCLAJE, _ultimo(conv))
        _con_pregunta(self, _ultimo(conv))

    def test_solo_eso_sin_lista(self):
        self.assertFalse(pr.solo_eso("Solo eso ?", "¿Qué trabajo tienes en mente?"))

    def test_no_quiero_seguir_con_estimado(self):
        conv = self.charla(["quiero pintar la fachada, son 120 m2", "no quiero seguir entonces"])
        respuesta = _ultimo(conv)
        # N49 (8c): «Con gusto.», el estimado y el resto de la despedida.
        self.assertTrue(respuesta.startswith("Con gusto. Antes de irte: la pintura exterior de 120 m² estaría entre"),
                        respuesta)
        self.assertNotIn("Eso prefiero", respuesta)

    def test_cierre_variantes(self):
        for frase in ("no quiero seguir entonces", "ya no quiero seguir así", "no quiero seguir, gracias"):
            self.assertTrue(conductor.es_cierre(frase, None), frase)
        self.assertFalse(conductor.es_cierre("no quiero seguir pintando de blanco", None))

    def test_que_incluye(self):
        conv = self.charla(["quiero pintar la fachada, son 120 m2", "qué incluye?"])
        respuesta = _ultimo(conv)
        self.assertIn("caucho o elastomérica", respuesta)
        self.assertNotIn("(ver", respuesta)
        self.assertNotIn("..", respuesta)
        _con_pregunta(self, respuesta)

    def test_que_trae_la_ampliacion(self):
        conv = self.charla(["quiero construir una habitación adicional", "qué trae ese servicio?"])
        respuesta = _ultimo(conv)
        self.assertIn("cimentación, muros, placa o cubierta", respuesta)
        self.assertIn("acabados", respuesta)

    def test_que_incluye_no_activa(self):
        self.assertIsNone(pr.que_incluye("cuánto cuesta?", {"servicios": []}))
        self.assertIsNone(pr.que_incluye("quiero pintar", {"servicios": []}))


class ComodinRepetidoTests(SimpleTestCase):
    def _estado(self, anterior):
        return {"historial": [{"rol": "asistente", "texto": anterior}], "turnos": 4}

    def test_segunda_vez_ofrece_persona(self):
        resultado = {"reply": f"{cfg.SIN_ANCLAJE} ¿Seguimos?", "options": None}
        nuevo = conductor._comodin_repetido(self._estado(f"{cfg.SIN_ANCLAJE} ¿Qué trabajo?"), resultado)
        self.assertNotIn(cfg.SIN_ANCLAJE, nuevo["reply"])
        self.assertIn(conductor.COMODIN_PERSONA, nuevo["reply"])
        self.assertIn(cfg.ETIQUETA_HABLAR_PERSONA, [o["label"] for o in nuevo["options"]])

    def test_primera_vez_igual(self):
        resultado = {"reply": cfg.SIN_ANCLAJE, "options": None}
        self.assertIs(conductor._comodin_repetido(self._estado("¿Qué trabajo tienes en mente?"), resultado),
                      resultado)


# ---------------------------------------------------------------------------
# 5. Materiales que necesita un trabajo
# ---------------------------------------------------------------------------
class MaterialesTests(SimpleTestCase):
    def test_por_trabajo(self):
        casos = {"qué materiales necesito para el closet?": "melamínico o madera",
                 "qué materiales lleva la pintura de la fachada?": "elastomérica para exterior",
                 "qué debo comprar para enchapar el piso?": "la cerámica, el pegante y el fraguado",
                 "qué materiales necesito para pintar?": "estuco y pintura tipo caucho"}
        for frase, esperado in casos.items():
            texto = pr.materiales_necesarios(frase, {"servicios": []})
            self.assertIn(esperado, texto, frase)
            self.assertIn("cantidades exactas", texto)
            self.assertIn("solo la mano de obra", texto)

    def test_no_activa(self):
        for frase in ("los materiales los compran ustedes o yo?", "incluye materiales?",
                      "ya compré los materiales", "solo la mano de obra"):
            self.assertIsNone(pr.materiales_necesarios(frase, {"servicios": []}), frase)


class MaterialesConversacionTests(_Conversacion):
    def test_closet(self):
        conv = self.charla(["quiero un closet", "qué materiales necesito?"])
        respuesta = _ultimo(conv)
        self.assertIn("melamínico o madera", respuesta)
        self.assertIn("¿Más o menos cuánto mide?", respuesta)  # la pregunta abierta vuelve


# ---------------------------------------------------------------------------
# 6. Toma de datos
# ---------------------------------------------------------------------------
class DatosTests(_Conversacion):
    def test_no_quiero_darlo(self):
        conv = self.charla(HASTA_CELULAR + ["no quiero darlo"])
        respuesta = _ultimo(conv)
        self.assertIn("no lo usamos para publicidad", respuesta)
        self.assertIn("correo", respuesta)
        self.assertNotIn("cómodo", respuesta)
        self.assertNotIn("¿Cuál es tu número de celular", respuesta)

    def test_no_quiero_darlo_variantes(self):
        for frase in ("prefiero no darlo", "no lo quiero dar", "no quiero dar mi número", "no te lo voy a dar"):
            self.assertTrue(conductor._NO_QUIERE_DAR.search(rv.normalizar(frase)), frase)
        for frase in ("no tengo celular", "3001112233", "no sé"):
            self.assertFalse(conductor._NO_QUIERE_DAR.search(rv.normalizar(frase)), frase)

    def test_referencias_negativas(self):
        for frase in ("Ok, no", "no, gracias", "nada", "ninguna", "no hace falta"):
            conv = self.charla(HASTA_REFERENCIA + [frase])
            self.assertIn("• Referencia: ninguna", _ultimo(conv), frase)

    def test_referencia_real(self):
        self.assertFalse(rv.es_sin_referencia("frente a la cancha"))
        self.assertFalse(rv.es_sin_referencia("casa de dos pisos, no tiene timbre"))

    def test_otro_servicio_en_datos(self):
        conv = self.charla(HASTA_CELULAR + [CELULAR, "Y también cambian cerámica?"])
        self.assertEqual(conv.turnos[-1]["botones"], ["Agregar a mi solicitud", "No, gracias"])
        conv = self.charla(HASTA_CELULAR + [CELULAR, "Y también cambian cerámica?", "Agregar a mi solicitud"])
        self.assertIn("agregué el enchape de cerámica", _ultimo(conv))
        self.assertIn("correo", _ultimo(conv))

    def test_otro_servicio_en_el_resumen(self):
        conv = self.charla(HASTA_REFERENCIA + ["no", "Y lo de la cerámica?", "Agregar a mi solicitud"])
        self.assertIn("Enchape de cerámica", _ultimo(conv))
        self.assertIn("Confirmar mis datos", conv.turnos[-1]["botones"])

    def test_no_agregar(self):
        conv = self.charla(HASTA_CELULAR + [CELULAR, "Y también cambian cerámica?", "No, gracias"])
        self.assertIn(pr.NO_AGREGADO, _ultimo(conv))
        self.assertEqual(len(conv.estado()["servicios"]), 1)

    def test_estudio_de_suelos(self):
        conv = self.charla(["Hacen el estudio de suelos?"])
        self.assertIn(pr.ESTUDIO_SUELOS, _ultimo(conv))
        self.assertNotIn("piso", _ultimo(conv).lower().replace("pisos", ""))


# ---------------------------------------------------------------------------
# 7. Batería 20261208_175236
# ---------------------------------------------------------------------------
class BateriaTests(_Conversacion):
    def test_seria(self):
        datos = json.loads((Path(settings.BASE_DIR) / "apps" / "chatbot" / "engine" / "data"
                            / "estimado_referencial.json").read_text(encoding="utf-8"))
        self.assertNotIn("la remodelación de la fachada serían", json.dumps(datos, ensure_ascii=False))

    def test_c29_resumen_con_pregunta(self):
        conv = self.charla([SALA, "cuanto me saldría?", "cuanto me saldría?"])
        _con_pregunta(self, _ultimo(conv))

    def test_c157_plazo_anota(self):
        conv = self.charla(["Cuanto tiempo se demoraría en hacer una casa desde cero ?"])
        self.assertEqual(len(conv.estado()["servicios"]), 1)
