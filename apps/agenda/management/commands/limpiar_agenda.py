# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/agenda/management/commands/limpiar_agenda.py
# -----------------------------------------------------------------------------
# Comando que BORRA citas (para pruebas). No usarlo con datos reales.
# =============================================================================
"""
`python manage.py limpiar_agenda` — borra TODAS las citas (Appointment) para
dejar la agenda limpia antes de una ronda de pruebas.

- Pide confirmación salvo que se pase `--si`.
- Con SQLite, copia antes `db.sqlite3` a `db.backup-<fecha>.sqlite3` (mismo
  directorio, ignorado por git vía `*.sqlite3`) — se puede deshacer
  restaurando esa copia. N53: con PostgreSQL, antes un pg_dump -Fc en
  settings.RESPALDOS_DIR (antes-limpiar-agenda-<base>-<fecha>.dump).
- No toca las solicitudes del chatbot (ProjectInquiry): quedan intactas y,
  desde el panel (Solicitudes → "Agendar visita"), se les puede volver a
  crear su cita cuando haga falta. `--con-solicitudes` las borra también,
  junto con las sesiones de chat, para un reinicio completo de datos de
  prueba (APU/Cotizaciones vinculados se conservan: su FK es SET_NULL).
- Con los settings de producción se niega a correr salvo con
  `--confirmo-produccion`.
"""
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from apps.agenda.models import Appointment
from apps.core.respaldo import respaldar_postgres, respaldar_sqlite


class Command(BaseCommand):
    help = 'Borra todas las citas de la agenda (con respaldo previo de la base SQLite).'

    def add_arguments(self, parser):
        parser.add_argument('--si', action='store_true', help='No pedir confirmación.')
        parser.add_argument(
            '--con-solicitudes', action='store_true',
            help='También borra las solicitudes del chatbot y las sesiones de chat.',
        )
        parser.add_argument(
            '--confirmo-produccion', action='store_true',
            help='Permite correrlo con los settings de producción, sobre datos reales.',
        )

    def handle(self, *args, **options):
        if settings.ES_PRODUCCION and not options['confirmo_produccion']:
            raise CommandError(
                'Este comando borra datos reales. En producción solo corre con --confirmo-produccion.'
            )

        from apps.chatbot.models import ChatSession
        from apps.portal.models import ProjectInquiry

        n_citas = Appointment.objects.count()
        n_solicitudes = ProjectInquiry.objects.count() if options['con_solicitudes'] else 0
        n_sesiones = ChatSession.objects.count() if options['con_solicitudes'] else 0

        resumen = f'{n_citas} cita(s)'
        if options['con_solicitudes']:
            resumen += f', {n_solicitudes} solicitud(es) y {n_sesiones} sesión(es) de chat'

        if not options['si']:
            respuesta = input(f'Se van a borrar {resumen}. ¿Continuar? [s/N] ').strip().lower()
            if respuesta not in ('s', 'si', 'sí', 'y', 'yes'):
                self.stdout.write('Cancelado, no se borró nada.')
                return

        respaldo = self._respaldar_sqlite()
        if respaldo:
            self.stdout.write(f'Respaldo: {respaldo}')

        with transaction.atomic():
            Appointment.objects.all().delete()
            if options['con_solicitudes']:
                ProjectInquiry.objects.all().delete()
                ChatSession.objects.all().delete()

        self.stdout.write(self.style.SUCCESS(f'Listo: se borraron {resumen}.'))

    def _respaldar_sqlite(self) -> Path:
        # (El nombre se conserva: las pruebas lo simulan.) N53: con PostgreSQL, pg_dump.
        if connection.vendor == 'postgresql':
            base = connection.settings_dict['NAME']
            destino = Path(settings.RESPALDOS_DIR) / f'antes-limpiar-agenda-{base}-{timezone.localtime():%Y%m%d-%H%M%S}.dump'
            return respaldar_postgres(connection.settings_dict, destino, getattr(settings, 'PG_BIN', None))
        # No se copia el archivo: con WAL, parte de los datos está en -wal.
        origen = Path(connection.settings_dict['NAME'])
        destino = origen.with_name(f'db.backup-{timezone.localtime():%Y%m%d-%H%M%S}.sqlite3')
        return respaldar_sqlite(origen, destino)
