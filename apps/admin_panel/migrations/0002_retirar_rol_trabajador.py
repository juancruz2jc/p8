from django.db import migrations

WORKER_GROUP = "Trabajador"


def retirar_trabajador(apps, schema_editor):
    """Borra el grupo (y con él sus pertenencias): los usuarios que solo lo
    tenían quedan sin acceso al panel, pero no se borran — un Administrador
    Principal decide desde /admin/ si les asigna el rol o los desactiva."""
    Group = apps.get_model('auth', 'Group')
    Group.objects.filter(name=WORKER_GROUP).delete()


def restaurar_trabajador(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    Group.objects.get_or_create(name=WORKER_GROUP)


class Migration(migrations.Migration):

    dependencies = [
        ('admin_panel', '0001_create_roles'),
    ]

    operations = [
        migrations.RunPython(retirar_trabajador, restaurar_trabajador),
    ]
