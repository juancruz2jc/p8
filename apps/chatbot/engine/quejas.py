# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/quejas.py
# -----------------------------------------------------------------------------
# CLASIFICADOR DE QUEJAS del chat (sin base de datos y sin modelo). Lo usan
# apps/chatbot/alertas.py (después de cada turno) y capa_intencion.py (para
# reconocer un reclamo a la empresa y abrir el contacto con una persona).
# - Tipos (TIPOS) y su definición: docs/alertas_conversacion.md.
# - Palabras: FRASES por tipo, ya normalizadas (minúsculas, sin tildes). Se
#   reconocen con errores de tipeo: letras repetidas ("lentooo"), abreviaturas
#   de chat (ABREVIATURAS) y palabras parecidas (PARECIDO, para palabras de 4
#   letras o más). "*" al final de una palabra = cualquier terminación;
#   "!" al final = esa palabra exacta (sin parecidos: "entiendo" no es
#   "entiende").
#   Entre las palabras de una frase pueden ir hasta 2 palabras de relleno
#   (RELLENO: "no ME ESTAS entendiendo").
# - Nivel: bajo, medio o alto (NIVEL_BASE por tipo; sube con palabras
#   fuertes, señales de comportamiento o una queja anterior en la sesión).
# - Señales de comportamiento (Senales): mensaje repetido, respuesta anterior
#   de respaldo, respuesta anterior de más de 10 s, rechazo del texto legal.
# - Frase nueva: agrégala en FRASES del tipo y un ejemplo en la prueba
#   (apps/chatbot/test_alertas.py, mínimo 8 variantes por tipo).
# Probar: python manage.py test apps.chatbot.test_alertas
# =============================================================================
"""Tipos de queja y su clasificación por palabras y señales."""

import difflib
import re
from dataclasses import dataclass
from typing import Optional

from .rules import intencion_turno as it
from .rules import regex_validators as rv

NO_ENTIENDE = "no_entiende"
REPITE = "repite"
OPCIONES = "opciones"
DATOS_O_TEXTOS = "datos_o_textos"
LENTO = "lento"
QUIERE_PERSONA = "quiere_persona"
PRECIO = "precio"
RECLAMO_EMPRESA = "reclamo_empresa"
OTRO = "otro"
TIPOS = (NO_ENTIENDE, REPITE, OPCIONES, DATOS_O_TEXTOS, LENTO, QUIERE_PERSONA, PRECIO, RECLAMO_EMPRESA, OTRO)
ETIQUETAS = {
    NO_ENTIENDE: "No entiende", REPITE: "Repite", OPCIONES: "Opciones y menús",
    DATOS_O_TEXTOS: "Datos o textos", LENTO: "Lento", QUIERE_PERSONA: "Quiere una persona",
    PRECIO: "Precio", RECLAMO_EMPRESA: "Reclamo a la empresa", OTRO: "Otro",
}

BAJO, MEDIO, ALTO = "bajo", "medio", "alto"
NIVELES = (BAJO, MEDIO, ALTO)
PESO_NIVEL = {"": 0, BAJO: 1, MEDIO: 2, ALTO: 3}
NIVEL_BASE = {RECLAMO_EMPRESA: ALTO, QUIERE_PERSONA: MEDIO}
# Si dos quejas tienen el mismo nivel, la sesión conserva la de este orden.
PRIORIDAD = (RECLAMO_EMPRESA, QUIERE_PERSONA, NO_ENTIENDE, REPITE, OPCIONES, LENTO, DATOS_O_TEXTOS, PRECIO, OTRO)
SEGUNDOS_LENTO = 10

PARECIDO = 0.8
RELLENO = {"me", "te", "le", "lo", "la", "el", "los", "las", "nos", "se", "estas", "esta", "estan", "nada", "bien",
           "ni", "siquiera", "ustedes", "usted", "tu", "que", "mucho", "muy", "tan", "todavia", "aun", "ya",
           "nunca", "jamas", "mas", "un", "una", "su", "mi", "y", "pues", "otra", "vez", "de", "del"}
ABREVIATURAS = {"q": "que", "k": "que", "ke": "que", "xq": "porque", "pq": "porque", "porq": "porque",
                "x": "por", "tb": "tambien", "tmb": "tambien", "d": "de", "pa": "para", "ud": "usted",
                "uds": "ustedes", "nd": "nada", "nada": "nada", "aki": "aqui", "aca": "aqui", "toy": "estoy",
                "ta": "esta", "tas": "estas", "bn": "bien", "msj": "mensaje", "cel": "celular", "n": "no", "kiero": "quiero",
                "kieren": "quieren", "kiere": "quiere", "aser": "hacer", "ase": "hace", "aora": "ahora",
                "nesesito": "necesito", "nececito": "necesito", "ablar": "hablar", "aber": "haber"}

# Reclamo "de obra": solo con una referencia a p8 (REFERENCIA_P8); si no,
# puede ser un trabajo nuevo ("el techo quedó mal hecho, quiero arreglarlo").
_RECLAMO_DE_OBRA = (
    "me quedaron mal", "quedo mal hecho", "quedo mal hecha", "trabajo mal hecho", "obra mal hecha",
    "mal hecho el trabajo", "dejaron sucio", "dejaron todo sucio", "dejaron tirado", "dejaron la obra",
    "abandonaron la obra", "lo que me hicieron", "lo que hicieron quedo", "quedo peor",
)
FRASES = {
    NO_ENTIENDE: (
        "no entiendes!", "no entiende!", "no entendiste!", "no entendio!", "no me entend*", "no me entiend*", "no capt*", "no comprend*", "no me comprend*",
        "no lee* lo que", "no analiz*", "no respond* lo que", "no me respond*", "no me contest*",
        "no contest* lo que", "respond* otra cosa", "sale con otra cosa", "nada que ver", "no tiene sentido",
        "no es lo que pregunt*", "no es lo que ped*", "no es lo que dij*", "eso no fue lo que dij*",
        "habla otro idioma", "no me escuch*", "no pone atencion", "lee bien",
    ),
    REPITE: (
        "ya te dij*", "ya le dij*", "ya lo dij*", "ya te lo dij*", "ya respond*", "ya conteste", "ya lo escrib*",
        "otra vez lo mismo", "otra vez la misma", "otra vez el mismo", "siempre lo mismo", "lo mismo y lo mismo",
        "repit*", "me vuelv* a pregunt*", "vuelv* a pregunt*", "pregunt* lo mismo", "de nuevo lo mismo",
        "cuantas veces", "como un loro", "disco rayado", "ya te habia dicho", "ya se lo habia dicho",
        "ya lo habia dicho",
    ),
    OPCIONES: (
        "tantas opciones", "muchas opciones", "demasiadas opciones", "ninguna opcion", "ninguna de esas",
        "ninguna me sirve", "no me sirve ninguna", "no quiero opciones", "no quiero menu*", "otra vez el menu",
        "mas opciones", "puros botones", "tantos botones", "los botones no", "el menu no", "dar vueltas",
        "dando vueltas", "doy vueltas", "me hace dar vueltas", "dar vueltas y vueltas", "estoy en un circulo",
        "no encuentro la opcion", "no aparece la opcion", "no sale la opcion", "no esta en las opciones",
        "deja de mostrarme opciones", "tanto menu", "sin tanto menu",
    ),
    DATOS_O_TEXTOS: (
        "para que quieren mis datos", "para que necesitan mis datos", "para que mis datos", "mucho dato",
        "muchos datos", "tantos datos", "tanto dato", "no quiero dar mis datos", "no voy a dar mis datos",
        "no doy mis datos", "por que piden tanto", "piden demasiado", "texto muy largo", "texto tan largo",
        "mucho texto", "tanto texto", "mucha letra", "tanta letra", "no voy a leer", "no leo todo eso",
        "muy largo", "no entiendo!", "no entendi!", "no entendi nada", "no entiendo que hacer", "no entiendo que tengo que hacer", "no se que hacer",
        "esta confuso", "muy confuso", "que es eso de autorizar", "no autorizo", "letra menuda",
    ),
    LENTO: (
        "muy lento", "lentisim*", "se demor*", "se tard*", "demora mucho", "tarda mucho", "demasiado lento",
        "que lentitud", "cuanto se demora", "por que tarda", "por que se demora", "se quedo pegad*",
        "se quedo pensando", "se colgo", "no carga", "no responde", "sigues ahi", "sigue ahi", "hay alguien",
        "aun estas ahi", "me dejaron esperando", "llevo rato esperando", "tanto tiempo esperando",
        "cuanto tiempo",
    ),
    QUIERE_PERSONA: (
        "no quiero hablar con un robot", "no quiero hablar con una maquina", "no quiero un robot",
        "no quiero un bot", "alguien de verdad", "una persona de verdad", "una persona real", "un humano",
        "persona humana", "hablar con alguien", "que me atienda alguien", "que me atienda una persona",
        "no con un bot", "no con una maquina", "pasame con alguien", "pasenme con alguien", "quiero un asesor ya",
        "eres un robot", "eres un bot", "maquina tonta", "robot tonto",
    ),
    PRECIO: (
        "muy caro", "carisim*", "demasiado caro", "que caro", "precio exagerad*", "precios exagerad*",
        "es un robo", "un abuso", "cobran mucho", "cobran demasiado", "no dan precio", "no me dan precio",
        "no me dicen cuanto", "no me dicen el precio", "no me dan el precio", "solo quiero el precio",
        "solo quiero saber cuanto", "tanto rodeo", "dime el precio", "por que no me dan precio",
        "sin precio", "me sale muy caro", "precio muy alto",
    ),
    RECLAMO_EMPRESA: (
        # Explícitos: siempre son un reclamo a la empresa.
        "quiero poner una queja", "quiero hacer un reclamo", "poner un reclamo", "hacer un reclamo",
        "presentar un reclamo", "tengo un reclamo", "tengo una queja", "queja formal", "reclamo formal",
        "hacer valer la garantia", "aplicar la garantia", "incumpl*",
        "no vinieron", "nunca vinieron", "no llegaron", "nunca llegaron", "no han venido", "nunca han venido",
        "no me han llamado", "nadie me ha llamado", "nadie me llamo", "nunca me llamaron",
        "no me han enviado la cotizacion", "no me llego la cotizacion", "nunca llego la cotizacion",
        "la cotizacion nunca llego", "me cobraron de mas", "me cobraron mas", "el maestro que mandaron",
        "los que mandaron", "el que mandaron", "la visita no llego", "no cumplieron", "me atendieron mal",
        "nunca me respondieron",
    ) + _RECLAMO_DE_OBRA,
}
RECLAMO_DE_OBRA = frozenset(_RECLAMO_DE_OBRA)
REFERENCIA_P8 = re.compile(r"\b(ustedes|p8|su empresa|su equipo|su gente|sus trabajadores|sus maestros|su maestro|"
                           r"los contrate|les contrate|contrate con|me hicieron ustedes|mandaron|enviaron|"
                           r"la empresa|el contratista de ustedes)\b")
# Palabras fuertes: el nivel sube a alto.
_FUERTE = re.compile(r"\b(pesim\w*|porqueria|basura|estafa\w*|ladron\w*|robo|abuso|mierda|hp|hijueputa|"
                     r"malpariad\w*|carajo|maldit\w*|inutil\w*|idiota|estupid\w*|tont\w|denuncia\w*|demanda\w*|"
                     r"superintendencia|abogad\w*|perdida de tiempo|harto|harta|aburrid\w)\b")
_PING = re.compile(r"^[¿\s]*(hola|alo+|hey|oye|oiga|holi|ey|sigue[sn]? ahi|hay alguien|me (oyes|lees|escuchas)|"
                   r"estas ahi)?\s*[?.!\s]*$")


def _es_ping(texto: str) -> bool:
    """"¿hola?", "??", "...", "sigues ahí": el cliente espera una respuesta."""
    limpio = rv.normalizar(texto or "").strip()
    return bool(limpio) and bool(_PING.match(limpio)) and ("?" in limpio or "..." in limpio
                                                           or re.search(r"ahi|alguien|oyes|lees|escuchas", limpio))


@dataclass
class Senales:
    """Señales de comportamiento del turno (las calcula alertas.py)."""
    mensaje_repetido: bool = False
    respaldo_anterior: bool = False
    respuesta_lenta: bool = False
    rechazo_legal: bool = False
    queja_previa: str = ""          # nivel de la queja más grave anterior en la sesión
    frustracion_nivel: int = 0      # lo que registró la capa de intención en este turno (1 a 3)
    frustracion_motivo: str = ""
    tipo_modelo: Optional[str] = None  # tipo_queja que dio el modelo (si es válido)
    queja_modelo: bool = False      # el modelo dijo que el mensaje es queja o reclamo


@dataclass
class Queja:
    tipo: str
    nivel: str
    fuente: str  # palabras | senal | modelo | capa

    @property
    def etiqueta(self) -> str:
        return ETIQUETAS.get(self.tipo, self.tipo)


# ---------------------------------------------------------------------------
# Normalización y coincidencia con errores de tipeo
# ---------------------------------------------------------------------------
def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes, sin signos, letras repetidas reducidas y
    abreviaturas de chat expandidas."""
    limpio = rv.normalizar(texto or "")
    limpio = re.sub(r"([a-z])\1{2,}", r"\1", limpio)  # "lentooo" -> "lento"
    limpio = re.sub(r"[^\w\s]", " ", limpio)
    palabras = [ABREVIATURAS.get(p, p) for p in re.findall(r"[a-z0-9]+", limpio)]
    return " ".join(palabras)


def _igual(palabra: str, patron: str) -> bool:
    if patron.endswith("!"):
        return palabra == patron[:-1]
    if patron.endswith("*"):
        raiz = patron[:-1]
        if palabra.startswith(raiz):
            return True
        return len(raiz) >= 4 and len(palabra) >= len(raiz) - 1 and difflib.SequenceMatcher(
            None, palabra[:len(raiz)], raiz).ratio() >= PARECIDO
    if palabra == patron:
        return True
    return (len(patron) >= 4 and abs(len(palabra) - len(patron)) <= 2
            and difflib.SequenceMatcher(None, palabra, patron).ratio() >= PARECIDO)


def _coincide_desde(palabras: list, i: int, patron: list) -> bool:
    if not patron:
        return True
    if i >= len(palabras):
        return False
    if _igual(palabras[i], patron[0]):
        j, saltos = i + 1, 0
        while True:
            if _coincide_desde(palabras, j, patron[1:]):
                return True
            if j < len(palabras) and palabras[j] in RELLENO and saltos < 2 and len(patron) > 1:
                j, saltos = j + 1, saltos + 1
                continue
            return False
    return False


def contiene(texto_norm: str, frase: str) -> bool:
    """¿La frase está en el texto (ya normalizado), con tolerancia?"""
    palabras = texto_norm.split()
    patron = frase.split()
    return any(_coincide_desde(palabras, i, patron) for i in range(len(palabras)))


def tipos_por_palabras(texto: str) -> list:
    """Tipos cuyas frases aparecen en el texto, en el orden de PRIORIDAD."""
    norm = normalizar(texto)
    if not norm:
        return []
    encontrados = []
    for tipo in PRIORIDAD:
        for frase in FRASES.get(tipo, ()):
            if contiene(norm, frase):
                if tipo == RECLAMO_EMPRESA and not _es_reclamo(norm, frase):
                    continue
                encontrados.append(tipo)
                break
    return encontrados


def _es_reclamo(norm: str, frase: str) -> bool:
    """Las frases explícitas siempre; las de obra, solo si hablan de p8."""
    if frase not in RECLAMO_DE_OBRA:
        return True
    return bool(REFERENCIA_P8.search(norm))


def es_reclamo_empresa(texto: str) -> bool:
    """Para la capa de intención: ¿el mensaje es un reclamo a la empresa?"""
    return RECLAMO_EMPRESA in tipos_por_palabras(texto)


# ---------------------------------------------------------------------------
# Clasificación del turno
# ---------------------------------------------------------------------------
_TIPO_DE_MOTIVO = {"confusion": DATOS_O_TEXTOS, "no_responde_lo_pedido": NO_ENTIENDE,
                   "menus_repetidos": OPCIONES, "molestia_fuerte": OTRO}


def subir(nivel: str, pasos: int = 1) -> str:
    return NIVELES[min(len(NIVELES) - 1, max(0, PESO_NIVEL.get(nivel, 1) - 1 + pasos))]


def mas_grave(a: Optional[tuple], b: Optional[tuple]) -> Optional[tuple]:
    """Entre dos (tipo, nivel), el más grave (nivel y luego PRIORIDAD)."""
    if not a or not a[0]:
        return b
    if not b or not b[0]:
        return a
    pa, pb = PESO_NIVEL.get(a[1], 0), PESO_NIVEL.get(b[1], 0)
    if pa != pb:
        return a if pa > pb else b
    return a if PRIORIDAD.index(a[0]) <= PRIORIDAD.index(b[0]) else b


def clasificar(texto: str, senales: Optional[Senales] = None) -> Optional[Queja]:
    """La queja del mensaje (tipo, nivel, fuente) o None si no es queja."""
    senales = senales or Senales()
    norm = normalizar(texto)
    if not norm and not senales.rechazo_legal and not _es_ping(texto):
        return None
    por_palabras = tipos_por_palabras(texto) if norm else []
    tipo, fuente = None, "palabras"
    if senales.tipo_modelo in TIPOS:
        tipo, fuente = senales.tipo_modelo, "modelo"
    elif por_palabras:
        tipo = por_palabras[0]
    elif senales.frustracion_nivel:
        tipo, fuente = _TIPO_DE_MOTIVO.get(senales.frustracion_motivo, OTRO), "capa"
    elif _es_ping(texto) and (senales.respuesta_lenta or senales.respaldo_anterior):
        tipo, fuente = LENTO if senales.respuesta_lenta else NO_ENTIENDE, "senal"
    elif senales.mensaje_repetido and len(norm) >= 2:
        tipo, fuente = NO_ENTIENDE, "senal"
    elif senales.rechazo_legal:
        tipo, fuente = DATOS_O_TEXTOS, "senal"
    elif senales.queja_modelo:
        tipo, fuente = OTRO, "modelo"
    elif norm and _FUERTE.search(norm):
        tipo = OTRO
    if tipo is None:
        return None
    nivel = NIVEL_BASE.get(tipo, BAJO)
    if senales.frustracion_nivel >= 3 or (norm and _FUERTE.search(norm)) or _gritos(texto):
        nivel = ALTO
    elif senales.frustracion_nivel == 2:
        nivel = mas_grave((tipo, nivel), (tipo, MEDIO))[1]
    signos = sum(bool(x) for x in (senales.mensaje_repetido, senales.respaldo_anterior,
                                   senales.respuesta_lenta and tipo == LENTO))
    if signos or senales.queja_previa:
        nivel = subir(nivel, 1)
    if tipo == DATOS_O_TEXTOS and fuente == "senal":
        nivel = BAJO  # rechazar el texto legal no es, por sí solo, una molestia
    return Queja(tipo=tipo, nivel=nivel, fuente=fuente)


def _gritos(texto: str) -> bool:
    """Mensaje escrito en mayúsculas sostenidas (8+ letras, 80 % o más en
    mayúscula), o "!!!"."""
    letras = [c for c in (texto or "") if c.isalpha()]
    mayusculas = sum(c.isupper() for c in letras)
    return (len(letras) >= 8 and mayusculas >= 0.8 * len(letras)) or "!!!" in (texto or "")


def pide_persona(texto: str) -> bool:
    """Petición de una persona (sin ser queja): la de la capa de intención."""
    return it.pide_humano(texto or "")
