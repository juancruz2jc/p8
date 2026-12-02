# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/agenda/services.py
# -----------------------------------------------------------------------------
# Crea la cita a partir de una solicitud (lo usan el chatbot y el panel).
# =============================================================================
from datetime import datetime
from typing import Optional

from django.db import transaction

from apps.agenda.disponibilidad import franja_esta_disponible
from apps.agenda.models import Appointment


def crear_cita_desde_solicitud(
    inquiry, preferencia_horario: str = '', fecha_hora: Optional[datetime] = None,
) -> Appointment:
    """Cita 'propuesta' vinculada a una solicitud.

    Punto único de creación para los dos caminos que existen: el chatbot al
    completar Fase 3 (apps/chatbot/views.py) y el botón "Agendar visita" del
    detalle de la solicitud en el panel (apps/requests_mgmt/views.py) — este
    último cubre solicitudes cuya cita se canceló o se borró al limpiar la
    agenda (`manage.py limpiar_agenda`).

    `fecha_hora`: la franja de lunes que el cliente eligió en el chatbot
    (ver apps/agenda/disponibilidad.py). Se vuelve a verificar dentro de la
    misma transacción que crea la cita: si otra conversación la tomó entre
    medio, la cita se crea SIN fecha (el admin la asigna después) — el
    llamador lo detecta con `cita.fecha_hora is None`. La cita sigue en
    'propuesta' aunque tenga fecha: el admin la confirma desde el panel.

    `descripcion` puede ser la unión de varios servicios — se recorta para
    no exceder `Appointment.titulo` (CharField(200)): SQLite no hace respetar
    ese largo, pero el formulario del panel sí lo valida al editar la cita."""
    titulo = f"Visita técnica — {inquiry.descripcion or inquiry.get_tipo_proyecto_display()}"
    # "Carrera 9 # 4-35, barrio Valencia, Popayán (Ref.: casa azul)": es lo
    # que el equipo ve en la agenda y lo que recibe el cliente en el correo
    # de confirmación. La dirección geocodificada ya suele incluir el
    # municipio: no se repite.
    partes = [inquiry.direccion]
    municipio = inquiry.ubicacion_municipio
    if municipio and municipio.lower() not in (inquiry.direccion or '').lower():
        partes.append(municipio)
    ubicacion = ', '.join(p for p in partes if p)
    if not ubicacion and inquiry.tiene_punto:
        ubicacion = f'Punto en el mapa ({inquiry.coordenadas_texto})'
    if inquiry.referencia:
        ubicacion = f'{ubicacion} (Ref.: {inquiry.referencia})' if ubicacion else f'Ref.: {inquiry.referencia}'
    with transaction.atomic():
        if fecha_hora is not None and not franja_esta_disponible(fecha_hora):
            fecha_hora = None
        return Appointment.objects.create(
            proyecto_inquiry=inquiry,
            titulo=titulo[:200],
            fecha_hora=fecha_hora,
            ubicacion=ubicacion[:255] or 'Por definir',
            cliente_nombre=inquiry.cliente_nombre or '',
            cliente_telefono=inquiry.cliente_telefono or '',
            cliente_email=inquiry.cliente_email or '',
            preferencia_horario_cliente=preferencia_horario,
            notas=f"Generada desde la solicitud #{inquiry.pk} del chatbot.",
        )
