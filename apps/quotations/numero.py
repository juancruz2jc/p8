# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/quotations/numero.py
# -----------------------------------------------------------------------------
# Numeración COT-AAAA-NNNN atómica por año. No la cambies sin migración.
# =============================================================================
"""
Asignación atómica de numero_cotizacion (COT-YYYY-NNNN).

Patrón: una fila de SequenceCounter por año, leída y actualizada dentro de
transaction.atomic(). En SQLite la transacción empieza con BEGIN IMMEDIATE
(ver DATABASES en config/settings/base.py), que toma el bloqueo de escritura
de toda la base: dos creaciones concurrentes se serializan. Por eso no se usa
select_for_update(), que SQLite ignora.

Reintenta ante dos casos:
- IntegrityError: dos transacciones crean a la vez la fila del año.
- OperationalError por base bloqueada: se agotó el timeout esperando a otro
  escritor. La espera va fuera de la transacción, para no retener el bloqueo.
"""
import time

from django.db import IntegrityError, OperationalError, transaction
from django.utils import timezone

from apps.quotations.models import SequenceCounter

MAX_INTENTOS = 5
ESPERA_REINTENTO_SEGUNDOS = 0.2


def _base_bloqueada(exc: OperationalError) -> bool:
    mensaje = str(exc).lower()
    return 'locked' in mensaje or 'busy' in mensaje


def siguiente_numero_cotizacion() -> str:
    anio = timezone.localdate().year

    for intento in range(1, MAX_INTENTOS + 1):
        try:
            with transaction.atomic():
                counter, _creado = SequenceCounter.objects.get_or_create(anio=anio)
                counter.ultimo_numero += 1
                counter.save(update_fields=['ultimo_numero'])
                numero = counter.ultimo_numero
            return f"COT-{anio}-{numero:04d}"
        except IntegrityError:
            continue
        except OperationalError as exc:
            if not _base_bloqueada(exc):
                raise
            time.sleep(ESPERA_REINTENTO_SEGUNDOS * intento)

    raise RuntimeError(
        f'No se pudo asignar un número de cotización para {anio} tras {MAX_INTENTOS} intentos.'
    )
