# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/diagnostico/proveedor_conductor.py
# -----------------------------------------------------------------------------
# Proveedor de comprensión para medir_comprension.py que usa EL MISMO CAMINO
# QUE OPERACIÓN: cada frase del banco entra como el primer mensaje de una
# conversación nueva por la API del chat (POST /chatbot/api/mensaje/, con el
# cliente de pruebas de Django y la base en memoria), con las variables del
# piloto (operacion/start_piloto.ps1: modo conductor, modelos, topes,
# estimados, seguridad). No cambia el banco, el código ni las instrucciones
# del modelo: solo LEE lo que el turno dejó guardado.
#
# Qué lee del turno (sesión del chat, intake_state["capa"]):
#   - servicios: capa.ficha.historial (lo agregado en el turno, también la
#     cola), la ficha del conductor y, en una pregunta de precio, el servicio
#     del contexto. Ids del léxico -> familias del banco con la misma función
#     del proveedor de reglas (ProveedorReglas.familias).
#   - medidas: la medida de cada servicio de la ficha del conductor; si no hay
#     ninguna, la medida suelta que quedó en capa.detalles (servicio null).
#   - intención: capa.decision (nivel, intención, acción) y, cuando decidió el
#     modelo del conductor, capa.contexto.ultima_peticion. La tabla de
#     equivalencias está en INTENCION_POR_ACCION / INTENCION_POR_ETIQUETA:
#     cambiarla cambia la cifra de intención (documentarlo en el informe).
#   - frustración: el mensaje del cliente quedó como queja o la sesión subió
#     su nivel de frustración a 2 o más.
# Registro aparte (JSONL, uno por frase): latencia del turno (la que guarda la
# vista) y de reloj, origen (reglas, validador, llm_nube, llm_local,
# respaldo), modelo, llamadas, tokens, decisión y etiquetas sin equivalencia.
#
# Correr (desde la raíz del proyecto):
#   python tests/diagnostico/proveedor_conductor.py --modelo ninguno   # sin red, prueba
#   $env:LLM_NUBE_CLAVE = '...'   (la de Groq; no se guarda en ningún archivo)
#   python tests/diagnostico/proveedor_conductor.py --modelo nube --mitad reservada
#   python tests/diagnostico/proveedor_conductor.py --modelo local     # Ollama
# --pausa (segundos entre frases): con la nube, para no pasar el tope por
# minuto de tokens del piloto (LLM_NUBE_TPM_MAX); un turno sin cupo se
# responde con el respaldo y queda marcado en el registro.
# =============================================================================
"""Proveedor de comprensión por el camino de operación (modo conductor)."""

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
PILOTO = RAIZ / "operacion" / "start_piloto.ps1"
DESCONOCIDO = "desconocido"

# --- Tabla de equivalencias: decisión del turno -> intención del banco --------
# Primero la ACCIÓN que marcó el manejador (es la más específica); si no está,
# la ETIQUETA de intención. Lo que no esté en ninguna queda «desconocido» y se
# lista en el registro (sin_equivalencia) para revisarlo.
INTENCION_POR_ACCION = {
    # precio
    "pregunta_precio": "precio", "insiste_precio": "precio", "precio_servicio": "precio",
    "estimado_total": "precio", "estimado_referencial": "precio", "estimado_resumen": "precio",
    "estimado_siempre": "precio", "precio_guiado": "precio",
    # persona
    "nivel1_pedir_persona": "persona", "ofrecer_persona": "persona", "persona_precio": "persona",
    # frustración
    "nivel1_queja": "frustracion",
    # no sé
    "nivel1_no_se_medidas": "no_se", "no_sabe_medida": "no_se",
    # quitar («nada_que_quitar»: pidió quitar algo que todavía no estaba)
    "quitar_servicio": "quitar", "nada_que_quitar": "quitar",
    # pregunta sobre la empresa
    "faq_aprobada": "pregunta_empresa", "respuesta_aprobada": "pregunta_empresa",
    # charla
    "charla_acuse": "avanzar", "charla_risa": "ruido", "ayuda_despedida": "saludo",
    # avanzar
    "seguir_si": "avanzar", "acepta_estimado": "avanzar", "seguir_cotizacion": "avanzar",
    # cierre
    "cierre_cliente": "saludo", "despedida": "saludo",
    # modelo del conductor (nivel 3)
    "proponer_cotizacion": "cotizar", "cerrar": "saludo",
}
INTENCION_POR_ETIQUETA = {
    "idea_proyecto": "cotizar", "fuera_de_catalogo": "cotizar", "servicio_agregado": "cotizar",
    "servicios_por_reglas": "cotizar", "proyecto_grande": "cotizar", "boton_servicio": "cotizar",
    "otro_servicio_en_datos": "cotizar", "pregunta_trabajo_ya_conocido": "cotizar", "pregunta_servicio": "cotizar",
    "medida_reglas": "dar_medida", "medida_ambigua": "dar_medida", "varias_medidas": "dar_medida",
    "si_a_medida": "dar_medida", "medida_en_datos": "dar_medida", "medida_poco_creible": "dar_medida",
    "precio": "precio",
    "pedir_humano": "persona",
    "frustracion": "frustracion", "reclamo": "frustracion", "molestia_en_datos": "frustracion",
    "quitar_servicio": "quitar",
    "volver_o_corregir": "corregir", "correccion": "corregir", "medida_corregida": "corregir",
    "corrige_nombre": "corregir", "correccion_referente": "corregir",
    "no_sabe_medida": "no_se",
    "avanzar": "avanzar", "acepta_estimado": "avanzar",
    "pregunta": "pregunta_empresa", "pregunta_empresa": "pregunta_empresa", "cobertura": "pregunta_empresa",
    "confianza": "pregunta_empresa", "ubicacion_empresa": "pregunta_empresa", "costo_visita": "pregunta_empresa",
    "que_incluye": "pregunta_empresa", "como_se_calcula": "pregunta_empresa",
    "materiales_necesarios": "pregunta_empresa", "explica": "pregunta_empresa", "explica_paso": "pregunta_empresa",
    "estudio_suelos": "pregunta_empresa", "presupuesto_plazo": "pregunta_empresa",
    "visita_al_final": "pregunta_empresa",
    "fuera_de_alcance": "fuera_de_tema",
    "charla": "saludo", "saludo_en_proyecto": "saludo", "saludo_en_datos": "saludo", "cierre": "saludo",
    "charla_social": "saludo",
    "ambigua": DESCONOCIDO,
}
CAMPOS_DE_SERVICIO = {"servicio", "tipo", "trabajo"}
CAMPOS_DE_MEDIDA = {"medida", "cantidad", "area", "largo"}


def intencion_del_turno(decision: dict, peticion: Optional[dict], servicios: list, medidas: list) -> tuple:
    """(intención del banco, etiqueta sin equivalencia o "")."""
    decision = decision or {}
    if int(decision.get("nivel") or 0) == 4:
        return DESCONOCIDO, ""  # el turno terminó en el respaldo: no se comprendió
    accion, etiqueta = str(decision.get("accion") or ""), str(decision.get("intencion") or "")
    if etiqueta == "conductor":
        # Decidió el modelo del conductor: su acción, sus campos o, si solo
        # respondió, la etiqueta de la capa de intención de ese mismo turno.
        if accion in INTENCION_POR_ACCION:
            return INTENCION_POR_ACCION[accion], ""
        campos = set(decision.get("campos") or [])
        if accion == "preguntar_dato" or campos:
            if campos & CAMPOS_DE_SERVICIO or servicios:
                return "cotizar", ""
            if campos & CAMPOS_DE_MEDIDA or medidas:
                return "dar_medida", ""
        etiqueta = str((peticion or {}).get("intencion") or "")
        accion = ""
    if accion in INTENCION_POR_ACCION:
        return INTENCION_POR_ACCION[accion], ""
    if etiqueta in INTENCION_POR_ETIQUETA:
        valor = INTENCION_POR_ETIQUETA[etiqueta]
        if valor == "cotizar" and not servicios and medidas:
            return "dar_medida", ""
        return valor, ""
    return DESCONOCIDO, f"{etiqueta}/{accion}"


# --- Variables del piloto -------------------------------------------------------
_ENV = re.compile(r"^\s*\$env:([A-Z0-9_]+)\s*=\s*'([^']*)'\s*$")
NO_COPIAR = {"LLM_PROVEEDOR", "DJANGO_SQLITE_PATH", "DJANGO_SETTINGS_MODULE", "VIRTUAL_ENV", "Path", "PYTHONIOENCODING"}


def entorno_del_piloto(con_gemini: bool = False) -> dict:
    """Las variables que fija start_piloto.ps1 (bloque «Variables del piloto» y,
    si hay clave de Gemini, su bloque), leídas del propio script."""
    lineas = PILOTO.read_text(encoding="utf-8", errors="replace").splitlines()
    variables, dentro = {}, False
    for linea in lineas:
        if "Variables del piloto" in linea:
            dentro = True
        elif dentro and linea.startswith("$Gemini = $false"):
            dentro = False
        m = _ENV.match(linea)
        if not m or m.group(1) in NO_COPIAR or m.group(1).endswith("_CLAVE"):
            continue
        if dentro or (con_gemini and m.group(1).startswith("LLM_NUBE2_")):
            variables[m.group(1)] = m.group(2)
    return variables


def preparar_entorno(modelo: str) -> dict:
    """Deja el proceso como el piloto: sin LLM_* heredadas (salvo las claves),
    con las del piloto y el proveedor elegido."""
    claves = {k: v for k, v in os.environ.items() if k.startswith("LLM_") and k.endswith("_CLAVE") and v}
    for k in [k for k in os.environ if k.startswith("LLM_")]:
        del os.environ[k]
    variables = entorno_del_piloto(con_gemini=bool(claves.get("LLM_NUBE2_CLAVE")))
    os.environ.update(variables)
    os.environ.update(claves)
    os.environ["LLM_PROVEEDOR"] = modelo
    if modelo == "local":
        os.environ["LLM_RESPALDO_LOCAL"] = "0"
    return variables


# --- Proveedor -------------------------------------------------------------------
class ProveedorConductor:
    """La comprensión de operación, frase por frase, en una conversación nueva."""

    def __init__(self):
        from django.test import Client  # noqa: F401 — Django ya está listo (medir_comprension)
        from apps.chatbot.engine import llm_cliente
        import medir_comprension as mc

        self.modelo = llm_cliente.proveedor()
        self.nombre = f"conductor_{self.modelo}"
        self.usa_red = self.modelo in (llm_cliente.PROVEEDOR_NUBE, llm_cliente.PROVEEDOR_LOCAL)
        self._reglas = mc.ProveedorReglas()
        banco = mc.cargar_banco(Path(os.environ.get("P8_BANCO") or mc.BANCO))
        self._validos = set(banco["_meta"]["ids_servicios"])
        self._por_texto = {f["texto"]: (m, f["id"]) for m, f in mc.frases(banco)}
        self.pausa = float(os.environ.get("P8_PAUSA_S") or 0)
        ruta = os.environ.get("P8_REGISTRO") or str(RAIZ / "resultados" / "comprension" /
                                                     f"registro_{self.nombre}_{datetime.now():%Y%m%d_%H%M%S}.jsonl")
        self.registro = Path(ruta)
        self.registro.parent.mkdir(parents=True, exist_ok=True)
        self._n = 0

    # Ids del léxico -> familias del banco.
    def _familias(self, ident) -> list:
        """Solo ids de servicio del banco (_meta.ids_servicios): una familia del
        flujo sin equivalencia («especial», «piso») no cuenta como servicio."""
        return [f for f in self._reglas.familias(str(ident)) if f in self._validos] if ident else []

    def _de_clave(self, clave, actual: Optional[list] = None) -> list:
        """Familias de un servicio de la ficha del conductor: su clave del
        léxico («pared pintura»), la familia si la clave lo es («ceramica») o,
        si la clave es del flujo («bano», «cocina meson»), la del servicio que
        el turno dejó como actual (`actual`)."""
        return (self._familias(clave) or (self._familias(f"familia:{clave}") if clave else [])
                or list(actual or []))

    def _actual(self, capa: dict, decision: dict) -> list:
        """Familias del servicio que el turno dejó en curso («pendiente»)."""
        turno = decision.get("turno")
        for h in (capa.get("ficha") or {}).get("historial") or []:
            if h.get("accion") == "agregado" and h.get("tipo") == "pendiente" and h.get("activo", True) \
                    and (turno is None or h.get("turno") == turno):
                return self._familias_de(h)
        return []

    def _familias_de(self, entrada: dict) -> list:
        """Familias de una entrada de la ficha: su familia del léxico o, si no
        tiene (trabajo especial o id del catálogo), su clave o su id."""
        if entrada.get("familia"):
            return self._familias(f"familia:{entrada['familia']}")
        ident = entrada.get("clave") or str(entrada.get("id") or "").split(":", 1)[-1]
        return self._familias(ident)

    def _servicios(self, capa: dict, decision: dict) -> list:
        servicios, vistos = [], set()

        def agregar(candidatos):
            candidatos = [c for c in dict.fromkeys(candidatos) if c]
            clave = tuple(sorted(candidatos))
            if candidatos and clave not in vistos:
                vistos.add(clave)
                servicios.append(candidatos if len(candidatos) > 1 else candidatos[0])

        turno = decision.get("turno")
        for h in (capa.get("ficha") or {}).get("historial") or []:
            if h.get("accion") == "agregado" and h.get("activo", True) and (turno is None or h.get("turno") == turno):
                agregar(self._familias_de(h))
        if not servicios:
            # Turno sin entradas nuevas en la ficha (p. ej. lo decidió el modelo):
            # lo que quedó en la ficha del conductor.
            for s in (capa.get("conductor") or {}).get("servicios") or []:
                agregar(self._de_clave(s.get("clave")))
        return servicios

    def _servicio_del_contexto(self, capa: dict) -> list:
        actual = (capa.get("contexto") or {}).get("servicio_actual") or {}
        candidatos = []
        for ident in [actual.get("clave")] + list(actual.get("alcance") or []):
            candidatos += self._familias(ident)
        candidatos = list(dict.fromkeys(candidatos))
        return [candidatos if len(candidatos) > 1 else candidatos[0]] if candidatos else []

    def _medidas(self, capa: dict, decision: dict) -> list:
        medidas = []
        for s in (capa.get("conductor") or {}).get("servicios") or []:
            campo = s.get("medida") or {}
            valor = campo.get("valor")
            if isinstance(valor, dict):
                valor = valor.get("valor")
            if isinstance(valor, (int, float)) and valor > 0:
                fams = self._de_clave(s.get("clave"), self._actual(capa, decision))
                medidas.append({"valor": float(valor), "servicio": fams or None})
        if not medidas:
            suelta = (capa.get("detalles") or {}).get("m2")
            if isinstance(suelta, (int, float)) and suelta > 0:
                medidas.append({"valor": float(suelta), "servicio": None})
        return medidas

    def comprender(self, texto: str) -> dict:
        from django.test import Client
        from apps.chatbot.models import ChatSession

        if self._n and self.pausa:
            time.sleep(self.pausa)
        self._n += 1
        mitad, fid = self._por_texto.get(texto, ("?", "?"))
        cliente = Client(REMOTE_ADDR=f"10.{60 + self._n // 60000}.{(self._n // 250) % 250}.{self._n % 250 + 1}")
        inicio = time.monotonic()
        r = cliente.post("/chatbot/api/mensaje/", {"message": texto}, content_type="application/json")
        reloj_ms = int((time.monotonic() - inicio) * 1000)
        cuerpo = r.json() if r.headers.get("Content-Type", "").startswith("application/json") else {}
        sesion = ChatSession.objects.filter(session_id=cuerpo.get("session_id")).first()
        capa = ((sesion.intake_state or {}).get("capa") or {}) if sesion else {}
        decision = capa.get("decision") or {}
        peticion = (capa.get("contexto") or {}).get("ultima_peticion")
        servicios = self._servicios(capa, decision)
        medidas = self._medidas(capa, decision)
        intencion, sin_equivalencia = intencion_del_turno(decision, peticion, servicios, medidas)
        if not servicios and intencion in ("precio", "quitar", "corregir"):
            servicios = self._servicio_del_contexto(capa)
        asistente = sesion.messages.filter(role="assistant").last() if sesion else None
        cliente_msg = sesion.messages.filter(role="user").last() if sesion else None
        frustracion = bool((cliente_msg and cliente_msg.es_queja) or (sesion and sesion.frustracion_nivel >= 2))
        fila = {
            "id": fid, "mitad": mitad, "texto": texto, "status": r.status_code,
            "origen": getattr(asistente, "origen", None), "duracion_ms": getattr(asistente, "duracion_ms", None),
            "reloj_ms": reloj_ms, "modelo": getattr(asistente, "modelo_nube", ""),
            "llamadas": getattr(asistente, "llamadas_modelo", []), "tokens": getattr(asistente, "tokens_contados", None),
            "motivo_descarte": getattr(asistente, "motivo_descarte", ""), "decision": decision,
            "ultima_peticion": peticion, "sin_equivalencia": sin_equivalencia,
            "predicho": {"servicios": servicios, "medidas": medidas, "intencion": intencion,
                         "frustracion": frustracion},
            "respuesta": (cuerpo.get("reply") or "")[:300],
        }
        with open(self.registro, "a", encoding="utf-8") as f:
            f.write(json.dumps(fila, ensure_ascii=False, default=str) + "\n")
        errores = [] if r.status_code == 200 else [f"HTTP {r.status_code}"]
        if sin_equivalencia:
            errores.append(f"sin_equivalencia {sin_equivalencia}")
        return {**fila["predicho"], "errores": errores}


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--modelo", choices=("nube", "local", "ninguno"), required=True,
                    help="proveedor de modelo del conductor (ninguno: sin red, solo para probar)")
    ap.add_argument("--mitad", choices=("ambas", "desarrollo", "reservada"), default="ambas")
    ap.add_argument("--salida", default=str(RAIZ / "resultados" / "comprension"))
    ap.add_argument("--registro", default="", help="ruta del JSONL por turno (por omisión, en --salida)")
    ap.add_argument("--pausa", type=float, default=None, help="segundos entre frases (nube: 12 por omisión)")
    args = ap.parse_args(argv)
    if args.modelo == "nube" and not os.environ.get("LLM_NUBE_CLAVE"):
        print("Falta LLM_NUBE_CLAVE (la clave de Groq) en el entorno de esta terminal.")
        return 2
    preparar_entorno(args.modelo)
    pausa = args.pausa if args.pausa is not None else (12.0 if args.modelo == "nube" else 0.0)
    os.environ["P8_PAUSA_S"] = str(pausa)
    sello = datetime.now().strftime("%Y%m%d_%H%M%S")
    os.environ["P8_REGISTRO"] = args.registro or str(Path(args.salida) / f"registro_conductor_{args.modelo}_{sello}.jsonl")
    sys.path.insert(0, str(AQUI))
    import medir_comprension as mc
    opciones = ["--proveedor", "proveedor_conductor:ProveedorConductor", "--mitad", args.mitad, "--salida", args.salida]
    if args.modelo != "ninguno":
        opciones.append("--permitir-red")
    codigo = mc.main(opciones)
    print(f"Registro por turno: {os.environ['P8_REGISTRO']}")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
