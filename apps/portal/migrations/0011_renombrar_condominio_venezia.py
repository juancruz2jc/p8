"""Corrige el nombre "Condominio Venecia" -> "Condominio Venezia" en las
bases de datos ya cargadas con `load_projects`. Ese comando usa
get_or_create por nombre, así que con solo corregir el texto en el
comando se crearía un segundo proyecto en vez de renombrar el existente.
"""
from django.db import migrations

NOMBRE_ANTERIOR = 'Condominio Venecia'
NOMBRE_CORRECTO = 'Condominio Venezia'


def renombrar(apps, schema_editor):
    GalleryProject = apps.get_model('portal', 'GalleryProject')
    if not GalleryProject.objects.filter(name=NOMBRE_CORRECTO).exists():
        GalleryProject.objects.filter(name=NOMBRE_ANTERIOR).update(name=NOMBRE_CORRECTO)


def revertir(apps, schema_editor):
    GalleryProject = apps.get_model('portal', 'GalleryProject')
    GalleryProject.objects.filter(name=NOMBRE_CORRECTO).update(name=NOMBRE_ANTERIOR)


class Migration(migrations.Migration):

    dependencies = [
        ('portal', '0010_projectinquiry_direccion'),
    ]

    operations = [
        migrations.RunPython(renombrar, revertir),
    ]
