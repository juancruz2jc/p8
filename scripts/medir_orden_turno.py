# =============================================================================
# GUÍA DE MANTENIMIENTO — scripts/medir_orden_turno.py
# -----------------------------------------------------------------------------
# Mide el efecto del orden de decisión por turno (docs/orden_decision_turno.md)
# en la latencia: pasa cada frase de tests/frases_independientes_N1.csv por el
# motor real (router.handle_message), en tres puntos de la conversación (al
# inicio, después de "hola" y en el paso del correo), con el asesor simulado.
# Cuenta cuántos turnos habrían llamado al modelo (cada llamada al modelo
# local tarda de 10 a 15 s) y el tiempo de las reglas en milisegundos.
# No guarda nada en la base de datos (sesiones en memoria).
# Uso (desde Web_p8, con las variables de desarrollo):
#   python scripts/medir_orden_turno.py --salida <nombre>
#   -> scripts/resultados/<nombre>.txt
# =============================================================================
import argparse
import csv
import json
import os
import statistics
import sys
import time
from pathlib import Path
from unittest.mock import patch

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")
os.environ.setdefault("LLM_PROVEEDOR", "local")

import django  # noqa: E402

django.setup()

from apps.chatbot.engine import router  # noqa: E402

FRASES = RAIZ / "tests" / "frases_independientes_N1.csv"
HASTA_CORREO = ["quiero cotizar", "pisos_paredes_pintura", "1", "2", "20", "solo la mano de obra", "__seguimos__",
                "__ir_cotizacion__", "__acepto_datos__", "__sin_mapa__", "Popayán", "urbana",
                "Carrera 9 # 4-35, barrio Valencia", "no", "2 meses", "no", "Ana Torres", "3109876543"]
PUNTOS = {"inicio": [], "tras_saludo": ["hola"], "paso_correo": HASTA_CORREO}


class _Sesion:
    def __init__(self):
        self.mode = "intake"
        self.intake_state = {}
        self.puntaje = None
        self.nivel = ""


def _turno(sesion, mensaje):
    sesion.intake_state = json.loads(json.dumps(sesion.intake_state))
    return router.handle_message(sesion, mensaje)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--salida", required=True)
    args = parser.parse_args()
    with FRASES.open(encoding="utf-8") as archivo:
        frases = [f["frase"] for f in csv.DictReader(archivo)]
    lineas = []
    total_modelo, tiempos = 0, []
    with patch.object(router.adapter, "get_response", return_value="Respuesta simulada.") as ia:
        for punto, previos in PUNTOS.items():
            modelo_punto, tiempos_punto = 0, []
            for frase in frases:
                sesion = _Sesion()
                for previo in previos:
                    _turno(sesion, previo)
                antes = ia.call_count
                inicio = time.perf_counter()
                _turno(sesion, frase)
                ms = (time.perf_counter() - inicio) * 1000
                llamo = ia.call_count > antes
                modelo_punto += int(llamo)
                tiempos_punto.append(ms)
            total_modelo += modelo_punto
            tiempos += tiempos_punto
            lineas.append(f"{punto:12s} frases={len(frases)}  con_modelo={modelo_punto}  "
                          f"reglas_ms_mediana={statistics.median(tiempos_punto):.1f}  "
                          f"reglas_ms_max={max(tiempos_punto):.1f}")
    lineas.append("")
    lineas.append(f"Turnos: {len(tiempos)}  con modelo: {total_modelo}  "
                  f"(a 10-15 s cada uno con el modelo local: {total_modelo * 10}-{total_modelo * 15} s)")
    lineas.append(f"Mediana de las reglas: {statistics.median(tiempos):.1f} ms")
    salida = RAIZ / "scripts" / "resultados" / f"{args.salida}.txt"
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print("\n".join(lineas))


if __name__ == "__main__":
    main()
