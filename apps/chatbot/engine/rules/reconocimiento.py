# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/rules/reconocimiento.py
# -----------------------------------------------------------------------------
# Frase corta que refleja lo que contó el cliente ANTES de la pregunta del
# siguiente paso ("Entiendo, una casa de dos pisos con cuatro cuartos y dos
# baños."). Máximo 25 palabras. La pregunta siguiente sigue siendo la del flujo.
# - Qué se reconoce del texto: extraer_espacio() (tipo de espacio, pisos,
#   cuartos, baños, ventanas, medidas y si habla de interiores/exteriores).
#   Palabras nuevas: TIPOS_ESPACIO / _CONTABLES.
# - Con RECONOCIMIENTO_CON_MODELO=False (por defecto) la frase sale de
#   plantillas, sin modelo. Con True la redacta el modelo (llm_cliente) y pasa
#   por frase_valida(): sin cifras de dinero, sin promesas, sin datos de
#   contacto y máximo 25 palabras; si falla, NO se dice nada.
# Probar: python manage.py test apps.chatbot.test_intencion_turno
# =============================================================================
"""
reconocimiento.py
=================
Reconocimiento natural de lo que dijo el cliente. Solo describe lo que el
cliente escribió (nunca precios, plazos ni promesas) y nunca decide el
siguiente paso: lo antepone la capa de intención a la pregunta del flujo.
"""

import json
import re
from typing import Optional

from django.conf import settings

from .. import llm_cliente
from . import regex_validators as rv

MAX_PALABRAS = 25

_NUMEROS = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6,
            "siete": 7, "ocho": 8, "nueve": 9, "diez": 10}
_EN_PALABRAS = {1: "un", 2: "dos", 3: "tres", 4: "cuatro", 5: "cinco", 6: "seis", 7: "siete", 8: "ocho",
                9: "nueve", 10: "diez"}
_NUM = r"(\d{1,2}|un|una|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)"

# Tipo de espacio -> cómo se nombra en la frase ("una casa").
TIPOS_ESPACIO = (
    (r"casa|vivienda", "una casa"), (r"apartamento|apto", "un apartamento"),
    (r"local( comercial)?", "un local"), (r"oficina", "una oficina"), (r"bodega", "una bodega"),
    (r"finca|casa campestre", "una finca"), (r"lote|terreno", "un lote"), (r"colegio|escuela", "un colegio"),
)
# Cosas que se cuentan: (regex del sustantivo, singular, plural).
_CONTABLES = (
    ("pisos", r"(pisos|plantas|niveles)\b", "piso", "pisos"),
    ("cuartos", r"(cuartos|habitacion(es)?|alcobas?|dormitorios?|piezas)\b", "cuarto", "cuartos"),
    ("banos", r"(banos?|sanitarios)\b", "baño", "baños"),
    ("ventanas", r"(ventanas?)\b", "ventana", "ventanas"),
)


def _numero(texto: str) -> Optional[int]:
    texto = texto.strip()
    if texto.isdigit():
        valor = int(texto)
        return valor if 0 < valor <= 50 else None
    return _NUMEROS.get(texto)


def extraer_espacio(texto: str) -> dict:
    """Lo que el cliente dijo del lugar: {"tipo", "pisos", "cuartos", "banos",
    "ventanas", "medidas", "alcance"}; solo las claves que encontró."""
    norm = rv.normalizar(texto or "")
    norm = re.sub(r"[^\w\s.,x×]", " ", norm)
    datos: dict = {}
    for patron, nombre in TIPOS_ESPACIO:
        if re.search(rf"\b(mi|una?|la|el|nuestra|nuestro)\s+({patron})\b", norm):
            datos["tipo"] = nombre
            break
    for clave, sustantivo, _, _ in _CONTABLES:
        m = re.search(rf"\b{_NUM}\s+{sustantivo}", norm)
        if m and _numero(m.group(1)):
            datos[clave] = _numero(m.group(1))
    # "cuatro cuartos, en cada una ventana" -> una ventana por cuarto (el "una"
    # de "en cada una" no es la cantidad de ventanas).
    if datos.get("cuartos") and re.search(r"\ben cada (uno|una)\b.{0,20}ventana", norm):
        datos["ventanas"] = datos["cuartos"]
    medidas = rv.interpretar_medidas(texto or "")
    if medidas and medidas.get("tipo") == "area":
        datos["medidas"] = {"valor": medidas["valor"], "texto": medidas["texto"], "lados": medidas.get("lados")}
    if re.search(r"\binteriore?s?\b|\bpor dentro\b|\badentro\b", norm):
        datos["alcance"] = "interiores"
    elif re.search(r"\bexteriore?s?\b|\bfachada\b|\bpor fuera\b", norm):
        datos["alcance"] = "exteriores"
    return datos


_FEMENINOS = {"ventana"}


def _contable(n: int, singular: str, plural: str) -> str:
    if n == 1:
        return f"{'una' if singular in _FEMENINOS else 'un'} {singular}"
    return f"{_EN_PALABRAS.get(n, str(n))} {plural}"


def _lados(medidas: dict) -> Optional[str]:
    lados = medidas.get("lados") or []
    if len(lados) == 2:
        return f"{lados[0]:g} × {lados[1]:g} m".replace(".", ",")
    return None


def frase_plantilla(datos: dict) -> Optional[str]:
    """Plantilla determinística; None si no hay nada que reflejar."""
    if not datos:
        return None
    sujeto = datos.get("tipo") or ""
    partes = []
    if datos.get("pisos"):
        partes.append(f"de {_contable(datos['pisos'], 'piso', 'pisos')}")
    if datos.get("medidas"):
        lados = _lados(datos["medidas"])
        partes.append(f"de {lados}" if lados else f"de unos {datos['medidas']['valor']:g} m²".replace(".", ","))
    extras = [_contable(datos[c], s, p) for c, _, s, p in _CONTABLES[1:] if datos.get(c)]
    if not sujeto and not extras:
        # Solo medidas ("una reja de 12 por 3"): no hay nada del lugar que reflejar.
        return None
    if not sujeto:
        sujeto = "un espacio"
    frase = "Entiendo, " + " ".join([sujeto] + partes)
    if extras:
        frase += (", con " if partes else " con ") + (", ".join(extras[:-1]) + " y " + extras[-1]
                                                      if len(extras) > 1 else extras[0])
    if datos.get("alcance"):
        frase += f", y quieres cotizar los {datos['alcance']}"
    frase = frase.strip() + "."
    return frase if len(frase.split()) <= MAX_PALABRAS else None


# ---------------------------------------------------------------------------
# Versión con modelo (apagada por defecto)
# ---------------------------------------------------------------------------
INSTRUCCIONES_RECONOCIMIENTO = (
    "Escribe UNA frase corta en español de Colombia (máximo 20 palabras) que empiece por 'Entiendo,' y "
    "refleje lo que el cliente contó de su obra. Solo usa los datos que recibes. Sin precios, sin cifras de "
    "dinero, sin plazos, sin promesas, sin preguntas y sin datos de contacto. Responde solo la frase."
)
# A la nube va solo este texto fijo y el mensaje enmascarado (sin el JSON).
INSTRUCCIONES_RECONOCIMIENTO_NUBE = INSTRUCCIONES_RECONOCIMIENTO

_DINERO = re.compile(r"\$|\bpesos\b|\bcop\b|\bmill(on|ones)\b|\bmil\b|\d{1,3}(?:[.,]\d{3})+")
_PROMESA = re.compile(r"\b(garantiz\w*|promet\w*|te aseguro|aseguramos|sin falta|seguro que|"
                      r"gratis|descuento|listo para|quedara|quedaria|en \d+ dias)\b")
_CONTACTO = re.compile(r"@|\[(CORREO|TELEFONO|DIRECCION|NOMBRE|NUMERO|DOCUMENTO)\]|\b3\d{9}\b|https?://|www\.")


def frase_valida(frase: Optional[str]) -> bool:
    if not frase or not frase.strip():
        return False
    norm = rv.normalizar(frase)
    return (len(frase.split()) <= MAX_PALABRAS and "?" not in frase and not _DINERO.search(norm)
            and not _PROMESA.search(norm) and not _CONTACTO.search(frase))


def frase_con_modelo(texto: str, datos: dict) -> Optional[str]:
    respuesta = llm_cliente.completar(
        INSTRUCCIONES_RECONOCIMIENTO, json.dumps({"datos": datos, "mensaje": texto}, ensure_ascii=False),
        tarea="reconocimiento", sistema_nube=INSTRUCCIONES_RECONOCIMIENTO_NUBE, mensaje_nube=texto,
        max_tokens=50, temperatura=0.2, plazo_local_s=llm_cliente.timeout_clasificador(),
        plazo_nube_s=llm_cliente.timeout_clasificador(), marcar_traza=False,
    )
    frase = (respuesta.texto.strip().strip('"') if respuesta else "")
    return frase if frase_valida(frase) else None


def frase_reconocimiento(texto: str, datos: Optional[dict] = None) -> Optional[str]:
    """La frase a anteponer, o None (no se dice nada)."""
    datos = extraer_espacio(texto) if datos is None else datos
    if getattr(settings, "RECONOCIMIENTO_CON_MODELO", False):
        return frase_con_modelo(texto, datos) if datos else None
    frase = frase_plantilla(datos)
    return frase if frase_valida(frase) else None
