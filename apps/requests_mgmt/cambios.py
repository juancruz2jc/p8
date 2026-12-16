# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/requests_mgmt/cambios.py
# -----------------------------------------------------------------------------
# N23: cambios que el cliente pide por el chat DESPUÉS de enviar la solicitud.
# - en_estado_inicial(solicitud): «pendiente» y sin el evento «revisada».
# - cambiar_area(solicitud, m2): en el estado inicial sobrescribe el área
#   (area_m2 y, con un solo servicio, area_o_longitud); si el equipo ya la
#   revisó, NO sobrescribe: agrega a las notas internas «El cliente indicó
#   después del envío: área 55 m²» y marca con_cambios_cliente.
# - agregar_comentario(solicitud, texto): siempre como nota (observaciones del
#   cliente) y, si ya se revisó, también marca con_cambios_cliente.
# - pedir_correccion(solicitud, dato) (N32): «quiero corregir el correo» tras
#   el envío: nota «El cliente pidió corregir: correo» y SIEMPRE marca
#   con_cambios_cliente (el equipo debe ajustar el dato al contactarlo).
# Todo queda en CambioSolicitud (campo, anterior, nuevo, fecha, origen) y en
# el historial (EventoSolicitud «cambio_cliente»). Se ve en el panel
# (detalle de la solicitud) y en /admin/. Lo llama el chat
# (apps/chatbot/engine/post_envio.py). Nombre, celular, correo, ubicación y
# visita NO se cambian por el chat.
# N53: valor anterior (255) y nuevo (500) se recortan con «…» y una línea en
# el registro (apps/core/utils.recortar_con_aviso), nunca en silencio.
# Probar: python manage.py test apps.requests_mgmt.test_cambios_cliente
# =============================================================================
import logging
from decimal import Decimal
from typing import Optional

from django.db import transaction
from django.utils import timezone

from apps.core.utils import recortar_con_aviso

logger = logging.getLogger(__name__)

APLICADO, NOTA = "aplicado", "nota"


def solicitud_de_sesion(session) -> Optional[object]:
    """La última solicitud creada desde esta sesión del chat, o None."""
    from apps.portal.models import ProjectInquiry
    if session is None or getattr(session, "pk", None) is None:
        return None
    return ProjectInquiry.objects.filter(session=session).order_by("-pk").first()


def en_estado_inicial(solicitud) -> bool:
    from apps.portal.models import ProjectInquiry
    from .models import EventoSolicitud
    if solicitud.estado != ProjectInquiry.EstadoSolicitud.PENDIENTE:
        return False
    return not solicitud.eventos.filter(tipo=EventoSolicitud.Tipo.REVISADA).exists()


def _numero(valor) -> str:
    if valor in (None, ""):
        return ""
    return f"{float(valor):g}"


def _nota(solicitud, texto: str) -> None:
    sello = timezone.localtime().strftime("%Y-%m-%d %H:%M")
    linea = f"[{sello}] {texto}"
    solicitud.notas_internas = f"{solicitud.notas_internas}\n{linea}".strip() if solicitud.notas_internas else linea


def _registrar(solicitud, campo: str, anterior: str, nuevo: str, aplicado: bool) -> None:
    from .eventos import registrar_evento
    from .models import CambioSolicitud, EventoSolicitud
    # N53: con «…» y registro si no caben (nunca en silencio).
    ref = f'solicitud={solicitud.pk}'
    CambioSolicitud.objects.create(
        solicitud=solicitud, campo=campo, aplicado=aplicado,
        valor_anterior=recortar_con_aviso(anterior, 255, 'valor_anterior', modelo='requests_mgmt.CambioSolicitud',
                                          ref=ref),
        valor_nuevo=recortar_con_aviso(nuevo, 500, 'valor_nuevo', modelo='requests_mgmt.CambioSolicitud', ref=ref))
    detalle = f"{campo}: {anterior or '—'} -> {nuevo}" + ("" if aplicado else " (como nota)")
    registrar_evento(solicitud, EventoSolicitud.Tipo.CAMBIO_CLIENTE, detalle=detalle)


def cambiar_area(solicitud, m2: float) -> str:
    """APLICADO o NOTA (ver la guía)."""
    anterior = _numero(solicitud.area_m2)
    nuevo = f"{float(m2):g}"
    with transaction.atomic():
        if en_estado_inicial(solicitud):
            solicitud.area_m2 = Decimal(nuevo)
            if len(solicitud.servicios_detalle or []) <= 1 and solicitud.area_o_longitud is not None:
                solicitud.area_o_longitud = float(nuevo)
            solicitud.save(update_fields=["area_m2", "area_o_longitud", "fecha_actualizacion"])
            _registrar(solicitud, "area_m2", f"{anterior} m²" if anterior else "", f"{nuevo} m²", True)
            return APLICADO
        _nota(solicitud, f"El cliente indicó después del envío: área {nuevo} m²")
        solicitud.con_cambios_cliente = True
        solicitud.save(update_fields=["notas_internas", "con_cambios_cliente", "fecha_actualizacion"])
        _registrar(solicitud, "area_m2", f"{anterior} m²" if anterior else "", f"{nuevo} m²", False)
        return NOTA


def agregar_comentario(solicitud, texto: str) -> str:
    """El comentario del cliente queda como nota (nunca sobrescribe nada)."""
    texto = " ".join((texto or "").split())[:500]
    revisada = not en_estado_inicial(solicitud)
    with transaction.atomic():
        _nota(solicitud, f"Comentario del cliente después del envío: {texto}")
        campos = ["notas_internas", "fecha_actualizacion"]
        if revisada:
            solicitud.con_cambios_cliente = True
            campos.append("con_cambios_cliente")
        solicitud.save(update_fields=campos)
        _registrar(solicitud, "comentario", "", texto, False)
    return NOTA


def pedir_correccion(solicitud, dato: str) -> str:
    """N32 (Parte 5): el cliente pidió corregir un dato (correo, celular, fecha
    de la visita, dirección) que no se cambia por el chat: nota para el equipo
    y la solicitud queda «con cambios del cliente»."""
    dato = " ".join((dato or "datos").split())[:60]
    with transaction.atomic():
        _nota(solicitud, f"El cliente pidió corregir: {dato}")
        solicitud.con_cambios_cliente = True
        solicitud.save(update_fields=["notas_internas", "con_cambios_cliente", "fecha_actualizacion"])
        _registrar(solicitud, "correccion", "", dato, False)
    return NOTA
