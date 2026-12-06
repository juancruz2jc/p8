# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/requests_mgmt/flujo.py
# -----------------------------------------------------------------------------
# Flujo de 3 PASOS de cada solicitud (visita -> APU -> cotización): qué está
# hecho, en curso o pendiente. Si agregas un paso, agrégalo a PASOS y revisa
# templates/requests_mgmt/_flujo.html y las tarjetas del inicio.
# =============================================================================
"""
Flujo de trabajo de una solicitud del chatbot, de punta a punta:

    1. Visita técnica      (cita confirmada; "en curso" si ya tiene horario)
    2. Armar APU           (APU vinculado, marcado completo)
    3. Enviar cotización   (Quotation enviada al cliente)

Antes eran 6 pasos; se fueron juntando los que repetían trabajo:
- "Contactar", "Agendar" y "Confirmar visita" son un solo paso: al cliente
  se le contacta justamente para confirmarle (o cambiarle) el horario, y la
  solicitud queda "contactada" sola al confirmar o al avisarle (ver
  apps/agenda/views.marcar_solicitud_contactada).
- "Generar cotización" y "Aprobar y enviar" son un solo botón en el propio
  APU (ver apps/apu/views.APUEnviarCotizacionView).

Función pura sobre objetos ya cargados (sin queries propias si la vista hace
prefetch de `citas` y `apus__quotation`) — la usan el listado (columna
"Siguiente paso" y filtro por paso), el inicio (conteo por paso) y el
componente `requests_mgmt/_flujo.html`, que se muestra en la solicitud, la
cita, el APU y la cotización para que siempre se vea "qué sigue".

Los pasos se evalúan por separado, no en cadena: nada impide armar el APU
antes de la visita (p. ej. un cliente que ya mandó medidas). "Actual" es
simplemente el primer paso que falta.
"""
from dataclasses import dataclass

from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Prefetch
from django.urls import reverse

from apps.apu.models import APU
from apps.portal.models import ProjectInquiry

HECHO = 'hecho'
EN_CURSO = 'en_curso'
PENDIENTE = 'pendiente'


@dataclass
class Paso:
    clave: str
    titulo: str
    estado: str
    detalle: str = ''
    actual: bool = False
    # Los llena `contexto_flujo` para la barra de pasos: a qué pantalla lleva
    # el paso ('' si todavía no hay a dónde ir), qué dice el enlace y si hay
    # que crear algo primero (POST, p. ej. la cita de la visita).
    url: str = ''
    destino: str = ''
    por_post: bool = False
    titulo_corto: str = ''


def cita_activa(inquiry):
    """La cita no cancelada más reciente de la solicitud, o None."""
    activas = [c for c in inquiry.citas.all() if c.estado != 'cancelada']
    return max(activas, key=lambda c: c.pk) if activas else None


def visita_por_coordinar(inquiry) -> bool:
    """Visita «por coordinar» (N14): la solicitud no está descartada y su cita
    activa no tiene fecha (el cliente dijo que ningún horario le servía, no
    había franjas o no eligió), o no tiene cita. Se fija con «Agendar visita»
    (admin_panel:solicitud_agendar -> cita_editar)."""
    if inquiry.estado == 'descartado':
        return False
    cita = cita_activa(inquiry)
    return cita is None or (cita.fecha_hora is None and cita.estado != 'confirmada')


def cotizaciones(inquiry) -> list:
    resultado = []
    for apu in inquiry.apus.all():
        try:
            resultado.append(apu.quotation)
        except ObjectDoesNotExist:
            continue
    return resultado


TITULOS_PASOS = {
    'visita': 'Visita técnica',
    'apu': 'Armar APU',
    'enviar': 'Enviar cotización',
}
# Nombre corto de cada paso para la barra fija en pantallas angostas.
TITULOS_CORTOS = {'visita': 'Visita', 'apu': 'APU', 'enviar': 'Envío'}
# Pantalla del panel que corresponde a cada paso ("Estás aquí" en la barra).
PASO_DE_PAGINA = {'cita': 'visita', 'apu': 'apu', 'cotizacion': 'enviar'}


def calcular_flujo(inquiry) -> list[Paso]:
    cita = cita_activa(inquiry)
    apus = list(inquiry.apus.all())
    cots = cotizaciones(inquiry)
    t = TITULOS_PASOS

    if cita and cita.estado == 'confirmada':
        estado_visita, detalle_visita = HECHO, 'Visita confirmada con el cliente.'
    elif cita and cita.fecha_hora:
        estado_visita = EN_CURSO
        detalle_visita = ('El cliente ya tiene horario. Llámalo para confirmarlo (o cámbialo si no le sirve) '
                          'y confirma la visita; después avísale por WhatsApp o correo.')
    else:
        estado_visita = PENDIENTE
        detalle_visita = ('Elige el lunes y la hora de la visita. Cuando hables con el cliente, confírmala '
                          'y avísale por WhatsApp o correo.')

    pasos = [
        Paso('visita', t['visita'], estado_visita, detalle_visita),
        Paso('apu', t['apu'],
             HECHO if any(a.estado == 'completo' for a in apus) else (EN_CURSO if apus else PENDIENTE),
             'APU = Análisis de Precios Unitarios: el presupuesto interno con las cantidades reales '
             'medidas en la visita (materiales, mano de obra y recargos).'),
        Paso('enviar', t['enviar'],
             HECHO if any(q.estado == 'enviada' for q in cots) else (
                 EN_CURSO if any(q.estado in ('pendiente_aprobacion', 'aprobada') for q in cots) else PENDIENTE),
             'Desde el APU, «Revisar el PDF y enviar» genera el PDF y te lo muestra; al aprobarlo, le '
             'llega al cliente por correo.'),
    ]
    if inquiry.estado != 'descartado':
        for paso in pasos:
            if paso.estado != HECHO:
                paso.actual = True
                break
    return pasos


def siguiente_paso(pasos: list[Paso]) -> Paso | None:
    return next((p for p in pasos if p.actual), None)


# Claves en orden: las usa el inicio del panel y el filtro `?paso=` del
# listado de solicitudes.
CLAVES_PASOS = ('visita', 'apu', 'enviar')


def titulo_paso(clave: str) -> str:
    return TITULOS_PASOS[clave]

# Cuando el siguiente paso se hace en la MISMA pantalla donde se muestra el
# flujo (p. ej. "Confirmar visita" estando en la cita), un botón que lleva
# "a donde ya estás" confunde: en su lugar se explica qué hacer aquí.
INSTRUCCION_EN_PAGINA = {
    ('visita', 'cita'): 'Estás en la cita: elige el lunes y la hora de la visita y pulsa «Guardar cambios». '
                        'Cuando hables con el cliente, confírmala.',
    ('apu', 'apu'): 'Estás en el APU: el APU empieza vacío. Agrega las líneas con las cantidades medidas en '
                    'la visita (la referencia del chatbot se agrega con un clic, si te sirve) y marca los '
                    'recargos que apliquen. Cuando esté listo, usa «Revisar el PDF y enviar» (debajo del total).',
    ('enviar', 'apu'): 'Estás en el APU: revisa el total y usa «Revisar el PDF y enviar» (debajo del '
                       'total): te muestra el PDF antes de que le llegue al cliente.',
    ('enviar', 'cotizacion'): 'Estás en la cotización: revisa la vista previa del PDF y pulsa «Aprobar y '
                              'enviar». Si algo no cuadra, «Volver a editar el APU».',
}
INSTRUCCION_CONFIRMAR = ('Estás en la cita: si el horario le sirve al cliente, pulsa «Confirmar visita» y '
                         'luego avísale. Si no le sirve, elige otro horario y guarda.')
# Cotización aprobada cuyo correo no salió: el botón que queda es otro.
INSTRUCCION_REENVIAR = ('Estás en la cotización: ya está aprobada, pero el correo al cliente no salió. '
                        'Pulsa «Reenviar por correo» (en «Enviar al cliente»).')


def solicitudes_con_relaciones():
    """Queryset con todo lo que `calcular_flujo` necesita ya cargado (citas +
    APUs con su cotización): sin esto, cada solicitud haría varias queries."""
    return ProjectInquiry.objects.prefetch_related(
        'citas', Prefetch('apus', queryset=APU.objects.select_related('quotation')),
    )


def flujo_de_solicitud(inquiry_id, pagina: str) -> dict | None:
    """`contexto_flujo` a partir del id de la solicitud de origen de una
    cita, APU o cotización; None si no viene de una solicitud del chatbot."""
    if not inquiry_id:
        return None
    inquiry = solicitudes_con_relaciones().filter(pk=inquiry_id).first()
    return contexto_flujo(inquiry, pagina) if inquiry else None


def contexto_flujo(inquiry, pagina: str = 'solicitud') -> dict:
    """Todo lo que necesita `requests_mgmt/_flujo.html` para pintar el flujo
    de una solicitud y la acción de su siguiente paso. `pagina` es la
    pantalla donde se muestra ('solicitud', 'cita', 'apu' o 'cotizacion')."""
    pasos = calcular_flujo(inquiry)
    actual = siguiente_paso(pasos)
    apus = list(inquiry.apus.all())
    cots = cotizaciones(inquiry)
    con_cotizacion = {q.apu_id for q in cots}
    # Esperando aprobación, o aprobada con el correo fallido (una rechazada
    # no: su APU vuelve a borrador y el siguiente paso es corregirlo).
    por_enviar = next((q for q in cots if q.estado in ('pendiente_aprobacion', 'aprobada')), None)
    cita = cita_activa(inquiry)
    instruccion = INSTRUCCION_EN_PAGINA.get((actual.clave, pagina)) if actual else None
    if instruccion and actual.clave == 'visita' and cita and cita.fecha_hora:
        instruccion = INSTRUCCION_CONFIRMAR
    if instruccion and actual.clave == 'enviar' and por_enviar:
        if pagina == 'apu':
            instruccion = None  # ya hay cotización esperando: el botón lleva a ella
        elif por_enviar.estado == 'aprobada':
            instruccion = INSTRUCCION_REENVIAR
    apu_borrador = next((a for a in apus if a.estado == APU.Estado.BORRADOR), None)
    apu_para_cotizar = next(
        (a for a in apus if a.estado == APU.Estado.COMPLETO and a.pk not in con_cotizacion), None,
    )
    _destinos_de_pasos(pasos, inquiry, cita, apus, cots, apu_borrador, apu_para_cotizar, por_enviar)
    return {
        'solicitud': inquiry,
        'pasos': pasos,
        'paso_actual': actual,
        'numero_paso_actual': pasos.index(actual) + 1 if actual else None,
        'pagina': pagina,
        'paso_de_pagina': PASO_DE_PAGINA.get(pagina),
        'instruccion_en_pagina': instruccion,
        'cita': cita,
        'apu_borrador': apu_borrador,
        'apu_para_cotizar': apu_para_cotizar,
        'cotizacion_por_enviar': por_enviar,
        # Paso 1 terminado: la cita y la solicitud pliegan los datos de la
        # visita, que ya no son lo que hay que mirar.
        'visita_cerrada': pasos[0].estado == HECHO,
    }


def _destinos_de_pasos(pasos, inquiry, cita, apus, cots, apu_borrador, apu_para_cotizar, por_enviar) -> None:
    """A qué pantalla lleva cada paso de la barra fija (y cómo se llama esa
    pantalla), para que nunca haya un botón que no diga a dónde va."""
    visita, apu, enviar = pasos
    for paso in pasos:
        paso.titulo_corto = TITULOS_CORTOS[paso.clave]
    # Descartada: la barra sigue llevando a lo que ya existe (para
    # consultarlo), pero no a crear cita ni APU nuevos.
    descartada = inquiry.esta_descartada
    if cita:
        visita.url, visita.destino = reverse('admin_panel:cita_editar', args=[cita.pk]), 'la cita de la visita'
    elif descartada:
        visita.destino = 'solicitud descartada'
    else:
        visita.url, visita.destino = reverse('admin_panel:solicitud_agendar', args=[inquiry.pk]), 'crear la cita'
        visita.por_post = True

    ultimo_apu = apu_borrador or (max(apus, key=lambda a: a.pk) if apus else None)
    if ultimo_apu:
        apu.url, apu.destino = reverse('admin_panel:apu_detalle', args=[ultimo_apu.pk]), 'el APU'
    elif descartada:
        apu.destino = 'solicitud descartada'
    else:
        apu.url = reverse('admin_panel:apu_nuevo') + f'?solicitud={inquiry.pk}'
        apu.destino = 'crear el APU'

    cotizacion = por_enviar or (max(cots, key=lambda q: q.pk) if cots else None)
    if cotizacion and cotizacion.estado != 'rechazada':
        enviar.url = reverse('admin_panel:cotizacion_detalle', args=[cotizacion.pk])
        enviar.destino = f'la cotización {cotizacion.numero_cotizacion}'
    elif apu_para_cotizar:
        enviar.url, enviar.destino = reverse('admin_panel:apu_detalle', args=[apu_para_cotizar.pk]), 'el APU'
    else:
        enviar.destino = 'se habilita cuando el APU esté listo'


def conteo_por_paso(inquiries) -> dict:
    """{clave: cuántas solicitudes están detenidas en ese paso}. Las
    descartadas y las ya terminadas no cuentan en ninguno."""
    conteo = dict.fromkeys(CLAVES_PASOS, 0)
    for inquiry in inquiries:
        paso = siguiente_paso(calcular_flujo(inquiry))
        if paso:
            conteo[paso.clave] += 1
    return conteo
