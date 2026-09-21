import os

from django.conf import settings


def site_context(request):
    # Cache-busting para custom.css: sin esto, el navegador puede quedarse con
    # una copia vieja del archivo (no tiene Cache-Control ni ETag en dev, solo
    # Last-Modified, así que el cacheo heurístico del navegador puede servir
    # una versión desactualizada tras editar el CSS sin recargar forzado).
    # ?v=<mtime> cambia la URL en cada edición, forzando un fetch fresco.
    try:
        static_version = int(os.path.getmtime(settings.BASE_DIR / 'static' / 'css' / 'custom.css'))
    except OSError:
        static_version = 0

    return {
        'whatsapp_number': settings.WHATSAPP_NUMBER,
        'whatsapp_url': f"https://wa.me/{settings.WHATSAPP_NUMBER.replace('+', '').replace(' ', '')}",
        'company_name': 'p8 Construcción & Remodelación',
        'company_city': 'Popayán, Cauca, Colombia',
        'static_version': static_version,
    }
