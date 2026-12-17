# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/management/commands/probar_correo.py (N57B)
# -----------------------------------------------------------------------------
# python manage.py probar_correo <destino>    envía un correo de prueba
#                                             (pasa por apps/core/correo.py:
#                                             queda en auditoría) y reporta.
# python manage.py probar_correo --solo-login conecta y hace login SMTP SIN
#                                             enviar nada (lo usa
#                                             start_produccion.ps1 al arrancar).
# Salida: una línea «OK ...» o «ERROR: <motivo claro>»; código 0 o 1.
# Nunca muestra la contraseña. En producción la contraseña de aplicación solo
# existe en la memoria del proceso que la pidió (CORREO_CLAVE_APP).
# =============================================================================
from django.conf import settings
from django.core.mail import get_connection
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.core.exceptions import ValidationError

from apps.core import correo
from apps.core.correo import motivo_claro


class Command(BaseCommand):
    help = 'Envía un correo de prueba, o con --solo-login comprueba el login SMTP sin enviar.'

    def add_arguments(self, parser):
        parser.add_argument('destino', nargs='?', help='Correo que recibe la prueba.')
        parser.add_argument('--solo-login', action='store_true', help='Solo conecta y hace login; no envía.')

    def handle(self, *args, destino=None, solo_login=False, **opciones):
        backend = settings.EMAIL_BACKEND
        if solo_login:
            return self._login(backend)
        if not destino:
            raise CommandError('Indique el correo de destino: python manage.py probar_correo <destino>')
        try:
            validate_email(destino)
        except ValidationError:
            raise CommandError('El destino no es un correo válido.')
        resultado = correo.enviar('prueba', None, para=destino)
        if resultado.enviado:
            donde = ('enviado por SMTP' if 'smtp' in backend
                     else f'escrito por el backend {backend.rsplit(".", 2)[-2]} (no sale a internet)')
            self.stdout.write(f'OK: correo de prueba {donde} a {correo.enmascarar(destino)}.')
            return
        raise CommandError(f'No se envió: {resultado.motivo}')

    def _login(self, backend: str):
        if 'smtp' not in backend:
            self.stdout.write(f'OK: sin SMTP (backend {backend.rsplit(".", 2)[-2]}): no hay login que probar.')
            return
        if not settings.EMAIL_HOST_USER:
            raise CommandError('Falta EMAIL_HOST_USER (la cuenta de Gmail) en .env.produccion.')
        if not settings.EMAIL_HOST_PASSWORD:
            raise CommandError('Falta la contraseña de aplicación (vacía).')
        conexion = get_connection(fail_silently=False)
        try:
            conexion.open()
        except Exception as exc:  # noqa: BLE001
            raise CommandError(motivo_claro(exc))
        finally:
            try:
                conexion.close()
            except Exception:  # noqa: BLE001
                pass
        self.stdout.write(f'OK: login SMTP en {settings.EMAIL_HOST}:{settings.EMAIL_PORT} como '
                          f'{settings.EMAIL_HOST_USER} (no se envió nada).')
