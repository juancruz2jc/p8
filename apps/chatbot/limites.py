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
# N52 (SEGURIDAD_LIMITES, encendido por defecto): largo máximo 600, 120
#   mensajes por conversación, 60 sesiones nuevas por hora por IP (los 150
#   mensajes por minuto por IP son CHATBOT_LIMITE_IP_MIN), más de 5 mensajes
#   idénticos en un minuto no se procesan,
#   y Cf-Connecting-Ip / X-Forwarded-For solo si la petición llega del túnel
#   local (REMOTE_ADDR de loopback). Cifras SEGURIDAD_* en settings/base.py.
#   Solicitudes por día: solicitud_permitida().
# N57: /chatbot/api/estado/ con session_id inválido o inexistente = 404
#   genérico; más de SEGURIDAD_ESTADO_FALLIDOS_MIN (20) fallos por minuto por
#   IP = 429 (estado_fallidos_superado / registrar_estado_fallido).
# Probar: python manage.py test apps.chatbot.test_limites apps.chatbot.test_seguridad
# N56: las solicitudes de piloto o demo no cuentan en solicitud_permitida.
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


MENSAJE_REPETIDO = 'Recibí ese mismo mensaje varias veces seguidas. Espera un momento y vuelve a escribir.'
MENSAJE_SESIONES = ('Se abrieron demasiadas conversaciones desde tu red en poco tiempo. Espera un momento '
                    'o escríbenos por WhatsApp.')
MENSAJE_TOPE_CONVERSACION = ('Esta conversación llegó a su límite de mensajes. Para seguir, escríbenos por '
                             'WhatsApp o toca «Hablar con una persona».')
MENSAJE_SOLICITUDES = ('Ya tenemos solicitudes registradas con estos datos hoy, así que no creé otra. '
                       'Si necesitas cambiar algo, toca «Hablar con una persona».')


def _seguridad() -> bool:
    from .engine import seguridad
    return seguridad.activa('LIMITES')


def mensaje_max() -> int:
    if _seguridad():
        return min(settings.CHATBOT_MENSAJE_MAX, getattr(settings, 'SEGURIDAD_MENSAJE_MAX', 600))
    return settings.CHATBOT_MENSAJE_MAX


def mensajes_max_sesion() -> int:
    if _seguridad():
        return min(settings.CHATBOT_MENSAJES_MAX_SESION, getattr(settings, 'SEGURIDAD_MENSAJES_MAX_SESION', 120))
    return settings.CHATBOT_MENSAJES_MAX_SESION


def mensaje_muy_largo() -> str:
    return (f'Tu mensaje es muy largo (máximo {mensaje_max()} caracteres). '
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
    if _seguridad() and not (remota and ipaddress.ip_address(remota).is_loopback):
        # N52: las cabeceras solo valen si la petición llega del túnel local
        # (cloudflared en la misma máquina); si no, las pudo inventar el cliente.
        return remota
    cloudflare = _ip_valida(request.META.get('HTTP_CF_CONNECTING_IP', ''))
    if cloudflare:
        return cloudflare
    reenviada = request.META.get('HTTP_X_FORWARDED_FOR', '')
    return _ip_valida(reenviada.split(',')[0]) if reenviada else remota or ''


def _dentro_del_limite(clave: str, limite: int, ventana_s: int = 60) -> bool:
    """Ventana fija (un minuto por defecto): cuenta y dice si sigue dentro del límite."""
    llave = f'chat_limite:{clave}:{ventana_s}:{int(time.time() // ventana_s)}'
    cache.add(llave, 0, timeout=ventana_s * 2)
    try:
        cuenta = cache.incr(llave)
    except ValueError:  # se venció entre add e incr
        cache.set(llave, 1, timeout=120)
        cuenta = 1
    return cuenta <= limite


def permitir_ip(ip: str) -> bool:
    return _dentro_del_limite(f'ip:{ip or "sin_ip"}', settings.CHATBOT_LIMITE_IP_MIN)


def permitir_sesion_nueva(ip: str) -> bool:
    """N52: sesiones nuevas por hora por IP (sin el interruptor, sin tope)."""
    if not _seguridad():
        return True
    return _dentro_del_limite(f'sesiones:{ip or "sin_ip"}', getattr(settings, 'SEGURIDAD_IP_SESIONES_HORA', 60), 3600)


def permitir_repetido(session_id: str, mensaje: str) -> bool:
    """N52: más de SEGURIDAD_REPETIDOS_MIN mensajes idénticos en un minuto
    en la misma conversación no se procesan."""
    if not _seguridad() or not session_id:
        return True
    import hashlib
    huella = hashlib.sha1(' '.join((mensaje or '').lower().split()).encode('utf-8')).hexdigest()[:16]
    return _dentro_del_limite(f'repetido:{session_id}:{huella}', getattr(settings, 'SEGURIDAD_REPETIDOS_MIN', 5))


def solicitud_permitida(telefono: str, correo: str, ip: str) -> bool:
    """N52: máximo SEGURIDAD_SOLICITUDES_CONTACTO_DIA solicitudes por día con
    el mismo celular o correo y SEGURIDAD_SOLICITUDES_IP_DIA por IP."""
    if not _seguridad():
        return True
    from datetime import timedelta

    from django.db.models import Q
    from django.utils import timezone

    from apps.portal.models import ProjectInquiry
    desde = timezone.now() - timedelta(days=1)
    from apps.core.origen import Origen
    # N56: las solicitudes de piloto o demo no cuentan en el límite.
    hoy = ProjectInquiry.objects.filter(fecha_creacion__gte=desde, origen=Origen.REAL)
    contacto = Q()
    if telefono:
        contacto |= Q(cliente_telefono=telefono)
    if correo:
        contacto |= Q(cliente_email__iexact=correo)
    if contacto and hoy.filter(contacto).count() >= getattr(settings, 'SEGURIDAD_SOLICITUDES_CONTACTO_DIA', 3):
        return False
    if ip and hoy.filter(creado_por_ip=ip).count() >= getattr(settings, 'SEGURIDAD_SOLICITUDES_IP_DIA', 5):
        return False
    return True


def estado_fallidos_superado(ip: str) -> bool:
    """N57: la IP ya pasó SEGURIDAD_ESTADO_FALLIDOS_MIN consultas fallidas de
    /chatbot/api/estado/ (session_id inválido o inexistente) en este minuto.
    Solo mira el contador; lo sube registrar_estado_fallido(). Sin el
    interruptor de N52, sin tope (como los demás SEGURIDAD_*)."""
    if not _seguridad():
        return False
    llave = f'chat_limite:estado_fallido:{ip or "sin_ip"}:60:{int(time.time() // 60)}'
    return (cache.get(llave) or 0) >= getattr(settings, 'SEGURIDAD_ESTADO_FALLIDOS_MIN', 20)


def registrar_estado_fallido(ip: str) -> None:
    if _seguridad():
        _dentro_del_limite(f'estado_fallido:{ip or "sin_ip"}', getattr(settings, 'SEGURIDAD_ESTADO_FALLIDOS_MIN', 20))


def permitir_sesion(session_id: str) -> bool:
    return _dentro_del_limite(f'sesion:{session_id}', settings.CHATBOT_LIMITE_SESION_MIN)
