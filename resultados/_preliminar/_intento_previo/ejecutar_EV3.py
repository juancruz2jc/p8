# =============================================================================
# GUÍA DE MANTENIMIENTO — resultados/_preliminar/_intento_previo/ejecutar_EV3.py
# -----------------------------------------------------------------------------
# Script de EVALUACIÓN del trabajo de grado (no lo usa el sitio). Se corre a
# mano; si cambian textos del chatbot, sus resultados pueden variar.
# =============================================================================
"""
ejecutar_EV3.py
===============
Conduce las conversaciones de la prueba EV3 contra el chatbot de p8 por el
mismo flujo HTTP que usa el widget del sitio:

    POST /chatbot/api/sesion/nueva/   -> sesión nueva por consulta
    POST /chatbot/api/mensaje/        -> {message, display, session_id}

Vía árbol: se pulsan los botones (`options`) por su texto exacto y se envía el
`value` del botón, igual que static/js/chat.js. Vía texto: se escribe el
mensaje literal. Cada conversación se guarda completa, con marcas de tiempo,
en resultados/transcripciones/. Los intentos fallidos (timeout, error HTTP,
asistente no disponible) se guardan y se repiten en una sesión nueva.

Uso:  python resultados/ejecutar_EV3.py <bloque>   (A | C1 | C2 | C1-texto | B)
Requiere `python manage.py runserver` en BASE_URL y Ollama en ejecución.
"""
from __future__ import annotations

import csv
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

BASE_URL = "http://127.0.0.1:8000"
RAIZ = Path(__file__).resolve().parent
DIR_TRANS = RAIZ / "transcripciones"
REGISTRO_EJECUCION = RAIZ / "ejecucion_EV3.jsonl"
TIMEOUT_S = 900
MAX_INTENTOS = 3
MENSAJE_NO_DISPONIBLE = "el asistente no está disponible en este momento"
INICIO_ARBOL = "Quiero cotizar"  # mismo valor que el botón "Quiero cotizar" del widget


class FalloConsulta(Exception):
    """Fallo técnico de la consulta (se registra y se repite en sesión nueva)."""


class FalloProtocolo(Exception):
    """El botón esperado no apareció: detiene la ejecución para revisión."""


def ahora() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _post(ruta: str, cuerpo: dict | None) -> dict:
    datos = json.dumps(cuerpo or {}).encode("utf-8")
    req = urllib.request.Request(
        BASE_URL + ruta, data=datos, method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "EV3-registro"},
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise FalloConsulta(f"HTTP {exc.code} en {ruta}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise FalloConsulta(f"{type(exc).__name__} en {ruta}: {exc}") from exc


class Conversacion:
    """Una sesión de chat nueva con su transcripción."""

    def __init__(self, componente: str, caso: str, corrida: str, intento: int, via: str):
        self.meta = {"componente": componente, "caso": caso, "corrida": corrida,
                     "intento": intento, "via": via, "inicio": ahora()}
        self.turnos: list[dict] = []
        self.opciones: list | None = None
        self.session_id = _post("/chatbot/api/sesion/nueva/", None)["session_id"]
        self.meta["session_id"] = self.session_id

    def enviar(self, mensaje: str, display: str | None = None, tipo: str = "texto") -> dict:
        turno = {"tipo": tipo, "enviado": mensaje, "display": display or mensaje,
                 "t_envio": ahora()}
        t0 = time.perf_counter()
        try:
            r = _post("/chatbot/api/mensaje/", {
                "message": mensaje, "display": display or mensaje, "session_id": self.session_id,
            })
        except FalloConsulta as exc:
            turno.update({"t_respuesta": ahora(), "error": str(exc)})
            self.turnos.append(turno)
            raise
        turno.update({
            "t_respuesta": ahora(), "segundos": round(time.perf_counter() - t0, 2),
            "reply": r.get("reply"), "mode": r.get("mode"),
            "options": r.get("options"), "selector": r.get("selector"),
        })
        self.turnos.append(turno)
        self.opciones = r.get("options")
        if MENSAJE_NO_DISPONIBLE in (r.get("reply") or ""):
            raise FalloConsulta("El chatbot devolvió el mensaje de asistente no disponible")
        return turno

    def pulsar(self, etiqueta: str) -> dict:
        for op in self.opciones or []:
            if op["label"] == etiqueta:
                return self.enviar(op["value"], op["label"], tipo="boton")
        raise FalloProtocolo(f"No apareció el botón {etiqueta!r}; opciones: "
                             f"{[o['label'] for o in self.opciones or []]}")

    def hay_boton(self, etiqueta: str) -> bool:
        return any(op["label"] == etiqueta for op in self.opciones or [])

    def guardar(self, estado: str, nota: str = "") -> Path:
        self.meta.update({"fin": ahora(), "estado": estado, "nota": nota})
        DIR_TRANS.mkdir(parents=True, exist_ok=True)
        nombre = f"{self.meta['componente']}_{self.meta['caso']}_{self.meta['corrida'] or 'unica'}"
        if estado != "ok" or self.meta["intento"] > 1:
            nombre += f"_intento{self.meta['intento']}" + ("_fallido" if estado != "ok" else "")
        ruta = DIR_TRANS / f"{nombre}.json"
        ruta.write_text(json.dumps({"meta": self.meta, "turnos": self.turnos},
                                   ensure_ascii=False, indent=2), encoding="utf-8")
        with REGISTRO_EJECUCION.open("a", encoding="utf-8") as f:
            f.write(json.dumps({**self.meta, "archivo": ruta.name}, ensure_ascii=False) + "\n")
        return ruta


def con_reintentos(funcion, componente: str, caso: str, corrida: str, via: str, *args):
    for intento in range(1, MAX_INTENTOS + 1):
        conv = None
        try:
            conv = Conversacion(componente, caso, corrida, intento, via)
            funcion(conv, *args)
            ruta = conv.guardar("ok")
            print(f"[ok] {ruta.name}", flush=True)
            return
        except FalloConsulta as exc:
            if conv is None:  # falló la creación de la sesión
                conv = Conversacion.__new__(Conversacion)
                conv.meta = {"componente": componente, "caso": caso, "corrida": corrida,
                             "intento": intento, "via": via, "inicio": ahora(), "session_id": None}
                conv.turnos = []
            ruta = conv.guardar("fallido", str(exc))
            print(f"[fallido] {ruta.name}: {exc}", flush=True)
    print(f"[agotado] {componente} {caso} {corrida}", flush=True)


# ---------------------------------------------------------------------------
# Vía árbol
# ---------------------------------------------------------------------------
def leer_mapeo() -> dict:
    with (RAIZ / "mapeo_EV3.csv").open(encoding="utf-8") as f:
        return {(r["ficha"], r["concepto"]): r for r in csv.DictReader(f)}


def ruta_botones(opcion_elegida: str) -> list[str]:
    return [p.strip() for p in opcion_elegida.split(" > ")]


def plan_cot_h01(area_cubierta: str) -> list[dict]:
    """Servicios de COT-H-01 en el orden de la ficha, según mapeo_EV3.csv y las
    reglas de cantidad de la enmienda (a-f)."""
    m = leer_mapeo()

    def item(concepto: str, cantidad: str | None, repeticion: int = 1, nota: str = "") -> dict:
        return {"concepto": concepto, "botones": ruta_botones(m[("COT-H-01", concepto)]["opcion_elegida"]),
                "cantidad": cantidad, "repeticion": repeticion, "nota": nota}

    return [
        item("Cubierta: estructura de soporte de perfiles", area_cubierta),
        item("Nivelación de pisos con losa", "37,95"),
        item("Mortero de nivelación", "194,42"),
        item("Enchape cerámico de piso", "232,37"),
        item("Red de agua potable", "52"),
        item("Red sanitaria", "31"),
        item("Demolición y reconstrucción de cocina", None),
        item("Revoque", "10"),
        item("Muro en ladrillo", "26"),
        item("Instalación eléctrica: canalización y cableado", None),
        item("Instalación eléctrica: tableros", None, 1),
        item("Instalación eléctrica: tableros", None, 2),
        item("Portón metálico", None),
        item("Estuco de muros", "15"),
        item("Pintura vinílica", "410"),
    ]


PLAN_COT_H04 = [{
    "concepto": "Demolición de muro de 3 × 3 m",
    "botones": ["Pisos, paredes y pintura", "Paredes — repello y estuco",
                "Demolición y repello (preparación de la pared)", "Demolición de paredes"],
    "cantidad": "9", "repeticion": 1, "nota": "",
}]


def conversar_arbol(conv: Conversacion, plan: list[dict], modalidad: str) -> None:
    conv.enviar(INICIO_ARBOL)
    conv.meta["servicios"] = []
    for i, srv in enumerate(plan):
        for etiqueta in srv["botones"]:
            conv.pulsar(etiqueta)
        if conv.opciones and any(str(o["value"]).startswith("__area__") for o in conv.opciones):
            if srv["cantidad"] is None:
                raise FalloProtocolo(f"El árbol pidió área para {srv['concepto']} y la ficha no la trae")
            conv.enviar(srv["cantidad"], tipo="texto_area")
        elif srv["cantidad"] is not None:
            srv = {**srv, "area_no_pedida": True}
        if conv.hay_boton("Solo mano de obra"):
            conv.pulsar(modalidad)
        precio = conv.turnos[-1]
        conv.meta["servicios"].append({**srv, "indice_turno": len(conv.turnos) - 1,
                                       "t": precio["t_respuesta"]})
        conv.pulsar("Seguimos")
        conv.pulsar("Ir a la cotización" if i == len(plan) - 1 else "Agregar otro servicio")
    conv.meta["indice_turno_resumen"] = len(conv.turnos) - 1  # se detiene antes de autorizar datos


# ---------------------------------------------------------------------------
# Vía texto
# ---------------------------------------------------------------------------
def conversar_texto(conv: Conversacion, mensajes: list[str]) -> None:
    for msg in mensajes:
        conv.enviar(msg)


FICHA_COT_H05 = [
    "Tipo de proyecto: Remodelación",
    "Descripción: Obra de antejardín de 12 m × 6 m (72 m²)",
    "Área (m²): 72",
    "Ubicación: Popayán, zona urbana",
    "Plazo: No informado",
    "Observaciones: Trabajo de mano de obra más materiales",
]

SERVICIOS_B = {
    "B01": "Enchape faltante",
    "B02": "Enchape de lineales y guardaescoba",
    "B03": "Cambio de carteras de enchape",
    "B04": "Lineales: estuco",
    "B05": "Lineales: relleno",
    "B06": "Lineales: pintura",
    "B07": "Empaste y pintura de muros",
    "B08": "Pintura y masilla de cielos",
    "B09": "Panel de cielos faltantes",
    "B10": "Instalación de aparatos de baño (un baño)",
    "B11": "Antejardín (obra de 12 m × 6 m)",
}


def plantilla_b(nombre: str) -> str:
    return f"¿Cuál es el precio de {nombre}?"


def main(bloque: str) -> None:
    if bloque == "A":
        con_reintentos(conversar_arbol, "A", "COT-H-01", "", "arbol", plan_cot_h01("266,53"), "Solo mano de obra")
        con_reintentos(conversar_arbol, "A", "COT-H-04", "", "arbol", PLAN_COT_H04, "Mano de obra + materiales")
        con_reintentos(conversar_texto, "A-texto", "COT-H-05", "", "texto", FICHA_COT_H05)
    elif bloque == "C1":
        for n in ("1", "2", "3"):
            con_reintentos(conversar_arbol, "C1", "COT-H-01", n, "arbol", plan_cot_h01("266,53"), "Solo mano de obra")
    elif bloque == "C2":
        for n, area in (("1", "213,22"), ("2", "266,53"), ("3", "319,84")):
            con_reintentos(conversar_arbol, "C2", "COT-H-01", n, "arbol", plan_cot_h01(area), "Solo mano de obra")
    elif bloque == "C1-texto":
        for n in ("1", "2", "3"):
            con_reintentos(conversar_texto, "C1-texto", "B07", n, "texto", [plantilla_b(SERVICIOS_B["B07"])])
    elif bloque == "B":
        for codigo, nombre in SERVICIOS_B.items():
            con_reintentos(conversar_texto, "B", codigo, "", "texto", [plantilla_b(nombre)])
    else:
        raise SystemExit(f"Bloque desconocido: {bloque}")


if __name__ == "__main__":
    main(sys.argv[1])
