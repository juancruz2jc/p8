# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/ficha_historial.py
# -----------------------------------------------------------------------------
# HISTORIAL DE LA FICHA CON DESHACER (dic-2026, Parte 1 de G25). La «ficha»
# es lo que el chat tiene anotado del trabajo del cliente:
#   - servicio:  servicios ya agregados a la solicitud (servicios_acumulados);
#   - en_curso:  el servicio del árbol que se está cotizando (arbol_resultado);
#   - pendiente: el trabajo de la pregunta abierta («¿empaste o solo pintura?»);
#   - cola:      trabajos que esperan turno (sesion.trabajos, «vamos por partes»);
#   - dato:      datos de contacto validados (solo el campo, nunca el valor).
# En cada turno (capa_intencion.atender) se toma una instantánea antes y
# después; cada diferencia queda en capa["ficha"]["historial"] con el turno,
# el ORIGEN (reglas, modelo o cliente) y el DISPARADOR (qué palabra o regla
# lo activó: traza_turno.marcar_disparador). Sin migración: vive en la sesión.
# - deshacer(): quita SOLO el elemento corregido (y, si era el último
#   cambio, restaura la pregunta que había antes); el resto queda igual.
# - resumen(): «la pintura de las paredes en tu casa» con nombres del
#   catálogo o del léxico; nunca la frase del cliente.
# - candidatos(): lo que se puede quitar, para la corrección del cliente
#   (reparacion.py decide si es claro o si hay que preguntar).
# G26 (dic-2026): resumen() agrega « de dos pisos» a «tu casa» si la ficha
#   (capa["detalles"]) lo tiene.
# Probar: python manage.py test apps.chatbot.test_reparacion_ficha
# =============================================================================
"""Historial de cambios de la ficha (con deshacer) y su resumen."""

import hashlib
from typing import Optional

from . import lexico

CLAVE = "ficha"
MAX_HISTORIAL = 30
REGLAS, MODELO, CLIENTE = "reglas", "modelo", "cliente"

# Cómo nombrar el lugar en el resumen (ids de lexico_servicios.json#espacios).
ESPACIOS = {
    "casa": "tu casa", "apartamento": "tu apartamento", "local": "tu local", "oficina": "tu oficina",
    "bodega": "tu bodega", "finca": "tu finca", "lote": "tu lote", "cuarto": "el cuarto", "cocina": "la cocina",
    "bano": "el baño", "sala": "la sala", "antejardin": "el antejardín", "patio": "el patio",
    "zona_de_ropas": "la zona de ropas",
}
ORDEN_TIPOS = ("servicio", "en_curso", "pendiente", "cola")


# ---------------------------------------------------------------------------
# Instantánea
# ---------------------------------------------------------------------------
def _id_trabajo(trabajo: dict) -> str:
    return str(trabajo.get("clave") or trabajo.get("familia") or trabajo.get("especial")
               or lexico.normalizar(trabajo.get("nombre") or "")[:40] or "especial")


def nombre_trabajo(trabajo: dict) -> str:
    """El nombre del catálogo o del léxico (idea_primero._nombre_corto)."""
    from .idea_primero import _nombre_corto
    return _nombre_corto(trabajo)


def _minuscula(nombre: str) -> str:
    return (nombre[:1].lower() + nombre[1:]) if nombre else nombre


def _espacio(texto: str) -> Optional[str]:
    espacios = lexico.espacios_en(texto or "")
    return espacios[0] if espacios else None


def instantanea(sesion) -> dict:
    """{id: elemento} de lo que la ficha tiene anotado ahora."""
    items = {}
    for servicio in getattr(sesion, "servicios_acumulados", None) or []:
        sid = str(servicio.get("servicio_id") or servicio.get("nombre") or "")
        if sid:
            items[f"servicio:{sid}"] = {"tipo": "servicio", "nombre": _minuscula(servicio.get("nombre") or ""),
                                        "clave": sid}
    resultado = getattr(sesion, "arbol_resultado", None) or {}
    sid = str(resultado.get("servicio_id") or "")
    if getattr(sesion, "en_arbol", False) and sid and f"servicio:{sid}" not in items:
        items[f"en_curso:{sid}"] = {"tipo": "en_curso", "nombre": _minuscula(resultado.get("nombre") or ""),
                                    "clave": sid}
    pendiente = getattr(sesion, "pregunta_pendiente", None) or {}
    trabajo = pendiente.get("trabajo")
    if isinstance(trabajo, dict):
        items[f"pendiente:{_id_trabajo(trabajo)}"] = {
            "tipo": "pendiente", "nombre": nombre_trabajo(trabajo), "familia": trabajo.get("familia"),
            "clave": trabajo.get("clave"), "espacio": _espacio(trabajo.get("texto") or "")}
    for trabajo in getattr(sesion, "trabajos", None) or []:
        if isinstance(trabajo, dict):
            items[f"cola:{_id_trabajo(trabajo)}"] = {
                "tipo": "cola", "nombre": nombre_trabajo(trabajo), "familia": trabajo.get("familia"),
                "clave": trabajo.get("clave"), "espacio": _espacio(trabajo.get("texto") or "")}
    for campo, valor in (getattr(sesion, "datos", None) or {}).items():
        if valor not in (None, "", [], {}):
            huella = hashlib.sha1(str(valor).encode("utf-8")).hexdigest()[:8]
            items[f"dato:{campo}"] = {"tipo": "dato", "campo": campo, "huella": huella}
    return items


def estado_restaurable(sesion) -> dict:
    """Lo que se restaura al deshacer el último cambio de un trabajo."""
    from . import preguntas_turno
    return {"pregunta_pendiente": getattr(sesion, "pregunta_pendiente", None),
            "servicio_actual": preguntas_turno.servicio_actual(sesion),
            "trabajos": list(getattr(sesion, "trabajos", None) or [])}


# ---------------------------------------------------------------------------
# Registro del turno
# ---------------------------------------------------------------------------
def datos(capa: dict) -> dict:
    return capa.setdefault(CLAVE, {"historial": [], "n": 0})


def historial(capa: dict) -> list:
    return list(((capa or {}).get(CLAVE) or {}).get("historial") or [])


def registrar_turno(capa: dict, antes: dict, despues: dict, *, turno: int, origen: str,
                    disparadores: list, restaurable: dict, regla: str = "", texto: str = "") -> list:
    """Agrega al historial lo que cambió entre `antes` y `despues`."""
    ficha = datos(capa)
    nuevas = []
    espacio_texto = _espacio(texto) if origen != CLIENTE or texto else None
    deshechos = {e["id"] for e in ficha["historial"] if e.get("turno") == turno and e.get("accion") == "deshecho"}
    for ident, item in despues.items():
        previo = antes.get(ident)
        if previo is None:
            accion = "agregado"
        elif item.get("tipo") == "dato" and previo.get("huella") != item.get("huella"):
            accion = "cambiado"
        else:
            continue
        disparador = _disparador_de(item, disparadores) or ({"regla": regla} if regla else {})
        origen_item = CLIENTE if item.get("tipo") == "dato" else origen
        anterior = next((e for e in reversed(ficha["historial"]) if e.get("id") == ident
                         and e.get("accion") in ("agregado", "cambiado", "restaurado", "movido")), None)
        base = ident.split(":", 1)[-1]
        movido_de = next((i for i, it in antes.items() if i != ident and i.split(":", 1)[-1] == base
                          and i not in despues and it.get("tipo") in ("pendiente", "cola", "en_curso")), None)
        if movido_de and item.get("tipo") in ("pendiente", "cola", "en_curso"):
            # El mismo trabajo cambió de lugar (de la pregunta a la cola o al
            # revés): conserva su origen, disparador y lugar.
            vieja = next((e for e in reversed(ficha["historial"]) if e.get("id") == movido_de), None) or {}
            accion, origen_item = "movido", vieja.get("origen") or origen
            disparador = vieja.get("disparador") or disparador
            if vieja.get("espacio"):
                item = {**item, "espacio": vieja["espacio"]}
        elif deshechos and anterior is not None:
            # Volvió al deshacer otra cosa: conserva su origen y su disparador.
            accion, origen_item = "restaurado", anterior.get("origen") or origen
            disparador = anterior.get("disparador") or disparador
            if anterior.get("espacio") and not item.get("espacio"):
                item = {**item, "espacio": anterior["espacio"]}
        entrada = {"turno": turno, "accion": accion, "id": ident, **{k: v for k, v in item.items() if k != "huella"},
                   "origen": origen_item, "disparador": disparador, "activo": True}
        if not entrada.get("espacio") and espacio_texto and item.get("tipo") != "dato":
            entrada["espacio"] = espacio_texto
        if item.get("tipo") in ("pendiente", "cola", "en_curso"):
            entrada["previo"] = restaurable
        nuevas.append(entrada)
    movidos = {e["id"].split(":", 1)[-1] for e in nuevas if e.get("accion") == "movido"}
    for ident, item in antes.items():
        if ident not in despues and ident not in deshechos and ident.split(":", 1)[-1] in movidos:
            for previa in ficha["historial"]:
                if previa.get("id") == ident and previa.get("activo"):
                    previa["activo"] = False
                    previa.pop("previo", None)
            continue
        if ident not in despues and ident not in deshechos:
            nuevas.append({"turno": turno, "accion": "quitado", "id": ident, "tipo": item.get("tipo"),
                           "nombre": item.get("nombre"), "origen": origen, "disparador": {"regla": regla},
                           "activo": False})
            for previa in ficha["historial"]:
                if previa.get("id") == ident and previa.get("activo"):
                    previa["activo"] = False
                    previa.pop("previo", None)
    for entrada in nuevas:
        ficha["n"] = int(ficha.get("n") or 0) + 1
        entrada["n"] = ficha["n"]
        # El mismo elemento que vuelve a aparecer: la entrada vieja deja de contar.
        if entrada["accion"] in ("agregado", "cambiado"):
            for previa in ficha["historial"]:
                if previa.get("id") == entrada["id"] and previa.get("activo"):
                    previa["activo"] = False
                    previa.pop("previo", None)
    ficha["historial"] = (ficha["historial"] + nuevas)[-MAX_HISTORIAL:]
    return nuevas


def _disparador_de(item: dict, disparadores: list) -> Optional[dict]:
    """El disparador que nombra este elemento (por familia, clave o ident)."""
    claves = {str(item.get("familia") or ""), str(item.get("clave") or "")} - {""}
    for d in reversed(disparadores or []):
        idents = {str(d.get("ident") or ""), str(d.get("familia") or ""), str(d.get("clave") or "")} - {""}
        if claves & idents:
            return d
    return disparadores[-1] if disparadores else None


# ---------------------------------------------------------------------------
# Lo que está anotado
# ---------------------------------------------------------------------------
def activos(capa: dict, sesion=None) -> list:
    """Entradas vigentes de trabajos (sin datos), de la más vieja a la más nueva.
    Si se da la sesión, solo las que siguen en la ficha."""
    vivos = instantanea(sesion) if sesion is not None else None
    salida = []
    for entrada in historial(capa):
        if not entrada.get("activo") or entrada.get("tipo") == "dato":
            continue
        if vivos is not None and entrada.get("id") not in vivos:
            continue
        salida.append(entrada)
    return salida


def elementos(sesion, capa: dict) -> list:
    """Lo anotado ahora (instantánea), con el espacio del historial si lo hay."""
    vivos = instantanea(sesion)
    por_id = {e["id"]: e for e in historial(capa) if e.get("activo")}
    salida = []
    for ident, item in vivos.items():
        if item.get("tipo") == "dato":
            continue
        espacio = item.get("espacio") or (por_id.get(ident) or {}).get("espacio")
        salida.append({**item, "id": ident, "espacio": espacio})
    salida.sort(key=lambda i: ORDEN_TIPOS.index(i["tipo"]) if i["tipo"] in ORDEN_TIPOS else 9)
    return salida


def _pisos(capa: dict, lugar: str) -> str:
    """G26: « (2 pisos)» si la ficha lo tiene y el lugar es la casa (sin eco)."""
    from . import detalles_obra
    detalles = detalles_obra.de_capa(capa)
    if lugar == ESPACIOS.get("casa") and detalles.get("inmueble") in (None, "casa") and detalles.get("pisos"):
        n = int(detalles["pisos"])
        return f" ({n} {'piso' if n == 1 else 'pisos'})"
    return ""


def _lista(nombres: list) -> str:
    nombres = [n for n in nombres if n]
    if not nombres:
        return ""
    return nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]


def resumen(sesion, capa: dict, sin: Optional[set] = None) -> str:
    """«la pintura de las paredes en tu casa» ("" si no hay nada anotado).
    Solo nombres del catálogo o del léxico y el lugar validado."""
    items = [i for i in elementos(sesion, capa) if i["id"] not in (sin or set())]
    pares, vistos = [], set()
    for item in items:
        nombre = item.get("nombre") or ""
        if nombre and nombre not in vistos:
            vistos.add(nombre)
            pares.append((nombre, ESPACIOS.get(item.get("espacio") or "")))
    if not pares:
        return ""
    lugares = {lugar for _, lugar in pares}
    if len(lugares) == 1:
        # Todos en el mismo lugar (o sin lugar): el lugar una sola vez, al final.
        texto, lugar = _lista([n for n, _ in pares]), next(iter(lugares))
        if lugar and lexico.normalizar(lugar.split()[-1]) not in lexico.normalizar(texto):
            texto = f"{texto} en {lugar}{_pisos(capa, lugar)}"
        return texto
    return _lista([f"{n} en {l}" if l and lexico.normalizar(l.split()[-1]) not in lexico.normalizar(n) else n
                   for n, l in pares])


# ---------------------------------------------------------------------------
# Deshacer
# ---------------------------------------------------------------------------
def coincide(item: dict, palabras_corregidas: set, familias: set) -> bool:
    """¿El elemento es lo que el cliente nombró al corregir?"""
    if item.get("familia") and item["familia"] in familias:
        return True
    if item.get("clave") and str(item["clave"]) in familias:
        return True
    nombre = set(lexico.tokens(item.get("nombre") or ""))
    disparo = set((item.get("disparador") or {}).get("palabras") or [])
    return bool(palabras_corregidas & (nombre | disparo))


def deshacer(sesion, capa: dict, ident: str, turno: int) -> bool:
    """Quita SOLO el elemento `ident` de la ficha. Si era el cambio más
    reciente, restaura la pregunta y el tema que había antes. True si quitó."""
    from . import preguntas_turno
    vivos = instantanea(sesion)
    item = vivos.get(ident)
    if item is None:
        return False
    entrada = next((e for e in reversed(historial(capa)) if e.get("id") == ident and e.get("activo")), None)
    previo = (entrada or {}).get("previo") or {}
    tipo = item["tipo"]
    if tipo == "pendiente":
        restaurar = previo.get("pregunta_pendiente")
        # Lo de antes solo si no era este mismo trabajo.
        if isinstance(restaurar, dict) and isinstance(restaurar.get("trabajo"), dict) and \
                f"pendiente:{_id_trabajo(restaurar['trabajo'])}" == ident:
            restaurar = None
        sesion.pregunta_pendiente = restaurar
        if isinstance(restaurar, dict) and isinstance(restaurar.get("trabajo"), dict):
            # Lo restaurado sale de la cola (no se pregunta dos veces).
            vuelve = _id_trabajo(restaurar["trabajo"])
            sesion.trabajos = [t for t in getattr(sesion, "trabajos", None) or [] if _id_trabajo(t) != vuelve]
        if not (isinstance(restaurar, dict) and restaurar.get("trabajo")) and getattr(sesion, "trabajos", None):
            # Lo que esperaba turno pasa a ser lo pendiente (sin perderlo).
            from . import idea_primero
            siguiente, resto = sesion.trabajos[0], list(sesion.trabajos[1:])
            sesion.trabajos = resto
            idea_primero._resolver_trabajo(sesion, siguiente, "")
    elif tipo == "cola":
        sesion.trabajos = [t for t in sesion.trabajos or [] if f"cola:{_id_trabajo(t)}" != ident]
    elif tipo in ("servicio", "en_curso"):
        clave = item.get("clave")
        sesion.servicios_acumulados = [s for s in sesion.servicios_acumulados or []
                                       if str(s.get("servicio_id") or s.get("nombre") or "") != clave]
        if tipo == "en_curso" or str((sesion.arbol_resultado or {}).get("servicio_id") or "") == clave:
            sesion.arbol_resultado = None
            sesion.en_arbol = bool(sesion.servicios_acumulados)
            if sesion.en_arbol:
                sesion.arbol_paso = "agregar_servicio"
    else:
        return False
    # El tema del que se hablaba vuelve al anterior si era este trabajo.
    tema = preguntas_turno.servicio_actual(sesion) or {}
    if tema and lexico.normalizar(tema.get("nombre") or "") == lexico.normalizar(item.get("nombre") or ""):
        preguntas_turno._guardar_contexto(sesion, servicio_actual=previo.get("servicio_actual"))
    ficha = datos(capa)
    for e in ficha["historial"]:
        if e.get("id") == ident and e.get("activo"):
            e["activo"] = False
            e.pop("previo", None)
    ficha["n"] = int(ficha.get("n") or 0) + 1
    ficha["historial"] = (ficha["historial"] + [{
        "n": ficha["n"], "turno": turno, "accion": "deshecho", "id": ident, "tipo": tipo,
        "nombre": item.get("nombre"), "origen": CLIENTE, "disparador": {"regla": "correccion_cliente"},
        "activo": False}])[-MAX_HISTORIAL:]
    return True
