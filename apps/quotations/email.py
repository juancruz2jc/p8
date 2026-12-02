# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/quotations/email.py
# -----------------------------------------------------------------------------
# Correo al cliente con la cotización adjunta. Texto del correo: aquí.
# =============================================================================
from django.core.mail import EmailMessage


def enviar_correo_cotizacion(quotation) -> None:
    """Envía el PDF de la cotización al cliente por correo (backend SMTP en
    producción, consola en desarrollo — ver config/settings/production.py).
    `fail_silently=False` a propósito: la vista que llama a esto necesita
    que la excepción suba para poder guardar `ultimo_error_envio` y dejar
    la cotización en `aprobada` en vez de `enviada` (Fase 2d, Paso 4)."""
    apu = quotation.apu
    asunto = f"Cotización {quotation.numero_cotizacion} — p8 Construcción & Remodelación"
    cuerpo = (
        f"Hola {apu.cliente_nombre},\n\n"
        f"Adjuntamos la cotización {quotation.numero_cotizacion} correspondiente al proyecto "
        f"\"{apu.nombre_proyecto}\".\n\n"
        f"Cualquier duda que tengas, quedamos atentos para resolverla.\n\n"
        f"Saludos cordiales,\n"
        f"Equipo p8 Construcción & Remodelación\n"
        f"Popayán, Cauca, Colombia"
    )

    email = EmailMessage(asunto, cuerpo, to=[quotation.cliente_email])
    quotation.pdf_file.open('rb')
    try:
        email.attach(f"{quotation.numero_cotizacion}.pdf", quotation.pdf_file.read(), 'application/pdf')
    finally:
        quotation.pdf_file.close()

    email.send(fail_silently=False)
