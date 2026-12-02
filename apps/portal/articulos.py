# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/portal/articulos.py
# -----------------------------------------------------------------------------
# Contenido de los artículos de /aprende/ (Markdown) y su render seguro.
# Si cambias un slug, el chatbot dejará de enlazarlo (ver engine/glosario.py).
# Cargar cambios a la base: python manage.py load_articulos --actualizar
# =============================================================================
"""
articulos.py
============
Lógica pura (sin BD) de la sección educativa "Aprende":

  * `parsear_articulos`  — divide el markdown fuente en artículos por sus
    encabezados "## N. Título" (ver `load_articulos`).
  * `derivar_resumen`    — resumen corto (1-2 oraciones) a partir del cuerpo.
  * `render_markdown`    — markdown -> HTML seguro para mostrar en el sitio.

El contenido en sí NO se reescribe aquí: solo se separa, se le quitan las
anotaciones internas del borrador (ver `ANOTACION_INTERNA_RE`) y se guarda tal
cual está en el archivo fuente.
"""

import re
from dataclasses import dataclass

from django.utils.safestring import mark_safe
from django.utils.text import slugify
from markdown_it import MarkdownIt

# Encabezado de artículo: "## 3. Qué es enchapar (base: documentación p8)".
ENCABEZADO_ARTICULO_RE = re.compile(r"^##\s+(\d+)\.\s+(.+?)\s*$")
# Cualquier encabezado "##" (numerado o no). El archivo cierra con "## Siguiente
# paso", un mensaje de chat para quien lo revisa: NO es un artículo y no debe
# arrastrarse al cuerpo del último.
ENCABEZADO_H2_RE = re.compile(r"^##\s+\S")

# Anotaciones internas del borrador ("(requiere revisión de p8)", "(base:
# documentación p8, complementado)"): son para el equipo, no para el sitio
# público. Se buscan en paréntesis para no tocar texto legítimo del artículo.
ANOTACION_INTERNA_RE = re.compile(
    r"\s*\((?:requiere\s+revisi[oó]n[^)]*|base:\s*[^)]*)\)", re.IGNORECASE
)

# Separador horizontal que el archivo fuente pone entre artículos.
SEPARADOR_RE = re.compile(r"^\s*-{3,}\s*$")

RESUMEN_MAX_CHARS = 260
# Si la primera oración ya es de este largo, no se agrega una segunda.
RESUMEN_OBJETIVO_CHARS = 110

_markdown = MarkdownIt("commonmark", {"html": False, "breaks": False})


@dataclass
class ArticuloParseado:
    orden: int
    titulo: str
    slug: str
    contenido: str
    resumen_corto: str


def limpiar_anotaciones(texto: str) -> str:
    return ANOTACION_INTERNA_RE.sub("", texto)


def _cuerpo_sin_separadores(lineas: list[str]) -> str:
    """Quita líneas vacías y separadores `---` del principio y del final, sin
    tocar nada del interior del artículo."""
    inicio, fin = 0, len(lineas)
    while inicio < fin and (not lineas[inicio].strip() or SEPARADOR_RE.match(lineas[inicio])):
        inicio += 1
    while fin > inicio and (not lineas[fin - 1].strip() or SEPARADOR_RE.match(lineas[fin - 1])):
        fin -= 1
    return "\n".join(lineas[inicio:fin])


def derivar_resumen(contenido: str) -> str:
    """Primera oración (o dos, si la primera es muy corta) del primer párrafo
    de texto del artículo. Se trunca en límite de palabra si excede el máximo.
    Si el párrafo termina en ":" (introduce una lista) se cierra con punto."""
    parrafo = ""
    for bloque in re.split(r"\n\s*\n", contenido.strip()):
        limpio = " ".join(bloque.split())
        if limpio and not re.match(r"^([-*]\s|\d+\.\s)", limpio):
            parrafo = limpio
            break
    if not parrafo:
        return ""

    parrafo = re.sub(r"\*\*(.+?)\*\*", r"\1", parrafo)  # sin marcas de negrita
    oraciones = re.split(r"(?<=[.!?])\s+", parrafo)
    resumen = oraciones[0]
    if len(resumen) < RESUMEN_OBJETIVO_CHARS and len(oraciones) > 1:
        resumen = f"{resumen} {oraciones[1]}"

    if len(resumen) > RESUMEN_MAX_CHARS:
        resumen = resumen[:RESUMEN_MAX_CHARS].rsplit(" ", 1)[0].rstrip(",;:—- ") + "…"
    elif resumen.endswith(":"):
        resumen = resumen[:-1] + "."
    return resumen


def parsear_articulos(texto: str) -> list[ArticuloParseado]:
    """Divide el markdown fuente en artículos ("## N. Título"). Ignora la nota
    introductoria (todo lo anterior al primer encabezado) y cualquier sección
    "##" sin número posterior (ej. "## Siguiente paso")."""
    articulos: list[ArticuloParseado] = []
    actual: dict | None = None

    def cerrar():
        nonlocal actual
        if actual is None:
            return
        contenido = limpiar_anotaciones(_cuerpo_sin_separadores(actual["lineas"]))
        articulos.append(ArticuloParseado(
            orden=actual["orden"],
            titulo=actual["titulo"],
            slug=slugify(actual["titulo"]),
            contenido=contenido,
            resumen_corto=derivar_resumen(contenido),
        ))
        actual = None

    for linea in texto.splitlines():
        m = ENCABEZADO_ARTICULO_RE.match(linea)
        if m:
            cerrar()
            actual = {
                "orden": int(m.group(1)),
                "titulo": limpiar_anotaciones(m.group(2)).strip(),
                "lineas": [],
            }
        elif ENCABEZADO_H2_RE.match(linea):
            cerrar()  # sección sin número (p. ej. "Siguiente paso"): fin del último artículo
        elif actual is not None:
            actual["lineas"].append(linea)
    cerrar()
    return articulos


def render_markdown(contenido: str):
    """Markdown -> HTML. El HTML crudo dentro del contenido se escapa
    (`html: False`), así que solo sale el marcado que genera el propio
    markdown; por eso es seguro marcar el resultado como HTML."""
    return mark_safe(_markdown.render(contenido or ""))
