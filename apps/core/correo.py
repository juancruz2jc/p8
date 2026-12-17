# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/correo.py  (N57B)
# -----------------------------------------------------------------------------
# ÚNICA puerta de salida del correo. Cada punto de envío arma su Mensaje con
# una función «constructora» (ver TIPOS) y llama a enviar_tras_commit().
#
# Qué hace siempre, en este orden:
#   1. Guardas: piloto o demo (apps/core/origen.py) -> omitido; sin correo de
#      destino -> omitido; correo AL CLIENTE de un registro que vino del chat
#      sin autorización de datos (Ley 1581) -> omitido.
#   2. Envía texto + HTML (plantilla templates/correo/mensaje.html), con
#      remitente DEFAULT_FROM_EMAIL y «responder a» CORREO_RESPONDER_A.
#   3. Registra el intento en auditoría (apps.auditoria.EnvioCorreo): tipo,
#      registro, destino ENMASCARADO, enviado / falló + motivo / omitido.
#      Nunca el asunto ni el cuerpo.
#   4. Nunca lanza: un fallo del servidor de correo no rompe el chat ni la
#      acción del panel. Quien llama mira Envio.resultado.
# Tras el commit: si la acción corre dentro de una transacción, el correo
# sale cuando confirma (transaction.on_commit); si la transacción se
# deshace, no sale. Fuera de una transacción sale enseguida.
# Reenviar: el panel muestra el último intento fallido de cada tipo
# (templatetag correo_estado) y el botón llama a reenviar(), que vuelve a
# armar el correo con los datos de hoy.
# Tipo nuevo -> agréguelo a TIPOS con su constructora; si va al cliente,
# al_cliente=True. Probar: python manage.py test apps.core.test_correo
# Producción: CORREO_ACTIVO en .env.produccion (config/settings/production.py).
# =============================================================================
import logging
import re
import smtplib
import socket
import ssl
from dataclasses import dataclass, field
from importlib import import_module

from django.apps import apps as django_apps
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import DEFAULT_DB_ALIAS, connections, transaction
from django.template.loader import render_to_string
from django.utils.html import escape, linebreaks

from apps.core.origen import es_simulado

logger = logging.getLogger(__name__)

FIRMA = 'Equipo p8 Construcción & Remodelación\nPopayán, Cauca, Colombia'


@dataclass
class Mensaje:
    para: str
    asunto: str
    texto: str
    adjuntos: list = field(default_factory=list)  # (nombre, bytes, tipo MIME)
    boton: tuple | None = None                    # (texto, url) en la versión HTML


@dataclass
class Resultado:
    estado: str          # 'enviado' | 'fallido' | 'omitido'
    motivo: str = ''
    codigo: str = ''     # omitido: 'simulado' | 'sin_destino' | 'sin_autorizacion'

    @property
    def enviado(self) -> bool:
        return self.estado == 'enviado'


@dataclass
class Envio:
    """Lo que devuelve enviar_tras_commit(): `resultado` queda en None
    mientras el correo espera el commit de la transacción."""
    resultado: Resultado | None = None


@dataclass(frozen=True)
class Tipo:
    modelo: str | None      # 'app.Modelo' del registro, para reenviar
    objeto_tipo: str        # cómo se anota en auditoría
    constructora: str       # ruta 'modulo.funcion'(objeto, **parametros) -> Mensaje
    al_cliente: bool
    etiqueta: str


TIPOS = {
    'cita_nueva': Tipo('agenda.Appointment', 'cita', 'apps.agenda.email.mensaje_cita_nueva', False,
                       'Aviso al equipo: solicitud nueva'),
    'cita_confirmada': Tipo('agenda.Appointment', 'cita', 'apps.agenda.email.mensaje_cita_confirmada', False,
                            'Aviso al equipo: visita confirmada'),
    'aviso_cita': Tipo('agenda.Appointment', 'cita', 'apps.agenda.avisos.mensaje_correo_aviso', True,
                       'Aviso al cliente: horario de la visita'),
    'descarte': Tipo('portal.ProjectInquiry', 'solicitud', 'apps.requests_mgmt.avisos.mensaje_correo_descarte',
                     True, 'Aviso al cliente: solicitud descartada'),
    'cotizacion': Tipo('quotations.Quotation', 'cotizacion', 'apps.quotations.email.mensaje_cotizacion', True,
                       'Cotización al cliente'),
    'alerta': Tipo('chatbot.AlertaConversacion', 'alerta', 'apps.chatbot.alertas.mensaje_alerta', False,
                   'Alerta de conversación al equipo'),
    'prueba': Tipo(None, '', 'apps.core.correo.mensaje_prueba', False, 'Correo de prueba'),
}

_CORREO = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')


def enmascarar(correo: str) -> str:
    correo = (correo or '').strip()
    if '@' not in correo:
        return ''
    usuario, dominio = correo.split('@', 1)
    return f'{usuario[:2]}***@{dominio}'[:120]


def _motivo_de(exc: Exception) -> str:
    texto = _CORREO.sub(lambda m: enmascarar(m.group(0)), str(exc) or '')
    texto = ' '.join(texto.split())
    return f'{type(exc).__name__}: {texto}'.strip(': ')[:300]


def motivo_claro(exc: Exception) -> str:
    """Traduce los errores típicos de Gmail a qué revisar."""
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return ('Gmail rechazó el inicio de sesión (cuenta o contraseña de aplicación). Revise EMAIL_HOST_USER '
                'en .env.produccion y, si hace falta, genere una contraseña de aplicación nueva '
                '(la cuenta necesita verificación en dos pasos).')
    if isinstance(exc, smtplib.SMTPSenderRefused):
        return 'Gmail no acepta ese remitente: DEFAULT_FROM_EMAIL debe usar la misma cuenta (o un alias verificado).'
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return 'Gmail rechazó el destinatario.'
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return f'Sin respuesta de {settings.EMAIL_HOST}:{settings.EMAIL_PORT} en {settings.EMAIL_TIMEOUT} s (red o firewall).'
    if isinstance(exc, socket.gaierror):
        return f'No se resolvió {settings.EMAIL_HOST} (sin internet o DNS).'
    if isinstance(exc, ConnectionRefusedError):
        return f'{settings.EMAIL_HOST}:{settings.EMAIL_PORT} rechazó la conexión.'
    if isinstance(exc, ssl.SSLError):
        return f'Falló el cifrado TLS con {settings.EMAIL_HOST}: {exc}'
    return _motivo_de(exc)


def destino_equipo() -> str:
    return (getattr(settings, 'NOTIFICACIONES_ADMIN_EMAIL', '') or '').strip()


def _responder_a() -> list[str]:
    valor = (getattr(settings, 'CORREO_RESPONDER_A', '') or '').strip() or destino_equipo()
    return [valor] if valor else []


# ---------------------------------------------------------------------------
# Guardas
# ---------------------------------------------------------------------------
def _solicitud_de(objeto):
    """La solicitud (ProjectInquiry) detrás de una cita, cotización o
    solicitud; None si el registro se creó a mano sin solicitud."""
    from apps.portal.models import ProjectInquiry
    if isinstance(objeto, ProjectInquiry):
        return objeto
    if hasattr(objeto, 'proyecto_inquiry'):
        return objeto.proyecto_inquiry
    apu = getattr(objeto, 'apu', None)
    return getattr(apu, 'proyecto_inquiry', None) if apu is not None else None


def cliente_autorizo(objeto) -> bool:
    """Ley 1581: al cliente solo se le escribe si aceptó el tratamiento de
    datos en el chat. Registros sin solicitud o con una solicitud creada a
    mano (sin conversación) los capturó el equipo directamente: se permiten."""
    solicitud = _solicitud_de(objeto)
    if solicitud is None:
        return True
    if solicitud.autorizacion_datos_fecha:
        return True
    sesion = solicitud.session
    if sesion is None:
        return True
    from apps.chatbot.privacidad import autorizo_datos
    return autorizo_datos(sesion)


def _omision(tipo: Tipo, objeto, para: str) -> Resultado | None:
    if objeto is not None and es_simulado(objeto):
        return Resultado('omitido', 'Registro de piloto o demo: no se escribe a nadie.', 'simulado')
    if not para:
        return Resultado('omitido', 'Sin correo de destino.' if tipo.al_cliente
                         else 'Sin NOTIFICACIONES_ADMIN_EMAIL configurado.', 'sin_destino')
    if tipo.al_cliente and objeto is not None and not cliente_autorizo(objeto):
        return Resultado('omitido', 'El cliente no autorizó el tratamiento de datos.', 'sin_autorizacion')
    return None


# ---------------------------------------------------------------------------
# Envío
# ---------------------------------------------------------------------------
def html_de(mensaje: Mensaje) -> str:
    return render_to_string('correo/mensaje.html', {
        'asunto': mensaje.asunto,
        'cuerpo': linebreaks(escape(mensaje.texto)),
        'boton': mensaje.boton,
    })


def _registrar(clave: str, tipo: Tipo, objeto, parametros: dict, para: str, resultado: Resultado,
               usuario, reenvio: bool) -> None:
    from apps.auditoria.models import EnvioCorreo
    try:
        EnvioCorreo.objects.create(
            tipo=clave, objeto_tipo=tipo.objeto_tipo, objeto_id=getattr(objeto, 'pk', None),
            parametros=parametros or {}, destino=enmascarar(para), estado=resultado.estado,
            motivo=resultado.motivo, usuario=usuario if getattr(usuario, 'is_authenticated', False) else None,
            reenvio=reenvio,
        )
    except Exception:  # noqa: BLE001 — la auditoría nunca tumba el envío
        logger.exception('correo: no se pudo registrar el envío %s en auditoría', clave)


def enviar(clave: str, objeto=None, *, parametros: dict | None = None, usuario=None, reenvio: bool = False,
           para: str | None = None, base: str = '') -> Resultado:
    """Arma, envía y registra un correo. Nunca lanza. `base` (scheme://host
    de la petición) solo se usa para los enlaces si no hay URL_PUBLICA."""
    from apps.core.url_publica import BASE_PETICION
    tipo = TIPOS[clave]
    parametros = dict(parametros or {})
    destino = ''
    marca = BASE_PETICION.set(base or '')
    try:
        # Piloto o demo: ni siquiera se arma (la cotización leería el PDF).
        resultado = _omision(tipo, objeto, 'x') if objeto is not None and es_simulado(objeto) else None
        if resultado is None:
            modulo, funcion = tipo.constructora.rsplit('.', 1)
            mensaje = getattr(import_module(modulo), funcion)(objeto, **parametros)
            destino = (para if para is not None else mensaje.para or '').strip()
            resultado = _omision(tipo, objeto, destino)
        if resultado is None:
            correo = EmailMultiAlternatives(
                mensaje.asunto, mensaje.texto, from_email=settings.DEFAULT_FROM_EMAIL,
                to=[destino], reply_to=_responder_a(),
            )
            correo.attach_alternative(html_de(mensaje), 'text/html')
            for nombre, contenido, mime in mensaje.adjuntos:
                correo.attach(nombre, contenido, mime)
            correo.send(fail_silently=False)
            resultado = Resultado('enviado')
    except Exception as exc:  # noqa: BLE001 — SMTP, plantilla, PDF ausente...
        resultado = Resultado('fallido', motivo_claro(exc)[:300])
        logger.warning('correo: falló %s (%s %s): %s', clave, tipo.objeto_tipo,
                       getattr(objeto, 'pk', '-'), resultado.motivo)
    else:
        if resultado.estado == 'omitido':
            logger.info('correo: omitido %s (%s %s): %s', clave, tipo.objeto_tipo,
                        getattr(objeto, 'pk', '-'), resultado.motivo)
    finally:
        BASE_PETICION.reset(marca)
    _registrar(clave, tipo, objeto, parametros, destino, resultado, usuario, reenvio)
    return resultado


def _en_transaccion_real(using: str = DEFAULT_DB_ALIAS) -> bool:
    """¿Hay una transacción abierta por el código (no la que abre cada
    TestCase)? Las pruebas ven así lo mismo que producción, donde las
    vistas corren sin transacción (sin ATOMIC_REQUESTS)."""
    conexion = connections[using]
    if not conexion.in_atomic_block:
        return False
    return any(not getattr(bloque, '_from_testcase', False) for bloque in conexion.atomic_blocks)


def enviar_tras_commit(clave: str, objeto=None, *, parametros: dict | None = None, usuario=None,
                       reenvio: bool = False, despues=None, base: str = '') -> Envio:
    """Envía cuando la transacción en curso confirma (o ya, si no hay una).
    Envio.resultado queda en None mientras espera el commit. `despues`
    (opcional) recibe el Resultado cuando el envío ocurre."""
    caja = Envio()

    def _hacer():
        caja.resultado = enviar(clave, objeto, parametros=parametros, usuario=usuario, reenvio=reenvio, base=base)
        if despues is not None:
            try:
                despues(caja.resultado)
            except Exception:  # noqa: BLE001
                logger.exception('correo: falló el paso posterior al envío %s', clave)

    if _en_transaccion_real():
        transaction.on_commit(_hacer, robust=True)
    else:
        _hacer()
    return caja


# ---------------------------------------------------------------------------
# Estado y reenvío (panel)
# ---------------------------------------------------------------------------
def fallidos(objeto) -> list:
    """Último intento de cada tipo de correo de este registro, solo si falló
    (un envío posterior exitoso o una omisión lo dan por resuelto)."""
    from apps.auditoria.models import EnvioCorreo
    if objeto is None or getattr(objeto, 'pk', None) is None:
        return []
    objeto_tipo = next((t.objeto_tipo for t in TIPOS.values()
                        if t.modelo and django_apps.get_model(t.modelo) is type(objeto)), '')
    if not objeto_tipo:
        return []
    ultimos = {}
    for envio in EnvioCorreo.objects.filter(objeto_tipo=objeto_tipo, objeto_id=objeto.pk).order_by('-fecha', '-id'):
        ultimos.setdefault(envio.tipo, envio)
    return [e for e in ultimos.values() if e.estado == EnvioCorreo.Estado.FALLIDO and e.tipo in TIPOS]


def reenviar(envio, usuario=None, base: str = '') -> Resultado:
    tipo = TIPOS.get(envio.tipo)
    if tipo is None or tipo.modelo is None:
        return Resultado('omitido', 'Este correo no se puede reenviar desde el panel.')
    objeto = django_apps.get_model(tipo.modelo).objects.filter(pk=envio.objeto_id).first()
    if objeto is None:
        return Resultado('omitido', 'El registro ya no existe.')
    return enviar(envio.tipo, objeto, parametros=envio.parametros, usuario=usuario, reenvio=True, base=base)


class CorreoNoEnviado(Exception):
    """Para los llamadores que necesitan una excepción (cotización, avisos
    al cliente): el correo falló o se omitió por falta de datos."""


def exigir(resultado: Resultado | None) -> None:
    """Lanza si el correo no salió: EnvioBloqueado (piloto o demo) o
    CorreoNoEnviado con el motivo. None (esperando el commit) no lanza."""
    from apps.core.origen import EnvioBloqueado
    if resultado is None or resultado.enviado:
        return
    if resultado.codigo == 'simulado':
        raise EnvioBloqueado(resultado.motivo)
    raise CorreoNoEnviado(resultado.motivo)


def etiqueta(clave: str) -> str:
    tipo = TIPOS.get(clave)
    return tipo.etiqueta if tipo else clave


# ---------------------------------------------------------------------------
# Correo de prueba (manage.py probar_correo)
# ---------------------------------------------------------------------------
def mensaje_prueba(_objeto=None, **_parametros) -> Mensaje:
    from apps.core.url_publica import url_externa
    sitio = url_externa('/')
    return Mensaje(
        para='',
        asunto='Correo de prueba — p8 Construcción & Remodelación',
        texto=('Este es un correo de prueba del sitio de p8 Construcción & Remodelación.\n\n'
               'Si lo recibiste, el envío de correos desde producción funciona.\n\n'
               f'Sitio: {sitio}\n\n{FIRMA}'),
        boton=('Abrir el sitio', sitio),
    )
