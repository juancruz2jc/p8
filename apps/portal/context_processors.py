from django.conf import settings


def site_context(request):
    return {
        'whatsapp_number': settings.WHATSAPP_NUMBER,
        'whatsapp_url': f"https://wa.me/{settings.WHATSAPP_NUMBER.replace('+', '').replace(' ', '')}",
        'company_name': 'p8 Construcción & Remodelación',
        'company_city': 'Popayán, Cauca, Colombia',
    }
