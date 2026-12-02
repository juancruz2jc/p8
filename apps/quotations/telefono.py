# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/quotations/telefono.py
# -----------------------------------------------------------------------------
# Normaliza celulares para enlaces wa.me (57 + 10 dígitos).
# =============================================================================
"""
Normalizador de teléfono chico y autocontenido para el enlace de WhatsApp
(Fase 2d, Paso 6). Existe un normalizador equivalente en
apps/chatbot/engine/rules/regex_validators.py, pero es interno del motor de
reglas del chatbot — no se importa desde acá para no acoplar dos apps sin
relación por una función de unas pocas líneas.
"""
import re


def formatear_telefono_whatsapp(telefono: str) -> str | None:
    """Normaliza a dígitos puros con código de país, listo para wa.me
    (ej. '3001234567' -> '573001234567'; '+57 300 123 4567' -> lo mismo).
    Asume Colombia (+57) si el número no trae código de país. None si no
    hay nada usable."""
    if not telefono:
        return None
    digitos = re.sub(r'\D', '', telefono)
    if not digitos:
        return None
    if digitos.startswith('57') and len(digitos) == 12:
        return digitos
    if len(digitos) == 10:
        return f"57{digitos}"
    # Formato inesperado (otro codigo de pais, numero incompleto, etc.):
    # se manda tal cual en vez de bloquear el link por completo.
    return digitos
