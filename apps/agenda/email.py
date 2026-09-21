from django.conf import settings
from django.core.mail import EmailMessage

# Mismo patrón que apps/quotations/email.py: función plana con EmailMessage
# + .send(fail_silently=False) — no se reinventa una capa de envío nueva.
# WhatsApp queda fuera de alcance de este paso (decisión explícita).


def _resumen_solicitud(appointment) -> str:
    inquiry = appointment.proyecto_inquiry
    if not inquiry:
        return "(cita creada manualmente, sin solicitud de origen)"
    return inquiry.descripcion or inquiry.get_tipo_proyecto_display()


def enviar_notificacion_cita_nueva(appointment, link_panel: str) -> None:
    """Al equipo de p8, apenas se crea la cita 'propuesta' (hoy solo ocurre
    automáticamente al completar Fase 3 del chatbot — ver
    apps/chatbot/views.py). Avisa que hay una solicitud por revisar y
    agendar; no lleva fecha porque en ese punto todavía no se asignó."""
    asunto = f"Nueva solicitud de cotización — {appointment.cliente_nombre or 'sin nombre'}"
    cuerpo = (
        "Llegó una nueva solicitud desde el chatbot del sitio web.\n\n"
        f"Cliente: {appointment.cliente_nombre or '(sin nombre)'}\n"
        f"Teléfono: {appointment.cliente_telefono or '(sin teléfono)'}\n"
        f"Servicio: {_resumen_solicitud(appointment)}\n\n"
        "Revísala y asigna fecha/hora de la visita técnica desde el panel:\n"
        f"{link_panel}\n"
    )
    EmailMessage(asunto, cuerpo, to=[settings.NOTIFICACIONES_ADMIN_EMAIL]).send(fail_silently=False)


def enviar_notificaciones_cita_confirmada(appointment, link_panel: str) -> None:
    """Al confirmar (AppointmentConfirmView): correo dual con la fecha/hora
    ya en firme — uno al equipo (siempre) y uno al cliente (solo si hay
    `cliente_email`, que puede faltar tanto en una cita del chatbot cuyo
    cliente no lo dejó como en una creada a mano sin ese dato)."""
    cuando = f"{appointment.fecha_hora:%d/%m/%Y a las %H:%M}"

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

    if appointment.cliente_email:
        asunto_cliente = f"Confirmamos tu visita técnica — p8 Construcción & Remodelación ({cuando})"
        cuerpo_cliente = (
            f"Hola {appointment.cliente_nombre or ''},\n\n".lstrip()
            + f"Confirmamos tu visita técnica para el {cuando}"
            + (f", en {appointment.ubicacion}." if appointment.ubicacion else ".")
            + "\n\nSi por algún motivo no puedes recibirnos ese día, respóndenos a este "
              "correo o escríbenos por WhatsApp para reprogramarla.\n\n"
              "Saludos cordiales,\n"
              "Equipo p8 Construcción & Remodelación\n"
              "Popayán, Cauca, Colombia"
        )
        EmailMessage(asunto_cliente, cuerpo_cliente, to=[appointment.cliente_email]).send(fail_silently=False)
