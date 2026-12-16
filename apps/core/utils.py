# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/utils.py
# -----------------------------------------------------------------------------
# Utilidades compartidas: formato de precios y (N53) recortes de texto.
# Recortes (PostgreSQL, a diferencia de SQLite, rechaza un texto más largo que
# su campo): NUNCA en silencio.
# - marcar_recorte(texto, largo): corta a largo-1 y agrega «…». Sin registro:
#   para claves que se recalculan en cada página (servicios del APU).
# - recortar_con_aviso(texto, largo, campo, modelo=, ref=): lo mismo y, si
#   recortó, una línea en el registro con modelo, campo, largo original,
#   límite y referencia (id de la conversación o solicitud). Nunca el texto.
# - recortar_a_max_length(modelo, datos, ref=): recortar_con_aviso en cada
#   CharField de texto libre; los campos de opciones NO se recortan (un valor
#   que no cabe es un error que debe verse).
# Probar: python manage.py test apps.core.tests
# =============================================================================
import logging

logger = logging.getLogger(__name__)

MARCA_RECORTE = '…'


def format_price(value: int) -> str:
    """Format a Colombian peso integer to readable string, e.g. 35000 → '$35.000'"""
    return f"${value:,.0f}".replace(',', '.')


def marcar_recorte(texto, largo: int) -> str:
    """El texto si cabe en `largo`; si no, cortado a largo-1 con «…» al final."""
    texto = '' if texto is None else str(texto)
    if len(texto) <= largo:
        return texto
    return texto[:max(largo - 1, 0)].rstrip() + MARCA_RECORTE


def avisar_recorte(campo: str, largo_original: int, limite: int, *, modelo: str = '', ref: str = '') -> None:
    """La línea del registro de un recorte. Sin el texto (datos personales)."""
    logger.warning('recorte modelo=%s campo=%s largo=%d limite=%d %s', modelo or '-', campo, largo_original, limite,
                   ref or '-')


def recortar_con_aviso(texto, largo: int, campo: str, *, modelo: str = '', ref: str = '') -> str:
    """marcar_recorte y, si hubo recorte, avisar_recorte."""
    texto = '' if texto is None else str(texto)
    if len(texto) <= largo:
        return texto
    avisar_recorte(campo, len(texto), largo, modelo=modelo, ref=ref)
    return marcar_recorte(texto, largo)


def recortar_a_max_length(modelo, datos: dict, ref: str = '') -> tuple:
    """Recorta con «…» (y registro) los textos de `datos` que pasan el
    max_length de su CharField en `modelo`. Los campos con opciones no se
    tocan. Devuelve (datos, nombres de los campos recortados)."""
    salida, recortados = dict(datos), []
    for campo in modelo._meta.concrete_fields:
        largo = getattr(campo, 'max_length', None)
        valor = salida.get(campo.name)
        if not largo or campo.choices or not isinstance(valor, str) or len(valor) <= largo:
            continue
        salida[campo.name] = recortar_con_aviso(valor, largo, campo.name, modelo=modelo._meta.label, ref=ref)
        recortados.append(campo.name)
    return salida, recortados
