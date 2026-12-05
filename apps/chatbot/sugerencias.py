# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/sugerencias.py
# -----------------------------------------------------------------------------
# SUGERENCIAS SEMANALES del tablero de gestión, POR REGLAS (sin modelo).
# Cada regla (S1 a S8) devuelve, si se cumple, prioridad, evidencia con
# conteos, 2 o 3 ejemplos con enlace y una acción propuesta. Explicación y
# umbrales: docs/tablero_gestion.md.
# - Umbrales: UMBRALES (valores por defecto); se cambian sin tocar código con
#   TABLERO_UMBRALES en .env (JSON, p. ej. {"S5_p95_ms": 6000}).
# - generar(rango, metricas): calcula las reglas. Si el rango es una semana
#   (lunes a domingo) las guarda en SugerenciaSemanal, una por semana y
#   regla (idempotente): si ya existe y sigue "nueva" se actualiza la
#   evidencia; si el equipo ya la marcó (aplicada o descartada) no se toca.
# - Regla nueva: función _sN(...) y agrégala a REGLAS.
# Probar: python manage.py test apps.chatbot.test_tablero
# =============================================================================
"""Sugerencias semanales por reglas para el tablero de gestión."""

from typing import Optional

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from . import tablero as t
from .engine import quejas as q
from .models import ChatMessage, SugerenciaSemanal

UMBRALES = {
    'S1_pct_abandonos': 30, 'S1_min_conversaciones': 5,
    'S2_min_repeticiones': 3,
    'S3_min_repeticiones': 3,
    'S4_pct_del_total': 20, 'S4_pct_subida': 50, 'S4_min_quejas': 5,
    'S5_p95_ms': 8000, 'S5_pct_respaldo': 15, 'S5_min_respuestas': 10,
    'S6_pct_rechazo': 20, 'S6_min_intentos': 5,
    'S7_pct_descartes': 10, 'S7_min_respuestas': 10,
    'S8_pct_persona': 25, 'S8_min_conversaciones': 5,
}
ACCIONES = {
    'S1': 'Revisar la pregunta de ese paso o su explicación.',
    'S2': 'Candidatas a la FAQ: el dueño de p8 aprueba la respuesta de cada una.',
    'S3': 'Candidatos al léxico o al catálogo: los valida el dueño de p8.',
    'S4': 'Revisar las conversaciones de ese tipo de queja.',
    'S5': 'Revisar el modelo o el cupo de la nube.',
    'S6': 'Mejorar el texto de ayuda de ese campo.',
    'S7': 'Revisar las respuestas descartadas por el validador.',
    'S8': 'Revisar los motivos por los que piden una persona.',
}


def umbrales() -> dict:
    return {**UMBRALES, **(getattr(settings, 'TABLERO_UMBRALES', None) or {})}


def _ejemplos(sesiones, textos=None) -> list:
    ejemplos = []
    for i, sesion_id in enumerate(list(sesiones)[:3]):
        ejemplos.append({'sesion_id': sesion_id, 'texto': (textos or [''] * 3)[i] if textos else ''})
    return ejemplos


def _sugerencia(regla: str, prioridad: str, titulo: str, evidencia: dict, ejemplos: list) -> dict:
    return {'regla': regla, 'prioridad': prioridad, 'titulo': titulo, 'evidencia': {**evidencia, 'ejemplos': ejemplos},
            'accion': ACCIONES[regla], 'texto': f"{titulo} {ACCIONES[regla]}"}


# ---------------------------------------------------------------------------
# Reglas
# ---------------------------------------------------------------------------
def _s1(rango, m, u) -> Optional[dict]:
    ab = m['abandono']
    filas = [f for f in ab['filas'] if (f['porcentaje'] or 0) >= u['S1_pct_abandonos']
             and f['n'] >= u['S1_min_conversaciones']]
    if not filas:
        return None
    f = filas[0]
    return _sugerencia('S1', 'alta' if f['porcentaje'] >= 50 else 'media',
                       f"El paso «{f['etiqueta']}» concentra el {f['porcentaje']} % de los abandonos "
                       f"({f['n']} de {ab['total']}).",
                       {'paso': f['paso'], 'abandonos_paso': f['n'], 'abandonos_total': ab['total'],
                        'porcentaje': f['porcentaje']}, _ejemplos(f['sesiones']))


def mensajes_con_respaldo(rango) -> dict:
    """{texto normalizado: [(extracto, sesion_id), ...]} de los mensajes del
    cliente cuya respuesta fue de respaldo o descartada por el validador."""
    respuestas = (t.respuestas(rango)
                  .filter(t.Q(origen=ChatMessage.Origen.RESPALDO) | ~t.Q(motivo_descarte=''))
                  .values_list('session_id', 'timestamp'))
    marcadas: dict = {}
    for sesion_id, momento in respuestas:
        marcadas.setdefault(sesion_id, []).append(momento)
    grupos: dict = {}
    for sesion_id, momentos in marcadas.items():
        clientes = list(ChatMessage.objects.filter(session_id=sesion_id, role='user')
                        .order_by('timestamp', 'pk').values_list('timestamp', 'content', 'display_content'))
        for momento in momentos:
            previos = [c for c in clientes if c[0] <= momento]
            if not previos:
                continue
            _, contenido, visible = previos[-1]
            if (contenido or '').startswith('__'):
                continue
            clave = q.normalizar(visible or contenido)
            if clave:
                grupos.setdefault(clave, []).append((t.enmascarar(visible or contenido), sesion_id))
    return grupos


def _s2(rango, m, u) -> Optional[dict]:
    grupos = {k: v for k, v in mensajes_con_respaldo(rango).items() if len(v) >= u['S2_min_repeticiones']}
    if not grupos:
        return None
    orden = sorted(grupos.items(), key=lambda kv: -len(kv[1]))
    lista = [{'pregunta': v[0][0], 'veces': len(v)} for _, v in orden[:5]]
    primeros = orden[0][1]
    return _sugerencia('S2', 'media',
                       f"{len(grupos)} pregunta(s) cayeron en respaldo o descarte {u['S2_min_repeticiones']} o más "
                       f"veces (la más frecuente, {len(primeros)} veces: «{primeros[0][0]}»).",
                       {'preguntas': lista}, [{'sesion_id': s, 'texto': x} for x, s in primeros[:3]])


def trabajos_especiales(rango) -> dict:
    """{nombre normalizado: [(nombre, sesion_id), ...]}, uno por sesión."""
    grupos: dict = {}
    for sesion in t.conversaciones(rango):
        estado = sesion.intake_state or {}
        items = list(estado.get('servicios_acumulados') or []) + [estado.get('arbol_resultado') or {}]
        vistos = set()
        for item in items:
            if not (item or {}).get('personalizado'):
                continue
            nombre = item.get('nombre') or item.get('descripcion_cliente') or ''
            clave = q.normalizar(nombre)
            if clave and clave not in vistos:
                vistos.add(clave)
                grupos.setdefault(clave, []).append((t.enmascarar(nombre, t.nombres_de_sesion(sesion), 80), sesion.pk))
    return grupos


def _s3(rango, m, u) -> Optional[dict]:
    grupos = {k: v for k, v in trabajos_especiales(rango).items() if len(v) >= u['S3_min_repeticiones']}
    if not grupos:
        return None
    orden = sorted(grupos.items(), key=lambda kv: -len(kv[1]))
    lista = [{'trabajo': v[0][0], 'veces': len(v)} for _, v in orden[:5]]
    primeros = orden[0][1]
    return _sugerencia('S3', 'baja',
                       f"{len(grupos)} trabajo(s) especial(es) se pidieron {u['S3_min_repeticiones']} o más veces "
                       f"(«{primeros[0][0]}», {len(primeros)} veces).",
                       {'trabajos': lista}, [{'sesion_id': s, 'texto': x} for x, s in primeros[:3]])


def _s4(rango, m, u) -> Optional[dict]:
    qj = m['quejas']
    tipos = []
    for f in qj['por_tipo']:
        dominante = qj['total'] >= u['S4_min_quejas'] and (f['porcentaje'] or 0) >= u['S4_pct_del_total']
        sube = f['n'] >= u['S4_min_quejas'] and f['variacion'] is not None and f['variacion'] >= u['S4_pct_subida']
        if dominante or sube:
            tipos.append({'tipo': f['tipo'], 'etiqueta': f['etiqueta'], 'n': f['n'], 'anterior': f['anterior'],
                          'porcentaje': f['porcentaje'], 'variacion': f['variacion']})
    if not tipos:
        return None
    tipos.sort(key=lambda x: -x['n'])
    p = tipos[0]
    filas = t.ultimas_quejas(rango, tipo=p['tipo'], limite=3)
    variacion = f", {p['variacion']:+} % frente al periodo anterior" if p['variacion'] is not None else ''
    return _sugerencia('S4', 'alta' if p['tipo'] == q.RECLAMO_EMPRESA else 'media',
                       f"Quejas de tipo «{p['etiqueta']}»: {p['n']} ({p['porcentaje']} % del total{variacion}).",
                       {'tipos': tipos, 'total_quejas': qj['total']},
                       [{'sesion_id': f['sesion_id'], 'texto': f['extracto']} for f in filas])


def _s5(rango, m, u) -> Optional[dict]:
    ti, og = m['tiempos'], m['origenes']
    lento = ti['p95'] is not None and ti['n'] >= u['S5_min_respuestas'] and ti['p95'] > u['S5_p95_ms']
    respaldo = og['total'] >= u['S5_min_respuestas'] and (og['pct_respaldo'] or 0) > u['S5_pct_respaldo']
    if not (lento or respaldo):
        return None
    partes = []
    if lento:
        partes.append(f"p95 de {ti['p95']} ms (umbral {u['S5_p95_ms']} ms)")
    if respaldo:
        partes.append(f"{og['pct_respaldo']} % de respuestas de respaldo (umbral {u['S5_pct_respaldo']} %)")
    qs = t.respuestas(rango)
    qs = (qs.filter(origen=ChatMessage.Origen.RESPALDO) if respaldo and not lento
          else qs.exclude(duracion_ms=None).order_by('-duracion_ms'))
    sesiones = list(dict.fromkeys(qs.values_list('session_id', flat=True)[:50]))
    return _sugerencia('S5', 'alta', "Respuestas lentas o de respaldo: " + "; ".join(partes) + ".",
                       {'p95_ms': ti['p95'], 'p50_ms': ti['p50'], 'pct_respaldo': og['pct_respaldo'],
                        'respaldo': og['respaldo'], 'respuestas': og['total']}, _ejemplos(sesiones))


def _s6(rango, m, u) -> Optional[dict]:
    campos = [f for f in m['datos_rechazados'] if f['n'] >= u['S6_min_intentos']
              and (f['porcentaje'] or 0) >= u['S6_pct_rechazo']]
    if not campos:
        return None
    campos.sort(key=lambda f: -(f['porcentaje'] or 0))
    f = campos[0]
    sesiones = list(dict.fromkeys(ChatMessage.objects.filter(t.Q(timestamp__gte=rango.inicio, timestamp__lt=rango.fin),
                                                             campo_dato=f['campo'], dato_rechazado=True)
                                  .values_list('session_id', flat=True)[:50]))
    return _sugerencia('S6', 'media',
                       f"El dato «{f['etiqueta']}» se rechaza el {f['porcentaje']} % de las veces "
                       f"({f['rechazados']} de {f['n']}).", {'campos': campos}, _ejemplos(sesiones))


def _s7(rango, m, u) -> Optional[dict]:
    og = m['origenes']
    if og['total'] < u['S7_min_respuestas'] or (og['pct_descartes'] or 0) <= u['S7_pct_descartes']:
        return None
    sesiones = list(dict.fromkeys(t.respuestas(rango).exclude(motivo_descarte='').exclude(
        motivo_descarte=t.MOTIVO_EXCEPCION).exclude(motivo_descarte__startswith=t.MOTIVO_EXCEPCION + ':').values_list('session_id', flat=True)[:50]))
    return _sugerencia('S7', 'media',
                       f"El validador descartó el {og['pct_descartes']} % de las respuestas del modelo "
                       f"({og['descartes']} de {og['total']}).",
                       {'descartes': og['descartes'], 'respuestas': og['total'],
                        'motivos': og['motivos_descarte']}, _ejemplos(sesiones))


def _s8(rango, m, u) -> Optional[dict]:
    total = m['embudo']['conversaciones']
    p = m['persona']
    if total < u['S8_min_conversaciones'] or (p['porcentaje'] or 0) <= u['S8_pct_persona']:
        return None
    return _sugerencia('S8', 'media',
                       f"El {p['porcentaje']} % de las conversaciones pidió una persona ({p['n']} de {total}).",
                       {'pidieron_persona': p['n'], 'conversaciones': total, 'porcentaje': p['porcentaje']},
                       _ejemplos(p['sesiones']))


REGLAS = (('S1', _s1), ('S2', _s2), ('S3', _s3), ('S4', _s4), ('S5', _s5), ('S6', _s6), ('S7', _s7), ('S8', _s8))


def calcular(rango, metricas: Optional[dict] = None) -> list:
    """Las sugerencias que se cumplen en el rango (dicts, sin guardar)."""
    m = metricas or t.calcular(rango)
    u = umbrales()
    return [s for _, regla in REGLAS if (s := regla(rango, m, u))]


def generar(rango, metricas: Optional[dict] = None) -> list:
    """Calcula y, si el rango es una semana, guarda (idempotente por semana y
    regla). Devuelve las SugerenciaSemanal de la semana (también las que ya
    no se cumplen pero se guardaron antes) o, con un rango libre, los dicts."""
    calculadas = calcular(rango, metricas)
    if not rango.es_semana:
        return calculadas
    for s in calculadas:
        campos = {'prioridad': s['prioridad'], 'evidencia': s['evidencia'], 'texto': s['texto']}
        try:
            with transaction.atomic():
                obj, creada = SugerenciaSemanal.objects.get_or_create(semana=rango.desde, regla=s['regla'],
                                                                      defaults=campos)
        except IntegrityError:
            obj, creada = SugerenciaSemanal.objects.get(semana=rango.desde, regla=s['regla']), False
        if not creada and obj.estado == SugerenciaSemanal.Estado.NUEVA and (
                obj.evidencia != s['evidencia'] or obj.texto != s['texto'] or obj.prioridad != s['prioridad']):
            for k, v in campos.items():
                setattr(obj, k, v)
            obj.save(update_fields=[*campos, 'actualizada'])
    return list(SugerenciaSemanal.objects.filter(semana=rango.desde).order_by('regla'))


def marcar(sugerencia: SugerenciaSemanal, estado: str, usuario, nota: str = '') -> bool:
    if estado not in SugerenciaSemanal.Estado.values:
        return False
    sugerencia.estado = estado
    sugerencia.nota = (nota or '').strip()[:2000]
    sugerencia.usuario = usuario
    sugerencia.atendida_en = timezone.now() if estado != SugerenciaSemanal.Estado.NUEVA else None
    sugerencia.save(update_fields=['estado', 'nota', 'usuario', 'atendida_en', 'actualizada'])
    return True
