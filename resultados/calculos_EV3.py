# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — resultados/calculos_EV3.py
# -----------------------------------------------------------------------------
# Script de EVALUACIÓN del trabajo de grado (no lo usa el sitio). Se corre a
# mano; si cambian textos del chatbot, sus resultados pueden variar.
# =============================================================================
"""
calculos_EV3.py
===============
Lee resultados/registro_chatbot.csv (y mapeo_EV3.csv para la cobertura) y
reproduce las cifras de las tablas del informe resultados/informe_registro_EV3.md.

    python resultados/calculos_EV3.py              -> imprime las tablas
    python resultados/calculos_EV3.py --verificar  -> comprueba que cada fila de
                                                      tabla calculada aparece, tal
                                                      cual, en el informe

Convenciones:
- Los montos se convierten a número solo aquí: "$44.179.410" -> 44179410 (el
  punto es separador de miles). El CSV no se modifica.
- Amplitud del rango = (máximo - mínimo) / punto medio x 100, con punto medio
  = (mínimo + máximo) / 2.
- Coeficiente de variación = desviación estándar muestral (n - 1) / media x 100.
- Las filas con "Intento fallido" en la observación no entran en los cálculos.
"""

import csv
import re
import statistics
import sys
from pathlib import Path

RES = Path(__file__).resolve().parent
CSV_PATH = RES / "registro_chatbot.csv"
INFORME = RES / "informe_registro_EV3.md"


def cop(texto: str):
    """'$1.234.567' -> 1234567; '$2,5 millones' -> 2500000; '' -> None."""
    if not texto:
        return None
    t = texto.replace("$", "").strip().lower()
    mult = 1
    if "millon" in t or "millón" in t:
        mult = 1_000_000
        t = re.sub(r"\s*mill(o|ó)n(es)?", "", t)
    elif t.endswith("mil"):
        mult = 1_000
        t = t[:-3].strip()
    if mult > 1:
        return round(float(t.replace(".", "").replace(",", ".")) * mult) if "," in t else round(float(t) * mult)
    return int(t.replace(".", "").replace(",", ""))


def fmt_cop(n) -> str:
    if n is None:
        return "—"
    return "$" + f"{round(n):,}".replace(",", ".")


def fmt_pct(x) -> str:
    return "—" if x is None else f"{x:.1f}".replace(".", ",") + " %"


def amplitud(mn, mx):
    if mn is None or mx is None:
        return None
    medio = (mn + mx) / 2
    return (mx - mn) / medio * 100 if medio else None


def cv(valores):
    valores = [v for v in valores if v is not None]
    if len(valores) < 2:
        return None
    media = statistics.mean(valores)
    return statistics.stdev(valores) / media * 100 if media else None


def leer():
    with CSV_PATH.open(encoding="utf-8") as f:
        filas = list(csv.DictReader(f))
    return [r for r in filas if "Intento fallido" not in r["observacion"]], filas


def valor_unico(r):
    m = re.search(r"Valor único, sin rango: (\$\d{1,3}(?:\.\d{3})*)", r["observacion"])
    return m.group(1) if m else ""


def tabla(encabezado, filas):
    lineas = ["| " + " | ".join(encabezado) + " |", "|" + "|".join("---" for _ in encabezado) + "|"]
    lineas += ["| " + " | ".join(str(c) for c in f) + " |" for f in filas]
    return "\n".join(lineas)


def ruta_de(r):
    obs = r["observacion"]
    if "asesor RAG" in obs.split("Ruta por turno")[0]:
        return "Asesor RAG"
    if "FAQ fija" in obs.split("Ruta por turno")[0]:
        return "FAQ fija"
    return "Motor de reglas"


# ---------------------------------------------------------------------------
# Cobertura (conceptos de la ficha frente al mapeo)
# ---------------------------------------------------------------------------
# El mapeo trae todos los conceptos de las fichas. Estados posibles de
# `opcion_elegida`: una ruta de botones (consultado), "Sin equivalente",
# "Sin área" (la ficha no da cantidad) o "No se consulta (desglosado)".
CATALOGO = RES.parent / "chatbot_p8" / "data" / "arbol_servicios.json"
# Código de la lista del dueño -> (categoría, id) del servicio cargado.
CODIGO_A_SERVICIO = {f"B0{i}": ("pisos_paredes_pintura", str(30 + i)) for i in range(1, 10)}
CODIGO_A_SERVICIO["B10"] = ("plomeria_electricidad", "40")


def cobertura():
    with (RES / "mapeo_EV3.csv").open(encoding="utf-8") as f:
        mapeo = list(csv.DictReader(f))
    detalle, resumen = [], []
    for ficha in ("COT-H-01", "COT-H-04", "COT-H-05"):
        consultados = desglosados = 0
        filas = []
        for r in mapeo:
            if r["ficha"] != ficha:
                continue
            op = r["opcion_elegida"]
            if op.startswith("No se consulta"):
                estado = "Cubierto por sus componentes desglosados (red de agua potable y red sanitaria)"
                desglosados += 1
            elif op.startswith("Sin equivalente"):
                estado = "Sin equivalente"
            elif op.startswith("Sin área"):
                estado = "Sin área"
            else:
                estado = "Consultado: " + op.split(">")[-1].strip()
                consultados += 1
            filas.append((r["concepto"], r["cantidad"], estado))
        total = len(filas)
        detalle += [(ficha, c, q, e) for c, q, e in filas]
        resumen.append((ficha, total, consultados, desglosados,
                        fmt_pct(consultados / total * 100),
                        fmt_pct((consultados + desglosados) / total * 100)))
    return detalle, resumen


# ---------------------------------------------------------------------------
def construir():
    filas, todas = leer()
    salida = {}

    # Tabla A: ruta árbol, COT-H-01 y COT-H-04 (servicios + total)
    a = [r for r in filas if r["componente"] == "A"]
    ta = []
    for r in a:
        mn, mx = cop(r["minimo"]), cop(r["maximo"])
        ta.append((r["caso"], r["servicio"], r["area_m2_ingresada"] or "—", r["minimo"] or "—",
                   r["maximo"] or "—", valor_unico(r) or "—", fmt_pct(amplitud(mn, mx))))
    salida["A_arbol"] = tabla(["Caso", "Servicio (concepto → botón)", "Cantidad ingresada", "Mínimo", "Máximo",
                               "Valor único", "Amplitud"], ta)

    # Tabla B: verificación de fidelidad del asesor frente a la lista cargada
    import json
    cat = {(x["categoria"], x["id"]): x for x in json.loads(CATALOGO.read_text(encoding="utf-8"))["servicios"]}
    b = [r for r in filas if r["componente"] == "B"]
    tb, fieles = [], 0
    for r in b:
        clave = CODIGO_A_SERVICIO.get(r["caso"])
        if clave:
            serv = cat[clave]
            tarifa = serv["precio_solo_mano_obra"]["min"]
            cargada = f"{fmt_cop(tarifa)} por {serv['unidad_cobro']}"
            mn, mx, vu = cop(r["minimo"]), cop(r["maximo"]), cop(valor_unico(r))
            if mn is None and vu is None:
                coincide = "Sin precio"
            else:
                coincide = "Sí" if (vu == tarifa if mn is None else mn == mx == tarifa) else "No"
                fieles += coincide == "Sí"
            # Unidad: "por metro cuadrado" y "por m²" son la misma unidad; sin unidad en el texto -> "No indica".
            norm = {"por metro cuadrado": "m²", "por m²": "m²", "por metro lineal": "ml", "por ml": "ml",
                    "por baño": "baño"}
            if coincide == "Sin precio":
                unidad_ok = "—"
            elif not r["unidad"]:
                unidad_ok = "No indica"
            else:
                unidad_ok = "Sí" if norm.get(r["unidad"].strip().lower()) == serv["unidad_cobro"] else "No"
        else:
            cargada, coincide, unidad_ok = "No cargada", "—", "—"
        tb.append((r["caso"], r["servicio"], ruta_de(r), r["minimo"] or valor_unico(r) or "Sin precio",
                   r["maximo"] or "—", r["unidad"] or "—", cargada, coincide, unidad_ok))
    salida["B"] = tabla(["Código", "Servicio", "Ruta", "Mínimo o valor único", "Máximo", "Unidad devuelta",
                         "Tarifa cargada en el catálogo", "Coincide el valor", "Coincide la unidad"], tb)
    salida["B_fidelidad"] = (f"Servicios B01 a B10 cuyo primer precio citado coincide con la tarifa cargada: "
                             f"{fieles} de {sum(1 for r in b if r['caso'] in CODIGO_A_SERVICIO)}.")

    # C1 y C2 (totales de la ruta árbol)
    def totales(comp):
        return [r for r in filas if r["componente"] == comp and r["servicio"].startswith("Total estimado")]

    c1 = totales("C1")
    mins, maxs, meds = [], [], []
    tc1 = []
    for r in c1:
        mn, mx = cop(r["minimo"]), cop(r["maximo"])
        mins.append(mn); maxs.append(mx); meds.append((mn + mx) / 2)
        tc1.append((r["corrida"], r["minimo"], r["maximo"], fmt_cop((mn + mx) / 2)))
    tc1.append(("CV", fmt_pct(cv(mins)), fmt_pct(cv(maxs)), fmt_pct(cv(meds))))
    salida["C1"] = tabla(["Corrida", "Mínimo", "Máximo", "Punto medio"], tc1)

    c2 = totales("C2")
    tc2 = []
    base = None
    for r in c2:
        mn, mx = cop(r["minimo"]), cop(r["maximo"])
        medio = (mn + mx) / 2
        cub = next((x for x in filas if x["componente"] == "C2" and x["corrida"] == r["corrida"]
                    and x["servicio"].startswith("Cubierta")), None)
        cub_val = cop(cub["minimo"] or valor_unico(cub)) if cub else None
        if base is None:
            base = (medio, cub_val)
        area_num = float(r["area_m2_ingresada"].replace(" m²", "").replace(",", "."))
        tc2.append((r["area_m2_ingresada"], fmt_cop(cub_val), fmt_cop(cub_val / area_num), r["minimo"],
                    r["maximo"], fmt_cop(medio), fmt_cop(medio - base[0])))
    salida["C2"] = tabla(["Área de cubierta ingresada", "Precio de la cubierta", "Cubierta por m²",
                          "Mínimo total", "Máximo total", "Punto medio total", "Diferencia frente a 213,22 m²"],
                         tc2)

    ct = [r for r in filas if r["componente"] == "C1-texto"]
    m1, x1 = [cop(r["minimo"]) for r in ct], [cop(r["maximo"]) for r in ct]
    tct = [(r["corrida"], ruta_de(r), r["minimo"] or valor_unico(r) or "Sin precio", r["maximo"] or "—",
            r["unidad"] or "—") for r in ct]
    tct.append(("CV", "", fmt_pct(cv(m1)), fmt_pct(cv(x1)), ""))
    salida["C1_texto"] = tabla(["Corrida", "Ruta", "Mínimo", "Máximo", "Unidad"], tct)
    textos_c1t = [r["respuesta_literal"] for r in ct]
    salida["C1_texto_identicas"] = (f"Respuestas literales idénticas en C1-texto: "
                                    f"{len(set(textos_c1t))} texto(s) distinto(s) en {len(textos_c1t)} corridas.")
    por_corrida = {}
    for r in filas:
        if r["componente"] == "C1":
            por_corrida.setdefault(r["corrida"], []).append(r["respuesta_literal"])
    ref = por_corrida.get("1", [])
    distintas = sum(1 for c, textos in por_corrida.items() if c != "1"
                    for a, b_ in zip(textos, ref) if a != b_)
    salida["C1_identicas"] = (f"Respuestas de C1 (corridas 2 y 3) con texto literal distinto al de la corrida 1: "
                              f"{distintas} de {sum(len(t) for c, t in por_corrida.items() if c != '1')}.")

    # Sin rango: ruta texto (con respuesta literal) y conteo de la ruta árbol
    sr_txt = [r for r in filas if not r["minimo"] and r["componente"] in ("B", "C1-texto")]
    salida["sin_rango_texto"] = tabla(
        ["Componente", "Caso", "Corrida", "Motivo", "Respuesta literal"],
        [(r["componente"], r["caso"], r["corrida"] or "—",
          ("Valor único: " + valor_unico(r)) if valor_unico(r) else "Sin precio",
          " ".join(re.sub(r"<[^>]+>", "", r["respuesta_literal"]).split()).replace("|", "/")) for r in sr_txt])
    arbol = [r for r in filas if r["componente"] in ("A", "C1", "C2") and not r["servicio"].startswith("Total")]
    conteo = []
    grupos = [("A", "COT-H-01"), ("A", "COT-H-04"), ("C1", "COT-H-01"), ("C2", "COT-H-01")]
    for comp, caso in grupos:
        sub = [r for r in arbol if r["componente"] == comp and r["caso"] == caso]
        conteo.append((f"{comp} ({caso})", len(sub), sum(1 for r in sub if not r["minimo"]),
                       sum(1 for r in sub if r["minimo"])))
    salida["sin_rango_arbol"] = tabla(["Componente", "Respuestas de precio por servicio", "Valor único (sin rango)",
                                       "Con rango"], conteo)

    # Fallidos
    fallidos = [r for r in todas if "Intento fallido" in r["observacion"]]
    salida["fallidos"] = f"Intentos fallidos registrados: {len(fallidos)}."

    # Conteos
    sesiones = {r["observacion"].split("Transcripción: ")[-1].rstrip(".") for r in todas}
    salida["conteos"] = (f"Filas del registro: {len(todas)}. Conversaciones (sesiones) ejecutadas: "
                         f"{len(sesiones)}.")

    import json
    ses = []
    for r in todas:
        ref = r["observacion"].split("Transcripción: ")[-1].rstrip(".")
        if ref not in [x[0] for x in ses]:
            d = json.loads((RES / ref).read_text(encoding="utf-8"))
            ses.append((ref, r["componente"], r["caso"], r["corrida"] or "—", d["inicio"], d["fin"],
                        len(d["turnos"])))
    salida["sesiones"] = tabla(["Transcripción", "Componente", "Caso", "Corrida", "Inicio", "Fin",
                                "Mensajes enviados"], ses)

    det, res = cobertura()
    salida["cobertura_detalle"] = tabla(["Ficha", "Concepto", "Cantidad de la ficha", "Estado"], det)
    salida["cobertura_resumen"] = tabla(["Ficha", "Conceptos", "Consultados", "Cubiertos por desglose",
                                         "Cobertura (consultados)", "Cobertura (con desglose)"], res)
    return salida


def main():
    salida = construir()
    if "--verificar" in sys.argv:
        informe = INFORME.read_text(encoding="utf-8")
        faltan = []
        for clave, bloque in salida.items():
            for linea in bloque.splitlines():
                if linea.startswith("|---"):
                    continue
                if linea not in informe:
                    faltan.append((clave, linea))
        if faltan:
            for c, l in faltan:
                print(f"NO COINCIDE [{c}]: {l}")
            sys.exit(1)
        print(f"Verificación correcta: las {sum(len(b.splitlines()) for b in salida.values())} líneas "
              f"calculadas aparecen tal cual en el informe.")
        return
    for clave, bloque in salida.items():
        print(f"\n### {clave}\n\n{bloque}")


if __name__ == "__main__":
    main()
