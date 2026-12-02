# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — resultados/_preliminar/ejecutar_EV3.py
# -----------------------------------------------------------------------------
# Script de EVALUACIÓN del trabajo de grado (no lo usa el sitio). Se corre a
# mano; si cambian textos del chatbot, sus resultados pueden variar.
# =============================================================================
"""
ejecutar_EV3.py
===============
Ejecuta las consultas de EV3 contra el chatbot de p8 por el mismo endpoint que
usa el widget del sitio (POST /chatbot/api/sesion/nueva/ y POST
/chatbot/api/mensaje/), mediante el cliente de pruebas de Django, sobre una
COPIA de la base de datos (resultados/db_prueba_EV3.sqlite3).

No modifica el código del chatbot. Solo observa, sin alterar su valor de
retorno, la función de post-proceso `acortar_respuesta` del asesor, para dejar
constancia de si la respuesta del modelo fue recortada.

Uso (un bloque a la vez):
    python resultados/ejecutar_EV3.py A
    python resultados/ejecutar_EV3.py A-texto
    python resultados/ejecutar_EV3.py C1
    python resultados/ejecutar_EV3.py C2
    python resultados/ejecutar_EV3.py C1-texto
    python resultados/ejecutar_EV3.py B
"""

import csv
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

RES = Path(__file__).resolve().parent
WEB = RES.parent
DB_PRUEBA = RES / "db_prueba_EV3.sqlite3"
CSV_PATH = RES / "registro_chatbot.csv"
TRANS = RES / "transcripciones"
TZ = ZoneInfo("America/Bogota")

if not DB_PRUEBA.exists():
    sys.exit(f"Falta la copia de la base: {DB_PRUEBA}")

os.environ["DJANGO_SQLITE_PATH"] = str(DB_PRUEBA)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")
sys.path.insert(0, str(WEB))
os.chdir(WEB)

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.test import Client  # noqa: E402

from apps.chatbot.engine import adapter  # noqa: E402

assert Path(settings.DATABASES["default"]["NAME"]) == DB_PRUEBA, "La prueba no apunta a la copia"

CAMPOS_CSV = ["componente", "caso", "servicio", "corrida", "fecha_hora", "area_m2_ingresada",
              "minimo", "maximo", "unidad", "respuesta_literal", "observacion"]

# ---------------------------------------------------------------------------
# Observador pasivo del recorte del asesor (no cambia el valor devuelto)
# ---------------------------------------------------------------------------
_RECORTES: list = []
_acortar_original = adapter.acortar_respuesta


def _acortar_observado(texto, detallada=False):
    salida = _acortar_original(texto, detallada=detallada)
    _RECORTES.append({"crudo": texto, "final": salida})
    return salida


adapter.acortar_respuesta = _acortar_observado

# Registros del pipeline (por ejemplo, "Precio no verificado descartado"): se
# capturan por turno para la transcripción. Solo lectura.
import logging  # noqa: E402

_LOGS: list = []


class _Captura(logging.Handler):
    def emit(self, record):
        _LOGS.append(f"{record.levelname} {record.name}: {record.getMessage()}")


logging.getLogger().addHandler(_Captura(level=logging.INFO))
logging.getLogger().setLevel(logging.INFO)


def ahora() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# Conversación
# ---------------------------------------------------------------------------
class Conversacion:
    def __init__(self):
        self.c = Client(HTTP_HOST="127.0.0.1", HTTP_USER_AGENT="EV3-registro")
        self.turnos: list = []
        r = self.c.post("/chatbot/api/sesion/nueva/")
        self.session_id = r.json()["session_id"]
        self.inicio = ahora()
        self.ultimo: dict = {}

    def enviar(self, message: str, display: str | None = None, nota: str = "") -> dict:
        _RECORTES.clear()
        _LOGS.clear()
        t0 = ahora()
        inicio = time.perf_counter()
        r = self.c.post("/chatbot/api/mensaje/", data=json.dumps(
            {"message": message, "display": display if display is not None else message,
             "session_id": self.session_id}), content_type="application/json")
        dur = round(time.perf_counter() - inicio, 2)
        datos = r.json() if r.status_code == 200 else {"error": r.content.decode("utf-8", "replace")}
        turno = {
            "t_envio": t0, "t_respuesta": ahora(), "duracion_s": dur, "http": r.status_code,
            "message": message, "display": display if display is not None else message, "nota": nota,
            "reply": datos.get("reply"), "mode": datos.get("mode"), "options": datos.get("options"),
            "selector": datos.get("selector"),
            "recorte_asesor": [dict(x) for x in _RECORTES],
            "logs_pipeline": [x for x in _LOGS if "Precio" in x or "precio" in x or "ERROR" in x],
        }
        self.turnos.append(turno)
        self.ultimo = turno
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}: {turno['reply']}")
        return turno

    def clic(self, label: str, nota: str = "") -> dict:
        """Toca el botón cuyo label es exactamente `label` (value + display)."""
        for op in self.ultimo.get("options") or []:
            if op["label"] == label:
                return self.enviar(op["value"], op["label"], nota)
        disponibles = [o["label"] for o in self.ultimo.get("options") or []]
        raise RuntimeError(f"No hay botón {label!r}. Disponibles: {disponibles}")

    def guardar(self, nombre: str, meta: dict) -> str:
        TRANS.mkdir(exist_ok=True)
        ruta = TRANS / f"{nombre}.json"
        ruta.write_text(json.dumps({"meta": meta, "session_id": self.session_id, "inicio": self.inicio,
                                    "fin": ahora(), "turnos": self.turnos},
                                   ensure_ascii=False, indent=2), encoding="utf-8")
        return f"transcripciones/{ruta.name}"


def escribir_fila(fila: dict) -> None:
    nuevo = not CSV_PATH.exists()
    with CSV_PATH.open("a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS_CSV, quoting=csv.QUOTE_MINIMAL)
        if nuevo:
            w.writeheader()
        w.writerow({k: fila.get(k, "") for k in CAMPOS_CSV})


# ---------------------------------------------------------------------------
# Extracción literal de precios
# ---------------------------------------------------------------------------
_MONTO = r"\$\s?\d[\d.,]*(?:\s*(?:millones|millón|mil))?"
RANGO_RE = re.compile(rf"({_MONTO})\s*(?:–|—|-|a|y|hasta)\s*({_MONTO})", re.IGNORECASE)
PRECIO_RE = re.compile(_MONTO, re.IGNORECASE)
UNIDAD_RE = re.compile(r"^\s*(?:COP\s*)?(?:(por|/|el|cada)\s*([^\n.,;:)]{1,40}))", re.IGNORECASE)


def tiene_precio(texto: str | None) -> bool:
    return bool(texto and PRECIO_RE.search(texto))


def extraer_rango(texto: str) -> tuple[str, str, str, str]:
    """(minimo, maximo, unidad, nota) tal como aparecen en el texto."""
    m = RANGO_RE.search(texto)
    if m:
        resto = texto[m.end():]
        u = UNIDAD_RE.match(resto)
        unidad = (u.group(0).strip() if u else "")
        return m.group(1).strip(), m.group(2).strip(), unidad, ""
    p = PRECIO_RE.search(texto)
    if p:
        return "", "", "", f"Valor único, sin rango: {p.group(0).strip()}"
    return "", "", "", ""


# ---------------------------------------------------------------------------
# Ruta árbol
# ---------------------------------------------------------------------------
def leer_mapeo() -> list:
    with (RES / "mapeo_EV3.csv").open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def servicios_cot_h01(cantidad_cubierta: str = "266,53 m²") -> list:
    """Lista de servicios a consultar para COT-H-01, en el orden del mapeo,
    con las reglas de cantidad de la enmienda (3a-3f)."""
    salida = []
    for r in leer_mapeo():
        if r["ficha"] != "COT-H-01":
            continue
        op = r["opcion_elegida"]
        if op.startswith("No se consulta") or op.startswith("Sin equivalente"):
            continue
        ruta = [p.strip() for p in op.split(">")]
        concepto, cant = r["concepto"], r["cantidad"]
        obs = ""
        if concepto.startswith("Cubierta"):
            cant = cantidad_cubierta
        if concepto == "Instalación eléctrica: tableros":
            for i in (1, 2):
                salida.append({"concepto": f"{concepto} ({i} de 2)", "ruta": ruta, "cantidad": None,
                               "obs": "Cobro por paquete: se agrega dos veces, una por tablero (regla 3b)."})
            continue
        if concepto == "Instalación eléctrica: canalización y cableado":
            cant, obs = None, ("Cantidad original 52 m + 52 m; el paquete se agrega una vez y no escala "
                               "con los metros (regla 3c).")
        elif concepto == "Portón metálico":
            cant, obs = None, ("Cantidad original 10,5 m²; el servicio se cobra por unidad y se agrega "
                               "una vez, sin ingresar el área (reglas 3b y 3f).")
        elif concepto == "Demolición y reconstrucción de cocina":
            cant, obs = None, "Cantidad original 1 cocina; cobro por paquete, se agrega una vez."
        salida.append({"concepto": concepto, "ruta": ruta, "cantidad": cant, "obs": obs})
    return salida


MODALIDAD_LABEL = {"solo_mano_obra": "Solo mano de obra", "con_materiales": "Mano de obra + materiales"}


def servicios_cot_h04() -> list:
    """Servicios de COT-H-04 con botón asignado en el mapeo (fila agregada en la
    corrección posterior a la ejecución principal)."""
    return [{"concepto": r["concepto"], "ruta": [p.strip() for p in r["opcion_elegida"].split(">")],
             "cantidad": r["cantidad"], "obs": ""}
            for r in leer_mapeo()
            if r["ficha"] == "COT-H-04" and not r["opcion_elegida"].startswith(("Sin equivalente", "No se consulta"))]


def correr_arbol(componente: str, caso: str, corrida: str, servicios: list, modalidad: str,
                 nombre_trans: str, area_total: str | None = None, nota_area_total: str | None = None) -> None:
    conv = Conversacion()
    filas = []
    conv.enviar("Quiero cotizar", nota="Entrada al árbol de servicios")
    for i, s in enumerate(servicios):
        for paso in s["ruta"]:
            conv.clic(paso, nota=s["concepto"])
        formato = ""
        opciones = [o["value"] for o in conv.ultimo.get("options") or []]
        if any(v.startswith("__area__") for v in opciones):
            if s["cantidad"] is None:
                raise RuntimeError(f"El árbol pide cantidad para {s['concepto']} y la regla no la da")
            conv.enviar(s["cantidad"], nota=s["concepto"])
            formato = s["cantidad"]
        valores = [o["value"] for o in conv.ultimo.get("options") or []]
        modalidad_usada = ""
        if "solo_mano_obra" in valores and "con_materiales" in valores:
            conv.clic(MODALIDAD_LABEL[modalidad], nota=s["concepto"])
            modalidad_usada = MODALIDAD_LABEL[modalidad]
        resp = conv.ultimo
        texto = resp["reply"] or ""
        mn, mx, unidad, nota_val = extraer_rango(texto)
        m_total = re.search(r"Con [\d.,]+ (?:m²|ml) aproximados", texto)
        if m_total:
            unidad = m_total.group(0) + " (total estimado)"
        obs = [f"Servicio del árbol: {' > '.join(s['ruta'])}."]
        if formato:
            obs.append(f"Cantidad ingresada con el formato «{formato}».")
        else:
            obs.append("El árbol no pidió cantidad.")
        obs.append(f"Modalidad: {modalidad_usada}." if modalidad_usada
                   else "El árbol no ofreció elegir modalidad (un solo nivel de precio).")
        if s["obs"]:
            obs.append(s["obs"])
        if nota_val:
            obs.append(nota_val + ".")
        if not mn and unidad == "":
            m_unidad = re.search(r"\$[\d.]+ (por [^\n]+)", texto)
            if m_unidad:
                unidad = m_unidad.group(1).strip()
        filas.append({"componente": componente, "caso": caso, "servicio": f"{s['concepto']} → {s['ruta'][-1]}",
                      "corrida": corrida, "fecha_hora": resp["t_respuesta"], "area_m2_ingresada": formato,
                      "minimo": mn, "maximo": mx, "unidad": unidad, "respuesta_literal": texto,
                      "obs": obs})
        conv.clic("Seguimos", nota=s["concepto"])
        if i < len(servicios) - 1:
            conv.clic("Agregar otro servicio")
        else:
            conv.clic("Ir a la cotización", nota="Total estimado; la prueba se detiene aquí")
    texto = conv.ultimo["reply"] or ""
    m = re.search(r"Total estimado: ([^\n]+)", texto)
    mn = mx = ""
    nota_total = ""
    if m:
        mn, mx, _, nota_total = extraer_rango(m.group(1))
    filas.append({"componente": componente, "caso": caso, "servicio": "Total estimado (Ir a la cotización)",
                  "corrida": corrida, "fecha_hora": conv.ultimo["t_respuesta"],
                  "area_m2_ingresada": area_total if area_total is not None else next(
                      (s["cantidad"] for s in servicios if s["concepto"].startswith("Cubierta")), ""),
                  "minimo": mn, "maximo": mx, "unidad": "total estimado de la solicitud",
                  "respuesta_literal": texto,
                  "obs": [f"Se detiene en el paso de autorización de datos, sin aceptarla ni entrar a la Fase 3. "
                          f"{len(servicios)} servicios en la solicitud. "
                          + (nota_area_total or "area_m2_ingresada = cantidad ingresada en Estructura de cubierta.")
                          + (f" {nota_total}." if nota_total else "")]})
    ref = conv.guardar(nombre_trans, {"componente": componente, "caso": caso, "corrida": corrida,
                                      "ruta": "árbol", "modalidad": MODALIDAD_LABEL[modalidad]})
    for f in filas:
        f["observacion"] = " ".join(f.pop("obs")) + f" Transcripción: {ref}."
        escribir_fila(f)
    print(f"{nombre_trans}: {len(filas)} filas; total {mn} – {mx}")


# ---------------------------------------------------------------------------
# Ruta texto
# ---------------------------------------------------------------------------
def ruta_de(turno: dict) -> str:
    if turno.get("recorte_asesor"):
        return "asesor RAG"
    if turno.get("mode") == "intake" and turno.get("options") == [{"label": "Quiero cotizar", "value": "Quiero cotizar"}]:
        return "FAQ fija (motor de reglas)"
    return f"motor de reglas (mode={turno.get('mode')})"


def nota_recorte(turno: dict) -> str:
    notas = []
    for rec in turno.get("recorte_asesor") or []:
        crudo, final = (rec["crudo"] or "").strip(), (rec["final"] or "").strip()
        if crudo != final:
            notas.append(f"El post-proceso del asesor recortó la respuesta del modelo "
                         f"({len(crudo.split())} → {len(final.split())} palabras)")
        if crudo and not re.search(r"[.!?:)»\"*_]$", crudo):
            notas.append("La salida del modelo termina sin cierre de oración (posible corte por num_predict=320)")
    return ". ".join(notas)


def correr_texto(componente: str, caso: str, servicio: str, corrida: str, mensajes: list,
                 area: str, nombre_base: str, max_intentos: int = 3) -> None:
    for intento in range(1, max_intentos + 1):
        nombre = nombre_base if intento == 1 else f"{nombre_base}_intento{intento}"
        conv = Conversacion()
        fallo = ""
        try:
            for msg in mensajes:
                t = conv.enviar(msg)
                if t["reply"] == adapter.MENSAJE_NO_DISPONIBLE:
                    fallo = "El asesor respondió el mensaje de no disponibilidad (fallo de Ollama o del pipeline)"
                    break
        except Exception as exc:  # noqa: BLE001
            fallo = f"Error en la petición: {exc}"
        ref = conv.guardar(nombre, {"componente": componente, "caso": caso, "corrida": corrida,
                                    "ruta": "texto", "intento": intento})
        if fallo:
            escribir_fila({"componente": componente, "caso": caso, "servicio": servicio, "corrida": corrida,
                           "fecha_hora": conv.ultimo.get("t_respuesta", ahora()), "area_m2_ingresada": area,
                           "respuesta_literal": conv.ultimo.get("reply") or "",
                           "observacion": f"Intento fallido {intento}: {fallo}. Se repite en una sesión nueva. "
                                          f"Transcripción: {ref}."})
            print(f"{nombre}: FALLO {fallo}")
            continue
        con_precio = next((t for t in conv.turnos if tiene_precio(t["reply"])), None)
        obs = []
        if con_precio:
            texto = con_precio["reply"]
            mn, mx, unidad, nota_val = extraer_rango(texto)
            idx = conv.turnos.index(con_precio) + 1
            obs.append(f"Primera respuesta con precio: turno {idx} de {len(conv.turnos)} "
                       f"(mensaje «{con_precio['message']}»). Responde: {ruta_de(con_precio)}.")
            if nota_val:
                obs.append(nota_val + ".")
            t_reg = con_precio
        else:
            mn = mx = unidad = ""
            t_reg = conv.turnos[-1]
            texto = t_reg["reply"] or ""
            obs.append(f"Ninguna respuesta contiene un precio. Se registra la última respuesta. "
                       f"Responde: {ruta_de(t_reg)}.")
        rutas = [f"{i + 1}: {ruta_de(t)}" for i, t in enumerate(conv.turnos)]
        if len(conv.turnos) > 1:
            obs.append("Ruta por turno: " + "; ".join(rutas) + ".")
        if t_reg.get("options"):
            obs.append("La respuesta trae botones (no se tocaron): "
                       + ", ".join(o["label"] for o in t_reg["options"]) + ".")
        rec = nota_recorte(t_reg)
        if rec:
            obs.append(rec + ".")
        for i, t in enumerate(conv.turnos):
            for linea in t.get("logs_pipeline") or []:
                if "descartado" in linea:
                    m = re.search(r"cifra='?([^'\s]+)", linea)
                    obs.append(f"Registro del pipeline, turno {i + 1}: el asesor descartó una cifra no "
                               f"verificada ({m.group(1) if m else '?'}).")
        if intento > 1:
            obs.append(f"Intento válido número {intento}.")
        escribir_fila({"componente": componente, "caso": caso, "servicio": servicio, "corrida": corrida,
                       "fecha_hora": t_reg["t_respuesta"], "area_m2_ingresada": area, "minimo": mn,
                       "maximo": mx, "unidad": unidad, "respuesta_literal": texto,
                       "observacion": " ".join(obs) + f" Transcripción: {ref}."})
        print(f"{nombre}: {mn} – {mx} {unidad} [{ruta_de(t_reg)}] {t_reg['duracion_s']} s")
        return
    print(f"{nombre_base}: sin intento válido tras {max_intentos}")


SERVICIOS_B = [
    ("B01", "Enchape faltante"),
    ("B02", "Enchape de lineales y guardaescoba"),
    ("B03", "Cambio de carteras de enchape"),
    ("B04", "Lineales: estuco"),
    ("B05", "Lineales: relleno"),
    ("B06", "Lineales: pintura"),
    ("B07", "Empaste y pintura de muros"),
    ("B08", "Pintura y masilla de cielos"),
    ("B09", "Panel de cielos faltantes"),
    ("B10", "Instalación de aparatos de baño (un baño)"),
    ("B11", "Antejardín (obra de 12 m × 6 m)"),
]

FICHA_H05 = [
    "Tipo de proyecto: Remodelación",
    "Descripción: Obra de antejardín de 12 m × 6 m (72 m²)",
    "Área (m²): 72",
    "Ubicación: Popayán, zona urbana",
    "Plazo: No informado",
    "Observaciones: Trabajo de mano de obra más materiales",
]


def main(bloque: str) -> None:
    if bloque == "A":
        correr_arbol("A", "COT-H-01", "", servicios_cot_h01(), "solo_mano_obra", "A_COT-H-01_unica")
    elif bloque == "A-H04":
        # Corrección posterior a la ejecución principal: COT-H-04 con la fila de
        # demolición agregada al mapeo. Siempre sobre la copia de la base.
        correr_arbol("A", "COT-H-04", "", servicios_cot_h04(), "con_materiales", "A_COT-H-04_unica",
                     area_total="9 m²",
                     nota_area_total=("area_m2_ingresada = cantidad ingresada en Demolición de paredes. "
                                      "Corrida hecha después de la ejecución principal, por la corrección "
                                      "del mapeo."))
    elif bloque == "A-texto":
        correr_texto("A-texto", "COT-H-05", "", "", FICHA_H05, "72", "A-texto_COT-H-05_unica")
    elif bloque == "C1":
        for n in (1, 2, 3):
            correr_arbol("C1", "COT-H-01", str(n), servicios_cot_h01(), "solo_mano_obra", f"C1_COT-H-01_{n}")
    elif bloque == "C2":
        for n, area in ((1, "213,22 m²"), (2, "266,53 m²"), (3, "319,84 m²")):
            correr_arbol("C2", "COT-H-01", str(n), servicios_cot_h01(area), "solo_mano_obra", f"C2_COT-H-01_{n}")
    elif bloque == "C1-texto":
        for n in (1, 2, 3):
            correr_texto("C1-texto", "B07", "Empaste y pintura de muros", str(n),
                         ["¿Cuál es el precio de Empaste y pintura de muros?"], "", f"C1-texto_B07_{n}")
    elif bloque == "B":
        for cod, nombre in SERVICIOS_B:
            correr_texto("B", cod, nombre, "", [f"¿Cuál es el precio de {nombre}?"], "", f"B_{cod}_unica")
    else:
        sys.exit(f"Bloque desconocido: {bloque}")


if __name__ == "__main__":
    main(sys.argv[1])
