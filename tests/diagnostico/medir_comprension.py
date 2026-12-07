# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/diagnostico/medir_comprension.py
# -----------------------------------------------------------------------------
# N35 (Parte 3): mide la comprensión de UN mensaje contra el banco
# tests/diagnostico/banco_comprension.json y reporta, por mitad y por
# categoría, aciertos, falsos positivos y omisiones de: servicios, medidas
# (valor + servicio), intención y bandera de frustración. Lista las frases
# que fallan.
#
# Proveedores (quién «comprende»):
#   - «reglas» (por omisión): la comprensión actual por reglas, sin sesión ni
#     base de datos (ProveedorReglas; el orden de la intención sigue al de
#     conductor._decidir_turno: persona, queja, fuera de tema, precio, ...).
#   - «paquete.modulo:Clase»: cualquier clase con
#         usa_red: bool
#         comprender(texto: str) -> {"servicios": [id | [ids candidatos]],
#                                    "medidas": [{"valor": float, "servicio": id | [ids] | None}],
#                                    "intencion": str, "frustracion": bool}
#     Un proveedor con usa_red=True (un modelo en la nube o local) solo corre
#     con --permitir-red. Sin esa bandera la red queda bloqueada (socket).
#
# Correr (no toca ninguna base: DJANGO_SQLITE_PATH=:memory:, sin precarga del
# RAG ni de Ollama):
#   python tests/diagnostico/medir_comprension.py               # las dos mitades
#   python tests/diagnostico/medir_comprension.py --mitad desarrollo
#   python tests/diagnostico/medir_comprension.py --proveedor paquete.modulo:Clase --permitir-red
# Escribe resultados/comprension/comprension_<proveedor>_<fecha>.md y .csv.
# Pruebas: python manage.py test tests.diagnostico --parallel 1
# =============================================================================
"""Línea base de comprensión (N35)."""

import argparse
import csv
import importlib
import json
import os
import socket
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

RAIZ = Path(__file__).resolve().parents[2]
BANCO = Path(__file__).resolve().parent / "banco_comprension.json"
MITADES = ("desarrollo", "reservada")
DIMENSIONES = ("servicios", "medidas", "intencion", "frustracion")
CAMPOS_ESPERADO = {"servicios", "medidas", "intencion", "frustracion"}
DESCONOCIDO = "desconocido"


# --- Banco -------------------------------------------------------------------

def cargar_banco(ruta: Path = BANCO) -> dict:
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


def frases(banco: dict, mitad: str = "ambas") -> list:
    """[(mitad, frase)] en el orden del archivo."""
    mitades = MITADES if mitad == "ambas" else (mitad,)
    return [(m, fr) for m in mitades for fr in banco.get(m) or []]


def _medidas_validas(medidas, ids: set, donde: str) -> list:
    errores = []
    if not isinstance(medidas, list):
        return [f"{donde}: «medidas» debe ser una lista"]
    for md in medidas:
        if not isinstance(md, dict) or not isinstance(md.get("valor"), (int, float)) or md.get("valor") <= 0:
            errores.append(f"{donde}: medida sin valor positivo: {md}")
        elif md.get("servicio") is not None and md["servicio"] not in ids:
            errores.append(f"{donde}: medida con servicio desconocido: {md['servicio']}")
    return errores


def _campos_validos(campos: dict, meta: dict, donde: str, completo: bool) -> list:
    ids, intenciones = set(meta["ids_servicios"]), set(meta["intenciones"])
    errores = []
    faltan = CAMPOS_ESPERADO - set(campos) if completo else set()
    sobran = set(campos) - CAMPOS_ESPERADO
    if faltan:
        errores.append(f"{donde}: faltan campos {sorted(faltan)}")
    if sobran:
        errores.append(f"{donde}: campos desconocidos {sorted(sobran)}")
    if "servicios" in campos:
        srv = campos["servicios"]
        if not isinstance(srv, list) or any(s not in ids for s in srv) or len(set(srv)) != len(srv):
            errores.append(f"{donde}: servicios inválidos o repetidos: {srv}")
    if "medidas" in campos:
        errores += _medidas_validas(campos["medidas"], ids, donde)
    if "intencion" in campos and campos["intencion"] not in intenciones:
        errores.append(f"{donde}: intención fuera de la lista: {campos['intencion']}")
    if "frustracion" in campos and not isinstance(campos["frustracion"], bool):
        errores.append(f"{donde}: «frustracion» debe ser true/false")
    return errores


def validar_banco(banco: dict) -> list:
    """Errores de formato del banco (lista vacía si está bien)."""
    errores = []
    meta = banco.get("_meta") or {}
    for clave in ("ids_servicios", "intenciones"):
        if not meta.get(clave):
            errores.append(f"_meta sin «{clave}»")
    if errores:
        return errores
    if set(banco) - {"_meta", *MITADES}:
        errores.append(f"claves de primer nivel desconocidas: {sorted(set(banco) - {'_meta', *MITADES})}")
    vistos_id, vistos_texto = {}, {}
    for mitad in MITADES:
        lista = banco.get(mitad)
        if not isinstance(lista, list) or not lista:
            errores.append(f"falta la mitad «{mitad}»")
            continue
        prefijo = mitad[0].upper()
        for fr in lista:
            fid = fr.get("id", "?")
            donde = f"{mitad}/{fid}"
            if not str(fid).startswith(prefijo):
                errores.append(f"{donde}: el id debe empezar por {prefijo}")
            if fid in vistos_id:
                errores.append(f"{donde}: id repetido (también en {vistos_id[fid]})")
            vistos_id[fid] = mitad
            texto = (fr.get("texto") or "").strip().lower()
            if not texto:
                errores.append(f"{donde}: sin texto")
            elif texto in vistos_texto:
                errores.append(f"{donde}: texto repetido (también en {vistos_texto[texto]})")
            vistos_texto[texto] = donde
            if not fr.get("categoria"):
                errores.append(f"{donde}: sin categoría")
            errores += _campos_validos(fr.get("esperado") or {}, meta, donde, completo=True)
            alternativas = fr.get("alternativas") or []
            if bool(fr.get("ambigua")) != bool(alternativas):
                errores.append(f"{donde}: «ambigua» debe ser true si y solo si hay alternativas")
            for i, alt in enumerate(alternativas):
                if not alt:
                    errores.append(f"{donde}: alternativa {i} vacía")
                errores += _campos_validos(alt, meta, f"{donde}/alt{i}", completo=False)
    return errores


# --- Comparación ---------------------------------------------------------------

def _candidatos(valor) -> Optional[frozenset]:
    if valor is None:
        return None
    return frozenset(valor) if isinstance(valor, (list, tuple, set, frozenset)) else frozenset([valor])


def _cuenta_servicios(esperado: list, predicho: list) -> dict:
    pendientes = list(esperado)
    tp = fp = 0
    for p in predicho:
        cand = _candidatos(p) or frozenset()
        hit = next((e for e in pendientes if e in cand), None)
        if hit is None:
            fp += 1
        else:
            tp += 1
            pendientes.remove(hit)
    return {"tp": tp, "fp": fp, "fn": len(pendientes)}


def _misma_medida(esp: dict, pred: dict) -> bool:
    if abs(float(esp["valor"]) - float(pred.get("valor") or 0)) > 0.01:
        return False
    cand = _candidatos(pred.get("servicio"))
    return cand is None if esp.get("servicio") is None else (cand is not None and esp["servicio"] in cand)


def _cuenta_medidas(esperado: list, predicho: list) -> dict:
    pendientes = list(esperado)
    tp = fp = 0
    for p in predicho:
        hit = next((e for e in pendientes if _misma_medida(e, p)), None)
        if hit is None:
            fp += 1
        else:
            tp += 1
            pendientes.remove(hit)
    return {"tp": tp, "fp": fp, "fn": len(pendientes)}


def comparar(objetivo: dict, predicho: dict) -> dict:
    """Cuentas por dimensión: tp / fp / fn y ok."""
    srv = _cuenta_servicios(objetivo["servicios"], predicho.get("servicios") or [])
    med = _cuenta_medidas(objetivo["medidas"], predicho.get("medidas") or [])
    i_esp, i_pred = objetivo["intencion"], predicho.get("intencion") or DESCONOCIDO
    ok_i = i_esp == i_pred
    intencion = {"tp": int(ok_i), "fp": int(not ok_i and i_pred != DESCONOCIDO), "fn": int(not ok_i)}
    f_esp, f_pred = bool(objetivo["frustracion"]), bool(predicho.get("frustracion"))
    frus = {"tp": int(f_esp and f_pred), "fp": int(f_pred and not f_esp), "fn": int(f_esp and not f_pred)}
    salida = {"servicios": srv, "medidas": med, "intencion": intencion, "frustracion": frus}
    for d, c in salida.items():
        c["ok"] = c["fp"] == 0 and c["fn"] == 0
    return salida


def objetivos(frase: dict) -> list:
    """El esperado y cada alternativa (que reemplaza solo los campos que trae)."""
    base = dict(frase["esperado"])
    return [base] + [{**base, **alt} for alt in frase.get("alternativas") or []]


def evaluar_frase(frase: dict, predicho: dict) -> dict:
    """La lectura válida que mejor calza (empate: la principal)."""
    mejor, mejor_i = None, 0
    for i, obj in enumerate(objetivos(frase)):
        cuenta = comparar(obj, predicho)
        puntos = sum(c["ok"] for c in cuenta.values())
        if mejor is None or puntos > sum(c["ok"] for c in mejor.values()):
            mejor, mejor_i = cuenta, i
    return {"cuentas": mejor, "lectura": mejor_i, "ok": all(c["ok"] for c in mejor.values())}


# --- Proveedores -----------------------------------------------------------------

class ProveedorReglas:
    """La comprensión actual por reglas, mensaje por mensaje, sin sesión."""

    nombre = "reglas"
    usa_red = False

    def __init__(self):
        from apps.chatbot.engine import lexico
        self._por_clave = {}
        for fam in (lexico.datos().get("familias") or {}):
            for clave in lexico.alcanzables({"familia": fam}):
                self._por_clave.setdefault(clave, set()).add("pintura" if fam == "pintura_interior" else fam)

    def familias(self, ident: str) -> list:
        """Id del detector («familia:ceramica», «pintura_exterior»,
        «carpinteria:26a») -> familias candidatas del banco."""
        if ident in ("pintura", "pintura_interior"):
            return ["pintura"]
        if ident == "pintura_exterior":
            return ["pintura", "fachada"]
        if ident.startswith("familia:"):
            fam = ident.split(":", 1)[1]
            return ["pintura" if fam == "pintura_interior" else fam]
        return sorted(self._por_clave.get(ident) or [])

    @staticmethod
    def _seguro(funcion, *args, errores: list, **kwargs):
        try:
            return funcion(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001 — una regla rota cuenta como «no detecta»
            errores.append(f"{getattr(funcion, '__name__', funcion)}: {exc.__class__.__name__}: {exc}")
            return None

    def intencion(self, texto: str, dets: list, medida, errores: list) -> str:
        from apps.chatbot.engine import (conductor, contacto_persona, invariantes, meta_intencion, post_envio,
                                         pregunta_empresa, preguntas_turno, quejas)
        from apps.chatbot.engine import conductor_datos as cd
        from apps.chatbot.engine import conductor_estado as ce
        from apps.chatbot.engine import servicios_reglas as sr
        from apps.chatbot.engine.rules import regex_validators as rv
        from apps.chatbot.engine.rules.nlp_engine import clasificar_intencion
        s = lambda f, *a, **k: self._seguro(f, *a, errores=errores, **k)  # noqa: E731
        norm = rv.normalizar(texto)
        if not any(ch.isalnum() for ch in norm) or s(quejas._es_ping, texto):
            return "ruido"
        if s(meta_intencion.pide_persona, texto) or s(contacto_persona.pide_canal, texto):
            return "persona"
        if s(meta_intencion.queja, texto) is not None or s(invariantes.es_molestia, texto):
            return "frustracion"
        if s(conductor.es_fuera_de_alcance, texto):
            return "fuera_de_tema"
        if s(conductor.pide_precio, norm) or s(preguntas_turno.es_pregunta_precio, texto):
            return "precio"
        if (rv.FRASE_CORRECCION_REGEX.search(norm) or post_envio._CAMBIA_DATO.search(norm)
                or post_envio._CAMBIA_MEDIDA.search(norm) or s(cd.nombre_corregido, texto)):
            return "corregir"
        estado = ce.nuevo()
        for det in s(sr.detectar, texto, exigir_pedido=False) or []:
            s(sr.agregar, estado, det)
        if s(sr.quitar_pedido, texto, estado) is not None:
            return "quitar"
        if s(rv.es_no_se, texto):
            return "no_se"
        if s(conductor.es_avance, norm) or s(preguntas_turno.si_o_no, texto) == "si":
            return "avanzar"
        if s(pregunta_empresa.es_pregunta_empresa, texto):
            return "pregunta_empresa"
        if dets or s(sr.pide_trabajo, texto):
            return "cotizar"
        if medida is not None:
            return "dar_medida"
        clase = s(clasificar_intencion, texto)
        nombre = getattr(clase, "nombre", None)
        if nombre in ("saludo", "despedida"):
            return "saludo"
        if nombre == "off_topic":
            return "fuera_de_tema"
        if nombre == "faq":
            return "pregunta_empresa"
        if nombre == "iniciar_entrevista":
            return "cotizar"
        return DESCONOCIDO

    def comprender(self, texto: str) -> dict:
        from apps.chatbot.engine import conductor, invariantes, meta_intencion
        from apps.chatbot.engine import servicios_reglas as sr
        from apps.chatbot.engine.rules import regex_validators as rv
        errores: list = []
        s = lambda f, *a, **k: self._seguro(f, *a, errores=errores, **k)  # noqa: E731
        # Servicios: como _servicios_por_reglas (exige un pedido: «quiero», un
        # verbo de obra o «también»).
        dets = s(sr.detectar, texto) or []
        servicios = [self.familias(d["id"]) for d in dets]
        medidas = [{"valor": d["m2"], "servicio": self.familias(d["id"])} for d in dets if d.get("m2")]
        medida_suelta = None
        if not medidas:
            medida_suelta = s(conductor._medida_suelta, texto)
            if medida_suelta is None:
                leida = s(rv.interpretar_medidas, texto)
                medida_suelta = (leida or {}).get("valor")
            if medida_suelta is None:
                medida_suelta = s(sr.medida_de, texto)
            if medida_suelta is not None:
                medidas = [{"valor": float(medida_suelta), "servicio": None}]
        intencion = self.intencion(texto, dets, medida_suelta, errores)
        if not dets and intencion in ("precio", "quitar", "corregir"):
            # Esas rutas leen el servicio sin exigir un pedido (quitar_pedido,
            # la pregunta de precio).
            servicios = [self.familias(d["id"]) for d in s(sr.detectar, texto, exigir_pedido=False) or []]
        frustracion = bool(s(meta_intencion.queja, texto) is not None or s(invariantes.es_molestia, texto))
        return {"servicios": [x for x in servicios if x], "medidas": medidas, "intencion": intencion,
                "frustracion": frustracion, "errores": errores}


def cargar_proveedor(nombre: str):
    if nombre in ("", "reglas"):
        return ProveedorReglas()
    modulo, _, clase = nombre.partition(":")
    if not clase:
        raise SystemExit("--proveedor debe ser «reglas» o «paquete.modulo:Clase»")
    return getattr(importlib.import_module(modulo), clase)()


# --- Red y Django ---------------------------------------------------------------

class RedBloqueada(RuntimeError):
    pass


def bloquear_red() -> None:
    """Ninguna conexión sale del proceso (ni a la nube ni a Ollama)."""
    def _no(*_a, **_k):
        raise RedBloqueada("red bloqueada en la medición de comprensión")
    socket.socket.connect = _no  # type: ignore[assignment]
    socket.socket.connect_ex = _no  # type: ignore[assignment]
    socket.create_connection = _no  # type: ignore[assignment]


def preparar_django() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")
    os.environ.setdefault("DJANGO_SQLITE_PATH", ":memory:")
    os.environ["CHATBOT_PRECARGAR"] = "0"  # sin precarga del RAG ni de Ollama
    if str(RAIZ) not in sys.path:
        sys.path.insert(0, str(RAIZ))
    import django
    from django.apps import apps
    if not apps.ready:
        django.setup()
        from django.conf import settings
        from django.core.management import call_command
        if settings.DATABASES["default"]["NAME"] == ":memory:":
            # Las tablas vacías que consultan algunas reglas (FAQ del portal).
            call_command("migrate", verbosity=0, interactive=False)


# --- Medición e informe ----------------------------------------------------------

def medir(banco: dict, proveedor, mitad: str = "ambas") -> list:
    filas = []
    for m, fr in frases(banco, mitad):
        try:
            predicho = proveedor.comprender(fr["texto"]) or {}
        except Exception as exc:  # noqa: BLE001
            predicho = {"intencion": DESCONOCIDO, "errores": [f"{exc.__class__.__name__}: {exc}"]}
        ev = evaluar_frase(fr, predicho)
        filas.append({"mitad": m, "frase": fr, "predicho": predicho, **ev})
    return filas


def resumen(filas: list) -> dict:
    """{(mitad, categoria): {"frases", "aciertos", dim: {tp, fp, fn}}} con
    totales en (mitad, "TOTAL") y ("TODAS", "TOTAL")."""
    tabla: dict = {}
    for fila in filas:
        for clave in ((fila["mitad"], fila["frase"]["categoria"]), (fila["mitad"], "TOTAL"), ("TODAS", "TOTAL")):
            t = tabla.setdefault(clave, {"frases": 0, "aciertos": 0,
                                         **{d: {"tp": 0, "fp": 0, "fn": 0} for d in DIMENSIONES}})
            t["frases"] += 1
            t["aciertos"] += int(fila["ok"])
            for d in DIMENSIONES:
                for k in ("tp", "fp", "fn"):
                    t[d][k] += fila["cuentas"][d][k]
    return tabla


def _celda(c: dict) -> str:
    return f"{c['tp']}/{c['fp']}/{c['fn']}"


def informe_md(filas: list, proveedor_nombre: str) -> str:
    tabla = resumen(filas)
    lineas = [f"# Comprensión — proveedor «{proveedor_nombre}» — {datetime.now():%Y-%m-%d %H:%M}", "",
              "Celdas de dimensión: aciertos/falsos positivos/omisiones. «Frases OK»: las cuatro dimensiones "
              "correctas (contra la lectura principal o una alternativa aceptada).", ""]
    for mitad in (*MITADES, "TODAS"):
        claves = sorted(k for k in tabla if k[0] == mitad)
        if not claves:
            continue
        lineas += [f"## {mitad}", "", "| Categoría | Frases | OK | Servicios | Medidas | Intención | Frustración |",
                   "|---|---|---|---|---|---|---|"]
        for k in sorted(claves, key=lambda x: (x[1] == "TOTAL", x[1])):
            t = tabla[k]
            lineas.append(f"| {k[1]} | {t['frases']} | {t['aciertos']} ({100 * t['aciertos'] // t['frases']} %) | "
                          + " | ".join(_celda(t[d]) for d in DIMENSIONES) + " |")
        lineas.append("")
    lineas += ["## Frases que fallan", "", "| Id | Categoría | Texto | Falla en | Esperado | Reglas dicen |",
               "|---|---|---|---|---|---|"]
    for fila in filas:
        if fila["ok"]:
            continue
        fr, p = fila["frase"], fila["predicho"]
        malas = ", ".join(d for d in DIMENSIONES if not fila["cuentas"][d]["ok"])
        esp = fr["esperado"]
        lineas.append(f"| {fr['id']} | {fr['categoria']} | {fr['texto']} | {malas} | "
                      f"{_corto(esp)} | {_corto(p)} |")
    return "\n".join(lineas) + "\n"


def _corto(d: dict) -> str:
    srv = ["|".join(x) if isinstance(x, (list, tuple)) else str(x) for x in d.get("servicios") or []]
    med = [f"{m['valor']:g}→{'|'.join(_candidatos(m.get('servicio')) or ['?'])}" for m in d.get("medidas") or []]
    texto = f"{d.get('intencion')}; srv={','.join(srv) or '-'}; med={','.join(med) or '-'}"
    return texto + ("; frustración" if d.get("frustracion") else "")


def escribir(filas: list, proveedor_nombre: str, carpeta: Path) -> tuple:
    carpeta.mkdir(parents=True, exist_ok=True)
    sello = datetime.now().strftime("%Y%m%d_%H%M%S")
    md = carpeta / f"comprension_{proveedor_nombre}_{sello}.md"
    md.write_text(informe_md(filas, proveedor_nombre), encoding="utf-8")
    ruta_csv = carpeta / f"comprension_{proveedor_nombre}_{sello}.csv"
    with open(ruta_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "mitad", "categoria", "texto", "ok", *[f"{d}_ok" for d in DIMENSIONES],
                    "esperado", "predicho", "errores"])
        for fila in filas:
            fr = fila["frase"]
            w.writerow([fr["id"], fila["mitad"], fr["categoria"], fr["texto"], int(fila["ok"]),
                        *[int(fila["cuentas"][d]["ok"]) for d in DIMENSIONES], _corto(fr["esperado"]),
                        _corto(fila["predicho"]), " | ".join(fila["predicho"].get("errores") or [])])
    return md, ruta_csv


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--proveedor", default="reglas")
    ap.add_argument("--mitad", choices=("ambas", *MITADES), default="ambas")
    ap.add_argument("--banco", default=str(BANCO))
    ap.add_argument("--salida", default=str(RAIZ / "resultados" / "comprension"))
    ap.add_argument("--permitir-red", action="store_true",
                    help="solo para un proveedor con usa_red=True (un modelo); nunca con «reglas»")
    args = ap.parse_args(argv)
    banco = cargar_banco(Path(args.banco))
    errores = validar_banco(banco)
    if errores:
        print("Banco con errores:\n  " + "\n  ".join(errores))
        return 2
    if not args.permitir_red:
        bloquear_red()  # antes de Django: nada sale del proceso
    preparar_django()
    proveedor = cargar_proveedor(args.proveedor)
    if getattr(proveedor, "usa_red", False) and not args.permitir_red:
        print(f"El proveedor «{args.proveedor}» usa la red: agrega --permitir-red para correrlo.")
        return 2
    if args.permitir_red and not getattr(proveedor, "usa_red", False):
        bloquear_red()
    nombre = getattr(proveedor, "nombre", args.proveedor.replace(":", "_").replace(".", "_"))
    filas = medir(banco, proveedor, args.mitad)
    md, ruta_csv = escribir(filas, nombre, Path(args.salida))
    tabla = resumen(filas)
    for mitad in (*MITADES, "TODAS"):
        t = tabla.get((mitad, "TOTAL"))
        if t:
            print(f"{mitad}: {t['aciertos']}/{t['frases']} frases OK | "
                  + " | ".join(f"{d} {_celda(t[d])}" for d in DIMENSIONES))
    print(f"Informe: {md}\nCSV: {ruta_csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
