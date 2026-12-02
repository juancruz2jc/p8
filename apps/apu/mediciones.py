# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/apu/mediciones.py
# -----------------------------------------------------------------------------
# TIPOS de medida de la visita (piso, paredes, recorrido...) y sus fórmulas.
# Tipo nuevo: agrégalo a TIPOS con sus campos y fórmula.
# =============================================================================
"""
Medidas reales tomadas en la visita técnica, por servicio del APU.

Cada servicio se mide distinto (un piso es largo × ancho; unas paredes son
largo × alto menos puertas y ventanas; una tubería es un recorrido), así que
no hay un solo juego de campos: hay TIPOS de medida, cada uno con sus campos
y su fórmula. Para cada servicio se propone el tipo más probable (ver
`tipo_sugerido`) y el admin lo puede cambiar; un mismo servicio puede tener
varias medidas ("Habitación 1", "Habitación 2", "Sala") que se suman.

El total medido de un servicio rellena la cantidad de los ítems del catálogo
que se cobran en esa misma unidad (ver apps/apu/views._contexto_selector).
Nada de esto es obligatorio: un servicio que se cotiza por unidades o que no
necesita medidas simplemente se deja sin ellas.
"""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from apps.apu.recomendaciones import palabras


@dataclass(frozen=True)
class Campo:
    clave: str
    etiqueta: str
    unidad: str
    opcional: bool = False
    entero: bool = False


# clave -> (título, unidad del resultado, campos, fórmula, ayuda)
TIPOS = {
    'superficie': {
        'titulo': 'Piso, techo o superficie', 'unidad': 'm2',
        'campos': (Campo('largo', 'Largo', 'm'), Campo('ancho', 'Ancho', 'm')),
        'formula': lambda v: v['largo'] * v['ancho'],
        'ayuda': 'Largo × ancho del espacio.',
    },
    'paredes': {
        'titulo': 'Paredes o muros', 'unidad': 'm2',
        'campos': (Campo('largo', 'Largo (suma de las paredes)', 'm'), Campo('alto', 'Alto', 'm'),
                   Campo('descontar', 'Descontar puertas y ventanas', 'm²', opcional=True)),
        'formula': lambda v: v['largo'] * v['alto'] - v.get('descontar', Decimal('0')),
        'ayuda': 'Largo total de las paredes × alto, menos los huecos de puertas y ventanas.',
    },
    'lineal': {
        'titulo': 'Recorrido o longitud', 'unidad': 'ml',
        'campos': (Campo('longitud', 'Longitud', 'm'),),
        'formula': lambda v: v['longitud'],
        'ayuda': 'Recorrido de la tubería, el cerramiento o el elemento lineal.',
    },
    'meson': {
        'titulo': 'Mesón', 'unidad': 'm2',
        'campos': (Campo('largo', 'Largo', 'm'), Campo('fondo', 'Fondo', 'm')),
        'formula': lambda v: v['largo'] * v['fondo'],
        'ayuda': 'Largo × fondo (en cocina el fondo suele ser 0,6 m).',
    },
    'vanos': {
        'titulo': 'Ventanas, puertas o muebles', 'unidad': 'm2',
        'campos': (Campo('ancho', 'Ancho', 'm'), Campo('alto', 'Alto', 'm'),
                   Campo('cantidad', 'Cuántos iguales', 'und', entero=True)),
        'formula': lambda v: v['ancho'] * v['alto'] * v['cantidad'],
        'ayuda': 'Ancho × alto de cada uno, por cuántos iguales hay.',
    },
    'volumen': {
        'titulo': 'Volumen (concreto, excavación, relleno)', 'unidad': 'm3',
        'campos': (Campo('largo', 'Largo', 'm'), Campo('ancho', 'Ancho', 'm'), Campo('profundidad', 'Alto o profundidad', 'm')),
        'formula': lambda v: v['largo'] * v['ancho'] * v['profundidad'],
        'ayuda': 'Largo × ancho × alto (o profundidad).',
    },
    'conteo': {
        'titulo': 'Cantidad de unidades', 'unidad': 'unidad',
        'campos': (Campo('cantidad', 'Cantidad', 'und', entero=True),),
        'formula': lambda v: v['cantidad'],
        'ayuda': 'Para lo que se cobra por unidad (aparatos, puntos, puertas…).',
    },
    'libre': {
        'titulo': 'Otra medida', 'unidad': None,  # la elige el admin
        'campos': (Campo('valor', 'Valor', ''),),
        'formula': lambda v: v['valor'],
        'ayuda': 'Cualquier otra medida, con la unidad que corresponda.',
    },
}
UNIDADES = {'m2': 'm²', 'ml': 'ml', 'm3': 'm³', 'unidad': 'und'}
UNIDADES_LIBRE = ('m2', 'ml', 'm3', 'unidad')

# Perfil de medidas del chatbot (apps/chatbot/engine/rules/medidas_ejemplo.py)
# -> tipo de medida del APU.
_POR_PERFIL = {
    'superficie': ('piso_interior', 'piso_antideslizante', 'piso_industrial', 'cielo_raso', 'lote',
                   'area_construida', 'placa', 'contrapiso', 'cubierta', 'rampa'),
    'paredes': ('pared_acabado', 'pared_humeda', 'pared_demolicion', 'muro_divisorio', 'fachada',
                'enchape_fachada', 'muro_mamposteria', 'muro_liviano', 'muro_contencion'),
    'lineal': ('tuberia_agua', 'tuberia_desague', 'red_hidraulica_obra', 'red_sanitaria_obra',
               'acometida_sanitaria', 'cerramiento'),
    'meson': ('meson',),
    'vanos': ('ventana', 'mueble'),
}
TIPO_POR_PERFIL = {perfil: tipo for tipo, perfiles in _POR_PERFIL.items() for perfil in perfiles}

# Para servicios escritos a mano (sin perfil del chatbot): palabras -> tipo.
_POR_PALABRA = [
    ('volumen', 'cimentacion zapata excavacion relleno concreto viga columna'),
    ('meson', 'meson granito cuarzo marmol'),
    ('vanos', 'ventana puerta closet mueble'),
    ('lineal', 'tuberia tubo red cerramiento desague cable cableado'),
    ('paredes', 'pared muro estuco pintura repello pañete fachada drywall superboard mamposteria enchape'),
    ('superficie', 'piso ceramica porcelanato laminado cielo techo losa placa contrapiso terreno cubierta '
                   'nivelacion descapote rampa epoxico'),
    ('conteo', 'inodoro sanitario lavamanos ducha griferia calentador tomacorriente interruptor lampara'),
]
_POR_PALABRA = [(tipo, palabras(texto)) for tipo, texto in _POR_PALABRA]


def tipo_sugerido(servicio: str, detalle: dict | None = None) -> str | None:
    """El tipo de medida más probable para un servicio; None si no hay pista
    (el admin elige)."""
    if detalle:
        try:
            from apps.chatbot.engine.rules.medidas_ejemplo import PERFIL_POR_SERVICIO
        except ImportError:  # pragma: no cover
            PERFIL_POR_SERVICIO = {}
        perfil = PERFIL_POR_SERVICIO.get((detalle.get('categoria'), detalle.get('servicio_id')))
        if perfil in TIPO_POR_PERFIL:
            return TIPO_POR_PERFIL[perfil]
        if (detalle.get('unidad_cobro') or '').startswith(('unidad', 'paquete')):
            return 'conteo'
    del_servicio = palabras(servicio)
    for tipo, claves in _POR_PALABRA:
        if claves & del_servicio:
            return tipo
    return None


def _numero(texto) -> Decimal | None:
    try:
        valor = Decimal(str(texto).strip().replace(',', '.'))
    except (InvalidOperation, ValueError):
        return None
    return valor if valor.is_finite() else None


def calcular(tipo: str, datos) -> tuple[dict, Decimal | None, str | None, dict]:
    """(valores, resultado, unidad, errores) a partir del POST. `errores`
    es {campo: mensaje}; si no está vacío, resultado es None."""
    definicion = TIPOS[tipo]
    valores, errores = {}, {}
    for campo in definicion['campos']:
        crudo = (datos.get(campo.clave) or '').strip()
        if not crudo:
            if campo.opcional:
                continue
            errores[campo.clave] = 'Falta este dato.'
            continue
        numero = _numero(crudo)
        if numero is None or numero < 0 or (numero == 0 and not campo.opcional):
            errores[campo.clave] = 'Escribe un número mayor que 0.'
        elif campo.entero and numero % 1:
            errores[campo.clave] = 'Debe ser un número entero.'
        else:
            valores[campo.clave] = numero
    unidad = definicion['unidad']
    if tipo == 'libre':
        unidad = datos.get('unidad') if datos.get('unidad') in UNIDADES_LIBRE else None
        if not unidad:
            errores['unidad'] = 'Elige la unidad.'
        nombre = (datos.get('nombre') or '').strip()
        if not nombre:
            errores['nombre'] = 'Ponle un nombre a la medida.'
        valores['nombre'] = nombre[:60]
    if errores:
        return valores, None, unidad, errores
    resultado = definicion['formula'](valores).quantize(Decimal('0.01'))
    if resultado <= 0:
        return valores, None, unidad, {'descontar': 'Lo que se descuenta no puede ser mayor que el total.'}
    return {k: str(v) if isinstance(v, Decimal) else v for k, v in valores.items()}, resultado, unidad, {}


def describir(medicion) -> str:
    """"4 × 3 m", "12 m × 2,4 m − 3 m²"… para mostrar cómo se calculó."""
    v = {k: (_numero(x) if k != 'nombre' else x) for k, x in (medicion.valores or {}).items()}

    def n(clave):
        return f"{v[clave].normalize():f}".replace('.', ',')
    t = medicion.tipo
    if t in ('superficie', 'meson'):
        segundo = 'ancho' if t == 'superficie' else 'fondo'
        return f'{n("largo")} × {n(segundo)} m'
    if t == 'paredes':
        texto = f'{n("largo")} × {n("alto")} m'
        return texto + (f' − {n("descontar")} m²' if v.get('descontar') else '')
    if t == 'lineal':
        return f'{n("longitud")} m'
    if t == 'vanos':
        return f'{n("cantidad")} × ({n("ancho")} × {n("alto")} m)'
    if t == 'volumen':
        return f'{n("largo")} × {n("ancho")} × {n("profundidad")} m'
    if t == 'conteo':
        return f'{n("cantidad")} und'
    return v.get('nombre') or 'Otra medida'
