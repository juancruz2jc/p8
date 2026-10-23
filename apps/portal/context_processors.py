import os

from django.conf import settings


# Archivos propios que los layouts cargan con ?v={{ static_version }}.
_ARCHIVOS_VERSIONADOS = ('css/custom.css', 'js/main.js', 'js/chat.js')


def site_context(request):
    # Cache-busting para custom.css y los JS propios: sin esto, el navegador
    # puede quedarse con una copia vieja del archivo (no tiene Cache-Control
    # ni ETag en dev, solo Last-Modified, así que el cacheo heurístico del
    # navegador puede servir una versión desactualizada). Pasó con chat.js:
    # el backend ya mandaba el menú de horarios y el chat.js cacheado no lo
    # sabía dibujar. ?v=<mtime más reciente> cambia la URL en cada edición
    # de cualquiera de ellos, forzando un fetch fresco.
    static_version = 0
    for relativo in _ARCHIVOS_VERSIONADOS:
        try:
            static_version = max(static_version, int(os.path.getmtime(settings.BASE_DIR / 'static' / relativo)))
        except OSError:
            pass

    return {
        'whatsapp_number': settings.WHATSAPP_NUMBER,
        'whatsapp_url': f"https://wa.me/{settings.WHATSAPP_NUMBER.replace('+', '').replace(' ', '')}",
        'company_name': 'p8 Construcción & Remodelación',
        'company_city': 'Popayán, Cauca, Colombia',
        'static_version': static_version,
    }
