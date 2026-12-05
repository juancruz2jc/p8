# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/quotations/services.py
# -----------------------------------------------------------------------------
# Lógica de enviar/aprobar cotizaciones (usada por las vistas).
# =============================================================================
"""Orquestación de alta/regeneración de una Quotation — separado de la vista
para que el flujo "crear o regenerar" tenga un solo punto de verdad."""
from django.core.files.base import ContentFile

from apps.apu.calculo import calcular_totales
from apps.quotations.models import Quotation
from apps.quotations.numero import siguiente_numero_cotizacion
from apps.quotations.pdf import generar_pdf_cotizacion


def crear_o_regenerar_cotizacion(apu, cliente_email: str) -> Quotation:
    """
    - Si el APU no tiene Quotation todavía: crea una nueva, con número
      nuevo asignado atómicamente.
    - Si ya tiene una Quotation en estado `rechazada`: la regenera —
      mismo `numero_cotizacion`, nuevo PDF, vuelve a `pendiente_aprobacion`,
      limpia el comentario de rechazo anterior.
    (El llamador — la vista — es responsable de validar que el APU esté
    `completo` y que no exista ya una Quotation en un estado distinto de
    `rechazada`; acá no se repite esa validación para no tener dos lugares
    con la misma regla.)
    """
    existente = getattr(apu, 'quotation', None)

    if existente is not None:
        quotation = existente
        quotation.cliente_email = cliente_email
        quotation.estado = Quotation.Estado.PENDIENTE_APROBACION
        quotation.comentarios_admin = None
        quotation.retirada = False
        quotation.aprobada_por = None
        quotation.ultimo_error_envio = None
        quotation.fecha_aprobacion = None
        quotation.fecha_envio_cliente = None
    else:
        quotation = Quotation(
            apu=apu,
            cliente_email=cliente_email,
            numero_cotizacion=siguiente_numero_cotizacion(),
        )

    totales = calcular_totales(apu)
    pdf_bytes = generar_pdf_cotizacion(quotation, totales)
    quotation.pdf_file.save(f"{quotation.numero_cotizacion}.pdf", ContentFile(pdf_bytes), save=False)
    quotation.save()
    return quotation
