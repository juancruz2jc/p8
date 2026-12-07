# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/rules/medidas_ejemplo.py
# -----------------------------------------------------------------------------
# Medidas de EJEMPLO (botones) del paso de área del árbol, por servicio.
# Servicio nuevo cobrado por m²/ml en arbol_servicios.json -> agrégale su
# perfil aquí (lo exige una prueba de apps/chatbot/tests.py).
# N21: las ventanas se CUENTAN (PERFILES_CONTEO): «pregunta» es la pregunta
# de cantidad; los closets y los mesones usan la «pregunta» de su perfil en
# m² («como_escribir»: cómo escribir las dos medidas).
# N24: los mesones volvieron a m² (sexta ronda del dueño, 6-dic-2026).
# =============================================================================
"""
medidas_ejemplo.py
==================
Medidas de ejemplo para el paso "area" del árbol (servicios cobrados por
m² o ml), para el cliente que no sabe la medida exacta de su trabajo.

Cada servicio se mide distinto: el piso de una habitación (largo × ancho)
no se parece a las paredes de esa misma habitación (largo × alto de todas
las paredes, unas 2,5 veces el área del piso), ni al recorrido de una
tubería, ni a un mesón (que tiene unos 0,6 m de fondo). Por eso cada
servicio del árbol tiene un PERFIL propio, con:

- `como_medir`: qué medir, para el cliente que sí puede tomar la medida.
- `ejemplos`: 3 casos típicos (pequeño / mediano / grande) en la unidad
  real del servicio, descritos con espacios que el cliente reconoce.

Las cifras son aproximadas a propósito (se redondean a números fáciles de
leer) y se basan en tamaños habituales de vivienda en Colombia: baño
≈ 4 m², habitación ≈ 12 m² (paredes ≈ 30 m²), apartamento pequeño ≈ 50 m².
La medida real siempre se toma en la visita técnica.

El mapa `PERFIL_POR_SERVICIO` se indexa por (categoría, id) porque varios
ids se repiten entre categorías con servicios distintos (ej. "1" es
levantamiento de cerámica en remodelación y nivelación de terreno en obra
nueva). `apps/chatbot/tests.py` verifica que TODO servicio del catálogo
cobrado por m²/ml tenga un perfil explícito: si se agrega un servicio
nuevo, el test falla hasta que se le asigne uno.
"""

from typing import Optional

PERFILES = {
    # --- Pisos (largo × ancho del espacio) ---
    "piso_interior": {
        "como_medir": "largo × ancho del espacio",
        "ejemplos": [(4, "el piso de un baño"), (12, "una habitación"),
                     (50, "un apartamento pequeño completo")],
    },
    "piso_antideslizante": {
        "como_medir": "largo × ancho del espacio",
        "ejemplos": [(4, "un baño"), (8, "una cocina"), (20, "un patio o una terraza")],
    },
    "piso_industrial": {
        "como_medir": "largo × ancho del espacio",
        "ejemplos": [(15, "un garaje para un carro"), (40, "un local comercial pequeño"),
                     (150, "una bodega pequeña")],
    },
    # --- Paredes (largo × alto de cada pared, sumadas) ---
    "pared_acabado": {
        "como_medir": "largo × alto de cada pared, sumadas",
        "ejemplos": [(10, "una sola pared"), (30, "las paredes de una habitación"),
                     (120, "las paredes de un apartamento pequeño")],
    },
    "pared_humeda": {
        "como_medir": "largo × alto de las paredes a tratar",
        "ejemplos": [(6, "la zona de la ducha"), (18, "las paredes de un baño"),
                     (35, "las paredes de un baño y una cocina")],
    },
    "pared_demolicion": {
        "como_medir": "largo × alto del muro a demoler",
        "ejemplos": [(7, "un muro de 3 m de largo"), (14, "un muro de 6 m de largo"),
                     (30, "varios muros para abrir un espacio")],
    },
    "muro_divisorio": {
        "como_medir": "largo × alto del muro",
        "ejemplos": [(7, "un muro divisorio de 3 m de largo"),
                     (15, "dividir una habitación en dos"),
                     (30, "varios muros divisorios")],
    },
    # --- Techo (igual al área del piso del espacio) ---
    "cielo_raso": {
        "como_medir": "largo × ancho del espacio (igual al área del piso)",
        "ejemplos": [(4, "el techo de un baño"), (12, "el techo de una habitación"),
                     (50, "el techo de un apartamento pequeño")],
    },
    # --- Tuberías de remodelación (recorrido en metros lineales) ---
    "tuberia_agua": {
        "como_medir": "el recorrido de la tubería, en metros",
        "ejemplos": [(5, "los puntos de un baño o una cocina"), (15, "un baño y una cocina"),
                     (40, "la red de toda la casa")],
    },
    "tuberia_desague": {
        "como_medir": "el recorrido del desagüe, en metros",
        "ejemplos": [(4, "el desagüe de un baño"),
                     (10, "baño y cocina hasta la caja de inspección"),
                     (25, "la red de desagüe de toda la casa")],
    },
    # --- Baño y cocina ---
    # N24: los mesones se cobran por m², solo mano de obra (sexta ronda del
    # dueño, 6-dic-2026; antes, N21, por mesón completo). Se miden: largo ×
    # fondo (el fondo de un mesón suele ser de unos 0,6 m).
    "meson": {
        "como_medir": "largo × fondo del mesón (el fondo suele ser de unos 0,6 m)",
        "pregunta": "¿cuántos m² tiene el mesón, aproximadamente?",
        "como_escribir": "el largo por el fondo (por ejemplo, 3 por 0,6)",
        "ejemplos": [(1.2, "un mesón de baño (2 m × 0,6 m)"),
                     (1.8, "el mesón de una cocina pequeña (3 m × 0,6 m)"),
                     (3, "un mesón de cocina en L (5 m × 0,6 m)")],
    },
    # --- Carpintería ---
    # N21: las ventanas se cobran por unidad (cuarta ronda del dueño).
    "ventana": {
        "como_medir": "cuántas ventanas son",
        "pregunta": "¿cuántas ventanas son?",
        "ejemplos": [(1, "Una ventana"),
                     (2, "Dos ventanas"),
                     (4, "Las de un apartamento pequeño (unas 4)")],
    },
    # Closets: por m² del mueble (cuarta ronda del dueño).
    "mueble": {
        "como_medir": "ancho × alto del frente del mueble",
        "pregunta": "¿cuántos m² tendrá el mueble?",
        "como_escribir": "el ancho por el alto (por ejemplo, 2 por 2,4)",
        "ejemplos": [(3, "un closet sencillo de 1,2 m de ancho"),
                     (5, "un closet de 2 m de ancho, de piso a techo"),
                     (10, "varios closets o los muebles de una cocina")],
    },
    # --- Fachada y exteriores ---
    "fachada": {
        "como_medir": "ancho × alto de la fachada",
        "ejemplos": [(20, "la fachada de una casa de un piso"),
                     (40, "la fachada de una casa de dos pisos"),
                     (100, "una casa esquinera o un edificio pequeño")],
    },
    "enchape_fachada": {
        "como_medir": "ancho × alto de la parte a enchapar",
        "ejemplos": [(6, "un detalle o una franja de la fachada"),
                     (20, "la fachada de una casa de un piso"),
                     (40, "la fachada de una casa de dos pisos")],
    },
    "rampa": {
        "como_medir": "largo × ancho de la rampa o el acceso",
        "ejemplos": [(4, "una rampa corta de entrada a la casa"),
                     (12, "un acceso vehicular a un garaje"),
                     (30, "los accesos de un local o una institución")],
    },
    # --- Construcción nueva ---
    "lote": {
        "como_medir": "largo × ancho del lote",
        "ejemplos": [(72, "un lote pequeño de 6 × 12 m"), (160, "un lote mediano de 8 × 20 m"),
                     (500, "un lote grande o campestre")],
    },
    "area_construida": {
        "como_medir": "largo × ancho de la construcción, sumando todos los pisos",
        "ejemplos": [(50, "una casa pequeña de un piso"), (90, "una casa mediana"),
                     (150, "una casa de dos pisos")],
    },
    "muro_mamposteria": {
        "como_medir": "largo × alto de todos los muros",
        "ejemplos": [(30, "los muros de una habitación"),
                     (120, "los muros de una casa pequeña de un piso"),
                     (250, "los muros de una casa de dos pisos")],
    },
    "muro_liviano": {
        "como_medir": "largo × alto de los muros o paneles",
        "ejemplos": [(10, "un muro divisorio"), (30, "los muros de una habitación"),
                     (120, "los muros de una casa pequeña")],
    },
    "placa": {
        "como_medir": "largo × ancho de la placa",
        "ejemplos": [(12, "una habitación o un altillo"),
                     (50, "el segundo piso de una casa pequeña"),
                     (90, "el segundo piso de una casa mediana")],
    },
    "contrapiso": {
        "como_medir": "largo × ancho del área a fundir",
        "ejemplos": [(12, "una habitación"), (50, "una casa pequeña"),
                     (90, "una casa mediana")],
    },
    "cubierta": {
        "como_medir": "largo × ancho del techo (un poco más que el área de la casa)",
        "ejemplos": [(20, "un garaje o una terraza"), (60, "una casa pequeña"),
                     (110, "una casa mediana")],
    },
    "red_hidraulica_obra": {
        "como_medir": "el recorrido total de la tubería, en metros",
        "ejemplos": [(20, "una casa pequeña con un baño y cocina"),
                     (45, "una casa con dos o tres baños"),
                     (90, "una casa de dos pisos")],
    },
    "red_sanitaria_obra": {
        "como_medir": "el recorrido total de la tubería, en metros",
        "ejemplos": [(15, "una casa pequeña con un baño y cocina"),
                     (35, "una casa con dos o tres baños"),
                     (70, "una casa de dos pisos")],
    },
    "acometida_sanitaria": {
        "como_medir": "el recorrido desde la construcción hasta la red pública, en metros",
        "ejemplos": [(10, "un lote pequeño, cerca de la red pública"),
                     (20, "un lote mediano"),
                     (40, "un lote grande o con varios baños")],
    },
    "muro_contencion": {
        "como_medir": "largo × alto del muro",
        "ejemplos": [(10, "un muro de 5 m de largo y 2 m de alto"),
                     (30, "un muro de 10 m de largo y 3 m de alto"),
                     (60, "un muro de 20 m de largo y 3 m de alto")],
    },
    "cerramiento": {
        "como_medir": "el largo total del cerramiento",
        "ejemplos": [(8, "el frente de un lote"), (40, "el perímetro de un lote pequeño"),
                     (100, "el perímetro de un lote grande")],
    },
}

_PISOS = "pisos_paredes_pintura"
_OBRA = "construccion_nueva"

PERFIL_POR_SERVICIO = {
    # Pisos, paredes y pintura
    (_PISOS, "1"): "piso_interior",        # levantamiento de cerámica
    (_PISOS, "2"): "piso_interior",        # cambio de cerámica
    (_PISOS, "3"): "piso_interior",        # repello + cerámica
    (_PISOS, "4"): "piso_interior",        # primario + repello + cerámica
    (_PISOS, "14"): "piso_interior",       # porcelanato
    (_PISOS, "15"): "piso_interior",       # laminado
    (_PISOS, "16"): "piso_interior",       # vinílico
    (_PISOS, "17"): "piso_industrial",     # epóxico (industrial/hospitalario)
    (_PISOS, "18"): "piso_antideslizante",
    (_PISOS, "19"): "piso_industrial",     # concreto pulido / endurecido
    (_PISOS, "5"): "pared_demolicion",
    (_PISOS, "6a"): "pared_acabado",       # repello de relleno
    (_PISOS, "6b"): "pared_acabado",       # repello fino
    (_PISOS, "6c"): "pared_humeda",        # mortero para zonas húmedas
    (_PISOS, "7a"): "pared_acabado",       # estuco
    (_PISOS, "7b"): "pared_acabado",
    (_PISOS, "8a"): "pared_acabado",       # pintura
    (_PISOS, "8b"): "pared_acabado",
    (_PISOS, "8c"): "pared_acabado",
    (_PISOS, "20"): "muro_divisorio",      # drywall
    (_PISOS, "21"): "muro_divisorio",      # superboard
    (_PISOS, "9"): "cielo_raso",
    (_PISOS, "10a"): "cielo_raso",
    (_PISOS, "10b"): "cielo_raso",
    (_PISOS, "10c"): "cielo_raso",
    (_PISOS, "10d"): "cielo_raso",
    (_PISOS, "10e"): "cielo_raso",
    # Servicios de la lista de precios del dueño (2026-07), con perfiles ya
    # existentes según la superficie que se mide.
    (_PISOS, "31"): "piso_interior",       # enchape faltante
    (_PISOS, "32"): "pared_acabado",       # enchape de lineales y guardaescoba
    (_PISOS, "33"): "pared_acabado",       # cambio de carteras de enchape
    (_PISOS, "34"): "pared_acabado",       # lineales: estuco
    (_PISOS, "35"): "pared_acabado",       # lineales: relleno
    (_PISOS, "36"): "pared_acabado",       # lineales: pintura
    (_PISOS, "37"): "pared_acabado",       # empaste y pintura de muros
    (_PISOS, "38"): "cielo_raso",          # pintura y masilla de cielos
    (_PISOS, "39"): "cielo_raso",          # panel de cielos faltantes
    # Baño o cocina
    ("bano_cocina_integral", "24a"): "meson",
    ("bano_cocina_integral", "24b"): "meson",
    ("bano_cocina_integral", "24c"): "meson",
    # Plomería
    ("plomeria_electricidad", "11"): "tuberia_agua",
    ("plomeria_electricidad", "12"): "tuberia_desague",
    # Carpintería
    ("carpinteria", "26a"): "ventana",
    ("carpinteria", "26b"): "ventana",
    ("carpinteria", "27"): "mueble",
    # Fachada y exteriores
    ("fachada_exteriores", "8d"): "fachada",
    ("fachada_exteriores", "28"): "fachada",
    ("fachada_exteriores", "29"): "enchape_fachada",
    ("fachada_exteriores", "30"): "rampa",
    # Construcción nueva
    (_OBRA, "1"): "lote",                  # nivelación de terreno
    (_OBRA, "2"): "lote",                  # descapote
    (_OBRA, "3"): "acometida_sanitaria",
    (_OBRA, "4"): "area_construida",       # cimentación tradicional
    (_OBRA, "5"): "area_construida",       # losa de cimentación
    (_OBRA, "7"): "area_construida",       # columnas y vigas
    (_OBRA, "6"): "muro_mamposteria",
    (_OBRA, "8"): "muro_liviano",
    (_OBRA, "10"): "placa",
    (_OBRA, "11"): "placa",
    (_OBRA, "12"): "cubierta",
    (_OBRA, "13"): "red_hidraulica_obra",
    (_OBRA, "14"): "red_sanitaria_obra",
    (_OBRA, "17"): "contrapiso",
    (_OBRA, "18"): "muro_contencion",
    (_OBRA, "19"): "cerramiento",
}

# Perfiles que van en metros lineales; el resto, en m². El test del catálogo
# verifica que coincidan con la `unidad_cobro` de cada servicio.
PERFILES_ML = frozenset({
    "tuberia_agua", "tuberia_desague", "red_hidraulica_obra", "red_sanitaria_obra",
    "acometida_sanitaria", "cerramiento",
})

# N21: perfiles que se CUENTAN (por unidad), no se miden. Solo los servicios
# con uno de estos perfiles preguntan la cantidad; los demás cobrados por
# unidad (puertas, aparatos) siguen sin preguntarla. N24: los mesones salieron
# (se miden en m²).
PERFILES_CONTEO = frozenset({"ventana"})

# Solo para un servicio nuevo que todavía no tenga perfil (el test del
# catálogo lo detecta): ejemplos neutros, sin nombrar un espacio concreto
# que podría no tener nada que ver con el trabajo.
PERFIL_GENERICO = {
    "m²": {"como_medir": "largo × ancho (o largo × alto, si es una pared)",
           "ejemplos": [(5, "un trabajo pequeño"), (20, "un trabajo mediano"),
                        (60, "un trabajo grande")]},
    "ml": {"como_medir": "el largo total, en metros",
           "ejemplos": [(5, "un trabajo pequeño"), (15, "un trabajo mediano"),
                        (40, "un trabajo grande")]},
}


def perfil_de_servicio(categoria: Optional[str], servicio_id: Optional[str], unidad: str) -> dict:
    """Perfil de medidas del servicio; `unidad` ("m²" o "ml") solo decide el
    genérico de respaldo."""
    clave = PERFIL_POR_SERVICIO.get((categoria, servicio_id))
    if clave:
        return PERFILES[clave]
    return PERFIL_GENERICO.get(unidad, PERFIL_GENERICO["m²"])


def es_conteo(categoria: Optional[str], servicio_id: Optional[str]) -> bool:
    """N21: el servicio se cuenta (ventanas) en vez de medirse."""
    if (categoria, servicio_id) in PERFIL_POR_SERVICIO:
        return PERFIL_POR_SERVICIO[(categoria, servicio_id)] in PERFILES_CONTEO
    # Llegó por otra categoría (p. ej. «No estoy seguro»): se busca por el id.
    return any(sid == servicio_id and perfil in PERFILES_CONTEO
               for (_cat, sid), perfil in PERFIL_POR_SERVICIO.items())
