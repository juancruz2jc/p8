# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/management/commands/evidencia_piloto.py  (N56)
# -----------------------------------------------------------------------------
# Limpia los datos de prueba aprobados y trae al panel las conversaciones de
# las pruebas con usuarios. La lógica y su guía están en
# apps/core/evidencia_piloto.py; aquí solo los argumentos.
#
#   python manage.py evidencia_piloto --base p8_produccion_ensayo \
#       --origen-bd p8_pruebas_usuarios_2026_12 --desde 2026-12-10 --hasta 2026-12-12 \
#       --limpiar-ids ..\respaldos\n56\limpiar_ids_ensayo.json --esperado 49/1308/27/22 --simular
#
# --base debe ser la base a la que apunta Django (protección contra escribir
# en la base equivocada). La base de origen se lee con --origen-usuario
# (p8_respaldo por defecto, clave en pgpass) en solo lectura. Lo escribe el
# rol de DB_USUARIO (en producción, p8_app_prod; su clave la teclea el dueño
# en operacion\postgres\evidencia_piloto.ps1).
# =============================================================================
from datetime import date
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connections

from apps.core import evidencia_piloto as ep


def _fecha(valor: str) -> date:
    try:
        return date.fromisoformat(valor)
    except ValueError:
        raise CommandError(f'Fecha inválida: {valor} (use AAAA-MM-DD).')


class Command(BaseCommand):
    help = 'N56: limpia los ids aprobados e importa las conversaciones del piloto (--simular o --aplicar).'

    def add_arguments(self, parser):
        parser.add_argument('--base', required=True, help='Base de destino (debe ser la de Django).')
        parser.add_argument('--origen-bd', required=True)
        parser.add_argument('--origen-usuario', default='p8_respaldo')
        parser.add_argument('--desde', required=True, type=_fecha, help='Primer día (hora de Bogotá).')
        parser.add_argument('--hasta', required=True, type=_fecha, help='Último día, incluido.')
        parser.add_argument('--limpiar-ids', required=True, type=Path)
        parser.add_argument('--esperado', help='conversaciones/mensajes/solicitudes/encuestas de la ventana.')
        parser.add_argument('--respaldos', type=Path, default=settings.BASE_DIR.parent / 'respaldos' / 'n56')
        modo = parser.add_mutually_exclusive_group(required=True)
        modo.add_argument('--simular', action='store_true')
        modo.add_argument('--aplicar', action='store_true')

    def handle(self, *args, **o):
        destino = connections['default'].settings_dict
        if destino.get('NAME') != o['base']:
            raise CommandError(f'--base {o["base"]} no es la base configurada ({destino.get("NAME")}).')
        if o['origen_bd'] == o['base']:
            raise CommandError('La base de origen y la de destino son la misma.')
        if o['hasta'] < o['desde']:
            raise CommandError('--hasta es anterior a --desde.')
        esperado = None
        if o['esperado']:
            try:
                esperado = tuple(int(x) for x in o['esperado'].split('/'))
                assert len(esperado) == 4
            except (ValueError, AssertionError):
                raise CommandError('--esperado va como 49/1308/27/22.')
        try:
            p = ep.Parametros(desde=o['desde'], hasta=o['hasta'], lista=ep.leer_lista(o['limpiar_ids']),
                              aplicar=o['aplicar'], respaldos=o['respaldos'].resolve(), esperado=esperado)
            fuente = ep.FuentePostgres(o['origen_bd'], o['origen_usuario'], destino.get('HOST') or '127.0.0.1',
                                       str(destino.get('PORT') or '5432'))
        except ep.ErrorEvidencia as exc:
            raise CommandError(str(exc))
        try:
            r = ep.ejecutar(p, fuente)
        except ep.ErrorEvidencia as exc:
            raise CommandError(f'{exc} No se cambió nada en la base.')
        finally:
            fuente.cerrar()
        for linea in r.lineas:
            self.stdout.write(linea)
        self.stdout.write(self.style.SUCCESS('Simulación completa: no se escribió nada.' if o['simular']
                                             else 'Listo: limpieza e importación confirmadas.'))
