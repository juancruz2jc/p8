# =============================================================================
# GUÍA DE MANTENIMIENTO — scripts/evaluar_modelo.py
# -----------------------------------------------------------------------------
# Evalúa el entendimiento por modelo (N3) contra el motor REAL del chat
# (router.handle_message), con el proveedor que esté configurado en la
# ventana donde se ejecuta. NO es una prueba automática y no la ejecuta el
# conjunto de pruebas: la ejecuta el dueño del proyecto con sus variables de
# la nube (LLM_PROVEEDOR, LLM_NUBE_URL_BASE, LLM_NUBE_CLAVE, LLM_NUBE_MODELO,
# LLM_NUBE_MODELO_RESPALDO) fijadas en su ventana. Este script nunca imprime
# ni guarda claves ni URLs del proveedor.
# Fuentes (cada una con una sesión nueva en memoria, sin guardar en la base;
# --fuente elige una, por defecto todas):
#   conversaciones  Las 14 conversaciones de docs/evidencias/*.txt
#                   (reproducir_conversaciones.leer_conversaciones).
#   frases          tests/frases_independientes_N1.csv: cada frase en el paso
#                   de su columna campo_actual.
#   matriz          La matriz de desvíos (scripts/matriz_desvios.py): cada
#                   variante en su paso.
#   nuevas          tests/frases_nuevas.csv (mismas columnas que el de N1:
#                   frase, campo_actual, intencion_esperada), para frases que
#                   se quieran probar después.
# Opciones:
#   --limite N       solo los N primeros casos de cada fuente (conversaciones,
#                    frases o celdas de la matriz).
#   --pausa S        espera S segundos después de cada turno que llamó al
#                    modelo (para no pasar los tokens por minuto). Con pausa,
#                    las conversaciones van de a una (sin hilos).
#   --estimar        NO llama a ningún modelo (LLM_PROVEEDOR=ninguno): recorre
#                    las fuentes con las reglas, cuenta los turnos que irían
#                    al modelo (necesita_modelo) y arma el prompt real de cada
#                    uno para estimar sus tokens. Reporta por fuente: llamadas
#                    esperadas, tokens contados sin caché y con caché del 45 %
#                    del prompt, llamadas por día por modelo (con los cupos de
#                    presupuesto_nube) y días de cupo gratuito con 1 y con 3
#                    modelos. --salida-tokens fija los tokens de salida por
#                    llamada (120 por defecto). Escribe estimacion.txt.
# Límite diario: si todos los modelos quedan sin cupo del día (el proveedor
# lo dijo o se llegó al tope), la evaluación se detiene limpia y guarda lo
# procesado (resumen.txt lo indica). Con Ctrl+C también guarda lo procesado.
# Salida en scripts/resultados/<carpeta> (por defecto despues_N3):
#   turnos.csv   un turno por fila, con la columna "adecuada (sí/no)" vacía
#                para revisarla a mano.
#   resumen.txt  % de turnos por origen y % enviados al modelo (meta: 50 % o
#                menos), latencia p50 y p95, descartes por motivo, respuestas
#                repetidas, preguntas repetidas de un dato ya respondido,
#                tokens por llamada y por sesión, y llamadas por minuto con 4
#                sesiones a la vez (las 14 conversaciones repartidas en 4 hilos).
# Uso (desde Web_p8):
#   $env:DJANGO_SETTINGS_MODULE="config.settings.development"
#   $env:DJANGO_SQLITE_PATH="...\db.mejoras.sqlite3"
#   (variables de la nube fijadas en la ventana)
#   python scripts/evaluar_modelo.py
#   python scripts/evaluar_modelo.py --solo-reglas --salida prueba_reglas   (sin modelo)
#   python scripts/evaluar_modelo.py --estimar                              (sin llamadas)
#   python scripts/evaluar_modelo.py --fuente frases --limite 10 --pausa 3
# =============================================================================
"""Evaluación del entendimiento por modelo: conversaciones, frases y matriz."""

import argparse
import copy
import csv
import json
import math
import os
import re
import statistics
import sys
import threading
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")

SOLO_REGLAS = "--solo-reglas" in sys.argv
ESTIMAR = "--estimar" in sys.argv and __name__ == "__main__"
if SOLO_REGLAS:
    os.environ["LLM_PROVEEDOR"] = "local"
    os.environ["ENTENDIMIENTO_CON_MODELO"] = "false"
if ESTIMAR:  # ningún modelo, ni local ni nube
    os.environ["LLM_PROVEEDOR"] = "ninguno"
    os.environ["ENTENDIMIENTO_CON_MODELO"] = "false"

import django  # noqa: E402

django.setup()

from apps.chatbot.engine import decision_modelo as dm  # noqa: E402
from apps.chatbot.engine import entendimiento_modelo as em  # noqa: E402
from apps.chatbot.engine import llm_cliente, presupuesto_nube, router, traza_turno  # noqa: E402
from apps.chatbot.models import ChatSession  # noqa: E402
from scripts import matriz_desvios as md  # noqa: E402
from scripts import reproducir_conversaciones as repro  # noqa: E402

RESULTADOS = RAIZ / "scripts" / "resultados"
FRASES = RAIZ / "tests" / "frases_independientes_N1.csv"
FRASES_NUEVAS = RAIZ / "tests" / "frases_nuevas.csv"
FUENTES = ("conversaciones", "frases", "matriz", "nuevas")
# Nombre de cada fuente en la columna "fuente" de turnos.csv.
ETIQUETA = {"conversaciones": "conversacion", "frases": "frases_N1", "matriz": "matriz", "nuevas": "frases_nuevas"}
FRACCION_CACHE = 0.45
SALIDA_TOKENS = 120
# campo_actual del CSV -> paso de la matriz (las rutas para llegar a él).
PASO_DE_CAMPO_CSV = {"": None, "celular": "celular", "email": "correo", "medidas": "area", "nombre": "nombre",
                     "direccion": "direccion"}
RUTA_DIRECCION = md.RUTAS["referencia"][:-1]
COLUMNAS = ["fuente", "caso", "turno", "paso", "cliente", "respuesta", "origen", "necesita_modelo", "senal",
            "al_modelo", "llamadas",
            "tokens", "prompt_estimado", "ms", "motivo_descarte", "repetida", "pregunta_ya_respondida", "esperado",
            "adecuada (sí/no)"]


class Control:
    """Opciones de la corrida y la señal de detenerse (límite diario)."""

    def __init__(self, pausa: float = 0.0, estimar: bool = False, vigilar_cupo: bool = False):
        self.pausa, self.estimar, self.vigilar_cupo = pausa, estimar, vigilar_cupo
        self.detener = threading.Event()
        self.motivo = ""

    def despues_del_turno(self, llamadas: int) -> None:
        if not llamadas:
            return
        if self.vigilar_cupo and presupuesto_nube.todos_agotados_hoy():
            self.motivo = "todos los modelos sin cupo diario"
            self.detener.set()
            return
        if self.pausa > 0:
            time.sleep(self.pausa)


CONTROL = [Control()]
_PREGUNTA = re.compile(r"¿[^?]*\?")


class Sesion:
    """Una conversación en memoria (ChatSession sin guardar)."""

    def __init__(self, control: "Control" = None):
        self.control = control or CONTROL[0]
        self.session = ChatSession(mode="intake", intake_state={})
        self.opciones = []
        self.anterior = ""
        self.preguntas = {}  # pregunta -> paso en que se hizo

    def _sesion(self):
        return router._cargar_sesion_fsm(self.session)

    def enviar(self, texto: str, guardar: bool = True) -> dict:
        enviado = texto
        for opcion in self.opciones or []:
            if (opcion.get("label") or "").strip() == texto:
                enviado = opcion.get("value") or texto
                break
        antes = self._sesion()
        paso = dm.paso_de(antes)
        # ¿Iría al modelo? (sin llamarlo: la misma decisión que toma el chat)
        if enviado.startswith("__") or enviado != texto:
            necesita, senal = False, "boton"
        else:
            necesita, senal = dm.necesita_modelo(
                dm.Turno(texto, list(self.opciones or []), dict(antes.capa or {}), antes), paso)
        prompt = ""
        historial = 0
        if necesita and self.control.estimar:
            # El mismo prompt que recibiría el modelo (sin llamarlo).
            nombres = [n for n in [(antes.datos or {}).get("nombre")] if n]
            estado = dm.estado_para_modelo(antes, copy.deepcopy(dict(antes.capa or {})), paso, texto)
            prompt = em.estimar_tokens(*em.armar_prompt(estado, texto, nombres))
            # Parte 5: lo que pesa el historial (ya va dentro de `prompt`).
            historial = em.estimar_tokens(json.dumps(estado.get("historial") or [], ensure_ascii=False,
                                                     separators=(",", ":"))) if estado.get("historial") else 0
        n3 = dict((antes.capa or {}).get("n3") or {})
        datos_antes = dict(antes.datos or {})
        pendientes_antes = set((antes.capa or {}).get("pendientes") or [])
        traza = traza_turno.iniciar()
        inicio = time.monotonic()
        try:
            resultado = router.handle_message(self.session, enviado)
        except Exception as exc:  # se registra y se sigue
            resultado = {"reply": f"[ERROR {type(exc).__name__}]", "options": None}
        finally:
            origen, motivo = traza_turno.terminar_detalle(traza)
        ms = int((time.monotonic() - inicio) * 1000)
        despues = self._sesion()
        n3_despues = dict((despues.capa or {}).get("n3") or {})
        llamadas = int(n3_despues.get("llamadas") or 0) - int(n3.get("llamadas") or 0)
        tokens = int(n3_despues.get("tokens") or 0) - int(n3.get("tokens") or 0)
        reply = resultado.get("reply") or ""
        paso_despues = dm.paso_de(despues)
        campo = dm.CAMPO_DE_PASO.get(paso_despues)
        ya_respondida = bool(campo and paso_despues != paso and (
            datos_antes.get(campo) not in (None, "") or campo in pendientes_antes))
        preguntas = _PREGUNTA.findall(reply)
        if preguntas and preguntas[-1] in self.preguntas and self.preguntas[preguntas[-1]] != paso \
                and paso_despues == self.preguntas[preguntas[-1]] and campo:
            ya_respondida = ya_respondida or datos_antes.get(campo) not in (None, "")
        for p in preguntas:
            self.preguntas.setdefault(p, paso_despues)
        fila = {"paso": paso, "cliente": texto, "respuesta": reply, "origen": origen,
                "necesita_modelo": "sí" if necesita else "no", "senal": senal,
                "al_modelo": "sí" if llamadas else "no", "llamadas": llamadas, "tokens": tokens,
                "prompt_estimado": prompt, "historial_estimado": historial, "ms": ms,
                "motivo_descarte": motivo, "repetida": "sí" if reply and reply == self.anterior else "no",
                "pregunta_ya_respondida": "sí" if ya_respondida else "no", "adecuada (sí/no)": ""}
        self.anterior = reply
        self.opciones = resultado.get("options") or []
        self.control.despues_del_turno(llamadas)
        return fila

    def ir(self, ruta: list) -> None:
        for texto in ruta:
            self.enviar(texto)


def _conversaciones(filas: list, lote: list, hilo: int, llamadas_por_hilo: dict, control: Control) -> None:
    for archivo, numero, mensajes in lote:
        if control.detener.is_set():
            return
        sesion = Sesion(control)
        for i, texto in enumerate(mensajes, 1):
            if control.detener.is_set():
                break
            fila = sesion.enviar(texto)
            fila.update(fuente="conversacion", caso=f"{archivo}#{numero}", turno=i, esperado="")
            filas.append(fila)
            llamadas_por_hilo[hilo] = llamadas_por_hilo.get(hilo, 0) + fila["llamadas"]
        tokens = int((((sesion._sesion().capa or {}).get("n3") or {}).get("tokens")) or 0)
        filas.append({"fuente": "sesion", "caso": f"{archivo}#{numero}", "tokens": tokens})


def evaluar_conversaciones(hilos: int = 4, limite: int = 0, control: Control = None) -> tuple:
    control = control or CONTROL[0]
    conversaciones = repro.leer_conversaciones()
    if limite:
        conversaciones = conversaciones[:limite]
    if control.pausa > 0:
        hilos = 1
    lotes = [conversaciones[i::hilos] for i in range(hilos)]
    filas, por_hilo, trabajos = [], {}, []
    inicio = time.monotonic()
    for i, lote in enumerate(lotes):
        t = threading.Thread(target=_conversaciones, args=(filas, lote, i, por_hilo, control))
        trabajos.append(t)
        t.start()
    for t in trabajos:
        t.join()
    minutos = max((time.monotonic() - inicio) / 60.0, 1e-6)
    return filas, len(conversaciones), sum(por_hilo.values()) / minutos


def evaluar_frases(limite: int = 0, ruta: Path = FRASES, fuente: str = "frases_N1", control: Control = None) -> list:
    control = control or CONTROL[0]
    filas = []
    if not ruta.exists():
        print(f"Aviso: no existe {ruta.relative_to(RAIZ)}; la fuente {fuente} queda vacía.")
        return filas
    with ruta.open(encoding="utf-8") as f:
        for i, fila_csv in enumerate(csv.DictReader(f), 1):
            if (limite and i > limite) or control.detener.is_set():
                break
            if not (fila_csv.get("frase") or "").strip():
                continue
            sesion = Sesion(control)
            campo = (fila_csv.get("campo_actual") or "").strip()
            paso = PASO_DE_CAMPO_CSV.get(campo)
            if campo == "direccion":
                sesion.ir(RUTA_DIRECCION)
            elif paso:
                sesion.ir(md.RUTAS[paso])
            fila = sesion.enviar(fila_csv["frase"])
            fila.update(fuente=fuente, caso=f"frase_{i}", turno=1, esperado=fila_csv.get("intencion_esperada"))
            filas.append(fila)
    return filas


def evaluar_matriz(limite: int = 0, control: Control = None) -> list:
    control = control or CONTROL[0]
    filas, fotos = [], {}
    for n, (paso, tipo, variante) in enumerate(md.celdas(), 1):
        if (limite and n > limite) or control.detener.is_set():
            break
        if paso not in fotos:
            base = Sesion(control)
            base.ir(md.RUTAS[paso])
            fotos[paso] = base
        sesion = Sesion(control)
        sesion.session.intake_state = copy.deepcopy(fotos[paso].session.intake_state)
        sesion.opciones, sesion.anterior = fotos[paso].opciones, fotos[paso].anterior
        fila = sesion.enviar(variante)
        despues = dm.paso_de(sesion._sesion())
        fila.update(fuente="matriz", caso=f"{paso}/{tipo}", turno=1,
                    esperado=f"{md.ESPERADO[(paso, tipo)]} (quedó en {despues})")
        filas.append(fila)
    return filas


def correr(fuentes=FUENTES, limite: int = 0, control: Control = None) -> tuple:
    """(filas, conversaciones, llamadas por minuto) de las fuentes pedidas."""
    control = control or CONTROL[0]
    filas, n_conv, por_minuto = [], 0, 0.0
    try:
        if "conversaciones" in fuentes:
            filas, n_conv, por_minuto = evaluar_conversaciones(limite=limite, control=control)
        if "frases" in fuentes:
            filas += evaluar_frases(limite, control=control)
        if "matriz" in fuentes:
            filas += evaluar_matriz(limite, control=control)
        if "nuevas" in fuentes:
            filas += evaluar_frases(limite, FRASES_NUEVAS, "frases_nuevas", control=control)
    except KeyboardInterrupt:
        control.motivo = "interrumpida a mano (Ctrl+C)"
        control.detener.set()
    return filas, n_conv, por_minuto


# ---------------------------------------------------------------------------
# --estimar: tokens y días de cupo, sin llamar al modelo
# ---------------------------------------------------------------------------
def _modelo_de_referencia() -> str:
    return (presupuesto_nube.modelos() or [""])[0]


def tabla_estimacion(filas: list, fuentes=FUENTES, salida_tokens: int = SALIDA_TOKENS,
                     cache: float = FRACCION_CACHE) -> list:
    """Una fila por fuente (y el total) con llamadas, tokens y días de cupo."""
    lim = presupuesto_nube.limites(_modelo_de_referencia())
    grupos = [(f, [t for t in filas if t.get("fuente") == ETIQUETA[f]]) for f in fuentes]
    grupos.append(("TOTAL", [t for t in filas if t.get("fuente") in {ETIQUETA[f] for f in fuentes}]))
    tabla = []
    for nombre, grupo in grupos:
        prompts = [int(t.get("prompt_estimado") or 0) for t in grupo if t.get("necesita_modelo") == "sí"]
        llamadas = len(prompts)
        sin_cache = sum(p + salida_tokens for p in prompts)
        con_cache = sum(int(round(p * (1 - cache))) + salida_tokens for p in prompts)
        fila = {"fuente": nombre, "turnos": len(grupo), "llamadas": llamadas,
                "prompt_medio": int(round(statistics.mean(prompts))) if prompts else 0,
                "historial_medio": int(round(statistics.mean(
                    [int(t.get("historial_estimado") or 0) for t in grupo if t.get("necesita_modelo") == "sí"]
                ))) if prompts else 0,
                "tokens_sin_cache": sin_cache, "tokens_con_cache": con_cache}
        for clave, total in (("sin", sin_cache), ("con", con_cache)):
            por_llamada = total / llamadas if llamadas else 0
            por_dia = min(lim.rpd, int(lim.tpd // por_llamada)) if por_llamada else lim.rpd
            fila[f"llamadas_dia_{clave}"] = por_dia
            for modelos in (1, 3):
                fila[f"dias_{modelos}_{clave}"] = llamadas / (por_dia * modelos) if por_dia else 0.0
        tabla.append(fila)
    return tabla


def formatear_estimacion(tabla: list, salida_tokens: int = SALIDA_TOKENS, cache: float = FRACCION_CACHE) -> str:
    lim = presupuesto_nube.limites(_modelo_de_referencia())

    def dias(valor: float) -> str:
        return f"{valor:.2f} ({math.ceil(valor) if valor else 0})"

    lineas = [
        "Estimación sin llamadas al modelo (LLM_PROVEEDOR=ninguno).",
        f"Cupo por modelo: {lim.tpd} tokens contados por día, {lim.rpd} llamadas por día, "
        f"{lim.tpm} tokens por minuto, {lim.rpm} llamadas por minuto.",
        f"Tokens por llamada = prompt real armado y estimado (3,5 caracteres por token) + {salida_tokens} de salida. "
        f"Con caché: el {int(cache * 100)} % del prompt sale de la caché y no cuenta.",
        "Llamadas esperadas = turnos que irían al modelo (necesita_modelo); no incluye reintentos.",
        "El prompt incluye DATOS_EMPRESA (máx. 220 tokens) y el historial de los 2 últimos turnos "
        "(máx. 150 tokens; columna «historial medio»).",
        "Días = días de cupo gratuito para correr la fuente completa (entre paréntesis, días enteros).",
        "",
    ]
    encabezado = ["fuente", "turnos", "llamadas", "prompt medio", "historial medio", "tokens sin caché", "tokens con caché",
                  "llamadas/día/modelo sin | con", "días 1 modelo sin | con", "días 3 modelos sin | con"]
    filas = [encabezado]
    for f in tabla:
        filas.append([f["fuente"], str(f["turnos"]), str(f["llamadas"]), str(f["prompt_medio"]),
                      str(f.get("historial_medio", 0)),
                      str(f["tokens_sin_cache"]), str(f["tokens_con_cache"]),
                      f"{f['llamadas_dia_sin']} | {f['llamadas_dia_con']}",
                      f"{dias(f['dias_1_sin'])} | {dias(f['dias_1_con'])}",
                      f"{dias(f['dias_3_sin'])} | {dias(f['dias_3_con'])}"])
    anchos = [max(len(fila[i]) for fila in filas) for i in range(len(encabezado))]
    for n, fila in enumerate(filas):
        lineas.append(" | ".join(c.ljust(anchos[i]) for i, c in enumerate(fila)))
        if n == 0:
            lineas.append("-+-".join("-" * a for a in anchos))
    return "\n".join(lineas)


def estimar(fuentes=FUENTES, limite: int = 0, salida_tokens: int = SALIDA_TOKENS) -> tuple:
    """(filas, tabla, texto) sin llamar a ningún modelo."""
    from django.test import override_settings

    control = Control(estimar=True)
    with override_settings(LLM_PROVEEDOR="ninguno", ENTENDIMIENTO_CON_MODELO=False):
        filas, _, _ = correr(fuentes, limite, control)
    tabla = tabla_estimacion(filas, fuentes, salida_tokens)
    return filas, tabla, formatear_estimacion(tabla, salida_tokens)


def _percentil(valores: list, p: float) -> int:
    if not valores:
        return 0
    ordenados = sorted(valores)
    return ordenados[min(len(ordenados) - 1, int(round(p / 100.0 * (len(ordenados) - 1))))]


def resumen(filas: list, n_conv: int, llamadas_minuto: float) -> str:
    turnos = [f for f in filas if f.get("fuente") != "sesion"]
    sesiones = [f for f in filas if f.get("fuente") == "sesion"]
    lineas = [f"Proveedor: {llm_cliente.proveedor()} | entendimiento por modelo: "
              f"{'sí' if em.activo() else 'no'}", f"Conversaciones: {n_conv}", ""]
    for fuente in ("conversacion", "frases_N1", "matriz", "frases_nuevas", None):
        grupo = [t for t in turnos if fuente is None or t["fuente"] == fuente]
        if not grupo:
            continue
        total = len(grupo)
        origenes = {}
        for t in grupo:
            origenes[t["origen"]] = origenes.get(t["origen"], 0) + 1
        al_modelo = sum(1 for t in grupo if t["al_modelo"] == "sí")
        llamadas = [t for t in grupo if t["llamadas"]]
        ms = [t["ms"] for t in grupo]
        ms_modelo = [t["ms"] for t in llamadas]
        descartes = {}
        for t in grupo:
            if t["motivo_descarte"]:
                descartes[t["motivo_descarte"]] = descartes.get(t["motivo_descarte"], 0) + 1
        lineas.append(f"== {fuente or 'TOTAL'} ({total} turnos) ==")
        lineas.append("Origen: " + ", ".join(f"{k} {v} ({100 * v / total:.0f} %)" for k, v in
                                             sorted(origenes.items(), key=lambda x: -x[1])))
        irian = sum(1 for t in grupo if t["necesita_modelo"] == "sí")
        lineas.append(f"Irían al modelo (necesita_modelo): {irian} ({100 * irian / total:.0f} %; meta 50 % o menos)")
        lineas.append(f"Enviados al modelo: {al_modelo} ({100 * al_modelo / total:.0f} %)")
        senales = {}
        for t in grupo:
            senales[t["senal"]] = senales.get(t["senal"], 0) + 1
        lineas.append("Señales: " + ", ".join(f"{k} {v}" for k, v in sorted(senales.items(), key=lambda x: -x[1])))
        lineas.append(f"Latencia de todos los turnos: p50 {_percentil(ms, 50)} ms, p95 {_percentil(ms, 95)} ms")
        lineas.append(f"Latencia con modelo: p50 {_percentil(ms_modelo, 50)} ms, p95 {_percentil(ms_modelo, 95)} ms")
        if llamadas:
            tokens = [t["tokens"] / max(t["llamadas"], 1) for t in llamadas]
            lineas.append(f"Tokens contados por llamada (entrada - caché + salida): media "
                          f"{statistics.mean(tokens):.0f}, máx {max(tokens):.0f}")
        lineas.append("Descartes por motivo: " + (", ".join(f"{k} {v}" for k, v in descartes.items()) or "ninguno"))
        lineas.append(f"Respuestas repetidas: {sum(1 for t in grupo if t['repetida'] == 'sí')}")
        lineas.append("Preguntas repetidas de un dato ya respondido: "
                      f"{sum(1 for t in grupo if t['pregunta_ya_respondida'] == 'sí')}")
        lineas.append("")
    if sesiones:
        tokens = [s["tokens"] for s in sesiones]
        lineas.append(f"Tokens por sesión (conversaciones): media {statistics.mean(tokens):.0f}, máx {max(tokens)}")
    lineas.append(f"Llamadas por minuto con 4 sesiones a la vez: {llamadas_minuto:.1f}")
    lineas.append("")
    lineas.append("La columna «adecuada (sí/no)» de turnos.csv queda vacía para revisarla a mano.")
    return "\n".join(lineas)


def _escribir_turnos(carpeta: Path, filas: list) -> None:
    with (carpeta / "turnos.csv").open("w", encoding="utf-8-sig", newline="") as f:
        escritor = csv.DictWriter(f, fieldnames=COLUMNAS, extrasaction="ignore")
        escritor.writeheader()
        for fila in filas:
            if fila.get("fuente") != "sesion":
                escritor.writerow(fila)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--salida", default=None, help="carpeta en scripts/resultados")
    parser.add_argument("--solo-reglas", action="store_true", help="sin modelo (para comparar)")
    parser.add_argument("--sin-matriz", action="store_true")
    parser.add_argument("--estimar", action="store_true", help="tokens y días de cupo, sin llamar al modelo")
    parser.add_argument("--fuente", choices=FUENTES + ("todas",), default="todas")
    parser.add_argument("--limite", type=int, default=0, help="N primeros casos de cada fuente (0: todos)")
    parser.add_argument("--pausa", type=float, default=0.0, help="segundos después de cada turno con modelo")
    parser.add_argument("--salida-tokens", type=int, default=SALIDA_TOKENS, help="tokens de salida por llamada")
    args = parser.parse_args()
    fuentes = FUENTES if args.fuente == "todas" else (args.fuente,)
    if args.sin_matriz:
        fuentes = tuple(f for f in fuentes if f != "matriz")
    carpeta = RESULTADOS / (args.salida or ("estimacion" if args.estimar else "despues_N3"))
    carpeta.mkdir(parents=True, exist_ok=True)
    if args.estimar:
        filas, _, texto = estimar(fuentes, args.limite, args.salida_tokens)
        _escribir_turnos(carpeta, filas)
        (carpeta / "estimacion.txt").write_text(texto, encoding="utf-8")
        print(texto)
        print(f"\nResultados en {carpeta}")
        return
    if not args.solo_reglas and not em.activo():
        print("Aviso: el entendimiento por modelo no está activo (LLM_PROVEEDOR=nube y la nube configurada); "
              "la evaluación corre solo con las reglas.")
    control = Control(pausa=args.pausa, vigilar_cupo=em.activo())
    CONTROL[0] = control
    filas, n_conv, por_minuto = correr(fuentes, args.limite, control)
    _escribir_turnos(carpeta, filas)
    texto = resumen(filas, n_conv, por_minuto)
    if control.detener.is_set():
        texto = (f"DETENIDA ({control.motivo}): resultados parciales, solo lo procesado "
                 f"({sum(1 for f in filas if f.get('fuente') != 'sesion')} turnos).\n\n") + texto
    (carpeta / "resumen.txt").write_text(texto, encoding="utf-8")
    print(texto)
    print(f"\nResultados en {carpeta}")


if __name__ == "__main__":
    main()
