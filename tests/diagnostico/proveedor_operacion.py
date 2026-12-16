# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/diagnostico/proveedor_operacion.py
# -----------------------------------------------------------------------------
# Proveedor de comprensión «operacion» para medir_comprension.py: cada frase
# del banco es el PRIMER mensaje de una conversación nueva del widget en modo
# conductor, por el mismo camino que un turno real:
#   POST /chatbot/api/sesion/nueva/  (el widget abre la sesión antes)
#   POST /chatbot/api/mensaje/ {message, display, session_id}
# y dentro de la vista: reglas de la lista cerrada -> conductor (modelo en la
# nube) -> validador -> red de seguridad (entendimiento y reglas de siempre).
# Variables del piloto: las de operacion/start_piloto.ps1, leídas con
# proveedor_conductor.preparar_entorno (no se copia ninguna clave a archivos).
# Base en memoria (medir_comprension): no toca la base del piloto.
#
# Qué LEE del turno (no cambia el banco, el código ni las instrucciones):
#   - servicios: la ficha del conductor (capa.conductor.servicios, campo
#     «canonico»: «familia:pisos» o un id del catálogo; si no lo tiene, la clave
#     léxica resuelta con estimado_referencial.claves_del_servicio) y, si el
#     turno cayó a la red de seguridad, la ficha de siempre (capa.ficha) y
#     servicios_acumulados.
#   - medidas: la medida de cada servicio de la ficha del conductor; si no hay,
#     la medida general (capa.conductor.general) o la suelta (capa.detalles).
#   - intención: la decisión del turno (capa.decision: nivel, intención,
#     acción; la primera marca del turno, traza_turno.marcar_decision).
#     Con nivel 3 (decidió el modelo del conductor) se usa su acción y lo que
#     dejó en la ficha; con «responder» sin datos, las señales del turno
#     (molestia, tema de política). La etiqueta «pregunta» que la capa de
#     intención pone cuando responde el conductor es NEUTRAL
#     (capa_intencion.py: «entendido: neutral») y NO se usa como intención.
#     Tabla: INTENCION_POR_ACCION / INTENCION_POR_ETIQUETA (de
#     proveedor_conductor) + EXTRA_* de aquí.
#   - frustración: el mensaje quedó como queja (ChatMessage.es_queja), la
#     sesión subió a frustración 2 o más, o el conductor contó una molestia
#     (capa.conductor.molestias).
# Registro JSONL por frase: latencia del turno (vista) y de reloj, origen,
# llamadas al modelo, motivo de descarte, respaldo, decisión y lo predicho.
#
# Correr (desde la raíz del proyecto, con la clave en la terminal):
#   python tests/diagnostico/proveedor_operacion.py --proveedor reglas --mitad ambas
#   python tests/diagnostico/proveedor_operacion.py --proveedor operacion --mitad ambas --permitir-red
#   python tests/diagnostico/proveedor_operacion.py --proveedor operacion --modelo-prueba   # sin red
# Informe: tests/diagnostico/informe_comprension_pln.py
# =============================================================================
"""Proveedor de comprensión «operacion»: el turno real del widget en modo conductor."""

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
if str(AQUI) not in sys.path:
    sys.path.insert(0, str(AQUI))

import proveedor_conductor as pc  # noqa: E402

DESCONOCIDO = "desconocido"
EXTRA_POR_ACCION = {
    "detectados": "cotizar", "precios_en_general": "precio", "precio_en_datos": "precio",
    "total_al_medir": "precio", "total_con_medida_de_la_pregunta": "precio", "variante_elegida": "precio",
    "responder_kb": "pregunta_empresa", "quitado": "quitar", "confirmar": "quitar",
    "ofrecer_persona": "persona", "cerrar": "saludo",
}
EXTRA_POR_ETIQUETA = {
    "precio": "precio", "servicio_repetido": "cotizar", "seguir_agregado": "cotizar",
    "punto_de_aparato": "cotizar", "obra_nueva_persona": "cotizar", "paquete": "cotizar",
    "fuera_de_alcance": "fuera_de_tema", "reclamo": "frustracion", "molestia_en_datos": "frustracion",
    "no_sabe_medida": "no_se", "pregunta_servicio": "pregunta_empresa", "sin_anclaje": "pregunta_empresa",
}
POR_ACCION = {**pc.INTENCION_POR_ACCION, **EXTRA_POR_ACCION}
POR_ETIQUETA = {**pc.INTENCION_POR_ETIQUETA, **EXTRA_POR_ETIQUETA}
ACCIONES_DEL_MODELO = {"responder", "preguntar_dato", "proponer_cotizacion", "ofrecer_persona", "cerrar"}


def intencion_operacion(decision: dict, servicios: list, medidas: list, frustracion: bool,
                        tema: Optional[str]) -> tuple:
    """(intención del banco, etiqueta sin equivalencia o "") desde la decisión
    del turno y lo que dejó en la ficha."""
    decision = decision or {}
    nivel = int(decision.get("nivel") or 0)
    etiqueta, accion = str(decision.get("intencion") or ""), str(decision.get("accion") or "")
    if nivel == 4:
        return DESCONOCIDO, ""  # respaldo: el turno no se comprendió
    if etiqueta == "pregunta" and accion == "conductor":
        # La decisión por defecto cuando respondió el conductor sin marca de
        # un manejador (capa_intencion._decision_por_defecto): es la etiqueta
        # neutral, no una pregunta sobre la empresa.
        etiqueta, accion = "conductor", "responder"
    if etiqueta != "conductor":
        if accion in POR_ACCION:
            valor = POR_ACCION[accion]
        elif etiqueta in POR_ETIQUETA:
            valor = POR_ETIQUETA[etiqueta]
        else:
            valor = None
        if valor and valor != DESCONOCIDO:
            if valor == "cotizar" and not servicios and medidas:
                return "dar_medida", ""
            return valor, ""
        sin_eq = f"{etiqueta}/{accion}"
    else:
        sin_eq = ""
        if accion == "ofrecer_persona":
            return "persona", ""
        if accion == "cerrar":
            return "saludo", ""
    # Decidió el modelo (o una etiqueta sin equivalencia): lo que el turno dejó.
    if servicios:
        return "cotizar", ""
    if medidas:
        return "dar_medida", ""
    if frustracion:
        return "frustracion", ""
    if tema:
        return "pregunta_empresa", ""
    if accion in ("preguntar_dato", "proponer_cotizacion"):
        return "cotizar", ""
    return DESCONOCIDO, sin_eq or f"conductor/{accion}"


def _p(valor):
    return valor if isinstance(valor, (int, float)) and not isinstance(valor, bool) else None


class ProveedorOperacion:
    """La comprensión de un turno real del widget (modo conductor), frase por frase."""

    nombre = "operacion"

    def __init__(self):
        from apps.chatbot.engine import llm_cliente
        import medir_comprension as mc

        self.modelo = llm_cliente.proveedor()
        self.usa_red = self.modelo in (llm_cliente.PROVEEDOR_NUBE, llm_cliente.PROVEEDOR_LOCAL) \
            and not os.environ.get("P8_MODELO_PRUEBA")
        self._reglas = mc.ProveedorReglas()
        banco = mc.cargar_banco(Path(os.environ.get("P8_BANCO") or mc.BANCO))
        self._validos = set(banco["_meta"]["ids_servicios"])
        self._por_texto = {f["texto"]: (m, f["id"]) for m, f in mc.frases(banco)}
        self.pausa = float(os.environ.get("P8_PAUSA_S") or 0)
        self.registro = Path(os.environ.get("P8_REGISTRO") or RAIZ / "resultados" / "comprension" /
                             f"registro_operacion_{datetime.now():%Y%m%d_%H%M%S}.jsonl")
        self.registro.parent.mkdir(parents=True, exist_ok=True)
        self._n = 0

    # --- Servicios ---------------------------------------------------------------
    def _familias(self, ident) -> list:
        return [f for f in self._reglas.familias(str(ident)) if f in self._validos] if ident else []

    def _de_servicio_conductor(self, s: dict) -> list:
        fams = self._familias(s.get("canonico")) if s.get("canonico") else []
        if not fams and s.get("clave"):
            from apps.chatbot.engine import estimado_referencial as er
            try:
                claves, _, _ = er.claves_del_servicio(s)
            except Exception:  # noqa: BLE001 — sin resolución: sin familia
                claves = []
            for c in claves or []:
                fams += self._familias(c)
            fams = fams or self._familias(f"familia:{s['clave']}")
        return list(dict.fromkeys(fams))

    def _de_entrada_ficha(self, h: dict) -> list:
        if h.get("familia"):
            return self._familias(f"familia:{h['familia']}")
        return self._familias(h.get("clave") or str(h.get("id") or "").split(":", 1)[-1]) \
            or self._familias(h.get("id"))

    def _servicios(self, capa: dict, estado: dict) -> list:
        salida, vistos = [], set()

        def agregar(cands):
            cands = [c for c in dict.fromkeys(cands) if c]
            clave = tuple(sorted(cands))
            if cands and clave not in vistos:
                vistos.add(clave)
                salida.append(cands if len(cands) > 1 else cands[0])

        for s in (capa.get("conductor") or {}).get("servicios") or []:
            agregar(self._de_servicio_conductor(s))
        for h in (capa.get("ficha") or {}).get("historial") or []:
            if h.get("accion") == "agregado" and h.get("activo", True):
                agregar(self._de_entrada_ficha(h))
        for s in estado.get("servicios_acumulados") or []:
            agregar(self._familias(s.get("id")) or self._familias(f"familia:{s.get('familia')}")
                    if isinstance(s, dict) else [])
        return salida

    # --- Medidas -----------------------------------------------------------------
    def _medidas(self, capa: dict) -> list:
        medidas = []
        cond = capa.get("conductor") or {}
        for s in cond.get("servicios") or []:
            valor = (s.get("medida") or {}).get("valor")
            valor = _p(valor.get("valor")) if isinstance(valor, dict) else _p(valor)
            if valor and valor > 0:
                medidas.append({"valor": float(valor), "servicio": self._de_servicio_conductor(s) or None})
        if not medidas:
            general = (cond.get("general") or {}).get("medida") or {}
            valor = general.get("valor")
            valor = _p(valor.get("valor")) if isinstance(valor, dict) else _p(valor)
            if not valor:
                detalles = capa.get("detalles") or {}
                valor = _p(detalles.get("m2"))
            if valor and valor > 0:
                medidas.append({"valor": float(valor), "servicio": None})
        return medidas

    # --- Turno -------------------------------------------------------------------
    def comprender(self, texto: str) -> dict:
        from django.test import Client
        from apps.chatbot.engine import traza_turno
        from apps.chatbot.models import ChatSession

        if self._n and self.pausa:
            time.sleep(self.pausa)
        self._n += 1
        mitad, fid = self._por_texto.get(texto, ("?", "?"))
        ip = f"10.{70 + self._n // 60000}.{(self._n // 250) % 250}.{self._n % 250 + 1}"
        cliente = Client(REMOTE_ADDR=ip)
        nueva = cliente.post("/chatbot/api/sesion/nueva/")
        sid = nueva.json().get("session_id") if nueva.status_code == 200 else None
        inicio = time.monotonic()
        r = cliente.post("/chatbot/api/mensaje/", {"message": texto, "display": texto, "session_id": sid},
                         content_type="application/json")
        reloj_ms = int((time.monotonic() - inicio) * 1000)
        cuerpo = r.json() if r.headers.get("Content-Type", "").startswith("application/json") else {}
        sesion = ChatSession.objects.filter(session_id=cuerpo.get("session_id") or sid).first()
        estado = (sesion.intake_state or {}) if sesion else {}
        capa = estado.get("capa") or {}
        cond = capa.get("conductor") or {}
        decision = capa.get("decision") or {}
        asistente = sesion.messages.filter(role="assistant").last() if sesion else None
        msg_cliente = sesion.messages.filter(role="user").last() if sesion else None
        servicios = self._servicios(capa, estado)
        medidas = self._medidas(capa)
        frustracion = bool((msg_cliente and msg_cliente.es_queja) or (sesion and sesion.frustracion_nivel >= 2)
                           or int(cond.get("molestias") or 0) > 0)
        intencion, sin_eq = intencion_operacion(decision, servicios, medidas, frustracion, cond.get("tema_turno"))
        origen = getattr(asistente, "origen", None)
        motivo = getattr(asistente, "motivo_descarte", "") or ""
        respaldo = origen == "respaldo" or int(decision.get("nivel") or 0) == 4 \
            or traza_turno.es_motivo_respaldo(motivo)
        fila = {
            "id": fid, "mitad": mitad, "texto": texto, "status": r.status_code, "proveedor": "operacion",
            "origen": origen, "respaldo": respaldo, "duracion_ms": getattr(asistente, "duracion_ms", None),
            "reloj_ms": reloj_ms, "modelo": getattr(asistente, "modelo_nube", ""),
            "llamadas": getattr(asistente, "llamadas_modelo", []), "motivo_descarte": motivo,
            "decision": decision, "modo": cond.get("modo"), "tema_turno": cond.get("tema_turno"),
            "molestias": cond.get("molestias"), "sin_equivalencia": sin_eq,
            "predicho": {"servicios": servicios, "medidas": medidas, "intencion": intencion,
                         "frustracion": frustracion},
            "respuesta": (cuerpo.get("reply") or "")[:300],
        }
        with open(self.registro, "a", encoding="utf-8") as f:
            f.write(json.dumps(fila, ensure_ascii=False, default=str) + "\n")
        errores = [] if r.status_code == 200 else [f"HTTP {r.status_code}"]
        if sin_eq:
            errores.append(f"sin_equivalencia {sin_eq}")
        return {**fila["predicho"], "errores": errores}


class ProveedorReglasCronometrado:
    """El proveedor «reglas» de medir_comprension, con latencia y origen por frase."""

    nombre = "reglas"
    usa_red = False

    def __init__(self):
        import medir_comprension as mc
        self._reglas = mc.ProveedorReglas()
        banco = mc.cargar_banco(Path(os.environ.get("P8_BANCO") or mc.BANCO))
        self._por_texto = {f["texto"]: (m, f["id"]) for m, f in mc.frases(banco)}
        self.registro = Path(os.environ["P8_REGISTRO"])
        self.registro.parent.mkdir(parents=True, exist_ok=True)

    def comprender(self, texto: str) -> dict:
        mitad, fid = self._por_texto.get(texto, ("?", "?"))
        inicio = time.perf_counter()
        predicho = self._reglas.comprender(texto)
        ms = (time.perf_counter() - inicio) * 1000
        fila = {"id": fid, "mitad": mitad, "texto": texto, "proveedor": "reglas", "origen": "reglas",
                "respaldo": False, "duracion_ms": round(ms, 2), "reloj_ms": round(ms, 2),
                "predicho": {k: predicho.get(k) for k in ("servicios", "medidas", "intencion", "frustracion")}}
        with open(self.registro, "a", encoding="utf-8") as f:
            f.write(json.dumps(fila, ensure_ascii=False, default=str) + "\n")
        return predicho


def _modelo_de_prueba() -> None:
    """Sin red: el modelo del conductor responde un JSON fijo (solo para probar la lectura)."""
    from apps.chatbot.engine import conductor_modelo as cmod
    cmod.fijar_cliente(lambda s, u, m, p: json.dumps(
        {"actualizaciones": [], "accion": "responder", "campo": "", "respuesta": "Cuéntame un poco más."}))


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--proveedor", choices=("reglas", "operacion"), required=True)
    ap.add_argument("--mitad", choices=("ambas", "desarrollo", "reservada"), default="ambas")
    ap.add_argument("--salida", default=str(RAIZ / "resultados" / "comprension"))
    ap.add_argument("--pausa", type=float, default=None, help="segundos entre frases (nube: 12 por omisión)")
    ap.add_argument("--permitir-red", action="store_true", help="operacion con el modelo en la nube")
    ap.add_argument("--modelo-prueba", action="store_true", help="operacion sin red, con un modelo fijo")
    args = ap.parse_args(argv)
    sello = datetime.now().strftime("%Y%m%d_%H%M%S")
    os.environ["P8_REGISTRO"] = str(Path(args.salida) / f"registro_{args.proveedor}_{sello}.jsonl")
    import medir_comprension as mc
    if args.proveedor == "reglas":
        codigo = mc.main(["--proveedor", "proveedor_operacion:ProveedorReglasCronometrado",
                          "--mitad", args.mitad, "--salida", args.salida])
    else:
        if args.modelo_prueba:
            os.environ.setdefault("LLM_NUBE_CLAVE", "clave-de-prueba-sin-red")
            os.environ["P8_MODELO_PRUEBA"] = "1"
        elif not args.permitir_red:
            print("operacion usa el modelo en la nube: agrega --permitir-red (o --modelo-prueba, sin red).")
            return 2
        elif not os.environ.get("LLM_NUBE_CLAVE"):
            print("Falta LLM_NUBE_CLAVE (la clave de Groq) en el entorno de esta terminal.")
            return 2
        pc.preparar_entorno("nube")
        pausa = args.pausa if args.pausa is not None else (0.0 if args.modelo_prueba else 12.0)
        os.environ["P8_PAUSA_S"] = str(pausa)
        opciones = ["--proveedor", "proveedor_operacion:ProveedorOperacion", "--mitad", args.mitad,
                    "--salida", args.salida]
        if args.modelo_prueba:
            mc.bloquear_red()
            mc.preparar_django()
            _modelo_de_prueba()
        else:
            opciones.append("--permitir-red")
        codigo = mc.main(opciones)
    print(f"Registro por frase: {os.environ['P8_REGISTRO']}")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
