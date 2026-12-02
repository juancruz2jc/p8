# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/quotations/pdf.py
# -----------------------------------------------------------------------------
# Genera el PDF con WeasyPrint desde templates/quotations/pdf_cotizacion.html.
# En Windows necesita GTK3. Cambiar el diseño: edita esa plantilla.
# =============================================================================
"""
Generación del PDF de una cotización con WeasyPrint.

Aislado en su propia función (no inline en la vista) a propósito: así se
puede reemplazar/mockear en tests sin depender de que WeasyPrint funcione
en el entorno donde corren — en Windows sin el runtime GTK3 instalado,
falla con OSError al importar `weasyprint` (ver diagnóstico de la Fase 2d).
"""
import base64
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.template.loader import render_to_string
from django.utils import timezone


def _logo_data_uri() -> str:
    """Logo embebido en base64 en vez de referenciado por ruta/URL — evita
    cualquier problema de resolución de rutas relativas/estáticas dentro de
    WeasyPrint, que no pasa por el servidor de Django."""
    logo_path = Path(settings.BASE_DIR) / 'static' / 'images' / 'logo' / 'logo-p8-cropped.png'
    data = logo_path.read_bytes()
    return f"data:image/png;base64,{base64.b64encode(data).decode('ascii')}"


def generar_pdf_cotizacion(quotation, totales) -> bytes:
    apu = quotation.apu
    html_string = render_to_string('quotations/pdf_cotizacion.html', {
        'quotation': quotation,
        'apu': apu,
        'totales': totales,
        'items': apu.items.select_related('catalog_item').all(),
        'parametros_aplicados': apu.parametros.all(),
        'logo_data_uri': _logo_data_uri(),
        # La fecha de emisión es la de generación del PDF, no
        # `quotation.fecha_creacion`: en una cotización nueva el PDF se
        # genera antes del primer save(), así que ese campo aún es None.
        'fecha_emision': timezone.localtime(),
    })

    # Import diferido a propósito: `weasyprint` intenta cargar sus
    # librerías nativas (Pango/Cairo/GObject) apenas se importa el paquete.
    # Si el runtime GTK3 no está instalado (ver diagnóstico de esta fase —
    # confirmado que hoy no lo está en este Windows), un `import weasyprint`
    # a nivel de módulo tumbaría el arranque de TODO el proyecto (Django
    # importa views.py al cargar las URLs) aunque la petición no tenga nada
    # que ver con generar un PDF. Con el import acá adentro, solo falla
    # cuando de verdad se intenta generar un PDF.
    from weasyprint import HTML

    buffer = BytesIO()
    HTML(string=html_string).write_pdf(buffer)
    return buffer.getvalue()
