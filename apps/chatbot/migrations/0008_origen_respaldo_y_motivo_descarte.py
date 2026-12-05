"""Origen "respaldo" (respondió el modelo de respaldo de la nube) y motivo
por el que se descartó la frase del modelo. Los mensajes anteriores quedan
con el motivo vacío."""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('chatbot', '0007_frustracion_de_la_sesion'),
    ]

    operations = [
        migrations.AlterField(
            model_name='chatmessage',
            name='origen',
            field=models.CharField(blank=True, choices=[('reglas', 'Motor de reglas'), ('validador', 'Validador de datos'), ('llm_local', 'Modelo local'), ('llm_nube', 'Modelo en la nube'), ('respaldo', 'Modelo de respaldo')], max_length=10, null=True),
        ),
        migrations.AddField(
            model_name='chatmessage',
            name='motivo_descarte',
            field=models.CharField(blank=True, default='', max_length=40),
        ),
    ]
