# =============================================================================
# GUÍA DE MANTENIMIENTO — scripts/reproducir_conversaciones.py
# -----------------------------------------------------------------------------
# Reproduce las conversaciones reales de docs/evidencias/*.txt contra el motor
# REAL del chat (router.handle_message, el mismo que usa la vista), sin la
# interfaz web y sin guardar nada en la base de datos: cada conversación usa
# una sesión nueva en memoria (ChatSession sin guardar).
# - Formato de las evidencias: una conversación empieza en una línea
#   "Chat N ...", "Conversación N ..." o "Cotización N ..." (14 en total en
#   las dos evidencias); los mensajes del cliente son las
#   líneas "Cliente: ...". Lo demás (asistente, horas) se ignora.
# - Clics de botón: solo si el texto del cliente es IGUAL a la etiqueta de una
#   opción que el asistente mostró en el turno anterior; entonces se envía el
#   valor de esa opción (como hace el widget). Si no, va como texto escrito.
# - Salida: scripts/resultados/<carpeta>/NN_<archivo>_conv<M>.txt (una por
#   conversación: mensaje, respuesta, origen y duración) y resumen.txt.
# - Resumen: respuestas repetidas dos veces seguidas, menús mostrados después
#   de que el cliente describió su trabajo (detector propio de este script,
#   independiente del motor) y turnos de más de 3 s y de más de 10 s.
# - G26 (Parte 5b): también las violaciones de las invariantes I1–I4
#   (tests/guiones/motor.verificar_invariantes) en cada conversación.
# - CAPTURAS: conversaciones de capturas de pantalla que no están en
#   docs/evidencias (S1/S2 y «No, quiero hablar con el asesor», diciembre de
#   2026; la de la base de conocimiento; G27: captura_g27_c27). Se reproducen después de las 14 de las evidencias (--sin-capturas
#   las omite).
# - --falso: proveedor de nube FALSO (tests/guiones/motor.py), sin red: sirve
#   para revisar el flujo sin Ollama ni la nube.
# Uso (desde Web_p8, con LLM_PROVEEDOR=local y Ollama encendido):
#   $env:DJANGO_SETTINGS_MODULE="config.settings.development"
#   $env:DJANGO_SQLITE_PATH="...\db.mejoras.sqlite3"
#   python scripts/reproducir_conversaciones.py --salida base_antes_6A
#   python scripts/reproducir_conversaciones.py --falso --salida guiones_falso
# =============================================================================
import argparse
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")
os.environ.setdefault("LLM_PROVEEDOR", "local")

import django  # noqa: E402

django.setup()

from apps.chatbot.engine import router, traza_turno  # noqa: E402
from apps.chatbot.models import ChatSession  # noqa: E402

EVIDENCIAS = RAIZ / "docs" / "evidencias"
RESULTADOS = RAIZ / "scripts" / "resultados"
# "Chat 1", "Conversación 2" y "Cotización 8": cada encabezado abre una conversación.
INICIO_CONVERSACION = re.compile(r"^\s*(chat|conversaci[oó]n|cotizaci[oó]n)\s+\d+", re.IGNORECASE)
LINEA_CLIENTE = re.compile(r"^\s*cliente\s*:\s*(.*)$", re.IGNORECASE)

# Detector propio (no usa el motor) de "el cliente describió su trabajo":
# un sustantivo de obra o de espacio + intención o medidas.
_OBRA = re.compile(
    r"\b(meson\w*|pared\w*|muro\w*|bano\w*|piso\w*|cocina\w*|antejardin\w*|jardin\w*|reja\w*|techo\w*|"
    r"cielo\w*|pintar|pintura|interiores|casa|apartamento|apto|cuarto\w*|pieza\w*|habitacion\w*|"
    r"porcelanato|ceramica|enchape|fachada|puerta\w*|ventana\w*|closet\w*|cubierta\w*|teja\w*)\b")
_INTENCION = re.compile(
    r"\b(quiero|quisiera|necesito|cotiza\w*|hacer|arreglar|remodelar|cambiar|pintar|poner|instalar|"
    r"construir|propon\w*|tenia pensado|precio|cuanto)\b|\d")
_MENU_TEXTO = re.compile(
    r"cu[aá]l de estos servicios|elige la opci[oó]n|dentro de \"|te dejo los m[aá]s comunes|"
    r"elige una de las opciones|qu[eé] tipo de proyecto tienes en mente", re.IGNORECASE)
_PIDE_LISTA = re.compile(r"\b(lista|ver (los )?servicios|que servicios|opciones)\b")
# Mensajes escritos que piden moverse por el menú (no cuentan como "menú sin pedirlo").
_NAVEGA = re.compile(
    r"^(<- ?|← ?)?volver\b|\b(otro servicio|agregar|ver mas|pisos, paredes y pintura|bano o cocina completos|"
    r"plomeria o electricidad|puertas, ventanas o muebles|fachada|construccion nueva)\b")


def _norm(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", (texto or "").lower())
    return "".join(c for c in texto if not unicodedata.combining(c))


def describe_trabajo(texto: str) -> bool:
    n = _norm(texto)
    return bool(_OBRA.search(n) and _INTENCION.search(n))


def es_menu(reply: str, opciones: list) -> bool:
    utiles = [o for o in opciones or [] if not str(o.get("value", "")).startswith("__volver")
              and "volver" not in _norm(o.get("label", ""))]
    return len(utiles) >= 5 or bool(_MENU_TEXTO.search(reply or ""))


CAPTURAS = [
    # S1/S2: «asesor» mostraba la burbuja gris de cambio de motor y «No, ahora
    # mismo…» se tomaba como «No acepto» con un WhatsApp de relleno.
    ("captura_S1_S2", 1, ["Quiero hablar con un asesor", "No, ahora mismo quiero tener ese contacto aquí",
                          "¿y mientras tanto me puedes decir cuánto cuesta pintar una pared?"]),
    ("captura_no_quiero_asesor", 1, ["Quiero hablar con un asesor", "No, quiero hablar con el asesor", "Acepto",
                                     "Ana Gómez", "3105551234"]),
    # Conversación con el modelo local (diciembre de 2026): F1 a F4.
    ("captura_conocimiento_local", 1, [
        "Quiero hablar con un asesor", "Prefiero contarte aquí",
        "Es que tengo una idea de obra, aún cruda y quisiera ver si ustedes me pueden prestar ese servicio",
        "Solo prestan sus servicios en Popaán?", "y en Timbío tambien?"]),
    # G24 (dic-2026): el modelo local agotó 12 s en cada turno no limpio (D1 a D5).
    ("captura_g24_mensaje_previo", 1, [
        "quiero cotizar", "plomeria_electricidad", "13a", "__seguimos__",
        "Más o menos cuanto presupuesto me llevará hacer una remodelacion de mi casa de dos pisos, las paredes",
        "No entiendo bien tu mensaje", "Ese mensaje está mal redactado?",
        "QUiero que me expliques bien lo que me dijiste del presupuesto, para mi casa de dos pisos",
        "¿y hacen trabajos en Timbío?", "¿cuánto se demoran?", "¿dan garantía?"]),
    # Preguntas de la empresa (aprobadas y por confirmar), con errores de tipeo.
    ("captura_preguntas_empresa", 1, [
        "hola", "trabajan en el campo?", "y me cobran el transporte si es en una vereda lejos de la ciudad?",
        "¿hasta qué hora atienden?", "¿qué formas de pago manejan?", "cuanto cobran x una visita?",
        "¿son una empresa seria?", "kiero remodelar mi baño"]),
    # G25 (dic-2026): el modelo local venció el plazo, se abrió el
    # cortacircuitos, apareció un «baño» inventado, se perdió la pintura y
    # las quejas repetían la misma pregunta.
    ("captura_g25_reparacion", 1, [
        "Hola", "como estas?", "Tengo una idea", "Pintar las paredes de mi casa", "ok",
        "Quiero hablar con un asesor", "Prefiero contarte aquí",
        "Quisiera saber si ustedes hacen varios servicios o solo uno y el tema de cotización cómo se maneja?",
        "No te hablé de ningún baño", "ok", "Nada que ver", "No me entiendes", "Ya te lo dije",
        "No me entiendes", "Nada que ver"]),
    # G27 (dic-2026): modelo local agotando el plazo; «esstimado», medidas por
    # superficie, «Pintarlas» y tres «no sé qué es eso» seguidos.
    ("captura_g27_c27", 1, [
        "Quiero a un asesor", "Prefiero contarte aquí",
        "Tengo una casa de dos pisos y quiero pintarla, por cuanto me saldría eso?", "Dame un esstimado",
        "O sea, ustedes no me dan precios aquí?",
        "Pues es una casa de dos pisos, las paredes miden de alto 4 metros y de ancho unos 15 metros, también "
        "quisiera la fachada que es de unos 8 metros de alto y 15 de ancho aprox",
        "Pintarlas", "Explícame cada opción por favor", "No sé que es eso de las opciones",
        "No puedo responder porque te digo que no sé que significa todo eso"]),
]


def leer_conversaciones() -> list:
    """[(archivo, número, [mensajes del cliente])] de todos los .txt."""
    conversaciones = []
    for archivo in sorted(EVIDENCIAS.glob("*.txt")):
        actual, numero = None, 0
        for linea in archivo.read_text(encoding="utf-8").splitlines():
            if INICIO_CONVERSACION.match(linea):
                numero += 1
                actual = []
                conversaciones.append((archivo.stem, numero, actual))
                continue
            m = LINEA_CLIENTE.match(linea)
            if m and actual is not None and m.group(1).strip():
                actual.append(m.group(1).strip())
    return conversaciones


def reproducir(mensajes: list) -> list:
    """Envía los mensajes al motor real con una sesión nueva sin guardar."""
    session = ChatSession(mode="intake", intake_state={})
    opciones_previas, turnos = [], []
    for texto in mensajes:
        enviado, clic = texto, False
        for opcion in opciones_previas or []:
            if (opcion.get("label") or "").strip() == texto:
                enviado, clic = opcion.get("value") or texto, True
                break
        traza = traza_turno.iniciar()
        inicio = time.monotonic()
        try:
            resultado = router.handle_message(session, enviado)
            error = ""
        except Exception as exc:  # se registra y se sigue con la conversación
            resultado, error = {"reply": f"[ERROR {type(exc).__name__}: {exc}]", "options": None}, "error"
        finally:
            origen = traza_turno.terminar(traza)
        duracion = int((time.monotonic() - inicio) * 1000)
        opciones_previas = resultado.get("options") or []
        turnos.append({"cliente": texto, "clic": clic, "reply": resultado.get("reply") or "",
                       "opciones": opciones_previas, "origen": error or origen, "ms": duracion,
                       "botones": [o.get("label") for o in opciones_previas], **_estado_ficha(session)})
    return turnos


def _estado_ficha(session) -> dict:
    """Para las invariantes: ¿hay trabajo en curso? ¿se puede ofrecer persona?"""
    from apps.chatbot.engine import siguiente_pregunta
    try:
        sesion = router._cargar_sesion_fsm(session)
        capa = dict(sesion.capa or {})
        from apps.chatbot.engine import invariantes
        return {"trabajo_en_curso": siguiente_pregunta.trabajo_anotado(sesion, capa),
                "en_ficha": invariantes._contexto_ficha(sesion), "decision": dict(capa.get("decision") or {}),
                "pendiente_tipo": (sesion.pregunta_pendiente or {}).get("tipo"),
                "persona_bloqueada": bool(capa.get("pidio_persona") or capa.get("rechazo_persona")
                                          or sesion.finalizada)}
    except Exception:
        return {}


def analizar(turnos: list) -> dict:
    """Métricas de una conversación.

    menus: la métrica de siempre (cualquier menú después de que describió su
    trabajo, salvo si pidió la lista). sin_pedir: más estricta, solo menús en
    respuesta a algo que ESCRIBIÓ y que no era moverse por el menú (un clic o
    "Volver" que muestra opciones no es un menú impuesto)."""
    from tests.guiones.motor import verificar_invariantes
    repetidas, menus, lentos3, lentos10, sin_pedir, invariantes = [], [], [], [], [], []
    describio = False
    for i, t in enumerate(turnos, 1):
        invariantes += verificar_invariantes([{**x, "botones": x.get("botones") or [
            o.get("label") for o in x.get("opciones") or []]} for x in turnos[:i]])
        norm = _norm(t["cliente"])
        if (describio or describe_trabajo(t["cliente"])) and not t["clic"] and es_menu(t["reply"], t["opciones"]) \
                and not _PIDE_LISTA.search(norm) and not _NAVEGA.search(norm):
            sin_pedir.append(i)
        if i > 1 and t["reply"] == turnos[i - 2]["reply"]:
            repetidas.append(i)
        pidio_lista = bool(_PIDE_LISTA.search(_norm(t["cliente"])))
        if describio and es_menu(t["reply"], t["opciones"]) and not pidio_lista:
            menus.append(i)
        if not t["clic"] and describe_trabajo(t["cliente"]):
            describio = True
            if es_menu(t["reply"], t["opciones"]) and i not in menus:
                menus.append(i)
        if t["ms"] > 3000:
            lentos3.append(i)
        if t["ms"] > 10000:
            lentos10.append(i)
    return {"repetidas": repetidas, "menus": menus, "lentos3": lentos3, "lentos10": lentos10,
            "sin_pedir": sin_pedir, "invariantes": invariantes}


_TURNO = re.compile(r"^\[(\d+)\] Cliente( \(clic\))?: (.*)$")
_CABEZA = re.compile(r"^    Asistente \(([^,]+), (\d+) ms\):$")


def leer_resultado(archivo: Path) -> list:
    """Los turnos de un .txt ya escrito (para recalcular las métricas)."""
    turnos, actual = [], None
    for linea in archivo.read_text(encoding="utf-8").splitlines():
        m = _TURNO.match(linea)
        if m:
            actual = {"cliente": m.group(3), "clic": bool(m.group(2)), "reply": "", "opciones": [],
                      "origen": "", "ms": 0}
            turnos.append(actual)
            continue
        if actual is None:
            continue
        m = _CABEZA.match(linea)
        if m:
            actual["origen"], actual["ms"] = m.group(1), int(m.group(2))
        elif linea.startswith("    Opciones: "):
            actual["opciones"] = [{"label": x, "value": x} for x in linea[14:].split(" | ")]
        elif linea.startswith("      "):
            actual["reply"] += ("\n" if actual["reply"] else "") + linea[6:]
    return turnos


def escribir(carpeta: Path, nombre: str, turnos: list, analisis: dict) -> None:
    lineas = [f"Conversación {nombre}", "=" * 70, ""]
    for i, t in enumerate(turnos, 1):
        marca = " (clic)" if t["clic"] else ""
        lineas.append(f"[{i}] Cliente{marca}: {t['cliente']}")
        lineas.append(f"    Asistente ({t['origen']}, {t['ms']} ms):")
        lineas += ["      " + l for l in t["reply"].splitlines()]
        if t["opciones"]:
            lineas.append("    Opciones: " + " | ".join(o.get("label", "") for o in t["opciones"]))
        lineas.append("")
    lineas.append(f"Repetidas: {analisis['repetidas']}  Menús tras describir: {analisis['menus']}  "
                  f"Menús sin pedirlos: {analisis['sin_pedir']}  "
                  f">3 s: {analisis['lentos3']}  >10 s: {analisis['lentos10']}")
    (carpeta / f"{nombre}.txt").write_text("\n".join(lineas) + "\n", encoding="utf-8")


def _proveedor_falso(nombre: str = "nube_falsa") -> None:
    """Deja puesto el proveedor falso de los guiones durante toda la corrida
    (nube_falsa, local_lento: el modelo local agota el plazo, o ninguno)."""
    from tests.guiones import motor
    _proveedor_falso.contexto = motor.entorno(nombre)
    _proveedor_falso.contexto.__enter__()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--salida", default=time.strftime("reproduccion_%Y%m%d-%H%M%S"))
    parser.add_argument("--falso", action="store_true",
                        help="Proveedor de nube falso (sin red), el de tests/guiones/motor.py.")
    parser.add_argument("--proveedor-falso", default="nube_falsa", choices=("nube_falsa", "local_lento", "local_vence_2", "ninguno"),
                        help="Con --falso: cuál (local_lento = el modelo local agota el plazo en cada llamada).")
    parser.add_argument("--sin-capturas", action="store_true", help="Solo las 14 conversaciones de las evidencias.")
    parser.add_argument("--reanalizar", action="store_true",
                        help="No corre el motor: recalcula las métricas de los .txt de --salida "
                             "(sirve para comparar con una corrida anterior con el mismo detector).")
    args = parser.parse_args()
    carpeta = RESULTADOS / args.salida
    carpeta.mkdir(parents=True, exist_ok=True)
    total = {"repetidas": 0, "menus": 0, "sin_pedir": 0, "lentos3": 0, "lentos10": 0, "turnos": 0, "invariantes": 0}
    filas = []
    por_invariante = {}
    if args.reanalizar:
        lote = [(f.stem, None) for f in sorted(carpeta.glob("[0-9][0-9]_*.txt"))]
    else:
        todas = leer_conversaciones() + ([] if args.sin_capturas else CAPTURAS)
        lote = [(f"{n:02d}_{archivo}_conv{numero}", mensajes)
                for n, (archivo, numero, mensajes) in enumerate(todas, 1)]
    if args.falso and not args.reanalizar:
        _proveedor_falso(args.proveedor_falso)
    for nombre, mensajes in lote:
        if mensajes is None:
            turnos = leer_resultado(carpeta / f"{nombre}.txt")
        else:
            print(f"→ {nombre} ({len(mensajes)} mensajes)", flush=True)
            turnos = reproducir(mensajes)
        analisis = analizar(turnos)
        if mensajes is not None:
            escribir(carpeta, nombre, turnos, analisis)
        total["turnos"] += len(turnos)
        for clave in ("repetidas", "menus", "sin_pedir", "lentos3", "lentos10", "invariantes"):
            total[clave] += len(analisis[clave])
        for violacion in analisis["invariantes"]:  # G27: conteo por invariante («I2 turno 7: ...»)
            tipo = str(violacion).split(" ", 1)[0]
            por_invariante[tipo] = por_invariante.get(tipo, 0) + 1
        filas.append(f"{nombre:<45} turnos={len(turnos):>3}  repetidas={analisis['repetidas']}  "
                     f"menus_tras_describir={analisis['menus']}  sin_pedir={analisis['sin_pedir']}  "
                     f">3s={analisis['lentos3']}  >10s={analisis['lentos10']}"
                     + (f"  INVARIANTES={analisis['invariantes']}" if analisis["invariantes"] else ""))
    proveedor = f"falso: {args.proveedor_falso} (sin red)" if args.falso else os.environ.get("LLM_PROVEEDOR", "")
    resumen = (["Resumen (LLM_PROVEEDOR=" + proveedor + ")", ""] + filas + [
        "", f"Turnos: {total['turnos']}", f"Respuestas repetidas dos veces seguidas: {total['repetidas']}",
        f"Menús mostrados después de que el cliente describió su trabajo: {total['menus']}",
        f"Menús sin pedirlos (respuesta a algo escrito que no era moverse por el menú): {total['sin_pedir']}",
        f"Turnos de más de 3 s: {total['lentos3']}", f"Turnos de más de 10 s: {total['lentos10']}",
        f"Violaciones de las invariantes I1–I4: {total['invariantes']}",
        "  por invariante: " + (", ".join(f"{k}={por_invariante.get(k, 0)}" for k in ("I1", "I2", "I3", "I4")))])
    (carpeta / ("resumen_reanalizado.txt" if args.reanalizar else "resumen.txt")).write_text(
        "\n".join(resumen) + "\n", encoding="utf-8")
    print("\n".join(resumen))
    print(f"\nResultados en {carpeta}")
    if getattr(_proveedor_falso, "contexto", None) is not None:
        _proveedor_falso.contexto.__exit__(None, None, None)


if __name__ == "__main__":
    main()
