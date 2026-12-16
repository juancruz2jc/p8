# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/encuestas.py
# -----------------------------------------------------------------------------
# N50: ENCUESTA DE SATISFACCIÓN al final de la conversación (pruebas con
# usuarios del 10 y 11 de diciembre de 2026).
# - CUÁNDO se ofrece (oferta_del_turno): una sola vez por sesión, en el turno
#   en que la conversación PASA a cerrada (antes no lo estaba):
#     * con solicitud enviada -> «despues_de_envio» («Eso es todo», «no»,
#       «gracias», __fin_conversacion__, el cierre tras «Ningún horario me
#       sirve»...);
#     * sin solicitud -> «cierre_sin_envio» (abandono en la toma de datos,
#       «solo quería información», «ya no quiero cotizar»), solo si el
#       cliente escribió al menos MIN_MENSAJES_SIN_ENVIO mensajes.
#   El turno «cierra» si pasa a conversacion_cerrada (reglas) o al modo
#   «cerrada» del conductor (engine/conductor_modos.py), o si el conductor dio
#   una despedida (contador «despedidas» que sube en conductor._despedida).
#   No se ofrece si la sesión ya tiene encuesta o ya se le ofreció
#   (ChatSession.encuesta_ofrecida).
# - El enlace «Calificar el asistente» del pie del widget abre la tarjeta en
#   cualquier momento (momento «enlace_del_pie»).
# - VALIDACIÓN del envío (validar): calificación 1–10, recomendaría
#   si/tal_vez/no, observaciones opcionales de máximo 500 caracteres.
# - Cifras del panel (resumen) y filas de la tabla/CSV (filas). El CSV lo
#   escribe escribir_csv: lo usan el panel (/admin-p8/encuestas.csv) y la
#   verificación del archivo de las pruebas con usuarios (N53, D7), para que
#   los dos salgan del mismo código.
# Cambiar el mínimo de mensajes: MIN_MENSAJES_SIN_ENVIO. Cambiar los textos de
# la tarjeta: static/js/chat.js (sección «Encuesta de satisfacción»).
# Probar: python manage.py test apps.chatbot.test_encuestas
#         python manage.py test tests.guiones.test_n50
# =============================================================================
"""Encuesta de satisfacción del chat: cuándo se ofrece, validación y cifras."""
import csv
from dataclasses import dataclass
from typing import Callable, Optional

from django.db.models import Avg, Count

from .engine import conductor_modos as modos
from .engine import conductor_estado as ce
from .models import ChatSession, EncuestaSatisfaccion

MIN_MENSAJES_SIN_ENVIO = 3
MAX_CUERPO_BYTES = 4096
GRACIAS = '¡Gracias por tu opinión! Nos ayuda a mejorar.'

Momento = EncuestaSatisfaccion.Momento
Recomendaria = EncuestaSatisfaccion.Recomendaria


# ---------------------------------------------------------------------------
# Cuándo se ofrece
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Huella:
    """Lo que dice si un turno cerró la conversación (se toma antes y después)."""
    cerrada: bool
    despedidas: int


def _conductor(session: ChatSession) -> dict:
    conductor = ((session.intake_state or {}).get('capa') or {}).get(ce.CLAVE)
    return conductor if isinstance(conductor, dict) else {}


def esta_cerrada(session: ChatSession) -> bool:
    """¿La conversación está cerrada? (reglas o modo del conductor)."""
    return bool((session.intake_state or {}).get('conversacion_cerrada')) \
        or _conductor(session).get('modo') == modos.CERRADA


def huella(session: ChatSession) -> Huella:
    try:
        despedidas = int(_conductor(session).get('despedidas') or 0)
    except (TypeError, ValueError):
        despedidas = 0
    return Huella(esta_cerrada(session), despedidas)


def cerro_en_el_turno(antes: Huella, despues: Huella) -> bool:
    return despues.despedidas > antes.despedidas or (despues.cerrada and not antes.cerrada)


def mensajes_del_cliente(session: ChatSession) -> int:
    return session.messages.filter(role='user').count()


def ya_respondida(session: ChatSession) -> bool:
    return EncuestaSatisfaccion.objects.filter(sesion=session).exists()


def oferta_del_turno(session: ChatSession, antes: Huella, con_solicitud: bool) -> Optional[str]:
    """El momento de la encuesta si este turno la ofrece; None si no.
    `antes`: huella() de la sesión antes del turno."""
    if session.encuesta_ofrecida or not cerro_en_el_turno(antes, huella(session)):
        return None
    if ya_respondida(session):
        return None
    if con_solicitud:
        return Momento.DESPUES_DE_ENVIO
    if mensajes_del_cliente(session) >= MIN_MENSAJES_SIN_ENVIO:
        return Momento.CIERRE_SIN_ENVIO
    return None


def marcar_ofrecida(session: ChatSession, momento: str) -> None:
    session.encuesta_ofrecida = momento
    ChatSession.objects.filter(pk=session.pk).update(encuesta_ofrecida=momento)


# ---------------------------------------------------------------------------
# Validación del envío
# ---------------------------------------------------------------------------
@dataclass
class Respuestas:
    calificacion: int
    recomendaria: str
    observaciones: str
    momento: str


def _limpiar_texto(valor) -> Optional[str]:
    if valor is None:
        return ''
    if not isinstance(valor, str):
        return None
    # Sin caracteres de control (salvo saltos de línea y tabulaciones).
    limpio = ''.join(c for c in valor if c in '\n\t' or ord(c) >= 32)
    return limpio.strip()


def validar(cuerpo: dict, session: ChatSession) -> tuple[Optional[Respuestas], str]:
    """(respuestas, '') si todo está bien; (None, motivo) si no."""
    calificacion = cuerpo.get('calificacion')
    if isinstance(calificacion, bool) or not isinstance(calificacion, int):
        return None, 'calificacion'
    if not EncuestaSatisfaccion.CALIFICACION_MIN <= calificacion <= EncuestaSatisfaccion.CALIFICACION_MAX:
        return None, 'calificacion'
    recomendaria = cuerpo.get('recomendaria')
    if recomendaria not in Recomendaria.values:
        return None, 'recomendaria'
    observaciones = _limpiar_texto(cuerpo.get('observaciones'))
    if observaciones is None or len(observaciones) > EncuestaSatisfaccion.OBSERVACIONES_MAX:
        return None, 'observaciones'
    momento = cuerpo.get('momento') or Momento.ENLACE_DEL_PIE
    if momento not in Momento.values:
        return None, 'momento'
    if momento != Momento.ENLACE_DEL_PIE and momento != session.encuesta_ofrecida:
        # Solo vale el momento que el chat ofreció de verdad en esta sesión.
        return None, 'momento'
    return Respuestas(calificacion, recomendaria, observaciones, momento), ''


def guardar(session: ChatSession, r: Respuestas) -> EncuestaSatisfaccion:
    return EncuestaSatisfaccion.objects.create(
        sesion=session, solicitud=session.inquiries.order_by('-pk').first(),
        calificacion=r.calificacion, recomendaria=r.recomendaria, observaciones=r.observaciones,
        momento=r.momento, mensajes_cliente=min(mensajes_del_cliente(session), 32767),
    )


# ---------------------------------------------------------------------------
# Panel
# ---------------------------------------------------------------------------
def resumen(qs) -> dict:
    """Promedio, distribución 1–10 y porcentajes de recomendación."""
    qs = qs.order_by()  # sin el orden del modelo: si no, se mete en el GROUP BY
    total = qs.count()
    promedio = qs.aggregate(p=Avg('calificacion'))['p']
    por_nota = dict(qs.values_list('calificacion').annotate(n=Count('pk')).values_list('calificacion', 'n'))
    maximo = max(por_nota.values(), default=0)
    distribucion = [{'nota': n, 'cuenta': por_nota.get(n, 0),
                     'ancho': round(por_nota.get(n, 0) * 100 / maximo) if maximo else 0}
                    for n in range(EncuestaSatisfaccion.CALIFICACION_MIN, EncuestaSatisfaccion.CALIFICACION_MAX + 1)]
    por_rec = dict(qs.values_list('recomendaria').annotate(n=Count('pk')).values_list('recomendaria', 'n'))
    recomendacion = [{'valor': v, 'etiqueta': e, 'cuenta': por_rec.get(v, 0),
                      'porcentaje': round(por_rec.get(v, 0) * 100 / total, 1) if total else None}
                     for v, e in Recomendaria.choices]
    return {'total': total, 'promedio': round(promedio, 1) if promedio is not None else None,
            'distribucion': distribucion, 'recomendacion': recomendacion}


COLUMNAS_CSV = ['fecha', 'calificacion', 'recomendaria', 'observaciones', 'momento', 'mensajes_cliente',
                'solicitud', 'conversacion']


def sin_formula(texto: str) -> str:
    """El texto del cliente no se abre como fórmula en Excel."""
    return "'" + texto if texto[:1] in ('=', '+', '-', '@') else texto


def escribir_csv(destino, qs, url_conversacion: Callable[[int], str]) -> None:
    """Escribe en `destino` (archivo de texto o HttpResponse) el CSV de las
    encuestas de `qs`: BOM (Excel abre bien las tildes), encabezado y una
    fila por encuesta. `url_conversacion(sesion_id)` da el enlace al detalle."""
    destino.write('\ufeff')
    escritor = csv.writer(destino)
    escritor.writerow(COLUMNAS_CSV)
    for fila in filas(qs):
        escritor.writerow([
            fila['fecha'].astimezone().strftime('%Y-%m-%d %H:%M'), fila['calificacion'], fila['recomendaria'],
            sin_formula(fila['observaciones']), fila['momento'], fila['mensajes_cliente'],
            fila['solicitud_id'] or '', url_conversacion(fila['sesion_id']),
        ])


def filas(qs) -> list:
    return [{'fecha': e.fecha, 'calificacion': e.calificacion, 'recomendaria': e.get_recomendaria_display(),
             'observaciones': e.observaciones, 'momento': e.get_momento_display(), 'sesion_id': e.sesion_id,
             'solicitud_id': e.solicitud_id, 'mensajes_cliente': e.mensajes_cliente}
            for e in qs]
