# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/management/commands/probar_caminos.py
# -----------------------------------------------------------------------------
# N23 (5.3): reproduce la batería de caminos (tests/guiones/caminos/
# escenarios.py) contra el proveedor CONFIGURADO, por la API real del widget
# (modo conductor), y guarda por turno: respuesta, proveedor, latencia, las
# afirmaciones cumplidas o fallidas y una columna «juicio» vacía (revisión a
# mano). CSV + Markdown al lado.
# - Proveedor «nube»: solo si lo corre el desarrollador. Se niega sin
#   proveedor ni clave (probar_conocimiento.verificar_nube); nunca imprime ni
#   guarda la clave. Mismos topes y pausas que probar_conocimiento: espera el
#   cupo por minuto, pausa entre turnos y se corta si se agotó el cupo diario
#   (dice con qué --desde reanudar).
# - Proveedor «local» u «ninguno»: corre igual (sin la nube).
# - Cada camino corre dentro de una transacción que se deshace al final: no
#   deja solicitudes, citas ni conversaciones en la base.
# - Las llamadas al modelo del conductor se cuentan envolviendo el cliente
#   del conductor (conductor_modelo._cliente); con un cliente ya fijado (las
#   pruebas, conductor_falso) se cuenta ese.
# - N24: --pausa S (segundos entre turnos con llamada) se respeta con
#   cualquier proveedor si se pasa; sin pasarla, solo la nube tiene pausa
#   (la de probar_conocimiento). --max N y --desde cN recortan la batería.
# - N24: estimación de tokens por turno y por camino (columna
#   tokens_estimados y tabla en el .md): caracteres enviados al modelo del
#   conductor (sistema + usuario) más los recibidos, entre CARACTERES_TOKEN.
#   Es aproximada y solo cuenta el modelo del conductor.
# - N31: columna «modelo_usado» (.csv y .md): quién respondió cada turno que
#   llamó al modelo (Groq + modelo, Gemini + modelo, local o «respaldo de
#   reglas»), leído de ChatMessage.llamadas_modelo; y «Resumen por proveedor»
#   en el .md (turnos, fallos, p50 y p95 de ms). Nunca muestra claves.
# Uso: python manage.py probar_caminos [--solo c01,c03] [--max N] [--desde c10]
#      [--pausa S] [--salida archivo.csv]
# Probar: python manage.py test apps.chatbot.test_probar_caminos --parallel 1
# =============================================================================
"""Batería de caminos contra el proveedor configurado (N23)."""

import time
from collections import Counter
from pathlib import Path
from typing import Callable

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.chatbot.management.commands import probar_conocimiento as pc

CARPETA_SALIDA = Path(settings.BASE_DIR) / "resultados" / "caminos"
COLUMNAS = ("camino", "titulo", "turno", "cliente", "respuesta", "botones", "proveedor", "modelo", "modelo_usado",
            "origen", "motivo", "latencia_ms", "llamadas_modelo", "tokens_estimados", "afirmaciones", "fallas",
            "juicio")
# N31: nombre de cada proveedor de la cadena (conductor_modelo / llm_cliente).
NOMBRES_PROVEEDOR = {"nube": "Groq", "nube2": "Gemini", "local": "local"}
RESPALDO_REGLAS = "respaldo de reglas"
TOKENS_TURNO = 2500  # entrada + salida típica de una llamada del conductor
CARACTERES_TOKEN = 4  # aproximación para español (estimación, no conteo exacto)


def estimar_tokens(caracteres: int) -> int:
    return -(-int(caracteres) // CARACTERES_TOKEN) if caracteres else 0


def cargar_caminos(solo: str = "", desde: str = "", maximo: int = 0) -> list:
    try:
        from tests.guiones.caminos.escenarios import CAMINOS
    except ImportError as exc:  # el paquete tests no viaja a producción
        raise CommandError(f"No encontré la batería de caminos (tests/guiones/caminos): {exc}")
    caminos = list(CAMINOS)
    if desde:
        indices = [i for i, c in enumerate(caminos) if c["id"] == desde]
        if not indices:
            raise CommandError(f"--desde {desde}: ese camino no existe.")
        caminos = caminos[indices[0]:]
    if solo:
        pedidos = {x.strip() for x in solo.split(",") if x.strip()}
        caminos = [c for c in caminos if c["id"] in pedidos]
    return caminos[:maximo] if maximo else caminos


class _Contador:
    """Envuelve el cliente del modelo del conductor y cuenta las llamadas."""

    def __init__(self):
        from apps.chatbot.engine import conductor_modelo
        self.modulo = conductor_modelo
        self.previo = conductor_modelo._cliente[0]
        self.llamadas = 0
        self.caracteres = 0  # N24: enviados + recibidos, para estimar tokens

    def __call__(self, *args, **kwargs):
        self.llamadas += 1
        sistema = kwargs.get("sistema", args[0] if args else "")
        usuario = kwargs.get("usuario", args[1] if len(args) > 1 else "")
        self.caracteres += len(str(sistema or "")) + len(str(usuario or ""))
        salida = (self.previo or self.modulo._llamada_real)(*args, **kwargs)
        self.caracteres += len(str(salida or ""))
        return salida

    def __enter__(self):
        self.modulo._cliente[0] = self
        return self

    def __exit__(self, *exc):
        self.modulo._cliente[0] = self.previo


def verificar_proveedor() -> str:
    """El proveedor a usar. Con «nube» se niega si falta configuración o la
    clave (sin mostrarla). Con un cliente fijado (pruebas): «simulado»."""
    from apps.chatbot.engine import conductor_modelo, llm_cliente
    if conductor_modelo.cliente_fijado():
        return "simulado"
    elegido = llm_cliente.proveedor()
    if elegido == llm_cliente.PROVEEDOR_NUBE:
        pc.verificar_nube()
    return elegido


def modelo_usado(turno: dict) -> str:
    """N31: quién respondió un turno que llamó al modelo: «Groq openai/gpt-oss-20b»,
    «Gemini gemini-3.5-flash-lite», «local» o «respaldo de reglas» (ninguna
    llamada salió bien). Vacío si el turno no llamó al modelo. Nunca claves."""
    if not turno.get("conductor"):
        return ""
    buenas = [ll for ll in turno.get("llamadas") or [] if ll.get("resultado") == "ok"]
    if not buenas:
        return RESPALDO_REGLAS
    ultima = buenas[-1]
    nombre = NOMBRES_PROVEEDOR.get(str(ultima.get("proveedor")), str(ultima.get("proveedor") or "?"))
    modelo = str(ultima.get("modelo") or "")
    return f"{nombre} {modelo}".strip()


def _percentil(valores: list, p: float) -> int:
    orden = sorted(valores)
    if not orden:
        return 0
    return int(orden[min(len(orden) - 1, max(0, round(p * (len(orden) - 1))))])


def resumen_proveedores(filas: list) -> list:
    """N31: por proveedor (y modelo): turnos que respondió, fallos (turnos del
    camino con una afirmación fallida) y p50 / p95 de la latencia del turno."""
    grupos = {}
    for f in filas:
        usado = f.get("modelo_usado") or ""
        if f.get("turno") == "final" or not usado:
            continue
        g = grupos.setdefault(usado, {"turnos": 0, "fallos": 0, "ms": []})
        g["turnos"] += 1
        g["fallos"] += 1 if f.get("fallas") else 0
        if str(f.get("latencia_ms", "")).isdigit():
            g["ms"].append(int(f["latencia_ms"]))
    if not grupos:
        return []
    lineas = ["## Resumen por proveedor", "",
              "Turnos que llamaron al modelo, según quién respondió (sin claves).", "",
              "| modelo usado | turnos | fallos | p50 ms | p95 ms |", "|---|---|---|---|---|"]
    for usado, g in sorted(grupos.items(), key=lambda x: -x[1]["turnos"]):
        lineas.append("| " + " | ".join(pc._celda(x) for x in (
            usado, g["turnos"], g["fallos"], _percentil(g["ms"], 0.5), _percentil(g["ms"], 0.95))) + " |")
    return lineas + [""]


def informe(filas: list, proveedor: str) -> str:
    finales = [f for f in filas if f["turno"] == "final"]
    con_fallas = sorted({f["camino"] for f in filas if f.get("fallas")})
    latencias = [int(f["latencia_ms"]) for f in filas if str(f.get("latencia_ms", "")).isdigit()]
    origenes = Counter(f.get("origen") or "-" for f in filas if f["turno"] != "final")
    lineas = ["# Batería de caminos (modo conductor)", "",
              f"Proveedor: {proveedor}. Caminos: {len(finales)}. Con alguna afirmación fallida: {len(con_fallas)}"
              + (f" ({', '.join(con_fallas)})." if con_fallas else "."),
              "Origen de las respuestas: " + ", ".join(f"{k}={v}" for k, v in origenes.most_common()) + ".",
              (f"Latencia por turno: mediana {sorted(latencias)[len(latencias) // 2]} ms, máx. {max(latencias)} ms."
               if latencias else ""), "",
              "La columna «juicio» queda vacía para la revisión manual (bien / raro / mal).", "",
              *resumen_proveedores(filas),
              *tabla_tokens(finales),
              "| camino | turno | cliente | respuesta | proveedor | modelo_usado | ms | modelo | afirmaciones | juicio |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for f in filas:
        estado = "ok" if not f.get("fallas") else f"FALLA: {f['fallas']}"
        lineas.append("| " + " | ".join(pc._celda(x) for x in (
            f["camino"], f["turno"], f["cliente"], f["respuesta"], f"{f['proveedor']}/{f['origen'] or '-'}",
            f.get("modelo_usado") or "", f["latencia_ms"], f["llamadas_modelo"], estado, f["juicio"])) + " |")
    return "\n".join(lineas) + "\n"


def tabla_tokens(finales: list) -> list:
    """N24: tokens estimados por camino (aprox.: caracteres / CARACTERES_TOKEN)."""
    if not finales:
        return []
    filas = ["## Tokens estimados por camino", "",
             f"Estimación aproximada (caracteres enviados y recibidos del modelo del conductor / "
             f"{CARACTERES_TOKEN}); no es el conteo del proveedor.", "",
             "| camino | título | llamadas | tokens estimados |", "|---|---|---|---|"]
    total = 0
    for f in finales:
        tokens = int(f.get("tokens_estimados") or 0)
        total += tokens
        filas.append("| " + " | ".join(pc._celda(x) for x in (
            f["camino"], f["titulo"], f["llamadas_modelo"], tokens)) + " |")
    filas += [f"| **total** | | | **{total}** |", ""]
    return filas


class Command(BaseCommand):
    help = "Reproduce la batería de caminos contra el proveedor configurado (CSV + Markdown por turno)."

    def add_arguments(self, parser):
        parser.add_argument("--solo", default="", help="Solo estos caminos (ids separados por coma).")
        parser.add_argument("--desde", default="", help="Empieza en este camino; agrega al --salida existente.")
        parser.add_argument("--max", type=int, default=0, help="Máximo de caminos (0 = todos).")
        parser.add_argument("--pausa", type=float, default=-1.0,
                            help="Segundos mínimos entre turnos con modelo (por defecto, según el cupo de la nube).")
        parser.add_argument("--salida", default="", help="Archivo .csv (el .md queda al lado).")

    def handle(self, *args, **opciones):
        proveedor = verificar_proveedor()
        caminos = cargar_caminos(opciones["solo"], opciones["desde"], opciones["max"])
        if not caminos:
            raise CommandError("No hay caminos para correr con esos filtros.")
        salida = Path(opciones["salida"]) if opciones["salida"] else (
            CARPETA_SALIDA / f"caminos_{time.strftime('%Y%m%d_%H%M%S')}.csv")
        agregar = bool(opciones["desde"]) and salida.exists()
        if not agregar:
            pc.escribir_csv(salida, [], COLUMNAS)
        if opciones["pausa"] >= 0:
            pausa = opciones["pausa"]  # N24: si se pasa, vale para cualquier proveedor
        else:
            pausa = self._pausa_por_defecto() if proveedor == "nube" else 0.0
        self.stdout.write(f"Proveedor: {proveedor}. {len(caminos)} caminos; pausa mínima {pausa} s entre turnos.")
        for indice, camino in enumerate(caminos):
            if proveedor == "nube" and pc.presupuesto_agotado(TOKENS_TURNO, time.sleep):
                self._cortar(salida, camino["id"], "se agotó el cupo diario de la nube")
                break
            try:
                filas = self.correr_camino(camino, proveedor, pausa)
            except KeyboardInterrupt:
                self._cortar(salida, camino["id"], "interrumpido")
                raise
            pc.escribir_csv(salida, filas, COLUMNAS, agregar=True)
            fallas = filas[-1]["fallas"]
            self.stdout.write(f"[{indice + 1}/{len(caminos)}] {camino['id']} "
                              + ("ok" if not any(f["fallas"] for f in filas) else "con fallas")
                              + (f" — {fallas}" if fallas else ""))
        todas = pc.leer_csv(salida)
        salida.with_suffix(".md").write_text(informe(todas, proveedor), encoding="utf-8")
        self.stdout.write(self.style.SUCCESS(f"{len(todas)} filas en {salida} (+ .md)."))

    def _pausa_por_defecto(self) -> float:
        return pc.Command()._pausa_por_defecto(TOKENS_TURNO)

    def correr_camino(self, camino: dict, proveedor: str, pausa: float,
                      dormir: Callable[[float], None] = time.sleep) -> list:
        """Un camino, en una transacción que se deshace. Filas por turno + «final»."""
        from django.test import Client, override_settings
        from apps.chatbot.engine import circuito_modelo
        from tests.guiones.caminos import motor_caminos as mc
        circuito_modelo.reiniciar()
        hosts = list(getattr(settings, "ALLOWED_HOSTS", []) or []) + ["testserver"]
        filas, ultima = [], 0.0
        with override_settings(LLM_MODO="conductor", ALLOWED_HOSTS=hosts, CHATBOT_LIMITE_IP_MIN=10 ** 6,
                               CHATBOT_LIMITE_SESION_MIN=10 ** 6), _Contador() as contador, transaction.atomic():
            conv = mc.Conversador(Client(), contador=lambda: contador.llamadas)
            caracteres = 0
            for mensaje in mc.expandir(camino["mensajes"]):
                if mensaje.startswith("<") and mensaje != mc.VISITA:
                    self._marcador(mensaje, conv)
                    continue
                espera = pausa - (time.monotonic() - ultima)
                if pausa and ultima and espera > 0:
                    dormir(espera)
                turno = conv.di(mensaje)
                if turno["conductor"]:
                    ultima = time.monotonic()
                fallas = mc.revisar_turno(conv.turnos, len(conv.turnos) - 1)
                filas.append(self._fila(camino, len(conv.turnos), turno, proveedor, fallas,
                                        estimar_tokens(contador.caracteres - caracteres)))
                caracteres = contador.caracteres
            finales = mc.revisar_final(camino.get("espera") or {}, conv)
            filas.append({"camino": camino["id"], "titulo": camino["titulo"], "turno": "final", "cliente": "",
                          "respuesta": "", "botones": "", "proveedor": proveedor, "modelo": "",
                          "modelo_usado": "", "origen": "",
                          "motivo": "", "latencia_ms": "", "llamadas_modelo": contador.llamadas,
                          "tokens_estimados": estimar_tokens(contador.caracteres),
                          "afirmaciones": "espera del camino", "fallas": " | ".join(finales), "juicio": ""})
            transaction.set_rollback(True)  # nada queda en la base
        return filas

    @staticmethod
    def _marcador(mensaje: str, conv) -> None:
        if mensaje == "<REVISADA>" and conv.solicitud() is not None:
            from apps.requests_mgmt.eventos import registrar_evento
            from apps.requests_mgmt.models import EventoSolicitud
            registrar_evento(conv.solicitud(), EventoSolicitud.Tipo.REVISADA, detalle="probar_caminos")

    @staticmethod
    def _fila(camino: dict, numero: int, turno: dict, proveedor: str, fallas: list, tokens: int = 0) -> dict:
        return {"camino": camino["id"], "titulo": camino["titulo"], "turno": numero, "cliente": turno["cliente"],
                "respuesta": turno["reply"], "botones": " | ".join(b or "" for b in turno["botones"]),
                "proveedor": proveedor, "modelo": turno["modelo"], "modelo_usado": modelo_usado(turno),
                "origen": turno["origen"],
                "motivo": turno["motivo"], "latencia_ms": turno["latencia_ms"], "llamadas_modelo": turno["conductor"],
                "tokens_estimados": tokens,
                "afirmaciones": "sin promesas, sin saludo a mitad, sin pregunta repetida, sin modelo tras el envío",
                "fallas": " | ".join(fallas), "juicio": ""}

    def _cortar(self, salida: Path, siguiente: str, motivo: str) -> None:
        self.stdout.write(self.style.WARNING(
            f"Corte: {motivo}. Para reanudar: python manage.py probar_caminos --desde {siguiente} "
            f"--salida \"{salida}\""))
