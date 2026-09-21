"""
Parser determinista de servicios p8 -> arbol_servicios.json

Extrae, de los documentos fuente en `data/documentos/`:
    - Servicios_Remodelacion_P8_ACTUALIZADO.md
    - Servicios_Construccion_P8_ACTUALIZADO.md

una lista estructurada de servicios (id, nombre, descripcion, unidad_cobro,
precios, roles, observaciones) más una asignación a categorías de menú
(Fase 1 del arbol de decision del chatbot).

Es un parser basado en regex sobre la estructura Markdown de los documentos,
NO una transcripcion manual: toda cifra en el JSON de salida proviene de un
match de regex sobre el texto fuente, nunca de interpretacion del modelo.

Diseño extensible:
    - Las categorias viven en una lista (CATEGORY_DEFS), no en un enum fijo:
      agregar una 7a categoria de datos es agregar un dict a la lista.
    - El parser de precios no asume "maximo 2 niveles": recorre cada linea
      de la seccion de precio y clasifica por prefijo ("Solo mano de obra",
      "Mano de obra + materiales", "Precio", "Total (...)", "Sobrecosto"),
      por lo que un futuro tercer nivel de precio con un prefijo nuevo cae
      en la rama `else` y se reporta como advertencia en vez de perderse
      silenciosamente.
    - Los roles se guardan tal como aparecen en el texto (sin normalizar),
      para no cerrar la puerta a una futura tabla de normalizacion de roles.
"""
from __future__ import annotations

import json
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
from dataclasses import dataclass, field, asdict
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DOCS_DIR = BASE_DIR / "data" / "documentos"
OUTPUT_PATH = BASE_DIR / "data" / "arbol_servicios.json"

REMODELACION_FILE = "Servicios_Remodelacion_P8_ACTUALIZADO.md"
CONSTRUCCION_FILE = "Servicios_Construccion_P8_ACTUALIZADO.md"
PRECIOS_04_FILE = "04_Precios_Remodelacion_y_Construccion_P8.txt"

# ---------------------------------------------------------------------------
# Regex compartidos
# ---------------------------------------------------------------------------

# Encabezado de servicio numerado: "## **1. Titulo**", "### **1. Titulo**" o
# "#### **6a. Titulo**". Deliberadamente NO matchea subsecciones tipo
# "## **3.1 Construccion tradicional...**" porque exige un espacio
# inmediatamente despues del punto que sigue al numero/letra.
SERVICE_HEADER_RE = re.compile(r"^#{2,4}\s+\*\*(\d+[a-z]?)\.\s+(.+?)\*\*\s*$")

# Encabezado de seccion tematica: "# **SECCIÓN 3: PINTURA DE PAREDES**"
SECTION_HEADER_RE = re.compile(r"^#\s+\*\*SECCI[ÓO]N\s+(\d+):\s*(.+?)\*\*\s*$")

FAQ_MARKER_RE = re.compile(r"^#\s+\*\*Preguntas Frecuentes", re.IGNORECASE)

RANGE_RE = re.compile(r"\$\s*([\d.]+)\s*[–—-]\s*\$\s*([\d.]+)")
UNIT_RE = re.compile(r"por\s+([^()/\n]+)")

ITALIC_LINE_RE = re.compile(r"^\*(?!\*)([^*]+)\*$")
NOTA_LINE_RE = re.compile(r"^\*\*Nota(?:\s+para\s+el\s+chatbot)?\s*:\*\*\s*(.+)$")

# --- Regex para 04_Precios_Remodelacion_y_Construccion_P8.txt (texto plano,
# sin markdown) ---
CONSTRUCCION_PRECIOS_MARKER_RE = re.compile(r"^PRECIOS DE CONSTRUCCI[ÓO]N\b", re.IGNORECASE)
SERVICIO_HEADER_TXT_RE = re.compile(r"^Servicio\s+(\d+[a-z]?):\s*(.+)$")
SIN_COSTO_RE = re.compile(r"sin costo adicional", re.IGNORECASE)
NA_RE = re.compile(r"^N/?A\b", re.IGNORECASE)


def money(match: "re.Match[str]") -> dict:
    return {
        "min": int(match.group(1).replace(".", "")),
        "max": int(match.group(2).replace(".", "")),
    }


# ---------------------------------------------------------------------------
# Categorias de menu Fase 1 (extensible: agregar un dict = agregar categoria)
# ---------------------------------------------------------------------------

CATEGORY_DEFS = [
    {"id": "pisos_paredes_pintura", "nombre": "Pisos, paredes y pintura (acabados generales)"},
    {"id": "bano_cocina_integral", "nombre": "Baño o cocina completos (paquetes integrales)"},
    {"id": "plomeria_electricidad", "nombre": "Plomería o electricidad"},
    {"id": "carpinteria", "nombre": "Puertas, ventanas o muebles a medida (carpintería)"},
    {"id": "fachada_exteriores", "nombre": "Fachada o exteriores"},
    {"id": "construccion_nueva", "nombre": "Construcción nueva desde cero (obra gris)"},
]

# Mapeo SECCIÓN (documento de remodelación) -> id de categoria.
# Decisiones acordadas con el usuario:
#   - Sección 4 (Cielos Rasos) -> pisos_paredes_pintura ("acabados generales").
#   - 8d (pintura de fachada) -> fachada_exteriores, vía override puntual
#     abajo (no vía sección, porque el resto de la sección 3 sí es
#     pisos_paredes_pintura).
REMODELACION_SECTION_TO_CATEGORY = {
    1: "pisos_paredes_pintura",       # Pisos
    2: "pisos_paredes_pintura",       # Paredes
    3: "pisos_paredes_pintura",       # Pintura
    4: "pisos_paredes_pintura",       # Cielos Rasos (acabados generales)
    5: "plomeria_electricidad",       # Instalaciones Hidrosanitarias
    6: "pisos_paredes_pintura",       # Pisos Especializados
    7: "pisos_paredes_pintura",       # Drywall/Superboard/Divisiones livianas (paredes)
    8: "bano_cocina_integral",        # Remodelación integral cocinas y baños
    9: "carpinteria",                 # Puertas, ventanas y carpintería
    10: "fachada_exteriores",         # Fachadas y exteriores
}

# Excepciones puntuales por id de servicio (dentro de una sección que sí
# mapea, pero el servicio individual no encaja con esa categoría general).
SERVICE_ID_CATEGORY_OVERRIDE = {
    # 8d es pintura DE FACHADA/exterior, no pintura de interiores como el
    # resto de la sección 3 -> se reasigna a fachada_exteriores.
    "8d": "fachada_exteriores",
}

# Todo lo del documento de construcción es obra gris -> una sola categoria.
CONSTRUCCION_CATEGORY = "construccion_nueva"


@dataclass
class Servicio:
    id: str
    documento_fuente: str
    seccion: str | None
    nombre: str
    descripcion: str | None
    unidad_cobro: str | None
    precio_solo_mano_obra: dict | None
    precio_con_materiales: dict | None
    es_sobrecosto: bool
    roles: list[str]
    observaciones: str | None
    categoria: str | None
    # True cuando el documento fuente indica explícitamente que el servicio
    # "no se cobra aparte" (ej. Servicio 20 de construcción). Se distingue
    # de dejar el precio en null (= "sin dato") porque aquí SÍ hay un dato:
    # el precio es cero por diseño.
    incluido_sin_costo: bool = False
    advertencias: list[str] = field(default_factory=list)


def split_services(text: str, documento_fuente: str):
    """Parte el documento en bloques por servicio, trackeando la SECCIÓN
    tematica vigente (solo aplica al doc de remodelación; construccion
    devuelve seccion=None para todos)."""
    lines = text.split("\n")

    # Cortar todo lo que venga despues de las FAQ: no son servicios.
    for i, line in enumerate(lines):
        if FAQ_MARKER_RE.match(line.strip()):
            lines = lines[:i]
            break

    headers = []  # (line_no, id, title, seccion_num)
    current_section = None
    for i, line in enumerate(lines):
        stripped = line.strip()
        sec_m = SECTION_HEADER_RE.match(stripped)
        if sec_m:
            current_section = int(sec_m.group(1))
            continue
        h_m = SERVICE_HEADER_RE.match(stripped)
        if h_m:
            headers.append((i, h_m.group(1), h_m.group(2).strip(), current_section))

    # Un encabezado numerico "puro" (sin letra) que es seguido inmediatamente
    # por un encabezado con su mismo numero + letra (ej. "6" -> "6a") es un
    # titulo de AGRUPACION (ej. "6. Repello de paredes" agrupando 6a/6b/6c),
    # no un servicio con Roles/Precio propios. Se excluye para no generar
    # servicios fantasma sin datos.
    def is_group_parent(idx: int) -> bool:
        sid = headers[idx][1]
        if not sid.isdigit():
            return False
        if idx + 1 >= len(headers):
            return False
        next_sid = headers[idx + 1][1]
        return next_sid.startswith(sid) and len(next_sid) > len(sid) and next_sid[len(sid):].isalpha()

    headers = [h for idx, h in enumerate(headers) if not is_group_parent(idx)]

    blocks = []
    for idx, (line_no, sid, title, seccion) in enumerate(headers):
        start = line_no + 1
        end = headers[idx + 1][0] if idx + 1 < len(headers) else len(lines)
        block_text = "\n".join(lines[start:end])
        blocks.append({
            "id": sid,
            "nombre": title,
            "seccion": seccion,
            "block": block_text,
            "documento_fuente": documento_fuente,
        })
    return blocks


def extract_descripcion(block_text: str) -> tuple[str | None, list[str]]:
    advertencias = []
    m = re.search(r"\*\*(Roles Involucrados|Definiciones)\s*:?\*\*", block_text)
    pre = block_text[: m.start()] if m else block_text
    lines = [l.strip() for l in pre.split("\n")]
    lines = [l for l in lines if l and l != "---"]
    text = " ".join(lines).strip()
    if not text:
        if m and m.group(1) == "Definiciones":
            advertencias.append(
                "Sin párrafo de descripción general: el bloque abre con "
                "'Definiciones:' (lista de técnicas) en vez de un párrafo "
                "descriptivo corto. 'descripcion' quedó en null."
            )
        else:
            advertencias.append("Sin párrafo de descripción general antes de 'Roles Involucrados'.")
        return None, advertencias
    return text, advertencias


def extract_roles(block_text: str) -> tuple[list[str], list[str]]:
    advertencias = []
    m = re.search(r"\*\*Roles Involucrados\s*:?\*\*", block_text)
    if not m:
        return [], ["Sin sección 'Roles Involucrados' en el documento fuente."]
    after = block_text[m.end():]
    end_m = re.search(r"\*\*(Precio|Sobrecosto|Actividades incluidas)\b", after)
    section = after[: end_m.start()] if end_m else after
    roles = re.findall(r"^-\s*\*\*(.+?)\*\*\s*:", section, flags=re.MULTILINE)
    if not roles:
        advertencias.append("Sección 'Roles Involucrados' presente pero no se pudo extraer ningún rol.")
    return roles, advertencias


def extract_observacion(block_text: str) -> str | None:
    obs = None
    for raw in block_text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        m1 = ITALIC_LINE_RE.match(line)
        if m1:
            obs = m1.group(1).strip()
            continue
        m2 = NOTA_LINE_RE.match(line)
        if m2:
            obs = m2.group(1).strip()
    return obs


def parse_price(block_text: str) -> tuple[dict, list[str]]:
    result = {
        "unidad_cobro": None,
        "precio_solo_mano_obra": None,
        "precio_con_materiales": None,
        "es_sobrecosto": False,
    }
    advertencias: list[str] = []

    m = re.search(r"\*\*(Precio|Sobrecosto)\b", block_text)
    if not m:
        advertencias.append("Sin sección de 'Precio' ni 'Sobrecosto' en el documento fuente.")
        return result, advertencias

    is_sobrecosto = m.group(1) == "Sobrecosto"
    result["es_sobrecosto"] = is_sobrecosto
    price_section = block_text[m.start():]
    raw_lines = [l.strip() for l in price_section.split("\n") if l.strip()]

    unit_found = None
    for raw in raw_lines:
        # Una linea de observacion (italica de un solo asterisco, o **Nota:**)
        # marca el fin de la seccion de precio.
        if ITALIC_LINE_RE.match(raw) or NOTA_LINE_RE.match(raw):
            break

        cl = re.sub(r"\*+", "", raw)
        cl = re.sub(r"^-\s*", "", cl).strip()
        ranges = list(RANGE_RE.finditer(cl))
        if not ranges:
            continue

        unit_m = UNIT_RE.search(cl)
        unit = unit_m.group(1).strip().rstrip(".") if unit_m else None
        lower = cl.lower()

        if is_sobrecosto:
            if len(ranges) >= 2:
                result["precio_solo_mano_obra"] = money(ranges[0])
                result["precio_con_materiales"] = money(ranges[1])
            else:
                result["precio_solo_mano_obra"] = money(ranges[0])
                advertencias.append(
                    "Sobrecosto expresado con una sola cifra, sin distinguir "
                    "mano de obra vs. total; se asignó a 'precio_solo_mano_obra' "
                    "por convención del parser (revisar manualmente)."
                )
            result["unidad_cobro"] = "sobrecosto"
            continue

        if lower.startswith("solo mano de obra"):
            result["precio_solo_mano_obra"] = money(ranges[0])
            unit_found = unit_found or unit
        elif lower.startswith("mano de obra"):
            result["precio_con_materiales"] = money(ranges[0])
            unit_found = unit_found or unit
        elif lower.startswith("precio"):
            result["precio_solo_mano_obra"] = money(ranges[0])
            unit_found = unit_found or unit
            paren_m = re.search(r"\(([^)]+)\)\s*$", cl)
            if paren_m and "solo mano de obra" not in paren_m.group(1).lower():
                advertencias.append(
                    f"Calificador inesperado tras la línea 'Precio': '{paren_m.group(1)}'."
                )
        elif lower.startswith("total"):
            result["precio_con_materiales"] = money(ranges[0])
            unit_found = unit_found or unit
        else:
            advertencias.append(f"Línea de precio no reconocida por el parser: '{cl}'.")

    if not is_sobrecosto:
        result["unidad_cobro"] = unit_found or "paquete"

    return result, advertencias


def split_precios_04_construccion(text: str) -> dict[str, dict]:
    """Extrae los bloques de servicio de la sección 'PRECIOS DE CONSTRUCCIÓN
    (OBRA GRIS)' de 04_Precios_Remodelacion_y_Construccion_P8.txt (texto
    plano, formato "Servicio N: Título" + líneas "- Etiqueta: valor").

    Se ignora deliberadamente la sección 'PRECIOS DE REMODELACIÓN' del mismo
    archivo: esos precios ya se extrajeron con más detalle (roles,
    observaciones, sobrecostos) del documento Markdown actualizado, que es
    la fuente de verdad vigente para remodelación.
    """
    lines = text.split("\n")
    marker_idx = next((i for i, l in enumerate(lines) if CONSTRUCCION_PRECIOS_MARKER_RE.match(l.strip())), None)
    if marker_idx is None:
        raise ValueError(
            f"No se encontró la sección 'PRECIOS DE CONSTRUCCIÓN' en {PRECIOS_04_FILE}."
        )
    section_lines = lines[marker_idx:]

    headers = []  # (line_no, id, title)
    for i, line in enumerate(section_lines):
        m = SERVICIO_HEADER_TXT_RE.match(line.strip())
        if m:
            headers.append((i, m.group(1), m.group(2).strip()))

    blocks: dict[str, dict] = {}
    for idx, (line_no, sid, title) in enumerate(headers):
        start = line_no + 1
        end = headers[idx + 1][0] if idx + 1 < len(headers) else len(section_lines)
        block_text = "\n".join(section_lines[start:end])
        blocks[sid] = {"nombre": title, "block": block_text}
    return blocks


def _parse_precio_04_valor(line: str) -> tuple[str, object]:
    """Clasifica el valor de una línea '- Etiqueta: valor' de 04_Precios.
    Devuelve (tipo, valor) donde tipo es uno de: 'valor', 'sin_costo', 'na',
    'desconocido'."""
    valor = re.sub(r"^-\s*[^:]+:\s*", "", line).strip()
    if SIN_COSTO_RE.search(valor):
        return "sin_costo", None
    if NA_RE.match(valor):
        return "na", None
    rng = RANGE_RE.search(valor)
    if rng:
        return "valor", money(rng)
    return "desconocido", valor


def parse_precio_04_block(block_text: str) -> tuple[dict, list[str]]:
    result = {
        "unidad_cobro": None,
        "precio_solo_mano_obra": None,
        "precio_con_materiales": None,
        "incluido_sin_costo": False,
    }
    advertencias: list[str] = []
    lines = [l.strip() for l in block_text.split("\n") if l.strip()]

    tipo_cobro_line = next((l for l in lines if re.match(r"^-\s*Tipo de cobro\s*:", l, re.IGNORECASE)), None)
    if tipo_cobro_line:
        result["unidad_cobro"] = re.sub(r"^-\s*Tipo de cobro\s*:\s*", "", tipo_cobro_line, flags=re.IGNORECASE).strip()

    mo_line = next((l for l in lines if re.match(r"^-\s*Solo mano de obra", l, re.IGNORECASE)), None)
    total_line = next((l for l in lines if re.match(r"^-\s*Mano de obra \+ materiales", l, re.IGNORECASE)), None)
    generico_line = next((l for l in lines if re.match(r"^-\s*Precio\s*:", l, re.IGNORECASE)), None)

    if mo_line:
        kind, val = _parse_precio_04_valor(mo_line)
        if kind == "valor":
            result["precio_solo_mano_obra"] = val
        elif kind == "sin_costo":
            result["incluido_sin_costo"] = True
        elif kind == "desconocido":
            advertencias.append(f"Valor de 'Solo mano de obra' no reconocido en 04_Precios: '{val}'.")

    if total_line:
        kind, val = _parse_precio_04_valor(total_line)
        if kind == "valor":
            result["precio_con_materiales"] = val
        elif kind == "sin_costo":
            result["incluido_sin_costo"] = True
        elif kind == "desconocido":
            advertencias.append(f"Valor de 'Mano de obra + materiales' no reconocido en 04_Precios: '{val}'.")

    if not mo_line and not total_line:
        if generico_line:
            advertencias.append(
                f"Servicio con precio variable/no tabulado en 04_Precios (no hay 'Solo mano de "
                f"obra'/'Mano de obra + materiales', sino una línea 'Precio:' descriptiva): "
                f"'{generico_line}'."
            )
        else:
            advertencias.append("No se encontraron líneas de precio reconocibles en 04_Precios para este servicio.")

    return result, advertencias


def categoria_for(sid: str, documento_fuente: str, seccion: int | None) -> str | None:
    if documento_fuente == CONSTRUCCION_FILE:
        return CONSTRUCCION_CATEGORY
    if sid in SERVICE_ID_CATEGORY_OVERRIDE:
        return SERVICE_ID_CATEGORY_OVERRIDE[sid]
    if seccion is not None:
        return REMODELACION_SECTION_TO_CATEGORY.get(seccion)
    return None


def build_servicio(raw_block: dict) -> Servicio:
    block_text = raw_block["block"]
    descripcion, adv1 = extract_descripcion(block_text)
    roles, adv2 = extract_roles(block_text)
    precio, adv3 = parse_price(block_text)
    observaciones = extract_observacion(block_text)
    categoria = categoria_for(raw_block["id"], raw_block["documento_fuente"], raw_block["seccion"])

    return Servicio(
        id=raw_block["id"],
        documento_fuente=raw_block["documento_fuente"],
        seccion=str(raw_block["seccion"]) if raw_block["seccion"] is not None else None,
        nombre=raw_block["nombre"],
        descripcion=descripcion,
        unidad_cobro=precio["unidad_cobro"],
        precio_solo_mano_obra=precio["precio_solo_mano_obra"],
        precio_con_materiales=precio["precio_con_materiales"],
        es_sobrecosto=precio["es_sobrecosto"],
        roles=roles,
        observaciones=observaciones,
        categoria=categoria,
        advertencias=adv1 + adv2 + adv3,
    )


def cruzar_precios_construccion(servicios: list[Servicio], precios_04_text: str) -> dict:
    """Cruza, por número de servicio (1-20), los precios de la sección
    'PRECIOS DE CONSTRUCCIÓN (OBRA GRIS)' de 04_Precios...txt contra los
    servicios ya extraídos de Servicios_Construccion_P8_ACTUALIZADO.md.
    Devuelve un diccionario con estadísticas del cruce para el reporte final.
    """
    bloques_04 = split_precios_04_construccion(precios_04_text)

    construccion_servicios = [s for s in servicios if s.documento_fuente == CONSTRUCCION_FILE]
    ids_md = {s.id for s in construccion_servicios}
    ids_04 = set(bloques_04.keys())

    solo_en_md = sorted(ids_md - ids_04, key=lambda x: (len(x), x))
    solo_en_04 = sorted(ids_04 - ids_md, key=lambda x: (len(x), x))

    con_precio_real: list[str] = []
    sin_precio: list[str] = []
    incluidos_sin_costo: list[str] = []

    for s in construccion_servicios:
        bloque = bloques_04.get(s.id)
        if bloque is None:
            s.advertencias.append(
                f"Sin contraparte en {PRECIOS_04_FILE} (sección construcción) para este id; "
                "no se realizó cruce de precio."
            )
            sin_precio.append(s.id)
            continue

        precio, advertencias_precio = parse_precio_04_block(bloque["block"])
        s.unidad_cobro = precio["unidad_cobro"] or s.unidad_cobro
        s.precio_solo_mano_obra = precio["precio_solo_mano_obra"]
        s.precio_con_materiales = precio["precio_con_materiales"]
        s.incluido_sin_costo = precio["incluido_sin_costo"]
        s.advertencias.extend(advertencias_precio)
        s.advertencias.append(f"Precio cruzado desde {PRECIOS_04_FILE} (sección PRECIOS DE CONSTRUCCIÓN).")

        if s.incluido_sin_costo:
            incluidos_sin_costo.append(s.id)
        elif s.precio_solo_mano_obra is not None or s.precio_con_materiales is not None:
            con_precio_real.append(s.id)
        else:
            sin_precio.append(s.id)

    return {
        "solo_en_md": solo_en_md,
        "solo_en_04": solo_en_04,
        "con_precio_real": con_precio_real,
        "incluidos_sin_costo": incluidos_sin_costo,
        "sin_precio": sin_precio,
    }


def main():
    remod_text = (DOCS_DIR / REMODELACION_FILE).read_text(encoding="utf-8")
    constr_text = (DOCS_DIR / CONSTRUCCION_FILE).read_text(encoding="utf-8")
    precios_04_text = (DOCS_DIR / PRECIOS_04_FILE).read_text(encoding="utf-8")

    remod_blocks = split_services(remod_text, REMODELACION_FILE)
    constr_blocks = split_services(constr_text, CONSTRUCCION_FILE)

    servicios = [build_servicio(b) for b in remod_blocks + constr_blocks]

    cruce_stats = cruzar_precios_construccion(servicios, precios_04_text)

    categorias_out = {}
    for cat in CATEGORY_DEFS:
        ids = [s.id for s in servicios if s.categoria == cat["id"]]
        categorias_out[cat["id"]] = {"nombre": cat["nombre"], "servicio_ids": ids}

    sin_categorizar = [
        {"id": s.id, "nombre": s.nombre, "documento_fuente": s.documento_fuente}
        for s in servicios
        if s.categoria is None
    ]

    output = {
        "_meta": {
            "descripcion": "Fuente única de verdad estructurada de servicios p8 para el árbol de decisión del chatbot (Fase 1).",
            "generado_por": "chatbot_p8/scripts/parse_arbol_servicios.py",
            "documentos_fuente": [REMODELACION_FILE, CONSTRUCCION_FILE, PRECIOS_04_FILE],
            "total_servicios": len(servicios),
        },
        "categorias": categorias_out,
        "servicios_sin_categorizar": sin_categorizar,
        "servicios": [asdict(s) for s in servicios],
    }

    OUTPUT_PATH.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")

    # -------------------- Resumen en consola --------------------
    print(f"Servicios remodelación: {len(remod_blocks)}")
    print(f"Servicios construcción: {len(constr_blocks)}")
    print(f"Total servicios extraídos: {len(servicios)}")
    print(f"Escrito en: {OUTPUT_PATH}")

    print("\n--- Cruce de precios de construcción (04_Precios...txt) ---")
    print(f"Servicios de construcción con precio real cruzado: {len(cruce_stats['con_precio_real'])} -> {cruce_stats['con_precio_real']}")
    print(f"Servicios de construcción 'incluido sin costo': {len(cruce_stats['incluidos_sin_costo'])} -> {cruce_stats['incluidos_sin_costo']}")
    print(f"Servicios de construcción SIN precio tras el cruce: {len(cruce_stats['sin_precio'])} -> {cruce_stats['sin_precio']}")
    if cruce_stats["solo_en_md"]:
        print(f"IDs solo en {CONSTRUCCION_FILE} (sin contraparte en 04_Precios): {cruce_stats['solo_en_md']}")
    if cruce_stats["solo_en_04"]:
        print(f"IDs solo en {PRECIOS_04_FILE} (sin contraparte en el .md): {cruce_stats['solo_en_04']}")
    if not cruce_stats["solo_en_md"] and not cruce_stats["solo_en_04"]:
        print("Cruce 1 a 1 limpio: los 20 ids coinciden exactamente entre ambos documentos.")

    sin_precio = [
        s.id for s in servicios
        if s.precio_solo_mano_obra is None and s.precio_con_materiales is None and not s.incluido_sin_costo
    ]
    if sin_precio:
        print(f"\nServicios SIN ningún precio (null, y no son 'incluido sin costo'): {len(sin_precio)}")
        print(f"  -> {sin_precio}")

    con_advertencias = [(s.id, s.advertencias) for s in servicios if s.advertencias]
    if con_advertencias:
        print(f"\nServicios con advertencias del parser: {len(con_advertencias)}")
        for sid, advs in con_advertencias:
            for a in advs:
                print(f"  [{sid}] {a}")

    if sin_categorizar:
        print(f"\nServicios sin categoría asignada: {len(sin_categorizar)}")
        for item in sin_categorizar:
            print(f"  [{item['id']}] {item['nombre']}")

    print("\nConteo por categoría:")
    for cat_id, data in categorias_out.items():
        print(f"  {cat_id}: {len(data['servicio_ids'])} -> {data['servicio_ids']}")


if __name__ == "__main__":
    main()
