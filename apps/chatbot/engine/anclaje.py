# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/anclaje.py
# -----------------------------------------------------------------------------
# N36 (Parte 2): validador de ANCLAJE de la respuesta libre del modelo. La
# respuesta se descarta (conductor_validador: SIN_ANCLAJE) si:
#   (a) nombra obras o servicios que no están en los servicios del cliente,
#       ni en su mensaje, ni en el texto aprobado del turno (DATOS_EMPRESA):
#       p. ej. demolición, estructura o fontanería cuando pidió pintar y
#       enchapar. Se miran las familias del detector (servicios_reglas) y las
#       palabras de alcance de OBRAS (por raíz: «demoli» = demoler, demolición).
#   (b) afirma rasgos del catálogo o de la empresa que no están en lo aprobado:
#       texturas, colores, marcas, diseños, «gran variedad», plazos en palabras
#       («en una semana»). Las cifras, precios, garantías y políticas ya las
#       revisa conductor_validador (DATO_NO_APROBADO).
# - fuera_de_anclaje(respuesta, mensaje, servicios, aprobados): lista de los
#   fragmentos sin anclaje ([] si la respuesta está bien).
# - Lo que reemplaza la respuesta lo pone conductor.respuesta_sin_anclaje: la
#   respuesta de la base de conocimiento si la pregunta coincide; si no
#   (N51, B2) fuera de alcance, el «qué incluye» del trabajo anotado, el
#   proceso o «No te entendí bien.», y la pregunta siguiente de las reglas.
# - Palabra de obra nueva que el modelo inventa: agrégala a OBRAS (raíz sin
#   tildes) con una prueba en tests/guiones/test_n36.py. Un rasgo nuevo:
#   RASGOS. Nunca pongas aquí palabras genéricas («trabajo», «obra», «visita»).
# =============================================================================
import re

# Raíces (sin tildes) de obras y alcances que el modelo no debe agregar.
OBRAS = (
    "demol", "derrib", "tumb", "estructur", "cimenta", "cimiento", "zapata", "column", "viga",
    "electric", "cablea", "tomacorriente", "fontaner", "plomer", "tuberi", "desague", "hidraulic",
    "hidrosanit", "sanitari", "impermeabiliz", "mamposter", "repell", "estuc", "panete", "drywall",
    "superboard", "cielo raso", "cielos rasos", "porcelanat", "laminad", "ventan", "puerta", "techo",
    "cubierta", "teja", "canal", "bajante", "excava", "nivelacion del terreno", "contrapiso", "placa",
    "entrepiso", "obra gris", "mesones", "meson", "closet", "reja", "porton", "fachada", "rampa",
    "pintur", "pintar", "enchap", "ceramic", "baldosa", "piso de", "pisos de",
)
_OBRAS = re.compile(r"\b(?:" + "|".join(re.escape(o) for o in OBRAS) + r")\w*")

# Rasgos del catálogo o de la empresa (b).
RASGOS = re.compile(
    r"\b(?:textur\w*|colores|color\b|tonos?\b|marcas?\b|diseños|disenos|estilos|modelos\b|referencias de\b|"
    r"(?:gran|amplia|extensa) (?:variedad|gama|seleccion)|variedad de|catalogo de|"
    r"(?:corona|pintuco|sika|eternit|alfa|sherwin|tito pabon|colcerámica|colceramica|ceramica italia)\b|"
    r"(?:en|dentro de|tarda\w*|demora\w*|toma\w*|dura\w*) (?:unos? |unas? |pocos? |pocas? )?"
    r"(?:dias|semanas?|meses|mes)\b)")

# Raíces equivalentes: si el cliente o la ficha dicen una, las otras están ancladas.
_EQUIVALENTES = (
    ("enchap", "ceramic", "baldosa", "azulejo"),
    ("pintur", "pintar"),
    ("meson", "mesones"),
    ("cielo raso", "cielos rasos"),
    ("reja", "porton"),
    ("techo", "cubierta", "teja"),
)


def _norm(texto: str) -> str:
    from .rules import regex_validators as rv
    return rv.normalizar(texto or "")


def _raiz(fragmento: str) -> str:
    """La raíz de OBRAS que calza con el fragmento."""
    return next((o for o in OBRAS if fragmento.startswith(o)), fragmento)


def _anclada(raiz: str, base: str) -> bool:
    raices = {raiz}
    for grupo in _EQUIVALENTES:
        if raiz in grupo:
            raices.update(grupo)
    return any(re.search(r"\b" + re.escape(r), base) for r in raices)


def _familias(texto: str) -> set:
    from . import servicios_reglas as sr
    try:
        return {d["id"].split(":")[0] if d["id"].startswith("pintura") else d["id"]
                for d in sr.detectar(texto, exigir_pedido=False)}
    except Exception:  # noqa: BLE001 — el detector nunca tumba la validación
        return set()


def fuera_de_anclaje(respuesta: str, mensaje: str, servicios: list, aprobados: str = "") -> list:
    """Fragmentos de la respuesta sin anclaje (ver la guía); [] si está bien."""
    n = _norm(respuesta)
    if not n:
        return []
    nombres = " ".join(str((s.get("tipo") or {}).get("valor") or "") + " " + str(s.get("canonico") or "")
                       + " " + str(s.get("consulta") or "") for s in servicios or [])
    base = " ".join(_norm(x) for x in (mensaje, nombres, aprobados))
    fuera = []
    for m in _OBRAS.finditer(n):
        raiz = _raiz(m.group(0))
        if not _anclada(raiz, base) and m.group(0) not in fuera:
            fuera.append(m.group(0))
    # Familias del detector (lo que no cubren las raíces: «cocina integral»).
    permitidas = _familias(mensaje) | _familias(aprobados) | {str(s.get("canonico")) for s in servicios or []}
    for s in servicios or []:
        permitidas |= _familias(str((s.get("tipo") or {}).get("valor") or ""))
    permitidas |= {"pintura"} if any(str(p).startswith("pintura") for p in permitidas) else set()
    for familia in _familias(respuesta) - permitidas:
        raiz = familia.split(":")[-1][:5]
        if _anclada(raiz, base):
            continue  # «demolición» con «quiero demoler» en el mensaje
        if not any(f in familia for f in fuera):
            fuera.append(familia)
    base_aprobada = _norm(aprobados)
    for m in RASGOS.finditer(n):
        if m.group(0) not in base_aprobada and m.group(0) not in fuera:
            fuera.append(m.group(0))
    return fuera
