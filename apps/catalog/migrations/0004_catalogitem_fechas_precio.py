import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0003_catalogitem_palabras_clave'),
    ]

    operations = [
        # Los ítems que ya existían toman como creación la fecha de esta
        # migración: no hay un dato anterior del que sacarla.
        migrations.AddField(
            model_name='catalogitem',
            name='fecha_creacion',
            field=models.DateTimeField(auto_now_add=True, default=django.utils.timezone.now, verbose_name='Fecha de creación'),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name='catalogitem',
            name='fecha_actualizacion_precio',
            field=models.DateTimeField(blank=True, editable=False, null=True, verbose_name='Última actualización de precio'),
        ),
    ]
