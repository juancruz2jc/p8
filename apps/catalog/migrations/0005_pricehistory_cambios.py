import datetime

import django.utils.timezone
from django.db import migrations, models
from django.utils import timezone


def completar_historial(apps, schema_editor):
    """Pasa los registros manuales anteriores al formato "anterior → nuevo"
    y deja a cada ítem con al menos su precio inicial en el historial."""
    CatalogItem = apps.get_model('catalog', 'CatalogItem')
    PriceHistory = apps.get_model('catalog', 'PriceHistory')
    zona = timezone.get_default_timezone()

    for entrada in PriceHistory.objects.all():
        entrada.fecha_cambio = datetime.datetime.combine(entrada.fecha, datetime.time(12, 0), tzinfo=zona)
        entrada.save(update_fields=['fecha_cambio'])

    for item in CatalogItem.objects.all():
        entradas = list(PriceHistory.objects.filter(catalog_item=item).order_by('fecha_cambio', 'id'))
        anterior = None
        for entrada in entradas:
            entrada.precio_anterior = anterior
            entrada.save(update_fields=['precio_anterior'])
            anterior = entrada.precio
        # `fecha` (la columna vieja, obligatoria) todavía existe en este punto.
        if not entradas:
            PriceHistory.objects.create(
                catalog_item=item, precio_anterior=None, precio=item.precio_base,
                fecha_cambio=item.fecha_creacion, fecha=item.fecha_creacion.date(),
            )
        elif anterior != item.precio_base:
            # El precio se editó después del último registro manual.
            cuando = item.fecha_actualizacion_precio or timezone.now()
            PriceHistory.objects.create(
                catalog_item=item, precio_anterior=anterior, precio=item.precio_base,
                fecha_cambio=cuando, fecha=cuando.date(),
            )


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0004_catalogitem_fechas_precio'),
    ]

    operations = [
        migrations.AddField(
            model_name='pricehistory',
            name='precio_anterior',
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True, verbose_name='Precio anterior'),
        ),
        # La fecha pasa de día a fecha y hora: se copia a un campo nuevo en
        # vez de convertir la columna (SQLite no lee una fecha sin hora
        # como datetime).
        migrations.AddField(
            model_name='pricehistory',
            name='fecha_cambio',
            field=models.DateTimeField(default=django.utils.timezone.now),
        ),
        migrations.RunPython(completar_historial, migrations.RunPython.noop),
        migrations.RemoveField(model_name='pricehistory', name='fecha'),
        migrations.RenameField(model_name='pricehistory', old_name='fecha_cambio', new_name='fecha'),
        migrations.AlterField(
            model_name='pricehistory',
            name='fecha',
            field=models.DateTimeField(default=django.utils.timezone.now, verbose_name='Fecha del cambio'),
        ),
        migrations.AlterField(
            model_name='pricehistory',
            name='precio',
            field=models.DecimalField(decimal_places=2, max_digits=12, verbose_name='Precio nuevo'),
        ),
    ]
