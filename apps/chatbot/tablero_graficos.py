# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/tablero_graficos.py
# -----------------------------------------------------------------------------
# GRÁFICOS DEL TABLERO DE GESTIÓN: toma las métricas ya calculadas
# (apps/chatbot/tablero.py) y arma cada gráfico SVG con apps/core/
# graficos_svg.py. Aquí NO se calcula ninguna métrica: solo se da forma.
# - construir(...): dict `g` que pintan tablero.html, informe_semanal.html y
#   _tablero_metricas.html ({{ g.embudo }}, {{ g.area }}...).
# - tarjetas_sugerencias(): cada sugerencia con su número de casos y
#   "mini-evidencia" (cifras de su evidencia con nombre legible).
# - rangos_rapidos(): chips Hoy, 7 días, Semana y 30 días.
# Gráfico nuevo: agrega la entrada en construir() y píntala en la plantilla.
# =============================================================================
from datetime import timedelta

from django.utils import timezone
from django.utils.http import urlencode

from apps.core import graficos_svg as gs

from . import tablero as t
from .engine import quejas as q
from .models import ChatMessage

MAX_TIPOS_DONUT = 5

ETIQUETAS_EVIDENCIA = {
    'abandonos_paso': 'abandonos en ese paso', 'abandonos_total': 'abandonos en total',
    'porcentaje': '% del total', 'total_quejas': 'quejas del periodo', 'p50_ms': 'p50 (ms)',
    'p95_ms': 'p95 (ms)', 'pct_respaldo': '% de respaldo', 'respaldo': 'respuestas de respaldo',
    'respuestas': 'respuestas', 'descartes': 'descartes', 'pidieron_persona': 'pidieron una persona',
    'conversaciones': 'conversaciones',
}
CASOS = ('abandonos_paso', 'pidieron_persona', 'descartes', 'respaldo', 'total_quejas')


def _dias(serie: dict) -> tuple:
    cortas = [f'{d:%d/%m}' for d in serie['dias']]
    largas = [f'{t.DIAS_SEMANA[d.weekday()]} {d:%d/%m}' for d in serie['dias']]
    return cortas, largas


def _segundos(ms):
    return None if ms is None else round(ms / 1000, 1)


def _quejas_donut(m: dict, params_rango: str, tipo_activo: str) -> tuple:
    filas = sorted((f for f in m['quejas']['por_tipo'] if f['n']), key=lambda f: -f['n'])
    principales, resto = filas[:MAX_TIPOS_DONUT], filas[MAX_TIPOS_DONUT:]
    segmentos = []
    for i, f in enumerate(principales):
        variacion = f'{f["variacion"]:+.1f} %'.replace('.', ',') if f['variacion'] is not None else ''
        segmentos.append({'etiqueta': f['etiqueta'], 'valor': f['n'], 'clase': gs.SERIES[i],
                          'url': f'?{params_rango}&{urlencode({"tipo": f["tipo"]})}#t-quejas',
                          'activo': f['tipo'] == tipo_activo,
                          'detalle': f'{gs.numero(f["porcentaje"], 1)} %' + (f' · {variacion}' if variacion else '')})
    if resto:
        segmentos.append({'etiqueta': 'Otros tipos', 'valor': sum(f['n'] for f in resto), 'clase': 'pd-s6'})
    total = m['quejas']['total']
    return gs.donut(segmentos, 'Quejas por tipo', centro=gs.numero(total), centro_sub='quejas'), segmentos


def construir(m: dict, anterior: dict, serie: dict, actividad: dict, nube: dict, por_origen: dict,
              params_rango: str, filtros: dict, meta_p50_s: float) -> dict:
    cortas, largas = _dias(serie)
    e, og, ti = m['embudo'], m['origenes'], m['tiempos']
    g = {
        'spark_conversaciones': gs.sparkline(serie['conversaciones'], 'Conversaciones por día', largas, 'pd-s-claro'),
        'spark_solicitudes': gs.sparkline(serie['solicitudes'], 'Solicitudes por día', largas, 'pd-s2'),
        'spark_quejas': gs.sparkline(serie['quejas'], 'Quejas por día', largas, 'pd-s1'),
        'spark_persona': gs.sparkline(serie['persona'], 'Pidieron una persona por día', largas, 'pd-s3'),
        'anillo_abandono': gs.anillo(m['abandono']['tasa'], 'Abandonos sobre las conversaciones', clase='pd-aviso'),
        'medidor_p50': gs.medidor(_segundos(ti['p50']), meta_p50_s, 'Tiempo de respuesta p50', 's'),
        'anillo_respaldo': gs.anillo(og['pct_respaldo'], 'Respuestas de respaldo sobre el total', clase='pd-s3'),
        'anillo_contactos': gs.anillo(e['tasa_contacto'], 'Contactos directos sobre las conversaciones',
                                      clase='pd-s2'),
        'embudo': gs.embudo([{'nombre': f['nombre'], 'n': f['n']} for f in e['filas']], 'Embudo de conversión'),
        'abandono': gs.barras_h([{'etiqueta': f['etiqueta'], 'valor': f['n'],
                                  'texto': f"{f['n']} · {gs.numero(f['porcentaje'], 1)} %"}
                                 for f in m['abandono']['filas']], 'Abandono por paso', clase='pd-aviso',
                                ancho_valor=88),
        'area': gs.area([{'nombre': 'Conversaciones', 'valores': serie['conversaciones'], 'clase': 'pd-s1'},
                         {'nombre': 'Solicitudes', 'valores': serie['solicitudes'], 'clase': 'pd-s2'},
                         {'nombre': 'Quejas', 'valores': serie['quejas'], 'clase': 'pd-s3'}],
                        cortas, 'Conversaciones, solicitudes y quejas por día', etiquetas_largas=largas),
        'calor': gs.mapa_calor(actividad['matriz'], actividad['filas'], actividad['columnas'],
                               'Mensajes de clientes por día de la semana y hora'),
    }
    # Origen de las respuestas (lo que no tiene origen guardado va aparte).
    nube_n = por_origen.get(ChatMessage.Origen.LLM_NUBE, 0)
    local_n = por_origen.get(ChatMessage.Origen.LLM_LOCAL, 0)
    otros = max(0, og['total'] - og['reglas'] - nube_n - local_n - og['respaldo'])
    segmentos = [{'etiqueta': 'Reglas', 'valor': og['reglas'], 'clase': 'pd-s3'},
                 {'etiqueta': 'Modelo (nube)', 'valor': nube_n, 'clase': 'pd-s1'},
                 {'etiqueta': 'Modelo local', 'valor': local_n, 'clase': 'pd-s2'},
                 {'etiqueta': 'Respaldo', 'valor': og['respaldo'], 'clase': 'pd-s5'}]
    if otros:
        segmentos.append({'etiqueta': 'Sin origen guardado', 'valor': otros, 'clase': 'pd-s6'})
    g['origen'] = gs.barras_apiladas([{'segmentos': segmentos}], 'Origen de las respuestas')
    g['descartes'] = gs.barras_h([{'etiqueta': d['motivo_descarte'], 'valor': d['n']}
                                  for d in og['motivos_descarte']], 'Descartes del validador por motivo',
                                 clase='pd-s3')
    g['tiempos_origen'] = gs.barras_h(
        [{'etiqueta': f['etiqueta'], 'valor': f['p95'],
          'texto': f"p50 {gs.numero(_segundos(f['p50']), 1)} · p95 {gs.numero(_segundos(f['p95']), 1)} s"}
         for f in ti['por_origen']], 'Tiempo p95 por origen', clase='pd-s2', intensidad=False, ancho_valor=132)
    g['nube'] = gs.anillo(nube['pct_promedio'], 'Consumo diario promedio de la nube frente al cupo', clase='pd-s1')
    # Quejas
    g['quejas_donut'], g['quejas_segmentos'] = _quejas_donut(m, params_rango, filtros.get('tipo', ''))
    g['quejas_tendencia'] = [
        {'tipo': f['tipo'], 'etiqueta': f['etiqueta'], 'n': f['n'], 'variacion': f['variacion'],
         'anterior': f['anterior'], 'grafico': gs.mini_barras([p['n'] for p in f['serie']], f'Tendencia de «{f["etiqueta"]}»',
                                                               m['quejas']['periodos'], 'pd-s1')}
        for f in m['quejas']['por_tipo']]
    # Clientes
    dist = m['distribucion']
    g['perfiles'] = gs.barras_apiladas([{'segmentos': [{'etiqueta': f['etiqueta'], 'valor': f['n']}
                                                       for f in dist['perfiles']]}], 'Solicitudes por tipo de cliente')
    g['prioridades'] = gs.barras_apiladas(
        [{'segmentos': [{'etiqueta': f['etiqueta'], 'valor': f['n'], 'clase': c}
                        for f, c in zip(dist['prioridades'], ('pd-s1', 'pd-s5', 'pd-s3', 'pd-s2'))]}],
        'Solicitudes por prioridad estratégica')
    g['datos_rechazados'] = gs.barras_h([{'etiqueta': f['etiqueta'], 'valor': f['rechazados'],
                                          'texto': f"{f['rechazados']} de {f['n']}"} for f in m['datos_rechazados']],
                                        'Datos rechazados por el validador', clase='pd-s1', ancho_valor=72)
    return g


def _campo(objeto, nombre, defecto=None):
    return objeto.get(nombre, defecto) if isinstance(objeto, dict) else getattr(objeto, nombre, defecto)


def tarjetas_sugerencias(sugerencias) -> list:
    tarjetas = []
    for s in sugerencias:
        evidencia = _campo(s, 'evidencia') or {}
        chips = [{'etiqueta': ETIQUETAS_EVIDENCIA[k], 'valor': v} for k, v in evidencia.items()
                 if k in ETIQUETAS_EVIDENCIA and isinstance(v, (int, float)) and not isinstance(v, bool)][:3]
        casos = next((evidencia[k] for k in CASOS if isinstance(evidencia.get(k), (int, float))), None)
        if casos is None:
            for clave, campo in (('preguntas', 'veces'), ('trabajos', 'veces'), ('tipos', 'n'), ('campos', 'rechazados')):
                if isinstance(evidencia.get(clave), list):
                    casos = sum(int(x.get(campo) or 0) for x in evidencia[clave] if isinstance(x, dict))
                    break
        if casos is None:
            casos = len(evidencia.get('ejemplos') or [])
        tarjetas.append({'obj': s, 'casos': casos, 'chips': chips})
    return tarjetas


def rangos_rapidos(rango: t.Rango, hoy=None) -> list:
    hoy = hoy or timezone.localdate()
    opciones = [
        ('Hoy', t.Rango(hoy, hoy), {'desde': hoy, 'hasta': hoy}),
        ('7 días', t.Rango(hoy - timedelta(days=6), hoy), {'desde': hoy - timedelta(days=6), 'hasta': hoy}),
        ('Semana', t.Rango.semana(hoy), {'semana': t.lunes_de(hoy)}),
        ('30 días', t.Rango(hoy - timedelta(days=29), hoy), {'desde': hoy - timedelta(days=29), 'hasta': hoy}),
    ]
    return [{'etiqueta': e, 'params': urlencode({k: v.isoformat() for k, v in p.items()}), 'activo': r == rango}
            for e, r, p in opciones]


def etiqueta_nivel(nivel: str) -> str:
    return {q.ALTO: 'pd-nivel--alto', q.MEDIO: 'pd-nivel--medio'}.get(nivel, 'pd-nivel--bajo')
