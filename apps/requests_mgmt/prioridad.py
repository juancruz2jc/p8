# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/requests_mgmt/prioridad.py
# -----------------------------------------------------------------------------
# Prioridad estratégica de una solicitud con los umbrales de settings
# (OPORTUNIDAD_GRANDE_M2 / OPORTUNIDAD_GRANDE_PRESUPUESTO). La regla está en
# apps/chatbot/engine/rules/perfiles.prioridad_estrategica (función pura);
# aquí solo se le pasan los datos de la ficha o de la solicitud.
# =============================================================================
from django.conf import settings

from apps.chatbot.engine.rules import perfiles


def _umbrales() -> dict:
    return {
        'umbral_m2': getattr(settings, 'OPORTUNIDAD_GRANDE_M2', None),
        'umbral_presupuesto': getattr(settings, 'OPORTUNIDAD_GRANDE_PRESUPUESTO', None),
    }


def prioridad_de_ficha(ficha: dict) -> str:
    """Al crear la solicitud desde el chatbot."""
    presupuesto = perfiles.presupuesto_de(None, ficha.get('precio_total_con_materiales'),
                                          ficha.get('precio_total_solo_mano_obra'))
    return perfiles.prioridad_estrategica(ficha.get('perfil_cliente'), ficha.get('area_m2'), presupuesto,
                                          **_umbrales())


def prioridad_de_solicitud(solicitud) -> str:
    """Al corregir el perfil a mano (o recalcular): con lo guardado."""
    presupuesto = perfiles.presupuesto_de(solicitud.presupuesto_cliente, solicitud.precio_total_con_materiales,
                                          solicitud.precio_total_solo_mano_obra)
    return perfiles.prioridad_estrategica(solicitud.perfil_cliente, solicitud.area_m2, presupuesto,
                                          **_umbrales())
