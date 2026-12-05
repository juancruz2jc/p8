# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/admin_panel/management/commands/asignar_rol.py
# -----------------------------------------------------------------------------
# python manage.py asignar_rol <usuario> <rol>
# Deja al usuario en UN solo rol del panel (le quita los otros dos). No toca
# otros grupos que tenga ni su contraseña. Roles: apps/admin_panel/roles.py.
# =============================================================================
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.admin_panel.roles import ROLES_PANEL, ROLES_POR_CLAVE


def _rol_valido(texto: str) -> str | None:
    """Acepta la clave corta (asesor) o el nombre del grupo (Asesor), sin
    importar mayúsculas."""
    texto = (texto or '').strip().lower()
    if texto in ROLES_POR_CLAVE:
        return ROLES_POR_CLAVE[texto]
    return next((grupo for grupo in ROLES_PANEL if grupo.lower() == texto), None)


class Command(BaseCommand):
    help = 'Asigna a un usuario un solo rol del panel: ' + ', '.join(ROLES_POR_CLAVE) + '.'

    def add_arguments(self, parser):
        parser.add_argument('usuario', help='Nombre de usuario.')
        parser.add_argument('rol', help='Rol del panel: ' + ', '.join(ROLES_POR_CLAVE) + '.')

    def handle(self, *args, usuario: str, rol: str, **options):
        grupo_nombre = _rol_valido(rol)
        if grupo_nombre is None:
            validos = ', '.join(f'{clave} ({grupo})' for clave, grupo in ROLES_POR_CLAVE.items())
            raise CommandError(f'Rol "{rol}" no válido. Roles válidos: {validos}.')
        User = get_user_model()
        try:
            user = User.objects.get(**{User.USERNAME_FIELD: usuario})
        except User.DoesNotExist:
            raise CommandError(f'No existe el usuario "{usuario}".')
        try:
            grupo = Group.objects.get(name=grupo_nombre)
        except Group.DoesNotExist:
            raise CommandError(f'No existe el grupo "{grupo_nombre}". Corre python manage.py migrate.')

        with transaction.atomic():
            user.groups.remove(*Group.objects.filter(name__in=ROLES_PANEL).exclude(pk=grupo.pk))
            user.groups.add(grupo)
        self.stdout.write(self.style.SUCCESS(f'{usuario} quedó con el rol "{grupo_nombre}".'))
