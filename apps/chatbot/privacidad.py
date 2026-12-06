# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/privacidad.py
# -----------------------------------------------------------------------------
# Oculta celulares/correos escritos ANTES de aceptar la autorización de
# datos (Ley 1581). Si cambias el paso de autorización, revisa esto.
# En modo conductor también el nombre («me llamo...») y la dirección
# (conductor_datos.enmascarar; los valores quedan solo en memoria).
# =============================================================================
"""
privacidad.py
=============
Celulares y correos que el cliente escribe ANTES de autorizar el tratamiento
de datos (Ley 1581 de 2012) no se guardan en la transcripción del chat ni
llegan a los logs. Si autoriza, esos datos se piden de nuevo en el paso
normal de contacto.
"""
import logging

from .engine.rules.idea_cliente import quitar_datos_de_contacto


def autorizo_datos(session) -> bool:
    return bool(((session.intake_state or {}).get("datos") or {}).get("autorizacion_datos_fecha"))


def texto_para_transcripcion(session, texto: str) -> str:
    """El texto tal cual tras la autorización; enmascarado antes."""
    if not texto or autorizo_datos(session):
        return texto
    from .engine import conductor
    if conductor.activo():
        # Modo conductor: también el nombre («me llamo...») y la dirección
        # (quedan solo en memoria hasta la autorización; conductor_datos).
        from .engine import conductor_datos
        texto = conductor_datos.enmascarar(texto)
    return quitar_datos_de_contacto(texto)


class FiltroDatosContacto(logging.Filter):
    """Enmascara celulares y correos en cualquier registro de log."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            mensaje = record.getMessage()
        except Exception:
            return True
        limpio = quitar_datos_de_contacto(mensaje)
        if limpio != mensaje.strip():
            record.msg, record.args = limpio, None
        return True
