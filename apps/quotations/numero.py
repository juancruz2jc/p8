# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/quotations/numero.py
# -----------------------------------------------------------------------------
# Numeración COT-AAAA-NNNN atómica por año. No la cambies sin migración.
# N53: con PostgreSQL la fila del año se bloquea con select_for_update();
# sin ese bloqueo dos hilos leerían el mismo número (READ COMMITTED).
# Probar: python manage.py test apps.quotations (NumeroConcurrenteTests).
# =============================================================================
"""
Asignación atómica de numero_cotizacion (COT-YYYY-NNNN).

Patrón: una fila de SequenceCounter por año, leída y actualizada dentro de
transaction.atomic().
- PostgreSQL: select_for_update() bloquea la fila del año hasta el fin de la
  transacción; el segundo hilo espera y lee el número ya sumado.
- SQLite: la transacción empieza con BEGIN IMMEDIATE (ver
  config/settings/motor_bd.py), que toma el bloqueo de escritura de toda la
  base; select_for_update() no hace nada ahí y no estorba.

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
                # La fila puede no existir aún (primer número del año): se crea
                # y luego se relee bloqueada.
                SequenceCounter.objects.get_or_create(anio=anio)
                counter = SequenceCounter.objects.select_for_update().get(anio=anio)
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
