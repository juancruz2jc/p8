# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/respuesta_rag.py
# -----------------------------------------------------------------------------
# Post-proceso de respuestas del asesor IA: recorte de largo y GANCHO
# comercial (frases para invitar a cotizar). Para cambiar las frases edita
# GANCHOS_CATEGORIA / GANCHOS_GENERALES; nunca prometas descuentos ni visita
# gratis fuera de Popayán (lo verifica test_routing_normalizacion).
# =============================================================================
"""
respuesta_rag.py
================
Post-proceso determinístico (sin LLM) de las respuestas del asesor RAG:

1. `acortar_respuesta`: límite DURO de extensión. El prompt ya pide 2-4
   oraciones (ver chatbot_p8/src/prompts.py), pero qwen2.5:7b a veces se
   extiende igual; aquí se corta en el borde de una oración o viñeta
   completa, nunca a mitad de frase.
2. `gancho_cotizar`: cierre comercial que invita a cotizar y agendar la
   visita. Lo escribe el sistema y no el LLM a propósito: así siempre está,
   nunca promete algo que la empresa no ofrece (solo usa políticas reales
   de chatbot_p8/data/documentos/02_Politicas_y_Condiciones_P8.txt) y el
   modelo no puede "agendar" por su cuenta (ver REGLA DE AGENDAMIENTO).
"""

import re
from typing import Optional

from .rules.nlp_engine import normalizar

MAX_PALABRAS = 75
MAX_VINETAS = 4
# Cuando el cliente pide más detalle explícitamente (misma excepción que el
# prompt), se le da más espacio, pero sigue habiendo un tope.
MAX_PALABRAS_DETALLE = 150
MAX_VINETAS_DETALLE = 7

PIDE_DETALLE_REGEX = re.compile(
    r"\b(cuentame mas|explicame (mejor|mas|bien)|mas detalle|en detalle|detalladamente|"
    r"que incluye exactamente|profundiza|paso a paso|explicacion completa)\b"
)

_VINETA_REGEX = re.compile(r"^\s*([-*•]|\d+[.)])\s+")
# Fin de oración: . ! ? seguidos de espacio y una mayúscula (o signo de
# apertura). Exigir la mayúscula evita cortar en "8 a. m. y" o "$55.000".
_FIN_ORACION_REGEX = re.compile(r"(?<=[.!?])\s+(?=[¿¡\"«(*_]*[A-ZÁÉÍÓÚÑ$])")
_CIERRE_COMPLETO_REGEX = re.compile(r"[.!?:)»\"*_]$")


def pide_detalle(mensaje: str) -> bool:
    return bool(PIDE_DETALLE_REGEX.search(normalizar(mensaje)))


def _palabras(texto: str) -> int:
    return len(texto.split())


def acortar_respuesta(texto: str, detallada: bool = False) -> str:
    """Conserva oraciones/viñetas completas mientras quepan en el límite.
    La primera oración siempre se conserva, aunque sola lo supere."""
    max_palabras = MAX_PALABRAS_DETALLE if detallada else MAX_PALABRAS
    max_vinetas = MAX_VINETAS_DETALLE if detallada else MAX_VINETAS
    texto = (texto or "").strip()
    if not texto:
        return texto

    salida: list[str] = []
    palabras = vinetas = 0
    lleno = False
    for linea in texto.splitlines():
        limpia = linea.strip()
        if not limpia:
            salida.append("")
            continue
        if _VINETA_REGEX.match(limpia):
            if vinetas >= max_vinetas:
                continue  # sobran viñetas: se omiten, puede seguir prosa
            n = _palabras(limpia)
            if palabras and palabras + n > max_palabras:
                lleno = True
                break
            salida.append(linea.rstrip())
            palabras += n
            vinetas += 1
            continue
        conservadas = []
        for oracion in _FIN_ORACION_REGEX.split(limpia):
            n = _palabras(oracion)
            if palabras and palabras + n > max_palabras:
                lleno = True
                break
            conservadas.append(oracion)
            palabras += n
        if conservadas:
            salida.append(" ".join(conservadas))
        if lleno:
            break

    lineas = [l for l in "\n".join(salida).strip().splitlines()]
    # Un encabezado de lista ("Incluye:") sin viñetas debajo no aporta nada.
    while len(lineas) > 1 and lineas[-1].strip().endswith(":"):
        lineas.pop()
        while lineas and not lineas[-1].strip():
            lineas.pop()
    resultado = "\n".join(lineas).strip()
    # Si el modelo se cortó a mitad de frase (límite de tokens), se descarta
    # el fragmento final incompleto, siempre que quede algo antes.
    ultima = resultado.splitlines()[-1] if resultado else ""
    if ultima and not _VINETA_REGEX.match(ultima) and not _CIERRE_COMPLETO_REGEX.search(ultima):
        oraciones = _FIN_ORACION_REGEX.split(ultima)
        if len(oraciones) > 1:
            resultado = resultado[: len(resultado) - len(ultima)] + " ".join(oraciones[:-1])
    resultado = re.sub(r"\n{3,}", "\n\n", resultado).strip()
    return resultado or texto


# Cómo se nombra cada categoría del árbol dentro de una frase del gancho.
OBJETO_CATEGORIA = {
    "pisos_paredes_pintura": "tus pisos, paredes o pintura",
    "bano_cocina_integral": "tu baño o tu cocina",
    "plomeria_electricidad": "tu trabajo de plomería o electricidad",
    "carpinteria": "tus puertas, ventanas o muebles",
    "fachada_exteriores": "tu fachada o tus exteriores",
    "construccion_nueva": "tu construcción",
}

GANCHOS_CATEGORIA = (
    "¿Quieres saber cuánto te costaría {objeto}? Toca *Quiero cotizar*: en un par de "
    "minutos te doy un precio estimado y agendas tu visita técnica aquí mismo.",
    "Si te animas con {objeto}, en un par de minutos te doy un precio estimado y "
    "separas tu visita técnica para un lunes. Precio fijo, sin sorpresas, y 3 meses "
    "de garantía en la mano de obra.",
)

GANCHOS_GENERALES = (
    "¿Tienes un proyecto en mente? Toca *Quiero cotizar*: en un par de minutos te doy "
    "un precio estimado y agendas tu visita técnica aquí mismo.",
    "En p8 el precio que acordamos es fijo, sin sorpresas, y la mano de obra tiene 3 "
    "meses de garantía. ¿Arrancamos con tu cotización?",
    "La visita de inspección es gratuita en Popayán y la agendas tú mismo en este "
    "chat: eliges el lunes y la hora que mejor te queden. ¿Empezamos?",
)


def gancho_cotizar(categoria: Optional[str], turno: int) -> str:
    """Cierre comercial para una respuesta suelta del asesor. `turno` rota
    las variantes para que no se lea siempre la misma frase."""
    objeto = OBJETO_CATEGORIA.get(categoria or "")
    if objeto:
        return GANCHOS_CATEGORIA[turno % len(GANCHOS_CATEGORIA)].format(objeto=objeto)
    return GANCHOS_GENERALES[turno % len(GANCHOS_GENERALES)]
