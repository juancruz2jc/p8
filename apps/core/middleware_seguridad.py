# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/middleware_seguridad.py  (N52)
# -----------------------------------------------------------------------------
# Encabezados de seguridad de bajo riesgo (SEGURIDAD_ENCABEZADOS, encendido
# por defecto; SEGURIDAD_ENCABEZADOS=0 lo apaga sin tocar código):
#   X-Content-Type-Options: nosniff
#   Referrer-Policy: strict-origin-when-cross-origin
#   Permissions-Policy: solo geolocalización del propio sitio (el mapa del chat)
# X-Frame-Options lo pone XFrameOptionsMiddleware (DENY por defecto; la vista
# de cotizaciones que se muestra en un iframe propio usa SAMEORIGIN).
# Sin CSP ni HSTS aquí: propuesta en docs/seguridad_chatbot.md.
# Probar: python manage.py test apps.chatbot.test_seguridad
# =============================================================================
PERMISSIONS_POLICY = ('geolocation=(self), camera=(), microphone=(), payment=(), usb=(), '
                      'magnetometer=(), gyroscope=(), accelerometer=()')


class EncabezadosSeguridadMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        from apps.chatbot.engine import seguridad
        if seguridad.activa('ENCABEZADOS'):
            response['X-Content-Type-Options'] = 'nosniff'
            response['Referrer-Policy'] = 'strict-origin-when-cross-origin'
            response['Permissions-Policy'] = PERMISSIONS_POLICY
        return response
