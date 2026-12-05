# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/checks.py
# -----------------------------------------------------------------------------
# Revisión de `manage.py check`: en producción (DEBUG=False) avisa si
# WHATSAPP_NUMBER falta o parece un número de relleno (3001112233,
# 3000000000, 1234567, dígitos repetidos). En ese caso el chat nunca lo
# muestra (engine/contacto_persona.whatsapp_valido) y la escalera de contacto
# sigue sin ese último recurso (docs/escalera_contacto.md).
# =============================================================================
"""Revisiones de configuración del chatbot."""

from django.conf import settings
from django.core.checks import Warning, register


@register()
def revisar_whatsapp(app_configs=None, **kwargs) -> list:
    from .engine.contacto_persona import whatsapp_relleno
    if settings.DEBUG:
        return []
    numero = str(getattr(settings, "WHATSAPP_NUMBER", "") or "").strip()
    if not whatsapp_relleno(numero):
        return []
    motivo = "no está configurado" if not numero else "parece un número de relleno"
    return [Warning(
        f"WHATSAPP_NUMBER {motivo}: el chat no lo mostrará a los clientes.",
        hint="Define en el entorno de producción el número real de WhatsApp de p8 (con indicativo, +57...).",
        id="chatbot.W001",
    )]
