# =============================================================================
# GUÍA DE MANTENIMIENTO — scripts/generar_tabla_lexico_faq.py
# -----------------------------------------------------------------------------
# Escribe docs/mejoras_6A/lexico_y_faq.md: la tabla COMPLETA del léxico
# (data/lexico_servicios.json) y de la FAQ aprobada (data/faq_aprobada.json)
# para que el dueño de p8 la revise sin abrir el JSON. Marca las palabras
# ambiguas (las que siempre preguntan). Conteo del catálogo por nivel.
# Uso (desde Web_p8): python scripts/generar_tabla_lexico_faq.py
# Vuelve a correrlo cada vez que cambie alguno de los dos JSON.
# =============================================================================
import json
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / "apps" / "chatbot" / "engine" / "data"
SALIDA = RAIZ / "docs" / "mejoras_6A" / "lexico_y_faq.md"


def _celda(valor) -> str:
    if isinstance(valor, (list, tuple)):
        valor = ", ".join(str(v) for v in valor)
    return str(valor or "").replace("|", "/").replace("\n", " ")


def _destino(op: dict) -> str:
    for clave in ("servicio", "servicios", "familia", "especial"):
        if op.get(clave):
            return f"{clave}: {_celda(op[clave])}"
    return "—"


def _conteo_catalogo(lineas: list) -> None:
    """Categorías -> grupos -> subgrupos -> servicios, como los ve el árbol del chat."""
    import os
    import sys
    sys.path.insert(0, str(RAIZ))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")
    import django
    django.setup()
    from apps.chatbot.engine.rules import servicios_catalogo as cat
    lineas.append("| Categoría | Grupos | Subgrupos | Servicios |")
    lineas.append("|---|---|---|---|")
    total = Counter()
    for c in cat.listar_categorias():
        cid = c.get("id")
        grupos = cat.grupos_de_categoria(cid) or {}
        subgrupos = sum(len(cat.subgrupos_de_grupo(cid, g) or {}) for g in grupos)
        servicios = len(cat.servicios_de_categoria(cid) or {})
        total.update({"categorias": 1, "grupos": len(grupos), "subgrupos": subgrupos, "servicios": servicios})
        lineas.append(f"| {_celda(c.get('label') or c.get('nombre') or cid)} | {len(grupos)} | {subgrupos} | {servicios} |")
    lineas.append(f"| **Total ({total['categorias']} categorías)** | {total['grupos']} | {total['subgrupos']} | "
                  f"{total['servicios']} |")


def main() -> None:
    lex = json.loads((DATOS / "lexico_servicios.json").read_text(encoding="utf-8"))
    faq = json.loads((DATOS / "faq_aprobada.json").read_text(encoding="utf-8"))
    L = ["# Léxico y FAQ aprobada del chat de p8", "",
         "Generado con `python scripts/generar_tabla_lexico_faq.py`. No se edita a mano: "
         "se editan los JSON de `apps/chatbot/engine/data/` y se vuelve a generar.", "",
         "**AMBIGUA** = la palabra sola nunca elige: el chat pregunta.", ""]
    L += ["## 1. Familias (una pregunta con máx. 4 opciones + «Otra cosa»)", "",
          "| Familia | Palabras | Pregunta | Opción | Destino | Palabras que la eligen |", "|---|---|---|---|---|---|"]
    for clave, f in lex["familias"].items():
        for i, op in enumerate(f.get("opciones") or [{}]):
            L.append(f"| {clave if i == 0 else ''} | {_celda(f.get('palabras')) if i == 0 else ''} | "
                     f"{_celda(f.get('pregunta')) if i == 0 else ''} | {_celda(op.get('etiqueta'))} | "
                     f"{_destino(op)} | {_celda(op.get('verbos'))} |")
    L += ["", "## 2. Palabras AMBIGUAS (siempre preguntan)", "",
          "| Grupo | Palabras (AMBIGUA) | Se resuelve sola si dice | Pregunta | Opciones |", "|---|---|---|---|---|"]
    for clave, a in lex["ambiguos"].items():
        resuelve = "; ".join(f"{_celda(r.get('palabras'))} → {_destino(r)}" for r in a.get("resuelve_con") or [])
        ops = "; ".join(f"{o.get('etiqueta')} → {_destino(o)}" for o in a.get("opciones") or [])
        L.append(f"| {clave} | {_celda(a.get('palabras'))} | {resuelve} | {_celda(a.get('pregunta'))} | {ops} |")
    L += ["", "## 3. Trabajos especiales (no están en el catálogo: se anotan con sus palabras)", "",
          "| Grupo | Palabras | Pregunta útil |", "|---|---|---|"]
    for clave, e in lex["especiales"].items():
        L.append(f"| {clave} | {_celda(e.get('palabras'))} | {_celda(e.get('pregunta_tamano') or e.get('pregunta'))} |")
    L += ["", "## 4. Espacios (dicen DÓNDE, no QUÉ trabajo)", "", "| Espacio | Palabras |", "|---|---|"]
    for clave, palabras in lex["espacios"].items():
        L.append(f"| {clave} | {_celda(palabras)} |")
    L += ["", f"## 5. Servicios del catálogo ({len(lex['servicios'])}, generados desde el catálogo)", "",
          "| Clave | Servicio | Palabras del nombre | Sinónimos (* = cualquier terminación) |", "|---|---|---|---|"]
    for clave, s in lex["servicios"].items():
        L.append(f"| {clave} | {_celda(s.get('nombre'))} | {_celda(s.get('palabras'))} | {_celda(s.get('sinonimos'))} |")
    L += ["", f"## 6. FAQ aprobada ({len(faq['preguntas'])} preguntas, respuesta fija)", "",
          "| Id | Pregunta | Respuesta | Fuente | Solo sin trabajo |", "|---|---|---|---|---|"]
    for p in faq["preguntas"]:
        L.append(f"| {p['id']} | {_celda(p.get('pregunta'))} | {_celda(p.get('respuesta'))} | "
                 f"{_celda(p.get('fuente'))} | {'sí' if p.get('solo_sin_trabajo') else ''} |")
    L += ["", "### Por confirmar con el dueño (sin fuente: el chat no lo responde con dato fijo)", ""]
    L += [f"- {x}" for x in faq.get("por_confirmar") or []]
    L += ["", "## 7. Catálogo por nivel (árbol del chat)", ""]
    _conteo_catalogo(L)
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(SALIDA)


if __name__ == "__main__":
    main()
