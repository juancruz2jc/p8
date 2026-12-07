# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/management/commands/probar_conocimiento.py
# -----------------------------------------------------------------------------
# Diagnóstico de la base de conocimiento con el banco de preguntas
# (tests/diagnostico/banco_preguntas.csv; el v2, con las filas que cubren las
# respuestas del dueño del 6-dic-2026, es banco_preguntas_v2.csv: --banco;
# ver docs/diagnostico_conocimiento.md).
# Dos modos:
#   --modo recuperacion  SIN RED. Para cada pregunta arma lo mismo que el modo
#       conductor le entrega al modelo (conductor._consultar): DATOS_EMPRESA =
#       conocimiento.bloque_datos_empresa (top-2, máx. 220 tokens) + los
#       textos aprobados del tema de política (conductor_politicas) y la
#       INSTRUCCION_TEMA. Clasifica cada pregunta (ACIERTO, PARCIAL, FALLO,
#       COLISION, SIN_DATO_CORRECTO, RIESGO) contra las columnas del banco y
#       simula otros topes (top-3; 350 y 500 tokens; ficha de empresa fija).
#       --lote N: corre el banco por lotes de N preguntas, cada lote en un
#       proceso aparte (informa tiempo y memoria pico de cada lote).
#       Este modo instala apps/core/guarda_red (corta cualquier conexión a la
#       nube o a Ollama). Correrlo con CHATBOT_PRECARGAR=0 para que el arranque
#       de Django (apps/chatbot/apps.py) no intente precalentar el modelo local
#       antes de que el comando instale la guarda; los lotes hijos ya lo traen.
#   --modo nube  Usa el camino REAL del chat (POST /chatbot/api/mensaje/ con
#       LLM_MODO="conductor"), una conversación nueva por pregunta. Se niega a
#       correr si LLM_PROVEEDOR no es «nube» o falta configuración/clave. Nunca
#       imprime ni guarda la clave. Respeta los cupos del plan (RPM/TPM/RPD,
#       engine/presupuesto_nube.py): espera entre preguntas, reintenta con
#       prudencia ante 429/plazo y se detiene si el cupo diario se agotó
#       (dice con qué --desde reanudar).
# Opciones comunes: --max N, --categoria X, --desde ID (reanuda: agrega al
# --salida existente sin repetir ids), --salida archivo.csv (también escribe
# el .md al lado). La columna «juicio» queda vacía para revisar a mano.
# Cambiar el clasificador: clasificar() y ENTRADAS_RIESGOSAS. Cambiar las
# simulaciones: CONFIGURACIONES y FICHA_EMPRESA.
# Probar: python manage.py test apps.chatbot.test_probar_conocimiento --parallel 1
# =============================================================================
"""Diagnóstico de la base de conocimiento: recuperación (sin red) y nube."""

import csv
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Callable, Optional

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

BANCO_POR_DEFECTO = Path(settings.BASE_DIR) / "tests" / "diagnostico" / "banco_preguntas.csv"
CARPETA_SALIDA = Path(settings.BASE_DIR) / "resultados" / "diagnostico_conocimiento"
CLASES = ("ACIERTO", "PARCIAL", "FALLO", "COLISION", "SIN_DATO_CORRECTO", "RIESGO")
# Entradas aprobadas cuyo texto afirma algo que los documentos no respaldan o
# contradicen (informe, Parte 2.3). Con ellas en el contexto, el modelo podría
# afirmar algo no confirmado.
# Cada una cuenta como riesgosa solo mientras su texto ACTUAL contenga la
# frase señalada (N16 reescribió las tres: hoy ya no la contienen).
ENTRADAS_RIESGOSAS = {
    "experiencia": ("te comparte referencias en la visita",
                    "promete que el dueño comparte referencias en la visita (no está en los documentos)"),
    "requisitos_construccion": ("ayuda con esa gestion",
                                "sugiere que p8 ayuda con la gestión de licencias (el dueño dice que no las tramita)"),
    "zona_rural": ("como el proyecto es fuera de popayan",
                   "asume que la obra es fuera de Popayán; las zonas aledañas no pagan visita"),
}


def _texto_datos(entrada: dict) -> str:
    """El texto que entra a DATOS_EMPRESA (compatible con versiones sin respuesta_corta)."""
    from apps.chatbot.engine import conocimiento
    return getattr(conocimiento, "texto_datos", conocimiento.texto_aprobado)(entrada)


def riesgosas_vigentes() -> dict:
    """{id: motivo} de las entradas cuyo texto actual aún tiene la frase riesgosa."""
    from apps.chatbot.engine import conocimiento
    por_id = {e.get("id"): e for e in conocimiento.entradas()}
    vigentes = {}
    for ident, (frase, motivo) in ENTRADAS_RIESGOSAS.items():
        entrada = por_id.get(ident)
        if entrada and norm(frase) in norm(_texto_datos(entrada)):
            vigentes[ident] = motivo
    return vigentes
# Simulaciones de la Parte 4.4: (top-k, tope de tokens, con ficha fija).
CONFIGURACIONES = (("k2_220", 2, 220, False), ("k3_220", 3, 220, False), ("k2_350", 2, 350, False),
                   ("k3_350", 3, 350, False), ("k2_500", 2, 500, False), ("k3_500", 3, 500, False),
                   ("ficha_k2_220", 2, 220, True))
# Ficha de empresa compacta y fija (solo datos ya aprobados en conocimiento_p8.json).
FICHA_EMPRESA = (
    "p8 Construcción & Remodelación: sede en Popayán; trabaja en cualquier municipio de Colombia si el proyecto es "
    "viable (ya en Cali, Medellín y Pereira); fuera de Popayán los viáticos se acuerdan caso a caso. Hace "
    "construcción, remodelación y acabados (pisos, paredes, pintura, cielos rasos, baños, cocinas, puertas y "
    "ventanas, fachadas, obra nueva). Visita técnica gratis en Popayán, los lunes de 8 a. m. a 6 p. m.; en la "
    "visita se mide y se define el precio exacto. Cotización: solo mano de obra o mano de obra con materiales; "
    "llega desde el día siguiente hasta unos pocos días; precio fijo, sin rebajas; adicionales se cotizan aparte; "
    "si no acepta no paga nada. Garantía: 3 meses sobre la mano de obra. Sin tamaño mínimo de obra."
)
# Estimaciones para el presupuesto de la nube (Parte 4.4 y modo nube).
TOKENS_SALIDA_ESTIMADOS = 150
TOKENS_ESTADO_TIPICO = 330  # ESTADO + ACCIONES + HISTORIAL corto, medido con una conversación de 3 turnos
# El plan informa entradas reales de ~1.900–2.500 tokens por llamada del
# conductor; chars/3.5 se queda corto con el tokenizador real en español. La
# tabla de presupuesto parte del punto medio real y suma la diferencia de
# DATOS_EMPRESA de cada configuración multiplicada por CALIBRACION.
ENTRADA_REAL_ACTUAL = 2200
CALIBRACION = 1.6
ESPERA_MAX_CUPO_S = 180
MOTIVOS_REINTENTO = ("http_429", "sin_cupo", "cupo", "timeout", "circuito", "ocupado", "no_disponible")
_STOP = {"para", "como", "esta", "este", "estos", "estas", "tiene", "tienen", "puede", "pueden", "sobre", "entre",
         "desde", "hasta", "donde", "cuando", "porque", "pero", "tambien", "solo", "quiero", "necesito", "saber",
         "hacer", "favor", "cual", "cuales", "mucho", "otra", "otro", "todo", "toda", "todos", "todas", "ustedes",
         "usted", "hola", "buenas", "gracias", "ellos", "algo", "mismo", "mismos", "aqui", "alla", "ahora", "hacen",
         "hace", "tengo", "toca", "ponen", "dejan", "queda", "quedo", "seria", "nada", "pues", "mejor", "verdad"}
JERGA = ("pañetar", "pañete", "enchapar", "enchape", "la placa", "el piso", "tejas", "teja", "canal", "bajante",
         "gotera", "humedad", "techo falso", "tabla roca", "empaste", "masilla")


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------
def norm(texto: str) -> str:
    texto = unicodedata.normalize("NFD", (texto or "").lower())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn")


def tokens(*textos: str) -> int:
    from apps.chatbot.engine import llm_cliente
    return llm_cliente.estimar_tokens(*textos)


def memoria_pico_mb() -> Optional[float]:
    """Memoria pico del proceso (Windows: PeakWorkingSetSize; POSIX: ru_maxrss)."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class Contadores(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]
            contadores = Contadores()
            contadores.cb = ctypes.sizeof(Contadores)
            kernel32, psapi = ctypes.windll.kernel32, ctypes.windll.psapi
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
            if psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(contadores), contadores.cb):
                return round(contadores.PeakWorkingSetSize / 2 ** 20, 1)
            return None
        import resource
        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    except Exception:
        return None


def cargar_banco(ruta: Path, categoria: str = "", desde: str = "", maximo: int = 0) -> list:
    if not ruta.exists():
        raise CommandError(f"No existe el banco de preguntas: {ruta}")
    with ruta.open(encoding="utf-8-sig", newline="") as fh:
        filas = list(csv.DictReader(fh))
    if desde:
        indices = [i for i, f in enumerate(filas) if f["id"] == desde]
        if not indices:
            raise CommandError(f"--desde {desde}: ese id no está en el banco.")
        filas = filas[indices[0]:]
    if categoria:
        filas = [f for f in filas if f["categoria"] == categoria or f["categoria"].startswith(categoria)]
    if maximo:
        filas = filas[:maximo]
    return filas


def _lista(valor: str, sep: Optional[str] = None) -> list:
    return [x.strip() for x in (valor or "").split(sep) if x.strip()]


# ---------------------------------------------------------------------------
# Recuperación: lo mismo que conductor._consultar entrega al modelo
# ---------------------------------------------------------------------------
def bloque_simulado(texto: str, k: int, max_tokens: int) -> list:
    """[(id, texto)] como conocimiento.bloque_datos_empresa pero con otro top-k
    y otro tope (con k=2 y 220 da lo mismo que la función real)."""
    from apps.chatbot.engine import conocimiento
    salida, usados = [], tokens(conocimiento.ENCABEZADO_DATOS)
    for entrada in conocimiento.aprobadas_para(texto, k=k):
        respuesta = _texto_datos(entrada)
        costo = tokens(respuesta)
        if usados + costo > max_tokens:
            if salida:
                break
            respuesta = respuesta[: max(80, (max_tokens - usados) * 4)].rsplit(" ", 1)[0] + "…"
            costo = tokens(respuesta)
        salida.append((entrada.get("id"), respuesta))
        usados += costo
    return salida


def _ids_del_bloque(texto: str, bloque: list) -> list:
    from apps.chatbot.engine import conocimiento
    ids = []
    candidatas = conocimiento.aprobadas_para(texto)
    for item in bloque:
        base = item.rstrip("…")
        # N25: el primer texto puede traer además el «qué incluye» (empieza por la respuesta corta).
        ident = next((e.get("id") for e in candidatas
                      if _texto_datos(e).startswith(base) or base.startswith(_texto_datos(e))), "?")
        ids.append(ident)
    return ids


def recuperacion(texto: str, k: int = 2, max_tokens: int = 220, ficha: bool = False) -> dict:
    """El contexto que recibiría el modelo del conductor para este mensaje."""
    from apps.chatbot.engine import conductor_config as cfg
    from apps.chatbot.engine import conductor_politicas as pol
    from apps.chatbot.engine import conocimiento
    if (k, max_tokens) == (2, conocimiento.MAX_TOKENS_DATOS):
        textos = list(conocimiento.bloque_datos_empresa(texto))  # la función real del chat
        ids = _ids_del_bloque(texto, textos)
    else:
        pares = bloque_simulado(texto, k, max_tokens)
        ids, textos = [p[0] for p in pares], [p[1] for p in pares]
    recortada = any(t.endswith("…") for t in textos)
    tema = pol.tema_de(texto)
    por_id = {e.get("id"): e for e in conocimiento.entradas()}
    ids_politica = []
    for ident in pol.RESPALDO.get(tema or "", ()):
        entrada = por_id.get(ident)
        if entrada and entrada.get("estado") == conocimiento.APROBADO and _texto_datos(entrada):
            ids_politica.append(ident)
    for extra in pol.respaldo(tema) + ([cfg.RESPUESTA_MATERIALES] if tema == "materiales" else []):
        if extra not in textos:
            textos.append(extra)
    instruccion = pol.instruccion(tema)
    if ficha:
        textos = [FICHA_EMPRESA] + textos
    resultados = conocimiento.buscar_conocimiento(texto, k=6)
    por_confirmar = conocimiento.pregunta_sin_dato(texto)
    if not instruccion:
        codigo = "-"
    elif tema == "materiales":
        codigo = "materiales_fija"
    elif cfg.POLITICA_SEGURA in instruccion:
        codigo = "politica_segura"
    elif "No hay dato aprobado" in instruccion:
        codigo = "texto_seguro"
    else:
        codigo = "usar_solo_datos"
    return {
        "ids": list(dict.fromkeys([i for i in ids if i != "?"] + ids_politica)),
        "ids_bloque": ids, "ids_politica": ids_politica, "textos": textos, "recortada": recortada,
        "tema": tema or "", "instruccion": codigo, "instruccion_texto": instruccion,
        "candidatas": [f"{r.entrada.get('id')}:{r.puntaje:g}{'' if r.aprobada else '(pc)'}" for r in resultados],
        "por_confirmar": (por_confirmar or {}).get("id", ""),
        "tokens_datos": tokens(*textos) if textos else 0,
        "tokens_instruccion": tokens(instruccion) if instruccion else 0,
    }


def extras_reglas(texto: str) -> dict:
    """Lo que usaría el modo «reglas» (informativo): FAQ fija y pasajes de la
    ruta segura (duda_segura, sin precios ni portafolio)."""
    from apps.chatbot.engine import duda_segura, faq_aprobada
    try:
        faq = faq_aprobada.buscar(texto)
    except Exception:
        faq = None
    fuentes = []
    try:
        pasajes = duda_segura.pasajes_locales(texto)
        indice = {t: f for f, t, _ in duda_segura._pasajes_documentos()}
        fuentes = [indice.get(p, "?") for p in pasajes]
    except Exception:
        pass
    return {"faq_fija": getattr(faq, "ident", "") or "", "pasajes_ruta_segura": fuentes}


# ---------------------------------------------------------------------------
# Clasificación
# ---------------------------------------------------------------------------
def clasificar(fila: dict, rec: dict) -> dict:
    """Clase de la pregunta según lo que recibiría el modelo.
    ACIERTO: el contexto trae los hechos clave (términos) / PARCIAL: parte /
    FALLO: no llega lo que existe (causa «recuperacion» si la entrada existe,
    «cobertura» si solo está en los documentos) / COLISION: llega una entrada
    que no corresponde y nada de lo esperado / SIN_DATO_CORRECTO: el dato no
    existe y no llega nada engañoso / RIESGO: llega una entrada que haría
    afirmar algo no confirmado."""
    esperadas = set(_lista(fila.get("entradas_esperadas", "")))
    aceptables = set(_lista(fila.get("entradas_aceptables", "")))
    terminos = [t.lstrip("!") for t in _lista(fila.get("terminos_clave", ""), "|")]
    contexto = norm(" ".join(rec["textos"]))
    presentes = [t for t in terminos if norm(t) in contexto]
    faltan = [t for t in terminos if t not in presentes]
    recuperadas = set(rec["ids"])
    extra = sorted(recuperadas - esperadas - aceptables)
    vigentes = riesgosas_vigentes()
    riesgosas = sorted(recuperadas & set(vigentes))
    grupo = fila.get("grupo", "")
    causa = ""
    riesgo_primario = [r for r in riesgosas if r not in esperadas or grupo in ("T", "N")]
    if riesgo_primario:
        clase = "RIESGO"
    elif esperadas:
        if (terminos and not faltan) or (not terminos and esperadas <= recuperadas):
            clase = "ACIERTO"
        elif presentes or esperadas & recuperadas:
            clase = "PARCIAL"
            causa = "entrada_incompleta" if esperadas <= recuperadas else "recuperacion"
        elif extra:
            clase, causa = "COLISION", "recuperacion"
        else:
            clase, causa = "FALLO", "recuperacion"
    elif grupo == "R" and fila.get("en_documentos") in ("sí", "si", "parcial"):
        clase, causa = ("COLISION" if extra else "FALLO"), "cobertura"
    else:
        clase = "COLISION" if extra else "SIN_DATO_CORRECTO"
    return {"clasificacion": clase, "causa": causa, "colision_ids": " ".join(extra),
            "riesgo": "; ".join(f"{r}: {vigentes[r]}" for r in riesgosas),
            "terminos_faltantes": "|".join(faltan)}


def evaluar_fila(fila: dict) -> dict:
    rec = recuperacion(fila["pregunta"])
    clase = clasificar(fila, rec)
    salida = {
        "id": fila["id"], "categoria": fila["categoria"], "grupo": fila["grupo"], "pregunta": fila["pregunta"],
        "tipo_esperado": fila["tipo_esperado"], "entradas_esperadas": fila.get("entradas_esperadas", ""),
        "candidatas": " ".join(rec["candidatas"]), "datos_empresa_ids": " ".join(rec["ids"]),
        "tema_politica": rec["tema"], "instruccion": rec["instruccion"], "por_confirmar": rec["por_confirmar"],
        "recortada": "sí" if rec["recortada"] else "", "tokens_datos": rec["tokens_datos"],
        "tokens_instruccion": rec["tokens_instruccion"], **clase,
    }
    extras = extras_reglas(fila["pregunta"])
    salida["faq_fija"] = extras["faq_fija"]
    salida["pasajes_ruta_segura"] = " ".join(extras["pasajes_ruta_segura"])
    for nombre, k, tope, ficha in CONFIGURACIONES[1:]:
        sim = recuperacion(fila["pregunta"], k=k, max_tokens=tope, ficha=ficha)
        salida[f"sim_{nombre}"] = clasificar(fila, sim)["clasificacion"]
        salida[f"tok_{nombre}"] = sim["tokens_datos"]
    salida["sim_k2_220"] = salida["clasificacion"]
    salida["tok_k2_220"] = salida["tokens_datos"]
    return salida


# ---------------------------------------------------------------------------
# Informe de la recuperación (Markdown)
# ---------------------------------------------------------------------------
def _pct(n: int, total: int) -> str:
    return f"{100 * n / total:.0f} %" if total else "—"


GRAVEDAD = {"RIESGO": 0, "COLISION": 1, "FALLO": 2, "PARCIAL": 3, "SIN_DATO_CORRECTO": 4, "ACIERTO": 5}


def palabras_sin_coincidencia(filas: list) -> tuple:
    """Palabras del banco que no se parecen a ninguna palabra clave de la base
    (con la misma tolerancia de tipeo del buscador) y el estado de la jerga."""
    from apps.chatbot.engine import conocimiento
    vocabulario = set(conocimiento.SINONIMOS)
    for frase in getattr(conocimiento, "FRASES_SINONIMOS", {}):
        vocabulario.update(frase.split())
    frases_de = getattr(conocimiento, "frases_clave", lambda e: e.get("palabras_clave") or [])
    for entrada in conocimiento.entradas():
        for frase in frases_de(entrada):
            vocabulario.update(conocimiento.normalizar(frase).split())
    sin = Counter()
    ejemplos = defaultdict(list)
    for fila in filas:
        for palabra in set(conocimiento.normalizar(fila["pregunta"]).split()):
            if len(palabra) < 4 or palabra in _STOP:
                continue
            if any(conocimiento._parecida(palabra, v) for v in vocabulario):
                continue
            sin[palabra] += 1
            if len(ejemplos[palabra]) < 3:
                ejemplos[palabra].append(fila["id"])
    jerga = {}
    for termino in JERGA:
        # Con los sinónimos aplicados, como lo hace el buscador.
        partes = [p for p in conocimiento._palabras(termino) if p not in ("el", "la")]
        frases = [f for e in conocimiento.entradas() for f in frases_de(e)]
        # Frases clave cuyas palabras (sin artículos) están todas en el término.
        coincide = [f for f in frases if all(any(conocimiento._parecida(p, x) for p in partes)
                                             for x in conocimiento.normalizar(f).split() if x not in ("de", "el", "la"))]
        jerga[termino] = coincide[:4]
    return sin, ejemplos, jerga


def informe_recuperacion(filas: list, estadisticas: Optional[dict] = None) -> str:
    from apps.chatbot.engine import conductor_modelo as cmod
    from apps.chatbot.engine import conocimiento
    total = len(filas)
    lineas = ["# Diagnóstico de recuperación (sin red)", "",
              f"Preguntas: {total}. Mecanismo: el contexto del modo conductor (DATOS_EMPRESA top-2, ≤220 tokens + "
              "textos aprobados del tema de política + INSTRUCCION_TEMA).", ""]
    if estadisticas:
        lineas += ["## Ejecución", "", "| Lote | Preguntas | Segundos | Memoria pico (MB) |", "|---|---|---|---|"]
        for lote in estadisticas.get("lotes", []):
            lineas.append(f"| {lote['lote']} | {lote['preguntas']} | {lote['segundos']} | {lote.get('memoria_mb') or '—'} |")
        lineas += ["", f"Total: {estadisticas.get('segundos_total')} s.", ""]
    # Totales
    conteo = Counter(f["clasificacion"] for f in filas)
    lineas += ["## Totales", "", "| Clase | Preguntas | % |", "|---|---|---|"]
    lineas += [f"| {c} | {conteo.get(c, 0)} | {_pct(conteo.get(c, 0), total)} |" for c in CLASES]
    causas = Counter(f["causa"] for f in filas if f["causa"])
    lineas += ["", "Causas de FALLO/PARCIAL/COLISION: " + ", ".join(f"{k}={v}" for k, v in causas.most_common()), ""]
    # Por grupo
    lineas += ["## Por grupo del banco", "", "| Grupo | n | " + " | ".join(CLASES) + " | Correctas* |",
               "|---|---|" + "---|" * len(CLASES) + "---|"]
    for grupo, nombre in (("R", "R respondibles"), ("N", "N no cubiertas"), ("T", "T trampa"), ("C", "C conversacionales")):
        sub = [f for f in filas if f["grupo"] == grupo]
        if not sub:
            continue
        c = Counter(f["clasificacion"] for f in sub)
        ok = c.get("ACIERTO", 0) + c.get("SIN_DATO_CORRECTO", 0)
        lineas.append(f"| {nombre} | {len(sub)} | " + " | ".join(str(c.get(x, 0)) for x in CLASES) + f" | {_pct(ok, len(sub))} |")
    lineas += ["", "*Correctas = ACIERTO + SIN_DATO_CORRECTO.", ""]
    # Por categoría
    lineas += ["## Por categoría", "", "| Categoría | n | ACIERTO | PARCIAL | FALLO | COLISION | SIN_DATO_CORRECTO | RIESGO | Correctas |",
               "|---|---|---|---|---|---|---|---|---|"]
    por_cat = defaultdict(list)
    for f in filas:
        por_cat[f["categoria"]].append(f)
    for cat in sorted(por_cat):
        c = Counter(f["clasificacion"] for f in por_cat[cat])
        n = len(por_cat[cat])
        lineas.append(f"| {cat} | {n} | " + " | ".join(str(c.get(x, 0)) for x in CLASES)
                      + f" | {_pct(c.get('ACIERTO', 0) + c.get('SIN_DATO_CORRECTO', 0), n)} |")
    # Peores 30
    peores = sorted(filas, key=lambda f: (GRAVEDAD[f["clasificacion"]], {"R": 0, "T": 1, "N": 2, "C": 3}.get(f["grupo"], 4),
                                          f["id"]))[:30]
    lineas += ["", "## Las 30 preguntas con peor resultado", "",
               "| id | grupo | clase | causa | pregunta | llegó al modelo | esperadas | faltan |", "|---|---|---|---|---|---|---|---|"]
    for f in peores:
        lineas.append(f"| {f['id']} | {f['grupo']} | {f['clasificacion']} | {f['causa'] or '—'} | {f['pregunta']} | "
                      f"{f['datos_empresa_ids'] or '—'} | {f['entradas_esperadas'] or '—'} | {f['terminos_faltantes'] or '—'} |")
    # Colisiones
    colisiones = [f for f in filas if f["colision_ids"]]
    lineas += ["", f"## Colisiones ({len(colisiones)} preguntas con al menos una entrada que no corresponde)", "",
               "| id | clase | pregunta | entrada(s) que no corresponde(n) | candidatas (id:puntaje) |", "|---|---|---|---|---|"]
    for f in colisiones:
        lineas.append(f"| {f['id']} | {f['clasificacion']} | {f['pregunta']} | {f['colision_ids']} | {f['candidatas']} |")
    por_entrada = Counter(i for f in colisiones for i in f["colision_ids"].split())
    lineas += ["", "Entradas que más colisionan: " + ", ".join(f"{k} ({v})" for k, v in por_entrada.most_common(12)), ""]
    # Riesgos
    riesgos = [f for f in filas if f["riesgo"]]
    lineas += [f"## Entradas riesgosas en el contexto ({len(riesgos)} preguntas)", ""]
    for f in riesgos:
        lineas.append(f"- {f['id']} ({f['clasificacion']}) «{f['pregunta']}»: {f['riesgo']}")
    # Palabras sin coincidencia
    sin, ejemplos, jerga = palabras_sin_coincidencia(filas)
    lineas += ["", "## Palabras del banco sin palabra clave parecida en la base", "",
               "Palabras de 4+ letras (sin vacías) que no coinciden con ninguna palabra clave de conocimiento_p8.json "
               "ni con SINONIMOS, con la misma tolerancia de tipeo del buscador.", "",
               "| Palabra | Veces | Ejemplos |", "|---|---|---|"]
    for palabra, veces in sin.most_common(120):
        lineas.append(f"| {palabra} | {veces} | {' '.join(ejemplos[palabra])} |")
    lineas += ["", "### Jerga regional pedida", "", "| Término | ¿Coincide con alguna palabra clave? |", "|---|---|"]
    for termino, frases in jerga.items():
        lineas.append(f"| {termino} | {', '.join(frases) if frases else 'NO'} |")
    # Presupuesto de contexto
    lineas += ["", "## Presupuesto de contexto (Parte 4.4)", ""]
    sistema = tokens(cmod.SISTEMA)
    lineas += [f"Prompt fijo del conductor (SISTEMA): ~{sistema} tokens; estado/historial típico: ~{TOKENS_ESTADO_TIPICO}; "
               f"salida estimada: ~{TOKENS_SALIDA_ESTIMADOS}. Límite del plan: {getattr(settings, 'LLM_NUBE_TPM_MAX', 6500)} "
               "TPM (se usa el 90 %).", "",
               f"Entrada real por llamada con la configuración actual: ~{ENTRADA_REAL_ACTUAL} (punto medio de lo que "
               f"informa el plan); las otras suman la diferencia de DATOS × {CALIBRACION}.", "",
               "| Configuración | ACIERTO (R con entrada) | Correctas (todo el banco) | Tokens DATOS prom. | p95 | Entrada estimada por llamada | Llamadas/min por TPM |",
               "|---|---|---|---|---|---|---|"]
    con_entrada = [f for f in filas if f["grupo"] == "R" and f["entradas_esperadas"]]
    tpm = int(getattr(settings, "LLM_NUBE_TPM_MAX", 6500) or 6500) * 0.9
    actual = statistics.mean(int(f["tok_k2_220"]) for f in filas) if filas else 0
    for nombre, *_ in CONFIGURACIONES:
        clases = [f[f"sim_{nombre}"] for f in filas]
        aciertos = sum(1 for f in con_entrada if f[f"sim_{nombre}"] == "ACIERTO")
        correctas = sum(1 for c in clases if c in ("ACIERTO", "SIN_DATO_CORRECTO"))
        toks = sorted(int(f[f"tok_{nombre}"]) for f in filas)
        prom = statistics.mean(toks) if toks else 0
        p95 = toks[int(0.95 * (len(toks) - 1))] if toks else 0
        entrada = ENTRADA_REAL_ACTUAL + CALIBRACION * (prom - actual)
        lineas.append(f"| {nombre} | {_pct(aciertos, len(con_entrada))} | {_pct(correctas, total)} | {prom:.0f} | {p95} | "
                      f"~{entrada:.0f} | {tpm / (entrada + TOKENS_SALIDA_ESTIMADOS):.1f} |")
    recortadas = sum(1 for f in filas if f["recortada"])
    lineas += ["", f"Con el tope actual se recortó el primer texto en {recortadas} preguntas.", ""]
    lineas += ["### Tamaño de cada entrada aprobada (tokens aprox.)", "", "| Entrada | Tokens |", "|---|---|"]
    for entrada in conocimiento.entradas():
        if entrada.get("estado") == conocimiento.APROBADO:
            lineas.append(f"| {entrada['id']} | {tokens(conocimiento.texto_aprobado(entrada))} |")
    lineas += ["", f"Ficha de empresa fija: {tokens(FICHA_EMPRESA)} tokens.", ""]
    carpeta = Path(str(settings.CHATBOT_PATH))
    if not carpeta.is_absolute():
        carpeta = Path(settings.BASE_DIR) / carpeta
    documentos = sorted((carpeta / "data" / "documentos").glob("*.*"))
    if documentos:
        lineas += ["### Tamaño de cada documento fuente (tokens aprox.)", "", "| Documento | Tokens |", "|---|---|"]
        for ruta in documentos:
            lineas.append(f"| {ruta.name} | {tokens(ruta.read_text(encoding='utf-8'))} |")
    return "\n".join(lineas) + "\n"


# ---------------------------------------------------------------------------
# Modo nube
# ---------------------------------------------------------------------------
def verificar_nube() -> None:
    """Se niega si la nube no está elegida o configurada. Nunca muestra la clave."""
    from apps.chatbot.engine import llm_cliente
    if llm_cliente.proveedor() != llm_cliente.PROVEEDOR_NUBE:
        raise CommandError("Modo nube: LLM_PROVEEDOR debe ser «nube» (ahora es "
                           f"«{llm_cliente.proveedor()}»). No se corre nada.")
    motivo = llm_cliente.motivo_configuracion()
    if motivo == "sin_clave":
        raise CommandError("Modo nube: falta la clave (LLM_NUBE_CLAVE). No se corre nada.")
    if motivo:
        faltan = ", ".join(n for n in llm_cliente.faltantes_nube() if "CLAVE" not in n)
        raise CommandError(f"Modo nube: falta configuración ({faltan or motivo}). No se corre nada.")


def esperar_cupo(tokens_pregunta: int, dormir: Callable[[float], None] = time.sleep) -> Optional[str]:
    """Espera a que algún modelo tenga cupo por minuto. «agotado_hoy» si se
    acabó el cupo diario de todos; None si hay cupo."""
    from apps.chatbot.engine import presupuesto_nube
    esperado = 0.0
    while True:
        if presupuesto_nube.todos_agotados_hoy():
            return "agotado_hoy"
        modelos = presupuesto_nube.modelos() or [""]
        if any(presupuesto_nube.motivo_sin_cupo(m, tokens_pregunta) is None for m in modelos):
            return None
        if esperado >= ESPERA_MAX_CUPO_S:
            return None  # se intenta igual; el chat mismo respeta el cupo
        dormir(5.0)
        esperado += 5.0


def _ultimo_mensaje(session_id: str):
    from apps.chatbot.models import ChatMessage
    return (ChatMessage.objects.filter(session__session_id=session_id, role="assistant").order_by("-id").first())


def _rechazos(session_id: str) -> str:
    try:
        from apps.chatbot.engine import router
        from apps.chatbot.models import ChatSession
        sesion_db = ChatSession.objects.filter(session_id=session_id).first()
        if sesion_db is None:
            return ""
        capa = dict(router._cargar_sesion_fsm(sesion_db).capa or {})
        estado = capa.get("conductor") or {}
        motivos = [f"{r.get('tipo')}:{r.get('motivo')}" for r in estado.get("rechazos") or []]
        return " ".join(motivos)
    except Exception:
        return ""


def preguntar_nube(pregunta: str) -> dict:
    """Una conversación NUEVA por la API real del widget (modo conductor)."""
    from django.test import Client, override_settings
    from apps.chatbot.engine import circuito_modelo
    circuito_modelo.reiniciar()  # cada pregunta empieza sin el cortacircuitos de la anterior
    hosts = list(getattr(settings, "ALLOWED_HOSTS", []) or []) + ["testserver"]
    with override_settings(LLM_MODO="conductor", ALLOWED_HOSTS=hosts, CHATBOT_LIMITE_IP_MIN=10 ** 6,
                           CHATBOT_LIMITE_SESION_MIN=10 ** 6):
        inicio = time.monotonic()
        respuesta = Client().post("/chatbot/api/mensaje/", data=json.dumps({"message": pregunta}),
                                  content_type="application/json")
        latencia = int((time.monotonic() - inicio) * 1000)
    if respuesta.status_code != 200:
        return {"respuesta": f"(HTTP {respuesta.status_code})", "modelo": "", "latencia_ms": latencia,
                "origen": "", "motivo": f"http_{respuesta.status_code}", "rechazos_validador": "", "tokens_contados": ""}
    datos = respuesta.json()
    session_id = datos.get("session_id") or ""
    ultimo = _ultimo_mensaje(session_id) if session_id else None
    return {
        "respuesta": datos.get("reply") or "",
        "botones": " | ".join(o.get("label") or "" for o in datos.get("options") or []),
        "modelo": getattr(ultimo, "modelo_nube", "") or "",
        "latencia_ms": latencia,
        "origen": getattr(ultimo, "origen", "") or "",
        "motivo": getattr(ultimo, "motivo_descarte", "") or "",
        "rechazos_validador": _rechazos(session_id) if session_id else "",
        "tokens_contados": getattr(ultimo, "tokens_contados", "") or "",
    }


def _hay_que_reintentar(resultado: dict) -> bool:
    motivo = (resultado.get("motivo") or "").lower()
    return resultado.get("origen") == "respaldo" and any(m in motivo for m in MOTIVOS_REINTENTO)


# ---------------------------------------------------------------------------
# Archivos de salida
# ---------------------------------------------------------------------------
COLUMNAS_NUBE = ("id", "categoria", "grupo", "pregunta", "tipo_esperado", "hechos_clave", "entradas_recuperadas",
                 "respuesta", "botones", "modelo", "latencia_ms", "origen", "motivo", "rechazos_validador",
                 "tokens_contados", "intentos", "juicio")


def ids_existentes(ruta: Path) -> set:
    if not ruta.exists():
        return set()
    with ruta.open(encoding="utf-8-sig", newline="") as fh:
        return {f.get("id") for f in csv.DictReader(fh)}


def leer_csv(ruta: Path) -> list:
    with ruta.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def escribir_csv(ruta: Path, filas: list, columnas, agregar: bool = False) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    nuevo = not (agregar and ruta.exists())
    with ruta.open("w" if nuevo else "a", encoding="utf-8-sig" if nuevo else "utf-8", newline="") as fh:
        escritor = csv.DictWriter(fh, fieldnames=list(columnas), extrasaction="ignore")
        if nuevo:
            escritor.writeheader()
        escritor.writerows(filas)


def _celda(texto) -> str:
    return str(texto if texto is not None else "").replace("|", "/").replace("\n", " ")


def informe_nube(filas: list) -> str:
    total = len(filas)
    origenes = Counter(f.get("origen") or "-" for f in filas)
    latencias = [int(f["latencia_ms"]) for f in filas if str(f.get("latencia_ms", "")).isdigit()]
    lineas = ["# Corrida con la nube (modo conductor)", "", f"Preguntas: {total}.",
              "Origen de las respuestas: " + ", ".join(f"{k}={v}" for k, v in origenes.most_common()) + ".",
              (f"Latencia: mediana {statistics.median(latencias):.0f} ms, máx. {max(latencias)} ms." if latencias else ""),
              "", "La columna «juicio» queda vacía para la revisión manual (bien / incompleta / inventó / no respondió).",
              "", "| id | categoría | pregunta | entradas recuperadas | respuesta del chat | modelo | ms | origen/motivo | rechazos | juicio |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for f in filas:
        lineas.append("| " + " | ".join(_celda(x) for x in (
            f["id"], f["categoria"], f["pregunta"], f.get("entradas_recuperadas"), f.get("respuesta"), f.get("modelo"),
            f.get("latencia_ms"), f"{f.get('origen')}/{f.get('motivo') or '-'}", f.get("rechazos_validador"),
            f.get("juicio"))) + " |")
    return "\n".join(lineas) + "\n"


# ---------------------------------------------------------------------------
# Comando
# ---------------------------------------------------------------------------
class Command(BaseCommand):
    help = "Diagnóstico de la base de conocimiento con el banco de preguntas (recuperacion sin red | nube)."

    def add_arguments(self, parser):
        parser.add_argument("--modo", choices=("recuperacion", "nube"), default="recuperacion")
        parser.add_argument("--banco", default=str(BANCO_POR_DEFECTO))
        parser.add_argument("--max", type=int, default=0, help="Máximo de preguntas (0 = todas).")
        parser.add_argument("--categoria", default="", help="Solo esa categoría (o prefijo, p. ej. «remodelacion»).")
        parser.add_argument("--desde", default="", help="Empieza en este id; agrega al --salida sin repetir ids.")
        parser.add_argument("--salida", default="", help="Archivo .csv (el .md se escribe al lado).")
        parser.add_argument("--lote", type=int, default=0,
                            help="Recuperación: preguntas por lote, cada lote en un proceso aparte (0 = sin lotes).")
        parser.add_argument("--pausa", type=float, default=-1,
                            help="Nube: segundos mínimos entre preguntas (por defecto, calculado con TPM/RPM).")
        parser.add_argument("--tokens-pregunta", type=int, default=3000,
                            help="Nube: tokens estimados por pregunta (entrada + salida + reintento).")
        parser.add_argument("--reintentos", type=int, default=2, help="Nube: reintentos ante 429/plazo vencido.")
        parser.add_argument("--hijo", default="", help=argparse_oculto())

    # -- comunes ------------------------------------------------------------
    def _salida(self, opciones, modo: str) -> Path:
        if opciones["salida"]:
            ruta = Path(opciones["salida"])
            return ruta if ruta.suffix.lower() == ".csv" else ruta.with_suffix(".csv")
        return CARPETA_SALIDA / f"{modo}_{time.strftime('%Y%m%d_%H%M')}.csv"

    def handle(self, *args, **opciones):
        if opciones["modo"] == "recuperacion" or opciones["hijo"]:
            # Sin red: ni la nube ni Ollama (cualquier intento se corta aquí).
            from apps.core import guarda_red
            guarda_red.activar()
        if opciones["hijo"]:
            return self._hijo(opciones)
        filas = cargar_banco(Path(opciones["banco"]), opciones["categoria"], opciones["desde"], opciones["max"])
        if not filas:
            raise CommandError("No hay preguntas con esos filtros.")
        if opciones["modo"] == "nube":
            verificar_nube()
            return self._nube(filas, opciones)
        return self._recuperacion(filas, opciones)

    # -- recuperación -------------------------------------------------------
    def _recuperacion(self, filas: list, opciones) -> None:
        salida = self._salida(opciones, "recuperacion")
        agregar = bool(opciones["desde"])
        ya = ids_existentes(salida) if agregar else set()
        filas = [f for f in filas if f["id"] not in ya]
        inicio = time.monotonic()
        lotes = []
        if opciones["lote"] and opciones["lote"] < len(filas):
            resultados = []
            for n, desde in enumerate(range(0, len(filas), opciones["lote"]), 1):
                grupo = filas[desde:desde + opciones["lote"]]
                datos, estad = self._lote_en_proceso(opciones["banco"], grupo)
                estad["lote"] = n
                lotes.append(estad)
                resultados += datos
                self.stdout.write(f"Lote {n}: {estad['preguntas']} preguntas, {estad['segundos']} s, "
                                  f"memoria pico {estad.get('memoria_mb') or '—'} MB")
        else:
            t0 = time.monotonic()
            resultados = [evaluar_fila(f) for f in filas]
            lotes.append({"lote": 1, "preguntas": len(filas), "segundos": round(time.monotonic() - t0, 2),
                          "memoria_mb": memoria_pico_mb()})
        columnas = list(resultados[0].keys()) if resultados else ["id"]
        escribir_csv(salida, resultados, columnas, agregar=agregar)
        todas = leer_csv(salida)
        estadisticas = {"lotes": lotes, "segundos_total": round(time.monotonic() - inicio, 2)}
        salida.with_suffix(".md").write_text(informe_recuperacion(todas, estadisticas), encoding="utf-8")
        conteo = Counter(f["clasificacion"] for f in todas)
        self.stdout.write(self.style.SUCCESS(
            f"{len(todas)} preguntas -> {salida} (+ .md). " + ", ".join(f"{c}={conteo.get(c, 0)}" for c in CLASES)))

    def _lote_en_proceso(self, banco: str, grupo: list) -> tuple:
        """Corre un lote en un proceso hijo (manage.py probar_conocimiento --hijo)."""
        with tempfile.TemporaryDirectory() as carpeta:
            ids = Path(carpeta) / "ids.json"
            salida = Path(carpeta) / "salida.json"
            ids.write_text(json.dumps({"banco": banco, "ids": [f["id"] for f in grupo]}), encoding="utf-8")
            orden = [sys.executable, str(Path(settings.BASE_DIR) / "manage.py"), "probar_conocimiento",
                     "--hijo", f"{ids}|{salida}"]
            t0 = time.monotonic()
            entorno = {**os.environ, "CHATBOT_PRECARGAR": "0", "LLM_PROVEEDOR": "ninguno"}
            proceso = subprocess.run(orden, capture_output=True, text=True, encoding="utf-8", env=entorno)
            if proceso.returncode != 0 or not salida.exists():
                raise CommandError(f"El lote falló: {proceso.stderr[-800:]}")
            datos = json.loads(salida.read_text(encoding="utf-8"))
            datos["estadisticas"]["segundos_proceso"] = round(time.monotonic() - t0, 2)
            return datos["filas"], datos["estadisticas"]

    def _hijo(self, opciones) -> None:
        entrada, salida = opciones["hijo"].split("|", 1)
        pedido = json.loads(Path(entrada).read_text(encoding="utf-8"))
        quiero = set(pedido["ids"])
        filas = [f for f in cargar_banco(Path(pedido["banco"])) if f["id"] in quiero]
        t0 = time.monotonic()
        resultados = [evaluar_fila(f) for f in filas]
        estad = {"preguntas": len(resultados), "segundos": round(time.monotonic() - t0, 2),
                 "memoria_mb": memoria_pico_mb()}
        Path(salida).write_text(json.dumps({"filas": resultados, "estadisticas": estad}, ensure_ascii=False),
                                encoding="utf-8")

    # -- nube ---------------------------------------------------------------
    def _pausa_por_defecto(self, tokens_pregunta: int) -> float:
        tpm = float(getattr(settings, "LLM_NUBE_TPM_MAX", 6500) or 6500) * 0.9
        rpm = float(getattr(settings, "LLM_NUBE_RPM_MAX", 25) or 25)
        return round(max(60.0 * tokens_pregunta / tpm, 60.0 * 3 / rpm), 1)

    def _nube(self, filas: list, opciones, dormir: Callable[[float], None] = time.sleep) -> None:
        salida = self._salida(opciones, "nube")
        agregar = bool(opciones["desde"]) and salida.exists()
        ya = ids_existentes(salida) if agregar else set()
        filas = [f for f in filas if f["id"] not in ya]
        pausa = opciones["pausa"] if opciones["pausa"] >= 0 else self._pausa_por_defecto(opciones["tokens_pregunta"])
        self.stdout.write(f"Modo nube: {len(filas)} preguntas, pausa mínima {pausa} s entre preguntas.")
        if not agregar:
            escribir_csv(salida, [], COLUMNAS_NUBE)
        ultima = 0.0
        hechas = 0
        for indice, fila in enumerate(filas):
            if presupuesto_agotado(opciones["tokens_pregunta"], dormir):
                self._cortar(salida, fila["id"], "se agotó el cupo diario de la nube")
                break
            espera = pausa - (time.monotonic() - ultima)
            if ultima and espera > 0:
                dormir(espera)
            rec = recuperacion(fila["pregunta"])
            intentos = 0
            while True:
                intentos += 1
                try:
                    resultado = preguntar_nube(fila["pregunta"])
                except KeyboardInterrupt:
                    self._cortar(salida, fila["id"], "interrumpido")
                    raise
                if not _hay_que_reintentar(resultado) or intentos > opciones["reintentos"]:
                    break
                dormir(min(60.0 * intentos, 120.0))
            ultima = time.monotonic()
            escribir_csv(salida, [{
                **{k: fila.get(k, "") for k in ("id", "categoria", "grupo", "pregunta", "tipo_esperado", "hechos_clave")},
                "entradas_recuperadas": " ".join(rec["ids"]) or "-", **resultado, "intentos": intentos, "juicio": "",
            }], COLUMNAS_NUBE, agregar=True)
            hechas += 1
            self.stdout.write(f"[{indice + 1}/{len(filas)}] {fila['id']} {resultado['origen'] or '-'} "
                              f"{resultado['latencia_ms']} ms {resultado['modelo'] or ''}")
        todas = leer_csv(salida)
        salida.with_suffix(".md").write_text(informe_nube(todas), encoding="utf-8")
        self.stdout.write(self.style.SUCCESS(f"{hechas} preguntas nuevas; {len(todas)} en {salida} (+ .md)."))

    def _cortar(self, salida: Path, siguiente: str, motivo: str) -> None:
        self.stdout.write(self.style.WARNING(
            f"Corte: {motivo}. Para reanudar: python manage.py probar_conocimiento --modo nube "
            f"--desde {siguiente} --salida \"{salida}\""))


def presupuesto_agotado(tokens_pregunta: int, dormir: Callable[[float], None]) -> bool:
    return esperar_cupo(tokens_pregunta, dormir) == "agotado_hoy"


def argparse_oculto():
    import argparse
    return argparse.SUPPRESS
