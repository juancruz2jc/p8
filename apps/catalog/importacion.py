# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/catalog/importacion.py
# -----------------------------------------------------------------------------
# Importación de catálogo por CSV (analizar y luego importar). Columna nueva:
# agrégala a COLUMNAS y a la plantilla CSV de PlantillaCatalogoCSVView.
# =============================================================================
"""
Importación masiva del catálogo desde un CSV, en dos pasos:

1. `analizar_csv`: lee y valida el archivo SIN guardar nada. Separa las filas
   en nuevas, duplicadas (ya hay un ítem con ese nombre, sin distinguir
   mayúsculas ni tildes de más/menos espacios) y con error (con el motivo).
2. `importar`: crea las nuevas y, de las duplicadas, actualiza solo las que
   el admin eligió; las filas con error nunca detienen a las demás.

Entre un paso y otro el resultado del análisis viaja en la sesión como
JSON (por eso las filas son dicts de str, no objetos).

Columnas (la primera fila son los encabezados, en cualquier orden):
    nombre, categoria, tipo, unidad_medida, precio_base   — obligatorias
    palabras_clave, activo                                 — opcionales
"""
import csv
import io
import re
import unicodedata
from decimal import Decimal, InvalidOperation

from django.db import transaction

from apps.catalog.models import CatalogItem, CategoriaItem

COLUMNAS_OBLIGATORIAS = ['nombre', 'categoria', 'tipo', 'unidad_medida', 'precio_base']
COLUMNAS_OPCIONALES = ['palabras_clave', 'activo']
MAX_BYTES = 2 * 1024 * 1024
MAX_FILAS = 5000
PRECIO_MAXIMO = Decimal('9999999999.99')  # max_digits=12, decimal_places=2

FILAS_EJEMPLO = [
    ['Pintura vinilo tipo 1 blanca', 'Pinturas', 'material', 'unidad', '85000', 'pintura, paredes', 'si'],
    ['Enchape de piso en cerámica', 'Pisos', 'mano_de_obra', 'm2', '28000', 'piso, ceramica', 'si'],
]


def normalizar(texto: str) -> str:
    """Clave para comparar nombres: sin tildes, minúsculas y espacios simples."""
    sin_tildes = unicodedata.normalize('NFKD', texto).encode('ascii', 'ignore').decode()
    return ' '.join(sin_tildes.lower().split())


def _opciones(choices) -> dict[str, str]:
    """{valor o etiqueta normalizados: valor}, para aceptar 'mano_de_obra',
    'Mano de obra' o 'm²' indistintamente."""
    mapa = {}
    for valor, etiqueta in choices:
        mapa[normalizar(valor)] = valor
        mapa[normalizar(str(etiqueta))] = valor
        mapa[normalizar(valor.replace('_', ' '))] = valor
    return mapa


TIPOS = _opciones(CatalogItem.TipoItem.choices)
UNIDADES = {**_opciones(CatalogItem.UnidadMedida.choices), 'm²': 'm2', 'm 2': 'm2', 'und': 'unidad', 'un': 'unidad'}
VERDADERO = {'si', 's', 'true', '1', 'x', 'activo', 'yes', 'y'}
FALSO = {'no', 'n', 'false', '0', 'inactivo'}


def parsear_precio(texto: str) -> Decimal:
    """Acepta los formatos que salen de Excel en Colombia: 45000, 45.000,
    $ 45.000, 45.000,50, 45000.5. Lanza ValueError si no es un número."""
    limpio = re.sub(r'[\s$]|COP', '', texto, flags=re.IGNORECASE)
    if not limpio or not re.fullmatch(r'[\d.,]+', limpio):
        raise ValueError
    if ',' in limpio and '.' in limpio:
        # El separador que va de último es el decimal.
        if limpio.rfind(',') > limpio.rfind('.'):
            limpio = limpio.replace('.', '').replace(',', '.')
        else:
            limpio = limpio.replace(',', '')
    elif ',' in limpio:
        partes = limpio.split(',')
        limpio = limpio.replace(',', '.') if len(partes) == 2 and len(partes[1]) <= 2 else limpio.replace(',', '')
    elif limpio.count('.') > 1 or re.fullmatch(r'\d{1,3}\.\d{3}', limpio):
        limpio = limpio.replace('.', '')  # 45.000 / 1.250.000 = miles
    try:
        return Decimal(limpio).quantize(Decimal('0.01'))
    except InvalidOperation:
        raise ValueError


def _leer_texto(contenido: bytes) -> str:
    for codificacion in ('utf-8-sig', 'cp1252'):
        try:
            return contenido.decode(codificacion)
        except UnicodeDecodeError:
            continue
    raise ValueError('No se pudo leer el archivo: guárdalo como CSV UTF-8.')


def _validar_fila(fila: dict) -> tuple[dict, list[str]]:
    errores = []
    datos = {}

    nombre = ' '.join((fila.get('nombre') or '').split())
    if not nombre:
        errores.append('Falta el nombre.')
    elif len(nombre) > 200:
        errores.append('El nombre tiene más de 200 caracteres.')
    datos['nombre'] = nombre

    categoria = ' '.join((fila.get('categoria') or '').split())
    if not categoria:
        errores.append('Falta la categoría.')
    elif len(categoria) > 150:
        errores.append('La categoría tiene más de 150 caracteres.')
    datos['categoria'] = categoria

    tipo_txt = (fila.get('tipo') or '').strip()
    datos['tipo'] = TIPOS.get(normalizar(tipo_txt), '')
    if not datos['tipo']:
        errores.append(f'Tipo «{tipo_txt}» no válido (usa material, mano_de_obra o servicio).' if tipo_txt
                       else 'Falta el tipo.')

    unidad_txt = (fila.get('unidad_medida') or '').strip()
    datos['unidad_medida'] = UNIDADES.get(unidad_txt.lower()) or UNIDADES.get(normalizar(unidad_txt), '')
    if not datos['unidad_medida']:
        errores.append(f'Unidad «{unidad_txt}» no válida (usa m2, ml, unidad o paquete).' if unidad_txt
                       else 'Falta la unidad de medida.')

    precio_txt = (fila.get('precio_base') or '').strip()
    try:
        precio = parsear_precio(precio_txt)
        if precio <= 0:
            errores.append('El precio debe ser mayor a 0.')
        elif precio > PRECIO_MAXIMO:
            errores.append('El precio es demasiado alto.')
        datos['precio_base'] = str(precio)
    except ValueError:
        errores.append(f'Precio «{precio_txt}» no es un número.' if precio_txt else 'Falta el precio.')

    palabras = ' '.join((fila.get('palabras_clave') or '').split())
    if len(palabras) > 255:
        errores.append('Las palabras clave tienen más de 255 caracteres.')
    datos['palabras_clave'] = palabras

    activo_txt = normalizar(fila.get('activo') or '')
    if activo_txt in ('', *VERDADERO):
        datos['activo'] = True
    elif activo_txt in FALSO:
        datos['activo'] = False
    else:
        errores.append(f'Activo «{fila.get("activo")}» no válido (usa sí o no).')
    return datos, errores


def analizar_csv(contenido: bytes) -> dict:
    """Valida el archivo completo. Devuelve {'nuevas', 'duplicadas',
    'errores', 'categorias_nuevas'} o lanza ValueError si el archivo entero
    no se puede usar (vacío, sin encabezados, demasiado grande)."""
    if len(contenido) > MAX_BYTES:
        raise ValueError('El archivo pesa más de 2 MB.')
    texto = _leer_texto(contenido)
    if not texto.strip():
        raise ValueError('El archivo está vacío.')
    # El separador sale del encabezado, que no lleva precios: Excel en
    # español guarda con ";" y un "45.000,50" confundiría a csv.Sniffer.
    encabezado = texto.lstrip().splitlines()[0]
    separador = max((';', ',', '\t'), key=encabezado.count)
    lector = csv.DictReader(io.StringIO(texto), delimiter=separador)
    lector.fieldnames = [normalizar(c).replace(' ', '_') for c in (lector.fieldnames or [])]
    faltan = [c for c in COLUMNAS_OBLIGATORIAS if c not in lector.fieldnames]
    if faltan:
        raise ValueError(f'Faltan columnas en el encabezado: {", ".join(faltan)}.')

    existentes = {
        normalizar(n): (pk, n, str(p)) for pk, n, p in CatalogItem.objects.values_list('pk', 'nombre', 'precio_base')
    }
    categorias = {normalizar(n) for n in CategoriaItem.objects.values_list('nombre', flat=True)}
    vistos: dict[str, int] = {}
    resultado = {'nuevas': [], 'duplicadas': [], 'errores': [], 'categorias_nuevas': []}

    for numero, fila in enumerate(lector, start=2):  # la fila 1 es el encabezado
        if numero - 1 > MAX_FILAS:
            raise ValueError(f'El archivo tiene más de {MAX_FILAS} filas: divídelo en partes.')
        if not any((v or '').strip() for k, v in fila.items() if k):
            continue  # fila en blanco
        datos, errores = _validar_fila(fila)
        clave = normalizar(datos['nombre'])
        if clave and clave in vistos:
            errores.append(f'Nombre repetido en el archivo (ya está en la fila {vistos[clave]}).')
        if errores:
            resultado['errores'].append({'fila': numero, 'nombre': datos['nombre'], 'errores': errores})
            continue
        vistos[clave] = numero
        datos['fila'] = numero
        if normalizar(datos['categoria']) not in categorias:
            categorias.add(normalizar(datos['categoria']))
            resultado['categorias_nuevas'].append(datos['categoria'])
        if clave in existentes:
            datos['existente_id'], datos['existente_nombre'], datos['existente_precio'] = existentes[clave]
            resultado['duplicadas'].append(datos)
        else:
            resultado['nuevas'].append(datos)
    return resultado


def _aplicar(item: CatalogItem, datos: dict, categorias: dict) -> None:
    item.nombre = datos['nombre']
    item.categoria = categorias[normalizar(datos['categoria'])]
    item.tipo = datos['tipo']
    item.unidad_medida = datos['unidad_medida']
    item.precio_base = Decimal(datos['precio_base'])
    item.palabras_clave = datos['palabras_clave']
    item.activo = datos['activo']
    item.save()  # pasa por CatalogItem.save(): el cambio de precio queda en el historial


@transaction.atomic
def importar(analisis: dict, filas_a_actualizar: set[int]) -> dict:
    """Crea las filas nuevas y actualiza las duplicadas cuya fila esté en
    `filas_a_actualizar`; el resto de duplicadas se ignora."""
    categorias = {normalizar(c.nombre): c for c in CategoriaItem.objects.all()}
    for nombre in analisis['categorias_nuevas']:
        if normalizar(nombre) not in categorias:
            categorias[normalizar(nombre)] = CategoriaItem.objects.create(nombre=nombre)

    creados = actualizados = 0
    for datos in analisis['nuevas']:
        _aplicar(CatalogItem(), datos, categorias)
        creados += 1
    for datos in analisis['duplicadas']:
        if datos['fila'] not in filas_a_actualizar:
            continue
        item = CatalogItem.objects.filter(pk=datos['existente_id']).first()
        if item:  # pudo borrarse entre el análisis y la confirmación
            _aplicar(item, datos, categorias)
            actualizados += 1
    return {
        'creados': creados,
        'actualizados': actualizados,
        'ignorados': len(analisis['duplicadas']) - actualizados,
        'con_error': len(analisis['errores']),
        'categorias_creadas': len(analisis['categorias_nuevas']),
    }


def plantilla_csv() -> str:
    salida = io.StringIO()
    escritor = csv.writer(salida)
    escritor.writerow(COLUMNAS_OBLIGATORIAS + COLUMNAS_OPCIONALES)
    escritor.writerows(FILAS_EJEMPLO)
    return salida.getvalue()
