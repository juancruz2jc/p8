# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/agenda/email.py
# -----------------------------------------------------------------------------
# Correos de la agenda (cita nueva / confirmada) al equipo. Destinatario:
# NOTIFICACIONES_ADMIN_EMAIL en .env.
# N56: piloto o demo: los avisos internos se omiten.
# =============================================================================
from django.conf import settings
from django.core.mail import EmailMessage
from django.utils import timezone

from apps.core.origen import omitir_si_simulado

# Mismo patrón que apps/quotations/email.py: función plana con EmailMessage
# + .send(fail_silently=False) — no se reinventa una capa de envío nueva.
# WhatsApp queda fuera de alcance de este paso (decisión explícita).


def _lineas_mapa(appointment) -> str:
    """Enlaces a Google Maps del punto que marcó el cliente (si lo marcó)."""
    inquiry = appointment.proyecto_inquiry
    if inquiry is None or not inquiry.tiene_punto:
        return ""
    distancia = (f"Distancia desde la sede: {inquiry.distancia_km} km en línea recta\n"
                 if inquiry.distancia_km is not None else "")
    return (f"Ver en el mapa: {inquiry.url_maps_busqueda}\n"
            f"Cómo llegar: {inquiry.url_maps_ruta}\n" + distancia)


def _resumen_solicitud(appointment) -> str:
    inquiry = appointment.proyecto_inquiry
    if not inquiry:
        return "(cita creada manualmente, sin solicitud de origen)"
    return inquiry.descripcion or inquiry.get_tipo_proyecto_display()


def enviar_notificacion_cita_nueva(appointment, link_panel: str) -> None:
    """Al equipo de p8, apenas se crea la cita 'propuesta' (hoy solo ocurre
    automáticamente al completar Fase 3 del chatbot — ver
    apps/chatbot/views.py). Avisa que hay una solicitud por revisar; si el
    cliente eligió una franja de lunes en el chatbot, la incluye para que
    el equipo la confirme (o asigne otra) desde el panel."""
    if omitir_si_simulado(appointment, 'cita_nueva'):  # N56
        return
    asunto = f"Nueva solicitud de cotización — {appointment.cliente_nombre or 'sin nombre'}"
    if appointment.fecha_hora:
        horario = (
            f"\nVisita solicitada: {timezone.localtime(appointment.fecha_hora):%d/%m/%Y a las %H:%M} "
            "(pendiente de confirmar)\n\n"
            "Revísala y confirma la visita técnica desde el panel:\n"
        )
    else:
        horario = "\nRevísala y asigna fecha/hora de la visita técnica desde el panel:\n"
    cuerpo = (
        "Llegó una nueva solicitud desde el chatbot del sitio web.\n\n"
        f"Cliente: {appointment.cliente_nombre or '(sin nombre)'}\n"
        f"Teléfono: {appointment.cliente_telefono or '(sin teléfono)'}\n"
        f"Dirección: {appointment.ubicacion or '(sin especificar)'}\n"
        + _lineas_mapa(appointment)
        + f"Servicio: {_resumen_solicitud(appointment)}\n"
        + horario
        + f"{link_panel}\n"
    )
    EmailMessage(asunto, cuerpo, to=[settings.NOTIFICACIONES_ADMIN_EMAIL]).send(fail_silently=False)


def enviar_notificaciones_cita_confirmada(appointment, link_panel: str) -> None:
    """Al confirmar (AppointmentConfirmView): aviso interno al equipo con la
    fecha/hora ya en firme. Al cliente NO se le escribe aquí: el admin elige
    si avisarle por WhatsApp o por correo desde la ficha de la cita (ver
    apps/agenda/avisos.py)."""
    # localtime: `fecha_hora` llega de la BD en UTC (USE_TZ=True); sin
    # convertir, el correo mostraba la hora 5 horas corrida.
    if omitir_si_simulado(appointment, 'cita_confirmada'):  # N56
        return
    cuando = f"{timezone.localtime(appointment.fecha_hora):%d/%m/%Y a las %H:%M}"

    asunto_admin = f"Cita confirmada — {appointment.cliente_nombre or 'sin nombre'} ({cuando})"
    cuerpo_admin = (
        f"Se confirmó la cita con {appointment.cliente_nombre or '(sin nombre)'}.\n\n"
        f"Fecha y hora: {cuando}\n"
        f"Ubicación: {appointment.ubicacion or '(sin especificar)'}\n"
        f"Teléfono: {appointment.cliente_telefono or '(sin teléfono)'}\n"
        f"Servicio: {_resumen_solicitud(appointment)}\n\n"
        f"Detalle en el panel:\n{link_panel}\n"
    )
    EmailMessage(asunto_admin, cuerpo_admin, to=[settings.NOTIFICACIONES_ADMIN_EMAIL]).send(fail_silently=False)

