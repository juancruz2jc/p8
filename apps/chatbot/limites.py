# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/limites.py
# -----------------------------------------------------------------------------
# Protección rápida de la API del chat, sin dependencias: mensajes por minuto
# por sesión y por IP (con la caché de Django), IP del cliente detrás de
# Cloudflare y textos de las respuestas 429.
# - Cifras: CHATBOT_LIMITE_SESION_MIN, CHATBOT_LIMITE_IP_MIN,
#   CHATBOT_MENSAJE_MAX y CHATBOT_MENSAJES_MAX_SESION en .env.
# - IP: solo se leen Cf-Connecting-Ip / X-Forwarded-For si
#   CHATBOT_CONFIAR_PROXY está activo (production.py lo activa). Sin proxy de
#   confianza esas cabeceras las puede inventar cualquiera.
# - La caché por defecto es local de cada proceso: con Waitress (un proceso,
#   varios hilos) el conteo es exacto; con varios procesos, cada uno cuenta
#   lo suyo.
# Probar: python manage.py test apps.chatbot.test_limites
# =============================================================================
import ipaddress
import time

from django.conf import settings
from django.core.cache import cache

MENSAJE_DEMASIADOS = (
    'Estás enviando mensajes muy rápido. Espera un minuto y vuelve a intentarlo; '
    'si es urgente, escríbenos por WhatsApp.'
)
MENSAJE_CONVERSACION_LARGA = (
    'Esta conversación ya es muy larga. Para seguir, toca «Nueva conversación» o '
    'escríbenos por WhatsApp.'
)


def mensaje_muy_largo() -> str:
    return (f'Tu mensaje es muy largo (máximo {settings.CHATBOT_MENSAJE_MAX} caracteres). '
            'Escríbelo más corto o en varias partes.')


def _ip_valida(valor: str) -> str:
    valor = (valor or '').strip()
    try:
        return str(ipaddress.ip_address(valor))
    except ValueError:
        return ''


def ip_del_cliente(request) -> str:
    """REMOTE_ADDR, salvo detrás de un proxy de confianza: Cf-Connecting-Ip
    y, si falta, el primer valor de X-Forwarded-For. Un valor que no es una
    IP se ignora (el campo de la base solo acepta direcciones)."""
    remota = _ip_valida(request.META.get('REMOTE_ADDR', ''))
    if not getattr(settings, 'CHATBOT_CONFIAR_PROXY', False):
        return remota
    cloudflare = _ip_valida(request.META.get('HTTP_CF_CONNECTING_IP', ''))
    if cloudflare:
        return cloudflare
    reenviada = request.META.get('HTTP_X_FORWARDED_FOR', '')
    return _ip_valida(reenviada.split(',')[0]) if reenviada else remota or ''


def _dentro_del_limite(clave: str, limite: int) -> bool:
    """Ventana fija de un minuto: cuenta y dice si sigue dentro del límite."""
    llave = f'chat_limite:{clave}:{int(time.time() // 60)}'
    cache.add(llave, 0, timeout=120)
    try:
        cuenta = cache.incr(llave)
    except ValueError:  # se venció entre add e incr
        cache.set(llave, 1, timeout=120)
        cuenta = 1
    return cuenta <= limite


def permitir_ip(ip: str) -> bool:
    return _dentro_del_limite(f'ip:{ip or "sin_ip"}', settings.CHATBOT_LIMITE_IP_MIN)


def permitir_sesion(session_id: str) -> bool:
    return _dentro_del_limite(f'sesion:{session_id}', settings.CHATBOT_LIMITE_SESION_MIN)
