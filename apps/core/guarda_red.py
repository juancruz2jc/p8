# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/guarda_red.py
# -----------------------------------------------------------------------------
# GUARDA DE RED PARA LAS PRUEBAS (dic-2026). Ninguna prueba puede llamar de
# verdad a la nube ni a Ollama: el modelo siempre se simula (fijar_cliente,
# fijar_cliente_local, patch de llamar_nube / llamar_local / _get_chatbot).
# - activar(): corta las conexiones a
#     * cualquier equipo que no sea esta máquina (la nube, Hugging Face...);
#     * esta máquina en el puerto de Ollama (OLLAMA_BASE_URL, por defecto
#       11434). Un servidor falso en otro puerto local sí se permite (lo usa
#       apps/chatbot/test_llm_cliente.py).
#   El intento lanza ConnectionRefusedError (el código lo trata como «modelo
#   caído», así nunca llega a salir) y queda anotado.
# - La prueba que lo intentó FALLA con el mensaje de MENSAJE, aunque el
#   código haya atrapado el error: lo revisa apps/core/test_runner.py
#   (manage.py test) y el fixture de conftest.py (pytest).
# - bloqueo_esperado(): para la prueba de la guarda misma.
# - Con --parallel mayor que 1 la conexión igual se corta en cada proceso,
#   pero el aviso solo se garantiza con --parallel 1 (la regla del proyecto).
# Probar: python manage.py test apps.core.tests.GuardaRedTests
# =============================================================================
"""Corta las llamadas reales a la nube y a Ollama durante las pruebas."""

import contextlib
import ipaddress
import socket
import threading
from urllib.parse import urlparse

MENSAJE = ("GUARDA DE PRUEBAS: la prueba intentó una llamada REAL a {destino} ({donde}). "
           "Las pruebas nunca usan la nube ni Ollama: simula el modelo con fijar_cliente / "
           "fijar_cliente_local o con patch de llamar_nube, llamar_local o _get_chatbot.")

PUERTO_OLLAMA = 11434
_LOCALES = {"localhost", "localhost.localdomain", "", "0.0.0.0"}

_estado = {"activa": False, "puertos": {PUERTO_OLLAMA}}
_intentos: list = []
_cerrojo = threading.Lock()
_originales: dict = {}


def _es_local(host) -> bool:
    host = str(host or "").strip("[]").lower()
    if host in _LOCALES:
        return True
    try:
        return ipaddress.ip_address(host.split("%")[0]).is_loopback
    except ValueError:
        return False


def _anotar(destino: str, donde: str) -> ConnectionRefusedError:
    texto = MENSAJE.format(destino=destino, donde=donde)
    with _cerrojo:
        _intentos.append(texto)
    return ConnectionRefusedError(texto)


def _revisar(direccion) -> None:
    if not isinstance(direccion, tuple) or len(direccion) < 2:
        return  # sockets de archivo o pares internos: no es la red
    host, puerto = direccion[0], direccion[1]
    if not _es_local(host):
        raise _anotar("la nube o internet", f"{host}:{puerto}")
    if puerto in _estado["puertos"]:
        raise _anotar("Ollama", f"{host}:{puerto}")


def _connect(self, direccion):
    _revisar(direccion)
    return _originales["connect"](self, direccion)


def _connect_ex(self, direccion):
    _revisar(direccion)
    return _originales["connect_ex"](self, direccion)


def _getaddrinfo(host, *args, **kwargs):
    if isinstance(host, bytes):
        host = host.decode("ascii", "ignore")
    if not _es_local(host):
        raise socket.gaierror(-2, _anotar("la nube o internet", f"{host} (DNS)").args[0])
    return _originales["getaddrinfo"](host, *args, **kwargs)


def _puertos_de_ollama() -> set:
    puertos = {PUERTO_OLLAMA}
    try:
        from django.conf import settings
        url = getattr(settings, "OLLAMA_BASE_URL", "") or ""
        if url:
            puertos.add(urlparse(url).port or PUERTO_OLLAMA)
    except Exception:  # sin Django configurado: el puerto de siempre
        pass
    return puertos


def activar() -> None:
    """Instala la guarda (idempotente)."""
    if _estado["activa"]:
        return
    _estado["puertos"] = _puertos_de_ollama()
    _originales.update(connect=socket.socket.connect, connect_ex=socket.socket.connect_ex,
                       getaddrinfo=socket.getaddrinfo)
    socket.socket.connect = _connect
    socket.socket.connect_ex = _connect_ex
    socket.getaddrinfo = _getaddrinfo
    _estado["activa"] = True


def desactivar() -> None:
    if not _estado["activa"]:
        return
    socket.socket.connect = _originales["connect"]
    socket.socket.connect_ex = _originales["connect_ex"]
    socket.getaddrinfo = _originales["getaddrinfo"]
    _estado["activa"] = False


def activa() -> bool:
    return _estado["activa"]


def tomar_intentos() -> list:
    """Los intentos anotados desde la última vez (y los borra)."""
    with _cerrojo:
        vistos = list(_intentos)
        _intentos.clear()
    return vistos


@contextlib.contextmanager
def bloqueo_esperado():
    """Para probar la guarda: los intentos de dentro no hacen fallar la prueba."""
    previos = tomar_intentos()
    vistos: list = []
    try:
        yield vistos
    finally:
        vistos.extend(tomar_intentos())
        with _cerrojo:
            _intentos.extend(previos)
