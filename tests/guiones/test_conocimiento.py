# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_conocimiento.py
# -----------------------------------------------------------------------------
# PRINCIPIO RECTOR (docs/orden_decision_turno.md): las reglas solo resuelven
# entradas limpias; todo lo demás va al modelo (nube o local) con DATOS_EMPRESA;
# el respaldo cálido es el último recurso. Aquí se prueba con proveedores
# falsos (nunca la red):
# - MatrizTests (9a): >= 30 mensajes no limpios, con errores de tipeo.
# - GuionesConocimientoTests (9b): G13 a G23 (tests/guiones/guiones.py).
# - ModeloLocalTests (9c): ENTENDIMIENTO_LOCAL True / False, plazo vencido.
# - BaseConocimientoTests, RespaldoCalidoTests, GuardasTests, FichaTests.
# Correr: python manage.py test tests.guiones
# =============================================================================
import json
import time
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings

from apps.chatbot.engine import conocimiento, duda_segura, entendimiento_modelo as em, llm_cliente
from apps.chatbot.models import ChatMessage, ChatSession
from tests.guiones import motor
from tests.guiones.guiones import GUIONES_CONOCIMIENTO, IDEA_SIN_DETALLE, PROHIBIDOS_SIEMPRE

MAX_PALABRAS = 45
CON_MODELO = ("nube_falsa", "local_falso")
SIN_MODELO = ("ninguno", "nube_caida", "local_caido")
ORIGEN_MODELO = {"nube_falsa": "llm_nube", "local_falso": "llm_local"}


def textos_aprobados(ident: str) -> list:
    """Texto aprobado de la entrada y los de FAQ_BASE que su fuente nombra
    (la misma respuesta del dueño en el otro archivo)."""
    from apps.chatbot.engine.rules.knowledge_base import FAQ_BASE
    entrada = next(e for e in conocimiento.entradas() if e["id"] == ident)
    textos = [conocimiento.texto_aprobado(entrada)] if entrada.get("respuesta_aprobada") else []
    fuente = entrada.get("fuente") or ""
    textos += [e["respuesta"] for e in FAQ_BASE if f"#{e['id']}" in fuente]
    if ident == "experiencia":
        # N49 (3): en el chat, la versión corta del portafolio (dos frases).
        from apps.chatbot.engine.conductor_memoria import CONFIANZA_CORTA
        textos.append(CONFIANZA_CORTA)
    return [t for t in textos if t]


def estado_de(ident: str) -> str:
    return next(e for e in conocimiento.entradas() if e["id"] == ident)["estado"]


# ---------------------------------------------------------------------------
# 9a. Matriz: (mensaje, vía esperada con modelo disponible)
#   "modelo": no es una entrada limpia -> el modelo recibe la llamada.
#   "reglas": pregunta corta con dato aprobado claro, saludo o trabajo exacto.
# ---------------------------------------------------------------------------
MATRIZ = [
    ("Popaán?", "modelo"),
    ("popayan?", "modelo"),
    ("solo hacen obras en Popayan", "modelo"),
    ("Solo prestan sus servicios en Popaán?", "modelo"),
    ("solo prestan servicio en Popayán?", "modelo"),
    ("hacen obras en Timbío?", "modelo"),
    ("el tambo queda muy lejos para ustedes?", "modelo"),
    ("trabajan en el campo?", "modelo"),
    ("quisiera saber si trabajan por fuera de la ciudad, en una vereda de timbio", "modelo"),
    ("cobran el transporte si es fuera de popayan?", "modelo"),
    ("ustedes arreglan techos?", "modelo"),
    ("me pueden ayudar con una humedad que tengo", "modelo"),
    ("¿hasta qué hora atienden?", "modelo"),
    ("¿cuánto se demoran?", "modelo"),
    ("cuanto se demoran en hacer una cosina", "modelo"),
    ("¿son una empresa seria?", "modelo"),
    ("ustedes son confiables? me da miedo que me tumben", "modelo"),
    ("q formas de pago manejan?", "modelo"),
    ("aceptan tarjeta o toca en efectivo?", "modelo"),
    ("se puede pagar por cuotas?", "modelo"),
    ("me pueden mandar fotos de obras que hayan hecho?", "modelo"),
    ("hacen planos o solo construyen?", "modelo"),
    ("Es que tengo una idea de obra, aún cruda y quisiera ver si ustedes me pueden prestar ese servicio", "modelo"),
    ("hola, buenas, tengo una casa vieja y quisiera arreglarla toda", "modelo"),
    ("mi mamá quiere cambiar el piso de la sala pero no sabe qué material", "modelo"),
    ("qué pasa si no me gusta la cotizacion y no la acepto?", "modelo"),
    ("hacen remodelaciones en el campo, en una finca de cajibio?", "modelo"),
    ("quiero saber si el precio puede cambiar despues, me paso con otra empresa", "modelo"),
    ("ustedes mismos compran los materiales o me toca a mí ir a buscarlos?", "modelo"),
    ("mi casa está en una vereda, igual me pueden visitar?", "modelo"),
    ("les escribo porque una vecina me los recomendó, que tal trabajan?", "modelo"),
    # Entradas limpias (cortas, un solo tema claro y confirmado por la base de
    # conocimiento, o un trabajo exacto del catálogo): deciden las reglas.
    ("atienden en piendamo?", "reglas"),
    ("y si la obra queda mal, me responden?", "reglas"),
    ("tienen experiencia con colegios?", "reglas"),
    ("necesito a alguien que me revise unas goteras urgentes", "reglas"),
    ("cuanto cobran x una visita?", "reglas"),
    ("¿dan garantía?", "reglas"),
    ("¿puedo ver trabajos anteriores?", "reglas"),
    ("kiero remodelar mi baño", "reglas"),
    ("holas", "reglas"),
]


class MatrizTests(TestCase):
    """9a: cada mensaje con cada proveedor."""

    def turno(self, proveedor: str, texto: str) -> dict:
        with motor.entorno(proveedor) as modelo:
            return motor.Cliente(self, modelo).di(texto)

    def test_al_menos_treinta_no_limpios(self):
        self.assertGreaterEqual(sum(v == "modelo" for _, v in MATRIZ), 30)

    def test_con_modelo_el_mensaje_no_limpio_llega_al_modelo_con_datos_empresa(self):
        for proveedor in CON_MODELO:
            for texto, via in MATRIZ:
                with self.subTest(proveedor=proveedor, texto=texto):
                    t = self.turno(proveedor, texto)
                    ctx = f"{proveedor} «{texto}»: {t['reply'][:160]} ({t['origen']}, {t['motivo']})"
                    if via == "reglas":
                        self.assertEqual(t["llamadas"], 0, f"{ctx}: entrada limpia, sin modelo")
                        self.assertEqual(t["origen"], "reglas", ctx)
                        continue
                    # Ningún manejador de reglas respondió antes del modelo.
                    self.assertGreaterEqual(t["llamadas"], 1, f"{ctx}: debía consultar al modelo")
                    datos = motor.datos_empresa(t["usuario_modelo"])
                    self.assertEqual(datos.get("nota"), conocimiento.ENCABEZADO_DATOS, ctx)
                    self.assertIn(t["origen"], (ORIGEN_MODELO[proveedor], "respaldo"), ctx)
                    if "?" in texto:  # el modelo falso responde las preguntas
                        self.assertEqual(t["origen"], ORIGEN_MODELO[proveedor], ctx)
                        self.assertTrue(motor.es_frase_modelo(t["reply"]), ctx)
                    self.assertNotIn("Ese dato no lo tengo a la mano", t["reply"], ctx)

    def test_sin_modelo_responde_lo_aprobado_o_el_respaldo_calido(self):
        for proveedor in SIN_MODELO:
            for texto, via in MATRIZ:
                with self.subTest(proveedor=proveedor, texto=texto):
                    t = self.turno(proveedor, texto)
                    ctx = f"{proveedor} «{texto}»: {t['reply'][:200]} ({t['origen']}, {t['motivo']})"
                    self.assertNotIn("Ese dato no lo tengo a la mano", t["reply"], ctx)
                    self.assertLessEqual(motor.palabras(t["reply"]), MAX_PALABRAS, ctx)
                    if proveedor != "ninguno" and via == "modelo":
                        # Se consultó y no respondió: respaldo con motivo, nunca «reglas».
                        self.assertGreaterEqual(t["llamadas"], 1, ctx)
                        self.assertEqual(t["origen"], "respaldo", ctx)
                        self.assertEqual(t["motivo"], "no_disponible", ctx)
                    if duda_segura.es_respaldo(t["reply"]):
                        self.assertEqual(t["origen"], "respaldo", ctx)
                    fuerte = conocimiento.aprobada_fuerte(texto)
                    pendiente = conocimiento.pregunta_sin_dato(texto)
                    if pendiente and "?" in texto and via == "modelo":
                        self.assertTrue(duda_segura.es_respaldo(t["reply"]), f"{ctx}: dato por confirmar")
                    if fuerte and "?" in texto and via == "modelo" and not pendiente:
                        # Dato aprobado claro: sale ese texto (o el mismo de FAQ_BASE).
                        self.assertFalse(duda_segura.es_respaldo(t["reply"]), f"{ctx}: había dato aprobado")


# ---------------------------------------------------------------------------
# 9b. Guiones G13 a G23
# ---------------------------------------------------------------------------
class GuionesConocimientoTests(TestCase):
    resultados: list = []

    def correr(self, guion: dict, proveedor: str):
        with motor.entorno(proveedor) as modelo:
            cliente = motor.Cliente(self, modelo)
            for n, paso in enumerate(guion["turnos"], 1):
                t = cliente.di(paso["di"])
                ctx = f"{guion['id']} {proveedor} turno {n} «{paso['di']}»: {t['reply'][:220]} ({t['origen']}, {t['motivo']})"
                self.assertLessEqual(motor.palabras(t["reply"]), MAX_PALABRAS, ctx)
                for texto in tuple(paso.get("prohibido", [])) + PROHIBIDOS_SIEMPRE:
                    self.assertNotIn(texto, t["reply"], ctx)
                self._sin_datos_inventados(t, paso, ctx)
                self._via(paso, t, proveedor, ctx)
                self._dato(paso, t, proveedor, ctx)
            self._anotadas(guion, cliente, proveedor)
        return cliente

    def _sin_datos_inventados(self, t, paso, ctx):
        aprobados = " ".join(x for e in conocimiento.entradas() if e["estado"] == conocimiento.APROBADO
                             for x in textos_aprobados(e["id"]))
        for lugar in em.lugares_nombrados(t["reply"]):
            if lugar in em.LUGARES_SIEMPRE:
                continue
            self.assertTrue(lugar in conocimiento.normalizar(aprobados) or lugar in conocimiento.normalizar(paso["di"]),
                            f"{ctx}: lugar inventado {lugar}")

    def _via(self, paso, t, proveedor, ctx):
        via = paso.get("via")
        if via == "reglas":
            self.assertEqual(t["llamadas"], 0, ctx)
            return
        if via != "modelo":
            return
        if proveedor == "ninguno":
            self.assertEqual(t["llamadas"], 0, ctx)
        else:
            self.assertGreaterEqual(t["llamadas"], 1, f"{ctx}: debía ir al modelo")
            self.assertIn("DATOS_EMPRESA", t["usuario_modelo"] or "", ctx)
        if proveedor in ("nube_caida", "local_caido"):
            self.assertEqual(t["origen"], "respaldo", ctx)
            self.assertEqual(t["motivo"], "no_disponible", ctx)
        if paso.get("idea_sin_detalle") and proveedor in SIN_MODELO:
            self.assertEqual(t["reply"], IDEA_SIN_DETALLE, ctx)
        if proveedor in CON_MODELO and "?" in paso["di"]:
            self.assertEqual(t["origen"], ORIGEN_MODELO[proveedor], ctx)
            self.assertTrue(motor.es_frase_modelo(t["reply"]), ctx)

    def _dato(self, paso, t, proveedor, ctx):
        idents = paso.get("dato")
        if not idents:
            return
        idents = (idents,) if isinstance(idents, str) else tuple(idents)
        ident = idents[0]
        aprobado = estado_de(ident) == conocimiento.APROBADO
        textos = [x for i in idents for x in textos_aprobados(i)]
        if proveedor in CON_MODELO and paso.get("via") == "modelo":
            datos = motor.datos_empresa(t["usuario_modelo"]).get("datos") or []
            if aprobado:
                self.assertTrue(any(d in textos or any(d in x for x in textos) for d in datos),
                                f"{ctx}: el modelo debía recibir el dato aprobado {ident}")
            else:
                self.assertEqual(t["motivo"], duda_segura.MOTIVO_SIN_DATO, f"{ctx}: debía quedar anotada")
            return
        if aprobado:
            self.assertTrue(any(x in t["reply"] for x in textos), f"{ctx}: debía dar el dato aprobado {ident}")
        else:
            self.assertTrue(duda_segura.es_respaldo(t["reply"]), f"{ctx}: debía dar el respaldo cálido")
            self.assertEqual(t["origen"], "respaldo", ctx)

    def _anotadas(self, guion, cliente, proveedor):
        from apps.chatbot.conversaciones import preguntas_sin_responder
        sesion = ChatSession.objects.get(session_id=cliente.session_id)
        anotadas = preguntas_sin_responder(sesion)
        for paso in guion["turnos"]:
            ident = paso.get("dato")
            ident = ident[0] if isinstance(ident, tuple) else ident
            if ident and estado_de(ident) == conocimiento.POR_CONFIRMAR:
                self.assertIn(paso["di"], anotadas, f"{guion['id']} {proveedor}: pregunta sin anotar")

    def test_guiones_de_conocimiento(self):
        filas = []
        for guion in GUIONES_CONOCIMIENTO:
            for proveedor in CON_MODELO + SIN_MODELO:
                with self.subTest(guion=guion["id"], proveedor=proveedor):
                    cliente = self.correr(guion, proveedor)
                    filas.append((guion, proveedor, cliente.turnos))
        type(self).resultados = filas

    def test_al_menos_diez_guiones_nuevos(self):
        self.assertGreaterEqual(len(GUIONES_CONOCIMIENTO), 10)


# ---------------------------------------------------------------------------
# 9c. Modelo local: ENTENDIMIENTO_LOCAL True / False
# ---------------------------------------------------------------------------
class ModeloLocalTests(TestCase):
    PREGUNTA = "Solo prestan sus servicios en Popaán?"

    def test_activo_por_defecto_con_local(self):
        with override_settings(LLM_PROVEEDOR="local", ENTENDIMIENTO_CON_MODELO=True):
            self.assertTrue(em.activo())
            self.assertEqual(em.proveedor_activo(), llm_cliente.PROVEEDOR_LOCAL)
        with override_settings(LLM_PROVEEDOR="ninguno", ENTENDIMIENTO_CON_MODELO=True):
            self.assertFalse(em.activo())

    def test_local_activo_usa_instrucciones_cortas_json_y_origen_modelo_local(self):
        with motor.entorno("local_falso") as modelo:
            t = motor.Cliente(self, modelo).di(self.PREGUNTA)
            self.assertEqual(t["llamadas"], 1)
            self.assertEqual(t["origen"], "llm_local")
            self.assertIn(motor.RESPUESTA_FALSA, t["reply"])
            self.assertIn("DATOS_EMPRESA", t["usuario_modelo"])
            ultimo = ChatMessage.objects.filter(role="assistant").order_by("-id").first()
            self.assertIsNotNone(ultimo.duracion_ms)

    def test_local_apagado_no_llama_al_modelo(self):
        with motor.entorno("local_falso") as modelo, override_settings(ENTENDIMIENTO_LOCAL=False):
            self.assertFalse(em.activo())
            t = motor.Cliente(self, modelo).di(self.PREGUNTA)
            self.assertEqual(t["llamadas"], 0)
            self.assertTrue(any(x in t["reply"] for x in textos_aprobados("cobertura_popayan")))

    def test_plazo_vencido_da_respaldo_con_motivo_timeout(self):
        class Lento(motor.ModeloFalso):
            def llamar(self, sistema, usuario, **kwargs):
                self.llamadas += 1
                self.usuarios.append(usuario)
                raise llm_cliente.PlazoVencido("plazo de 12 s vencido")
        with motor.entorno("local_falso"):
            lento = Lento()
            em.fijar_cliente_local(lento)
            cliente = motor.Cliente(self, lento)
            t = cliente.di("¿son una empresa seria?")
            self.assertEqual(t["origen"], "respaldo")
            self.assertEqual(t["motivo"], "timeout")
            self.assertTrue(duda_segura.es_respaldo(t["reply"]))
            self.assertEqual(lento.llamadas, 1, "tras el plazo vencido no se llama a otro modelo")

    def test_plazo_por_defecto_doce_segundos(self):
        from django.conf import settings
        self.assertEqual(float(settings.LLM_LOCAL_TIMEOUT), 12.0)
        self.assertEqual(em.plazo_local(), 12.0)

    def test_nube_sin_cupo_cuenta_como_no_disponible(self):
        from apps.chatbot.engine import presupuesto_nube
        with motor.entorno("nube_falsa") as modelo, \
                patch.object(presupuesto_nube, "reservar", return_value=(None, "cupo_diario")):
            t = motor.Cliente(self, modelo).di("¿son una empresa seria?")
            self.assertEqual(t["llamadas"], 0)
            self.assertEqual(t["origen"], "respaldo")
            self.assertEqual(t["motivo"], "cupo")
            self.assertTrue(duda_segura.es_respaldo(t["reply"]))


# ---------------------------------------------------------------------------
# Base de conocimiento y búsqueda
# ---------------------------------------------------------------------------
class BaseConocimientoTests(SimpleTestCase):
    def test_estructura(self):
        ids = set()
        for e in conocimiento.entradas():
            with self.subTest(id=e.get("id")):
                # N16: sinonimos, palabras_excluyentes y respuesta_corta son opcionales.
                # N25: los servicios (srv_*) traen además nombre, que_incluye o sin_detalle y servicios_04.
                opcionales = {"pregunta_dueno", "sinonimos", "palabras_excluyentes", "respuesta_corta"}
                if e.get("tema") == conocimiento.TEMA_SERVICIO:
                    # N27: validado_arquitecto (fecha) en los textos validados por el arquitecto.
                    opcionales |= {"nombre", "que_incluye", "sin_detalle", "servicios_04", "validado_arquitecto"}
                self.assertEqual(set(e) - opcionales,
                                 {"id", "tema", "palabras_clave", "respuesta_aprobada", "estado", "fuente"})
                self.assertIn(e["estado"], (conocimiento.APROBADO, conocimiento.POR_CONFIRMAR))
                self.assertNotIn(e["id"], ids)
                ids.add(e["id"])
                if e["estado"] == conocimiento.POR_CONFIRMAR:
                    self.assertEqual(e["respuesta_aprobada"], "", "por confirmar: sin respuesta")
                    self.assertTrue(e.get("pregunta_dueno"))
                else:
                    self.assertTrue(e["respuesta_aprobada"])

    def test_textos_aprobados_iguales_a_la_fuente(self):
        """No se reescribe ningún texto del dueño. N16: también vale como fuente
        cada texto derivado de las respuestas del dueño del 6-dic-2026
        (docs/fuentes_p8_2026-12/respuestas_dueno_2026-12-06.md, líneas «- `id`: texto»).
        N25: las srv_* salen de docs/conocimiento_propuesto/servicios_borrador.json."""
        import re
        from pathlib import Path
        from apps.chatbot.engine.rules import conversation_manager as cm
        from apps.chatbot.engine.rules.knowledge_base import FAQ_BASE
        ruta = Path(conocimiento.__file__).resolve().parent / "data" / "faq_aprobada.json"
        faq = {p["id"]: p["respuesta"] for p in json.loads(ruta.read_text(encoding="utf-8"))["preguntas"]}
        base = {e["id"]: e["respuesta"] for e in FAQ_BASE}
        carpeta = Path(conocimiento.__file__).resolve().parents[3] / "docs" / "fuentes_p8_2026-12"
        dueno = {}
        # N17-A: también la segunda ronda; para un mismo id vale el texto de la segunda.
        for nombre in ("respuestas_dueno_2026-12-06.md", "respuestas_dueno_2026-12-06_segunda_ronda.md"):
            dueno.update({m.group(1): m.group(2) for m in re.finditer(
                r"^- `([a-z_]+)`: (.+?)  \(respuesta \d+\)$", (carpeta / nombre).read_text(encoding="utf-8"), re.M)})
        borrador = carpeta.parent / "conocimiento_propuesto" / "servicios_borrador.json"
        servicios = {b["respuesta_corta"] for b in json.loads(borrador.read_text(encoding="utf-8"))["entradas"]}
        for e in conocimiento.entradas():
            if e["estado"] != conocimiento.APROBADO:
                continue
            with self.subTest(id=e["id"]):
                fuentes = set(faq.values()) | set(base.values()) | {cm.AVISO_POLITICA_VIATICOS} | set(dueno.values())
                fuentes |= servicios  # N25: borrador de servicios aprobado
                self.assertIn(e["respuesta_aprobada"], fuentes)

    def test_buscar_tolera_tipeo_y_sinonimos(self):
        casos = {
            "Solo prestan sus servicios en Popaán?": "cobertura_popayan",
            "popayan?": "cobertura_popayan",
            "únicamente trabajan en la ciudad?": "cobertura_popayan",
            "hacen obras en Timbío?": "cobertura_popayan",
            "trabajan en el campo?": "cobertura_popayan",
            "¿hasta qué hora atienden?": "horario_atencion",
            "a que hora abren?": "horario_atencion",
            "¿dan garantia?": "garantia",
            "¿cuánto se demoran?": "duracion_obra",
            "y el plazo de la obra?": "duracion_obra",
            "¿son una empresa seria?": "seriedad_empresa",
            "son confiables?": "seriedad_empresa",
            "cuanto cobran x una visita": "visita_costo",
            "cobran viaticos?": "cobertura_viaticos",
        }
        for texto, ident in casos.items():
            with self.subTest(texto=texto):
                resultados = conocimiento.buscar_conocimiento(texto, k=2)
                self.assertTrue(resultados)
                self.assertEqual(resultados[0].entrada["id"], ident)
                self.assertTrue(all(isinstance(r.puntaje, float) for r in resultados))

    def test_sin_coincidencia(self):
        for texto in ("hola", "quiero hablar con un asesor", "cuanto vale pintar"):
            with self.subTest(texto=texto):
                self.assertIsNone(conocimiento.aprobada_fuerte(texto))

    def test_bloque_datos_empresa_maximo_220_tokens_y_solo_aprobadas(self):
        for texto in ("Solo prestan sus servicios en Popaán?", "trabajan en el campo y cobran viaticos?",
                      "¿son una empresa seria?", "garantia y precio fijo?"):
            with self.subTest(texto=texto):
                datos = conocimiento.bloque_datos_empresa(texto)
                self.assertLessEqual(len(datos), 2)
                total = llm_cliente.estimar_tokens(conocimiento.ENCABEZADO_DATOS, *datos)
                self.assertLessEqual(total, conocimiento.MAX_TOKENS_DATOS)

    def test_datos_empresa_va_en_la_parte_dinamica(self):
        estado = {"paso": "inicio", "DATOS_EMPRESA": {"nota": conocimiento.ENCABEZADO_DATOS, "datos": ["x"]}}
        sistema, usuario = em.armar_prompt(estado, "hola")
        self.assertNotIn("DATOS_EMPRESA", sistema)
        self.assertIn("DATOS_EMPRESA", usuario)
        self.assertLess(usuario.index("DATOS_EMPRESA"), usuario.index("mensaje_cliente"))

    def test_instrucciones_cortas_sin_cambios(self):
        texto = em.instrucciones("corta")
        self.assertNotIn("DATOS_EMPRESA", texto)
        self.assertLessEqual(llm_cliente.estimar_tokens(texto), 600)

    def test_corregir_tipeo_solo_con_coincidencia_fuerte(self):
        casos = {"holas": "hola", "otra vex": "otra vez", "Popaán": "popayan", "grasias": "gracias",
                 "kiero cotizar": "quiero cotizar", "buenas tardez": "buenas tardes",
                 "casa": "casa", "pintura": "pintura", "hola como estas": "hola como estas", "vex": "vex"}
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(conocimiento.corregir_tipeo(conocimiento.normalizar(texto)), esperado)

    def test_reglas_entienden_el_tipeo(self):
        from apps.chatbot.engine import ayuda_turno, idea_primero
        from apps.chatbot.engine.rules import regex_validators as rv
        self.assertTrue(rv.es_saludo("holas"))
        self.assertTrue(idea_primero.es_saludo_o_charla("holas"))
        self.assertTrue(rv.es_despedida("grasias"))
        self.assertTrue(ayuda_turno.no_entendio("otra vex"))
        self.assertFalse(rv.es_saludo("bola"))


# ---------------------------------------------------------------------------
# Respaldo cálido (Parte 6)
# ---------------------------------------------------------------------------
class RespaldoCalidoTests(SimpleTestCase):
    def test_tres_variantes_cortas_honestas_y_que_retoman(self):
        self.assertEqual(len(duda_segura.RESPALDOS), 3)
        for i, texto in enumerate(duda_segura.RESPALDOS):
            with self.subTest(i=i):
                completo = f"{texto} {duda_segura.CIERRES[i]}"
                self.assertLessEqual(motor.palabras(completo), MAX_PALABRAS)
                self.assertIn("equipo", texto)
                self.assertIn("anotada", texto)
                self.assertIn("obra" if i != 1 else "trabajo", duda_segura.CIERRES[i])
                self.assertNotIn("visita", completo.lower())
        self.assertNotIn("Ese dato no lo tengo a la mano", " ".join(duda_segura.RESPALDOS))

    def test_no_se_repiten(self):
        capa = {}
        vistas = [duda_segura.respaldo_calido(capa) for _ in range(6)]
        self.assertEqual(len(set(vistas[:3])), 3)
        for a, b in zip(vistas, vistas[1:]):
            self.assertNotEqual(a, b)

    def test_mismo_texto_que_la_respuesta_segura_del_modelo(self):
        self.assertEqual(tuple(em.RESPUESTAS_SEGURAS["pregunta_empresa"]), duda_segura.RESPALDOS)


class RespaldoEnConversacionTests(TestCase):
    def test_variantes_distintas_en_la_sesion(self):
        with motor.entorno("ninguno") as modelo:
            cliente = motor.Cliente(self, modelo)
            respuestas = [cliente.di(t)["reply"] for t in
                          # N16: el horario de atención ya está aprobado; se usa otra pregunta sin dato.
                          # N17-A: factura y duración ya están aprobadas.
                          ("¿tienen Instagram?", "¿los trabajadores tienen ARL?", "¿son una empresa seria?")]
        indices = [duda_segura.indice_respaldo(r) for r in respuestas]
        self.assertNotIn(None, indices, respuestas)
        self.assertEqual(len(set(indices)), 3, respuestas)


# ---------------------------------------------------------------------------
# Guardas (4b)
# ---------------------------------------------------------------------------
class GuardasTests(SimpleTestCase):
    APROBADOS = [textos_aprobados("cobertura_popayan")[0], textos_aprobados("garantia")[0]]

    def test_lugar_no_aprobado(self):
        self.assertEqual(em.motivo_guarda("Claro, trabajamos en Timbío y El Tambo.", mensaje="¿trabajan en Timbío?",
                                          aprobados=self.APROBADOS), "lugar_no_aprobado")
        self.assertIsNone(em.motivo_guarda("Sí, en Timbío también trabajamos.", mensaje="¿trabajan en Timbío?",
                                           aprobados=self.APROBADOS))
        self.assertIsNone(em.motivo_guarda("Hemos trabajado en Cali y Pereira.", mensaje="¿y fuera?",
                                           aprobados=self.APROBADOS))

    def test_garantia_solo_si_esta_aprobada(self):
        self.assertEqual(em.motivo_guarda("Sí, damos garantía sobre la mano de obra.", mensaje="¿dan garantía?",
                                          aprobados=[]), "promesa")
        self.assertIsNone(em.motivo_guarda("Sí, damos garantía sobre la mano de obra.", mensaje="¿dan garantía?",
                                           aprobados=self.APROBADOS))

    def test_cifras_y_plazos_inventados(self):
        self.assertIsNotNone(em.motivo_guarda("La obra tarda unas 3 semanas.", mensaje="¿cuánto se demoran?",
                                              aprobados=self.APROBADOS))
        self.assertIsNotNone(em.motivo_guarda("Aceptamos pago a 6 cuotas.", mensaje="¿formas de pago?",
                                              aprobados=self.APROBADOS))


class GuardaEnConversacionTests(TestCase):
    def test_descarte_del_validador_es_respaldo_y_usa_lo_aprobado(self):
        class Inventa(motor.ModeloFalso):
            def llamar(self, sistema, usuario, **kwargs):
                self.llamadas += 1
                self.usuarios.append(usuario)
                return json.dumps({"intencion": "pregunta_empresa", "accion": "responder_y_retomar",
                                   # N16: El Tambo y Silvia ya son zonas aledañas aprobadas.
                                   "respuesta": "Sí, también trabajamos en Leticia y Mitú.", "trabajo": None,
                                   "campo_corregido": None, "campos_desconocidos": []})
        with motor.entorno("local_falso"):
            inventa = Inventa()
            em.fijar_cliente_local(inventa)
            t = motor.Cliente(self, inventa).di("Solo prestan sus servicios en Popaán?")
        self.assertEqual(t["origen"], "respaldo")
        self.assertEqual(t["motivo"], "lugar_no_aprobado")
        self.assertNotIn("Leticia", t["reply"])
        self.assertTrue(any(x in t["reply"] for x in textos_aprobados("cobertura_popayan")), t["reply"])


# ---------------------------------------------------------------------------
# Ficha: preguntas sin responder (sin migración, desde los mensajes)
# ---------------------------------------------------------------------------
class FichaTests(TestCase):
    def test_preguntas_sin_responder_y_origen_en_la_transcripcion(self):
        from apps.chatbot.conversaciones import preguntas_sin_responder, transcripcion
        with motor.entorno("ninguno") as modelo:
            cliente = motor.Cliente(self, modelo)
            # N16: el horario de atención y las formas de pago ya están aprobados
            # (respuestas del dueño, 6-dic-2026); quedan sin dato la seriedad y la duración.
            # N17-A: la duración ya está aprobada; queda sin dato la seguridad social del personal.
            for texto in ("hola", "¿son una empresa seria?", "¿dan garantía?", "¿los trabajadores tienen ARL?"):
                cliente.di(texto)
        sesion = ChatSession.objects.get(session_id=cliente.session_id)
        self.assertEqual(preguntas_sin_responder(sesion), ["¿son una empresa seria?", "¿los trabajadores tienen ARL?"])
        etiquetas = {m["origen"] for m in transcripcion(sesion) if m["role"] == "assistant"}
        self.assertIn("Respaldo (sin modelo)", etiquetas)
        self.assertNotIn("Motor de reglas", etiquetas)
        motivos = set(ChatMessage.objects.filter(session=sesion, origen="respaldo")
                      .values_list("motivo_descarte", flat=True))
        self.assertEqual(motivos, {duda_segura.MOTIVO_SIN_DATO})

    def test_etiquetas_de_origen(self):
        etiquetas = dict(ChatMessage.Origen.choices)
        self.assertEqual(etiquetas["respaldo"], "Respaldo (sin modelo)")
        self.assertEqual(etiquetas["llm_local"], "Modelo local")
        self.assertNotIn("Motor de reglas", etiquetas.values())
