# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/origen.py  (N56)
# -----------------------------------------------------------------------------
# De dónde viene un registro del panel: real (lo que llega al sitio), piloto
# (importado de las pruebas con usuarios del 10–12 dic con el comando
# evidencia_piloto) o demo (pruebas del panel con el dueño, que se conservan).
# Lo llevan ChatSession, ProjectInquiry y Appointment (campo `origen`, con
# índice, y `id_origen`, el id que tenía en la base de donde se importó).
#
# GUARDAS: lo que no es real (piloto o demo) nunca envía correo ni arma
# enlaces de WhatsApp, no ocupa cupos de agenda y no cuenta en los límites de
# abuso. Cada punto de envío pregunta con es_simulado(); los conteos usan
# SOLO_REALES. Origen nuevo -> agréguelo aquí, en SIMULADOS si no es real, y
# makemigrations chatbot portal agenda.
# Probar: python manage.py test tests.diagnostico.test_evidencia_piloto
# =============================================================================
import logging

from django.db import models
from django.db.models import Q

logger = logging.getLogger(__name__)


class Origen(models.TextChoices):
    REAL = 'real', 'Real'
    PILOTO = 'piloto', 'Piloto'
    DEMO = 'demo', 'Demo'


SIMULADOS = (Origen.PILOTO, Origen.DEMO)


class EnvioBloqueado(Exception):
    """Se quiso escribirle a alguien por un registro de piloto o demo."""


def campo_origen():
    return models.CharField(max_length=10, choices=Origen.choices, default=Origen.REAL,
                            db_index=True, verbose_name='Origen')


def campo_id_origen():
    return models.BigIntegerField(null=True, blank=True, editable=False,
                                  verbose_name='Id en la base de origen')


def origen_de(obj) -> str:
    """Origen de un registro o del registro del que depende (cita sin origen
    propio -> su solicitud; cotización -> APU -> solicitud; alerta -> sesión)."""
    if obj is None:
        return Origen.REAL
    propio = getattr(obj, 'origen', None)
    if propio in Origen.values and propio != Origen.REAL:
        return propio
    for atributo in ('proyecto_inquiry', 'apu', 'sesion', 'session', 'solicitud'):
        try:
            padre = getattr(obj, atributo, None)
        except Exception:  # relación rota o no cargable: no decide
            padre = None
        if padre is not None and padre is not obj and hasattr(padre, '_meta'):
            o = origen_de(padre)
            if o != Origen.REAL:
                return o
    return propio if propio in Origen.values else Origen.REAL


def es_simulado(obj) -> bool:
    return origen_de(obj) in SIMULADOS


def bloquear_si_simulado(obj, que: str) -> None:
    """Para los envíos que la vista debe ver fallar (lanza EnvioBloqueado)."""
    if es_simulado(obj):
        logger.info('envio_bloqueado origen=%s que=%s pk=%s', origen_de(obj), que, getattr(obj, 'pk', None))
        raise EnvioBloqueado(f'Registro de {Origen(origen_de(obj)).label.lower()}: no se envían correos ni WhatsApp.')


def omitir_si_simulado(obj, que: str) -> bool:
    """Para los avisos internos que se omiten en silencio. True = omitir."""
    if es_simulado(obj):
        logger.info('envio_omitido origen=%s que=%s pk=%s', origen_de(obj), que, getattr(obj, 'pk', None))
        return True
    return False


SOLO_REALES = Q(origen=Origen.REAL)


# Filtro del panel (?origen=): vacío = todos.
OPCIONES_FILTRO = [('', 'Todos los orígenes')] + list(Origen.choices)


def leer_filtro(request) -> str:
    valor = request.GET.get('origen', '')
    return valor if valor in Origen.values else ''


def filtrar(qs, valor: str):
    return qs.filter(origen=valor) if valor else qs
