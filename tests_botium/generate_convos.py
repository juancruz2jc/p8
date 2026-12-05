# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — tests_botium/generate_convos.py
# -----------------------------------------------------------------------------
# Genera las conversaciones de Botium (tests_botium/convos/). Si cambias un
# texto o paso del chatbot, ajusta las constantes PREGUNTA_* de aquí y vuelve
# a correr: python tests_botium/generate_convos.py
# =============================================================================
"""
generate_convos.py
===================
Genera la suite ampliada de convos de Botium (TC11 en adelante, continúa
la numeración de los TC01-TC10 ya existentes) para `p8`.

Los casos que dependen de datos reales (nombre de servicio, categoría,
precios, unidad de cobro) se generan leyendo el catálogo real en vivo
(`apps.chatbot.engine.rules.servicios_catalogo`, la misma fuente de
verdad que usa el chatbot en producción) en vez de escribirse a mano —
así un precio o nombre de servicio nunca queda inventado ni desactualizado
si `chatbot_p8/data/arbol_servicios.json` cambia.

Los casos que dependen de comportamiento/lógica en vez de datos (cambio
de modo, detección de urgencia, información bloqueada del asesor RAG,
FAQs, off-topic, "no estoy seguro") se escriben a mano en
`convos_manual/` (ver ese directorio) porque no hay ningún dato tabular
del que derivarlos.

Uso (desde Web_p8/, con el venv activado):
    ./venv/Scripts/python.exe tests_botium/generate_convos.py

Vuelve a correr este script cada vez que arbol_servicios.json cambie de
forma que afecte a los servicios elegidos aquí (ver `CASOS_*`/listas más
abajo) — los nombres/precios se releen en caliente, pero la SELECCIÓN de
qué servicios probar es una decisión humana que vive en este archivo.

Nota sobre el formato de Botium: cada bloque `#bot` es UNA sola
aserción — o bien un substring que debe aparecer, o bien (si su primera
línea empieza con "!") un substring que NO debe aparecer — nunca ambas
cosas a la vez, y dos bloques `#bot` seguidos sin un `#me` en medio
esperan DOS mensajes de bot distintos (no dos aserciones sobre el mismo
mensaje). Por eso cada turno de este generador emite como máximo una
aserción positiva O una negativa, nunca combinadas.
"""
import os
import re
import sys

WEB_P8 = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, WEB_P8)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")
import django  # noqa: E402
django.setup()  # noqa: E402

from apps.chatbot.engine.rules import servicios_catalogo as catalogo  # noqa: E402
from apps.chatbot.engine.rules import regex_validators as rv  # noqa: E402
from apps.chatbot.engine.rules.conversation_manager import (  # noqa: E402
    SENTINEL_ACEPTO_DATOS, SENTINEL_IR_COTIZACION, SENTINEL_NO_ACEPTO_DATOS, SENTINEL_SEGUIMOS,
)

CONVOS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "convos")

# Frase que arranca el árbol de forma confiable (matchea INICIAR_INTERVIEW_REGEX).
INICIO = "Quiero solicitar una cotización para un proyecto"

# Contacto "neutro" reutilizado en todos los casos que no están probando
# específicamente la política de viáticos o las validaciones de Fase 3.
MUNICIPIO_NEUTRO = "Popayán"
ZONA_NEUTRA = "urbana"
# Paso "direccion" de Fase 3 (va justo después de la zona).
DIRECCION_NEUTRA = "Carrera 9 # 4-35, barrio Valencia"
PREGUNTA_DIRECCION = "dirección exacta"
# Addendum (reconstrucción Módulo 3): área/plazo, nuevos en Fase 3 — ver
# conversation_manager.CAMPOS_CONTACTO. El presupuesto ya NO se pregunta.
AREA_M2_NEUTRA = "60 m2"
PLAZO_NEUTRO = "2 meses"
OBSERVACIONES_NEUTRAS = "No tengo observaciones adicionales"
# Paso final de Fase 3 ("horario_visita"): el cliente elige una franja de
# lunes en un menú desplegable cuyos valores dependen de la fecha actual y
# de la agenda real, así que una conversación fija de Botium no puede
# elegir una. Los TC que necesitan cerrar la solicitud escriben a mano dos
# veces (el bot pide usar el menú y luego cierra sin fecha, con gracia);
# la elección de una franja real la cubren los tests de Django
# (apps/chatbot/test_appointment_integration.py).
# Resumen de datos antes de crear la solicitud (P2): se confirma con el botón.
PREGUNTA_RESUMEN = "revisa tus datos"
SENTINEL_CONFIRMAR_RESUMEN = "__confirmar_resumen__"
# Paso "ubicacion" (P3): punto en el mapa; Botium toma el camino escrito.
# El paso "perfil" (P4) se retiró en dic-2026: el perfil se infiere de la
# conversación y ya no hay pregunta ni botones (ver conversation_manager).
PREGUNTA_UBICACION = "mapa"
SENTINEL_SIN_MAPA = "__sin_mapa__"
PREGUNTA_REFERENCIA = "referencia para llegar"
REFERENCIA_NEUTRA = "no"
PREGUNTA_HORARIO = "de 8 a. m. a 6 p. m."
# Paso de autorización de tratamiento de datos (Ley 1581 de 2012), entre
# "Ir a la cotización" y la primera pregunta de Fase 3 — ver
# conversation_manager._avanzar_arbol_autorizacion.
PREGUNTA_AUTORIZACION = "Ley 1581"
HORARIO_TEXTO_LIBRE = ("Prefiero que me llamen para acordarlo", "Que me llamen, por favor")


def turnos_horario_sin_menu() -> list:
    return [
        ("bot", PREGUNTA_RESUMEN),
        ("me", SENTINEL_CONFIRMAR_RESUMEN),
        ("bot", PREGUNTA_HORARIO),
        ("me", HORARIO_TEXTO_LIBRE[0]),
        ("bot", "menú de abajo"),
        ("me", HORARIO_TEXTO_LIBRE[1]),
    ]


def slug_archivo(texto: str, largo: int = 30) -> str:
    """Nombre de archivo seguro en Windows: solo [a-z0-9_], sin ':' ni ','
    ni rayas unicode (":" en particular abre un Alternate Data Stream en
    NTFS en vez de fallar, así que un slug sin sanear puede truncar el
    nombre de archivo en silencio)."""
    norm = rv.normalizar(texto)
    limpio = re.sub(r"[^a-z0-9]+", "_", norm).strip("_")
    return limpio[:largo].strip("_")


def escribir(nombre: str, contenido: str) -> None:
    path = os.path.join(CONVOS_DIR, nombre)
    with open(path, "w", encoding="utf-8") as f:
        f.write(contenido.strip() + "\n")


def render(titulo: str, turnos: list) -> str:
    """`turnos`: lista de (rol, texto) donde rol es "me", "bot" (aserción
    positiva) o "bot!" (aserción negativa — el bot NO debe decir `texto`)."""
    partes = [titulo, ""]
    for rol, texto in turnos:
        if rol == "bot!":
            partes.append(f"#bot\n!{texto}\n")
        else:
            partes.append(f"#{rol}\n{texto}\n")
    return "\n".join(partes)


def grupo_de_servicio(categoria: str, servicio_id: str):
    """Devuelve (grupo_id, subgrupo_id): `grupo_id` es None si la categoría
    no agrupa en submenús; `subgrupo_id` es None salvo que el grupo
    encontrado tenga, a su vez, un nivel adicional de submenú (ver
    `servicios_catalogo.SUBGRUPOS_GRUPO` — hoy solo "Paredes, repello y
    estuco", grupo "2" de pisos_paredes_pintura)."""
    grupos = catalogo.grupos_de_categoria(categoria)
    if not grupos:
        return None, None
    for gid, info in grupos.items():
        if any(s["id"] == servicio_id for s in info["servicios"]):
            subgrupos = catalogo.subgrupos_de_grupo(categoria, gid)
            if not subgrupos:
                return gid, None
            for sgid, sginfo in subgrupos.items():
                if any(s["id"] == servicio_id for s in sginfo["servicios"]):
                    return gid, sgid
            raise ValueError(f"Servicio {servicio_id} no encontrado en ningún subgrupo de {categoria}/{gid}")
    raise ValueError(f"Servicio {servicio_id} no encontrado en ningún grupo de {categoria}")


def clasificar(servicio: dict) -> str:
    mo = servicio.get("precio_solo_mano_obra")
    cm = servicio.get("precio_con_materiales")
    if servicio.get("incluido_sin_costo"):
        return "incluido"
    if mo and cm:
        return "dos_niveles"
    if mo or cm:
        return "un_nivel"
    return "sin_precio"


def requiere_area(servicio: dict) -> bool:
    return (servicio.get("unidad_cobro") or "").startswith(("m²", "ml"))


def multiplicar(rango, cantidad):
    if not rango:
        return None
    return {"min": round(rango["min"] * cantidad), "max": round(rango["max"] * cantidad)}


# ---------------------------------------------------------------------------
# Constructor genérico: navegación Fase 1/2 hasta resolver un servicio real,
# con las bifurcaciones de área / preferencia de precio ya implementadas.
# ---------------------------------------------------------------------------

def construir_navegacion(categoria: str, servicio_id: str, area=None, preferencia=None):
    """
    Devuelve (turnos: list[(rol, texto)], meta: dict) para navegar desde
    "quiero cotizar" hasta resolver `servicio_id` dentro de `categoria`,
    dejando el ÚLTIMO turno como la aserción positiva "municipio" (la
    primera pregunta de Fase 3), lista para encadenar con
    `construir_fase3`.

    - `area`: cantidad a responder si el servicio se cobra por m²/ml
      (obligatorio si `requiere_area(servicio)` es True).
    - `preferencia`: "solo_mano_obra" | "con_materiales", obligatorio si el
      servicio tiene ambos niveles de precio.
    """
    servicio = catalogo.obtener_servicio(categoria, servicio_id)
    if not servicio:
        raise ValueError(f"Servicio {categoria}/{servicio_id} no existe en el catálogo")

    tipo = clasificar(servicio)
    necesita_area = requiere_area(servicio)
    if necesita_area and area is None:
        raise ValueError(f"{categoria}/{servicio_id} requiere `area` (se cobra por {servicio['unidad_cobro']})")
    if not necesita_area and area is not None:
        raise ValueError(f"{categoria}/{servicio_id} no se cobra por área/longitud, no debería recibir `area`")
    if tipo == "dos_niveles" and preferencia is None:
        raise ValueError(f"{categoria}/{servicio_id} tiene ambos niveles de precio, falta `preferencia`")
    if tipo != "dos_niveles" and preferencia is not None:
        raise ValueError(f"{categoria}/{servicio_id} no tiene ambos niveles, no debería recibir `preferencia`")

    turnos = [("me", INICIO), ("bot", "proyecto"), ("me", categoria)]

    grupo_id, subgrupo_id = grupo_de_servicio(categoria, servicio_id)
    if grupo_id:
        turnos.append(("bot", "ajusta"))
        turnos.append(("me", grupo_id))
    if subgrupo_id:
        turnos.append(("bot", "ajusta"))
        turnos.append(("me", subgrupo_id))
    turnos.append(("bot", "específico"))
    turnos.append(("me", servicio_id))
    # Dic-2026: un paquete (baño/cocina integral) primero pregunta si se
    # quiere completo o solo una parte; las rutas felices eligen completo.
    if (servicio.get("unidad_cobro") or "") == "paquete":
        turnos.append(("bot", "paquete completo"))
        turnos.append(("me", "__paquete_completo__"))

    meta = {"servicio": servicio, "tipo": tipo, "preferencia": preferencia, "area_ya_conocida": necesita_area}

    if necesita_area:
        turnos.append(("bot", "Perfecto"))
        turnos.append(("me", str(area)))
        meta["total_mo"] = multiplicar(servicio.get("precio_solo_mano_obra"), area)
        meta["total_cm"] = multiplicar(servicio.get("precio_con_materiales"), area)

    if tipo == "dos_niveles":
        turnos.append(("bot", "Prefieres"))
        turnos.append(("me", preferencia))

    # Addendum (selección de múltiples servicios): resolver el servicio ya
    # NO pasa directo a Fase 3 — pregunta "¿más información o seguimos?" y
    # luego "¿agregar otro servicio o ir a la cotización?". Ruta más corta
    # (Seguimos -> Ir a la cotización) para los casos que solo les
    # interesa UN servicio y llegar a Fase 3, igual que antes.
    turnos.append(("bot", "más información"))
    turnos.append(("me", SENTINEL_SEGUIMOS))
    turnos.append(("bot", "cotización"))
    turnos.append(("me", SENTINEL_IR_COTIZACION))
    turnos.append(("bot", PREGUNTA_AUTORIZACION))
    turnos.append(("me", SENTINEL_ACEPTO_DATOS))

    # (El perfil ya no se pregunta desde dic-2026: se infiere de la conversación.)
    turnos.append(("bot", PREGUNTA_UBICACION))
    turnos.append(("me", SENTINEL_SIN_MAPA))
    turnos.append(("bot", "municipio"))
    return turnos, meta


def construir_fase3(turnos: list, municipio=MUNICIPIO_NEUTRO, zona=ZONA_NEUTRA,
                     area_ya_conocida=False, area_m2=AREA_M2_NEUTRA,
                     plazo=PLAZO_NEUTRO,
                     observaciones=OBSERVACIONES_NEUTRAS,
                     nombre="Carlos Ramírez",
                     celular="3001234567", correo="carlos@correo.com"):
    """`area_ya_conocida`: True cuando `construir_navegacion` ya le preguntó
    el área/longitud al cliente en Fase 1/2 (servicio cobrado por m²/ml) —
    en ese caso Fase 3 NO vuelve a preguntar el área (ver
    `conversation_manager._campos_contacto_efectivos`), así que este
    constructor tampoco debe esperar esa pregunta/respuesta."""
    turnos.append(("me", municipio))
    turnos.append(("bot", "urbana"))  # pregunta de zona (contiene "urbana o rural")
    turnos.append(("me", zona))
    turnos.append(("bot", PREGUNTA_DIRECCION))
    turnos.append(("me", DIRECCION_NEUTRA))
    turnos.append(("bot", PREGUNTA_REFERENCIA))
    turnos.append(("me", REFERENCIA_NEUTRA))
    if not area_ya_conocida:
        turnos.append(("bot", "aproximada del proyecto"))  # pregunta de area_m2 (Fase 3)
        turnos.append(("me", area_m2))
    turnos.append(("bot", "tener listo el proyecto"))
    turnos.append(("me", plazo))
    turnos.append(("bot", "detalle"))
    turnos.append(("me", observaciones))
    turnos.append(("bot", "nombre"))
    turnos.append(("me", nombre))
    turnos.append(("bot", "celular"))
    turnos.append(("me", celular))
    turnos.append(("bot", "correo"))
    turnos.append(("me", correo))
    turnos += turnos_horario_sin_menu()
    turnos.append(("bot", "solicitud"))
    return turnos


def turnos_area_presupuesto_plazo(area_ya_conocida=False, area_m2=AREA_M2_NEUTRA,
                                   plazo=PLAZO_NEUTRO):
    """Turnos de los campos nuevos (área/plazo; el nombre conserva "presupuesto"
    por historia, ya no se pregunta) de Fase 3 (mismo criterio que
    `construir_fase3`) para las secciones que arman su propia secuencia a
    mano en vez de usar ese constructor completo (validaciones de
    reintentos, urgencia, viáticos)."""
    turnos = []
    if not area_ya_conocida:
        turnos.append(("bot", "aproximada del proyecto"))
        turnos.append(("me", area_m2))
    turnos.append(("bot", "tener listo el proyecto"))
    turnos.append(("me", plazo))
    return turnos


# ===========================================================================
# 1) RUTA FELIZ POR CATEGORÍA
# ===========================================================================
RUTA_FELIZ = [
    ("pisos_paredes_pintura", "1", 20),
    ("pisos_paredes_pintura", "7c", None),
    ("pisos_paredes_pintura", "8a", 15),
    ("pisos_paredes_pintura", "14", 12),
    ("bano_cocina_integral", "22", None),
    ("bano_cocina_integral", "23", None),
    ("bano_cocina_integral", "24a", 4),
    ("bano_cocina_integral", "24b", 4),
    ("plomeria_electricidad", "11", 15),
    ("plomeria_electricidad", "13a", None),
    ("plomeria_electricidad", "13c", None),
    ("carpinteria", "25b", None),
    ("carpinteria", "26a", 3),
    ("carpinteria", "26b", 3),
    ("fachada_exteriores", "8d", 25),
    ("fachada_exteriores", "28", 20),
    ("fachada_exteriores", "29", 18),
    ("fachada_exteriores", "30", 10),
    ("construccion_nueva", "4", 60),
    ("construccion_nueva", "6", 40),
    ("construccion_nueva", "15", None),
    ("construccion_nueva", "20", None),
]


def generar_ruta_feliz(n):
    generados = []
    for i, (categoria, servicio_id, area) in enumerate(RUTA_FELIZ):
        servicio = catalogo.obtener_servicio(categoria, servicio_id)
        tipo = clasificar(servicio)
        preferencia = None
        if tipo == "dos_niveles":
            preferencia = "solo_mano_obra" if i % 2 == 0 else "con_materiales"
        turnos, meta = construir_navegacion(categoria, servicio_id, area=area, preferencia=preferencia)
        construir_fase3(turnos, area_ya_conocida=meta["area_ya_conocida"])
        slug = slug_archivo(servicio["nombre"])
        nombre_archivo = f"TC{n:02d}_ruta_feliz_{categoria}_{servicio_id}_{slug}.convo.txt"
        titulo = f"TC{n:02d} - Ruta feliz {categoria}/{servicio_id}: {servicio['nombre']} ({tipo})"
        escribir(nombre_archivo, render(titulo, turnos))
        generados.append(nombre_archivo)
        n += 1
    return n, generados


# ===========================================================================
# 2) DESAMBIGUACIÓN DE FASE 2
# ===========================================================================
DESAMBIGUACION = [
    ("pisos_paredes_pintura", "estuco", "7a"),
    ("bano_cocina_integral", "meson", "24b"),
    ("carpinteria", "ventana", "26a"),
]


def generar_desambiguacion(n):
    generados = []
    for categoria, token, resolver_id in DESAMBIGUACION:
        grupo_id, subgrupo_id = grupo_de_servicio(categoria, resolver_id)
        turnos = [("me", INICIO), ("bot", "proyecto"), ("me", categoria)]
        if grupo_id:
            turnos.append(("bot", "ajusta"))
            turnos.append(("me", grupo_id))
        if subgrupo_id:
            turnos.append(("bot", "ajusta"))
            turnos.append(("me", subgrupo_id))
        turnos.append(("bot", "específico"))
        turnos.append(("me", token))
        turnos.append(("bot", "varias opciones"))
        turnos.append(("me", resolver_id))
        servicio = catalogo.obtener_servicio(categoria, resolver_id)
        if requiere_area(servicio):
            turnos.append(("bot", "Perfecto"))
        elif clasificar(servicio) == "dos_niveles":
            turnos.append(("bot", "Prefieres"))
        else:
            # Addendum (selección de múltiples servicios): resolver un
            # servicio de un solo nivel y sin área ya no pasa directo a
            # Fase 3 — pregunta "¿más información o seguimos?".
            turnos.append(("bot", "más información"))
        nombre_archivo = f"TC{n:02d}_desambiguacion_{categoria}_{token}.convo.txt"
        titulo = f"TC{n:02d} - Desambiguación Fase 2: '{token}' en {categoria} calza con varios servicios"
        escribir(nombre_archivo, render(titulo, turnos))
        generados.append(nombre_archivo)
        n += 1
    return n, generados


# ===========================================================================
# 3) FALLBACK CONSTRUCCIÓN SIN PRECIO (+ control con precio)
# ===========================================================================

def _idx_mas_info(turnos: list) -> int:
    """Turno del bot que acompaña al servicio recién resuelto (precio o
    fallback) junto a "¿más información o seguimos?"."""
    return next(i for i, (rol, texto) in enumerate(turnos) if rol == "bot" and texto == "más información")


def generar_fallback(n):
    generados = []

    # 3.1: servicio 9 (construcción mixta) -> sin precio, fallback honesto.
    turnos, _ = construir_navegacion("construccion_nueva", "9")
    # El mensaje de fallback viaja junto a "¿más información o seguimos?"
    # (ver el addendum en `construir_navegacion`), no junto a "municipio".
    # Se busca por contenido, no por posición: un paso nuevo antes de Fase 3
    # (ej. la autorización de datos) corre los índices negativos.
    turnos[_idx_mas_info(turnos)] = ("bot", "visita técnica")
    titulo = f"TC{n:02d} - Fallback sin precio: construcción mixta remite a visita técnica"
    nombre_archivo = f"TC{n:02d}_fallback_construccion_mixta_sin_precio.convo.txt"
    escribir(nombre_archivo, render(titulo, turnos))
    generados.append(nombre_archivo)
    n += 1

    # 3.2: control — servicio "2" (descapote, un_nivel, m², SÍ tiene precio)
    # en la MISMA categoría: confirma que un servicio con precio real no
    # cae en el fallback (aserción positiva del monto real, no negativa —
    # el mensaje de fallback nunca trae una cifra en pesos).
    turnos2, meta2 = construir_navegacion("construccion_nueva", "2", area=50)
    total = meta2["total_mo"]
    turnos2[_idx_mas_info(turnos2)] = ("bot", rv.formatear_cop(total["min"]))  # ver nota arriba
    titulo2 = f"TC{n:02d} - Control: servicio de construcción CON precio no cae en el fallback"
    nombre_archivo2 = f"TC{n:02d}_control_construccion_con_precio_no_fallback.convo.txt"
    escribir(nombre_archivo2, render(titulo2, turnos2))
    generados.append(nombre_archivo2)
    n += 1
    return n, generados


# ===========================================================================
# 4) PREFERENCIA DE MODELO DE PRECIO (verificación matemática)
# ===========================================================================
PREFERENCIA_CASOS = [
    ("pisos_paredes_pintura", "7b", 10, "solo_mano_obra"),
    ("pisos_paredes_pintura", "20", 8, "con_materiales"),
    ("plomeria_electricidad", "13b", None, None),  # un solo nivel -> no pregunta
]


def generar_preferencia(n):
    generados = []
    for categoria, servicio_id, area, preferencia in PREFERENCIA_CASOS:
        servicio = catalogo.obtener_servicio(categoria, servicio_id)
        tipo = clasificar(servicio)
        turnos, meta = construir_navegacion(categoria, servicio_id, area=area, preferencia=preferencia)
        construir_fase3(turnos, area_ya_conocida=meta["area_ya_conocida"])

        idx_precio = next(i for i, (rol, texto) in enumerate(turnos) if rol == "bot" and texto == "más información")

        if tipo == "dos_niveles":
            elegido = meta["total_mo"] if preferencia == "solo_mano_obra" else meta["total_cm"]
            turnos[idx_precio] = ("bot", rv.formatear_cop(elegido["min"]))
            titulo = (
                f"TC{n:02d} - Preferencia de precio ({preferencia}): "
                f"{servicio['nombre']} muestra el total elegido"
            )
        else:
            turnos[idx_precio] = ("bot!", "Prefieres")
            titulo = f"TC{n:02d} - Preferencia de precio: {servicio['nombre']} (un solo nivel) NO pregunta preferencia"

        nombre_archivo = f"TC{n:02d}_preferencia_precio_{categoria}_{servicio_id}.convo.txt"
        escribir(nombre_archivo, render(titulo, turnos))
        generados.append(nombre_archivo)
        n += 1
    return n, generados


# ===========================================================================
# 5) COTIZACIÓN POR ÁREA (m² / ml / sin área)
# ===========================================================================
AREA_CASOS = [
    ("pisos_paredes_pintura", "2", 25, "con_materiales"),   # m²
    ("plomeria_electricidad", "12", 15, "solo_mano_obra"),  # ml
    ("carpinteria", "25a", None, "con_materiales"),         # unidad (sin pregunta de área)
]


def generar_area(n):
    generados = []
    for categoria, servicio_id, area, preferencia in AREA_CASOS:
        servicio = catalogo.obtener_servicio(categoria, servicio_id)
        turnos, meta = construir_navegacion(categoria, servicio_id, area=area, preferencia=preferencia)
        construir_fase3(turnos, area_ya_conocida=meta["area_ya_conocida"])

        idx_precio = next(i for i, (rol, texto) in enumerate(turnos) if rol == "bot" and texto == "más información")

        if area is not None:
            elegido = meta["total_mo"] if preferencia == "solo_mano_obra" else meta["total_cm"]
            turnos[idx_precio] = ("bot", rv.formatear_cop(elegido["min"]))
        # si area es None, no hay número que verificar aquí: el propio hecho
        # de que la navegación llegue a "Prefieres" sin pasar por un paso de
        # "Perfecto ... área" ya prueba que no se preguntó el área (ver
        # `construir_navegacion`, que solo agrega ese paso si corresponde).

        titulo = f"TC{n:02d} - Cotización por {servicio['unidad_cobro']}: {servicio['nombre']}"
        nombre_archivo = f"TC{n:02d}_cotizacion_area_{categoria}_{servicio_id}.convo.txt"
        escribir(nombre_archivo, render(titulo, turnos))
        generados.append(nombre_archivo)
        n += 1
    return n, generados


# ===========================================================================
# 6) POLÍTICA DE VIÁTICOS
# ===========================================================================
VIATICOS_CASOS = [
    ("Popayán", "urbana", False, "sin_aviso_popayan_urbana"),
    ("Cali", "urbana", True, "con_aviso_otra_ciudad"),
    ("Popayán", "rural", True, "con_aviso_zona_rural"),
]


def generar_viaticos(n):
    generados = []
    for municipio, zona, aplica, slug in VIATICOS_CASOS:
        turnos, _ = construir_navegacion("plomeria_electricidad", "13a")
        turnos.append(("me", municipio))
        turnos.append(("bot", "urbana"))
        turnos.append(("me", zona))
        if aplica:
            turnos.append(("bot", "tarifa fija de visita"))
        else:
            turnos.append(("bot!", "tarifa fija de visita"))
        turnos.append(("me", DIRECCION_NEUTRA))  # el aviso va con la pregunta de dirección
        turnos.append(("bot", PREGUNTA_REFERENCIA))
        turnos.append(("me", REFERENCIA_NEUTRA))
        # 13a es "por unidad" -> Fase 3 SÍ pregunta area_m2 (no se conoce por
        # el árbol, ver construir_fase3/_campos_contacto_efectivos).
        turnos.append(("bot", "aproximada del proyecto"))
        turnos.append(("me", AREA_M2_NEUTRA))
        turnos.append(("bot", "tener listo el proyecto"))
        turnos.append(("me", PLAZO_NEUTRO))
        turnos.append(("bot", "detalle"))
        turnos.append(("me", OBSERVACIONES_NEUTRAS))
        turnos.append(("bot", "nombre"))
        turnos.append(("me", "Marcela Díaz"))
        turnos.append(("bot", "celular"))
        turnos.append(("me", "3151234567"))
        turnos.append(("bot", "correo"))
        turnos.append(("me", "marcela@correo.com"))
        turnos += turnos_horario_sin_menu()
        turnos.append(("bot", "solicitud"))

        titulo = f"TC{n:02d} - Política de viáticos: {municipio}/{zona} ({'con' if aplica else 'sin'} aviso)"
        nombre_archivo = f"TC{n:02d}_viaticos_{slug}.convo.txt"
        escribir(nombre_archivo, render(titulo, turnos))
        generados.append(nombre_archivo)
        n += 1
    return n, generados


# ===========================================================================
# 7) VALIDACIONES DE FASE 3 (data-driven parcial: usa servicios reales)
# ===========================================================================

def generar_validaciones(n):
    generados = []

    # 7.1: nombre en minúsculas -> debe aceptarse igual.
    turnos, _ = construir_navegacion("plomeria_electricidad", "13a")
    turnos.append(("me", MUNICIPIO_NEUTRO))
    turnos.append(("bot", "urbana"))
    turnos.append(("me", ZONA_NEUTRA))
    turnos.append(("bot", PREGUNTA_DIRECCION))
    turnos.append(("me", DIRECCION_NEUTRA))
    turnos.append(("bot", PREGUNTA_REFERENCIA))
    turnos.append(("me", REFERENCIA_NEUTRA))
    turnos += turnos_area_presupuesto_plazo()
    turnos.append(("bot", "detalle"))
    turnos.append(("me", "no"))
    turnos.append(("bot", "nombre"))
    turnos.append(("me", "juan perez"))
    turnos.append(("bot", "celular"))
    titulo = f"TC{n:02d} - Validación Fase 3: nombre en minúsculas se acepta"
    escribir(f"TC{n:02d}_validacion_nombre_minusculas.convo.txt", render(titulo, turnos))
    generados.append(f"TC{n:02d}_validacion_nombre_minusculas.convo.txt")
    n += 1

    # 7.2: email inválido -> reintento.
    turnos, _ = construir_navegacion("plomeria_electricidad", "13a")
    turnos.append(("me", MUNICIPIO_NEUTRO))
    turnos.append(("bot", "urbana"))
    turnos.append(("me", ZONA_NEUTRA))
    turnos.append(("bot", PREGUNTA_DIRECCION))
    turnos.append(("me", DIRECCION_NEUTRA))
    turnos.append(("bot", PREGUNTA_REFERENCIA))
    turnos.append(("me", REFERENCIA_NEUTRA))
    turnos += turnos_area_presupuesto_plazo()
    turnos.append(("bot", "detalle"))
    turnos.append(("me", "no"))
    turnos.append(("bot", "nombre"))
    turnos.append(("me", "Ana Martínez"))
    turnos.append(("bot", "celular"))
    turnos.append(("me", "3109876543"))
    turnos.append(("bot", "correo"))
    turnos.append(("me", "esto-no-es-un-email"))
    turnos.append(("bot", "correo"))
    titulo = f"TC{n:02d} - Validación Fase 3: email inválido pide reingreso"
    escribir(f"TC{n:02d}_validacion_email_invalido.convo.txt", render(titulo, turnos))
    generados.append(f"TC{n:02d}_validacion_email_invalido.convo.txt")
    n += 1

    # 7.3: celular inválido -> reintento (servicio distinto para variedad).
    turnos, _ = construir_navegacion("bano_cocina_integral", "22", preferencia="con_materiales")
    turnos.append(("me", MUNICIPIO_NEUTRO))
    turnos.append(("bot", "urbana"))
    turnos.append(("me", ZONA_NEUTRA))
    turnos.append(("bot", PREGUNTA_DIRECCION))
    turnos.append(("me", DIRECCION_NEUTRA))
    turnos.append(("bot", PREGUNTA_REFERENCIA))
    turnos.append(("me", REFERENCIA_NEUTRA))
    turnos += turnos_area_presupuesto_plazo()  # "22" es "paquete" -> también pregunta area_m2
    turnos.append(("bot", "detalle"))
    turnos.append(("me", "no"))
    turnos.append(("bot", "nombre"))
    turnos.append(("me", "Juan Pérez"))
    turnos.append(("bot", "celular"))
    turnos.append(("me", "1234"))
    turnos.append(("bot", "celular"))
    titulo = f"TC{n:02d} - Validación Fase 3: celular inválido pide reingreso"
    escribir(f"TC{n:02d}_validacion_celular_invalido.convo.txt", render(titulo, turnos))
    generados.append(f"TC{n:02d}_validacion_celular_invalido.convo.txt")
    n += 1

    # 7.4: área sin número ("no tengo idea") -> no bloquea: ofrece medidas
    # de ejemplo como botones, y elegir una sigue el flujo (servicio "3"
    # pisos, m²; tiene ambos niveles de precio -> pregunta la preferencia).
    turnos = [("me", INICIO), ("bot", "proyecto"), ("me", "pisos_paredes_pintura"), ("bot", "ajusta"),
              ("me", "1"), ("bot", "específico"), ("me", "3"), ("bot", "más se parezca a tu caso"),
              ("me", "no tengo idea"), ("bot", "medida aproximada"),
              ("me", "__area__15"), ("bot", "Prefieres")]
    titulo = f"TC{n:02d} - Validación Fase 3: área desconocida ofrece medidas de ejemplo y sigue"
    escribir(f"TC{n:02d}_validacion_area_invalida.convo.txt", render(titulo, turnos))
    generados.append(f"TC{n:02d}_validacion_area_invalida.convo.txt")
    n += 1

    return n, generados


# ===========================================================================
# 8) CAMBIO DE MODO BIDIRECCIONAL (comportamiento, no depende del JSON)
# ===========================================================================
OPENER_DESCONOCIDO = "cuéntame algo curioso sobre la construcción en Colombia"
PREGUNTA_GARANTIA = "¿Cuánto dura la garantía de los trabajos?"


def generar_cambio_modo(n):
    generados = []

    # 8.1: Árbol -> RAG -> árbol, retomando por CATEGORÍA (sin submenú).
    turnos = [
        ("me", INICIO), ("bot", "proyecto"),
        ("me", "carpinteria"), ("bot", "específico"),
        ("me", "__ir_a_rag__"), ("bot", "asesor"),
        ("me", PREGUNTA_GARANTIA), ("bot", ""),
        ("me", "quiero cotizar"), ("bot", "Retomamos"),
    ]
    titulo = f"TC{n:02d} - Cambio de modo: árbol -> RAG -> árbol retoma por categoría (carpintería, sin submenú)"
    escribir(f"TC{n:02d}_modo_arbol_rag_arbol_categoria.convo.txt", render(titulo, turnos))
    generados.append(f"TC{n:02d}_modo_arbol_rag_arbol_categoria.convo.txt")
    n += 1

    # 8.2: RAG -> árbol, iniciando cotización desde una sesión que arrancó
    # con una pregunta desconocida (nunca pisó el árbol). OPENER_DESCONOCIDO
    # menciona "construcción" -> queda como tema recordado (tema_sesion), así
    # que "quiero cotizar" pide confirmar el tema; "No, quiero otro servicio" lleva al
    # menú normal de categorías ("desde cero").
    turnos = [
        ("me", OPENER_DESCONOCIDO), ("bot", ""),
        ("me", "quiero cotizar"), ("bot", "tu solicitud es sobre"),
        ("me", "__tema_no__"), ("bot", "proyecto"),
    ]
    titulo = f"TC{n:02d} - Cambio de modo: RAG -> árbol iniciando cotización desde cero"
    escribir(f"TC{n:02d}_modo_rag_arbol_inicia.convo.txt", render(titulo, turnos))
    generados.append(f"TC{n:02d}_modo_rag_arbol_inicia.convo.txt")
    n += 1

    # 8.3: Árbol -> RAG -> árbol, retomando EN EL MENÚ DE GRUPO (categoría
    # con submenú, grupo aún no elegido).
    turnos = [
        ("me", INICIO), ("bot", "proyecto"),
        ("me", "pisos_paredes_pintura"), ("bot", "ajusta"),
        ("me", "__ir_a_rag__"), ("bot", "asesor"),
        ("me", PREGUNTA_GARANTIA), ("bot", ""),
        ("me", "quiero cotizar"), ("bot", "ajusta"),
    ]
    titulo = f"TC{n:02d} - Cambio de modo: árbol -> RAG -> árbol retoma en el menú de grupo"
    escribir(f"TC{n:02d}_modo_arbol_rag_arbol_grupo.convo.txt", render(titulo, turnos))
    generados.append(f"TC{n:02d}_modo_arbol_rag_arbol_grupo.convo.txt")
    n += 1

    # 8.4: Árbol -> RAG -> árbol, retomando EN EL MENÚ DE SERVICIO de un
    # grupo ya elegido — confirma que categoría Y grupo sobreviven juntos.
    turnos = [
        ("me", INICIO), ("bot", "proyecto"),
        ("me", "pisos_paredes_pintura"), ("bot", "ajusta"),
        ("me", "1"), ("bot", "específico"),
        ("me", "__ir_a_rag__"), ("bot", "asesor"),
        ("me", PREGUNTA_GARANTIA), ("bot", ""),
        ("me", "quiero cotizar"), ("bot", "específico"),
    ]
    titulo = f"TC{n:02d} - Cambio de modo: árbol -> RAG -> árbol retoma en el menú de servicio (categoría + grupo)"
    escribir(f"TC{n:02d}_modo_arbol_rag_arbol_servicio.convo.txt", render(titulo, turnos))
    generados.append(f"TC{n:02d}_modo_arbol_rag_arbol_servicio.convo.txt")
    n += 1

    return n, generados


# ===========================================================================
# 9) CONTEXTO DE CATEGORÍA HACIA RAG
# ===========================================================================

def generar_contexto_rag(n):
    """
    IMPORTANTE: mientras `sesion.en_arbol` sigue en True (justo tras elegir
    categoría, parado en el menú de servicio), TODO mensaje se trata como
    intento de botón del árbol (ver `router.handle_message`, paso 1) — un
    texto libre ahí lo responde el asesor RAG con el contexto del paso
    (dic-2026) o, si por casualidad calza con una FAQ de las reglas, se
    responde ahí mismo (ver `_avanzar_arbol`, chequeo de FAQ en modo
    estructurado). Para probar de verdad el sesgo de categoría hacia el
    RAG hay que SALIR del árbol primero con el botón "Tengo una duda"
    (`__ir_a_rag__`), que pone `en_arbol=False` pero conserva
    `arbol_categoria` — ese es el hint que usa el retriever.
    """
    generados = []

    s11 = catalogo.obtener_servicio("plomeria_electricidad", "11")
    s8d = catalogo.obtener_servicio("fachada_exteriores", "8d")

    turnos = [
        ("me", INICIO), ("bot", "proyecto"),
        ("me", "plomeria_electricidad"), ("bot", "específico"),
        ("me", "__ir_a_rag__"), ("bot", "asesor"),
        ("me", "¿cuánto cuesta cambiar la tubería de agua potable?"),
        ("bot", rv.formatear_cop(s11["precio_solo_mano_obra"]["min"])),
    ]
    titulo = f"TC{n:02d} - Contexto de categoría hacia RAG: pregunta de precio tras elegir plomería/electricidad"
    escribir(f"TC{n:02d}_contexto_rag_plomeria.convo.txt", render(titulo, turnos))
    generados.append(f"TC{n:02d}_contexto_rag_plomeria.convo.txt")
    n += 1

    turnos = [
        ("me", INICIO), ("bot", "proyecto"),
        ("me", "fachada_exteriores"), ("bot", "específico"),
        ("me", "__ir_a_rag__"), ("bot", "asesor"),
        ("me", "¿cuánto cuesta solo la pintura exterior tipo caucho de la fachada, sin reparar ni estucar nada?"),
        ("bot", rv.formatear_cop(s8d["precio_solo_mano_obra"]["min"])),
    ]
    titulo = f"TC{n:02d} - Contexto de categoría hacia RAG: pregunta de precio tras elegir fachada/exteriores"
    escribir(f"TC{n:02d}_contexto_rag_fachada.convo.txt", render(titulo, turnos))
    generados.append(f"TC{n:02d}_contexto_rag_fachada.convo.txt")
    n += 1

    # Control: el hint de categoría NO debe distorsionar una pregunta que
    # claramente es sobre otro tema (garantía, no carpintería).
    turnos = [
        ("me", INICIO), ("bot", "proyecto"),
        ("me", "carpinteria"), ("bot", "específico"),
        ("me", "__ir_a_rag__"), ("bot", "asesor"),
        ("me", PREGUNTA_GARANTIA),
        ("bot", "garant"),
    ]
    titulo = f"TC{n:02d} - Contexto de categoría hacia RAG: control — pregunta de otro tema no se distorsiona"
    escribir(f"TC{n:02d}_contexto_rag_control_sin_distorsion.convo.txt", render(titulo, turnos))
    generados.append(f"TC{n:02d}_contexto_rag_control_sin_distorsion.convo.txt")
    n += 1

    return n, generados


# ===========================================================================
# 10) DETECCIÓN DE URGENCIA
# ===========================================================================
URGENCIA_CASOS = [
    ("el techo gotea desde ayer, necesito que lo revisen", True, "gotea"),
    ("tengo una grieta grande en la pared de la sala", True, "grieta"),
    ("el tomacorriente de la cocina no funciona", True, "no_funciona"),
    ("me gustaría cambiar el color de la sala, sin afán", False, "normal"),
]


def generar_urgencia(n):
    generados = []
    for observacion, es_critica, slug in URGENCIA_CASOS:
        turnos, _ = construir_navegacion("plomeria_electricidad", "13a")
        turnos.append(("me", MUNICIPIO_NEUTRO))
        turnos.append(("bot", "urbana"))
        turnos.append(("me", ZONA_NEUTRA))
        turnos.append(("bot", PREGUNTA_DIRECCION))
        turnos.append(("me", DIRECCION_NEUTRA))
        turnos.append(("bot", PREGUNTA_REFERENCIA))
        turnos.append(("me", REFERENCIA_NEUTRA))
        turnos += turnos_area_presupuesto_plazo()
        turnos.append(("bot", "detalle"))
        turnos.append(("me", observacion))
        turnos.append(("bot", "urgente") if es_critica else ("bot!", "urgente"))
        titulo = (
            f"TC{n:02d} - Detección de urgencia: "
            + (f"palabra clave '{slug}' marca CRÍTICA" if es_critica else "sin palabras clave queda NORMAL")
        )
        nombre_archivo = f"TC{n:02d}_urgencia_{slug}.convo.txt"
        escribir(nombre_archivo, render(titulo, turnos))
        generados.append(nombre_archivo)
        n += 1
    return n, generados


# ===========================================================================
# 11) INFORMACIÓN BLOQUEADA (asesor RAG) — regresión de la ronda de
#     validación manual ya hecha en conversación (2 permitidos + 2 no
#     permitidos ya validados como regresión, + 2 permitidos y 2 no
#     permitidos nuevos con otra redacción).
# ===========================================================================
INFO_BLOQUEADA_CASOS = [
    # "certifica" (no "certificad"): la respuesta correcta suele decir
    # "certificación vigente", que no contiene "certificad".
    ("permitido_alturas_general", "¿Tienen certificado de trabajo en alturas para el personal?", "certifica"),
    # Se deja "afiliad" a propósito: lo esperado es que confirme que el
    # personal está afiliado, no que mencione "la afiliación" para decir
    # que no tiene el dato.
    ("permitido_arl_general", "¿Su personal está afiliado a la ARL?", "afiliad"),
    ("permitido_seguridad_general", "¿Es seguro contratarlos? ¿Tienen todo en regla con la seguridad laboral?", "seguridad"),
    ("permitido_alturas_general_v2", "¿Cuentan con equipo certificado para trabajos en altura, como fachadas?", "certifica"),
    ("no_permitido_documento_alturas", "¿Me pueden enviar el certificado de alturas del trabajador que va a venir a mi casa?", "visita"),
    ("no_permitido_cedula", "Necesito que me pasen la cédula del señor que va a hacer el trabajo en mi casa.", "administrativ"),
    ("no_permitido_documento_arl", "¿Me pueden compartir el certificado de afiliación a la ARL del trabajador asignado a mi proyecto?", "administrativ"),
    ("no_permitido_terminos_pago", "¿Cómo es la forma de pago? ¿Cuánto de anticipo tengo que dar antes de que empiecen?", "visita"),
]


def generar_info_bloqueada(n):
    generados = []
    for slug, pregunta, esperado in INFO_BLOQUEADA_CASOS:
        turnos = [("me", OPENER_DESCONOCIDO), ("bot", ""), ("me", pregunta), ("bot", esperado)]
        titulo = f"TC{n:02d} - Información bloqueada: {slug}"
        nombre_archivo = f"TC{n:02d}_info_bloqueada_{slug}.convo.txt"
        escribir(nombre_archivo, render(titulo, turnos))
        generados.append(nombre_archivo)
        n += 1
    return n, generados


# ===========================================================================
# 12) OFF-TOPIC DURANTE EL ÁRBOL
# ===========================================================================

def generar_offtopic(n):
    generados = []

    turnos = [("me", INICIO), ("bot", "proyecto"), ("me", "Cuéntame un chiste sobre gatos"), ("bot", "seguimos con tu cotización")]
    titulo = f"TC{n:02d} - Off-topic durante el árbol: responde el asesor y se repite el menú de categorías"
    escribir(f"TC{n:02d}_offtopic_menu_categoria.convo.txt", render(titulo, turnos))
    generados.append(f"TC{n:02d}_offtopic_menu_categoria.convo.txt")
    n += 1

    turnos = [
        ("me", INICIO), ("bot", "proyecto"),
        ("me", "pisos_paredes_pintura"), ("bot", "ajusta"),
        ("me", "1"), ("bot", "específico"),
        ("me", "¿cuál es tu música favorita?"), ("bot", "seguimos con tu cotización"),
    ]
    titulo = f"TC{n:02d} - Off-topic durante el árbol: responde el asesor y se repite el menú de servicios"
    escribir(f"TC{n:02d}_offtopic_menu_servicio.convo.txt", render(titulo, turnos))
    generados.append(f"TC{n:02d}_offtopic_menu_servicio.convo.txt")
    n += 1

    return n, generados


# ===========================================================================
# 13) "NO ESTOY SEGURO" -> ASESOR RAG
# ===========================================================================

def generar_no_seguro(n):
    turnos = [("me", INICIO), ("bot", "proyecto"), ("me", "no_seguro"), ("bot", "asesor")]
    titulo = f"TC{n:02d} - 'No estoy seguro' en el menú de categorías conecta con el asesor"
    nombre_archivo = f"TC{n:02d}_no_estoy_seguro.convo.txt"
    escribir(nombre_archivo, render(titulo, turnos))
    return n + 1, [nombre_archivo]


# ===========================================================================
# 14) FAQs DEL ASESOR (8 rápidas por reglas + 2 forzadas por RAG)
# ===========================================================================
FAQS_RAPIDAS = [
    ("materiales_propios", "¿Qué pasa si yo pongo mis materiales propios?", "Solo mano de obra"),
    ("factores_precio", "¿Qué aumenta el costo del trabajo?", "andamios"),
    ("tamano_proyecto", "¿Tienen un tamaño mínimo de proyecto?", "límite de tamaño"),
    ("cambios_alcance", "¿Qué pasa si pido cambios durante la obra?", "se cotizan por separado"),
    ("cielo_raso", "¿Qué material usan para el cielo raso?", "PVC"),
    ("presencia_visita", "¿Debo estar presente en la visita?", "resolver dudas"),
    ("portafolio", "Cuéntame sobre su portafolio y experiencia", "Batallón"),
    ("repello_estuco", "Explícame qué es estuco", "acabado fino"),
]

FAQS_FORZADAS_RAG = [
    # "rápid" (no "steel framing", que ya viene en la pregunta y el bot lo
    # repetiría siempre): la respuesta debe explicar la ventaja de rapidez
    # de la construcción liviana.
    ("sistemas_construccion", "¿solo trabajan con ladrillo tradicional o también manejan sistemas más rápidos como steel framing?", "rápid"),
    ("pisos_opciones", "si el repello del baño está dañado, ¿toca cambiarlo todo o solo la cerámica?", "dañado"),
]


def generar_faqs(n):
    generados = []
    for slug, pregunta, esperado in FAQS_RAPIDAS:
        turnos = [("me", pregunta), ("bot", esperado)]
        titulo = f"TC{n:02d} - FAQ (motor de reglas): {slug}"
        nombre_archivo = f"TC{n:02d}_faq_regla_{slug}.convo.txt"
        escribir(nombre_archivo, render(titulo, turnos))
        generados.append(nombre_archivo)
        n += 1

    for slug, pregunta, esperado in FAQS_FORZADAS_RAG:
        turnos = [("me", OPENER_DESCONOCIDO), ("bot", ""), ("me", pregunta), ("bot", esperado)]
        titulo = f"TC{n:02d} - FAQ (asesor RAG, redacción distinta): {slug}"
        nombre_archivo = f"TC{n:02d}_faq_rag_{slug}.convo.txt"
        escribir(nombre_archivo, render(titulo, turnos))
        generados.append(nombre_archivo)
        n += 1

    return n, generados


# ===========================================================================
# 15) CONSISTENCIA REPETIDA (ANTI-ALUCINACIÓN) — 5 sesiones independientes
# ===========================================================================
PREGUNTA_CONSISTENCIA = "¿cuánto cuesta la pintura de dos manos, solo mano de obra?"


def generar_consistencia(n):
    # Servicio 8b, columna "Solo mano de obra", leída del catálogo en vivo
    # (antes estaba escrita a mano y quedó desactualizada con los precios 2026-10).
    servicio = catalogo.obtener_servicio("pisos_paredes_pintura", "8b")
    monto = rv.formatear_cop(servicio["precio_solo_mano_obra"]["min"], con_simbolo=False)
    generados = []
    for i in range(1, 6):
        turnos = [("me", OPENER_DESCONOCIDO), ("bot", ""), ("me", PREGUNTA_CONSISTENCIA), ("bot", monto)]
        titulo = f"TC{n:02d} - Consistencia anti-alucinación, corrida {i}/5: pintura 2 manos solo M.O."
        nombre_archivo = f"TC{n:02d}_consistencia_precio_corrida{i}.convo.txt"
        escribir(nombre_archivo, render(titulo, turnos))
        generados.append(nombre_archivo)
        n += 1
    return n, generados


# ===========================================================================
# 16) CONTROL POR BOTONES DEL SERVICIO 8b (árbol determinístico, no LLM) —
#     mismo servicio exacto que TC83-87 (RAG, columna equivocada 5/5).
#     La ruta del árbol nunca pasa por el LLM (ver
#     `conversation_manager._formatear_precio_resultado`): sirve de
#     evidencia directa de que el bug de columna es del asesor RAG, no de
#     la cotización determinística.
# ===========================================================================

def generar_control_servicio_8b(n):
    servicio = catalogo.obtener_servicio("pisos_paredes_pintura", "8b")
    turnos, meta = construir_navegacion("pisos_paredes_pintura", "8b", area=1, preferencia="solo_mano_obra")
    idx_precio = next(i for i, (rol, texto) in enumerate(turnos) if rol == "bot" and texto == "más información")
    total_mo = meta["total_mo"]
    turnos[idx_precio] = ("bot", rv.formatear_cop(total_mo["min"]))
    titulo = (
        f"TC{n:02d} - Control por botones (árbol, sin LLM): {servicio['nombre']}, "
        "solo mano de obra -> total correcto, mismo servicio que la regresión RAG de TC83-87"
    )
    nombre_archivo = f"TC{n:02d}_control_arbol_servicio_8b.convo.txt"
    escribir(nombre_archivo, render(titulo, turnos))
    return n + 1, [nombre_archivo]


# ===========================================================================
# 17) BOTÓN "← VOLVER" (árbol + Fase 3) — sin LLM, solo reglas
#     Valor interno del botón: "__volver__" (ver servicios_catalogo.SENTINEL_VOLVER).
# ===========================================================================
VOLVER = "__volver__"
FRASE_VOLVER = "un paso atrás"
# Pregunta del paso "area" para servicios por m² (ver
# conversation_manager._texto_pregunta_area). Ya no contiene la palabra
# "área": se pregunta "¿cuántos metros cuadrados (m²) mide…?".
PREGUNTA_AREA_M2 = "metros cuadrados"


def generar_volver(n):
    archivos = []

    def emitir(slug, titulo, turnos):
        nonlocal n
        nombre = f"TC{n:02d}_{slug}.convo.txt"
        escribir(nombre, render(f"TC{n:02d} - {titulo}", turnos))
        archivos.append(nombre)
        n += 1

    # Grupo "2" (Paredes, repello y estuco) tiene, a su vez, un nivel
    # adicional de submenú (ver `servicios_catalogo.SUBGRUPOS_GRUPO`): 8
    # servicios reales seguía por encima de la Ley de Miller incluso como
    # submenú de sección, así que se partió en "preparacion" (demolición +
    # repello) y "acabado_estuco" (estuco). "repello" (bloque b) matcha
    # varios servicios SOLO dentro de "preparacion".
    subgrupos_g2 = catalogo.subgrupos_de_grupo("pisos_paredes_pintura", "2")
    servicios_prep = subgrupos_g2["preparacion"]["servicios"]
    primero_g2 = servicios_prep[0]["id"]
    serv_1 = catalogo.obtener_servicio("pisos_paredes_pintura", "1")   # solo mano de obra, por m²
    serv_3 = catalogo.obtener_servicio("pisos_paredes_pintura", "3")   # dos niveles, por m²
    total_1 = multiplicar(serv_1["precio_solo_mano_obra"], 10)
    total_3_mo = multiplicar(serv_3["precio_solo_mano_obra"], 30)

    # a) servicio (con subgrupo) -> Volver -> subgrupo -> Volver -> menú de
    #    grupos de la MISMA categoría (no el inicio): se prueba eligiendo
    #    otro grupo a continuación.
    emitir(
        "volver_servicio_a_grupos",
        "Volver desde el menú de servicios regresa al subgrupo/grupo correcto, no al inicio",
        [
            ("me", INICIO), ("bot", "proyecto"),
            ("me", "pisos_paredes_pintura"), ("bot", "ajusta"),
            ("me", "2"), ("bot", "ajusta"),
            ("me", "preparacion"), ("bot", "específico"),
            ("me", VOLVER), ("bot", "ajusta"),
            ("me", VOLVER), ("bot", "ajusta"),
            ("me", "1"), ("bot", "específico"),
        ],
    )

    # b) desambiguación -> Volver -> menú de servicios del subgrupo
    emitir(
        "volver_desambiguacion",
        "Volver desde la desambiguación regresa al menú de servicios del subgrupo",
        [
            ("me", INICIO), ("bot", "proyecto"),
            ("me", "pisos_paredes_pintura"), ("bot", "ajusta"),
            ("me", "2"), ("bot", "ajusta"),
            ("me", "preparacion"), ("bot", "específico"),
            ("me", "repello"), ("bot", "varias opciones"),
            ("me", VOLVER), ("bot", FRASE_VOLVER),
            ("me", primero_g2), ("bot", "Perfecto"),
        ],
    )

    # c) preferencia -> Volver -> área -> Volver -> servicio -> otro servicio:
    #    el total mostrado es el del servicio NUEVO (nada del anterior).
    emitir("volver_cambio_de_servicio", "Cambio de servicio a mitad de camino: el total es el del servicio nuevo", [
        ("me", INICIO), ("bot", "proyecto"),
        ("me", "pisos_paredes_pintura"), ("bot", "ajusta"),
        ("me", "1"), ("bot", "específico"),
        ("me", "3"), ("bot", PREGUNTA_AREA_M2),
        ("me", "30 m2"), ("bot", "Prefieres"),
        ("me", VOLVER), ("bot", PREGUNTA_AREA_M2),
        ("me", VOLVER), ("bot", FRASE_VOLVER),
        ("me", "1"), ("bot", PREGUNTA_AREA_M2),
        ("me", "10 m2"), ("bot", rv.formatear_cop(total_1["min"])),
    ])

    # d) Fase 3 (primera pregunta) -> Volver -> agregar_servicio -> Volver ->
    #    mas_info -> Volver -> preferencia (recién ahí se descarta el
    #    servicio); se cambia la preferencia y el total se recalcula (solo
    #    mano de obra, no el previo). Addendum (selección de múltiples
    #    servicios): Volver desde Fase 3 ya NO salta directo a
    #    "preferencia_precio" — primero pasa por "agregar_servicio" y
    #    "mas_info" (el servicio recién resuelto sigue acumulado en esos
    #    dos pasos), 2 Volver más que antes del addendum.
    emitir("volver_fase3_a_preferencia", "Volver desde Fase 3 regresa a la preferencia y recalcula el total", [
        ("me", INICIO), ("bot", "proyecto"),
        ("me", "pisos_paredes_pintura"), ("bot", "ajusta"),
        ("me", "1"), ("bot", "específico"),
        ("me", "3"), ("bot", PREGUNTA_AREA_M2),
        ("me", "30 m2"), ("bot", "Prefieres"),
        ("me", "con_materiales"), ("bot", "más información"),
        ("me", SENTINEL_SEGUIMOS), ("bot", "cotización"),
        ("me", SENTINEL_IR_COTIZACION), ("bot", PREGUNTA_AUTORIZACION),
        ("me", SENTINEL_ACEPTO_DATOS), ("bot", PREGUNTA_UBICACION),
        ("me", VOLVER), ("bot", PREGUNTA_AUTORIZACION),
        ("me", VOLVER), ("bot", "agregar"),
        ("me", VOLVER), ("bot", "más información"),
        ("me", VOLVER), ("bot", "Prefieres"),
        ("me", "solo_mano_obra"), ("bot", rv.formatear_cop(total_3_mo["min"])),
    ])

    # e) Volver escrito a mano ("atrás") en el paso de texto libre del área
    emitir("volver_texto_libre_area", "Escribir 'atrás' en el paso de área equivale al botón Volver", [
        ("me", INICIO), ("bot", "proyecto"),
        ("me", "pisos_paredes_pintura"), ("bot", "ajusta"),
        ("me", "1"), ("bot", "específico"),
        ("me", "3"), ("bot", PREGUNTA_AREA_M2),
        ("me", "atrás"), ("bot", FRASE_VOLVER),
    ])

    # f) dentro de Fase 3: de la zona vuelve al municipio y se puede responder distinto
    emitir("volver_dentro_de_fase3", "Volver dentro de Fase 3 regresa a la pregunta anterior", [
        ("me", INICIO), ("bot", "proyecto"),
        ("me", "plomeria_electricidad"), ("bot", "específico"),
        ("me", "13a"), ("bot", "más información"),
        ("me", SENTINEL_SEGUIMOS), ("bot", "cotización"),
        ("me", SENTINEL_IR_COTIZACION), ("bot", PREGUNTA_AUTORIZACION),
        ("me", SENTINEL_ACEPTO_DATOS), ("bot", PREGUNTA_UBICACION),
        ("me", SENTINEL_SIN_MAPA), ("bot", "municipio"),
        ("me", "Popayán"), ("bot", "urbana o rural"),
        ("me", VOLVER), ("bot", "pregunta anterior"),
        ("me", "Cali"), ("bot", "urbana o rural"),
    ])

    return n, archivos


# ===========================================================================
# 18) BOTÓN "QUIERO COTIZAR" EN RESPUESTAS DEL ASESOR RAG
#     Solo aparece si el mensaje que disparó al RAG mencionó una categoría real.
#     Botium solo lee el texto de la respuesta: la invitación "con el botón de
#     abajo" es la señal textual de que el botón viaja en `options`.
# ===========================================================================
def generar_boton_cotizar(n):
    archivos = []

    def emitir(slug, titulo, turnos):
        nonlocal n
        nombre = f"TC{n:02d}_{slug}.convo.txt"
        escribir(nombre, render(f"TC{n:02d} - {titulo}", turnos))
        archivos.append(nombre)
        n += 1

    emitir("rag_boton_cotizar_con_categoria",
           "RAG: una obra concreta se anota; el botón pide confirmar ESA obra y la cotiza sin menús", [
        ("me", "cuánto cuesta cambiar la cerámica de un baño"), ("bot", "Anoté lo que me contaste"),
        ("me", "Quiero cotizar"), ("bot", "esto que me contaste"),
        ("me", "__tema_si__"), ("bot", "Retomo lo que me contaste"),
    ])
    # Primer turno de la sesión -> gancho general n.° 1 (rotan por turno,
    # ver apps/chatbot/engine/respuesta_rag.py).
    emitir("rag_pregunta_suelta_cierra_con_gancho",
           "RAG: una pregunta suelta sin categoría también cierra invitando a cotizar", [
        ("me", "aceptan pagos con tarjeta de crédito"), ("bot", "Arrancamos con tu cotización"),
    ])
    return n, archivos


# ===========================================================================
# 19) MEMORIA ESTRUCTURADA DE LA SESIÓN (`tema_sesion`)
#     "quiero cotizarlo" sin nombrar la categoría -> pregunta de confirmación
#     con botones "Sí, es eso" / "No, quiero otro servicio" (nunca entra en silencio).
# ===========================================================================
SI_TEMA = "__tema_si__"
NO_TEMA = "__tema_no__"


def generar_tema_sesion(n):
    archivos = []

    def emitir(slug, titulo, turnos):
        nonlocal n
        nombre = f"TC{n:02d}_{slug}.convo.txt"
        escribir(nombre, render(f"TC{n:02d} - {titulo}", turnos))
        archivos.append(nombre)
        n += 1

    emitir("tema_cotizarlo_pregunta_y_confirma",
           "Tema recordado: 'quiero cotizarlo' pregunta por la obra que contó y 'Sí' la cotiza", [
        ("me", "cuánto cuesta cambiar la cerámica de un baño"), ("bot", "precio estimado"),
        ("me", "quiero cotizarlo"), ("bot", "cambiar la cerámica de un baño"),
        ("me", SI_TEMA), ("bot", "Retomo lo que me contaste"),
    ])
    emitir("tema_faq_cielo_raso_cotizarlo",
           "Tema recordado desde una FAQ (cielo raso): 'ayúdenme a avanzar con eso' pregunta el tema", [
        ("me", "cuánto cuesta un cielo raso"), ("bot", "PVC"),
        ("me", "ayúdenme a avanzar con eso"), ("bot", "un cielo raso"),
    ])
    emitir("tema_no_elegir_otra",
           "Tema recordado: 'No, quiero otro servicio' muestra el menú normal de categorías", [
        ("me", "cuánto cuesta cambiar la cerámica de un baño"), ("bot", "precio estimado"),
        ("me", "quiero cotizarlo"), ("bot", "esto que me contaste"),
        ("me", NO_TEMA), ("bot", "tipo de proyecto"),
    ])
    emitir("tema_cambio_de_tema",
           "Cambio real de tema A -> B: la confirmación pregunta por B, no por A", [
        ("me", "cuánto cuesta cambiar la cerámica de un baño"), ("bot", "precio estimado"),
        ("me", "y cuánto cuestan las ventanas en aluminio"), ("bot", "precio estimado"),
        ("me", "quiero cotizarlo"), ("bot", "las ventanas en aluminio"),
    ])
    emitir("tema_sin_tema_previo_menu_normal",
           "Sin tema previo: 'quiero cotizarlo' cae al menú normal de categorías", [
        ("me", "quiero cotizarlo"), ("bot", "tipo de proyecto"),
    ])
    emitir("singular_puerta_ofrece_boton",
           "Singular: 'una puerta' ahora se detecta como categoría y el asesor ofrece el botón", [
        ("me", "cuánto cuesta cambiar una puerta"), ("bot", "precio estimado"),
    ])
    return n, archivos


# ===========================================================================
# 18) INTENCIÓN DE AGENDAR (incidente: el RAG inventó fechas/horas al pedirle
#     agendar una visita) — "agendar" debe entrar al árbol como "quiero
#     cotizar", nunca quedarse en modo IA inventando una respuesta. Ver
#     `nlp_engine._es_intencion_agendar` y la REGLA DE AGENDAMIENTO agregada
#     al prompt del RAG (`chatbot_p8/src/prompts.py`) como red de seguridad
#     adicional para frases que este punto no capture — esa red se valida a
#     mano (depende de texto generado por el LLM, demasiado no-determinista
#     para una aserción de Botium confiable; mismo criterio que TC83-87).
# ===========================================================================
def generar_agendar(n):
    archivos = []

    def emitir(slug, titulo, turnos):
        nonlocal n
        nombre = f"TC{n:02d}_{slug}.convo.txt"
        escribir(nombre, render(f"TC{n:02d} - {titulo}", turnos))
        archivos.append(nombre)
        n += 1

    emitir(
        "agendar_visita_tras_rag_no_alucina",
        "Reproduce el incidente: tras preguntar por cubierta/techo al RAG, "
        "'agendar una visita' entra al árbol en vez de inventar fechas",
        [
            # "cubierta"/"techo" no mapean a ninguna categoría real del
            # árbol (ver HINT_BUSQUEDA_RAG), así que esta pregunta no deja
            # tema recordado — no se afirma nada sobre el texto que
            # responda el RAG aquí (LLM, no determinista); lo que se
            # prueba es el turno siguiente.
            ("me", "qué tipos de cubierta o techo manejan"), ("bot", ""),
            ("me", "quisiera agendar una visita"), ("bot", "tipo de proyecto"),
        ],
    )
    emitir(
        "agendar_visita_sin_tema_previo",
        "'quiero agendar una visita' sin tema previo cae al menú normal de categorías",
        [
            ("me", "quiero agendar una visita"), ("bot", "tipo de proyecto"),
        ],
    )
    emitir(
        "agendar_cita_variante",
        "Variante 'agendar cita' (sin la palabra 'visita') también entra al árbol",
        [
            ("me", "agendar cita"), ("bot", "tipo de proyecto"),
        ],
    )
    emitir(
        "agendar_programar_visita_tecnica_variante",
        "Variante 'quisiera programar una visita técnica' también entra al árbol",
        [
            ("me", "quisiera programar una visita técnica"), ("bot", "tipo de proyecto"),
        ],
    )
    return n, archivos


# ===========================================================================
# 19) SELECCIÓN DE MÚLTIPLES SERVICIOS (addendum): "¿más información o
#     seguimos?" y "¿agregar otro servicio o ir a la cotización?" tras
#     resolver cada servicio; Fase 3 una sola vez, con el resumen de TODOS
#     los servicios acumulados. El botón "Más información" en sí (necesita
#     al RAG) se deja fuera de Botium por lo mismo que TC81-87: depende de
#     texto generado por el LLM, demasiado no-determinista para una
#     aserción confiable — se valida a mano (ver resumen de la tarea) y con
#     un test de router mockeado (test_routing_normalizacion.py).
# ===========================================================================
def generar_seleccion_multiple(n):
    archivos = []

    def emitir(slug, titulo, turnos):
        nonlocal n
        nombre = f"TC{n:02d}_{slug}.convo.txt"
        escribir(nombre, render(f"TC{n:02d} - {titulo}", turnos))
        archivos.append(nombre)
        n += 1

    emitir(
        "seleccion_multiple_dos_servicios_resumen_y_total",
        "Dos servicios de categorías distintas: el resumen final trae el desglose de cada uno + el total sumado",
        [
            ("me", INICIO), ("bot", "proyecto"),
            ("me", "pisos_paredes_pintura"), ("bot", "ajusta"),
            ("me", "1"), ("bot", "específico"),
            ("me", "1"), ("bot", "Perfecto"),
            ("me", "10 m2"), ("bot", "más información"),
            ("me", SENTINEL_SEGUIMOS), ("bot", "1 servicio"),
            ("me", "__agregar_servicio__"), ("bot", "proyecto"),
            ("me", "plomeria_electricidad"), ("bot", "específico"),
            ("me", "13a"), ("bot", "más información"),
            ("me", SENTINEL_SEGUIMOS), ("bot", "2 servicios"),
            ("me", SENTINEL_IR_COTIZACION), ("bot", "Resumen de tu solicitud"),
        ],
    )

    emitir(
        "seleccion_multiple_volver_conserva_servicio_acumulado",
        "Volver desde 'agregar_servicio' regresa a 'más información' del servicio recién "
        "resuelto, que SIGUE acumulado (no se descarta con un solo Volver)",
        [
            ("me", INICIO), ("bot", "proyecto"),
            ("me", "plomeria_electricidad"), ("bot", "específico"),
            ("me", "13a"), ("bot", "más información"),
            ("me", SENTINEL_SEGUIMOS), ("bot", "cotización"),
            ("me", VOLVER), ("bot", "más información"),
            ("me", VOLVER), ("bot", "específico"),
        ],
    )
    return n, archivos


# ===========================================================================
# 20) HORARIO DE LA VISITA: último paso de Fase 3, por menú desplegable de
#     franjas de lunes. Aquí el caso "escribe en vez de usar el menú": el
#     bot le pide usar el menú y, al segundo intento, cierra la solicitud
#     sin fecha (el equipo la agenda). Ver `turnos_horario_sin_menu`.
# ===========================================================================
def generar_horario_visita(n):
    turnos, _ = construir_navegacion("plomeria_electricidad", "13a")
    turnos.append(("me", MUNICIPIO_NEUTRO))
    turnos.append(("bot", "urbana"))
    turnos.append(("me", ZONA_NEUTRA))
    turnos.append(("bot", PREGUNTA_DIRECCION))
    turnos.append(("me", DIRECCION_NEUTRA))
    turnos.append(("bot", PREGUNTA_REFERENCIA))
    turnos.append(("me", REFERENCIA_NEUTRA))
    turnos += turnos_area_presupuesto_plazo()
    turnos.append(("bot", "detalle"))
    turnos.append(("me", "no"))
    turnos.append(("bot", "nombre"))
    turnos.append(("me", "Laura Gómez"))
    turnos.append(("bot", "celular"))
    turnos.append(("me", "3201234567"))
    turnos.append(("bot", "correo"))
    turnos.append(("me", "laura@correo.com"))
    turnos.append(("bot", PREGUNTA_RESUMEN))
    turnos.append(("me", SENTINEL_CONFIRMAR_RESUMEN))
    turnos.append(("bot", PREGUNTA_HORARIO))
    turnos.append(("me", "el martes a las 3pm"))  # no es una franja del menú
    turnos.append(("bot", "Solo agendamos visitas los lunes"))
    turnos.append(("me", "mejor el miércoles"))  # 2do intento -> cierra sin fecha
    turnos.append(("bot", "acordar el día y la hora"))
    titulo = f"TC{n:02d} - Validación Fase 3: horario escrito a mano pide usar el menú y luego cierra sin fecha"
    nombre_archivo = f"TC{n:02d}_validacion_horario_visita_texto_libre.convo.txt"
    escribir(nombre_archivo, render(titulo, turnos))
    return n + 1, [nombre_archivo]


# ===========================================================================
# 21) AUTORIZACIÓN DE TRATAMIENTO DE DATOS (Ley 1581 de 2012): antes del
#     primer dato personal. "No acepto" no registra la solicitud y ofrece
#     WhatsApp o seguir con el asesor; "← Volver" desde la primera pregunta
#     de Fase 3 vuelve a pedir la autorización. La ruta "Acepto" ya la
#     recorren todos los casos que pasan por `construir_navegacion`.
# ===========================================================================
def generar_autorizacion_datos(n):
    archivos = []

    def emitir(slug, titulo, turnos):
        nonlocal n
        nombre = f"TC{n:02d}_{slug}.convo.txt"
        escribir(nombre, render(f"TC{n:02d} - {titulo}", turnos))
        archivos.append(nombre)
        n += 1

    hasta_autorizacion = [
        ("me", INICIO), ("bot", "proyecto"),
        ("me", "plomeria_electricidad"), ("bot", "específico"),
        ("me", "13a"), ("bot", "más información"),
        ("me", SENTINEL_SEGUIMOS), ("bot", "cotización"),
        ("me", SENTINEL_IR_COTIZACION), ("bot", PREGUNTA_AUTORIZACION),
    ]

    emitir(
        "autorizacion_datos_no_acepto",
        "Autorización de datos: 'No acepto' no registra la solicitud y ofrece WhatsApp; "
        "'quiero cotizar' vuelve a pedir la autorización",
        hasta_autorizacion + [
            ("me", SENTINEL_NO_ACEPTO_DATOS), ("bot", "no podemos registrar la solicitud"),
            ("me", "Quiero cotizar"), ("bot", PREGUNTA_AUTORIZACION),
        ],
    )

    emitir(
        "autorizacion_datos_volver",
        "Autorización de datos: Volver desde la primera pregunta de Fase 3 la vuelve a pedir, "
        "y Volver desde la autorización regresa a 'agregar servicio'",
        hasta_autorizacion + [
            ("me", SENTINEL_ACEPTO_DATOS), ("bot", PREGUNTA_UBICACION),
            ("me", VOLVER), ("bot", PREGUNTA_AUTORIZACION),
            ("me", VOLVER), ("bot", "agregar"),
        ],
    )
    return n, archivos


if __name__ == "__main__":
    n = 11
    todos = []
    n, gen = generar_ruta_feliz(n); todos += gen
    n, gen = generar_desambiguacion(n); todos += gen
    n, gen = generar_fallback(n); todos += gen
    n, gen = generar_preferencia(n); todos += gen
    n, gen = generar_area(n); todos += gen
    n, gen = generar_viaticos(n); todos += gen
    n, gen = generar_validaciones(n); todos += gen
    n, gen = generar_cambio_modo(n); todos += gen
    n, gen = generar_contexto_rag(n); todos += gen
    n, gen = generar_urgencia(n); todos += gen
    n, gen = generar_info_bloqueada(n); todos += gen
    n, gen = generar_offtopic(n); todos += gen
    n, gen = generar_no_seguro(n); todos += gen
    n, gen = generar_faqs(n); todos += gen
    n, gen = generar_consistencia(n); todos += gen
    n, gen = generar_control_servicio_8b(n); todos += gen
    n, gen = generar_volver(n); todos += gen
    n, gen = generar_boton_cotizar(n); todos += gen
    n, gen = generar_tema_sesion(n); todos += gen
    n, gen = generar_agendar(n); todos += gen
    n, gen = generar_seleccion_multiple(n); todos += gen
    n, gen = generar_horario_visita(n); todos += gen
    n, gen = generar_autorizacion_datos(n); todos += gen

    print(f"Generados {len(todos)} archivos, próximo número libre: TC{n:02d}")
    for g in todos:
        print(" -", g)
