"""Molestia del cliente detectada por la capa de intención: nivel más alto
de la sesión y su motivo. Las sesiones anteriores quedan en 0 / vacío."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('chatbot', '0006_resultado_de_sesiones_con_solicitud'),
    ]

    operations = [
        migrations.AddField(
            model_name='chatsession',
            name='frustracion_nivel',
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name='chatsession',
            name='frustracion_motivo',
            field=models.CharField(blank=True, default='', max_length=40),
        ),
    ]
