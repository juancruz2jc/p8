from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('apu', '0004_apumedicion'),
        ('catalog', '0004_catalogitem_fechas_precio'),
    ]

    operations = [
        migrations.AddField(
            model_name='apuitem',
            name='fecha_precio_snapshot',
            field=models.DateTimeField(blank=True, null=True, verbose_name='Fecha del precio usado'),
        ),
    ]
