# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/interruptor.py
# -----------------------------------------------------------------------------
# INTERRUPTOR DE CIRCUITO POR PROVEEDOR (N18, Parte 4.3). Componente
# reutilizable: una instancia por proveedor («local», «nube» o el nombre que
# se quiera), en memoria del proceso.
#   - cerrado: se llama al proveedor.
#   - LLM_INTERRUPTOR_FALLOS (2) fallos SEGUIDOS -> abierto: no se llama
#     durante LLM_INTERRUPTOR_PAUSA_S (180 s).
#   - pasada la pausa, UNA sola llamada de prueba (las demás siguen sin
#     llamar): si responde, se cierra; si falla, se abre otra pausa completa.
# Uso:
#     from apps.chatbot.engine import interruptor
#     i = interruptor.de("local")
#     if i.permite(): ... i.exito() / i.fallo()
# Pruebas: interruptor.reiniciar_todos(); el reloj se puede fijar con
# interruptor.fijar_reloj(fn).
# No reemplaza a circuito_modelo.py (cortacircuitos por sesión y global del
# turno de reglas): los dos se consultan en el modo conductor.
# Probar: python manage.py test apps.chatbot.test_timeouts_n18 --parallel 1
# =============================================================================
"""Interruptor de circuito reutilizable, uno por proveedor."""

import logging
import threading
import time
from typing import Callable, Optional

from django.conf import settings

logger = logging.getLogger(__name__)

CERRADO, ABIERTO, PRUEBA = "cerrado", "abierto", "prueba"
_reloj: list = [time.monotonic]


def fijar_reloj(fn: Optional[Callable[[], float]]) -> None:
    """Pruebas: otro reloj (None: el real)."""
    _reloj[0] = fn or time.monotonic


def _ahora() -> float:
    return _reloj[0]()


class Interruptor:
    """Abre tras `fallos` fallos seguidos; tras `pausa_s`, una llamada de prueba."""

    def __init__(self, nombre: str, fallos: Optional[int] = None, pausa_s: Optional[float] = None):
        self.nombre = nombre
        self._fallos = fallos
        self._pausa_s = pausa_s
        self._lock = threading.Lock()
        self._seguidos = 0
        self._abierto_hasta = 0.0
        self._probando = False

    @property
    def fallos_para_abrir(self) -> int:
        return int(self._fallos if self._fallos is not None else getattr(settings, "LLM_INTERRUPTOR_FALLOS", 2))

    @property
    def pausa_s(self) -> float:
        return float(self._pausa_s if self._pausa_s is not None
                     else getattr(settings, "LLM_INTERRUPTOR_PAUSA_S", 180))

    def estado(self) -> str:
        with self._lock:
            if self._probando:
                return PRUEBA
            return ABIERTO if self._abierto_hasta else CERRADO

    def permite(self) -> bool:
        """¿Se puede llamar ahora? Pasada la pausa deja pasar UNA prueba."""
        with self._lock:
            if not self._abierto_hasta:
                return True
            if self._probando or _ahora() < self._abierto_hasta:
                return False
            self._probando = True
            logger.info("interruptor %s llamada_de_prueba", self.nombre)
            return True

    def exito(self) -> None:
        with self._lock:
            if self._abierto_hasta:
                logger.info("interruptor %s cerrado", self.nombre)
            self._seguidos = 0
            self._abierto_hasta = 0.0
            self._probando = False

    def fallo(self) -> None:
        with self._lock:
            if self._probando:
                self._abierto_hasta = _ahora() + self.pausa_s
                self._probando = False
                logger.warning("interruptor %s abierto (prueba fallida) segundos=%.0f", self.nombre, self.pausa_s)
                return
            self._seguidos += 1
            if self._seguidos >= self.fallos_para_abrir and not self._abierto_hasta:
                self._abierto_hasta = _ahora() + self.pausa_s
                logger.warning("interruptor %s abierto seguidos=%d segundos=%.0f", self.nombre, self._seguidos,
                               self.pausa_s)

    def abrir(self, segundos: float, motivo: str = "") -> None:
        """N20: abierto por un tiempo fijo (429: 60 s por minuto, 900 s por
        día), sin esperar a los fallos seguidos. Luego, una prueba."""
        with self._lock:
            self._abierto_hasta = max(self._abierto_hasta, _ahora() + float(segundos))
            self._probando = False
            self._seguidos = 0
            logger.warning("interruptor %s abierto motivo=%s segundos=%.0f", self.nombre, motivo or "-", segundos)

    def reiniciar(self) -> None:
        with self._lock:
            self._seguidos = 0
            self._abierto_hasta = 0.0
            self._probando = False


_registro: dict = {}
_lock_registro = threading.Lock()


def de(proveedor: str) -> Interruptor:
    """El interruptor de ese proveedor (se crea la primera vez)."""
    with _lock_registro:
        if proveedor not in _registro:
            _registro[proveedor] = Interruptor(proveedor)
        return _registro[proveedor]


def reiniciar_todos() -> None:
    with _lock_registro:
        for i in _registro.values():
            i.reiniciar()
