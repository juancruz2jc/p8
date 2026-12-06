# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/conductor_validador.py
# -----------------------------------------------------------------------------
# VALIDADOR DEL CÓDIGO EN MODO CONDUCTOR (docs/modo_conductor.md, sección 6).
# Nada de lo que propone el modelo se muestra ni se guarda sin pasar por aquí.
# validar(salida, estado, mensaje, contexto) -> Revision:
#   - actualizaciones: se aplica una SOLO si su evidencia aparece en el
#     mensaje del cliente y el valor pasa el tipado (TIPOS). Las que no, se
#     descartan (motivo en `descartadas`) sin reintento.
#   - respuesta: se RECHAZA (y se reintenta una vez) si trae datos de la
#     empresa no aprobados (cifras que no salen del mensaje, del estado ni de
#     DATOS_EMPRESA; garantía, horario o cobertura sin respaldo), eco de
#     datos personales, una pregunta repetida (I2) o por un dato ya sabido
#     (I1), una pregunta de datos en un modo sin pendiente, o una acción
#     desconocida.
#   - queja: un mensaje que es SOLO queja (meta_intencion.queja) no avanza
#     ningún paso: todas sus actualizaciones se descartan.
# Los motivos son códigos cortos, sin datos personales (van a la traza).
# correccion(motivos): el texto que se le explica al modelo en el reintento.
# Probar: python manage.py test apps.chatbot.test_conductor
# =============================================================================
"""Valida la salida del modelo en el turno del conductor."""

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Optional

from . import conductor_estado as ce
from . import conductor_modelo as cmod
from . import conductor_modos as modos

# Motivos (también son la clave de las explicaciones de la corrección).
SIN_JSON = "sin_json"
ACCION_INVALIDA = "accion_invalida"
SIN_RESPUESTA = "sin_respuesta"
DATO_NO_APROBADO = "dato_empresa_no_aprobado"
ECO_PERSONAL = "eco_datos_personales"
PREGUNTA_REPETIDA = "pregunta_repetida"
DATO_YA_SABIDO = "dato_ya_sabido"
PREGUNTA_SIN_PENDIENTE = "pregunta_en_modo_sin_pendiente"
SIN_EVIDENCIA = "sin_evidencia"
TIPO_INVALIDO = "tipo_invalido"
LINEAL_EN_M2 = "medida_lineal_en_m2"
SIN_CONSENTIMIENTO = "contacto_sin_consentimiento"
SOLO_REGLAS = "campo_solo_reglas"
QUEJA_NO_AVANZA = "queja_no_avanza"
FALTAN_MINIMOS = "cotizacion_sin_minimos"
# Normalizaciones (no rechazan: se auditan como descarte y la respuesta sigue).
ACCION_NORMALIZADA = "accion_normalizada"
PREGUNTA_DEL_FLUJO = "pregunta_del_flujo"

# Estos datos los piden las reglas en la fase de datos, nunca el modelo
# (el barrio o la ciudad SÍ los puede preguntar: son datos del proyecto).
CAMPOS_DEL_FLUJO = ("direccion", "zona", "referencia", "nombre", "telefono", "correo")
# Acciones que el modelo escribe con otro nombre (las de la ronda anterior,
# pedir_*, ahora son proponer_cotizacion).
SINONIMOS_ACCION = {
    "pedir_dato": "preguntar_dato", "preguntar": "preguntar_dato", "pregunta": "preguntar_dato",
    "ofrecer_contacto": "ofrecer_persona", "escalar": "ofrecer_persona", "pedir_persona": "ofrecer_persona",
    "despedirse": "cerrar", "despedida": "cerrar", "cerrar_conversacion": "cerrar",
    "pedir_autorizacion": "proponer_cotizacion", "cotizar": "proponer_cotizacion",
    "iniciar_solicitud": "proponer_cotizacion", "pedir_datos": "proponer_cotizacion",
    "pedir_consentimiento": "proponer_cotizacion", "pedir_contacto": "proponer_cotizacion",
    "pedir_ubicacion": "proponer_cotizacion", "proponer_solicitud": "proponer_cotizacion",
    "aceptar_y_avanzar": "responder", "responder_y_retomar": "responder", "confirmar": "responder",
}
# Mínimos de proponer_cotizacion: el trabajo, la medida o la cantidad (o que
# no la sabe) y el barrio o la ciudad.
NOMBRE_MINIMO = {"servicio": "el tipo de trabajo", "medida": "la medida o la cantidad",
                 "ubicacion": "el barrio o la ciudad"}

EXPLICACIONES = {
    SIN_JSON: "La salida no era un objeto JSON válido. Responde SOLO con el objeto JSON pedido.",
    ACCION_INVALIDA: "La acción no está en ACCIONES_PERMITIDAS, o usaste preguntar_dato con un campo que no es "
                     "del proyecto (solo servicio, cantidad, medida, ubicacion, plazo o espacio; nunca dirección, "
                     "referencia, nombre, celular ni correo).",
    FALTAN_MINIMOS: "Para proponer_cotizacion falta un dato mínimo. Pregúntalo con preguntar_dato.",
    SIN_RESPUESTA: "Falta el texto de «respuesta» o es demasiado largo (máximo 3 frases).",
    DATO_NO_APROBADO: "Afirmaste un precio, plazo, garantía, horario, cobertura o cifra que no está en "
                      "DATOS_EMPRESA. Quítalo y di que una persona del equipo lo confirma.",
    ECO_PERSONAL: "Repetiste un dato personal del cliente (teléfono, correo, dirección o nombre). Quítalo.",
    PREGUNTA_REPETIDA: "Tu pregunta es la misma que la anterior. No la repitas: reconoce lo dicho y sigue.",
    DATO_YA_SABIDO: "Preguntaste por un dato que ya está en «ya_sabido». No lo preguntes.",
    PREGUNTA_SIN_PENDIENTE: "En este modo no se piden datos: responde lo que el cliente dijo, sin preguntar datos.",
}

_CIFRA_PRECIO = re.compile(r"\$\s?\d|\d{1,3}(?:\.\d{3})+|\b\d+\s*(?:mil|millones?|pesos)\b", re.IGNORECASE)
# Afirmaciones de la empresa que exigen un dato aprobado.
_AFIRMACIONES = {
    "garantia": re.compile(r"garant"),
    "horario": re.compile(r"\bhorario|\batendemos de\b|\babrimos\b|\bde lunes a\b|\b\d{1,2}\s*(?:a\.?\s?m|p\.?\s?m)"),
    "cobertura": re.compile(r"\bcobertura\b|\bcubrimos\b|\bllegamos a\b|\btrabajamos en (?:todo|toda|todos)"),
    "plazo_obra": re.compile(r"\b(?:tarda|demora|dura|se hace en|queda list[oa] en)\w*\s+(?:unos?\s+)?\d+\s*(?:dias|semanas|meses)"),
}
_MARCAS = re.compile(r"\[(?:TELEFONO|CORREO|DIRECCION|DOCUMENTO|NUMERO|NOMBRE)\]")

# Palabras con las que una pregunta pide cada dato (para I1 y los modos).
PIDE_CAMPO = {
    "medida": re.compile(r"medida|cuanto mide|cuantos metros|metros cuadrados|\bm2\b|tamano|\barea\b|largo|ancho"),
    "ubicacion": re.compile(r"ciudad|municipio|barrio|donde (?:queda|es|esta|seria)|ubicacion|en que parte"),
    "plazo": re.compile(r"para cuando|en cuanto tiempo|plazo|que fecha|cuando (?:quieres|necesitas|te gustaria)"),
    "nombre": re.compile(r"tu nombre|como te llamas"),
    "telefono": re.compile(r"celular|telefono|numero de contacto|tu numero|whatsapp"),
    "correo": re.compile(r"correo|e-?mail"),
    "servicio": re.compile(r"que trabajo|que servicio|que necesitas hacer|que quieres hacer|que te gustaria hacer"),
    "cantidad": re.compile(r"cuant[oa]s (?:puertas|ventanas|unidades|piezas)|cantidad"),
    "zona": re.compile(r"urbana o rural"),
    "referencia": re.compile(r"referencia|nombre de la calle|punto (?:cercano|de interes)|como (?:llego|llegar)"),
    "direccion": re.compile(r"direccion|\bcalle\b|\bcarrera\b|nomenclatura|punto exacto|en el mapa"),
    "espacio": re.compile(r"tipo de espacio|que espacio|casa o (?:un )?apartamento|que tipo de (?:inmueble|lugar)"),
}
NO_SABE = ("no se", "no_se", "no sabe", "no lo se", "pendiente", "pendiente_visita")
CAMPOS_MODELO = ("servicio", "cantidad", "medida", "ubicacion", "zona", "referencia", "plazo", "espacio")
# Un servicio que en realidad es un lugar o una persona (nunca es el trabajo).
_NO_ES_SERVICIO = re.compile(r"\b(?:barrio|vereda|sector|urbanizacion|conjunto|vivo|me llamo|mi nombre|soy)\b|"
                             r"\[(?:NOMBRE|DIRECCION|TELEFONO|CORREO)\]")


@dataclass
class Revision:
    ok: bool
    plan: Optional[dict] = None
    motivos: list = field(default_factory=list)       # rechazos de la respuesta (reintento)
    descartadas: list = field(default_factory=list)   # actualizaciones descartadas (sin reintento)
    actualizaciones: list = field(default_factory=list)
    faltan: list = field(default_factory=list)        # mínimos de proponer_cotizacion
    accion: str = ""                                  # la acción propuesta (para el registro)


def norm(texto: str) -> str:
    t = unicodedata.normalize("NFKD", (texto or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9ñ.,\s]", " ", t)).strip()


def pregunta_final(texto: str) -> str:
    """La última pregunta del texto, normalizada ("" si no hay)."""
    lineas = [ln for ln in (texto or "").splitlines() if "?" in ln]
    if not lineas:
        return ""
    oraciones = [o for o in re.split(r"(?<=[.!?])\s+", lineas[-1]) if "?" in o]
    return norm(oraciones[-1].replace("¿", " ")) if oraciones else ""


def quitar_pregunta_final(texto: str) -> str:
    """El texto sin su última oración con «?» ("" si no queda nada)."""
    lineas = (texto or "").splitlines()
    for i in range(len(lineas) - 1, -1, -1):
        if "?" in lineas[i]:
            oraciones = re.split(r"(?<=[.!?])\s+", lineas[i])
            j = max(k for k, o in enumerate(oraciones) if "?" in o)
            lineas[i] = " ".join(oraciones[:j] + oraciones[j + 1:]).rstrip(" ¿")
            break
    return re.sub(r"\s+", " ", " ".join(lineas)).strip()


def faltan_minimos(estado: dict, nuevos=()) -> list:
    """Los mínimos de proponer_cotizacion que faltan (servicio, medida, ubicacion)."""
    nuevos = set(nuevos)
    faltan = []
    if "servicio" not in nuevos and not ce.sabe(estado, "servicio"):
        faltan.append("servicio")
    if not ({"medida", "cantidad"} & nuevos) and not (ce.sabe(estado, "medida") or ce.sabe(estado, "cantidad")):
        faltan.append("medida")
    if "ubicacion" not in nuevos and not ce.sabe(estado, "ubicacion"):
        faltan.append("ubicacion")
    return faltan


def misma_pregunta(a: str, b: str) -> bool:
    return bool(a and b) and (a == b or difflib.SequenceMatcher(None, a, b).ratio() >= 0.85)


def campos_preguntados(pregunta: str) -> set:
    return {c for c, regex in PIDE_CAMPO.items() if regex.search(pregunta or "")}


# ---------------------------------------------------------------------------
# Tipado de las actualizaciones
# ---------------------------------------------------------------------------
def _numero(valor) -> Optional[float]:
    try:
        v = float(str(valor).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return v


def tipar(act: dict, estado: dict) -> tuple:
    """(valor tipado, None) o (None, motivo)."""
    from .rules import regex_validators as rv
    nombre, valor = act.get("campo"), act.get("valor")
    if nombre == "servicio":
        texto = str(valor or "").strip()
        lugar = ce.sabido(estado["general"].get("ubicacion")) and \
            norm(texto) == norm(str(estado["general"]["ubicacion"]["valor"]))
        if lugar or _NO_ES_SERVICIO.search(norm(texto)) or _NO_ES_SERVICIO.search(texto):
            return None, TIPO_INVALIDO
        return (texto, None) if 2 <= len(texto) <= 60 else (None, TIPO_INVALIDO)
    if nombre == "espacio":
        texto = str(valor or "").strip()
        return (texto, None) if 2 <= len(texto) <= 40 and not re.search(r"\d{3,}", texto) else (None, TIPO_INVALIDO)
    if nombre == "cantidad":
        v = _numero(valor)
        return (int(v), None) if v is not None and v == int(v) and 1 <= v <= 1000 else (None, TIPO_INVALIDO)
    if nombre == "medida":
        if norm(str(valor if not isinstance(valor, dict) else valor.get("valor"))) in NO_SABE:
            # «No sé las medidas»: respondido; se toman en la visita.
            return {"valor": None, "unidad": None, "pendiente_visita": True}, None
        v = _numero(valor if not isinstance(valor, dict) else valor.get("valor"))
        unidad = (act.get("unidad") or (valor.get("unidad") if isinstance(valor, dict) else "") or "").lower()
        unidad = {"m²": "m2", "metros cuadrados": "m2", "metros lineales": "ml", "metros": "m", "metro": "m",
                  "unidades": "unidad"}.get(unidad, unidad)
        if v is None or not 0 < v < 100000 or unidad not in ce.UNIDADES:
            return None, TIPO_INVALIDO
        tipo = act.get("servicio") or ((ce.servicio_actual(estado) or {}).get("tipo") or {}).get("valor") or ""
        if unidad == "m2" and ce.es_lineal(tipo):
            return None, LINEAL_EN_M2
        return {"valor": v, "unidad": unidad}, None
    if nombre in ("ubicacion", "referencia"):
        texto = str(valor or "").strip()
        tope = 80 if nombre == "ubicacion" else 120
        if not 2 <= len(texto) <= tope or re.search(r"\d{7,}", texto):
            return None, TIPO_INVALIDO
        return texto, None
    if nombre == "zona":
        texto = norm(str(valor or ""))
        return (texto, None) if texto in ("urbana", "rural") else (None, TIPO_INVALIDO)
    if nombre == "plazo":
        v = _numero(valor)
        return (int(v), None) if v is not None and 1 <= v <= 1095 else (None, TIPO_INVALIDO)
    if nombre in ce.CAMPOS_CONTACTO:
        # Nombre, celular y correo los toman las reglas (con formato); antes
        # del consentimiento, solo en memoria (conductor_datos).
        return None, SIN_CONSENTIMIENTO if not ce.sabido(estado["general"].get("consentimiento")) else SOLO_REGLAS
    return None, SOLO_REGLAS  # consentimiento y solicitud: solo botones y el flujo


def _con_evidencia(act: dict, mensaje: str) -> bool:
    evidencia = norm(str(act.get("evidencia") or ""))
    return len(evidencia) >= 2 and evidencia in norm(mensaje)


# ---------------------------------------------------------------------------
# Revisión completa
# ---------------------------------------------------------------------------
def validar(salida: Optional[str], estado: dict, mensaje: str, contexto: dict) -> Revision:
    """contexto: {"datos_empresa": [...], "ultima_pregunta": str, "es_queja": bool,
    "nombres": [...], "pregunta_para": fn(accion, campo) -> la pregunta que agregará el código}"""
    datos = cmod.leer_json(salida)
    if datos is None:
        return Revision(False, motivos=[SIN_JSON])
    motivos, descartadas, aplicables = [], [], []
    accion = str(datos.get("accion") or "responder").strip()
    campo_pedido = str(datos.get("campo") or "").strip() or None
    respuesta = re.sub(r"\s+", " ", str(datos.get("respuesta") or "")).strip()
    # La acción: un sinónimo se normaliza; una acción no permitida en este modo
    # (o preguntar_dato de un dato que no es del proyecto) se corrige con la
    # lista de ACCIONES_PERMITIDAS y, en el último intento, se normaliza a
    # «responder» (nunca se pierde una respuesta válida por esto).
    accion = SINONIMOS_ACCION.get(accion, accion)
    propuesta = accion
    permitidas = tuple(contexto.get("acciones") or cmod.ACCIONES)
    ultimo = bool(contexto.get("ultimo_intento"))
    invalida = accion not in permitidas or (accion == "preguntar_dato"
                                            and campo_pedido not in cmod.CAMPOS_PREGUNTABLES)
    if invalida and not ultimo:
        motivos.append(ACCION_INVALIDA)
    elif invalida:
        accion, campo_pedido = "responder", None
        descartadas.append(ACCION_NORMALIZADA)
    # Una pregunta del texto por la dirección, la referencia o el contacto (o
    # cualquier pregunta de datos en la fase de datos): la hacen las reglas.
    vetados = set(PIDE_CAMPO) if contexto.get("fase_datos") else set(CAMPOS_DEL_FLUJO)
    if campos_preguntados(pregunta_final(respuesta)) & vetados:
        sin_pregunta = quitar_pregunta_final(respuesta)
        if sin_pregunta:
            respuesta = sin_pregunta
            descartadas.append(PREGUNTA_DEL_FLUJO)
    if not respuesta or len(respuesta) > 600:
        motivos.append(SIN_RESPUESTA)

    # Actualizaciones: evidencia + tipado; una queja pura no avanza nada.
    lista = datos.get("actualizaciones") or []
    for act in lista if isinstance(lista, list) else []:
        permitidos = CAMPOS_MODELO + ("consentimiento",) + ce.CAMPOS_CONTACTO
        if not isinstance(act, dict) or act.get("campo") not in permitidos:
            descartadas.append(TIPO_INVALIDO if isinstance(act, dict) and act.get("campo") else SOLO_REGLAS)
            continue
        if contexto.get("es_queja"):
            descartadas.append(QUEJA_NO_AVANZA)
            continue
        if not _con_evidencia(act, mensaje):
            descartadas.append(SIN_EVIDENCIA)
            continue
        valor, motivo = tipar(act, estado)
        if motivo:
            descartadas.append(motivo)
            continue
        aplicables.append({"campo": act["campo"], "valor": valor, "servicio": act.get("servicio"),
                           "evidencia": str(act.get("evidencia"))[:80]})

    # proponer_cotizacion: solo con los mínimos (contando lo de este mensaje).
    faltan = []
    if accion == "proponer_cotizacion":
        faltan = faltan_minimos(estado, [a["campo"] for a in aplicables])
        if faltan and not ultimo:
            motivos.append(FALTAN_MINIMOS)
        elif faltan:
            accion, campo_pedido = "preguntar_dato", faltan[0]
            descartadas.append(ACCION_NORMALIZADA)
    if respuesta:
        motivos += _revisar_respuesta(respuesta, accion, campo_pedido, estado, mensaje, contexto, aplicables)
    if motivos:
        return Revision(False, motivos=sorted(set(motivos)), descartadas=descartadas, actualizaciones=aplicables,
                        faltan=faltan, accion=propuesta)
    plan = {"accion": accion, "campo": campo_pedido, "respuesta": respuesta}
    return Revision(True, plan=plan, descartadas=descartadas, actualizaciones=aplicables, faltan=faltan,
                    accion=propuesta)


def _revisar_respuesta(respuesta: str, accion: str, campo_pedido: Optional[str], estado: dict, mensaje: str,
                       contexto: dict, aplicables: list) -> list:
    from . import llm_cliente, validador_asesor
    motivos = []
    n = norm(respuesta)
    aprobados = " ".join(contexto.get("datos_empresa") or [])
    # Cifras: solo las del mensaje, el estado o los datos aprobados.
    permitidos = [mensaje, aprobados, str(ce.para_modelo(estado))] + list(contexto.get("cifras_extra") or [])
    if validador_asesor.cifras_inventadas(respuesta, permitidos) or (
            _CIFRA_PRECIO.search(respuesta) and not _CIFRA_PRECIO.search(aprobados)):
        motivos.append(DATO_NO_APROBADO)
    n_aprobados = norm(aprobados)
    for regex in _AFIRMACIONES.values():
        if regex.search(n) and not regex.search(n_aprobados):
            motivos.append(DATO_NO_APROBADO)
            break
    # Eco de datos personales (en crudo o la marca de enmascarado).
    nombres = [x for x in (contexto.get("nombres") or []) if x and len(x) >= 3]
    if (llm_cliente._TELEFONO.search(respuesta) or llm_cliente._CORREO.search(respuesta)
            or llm_cliente._DIRECCION.search(respuesta) or _MARCAS.search(respuesta)
            or any(re.search(rf"\b{re.escape(norm(x))}\b", n) for x in nombres)):
        motivos.append(ECO_PERSONAL)
    # La pregunta que verá el cliente: la del modelo o la que agregará el código.
    pregunta_para = contexto.get("pregunta_para") or (lambda _a, _c: "")
    agregada = pregunta_para(accion, campo_pedido) or ""
    pregunta = pregunta_final(respuesta) or pregunta_final(agregada) or norm(agregada)
    if misma_pregunta(pregunta, norm(contexto.get("ultima_pregunta") or "")):
        motivos.append(PREGUNTA_REPETIDA)
    nuevos = {a["campo"] for a in aplicables}
    sabidos = {c for c in cmod.CAMPOS_PREGUNTABLES + ce.CAMPOS_CONTACTO if ce.sabe(estado, c)} - nuevos
    preguntados = campos_preguntados(pregunta_final(respuesta))
    if accion == "preguntar_dato" and campo_pedido:
        preguntados.add(campo_pedido)
    if preguntados & (sabidos | nuevos):
        motivos.append(DATO_YA_SABIDO)
    modo = estado.get("modo")
    if modo in (modos.CONTACTO, modos.ENVIADA, modos.CERRADA) and (
            accion in ("preguntar_dato", "proponer_cotizacion") or (preguntados & set(PIDE_CAMPO))):
        motivos.append(PREGUNTA_SIN_PENDIENTE)
    return motivos


def correccion(motivos: list, acciones=None, faltan=None) -> str:
    """Lo que se le explica al modelo en el reintento: qué falló, las acciones
    permitidas en este modo y estado, y qué se espera."""
    partes = [EXPLICACIONES[m] for m in motivos if m in EXPLICACIONES]
    if faltan:
        partes.append("Falta: " + ", ".join(NOMBRE_MINIMO.get(f, f) for f in faltan) + ".")
    if acciones:
        partes.append("ACCIONES_PERMITIDAS ahora: " + ", ".join(acciones) + ".")
    return "Tu salida anterior fue rechazada. " + " ".join(partes) + " Devuelve el JSON corregido."
