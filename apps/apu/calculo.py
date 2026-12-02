# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/apu/calculo.py
# -----------------------------------------------------------------------------
# Cálculo de TOTALES del APU (subtotales, recargos, total). Función pura:
# si cambias la fórmula actualiza apps/apu/tests.py y el PDF de cotización.
# =============================================================================
"""
Lógica de cálculo de un APU — función pura, sin acceso a request/HTTP, para
poder testearla directo (ver apps/apu/tests.py) sin pasar por una vista.
No vive en views.py a propósito: Cotizaciones (Fase 2d) va a necesitar el
mismo cálculo para mostrar/imprimir el total, y no debería tener que
simular una petición HTTP para reusarlo.
"""
from decimal import Decimal

from apps.catalog.models import CatalogItem, CostParameter

CERO = Decimal('0.00')


def _subtotal_por_tipo(apu, tipo: str) -> Decimal:
    total = CERO
    for item in apu.items.all():
        if item.tipo_snapshot == tipo:
            total += item.cantidad * item.precio_unitario_snapshot
    return total


def _aplicar_recargos(subtotal: Decimal, apu, aplica_a: str) -> tuple[Decimal, list]:
    """Devuelve (monto total de recargos, detalle de cada uno aplicado)."""
    recargos = []
    total_recargos = CERO
    for parametro in apu.parametros.all():
        if parametro.aplica_a_snapshot != aplica_a:
            continue
        if parametro.tipo_snapshot == CostParameter.TipoParametro.PORCENTAJE:
            monto = subtotal * (parametro.valor_snapshot / Decimal('100'))
        else:
            monto = parametro.valor_snapshot
        total_recargos += monto
        recargos.append({
            'nombre': parametro.nombre_snapshot,
            'tipo': parametro.tipo_snapshot,
            'valor': parametro.valor_snapshot,
            'monto': monto,
        })
    return total_recargos, recargos


def calcular_totales(apu) -> dict:
    """
    Recibe una instancia de APU y devuelve un dict con los 3 subtotales, sus
    recargos, y el total final (Anexo 1, Fase 2c, Paso 4):

    1-3. subtotal_materiales / subtotal_mano_obra / subtotal_servicios =
         suma(cantidad × precio_unitario_snapshot) por tipo_snapshot.
    4. Cada subtotal se recarga con los APUCostParameter cuyo
       aplica_a_snapshot coincida (porcentaje: % del subtotal; valor_fijo:
       se suma directo).
    5. base_total_general = suma de los 3 subtotales YA con sus recargos.
    6. Los APUCostParameter con aplica_a_snapshot=total_general se aplican
       sobre base_total_general (mismo criterio porcentaje/valor_fijo).
    7. total_final = base_total_general + recargos de total_general.
    """
    subtotal_materiales = _subtotal_por_tipo(apu, CatalogItem.TipoItem.MATERIAL)
    subtotal_mano_obra = _subtotal_por_tipo(apu, CatalogItem.TipoItem.MANO_DE_OBRA)
    subtotal_servicios = _subtotal_por_tipo(apu, CatalogItem.TipoItem.SERVICIO)

    recargo_materiales, detalle_materiales = _aplicar_recargos(
        subtotal_materiales, apu, CostParameter.AplicaA.SUBTOTAL_MATERIALES)
    recargo_mano_obra, detalle_mano_obra = _aplicar_recargos(
        subtotal_mano_obra, apu, CostParameter.AplicaA.SUBTOTAL_MANO_OBRA)
    recargo_servicios, detalle_servicios = _aplicar_recargos(
        subtotal_servicios, apu, CostParameter.AplicaA.SUBTOTAL_SERVICIOS)

    materiales_con_recargo = subtotal_materiales + recargo_materiales
    mano_obra_con_recargo = subtotal_mano_obra + recargo_mano_obra
    servicios_con_recargo = subtotal_servicios + recargo_servicios

    base_total_general = materiales_con_recargo + mano_obra_con_recargo + servicios_con_recargo

    recargo_total_general, detalle_total_general = _aplicar_recargos(
        base_total_general, apu, CostParameter.AplicaA.TOTAL_GENERAL)

    total_final = base_total_general + recargo_total_general

    return {
        'materiales': {
            'subtotal': subtotal_materiales,
            'recargos': detalle_materiales,
            'total_recargos': recargo_materiales,
            'con_recargo': materiales_con_recargo,
        },
        'mano_obra': {
            'subtotal': subtotal_mano_obra,
            'recargos': detalle_mano_obra,
            'total_recargos': recargo_mano_obra,
            'con_recargo': mano_obra_con_recargo,
        },
        'servicios': {
            'subtotal': subtotal_servicios,
            'recargos': detalle_servicios,
            'total_recargos': recargo_servicios,
            'con_recargo': servicios_con_recargo,
        },
        'base_total_general': base_total_general,
        'recargos_total_general': detalle_total_general,
        'total_recargos_total_general': recargo_total_general,
        'total_final': total_final,
    }
