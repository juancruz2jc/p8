# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/management/commands/respaldar_bd.py
# -----------------------------------------------------------------------------
# Comando: python manage.py respaldar_bd [--incluir-media]. Carpeta en
# DJANGO_RESPALDOS_DIR (.env). N53: con DB_MOTOR=postgres hace pg_dump -Fc
# (db-<base>-AAAAMMDD-HHMMSS.dump); con sqlite, como siempre.
# =============================================================================
"""
`python manage.py respaldar_bd [--incluir-media] [--destino RUTA] [--conservar N]`

Respaldo consistente de la base SQLite, aunque el sistema esté en uso:

- `db-AAAAMMDD-HHMMSS.sqlite3` en settings.RESPALDOS_DIR.
- Con `--incluir-media`, además `media-AAAAMMDD-HHMMSS.zip` (PDF de cotizaciones
  e imágenes subidas).
- Conserva los últimos N de cada tipo. Si el respaldo falla, no borra ninguno.

El índice de ChromaDB no se respalda: se regenera con chatbot_p8/scripts/indexar.py.
"""
import os
import shutil
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.utils import timezone

from apps.core.respaldo import RespaldoInvalido, respaldar_postgres, respaldar_sqlite


class Command(BaseCommand):
    help = 'Respalda la base SQLite (y opcionalmente media/) y conserva solo los últimos N respaldos.'

    def add_arguments(self, parser):
        parser.add_argument('--destino', help='Carpeta de respaldos (por defecto, DJANGO_RESPALDOS_DIR).')
        parser.add_argument('--conservar', type=int, help='Cuántos respaldos conservar (por defecto, 14).')
        parser.add_argument('--incluir-media', action='store_true', help='También comprime la carpeta media/.')

    def handle(self, *args, **options):
        destino = Path(options['destino'] or settings.RESPALDOS_DIR)
        conservar = options['conservar'] if options['conservar'] is not None else settings.RESPALDOS_CONSERVAR
        if conservar < 1:
            raise CommandError('--conservar debe ser al menos 1.')

        fecha = f'{timezone.localtime():%Y%m%d-%H%M%S}'
        try:
            if connection.vendor == 'postgresql':
                base = connection.settings_dict['NAME']
                archivo = respaldar_postgres(connection.settings_dict, destino / f'db-{base}-{fecha}.dump',
                                             getattr(settings, 'PG_BIN', None))
                patron = f'db-{base}-*.dump'
            else:
                archivo = respaldar_sqlite(connection.settings_dict['NAME'], destino / f'db-{fecha}.sqlite3')
                patron = 'db-*.sqlite3'
        except RespaldoInvalido as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f'Base de datos: {archivo}')
        self._rotar(destino, patron, conservar)

        if options['incluir_media']:
            self.stdout.write(f'Archivos: {self._comprimir_media(destino, fecha)}')
            self._rotar(destino, 'media-*.zip', conservar)

        self.stdout.write(self.style.SUCCESS('Respaldo terminado.'))

    def _comprimir_media(self, destino: Path, fecha: str) -> Path:
        final = destino / f'media-{fecha}.zip'
        with tempfile.TemporaryDirectory(dir=destino) as carpeta:
            comprimido = shutil.make_archive(str(Path(carpeta) / 'media'), 'zip', settings.MEDIA_ROOT)
            os.replace(comprimido, final)
        return final

    def _rotar(self, destino: Path, patron: str, conservar: int) -> None:
        # El nombre lleva la fecha, así que el orden alfabético es el cronológico.
        for antiguo in sorted(destino.glob(patron), reverse=True)[conservar:]:
            antiguo.unlink()
            self.stdout.write(f'Eliminado por rotación: {antiguo.name}')
