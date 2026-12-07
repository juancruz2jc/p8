"""GUÍA DE MANTENIMIENTO — tests/diagnostico/simular_borrador_servicios.py
Simulación N17: qué pasaría si docs/conocimiento_propuesto/servicios_borrador.json se cargara.
Correr desde Web_p8 (CHATBOT_PRECARGAR=0, LLM_PROVEEDOR=ninguno):
  SIM_SALIDA=<carpeta temporal>/sim_ manage.py shell -c "exec(open(r'tests/diagnostico/simular_borrador_servicios.py', encoding='utf-8').read())"
Variables: SIM_SALIDA (prefijo de los CSV de salida, fuera del repositorio), SIM_BORRADOR (otro borrador).
Resultado de N17: docs/diagnostico_conocimiento/G_simulacion_borrador_N17.md.
No escribe en conocimiento_p8.json: arma una copia temporal en el scratchpad y apunta
conocimiento.RUTA a ella solo dentro de este proceso."""
import csv
import json
import os
from collections import Counter
from pathlib import Path

from apps.chatbot.engine import conocimiento
from apps.chatbot.management.commands import probar_conocimiento as pc

BASE = Path.cwd()
SCRATCH = Path(os.environ["SIM_SALIDA"]).parent
BANCO = BASE / "tests/diagnostico/banco_preguntas_v2.csv"
BORRADOR = Path(os.environ.get("SIM_BORRADOR", BASE / "docs/conocimiento_propuesto/servicios_borrador.json"))

# Equivalencias SOLO para la simulación: una entrada del borrador cuenta como aceptable en
# una fila si la fila espera (o acepta) alguna de estas entradas actuales.
SERV = {"servicios_ofrecidos"}
CONS = {"fases_construccion", "sistemas_construccion", "servicios_ofrecidos"}
EQUIV = {
    "srv_pisos_ceramica": SERV | {"pisos_opciones"}, "srv_pisos_especiales": SERV | {"pisos_opciones"},
    "srv_enchape_paredes": SERV | {"pisos_opciones"}, "srv_cielos_rasos": SERV | {"cielo_raso_materiales"},
    "srv_repello_estuco": SERV | {"repello_vs_estuco"}, "srv_panete_yeso": SERV | {"paniete_yeso"},
    "srv_drywall_superboard": SERV | {"sistemas_construccion", "cielo_raso_materiales"},
    "srv_obra_gris": CONS | {"obra_gris_vs_acabados"},
}


# Categoría del banco -> familias del borrador que la responden (solo filas R y N; nunca T ni C).
CONSTRUCCION = {"srv_terreno", "srv_cimentacion", "srv_estructura_muros", "srv_construccion_liviana",
                "srv_entrepisos", "srv_estructura_cubierta", "srv_redes_hidrosanitarias_obra",
                "srv_electricas_obra", "srv_contrapisos", "srv_muros_contencion", "srv_cerramiento",
                "srv_obra_gris"}
POR_CATEGORIA = {
    "remodelacion_pisos": {"srv_pisos_ceramica", "srv_pisos_especiales"},
    "remodelacion_pisos_especiales": {"srv_pisos_especiales"},
    "remodelacion_enchape": {"srv_pisos_ceramica", "srv_enchape_paredes"},
    "remodelacion_paredes": {"srv_repello_estuco", "srv_demolicion", "srv_panete_yeso"},
    "remodelacion_estuco": {"srv_repello_estuco", "srv_pintura_interior"},
    "remodelacion_pintura": {"srv_pintura_interior", "srv_pintura_exterior"},
    "remodelacion_cielos": {"srv_cielos_rasos"},
    "remodelacion_plomeria": {"srv_plomeria", "srv_aparatos_sanitarios", "srv_bano"},
    "remodelacion_cocinas_banos": {"srv_bano", "srv_cocina", "srv_aparatos_sanitarios", "srv_mesones"},
    "remodelacion_mesones": {"srv_mesones"},
    "remodelacion_drywall": {"srv_drywall_superboard"},
    "remodelacion_puertas_ventanas": {"srv_puertas", "srv_ventanas"},
    "remodelacion_fachadas": {"srv_fachadas", "srv_pintura_exterior", "srv_rampas"},  # el banco pone rampas aquí
    "no_cubiertos_canales": {"srv_canales_bajantes"},
    "no_cubiertos_goteras": {"srv_goteras_impermeabilizacion", "srv_cubierta_teja"},
    "no_cubiertos_humedad": {"srv_goteras_impermeabilizacion"},
    "no_cubiertos_impermeabilizacion": {"srv_goteras_impermeabilizacion"},
    "no_cubiertos_teja": {"srv_cubierta_teja"},
    "no_cubiertos_electrica": {"srv_electricas_remodelacion"},
    "no_cubiertos_rejas": {"srv_rejas_portones"},
    "no_cubiertos_garaje": {"srv_garajes", "srv_cubierta_teja", "srv_rejas_portones"},
    "no_cubiertos_terrazas": {"srv_terrazas", "srv_goteras_impermeabilizacion"},
    "no_cubiertos_enchape_paredes": {"srv_enchape_paredes"},
    "no_cubiertos_pintura_exterior": {"srv_pintura_exterior"},
    **{c: CONSTRUCCION for c in ("construccion_general", "construccion_estructura", "construccion_terreno",
                                  "construccion_obra_gris", "construccion_cimentacion", "construccion_entrepisos",
                                  "construccion_cubierta", "construccion_instalaciones",
                                  "construccion_complementarias")},
}


def equivalentes(ident: str, familia: str) -> set:
    if ident in EQUIV:
        return EQUIV[ident]
    return CONS if familia == "construccion" else SERV


def correr(con_borrador: bool) -> dict:
    original = conocimiento.RUTA
    borrador = json.loads(BORRADOR.read_text(encoding="utf-8"))["entradas"] if con_borrador else []
    try:
        if con_borrador:
            actuales = json.loads(original.read_text(encoding="utf-8"))
            cargadas = [{"id": b["id"], "tema": b["tema"], "palabras_clave": b["palabras_clave"],
                         "sinonimos": b["sinonimos"], "palabras_excluyentes": b["palabras_excluyentes"],
                         "respuesta_aprobada": b["respuesta_corta"], "estado": "aprobado",
                         "fuente": "simulación N17"} for b in borrador]
            temporal = SCRATCH / "conocimiento_simulado_N17.json"
            temporal.write_text(json.dumps({**actuales, "entradas": actuales["entradas"] + cargadas},
                                           ensure_ascii=False), encoding="utf-8")
            conocimiento.RUTA = temporal
        resultados = {}
        for fila in csv.DictReader(BANCO.open(encoding="utf-8-sig")):
            fila = dict(fila)
            if con_borrador:
                esperadas = set((fila["entradas_esperadas"] + " " + fila["entradas_aceptables"]).split())
                extra = [b["id"] for b in borrador if esperadas & equivalentes(b["id"], b["familia"])]
                if fila["grupo"] in ("R", "N"):
                    extra += sorted(POR_CATEGORIA.get(fila["categoria"], set()) - set(extra))
                fila["entradas_aceptables"] = " ".join(fila["entradas_aceptables"].split() + extra)
            rec = pc.recuperacion(fila["pregunta"])
            c = pc.clasificar(fila, rec)
            familia_ok = bool(con_borrador and c["clasificacion"] in ("FALLO", "PARCIAL") and rec["ids"]
                              and set(rec["ids"]) <= set(fila["entradas_esperadas"].split()
                                                         + fila["entradas_aceptables"].split())
                              and any(i.startswith("srv_") for i in rec["ids"]))
            resultados[fila["id"]] = {"id": fila["id"], "categoria": fila["categoria"], "grupo": fila["grupo"],
                                      "familia_correcta_sin_termino": "sí" if familia_ok else "",
                                      "pregunta": fila["pregunta"], "clasificacion": c["clasificacion"],
                                      "recuperadas": " ".join(rec["ids"]), "colision": c.get("colision_ids", ""),
                                      "causa": c.get("causa", "")}
        return resultados
    finally:
        conocimiento.RUTA = original
        if con_borrador:
            (SCRATCH / "conocimiento_simulado_N17.json").unlink(missing_ok=True)


def guardar(nombre: str, res: dict) -> None:
    ruta = Path(os.environ["SIM_SALIDA"] + nombre + ".csv")
    with ruta.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(next(iter(res.values())).keys()))
        w.writeheader()
        w.writerows(res.values())


base = correr(False)
sim = correr(True)
guardar("base", base)
guardar("borrador", sim)
print("familia correcta sin término:", sum(1 for r in sim.values() if r["familia_correcta_sin_termino"]))
for nombre, res in (("base", base), ("borrador", sim)):
    print(nombre, dict(Counter(r["clasificacion"] for r in res.values())))
print("cambios:")
for i, r in sim.items():
    if r["clasificacion"] != base[i]["clasificacion"]:
        print(f"  {i} {base[i]['clasificacion']} -> {r['clasificacion']} | {r['pregunta'][:60]} | rec: {r['recuperadas']}"
              f" | col: {r['colision']}")
