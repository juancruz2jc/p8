# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/llm_cliente.py
# -----------------------------------------------------------------------------
# ÚNICO punto de salida a un modelo de lenguaje (nube con API compatible con
# OpenAI, o Ollama local). Cadena de respaldo: nube -> local -> ninguno (el
# motor sigue con reglas). Nada de aquí lanza error hacia el turno: si todo
# falla, completar() devuelve None.
# - Elegir proveedor: LLM_PROVEEDOR en .env (local | nube | ninguno).
# - Nube: LLM_NUBE_URL_BASE, LLM_NUBE_CLAVE, LLM_NUBE_MODELO. La clave SOLO en
#   variables de entorno.
# - Plazos: LLM_TIMEOUT_NUBE_S y LLM_TIMEOUT_LOCAL_S cortan la llamada (ver
#   _post_con_plazo). OLLAMA_KEEP_ALIVE: cuánto queda cargado el modelo local.
# - Cupos de la nube POR MODELO (presupuesto_nube.py): tokens y llamadas por
#   minuto y por día; se usa el primer modelo de LLM_NUBE_MODELOS con cupo (al
#   no haber ninguno, la llamada va al local). Si la nube responde 429 se deja
#   de usar NUBE_PAUSA_429_S segundos y todo va al local; si el 429 dice que
#   se agotó el límite DIARIO, ese modelo queda agotado hasta el día siguiente.
# - Uso: llamar_nube guarda el uso que devuelve el proveedor (entrada, salida,
#   caché); tomar_ultimo_uso() lo entrega a quien llamó.
# - Llamadas simultáneas POR PROVEEDOR: LLM_MAX_CONCURRENTES_LOCAL (2) y
#   LLM_MAX_CONCURRENTES_NUBE (6); la siguiente se resuelve con reglas (sin
#   cola). LLM_MAX_CONCURRENTES (antiguo) sigue valiendo como valor del local.
# - Clasificador de intención: modelo LLM_LOCAL_MODELO_CLASIFICADOR y plazo
#   LLM_TIMEOUT_CLASIFICADOR_S (completar(modelo_local=, plazo_local_s=,
#   plazo_nube_s=)).
# - A la nube va SOLO el mensaje actual pasado por preparar_para_nube() y un
#   prompt de sistema FIJO (constante del código). Nunca el estado de la
#   conversación, datos de contacto, precios ni el historial.
#   Excepción conocida: el clasificador de intención (intencion_turno.py)
#   arma su prompt de sistema con la lista PÚBLICA del catálogo (ids y
#   nombres, sin precios) y su mensaje lleva el paso, los botones a la vista
#   y hasta 2 mensajes anteriores del cliente, todo enmascarado aquí.
# - El plazo es TOTAL: _post_con_plazo corre la llamada en un hilo aparte y
#   a los plazo_s segundos sigue sin esperarla (PlazoVencido).
# - Marca el origen del turno (traza_turno): llm_nube o llm_local.
# - keep_alive del modelo local: LLM_LOCAL_KEEP_ALIVE (si está) o
#   OLLAMA_KEEP_ALIVE; por defecto 30m (dic-2026, G25).
# G26 (dic-2026): con LLM_PROVEEDOR=nube NUNCA se cae en silencio al modelo
#   local (completar devuelve None); faltantes_nube / motivo_configuracion.
# G27 (dic-2026): completar(en_turno=True), el valor por defecto, es una
#   llamada con el cliente esperando: (B1) el local espera como máximo
#   LLM_LOCAL_TIMEOUT (12 s; LLM_TIMEOUT_LOCAL_S solo fuera de turno, p. ej.
#   el resumen del tablero con en_turno=False) y, si está frío, no se llama:
#   se calienta en segundo plano; (B2) consulta el cortacircuitos antes y le
#   cuenta el resultado después (un 429 de la nube no cuenta); (B8) el fallo
#   queda en la traza como «motivo:proveedor:fase» (motivo_detallado, FASES).
# N18 (dic-2026): plazos del modo conductor, separados y con techo
#   (TECHO_PLAZO_S = 85 s: el túnel corta a ~100 s; un valor mayor se recorta
#   y se avisa en el registro): LLM_CONDUCTOR_TIMEOUT_S (nube, 11),
#   LLM_LOCAL_TIMEOUT_S (local tibio, 45) y LLM_LOCAL_TIMEOUT_FRIO_S (local
#   frío: primera llamada tras más de FRIO_TRAS_S = 5 min sin uso o tras un
#   reinicio, 80). local_en_frio() decide frío o tibio. fijar_sin_modelo(True)
#   deja el resto del turno sin modelo (proveedor() = «ninguno»): el respaldo
#   por reglas tras un plazo vencido no vuelve a llamar. tomar_ultimo_local()
#   entrega los tokens y tiempos que informó Ollama (medir_modelo_local).
# Probar: python manage.py test apps.chatbot.test_llm_cliente
#         tests.guiones.test_g27_conversacion
#         apps.chatbot.test_timeouts_n18
# N46 (3b): plazo del turno. plazo_del_turno() (en views.py) fija un tope
# para TODO el turno (CONDUCTOR_PLAZO_TURNO_S, 8 s); cada llamada usa
# recortar_al_turno(su_plazo) y, si quedan menos de MARGEN_TURNO_S, se lanza
# PlazoVencido (responden las reglas).
# =============================================================================
import json
import logging
import re
import threading
import time
import unicodedata
from collections import deque
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Iterable, Optional

import httpx
from django.conf import settings

from . import presupuesto_nube, traza_turno

logger = logging.getLogger(__name__)

PROVEEDOR_LOCAL = "local"
PROVEEDOR_NUBE = "nube"
PROVEEDOR_NINGUNO = "ninguno"
PROVEEDORES = (PROVEEDOR_LOCAL, PROVEEDOR_NUBE, PROVEEDOR_NINGUNO)

MODELO_LOCAL_POR_DEFECTO = "qwen2.5:7b"
NUM_CTX = 4096


# ---------------------------------------------------------------------------
# Configuración (se lee en cada llamada: override_settings y .env funcionan)
# ---------------------------------------------------------------------------
def _cfg(nombre: str, defecto=None):
    valor = getattr(settings, nombre, defecto)
    return defecto if valor in (None, "") else valor


# N18: el resto del turno sin modelo (respaldo por reglas tras un fallo). Se
# reinicia al abrir cada turno (conductor.abrir_turno): los hilos del
# servidor se reutilizan entre peticiones.
_sin_modelo_turno: ContextVar = ContextVar("sin_modelo_turno", default=False)


def fijar_sin_modelo(valor: bool) -> None:
    _sin_modelo_turno.set(bool(valor))


def sin_modelo_en_turno() -> bool:
    return bool(_sin_modelo_turno.get())


def proveedor() -> str:
    from . import seguridad
    if _sin_modelo_turno.get() or seguridad.turno_sin_modelo():  # N52: inyección detectada
        return PROVEEDOR_NINGUNO
    valor = str(_cfg("LLM_PROVEEDOR", PROVEEDOR_LOCAL)).strip().lower()
    return valor if valor in PROVEEDORES else PROVEEDOR_LOCAL


def proveedor_configurado() -> str:
    """El proveedor de la configuración, sin el corte del turno (para el widget
    y los registros)."""
    valor = str(_cfg("LLM_PROVEEDOR", PROVEEDOR_LOCAL)).strip().lower()
    return valor if valor in PROVEEDORES else PROVEEDOR_LOCAL


# ---------------------------------------------------------------------------
# N18: plazos del modo conductor (con techo)
# ---------------------------------------------------------------------------
TECHO_PLAZO_S = 85.0
FRIO_TRAS_S = 300.0
_avisos_techo: set = set()


def plazo_con_techo(nombre: str, defecto: float) -> float:
    """El plazo configurado, nunca mayor que TECHO_PLAZO_S (se avisa una vez
    por variable en el registro) ni menor que 1 s."""
    valor = _float(nombre, defecto)
    if valor > TECHO_PLAZO_S:
        if nombre not in _avisos_techo:
            _avisos_techo.add(nombre)
            logger.warning("llm_cliente %s=%.0f supera el techo; se usa %.0f s", nombre, valor, TECHO_PLAZO_S)
        valor = TECHO_PLAZO_S
    return max(1.0, valor)


def plazo_local_tibio() -> float:
    return plazo_con_techo("LLM_LOCAL_TIMEOUT_S", 45.0)


def plazo_local_frio_conductor() -> float:
    return plazo_con_techo("LLM_LOCAL_TIMEOUT_FRIO_S", 80.0)


def local_en_frio() -> bool:
    """¿La próxima llamada al local es en frío? Sin contacto desde el arranque
    del proceso o más de FRIO_TRAS_S segundos sin uso."""
    from . import entendimiento_modelo as em
    with em._lock_frio:
        contacto = em._frio["contacto"]
    return contacto is None or (time.monotonic() - contacto) > FRIO_TRAS_S


def usa_nube() -> bool:
    """Para los textos legales: la nube está elegida (aunque falle a veces)."""
    return proveedor() == PROVEEDOR_NUBE


def nube_configurada() -> bool:
    """URL, clave y al menos un modelo (LLM_NUBE_MODELOS o LLM_NUBE_MODELO)."""
    return all(_cfg(n) for n in ("LLM_NUBE_URL_BASE", "LLM_NUBE_CLAVE")) and bool(presupuesto_nube.modelos())


def faltantes_nube() -> list:
    """G26 (4c): las variables de la nube que faltan (vacías)."""
    faltan = [n for n in ("LLM_NUBE_CLAVE", "LLM_NUBE_URL_BASE") if not _cfg(n)]
    if not presupuesto_nube.modelos():
        faltan.append("LLM_NUBE_MODELO")
    return faltan


def motivo_configuracion() -> Optional[str]:
    """G26 (4d): "sin_clave", "sin_configuracion" o None si la nube está lista."""
    faltan = faltantes_nube()
    if not faltan:
        return None
    return "sin_clave" if "LLM_NUBE_CLAVE" in faltan else "sin_configuracion"


def modelo_local() -> str:
    return str(_cfg("LLM_LOCAL_MODELO", MODELO_LOCAL_POR_DEFECTO))


def modelo_local_clasificador() -> str:
    """Modelo local del clasificador de intención (por defecto, el mismo)."""
    return str(_cfg("LLM_LOCAL_MODELO_CLASIFICADOR", modelo_local()))


def timeout_clasificador() -> float:
    return _float("LLM_TIMEOUT_CLASIFICADOR_S", 10.0)


def keep_alive() -> str:
    """Cuánto queda cargado el modelo local: LLM_LOCAL_KEEP_ALIVE (Parte 7a)
    o, si no está, OLLAMA_KEEP_ALIVE; por defecto 30m."""
    return str(_cfg("LLM_LOCAL_KEEP_ALIVE", None) or _cfg("OLLAMA_KEEP_ALIVE", "30m"))


def _float(nombre: str, defecto: float) -> float:
    try:
        return float(_cfg(nombre, defecto))
    except (TypeError, ValueError):
        return defecto


def _int(nombre: str, defecto: int) -> int:
    try:
        return int(_cfg(nombre, defecto))
    except (TypeError, ValueError):
        return defecto


# ---------------------------------------------------------------------------
# P5. Protección de datos antes de salir a la nube
# ---------------------------------------------------------------------------
_CORREO = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_DIRECCION = re.compile(
    r"\b(?:calle|cll|cl|carrera|cra|crr|kra|kr|cr|avenida|av|diagonal|diag|dg|transversal|transv|tv|tr|"
    r"circular|cq|autopista)\.?\s*\d+\s*[a-z]?(?:\s*bis)?(?:\s*(?:sur|norte|este|oeste))?\s*"
    r"(?:#|no\.?|n°|nº|num(?:ero)?\.?)?\s*\d+\s*[a-z]?\s*(?:-|\s)\s*\d+\b",
    re.IGNORECASE,
)
_MANZANA = re.compile(
    r"\b(?:manzana|mz|mza)\.?\s*[a-z0-9]+\s*,?\s*(?:casa|cs|lote|lt|apto|apartamento)\.?\s*\d+\b", re.IGNORECASE)
_DOCUMENTO = re.compile(
    r"\b(?:c\.?\s?c\.?|cedula|cédula|documento|doc\.?|nit|t\.?\s?i\.?|tarjeta de identidad|pasaporte|ce)"
    r"\s*(?:de ciudadania|de ciudadanía|n[uú]mero|no\.?|#|:)?\s*\d[\d.\s-]{3,}\d", re.IGNORECASE)
# Teléfono: +57 opcional y 10 dígitos que empiezan por 3 (celular) o 60
# (fijo), con espacios, puntos o guiones en cualquier parte.
_TELEFONO = re.compile(r"(?:\+?\s*57[\s.-]*(?=[36])|\b)(?:3(?:[\s.-]*\d){9}|6[\s.-]*0(?:[\s.-]*\d){8})\b")
# Cualquier otra cifra larga (7 o más dígitos, con o sin separadores): una
# cédula sin la palabra, un NIT, otro número. Los precios también se ocultan.
_NUMERO_LARGO = re.compile(r"\b\d(?:[\s.-]?\d){6,}\b")
_ME_LLAMO = re.compile(
    r"\b((?i:me llamo|mi nombre es|le habla|les habla))\s+((?:[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+\s*){1,4})")
# Partes de un nombre que también son palabras comunes: no se ocultan solas.
_NO_SON_NOMBRE = {"del", "las", "los", "san", "santa", "mar", "luz", "paz", "sol", "flor"}

_nombres_turno: ContextVar[tuple] = ContextVar("nombres_turno", default=())


def fijar_nombres_del_turno(*nombres: Optional[str]):
    """Nombres que el cliente dio en el motor (los pone el router al cargar
    la sesión). Devuelve el token para `limpiar_nombres_del_turno`."""
    return _nombres_turno.set(tuple(n for n in nombres if n))


def limpiar_nombres_del_turno(token) -> None:
    _nombres_turno.reset(token)


def _sin_tildes(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def _partes_de_nombres(nombres: Iterable[str]) -> list:
    partes = set()
    for nombre in nombres:
        for parte in re.split(r"\s+", str(nombre).strip()):
            parte = _sin_tildes(parte.lower())
            if len(parte) >= 3 and parte not in _NO_SON_NOMBRE:
                partes.add(parte)
    return sorted(partes, key=len, reverse=True)


def preparar_para_nube(texto: str, nombres: Iterable[str] = ()) -> str:
    """Enmascara correos, direcciones, documentos, teléfonos, cifras largas
    y nombres (los que dio el cliente en el motor + "me llamo X"). Lo que se
    envía a la nube pasa SIEMPRE por aquí (lo hace completar())."""
    texto = texto or ""
    texto = _CORREO.sub("[CORREO]", texto)
    texto = _DIRECCION.sub("[DIRECCION]", texto)
    texto = _MANZANA.sub("[DIRECCION]", texto)
    texto = _DOCUMENTO.sub("[DOCUMENTO]", texto)
    # N51 (B1): el WhatsApp de la empresa es un dato público; enmascararlo
    # hacía que el modelo devolviera «escríbenos por WhatsApp al [TELEFONO]».
    from .contacto_persona import es_numero_empresa
    propios = []

    def _telefono(m):
        if es_numero_empresa(m.group(0)):
            propios.append(m.group(0))
            return f"\x00{len(propios) - 1}\x00"
        return "[TELEFONO]"
    texto = _TELEFONO.sub(_telefono, texto)
    texto = _NUMERO_LARGO.sub("[NUMERO]", texto)
    texto = re.sub(r"\x00(\d+)\x00", lambda m: propios[int(m.group(1))], texto)
    texto = _ME_LLAMO.sub(lambda m: f"{m.group(1)} [NOMBRE] ", texto).strip()
    partes = _partes_de_nombres(list(nombres) + list(_nombres_turno.get()))
    if partes:
        # Palabra por palabra, comparando sin tildes ni mayúsculas.
        def reemplazar(m):
            return "[NOMBRE]" if _sin_tildes(m.group(0).lower()) in partes else m.group(0)
        texto = re.sub(r"[^\W\d_]+", reemplazar, texto)
    return texto


# ---------------------------------------------------------------------------
# P6. Cupo por minuto de la nube y llamadas simultáneas
# ---------------------------------------------------------------------------
class VentanaMinuto:
    """Cuenta llamadas en los últimos 60 s (en este proceso)."""

    def __init__(self, segundos: float = 60.0, reloj=time.monotonic):
        self.segundos, self.reloj = segundos, reloj
        self._marcas: deque = deque()
        self._lock = threading.Lock()

    def tomar(self, maximo: int) -> bool:
        ahora = self.reloj()
        with self._lock:
            while self._marcas and ahora - self._marcas[0] >= self.segundos:
                self._marcas.popleft()
            if len(self._marcas) >= maximo:
                return False
            self._marcas.append(ahora)
            return True

    def en_uso(self) -> int:
        with self._lock:
            return len(self._marcas)

    def reiniciar(self) -> None:
        with self._lock:
            self._marcas.clear()


class Ranuras:
    """Llamadas simultáneas a un modelo: sin cola (tomar no espera)."""

    def __init__(self):
        self._ocupadas = 0
        self._lock = threading.Lock()

    def tomar(self, maximo: int) -> bool:
        with self._lock:
            if self._ocupadas >= maximo:
                return False
            self._ocupadas += 1
            return True

    def soltar(self) -> None:
        with self._lock:
            self._ocupadas = max(0, self._ocupadas - 1)

    @property
    def ocupadas(self) -> int:
        return self._ocupadas


class _CupoNube(VentanaMinuto):
    """Nombre antiguo del cupo por minuto de la nube. Los cupos de verdad son
    por modelo (presupuesto_nube); reiniciar() también los borra."""

    def reiniciar(self) -> None:
        super().reiniciar()
        presupuesto_nube.reiniciar()


cupo_nube = _CupoNube()
# Un límite de llamadas simultáneas por proveedor: la nube aguanta más que
# el equipo local. `ranuras` (nombre antiguo) es el del local.
ranuras_local = Ranuras()
ranuras_nube = Ranuras()
ranuras = ranuras_local

# 429 de la nube (cupo agotado): se deja de intentar un rato.
NUBE_PAUSA_429_S = 60.0
_nube_pausada_hasta = [0.0]


def max_concurrentes(proveedor_: str) -> int:
    if proveedor_ == PROVEEDOR_NUBE:
        return _int("LLM_MAX_CONCURRENTES_NUBE", 6)
    if _cfg("LLM_MAX_CONCURRENTES_LOCAL", None) in (None, ""):
        return _int("LLM_MAX_CONCURRENTES", 2)
    return _int("LLM_MAX_CONCURRENTES_LOCAL", 2)


@contextmanager
def ranura_modelo(proveedor_: str = PROVEEDOR_LOCAL):
    """`with ranura_modelo() as hay:` -> False si ya hay el máximo de
    llamadas en curso a ese proveedor (el llamador responde con reglas)."""
    cupo = ranuras_nube if proveedor_ == PROVEEDOR_NUBE else ranuras_local
    hay = cupo.tomar(max_concurrentes(proveedor_))
    try:
        yield hay
    finally:
        if hay:
            cupo.soltar()


def nube_en_pausa() -> bool:
    return time.monotonic() < _nube_pausada_hasta[0]


def es_429(exc: Exception) -> bool:
    respuesta = getattr(exc, "response", None)
    return isinstance(exc, httpx.HTTPStatusError) and respuesta is not None and respuesta.status_code == 429


# N20: también el «PerDay» de las cuotas de Gemini (p. ej. RequestsPerDayPerProject).
_LIMITE_DIARIO = re.compile(r"per ?day|\(TPD\)|\(RPD\)|tokens_per_day|requests_per_day|daily", re.IGNORECASE)


def es_limite_diario(exc: Exception) -> bool:
    """¿El 429 dice que se agotó el límite DIARIO (no el del minuto)?"""
    if not es_429(exc):
        return False
    try:
        texto = exc.response.text or ""
    except Exception:
        texto = ""
    return bool(_LIMITE_DIARIO.search(texto))


def espera_sugerida(exc: Exception) -> Optional[float]:
    """Segundos de retry-after del 429, si vienen."""
    try:
        return float(exc.response.headers.get("retry-after"))
    except Exception:
        return None


def _pausar_nube_si_429(exc: Exception) -> bool:
    if es_429(exc):
        _nube_pausada_hasta[0] = time.monotonic() + NUBE_PAUSA_429_S
        return True
    return False


# ---------------------------------------------------------------------------
# HTTP con plazo real
# ---------------------------------------------------------------------------
class PlazoVencido(TimeoutError):
    pass


# N46 (3b): plazo global del turno. Un turno (todas sus llamadas al modelo:
# entendimiento, conductor, reintentos y rotación de modelos) no pasa de
# CONDUCTOR_PLAZO_TURNO_S (8 s por defecto). Cada llamada se recorta a lo que
# queda; si ya no queda, PlazoVencido sin llamar (el turno sigue por reglas
# con la pregunta del paso, como con cualquier plazo vencido).
_limite_turno: ContextVar = ContextVar("limite_turno_llm", default=None)
MARGEN_TURNO_S = 0.3


def plazo_turno_s() -> float:
    return _float("CONDUCTOR_PLAZO_TURNO_S", 8.0)


@contextmanager
def plazo_del_turno(segundos: Optional[float] = None):
    """Abre la ventana del turno (views.py, alrededor de router.handle_message)."""
    token = _limite_turno.set(time.monotonic() + (plazo_turno_s() if segundos is None else float(segundos)))
    try:
        yield
    finally:
        _limite_turno.reset(token)


def restante_del_turno() -> Optional[float]:
    """Segundos que le quedan al turno, o None fuera de un turno."""
    limite = _limite_turno.get()
    return None if limite is None else limite - time.monotonic()


def recortar_al_turno(plazo_s: float) -> float:
    """El plazo de una llamada, recortado a lo que le queda al turno."""
    restante = restante_del_turno()
    if restante is None:
        return plazo_s
    if restante <= MARGEN_TURNO_S:
        raise PlazoVencido("plazo del turno vencido")
    return min(float(plazo_s), restante)


def _post_con_plazo(url: str, cuerpo: dict, plazo_s: float, encabezados: Optional[dict] = None) -> dict:
    """POST JSON que no pasa de `plazo_s` aunque el servidor tarde en
    contestar o mande la respuesta a goteo: el tiempo de espera de httpx
    corta cada lectura y, además, la lectura por partes se aborta (y cierra
    la conexión, lo que también detiene a Ollama) al vencer el plazo total.
    Además, quien espera nunca pasa de `plazo_s` (más unas centésimas): la
    llamada corre en un hilo aparte y, si no terminó a tiempo, se responde
    PlazoVencido sin esperarla (el hilo se corta solo con el tiempo de httpx;
    antes, entre conectar y leer, la espera llegaba a 12 s con plazo de 10)."""
    resultado: dict = {}

    def llamar():
        try:
            resultado["datos"] = _post_con_plazo_directo(url, cuerpo, plazo_s, encabezados)
        except BaseException as exc:  # se relanza en el hilo que espera
            resultado["error"] = exc

    hilo = threading.Thread(target=llamar, daemon=True)
    hilo.start()
    hilo.join(plazo_s + 0.05)
    if hilo.is_alive():
        raise PlazoVencido(f"plazo de {plazo_s} s vencido")
    if "error" in resultado:
        raise resultado["error"]
    return resultado["datos"]


def _post_con_plazo_directo(url: str, cuerpo: dict, plazo_s: float, encabezados: Optional[dict] = None) -> dict:
    limite = time.monotonic() + plazo_s
    tiempo = httpx.Timeout(plazo_s, connect=min(plazo_s, 3.0))
    try:
        with httpx.Client(timeout=tiempo) as cliente:
            with cliente.stream("POST", url, json=cuerpo, headers=encabezados or {}) as respuesta:
                partes = []
                for parte in respuesta.iter_bytes():
                    partes.append(parte)
                    if time.monotonic() > limite:
                        raise PlazoVencido(f"plazo de {plazo_s} s vencido")
                if time.monotonic() > limite:
                    raise PlazoVencido(f"plazo de {plazo_s} s vencido")
                contenido = b"".join(partes)
                if respuesta.status_code >= 400:
                    # Con el cuerpo leído, para saber qué límite se excedió. iter_bytes ya lo
                    # descomprimió: sin quitar Content-Encoding, httpx lo descomprimía otra vez y
                    # el error salía como DecodingError (sin el código HTTP).
                    encabezados_error = {k: v for k, v in respuesta.headers.items()
                                         if k.lower() not in ("content-encoding", "content-length",
                                                              "transfer-encoding")}
                    httpx.Response(respuesta.status_code, headers=encabezados_error, content=contenido,
                                   request=respuesta.request).raise_for_status()
                return json.loads(contenido.decode("utf-8"))
    except httpx.TimeoutException as exc:
        raise PlazoVencido(f"plazo de {plazo_s} s vencido") from exc


def llamar_local(sistema: str, usuario: str, *, modelo: Optional[str] = None, url_base: Optional[str] = None,
                 plazo_s: Optional[float] = None, esquema: Optional[dict] = None, max_tokens: int = 80,
                 temperatura: float = 0.0) -> str:
    """Ollama /api/chat (sin streaming). Devuelve el texto del modelo."""
    url = (url_base or _cfg("OLLAMA_BASE_URL", "http://localhost:11434")).rstrip("/")
    cuerpo = {
        "model": modelo or modelo_local(), "stream": False, "keep_alive": keep_alive(),
        "options": {"temperature": temperatura, "num_ctx": NUM_CTX, "num_predict": max_tokens},
        "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}],
    }
    if esquema is not None:
        cuerpo["format"] = esquema
    _ultimo_local.set(None)
    datos = _post_con_plazo(f"{url}/api/chat", cuerpo,
                            recortar_al_turno(plazo_s or _float("LLM_TIMEOUT_LOCAL_S", 25.0)))
    _ultimo_local.set({k: datos.get(k) for k in ("prompt_eval_count", "eval_count", "eval_duration",
                                                 "prompt_eval_duration", "load_duration", "total_duration")})
    return datos["message"]["content"]


_ultimo_local: ContextVar = ContextVar("ultimo_uso_local", default=None)


def tomar_ultimo_local() -> Optional[dict]:
    """N18: tokens y tiempos (ns) que informó Ollama en la última llamar_local
    de este contexto, o None. Lo borra."""
    datos = _ultimo_local.get()
    _ultimo_local.set(None)
    return datos


def llamar_nube(sistema: str, usuario: str, *, url_base: Optional[str] = None, clave: Optional[str] = None,
                modelo: Optional[str] = None, plazo_s: Optional[float] = None, json_salida: bool = False,
                max_tokens: int = 80, temperatura: float = 0.0, extra: Optional[dict] = None) -> str:
    """POST {url_base}/chat/completions (API compatible con OpenAI). `extra`:
    campos adicionales del cuerpo (p. ej. el esfuerzo de razonamiento)."""
    url = (url_base or _cfg("LLM_NUBE_URL_BASE", "")).rstrip("/")
    cuerpo = {
        "model": modelo or (presupuesto_nube.modelos() or [None])[0], "temperature": temperatura,
        "max_tokens": max_tokens,
        "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}],
    }
    cuerpo.update(extra or {})
    if json_salida:
        cuerpo["response_format"] = {"type": "json_object"}
    encabezados = {"Authorization": f"Bearer {clave or _cfg('LLM_NUBE_CLAVE', '')}"}
    _ultimo_uso.set(None)
    datos = _post_con_plazo(f"{url}/chat/completions", cuerpo,
                            recortar_al_turno(plazo_s or _float("LLM_TIMEOUT_NUBE_S", 8.0)), encabezados)
    _ultimo_uso.set(presupuesto_nube.uso_de_respuesta(datos))
    _ultimo_final.set((datos["choices"][0].get("finish_reason") or None) if datos.get("choices") else None)
    return datos["choices"][0]["message"]["content"]


_ultimo_uso: ContextVar = ContextVar("ultimo_uso_nube", default=None)


# ---------------------------------------------------------------------------
# N20: segundo proveedor en la nube (Gemini, API compatible con OpenAI)
# ---------------------------------------------------------------------------
NUBE2_URL_POR_DEFECTO = "https://generativelanguage.googleapis.com/v1beta/openai/"
JSON_MODO_FORMATO, JSON_MODO_PROMPT = "response_format", "prompt"
INSTRUCCION_JSON = "\n\nResponde únicamente con el objeto JSON, sin texto antes ni después."
_FINALES_BLOQUEADOS = {"content_filter", "safety", "blocked", "prohibited_content", "recitation"}


class RespuestaVacia(RuntimeError):
    """El proveedor respondió sin texto."""


class RespuestaBloqueada(RuntimeError):
    """El proveedor bloqueó la respuesta con sus filtros."""


class RespuestaCortada(RuntimeError):
    """N23: la respuesta terminó por el límite de tokens y no quedó ninguna frase completa."""


_FIN_FRASE = re.compile(r"[.!?…](?=\s|$)")


def sin_frase_cortada(texto: str, *, json_salida: bool = False) -> str:
    """N23 (2.8): de una respuesta cortada por longitud, solo las frases
    completas («Para un proyecto de 55» -> ""). Un JSON cortado no sirve."""
    texto = (texto or "").strip()
    if json_salida or not texto:
        return ""
    finales = list(_FIN_FRASE.finditer(texto))
    return texto[:finales[-1].end()].strip() if finales else ""


def nube2_modelos() -> list:
    lista = _cfg("LLM_NUBE2_MODELOS", "")
    if isinstance(lista, str):
        lista = lista.split(",")
    salida = []
    for modelo in (lista or []):
        modelo = str(modelo).strip()
        if modelo and modelo not in salida:
            salida.append(modelo)
    return salida


def nube2_activa() -> bool:
    """Sin LLM_NUBE2_CLAVE o sin LLM_NUBE2_MODELOS: apagado, sin error."""
    return bool(str(_cfg("LLM_NUBE2_CLAVE", "") or "").strip()) and bool(nube2_modelos())


def nube2_json_modo() -> str:
    modo = str(_cfg("LLM_NUBE2_JSON_MODO", JSON_MODO_PROMPT)).strip().lower()
    return modo if modo in (JSON_MODO_FORMATO, JSON_MODO_PROMPT) else JSON_MODO_PROMPT


def nube2_plazo() -> float:
    return plazo_con_techo("LLM_NUBE2_TIMEOUT_S", 15.0)


def nube2_max_tokens() -> int:
    """LLM_NUBE2_MAX_TOKENS (500). Si el proveedor razona, esos tokens cuentan:
    con pocos, el JSON puede salir cortado (ver docs/modo_conductor.md)."""
    try:
        return max(50, int(_cfg("LLM_NUBE2_MAX_TOKENS", 500)))
    except (TypeError, ValueError):
        return 500


def respaldo_local() -> bool:
    """LLM_RESPALDO_LOCAL=1: el modelo local como último recurso de la cadena."""
    return str(_cfg("LLM_RESPALDO_LOCAL", "0")).strip().lower() in ("1", "true", "si", "sí")


_parametro_rechazado: ContextVar = ContextVar("parametro_rechazado", default=None)
_ultimo_final: ContextVar = ContextVar("ultimo_final_nube2", default=None)


def tomar_ultimo_final() -> Optional[str]:
    """El finish_reason de la última respuesta del segundo proveedor («stop»,
    «length» = cortada por el límite de tokens...). Lo borra."""
    valor = _ultimo_final.get()
    _ultimo_final.set(None)
    return valor


def tomar_parametro_rechazado() -> Optional[str]:
    """El parámetro que rechazó el segundo proveedor en la última llamada
    (y se reintentó sin él), o None. Lo borra."""
    valor = _parametro_rechazado.get()
    _parametro_rechazado.set(None)
    return valor


_TOKEN_LARGO = re.compile(r"[A-Za-z0-9_\-]{20,}")


def mensaje_de_error(exc: BaseException) -> str:
    """El mensaje de error del proveedor, corto y sin nada que parezca una clave
    (cadenas largas se reemplazan por «…»). Para diagnóstico."""
    texto = ""
    respuesta = getattr(exc, "response", None)
    if respuesta is not None:
        try:
            datos = respuesta.json()
            error = datos[0].get("error") if isinstance(datos, list) and datos else datos.get("error")
            texto = (error.get("message") if isinstance(error, dict) else str(error or "")) or respuesta.text
        except Exception:
            try:
                texto = respuesta.text
            except Exception:
                texto = ""
    texto = texto or f"{type(exc).__name__}: {exc}"
    return _TOKEN_LARGO.sub("…", " ".join(str(texto).split()))[:160]


def _texto_de_respuesta(datos: dict) -> str:
    opciones = (datos or {}).get("choices") or []
    if not opciones:
        raise RespuestaBloqueada("sin opciones")
    final = str(opciones[0].get("finish_reason") or "").lower()
    _ultimo_final.set(final or None)
    texto = ((opciones[0].get("message") or {}).get("content") or "")
    if final in _FINALES_BLOQUEADOS and not texto.strip():
        raise RespuestaBloqueada(final)
    if not texto.strip():
        raise RespuestaVacia(final or "vacia")
    return texto


def llamar_nube2(sistema: str, usuario: str, *, modelo: str, plazo_s: Optional[float] = None,
                 max_tokens: int = 500, temperatura: float = 0.2) -> str:
    """POST {LLM_NUBE2_URL_BASE}/chat/completions. JSON según
    LLM_NUBE2_JSON_MODO («response_format» o «prompt») y reasoning_effort =
    LLM_NUBE2_ESFUERZO (sin otros parámetros de razonamiento). Si el
    proveedor rechaza un parámetro opcional (400), un reintento sin él."""
    url = str(_cfg("LLM_NUBE2_URL_BASE", NUBE2_URL_POR_DEFECTO) or NUBE2_URL_POR_DEFECTO).rstrip("/")
    opcionales = {}
    esfuerzo = str(_cfg("LLM_NUBE2_ESFUERZO", "low") or "").strip()
    if esfuerzo:
        opcionales["reasoning_effort"] = esfuerzo
    if nube2_json_modo() == JSON_MODO_FORMATO:
        opcionales["response_format"] = {"type": "json_object"}
    else:
        sistema = sistema + INSTRUCCION_JSON
    base = {"model": modelo, "temperature": temperatura, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}]}
    encabezados = {"Authorization": f"Bearer {_cfg('LLM_NUBE2_CLAVE', '')}"}
    _parametro_rechazado.set(None)
    plazo = recortar_al_turno(plazo_s or nube2_plazo())  # N46 (3b)
    try:
        datos = _post_con_plazo(f"{url}/chat/completions", {**base, **opcionales}, plazo, encabezados)
    except httpx.HTTPStatusError as exc:
        if exc.response is None or exc.response.status_code != 400 or not opcionales:
            raise
        try:
            texto_error = (exc.response.text or "").lower()
        except Exception:
            texto_error = ""
        quitar = [p for p in opcionales if p in texto_error] or list(opcionales)
        _parametro_rechazado.set(",".join(quitar))
        logger.warning("llm proveedor=nube2 parametro_rechazado=%s (reintento sin él)", ",".join(quitar))
        restantes = {k: v for k, v in opcionales.items() if k not in quitar}
        datos = _post_con_plazo(f"{url}/chat/completions", {**base, **restantes}, plazo, encabezados)
    _ultimo_uso.set(presupuesto_nube.uso_de_respuesta(datos))  # N41: el uso real para el cupo de Gemini
    return _texto_de_respuesta(datos)


def tomar_ultimo_uso() -> Optional["presupuesto_nube.Uso"]:
    """Uso (tokens) de la última llamar_nube de este contexto, o None si el
    proveedor no lo informó (o la llamada fue simulada). Lo borra."""
    uso = _ultimo_uso.get()
    _ultimo_uso.set(None)
    return uso


def estimar_tokens(*textos: str) -> int:
    """Tokens aproximados (3,5 caracteres por token)."""
    return int(-(-sum(len(t or "") for t in textos) // 3.5))


# ---------------------------------------------------------------------------
# Punto de entrada para el motor
# ---------------------------------------------------------------------------
@dataclass
class Respuesta:
    texto: str
    origen: str          # traza_turno.LLM_NUBE | traza_turno.LLM_LOCAL
    duracion_ms: int


def completar(sistema: str, usuario: str, *, tarea: str, sistema_nube: Optional[str] = None,
              mensaje_nube: Optional[str] = None, esquema: Optional[dict] = None, max_tokens: int = 80,
              temperatura: float = 0.0, plazo_local_s: Optional[float] = None,
              plazo_nube_s: Optional[float] = None, modelo_local: Optional[str] = None,
              marcar_traza: bool = True, en_turno: bool = True) -> Optional[Respuesta]:
    """Respuesta del primer proveedor que conteste, o None (seguir con reglas).

    `sistema` / `usuario`: lo que recibe el modelo LOCAL (puede llevar más
    contexto: no sale del equipo). `sistema_nube` / `mensaje_nube`: lo que
    puede ir a la NUBE; si falta alguno, esta tarea nunca sale del equipo.
    `sistema_nube` debe ser una constante del código (o armarse solo con
    datos públicos sin precios, como el catálogo del clasificador);
    `mensaje_nube` se enmascara aquí con preparar_para_nube() antes de enviarlo.
    `marcar_traza=False`: el llamador marca el origen solo si usa la salida
    (p. ej. si la valida y la descarta, el turno sigue siendo de reglas).
    G27: `en_turno` (por defecto): hay un cliente esperando. Entonces (B1) el
    local nunca espera más que LLM_LOCAL_TIMEOUT ni se llama en frío (se
    calienta aparte), (B2) se consulta y se alimenta el cortacircuitos y
    (B8) un fallo queda en la traza como «motivo:proveedor:fase»."""
    elegido = proveedor()
    if elegido == PROVEEDOR_NINGUNO:
        return None
    if en_turno:
        from . import circuito_modelo
        if circuito_modelo.abierto():
            logger.info("llm tarea=%s proveedor=%s motivo=circuito_abierto", tarea, elegido)
            traza_turno.marcar_fallo(motivo_detallado(circuito_modelo.MOTIVO, elegido, tarea))
            return None
        if elegido == PROVEEDOR_LOCAL and _local_en_frio():
            logger.info("llm tarea=%s proveedor=local motivo=frio (se calienta aparte)", tarea)
            traza_turno.marcar_fallo(motivo_detallado("frio", elegido, tarea))
            return None
        plazo_local_s = min(float(plazo_local_s or plazo_turno_local()), plazo_turno_local())
    respuesta = _completar(sistema, usuario, tarea=tarea, sistema_nube=sistema_nube, mensaje_nube=mensaje_nube,
                           esquema=esquema, max_tokens=max_tokens, temperatura=temperatura,
                           plazo_local_s=plazo_local_s, plazo_nube_s=plazo_nube_s, modelo_local=modelo_local,
                           marcar_traza=marcar_traza)
    if en_turno:
        from . import circuito_modelo
        fallo = _ultimo_fallo.get()
        _ultimo_fallo.set(None)
        if respuesta is not None:
            circuito_modelo.registrar(None, None)
        elif fallo:
            circuito_modelo.registrar(None, fallo)
            traza_turno.marcar_fallo(motivo_detallado(fallo, elegido, tarea))
    return respuesta


# G27 (B8): la fase de cada tarea, para el motivo «timeout:local:clasificador».
FASES = {"clasificador_intencion": "clasificador", "duda_segura": "duda", "comprension_turno": "comprension",
         "idea_cliente": "idea", "reconocimiento": "reconocimiento", "resumen_informe": "resumen", "rag": "rag",
         "entendimiento": "entendimiento"}
_ultimo_fallo: ContextVar = ContextVar("ultimo_fallo_llm", default=None)


def motivo_detallado(motivo: str, proveedor_: str, tarea: str) -> str:
    """«timeout:local:entendimiento» (B8): qué venció, de qué proveedor, en qué fase."""
    return f"{motivo}:{proveedor_}:{FASES.get(tarea, tarea)}"[:40]


def plazo_turno_local() -> float:
    """B1: lo máximo que un turno de usuario espera al modelo local."""
    return _float("LLM_LOCAL_TIMEOUT", 12.0)


def _local_en_frio() -> bool:
    """B1: el modelo local está frío (sin uso reciente) en el servidor real:
    el turno no lo espera y se calienta en segundo plano. En las pruebas
    (debe_precalentar() es False) nunca se considera frío aquí."""
    from . import entendimiento_modelo as em
    if not em.debe_precalentar() or not em.llamada_en_frio():
        return False
    em.calentar_en_segundo_plano()
    return True


def _motivo_de_excepcion(exc: BaseException) -> str:
    if isinstance(exc, (PlazoVencido, httpx.TimeoutException, TimeoutError)):
        return "timeout"
    if isinstance(exc, (httpx.ConnectError, ConnectionError)):
        return "no_disponible"
    return "excepcion"


def _completar(sistema: str, usuario: str, *, tarea: str, sistema_nube: Optional[str], mensaje_nube: Optional[str],
               esquema: Optional[dict], max_tokens: int, temperatura: float, plazo_local_s: Optional[float],
               plazo_nube_s: Optional[float], modelo_local: Optional[str], marcar_traza: bool) -> Optional[Respuesta]:
    elegido = proveedor()
    if elegido == PROVEEDOR_NUBE:
        # G26 (4d): con la nube elegida NUNCA se pasa en silencio a Ollama: si
        # falta su configuración o falla, None (el llamador sigue con reglas o
        # el respaldo). El modelo local solo con LLM_PROVEEDOR=local.
        motivo = motivo_configuracion()
        if motivo:
            logger.warning("llm tarea=%s proveedor=nube motivo=%s", tarea, motivo)
            return None
        if not sistema_nube or mensaje_nube is None:
            logger.info("llm tarea=%s proveedor=nube motivo=tarea_solo_local", tarea)
            return None
        return _intentar_nube(tarea, sistema_nube, mensaje_nube, esquema, max_tokens, temperatura,
                              plazo_nube_s, marcar_traza)
    # Proveedor local: el modelo del equipo.
    with ranura_modelo(PROVEEDOR_LOCAL) as hay_ranura:
        if not hay_ranura:
            logger.info("llm tarea=%s proveedor=local motivo=ocupado", tarea)
            return None
        inicio_local = time.monotonic()
        marca = "frio" if local_en_frio() else "tibio"
        try:
            texto = llamar_local(sistema, usuario, modelo=modelo_local, esquema=esquema, max_tokens=max_tokens,
                                 temperatura=temperatura, plazo_s=plazo_local_s)
            traza_turno.registrar_llamada(PROVEEDOR_LOCAL, tarea, _ms(inicio_local), marca, "ok")
            return _exito(tarea, traza_turno.LLM_LOCAL, texto, inicio_local, marcar_traza)
        except Exception as exc:
            _ultimo_fallo.set(_motivo_de_excepcion(exc))
            traza_turno.registrar_llamada(PROVEEDOR_LOCAL, tarea, _ms(inicio_local), marca,
                                          _motivo_de_excepcion(exc))
            logger.warning("llm tarea=%s proveedor=local motivo=%s duracion_ms=%d", tarea, type(exc).__name__,
                           _ms(inicio_local))
            return None


def _intentar_nube(tarea, sistema_nube, mensaje_nube, esquema, max_tokens, temperatura, plazo_nube_s,
                   marcar_traza) -> Optional[Respuesta]:
    """None = la nube no respondió (pausa por 429, cupo por minuto, ranuras
    llenas o error): el llamador sigue con el local."""
    if nube_en_pausa():
        logger.info("llm tarea=%s proveedor=nube motivo=pausa_por_429", tarea)
        return None
    with ranura_modelo(PROVEEDOR_NUBE) as hay_ranura:
        if not hay_ranura:
            logger.info("llm tarea=%s proveedor=nube motivo=ocupado", tarea)
            return None
        mensaje = preparar_para_nube(mensaje_nube)
        prompt = estimar_tokens(sistema_nube, mensaje)
        # N41: se reserva la salida esperada, no el techo (max_tokens sigue siendo el techo).
        reserva, motivo = presupuesto_nube.elegir(prompt, presupuesto_nube.salida_reservada(max_tokens))
        if reserva is None:
            logger.info("llm tarea=%s proveedor=nube motivo=sin_cupo detalle=%s", tarea, motivo)
            return None
        inicio = time.monotonic()
        # N23 (2.8): los ajustes por modelo (esfuerzo bajo y razonamiento
        # oculto) también aquí; sin ellos un modelo que razona gastaba el
        # tope en razonar y el texto salía cortado («Para un proyecto de 55»).
        from . import entendimiento_modelo
        ajustes = entendimiento_modelo.ajustes_modelo(reserva.modelo or "")
        tope = max(max_tokens, ajustes["max_tokens"]) if ajustes["extra"] else max_tokens
        try:
            tomar_ultimo_uso()
            tomar_ultimo_final()
            texto = llamar_nube(sistema_nube, mensaje, modelo=reserva.modelo, max_tokens=tope,
                                temperatura=temperatura, json_salida=esquema is not None, plazo_s=plazo_nube_s,
                                extra=ajustes["extra"])
            if tomar_ultimo_final() == "length":
                texto = sin_frase_cortada(texto, json_salida=esquema is not None)
                if not texto:
                    raise RespuestaCortada("cortada_por_longitud")
        except Exception as exc:
            motivo = type(exc).__name__
            if not es_429(exc):
                _ultimo_fallo.set(_motivo_de_excepcion(exc))  # un 429 es cupo: no abre el cortacircuitos
            if _pausar_nube_si_429(exc):
                motivo = "cupo_agotado_429"
                presupuesto_nube.soltar_tokens(reserva)
                if es_limite_diario(exc):
                    presupuesto_nube.marcar_limite(reserva.modelo, diario=True)
            logger.warning("llm tarea=%s proveedor=nube motivo=%s duracion_ms=%d", tarea, motivo, _ms(inicio))
            traza_turno.registrar_llamada(PROVEEDOR_NUBE, tarea, _ms(inicio), "nube", motivo)
            return None
        traza_turno.registrar_llamada(PROVEEDOR_NUBE, tarea, _ms(inicio), "nube", "ok")
        uso = tomar_ultimo_uso() or presupuesto_nube.Uso(entrada=prompt, salida=estimar_tokens(texto),
                                                          estimado=True)
        presupuesto_nube.registrar(reserva, uso)
        return _exito(tarea, traza_turno.LLM_NUBE, texto, inicio, marcar_traza)


def _ms(inicio: float) -> int:
    return int((time.monotonic() - inicio) * 1000)


def _exito(tarea: str, origen: str, texto: str, inicio: float, marcar_traza: bool) -> Respuesta:
    if marcar_traza:
        traza_turno.marcar(origen)
    duracion = _ms(inicio)
    # Sin el texto del cliente ni el del modelo.
    logger.info("llm tarea=%s proveedor=%s motivo=ok duracion_ms=%d", tarea, origen, duracion)
    return Respuesta(texto=texto, origen=origen, duracion_ms=duracion)
