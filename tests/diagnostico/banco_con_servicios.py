"""GUÍA DE MANTENIMIENTO — tests/diagnostico/banco_con_servicios.py
N25: arma tests/diagnostico/banco_preguntas_v2_srv.csv, el banco v2 con las entradas de
servicios (srv_*) como esperadas, para medir la carga del borrador con probar_conocimiento:
  python tests/diagnostico/banco_con_servicios.py
  python manage.py probar_conocimiento --modo recuperacion --banco tests/diagnostico/banco_preguntas_v2_srv.csv
Reglas (las mismas equivalencias de la simulación N17, tests/diagnostico/simular_borrador_servicios.py):
- Filas R y N de una categoría con servicios (POR_CATEGORIA): sus srv_* pasan a
  «entradas_esperadas» si la fila no esperaba nada; si ya esperaba alguna entrada, a
  «entradas_aceptables» (siguen valiendo las esperadas de antes).
- Cualquier fila (también T y C) que espera o acepta una entrada general equivalente
  (EQUIV: p. ej. «servicios_ofrecidos») acepta además los srv_* de esa familia.
- Las filas T (trampas) y C (conversacionales) nunca reciben srv_* como esperados.
- POR_FILA: filas cuya expectativa cambió por una respuesta posterior del dueño (con la fuente).
No toca el banco original."""
import csv
from pathlib import Path

BASE = Path(__file__).resolve().parent
ORIGEN = BASE / "banco_preguntas_v2.csv"
DESTINO = BASE / "banco_preguntas_v2_srv.csv"

SERV = {"servicios_ofrecidos"}
CONS = {"fases_construccion", "sistemas_construccion", "servicios_ofrecidos"}
CONSTRUCCION = {"srv_terreno", "srv_cimentacion", "srv_estructura_muros", "srv_construccion_liviana",
                "srv_entrepisos", "srv_estructura_cubierta", "srv_redes_hidrosanitarias_obra",
                "srv_electricas_obra", "srv_contrapisos", "srv_muros_contencion", "srv_cerramiento",
                "srv_obra_gris"}
REMODELACION = {"srv_pisos_ceramica", "srv_enchape_paredes", "srv_demolicion", "srv_repello_estuco",
                "srv_panete_yeso", "srv_pintura_interior", "srv_pintura_exterior", "srv_cielos_rasos",
                "srv_plomeria", "srv_aparatos_sanitarios", "srv_pisos_especiales", "srv_drywall_superboard",
                "srv_bano", "srv_cocina", "srv_mesones", "srv_puertas", "srv_ventanas", "srv_closets",
                "srv_fachadas", "srv_rampas", "srv_canales_bajantes", "srv_goteras_impermeabilizacion",
                "srv_cubierta_teja", "srv_electricas_remodelacion", "srv_rejas_portones", "srv_garajes",
                "srv_terrazas"}
EQUIV = {
    "srv_pisos_ceramica": SERV | {"pisos_opciones"}, "srv_pisos_especiales": SERV | {"pisos_opciones"},
    "srv_enchape_paredes": SERV | {"pisos_opciones"}, "srv_cielos_rasos": SERV | {"cielo_raso_materiales"},
    "srv_repello_estuco": SERV | {"repello_vs_estuco"}, "srv_panete_yeso": SERV | {"paniete_yeso"},
    "srv_drywall_superboard": SERV | {"sistemas_construccion", "cielo_raso_materiales"},
    "srv_obra_gris": CONS | {"obra_gris_vs_acabados"},
}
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
    "remodelacion_fachadas": {"srv_fachadas", "srv_pintura_exterior", "srv_rampas"},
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

# Filas con una respuesta del dueño posterior al banco: srv_* aceptables (fuente al lado).
POR_FILA = {
    # Sexta ronda (6-dic-2026), n.º 1: el retiro de escombros va incluido en demolición,
    # cambio de piso y limpieza de terreno (antes «no hay política general»).
    "N063": {"srv_demolicion", "srv_pisos_ceramica", "srv_terreno"},
}


def equivalentes(ident: str) -> set:
    return EQUIV.get(ident) or (CONS if ident in CONSTRUCCION else SERV)


def convertir(fila: dict) -> dict:
    fila = dict(fila)
    esperadas = fila["entradas_esperadas"].split()
    aceptables = fila["entradas_aceptables"].split()
    nuevas_esp, nuevas_ace = [], []
    if fila["grupo"] in ("R", "N"):
        propias = sorted(POR_CATEGORIA.get(fila["categoria"], set()))
        (nuevas_ace if esperadas else nuevas_esp).extend(propias)
    nuevas_ace.extend(sorted(POR_FILA.get(fila["id"], set()) - set(nuevas_esp)))
    todas = set(esperadas) | set(aceptables)
    for ident in sorted(REMODELACION | CONSTRUCCION):
        if todas & equivalentes(ident) and ident not in nuevas_esp + nuevas_ace:
            nuevas_ace.append(ident)
    fila["entradas_esperadas"] = " ".join(esperadas + nuevas_esp)
    fila["entradas_aceptables"] = " ".join(aceptables + nuevas_ace)
    return fila


def main() -> None:
    with ORIGEN.open(encoding="utf-8-sig", newline="") as fh:
        lector = csv.DictReader(fh)
        columnas = lector.fieldnames
        filas = [convertir(f) for f in lector]
    with DESTINO.open("w", encoding="utf-8-sig", newline="") as fh:
        escritor = csv.DictWriter(fh, fieldnames=columnas)
        escritor.writeheader()
        escritor.writerows(filas)
    print(f"{len(filas)} filas -> {DESTINO}")


if __name__ == "__main__":
    main()
