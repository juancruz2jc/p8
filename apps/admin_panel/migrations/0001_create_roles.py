from django.db import migrations

from apps.admin_panel.roles import ALL_PANEL_GROUPS


def create_roles(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    for name in ALL_PANEL_GROUPS:
        Group.objects.get_or_create(name=name)


def delete_roles(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    Group.objects.filter(name__in=ALL_PANEL_GROUPS).delete()


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('auth', '0012_alter_user_first_name_max_length'),
    ]

    operations = [
        migrations.RunPython(create_roles, delete_roles),
    ]
