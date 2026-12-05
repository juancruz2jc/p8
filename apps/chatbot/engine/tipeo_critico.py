# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/tipeo_critico.py
# -----------------------------------------------------------------------------
# ERRORES DE TIPEO EN PALABRAS CRÍTICAS (G27, B3). Un léxico PEQUEÑO de las
# palabras que cambian el rumbo de la conversación (precio, estimado,
# persona...). Sin modelo: funciona con el modelo caído («Dame un esstimado»
# en C27 fue al respaldo porque el detector no la reconoció).
# - corregir(texto) -> el texto NORMALIZADO (lexico.normalizar) con cada
#   palabra mal escrita cambiada por la del léxico:
#     palabra del léxico de 6 letras o más: hasta distancia 2;
#     de 5 letras: distancia 1; más cortas: nunca.
#   Distancia de edición con transposición («preico», «perosna» = 1). La
#   primera letra debe coincidir y la palabra debe tener 4 letras o más.
# - Nunca convierte una palabra común (PROTEGIDAS: «cuarto», «cuando»,
#   «personal», «precioso», «costa»...), una forma ya válida (INFLEXIONES:
#   «precios», «cuantas», «asesora») ni una palabra de obra del léxico de
#   servicios (lexico.buscar).
# La usan detalles_obra.normalizar (pide_estimado), preguntas_turno._norm
# (preguntas de precio) y meta_intencion.normalizar (pedir una persona).
# Agregar una palabra crítica: LEXICO. Si convierte algo que no debe:
# agrégala a PROTEGIDAS y a NO_TIPEO en tests/guiones/test_g27_conversacion.py.
# Probar: python manage.py test tests.guiones.test_g27_conversacion
# =============================================================================
"""Corrección de tipeo solo en palabras críticas (precio, estimado, persona)."""

from functools import lru_cache

from . import lexico

LEXICO = ("estimado", "presupuesto", "cotizacion", "precio", "cuanto", "costo", "valor", "asesor", "persona")
# Formas válidas de las palabras del léxico: se dejan como están.
INFLEXIONES = {
    "estimada", "estimados", "estimadas", "estimar", "estimo", "presupuestos", "presupuestar", "cotizaciones",
    "cotizar", "cotiza", "cotizame", "precios", "cuanta", "cuantos", "cuantas", "costos", "costar", "cuesta",
    "valores", "valer", "vale", "valen", "asesora", "asesores", "asesoras", "asesoria", "asesorar", "personas",
}
# Palabras comunes cercanas a una crítica que NO se tocan.
PROTEGIDAS = {
    "cuarto", "cuartos", "cuando", "cuento", "cuenta", "cuentan", "canto", "cuadro", "cuadros", "cuanto",
    "precioso", "preciosa", "preciso", "precisa", "precisos", "precisas", "presento", "presente", "prestamo",
    "personal", "persiana", "persianas", "pensado", "pensaba", "costa", "costas", "costado", "costados", "corto",
    "costal", "costales", "cosito", "calor", "color", "valla", "vallas", "vapor", "valle", "valiente", "valdosa",
    "asesino", "asesina", "preso", "presa", "presos", "estimacion", "estimulo", "cotidiano", "cotidiana", "costoso", "costosa",
}
MIN_LETRAS = 4


def _distancia(a: str, b: str, tope: int) -> int:
    """Distancia de edición con transposición (OSA), cortada en tope+1."""
    if abs(len(a) - len(b)) > tope:
        return tope + 1
    previa2 = None
    previa = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        actual = [i] + [0] * len(b)
        minimo = actual[0]
        for j, cb in enumerate(b, 1):
            costo = 0 if ca == cb else 1
            actual[j] = min(previa[j] + 1, actual[j - 1] + 1, previa[j - 1] + costo)
            if previa2 is not None and i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                actual[j] = min(actual[j], previa2[j - 2] + 1)
            minimo = min(minimo, actual[j])
        if minimo > tope:
            return tope + 1
        previa2, previa = previa, actual
    return previa[-1]


def _tope(palabra_lexico: str) -> int:
    n = len(palabra_lexico)
    return 2 if n >= 6 else (1 if n == 5 else 0)


@lru_cache(maxsize=4096)
def corregir_palabra(palabra: str) -> str:
    """La palabra del léxico que quiso escribir, o la misma palabra."""
    if (len(palabra) < MIN_LETRAS or palabra in LEXICO or palabra in INFLEXIONES or palabra in PROTEGIDAS
            or not palabra.isalpha()):
        return palabra
    mejor, distancia_mejor = palabra, None
    for critica in LEXICO:
        tope = _tope(critica)
        if not tope or critica[0] != palabra[0]:
            continue
        d = _distancia(palabra, critica, tope)
        if d <= tope and (distancia_mejor is None or d < distancia_mejor):
            mejor, distancia_mejor = critica, d
    if mejor != palabra and any(not c.tipeo for c in lexico.buscar(palabra)):
        return palabra  # una palabra de obra del léxico de servicios nunca se cambia
    return mejor


def corregir(texto: str) -> str:
    """El texto normalizado con las palabras críticas corregidas."""
    return " ".join(corregir_palabra(p) for p in lexico.normalizar(texto or "").split())


def corregir_normalizado(norm: str) -> str:
    """Igual que corregir() para un texto ya normalizado (sin volver a normalizar)."""
    return " ".join(corregir_palabra(p) for p in (norm or "").split())
