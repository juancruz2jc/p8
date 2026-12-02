# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/apu/recomendaciones.py
# -----------------------------------------------------------------------------
# Recomienda ítems del catálogo para un servicio del APU (puntajes).
# =============================================================================
"""
Recomendación de ítems del catálogo para un servicio del APU.

Al agregar líneas, el admin elige primero el servicio (p. ej. "Pintura —
2ª mano") y se le sugieren los ítems del catálogo que más probablemente
necesita. Cada ítem recibe un puntaje con tres señales, de la más fuerte a
la más débil:

1. Historial: cuántos APU distintos usaron ese ítem para ese mismo servicio
   (`APUItem.servicio`). Es la señal que más pesa y la que mejora sola a
   medida que el catálogo y los APU crecen.
2. Palabras en común entre el servicio y el ítem (nombre, categoría y
   `CatalogItem.palabras_clave`): "pintura" encuentra "Pinturas Viniltex"
   porque se comparan sin tildes, en minúscula y sin plural.
3. Conceptos de obra (`CONCEPTOS`): un servicio de pintura activa también
   vinilo, rodillo, brocha, lija, masilla… aunque el ítem no diga "pintura".

Las palabras clave del catálogo son la forma de afinarlo sin tocar código:
si a "Rodillo felpa 9\"" se le pone "pintura, paredes", aparece para
cualquier servicio de pintura.
"""
import re
import unicodedata
from dataclasses import dataclass, field

from django.db.models import Count

from apps.apu.models import APUItem
from apps.catalog.models import CatalogItem

PESO_HISTORIAL = 4       # por cada APU que ya usó el ítem en este servicio (con tope)
TOPE_HISTORIAL = 5
PESO_PALABRA = 3         # palabra del servicio que aparece en el ítem
PESO_CONCEPTO = 2        # palabra relacionada por un concepto de obra
# Tope de candidatos (se muestran de a 4 por página en el APU; más allá de
# 20 la relevancia ya es baja y conviene usar el buscador).
MAX_RECOMENDACIONES = 20

# Palabras que no dicen nada del material ("Instalación de...", "Cambio
# de...", "mano de obra") y harían coincidir casi todo con casi todo.
VACIAS = {
    'de', 'del', 'la', 'las', 'el', 'los', 'en', 'y', 'o', 'a', 'con', 'sin', 'por', 'para', 'un', 'una',
    'al', 'que', 'mas', 'sobre', 'tipo', 'opcion', 'economica', 'buen', 'estado',
    'instalacion', 'cambio', 'construccion', 'reposicion', 'remodelacion', 'servicio', 'trabajo',
    'mano', 'obra', 'nuevo', 'nueva', 'completo', 'completa', 'integral', 'general', 'acabado',
    'sugerida', 'sugerido', 'equipo', 'proyecto', 'mano', 'm2', 'ml', 'unidad', 'cero', 'desde',
    'existente', 'aportado', 'cliente', 'material', 'materiales', 'otro', 'otros', 'varios',
}

# (palabras que activan el concepto en el servicio, ítems relacionados)
CONCEPTOS = [
    ('pintura pintar vinilo esmalte fondeo', 'pintura vinilo esmalte anticorrosivo rodillo brocha lija masilla '
     'sellador imprimante cinta thinner disolvente caucho elastomerica estuco plastico'),
    ('estuco', 'estuco lija espatula llana masilla sellador'),
    ('repello pañete mortero enrepello revoque', 'cemento arena mortero malla impermeabilizante aditivo'),
    ('ceramica porcelanato enchape baldosa tableta gres piso antideslizante',
     'ceramica porcelanato pegante pegacor boquilla cruceta nivelador baldosa guardaescoba cemento arena'),
    ('laminado madera', 'laminado espuma guardaescoba pegante madera'),
    ('vinilico', 'vinilo vinilico pegante nivelador'),
    ('epoxico', 'epoxico resina imprimante endurecedor'),
    ('concreto pulido endurecido', 'cemento endurecedor concreto malla'),
    ('drywall superboard fibrocemento yeso panel liviana divisiones',
     'drywall superboard placa perfil canal parante omega tornillo masilla cinta angulo'),
    ('cielo', 'drywall pvc perfil angulo tornillo masilla cinta superboard policarbonato'),
    ('pvc', 'pvc perfil angulo tornillo'),
    ('tuberia tubo agua potable hidraulica plomeria', 'tubo tuberia pvc cpvc codo tee union adaptador soldadura '
     'limpiador llave registro teflon'),
    ('sanitaria negras residuales desague aguas grises alcantarillado ventilacion',
     'tubo tuberia pvc sanitaria codo yee sifon rejilla caja soldadura limpiador'),
    ('sanitario inodoro lavamanos ducha griferia calentador',
     'sanitario inodoro lavamanos griferia ducha sifon acople manguera llave silicona teflon calentador'),
    ('electrica electricidad tomacorriente cableado iluminacion',
     'cable alambre conduit caja tomacorriente interruptor breaker cinta'),
    ('cimentacion zapata columna viga losa placa concreto contrapiso estructura pórtico rampa contencion '
     'entrepiso aligerada', 'cemento arena grava triturado varilla hierro acero alambre concreto formaleta '
     'puntilla malla bovedilla casetón'),
    ('mamposteria ladrillo bloque muro pared paredes', 'ladrillo bloque cemento arena mortero varilla'),
    ('demolicion levantamiento desmonte retiro escombro', 'escombro volqueta costal disco'),
    ('cubierta techo teja cercha correa', 'teja correa perfil cercha tornillo amarre caballete impermeabilizante'),
    ('puerta', 'puerta marco bisagra chapa cerradura tornillo'),
    ('ventana aluminio vidrio', 'aluminio vidrio silicona perfil empaque'),
    ('closet mueble cocina', 'melamina mdf tablero bisagra corredera manija canto'),
    ('meson granito cuarzo marmol', 'granito cuarzo marmol silicona pegante'),
    ('fachada exterior exteriores', 'pintura elastomerica impermeabilizante estuco sellador'),
    ('terreno nivelacion descapote relleno', 'relleno recebo volqueta'),
    ('impermeabilizacion humedad filtracion gotera', 'impermeabilizante manto sellador'),
    ('cerramiento reja porton', 'ladrillo bloque malla reja cemento'),
]


def normalizar(texto: str) -> str:
    texto = unicodedata.normalize('NFKD', (texto or '').lower())
    return ''.join(c for c in texto if not unicodedata.combining(c))


def raiz(palabra: str) -> str:
    """Singular aproximado, suficiente para comparar: pinturas -> pintura,
    paredes -> pared, tubos -> tubo, mesones -> meson."""
    if len(palabra) > 4 and palabra.endswith('es') and palabra[-3] not in 'aeiou':
        return palabra[:-2]
    if len(palabra) > 3 and palabra.endswith('s'):
        return palabra[:-1]
    return palabra


def palabras(texto: str) -> set[str]:
    return {raiz(p) for p in re.findall(r'[a-zñ0-9]+', normalizar(texto)) if p not in VACIAS and len(p) > 2}


# Palabras que aparecen en servicios y materiales sin relación entre sí
# ("calentador de AGUA" / "lija de AGUA", "PARED de drywall" / "pintura
# para PAREDES"): por sí solas no bastan para recomendar.
AMBIGUAS = {raiz(p) for p in (
    'agua', 'pared', 'muro', 'exterior', 'interior', 'blanco', 'negro', 'gris', 'fria', 'caliente',
    'grande', 'pequeno', 'casa', 'bano', 'cocina', 'sala',
)}

_CONCEPTOS = [(palabras(activa), palabras(relacionados)) for activa, relacionados in CONCEPTOS]


def palabras_relacionadas(palabras_servicio: set[str]) -> set[str]:
    relacionadas = set()
    for activa, rel in _CONCEPTOS:
        if activa & palabras_servicio:
            relacionadas |= rel
    return relacionadas - palabras_servicio


@dataclass
class Recomendacion:
    item: CatalogItem
    puntaje: int
    motivos: list = field(default_factory=list)
    ya_en_el_apu: bool = False


def recomendar(servicio: str, ya_en_el_apu: set[int] = frozenset(),
               limite: int = MAX_RECOMENDACIONES) -> list[Recomendacion]:
    """Ítems activos del catálogo ordenados por relevancia para `servicio`
    (solo los que tienen al menos una señal). `ya_en_el_apu`: ids de ítems
    que ya están en el APU para ese servicio (se muestran marcados)."""
    servicio = (servicio or '').strip()
    if not servicio:
        return []
    del_servicio = palabras(servicio)
    relacionadas = palabras_relacionadas(del_servicio)

    usos = dict(
        APUItem.objects.filter(servicio__iexact=servicio, catalog_item__isnull=False)
        .values('catalog_item').annotate(n=Count('apu', distinct=True)).values_list('catalog_item', 'n')
    )

    resultado = []
    for item in CatalogItem.objects.filter(activo=True).select_related('categoria'):
        del_item = palabras(f'{item.nombre} {item.categoria.nombre} {item.palabras_clave}')
        puntaje, motivos = 0, []
        n = usos.get(item.pk, 0)
        if n:
            puntaje += PESO_HISTORIAL * min(n, TOPE_HISTORIAL)
            motivos.append(f'Usado en {n} APU de este servicio' if n > 1 else 'Usado antes en este servicio')
        por_concepto = relacionadas & del_item
        directas = del_servicio & del_item
        # "agua" en "Calentador de agua" no debe traer "Lija de agua": una
        # palabra ambigua solo cuenta si el ítem también es del tipo de trabajo.
        if not por_concepto:
            directas -= AMBIGUAS
        if directas:
            puntaje += PESO_PALABRA * len(directas)
            motivos.append('Coincide con «' + '», «'.join(sorted(directas)) + '»')
        if por_concepto:
            puntaje += PESO_CONCEPTO * len(por_concepto)
            if not directas:
                motivos.append('Se usa en este tipo de trabajo')
        if puntaje:
            resultado.append(Recomendacion(item, puntaje, motivos, item.pk in ya_en_el_apu))
    resultado.sort(key=lambda r: (-r.puntaje, r.item.nombre))
    return resultado[:limite]
