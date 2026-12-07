# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/explica_opciones.py
# -----------------------------------------------------------------------------
# OPCIONES EXPLICADAS (G27, B5/B6). Ante una pregunta con opciones del flujo
# («¿Las paredes necesitan empaste antes de pintar, o solo pintura?») y un
# cliente que dice «explícame cada opción», «qué es eso», «no sé qué
# significa», «cuál me conviene», el chat EXPLICA las opciones (nunca repite
# la pregunta tal cual) y ofrece el botón «No sé, que lo defina el técnico».
# - Datos: data/explicaciones_opciones.json (familia -> etiqueta -> texto y
#   revision_arquitecto). Solo contenido GENERAL de obra: sin cifras, plazos
#   ni afirmaciones sobre p8. Con alguna «pendiente», manage.py check avisa en
#   producción (checks.revisar_explicaciones, chatbot.W002).
# - pide_explicacion(texto): ¿pide que le expliquen o dice que no entiende?
# - aplica(sesion, texto): pide explicación con una pregunta de opciones
#   (pregunta_pendiente tipo «elegir» con explicaciones en los datos).
# - responder(sesion, capa, texto): la explicación (máx. MAX_PALABRAS, solo
#   de la opción nombrada si nombra una), el cierre que varía con la vez y los
#   botones del paso + «No sé, que lo defina el técnico». A la tercera vez
#   seguida, además una persona.
# - SENT_TECNICO: el botón; tecnico(sesion) anota el trabajo «por definir en
#   la visita» y AVANZA (siguiente trabajo o la cotización).
# Lo llama capa_intencion._atender antes del nivel 1 (meta-intenciones).
# Probar: python manage.py test tests.guiones.test_g27_conversacion
# =============================================================================
"""Explicar las opciones de una pregunta del flujo y el botón «lo define el técnico»."""

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

from . import lexico

RUTA = Path(__file__).resolve().parent / "data" / "explicaciones_opciones.json"
MAX_PALABRAS = 60
SENT_TECNICO = "__ip_tecnico__"
ETIQUETA_TECNICO = "No sé, que lo defina el técnico"
INTROS = ("Te explico las opciones:", "Claro, en palabras sencillas:", "Con gusto, una por una:")
CIERRES = (
    "Toca la que más se parezca a lo tuyo; si no estás seguro, toca «No sé, que lo defina el técnico».",
    "Elige la que te suene o toca «No sé, que lo defina el técnico» y seguimos.",
    "No tienes que saberlo: con «No sé, que lo defina el técnico» lo deja definido en la visita.",
)
OFRECE_PERSONA = "Si prefieres, una persona del equipo te ayuda: toca el botón de abajo."
ACUSE_TECNICO = "Listo: eso queda por definir en la visita; el técnico lo revisa contigo allá."
POR_DEFINIR = "por definir en la visita"

_PIDE = re.compile(
    r"\b(explica\w*|expliqu\w*|aclara\w*|"
    r"que (?:es|son|significa\w*|quiere decir) (?:eso|esto|cada|todo|el|la|los|las|un|una|lo de)\b|"
    r"que (?:es|son|significa)$|que significa|que quiere decir|"
    r"no (?:se|entiendo|entendi|comprendo|conozco) (?:que|cual|la diferencia|las opciones|nada de|eso|lo que)|"
    r"no entiendo\b|cual (?:me conviene|me recomienda\w*|es mejor|escojo|elijo|es la diferencia)|"
    r"(?:que|cual es la) diferencia|"
    r"no se (?:cual|que)\b)")


_DUDA_DE_OBRA = re.compile(r"\bno (?:entiendo|se|comprendo) (?:por ?que|como|cuando|donde|cuanto)\b")


@lru_cache(maxsize=1)
def datos() -> dict:
    try:
        return json.loads(RUTA.read_text(encoding="utf-8")).get("familias") or {}
    except (OSError, ValueError):
        return {}


def recargar() -> None:
    datos.cache_clear()


def pendientes() -> int:
    """Explicaciones sin revisar por el arquitecto (para el chequeo de despliegue)."""
    return sum(1 for fam in datos().values() for o in (fam.get("opciones") or {}).values()
               if (o.get("revision_arquitecto") or "pendiente") != "aprobada")


def pide_explicacion(texto: str) -> bool:
    crudo = (texto or "").strip()
    if not crudo or crudo.startswith("__"):
        return False
    norm = lexico.normalizar(crudo)
    if _DUDA_DE_OBRA.search(norm):
        return False  # «no entiendo por qué se agrieta la pared»: es una pregunta de obra
    return bool(_PIDE.search(norm))


def _explicaciones(pendiente: dict) -> list:
    """[(etiqueta, texto)] de las opciones de la pregunta pendiente."""
    trabajo = pendiente.get("trabajo") or {}
    fam = datos().get(trabajo.get("familia") or "") or {}
    textos = fam.get("opciones") or {}
    salida = []
    for d in pendiente.get("destinos") or []:
        etiqueta = d.get("etiqueta") or ""
        if etiqueta in textos and textos[etiqueta].get("texto"):
            salida.append((etiqueta, textos[etiqueta]["texto"]))
    return salida


def aplica(sesion, texto: str) -> bool:
    pendiente = getattr(sesion, "pregunta_pendiente", None) or {}
    return (pendiente.get("tipo") == "elegir" and bool(_explicaciones(pendiente))
            and pide_explicacion(texto))


def _nombradas(explicaciones: list, texto: str) -> list:
    """Las opciones que nombra («qué es eso del drywall»)."""
    palabras = set(lexico.tokens(texto))
    salida = []
    for etiqueta, texto_op in explicaciones:
        propias = {p for p in lexico.tokens(etiqueta) if len(p) > 3}
        if propias & palabras:
            salida.append((etiqueta, texto_op))
    return salida


def _palabras(texto: str) -> int:
    return len(re.findall(r"\w+", texto or ""))


def explicacion(explicaciones: list, veces: int) -> str:
    intro = INTROS[(veces - 1) % len(INTROS)]
    partes = [intro]
    for etiqueta, texto_op in explicaciones:
        parte = f"«{etiqueta}»: {texto_op}"
        if _palabras(" ".join(partes + [parte])) > MAX_PALABRAS:
            break
        partes.append(parte)
    return " ".join(partes)


def ultima_explicacion(reply: str) -> str:
    """La explicación de la respuesta (sin el cierre), para las pruebas."""
    return (reply or "").split("\n\n")[0]


def opciones_con_tecnico(opciones: Optional[list]) -> list:
    opciones = [o for o in opciones or [] if o.get("value") != SENT_TECNICO]
    boton = {"label": ETIQUETA_TECNICO, "value": SENT_TECNICO}
    # Antes de «Otra cosa» (el último botón del paso).
    from .idea_primero import SENT_OTRA
    i = next((k for k, o in enumerate(opciones) if o.get("value") == SENT_OTRA), len(opciones))
    return opciones[:i] + [boton] + opciones[i:]


def responder(sesion, capa: dict, texto: str) -> dict:
    from . import capa_intencion, meta_intencion
    pendiente = sesion.pregunta_pendiente or {}
    todas = _explicaciones(pendiente)
    elegidas = _nombradas(todas, texto) or todas
    turno = int(getattr(sesion, "contador_turnos", 0) or 0)
    previo = capa.get("explica_opciones") or {}
    seguida = previo.get("turno") == turno - 1 and previo.get("pregunta") == pendiente.get("texto")
    veces = int(previo.get("veces") or 0) + 1 if seguida else 1
    capa["explica_opciones"] = {"turno": turno, "veces": veces, "pregunta": pendiente.get("texto")}
    cuerpo = explicacion(elegidas, veces)
    cierre = CIERRES[(veces - 1) % len(CIERRES)]
    opciones = opciones_con_tecnico(pendiente.get("opciones"))
    if veces >= 3 and not (capa.get("pidio_persona") or capa.get("rechazo_persona")):
        cierre = f"{cierre} {OFRECE_PERSONA}"
        opciones = meta_intencion.con_salida(opciones, capa=capa)
    sesion.pregunta_pendiente = {**pendiente, "opciones": opciones}
    sesion.capa = capa
    return capa_intencion._resp(f"{cuerpo}\n\n{cierre}", opciones, estado="arbol" if sesion.en_arbol else "ai")


def tecnico(sesion) -> dict:
    """«No sé, que lo defina el técnico»: el trabajo queda anotado por
    definir en la visita y la conversación avanza."""
    from . import idea_primero
    pendiente = sesion.pregunta_pendiente or {}
    trabajo = dict(pendiente.get("trabajo") or {})
    if not trabajo:
        return idea_primero._retomar(sesion, "")
    nombre = idea_primero._nombre_corto(trabajo)
    base = nombre if nombre and nombre != "un trabajo especial" else (trabajo.get("texto") or "el trabajo")
    trabajo["texto"] = f"{base} ({POR_DEFINIR})"[:200]
    trabajo["por_definir"] = True
    return idea_primero._registrar_especial(sesion, trabajo, preguntar=False, acuse=ACUSE_TECNICO)
