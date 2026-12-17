# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/agenda/email.py
# -----------------------------------------------------------------------------
# Correos de la agenda (cita nueva / confirmada) al equipo. Destinatario:
# NOTIFICACIONES_ADMIN_EMAIL en .env.
# N56: piloto o demo: los avisos internos se omiten.
# N57B: aquí solo se ARMAN los correos (mensaje_*); el envío, las guardas y
# la auditoría son de apps/core/correo.py. Enlaces al panel con URL_PUBLICA.
# =============================================================================
from django.urls import reverse
from django.utils import timezone

from apps.core import correo
from apps.core.url_publica import url_externa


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


def _link_solicitud_o_cita(appointment) -> str:
    """El correo lleva al detalle de la SOLICITUD (ahí el admin ve todo lo
    que contó el cliente); una cita creada a mano, a su ficha."""
    if appointment.proyecto_inquiry_id:
        return url_externa(reverse('admin_panel:solicitud_detalle', args=[appointment.proyecto_inquiry_id]))
    return url_externa(reverse('admin_panel:cita_editar', args=[appointment.pk]))


def mensaje_cita_nueva(appointment, **_parametros) -> correo.Mensaje:
    """Al equipo de p8, apenas se crea la cita 'propuesta' (hoy solo ocurre
    automáticamente al completar Fase 3 del chatbot — ver
    apps/chatbot/views.py). Avisa que hay una solicitud por revisar; si el
    cliente eligió una franja de lunes en el chatbot, la incluye para que
    el equipo la confirme (o asigne otra) desde el panel."""
    link_panel = _link_solicitud_o_cita(appointment)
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
    return correo.Mensaje(para=correo.destino_equipo(), asunto=asunto, texto=cuerpo,
                          boton=('Ver la solicitud en el panel', link_panel))


def enviar_notificacion_cita_nueva(appointment, link_panel: str | None = None, base: str = '') -> correo.Envio:
    """Best-effort: nunca lanza (la solicitud del cliente ya quedó creada).
    `link_panel` se ignora: el enlace sale de URL_PUBLICA (o de `base`, el
    host de la petición, si no la hay)."""
    return correo.enviar_tras_commit('cita_nueva', appointment, base=base)


def mensaje_cita_confirmada(appointment, **_parametros) -> correo.Mensaje:
    """Al confirmar (AppointmentConfirmView): aviso interno al equipo con la
    fecha/hora ya en firme. Al cliente NO se le escribe aquí: el admin elige
    si avisarle por WhatsApp o por correo desde la ficha de la cita (ver
    apps/agenda/avisos.py)."""
    # localtime: `fecha_hora` llega de la BD en UTC (USE_TZ=True); sin
    # convertir, el correo mostraba la hora 5 horas corrida.
    link_panel = url_externa(reverse('admin_panel:cita_editar', args=[appointment.pk]))
    cuando = (f"{timezone.localtime(appointment.fecha_hora):%d/%m/%Y a las %H:%M}"
              if appointment.fecha_hora else "(sin horario)")
    asunto_admin = f"Cita confirmada — {appointment.cliente_nombre or 'sin nombre'} ({cuando})"
    cuerpo_admin = (
        f"Se confirmó la cita con {appointment.cliente_nombre or '(sin nombre)'}.\n\n"
        f"Fecha y hora: {cuando}\n"
        f"Ubicación: {appointment.ubicacion or '(sin especificar)'}\n"
        f"Teléfono: {appointment.cliente_telefono or '(sin teléfono)'}\n"
        f"Servicio: {_resumen_solicitud(appointment)}\n\n"
        f"Detalle en el panel:\n{link_panel}\n"
    )
    return correo.Mensaje(para=correo.destino_equipo(), asunto=asunto_admin, texto=cuerpo_admin,
                          boton=('Ver la cita en el panel', link_panel))


def enviar_notificaciones_cita_confirmada(appointment, link_panel: str | None = None, usuario=None,
                                          base: str = '') -> correo.Envio:
    """Nunca lanza; la vista mira Envio.resultado para avisar si falló."""
    return correo.enviar_tras_commit('cita_confirmada', appointment, usuario=usuario, base=base)
