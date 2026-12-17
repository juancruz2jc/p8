# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/quotations/email.py
# -----------------------------------------------------------------------------
# Correo al cliente con la cotización adjunta. Texto del correo: aquí.
# N56: piloto o demo: no se envía (EnvioBloqueado; la vista guarda el error).
# N57B: se arma en mensaje_cotizacion (PDF adjunto + enlace público de
# descarga con URL_PUBLICA) y lo envía apps/core/correo.py (guardas,
# auditoría, texto + HTML). enviar_correo_cotizacion lanza si no salió.
# =============================================================================
from django.urls import reverse

from apps.core import correo
from apps.core.url_publica import url_externa


def enlace_publico(quotation) -> str:
    return url_externa(reverse('quotation_public_download', args=[quotation.public_token]))


def mensaje_cotizacion(quotation, **_parametros) -> correo.Mensaje:
    apu = quotation.apu
    enlace = enlace_publico(quotation)
    asunto = f"Cotización {quotation.numero_cotizacion} — p8 Construcción & Remodelación"
    cuerpo = (
        f"Hola {apu.cliente_nombre},\n\n"
        f"Adjuntamos la cotización {quotation.numero_cotizacion} correspondiente al proyecto "
        f"\"{apu.nombre_proyecto}\".\n\n"
        f"También puedes descargarla aquí:\n{enlace}\n\n"
        f"Cualquier duda que tengas, quedamos atentos para resolverla.\n\n"
        f"Saludos cordiales,\n{correo.FIRMA}"
    )
    quotation.pdf_file.open('rb')
    try:
        contenido = quotation.pdf_file.read()
    finally:
        quotation.pdf_file.close()
    return correo.Mensaje(
        para=quotation.cliente_email, asunto=asunto, texto=cuerpo,
        adjuntos=[(f"{quotation.numero_cotizacion}.pdf", contenido, 'application/pdf')],
        boton=('Descargar la cotización', enlace),
    )


def enviar_correo_cotizacion(quotation, usuario=None, base: str = '') -> None:
    """Envía el PDF de la cotización al cliente. Lanza si no salió
    (EnvioBloqueado en piloto o demo; CorreoNoEnviado con el motivo si
    falló el servidor o falta la autorización): la vista que llama necesita
    la excepción para guardar `ultimo_error_envio` y dejar la cotización en
    `aprobada` en vez de `enviada` (Fase 2d, Paso 4). Queda en auditoría."""
    envio = correo.enviar_tras_commit('cotizacion', quotation, usuario=usuario, base=base)
    correo.exigir(envio.resultado)
