# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_mensaje_previo.py
# -----------------------------------------------------------------------------
# Pruebas de la conversación con el modelo local agotando el tiempo (dic-2026):
#   G24Tests            el guion G24 (la conversación del problema, D1 a D5) con
#                       el modelo local lento y sin modelo.
#   HistorialTests      6b: el prompt del nivel 3 lleva los 2 últimos turnos,
#                       enmascarados y con tope de ~150 tokens; la reformulación
#                       recibe el mensaje anterior del asistente.
#   MatrizSobreMensajePrevioTests  6c: 16 frases «sobre el mensaje anterior»
#                       en 6 pasos del chat.
#   CircuitoTests       Parte 4: cortacircuitos por sesión y global.
#   CierreTests         Parte 3: la pregunta de retoma no se repite.
# Todo con proveedores falsos (tests/guiones/motor.py): nunca la nube ni Ollama.
# =============================================================================
import json
import re

from django.test import SimpleTestCase, TestCase, override_settings

from apps.chatbot.engine import circuito_modelo, decision_modelo as dm, entendimiento_modelo as em
from apps.chatbot.engine import mensaje_previo, meta_intencion as mi
from apps.chatbot.models import ChatMessage
from tests.guiones import motor
from tests.guiones.test_sin_eco import eco

# ---------------------------------------------------------------------------
# G24: la conversación del problema (el modelo local agotó 12 s en cada turno
# no limpio). Los cuatro primeros mensajes llevan al paso «agregar servicio».
# ---------------------------------------------------------------------------
LLEGAR_AGREGAR = ["quiero cotizar", "plomeria_electricidad", "13a", "__seguimos__"]
D1 = "Más o menos cuanto presupuesto me llevará hacer una remodelacion de mi casa de dos pisos, las paredes"
D2 = "No entiendo bien tu mensaje"
D3 = "Ese mensaje está mal redactado?"
D1B = "QUiero que me expliques bien lo que me dijiste del presupuesto, para mi casa de dos pisos"
G24 = LLEGAR_AGREGAR + [D1, D2, D3, D1B, "¿y hacen trabajos en Timbío?", "¿cuánto se demoran?", "¿dan garantía?"]
SOBRE_PREVIO = (D2, D3, D1B)


def _motivo(turno: dict) -> str:
    """G27 (B8): «timeout:local:entendimiento» -> «timeout»."""
    return (turno.get("motivo") or "").split(":", 1)[0]


def _ultima_pregunta(texto: str) -> str:
    preguntas = re.findall(r"¿[^?¿]*\?", texto or "")
    return preguntas[-1] if preguntas else ""


def _es_disculpa(texto: str) -> bool:
    return any(texto.startswith(d) for d in mensaje_previo.DISCULPAS)


class G24Tests(TestCase):

    def correr(self, proveedor: str) -> list:
        with motor.entorno(proveedor) as modelo:
            cliente = motor.Cliente(self, modelo)
            for m in G24:
                cliente.di(m)
            return cliente.turnos

    def _comunes(self, turnos: list, proveedor: str):
        libres = [t for t in turnos if not t["cliente"].startswith("__") and t["cliente"] not in LLEGAR_AGREGAR[1:3]]
        for t in libres:
            ctx = f"{proveedor} «{t['cliente']}»: {t['reply']}"
            self.assertNotIn("*", t["reply"], ctx)                        # D1: sin asteriscos
            self.assertEqual(eco(t["cliente"], t["reply"]), set(), ctx)   # D1: sin eco del cliente
            self.assertLessEqual(motor.palabras(t["reply"]), 45, ctx)
            self.assertNotIn("Ese dato no lo tengo a la mano", t["reply"], ctx)
        for t in turnos:
            if t["cliente"] in SOBRE_PREVIO:                              # D2, D3: disculpa + reformulación
                ctx = f"{proveedor} «{t['cliente']}»: {t['reply']}"
                self.assertTrue(_es_disculpa(t["reply"]), ctx)
                self.assertNotEqual(t["motivo"], "sin_dato", ctx)
                self.assertNotIn("anotada", t["reply"], ctx)              # no la manda a «sin dato»
                self.assertNotIn(dm.PREGUNTAS_CORTAS["agregar_servicio"][0], t["reply"], ctx)
        # D4: ninguna pregunta de cierre idéntica dos veces seguidas.
        for a, b in zip(turnos[4:], turnos[5:]):
            pa, pb = _ultima_pregunta(a["reply"]), _ultima_pregunta(b["reply"])
            self.assertFalse(pa and pa == pb, f"{proveedor}: «{pa}» dos veces seguidas")

    def test_g24_con_el_modelo_local_agotando_el_tiempo(self):
        turnos = self.correr("local_lento")
        self._comunes(turnos, "local_lento")
        # D5: el primer turno no limpio espera el plazo; desde el segundo
        # timeout seguido, respaldo directo (sin llamar ni esperar).
        no_limpios = [t for t in turnos if t["cliente"] not in LLEGAR_AGREGAR]
        con_llamada = [t for t in turnos if t["llamadas"]]
        self.assertLessEqual(len(con_llamada), 2, [t["cliente"] for t in con_llamada])
        despues = no_limpios[no_limpios.index(next(t for t in no_limpios if _motivo(t) == "timeout")) + 1:]
        abiertos = [t for t in despues if t["llamadas"] == 0]
        self.assertTrue(abiertos)
        # N24: límite de 1,0 s. Lo que se valida es que con el cortacircuitos
        # abierto el turno NO espere el plazo completo del modelo (12 s en la
        # vida real), no los milisegundos: con 0,25 s fallaba a veces por la
        # carga de la máquina (0,28 s) sin que hubiera ninguna espera.
        for t in abiertos:
            self.assertLess(t["segundos"], 1.0, t["cliente"])
        self.assertIn("circuito_abierto", [_motivo(t) for t in turnos])
        for t in turnos:
            if _motivo(t) in ("timeout", "circuito_abierto"):
                self.assertEqual(t["origen"], "respaldo", t["cliente"])

    def test_g24_sin_modelo(self):
        self._comunes(self.correr("ninguno"), "ninguno")

    def test_g24_precio_sin_modelo_con_el_servicio_claro(self):
        turnos = self.correr("ninguno")
        d1 = next(t for t in turnos if t["cliente"] == D1)
        self.assertIn("las paredes", d1["reply"])        # nombre del léxico, no la frase
        self.assertIn("visita técnica", d1["reply"])
        self.assertNotIn("presupuesto te llevará", d1["reply"])


# ---------------------------------------------------------------------------
# 6b: historial enmascarado en el prompt
# ---------------------------------------------------------------------------
class HistorialTests(TestCase):

    def test_el_prompt_lleva_los_dos_ultimos_turnos_enmascarados(self):
        with motor.entorno("local_falso") as modelo:
            cliente = motor.Cliente(self, modelo)
            cliente.di("hola")
            cliente.di("quiero pintar la sala, mi celular es 3104567890 y mi correo ana@correo.com")
            cliente.di("también arreglar una gotera del baño")
            t = cliente.di("¿y cuánto se demoran más o menos?")
        self.assertTrue(t["usuario_modelo"], t)
        estado = json.loads(t["usuario_modelo"])
        historial = estado.get("historial")
        self.assertTrue(historial)
        self.assertLessEqual(len(historial), dm.TURNOS_HISTORIAL)
        texto = json.dumps(historial, ensure_ascii=False)
        self.assertNotIn("3104567890", texto)
        self.assertNotIn("ana@correo.com", texto)
        self.assertLessEqual(em.estimar_tokens(json.dumps(historial, ensure_ascii=False, separators=(",", ":"))),
                             dm.MAX_TOKENS_HISTORIAL)
        self.assertTrue(all({"cliente", "asistente"} <= set(h) for h in historial))
        # El historial va en la parte dinámica, antes del mensaje del cliente.
        claves = list(estado)
        self.assertLess(claves.index("historial"), claves.index("mensaje_cliente"))

    def test_historial_largo_recortado(self):
        largo = "pintar la sala grande con dos manos de vinilo " * 20
        capa = {"n3": {"historial": [{"c": largo, "a": largo} for _ in range(4)]}}
        historial = dm.historial_para_modelo(capa, [])
        self.assertLessEqual(len(historial), 2)
        self.assertLessEqual(em.estimar_tokens(json.dumps(historial, ensure_ascii=False, separators=(",", ":"))),
                             dm.MAX_TOKENS_HISTORIAL)

    def test_la_reformulacion_recibe_el_mensaje_anterior(self):
        with motor.entorno("local_falso") as modelo:
            cliente = motor.Cliente(self, modelo)
            for m in LLEGAR_AGREGAR:
                cliente.di(m)
            previo = cliente.di("cuanto vale pintar las paredes de la sala")["reply"]
            t = cliente.di("¿qué quisiste decir?")
        self.assertTrue(t["usuario_modelo"], t)
        estado = json.loads(t["usuario_modelo"])
        self.assertIn("mensaje_previo_asistente", estado)
        self.assertIn(previo.split(".")[0][:40], estado["mensaje_previo_asistente"])
        self.assertEqual(t["origen"], "llm_local")
        self.assertTrue(_es_disculpa(t["reply"]), t["reply"])


# ---------------------------------------------------------------------------
# 6c: matriz «sobre el mensaje anterior» en todos los pasos
# ---------------------------------------------------------------------------
FRASES_SOBRE_PREVIO = [
    "No entiendo bien tu mensaje", "Ese mensaje está mal redactado?", "no se entiende", "está mal redactado",
    "no tiene sentido", "qué dijiste?", "¿qué quisiste decir?", "explícame lo que dijiste", "repítelo",
    "dímelo más claro", "no entendí tu respuesta", "tu mensaje no se entiende", "ke kisiste decir",
    "no entiendo bien tu mensje", "me lo puedes decir más claro?", "QUiero que me expliques bien lo que me dijiste",
]
from apps.chatbot.test_meta_intencion import PASOS  # noqa: E402  (mismos caminos que las pruebas del nivel 1)

PASOS_MATRIZ = {"inicio": ["hola"], "idea": PASOS["idea"], "menu": PASOS["menu"],
                "agregar_servicio": LLEGAR_AGREGAR, "datos_texto": PASOS["datos_texto"], "resumen": PASOS["resumen"]}


class MatrizSobreMensajePrevioTests(TestCase):

    def test_deteccion(self):
        self.assertGreaterEqual(len(FRASES_SOBRE_PREVIO), 15)
        for frase in FRASES_SOBRE_PREVIO:
            with self.subTest(frase=frase):
                self.assertEqual((mi.detectar(frase) or (None,))[0], mi.SOBRE_MENSAJE_PREVIO)
        for frase in ("no entiendo", "¿qué?", "quiero pintar la sala", "no me entiendes", "ya te dije",
                      "no entiendo por qué se agrieta la pared", "qué dijeron en la visita?", "cuánto cuesta",
                      "repello", "estuco", "resane", "pintura", "sentado"):  # palabras de obra: nunca
            with self.subTest(frase=frase):
                self.assertNotEqual((mi.detectar(frase) or (None,))[0], mi.SOBRE_MENSAJE_PREVIO)

    def test_en_todos_los_pasos(self):
        for paso, camino in PASOS_MATRIZ.items():
            with motor.entorno("ninguno") as modelo:
                cliente = motor.Cliente(self, modelo)
                for m in camino:
                    cliente.di(m)
                anterior = cliente.turnos[-1]["reply"]
                for n, frase in enumerate(FRASES_SOBRE_PREVIO):
                    t = cliente.di(frase)
                    ctx = f"{paso} «{frase}»: {t['reply']}"
                    self.assertTrue(_es_disculpa(t["reply"]), ctx)
                    self.assertLessEqual(motor.palabras(t["reply"]), 45, ctx)
                    self.assertNotIn(mi.REFORMULA_AUTORIZACION, t["reply"], ctx)   # sin pedir autorización
                    self.assertNotIn("te pediré datos personales", t["reply"], ctx)
                    self.assertNotIn("anotada", t["reply"], ctx)                    # no es «sin dato»
                    self.assertNotEqual(t["motivo"], "sin_dato", ctx)
                    self.assertEqual(eco(frase, t["reply"]), set(), ctx)
                    self.assertTrue(t["botones"], ctx)
                    if n >= 1:
                        # Segunda vez seguida: se ofrece a una persona.
                        self.assertIn(mi.ETIQUETA_PREFIERO_PERSONA, t["botones"], ctx)
                # Reformula el mensaje del paso, no su propia reformulación.
                self.assertEqual(mensaje_previo.version_corta(anterior).split()[0].lower(),
                                 t["reply"].split(":", 1)[1].split()[0].lower(), paso)

    def test_en_la_autorizacion_la_respuesta_corta_de_siempre(self):
        with motor.entorno("ninguno") as modelo:
            cliente = motor.Cliente(self, modelo)
            for m in PASOS["autorizacion"]:
                cliente.di(m)
            t = cliente.di("no entiendo bien tu mensaje")
        self.assertIn(mi.REFORMULA_AUTORIZACION, t["reply"])

    def test_con_el_modelo_lento_no_espera(self):
        with motor.entorno("local_lento") as modelo:
            cliente = motor.Cliente(self, modelo)
            for m in LLEGAR_AGREGAR:
                cliente.di(m)
            for frase in FRASES_SOBRE_PREVIO[:5]:
                t = cliente.di(frase)
                self.assertTrue(_es_disculpa(t["reply"]), t["reply"])
        self.assertLessEqual(modelo.llamadas, 2)


# ---------------------------------------------------------------------------
# Parte 4: cortacircuitos
# ---------------------------------------------------------------------------
class Reloj:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


class CircuitoTests(SimpleTestCase):

    def setUp(self):
        circuito_modelo.reiniciar()
        self.reloj = Reloj()
        self._ahora = circuito_modelo.ahora
        circuito_modelo.ahora = self.reloj
        self.addCleanup(setattr, circuito_modelo, "ahora", self._ahora)
        self.addCleanup(circuito_modelo.reiniciar)

    def test_dos_fallos_seguidos_abren_la_sesion_tres_minutos(self):
        n3 = {}
        circuito_modelo.registrar(n3, "timeout")
        self.assertFalse(circuito_modelo.abierto(n3))
        circuito_modelo.registrar(n3, "timeout")
        self.assertTrue(circuito_modelo.abierto(n3))
        self.assertFalse(circuito_modelo.abierto({}))            # otra sesión sigue
        self.reloj.t += 179
        self.assertTrue(circuito_modelo.abierto(n3))
        self.reloj.t += 2
        self.assertFalse(circuito_modelo.abierto(n3))            # llamada de prueba
        circuito_modelo.registrar(n3, "timeout")                  # falla: otra vez abierto
        self.assertTrue(circuito_modelo.abierto(n3))
        self.reloj.t += 181
        self.assertFalse(circuito_modelo.abierto(n3))
        circuito_modelo.registrar(n3, None)                       # responde: cerrado
        circuito_modelo.registrar(n3, "timeout")
        self.assertFalse(circuito_modelo.abierto(n3))

    def test_un_exito_reinicia_la_cuenta(self):
        n3 = {}
        circuito_modelo.registrar(n3, "timeout")
        circuito_modelo.registrar(n3, None)
        circuito_modelo.registrar(n3, "excepcion")
        self.assertFalse(circuito_modelo.abierto(n3))

    def test_el_cupo_no_cuenta_como_fallo(self):
        n3 = {}
        for _ in range(5):
            circuito_modelo.registrar(n3, "cupo")
        self.assertFalse(circuito_modelo.abierto(n3))

    def test_cuatro_fallos_en_cinco_minutos_abren_para_todos(self):
        for i in range(4):
            circuito_modelo.registrar({}, "timeout")              # cuatro sesiones distintas
            self.reloj.t += 60
        self.assertTrue(circuito_modelo.abierto({}))
        self.assertTrue(circuito_modelo.estado_global()["abierto"])
        self.reloj.t += 61                                        # pasan los 2 minutos
        self.assertFalse(circuito_modelo.abierto({}))             # una llamada de prueba…
        self.assertTrue(circuito_modelo.abierto({}))              # …y las demás esperan su resultado
        circuito_modelo.registrar({}, None)
        self.assertFalse(circuito_modelo.abierto({}))

    def test_fallos_dispersos_no_abren_el_global(self):
        for _ in range(4):
            circuito_modelo.registrar({}, "timeout")
            self.reloj.t += 120                                   # 4 fallos en 8 minutos
        self.assertFalse(circuito_modelo.estado_global()["abierto"])

    @override_settings(MODELO_CIRCUITO_FALLOS_SESION=3, MODELO_CIRCUITO_MIN_SESION=1)
    def test_configurable(self):
        n3 = {}
        circuito_modelo.registrar(n3, "timeout")
        circuito_modelo.registrar(n3, "timeout")
        self.assertFalse(circuito_modelo.abierto(n3))
        circuito_modelo.registrar(n3, "timeout")
        self.assertTrue(circuito_modelo.abierto(n3))
        self.reloj.t += 61
        self.assertFalse(circuito_modelo.abierto(n3))


class CircuitoEnConversacionTests(TestCase):

    def test_motivo_y_tablero(self):
        from apps.chatbot import tablero
        with motor.entorno("local_lento") as modelo:
            cliente = motor.Cliente(self, modelo)
            for m in ("tengo una casa vieja y quisiera saber si ustedes me pueden ayudar con varias cosas que tiene",
                      "es que mi mamá vive sola y la casa necesita muchos arreglos, no sé por dónde empezar",
                      "me da pena preguntar pero no sé bien cómo funciona esto de cotizar con ustedes"):
                cliente.di(m)
        # G27 (B8): el motivo dice también proveedor y fase.
        motivos = [t["motivo_detallado"] for t in cliente.turnos]
        self.assertEqual(motivos[:2], ["timeout:local:entendimiento", "timeout:local:entendimiento"])
        self.assertEqual(_motivo(cliente.turnos[2]), "circuito_abierto")
        self.assertEqual(modelo.llamadas, 2)
        self.assertTrue(ChatMessage.objects.filter(motivo_descarte__startswith="circuito_abierto",
                                                   origen="respaldo").exists())
        from django.utils import timezone
        rango = tablero.Rango.semana(timezone.localdate())
        self.assertGreaterEqual(tablero.origenes(rango)["circuito"], 1)


# ---------------------------------------------------------------------------
# Parte 3: cierre sin repetición
# ---------------------------------------------------------------------------
class CierreTests(TestCase):

    def test_preguntas_de_la_empresa_seguidas_no_repiten_el_cierre(self):
        for proveedor in ("ninguno", "local_lento", "nube_falsa"):
            with motor.entorno(proveedor) as modelo:
                cliente = motor.Cliente(self, modelo)
                for m in LLEGAR_AGREGAR:
                    cliente.di(m)
                respuestas = [cliente.di(p)["reply"] for p in (
                    "¿y hacen trabajos en Timbío?", "¿cuánto se demoran?", "¿dan garantía?", "¿la visita cuesta?",
                    "¿trabajan los sábados?", "¿aceptan tarjeta?")]
            preguntas = [_ultima_pregunta(r) for r in respuestas]
            for a, b in zip(preguntas, preguntas[1:]):
                self.assertFalse(a and a == b, f"{proveedor}: «{a}» dos veces seguidas")
            # La misma pregunta de paso, máximo una vez cada 3 turnos.
            for i, p in enumerate(preguntas):
                if p:
                    self.assertNotIn(p, preguntas[i + 1:i + 3], f"{proveedor}: {preguntas}")
            # Las invitaciones que reemplazan la retoma no se repiten seguidas.
            finales = [r.rsplit("\n\n", 1)[-1] for r in respuestas]
            for a, b in zip(finales, finales[1:]):
                if a not in _invitaciones():
                    continue
                self.assertNotEqual(a, b, proveedor)


def _invitaciones() -> tuple:
    from apps.chatbot.engine import capa_intencion
    return capa_intencion.INVITACIONES
