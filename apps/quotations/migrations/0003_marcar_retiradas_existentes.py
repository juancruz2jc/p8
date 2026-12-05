from django.db import migrations

# Texto fijo que siempre escribió "Volver a editar el APU"
# (QuotationVolverEditarView): identifica las retiradas de antes del campo.
COMENTARIO_RETIRADA = 'Se volvió a editar el APU antes de enviarla al cliente.'


def marcar_retiradas(apps, schema_editor):
    """Las cotizaciones que quedaron "rechazadas" por volver a editar el APU
    (no por el aprobador) se marcan como retiradas. Los eventos del
    Historial ya guardados no se tocan."""
    Quotation = apps.get_model('quotations', 'Quotation')
    Quotation.objects.filter(estado='rechazada', comentarios_admin=COMENTARIO_RETIRADA).update(retirada=True)


def desmarcar(apps, schema_editor):
    Quotation = apps.get_model('quotations', 'Quotation')
    Quotation.objects.filter(retirada=True).update(retirada=False)


class Migration(migrations.Migration):

    dependencies = [
        ('quotations', '0002_cotizacion_retirada'),
    ]

    operations = [
        migrations.RunPython(marcar_retiradas, desmarcar),
    ]
