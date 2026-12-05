# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/checks.py
# -----------------------------------------------------------------------------
# Revisión de `manage.py check`: en producción (DEBUG=False) avisa si
# WHATSAPP_NUMBER falta o parece un número de relleno (3001112233,
# 3000000000, 1234567, dígitos repetidos). En ese caso el chat nunca lo
# muestra (engine/contacto_persona.whatsapp_valido) y la escalera de contacto
# sigue sin ese último recurso (docs/escalera_contacto.md).
# G26 (4c): con LLM_PROVEEDOR=nube y LLM_NUBE_CLAVE, LLM_NUBE_URL_BASE o
# LLM_NUBE_MODELO vacíos, un ERROR (chatbot.E001) que nombra la variable. En
# producción (DEBUG=False) se revisa también al arrancar (apps.py) y el
# arranque se detiene.
# =============================================================================
"""Revisiones de configuración del chatbot."""

from django.conf import settings
from django.core.checks import Error, Warning, register


def errores_nube() -> list:
    """G26 (4c): un Error por cada variable de la nube que falta."""
    from .engine import llm_cliente
    if llm_cliente.proveedor() != llm_cliente.PROVEEDOR_NUBE:
        return []
    return [Error(
        f"LLM_PROVEEDOR=nube pero {variable} está vacía: el chat respondería sin modelo.",
        hint=f"Define {variable} en el entorno (la clave nunca en el repositorio) o usa LLM_PROVEEDOR=local o "
             "ninguno.",
        id="chatbot.E001",
    ) for variable in llm_cliente.faltantes_nube()]


@register()
def revisar_nube(app_configs=None, **kwargs) -> list:
    return errores_nube()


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


@register()
def revisar_explicaciones(app_configs=None, **kwargs) -> list:
    """G27 (B5): las explicaciones de las opciones las revisa el arquitecto;
    en producción se avisa si queda alguna pendiente."""
    if settings.DEBUG:
        return []
    from .engine import explica_opciones
    n = explica_opciones.pendientes()
    if not n:
        return []
    return [Warning(
        f"Hay {n} explicaciones de opciones con revision_arquitecto=pendiente.",
        hint="Revísalas en apps/chatbot/engine/data/explicaciones_opciones.json y márcalas 'aprobada'.",
        id="chatbot.W002",
    )]
