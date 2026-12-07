# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/circuito_modelo.py
# -----------------------------------------------------------------------------
# CORTACIRCUITOS DEL MODELO (local o nube). Si el modelo agota el tiempo o
# falla, no tiene sentido hacer esperar al cliente 12 s en cada turno:
#   - Por sesión: MODELO_CIRCUITO_FALLOS_SESION (2) fallos SEGUIDOS en la
#     misma conversación -> el modelo se omite MODELO_CIRCUITO_MIN_SESION (3)
#     minutos en esa conversación: respaldo directo, sin esperar.
#   - Global: MODELO_CIRCUITO_FALLOS_GLOBAL (4) fallos en
#     MODELO_CIRCUITO_VENTANA_MIN (5) minutos, contando todas las sesiones ->
#     se omite MODELO_CIRCUITO_MIN_GLOBAL (2) minutos para todas.
#   - Pasado el plazo, la siguiente llamada es de PRUEBA: si responde, el
#     circuito se cierra; si vuelve a fallar, se abre otra vez el mismo plazo.
#   - Cuenta como fallo: timeout, no_disponible y excepcion (no el cupo de la
#     nube, que ya tiene su propia pausa en presupuesto_nube).
# El turno omitido queda como origen "respaldo" con motivo
# "circuito_abierto" (traza_turno, panel y tablero).
# El estado de la sesión vive en capa["n3"]["circuito"] (se guarda con la
# sesión); el global, en memoria del proceso (con varios procesos de
# gunicorn, cada uno lleva su cuenta).
# Probar: python manage.py test tests.guiones.test_mensaje_previo
# =============================================================================
"""Cortacircuitos del modelo: por sesión y global."""

import contextvars
import logging
import threading
import time
from typing import Optional

from django.conf import settings

logger = logging.getLogger(__name__)

MOTIVO = "circuito_abierto"
FALLOS = ("timeout", "no_disponible", "excepcion")

_lock = threading.Lock()
_global = {"fallos": [], "abierto_hasta": 0.0, "prueba": False}
# El estado de la sesión del turno en curso (capa["n3"]), para quien llama al
# modelo sin recibir la capa (duda_segura).
_n3_actual: contextvars.ContextVar = contextvars.ContextVar("n3_circuito", default=None)


def ahora() -> float:
    return time.time()


def _cfg(nombre: str, defecto):
    return getattr(settings, nombre, defecto)


def fallos_sesion() -> int:
    return int(_cfg("MODELO_CIRCUITO_FALLOS_SESION", 2))


def plazo_sesion() -> float:
    return float(_cfg("MODELO_CIRCUITO_MIN_SESION", 3)) * 60


def fallos_global() -> int:
    return int(_cfg("MODELO_CIRCUITO_FALLOS_GLOBAL", 4))


def ventana_global() -> float:
    return float(_cfg("MODELO_CIRCUITO_VENTANA_MIN", 5)) * 60


def plazo_global() -> float:
    return float(_cfg("MODELO_CIRCUITO_MIN_GLOBAL", 2)) * 60


def reiniciar() -> None:
    """Pruebas: circuito global cerrado y sin fallos (y los interruptores de
    proveedor, N18)."""
    from . import interruptor
    with _lock:
        _global.update(fallos=[], abierto_hasta=0.0, prueba=False)
    interruptor.reiniciar_todos()


def fijar_sesion(n3: Optional[dict]) -> None:
    """capa_intencion.atender: el estado de la sesión de este turno."""
    _n3_actual.set(n3)


def _estado(n3: Optional[dict]) -> dict:
    if n3 is None:
        n3 = _n3_actual.get()
    if n3 is None:
        return {}
    return n3.setdefault("circuito", {})


def abierto(n3: Optional[dict] = None) -> bool:
    """¿Hay que omitir el modelo en esta llamada? Pasado el plazo deja pasar
    una llamada de prueba."""
    t = ahora()
    estado = _estado(n3)
    hasta = float(estado.get("abierto_hasta") or 0)
    if hasta and t < hasta:
        return True
    with _lock:
        if _global["abierto_hasta"]:
            if t < _global["abierto_hasta"]:
                return True
            if _global["prueba"]:
                return True  # otra sesión ya hace la llamada de prueba
            _global["prueba"] = True
    return False


def registrar(n3: Optional[dict], motivo: Optional[str]) -> None:
    """Resultado de una llamada: None = respondió; si no, el motivo del fallo."""
    t = ahora()
    estado = _estado(n3)
    if motivo is None:
        if estado:
            estado.clear()
        with _lock:
            if _global["abierto_hasta"]:
                logger.info("circuito_modelo global=cerrado")
            _global.update(abierto_hasta=0.0, prueba=False)
            _global["fallos"] = [f for f in _global["fallos"] if t - f < ventana_global()]
        return
    if motivo not in FALLOS:
        with _lock:
            _global["prueba"] = False  # no hubo llamada (cupo): la prueba queda para otra
        return
    seguidos = int(estado.get("seguidos") or 0) + 1
    estado["seguidos"] = seguidos
    if seguidos >= fallos_sesion():
        estado["abierto_hasta"] = t + plazo_sesion()
        logger.warning("circuito_modelo sesion=abierto seguidos=%d minutos=%.1f", seguidos, plazo_sesion() / 60)
    with _lock:
        if _global["prueba"]:
            # Falló la llamada de prueba: otra vez el plazo completo.
            _global.update(abierto_hasta=t + plazo_global(), prueba=False, fallos=[t])
            logger.warning("circuito_modelo global=abierto (prueba fallida)")
            return
        fallos = [f for f in _global["fallos"] if t - f < ventana_global()] + [t]
        _global["fallos"] = fallos
        if len(fallos) >= fallos_global():
            _global.update(abierto_hasta=t + plazo_global(), prueba=False, fallos=[])
            logger.warning("circuito_modelo global=abierto fallos=%d minutos=%.1f", len(fallos), plazo_global() / 60)


def estado_global() -> dict:
    """Para el tablero y las pruebas."""
    with _lock:
        return {"abierto": bool(_global["abierto_hasta"] and ahora() < _global["abierto_hasta"]),
                "fallos_recientes": len(_global["fallos"])}
