# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/detalles_obra.py
# -----------------------------------------------------------------------------
# DETALLES DE LA OBRA POR REGLAS (G26, Parte 3a). Lo que el cliente cuenta de
# su obra además del trabajo no se pierde: «casa de dos pisos», «apartamento de
# 60 m²», «toda la casa», «por dentro y por fuera», «dame un estimado».
# - extraer(texto) -> dict con lo reconocido (sin texto crudo del cliente):
#     inmueble   casa | apartamento | local | oficina
#     pisos      1..9 («de dos pisos»; NO es el servicio de pisos)
#     toda       True («toda la casa», «la casa completa»)
#     m2         número («60 m²», «6 por 4»; idea_cliente.area_por_regla)
#     interior / exterior   True
#     espacio    id del léxico («solo el baño» -> "bano"), si no es el inmueble
#     ciudad     de CIUDADES (lista corta; la dirección exacta va en los datos)
#     plazo_dias idea_cliente.plazo_por_regla
#     pide_estimado True («un estimado», «un precio», «cuánto me sale»)
# - actualizar(capa, texto): guarda en capa["detalles"] (la ficha) y devuelve
#   solo lo NUEVO de este turno. Lo llama capa_intencion.atender al empezar el
#   turno (no en la toma de datos ni con botones).
# - solo_detalles(texto): ¿TODO el mensaje son detalles? (sin trabajo ni otra
#   palabra con contenido). Con eso la regla «limpio» (decision_modelo) sabe
#   si el léxico + esta extracción consumen el mensaje entero (Parte 3b).
# - es_todas(texto): «todas esas», «todas», «las tres», «ambas»: elige todas
#   las opciones ofrecidas en el turno anterior (idea_primero, Parte 1c).
# - frase(detalles) / acuse(nuevos): «casa de dos pisos» / «Anoto: casa de dos
#   pisos.» Se arman con los VALORES normalizados, nunca con la frase cruda
#   («casa, 2 pisos», «la casa completa»: sin eco de 4 palabras seguidas).
# Cambiar: palabras en _INMUEBLE / _PISOS / _TODA / _ESTIMADO / CIUDADES.
# Probar: python manage.py test apps.chatbot.test_detalles_obra
# =============================================================================
"""Detalles de la obra (inmueble, pisos, alcance, medidas, estimado) por reglas."""

import re
from typing import Optional

from . import lexico
from .rules import idea_cliente

CLAVE = "detalles"

_NUM = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
        "ocho": 8, "nueve": 9}
_NUM_TXT = {1: "un", 2: "dos", 3: "tres", 4: "cuatro", 5: "cinco", 6: "seis", 7: "siete", 8: "ocho", 9: "nueve"}

_INMUEBLE = re.compile(r"\b(casa|casita|apartamento|apto|aparta ?estudio|local(?: comercial)?|oficina)\b")
_INMUEBLE_ID = {"casa": "casa", "casita": "casa", "apartamento": "apartamento", "apto": "apartamento",
                "apartaestudio": "apartamento", "aparta estudio": "apartamento", "local": "local",
                "local comercial": "local", "oficina": "oficina"}
_PISOS = re.compile(r"\b(?:de\s+)?(un|una|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|[1-9])\s+"
                    r"(pisos?|plantas?|niveles?)\b")
_TODA = re.compile(r"\b(tod[oa]s?\s+(?:la|el|mi|su)\s+(casa|apartamento|apto|local|oficina)"
                   r"|(casa|apartamento|apto|local|oficina)\s+(completa|completo|entera|entero)"
                   r"|tod[oa]\s+(completa|completo|entera|entero))\b")
_INTERIOR = re.compile(r"\b(por dentro|adentro|interior(?:es)?|paredes internas)\b")
_EXTERIOR = re.compile(r"\b(por fuera|afuera|exterior(?:es)?|fachadas?)\b")
_ESTIMADO = re.compile(
    r"\b(estimad[oa]|aproximad[oa]|precio|valor aproximado|un valor|cuanto (?:me )?(?:vale|cuesta|sale|saldria|"
    r"costaria|cobran|cobrarian)|cuanto seria|cuanto es|que precio|presupuesto aproximado)\b")
_TODAS = re.compile(r"^(?:(?:si|pues|bueno|todas?|todos?)[\s,]+)?(todas? (?:esas?|esos?|ellas?|las opciones)|todos? "
                    r"(?:esos?|ellos?)|todas?|todos?|las tres|los tres|las cuatro|ambas|ambos|las dos|los dos|"
                    r"todo eso|de todo)(?:[\s,]+(?:por favor|porfa|pues))?$")
# G27 (B4): verbos de obra (infinitivo -> formas) que eligen la opción de una
# familia del léxico («Pintarlas» en la de paredes, «Solo pintarla» en fachada).
VERBOS = {
    "pintar": r"pint(?:ar|arla|arlas|arlo|arlos|ura|ado|ada|en|e|o|amos)",
    "estucar": r"estuc(?:ar|arla|arlas|o|ado)",
    "enchapar": r"enchap(?:ar|arla|arlas|e|ado)",
    "repellar": r"repell(?:ar|o|ado)|panet(?:ar|e|ado)",
}
_VERBO = re.compile(r"\b(" + "|".join(VERBOS.values()) + r")\b")
CIUDADES = {
    "popayan": "Popayán", "cali": "Cali", "bogota": "Bogotá", "medellin": "Medellín", "pasto": "Pasto",
    "neiva": "Neiva", "timbio": "Timbío", "piendamo": "Piendamó", "el tambo": "El Tambo",
    "santander de quilichao": "Santander de Quilichao", "puerto tejada": "Puerto Tejada",
}
_CIUDAD = re.compile(r"\b(" + "|".join(sorted(CIUDADES, key=len, reverse=True)) + r")\b")
# Palabras que acompañan a los detalles sin aportar contenido.
_RELLENO = {
    "la", "el", "los", "las", "mi", "mis", "su", "sus", "es", "son", "de", "del", "en", "y", "a", "un", "una",
    "unos", "unas", "que", "por", "para", "con", "solo", "sólo", "solamente", "nada", "mas", "más", "si", "sí",
    "no", "pues", "bueno", "ok", "listo", "ya", "te", "dije", "lo", "tengo", "tiene", "queda", "seria", "sería",
    "como", "mas o menos", "aprox", "aproximadamente", "metros", "metro", "m2", "mts", "cuadrados", "mt", "m",
    "por", "x", "toda", "todo", "todas", "todos", "completa", "completo", "entera", "entero", "nuestra",
    "nuestro", "esta", "está", "ubicada", "ubicado", "eso", "esa", "ese", "dentro", "fuera", "pisos", "piso",
    "plantas", "planta", "niveles", "nivel", "parte", "partes",
}


def normalizar(texto: str) -> str:
    # G27 (B3): «esstimado», «presio»: las palabras críticas con tipeo corregido.
    from . import tipeo_critico
    return tipeo_critico.corregir(texto or "")


def extraer(texto: str) -> dict:
    """Los detalles reconocidos en el texto (valores normalizados)."""
    norm = normalizar(texto)
    if not norm:
        return {}
    det: dict = {}
    m = _INMUEBLE.search(norm)
    if m:
        det["inmueble"] = _INMUEBLE_ID.get(m.group(1), m.group(1))
    m = _PISOS.search(norm)
    if m and not re.search(r"\b(cambiar|poner|instalar|arreglar|piso de|pisos de)\s*$", norm[:m.start()]):
        n = _NUM.get(m.group(1)) or int(m.group(1))
        if n > 1 or m.group(0).startswith("de "):
            det["pisos"] = n
    m = _TODA.search(norm)
    if m:
        det["toda"] = True
        quien = m.group(2) or m.group(3)
        if quien and "inmueble" not in det:
            det["inmueble"] = _INMUEBLE_ID.get(quien, quien)
    area = idea_cliente.area_por_regla(texto or "")
    if area and area.get("valor"):
        det["m2"] = area["valor"]
    if _INTERIOR.search(norm):
        det["interior"] = True
    if _EXTERIOR.search(norm):
        det["exterior"] = True
    espacios = [e for e in lexico.espacios_en(texto or "") if e not in ("casa", "apartamento", "local", "oficina")]
    if espacios:
        det["espacio"] = espacios[0]
        if re.search(r"\b(solo|solamente|unicamente)\b", norm):
            det["solo"] = True
    m = _CIUDAD.search(norm)
    if m:
        det["ciudad"] = CIUDADES[m.group(1)]
    plazo = idea_cliente.plazo_por_regla(texto or "")
    if plazo:
        det["plazo_dias"] = plazo
    if _ESTIMADO.search(norm):
        det["pide_estimado"] = True
    # G27 (B4): medidas por superficie (aproximadas, área calculada por código).
    from . import medidas_obra
    medidas = medidas_obra.extraer(texto or "")
    if medidas:
        det["medidas"] = medidas
        # El área suelta («8 de alto y 15 de ancho» = 120) es la de UNA
        # superficie: con medidas por superficie no se anota como la del
        # inmueble («casa, unos 120 m²» contradecía «paredes 60 y fachada 120»).
        # Una medida queda en UN solo lugar: si el área suelta es la de una
        # superficie, se queda en «medidas»; si es otra («apartamento de 45 m²»,
        # que medidas_obra deja al inmueble), se queda en «m2».
        if det.get("m2") is not None and any(
                abs(float(det["m2"]) - float(v.get("m2") or 0)) < 0.01 for v in medidas.values()):
            det.pop("m2", None)
    inmueble_m2 = medidas_obra.area_del_inmueble(texto or "")
    if inmueble_m2:
        det["m2"] = inmueble_m2
    # G27 (B4): el verbo de obra que ya dijo («pintarla»): la pregunta «¿Qué le
    # quieres hacer a las paredes?» se responde sola (idea_primero).
    m = _VERBO.search(norm)
    if m:
        det["verbo"] = next(v for v, patron in VERBOS.items() if re.fullmatch(patron, m.group(0)))
    return det


def pide_estimado(texto: str) -> bool:
    return bool(_ESTIMADO.search(normalizar(texto)))


def es_todas(texto: str) -> bool:
    """«Todas esas», «todas», «las tres», «ambas»."""
    norm = re.sub(r"[^\w\s]", " ", normalizar(texto))
    return bool(_TODAS.match(re.sub(r"\s+", " ", norm).strip()))


def es_toda_la_casa(texto: str) -> bool:
    return bool(_TODA.search(normalizar(texto)))


def _sin_tramos(norm: str) -> str:
    for regex in (_PISOS, _TODA, _INMUEBLE, _INTERIOR, _EXTERIOR, _CIUDAD):
        norm = regex.sub(" ", norm)
    norm = re.sub(r"\d+(?:[.,]\d+)?", " ", norm)
    return norm


def solo_detalles(texto: str) -> bool:
    """¿TODO el mensaje son detalles (inmueble, pisos, alcance, medidas,
    lugar, ciudad)? Sin trabajo ni otra palabra con contenido."""
    if not extraer(texto):
        return False
    norm = re.sub(r"[^\w\s]", " ", normalizar(texto))
    resto = _sin_tramos(norm)
    for palabra in resto.split():
        if palabra in _RELLENO or len(palabra) <= 2 or lexico.espacios_en(palabra):
            continue
        return False
    return True


def resto_sin_detalles(texto: str) -> str:
    """El texto normalizado sin los tramos de detalles (para la regla «limpio»)."""
    return re.sub(r"\s+", " ", _sin_tramos(re.sub(r"[^\w\s]", " ", normalizar(texto)))).strip()


def de_capa(capa: Optional[dict]) -> dict:
    return dict((capa or {}).get(CLAVE) or {})


def actualizar(capa: dict, texto: str) -> dict:
    """Guarda lo reconocido en la ficha y devuelve solo lo nuevo o cambiado."""
    nuevos = extraer(texto)
    if not nuevos:
        return {}
    actuales = de_capa(capa)
    if "medidas" in nuevos:
        # Las medidas de cada superficie se suman a las que ya había.
        nuevos["medidas"] = {**(actuales.get("medidas") or {}), **nuevos["medidas"]}
    cambios = {k: v for k, v in nuevos.items() if actuales.get(k) != v}
    if cambios:
        capa[CLAVE] = {**actuales, **cambios}
    return cambios


_INMUEBLE_TXT = {"casa": "casa", "apartamento": "apartamento", "local": "local", "oficina": "oficina"}


def _m2(valor) -> str:
    try:
        v = float(valor)
    except (TypeError, ValueError):
        return ""
    return f"{v:g} m²".replace(".", ",")


def frase(det: dict) -> str:
    """«casa de dos pisos», «toda la casa», «apartamento de 60 m²» ("" si nada)."""
    partes = []
    inmueble = _INMUEBLE_TXT.get(det.get("inmueble") or "")
    pisos = det.get("pisos")
    if inmueble:
        base = f"la {inmueble} completa" if det.get("toda") and inmueble in ("casa", "oficina") else (
            f"el {inmueble} completo" if det.get("toda") else inmueble)
        # Sin eco (G26): «casa, 2 pisos», nunca la frase del cliente tal cual.
        if pisos:
            base += f", {int(pisos)} {'piso' if int(pisos) == 1 else 'pisos'}"
        if det.get("m2"):
            base += f", unos {_m2(det['m2'])}"
        partes.append(base)
    else:
        if det.get("toda"):
            partes.append("todo el inmueble")
        if pisos:
            partes.append(f"{int(pisos)} {'piso' if int(pisos) == 1 else 'pisos'}")
        if det.get("m2"):
            partes.append(f"unos {_m2(det['m2'])}")
    if det.get("interior") and det.get("exterior"):
        partes.append("interior y exterior")
    elif det.get("interior"):
        partes.append("interior")
    elif det.get("exterior"):
        partes.append("exterior")
    if det.get("espacio"):
        from .ficha_historial import ESPACIOS
        lugar = ESPACIOS.get(det["espacio"])
        if lugar:
            lugar = lugar.replace("tu ", "el ") if lugar.startswith("tu ") else lugar
            partes.append(f"solo {lugar}" if det.get("solo") else lugar)
    if det.get("medidas"):
        from . import medidas_obra
        partes.append(medidas_obra.frase(det["medidas"]))
    texto = ""
    if partes:
        texto = partes[0] if len(partes) == 1 else ", ".join(partes[:-1]) + " y " + partes[-1]
    if det.get("ciudad"):
        texto = f"{texto}, en {det['ciudad']}" if texto else f"en {det['ciudad']}"
    return texto


def acuse(nuevos: dict, ficha: Optional[dict] = None) -> str:
    """«Anoto: casa de dos pisos.» con lo nuevo de este turno (y el inmueble
    de la ficha para que se entienda). "" si no hay nada que mostrar."""
    visibles = {k: v for k, v in (nuevos or {}).items() if k not in ("pide_estimado", "plazo_dias", "solo", "verbo")}
    if "solo" in (nuevos or {}) and "espacio" in visibles:
        visibles["solo"] = True
    if not visibles:
        return ""
    base = dict(visibles)
    if ficha and "inmueble" not in base and ficha.get("inmueble") and (
            "pisos" in base or "toda" in base or "m2" in base):
        base["inmueble"] = ficha["inmueble"]
        if "toda" not in base and ficha.get("toda"):
            base["toda"] = True
    texto = frase(base)
    return f"Anoto: {texto}." if texto else ""


def merece_acuse(nuevos: dict, texto: str) -> bool:
    """El acuse sale con pisos o «toda la casa», o si el mensaje fue SOLO
    detalles (lo demás se guarda en silencio y lo usa siguiente_pregunta)."""
    return bool(nuevos) and ("pisos" in nuevos or "toda" in nuevos or "medidas" in nuevos or solo_detalles(texto))


def palabras_de(nuevos: dict) -> set:
    """Palabras que, si ya están en la respuesta, hacen innecesario el acuse."""
    salida = set()
    if nuevos.get("inmueble"):
        salida.add(nuevos["inmueble"])
    if nuevos.get("pisos"):
        salida.add(f"{int(nuevos['pisos'])} piso")
    if nuevos.get("toda"):
        salida.add("completa" if nuevos.get("inmueble") in (None, "casa", "oficina") else "completo")
    if nuevos.get("m2"):
        salida.add("m²")
    for medida in (nuevos.get("medidas") or {}).values():
        salida.add(f"{float(medida['m2']):g}".replace(".", ","))
    return salida
