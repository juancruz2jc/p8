# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/graficos_svg.py
# -----------------------------------------------------------------------------
# GRÁFICOS DEL PANEL EN SVG, generados en el servidor y sin dependencias.
# Catálogo y ejemplos: docs/panel_diseno.md. Etiquetas de plantilla:
# apps/core/templatetags/graficos.py ({% load graficos %}).
# - Cada función devuelve una <figure> lista para pintar (SafeString): el
#   SVG (role="img" con aria-label), una tabla oculta (.sr-only) con los
#   mismos datos para lectores de pantalla y, si aplica, la leyenda.
# - Sin datos (lista vacía, todo en cero o None) devuelven el estado vacío
#   ("Aún no hay datos en este periodo."); nunca dividen por cero.
# - Colores: solo clases (pd-s1 a pd-s6, pd-ok, pd-aviso, pd-peligro...)
#   definidas en static/css/panel_design.css; aquí no hay colores fijos.
# - Tooltip: cada marca lleva <title> y data-tip (lo muestra
#   static/js/panel_graficos.js). Animación de entrada: clase pd-anim
#   (CSS; se apaga con prefers-reduced-motion).
# - Todo texto que entra se escapa (html.escape).
# Probar: python manage.py test apps.core.test_graficos_svg
# =============================================================================
"""Gráficos SVG del panel (sparkline, área, donut, anillo, medidor, barras,
barras apiladas, embudo y mapa de calor)."""

import math
from decimal import ROUND_HALF_UP, Decimal
from html import escape
from typing import Iterable, Optional, Sequence

from django.utils.safestring import SafeString, mark_safe

VACIO = 'Aún no hay datos en este periodo.'
SERIES = ('pd-s1', 'pd-s2', 'pd-s3', 'pd-s4', 'pd-s5', 'pd-s6')


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------
def _e(texto) -> str:
    return escape(str(texto if texto is not None else ''), quote=True)


def _f(x: float) -> str:
    """Coordenada corta (1 decimal, sin ceros de sobra)."""
    return f'{x:.1f}'.rstrip('0').rstrip('.') if x != int(x) else str(int(x))


def numero(valor, decimales: int = 0) -> str:
    """Número a la colombiana: 1.234 y 12,5."""
    if valor is None:
        return '—'
    try:
        valor = float(valor)
    except (TypeError, ValueError):
        return str(valor)
    if not math.isfinite(valor):
        return '—'
    # Redondeo comercial (2,15 -> 2,2), no el del binario (2,1).
    redondo = Decimal(repr(valor)).quantize(Decimal(1).scaleb(-decimales), ROUND_HALF_UP)
    if decimales == 0 or redondo == redondo.to_integral_value():
        return f'{int(redondo):,}'.replace(',', '.')
    entero, _, dec = f'{redondo:,}'.partition('.')
    return f"{entero.replace(',', '.')},{dec}"


def _limpios(valores: Iterable) -> list:
    salida = []
    for v in valores or []:
        try:
            salida.append(max(0.0, float(v or 0)))
        except (TypeError, ValueError):
            salida.append(0.0)
    return salida


def escala(maximo: float, marcas: int = 4, enteros: bool = False) -> tuple:
    """(tope, paso) "redondos" para un eje que empieza en 0. Con `enteros`
    (conteos) el paso nunca baja de 1."""
    if enteros:
        marcas = max(1, min(marcas, math.ceil(maximo or 0)))
    if not maximo or maximo <= 0:
        return 1.0, 0.25 if marcas == 4 else 1.0 / marcas
    bruto = maximo / marcas
    potencia = 10 ** math.floor(math.log10(bruto))
    for m in (1, 2, 2.5, 5, 10):
        paso = m * potencia
        if paso * marcas >= maximo:
            break
    if (enteros or maximo >= marcas) and paso < 1:
        paso = 1.0
    return paso * marcas, paso


def _svg(ancho: int, alto: int, titulo: str, cuerpo: str, clase: str = '', decorativo: bool = False) -> str:
    rol = 'aria-hidden="true"' if decorativo else f'role="img" aria-label="{_e(titulo)}"'
    return (f'<svg class="pd-svg pd-anim {clase}" viewBox="0 0 {ancho} {alto}" {rol} focusable="false" '
            f'xmlns="http://www.w3.org/2000/svg" preserveAspectRatio="xMidYMid meet">'
            f'{"" if decorativo else f"<title>{_e(titulo)}</title>"}{cuerpo}</svg>')


def _tabla(titulo: str, encabezados: Sequence, filas: Iterable[Sequence]) -> str:
    th = ''.join(f'<th scope="col">{_e(h)}</th>' for h in encabezados)
    tr = ''.join('<tr>' + ''.join(f'<td>{_e(c)}</td>' for c in fila) + '</tr>' for fila in filas)
    # El .sr-only va en un <div>: una <table> no se encoge por debajo de su
    # contenido y, oculta, igual desbordaba la página a lo ancho en el celular.
    return (f'<div class="sr-only"><table><caption>{_e(titulo)}</caption><thead><tr>{th}</tr></thead>'
            f'<tbody>{tr}</tbody></table></div>')


def _figura(contenido: str, clase: str = '') -> SafeString:
    return mark_safe(f'<figure class="pd-figura {clase}">{contenido}</figure>')


def _tip(texto: str) -> str:
    return f' data-tip="{_e(texto)}"'


def leyenda(items: Iterable[dict]) -> str:
    """<ul> de la leyenda: [{'etiqueta', 'clase', 'valor'?, 'url'?, 'detalle'?}]."""
    lis = []
    for i in items:
        marca = f'<span class="pd-leyenda-marca {i.get("clase", "pd-s1")}" aria-hidden="true"></span>'
        valor = f'<strong>{_e(i["valor"])}</strong>' if i.get('valor') not in (None, '') else ''
        detalle = f'<span class="pd-leyenda-detalle">{_e(i["detalle"])}</span>' if i.get('detalle') else ''
        texto = f'{marca}<span class="pd-leyenda-texto">{_e(i["etiqueta"])}</span>{valor}{detalle}'
        if i.get('url'):
            actual = ' aria-current="true"' if i.get('activo') else ''
            texto = f'<a href="{_e(i["url"])}" class="pd-leyenda-enlace"{actual}>{texto}</a>'
        lis.append(f'<li>{texto}</li>')
    return f'<ul class="pd-leyenda">{"".join(lis)}</ul>' if lis else ''


def vacio(titulo: str = '', texto: str = VACIO, compacto: bool = False) -> SafeString:
    """Estado vacío ilustrado (un gráfico sin barras) con su texto."""
    dibujo = ('<svg class="pd-vacio-dibujo" viewBox="0 0 64 40" aria-hidden="true" focusable="false">'
              '<rect x="4" y="22" width="10" height="14" rx="2"/><rect x="20" y="14" width="10" height="22" rx="2"/>'
              '<rect x="36" y="26" width="10" height="10" rx="2"/><rect x="52" y="8" width="8" height="28" rx="2"/>'
              '<line x1="0" y1="38" x2="64" y2="38"/></svg>')
    etiqueta = f'{titulo}: {texto}' if titulo else texto
    clase = 'pd-vacio pd-vacio--compacto' if compacto else 'pd-vacio'
    return mark_safe(f'<div class="{clase}" role="img" aria-label="{_e(etiqueta)}">{"" if compacto else dibujo}'
                     f'<p>{_e(texto)}</p></div>')


def _polar(cx: float, cy: float, r: float, grados: float) -> tuple:
    rad = math.radians(grados)
    return cx + r * math.cos(rad), cy - r * math.sin(rad)


def _arco(cx: float, cy: float, r: float, desde: float, hasta: float) -> str:
    """Arco (sentido horario en pantalla) de `desde` a `hasta` grados, con
    0° a la derecha y 90° arriba (desde > hasta)."""
    x0, y0 = _polar(cx, cy, r, desde)
    x1, y1 = _polar(cx, cy, r, hasta)
    grande = 1 if abs(desde - hasta) > 180 else 0
    return f'M{_f(x0)} {_f(y0)} A{_f(r)} {_f(r)} 0 {grande} 1 {_f(x1)} {_f(y1)}'


# ---------------------------------------------------------------------------
# Sparkline y mini barras
# ---------------------------------------------------------------------------
def sparkline(valores, titulo: str = 'Tendencia', etiquetas: Optional[Sequence] = None, clase: str = 'pd-s1',
              ancho: int = 120, alto: int = 36) -> SafeString:
    v = _limpios(valores)
    if not v:
        return vacio(titulo, '—', compacto=True)
    m, pad = max(v) or 1.0, 3.0
    n = len(v)
    xs = [ancho / 2] if n == 1 else [pad + i * (ancho - 2 * pad) / (n - 1) for i in range(n)]
    ys = [alto - pad - (x / m) * (alto - 2 * pad) for x in v]
    puntos = ' '.join(f'{_f(x)},{_f(y)}' for x, y in zip(xs, ys))
    etiquetas = list(etiquetas or [str(i + 1) for i in range(n)])
    cuerpo = ''
    if n > 1:
        area = f'M{_f(xs[0])} {alto - pad} L' + ' L'.join(f'{_f(x)} {_f(y)}' for x, y in zip(xs, ys)) + \
               f' L{_f(xs[-1])} {alto - pad} Z'
        cuerpo += f'<path class="pd-area {clase}" d="{area}"/><polyline class="pd-linea {clase}" points="{puntos}"/>'
    ultimo = f'{etiquetas[-1]}: {numero(v[-1])}'
    cuerpo += (f'<circle class="pd-punto {clase}" cx="{_f(xs[-1])}" cy="{_f(ys[-1])}" r="3"{_tip(ultimo)}>'
               f'<title>{_e(ultimo)}</title></circle>')
    resumen = f'{titulo}: ' + ', '.join(numero(x) for x in v)
    return _figura(_svg(ancho, alto, resumen, cuerpo, 'pd-sparkline')
                   + _tabla(titulo, ('Periodo', 'Valor'), zip(etiquetas, (numero(x) for x in v))), 'pd-figura--mini')


def mini_barras(valores, titulo: str = 'Tendencia', etiquetas: Optional[Sequence] = None, clase: str = 'pd-s1',
                ancho: int = 72, alto: int = 24) -> SafeString:
    v = _limpios(valores)
    if not v:
        return vacio(titulo, '—', compacto=True)
    m, n = max(v) or 1.0, len(v)
    paso = ancho / n
    etiquetas = list(etiquetas or [str(i + 1) for i in range(n)])
    cuerpo = ''
    for i, x in enumerate(v):
        h = max(1.0, (x / m) * (alto - 2))
        tip = f'{etiquetas[i]}: {numero(x)}'
        cuerpo += (f'<rect class="pd-barra {clase}" x="{_f(i * paso + 1)}" y="{_f(alto - h)}" width="{_f(max(1, paso - 2))}" '
                   f'height="{_f(h)}" rx="1"{_tip(tip)}><title>{_e(tip)}</title></rect>')
    resumen = f'{titulo}: ' + ', '.join(numero(x) for x in v)
    return _figura(_svg(ancho, alto, resumen, cuerpo, 'pd-minibarras')
                   + _tabla(titulo, ('Periodo', 'Valor'), zip(etiquetas, (numero(x) for x in v))), 'pd-figura--mini')


# ---------------------------------------------------------------------------
# Área / líneas con ejes
# ---------------------------------------------------------------------------
def area(series: Sequence[dict], etiquetas: Sequence, titulo: str, ancho: int = 640, alto: int = 240,
         etiquetas_largas: Optional[Sequence] = None) -> SafeString:
    """series = [{'nombre', 'valores', 'clase'?}]; la primera se rellena."""
    etiquetas = list(etiquetas or [])
    datos = [(s.get('nombre', f'Serie {i + 1}'), _limpios(s.get('valores')), s.get('clase', SERIES[i % 6]))
             for i, s in enumerate(series or [])]
    n = len(etiquetas)
    if not n or not datos or not any(any(v) for _, v, _ in datos):
        return vacio(titulo)
    izq, der, arr, aba = 36, 10, 10, 26
    w, h = ancho - izq - der, alto - arr - aba
    todos = [x for _, v, _ in datos for x in v]
    tope, paso = escala(max(todos), enteros=all(float(x).is_integer() for x in todos))
    x = (lambda i: izq + w / 2) if n == 1 else (lambda i: izq + i * w / (n - 1))
    y = lambda val: arr + h - (val / tope) * h  # noqa: E731
    cuerpo = '<g class="pd-rejilla">'
    marca = 0.0
    while marca <= tope + 1e-9:
        yy = y(marca)
        cuerpo += (f'<line x1="{izq}" y1="{_f(yy)}" x2="{ancho - der}" y2="{_f(yy)}"/>'
                   f'<text class="pd-etq" x="{izq - 6}" y="{_f(yy + 4)}" text-anchor="end">{numero(marca, 1)}</text>')
        marca += paso
    cuerpo += '</g><g class="pd-eje-x">'
    cada = max(1, math.ceil(n / 7))
    for i in range(0, n, cada):
        cuerpo += f'<text class="pd-etq" x="{_f(x(i))}" y="{alto - 8}" text-anchor="middle">{_e(etiquetas[i])}</text>'
    cuerpo += '</g>'
    for k, (nombre, v, clase) in enumerate(datos):
        v = (v + [0.0] * n)[:n]
        pts = [(x(i), y(val)) for i, val in enumerate(v)]
        if n > 1:
            if k == 0:
                d = f'M{_f(pts[0][0])} {_f(y(0))} L' + ' L'.join(f'{_f(a)} {_f(b)}' for a, b in pts) + \
                    f' L{_f(pts[-1][0])} {_f(y(0))} Z'
                cuerpo += f'<path class="pd-area {clase}" d="{d}"/>'
            cuerpo += (f'<polyline class="pd-linea pd-linea-{k + 1} {clase}" '
                       f'points="{" ".join(f"{_f(a)},{_f(b)}" for a, b in pts)}"/>')
        else:
            cuerpo += f'<circle class="pd-punto {clase}" cx="{_f(pts[0][0])}" cy="{_f(pts[0][1])}" r="4"/>'
    # Bandas invisibles por día: un solo tooltip con todas las series.
    largas = list(etiquetas_largas or etiquetas)
    ancho_banda = w if n == 1 else w / (n - 1)
    for i in range(n):
        tip = f'{largas[i]} — ' + ' · '.join(f'{nombre}: {numero((v + [0.0] * n)[i])}' for nombre, v, _ in datos)
        bx = max(izq, x(i) - ancho_banda / 2)
        bw = min(ancho - der, x(i) + ancho_banda / 2) - bx
        cuerpo += (f'<rect class="pd-banda" x="{_f(bx)}" y="{arr}" width="{_f(bw)}" height="{h}"{_tip(tip)}>'
                   f'<title>{_e(tip)}</title></rect>')
    totales = ', '.join(f'{nombre} {numero(sum(v))}' for nombre, v, _ in datos)
    filas = [[largas[i]] + [numero((v + [0.0] * n)[i]) for _, v, _ in datos] for i in range(n)]
    return _figura(_svg(ancho, alto, f'{titulo}. Totales: {totales}', cuerpo, 'pd-area-grafico')
                   + leyenda({'etiqueta': nombre, 'clase': clase, 'valor': numero(sum(v)),
                              'detalle': f'línea {k + 1}'} for k, (nombre, v, clase) in enumerate(datos))
                   + _tabla(titulo, ['Día'] + [d[0] for d in datos], filas))


# ---------------------------------------------------------------------------
# Donut, anillo y medidor
# ---------------------------------------------------------------------------
def donut(segmentos: Sequence[dict], titulo: str, centro: str = '', centro_sub: str = '',
          con_leyenda: bool = True, texto_vacio: str = VACIO) -> SafeString:
    """segmentos = [{'etiqueta', 'valor', 'clase'?, 'url'?, 'detalle'?, 'activo'?}]."""
    segs = [dict(s, valor=_limpios([s.get('valor')])[0]) for s in segmentos or []]
    total = sum(s['valor'] for s in segs)
    if not total:
        return vacio(titulo, texto_vacio)
    r, grosor, c = 52.0, 16.0, 2 * math.pi * 52.0
    cuerpo = f'<circle class="pd-pista" cx="70" cy="70" r="{_f(r)}" stroke-width="{_f(grosor)}"/>'
    cuerpo += '<g transform="rotate(-90 70 70)">'
    acumulado = 0.0
    for i, s in enumerate(segs):
        s.setdefault('clase', SERIES[i % 6])
        if not s['valor']:
            continue
        largo = c * s['valor'] / total
        pct = numero(100 * s['valor'] / total, 1)
        tip = f"{s['etiqueta']}: {numero(s['valor'])} ({pct} %)"
        separacion = 1.5 if len([x for x in segs if x['valor']]) > 1 else 0
        arco = (f'<circle class="pd-segmento {s["clase"]}" cx="70" cy="70" r="{_f(r)}" fill="none" '
                f'stroke-width="{_f(grosor)}" stroke-dasharray="{_f(max(0.1, largo - separacion))} {_f(c)}" '
                f'stroke-dashoffset="{_f(-acumulado)}"{_tip(tip)}><title>{_e(tip)}</title></circle>')
        if s.get('url'):
            arco = f'<a href="{_e(s["url"])}" tabindex="-1" aria-hidden="true">{arco}</a>'
        cuerpo += arco
        acumulado += largo
    cuerpo += '</g>'
    if centro:
        cuerpo += f'<text class="pd-centro" x="70" y="{72 if not centro_sub else 70}" text-anchor="middle">{_e(centro)}</text>'
    if centro_sub:
        cuerpo += f'<text class="pd-centro-sub" x="70" y="88" text-anchor="middle">{_e(centro_sub)}</text>'
    items = [{'etiqueta': s['etiqueta'], 'clase': s['clase'], 'valor': numero(s['valor']),
              'detalle': s.get('detalle') or f"{numero(100 * s['valor'] / total, 1)} %", 'url': s.get('url'),
              'activo': s.get('activo')} for s in segs]
    resumen = f'{titulo}: ' + ', '.join(f"{s['etiqueta']} {numero(s['valor'])}" for s in segs if s['valor'])
    return _figura(f'<div class="pd-donut">{_svg(140, 140, resumen, cuerpo, "pd-donut-svg")}'
                   f'{leyenda(items) if con_leyenda else ""}</div>'
                   + _tabla(titulo, ('Categoría', 'Valor', 'Porcentaje'),
                            ((s['etiqueta'], numero(s['valor']), f"{numero(100 * s['valor'] / total, 1)} %")
                             for s in segs)))


def anillo(porcentaje, titulo: str, centro: Optional[str] = None, clase: str = 'pd-s1',
           tamano: int = 96) -> SafeString:
    """Anillo de progreso con el porcentaje en el centro (None = sin dato)."""
    r, grosor = 38.0, 10.0
    c = 2 * math.pi * r
    cuerpo = f'<circle class="pd-pista" cx="50" cy="50" r="{_f(r)}" stroke-width="{_f(grosor)}"/>'
    if porcentaje is None:
        texto, resumen = centro or '—', f'{titulo}: sin datos'
    else:
        p = min(100.0, max(0.0, float(porcentaje)))
        texto = centro if centro is not None else f'{numero(porcentaje, 1)} %'
        resumen = f'{titulo}: {numero(porcentaje, 1)} %'
        if p:
            cuerpo += (f'<circle class="pd-segmento {clase}" cx="50" cy="50" r="{_f(r)}" fill="none" '
                       f'stroke-width="{_f(grosor)}" stroke-linecap="round" stroke-dasharray="{_f(c * p / 100)} {_f(c)}" '
                       f'transform="rotate(-90 50 50)"{_tip(resumen)}><title>{_e(resumen)}</title></circle>')
    cuerpo += f'<text class="pd-centro pd-centro--anillo" x="50" y="56" text-anchor="middle">{_e(texto)}</text>'
    svg = _svg(100, 100, resumen, cuerpo, 'pd-anillo').replace('<svg ', f'<svg width="{tamano}" height="{tamano}" ', 1)
    return _figura(svg, 'pd-figura--anillo')


anillo_progreso = anillo


def medidor(valor, meta, titulo: str, unidad: str = 's', maximo=None, menor_es_mejor: bool = True,
            decimales: int = 1) -> SafeString:
    """Medidor semicircular del valor contra una meta (marca en la meta)."""
    cx, cy, r, grosor = 100.0, 96.0, 78.0, 16.0
    cuerpo = f'<path class="pd-pista" d="{_arco(cx, cy, r, 180, 0)}" stroke-width="{_f(grosor)}" fill="none"/>'
    try:
        meta = float(meta) if meta is not None else None
    except (TypeError, ValueError):
        meta = None
    if valor is None:
        texto, resumen = '—', f'{titulo}: sin datos'
    else:
        valor = max(0.0, float(valor))
        tope = float(maximo or max((meta or 0) * 2, valor * 1.1, 1.0))
        fraccion = min(1.0, valor / tope) if tope else 0.0
        bueno = (valor <= meta) if (meta is not None and menor_es_mejor) else (
            valor >= meta if meta is not None else True)
        clase = 'pd-ok' if bueno else ('pd-aviso' if meta and valor <= meta * 1.5 else 'pd-peligro')
        texto = f'{numero(valor, decimales)} {unidad}'.strip()
        resumen = f'{titulo}: {texto}' + (f'; meta {numero(meta, decimales)} {unidad}' if meta is not None else '')
        if fraccion > 0:
            cuerpo += (f'<path class="pd-segmento {clase}" d="{_arco(cx, cy, r, 180, 180 - 180 * fraccion)}" '
                       f'stroke-width="{_f(grosor)}" fill="none" stroke-linecap="round"{_tip(resumen)}>'
                       f'<title>{_e(resumen)}</title></path>')
        if meta is not None and tope:
            angulo = 180 - 180 * min(1.0, meta / tope)
            x0, y0 = _polar(cx, cy, r - grosor / 2 - 4, angulo)
            x1, y1 = _polar(cx, cy, r + grosor / 2 + 4, angulo)
            cuerpo += (f'<line class="pd-meta" x1="{_f(x0)}" y1="{_f(y0)}" x2="{_f(x1)}" y2="{_f(y1)}"/>'
                       f'<text class="pd-etq" x="{_f(_polar(cx, cy, r + grosor + 8, angulo)[0])}" '
                       f'y="{_f(_polar(cx, cy, r + grosor + 8, angulo)[1])}" text-anchor="middle">meta</text>')
    cuerpo += f'<text class="pd-centro" x="{_f(cx)}" y="{_f(cy - 6)}" text-anchor="middle">{_e(texto)}</text>'
    return _figura(_svg(200, 108, resumen, cuerpo, 'pd-medidor'), 'pd-figura--medidor')


# ---------------------------------------------------------------------------
# Barras
# ---------------------------------------------------------------------------
def barras_h(filas: Sequence[dict], titulo: str, clase: str = 'pd-s1', intensidad: bool = True,
             ancho: int = 480, sufijo: str = '', ancho_valor: int = 64) -> SafeString:
    """filas = [{'etiqueta', 'valor', 'texto'? (lo que se lee a la derecha), 'url'?}]."""
    datos = [dict(f, valor=_limpios([f.get('valor')])[0]) for f in filas or []]
    if not datos or not any(f['valor'] for f in datos):
        return vacio(titulo)
    m = max(f['valor'] for f in datos) or 1.0
    alto_fila, col_etq, col_val = 30, 168, ancho_valor
    w = ancho - col_etq - col_val
    cuerpo = ''
    for i, f in enumerate(datos):
        y0 = i * alto_fila
        largo = max(2.0 if f['valor'] else 0.0, w * f['valor'] / m)
        opacidad = 0.45 + 0.55 * (f['valor'] / m) if intensidad else 1
        texto = f.get('texto') or f"{numero(f['valor'])}{sufijo}"
        tip = f"{f['etiqueta']}: {texto}"
        etq = f['etiqueta'] if len(str(f['etiqueta'])) <= 24 else str(f['etiqueta'])[:23] + '…'
        cuerpo += (f'<text class="pd-etq pd-etq--fila" x="{col_etq - 8}" y="{y0 + 19}" text-anchor="end">{_e(etq)}</text>'
                   f'<rect class="pd-pista-barra" x="{col_etq}" y="{y0 + 7}" width="{w}" height="16" rx="4"/>'
                   f'<rect class="pd-barra {clase}" x="{col_etq}" y="{y0 + 7}" width="{_f(largo)}" height="16" rx="4" '
                   f'fill-opacity="{opacidad:.2f}"{_tip(tip)}><title>{_e(tip)}</title></rect>'
                   f'<text class="pd-etq pd-etq--valor" x="{col_etq + w + 8}" y="{y0 + 19}">{_e(texto)}</text>')
    resumen = f'{titulo}: ' + ', '.join(f"{f['etiqueta']} {f.get('texto') or numero(f['valor'])}" for f in datos)
    return _figura(_svg(ancho, alto_fila * len(datos) + 4, resumen, cuerpo, 'pd-barras-h')
                   + _tabla(titulo, ('Categoría', 'Valor'),
                            ((f['etiqueta'], f.get('texto') or numero(f['valor'])) for f in datos)))


def barras_apiladas(filas: Sequence[dict], titulo: str, ancho: int = 480, con_leyenda: bool = True) -> SafeString:
    """filas = [{'etiqueta'?, 'segmentos': [{'etiqueta', 'valor', 'clase'?}]}]; cada fila al 100 %."""
    filas = [{'etiqueta': f.get('etiqueta', ''),
              'segmentos': [dict(s, valor=_limpios([s.get('valor')])[0]) for s in f.get('segmentos') or []]}
             for f in filas or []]
    if not filas or not any(s['valor'] for f in filas for s in f['segmentos']):
        return vacio(titulo)
    con_etq = any(f['etiqueta'] for f in filas)
    alto_fila = 44 if con_etq else 30
    cuerpo, tabla, nombres = '', [], {}
    for i, f in enumerate(filas):
        total = sum(s['valor'] for s in f['segmentos'])
        y0 = i * alto_fila + (16 if con_etq else 2)
        if con_etq:
            cuerpo += f'<text class="pd-etq pd-etq--fila" x="0" y="{y0 - 4}">{_e(f["etiqueta"])}</text>'
        cuerpo += f'<rect class="pd-pista-barra" x="0" y="{y0}" width="{ancho}" height="22" rx="6"/>'
        x = 0.0
        for k, s in enumerate(f['segmentos']):
            s.setdefault('clase', SERIES[k % 6])
            nombres.setdefault(s['etiqueta'], s['clase'])
            if not total or not s['valor']:
                continue
            largo = ancho * s['valor'] / total
            pct = 100 * s['valor'] / total
            tip = f"{f['etiqueta'] + ' — ' if f['etiqueta'] else ''}{s['etiqueta']}: {numero(s['valor'])} ({numero(pct, 1)} %)"
            cuerpo += (f'<rect class="pd-barra {s["clase"]}" x="{_f(x)}" y="{y0}" width="{_f(max(0.5, largo - 1))}" '
                       f'height="22"{_tip(tip)}><title>{_e(tip)}</title></rect>')
            if largo >= 44:
                cuerpo += (f'<text class="pd-etq pd-etq--dentro" x="{_f(x + largo / 2)}" y="{y0 + 15}" '
                           f'text-anchor="middle">{numero(pct, 0)} %</text>')
            x += largo
        tabla += [(f['etiqueta'] or titulo, s['etiqueta'], numero(s['valor']),
                   f"{numero(100 * s['valor'] / total, 1) if total else '0'} %") for s in f['segmentos']]
    totales = {}
    for f in filas:
        for s in f['segmentos']:
            totales[s['etiqueta']] = totales.get(s['etiqueta'], 0) + s['valor']
    suma = sum(totales.values())
    items = [{'etiqueta': e, 'clase': c, 'valor': numero(totales[e]),
              'detalle': f"{numero(100 * totales[e] / suma, 1)} %" if suma else ''} for e, c in nombres.items()]
    resumen = f'{titulo}: ' + ', '.join(f'{e} {numero(v)}' for e, v in totales.items())
    return _figura(_svg(ancho, alto_fila * len(filas) + 2, resumen, cuerpo, 'pd-apiladas')
                   + (leyenda(items) if con_leyenda else '')
                   + _tabla(titulo, ('Fila', 'Categoría', 'Valor', 'Porcentaje'), tabla))


def embudo(etapas: Sequence[dict], titulo: str, ancho: int = 480) -> SafeString:
    """etapas = [{'nombre', 'n'}]: barras centradas con el % de paso entre etapas."""
    datos = [{'nombre': e.get('nombre', ''), 'n': _limpios([e.get('n')])[0]} for e in etapas or []]
    if not datos or not any(d['n'] for d in datos):
        return vacio(titulo)
    m = max(d['n'] for d in datos) or 1.0
    col_etq, alto, hueco = 150, 30, 20
    w = ancho - col_etq
    centro = col_etq + w / 2
    cuerpo, filas = '', []
    for i, d in enumerate(datos):
        y0 = i * (alto + hueco)
        largo = max(6.0, w * d['n'] / m)
        paso = (100 * d['n'] / datos[i - 1]['n']) if i and datos[i - 1]['n'] else None
        tip = f"{d['nombre']}: {numero(d['n'])}" + (f' ({numero(paso, 1)} % de la etapa anterior)' if paso is not None else '')
        cuerpo += (f'<text class="pd-etq pd-etq--fila" x="{col_etq - 10}" y="{y0 + 13}" text-anchor="end">{_e(d["nombre"])}</text>'
                   f'<text class="pd-etq pd-etq--cifra" x="{col_etq - 10}" y="{y0 + 27}" text-anchor="end">{numero(d["n"])}</text>'
                   f'<rect class="pd-barra pd-embudo-{min(i + 1, 6)}" x="{_f(centro - largo / 2)}" y="{y0}" '
                   f'width="{_f(largo)}" height="{alto}" rx="6"{_tip(tip)}><title>{_e(tip)}</title></rect>')
        if i:
            yt = y0 - hueco / 2 + 4
            texto = f'↓ {numero(paso, 1)} %' if paso is not None else '↓ —'
            cuerpo += f'<text class="pd-etq pd-etq--paso" x="{_f(centro)}" y="{_f(yt)}" text-anchor="middle">{texto}</text>'
        filas.append((d['nombre'], numero(d['n']), f'{numero(paso, 1)} %' if paso is not None else '—'))
    resumen = f'{titulo}: ' + ', '.join(f"{d['nombre']} {numero(d['n'])}" for d in datos)
    alto_total = len(datos) * (alto + hueco) - hueco + 2
    return _figura(_svg(ancho, alto_total, resumen, cuerpo, 'pd-embudo')
                   + _tabla(titulo, ('Etapa', 'Cantidad', 'Paso desde la etapa anterior'), filas))


def mapa_calor(matriz: Sequence[Sequence], filas: Sequence, columnas: Sequence, titulo: str,
               clase: str = 'pd-s1', mostrar_cada: int = 3) -> SafeString:
    """matriz[fila][columna] (p. ej. 7 días x 24 horas)."""
    datos = [_limpios(f) for f in matriz or []]
    if not datos or not any(any(f) for f in datos):
        return vacio(titulo)
    m = max(max(f or [0]) for f in datos) or 1.0
    n_col = max(len(f) for f in datos)
    izq, arr, celda = 34, 16, 18
    ancho, alto = izq + n_col * celda, arr + len(datos) * celda
    cuerpo = ''
    for j in range(0, n_col, max(1, mostrar_cada)):
        cuerpo += (f'<text class="pd-etq" x="{_f(izq + j * celda + celda / 2)}" y="12" text-anchor="middle">'
                   f'{_e(columnas[j] if j < len(columnas) else j)}</text>')
    tabla = []
    for i, fila in enumerate(datos):
        nombre = filas[i] if i < len(filas) else str(i + 1)
        cuerpo += f'<text class="pd-etq" x="{izq - 5}" y="{arr + i * celda + 13}" text-anchor="end">{_e(nombre)}</text>'
        for j, v in enumerate(fila):
            col = columnas[j] if j < len(columnas) else str(j)
            tip = f'{nombre} {col}: {numero(v)}'
            if v:
                estilo = f'class="pd-celda {clase}" fill-opacity="{0.15 + 0.85 * v / m:.2f}"'
            else:
                estilo = 'class="pd-celda pd-celda--cero"'
            cuerpo += (f'<rect {estilo} x="{izq + j * celda + 1}" y="{arr + i * celda + 1}" width="{celda - 2}" '
                       f'height="{celda - 2}" rx="2.5"{_tip(tip)}><title>{_e(tip)}</title></rect>')
        tabla.append([nombre] + [numero(v) for v in fila])
    total = sum(sum(f) for f in datos)
    return _figura(_svg(ancho, alto, f'{titulo}: {numero(total)} en total; máximo {numero(m)} en una celda', cuerpo,
                        'pd-mapa-calor')
                   + '<div class="pd-escala" aria-hidden="true"><span>menos</span><i class="pd-escala-barra"></i>'
                     '<span>más</span></div>'
                   + _tabla(titulo, [''] + [str(c) for c in columnas[:n_col]], tabla))
