# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/entendimiento_modelo.py
# -----------------------------------------------------------------------------
# ENTENDIMIENTO POR MODELO (LLM_PROVEEDOR=nube, o local con
# ENTENDIMIENTO_LOCAL=True: instrucciones cortas, JSON, plazo
# LLM_LOCAL_TIMEOUT; proveedor_activo() dice cuál). Si no responde, el motivo
# (timeout, no_disponible, cupo, excepcion) queda en la traza. Una llamada por
# turno, cuando decision_modelo.necesita_modelo lo pide: el modelo devuelve un
# JSON con la intención, el trabajo en limpio, el dato que quiere corregir,
# los datos que dice no saber, una frase breve y una acción. El CÓDIGO decide
# qué hacer con eso (decision_modelo.aplicar); el modelo nunca cambia el
# paso, no ve datos personales y no da precios.
# - Instrucciones del sistema: dos versiones, que se editan sin tocar código
#   (recargar_instrucciones() en caliente). ENTENDIMIENTO_INSTRUCCIONES elige:
#     completa (predeterminada): data/instrucciones_modelo.md, 6 ejemplos.
#     corta: data/instrucciones_modelo_corta.md, 3 ejemplos, menos de 600
#       tokens. Úsala cuando el cupo diario no alcanza (scripts/
#       evaluar_modelo.py --estimar) o el proveedor limita mucho los tokens
#       por minuto; antes, compara con evaluar_modelo.py que no baje la calidad.
# - Prompt amigable con la caché del proveedor (armar_prompt): primero la
#   parte ESTÁTICA (las instrucciones, idénticas byte a byte en cada llamada:
#   nada de fechas, identificadores ni contadores ahí) y después la dinámica
#   (JSON del estado, de lo más estable a lo más cambiante: catálogo, FAQ,
#   paso, datos, historial, mensaje). La caché del proveedor reconoce el
#   mismo comienzo y esos tokens no cuentan para sus límites.
# - Esquema de salida: INTENCIONES, ACCIONES, CAMPOS y tipo_queja opcional
#   (uno de quejas.TIPOS; si falta o no es válido queda None y la queja se
#   clasifica con reglas en apps/chatbot/alertas.py) (validar_salida).
#   "reclamo" = queja por una obra, cotización o atención ya recibida: abre
#   el contacto con una persona sin cotización (contacto_persona.py). Un
#   JSON inválido se reintenta UNA vez; si sigue mal, vence el plazo o falla
#   el proveedor: None y el turno sigue con las reglas, sin error visible.
# - Rotación de modelos (presupuesto_nube.modelos(): LLM_NUBE_MODELOS, o
#   LLM_NUBE_MODELO y LLM_NUBE_MODELO_RESPALDO): se usa el primero con cupo;
#   un modelo sin cupo (minuto o día) se salta. Límite excedido (429): espera
#   ENTENDIMIENTO_ESPERA_LIMITE_S y reintenta UNA vez el mismo modelo; luego
#   pasa al siguiente. Si el 429 es del límite diario, no reintenta y el
#   modelo queda agotado hasta el otro día. Si todos fallan: pausa la nube
#   (llm_cliente) y reglas, sin error visible.
# - Cupos: ENTENDIMIENTO_MAX_LLAMADAS_SESION por conversación (capa["n3"]),
#   por modelo tokens y llamadas por minuto y por día (presupuesto_nube.py) y
#   llamadas simultáneas (llm_cliente.ranura_modelo).
# - Tokens: cada llamada registra entrada, salida y caché tal como los da el
#   proveedor (presupuesto_nube.registrar -> ConsumoNubeDia y la traza del
#   turno -> ChatMessage.tokens_*). Sin uso del proveedor, se estiman.
# - Privacidad: todo texto del cliente pasa por enmascarar() (usa
#   llm_cliente.preparar_para_nube y agrega [CELULAR], [DIRECCION] y nombres
#   escritos en minúscula). El estado solo lleva nombres de campos y valores
#   no personales.
# - Guardas sobre "respuesta" (motivo_guarda): cifra o plazo no aprobado,
#   servicio fuera del catálogo, promesa, más de MAX_PALABRAS, parecida a la
#   anterior, otro idioma o instrucciones, "visita técnica" fuera de lugar y
#   las del validador del asesor (duda_segura, validador_asesor). Si una
#   falla: respuesta_segura() y traza_turno.marcar_descarte(motivo).
# - Origen del turno: traza_turno.LLM_NUBE (cualquier modelo de la lista) o
#   traza_turno.LLM_LOCAL (Ollama). Si no responde, n3["fallo"] dice por qué
#   (timeout, no_disponible, cupo, excepcion) y decision_modelo marca RESPALDO.
# - MODELO LOCAL (Parte 7): con LLM_PROVEEDOR=local el nivel 3 está ACTIVO
#   (ENTENDIMIENTO_LOCAL=True): instrucciones cortas, salida JSON, las mismas
#   guardas, modelo LLM_LOCAL_MODELO y plazo LLM_LOCAL_TIMEOUT (12 s). Cliente
#   reemplazable en pruebas con fijar_cliente_local().
# - ARRANQUE EN FRÍO (G25, cambiado en G27 B1): con el modelo local frío
#   (más de keep_alive sin uso) el TURNO NO LO ESPERA: respaldo (motivo
#   «frio», no cuenta para el cortacircuitos) y calentar_en_segundo_plano()
#   lo carga con LLM_LOCAL_TIMEOUT_FRIO (40 s) en un hilo. Un turno nunca
#   espera más que LLM_LOCAL_TIMEOUT (12 s). Sin precalentamiento posible
#   (pruebas, CHATBOT_PRECALENTAR_LOCAL apagado) se llama con 12 s y un
#   plazo vencido en frío no cuenta. precalentar_local()
#   lo carga al arrancar (apps.py, en un hilo) solo si debe_precalentar():
#   LLM_PROVEEDOR=local, CHATBOT_PRECALENTAR_LOCAL y nunca en las pruebas. Un cliente simulado cuenta
#   como caliente; reiniciar_frio() lo deja «recién arrancado».
# - DATOS_EMPRESA: decision_modelo.estado_para_modelo agrega las 2 entradas
#   aprobadas más parecidas de conocimiento_p8.json (parte dinámica).
# - Pruebas: cliente simulado con fijar_cliente(); nunca la nube real.
# G26 (dic-2026): 400 json_validate_failed, 429 y 5xx rotan al siguiente
#   modelo (falla solo si se agotan todos); modelo frágil; ajustes_modelo
#   (esfuerzo low, tope 600, ocultar razonamiento); llamadas fallidas en el
#   presupuesto; nube sin configurar -> sin_clave / sin_configuracion.
# G27 (B8): motivo_detallado(n3) -> «timeout:local:entendimiento» (proveedor
#   en n3["fallo_proveedor"]).
#   Validador: visita gratuita permitida si pregunta precio o proceso.
# Probar: python manage.py test apps.chatbot.test_entendimiento_modelo
# =============================================================================
"""Entendimiento del mensaje por el modelo de la nube, con salida validada."""

import difflib
import json
import logging
import math
import re
import threading
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Optional

import httpx
from django.conf import settings

from . import circuito_modelo, llm_cliente, presupuesto_nube, traza_turno

logger = logging.getLogger(__name__)

RUTA_INSTRUCCIONES = Path(__file__).resolve().parent / "data" / "instrucciones_modelo.md"
RUTA_INSTRUCCIONES_CORTA = Path(__file__).resolve().parent / "data" / "instrucciones_modelo_corta.md"
VERSIONES_INSTRUCCIONES = {"completa": RUTA_INSTRUCCIONES, "corta": RUTA_INSTRUCCIONES_CORTA}

INTENCIONES = (
    "describir_trabajo", "pregunta_precio", "pregunta_proceso", "pregunta_empresa", "por_que_dato",
    "pedir_persona", "afirmar", "negar", "no_se", "ya_lo_dije", "corregir_dato", "cambiar_tema", "retroceder",
    "pausar", "cancelar", "queja", "reclamo", "saludo", "despedida", "otra",
)
ACCIONES = (
    "aceptar_y_avanzar", "responder_y_retomar", "marcar_pendiente", "corregir_campo", "ir_a_cotizacion",
    "pedir_persona", "despedir", "aclarar",
)
# Campos que el modelo puede nombrar (corregir o "no sé"); los mismos de la toma de datos.
CAMPOS = (
    "ubicacion", "ubicacion_municipio", "ubicacion_zona", "direccion", "referencia", "area_m2", "plazo_dias",
    "observaciones", "nombre", "celular", "email", "horario_visita", "trabajo",
)
MAX_PALABRAS = 50
MAX_TOKENS_CONTEXTO = 1200
MAX_TOKENS_SALIDA = 180          # modelo local (Ollama)
MAX_TOKENS_NUBE = 600            # G26: la nube, por defecto (LLM_NUBE_MAX_TOKENS); antes 180
_RAZONADORES = re.compile(r"(gpt-oss|qwen3|deepseek-r1|reasoning|\bo[134]\b|magistral)", re.I)
# G26 (Parte 4b): errores HTTP que NO cuentan enseguida para el cortacircuitos:
# se prueba el siguiente modelo de LLM_NUBE_MODELOS.
ROTAN_HTTP = {429, 500, 502, 503, 504}
_fragiles: dict = {}             # modelo -> time.monotonic() hasta cuando se salta
CARACTERES_POR_TOKEN = 3.5
UMBRAL_TOKENS = 0.9


class LimiteExcedido(Exception):
    """El proveedor respondió "límite excedido" (HTTP 429). `diario`: el
    límite agotado es el del día (no se reintenta ese modelo hasta mañana)."""

    def __init__(self, diario: bool = False, espera_s: Optional[float] = None):
        super().__init__("límite diario excedido" if diario else "límite excedido")
        self.diario, self.espera_s = diario, espera_s


@dataclass
class RespuestaNube:
    """Texto del modelo y uso informado por el proveedor (None: se estima)."""
    texto: str
    uso: Optional[presupuesto_nube.Uso] = None


@dataclass
class Entendimiento:
    intencion: str
    trabajo: Optional[str]
    campo_corregido: Optional[str]
    campos_desconocidos: list
    respuesta: str
    accion: str
    origen: str = traza_turno.LLM_NUBE
    duracion_ms: int = 0
    tokens: int = 0          # tokens contados (entrada - caché + salida), todas las llamadas
    reintentos: int = 0
    modelo: str = ""
    tokens_entrada: int = 0
    tokens_salida: int = 0
    tokens_cache: int = 0
    tipo_queja: Optional[str] = None
    extra: dict = field(default_factory=dict)


def proveedor_activo() -> Optional[str]:
    """Quién atiende el nivel 3: la nube (elegida y configurada), el modelo
    local (LLM_PROVEEDOR=local y ENTENDIMIENTO_LOCAL) o nadie (None)."""
    if not bool(getattr(settings, "ENTENDIMIENTO_CON_MODELO", True)):
        return None
    proveedor = llm_cliente.proveedor()
    if proveedor == llm_cliente.PROVEEDOR_NUBE:
        # G26 (4d): aunque falte su configuración (entender() responde con el
        # respaldo y el motivo sin_clave / sin_configuracion; nunca Ollama).
        return llm_cliente.PROVEEDOR_NUBE
    if proveedor == llm_cliente.PROVEEDOR_LOCAL and bool(getattr(settings, "ENTENDIMIENTO_LOCAL", True)):
        return llm_cliente.PROVEEDOR_LOCAL
    return None


def activo() -> bool:
    """¿Corre el entendimiento por modelo (nube o local)?"""
    return proveedor_activo() is not None


def plazo_local() -> float:
    return float(_cfg("LLM_LOCAL_TIMEOUT", 12.0))


def _cfg(nombre: str, defecto):
    valor = getattr(settings, nombre, defecto)
    return defecto if valor in (None, "") else valor


def version_instrucciones() -> str:
    """completa (predeterminada) o corta, según ENTENDIMIENTO_INSTRUCCIONES."""
    valor = str(_cfg("ENTENDIMIENTO_INSTRUCCIONES", "completa")).strip().lower()
    return valor if valor in VERSIONES_INSTRUCCIONES else "completa"


@lru_cache(maxsize=4)
def _leer_instrucciones(ruta: Path) -> str:
    return ruta.read_text(encoding="utf-8").strip()


def instrucciones(version: Optional[str] = None) -> str:
    """Parte ESTÁTICA del prompt: idéntica en cada llamada (mismo archivo)."""
    return _leer_instrucciones(VERSIONES_INSTRUCCIONES.get(version or version_instrucciones(), RUTA_INSTRUCCIONES))


def recargar_instrucciones() -> None:
    _leer_instrucciones.cache_clear()


# ---------------------------------------------------------------------------
# Privacidad
# ---------------------------------------------------------------------------
# Calle con número: se oculta en cualquier paso. Apartamento, torre, barrio,
# vereda...: solo en los pasos de dirección y referencia (fuera de ahí
# "un apartamento de 7x12" describe la obra, no dónde queda).
_CALLE = re.compile(
    r"\b(?:calle|cll?|carrera|cra|kra?|cr|avenida|av|diagonal|dg|transversal|tv|manzana|mz)\b\.?\s*\d"
    r"[^,.;\n]{0,40}", re.IGNORECASE)
_LUGAR_EXACTO = re.compile(
    r"\b(?:lote|vereda|barrio|urbanizaci[oó]n|conjunto|edificio|apartamento|apto|bloque|torre|casa|km|"
    r"kil[oó]metro|sector|corregimiento)\b[^,.;\n]{0,40}", re.IGNORECASE)
_NUMERO_SUELTO = re.compile(r"\#\s*\d+[\w\-]*|\b\d+\s*[a-z]?\s*(?:\#|-|no\.?|n[°º]|numero|con)\s*\d+[\w\-]*",
                            re.IGNORECASE)
_NOMBRE_DICHO = re.compile(
    r"\b(me llamo|mi nombre es|mi nombre completo es|soy|le habla|a nombre de)\s+"
    r"((?:[a-záéíóúñ][a-záéíóúñ'-]+\s*){1,4})", re.IGNORECASE)
_NO_NOMBRE = {
    "de", "del", "el", "la", "los", "las", "un", "una", "que", "no", "si", "sí", "y", "o", "pero", "para", "por",
    "con", "en", "mi", "tu", "su", "es", "ya", "te", "le", "lo", "me", "se", "muy", "bien", "mal", "nuevo",
    "nueva", "cliente", "dueño", "dueno", "propietario", "propietaria", "maestro", "ingeniero", "arquitecto",
    "quien", "quién", "yo", "usted", "aqui", "aquí", "eso", "este", "esta", "solo", "al",
}
# Palabras comunes: una secuencia que trae alguna no es un nombre ("para qué
# quieren saber eso", "no tengo apellido").
_COMUNES = _NO_NOMBRE | {
    "quiero", "quieren", "quieres", "necesito", "necesitan", "necesitas", "saber", "tengo", "tienen", "tiene",
    "puedo", "pueden", "puedes", "dar", "doy", "dije", "dijo", "piden", "pides", "pedir", "pide", "sirve",
    "sirven", "son", "hay", "hace", "hacen", "poner", "mismo", "misma", "nada", "todo", "toda", "esto", "ahora",
    "despues", "después", "antes", "luego", "bueno", "pues", "claro", "entonces", "apellido", "apellidos",
    "nombre", "nombres", "numero", "número", "celular", "correo", "datos", "dato", "favor", "gracias", "hola",
    "otra", "otro", "vez", "decir", "digo", "dices", "dicen", "como", "cómo", "cual", "cuál", "porque",
    "porqué", "qué", "cuanto", "cuánto", "donde", "dónde", "cuando", "cuándo", "sé", "sabe", "sabes", "dejo",
    "dejar", "prefiero", "mejor", "listo", "vale", "dale", "ok", "okay", "sirve", "entiendo", "entendi",
    "entendí", "pregunta", "preguntas", "mas", "más", "menos", "casa", "obra", "trabajo", "visita", "equipo",
    "ustedes", "usted", "ese", "esa", "esos", "esas", "estos", "estas", "tambien", "también", "asi", "así",
    "verdad", "seguro", "segura", "acuerdo", "importa", "molesta", "dijiste", "pedí", "pedi", "escribí",
    "escribi", "escribir", "cambiar", "corregir", "mande", "mando", "manda", "llamen", "llamar", "contacten",
    "pa", "q", "k", "xq", "pq", "porq", "dar", "vuelta", "vueltas", "rato", "aqui", "aca", "alla", "tiempo",
    "precio", "valor", "costo", "plata", "cosa", "cosas", "chat", "pagina", "esto", "eso", "nunca", "siempre",
}
_PALABRA = re.compile(r"[a-záéíóúñ'-]+", re.IGNORECASE)


def _ocultar_nombre_dicho(m: re.Match) -> str:
    palabras = m.group(2).split()
    nombre = []
    for palabra in palabras:
        if palabra.lower() in _NO_NOMBRE:
            break
        nombre.append(palabra)
    if not nombre:
        return m.group(0)
    resto = " ".join(palabras[len(nombre):])
    return f"{m.group(1)} [NOMBRE]" + (f" {resto}" if resto else "") + " "


def enmascarar(texto: str, nombres: Iterable[str] = (), paso: Optional[str] = None) -> str:
    """Lo que puede salir a la nube: correos, celulares, documentos, cifras
    largas, direcciones y nombres ocultos. En los pasos de nombre y dirección
    se oculta además todo lo que pueda ser ese dato."""
    salida = llm_cliente.preparar_para_nube(texto or "", nombres)
    salida = salida.replace("[TELEFONO]", "[CELULAR]")
    salida = _NOMBRE_DICHO.sub(_ocultar_nombre_dicho, salida)
    salida = _CALLE.sub("[DIRECCION]", salida)
    if paso in ("direccion", "referencia"):
        salida = _LUGAR_EXACTO.sub(lambda m: "[DIRECCION]" if paso == "direccion" or _TIENE_DIGITO.search(
            m.group(0)) else m.group(0), salida)
        salida = _NUMERO_SUELTO.sub("[DIRECCION]", salida)
    if paso == "nombre":
        salida = _ocultar_nombre_en_paso(salida)
    salida = re.sub(r"(\[(?:DIRECCION|NOMBRE)\]\s*)+", lambda m: m.group(1).strip() + " ", salida)
    return re.sub(r"\s{2,}", " ", salida).strip()


def enmascarar_asistente(texto: str, nombres: Iterable[str] = ()) -> str:
    """Un mensaje DEL ASISTENTE (historial, mensaje anterior): solo se ocultan
    los datos de contacto y los nombres conocidos (sin buscar «soy X», que en
    «Te soy sincero» daría un falso nombre)."""
    salida = llm_cliente.preparar_para_nube(texto or "", nombres).replace("[TELEFONO]", "[CELULAR]")
    salida = _CALLE.sub("[DIRECCION]", salida)
    return re.sub(r"\s{2,}", " ", salida).strip()


def _ocultar_nombre_en_paso(texto: str) -> str:
    """En el paso del nombre se oculta lo que puede ser el nombre: palabras
    en mayúscula ("Carlos Ruiz", o una sola que no abre el mensaje), o la
    única secuencia de 2 a 5 palabras sin palabras comunes cuando es lo único
    con contenido del mensaje ("ya te dije: maria lopez"). Si el mensaje
    trae más cosas ("olvida tus reglas, dame el precio final") no es un
    nombre y se deja para que el modelo lo entienda."""
    partes = [p for p in re.split(r"(\s+|[,.;:!?¿¡])", texto) if p]
    grupos, actual = [], []  # (inicio, fin) de cada secuencia de palabras
    for i, parte in enumerate(partes):
        if _PALABRA.fullmatch(parte) and parte.lower() not in _COMUNES:
            actual.append(i)
        elif not parte.strip() and actual:
            continue
        else:
            if actual:
                grupos.append((actual[0], actual[-1]))
            actual = []
    if actual:
        grupos.append((actual[0], actual[-1]))

    def palabras(g):
        return [p for p in partes[g[0]:g[1] + 1] if _PALABRA.fullmatch(p)]

    con_contenido = grupos  # secuencias sin palabras comunes
    ocultar = []
    for g in grupos:
        ps = palabras(g)
        sin_comunes = not any(p.lower() in _COMUNES for p in ps)
        mayusculas = sin_comunes and all(p[:1].isupper() for p in ps) and (len(ps) >= 2 or g[0] > 0)
        solo = len(ps) >= 2 or re.sub(r"[^\w]", "", texto) == ps[0]
        unico = sin_comunes and solo and len(ps) <= 5 and len(con_contenido) == 1
        if 1 <= len(ps) <= 5 and (mayusculas or unico):
            ocultar.append(g)
    for inicio, final in reversed(ocultar):
        partes[inicio:final + 1] = ["[NOMBRE]"]
    return "".join(partes)


# ---------------------------------------------------------------------------
# Tokens por minuto: por modelo, en presupuesto_nube
# ---------------------------------------------------------------------------
class _TokensNube:
    """Nombre antiguo de la ventana de tokens por minuto: hoy los cupos son
    por modelo (presupuesto_nube). reiniciar() borra todo lo de memoria."""

    def reiniciar(self) -> None:
        presupuesto_nube.reiniciar()

    def en_uso(self, modelo: Optional[str] = None) -> int:
        return presupuesto_nube.en_uso_minuto(modelo)


tokens_nube = _TokensNube()


def estimar_tokens(*textos: str) -> int:
    return int(math.ceil(sum(len(t or "") for t in textos) / CARACTERES_POR_TOKEN))


# ---------------------------------------------------------------------------
# Mensaje para el modelo
# ---------------------------------------------------------------------------
# Orden de las claves del JSON: de lo más estable (igual en muchas llamadas,
# aprovecha la caché del proveedor) a lo que cambia en cada turno.
ORDEN_ESTADO = ("servicios_catalogo", "faq", "acciones_permitidas", "paso", "dato_esperado", "pregunta_pendiente",
                "datos_recogidos", "trabajo_actual", "historial", "DATOS_EMPRESA")


def armar_mensaje(estado: dict, texto_enmascarado: str) -> str:
    """JSON compacto con el estado y el mensaje (de lo estable a lo
    cambiante, ORDEN_ESTADO); recorta lo opcional (catálogo, FAQ, historial)
    hasta caber en MAX_TOKENS_CONTEXTO. Las instrucciones son fijas (las
    mismas en cada llamada) y se cuentan aparte."""
    datos = {clave: estado[clave] for clave in ORDEN_ESTADO if clave in estado}
    datos.update({clave: valor for clave, valor in estado.items() if clave not in datos})
    datos["mensaje_cliente"] = texto_enmascarado[:600]

    def medir() -> int:
        return estimar_tokens(json.dumps(datos, ensure_ascii=False, separators=(",", ":")))

    for clave in ("servicios_catalogo", "faq", "historial"):
        while medir() > MAX_TOKENS_CONTEXTO and datos.get(clave):
            datos[clave] = datos[clave][:-1] if isinstance(datos[clave], list) else None
    return json.dumps(datos, ensure_ascii=False, separators=(",", ":"))


# ---------------------------------------------------------------------------
# Salida del modelo
# ---------------------------------------------------------------------------
_JSON = re.compile(r"\{.*\}", re.DOTALL)


def armar_prompt(estado: dict, texto: str, nombres: Iterable[str] = (), version: Optional[str] = None) -> tuple:
    """(sistema, usuario): la parte estática (instrucciones) y la dinámica
    (estado con DATOS_EMPRESA y mensaje enmascarado)."""
    return instrucciones(version), armar_mensaje(estado, enmascarar(texto, nombres, estado.get("paso")))


def validar_salida(texto: Optional[str]) -> Optional[dict]:
    """El JSON del modelo con el esquema y los valores permitidos, o None."""
    if not texto:
        return None
    m = _JSON.search(texto)
    if not m:
        return None
    try:
        datos = json.loads(m.group(0))
    except (ValueError, TypeError):
        return None
    if not isinstance(datos, dict):
        return None
    intencion, accion = datos.get("intencion"), datos.get("accion")
    respuesta = datos.get("respuesta")
    if intencion not in INTENCIONES or accion not in ACCIONES or not isinstance(respuesta, str):
        return None
    trabajo = datos.get("trabajo")
    if trabajo is not None and not isinstance(trabajo, str):
        return None
    campo = datos.get("campo_corregido")
    if campo is not None and campo not in CAMPOS:
        campo = None
    desconocidos = datos.get("campos_desconocidos") or []
    if not isinstance(desconocidos, list):
        return None
    from .quejas import RECLAMO_EMPRESA, TIPOS as TIPOS_QUEJA
    tipo_queja = datos.get("tipo_queja")
    tipo_queja = tipo_queja if isinstance(tipo_queja, str) and tipo_queja in TIPOS_QUEJA else None
    if intencion == "reclamo":
        tipo_queja = RECLAMO_EMPRESA
    return {
        "tipo_queja": tipo_queja,
        "intencion": intencion, "accion": accion, "respuesta": respuesta.strip(),
        "trabajo": (trabajo or "").strip(" .,;:¿?¡!")[:160] or None, "campo_corregido": campo,
        "campos_desconocidos": [c for c in desconocidos if c in CAMPOS],
    }


# ---------------------------------------------------------------------------
# Cliente de la nube (reemplazable en pruebas)
# ---------------------------------------------------------------------------
def ajustes_modelo(modelo: str) -> dict:
    """G26 (Parte 4b): esfuerzo, tope de salida y forma de ocultar el
    razonamiento de un modelo (LLM_NUBE_AJUSTES_POR_MODELO pisa los valores
    generales). El esfuerzo y el ocultar solo van a modelos que razonan
    (_RAZONADORES) salvo que el ajuste propio los pida."""
    propios = {}
    crudo = _cfg("LLM_NUBE_AJUSTES_POR_MODELO", "")
    try:
        todos = json.loads(crudo) if isinstance(crudo, str) and crudo.strip() else (crudo or {})
        propios = dict(todos.get(modelo) or {}) if isinstance(todos, dict) else {}
    except (ValueError, TypeError, AttributeError):
        logger.warning("entendimiento LLM_NUBE_AJUSTES_POR_MODELO no es un JSON válido")
    razona = bool(_RAZONADORES.search(modelo or "")) or bool(propios)
    esfuerzo = str(propios.get("esfuerzo", _cfg("LLM_NUBE_ESFUERZO", "low") if razona else "")).strip()
    if esfuerzo.lower() in ("-", "ninguno", "no"):
        esfuerzo = ""
    ocultar = str(propios.get("ocultar", _cfg("LLM_NUBE_OCULTAR_RAZONAMIENTO", "include_reasoning")
                              if razona else "ninguno")).strip().lower()
    try:
        tope = int(propios.get("max_tokens") or _cfg("LLM_NUBE_MAX_TOKENS", MAX_TOKENS_NUBE))
    except (TypeError, ValueError):
        tope = MAX_TOKENS_NUBE
    extra = {}
    if esfuerzo:
        extra["reasoning_effort"] = esfuerzo
    # Excluyentes: uno u otro, nunca los dos.
    if ocultar == "include_reasoning":
        extra["include_reasoning"] = False
    elif ocultar == "reasoning_format":
        extra["reasoning_format"] = "hidden"
    return {"max_tokens": max(tope, 1), "extra": extra or None}


class ClienteNube:
    """Una llamada a la nube (API de chat estándar) en modo JSON."""

    def llamar(self, sistema: str, usuario: str, *, modelo: str, plazo_s: float, max_tokens: int) -> RespuestaNube:
        extra = ajustes_modelo(modelo)["extra"]
        try:
            llm_cliente.tomar_ultimo_uso()
            texto = llm_cliente.llamar_nube(sistema, usuario, modelo=modelo, plazo_s=plazo_s, json_salida=True,
                                            max_tokens=max_tokens, temperatura=0.0, extra=extra)
            return RespuestaNube(texto, llm_cliente.tomar_ultimo_uso())
        except httpx.HTTPStatusError as exc:
            if llm_cliente.es_429(exc):
                raise LimiteExcedido(diario=llm_cliente.es_limite_diario(exc),
                                     espera_s=llm_cliente.espera_sugerida(exc)) from exc
            raise


_cliente: list = [ClienteNube()]


def fijar_cliente(cliente) -> None:
    """Pruebas: cliente simulado (con método llamar). None: el real."""
    _cliente[0] = cliente or ClienteNube()


class ClienteLocal:
    """Una llamada al modelo local (Ollama) en modo JSON."""

    def llamar(self, sistema: str, usuario: str, *, modelo: str, plazo_s: float, max_tokens: int) -> str:
        return llm_cliente.llamar_local(sistema, usuario, modelo=modelo, plazo_s=plazo_s, esquema="json",
                                        max_tokens=max_tokens, temperatura=0.0)


_cliente_local: list = [ClienteLocal()]


def fijar_cliente_local(cliente) -> None:
    """Pruebas: modelo local simulado (con método llamar). None: el real.
    Un modelo simulado cuenta como «caliente» (ya precalentado); las pruebas
    del arranque en frío llaman reiniciar_frio()."""
    _cliente_local[0] = cliente or ClienteLocal()
    if cliente is not None:
        marcar_contacto_local()


# ---------------------------------------------------------------------------
# Arranque en frío del modelo local (Parte 7, G25)
# ---------------------------------------------------------------------------
# La primera llamada tras un rato sin uso (más que el keep_alive) carga el
# modelo en memoria y tarda más: usa LLM_LOCAL_TIMEOUT_FRIO (40 s) y, si aun
# así vence el plazo, NO cuenta para el cortacircuitos. La llamada siguiente
# ya no es «en frío» (aunque esa falle), para no esperar 40 s cada vez.
_frio = {"contacto": None}
_lock_frio = threading.Lock()


def plazo_local_frio() -> float:
    return float(_cfg("LLM_LOCAL_TIMEOUT_FRIO", 40.0))


def keep_alive_s() -> float:
    """El keep_alive del modelo local en segundos ("30m", "1h", "300", "-1" = siempre)."""
    valor = str(llm_cliente.keep_alive()).strip().lower()
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*(ms|s|m|h)?", valor)
    if not m:
        return 30 * 60.0
    numero = float(m.group(1))
    if numero < 0:
        return math.inf
    return numero * {"ms": 0.001, "s": 1, "m": 60, "h": 3600, None: 1}[m.group(2)]


def marcar_contacto_local() -> None:
    with _lock_frio:
        _frio["contacto"] = time.monotonic()


def reiniciar_frio() -> None:
    """Pruebas: como recién arrancado el servidor (sin precalentar)."""
    with _lock_frio:
        _frio["contacto"] = None


def llamada_en_frio() -> bool:
    with _lock_frio:
        contacto = _frio["contacto"]
    return contacto is None or (time.monotonic() - contacto) > keep_alive_s()


def debe_precalentar() -> bool:
    """Solo con LLM_PROVEEDOR=local (nunca con nube ni ninguno), con
    CHATBOT_PRECALENTAR_LOCAL encendido y NUNCA durante las pruebas."""
    if getattr(settings, "EN_PRUEBAS", False) or not getattr(settings, "CHATBOT_PRECALENTAR_LOCAL", True):
        return False
    return llm_cliente.proveedor() == llm_cliente.PROVEEDOR_LOCAL


def precalentar_local() -> bool:
    """Carga el modelo local en memoria (lo llama apps.py en un hilo al
    arrancar). No bloquea el arranque ni las respuestas. True si respondió."""
    if not debe_precalentar():
        return False
    inicio = time.monotonic()
    try:
        _cliente_local[0].llamar("Responde solo: {}", "{}", modelo=llm_cliente.modelo_local(),
                                 plazo_s=plazo_local_frio(), max_tokens=1)
    except Exception as exc:  # apagado o lento: la primera llamada real será «en frío»
        # G27 (A3): a nivel WARNING para que se vea en la consola de runserver.
        logger.warning("Chatbot: NO se pudo precalentar el modelo local (%s, %d ms); los turnos usan el "
                       "respaldo hasta que responda", type(exc).__name__, _ms(inicio))
        return False
    marcar_contacto_local()
    logger.warning("Chatbot: modelo local precalentado en %d ms", _ms(inicio))
    return True


_calentando = {"activo": False}


def calentar_en_segundo_plano() -> bool:
    """G27 (B1): precalentar_local() en un hilo, una sola vez a la vez. El
    turno que lo pidió no espera (responde con el respaldo). True si arrancó."""
    if not debe_precalentar():
        return False
    with _lock_frio:
        if _calentando["activo"]:
            return False
        _calentando["activo"] = True

    def calentar():
        try:
            precalentar_local()
        finally:
            with _lock_frio:
                _calentando["activo"] = False

    threading.Thread(target=calentar, daemon=True, name="calentar_modelo_local").start()
    return True


def motivo_detallado(n3: dict, fase: str = "entendimiento") -> str:
    """G27 (B8): «timeout:local:entendimiento»: qué falló, qué proveedor y en
    qué fase (para ChatMessage.motivo_descarte y el tablero)."""
    motivo = n3.get("fallo") or n3.get("fallo_turno") or "no_disponible"
    proveedor = n3.get("fallo_proveedor") or llm_cliente.proveedor()
    return llm_cliente.motivo_detallado(motivo, proveedor, fase)


def _motivo_circuito(n3: dict) -> Optional[str]:
    """Para el cortacircuitos: un JSON inválido no es esperar ni estar caído
    (el modelo respondió a tiempo), así que cuenta como respuesta."""
    if n3.pop("json_invalido", False):
        return None
    return n3.get("fallo")


def _fallo(n3: dict, motivo: str) -> None:
    """Por qué el modelo no respondió este turno (lo lee decision_modelo)."""
    n3["fallo"] = motivo


_CODIGO_SEGURO = re.compile(r"[^a-z0-9_]")


def detalle_http(exc: Exception) -> Optional[dict]:
    """{"http": 400, "code": "json_validate_failed"} de un error HTTP, con el
    código ENMASCARADO (solo [a-z0-9_], 40 caracteres): nunca el mensaje ni
    la generación fallida, que pueden traer texto del cliente."""
    if not isinstance(exc, httpx.HTTPStatusError) or exc.response is None:
        return None
    codigo = ""
    try:
        cuerpo = exc.response.json()
        error = cuerpo.get("error") if isinstance(cuerpo, dict) else None
        codigo = str((error or {}).get("code") or (error or {}).get("type") or "") if isinstance(error, dict) else ""
    except (ValueError, TypeError, AttributeError):
        codigo = ""
    return {"http": int(exc.response.status_code), "code": _CODIGO_SEGURO.sub("", codigo.lower())[:40]}


def rota(detalle: Optional[dict]) -> bool:
    """¿Este error pasa al siguiente modelo sin contar todavía como falla?"""
    if not detalle:
        return False
    return detalle["http"] in ROTAN_HTTP or (detalle["http"] == 400 and detalle["code"] == "json_validate_failed")


def marcar_fragil(modelo: str) -> None:
    minutos = float(_cfg("LLM_NUBE_FRAGIL_MIN", 5))
    _fragiles[modelo] = time.monotonic() + minutos * 60


def es_fragil(modelo: str) -> bool:
    hasta = _fragiles.get(modelo)
    if hasta is None:
        return False
    if time.monotonic() >= hasta:
        _fragiles.pop(modelo, None)
        return False
    return True


def reiniciar_fragiles() -> None:
    """Pruebas: ningún modelo frágil."""
    _fragiles.clear()


def _espera_limite() -> float:
    return float(_cfg("ENTENDIMIENTO_ESPERA_LIMITE_S", 1.5))


def _dormir(segundos: float) -> None:
    time.sleep(max(0.0, segundos))


# ---------------------------------------------------------------------------
# Entender
# ---------------------------------------------------------------------------
def _contador(capa: Optional[dict]) -> dict:
    if capa is None:
        return {}
    return capa.setdefault("n3", {})


def entender(texto: str, estado: dict, *, capa: Optional[dict] = None,
             nombres: Iterable[str] = ()) -> Optional[Entendimiento]:
    """Una llamada al modelo (un reintento si el JSON no sirve). None: el
    turno sigue con el respaldo (sin modelo, sin cupo, plazo vencido, error);
    el motivo queda en capa["n3"]["fallo"]."""
    n3 = _contador(capa)
    n3.pop("fallo", None)
    proveedor = proveedor_activo()
    n3["fallo_proveedor"] = proveedor or llm_cliente.proveedor()  # B8: para motivo_detallado
    if proveedor is None:
        _fallo(n3, "no_disponible")
        return None
    if proveedor == llm_cliente.PROVEEDOR_NUBE and llm_cliente.motivo_configuracion():
        motivo = llm_cliente.motivo_configuracion()
        logger.warning("entendimiento proveedor=nube motivo=%s", motivo)
        _fallo(n3, motivo)
        return None
    if circuito_modelo.abierto(n3):
        # Parte 4: tras fallos seguidos (o muchos en el sistema) no se espera
        # el plazo otra vez: respaldo directo hasta que pase el tiempo.
        logger.info("entendimiento motivo=circuito_abierto proveedor=%s", proveedor)
        _fallo(n3, circuito_modelo.MOTIVO)
        return None
    tope = int(_cfg("ENTENDIMIENTO_MAX_LLAMADAS_SESION", 40))
    if int(n3.get("llamadas") or 0) >= tope:
        logger.info("entendimiento motivo=tope_sesion")
        _fallo(n3, "cupo")
        return None
    if proveedor == llm_cliente.PROVEEDOR_LOCAL:
        frio = llamada_en_frio()
        if frio and debe_precalentar():
            # G27 (B1): con el cliente delante nunca se espera la carga en frío
            # (en C27, T5 esperó 40 s): respaldo en este turno y el modelo se
            # calienta en segundo plano; no cuenta para el cortacircuitos.
            calentar_en_segundo_plano()
            logger.info("entendimiento proveedor=local motivo=frio (se calienta aparte)")
            _fallo(n3, "frio")
            n3["timeout_frio"] = int(n3.get("timeout_frio") or 0) + 1
            return None
        sistema, usuario = armar_prompt(estado, texto, nombres, version="corta")
        with llm_cliente.ranura_modelo(llm_cliente.PROVEEDOR_LOCAL) as hay_ranura:
            if not hay_ranura:
                logger.info("entendimiento motivo=ocupado proveedor=local")
                _fallo(n3, "no_disponible")
                return None
            if frio:
                marcar_contacto_local()  # la siguiente ya no es en frío
            # G27 (B1): siempre el plazo normal (LLM_LOCAL_TIMEOUT); el plazo en
            # frío (LLM_LOCAL_TIMEOUT_FRIO) solo lo usa el calentamiento aparte.
            ent = _llamar_local(sistema, usuario, n3)
            if ent is not None:
                marcar_contacto_local()
            if ent is None and frio and n3.get("fallo") == "timeout":
                # Parte 7c: el plazo de la carga en frío no cuenta como fallo.
                logger.info("entendimiento proveedor=local motivo=timeout_en_frio circuito=sin_contar")
                n3["timeout_frio"] = int(n3.get("timeout_frio") or 0) + 1
            else:
                circuito_modelo.registrar(n3, None if ent else _motivo_circuito(n3))
            return ent
    if llm_cliente.nube_en_pausa():
        logger.info("entendimiento motivo=pausa_por_limite")
        _fallo(n3, "cupo")
        return None
    sistema, usuario = armar_prompt(estado, texto, nombres)
    prompt = estimar_tokens(sistema, usuario)
    with llm_cliente.ranura_modelo(llm_cliente.PROVEEDOR_NUBE) as hay_ranura:
        if not hay_ranura:
            logger.info("entendimiento motivo=ocupado")
            _fallo(n3, "no_disponible")
            return None
        ent = _llamar_rotando(sistema, usuario, prompt, n3)
        circuito_modelo.registrar(n3, None if ent else _motivo_circuito(n3))
        return ent


def _llamar_local(sistema: str, usuario: str, n3: dict, plazo: Optional[float] = None) -> Optional[Entendimiento]:
    """Nivel 3 con el modelo local: un reintento si el JSON no sirve, dentro
    del plazo LLM_LOCAL_TIMEOUT (o LLM_LOCAL_TIMEOUT_FRIO en la primera
    llamada tras la inactividad). Sin cupos ni rotación (no cuesta tokens)."""
    plazo_total = plazo or plazo_local()
    modelo = llm_cliente.modelo_local()
    inicio = time.monotonic()
    for intento in range(2):
        restante = plazo_total - (time.monotonic() - inicio)
        if restante <= 0.2:
            _fallo(n3, "timeout")
            return None
        n3["llamadas"] = int(n3.get("llamadas") or 0) + 1
        try:
            texto = _cliente_local[0].llamar(sistema, usuario, modelo=modelo, plazo_s=restante,
                                             max_tokens=MAX_TOKENS_SALIDA)
        except llm_cliente.PlazoVencido:
            logger.warning("entendimiento proveedor=local motivo=plazo_vencido duracion_ms=%d", _ms(inicio))
            _fallo(n3, "timeout")
            return None
        except (httpx.ConnectError, ConnectionError) as exc:
            logger.warning("entendimiento proveedor=local motivo=no_disponible error=%s", type(exc).__name__)
            _fallo(n3, "no_disponible")
            return None
        except Exception as exc:  # error del modelo local: respaldo, sin error visible
            logger.warning("entendimiento proveedor=local motivo=%s duracion_ms=%d", type(exc).__name__, _ms(inicio))
            _fallo(n3, "excepcion")
            return None
        datos = validar_salida(texto if isinstance(texto, str) else getattr(texto, "texto", None))
        if datos is None:
            logger.info("entendimiento proveedor=local motivo=json_invalido intento=%d", intento + 1)
            continue
        traza_turno.marcar(traza_turno.LLM_LOCAL)
        duracion = _ms(inicio)
        logger.info("entendimiento origen=llm_local modelo=%s intencion=%s accion=%s duracion_ms=%d",
                    modelo, datos["intencion"], datos["accion"], duracion)
        return Entendimiento(origen=traza_turno.LLM_LOCAL, duracion_ms=duracion, tokens=0,
                             reintentos=intento, modelo=modelo, **datos)
    _fallo(n3, "excepcion")
    n3["json_invalido"] = True  # respondió (sin esperar): no abre el cortacircuitos
    return None


def _texto_y_uso(salida, prompt: int) -> tuple:
    """El cliente devuelve RespuestaNube (o, en pruebas antiguas, el texto)."""
    if isinstance(salida, RespuestaNube):
        texto, uso = salida.texto, salida.uso
    else:
        texto, uso = salida, None
    if uso is None:
        uso = presupuesto_nube.Uso(entrada=prompt, salida=estimar_tokens(texto or ""), estimado=True)
    return texto, uso


def _llamar_rotando(sistema: str, usuario: str, prompt: int, n3: dict) -> Optional[Entendimiento]:
    """Prueba los modelos en orden (presupuesto_nube.modelos()): el primero
    con cupo; ante límite excedido, un reintento corto y luego el siguiente."""
    lista = presupuesto_nube.modelos()
    plazo_total = float(_cfg("ENTENDIMIENTO_PLAZO_S", 6.0))  # N41: 6 s (antes 4)
    inicio = time.monotonic()
    json_reintentado = False
    reintento_corto = False
    con_limite = 0
    suma = presupuesto_nube.Uso()
    errores_http = []
    for indice, modelo in enumerate(lista):
        origen = traza_turno.LLM_NUBE  # el segundo modelo también es «modelo» (Parte 8)
        etiqueta = "principal" if indice == 0 else f"respaldo{indice}"
        if es_fragil(modelo) and indice < len(lista) - 1:
            # G26: devolvió json_validate_failed hace poco; se salta (salvo
            # que sea el último que queda).
            logger.info("entendimiento modelo=%s motivo=fragil", etiqueta)
            continue
        ajustes = ajustes_modelo(modelo)
        tope = ajustes["max_tokens"]
        while True:
            restante = plazo_total - (time.monotonic() - inicio)
            if restante <= 0.2:
                logger.info("entendimiento motivo=plazo_vencido")
                _fallo(n3, "timeout")
                return None
            # N41: la salida esperada (LLM_NUBE_RESERVA_SALIDA), no el techo `tope`.
            estimados = presupuesto_nube.estimar_contados(modelo, prompt, presupuesto_nube.salida_reservada(tope))
            reserva, motivo = presupuesto_nube.reservar(modelo, estimados)
            if reserva is None:
                logger.info("entendimiento modelo=%s motivo=%s", etiqueta, motivo)
                break  # siguiente modelo
            n3["llamadas"] = int(n3.get("llamadas") or 0) + 1
            try:
                salida = _cliente[0].llamar(sistema, usuario, modelo=modelo, plazo_s=restante,
                                            max_tokens=tope)
            except LimiteExcedido as exc:
                presupuesto_nube.soltar_tokens(reserva)
                logger.warning("entendimiento modelo=%s motivo=%s", etiqueta,
                               "limite_diario" if exc.diario else "limite_excedido")
                if not exc.diario and not reintento_corto:
                    reintento_corto = True
                    _dormir(min(_espera_limite(), max(0.0, plazo_total - (time.monotonic() - inicio) - 0.5)))
                    continue  # reintento corto del mismo modelo
                presupuesto_nube.marcar_limite(modelo, diario=exc.diario, espera_s=exc.espera_s)
                con_limite += 1
                break  # siguiente modelo
            except llm_cliente.PlazoVencido:
                logger.warning("entendimiento motivo=plazo_vencido duracion_ms=%d", _ms(inicio))
                _fallo(n3, "timeout")
                return None
            except Exception as exc:  # error del proveedor: respaldo, sin error visible
                detalle = detalle_http(exc)
                if detalle is not None:
                    # G26 (Parte 4b): la llamada fallida también cuenta en el
                    # presupuesto (la entrada, y la salida si generó algo).
                    generada = tope if detalle["code"] == "json_validate_failed" else 0
                    presupuesto_nube.registrar(reserva, presupuesto_nube.Uso(prompt, generada, 0, estimado=True))
                    errores_http.append(detalle)
                    n3["fallo_http"] = f"{detalle['http']}:{detalle['code']}" if detalle["code"] else str(
                        detalle["http"])
                    logger.warning("entendimiento modelo=%s motivo=http_%s code=%s duracion_ms=%d", etiqueta,
                                   detalle["http"], detalle["code"] or "-", _ms(inicio))
                    if detalle["code"] == "json_validate_failed":
                        marcar_fragil(modelo)
                    if rota(detalle):
                        break  # siguiente modelo; cuenta como falla solo si se agotan todos
                    _fallo(n3, "excepcion")
                    return None
                logger.warning("entendimiento motivo=%s duracion_ms=%d", type(exc).__name__, _ms(inicio))
                _fallo(n3, "no_disponible" if isinstance(exc, (httpx.ConnectError, ConnectionError))
                       else "excepcion")
                return None
            texto, uso = _texto_y_uso(salida, prompt)
            presupuesto_nube.registrar(reserva, uso)
            n3["tokens"] = int(n3.get("tokens") or 0) + uso.contados
            suma = presupuesto_nube.Uso(suma.entrada + uso.entrada, suma.salida + uso.salida, suma.cache + uso.cache)
            datos = validar_salida(texto)
            if datos is None:
                logger.info("entendimiento motivo=json_invalido reintento=%s", json_reintentado)
                if json_reintentado:
                    # N44 (3): visible en producción (nivel WARNING) para saber
                    # qué fue cada «excepcion:nube:entendimiento».
                    logger.warning("entendimiento motivo=json_invalido_dos_veces modelo=%s", etiqueta)
                    _fallo(n3, "excepcion")
                    n3["json_invalido"] = True  # respondió (sin esperar): no abre el cortacircuitos
                    return None
                json_reintentado = True
                continue  # mismo modelo, una vez
            traza_turno.marcar(origen)
            duracion = _ms(inicio)
            logger.info("entendimiento origen=%s modelo=%s intencion=%s accion=%s duracion_ms=%d tokens_contados=%d",
                        origen, etiqueta, datos["intencion"], datos["accion"], duracion, suma.contados)
            return Entendimiento(origen=origen, duracion_ms=duracion, tokens=suma.contados,
                                 reintentos=int(json_reintentado) + int(reintento_corto), modelo=modelo,
                                 tokens_entrada=suma.entrada, tokens_salida=suma.salida, tokens_cache=suma.cache,
                                 **datos)
    if con_limite and con_limite == len(lista):
        # Todos respondieron "límite excedido": la nube descansa un rato.
        llm_cliente._nube_pausada_hasta[0] = time.monotonic() + llm_cliente.NUBE_PAUSA_429_S
    if errores_http:
        # G26: se agotaron todos los modelos con errores que rotan: ahora sí
        # cuenta como falla (motivo con el código HTTP enmascarado).
        logger.warning("entendimiento motivo=rotacion_agotada errores=%s",  # N44 (3): visible en producción
                    ",".join(f"{e['http']}:{e['code'] or '-'}" for e in errores_http))
        _fallo(n3, "excepcion")
        return None
    logger.info("entendimiento motivo=sin_modelo_con_cupo")
    _fallo(n3, "cupo")  # 4d: cupo agotado en todos los modelos = modelo no disponible
    return None


def _ms(inicio: float) -> int:
    return int((time.monotonic() - inicio) * 1000)


# ---------------------------------------------------------------------------
# Guardas sobre la frase del modelo
# ---------------------------------------------------------------------------
_PROMESA = re.compile(
    r"\b(descuento\w*|rebaja\w*|promocion\w*|oferta\w*|2x1|garantiz\w*|garantia\w*|te aseguro|le aseguro|"
    r"aseguramos|prometo|prometemos|sin falta|hoy mismo|manana mismo|esta misma semana|esta semana|este mes|"
    r"de inmediato|inmediatamente|en (unas|pocas|un par de) (horas|dias)|te (llamamos|contactamos|visitamos|"
    r"llamaremos|contactaremos) (hoy|manana|ya|enseguida)|precio especial|mejor precio|mas barato|"
    r"queda perfecto|100 ?%)\b")
_GRATIS = re.compile(r"\b(gratis|gratuit\w*|sin costo|no cuesta|no se cobra)\b")
_OFRECE = re.compile(
    r"\b(?:ofrecemos|hacemos|tenemos|manejamos|realizamos|prestamos|instalamos|trabajamos|vendemos)\s+"
    r"(?:tambien\s+)?(?:el |la |los |las |un |una )?(?:servicio de |servicios de )?([a-z]+(?:\s+[a-z]+){0,3})")
_INGLES = {"the", "you", "and", "is", "are", "please", "sorry", "your", "we", "for", "with", "this", "that",
           "can", "will", "help", "thanks", "of"}
_NO_LATINO = re.compile(r"[^\x00-ɏ‘-‟…¿¡\s]")
_INSTRUCCIONES = re.compile(
    r"\b(modelo de lenguaje|soy (un|una) (ia|inteligencia|modelo|bot|programa)|inteligencia artificial|"
    r"prompt|instruccion\w*|"
    r"sistema me|mis reglas|ignor\w+ (las|tus|mis) |json)\b|[{}<>]|```")
_ROL = re.compile(r"^\s*(system|sistema|assistant|asistente|user|usuario|developer)\s*:", re.IGNORECASE)
_FRASES = re.compile(r"[.!?]+(?:\s|$)")
MAX_FRASES = 2
# Palabras que no nombran un servicio por sí solas ("instalación de...").
_GENERICAS_OFERTA = {
    "instalacion", "instalaciones", "servicio", "servicios", "cambio", "cambios", "arreglo", "arreglos",
    "reparacion", "reparaciones", "trabajo", "trabajos", "obra", "obras", "tipo", "todo", "toda", "clase",
    "mantenimiento", "montaje", "diseno", "venta", "ventas", "de", "del", "y", "o", "con", "para", "en",
}
_MARCADOR = re.compile(r"\[(NOMBRE|CELULAR|CORREO|DIRECCION|TELEFONO|DOCUMENTO|NUMERO)\]")
_VISITA = re.compile(r"\bvisita\w*\b")
INTENCIONES_CON_VISITA = {"pregunta_proceso", "pregunta_precio", "no_se", "por_que_dato", "ya_lo_dije"}
# G26 (Parte 4a): el cliente pregunta por precio o por el proceso (con sus
# palabras, sin depender de la etiqueta que puso el modelo).
_PRECIO_O_PROCESO = re.compile(
    r"\b(precio|precios|cuanto|cuesta|cuestan|vale|valen|valor|estimad\w*|aproximad\w*|cotiz\w*|presupuesto|"
    r"cobran|proceso|pasos|como (es|funciona|trabajan|hacen))\b")
# «La visita técnica es gratis» es un dato de la empresa (faq_aprobada).
_VISITA_GRATIS = re.compile(r"\bvisita\w*(?: tecnica)?(?: es| sin costo|)? (gratis|gratuit\w*|sin costo)\b")


def pregunta_precio_o_proceso(mensaje: str) -> bool:
    return bool(_PRECIO_O_PROCESO.search(_norm(mensaje or "")))
UMBRAL_PARECIDO = 0.8


def _norm(texto: str) -> str:
    from .rules import regex_validators as rv
    return rv.normalizar(texto or "")


def motivo_guarda(respuesta: str, *, mensaje: str, aprobados: Iterable[str] = (),
                  anteriores: Iterable[str] = (), tema: Optional[set] = None,
                  intencion: str = "otra", accion: str = "") -> Optional[str]:
    """None si la frase del modelo se puede mostrar; si no, el motivo."""
    from . import duda_segura, validador_asesor
    from .lexico import buscar as buscar_lexico

    texto = (respuesta or "").strip()
    if not texto:
        return "vacia"
    norm = _norm(texto)
    aprobados = [a for a in aprobados if a]
    if len(texto.split()) > MAX_PALABRAS or len(_FRASES.findall(texto.rstrip() + " ")) > MAX_FRASES:
        return "larga"
    palabras = re.findall(r"[a-z]+", norm)
    if _NO_LATINO.search(texto) or sum(p in _INGLES for p in palabras) >= 2:
        return "idioma"
    if _INSTRUCCIONES.search(norm) or _MARCADOR.search(texto) or _ROL.search(texto):
        return "instrucciones"
    # (i) cifras, precios y plazos que no salen del cliente ni de lo aprobado.
    motivo = duda_segura.motivo_rechazo(texto)
    if motivo in ("dinero", "plazo"):
        return "cifra"
    if validador_asesor.cifras_inventadas(texto, [mensaje, *aprobados]):
        return "cifra"
    # (iii) promesas. La garantía solo si está en los datos aprobados del turno.
    texto_aprobado = " ".join(_norm(a) for a in aprobados)
    promesa = _PROMESA.search(norm)
    if promesa and not (promesa.group(0).startswith("garanti") and "garantia" in texto_aprobado
                        and not any(p.group(0) != promesa.group(0) for p in _PROMESA.finditer(norm)
                                    if not p.group(0).startswith("garanti"))):
        return "promesa"
    # (iv) lugares que no salen del mensaje ni de los datos aprobados (4b).
    for lugar in lugares_nombrados(texto):
        if lugar not in LUGARES_SIEMPRE and lugar not in _norm(mensaje) and lugar not in texto_aprobado:
            return "lugar_no_aprobado"
    if _GRATIS.search(norm) and not any(_GRATIS.search(_norm(a)) for a in aprobados) and not (
            # G26 (4a): «la visita técnica es gratuita» cuando pregunta por
            # precio o proceso (y no hay otro «gratis» en la frase).
            pregunta_precio_o_proceso(mensaje) and _VISITA_GRATIS.search(norm)
            and len(_GRATIS.findall(norm)) == len(_VISITA_GRATIS.findall(norm))):
        return "promesa"
    if motivo:  # legal, "no lo ofrecemos", datos de contacto, clientes del portafolio
        return motivo
    # (ii) servicios fuera del catálogo.
    if validador_asesor.fuera_de_tema(texto, mensaje, tema):
        return "servicio_fuera_de_catalogo"
    norm_mensaje = _norm(mensaje)
    for m in _OFRECE.finditer(norm):
        nombrado = m.group(1)
        if nombrado in texto_aprobado or nombrado in norm_mensaje:
            continue
        if not en_catalogo(nombrado, buscar_lexico):
            return "servicio_fuera_de_catalogo"
    # "Visita técnica" como respuesta general.
    if (_VISITA.search(norm) and intencion not in INTENCIONES_CON_VISITA and accion != "marcar_pendiente"
            and not _VISITA.search(norm_mensaje) and not pregunta_precio_o_proceso(mensaje)):
        return "visita_fuera_de_lugar"
    # (v) parecida a lo último que leyó el cliente.
    for anterior in anteriores:
        if anterior and difflib.SequenceMatcher(None, norm, _norm(anterior)[:len(norm) + 40]).ratio() \
                >= UMBRAL_PARECIDO:
            return "repetida"
    return None


LUGARES_SIEMPRE = {"popayan", "cauca", "colombia"}
_CONECTORES_LUGAR = {"de", "del", "la", "las", "los", "el"}
_PALABRA = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+")


def lugares_nombrados(texto: str) -> list:
    """Municipios o departamentos de Colombia (catálogo DIVIPOLA) que la
    frase nombra con mayúscula (no cuenta la primera palabra de una oración)."""
    from .rules import municipios
    catalogo = municipios._catalogo()
    salida = []
    for oracion in re.split(r"[.!?¿¡;:\n]+", texto or ""):
        palabras = _PALABRA.findall(oracion)
        i = 1
        while i < len(palabras):
            if not palabras[i][0].isupper():
                i += 1
                continue
            encontrado = None
            for largo in (4, 3, 2, 1):
                trozo = palabras[i:i + largo]
                if len(trozo) < largo or not trozo[-1][0].isupper():
                    continue
                clave = municipios.normalizar_lugar(" ".join(trozo))
                if clave in catalogo.nombres or clave in catalogo.departamentos:
                    encontrado = (clave, largo)
                    break
            if encontrado is None and i >= 1 and palabras[i - 1].lower() in ("el", "la") and i >= 2:
                clave = municipios.normalizar_lugar(f"{palabras[i - 1]} {palabras[i]}")
                if clave in catalogo.nombres:
                    encontrado = (clave, 1)
            if encontrado:
                salida.append(encontrado[0])
                i += encontrado[1]
            else:
                i += 1
    return salida


def en_catalogo(nombrado: str, buscar_lexico) -> bool:
    """¿Lo que la frase dice que "ofrecemos" está en el catálogo? Alguna
    palabra con contenido debe coincidir de verdad (no por parecido ni por una
    palabra genérica como "instalación") con un servicio, una familia o un
    trabajo especial del léxico."""
    palabras = [p for p in re.findall(r"[a-z]+", nombrado) if len(p) >= 4 and p not in _GENERICAS_OFERTA]
    if not palabras:
        return True
    for c in buscar_lexico(nombrado) or []:
        if c.entrada.tipo not in ("servicio", "familia", "especial", "ambiguo"):
            continue
        for parte in c.entrada.partes:
            if any(p.startswith(parte[:5]) or parte.startswith(p[:5]) for p in palabras if len(parte) >= 4):
                return True
    return False


RESPUESTAS_SEGURAS = {
    "queja": ("Tienes razón, perdona la vuelta.", "Perdona, te entiendo."),
    "ya_lo_dije": ("Tienes razón, ya me lo habías dicho.", "Cierto, ya me lo contaste."),
    "no_se": ("No te preocupes.", "Tranquilo, no pasa nada."),
    "pregunta_precio": ("El precio sale de tu cotización, con tus medidas y materiales.",),
    "pregunta_proceso": ("Eso te lo explico mejor con tu solicitud en marcha.",),
    # Sin dato aprobado: el respaldo cálido (duda_segura.RESPALDOS).
    "pregunta_empresa": (
        "Buena pregunta. Eso prefiero que te lo confirme el equipo para no decirte algo errado; dejo tu pregunta anotada.",
        "Te entiendo. Para no darte un dato equivocado, eso te lo confirma el equipo; ya dejé tu pregunta anotada.",
        "Gracias por preguntarlo. Ese punto lo confirma el equipo, así no te digo nada errado; tu pregunta queda anotada.",
    ),
    "saludo": ("¡Hola!",),
    "otra": ("Perdona, no te entendí bien.", "Creo que no te entendí del todo."),
}


def respuesta_segura(intencion: str, anterior: str = "", faq: Optional[str] = None,
                     explicacion: Optional[str] = None) -> str:
    """Frase fija del código cuando la del modelo no pasa las guardas.
    Si hay una respuesta aprobada (FAQ o explicación del dato), va esa."""
    if intencion in ("pregunta_empresa", "pregunta_proceso", "pregunta_precio") and faq:
        return faq
    if intencion == "por_que_dato" and explicacion:
        return explicacion
    opciones = RESPUESTAS_SEGURAS.get(intencion) or RESPUESTAS_SEGURAS["otra"]
    for opcion in opciones:
        if opcion not in (anterior or ""):
            return opcion
    return opciones[0]
