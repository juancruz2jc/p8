# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/apu/sugerencias.py
# -----------------------------------------------------------------------------
# Muestra en el APU lo que el chatbot le estimó al cliente (referencia).
# N53: servicio (200) y descripción (255) se recortan con «…»; al agregar la
# línea, cada recorte queda en el registro (sin el texto).
# =============================================================================
"""
Referencia del chatbot para armar el APU.

El APU nace vacío: el dueño arma el presupuesto desde cero con sus costos
reales. Lo que el chatbot le mostró al cliente (servicio, tarifa de
referencia, cantidad estimada, equipo sugerido) se muestra aparte, como
sugerencia por servicio, y solo pasa al APU si el dueño la agrega con un
clic (apu/_sugerencias_chatbot.html). Antes esas líneas de mano de obra se
creaban solas al crear el APU, con precios que nadie había fijado.

Las tarifas del chatbot son por unidad (m², ml, unidad): la línea sugerida
usa el punto medio de esa tarifa × la cantidad (lo medido en la visita si
ya se anotó, si no lo que estimó el cliente). Los "precio_total_*" de la
solicitud ya vienen multiplicados por el área: no se usan como precio
unitario.
"""
from decimal import Decimal, ROUND_HALF_UP

from apps.apu.models import APUItem
from apps.catalog.models import CatalogItem
from apps.core.utils import avisar_recorte, marcar_recorte

SIN_PRECIO = ' (sin precio de referencia — completar)'


def _detalles(inquiry) -> list[dict]:
    """Los servicios que pidió el cliente. Las solicitudes de antes de la
    selección de varios servicios (sin `servicios_detalle`) traen un solo
    servicio en los campos sueltos de la solicitud."""
    if inquiry.servicios_detalle:
        return [d for d in inquiry.servicios_detalle if d.get('nombre')]
    if not inquiry.descripcion and not inquiry.roles_identificados:
        return []
    return [{
        'nombre': inquiry.descripcion or 'Servicio identificado por el chatbot',
        'roles': inquiry.roles_identificados or [],
        'precio_solo_mano_obra': inquiry.precio_solo_mano_obra,
        'precio_con_materiales': inquiry.precio_con_materiales,
        'area_o_longitud': inquiry.area_o_longitud,
        'unidad_cobro': '',
        'servicio': inquiry.descripcion or '',  # entero: se recorta (y registra) en sugerencias_chatbot
    }]


def _tarifa(detalle: dict) -> tuple[dict | None, bool]:
    """(rango por unidad, incluye materiales) según la preferencia que dio
    el cliente para ESE servicio; si no se le preguntó, la que exista."""
    mo, cm = detalle.get('precio_solo_mano_obra'), detalle.get('precio_con_materiales')
    preferencia = detalle.get('preferencia_precio')
    if preferencia == 'con_materiales' and cm:
        return cm, True
    if preferencia == 'solo_mano_obra' and mo:
        return mo, False
    return (mo, False) if mo else (cm, bool(cm))


def precio_medio(rango) -> Decimal | None:
    """Punto medio de `{"min": X, "max": Y}` (o None si falta alguno)."""
    if not rango or rango.get('min') is None or rango.get('max') is None:
        return None
    medio = (Decimal(str(rango['min'])) + Decimal(str(rango['max']))) / 2
    return medio.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def _unidad(detalle: dict) -> str | None:
    unidad = detalle.get('unidad_cobro') or ''
    if unidad.startswith('m²'):
        return 'm2'
    if unidad.startswith('ml'):
        return 'ml'
    return None


def sugerencias_chatbot(apu) -> list[dict]:
    """Una sugerencia por servicio de la solicitud de origen del APU (vacío
    si el APU se creó a mano)."""
    from apps.apu.views import totales_medidos  # evita el import circular

    inquiry = apu.proyecto_inquiry
    if not inquiry:
        return []
    sugerencias = []
    for indice, detalle in enumerate(_detalles(inquiry)):
        nombre = detalle['nombre']
        servicio_completo = detalle.get('servicio', nombre)
        servicio = marcar_recorte(servicio_completo, 200)
        recortes = [('servicio', len(servicio_completo), 200)] if servicio != servicio_completo else []
        rango, con_materiales = _tarifa(detalle)
        unidad = _unidad(detalle)

        medido = totales_medidos(apu, servicio).get(unidad) if unidad else None
        if medido:
            cantidad, origen = medido, 'medida'
        elif detalle.get('area_o_longitud'):
            cantidad, origen = Decimal(str(detalle['area_o_longitud'])), 'cliente'
        else:
            cantidad, origen = Decimal('1'), None
        cantidad = cantidad.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

        descripcion = nombre
        if detalle.get('roles'):
            descripcion += f" — mano de obra sugerida: {', '.join(detalle['roles'])}"
        precio = None if detalle.get('incluido_sin_costo') else precio_medio(rango)
        if precio is None and not detalle.get('incluido_sin_costo'):
            descripcion += SIN_PRECIO
        if len(descripcion) > 255:
            recortes.append(('descripcion_libre', len(descripcion), 255))
            descripcion = marcar_recorte(descripcion, 255)

        sugerencias.append({
            'indice': indice,
            'nombre': nombre,
            'servicio': servicio,
            'roles': detalle.get('roles') or [],
            'rango': rango,
            'con_materiales': con_materiales,
            'unidad': {'m2': 'm²', 'ml': 'ml'}.get(unidad, 'unidad'),
            'precio': precio,
            'cantidad': cantidad,
            'origen_cantidad': origen,
            'subtotal': (precio * cantidad).quantize(Decimal('1')) if precio is not None else None,
            'incluido_sin_costo': bool(detalle.get('incluido_sin_costo')),
            'cotizacion_tras_visita': bool(detalle.get('cotizacion_tras_visita')),
            'descripcion': descripcion,
            'recortes': recortes,
            'agregada': apu.items.filter(
                catalog_item__isnull=True, servicio=servicio, descripcion_libre=descripcion,
            ).exists(),
        })
    return sugerencias


def agregar_sugerencia(apu, indice: int) -> APUItem | None:
    """Crea la línea libre de la sugerencia `indice` (editable y borrable como
    cualquier otra). None si no existe, es sin costo o ya está agregada."""
    sugerencia = next((s for s in sugerencias_chatbot(apu) if s['indice'] == indice), None)
    if not sugerencia or sugerencia['incluido_sin_costo'] or sugerencia['agregada']:
        return None
    for campo, largo, limite in sugerencia['recortes']:
        avisar_recorte(campo, largo, limite, modelo='apu.APUItem',
                       ref=f'apu={apu.pk} solicitud={apu.proyecto_inquiry_id}')
    return APUItem.objects.create(
        apu=apu,
        descripcion_libre=sugerencia['descripcion'],
        cantidad=sugerencia['cantidad'],
        precio_unitario_snapshot=sugerencia['precio'] or Decimal('0.00'),
        tipo_snapshot=CatalogItem.TipoItem.SERVICIO if sugerencia['con_materiales']
        else CatalogItem.TipoItem.MANO_DE_OBRA,
        servicio=sugerencia['servicio'],
    )
