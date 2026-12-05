# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/rules/perfiles.py
# -----------------------------------------------------------------------------
# PERFIL DEL CLIENTE (quién es) y PRIORIDAD ESTRATÉGICA (cuánto valor puede
# tener). Todo con reglas fijas: sin modelo de lenguaje.
# - Es otro eje que el "perfil" de la calificación (propietario, profesional,
#   empresa, explorando; ver rv.inferir_perfil y calificacion.py): ese suma
#   al puntaje; este NO cambia el puntaje ni ningún precio.
# - Palabra nueva para detectar un perfil: agrégala a PALABRAS_CLAVE (en
#   minúsculas y sin tildes; se compara con el texto normalizado).
# - Texto de la pregunta o de los botones: PREGUNTA_PERFIL / OPCIONES_PERFIL.
# - Umbrales de "oportunidad grande": OPORTUNIDAD_GRANDE_M2 y
#   OPORTUNIDAD_GRANDE_PRESUPUESTO en config/settings/base.py (None = la
#   regla no aplica). Los fija el dueño de p8.
# Probar: python manage.py test apps.chatbot.test_perfiles
# =============================================================================
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Optional

from .regex_validators import normalizar

# Mismos valores que ProjectInquiry.PerfilCliente (apps/portal/models.py).
PROPIETARIO_VIVIENDA = "propietario_vivienda"
PROPIETARIO_NEGOCIO = "propietario_negocio"
EMPRESA_PRIVADA = "empresa_privada"
ENTIDAD_PUBLICA = "entidad_publica"
INTERMEDIARIO = "intermediario"
POR_DEFINIR = "por_definir"
PERFILES = (PROPIETARIO_VIVIENDA, PROPIETARIO_NEGOCIO, EMPRESA_PRIVADA, ENTIDAD_PUBLICA, INTERMEDIARIO,
            POR_DEFINIR)

# Origen del perfil (ProjectInquiry.PerfilOrigen).
ORIGEN_PREGUNTADO = "preguntado"
ORIGEN_DETECTADO = "detectado"
ORIGEN_MANUAL = "manual"

PRIORIDAD_NORMAL = "normal"
PRIORIDAD_ALTA = "alta"
PERFILES_PRIORIDAD_ALTA = (EMPRESA_PRIVADA, ENTIDAD_PUBLICA)

# Se pregunta UNA sola vez, después del correo y antes del resumen, y solo si
# no se detectó antes en lo que escribió. Habla de la obra, no de la
# persona: la pregunta vieja ("¿cuál de estas opciones te describe mejor?")
# se retiró porque un cliente la leyó como trato distinto según quién fuera.
PREGUNTA_PERFIL = ("Para preparar bien la visita, ¿el trabajo es en tu casa, en un negocio, o es para "
                   "una empresa o una entidad? Puedes tocar una opción o escribirlo.")
# Los valores de los botones empiezan por "__" (como todos los botones del
# chatbot): así no pasan por el perfil del PUNTAJE (analizar_mensaje_cliente
# ignora lo que empieza por "__") y la respuesta no cambia la calificación.
PREFIJO_BOTON = "__perfil__"
SENTINEL_NO_DECIR = PREFIJO_BOTON + "no_decir"
OPCIONES_PERFIL = [
    {"label": "Mi casa o apartamento", "value": PREFIJO_BOTON + PROPIETARIO_VIVIENDA},
    {"label": "Mi negocio o local", "value": PREFIJO_BOTON + PROPIETARIO_NEGOCIO},
    {"label": "Una empresa", "value": PREFIJO_BOTON + EMPRESA_PRIVADA},
    {"label": "Una entidad pública", "value": PREFIJO_BOTON + ENTIDAD_PUBLICA},
    {"label": "Lo gestiono para otra persona", "value": PREFIJO_BOTON + INTERMEDIARIO},
    {"label": "Prefiero no decirlo", "value": SENTINEL_NO_DECIR},
]

# Palabras clave (español de Colombia), en minúsculas y sin tildes. Una
# expresión puede ser una frase; se busca como palabra completa. Si un texto
# trae palabras de DOS perfiles distintos es ambiguo: queda por_definir.
# Ojo con palabras cortas que son también palabras comunes ("ese", "sena"
# = seña): por eso van como "e.s.e" y "el sena".
PALABRAS_CLAVE = {
    PROPIETARIO_VIVIENDA: (
        "mi casa", "nuestra casa", "la casa donde vivo", "mi apartamento", "mi apto", "mi vivienda",
        "mi hogar", "donde vivo", "mi habitacion", "mi cuarto", "mi bano", "mi cocina", "mi terraza",
        "mi patio", "mi finca", "mi casa campestre",
    ),
    PROPIETARIO_NEGOCIO: (
        "mi negocio", "mi local", "nuestro local", "mi tienda", "mi almacen", "restaurante", "cafeteria",
        "panaderia", "peluqueria", "barberia", "drogueria", "ferreteria", "miscelanea", "consultorio",
        "mi oficina", "local comercial",
    ),
    EMPRESA_PRIVADA: (
        "empresa", "mi empresa", "nuestra empresa", "compania", "sas", "s.a.s", "ltda", "hotel", "bodega",
        "fabrica", "planta de produccion", "clinica", "centro comercial", "supermercado",
        "conjunto residencial", "conjunto cerrado", "edificio residencial", "propiedad horizontal",
        "colegio privado", "universidad privada", "cooperativa",
    ),
    ENTIDAD_PUBLICA: (
        "alcaldia", "gobernacion", "colegio publico", "escuela publica", "institucion educativa",
        "hospital", "e.s.e", "puesto de salud", "centro de salud", "batallon", "ejercito", "policia",
        "inpec", "carcel", "estacion de policia", "secretaria de", "ministerio", "entidad publica",
        "concejo municipal", "personeria", "registraduria", "icbf", "el sena", "universidad publica",
        "universidad del cauca", "junta de accion comunal",
    ),
    INTERMEDIARIO: (
        "inmobiliaria", "constructora", "arquitecto", "arquitecta", "ingeniero", "ingeniera",
        "maestro de obra", "contratista", "administrador", "administradora", "para un cliente",
        "tengo un cliente", "para otra persona", "para un tercero", "interventor", "interventoria",
    ),
}

# Respuestas cortas que solo valen como RESPUESTA a la pregunta (en una
# conversación cualquiera "casa" o "negocio" no dicen de quién es la obra).
RESPUESTAS_CORTAS = {
    PROPIETARIO_VIVIENDA: ("casa", "en mi casa", "apartamento", "apto", "vivienda", "hogar", "propia"),
    PROPIETARIO_NEGOCIO: ("negocio", "un negocio", "en un negocio", "local", "tienda", "comercio"),
    EMPRESA_PRIVADA: ("una empresa", "privada", "empresa privada", "para una empresa"),
    ENTIDAD_PUBLICA: ("entidad", "una entidad", "entidad publica", "publica", "del estado", "gobierno",
                      "para una entidad"),
    INTERMEDIARIO: ("otra persona", "un cliente", "para un cliente mio", "lo gestiono yo", "intermediario",
                    "soy el contratista", "soy el arquitecto"),
}
NO_DECIR = ("prefiero no decirlo", "prefiero no decir", "no quiero decir", "no se", "nose", "no importa",
            "ninguna", "ninguno", "otro", "otra cosa")


def _regex(frases) -> re.Pattern:
    return re.compile(r"\b(" + "|".join(re.escape(f) for f in sorted(frases, key=len, reverse=True)) + r")\b")


_REGEX_CLAVE = {perfil: _regex(frases) for perfil, frases in PALABRAS_CLAVE.items()}
_REGEX_CORTAS = {perfil: _regex(frases) for perfil, frases in RESPUESTAS_CORTAS.items()}


@dataclass(frozen=True)
class Deteccion:
    """Resultado de mirar un texto. `perfil` es None si no hubo señales o si
    fueron de más de un perfil (`ambiguo`). `senales` = perfiles vistos."""
    perfil: Optional[str]
    senales: tuple = ()
    palabras: tuple = ()

    @property
    def ambiguo(self) -> bool:
        return len(self.senales) > 1


def _buscar(texto: str, tablas: dict) -> tuple[set, list]:
    perfiles, palabras = set(), []
    for perfil, regex in tablas.items():
        for m in regex.finditer(texto):
            perfiles.add(perfil)
            palabras.append(m.group(1))
    return perfiles, palabras


def detectar_perfil(texto: str) -> Deteccion:
    """Perfil por palabras clave en texto libre. Una sola clase de señales
    -> ese perfil; ninguna o varias distintas -> None."""
    normalizado = normalizar(texto or "")
    if not normalizado:
        return Deteccion(None)
    perfiles, palabras = _buscar(normalizado, _REGEX_CLAVE)
    senales = tuple(sorted(perfiles))
    return Deteccion(senales[0] if len(senales) == 1 else None, senales, tuple(palabras))


def mapear_respuesta(texto: str) -> str:
    """Respuesta a PREGUNTA_PERFIL -> un perfil. Botón (valor exacto),
    respuesta corta ("en un negocio") o las mismas palabras clave. Si no
    se entiende o es ambigua, POR_DEFINIR: nunca se vuelve a preguntar."""
    valor = (texto or "").strip()
    if valor.startswith(PREFIJO_BOTON):
        valor = valor[len(PREFIJO_BOTON):]
        return valor if valor in PERFILES else POR_DEFINIR
    if valor in PERFILES:
        return valor
    normalizado = normalizar(valor)
    if not normalizado or re.sub(r"[^\w\s]", "", normalizado).strip() in NO_DECIR:
        return POR_DEFINIR
    perfiles, _ = _buscar(normalizado, _REGEX_CLAVE)
    cortas, _ = _buscar(normalizado, _REGEX_CORTAS)
    todos = perfiles | cortas
    return todos.pop() if len(todos) == 1 else POR_DEFINIR


def acumular(estado: Optional[dict], texto: str) -> Optional[dict]:
    """Detección progresiva en la conversación: junta las señales de todos
    los mensajes. Devuelve el estado nuevo (o el mismo si no hubo nada):
    {"valor", "origen": "detectado", "senales": [...], "palabras": [...]}.
    Con señales de dos perfiles el valor queda POR_DEFINIR."""
    deteccion = detectar_perfil(texto)
    if not deteccion.senales:
        return estado
    estado = dict(estado or {"origen": ORIGEN_DETECTADO, "senales": [], "palabras": []})
    senales = sorted(set(estado.get("senales") or []) | set(deteccion.senales))
    palabras = list(estado.get("palabras") or [])
    palabras += [p for p in deteccion.palabras if p not in palabras]
    estado.update(senales=senales, palabras=palabras[:10],
                  valor=senales[0] if len(senales) == 1 else POR_DEFINIR)
    return estado


def _decimal(valor) -> Optional[Decimal]:
    if valor is None or valor == "":
        return None
    try:
        return Decimal(str(valor))
    except (InvalidOperation, ValueError):
        return None


def prioridad_estrategica(perfil: Optional[str], area_m2=None, presupuesto=None, *,
                          umbral_m2=None, umbral_presupuesto=None) -> str:
    """ALTA si el perfil es empresa privada o entidad pública, o si el área
    supera umbral_m2, o si el presupuesto supera umbral_presupuesto. Un
    umbral en None no aplica (el dueño aún no lo definió). Función pura."""
    if perfil in PERFILES_PRIORIDAD_ALTA:
        return PRIORIDAD_ALTA
    area, monto = _decimal(area_m2), _decimal(presupuesto)
    limite_area, limite_monto = _decimal(umbral_m2), _decimal(umbral_presupuesto)
    if limite_area is not None and area is not None and area > limite_area:
        return PRIORIDAD_ALTA
    if limite_monto is not None and monto is not None and monto > limite_monto:
        return PRIORIDAD_ALTA
    return PRIORIDAD_NORMAL


def presupuesto_de(presupuesto_cliente=None, total_con_materiales=None, total_solo_mano_obra=None):
    """Monto con el que se compara OPORTUNIDAD_GRANDE_PRESUPUESTO: el que
    registró el equipo (presupuesto_cliente) o, si no hay, el MÍNIMO del
    estimado del chatbot (con materiales, o solo mano de obra). Se usa el
    mínimo para no subir la prioridad por un estimado optimista."""
    if _decimal(presupuesto_cliente) is not None:
        return _decimal(presupuesto_cliente)
    for rango in (total_con_materiales, total_solo_mano_obra):
        if isinstance(rango, dict) and _decimal(rango.get("min")) is not None:
            return _decimal(rango["min"])
    return None
