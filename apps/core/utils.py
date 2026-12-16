# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/utils.py
# -----------------------------------------------------------------------------
# Utilidades compartidas (formato de precios; N53: recortar textos a max_length,
# porque PostgreSQL, a diferencia de SQLite, rechaza un texto más largo).
# =============================================================================
def format_price(value: int) -> str:
    """Format a Colombian peso integer to readable string, e.g. 35000 → '$35.000'"""
    return f"${value:,.0f}".replace(',', '.')


def recortar_a_max_length(modelo, datos: dict) -> tuple:
    """N53: recorta los textos de datos al max_length de su CharField en
    modelo. PostgreSQL rechaza (DataError) lo que SQLite guardaba entero; así
    una solicitud del chat no se pierde por un campo largo. Devuelve
    (datos recortados, nombres de los campos recortados). Solo nombres: el
    llamador los registra sin los valores (datos personales)."""
    salida, recortados = dict(datos), []
    for campo in modelo._meta.concrete_fields:
        largo = getattr(campo, 'max_length', None)
        valor = salida.get(campo.name)
        if largo and isinstance(valor, str) and len(valor) > largo:
            salida[campo.name] = valor[:largo]
            recortados.append(campo.name)
    return salida, recortados
