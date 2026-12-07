# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/presupuesto_nube.py
# -----------------------------------------------------------------------------
# PRESUPUESTO DE LA NUBE POR MODELO. Cada modelo tiene sus propios cupos
# (así los cuenta el proveedor): tokens por minuto, tokens por día, llamadas
# por minuto y llamadas por día. Lo usan entendimiento_modelo.py (rotación de
# modelos) y llm_cliente._intentar_nube (resto de tareas en la nube).
# - Modelos, en orden: LLM_NUBE_MODELOS (lista separada por comas). Sin ella,
#   LLM_NUBE_MODELO y luego LLM_NUBE_MODELO_RESPALDO (compatibilidad).
# - Cupos para todos los modelos: LLM_NUBE_TPM_MAX (6500), LLM_NUBE_TPD_MAX
#   (180000), LLM_NUBE_RPM_MAX (25) y LLM_NUBE_RPD_MAX (950). Por modelo:
#   LLM_NUBE_LIMITES_POR_MODELO, JSON {"modelo": {"tpm": .., "tpd": .., "rpm":
#   .., "rpd": ..}} (lo que falte toma el valor general).
# - Tokens CONTADOS = entrada - caché + salida (los de la caché de prompts no
#   cuentan para los límites del proveedor). Antes de llamar se reserva una
#   estimación (con la fracción de caché que se vio en la última llamada de
#   ese modelo) y al volver se cambia por lo que informó el proveedor.
# - Por minuto: en memoria (ventanas de 60 s por modelo). Tokens por minuto
#   con margen del 90 % (UMBRAL_MINUTO), como antes.
# - Por día: tabla ConsumoNubeDia (fecha UTC + modelo), no se pierde al
#   reiniciar. Si la base no responde, se cuenta en memoria (y se avisa en
#   el registro una sola vez).
# - "Límite excedido": por minuto, el modelo descansa PAUSA_MINUTO_S (o lo
#   que diga retry-after, entre 5 y 60 s); por día (el proveedor dice "per
#   day"/TPD/RPD), queda agotado hasta el cambio de día UTC.
# - Aviso en el registro (WARNING) cuando un modelo pasa el 80 % de su cupo
#   diario de tokens; una vez por modelo y día.
# - reiniciar(): borra lo que hay en memoria (lo llaman las pruebas a través
#   de llm_cliente.cupo_nube.reiniciar() y entendimiento_modelo.tokens_nube).
# Probar: python manage.py test apps.chatbot.test_presupuesto_nube
# =============================================================================
"""Cupos por modelo de la nube: minuto en memoria, día en la base."""

import json
import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import date, datetime, timezone as dt_timezone
from typing import Optional

from django.conf import settings

from . import traza_turno

logger = logging.getLogger(__name__)

TPM_DEFECTO = 6500
TPD_DEFECTO = 180000
RPM_DEFECTO = 25
RPD_DEFECTO = 950
UMBRAL_MINUTO = 0.9
UMBRAL_AVISO_DIA = 0.8
PAUSA_MINUTO_S = 60.0


def _cfg(nombre: str, defecto=None):
    valor = getattr(settings, nombre, defecto)
    return defecto if valor in (None, "") else valor


def _entero(valor, defecto: int) -> int:
    try:
        return int(valor)
    except (TypeError, ValueError):
        return defecto


# ---------------------------------------------------------------------------
# Modelos y límites
# ---------------------------------------------------------------------------
def modelos() -> list:
    """Modelos de la nube en el orden en que se prueban."""
    lista = _cfg("LLM_NUBE_MODELOS", "")
    if isinstance(lista, str):
        lista = lista.split(",")
    lista = [str(m).strip() for m in (lista or []) if str(m).strip()]
    if not lista:
        lista = [str(_cfg("LLM_NUBE_MODELO", "")).strip(), str(_cfg("LLM_NUBE_MODELO_RESPALDO", "")).strip()]
    salida = []
    for modelo in lista:
        if modelo and modelo not in salida:
            salida.append(modelo)
    return salida


@dataclass(frozen=True)
class Limites:
    tpm: int
    tpd: int
    rpm: int
    rpd: int


def _por_modelo() -> dict:
    valor = _cfg("LLM_NUBE_LIMITES_POR_MODELO", {})
    if isinstance(valor, str):
        try:
            valor = json.loads(valor)
        except ValueError:
            logger.warning("nube LLM_NUBE_LIMITES_POR_MODELO no es un JSON válido; se usan los cupos generales")
            return {}
    return valor if isinstance(valor, dict) else {}


PREFIJO_NUBE2 = "nube2:"           # N41: los modelos de Gemini se cuentan como «nube2:<modelo>»
RESERVA_SALIDA_DEFECTO = 250
NUBE2_RPM_DEFECTO = 60
NUBE2_TPD_DEFECTO = 1_500_000
SIN_TOPE = 10 ** 12


def salida_reservada(max_tokens: int) -> int:
    """N41: los tokens de salida que se reservan antes de llamar: la salida
    ESPERADA (LLM_NUBE_RESERVA_SALIDA, 250), nunca más que el techo de la
    llamada (max_tokens). Al volver, registrar() cambia la reserva por el uso
    real que informe el proveedor. Antes se reservaba max_tokens entero (600)
    y el cupo por minuto se llenaba con salida que nunca llegaba."""
    reserva = _entero(_cfg("LLM_NUBE_RESERVA_SALIDA", RESERVA_SALIDA_DEFECTO), RESERVA_SALIDA_DEFECTO)
    techo = _entero(max_tokens, reserva)
    return max(0, min(reserva, techo) if techo > 0 else reserva)


def _limites_nube2() -> "Limites":
    """N41: Gemini (segundo proveedor) no tenía topes locales: un fallo en
    bucle podía disparar costos. Por defecto RPM 60 y TPD 1.500.000
    (LLM_NUBE2_RPM_MAX, LLM_NUBE2_TPD_MAX); tokens por minuto y llamadas por
    día sin tope salvo LLM_NUBE2_TPM_MAX / LLM_NUBE2_RPD_MAX."""
    return Limites(
        tpm=_entero(_cfg("LLM_NUBE2_TPM_MAX", SIN_TOPE), SIN_TOPE),
        tpd=_entero(_cfg("LLM_NUBE2_TPD_MAX", NUBE2_TPD_DEFECTO), NUBE2_TPD_DEFECTO),
        rpm=_entero(_cfg("LLM_NUBE2_RPM_MAX", NUBE2_RPM_DEFECTO), NUBE2_RPM_DEFECTO),
        rpd=_entero(_cfg("LLM_NUBE2_RPD_MAX", SIN_TOPE), SIN_TOPE),
    )


def limites(modelo: str) -> Limites:
    if str(modelo).startswith(PREFIJO_NUBE2):
        return _limites_nube2()
    propio = _por_modelo().get(modelo) or {}
    return Limites(
        tpm=_entero(propio.get("tpm"), _entero(_cfg("LLM_NUBE_TPM_MAX", TPM_DEFECTO), TPM_DEFECTO)),
        tpd=_entero(propio.get("tpd"), _entero(_cfg("LLM_NUBE_TPD_MAX", TPD_DEFECTO), TPD_DEFECTO)),
        rpm=_entero(propio.get("rpm"), _entero(_cfg("LLM_NUBE_RPM_MAX", RPM_DEFECTO), RPM_DEFECTO)),
        rpd=_entero(propio.get("rpd"), _entero(_cfg("LLM_NUBE_RPD_MAX", RPD_DEFECTO), RPD_DEFECTO)),
    )


# ---------------------------------------------------------------------------
# Uso informado por el proveedor
# ---------------------------------------------------------------------------
@dataclass
class Uso:
    entrada: int = 0
    salida: int = 0
    cache: int = 0
    estimado: bool = False  # True: el proveedor no informó el uso (se estimó)

    @property
    def contados(self) -> int:
        return max(0, self.entrada - self.cache) + self.salida


def uso_de_respuesta(datos: dict) -> Optional[Uso]:
    """Uso de una respuesta de /chat/completions (formato compatible con
    OpenAI: usage.prompt_tokens, usage.completion_tokens y
    usage.prompt_tokens_details.cached_tokens)."""
    uso = (datos or {}).get("usage") if isinstance(datos, dict) else None
    if not isinstance(uso, dict):
        return None
    detalles = uso.get("prompt_tokens_details") or {}
    cache = detalles.get("cached_tokens") if isinstance(detalles, dict) else None
    if cache is None:
        cache = uso.get("cached_tokens") or 0
    return Uso(entrada=_entero(uso.get("prompt_tokens"), 0), salida=_entero(uso.get("completion_tokens"), 0),
               cache=_entero(cache, 0))


# ---------------------------------------------------------------------------
# Ventanas de un minuto (en memoria, por modelo)
# ---------------------------------------------------------------------------
class _Ventana:
    def __init__(self, segundos: float = 60.0, reloj=time.monotonic):
        self.segundos, self.reloj = segundos, reloj
        self.marcas: deque = deque()  # [momento, cantidad]

    def total(self) -> int:
        ahora = self.reloj()
        while self.marcas and ahora - self.marcas[0][0] >= self.segundos:
            self.marcas.popleft()
        return sum(m[1] for m in self.marcas)

    def cuenta(self) -> int:
        self.total()
        return len(self.marcas)

    def agregar(self, cantidad: int) -> list:
        marca = [self.reloj(), cantidad]
        self.marcas.append(marca)
        return marca


@dataclass
class Reserva:
    modelo: str
    estimados: int
    marca_tokens: list = field(default_factory=list)


class _Estado:
    def __init__(self):
        self.lock = threading.RLock()
        self.reloj = time.monotonic
        self.reiniciar()

    def reiniciar(self) -> None:
        self.tokens_minuto: dict = {}
        self.llamadas_minuto: dict = {}
        self.pausa_hasta: dict = {}
        self.dia_memoria: dict = {}   # (fecha, modelo) -> dict, si la base no responde
        self.avisados: set = set()     # (fecha, modelo) ya avisados al 80 %
        self.fraccion_cache: dict = {}
        self.aviso_sin_base = False

    def ventana(self, tabla: dict, modelo: str) -> _Ventana:
        if modelo not in tabla:
            tabla[modelo] = _Ventana(reloj=self.reloj)
        return tabla[modelo]


_estado = _Estado()


def reiniciar() -> None:
    """Borra cupos, pausas y contadores en memoria (no toca la base)."""
    with _estado.lock:
        _estado.reiniciar()


def fijar_reloj(reloj=None) -> None:
    """Pruebas: reloj de las ventanas por minuto (None: el real)."""
    with _estado.lock:
        _estado.reloj = reloj or time.monotonic
        _estado.reiniciar()


def hoy() -> date:
    """Día del cupo diario: fecha UTC."""
    return datetime.now(dt_timezone.utc).date()


# ---------------------------------------------------------------------------
# Contador diario (persistente)
# ---------------------------------------------------------------------------
_CAMPOS_DIA = ("llamadas", "tokens_entrada", "tokens_salida", "tokens_cache", "tokens_contados")


def _vacio() -> dict:
    return {**{c: 0 for c in _CAMPOS_DIA}, "agotado": False, "aviso_80": False}


def _sin_base(exc: Exception) -> None:
    if not _estado.aviso_sin_base:
        _estado.aviso_sin_base = True
        logger.warning("nube contador_diario=memoria motivo=%s", type(exc).__name__)


def consumo_dia(modelo: str, fecha: Optional[date] = None) -> dict:
    """Lo gastado hoy por un modelo: llamadas, tokens (entrada, salida, caché,
    contados), agotado y aviso_80."""
    fecha = fecha or hoy()
    try:
        from apps.chatbot.models import ConsumoNubeDia
        fila = ConsumoNubeDia.objects.filter(fecha=fecha, modelo=modelo).values(
            *_CAMPOS_DIA, "agotado", "aviso_80").first()
        return dict(fila) if fila else _vacio()
    except Exception as exc:  # sin base (p. ej. pruebas sin base): memoria
        _sin_base(exc)
        with _estado.lock:
            return dict(_estado.dia_memoria.get((fecha, modelo)) or _vacio())


def _sumar_dia(modelo: str, uso: Optional[Uso], fecha: date, llamadas: int = 1, **marcas) -> dict:
    sumas = {"llamadas": llamadas}
    if uso is not None:
        sumas.update(tokens_entrada=uso.entrada, tokens_salida=uso.salida, tokens_cache=uso.cache,
                     tokens_contados=uso.contados)
    try:
        from django.db import transaction
        from django.db.models import F

        from apps.chatbot.models import ConsumoNubeDia
        with transaction.atomic():
            fila, _ = ConsumoNubeDia.objects.get_or_create(fecha=fecha, modelo=modelo)
            cambios = {c: F(c) + v for c, v in sumas.items() if v}
            cambios.update(marcas)
            if cambios:
                ConsumoNubeDia.objects.filter(pk=fila.pk).update(**cambios)
        return consumo_dia(modelo, fecha)
    except Exception as exc:
        _sin_base(exc)
        with _estado.lock:
            fila = _estado.dia_memoria.setdefault((fecha, modelo), _vacio())
            for c, v in sumas.items():
                fila[c] += v
            fila.update(marcas)
            return dict(fila)


# ---------------------------------------------------------------------------
# Decidir, reservar y registrar
# ---------------------------------------------------------------------------
def motivo_sin_cupo(modelo: str, tokens_estimados: int, *, ignorar_pausa: bool = False) -> Optional[str]:
    """None si el modelo tiene cupo para una llamada de ese tamaño; si no, el motivo."""
    lim = limites(modelo)
    with _estado.lock:
        if not ignorar_pausa and _estado.reloj() < _estado.pausa_hasta.get(modelo, 0.0):
            return "pausa_por_limite"
        if _estado.ventana(_estado.llamadas_minuto, modelo).cuenta() >= lim.rpm:
            return "llamadas_por_minuto"
        if _estado.ventana(_estado.tokens_minuto, modelo).total() + tokens_estimados > lim.tpm * UMBRAL_MINUTO:
            return "tokens_por_minuto"
    dia = consumo_dia(modelo)
    if dia.get("agotado"):
        return "agotado_hoy"
    if dia["tokens_contados"] + tokens_estimados > lim.tpd:
        return "tokens_por_dia"
    if dia["llamadas"] + 1 > lim.rpd:
        return "llamadas_por_dia"
    return None


def estimar_contados(modelo: str, tokens_prompt: int, tokens_salida: int) -> int:
    """Tokens que contará el proveedor, con la fracción de caché que se vio
    en la última llamada de ese modelo (0 al principio)."""
    with _estado.lock:
        fraccion = _estado.fraccion_cache.get(modelo, 0.0)
    return int(tokens_prompt * (1.0 - fraccion)) + tokens_salida


def reservar(modelo: str, tokens_estimados: int, *, ignorar_pausa: bool = False) -> tuple:
    """(Reserva, None) si hay cupo y lo aparta; (None, motivo) si no."""
    motivo = motivo_sin_cupo(modelo, tokens_estimados, ignorar_pausa=ignorar_pausa)
    if motivo:
        return None, motivo
    with _estado.lock:
        _estado.ventana(_estado.llamadas_minuto, modelo).agregar(1)
        marca = _estado.ventana(_estado.tokens_minuto, modelo).agregar(tokens_estimados)
    return Reserva(modelo=modelo, estimados=tokens_estimados, marca_tokens=marca), None


def elegir(tokens_prompt: int, tokens_salida: int, *, excluir=()) -> tuple:
    """El primer modelo de la lista con cupo: (Reserva, None) o (None, motivos)."""
    motivos = []
    for modelo in modelos():
        if modelo in excluir:
            continue
        reserva, motivo = reservar(modelo, estimar_contados(modelo, tokens_prompt, tokens_salida))
        if reserva is not None:
            return reserva, None
        motivos.append(f"{modelo}:{motivo}")
    return None, ",".join(motivos) or "sin_modelos"


def registrar(reserva: Reserva, uso: Uso) -> None:
    """Cambia la reserva por lo que informó el proveedor, suma al día, avisa
    al 80 % y anota el consumo en la traza del turno (ChatMessage)."""
    modelo = reserva.modelo
    with _estado.lock:
        if reserva.marca_tokens:
            reserva.marca_tokens[1] = uso.contados
        if not uso.estimado and uso.entrada > 0:
            _estado.fraccion_cache[modelo] = min(0.95, uso.cache / uso.entrada)
    fecha = hoy()
    dia = _sumar_dia(modelo, uso, fecha)
    traza_turno.sumar_consumo(modelo, uso.entrada, uso.salida, uso.cache, estimado=uso.estimado)
    tpd = limites(modelo).tpd
    if tpd and dia["tokens_contados"] >= UMBRAL_AVISO_DIA * tpd and not dia.get("aviso_80"):
        with _estado.lock:
            ya = (fecha, modelo) in _estado.avisados
            _estado.avisados.add((fecha, modelo))
        if not ya:
            _sumar_dia(modelo, None, fecha, llamadas=0, aviso_80=True)
            logger.warning("nube modelo=%s cupo_diario=%d%% tokens_contados=%d de %d", modelo,
                           int(100 * dia["tokens_contados"] / tpd), dia["tokens_contados"], tpd)
    logger.info("nube modelo=%s tokens_entrada=%d tokens_salida=%d tokens_cache=%d tokens_contados=%d%s",
                modelo, uso.entrada, uso.salida, uso.cache, uso.contados, " (estimados)" if uso.estimado else "")


def soltar_tokens(reserva: Optional[Reserva]) -> None:
    """El proveedor no procesó la llamada (límite excedido): sus tokens no
    cuentan (la llamada sí, en el minuto)."""
    if reserva is not None and reserva.marca_tokens:
        with _estado.lock:
            reserva.marca_tokens[1] = 0


def marcar_limite(modelo: str, *, diario: bool, espera_s: Optional[float] = None) -> None:
    """El proveedor respondió "límite excedido" para este modelo."""
    if diario:
        _sumar_dia(modelo, None, hoy(), llamadas=0, agotado=True)
        logger.warning("nube modelo=%s motivo=limite_diario_agotado", modelo)
        return
    pausa = PAUSA_MINUTO_S if espera_s is None else min(PAUSA_MINUTO_S, max(5.0, float(espera_s)))
    with _estado.lock:
        _estado.pausa_hasta[modelo] = _estado.reloj() + pausa
    logger.info("nube modelo=%s motivo=limite_por_minuto pausa_s=%.0f", modelo, pausa)


def todos_agotados_hoy() -> bool:
    """Todos los modelos sin cupo diario (agotados por el proveedor o al tope)."""
    lista = modelos()
    if not lista:
        return False
    for modelo in lista:
        dia = consumo_dia(modelo)
        lim = limites(modelo)
        if not (dia.get("agotado") or dia["tokens_contados"] >= lim.tpd or dia["llamadas"] >= lim.rpd):
            return False
    return True


def en_uso_minuto(modelo: Optional[str] = None) -> int:
    with _estado.lock:
        if modelo is not None:
            return _estado.ventana(_estado.tokens_minuto, modelo).total()
        return sum(v.total() for v in _estado.tokens_minuto.values())
