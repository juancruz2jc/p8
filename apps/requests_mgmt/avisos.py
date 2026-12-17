# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/requests_mgmt/avisos.py
# -----------------------------------------------------------------------------
# Textos y envío del aviso de DESCARTE al cliente (correo o WhatsApp).
# N56: piloto o demo: sin correo (EnvioBloqueado) ni enlace de WhatsApp.
# N57B: el correo se arma en mensaje_correo_descarte y lo envía
# apps/core/correo.py. enviar_descarte_correo lanza si no salió.
# =============================================================================
"""Aviso al cliente cuando el equipo descarta su solicitud, por WhatsApp o
por correo.

Mismo criterio que apps/agenda/avisos.py: el admin decide si avisar y por
dónde (al guardar el descarte, ver SolicitudGestionForm), el sistema no le
escribe solo al cliente, y un mismo texto sirve para los dos canales.
"""
from urllib.parse import quote

from apps.core import correo
from apps.core.origen import es_simulado
from apps.quotations.telefono import formatear_telefono_whatsapp

AVISO_WHATSAPP = 'whatsapp'
AVISO_CORREO = 'correo'



def mensaje_descarte(solicitud) -> str:
    nombre = (solicitud.cliente_nombre or '').split(' ')[0]
    saludo = f'Hola {nombre}, te escribimos de p8 Construcción & Remodelación' if nombre else \
        'Hola, te escribimos de p8 Construcción & Remodelación'
    motivo = (solicitud.motivo_descarte or '').strip().rstrip('.')
    return (
        f'{saludo} por la solicitud que dejaste en nuestro sitio web. '
        f'Lamentamos informarte que esta vez no podremos atenderla: {motivo}. '
        'Gracias por pensar en nosotros; si más adelante tienes otro proyecto, con gusto lo revisamos.'
    )


def url_whatsapp_descarte(solicitud) -> str | None:
    """Enlace wa.me con el mensaje ya escrito; None si no hay un celular válido."""
    if es_simulado(solicitud):  # N56: piloto/demo no arma WhatsApp
        return None
    telefono = formatear_telefono_whatsapp(solicitud.cliente_telefono)
    if not telefono:
        return None
    return f'https://wa.me/{telefono}?text={quote(mensaje_descarte(solicitud))}'


def mensaje_correo_descarte(solicitud, **_parametros) -> correo.Mensaje:
    return correo.Mensaje(
        para=solicitud.cliente_email,
        asunto='Sobre tu solicitud — p8 Construcción & Remodelación',
        texto=f'{mensaje_descarte(solicitud)}\n\nSaludos cordiales,\n{correo.FIRMA}',
    )


def enviar_descarte_correo(solicitud, usuario=None) -> None:
    """Lanza EnvioBloqueado (piloto o demo) o CorreoNoEnviado con el motivo
    si el correo no salió; la vista lo muestra. Queda en auditoría."""
    envio = correo.enviar_tras_commit('descarte', solicitud, usuario=usuario)
    correo.exigir(envio.resultado)
