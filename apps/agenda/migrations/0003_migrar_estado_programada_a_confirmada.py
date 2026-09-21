from django.db import migrations


def programada_a_confirmada(apps, schema_editor):
    """Las filas viejas con estado='programada' (bajo el Estado.PROGRAMADA
    ya retirado) representaban una cita con fecha ya asignada y activa —
    el equivalente más cercano en el nuevo esquema propuesta/confirmada/
    cancelada es 'confirmada' (ver Appointment.Estado, apps/agenda/models.py)."""
    Appointment = apps.get_model('agenda', 'Appointment')
    Appointment.objects.filter(estado='programada').update(estado='confirmada')


def confirmada_a_programada(apps, schema_editor):
    Appointment = apps.get_model('agenda', 'Appointment')
    Appointment.objects.filter(estado='confirmada').update(estado='programada')


class Migration(migrations.Migration):

    dependencies = [
        ('agenda', '0002_appointment_cliente_email_and_more'),
    ]

    operations = [
        migrations.RunPython(programada_a_confirmada, confirmada_a_programada),
    ]
