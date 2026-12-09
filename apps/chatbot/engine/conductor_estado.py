# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/conductor_estado.py
# -----------------------------------------------------------------------------
# ESTADO ÚNICO DEL MODO CONDUCTOR (docs/modo_conductor.md). Una estructura
# serializable por conversación, en capa["conductor"]: la FICHA (por servicio
# y general), la SOLICITUD, el MODO y la pregunta pendiente. Es la fuente de
# verdad del conductor: lo que el modelo lee y lo único que el validador deja
# cambiar.
# - Cada campo es {"valor", "origen", "evidencia"}; origen: "dicho" (el
#   cliente lo escribió), "deducido" (lo propuso el modelo sin evidencia
#   literal) o "confirmado" (botón, validador o paso del flujo). Solo «dicho»
#   y «confirmado» cuentan como «ya sabido» (sabido()).
# - Servicios: lista; la clave es el servicio normalizado (clave_servicio),
#   así un dato de un paso nunca crea un servicio duplicado.
# - Medida: {"valor", "unidad"} con unidad m2 | ml | unidad. Un servicio
#   LINEAL (canal, cerca, baranda...; es_lineal) se mide en metros lineales.
# - No duplica: los detalles de obra (detalles_obra/medidas_obra) y los datos
#   del flujo (sesion.datos: municipio, zona, nombre, celular, correo,
#   autorización, visita) se LEEN en sincronizar(); lo que el conductor
#   aprende se ESCRIBE también en capa["detalles"] (espejo) para que la red
#   de seguridad (reglas, I1) lo conozca.
# - N18: sincronizar() trae también los servicios que eligió el árbol o la
#   idea (servicios_del_flujo; origen «confirmado», con flujo_id): un turno
#   de reglas o de botón deja el servicio en la ficha y nunca se vuelve a
#   preguntar el trabajo. marcar_pendiente_en_flujo() lleva un «no sé las
#   medidas» al servicio del flujo (area_pendiente).
# - N32: un servicio libre (fuera del catálogo) nunca recibe en sincronizar()
#   los m² de la ficha de detalles (eran de otro servicio).
# Probar: python manage.py test apps.chatbot.test_conductor
# N45 (2c): sincronizar no pone los m² de la ficha de detalles en un trabajo
# por unidad (servicio["por_unidad"]).
# N47 (4): ni en un trabajo agregado después de otro que ya tiene medida o
# cantidad (esos m² son del otro trabajo; el nuevo se pregunta).
# =============================================================================
"""Ficha + solicitud + modo del modo conductor (serializable, en la capa)."""

import re
import unicodedata
from typing import Optional

CLAVE = "conductor"
DICHO, DEDUCIDO, CONFIRMADO = "dicho", "deducido", "confirmado"
ORIGENES = (DICHO, DEDUCIDO, CONFIRMADO)
UNIDADES = ("m2", "ml", "m", "unidad")

# Campos de un servicio y campos generales (los únicos que se pueden cambiar).
CAMPOS_SERVICIO = ("cantidad", "medida")
CAMPOS_GENERALES = ("ubicacion", "zona", "referencia", "plazo", "espacio", "nombre", "telefono", "correo",
                    "consentimiento")
# UN SOLO ESTADO: estos datos viven en el flujo (sesion.datos, sesion.finalizada)
# o, antes del consentimiento, en la memoria de conductor_datos. El conductor
# los LEE en cada turno (sincronizar) y NUNCA guarda una copia en la capa.
CAMPOS_DEL_FLUJO = ("referencia", "nombre", "telefono", "correo", "consentimiento")
CAMPOS_SOLICITUD = ("enviada", "visita_agendada", "visita_fecha", "visita_por_coordinar", "persona_solicitada")
CAMPOS_CONTACTO = ("nombre", "telefono", "correo")

# Trabajos que se miden en metros lineales, no en m².
_LINEALES = re.compile(r"\b(canal|canales|canaleta|canaletas|cerca|cercas|cerco|baranda|barandas|barandal|barandales|"
                       r"pasamanos|cornisa|cornisas|guardaescoba|guardaescobas|zocalo|zocalos|bajante|bajantes|"
                       r"cerramiento|cerramientos|alero|aleros|flanche|flanches|malla|mallas)\b")


def _norm(texto: str) -> str:
    t = unicodedata.normalize("NFKD", (texto or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9ñ\s]", " ", t)).strip()


def es_lineal(tipo: str) -> bool:
    return bool(_LINEALES.search(_norm(tipo)))


def clave_servicio(tipo: str) -> str:
    """«Arreglar las canaletas» y «arreglo de canaleta» -> la misma clave."""
    from . import lexico
    palabras = [lexico.singular(p) for p in _norm(tipo).split() if len(p) > 2]
    vacias = {"del", "las", "los", "una", "uno", "por", "para", "con", "mis", "que", "quiero", "necesito"}
    return " ".join(sorted({p for p in palabras if p not in vacias})) or _norm(tipo)


def nuevo() -> dict:
    return {"modo": "explorando", "servicios": [], "general": {}, "solicitud": {},
            "pendiente": None, "preguntas": [], "rechazos": [], "turnos": 0}


def de_capa(capa: Optional[dict]) -> dict:
    estado = (capa or {}).get(CLAVE)
    if not isinstance(estado, dict):
        return nuevo()
    base = nuevo()
    base.update(estado)
    return base


def guardar(capa: dict, estado: dict) -> None:
    """Guarda el estado SIN las copias de los datos del flujo (un solo estado)."""
    guardado = {k: v for k, v in estado.items() if k not in ("solicitud", "fase_datos")}
    guardado["general"] = {k: v for k, v in (estado.get("general") or {}).items() if k not in CAMPOS_DEL_FLUJO}
    capa[CLAVE] = guardado


def campo(valor, origen: str, evidencia: str = "") -> dict:
    return {"valor": valor, "origen": origen if origen in ORIGENES else DEDUCIDO, "evidencia": (evidencia or "")[:80]}


def sabido(c: Optional[dict]) -> bool:
    """¿Cuenta como «ya sabido»? Solo lo dicho por el cliente o confirmado."""
    return bool(c) and c.get("valor") not in (None, "", []) and c.get("origen") in (DICHO, CONFIRMADO)


# N40: palabras de introducción que no cambian el trabajo («tengo en mente
# poner unas rejas» = «rejas»). Solo para comparar (clave_suelta); la clave
# guardada no cambia.
_INTRODUCCION = {"tengo", "tener", "mente", "pensando", "pienso", "pensaba", "gustaria", "quisiera", "poner",
                 "instalar", "colocar", "hacer", "montar", "tambien", "ademas", "estoy", "unas", "unos", "una",
                 "uno", "sea"}


def clave_suelta(tipo: str) -> str:
    """N40: la clave sin las palabras de introducción (para deduplicar)."""
    palabras = [p for p in clave_servicio(tipo).split() if p not in _INTRODUCCION]
    return " ".join(palabras) or clave_servicio(tipo)


def servicio(estado: dict, tipo: str) -> Optional[dict]:
    clave = clave_servicio(tipo)
    exacto = next((s for s in estado["servicios"] if s.get("clave") == clave), None)
    if exacto is not None:
        return exacto
    # N40: «poner unas rejas» cuando ya están «rejas»: el mismo trabajo.
    suelta = clave_suelta(tipo)
    return next((s for s in estado["servicios"] if s.get("clave") and clave_suelta(s["clave"]) == suelta), None)


def agregar_servicio(estado: dict, tipo: str, origen: str, evidencia: str = "") -> dict:
    """El servicio con esa clave (nunca uno duplicado)."""
    existente = servicio(estado, tipo)
    if existente is not None:
        if origen in (DICHO, CONFIRMADO) and existente["tipo"].get("origen") == DEDUCIDO:
            existente["tipo"] = campo(existente["tipo"]["valor"], origen, evidencia)
        return existente
    nuevo_servicio = {"clave": clave_servicio(tipo), "tipo": campo(tipo.strip()[:60], origen, evidencia),
                      "lineal": es_lineal(tipo)}
    estado["servicios"].append(nuevo_servicio)
    return nuevo_servicio


def servicio_actual(estado: dict) -> Optional[dict]:
    return estado["servicios"][-1] if estado["servicios"] else None


def sabe(estado: dict, nombre: str) -> bool:
    """¿El dato ya está en la ficha (dicho o confirmado)? Para I1."""
    if nombre in CAMPOS_SERVICIO:
        actual = servicio_actual(estado)
        return bool(actual) and sabido(actual.get(nombre))
    if nombre == "servicio":
        return any(sabido(s.get("tipo")) for s in estado["servicios"])
    return sabido(estado["general"].get(nombre))


# ---------------------------------------------------------------------------
# Lectura de lo que ya saben los otros módulos (sin duplicar su lógica)
# ---------------------------------------------------------------------------
def sincronizar(sesion, estado: dict) -> dict:
    """Trae al estado lo que el flujo y la ficha de detalles ya confirmaron."""
    from . import detalles_obra
    from . import conductor_datos
    datos = getattr(sesion, "datos", None) or {}
    general = estado["general"]
    # Datos del flujo: SIEMPRE desde su única fuente (nunca una copia vieja).
    retenidos = conductor_datos.retenidos()
    fuente = {
        "referencia": datos.get("referencia") or retenidos.get("referencia"),
        "nombre": datos.get("nombre") or retenidos.get("nombre"),
        "telefono": datos.get("celular") or retenidos.get("celular"),
        "correo": datos.get("email") or retenidos.get("email"),
        "consentimiento": bool(datos.get("autorizacion_datos_fecha")) or None,
    }
    for nombre, valor in fuente.items():
        if valor in (None, "", []):
            general.pop(nombre, None)
        else:
            general[nombre] = campo(valor, CONFIRMADO, "flujo")
    lectura = {
        "ubicacion": datos.get("ubicacion_municipio") or datos.get("municipio"),
        "zona": datos.get("ubicacion_zona"),
        "plazo": datos.get("plazo_dias"),
    }
    for nombre, valor in lectura.items():
        if valor not in (None, "", []) and not sabido(general.get(nombre)):
            general[nombre] = campo(valor, CONFIRMADO, "flujo")
    detalles = detalles_obra.de_capa(getattr(sesion, "capa", None))
    if detalles.get("ciudad") and not sabido(general.get("ubicacion")):
        general["ubicacion"] = campo(detalles["ciudad"], DICHO, "detalles")
    if detalles.get("plazo_dias") and not sabido(general.get("plazo")):
        general["plazo"] = campo(detalles["plazo_dias"], DICHO, "detalles")
    sincronizar_servicios_del_flujo(sesion, estado)
    if estado.get("modalidad"):
        for s in estado["servicios"]:
            s.setdefault("modalidad", estado["modalidad"])  # N47 (2c): también los trabajos nuevos
    actual = servicio_actual(estado)
    # N24: con dos o más trabajos sin medida lineal, una medida suelta es
    # ambigua: no se le asigna sola al último (la decide conductor._medida_ambigua).
    varios = len([s for s in estado["servicios"] if not s.get("lineal") and not s.get("libre")]) >= 2
    # N32 (Parte 1): un trabajo fuera del catálogo («instalar una piscina») nunca
    # recibe los m² de la ficha de detalles (son de otro servicio).
    # N45 (2c): ni a un trabajo por unidad (sanitario, ventanas): sus medidas
    # van en «dimension» (conductor_memoria), no como m² del trabajo.
    # N47 (4): ni al trabajo que se agrega después de otro que ya tiene su
    # medida (goteras de 30 m² + «también quiero pintar»: la pintura no es de
    # 30 m²); esos m² de la ficha de detalles son del otro trabajo.
    otro_con_medida = any(s is not actual and (sabido(s.get("medida")) or sabido(s.get("cantidad")))
                          for s in estado["servicios"])
    if actual is not None and not sabido(actual.get("medida")) and not varios and not actual.get("libre") \
            and not actual.get("por_unidad") and not otro_con_medida:
        from . import medidas_obra
        if detalles.get("medidas"):
            actual["medida"] = campo({"valor": medidas_obra.total(detalles["medidas"]), "unidad": "m2"}, DICHO,
                                     "detalles")
        elif detalles.get("m2") and not actual.get("lineal"):
            actual["medida"] = campo({"valor": float(detalles["m2"]), "unidad": "m2"}, DICHO, "detalles")
    solicitud = estado["solicitud"] = {}
    if getattr(sesion, "finalizada", False):
        solicitud["enviada"] = campo(True, CONFIRMADO, "flujo")
        etiqueta = datos.get("horario_visita_etiqueta") if datos.get("horario_visita") else None
        if etiqueta:
            solicitud["visita_agendada"] = campo(True, CONFIRMADO, "flujo")
            solicitud["visita_fecha"] = campo(str(etiqueta), CONFIRMADO, "flujo")
        else:
            # Sin franja (ningún horario le sirvió o no había): por coordinar.
            solicitud["visita_por_coordinar"] = campo(True, CONFIRMADO, "flujo")
    from . import contacto_persona
    if contacto_persona.registrado(getattr(sesion, "capa", None) or {}):
        solicitud["persona_solicitada"] = campo(True, CONFIRMADO, "flujo")
    from . import servicios_reglas
    servicios_reglas.refinar(estado)  # N30: el trabajo concreto reemplaza al genérico
    return estado


def servicios_del_flujo(sesion) -> list:
    """N18 (Parte 2.2): los servicios que eligió el árbol o la idea (botón,
    «toda la casa», el menú): los acumulados y el que está en curso. No
    incluye los que el conductor mismo pasó a la solicitud (conductor_clave)."""
    lista = [s for s in (getattr(sesion, "servicios_acumulados", None) or []) if isinstance(s, dict)]
    actual = getattr(sesion, "arbol_resultado", None)
    if isinstance(actual, dict) and actual.get("nombre") and not any(
            s.get("servicio_id") == actual.get("servicio_id") for s in lista):
        lista.append(actual)
    return [s for s in lista if s.get("nombre") and not s.get("conductor_clave")]


def _medida_del_flujo(servicio_flujo: dict) -> Optional[dict]:
    if servicio_flujo.get("area_o_longitud") not in (None, ""):
        cobro = str(servicio_flujo.get("unidad_cobro") or "")
        unidad = "m2" if cobro.startswith(("m²", "m2")) else ("ml" if cobro.startswith("ml") else "unidad")
        try:
            return {"valor": float(servicio_flujo["area_o_longitud"]), "unidad": unidad}
        except (TypeError, ValueError):
            return None
    if servicio_flujo.get("area_pendiente"):
        return {"valor": None, "unidad": None, "pendiente_visita": True}
    return None


def _trabajo_en_curso(sesion) -> Optional[str]:
    """El trabajo que las reglas están precisando (p. ej. «la pintura de las
    paredes» mientras se elige empaste o pintura), o None."""
    pendiente = getattr(sesion, "pregunta_pendiente", None) or {}
    trabajo = pendiente.get("trabajo") if isinstance(pendiente, dict) else None
    if not isinstance(trabajo, dict):
        return None
    from . import idea_primero
    nombre = idea_primero._nombre_corto(trabajo)
    return None if nombre in ("ese trabajo", "un trabajo especial") else nombre


def sincronizar_servicios_del_flujo(sesion, estado: dict) -> None:
    """El servicio elegido por las reglas o el árbol queda en la ficha del
    conductor (confirmado), con su medida si el flujo ya la tiene. El trabajo
    que las reglas todavía precisan entra como provisional (flujo_tmp) y sale
    cuando deja de estar en curso."""
    en_curso = _trabajo_en_curso(sesion)
    clave_curso = clave_servicio(en_curso) if en_curso else None
    estado["servicios"] = [s for s in estado["servicios"]
                           if not s.get("flujo_tmp") or s.get("clave") == clave_curso]
    for s in servicios_del_flujo(sesion):
        destino = agregar_servicio(estado, str(s["nombre"]), CONFIRMADO, "flujo")
        destino["flujo_id"] = s.get("servicio_id")
        destino["flujo_categoria"] = s.get("categoria")  # N19: clave del catálogo
        medida = _medida_del_flujo(s)
        if medida is not None and not sabido(destino.get("medida")):
            destino["medida"] = campo(medida, CONFIRMADO, "flujo")
    if en_curso and servicio(estado, en_curso) is None:
        agregar_servicio(estado, en_curso, CONFIRMADO, "flujo")["flujo_tmp"] = True


def marcar_pendiente_en_flujo(sesion, servicio_: dict) -> None:
    """«No sé las medidas» del servicio de la ficha: el servicio del flujo que
    le corresponde queda con el área pendiente de la visita."""
    ident = (servicio_ or {}).get("flujo_id")
    if not ident:
        return
    for s in servicios_del_flujo(sesion):
        if s.get("servicio_id") == ident and s.get("area_o_longitud") in (None, ""):
            s["area_pendiente"] = True


def aprobados_del_estado(estado: dict) -> list:
    """Lo que el estado de la solicitud afirma (cuenta como aprobado para el
    validador: la fecha de la visita, «por coordinar», enviada, persona)."""
    solicitud = estado.get("solicitud") or {}
    textos = []
    if sabido(solicitud.get("enviada")):
        textos.append("Solicitud enviada.")
    if sabido(solicitud.get("visita_fecha")):
        textos.append(f"Visita técnica agendada para el {solicitud['visita_fecha']['valor']}.")
    if sabido(solicitud.get("visita_por_coordinar")):
        textos.append("Visita por coordinar: el equipo se pondrá en contacto para acordar el día.")
    if sabido(solicitud.get("persona_solicitada")):
        textos.append("Una persona del equipo contactará al cliente.")
    return textos


def espejo_detalles(capa: dict, estado: dict) -> None:
    """Lo que aprendió el conductor, también en capa["detalles"] (la red de
    seguridad e I1 lo leen ahí)."""
    from . import detalles_obra
    detalles = detalles_obra.de_capa(capa)
    actual = servicio_actual(estado)
    medida = (actual or {}).get("medida")
    if sabido(medida) and not medida["valor"].get("pendiente_visita") and medida["valor"].get("unidad") == "m2" \
            and not detalles.get("m2") \
            and not detalles.get("medidas"):
        detalles["m2"] = float(medida["valor"]["valor"])
    plazo = estado["general"].get("plazo")
    if sabido(plazo) and isinstance(plazo["valor"], (int, float)) and not detalles.get("plazo_dias"):
        detalles["plazo_dias"] = int(plazo["valor"])
    if detalles:
        capa[detalles_obra.CLAVE] = detalles


def espejo_idea(sesion, estado: dict) -> None:
    """La medida y el plazo sabidos, también en sesion.idea_aplicada: la toma
    de datos de siempre ya no los pregunta (ConversationManager._datos_de_idea).
    SOLO antes de la toma de datos: esa lista de pasos queda fija al empezar
    (cambiarla a mitad corre el índice y se saltaría un paso)."""
    if getattr(sesion, "en_contacto", False) or getattr(sesion, "finalizada", False):
        return
    actual = servicio_actual(estado)
    medida = (actual or {}).get("medida")
    plazo = estado["general"].get("plazo")
    idea = dict(getattr(sesion, "idea_aplicada", None) or {})
    cambio = False
    if sabido(medida) and medida["valor"].get("pendiente_visita"):
        # «No sé»: con un solo servicio, el flujo ya no pregunta el área.
        servicios = getattr(sesion, "servicios_acumulados", None) or []
        if len(servicios) == 1 and not servicios[0].get("area_pendiente") \
                and servicios[0].get("area_o_longitud") is None:
            servicios[0]["area_pendiente"] = True
    elif sabido(medida) and medida["valor"].get("unidad") == "m2" and (
            not idea.get("area") or len(estado["servicios"]) == 1):
        # N23: con un solo trabajo, la medida corregida («mejor son 60») también
        # en el «Área» del resumen (antes quedaba la primera).
        nueva = float(medida["valor"]["valor"])
        cambio = idea.get("area") != nueva
        idea["area"] = nueva
    if sabido(plazo) and isinstance(plazo["valor"], (int, float)) and not idea.get("plazo_dias"):
        idea["plazo_dias"] = int(plazo["valor"])
        cambio = True
    if cambio:
        idea.setdefault("pendientes", [])
        sesion.idea_aplicada = idea


def texto_servicio(servicio_: dict) -> str:
    """«arreglar la canal de unos 6 metros de largo»: el trabajo con su medida
    (valores normalizados por el código), para el flujo de la solicitud."""
    tipo = servicio_["tipo"]["valor"]
    medida = servicio_.get("medida")
    if not sabido(medida) or medida["valor"].get("pendiente_visita"):
        return tipo
    valor, unidad = medida["valor"]["valor"], medida["valor"]["unidad"]
    nombre = {"m2": "m²", "ml": "metros de largo", "m": "metros", "unidad": "unidades"}[unidad]
    return f"{tipo} de unos {float(valor):g} {nombre}".replace(".", ",")


# ---------------------------------------------------------------------------
# Para el modelo: el estado sin datos personales
# ---------------------------------------------------------------------------
def para_modelo(estado: dict) -> dict:
    """Ficha, solicitud, modo y pendiente; los datos de contacto solo como
    «dado» / «falta» (nunca el valor)."""
    def valor(c):
        return None if not c else {"valor": c.get("valor"), "origen": c.get("origen")}

    general = {}
    for nombre in CAMPOS_GENERALES:
        c = estado["general"].get(nombre)
        if nombre in CAMPOS_CONTACTO:
            general[nombre] = "dado" if sabido(c) else "falta"
        elif nombre == "referencia":
            general[nombre] = "dada" if sabido(c) else "falta"
        else:
            general[nombre] = valor(c)
    servicios = []
    for s in estado["servicios"]:
        servicios.append({"tipo": s["tipo"]["valor"], "lineal": bool(s.get("lineal")),
                          "unidad_medida": "ml" if s.get("lineal") else "m2",
                          "cantidad": valor(s.get("cantidad")), "medida": valor(s.get("medida"))})
    solicitud = {n: valor(estado["solicitud"].get(n)) for n in CAMPOS_SOLICITUD}
    pendiente = estado.get("pendiente")
    # El nombre nunca sale: el modelo escribe la marca {nombre} y el código la
    # reemplaza (conductor.con_nombre), como máximo en 1 de cada 3 respuestas.
    nombre = "{nombre}" if sabido(estado["general"].get("nombre")) and estado.get("puede_usar_nombre") else None
    return {"modo": estado["modo"], "fase_datos": estado.get("fase_datos"), "servicios": servicios,
            "general": general, "solicitud": solicitud, "nombre_cliente": nombre,
            "pregunta_pendiente": (pendiente or {}).get("campo") if estado["modo"] == "recogiendo_solicitud" else None,
            "ya_sabido": sorted(n for n in ("servicio",) + CAMPOS_SERVICIO + CAMPOS_GENERALES if sabe(estado, n))}
