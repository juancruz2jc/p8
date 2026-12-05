from django.db import migrations

# Nombres fijos aquí (no importados de roles.py): una migración debe seguir
# haciendo lo mismo aunque después cambie el código.
NUEVOS_GRUPOS = ("Asesor", "Trabajador experto")


def crear_grupos(apps, schema_editor):
    """Roles de la v2.4 del SRS. Son grupos nuevos, distintos del
    "Trabajador" que retiró la migración 0002."""
    Group = apps.get_model('auth', 'Group')
    for nombre in NUEVOS_GRUPOS:
        Group.objects.get_or_create(name=nombre)


def borrar_grupos_vacios(apps, schema_editor):
    """Reversa: borra un grupo solo si nadie lo tiene; si tiene usuarios se
    deja, para no quitarle el acceso a nadie sin que se decida a mano."""
    Group = apps.get_model('auth', 'Group')
    Group.objects.filter(name__in=NUEVOS_GRUPOS, user__isnull=True).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('admin_panel', '0002_retirar_rol_trabajador'),
    ]

    operations = [
        migrations.RunPython(crear_grupos, borrar_grupos_vacios),
    ]
