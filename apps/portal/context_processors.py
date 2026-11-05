from django.conf import settings


def site_context(request):
    # Sin ?v=<mtime> para los estáticos propios: en producción el manifiesto de
    # WhiteNoise (STORAGES en config/settings/base.py) pone un hash en el
    # nombre de cada archivo, así que la URL ya cambia con cada edición.
    return {
        'whatsapp_number': settings.WHATSAPP_NUMBER,
        'whatsapp_url': f"https://wa.me/{settings.WHATSAPP_NUMBER.replace('+', '').replace(' ', '')}",
        'company_name': 'p8 Construcción & Remodelación',
        'company_city': 'Popayán, Cauca, Colombia',
    }
