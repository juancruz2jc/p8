# =============================================================================
# GUÍA DE MANTENIMIENTO — config/settings/correo.py  (N57B)
# -----------------------------------------------------------------------------
# Cómo sale el correo en PRODUCCIÓN (lo llama production.py). Una sola llave:
#   CORREO_ACTIVO=1  Gmail SMTP: smtp.gmail.com:587, STARTTLS, timeout 15 s.
#                    Cuenta (EMAIL_HOST_USER), remitente (DEFAULT_FROM_EMAIL,
#                    por defecto «p8 Construcción & Remodelación <cuenta>») y
#                    responder a (CORREO_RESPONDER_A) desde .env.produccion.
#                    La CONTRASEÑA DE APLICACIÓN no va en ningún archivo:
#                    start_produccion.ps1 la pide (Read-Host -AsSecureString) y
#                    la deja solo en la memoria del proceso (CORREO_CLAVE_APP).
#   CORREO_ACTIVO=0  (o sin la línea) correo en archivo:
#                    logs_produccion/correos/, no sale nada.
# EMAIL_HOST_PASSWORD de cualquier .env se IGNORA aquí a propósito.
# Probar: python manage.py test apps.core.test_correo
# =============================================================================
from pathlib import Path

REMITENTE_NOMBRE = 'p8 Construcción & Remodelación'


def correo_activo(entorno) -> bool:
    return (entorno.get('CORREO_ACTIVO') or '').strip() == '1'


def ajustes_correo(entorno, base_dir: Path) -> dict:
    cuenta = (entorno.get('EMAIL_HOST_USER') or '').strip()
    comunes = {
        'CORREO_ACTIVO': correo_activo(entorno),
        'CORREO_RESPONDER_A': (entorno.get('CORREO_RESPONDER_A') or '').strip(),
        'EMAIL_HOST_PASSWORD': '',
    }
    if not comunes['CORREO_ACTIVO']:
        return {
            **comunes,
            'EMAIL_BACKEND': 'django.core.mail.backends.filebased.EmailBackend',
            'EMAIL_FILE_PATH': Path(base_dir) / 'logs_produccion' / 'correos',
            'DEFAULT_FROM_EMAIL': (entorno.get('DEFAULT_FROM_EMAIL') or '').strip()
            or (f'{REMITENTE_NOMBRE} <{cuenta}>' if cuenta else 'webmaster@localhost'),
        }
    return {
        **comunes,
        'EMAIL_BACKEND': 'django.core.mail.backends.smtp.EmailBackend',
        'EMAIL_HOST': 'smtp.gmail.com',
        'EMAIL_PORT': 587,
        'EMAIL_USE_TLS': True,
        'EMAIL_USE_SSL': False,
        'EMAIL_TIMEOUT': 15,
        'EMAIL_HOST_USER': cuenta,
        'EMAIL_HOST_PASSWORD': entorno.get('CORREO_CLAVE_APP') or '',
        'DEFAULT_FROM_EMAIL': (entorno.get('DEFAULT_FROM_EMAIL') or '').strip() or f'{REMITENTE_NOMBRE} <{cuenta}>',
    }
