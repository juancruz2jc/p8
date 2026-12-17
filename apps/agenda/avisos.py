# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/agenda/avisos.py
# -----------------------------------------------------------------------------
# Textos del aviso de visita al cliente (confirmación / reprogramación).
# N56: piloto o demo: sin correo (EnvioBloqueado) ni enlace de WhatsApp.
# N57B: el correo se arma en mensaje_correo_aviso y lo envía apps/core/correo.py
# (guardas, auditoría, texto + HTML). enviar_aviso_correo lanza si no salió.
# =============================================================================
"""Avisos al cliente sobre su visita técnica, por WhatsApp o por correo.

El admin decide cuándo y por dónde avisar (botones en la ficha de la cita):
el sistema no le escribe solo al cliente. Un mismo texto sirve para los dos
canales, así WhatsApp y correo dicen exactamente lo mismo.

Tipos:
- 'confirmada':   la visita quedó confirmada en ese horario.
- 'reprogramada': el equipo movió la visita a otro horario.
"""
from urllib.parse import quote

from apps.agenda.disponibilidad import etiqueta_dia, etiqueta_rango_horas
from apps.core import correo
from apps.core.origen import es_simulado
from apps.quotations.telefono import formatear_telefono_whatsapp

TIPOS_AVISO = ('confirmada', 'reprogramada')



def _cuando(cita) -> str:
    return f'el {etiqueta_dia(cita.fecha_hora).lower()}, de {etiqueta_rango_horas(cita.fecha_hora)}'


def mensaje_aviso(cita, tipo: str) -> str:
    nombre = (cita.cliente_nombre or '').split(' ')[0]
    saludo = f'Hola {nombre}, te escribimos de p8 Construcción & Remodelación.' if nombre else \
        'Hola, te escribimos de p8 Construcción & Remodelación.'
    donde = f' en {cita.ubicacion}' if cita.ubicacion and cita.ubicacion != 'Por definir' else ''
    if tipo == 'reprogramada':
        cuerpo = (f'Tuvimos que mover tu visita técnica: ahora es {_cuando(cita)}{donde}. '
                  'Si este horario no te sirve, respóndenos y buscamos otro lunes.')
    else:
        cuerpo = (f'Confirmamos tu visita técnica para {_cuando(cita)}{donde}. '
                  'Si por algún motivo no puedes recibirnos, respóndenos y la reprogramamos.')
    return f'{saludo} {cuerpo}'


def url_whatsapp(cita, tipo: str) -> str | None:
    """Enlace wa.me con el mensaje ya escrito; None si no hay un celular
    válido o la cita no tiene horario."""
    if es_simulado(cita):  # N56: piloto/demo no arma WhatsApp
        return None
    telefono = formatear_telefono_whatsapp(cita.cliente_telefono)
    if not telefono or not cita.fecha_hora:
        return None
    return f'https://wa.me/{telefono}?text={quote(mensaje_aviso(cita, tipo))}'


def mensaje_correo_aviso(cita, aviso: str = 'confirmada', **_parametros) -> correo.Mensaje:
    asunto = ('Cambio de horario de tu visita técnica' if aviso == 'reprogramada'
              else 'Confirmamos tu visita técnica') + ' — p8 Construcción & Remodelación'
    cuerpo = f'{mensaje_aviso(cita, aviso)}\n\nSaludos cordiales,\n{correo.FIRMA}'
    return correo.Mensaje(para=cita.cliente_email, asunto=asunto, texto=cuerpo)


def enviar_aviso_correo(cita, tipo: str, usuario=None) -> None:
    """Lanza EnvioBloqueado (piloto o demo) o CorreoNoEnviado con el motivo
    si el correo no salió; la vista lo muestra. Queda en auditoría."""
    envio = correo.enviar_tras_commit('aviso_cita', cita, parametros={'aviso': tipo}, usuario=usuario)
    correo.exigir(envio.resultado)
