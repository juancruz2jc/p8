# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/requests_mgmt/eventos.py
# -----------------------------------------------------------------------------
# ÚNICO punto para registrar el historial de una solicitud:
#     registrar_evento(solicitud, EventoSolicitud.Tipo.X, usuario=..., detalle=...)
# Nunca rompe la acción que lo llama: si falla, lo deja en el log y sigue.
# Dónde se llama hoy: chatbot/views.py (creada), requests_mgmt/views.py
# (revisada, contactada, descartada), agenda/views.py (cita confirmada,
# contactada), apu/views.py (APU creado/completo), quotations/services.py
# (cotización generada) y quotations/views.py (aprobada, rechazada,
# enviada, contactada).
# N53: el detalle (255) se recorta con «…» y registro, nunca en silencio.
# Probar: python manage.py test apps.requests_mgmt
# =============================================================================
import logging

from django.db import transaction

from apps.core.utils import recortar_con_aviso

logger = logging.getLogger(__name__)


def registrar_evento(solicitud, tipo: str, usuario=None, detalle: str = ''):
    """Agrega un evento al historial de `solicitud` y lo devuelve (None si no
    hay solicitud o si falló). El savepoint evita que un error de base de
    datos aquí deje inutilizable una transacción abierta del llamador."""
    if solicitud is None or getattr(solicitud, 'pk', None) is None:
        return None
    from .models import EventoSolicitud

    if usuario is not None and not getattr(usuario, 'is_authenticated', False):
        usuario = None
    try:
        with transaction.atomic():
            return EventoSolicitud.objects.create(
                solicitud=solicitud, tipo=tipo, usuario=usuario,
                detalle=recortar_con_aviso(detalle, 255, 'detalle', modelo='requests_mgmt.EventoSolicitud',
                                           ref=f'solicitud={solicitud.pk}'),
            )
    except Exception:
        logger.exception('No se pudo registrar el evento %s de la solicitud #%s', tipo, solicitud.pk)
        return None


def registrar_evento_unico(solicitud, tipo: str, usuario=None, detalle: str = ''):
    """Como registrar_evento, pero solo si la solicitud aún no tiene un
    evento de ese tipo (p. ej. "revisada": cuenta la primera revisión)."""
    if solicitud is None or getattr(solicitud, 'pk', None) is None:
        return None
    try:
        if solicitud.eventos.filter(tipo=tipo).exists():
            return None
    except Exception:
        logger.exception('No se pudo consultar el historial de la solicitud #%s', solicitud.pk)
        return None
    return registrar_evento(solicitud, tipo, usuario=usuario, detalle=detalle)
