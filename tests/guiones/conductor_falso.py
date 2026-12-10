# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/conductor_falso.py
# -----------------------------------------------------------------------------
# Modelo FALSO del modo conductor para los guiones (sin red). Cada mensaje
# del cliente que llega al modelo tiene en el guion su salida simulada (el
# JSON que devolvería un modelo real). Una entrada puede ser una LISTA: la
# primera salida y, si el validador la rechaza, la del reintento.
# - salidas: {mensaje_del_cliente: salida | [salida, salida_reintento]};
#   una salida es un dict (se pasa a JSON) o una excepción a lanzar.
# - .llamadas, .mensajes (lo que vio el modelo, ya enmascarado), .sin_guion.
# Uso: with conductor_falso.activo(salidas) as falso: ...
# =============================================================================
import contextlib
import json

from django.test import override_settings

from apps.chatbot.engine import conductor_modelo


def salida(respuesta: str, accion: str = "responder", campo: str = "", actualizaciones=None) -> dict:
    return {"actualizaciones": actualizaciones or [], "accion": accion, "campo": campo, "respuesta": respuesta}


def act(campo: str, valor, evidencia: str, **extra) -> dict:
    return {"campo": campo, "valor": valor, "evidencia": evidencia, **extra}


class ConductorFalso:
    def __init__(self, salidas: dict):
        self.salidas = {k: (list(v) if isinstance(v, list) else [v]) for k, v in salidas.items()}
        self.llamadas, self.mensajes, self.sin_guion, self.modelos, self.plazos = 0, [], [], [], []
        self.entradas = []

    def __call__(self, sistema, usuario, modelo, plazo_s):
        self.llamadas += 1
        self.modelos.append(modelo)
        self.plazos.append(plazo_s)
        carga = json.loads(usuario)
        self.entradas.append(carga)
        mensaje = carga.get("MENSAJE") or ""
        if mensaje.startswith("<<< ") and mensaje.endswith(" >>>"):  # N52: va delimitado
            mensaje = mensaje[4:-4]
        self.mensajes.append(mensaje)
        cola = self.salidas.get(mensaje)
        if not cola:
            self.sin_guion.append(mensaje)
            return json.dumps(salida("Te entiendo."))
        valor = cola.pop(0) if len(cola) > 1 else cola[0]
        if isinstance(valor, BaseException):
            raise valor
        return json.dumps(valor, ensure_ascii=False)


@contextlib.contextmanager
def activo(salidas: dict):
    falso = ConductorFalso(salidas)
    conductor_modelo.fijar_cliente(falso)
    try:
        with override_settings(LLM_MODO="conductor"):
            yield falso
    finally:
        conductor_modelo.fijar_cliente(None)
