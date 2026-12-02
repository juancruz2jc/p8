# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/utils.py
# -----------------------------------------------------------------------------
# Utilidades compartidas (formato de precios).
# =============================================================================
def format_price(value: int) -> str:
    """Format a Colombian peso integer to readable string, e.g. 35000 → '$35.000'"""
    return f"${value:,.0f}".replace(',', '.')
