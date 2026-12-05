# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_sin_eco.py
# -----------------------------------------------------------------------------
# Parte 1 (dic-2026): NUNCA texto crudo del cliente dentro de una plantilla.
#   - PlantillasSinEcoTests recorre (con ast) todas las plantillas del motor
#     del chat (f-strings y .format en apps/chatbot/engine) y falla si una
#     interpola texto libre del cliente: variables como texto, frase, limpio,
#     mensaje, la idea o la descripción del cliente, o _a_segunda_persona().
#     Solo se permiten valores validados: nombres del catálogo, nombre y
#     ciudad validados, conteos y medidas.
#   - PERMITIDAS: las excepciones, cada una con su motivo (prompts para el
#     modelo, registros del log, el resumen de datos que el cliente revisa).
#     Agregar una excepción exige escribir por qué.
#   - SinEcoEnConversacionTests: conversaciones con texto libre (con el
#     modelo agotando el tiempo y sin modelo): ninguna respuesta repite 4
#     palabras seguidas del cliente (fuera de los nombres del catálogo) ni
#     trae asteriscos.
# =============================================================================
import ast
import re
from pathlib import Path

from django.test import SimpleTestCase, TestCase

from apps.chatbot.engine import lexico
from tests.guiones import motor

MOTOR = Path(__file__).resolve().parents[2] / "apps" / "chatbot" / "engine"

# Lo que delata texto libre del cliente dentro de una interpolación.
LIBRE = re.compile(
    r"\b(texto|frase|limpio|crudo|mensaje|message|texto_cliente|contado|detalles|descripcion_cliente|"
    r"idea_texto|resumen|pregunta_cliente)\b|_a_segunda_persona|\[\s*['\"]texto['\"]\s*\]|"
    r"get\(\s*['\"](texto|descripcion_cliente|idea)['\"]|resumen_necesidad|idea\.get\(\s*['\"]nombre|"
    r"previo(\.get\(|\[)\s*['\"]nombre")

# (archivo relativo a engine, función) -> por qué se permite.
PERMITIDAS = {
    ("rules/conversation_manager.py", "_contexto_para_asesor"):
        "contexto que se envía al modelo (enmascarado), no se le muestra al cliente",
    ("rules/conversation_manager.py", "resumen_necesidad"):
        "arma el texto de la necesidad para la ficha y el prompt; no es una plantilla de respuesta",
    ("idea_primero.py", "texto_tu_idea"):
        "resumen de la solicitud: el cliente revisa, entre comillas, lo que quedará guardado",
    ("rules/conversation_manager.py", "_contexto_paso"):
        "contexto que se envía al asesor (modelo), no se le muestra al cliente",
    ("rules/conversation_manager.py", "contexto_conversacion"):
        "contexto que se envía al asesor (modelo), no se le muestra al cliente",
    ("rules/conversation_manager.py", "_medida_o_no_se_en_fase3"):
        "solo la medida ya interpretada por el validador (números y unidades), no la frase",
    ("preguntas_turno.py", "_responder_precio"):
        "solo la medida ya interpretada por el validador (números y unidades), no la frase",
    ("glosario.py", "resaltar_terminos"):
        "enlaza términos del glosario dentro del texto del asistente; no usa texto del cliente",
    ("idea_primero.py", "_a_segunda_persona"):
        "la función misma; su uso en plantillas lo detecta esta prueba",
}
# Marcadores de una plantilla (constante) que esperan texto libre.
MARCADOR_LIBRE = re.compile(r"\{(texto|frase|limpio|idea|descripcion|mensaje)\}")


def _visible(nodo) -> bool:
    """¿La cadena tiene texto en español a la vista (no es solo un formato)?"""
    partes = []
    if isinstance(nodo, ast.JoinedStr):
        partes = [v.value for v in nodo.values if isinstance(v, ast.Constant) and isinstance(v.value, str)]
    elif isinstance(nodo, ast.Constant) and isinstance(nodo.value, str):
        partes = [re.sub(r"\{[^}]*\}", " ", nodo.value)]
    return len(re.findall(r"[a-záéíóúñ]{3,}", " ".join(partes), re.IGNORECASE)) >= 2


def interpolaciones_libres() -> list:
    """[(archivo, línea, función, expresión)] de plantillas con texto libre."""
    hallazgos = []
    for ruta in sorted(MOTOR.rglob("*.py")):
        rel = ruta.relative_to(MOTOR).as_posix()
        fuente = ruta.read_text(encoding="utf-8")
        arbol = ast.parse(fuente)
        padres = {}
        for nodo in ast.walk(arbol):
            for hijo in ast.iter_child_nodes(nodo):
                padres[hijo] = nodo

        def funcion(n):
            while n in padres:
                n = padres[n]
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    return n.name
            return ""

        def en_log(n):
            while n in padres:
                n = padres[n]
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and \
                        n.func.attr in ("info", "warning", "debug", "error", "exception"):
                    return True
            return False

        for nodo in ast.walk(arbol):
            # Plantillas constantes con un marcador de texto libre ("«{texto}»").
            if (isinstance(nodo, ast.Constant) and isinstance(nodo.value, str) and MARCADOR_LIBRE.search(nodo.value)
                    and _visible(nodo) and (rel, funcion(nodo)) not in PERMITIDAS):
                hallazgos.append((rel, nodo.lineno, funcion(nodo), nodo.value[:60]))
            # Pasar la frase del cliente a segunda persona es, siempre, para mostrarla.
            if (isinstance(nodo, ast.Call) and "_a_segunda_persona" in ast.unparse(nodo.func)
                    and (rel, funcion(nodo)) not in PERMITIDAS):
                hallazgos.append((rel, nodo.lineno, funcion(nodo), ast.unparse(nodo)[:60]))
            expresiones = []
            if isinstance(nodo, ast.JoinedStr) and _visible(nodo):
                expresiones = [v.value for v in nodo.values if isinstance(v, ast.FormattedValue)]
            elif (isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Attribute) and nodo.func.attr == "format"
                  and _visible(nodo.func.value)):
                expresiones = list(nodo.args) + [k.value for k in nodo.keywords]
                expresiones += [k for k in nodo.keywords if k.arg and LIBRE.search(k.arg)]
            for e in expresiones:
                codigo = ast.unparse(e) if isinstance(e, ast.AST) and not isinstance(e, ast.keyword) else \
                    f"{e.arg}=" if isinstance(e, ast.keyword) else ""
                if not LIBRE.search(codigo) or en_log(nodo):
                    continue
                if (rel, funcion(nodo)) in PERMITIDAS:
                    continue
                hallazgos.append((rel, nodo.lineno, funcion(nodo), codigo))
    return hallazgos


class PlantillasSinEcoTests(SimpleTestCase):

    def test_ninguna_plantilla_interpola_texto_del_cliente(self):
        hallazgos = interpolaciones_libres()
        self.assertEqual(hallazgos, [], "Plantillas con texto libre del cliente:\n" + "\n".join(
            f"  {a}:{l} ({f}) -> {c}" for a, l, f, c in hallazgos))

    def test_las_excepciones_tienen_motivo(self):
        for clave, motivo in PERMITIDAS.items():
            self.assertGreater(len(motivo), 20, clave)


# ---------------------------------------------------------------------------
# En conversación
# ---------------------------------------------------------------------------
FRASES_LIBRES = [
    "Más o menos cuanto presupuesto me llevará hacer una remodelacion de mi casa de dos pisos, las paredes",
    "QUiero que me expliques bien lo que me dijiste del presupuesto de las paredes de mi casa",
    "quiero arreglar la humedad que sale detrás del closet de mi cuarto",
    "tengo una idea de poner una pérgola de madera en la terraza del segundo piso",
    "cuánto me cobrarían por tumbar una pared entre la cocina y la sala",
    "me gustaría hacer una casita para el perro con techo de teja",
    "el baño de mi mamá tiene la tubería vieja y gotea por debajo del lavamanos",
    "cuanto vale pintar las paredes de la sala y el comedor de mi apartamento",
    "necesito reforzar la placa del segundo piso porque se ve agrietada",
    "quiero cambiar el piso del baño por uno que no sea resbaloso",
]


def _ventanas(texto: str, n: int = 4) -> set:
    palabras = re.findall(r"[a-z0-9ñ]+", lexico.normalizar(texto))
    return {" ".join(palabras[i:i + n]) for i in range(len(palabras) - n + 1)}


def _catalogo() -> set:
    ventanas = set()
    from apps.chatbot.engine.rules import idea_cliente
    for s in idea_cliente.catalogo_servicios().values():
        ventanas |= _ventanas(str(s.get("nombre") or ""))
    return ventanas


def eco(cliente: str, respuesta: str) -> set:
    """Ventanas de 4 palabras del cliente que aparecen en la respuesta (fuera
    de los nombres del catálogo)."""
    return (_ventanas(cliente) & _ventanas(respuesta)) - _catalogo()


class SinEcoEnConversacionTests(TestCase):

    def _correr(self, proveedor: str, previos: tuple):
        for frase in FRASES_LIBRES:
            with motor.entorno(proveedor) as modelo:
                cliente = motor.Cliente(self, modelo)
                for p in previos:
                    cliente.di(p)
                t = cliente.di(frase)
                ctx = f"{proveedor} {previos} «{frase}»: {t['reply']}"
                self.assertEqual(eco(frase, t["reply"]), set(), ctx)
                self.assertNotIn("*", t["reply"], ctx)

    def test_sin_eco_con_el_modelo_agotando_el_tiempo(self):
        self._correr("local_lento", ())
        self._correr("local_lento", ("quiero cotizar",))

    def test_sin_eco_sin_modelo(self):
        self._correr("ninguno", ())
        self._correr("ninguno", ("hola",))
