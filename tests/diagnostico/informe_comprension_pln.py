# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/diagnostico/informe_comprension_pln.py
# -----------------------------------------------------------------------------
# Arma resultados/cap3/comprension_pln.md con los registros JSONL por frase de
# proveedor_operacion.py («reglas» y «operacion») y, si se da, el de la
# corrida anterior de «conductor_nube» (proveedor_conductor.py). Vuelve a
# puntuar cada frase con medir_comprension.evaluar_frase (la misma regla de
# la medición: lectura principal o alternativa aceptada), así que las cifras
# coinciden con los informes de medir_comprension.
#
# Correr:
#   python tests/diagnostico/informe_comprension_pln.py --reglas R.jsonl --operacion O.jsonl [--anterior A.jsonl]
# =============================================================================
"""Informe comparativo de comprensión (reglas frente a operación)."""

import argparse
import collections
import json
import statistics
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
sys.path.insert(0, str(AQUI))
import medir_comprension as mc  # noqa: E402

DIM = ("servicios", "medidas", "intencion", "frustracion")


def cargar(ruta: str) -> dict:
    """{id: fila} (la última fila de cada id, si se repitió)."""
    filas = {}
    with open(ruta, encoding="utf-8") as f:
        for linea in f:
            if linea.strip():
                fila = json.loads(linea)
                filas[fila["id"]] = fila
    return filas


def puntuar(banco: dict, registro: dict) -> list:
    salida = []
    for mitad, fr in mc.frases(banco):
        fila = registro.get(fr["id"])
        if fila is None:
            continue
        ev = mc.evaluar_frase(fr, fila["predicho"])
        esperado = mc.objetivos(fr)[ev["lectura"]]
        salida.append({"mitad": mitad, "frase": fr, "fila": fila, "esperado": esperado, **ev})
    return salida


def p(v: list, q: float):
    v = sorted(x for x in v if x is not None)
    if not v:
        return None
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))]


def ms(x) -> str:
    if x is None:
        return "—"
    return f"{x:,.0f}".replace(",", ".") if x >= 10 else f"{x:.2f}".replace(".", ",")


def pct(a: int, b: int) -> str:
    return f"{100 * a / b:.1f} %".replace(".", ",") if b else "—"


def metricas(evals: list) -> dict:
    n = len(evals)
    d = {"n": n, "ok": sum(e["ok"] for e in evals)}
    for dim in DIM:
        d[dim] = {k: sum(e["cuentas"][dim][k] for e in evals) for k in ("tp", "fp", "fn")}
    d["respaldos"] = sum(bool(e["fila"].get("respaldo") or e["fila"].get("origen") == "respaldo"
                          or int((e["fila"].get("decision") or {}).get("nivel") or 0) == 4) for e in evals)
    lat = [e["fila"].get("duracion_ms") for e in evals]
    d["p50"], d["p95"] = p(lat, 0.5), p(lat, 0.95)
    d["origen"] = collections.Counter(e["fila"].get("origen") or "—" for e in evals)
    return d


def celda(c: dict) -> str:
    return f"{c['tp']} / {c['fp']} / {c['fn']}"


def tabla_comparativa(series: list) -> list:
    """series: [(nombre, mitad, metricas)]."""
    lin = ["| Proveedor | Mitad | Frases | Frases OK | Exactitud de intención | Servicios (aciertos / FP / omisiones) "
           "| Medidas (aciertos / FP / omisiones) | Frustración (aciertos / FP / omisiones) | Respaldos "
           "| Latencia p50 (ms) | Latencia p95 (ms) |",
           "|---|---|---:|---:|---:|---|---|---|---:|---:|---:|"]
    for nombre, mitad, m in series:
        lin.append(f"| {nombre} | {mitad} | {m['n']} | {m['ok']} ({pct(m['ok'], m['n'])}) | "
                   f"{pct(m['intencion']['tp'], m['n'])} | {celda(m['servicios'])} | {celda(m['medidas'])} | "
                   f"{celda(m['frustracion'])} | {m['respaldos']} | {ms(m['p50'])} | {ms(m['p95'])} |")
    return lin


def precision_exhaustividad(evals: list, intenciones: list) -> list:
    lin = ["| Intención | Esperadas | Predichas | Aciertos | Precisión | Exhaustividad |",
           "|---|---:|---:|---:|---:|---:|"]
    for it in intenciones + ["desconocido"]:
        esp = sum(1 for e in evals if e["esperado"]["intencion"] == it)
        pred = sum(1 for e in evals if (e["fila"]["predicho"].get("intencion") or "desconocido") == it)
        tp = sum(1 for e in evals if e["esperado"]["intencion"] == it
                 and (e["fila"]["predicho"].get("intencion") or "desconocido") == it)
        if not esp and not pred:
            continue
        lin.append(f"| {it} | {esp} | {pred} | {tp} | {pct(tp, pred) if pred else '—'} | "
                   f"{pct(tp, esp) if esp else '—'} |")
    return lin


def corto(d: dict) -> str:
    return mc._corto(d).replace("|", "/")


def categorias_con_fallos(evals: list, top: int = 6, ejemplos: int = 2) -> list:
    por = collections.defaultdict(list)
    for e in evals:
        por[e["frase"]["categoria"]].append(e)
    orden = sorted(por, key=lambda c: (-sum(not e["ok"] for e in por[c]), c))
    lin = ["| Categoría | Frases | Fallan | Dimensión que más falla | Ejemplos (texto → leído; esperado) |",
           "|---|---:|---:|---|---|"]
    for c in orden[:top]:
        malas = [e for e in por[c] if not e["ok"]]
        if not malas:
            continue
        dims = collections.Counter(d for e in malas for d in DIM if not e["cuentas"][d]["ok"])
        ej = "<br>".join(f"«{e['frase']['texto']}» → {corto(e['fila']['predicho'])}; esperado {corto(e['esperado'])}"
                         for e in malas[:ejemplos])
        lin.append(f"| {c} | {len(por[c])} | {len(malas)} | {dims.most_common(1)[0][0]} ({dims.most_common(1)[0][1]}) "
                   f"| {ej} |")
    return lin


TEXTO_CAMINO = """\
## 1. Qué se mide y por qué se cambió el proveedor

- **Proveedor anterior («conductor_nube»):** cada frase entra como primer mensaje de una conversación por la API del chat \
(`tests/diagnostico/proveedor_conductor.py`, `comprender`).
  - El turno sí recorre el camino de operación: reglas de la lista cerrada, conductor con el modelo en la nube, \
validador y red de seguridad.
  - Lo que no coincide es la **lectura** del resultado:
    - **Servicios:** se leen solo de la ficha del flujo de siempre (`capa.ficha`) o de la clave del servicio del \
conductor traducida como id del catálogo. El conductor guarda claves léxicas («cielo raso», «piso») con su familia en \
`canonico`, así que el servicio se pierde (por ejemplo, «kiero arreglar el techo falso…» → sin servicio).
    - **Intención:** cuando responde el conductor, la capa de intención deja la etiqueta neutral «pregunta» \
(`apps/chatbot/engine/capa_intencion.py:452`, «entendido: neutral»), y el proveedor la tradujo como \
«pregunta sobre la empresa». De ahí salen 41 falsos positivos de intención en la mitad reservada.
  - Además no abría la sesión antes del primer mensaje, como sí hace el widget (`static/js/chat.js`, `asegurarSesion`).
- **Proveedor nuevo («operacion»):** `tests/diagnostico/proveedor_operacion.py`.
  - **Camino:** el mismo turno del widget. Abre una sesión nueva por frase (`POST /chatbot/api/sesion/nueva/`) y envía \
el mensaje con `message`, `display` y `session_id` (`POST /chatbot/api/mensaje/`), sin contexto previo y con las \
variables del piloto.
  - **Servicios y medidas:** se leen de la ficha del conductor (`canonico`, o la clave léxica resuelta con \
`estimado_referencial.claves_del_servicio`) y, si el turno cayó a la red de seguridad, de la ficha de siempre.
  - **Intención:** sale de la decisión del turno (`capa.decision`). Con nivel 3 (decidió el modelo) se usa su acción \
y lo que dejó en la ficha; con «responder» sin datos, las señales del turno (molestia o tema de política). Si no hay \
ninguna señal, queda «desconocido» y cuenta como omisión, no como falso positivo.
  - **Frustración:** se marca si el mensaje quedó como queja, si la sesión subió a frustración 2 o más, o si el \
conductor contó una molestia.
- **Proveedor «reglas»:** `tests/diagnostico/medir_comprension.py`, `ProveedorReglas`. Es la comprensión por reglas \
sin sesión, cronometrada frase por frase. Su latencia es solo la del cálculo de las reglas.
- **Puntuación:** cada frase se compara con la lectura principal del banco o con una alternativa aceptada \
(`medir_comprension.evaluar_frase`). Una frase es «OK» si acierta las cuatro dimensiones.
- **Latencia:** en «operacion» es la que guarda la vista para el turno completo (`ChatMessage.duracion_ms`).
- **Respaldo:** una frase cuenta como respaldo si la respuesta tiene origen «respaldo», nivel de decisión 4 o un \
motivo de respaldo.
"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reglas", required=True)
    ap.add_argument("--operacion", required=True)
    ap.add_argument("--anterior", default="", help="registro de conductor_nube (opcional, para comparar)")
    ap.add_argument("--salida", default=str(RAIZ / "resultados" / "cap3" / "comprension_pln.md"))
    args = ap.parse_args(argv)
    banco = mc.cargar_banco()
    intenciones = list(banco["_meta"]["intenciones"])
    ev_r = puntuar(banco, cargar(args.reglas))
    ev_o = puntuar(banco, cargar(args.operacion))
    series = []
    for mitad in mc.MITADES:
        series.append(("Reglas", mitad, metricas([e for e in ev_r if e["mitad"] == mitad])))
        series.append(("Operación", mitad, metricas([e for e in ev_o if e["mitad"] == mitad])))
    ev_a = puntuar(banco, cargar(args.anterior)) if args.anterior else []
    if ev_a:
        series.append(("Conductor_nube (lectura anterior)", "reservada",
                       metricas([e for e in ev_a if e["mitad"] == "reservada"])))
    res_o = [e for e in ev_o if e["mitad"] == "reservada"]
    res_r = [e for e in ev_r if e["mitad"] == "reservada"]
    lineas = ["# Comprensión del lenguaje: reglas frente al turno de operación", "",
              f"**Banco:** `tests/diagnostico/banco_comprension.json`, con {len(banco['desarrollo'])} frases de desarrollo y "
              f"{len(banco['reservada'])} de la mitad reservada.",
              "",
              "**Condiciones de la corrida:** cada frase es el primer mensaje de una conversación nueva, sin contexto, sobre "
              "una base en memoria. Con «operacion», el modelo en la nube conduce en modo conductor.", "", TEXTO_CAMINO,
              "## 2. Tabla comparativa por mitad", "",
              "Las celdas de cada dimensión dan aciertos / falsos positivos (FP) / omisiones. La exactitud de "
              "intención es la proporción de frases con la intención correcta.", ""]
    lineas += tabla_comparativa(series) + [""]
    for nombre, mitad, m in series:
        if nombre == "Operación":
            orig = ", ".join(f"{k}: {v}" for k, v in m["origen"].most_common())
            lineas.append(f"- **Origen de la respuesta, operación ({mitad}):** {orig}.")
    lineas += ["", "## 3. Precisión y exhaustividad por intención (mitad reservada)", "",
               "Se compara contra la intención de la lectura con la que se puntuó cada frase.", "",
               "### Operación", ""] + precision_exhaustividad(res_o, intenciones) + [
               "", "### Reglas", ""] + precision_exhaustividad(res_r, intenciones) + [
               "", "## 4. Categorías con más fallos (mitad reservada)", "", "### Operación", ""] + \
        categorias_con_fallos(res_o) + ["", "### Reglas", ""] + categorias_con_fallos(res_r) + [""]
    Path(args.salida).parent.mkdir(parents=True, exist_ok=True)
    Path(args.salida).write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print(f"Informe: {args.salida}")
    for nombre, mitad, m in series:
        print(nombre, mitad, f"OK {m['ok']}/{m['n']}", "int", m["intencion"], "srv", m["servicios"],
              "med", m["medidas"], "fr", m["frustracion"], "resp", m["respaldos"], "p50", m["p50"], "p95", m["p95"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
