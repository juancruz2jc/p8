# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/clientes.py
# -----------------------------------------------------------------------------
# MISMO CLIENTE en varias interacciones: busca por celular normalizado
# (+57XXXXXXXXXX) o por correo (sin importar mayúsculas) en las solicitudes
# (ProjectInquiry) y en las sesiones de chat (ChatSession).
# - De una sesión SOLO se usan los datos de intake_state si el cliente
#   autorizó el tratamiento de datos (privacidad.autorizo_datos).
# - La "relación con p8" de la calificación (router._relacion_previa) usa
#   relacion_previa() de aquí: un solo lugar para la regla.
# Probar: python manage.py test apps.chatbot.test_conversaciones
# =============================================================================
from dataclasses import dataclass, field
from typing import Optional

from django.db.models import Q

from .engine.rules.regex_validators import extraer_celular
from .privacidad import autorizo_datos


def normalizar_celular(celular: Optional[str]) -> str:
    """'300 123 4567' -> '+573001234567'. Si no es un celular colombiano
    válido se compara tal cual (sin espacios a los lados)."""
    texto = (celular or '').strip()
    return extraer_celular(texto) or texto if texto else ''


def normalizar_correo(correo: Optional[str]) -> str:
    return (correo or '').strip().lower()


def _variantes_celular(celular: str) -> list:
    """El chatbot guarda +57XXXXXXXXXX, pero una solicitud creada a mano
    puede tener 3XXXXXXXXX o 573XXXXXXXXX: se buscan las tres formas."""
    if not celular.startswith('+57'):
        return [celular]
    return [celular, celular[3:], celular[1:]]


def _filtro_solicitudes(celular: str, correo: str) -> Optional[Q]:
    filtro = Q()
    if celular:
        filtro |= Q(cliente_telefono__in=_variantes_celular(celular))
    if correo:
        filtro |= Q(cliente_email__iexact=correo)
    return filtro or None


def solicitudes_del_cliente(celular: Optional[str], correo: Optional[str]):
    """Solicitudes con ese celular o correo (queryset vacío si no hay datos)."""
    from apps.portal.models import ProjectInquiry

    filtro = _filtro_solicitudes(normalizar_celular(celular), normalizar_correo(correo))
    return ProjectInquiry.objects.filter(filtro) if filtro else ProjectInquiry.objects.none()


def sesiones_del_cliente(celular: Optional[str], correo: Optional[str]) -> list:
    """Sesiones cuyo intake_state tiene ese celular o correo Y la
    autorización de datos. Las no autorizadas nunca se cruzan."""
    from .models import ChatSession

    celular, correo = normalizar_celular(celular), normalizar_correo(correo)
    filtro = Q()
    if celular:
        filtro |= Q(intake_state__datos__celular__in=_variantes_celular(celular))
    if correo:
        filtro |= Q(intake_state__datos__email__iexact=correo)
    if not filtro:
        return []
    return [s for s in ChatSession.objects.filter(filtro) if autorizo_datos(s)]


def relacion_previa(celular: Optional[str], correo: Optional[str]) -> Optional[str]:
    """Relación con p8 para la calificación: "cotizacion_aprobada" si alguna
    solicitud anterior tiene una cotización aprobada o ya enviada (enviar
    implica haberla aprobado), "solicitud_anterior" si solo hay solicitudes,
    None si no hay nada."""
    from apps.quotations.models import Quotation

    anteriores = solicitudes_del_cliente(celular, correo)
    if Quotation.objects.filter(
        apu__proyecto_inquiry__in=anteriores,
        estado__in=[Quotation.Estado.APROBADA, Quotation.Estado.ENVIADA],
    ).exists():
        return "cotizacion_aprobada"
    return "solicitud_anterior" if anteriores.exists() else None


def contacto_de_sesion(session) -> tuple[str, str]:
    """(celular, correo) de una sesión: los de su solicitud si la tiene; si
    no, los de intake_state solo si autorizó el tratamiento de datos."""
    solicitud = session.inquiries.order_by('-fecha_creacion').first()
    if solicitud is not None:
        return normalizar_celular(solicitud.cliente_telefono), normalizar_correo(solicitud.cliente_email)
    if not autorizo_datos(session):
        return '', ''
    datos = (session.intake_state or {}).get('datos') or {}
    return normalizar_celular(datos.get('celular')), normalizar_correo(datos.get('email'))


@dataclass
class Interacciones:
    solicitudes: list = field(default_factory=list)
    sesiones: list = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.solicitudes) + len(self.sesiones)


def interacciones_del_cliente(celular: Optional[str], correo: Optional[str], *,
                              excluir_sesion=None, excluir_solicitud=None) -> Interacciones:
    """Todas las solicitudes y sesiones del mismo cliente, sin las indicadas
    (la que se está mirando). Una sesión que ya tiene solicitud aparece
    como solicitud, no dos veces."""
    solicitudes = solicitudes_del_cliente(celular, correo).select_related('session')
    if excluir_solicitud is not None:
        solicitudes = solicitudes.exclude(pk=excluir_solicitud.pk)
    if excluir_sesion is not None:
        solicitudes = solicitudes.exclude(session=excluir_sesion)
    solicitudes = list(solicitudes.order_by('-fecha_creacion'))

    con_solicitud = {s.session_id for s in solicitudes if s.session_id}
    excluidas = {getattr(excluir_sesion, 'pk', None), getattr(excluir_solicitud, 'session_id', None)}
    sesiones = [
        s for s in sesiones_del_cliente(celular, correo)
        if s.pk not in con_solicitud and s.pk not in excluidas and not s.inquiries.exists()
    ]
    sesiones.sort(key=lambda s: s.created_at, reverse=True)
    return Interacciones(solicitudes=solicitudes, sesiones=sesiones)
