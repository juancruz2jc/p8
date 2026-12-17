# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/agenda/disponibilidad.py
# -----------------------------------------------------------------------------
# REGLAS DE HORARIO de visitas (única fuente): días (solo lunes), franjas
# de 2 horas (HORAS_INICIO), cuántos lunes ofrece el chatbot y el panel.
# Cambiar días u horas: aquí, y actualiza el texto del chatbot en
# conversation_manager (CAMPOS_CONTACTO "horario_visita" y MENSAJE_HORARIO_*).
# Probar: python manage.py test apps.agenda
# N56: las citas de piloto o demo (propias o por su solicitud) no ocupan cupo.
# =============================================================================
"""Disponibilidad de la agenda de visitas técnicas.

Única fuente de verdad de las reglas de horario:

- El chatbot solo ofrece visitas los LUNES, en franjas de 2 horas entre las
  8 a. m. y las 6 p. m. de inicio (la última termina a las 6 p. m.; una
  franja de 6 a 8 p. m. se pasaría del cierre de las 7 p. m.). Se incluyen
  también los lunes festivos (decisión explícita del dueño).
- Una franja está ocupada si cualquier cita activa (no cancelada) se cruza
  con ella — también las creadas a mano desde el panel a cualquier hora.
- El panel admin puede agendar cualquier día y hora, pero nunca dos citas
  activas que se crucen (ver `cita_que_choca`, usada por
  `AppointmentForm.clean` y `AppointmentConfirmView`).

Cada visita ocupa `DURACION_VISITA`: dos citas chocan si sus inicios están
a menos de esa distancia.
"""
from datetime import date, datetime, time, timedelta
from typing import Optional

from django.db.models import Q
from django.utils import timezone

from apps.agenda.models import Appointment
from apps.core.origen import SIMULADOS

LUNES = 0  # datetime.weekday()
HORAS_INICIO_FRANJA = (8, 10, 12, 14, 16)
DURACION_VISITA = timedelta(hours=2)
# Cuántos lunes hacia adelante se ofrecen en el chatbot. El lunes de HOY
# nunca se ofrece: una visita pedida el mismo día no da tiempo a que el
# equipo la revise y confirme.
LUNES_A_OFRECER = 4

_DIAS = ('Lunes', 'Martes', 'Miércoles', 'Jueves', 'Viernes', 'Sábado', 'Domingo')
_MESES = ('enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio',
          'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre')

# Prefijo del `value` de cada franja en el chatbot: valor interno que nadie
# escribiría a mano (mismo criterio que los SENTINEL_* del árbol).
PREFIJO_VALOR_FRANJA = '__franja__'
_FORMATO_VALOR = '%Y-%m-%dT%H:%M'


def proximos_lunes(hoy: date, cantidad: int = LUNES_A_OFRECER) -> list[date]:
    """Los `cantidad` lunes siguientes a `hoy` (sin incluir `hoy`)."""
    dias_hasta = (LUNES - hoy.weekday()) % 7 or 7
    primero = hoy + timedelta(days=dias_hasta)
    return [primero + timedelta(weeks=i) for i in range(cantidad)]


def inicios_de_franja(dia: date) -> list[datetime]:
    tz = timezone.get_current_timezone()
    return [timezone.make_aware(datetime.combine(dia, time(hora)), tz) for hora in HORAS_INICIO_FRANJA]


def es_inicio_de_franja(momento: datetime) -> bool:
    local = timezone.localtime(momento)
    return (
        local.weekday() == LUNES
        and local.hour in HORAS_INICIO_FRANJA
        and local.minute == 0 and local.second == 0 and local.microsecond == 0
    )


def _citas_activas_entre(desde: datetime, hasta: datetime):
    # N56: las citas de piloto o demo (propias o por su solicitud) no ocupan cupo.
    return Appointment.objects.exclude(estado=Appointment.Estado.CANCELADA).exclude(
        Q(origen__in=SIMULADOS) | Q(proyecto_inquiry__origen__in=SIMULADOS)
    ).filter(
        fecha_hora__gt=desde - DURACION_VISITA, fecha_hora__lt=hasta + DURACION_VISITA,
    )


def cita_que_choca(momento: datetime, excluir_pk: Optional[int] = None) -> Optional[Appointment]:
    """La cita activa (no cancelada) que se cruza con una visita que empiece
    en `momento`, o None si el horario está libre."""
    qs = _citas_activas_entre(momento, momento)
    if excluir_pk:
        qs = qs.exclude(pk=excluir_pk)
    return qs.order_by('fecha_hora').first()


def franjas_disponibles(ahora: Optional[datetime] = None) -> list[datetime]:
    """Inicios de franja libres en los próximos `LUNES_A_OFRECER` lunes, en
    orden cronológico. Una sola consulta para todo el rango."""
    ahora = ahora or timezone.now()
    lunes = proximos_lunes(timezone.localtime(ahora).date())
    candidatas = [inicio for dia in lunes for inicio in inicios_de_franja(dia)]
    ocupadas = list(
        _citas_activas_entre(candidatas[0], candidatas[-1]).values_list('fecha_hora', flat=True)
    )
    return [
        inicio for inicio in candidatas
        if inicio > ahora and not any(abs(inicio - otra) < DURACION_VISITA for otra in ocupadas)
    ]


def franja_esta_disponible(momento: datetime, ahora: Optional[datetime] = None) -> bool:
    return momento in franjas_disponibles(ahora)


# ── Presentación (español, sin depender del locale del servidor) ───────

def _hora_legible(momento: datetime) -> str:
    hora = momento.hour
    if hora == 12:
        return '12:00 m.'
    sufijo = 'a. m.' if hora < 12 else 'p. m.'
    return f'{(hora - 1) % 12 + 1}:{momento.minute:02d} {sufijo}'


def etiqueta_dia(momento: datetime) -> str:
    local = timezone.localtime(momento)
    return f'{_DIAS[local.weekday()]} {local.day} de {_MESES[local.month - 1]}'


def etiqueta_rango_horas(momento: datetime) -> str:
    local = timezone.localtime(momento)
    return f'{_hora_legible(local)} – {_hora_legible(local + DURACION_VISITA)}'


def etiqueta_franja(momento: datetime) -> str:
    return f'{etiqueta_dia(momento)}, {etiqueta_rango_horas(momento)}'


def valor_franja(momento: datetime) -> str:
    return PREFIJO_VALOR_FRANJA + timezone.localtime(momento).strftime(_FORMATO_VALOR)


def parsear_valor_franja(valor: str) -> Optional[datetime]:
    """Inverso de `valor_franja`. None si `valor` no es una franja bien
    formada (texto escrito a mano, valor manipulado, etc.)."""
    valor = (valor or '').strip()
    if not valor.startswith(PREFIJO_VALOR_FRANJA):
        return None
    try:
        ingenuo = datetime.strptime(valor[len(PREFIJO_VALOR_FRANJA):], _FORMATO_VALOR)
    except ValueError:
        return None
    return timezone.make_aware(ingenuo, timezone.get_current_timezone())


# ── Panel: elegir o cambiar el horario de una cita ──────────────────────

# El panel ofrece más lunes que el chatbot, para poder posponer una visita.
LUNES_PANEL = 8


def lunes_para_panel(hoy: date, cantidad: int = LUNES_PANEL) -> list[date]:
    """Hoy (si es lunes: aún puede quedar una franja más tarde) + los
    `cantidad` lunes siguientes."""
    lunes = proximos_lunes(hoy, cantidad)
    return [hoy] + lunes if hoy.weekday() == LUNES else lunes


def franjas_para_panel(excluir_pk: Optional[int] = None, ahora: Optional[datetime] = None) -> list[dict]:
    """Franjas de los próximos lunes agrupadas por día, para el selector del
    panel: [{'dia', 'franjas': [{'inicio', 'valor', 'hora', 'libre'}]}].
    Las ocupadas se incluyen (deshabilitadas) para que se vea la agenda del
    día; la cita `excluir_pk` no cuenta como ocupada (es la que se mueve).
    Las franjas que ya pasaron se omiten."""
    ahora = ahora or timezone.now()
    dias = lunes_para_panel(timezone.localtime(ahora).date())
    candidatas = [inicio for dia in dias for inicio in inicios_de_franja(dia)]
    activas = _citas_activas_entre(candidatas[0], candidatas[-1])
    if excluir_pk:
        activas = activas.exclude(pk=excluir_pk)
    ocupadas = list(activas.values_list('fecha_hora', flat=True))
    grupos = []
    for dia in dias:
        franjas = [
            {
                'inicio': inicio,
                'valor': valor_franja(inicio),
                'hora': etiqueta_rango_horas(inicio),
                'hora_inicio': _hora_legible(timezone.localtime(inicio)),
                'hora_fin': _hora_legible(timezone.localtime(inicio + DURACION_VISITA)),
                'libre': not any(abs(inicio - otra) < DURACION_VISITA for otra in ocupadas),
            }
            for inicio in inicios_de_franja(dia) if inicio > ahora
        ]
        if franjas:
            grupos.append({'dia': etiqueta_dia(franjas[0]['inicio']), 'franjas': franjas})
    return grupos


class AgendaChatbot:
    """Adaptador que el motor de reglas del chatbot (independiente de
    Django, ver `conversation_manager.ConversationManager`) usa para
    ofrecer y validar franjas contra la agenda real del panel."""

    def selector(self) -> Optional[dict]:
        """Menú de franjas libres agrupadas por lunes, o None si no queda
        ninguna libre en el rango ofrecido."""
        grupos: list[dict] = []
        for inicio in franjas_disponibles():
            dia = etiqueta_dia(inicio)
            if not grupos or grupos[-1]['label'] != dia:
                grupos.append({'label': dia, 'options': []})
            grupos[-1]['options'].append({
                'label': etiqueta_rango_horas(inicio),
                'value': valor_franja(inicio),
                'display': etiqueta_franja(inicio),
            })
        if not grupos:
            return None
        return {
            'placeholder': 'Elige día y hora de la visita',
            'groups': grupos,
        }

    def es_valor_de_franja(self, valor: str) -> bool:
        return parsear_valor_franja(valor) is not None

    def reservable(self, valor: str) -> Optional[dict]:
        """{'valor', 'etiqueta'} si `valor` es una franja libre ahora mismo;
        None si no es una franja válida o ya se ocupó."""
        momento = parsear_valor_franja(valor)
        if momento is None or not es_inicio_de_franja(momento) or not franja_esta_disponible(momento):
            return None
        return {'valor': valor.strip(), 'etiqueta': etiqueta_franja(momento)}
