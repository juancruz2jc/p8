"""
Asignación atómica de numero_cotizacion (COT-YYYY-NNNN).

Patrón: una fila de SequenceCounter por año, lockeada con
select_for_update() dentro de transaction.atomic() — serializa cualquier
creación concurrente de cotizaciones en el mismo año (correcto en Postgres,
motor de producción confirmado; en SQLite de desarrollo select_for_update()
no bloquea a nivel de fila, pero tampoco rompe nada).

Reintenta unas pocas veces ante IntegrityError: la única ventana de carrera
real es la creación de la fila del contador la primera vez que se pide un
número en un año nuevo — dos transacciones pueden intentar crear la fila
`anio` a la vez, `unique=True` deja pasar una sola, la otra reintenta y en
la segunda vuelta ya encuentra la fila y la lockea normalmente.
"""
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.quotations.models import SequenceCounter

MAX_INTENTOS = 3


def siguiente_numero_cotizacion() -> str:
    anio = timezone.localdate().year

    for _ in range(MAX_INTENTOS):
        try:
            with transaction.atomic():
                counter, _creado = SequenceCounter.objects.select_for_update().get_or_create(anio=anio)
                counter.ultimo_numero += 1
                counter.save(update_fields=['ultimo_numero'])
                numero = counter.ultimo_numero
            return f"COT-{anio}-{numero:04d}"
        except IntegrityError:
            continue

    raise RuntimeError(
        f'No se pudo asignar un número de cotización para {anio} tras {MAX_INTENTOS} intentos.'
    )
