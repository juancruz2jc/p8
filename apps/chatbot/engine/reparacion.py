# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/reparacion.py
# -----------------------------------------------------------------------------
# NIVEL 1 SIN MODELO (dic-2026, conversación G25): reparaciones de la
# conversación que antes caían al modelo o a la bienvenida.
#   - CHARLA SOCIAL: «cómo estás», «qué tal», «gracias», «ok», «jaja»,
#     «perfecto», «listo», «buenas» (y tipeos). Respuesta corta y cálida,
#     sin repetir la variante anterior. A mitad de un paso (botones de
#     elegir, árbol, toma de datos) solo el acuse: la pregunta y sus botones
#     quedan igual. Sin paso a medias, una retoma suave que nunca es la
#     pregunta del turno anterior. «ok/listo/perfecto» NO son charla cuando
#     el paso pide sí o no (son la respuesta limpia).
#   - CORRECCIÓN: «no te hablé de X», «quita X», «no pedí X», «eso no»,
#     «no era eso». Deshace SOLO lo que nombra (ficha_historial.deshacer).
#     Si no es claro qué corrige, pregunta corta: «¿Quitamos X y seguimos con
#     Y?» (botones Sí/No, guardada en capa["correccion"]).
#   - QUEJA DE NO ENTENDER: «ya te lo dije», «no me entiendes», «nada que
#     ver», «otra vez lo mismo». Responde con lo ANOTADO (solo nombres del
#     catálogo o del léxico). Cuenta las quejas seguidas (capa["reparacion"]):
#     1.ª anotado + «¿Seguimos con eso o prefieres cambiarlo?»; 2.ª ofrece una
#     persona (aunque la haya pedido antes sin dejar sus datos); 3.ª el último
#     recurso de la escalera (WhatsApp una vez o «Que me contacten»); 4.ª y
#     siguientes, frases sin pregunta. La misma pregunta no se repite.
# - Ninguna plantilla inserta el texto del cliente (tests/guiones/test_sin_eco.py).
# - Frases nuevas: agrégalas a las tuplas de abajo (variantes, en español de
#   Colombia) y una línea a la matriz de tests/guiones/test_g25_reparacion.py.
# Probar: python manage.py test apps.chatbot.test_reparacion_ficha tests.guiones.test_g25_reparacion
# =============================================================================
"""Charla social, corrección con deshacer y quejas que usan la ficha (nivel 1)."""

import logging
import re
from typing import Callable, Optional

from . import ficha_historial, lexico, traza_turno
from .rules import regex_validators as rv

logger = logging.getLogger(__name__)

CHARLA, CORRECCION, CORRECCION_RESPUESTA, REPARACION = "charla", "correccion", "correccion_respuesta", "reparacion"
SENT_CORR_SI, SENT_CORR_NO = "__corr_si__", "__corr_no__"
SENT_REP_SEGUIR, SENT_REP_CAMBIAR = "__rep_seguir__", "__rep_cambiar__"

# ---------------------------------------------------------------------------
# Charla social
# ---------------------------------------------------------------------------
_SOCIAL = {
    "como_estas": r"(y )?(como (estas|esta|estan|vas|va|te va|le va|amaneciste|amanecio|sigues)|que tal( todo| vas| estas)?|"
                  r"q tal|k tal|ke tal|todo bien|como tas|komo estas|cmo estas|como estaz|que mas|quiubo|quihubo)",
    "saludo": r"(hola+|holi+s?|ola|buenas|buenos dias|buenas tardes|buenas noches|buen dia|saludos|hey)",
    "gracias": r"((muchas|mil|muchisimas) )?(gracias|grasias|graciaas|grax|gracia|thanks|thank you)( (muy amable|por todo))?",
    "acuse": r"(ok+|okey|okay|oki+s?|vale|listo+|perfecto|perfeto|perfect|dale|de una|bueno|bien|entendido|de acuerdo|"
             r"super|genial|excelente|chevere|bacano|ah ok|ah bueno)",
    "risa": r"((ja)+j?|(je)+j?|(ji)+j?|(js)+j?|jaja+|jeje+|lol|xd)",
}
_SOCIAL_RE = {k: re.compile(rf"^{v}$") for k, v in _SOCIAL.items()}
_SOCIAL_TODO = re.compile(r"^(" + "|".join(_SOCIAL.values()) + r")(\s+(" + "|".join(_SOCIAL.values()) + r"))*$")

RESPUESTAS_SOCIALES = {
    "como_estas": ("¡Muy bien, gracias por preguntar! Aquí estoy para ayudarte.",
                   "¡Todo bien por acá, gracias! Con gusto te ayudo.",
                   "¡Muy bien, gracias! Qué bueno tenerte por aquí."),
    "saludo": ("¡Hola! Qué gusto saludarte.", "¡Buenas! Aquí sigo contigo.", "¡Hola de nuevo!"),
    "gracias": ("¡Con mucho gusto!", "¡A ti! Para eso estamos.", "Con todo el gusto."),
    "acuse": ("¡Listo!", "¡Perfecto!", "Dale, entendido."),
    "risa": ("¡Jaja, qué bien!", "Me alegra sacarte una sonrisa.", "¡Jaja! Aquí seguimos."),
}
RETOMAS = ("Cuando quieras, cuéntame qué trabajo tienes en mente.",
           "Si tienes un proyecto en mente, cuéntamelo con tus palabras.",
           "Cuando quieras, me cuentas qué te gustaría hacer.")
RETOMA_FICHA = ("Cuando quieras, seguimos con {anotado}.", "Seguimos con {anotado} cuando quieras.")


def _limpio(texto: str) -> str:
    norm = lexico.normalizar(texto or "")
    norm = re.sub(r"[^\w\s]", " ", norm)
    norm = re.sub(r"(\w)\1{2,}", r"\1\1", norm)  # «graciasss» -> «graciass»
    return re.sub(r"\s+", " ", norm).strip()


def tipo_social(texto: str) -> Optional[str]:
    """Categoría de la charla si el mensaje es SOLO charla social, o None."""
    norm = _limpio(texto)
    if not norm or len(norm.split()) > 6 or not _SOCIAL_TODO.match(norm):
        if norm and len(norm.split()) <= 3:
            # Un tipeo de una letra en una frase social («cmo estass», «grasiass»).
            norm2 = re.sub(r"(\w)\1+", r"\1", norm)
            for clave, patron in _SOCIAL_RE.items():
                if patron.match(norm2):
                    return clave
        return None
    # La categoría más significativa: cómo estás > gracias > saludo > risa > acuse.
    for clave in ("como_estas", "gracias", "saludo", "risa", "acuse"):
        if re.search(rf"(^|\s){_SOCIAL[clave]}(\s|$)", norm):
            return clave
    return "acuse"


def _a_mitad_de_paso(sesion) -> bool:
    """¿Hay una pregunta concreta abierta (botones, árbol, datos)? La
    pregunta abierta «¿qué tienes en mente?» no cuenta."""
    pendiente = getattr(sesion, "pregunta_pendiente", None) or {}
    if pendiente.get("tipo") in ("abierta", "otra_cosa"):
        return False
    return bool(pendiente) or sesion.en_arbol or sesion.en_contacto or sesion.finalizada


def _variante(opciones: tuple, capa: dict, clave: str, evitar: str = "") -> str:
    vistas = capa.setdefault("n_rep", {})
    n = int(vistas.get(clave) or 0)
    for k in range(len(opciones)):
        texto = opciones[(n + k) % len(opciones)]
        if not evitar or texto not in evitar:
            vistas[clave] = n + k + 1
            return texto
    vistas[clave] = n + 1
    return opciones[n % len(opciones)]


def es_charla(texto: str, sesion, capa: dict) -> Optional[str]:
    """Categoría si este turno es charla social del nivel 1; None si no."""
    tipo = tipo_social(texto)
    if tipo is None:
        return None
    if int(getattr(sesion, "contador_turnos", 0) or 0) == 0 and tipo in ("saludo", "como_estas"):
        return None  # el primer saludo: la bienvenida de siempre (idea_primero)
    if sesion.finalizada:
        return None  # tras la solicitud: dudas finales y despedida (conversation_manager)
    if tipo == "acuse":
        from . import ayuda_turno
        pendiente = getattr(sesion, "pregunta_pendiente", None) or {}
        if (ayuda_turno.valor_si_no(sesion, capa, texto) or capa.get("pregunta_si_no")
                or pendiente.get("tipo") in ("confirmar", "tipeo") or sesion.en_contacto
                or sesion.en_arbol or capa.get("correccion")):
            return None  # el paso pide sí/no o un dato: «ok» es la respuesta limpia
    if tipo == "gracias" and (sesion.en_contacto or sesion.en_arbol):
        return None  # a mitad de la toma de datos o del árbol: el flujo de siempre
    return tipo


def responder_charla(sesion, capa: dict, tipo: str) -> dict:
    from . import meta_intencion
    from .capa_intencion import _resp
    ultima = capa.get("ultima") or ""
    frase = _variante(RESPUESTAS_SOCIALES[tipo], capa, f"social_{tipo}", evitar=ultima)
    opciones, selector = meta_intencion.opciones_paso(sesion, capa)
    estado = "contacto" if sesion.en_contacto else ("arbol" if sesion.en_arbol else "ai")
    traza_turno.marcar_decision(1, "charla_social", f"charla_{tipo}")
    if _a_mitad_de_paso(sesion):
        return _resp(frase, opciones, selector, estado=estado)
    anotado = ficha_historial.resumen(sesion, capa)
    if anotado:
        retoma = _variante(RETOMA_FICHA, capa, "retoma_ficha", evitar=ultima).format(anotado=anotado)
    else:
        retoma = _variante(RETOMAS, capa, "retoma", evitar=ultima)
    if retoma in ultima:
        return _resp(frase, opciones, selector, estado=estado)
    return _resp(f"{frase} {retoma}", opciones, selector, estado=estado)


# ---------------------------------------------------------------------------
# Corrección («no te hablé de X», «quita X», «eso no»)
# ---------------------------------------------------------------------------
_OBJ = r"(?P<obj>[\w\s]{2,60}?)"
_CORRIGE_OBJETO = (
    re.compile(rf"^(pero |oye |no, |no )?(yo )?no te (he )?(hable|dije|pedi|mencione|nombre|conte|escribi|comente)"
               rf"( nada)?( (de|del|sobre|acerca de|por))?( (ningun|ninguna|ningunos|el|la|los|las|un|una|lo de))? {_OBJ}$"),
    re.compile(rf"^(pero |oye |no, )?(yo )?(nunca |no )(pedi|dije|mencione|hable de|hable del|nombre)"
               rf"( (ningun|ninguna|el|la|los|las|un|una|nada del|nada de la|nada de|lo del|lo de))? {_OBJ}$"),
    re.compile(rf"^(por favor |porfa )?(quita|quitale|quitalo|quitala|quitame|quitar|borra|borrale|borrar|elimina|"
               rf"eliminar|saca|sacale|sacar)( (el|la|los|las|lo de|eso de))? {_OBJ}( por favor| porfa)?$"),
    re.compile(rf"^(de donde (sacaste|salio|salió|sacas)|por que (dices|pusiste|hablas de|me hablas de|me dices))"
               rf"( (el|la|los|las|lo de|lo del|eso de|eso del|un|una))? {_OBJ}$"),
    re.compile(rf"^(cual|que) {_OBJ} (si )?(yo )?(no te (hable|dije|pedi) (de )?(eso|nada)|yo no (pedi|dije) (eso|nada))$"),
)
_NO_QUIERE_OBJETO = re.compile(rf"^(no|yo no) (quiero|necesito)( (el|la|los|las|ningun|ninguna|lo de))? {_OBJ}$")
_CORRIGE_SIN_OBJETO = re.compile(
    r"^(no,? )?(eso no|no era eso|no es eso|eso no es|eso no era|yo no dije eso|no dije eso|yo no pedi eso|no pedi eso|"
    r"eso no lo pedi|eso no lo dije|de donde sacaste eso|de donde salio eso)( (por favor|amigo|parce))?$")


def _objeto(texto: str):
    """(tipo, objeto|None) de una corrección, o None."""
    norm = _limpio(texto)
    if not norm or len(norm.split()) > 12:
        return None
    for patron in _CORRIGE_OBJETO:
        m = patron.match(norm)
        if m:
            return "explicita", m.group("obj").strip()
    m = _NO_QUIERE_OBJETO.match(norm)
    if m:
        return "no_quiere", m.group("obj").strip()
    if _CORRIGE_SIN_OBJETO.match(norm):
        return "sin_objeto", None
    return None


def _familias_de(objeto: str) -> tuple:
    """(palabras, idents) del léxico que nombra el objeto corregido."""
    palabras = set(lexico.tokens(objeto))
    idents = set()
    for c in lexico.buscar(objeto):
        idents.add(str(c.entrada.ident))
        if c.entrada.tipo == "espacio":
            # «baño» (espacio) nombra también la familia «banos».
            idents.update(f for f in _familias() if f.startswith(str(c.entrada.ident)))
    return palabras, idents


def _familias() -> set:
    import json
    datos = json.loads(lexico.RUTA_LEXICO.read_text(encoding="utf-8"))
    return set((datos.get("familias") or {}).keys())


def _candidatos(sesion, capa: dict, objeto: str) -> list:
    palabras, idents = _familias_de(objeto)
    if not palabras and not idents:
        return []
    return [i for i in ficha_historial.elementos(sesion, capa) if ficha_historial.coincide(i, palabras, idents)]


def _ultimo_automatico(sesion, capa: dict) -> Optional[dict]:
    """El último trabajo que anotaron las reglas o el modelo (no el cliente
    con un clic) y que sigue en la ficha."""
    vivos = {i["id"]: i for i in ficha_historial.elementos(sesion, capa)}
    for entrada in reversed(ficha_historial.activos(capa, sesion)):
        if (entrada.get("origen") in (ficha_historial.REGLAS, ficha_historial.MODELO) and entrada["id"] in vivos
                and entrada.get("accion") != "movido"):
            return vivos[entrada["id"]]
    return None


def detectar_correccion(texto: str, sesion, capa: dict) -> Optional[tuple]:
    crudo = (texto or "").strip()
    if crudo in (SENT_CORR_SI, SENT_CORR_NO) and capa.get("correccion"):
        return CORRECCION_RESPUESTA, crudo == SENT_CORR_SI
    pendiente = capa.get("correccion") or {}
    if pendiente and not crudo.startswith("__"):
        if rv.si_corto(crudo) or _limpio(crudo) in ("si quitalo", "si quitala", "quitalo", "quitala"):
            return CORRECCION_RESPUESTA, True
        if rv.no_corto(crudo) or _limpio(crudo) in ("no dejalo", "no dejala", "dejalo", "dejala"):
            return CORRECCION_RESPUESTA, False
    if crudo.startswith("__"):
        return None
    hallado = _objeto(crudo)
    if hallado is None:
        return None
    tipo, objeto = hallado
    if tipo == "sin_objeto":
        ultimo = _ultimo_automatico(sesion, capa)
        return (CORRECCION, {"tipo": tipo, "candidatos": [ultimo]}) if ultimo else None
    candidatos = _candidatos(sesion, capa, objeto)
    if tipo == "no_quiere" and not candidatos:
        return None  # «no quiero pagar tanto»: no es una corrección de la ficha
    palabras, idents = _familias_de(objeto)
    if not candidatos and not idents:
        return None  # no nombra nada del léxico: lo atiende el flujo de siempre
    return CORRECCION, {"tipo": tipo, "candidatos": candidatos, "nombrado": bool(idents)}


def _retoma(sesion) -> tuple:
    """(pregunta del paso, opciones) para seguir tras corregir."""
    from . import idea_primero
    return idea_primero._retomar_texto(sesion)


def _tras_quitar(sesion, capa: dict, quitado: str) -> dict:
    from .capa_intencion import _resp
    anotado = ficha_historial.resumen(sesion, capa)
    estado = "arbol" if sesion.en_arbol else "ai"
    if not anotado:
        texto = f"Tienes razón, perdona: quité {quitado}. Cuéntame con tus palabras qué trabajo necesitas."
        from . import idea_primero
        idea_primero._pendiente(sesion, "abierta", idea_primero.PREGUNTAS_ABIERTAS[0],
                                [idea_primero._op(idea_primero.ETIQUETA_LISTA, idea_primero.SENT_LISTA)], intentos=0)
        return _resp(texto, sesion.pregunta_pendiente["opciones"], estado=estado)
    pregunta, opciones = _retoma(sesion)
    texto = f"Tienes razón, perdona: quité {quitado}. Sigo con {anotado}."
    return _resp(texto + (f"\n\n{pregunta}" if pregunta else ""), opciones, estado=estado)


def responder_correccion(sesion, capa: dict, detalle) -> dict:
    """Deshace lo que el cliente corrigió (solo eso) o pregunta cuál."""
    from .capa_intencion import _resp
    turno = int(getattr(sesion, "contador_turnos", 0) or 0)
    estado = "arbol" if sesion.en_arbol else "ai"
    candidatos = [c for c in detalle.get("candidatos") or [] if c]
    if detalle.get("tipo") in ("explicita", "no_quiere") and len(candidatos) == 1:
        item = candidatos[0]
        ficha_historial.deshacer(sesion, capa, item["id"], turno)
        traza_turno.marcar_decision(1, "correccion", "deshacer", elemento=item["id"])
        return _tras_quitar(sesion, capa, item.get("nombre") or "eso")
    if not candidatos:
        # Nombra algo que no está anotado («no te hablé de ningún baño»).
        anotado = ficha_historial.resumen(sesion, capa)
        traza_turno.marcar_decision(1, "correccion", "nada_que_quitar")
        if anotado:
            pregunta, opciones = _retoma(sesion)
            texto = f"Tienes razón, perdona; eso no queda anotado. Sigo con {anotado}."
            return _resp(texto + (f"\n\n{pregunta}" if pregunta else ""), opciones, estado=estado)
        return _resp("Tienes razón, perdona; eso no queda anotado. Cuéntame con tus palabras qué trabajo "
                     "necesitas.", meta_opciones(sesion, capa), estado=estado)
    # No es claro (sin objeto o varias coincidencias): pregunta corta.
    item = candidatos[-1]
    resto = ficha_historial.resumen(sesion, capa, sin={item["id"]})
    pregunta = (f"¿Quitamos {item.get('nombre') or 'eso'} y seguimos con {resto}?" if resto
                else f"¿Quitamos {item.get('nombre') or 'eso'} de la solicitud?")
    capa["correccion"] = {"id": item["id"], "turno": turno}
    sesion.capa = capa
    traza_turno.marcar_decision(1, "correccion", "preguntar_cual", elemento=item["id"])
    return _resp(pregunta, [{"label": "Sí, quítalo", "value": SENT_CORR_SI},
                            {"label": "No, déjalo", "value": SENT_CORR_NO}], estado=estado)


def responder_correccion_respuesta(sesion, capa: dict, quitar: bool) -> dict:
    from .capa_intencion import _resp
    pendiente = capa.pop("correccion", None) or {}
    sesion.capa = capa
    turno = int(getattr(sesion, "contador_turnos", 0) or 0)
    vivos = {i["id"]: i for i in ficha_historial.elementos(sesion, capa)}
    item = vivos.get(pendiente.get("id"))
    if quitar and item:
        ficha_historial.deshacer(sesion, capa, item["id"], turno)
        traza_turno.marcar_decision(1, "correccion", "deshacer", elemento=item["id"])
        return _tras_quitar(sesion, capa, item.get("nombre") or "eso")
    traza_turno.marcar_decision(1, "correccion", "mantener")
    anotado = ficha_historial.resumen(sesion, capa)
    pregunta, opciones = _retoma(sesion)
    texto = f"Listo, lo dejo como estaba: {anotado}." if anotado else "Listo, lo dejo como estaba."
    return _resp(texto + (f"\n\n{pregunta}" if pregunta else ""), opciones,
                 estado="arbol" if sesion.en_arbol else "ai")


def meta_opciones(sesion, capa: dict):
    from . import meta_intencion
    return meta_intencion.opciones_paso(sesion, capa)[0]


# ---------------------------------------------------------------------------
# Quejas de no entender: responden con lo anotado
# ---------------------------------------------------------------------------
_REPARA = re.compile(
    r"^(pero |es que |oye |ay |uy |no, |no )?(ya te lo (dije|explique|conte|escribi)|ya te (dije|explique|conte)( eso)?|"
    r"te lo acabo de decir|no me (entiendes|entendiste|estas entendiendo|esta entendiendo|entiende|captas)|"
    r"no entiendes( nada)?|nada que ver|otra vez (lo mismo|con lo mismo|la misma pregunta)|lo mismo otra vez|"
    r"siempre lo mismo|me (repites|preguntas) lo mismo|me estas repitiendo|eso no|no es eso|no era eso|"
    r"no me estas entendiendo)( nada)?( (por favor|hombre|mujer|parce|amigo|de verdad|en serio))?$")

RESUMEN_PRIMERA = "Perdona. Tengo anotado: {anotado}. ¿Seguimos con eso o prefieres cambiarlo?"
SIN_FICHA_PRIMERA = "Perdona, no te entendí bien. En una frase, ¿qué trabajo necesitas? Por ejemplo: pintar la sala."
OFRECE_PERSONA = ("Tienes razón, no te estoy entendiendo bien. Si prefieres, una persona del equipo te contacta: "
                  "toca «Que me contacten».")
OFRECE_PERSONA_FICHA = ("Tienes razón, perdona. Tengo anotado: {anotado}. Si prefieres, una persona del equipo te "
                        "contacta: toca «Que me contacten».")
TENGO_ANOTADO = "Tengo anotado: {anotado}."
SIGUIENTES = ("Entiendo tu molestia. Lo que tengo anotado es {anotado}; una persona del equipo puede revisarlo contigo.",
              "Tienes toda la razón en insistir. Lo anotado es {anotado}; el equipo lo revisa contigo.",
              "Perdona la vuelta. En la solicitud queda {anotado}, y una persona del equipo te ayuda con lo demás.")
SIGUIENTES_SIN_FICHA = ("Entiendo tu molestia. Una persona del equipo puede ayudarte: toca «Que me contacten».",
                        "Perdona la vuelta. Si quieres, una persona del equipo te ayuda: toca «Que me contacten».")


def _repara_con_ficha(sesion, capa: dict) -> bool:
    """La queja se responde con lo anotado solo si HAY algo anotado y no se
    está pidiendo un dato (autorización, contacto): ahí la queja de siempre
    (meta_intencion) reformula el paso y ofrece una persona."""
    from . import ayuda_turno
    if sesion.en_contacto or sesion.finalizada or ayuda_turno.tipo_paso(sesion) == "autorizacion":
        return False
    if (capa.get("reparacion") or {}).get("turno") == int(getattr(sesion, "contador_turnos", 0) or 0) - 1:
        return True  # sigue la cuenta de quejas seguidas
    return bool(ficha_historial.resumen(sesion, capa))


def es_reparacion(texto: str) -> bool:
    return bool(_REPARA.match(_limpio(texto)))


def responder_reparacion(sesion, capa: dict) -> dict:
    from . import contacto_persona
    from .capa_intencion import _resp
    turno = int(getattr(sesion, "contador_turnos", 0) or 0)
    previo = capa.get("reparacion") or {}
    n = int(previo.get("n") or 0) + 1 if previo.get("turno") in (turno - 1, turno) else 1
    capa["reparacion"] = {"turno": turno, "n": n}
    anotado = ficha_historial.resumen(sesion, capa)
    estado = "arbol" if sesion.en_arbol else ("contacto" if sesion.en_contacto else "ai")
    contacten = contacto_persona._boton_contacten()
    from . import ayuda_turno
    ayuda_turno._registrar_molestia(sesion, capa, 2 if n == 1 else 3, "no_responde_lo_pedido")
    if n == 1:
        traza_turno.marcar_decision(1, "reparacion", "resumen_ficha", n=n)
        if anotado:
            return _resp(RESUMEN_PRIMERA.format(anotado=anotado),
                         [{"label": "Seguir con eso", "value": SENT_REP_SEGUIR},
                          {"label": "Cambiar el trabajo", "value": SENT_REP_CAMBIAR}], estado=estado)
        ultima = capa.get("ultima") or ""
        if SIN_FICHA_PRIMERA in ultima:
            return _resp(OFRECE_PERSONA, contacten, estado=estado)
        return _resp(SIN_FICHA_PRIMERA, meta_opciones(sesion, capa), estado=estado)
    if n == 2:
        # Segunda queja seguida: una persona (aunque la hubiera pedido antes
        # sin dejar sus datos: el contacto quedó cerrado).
        traza_turno.marcar_decision(1, "reparacion", "ofrecer_persona", n=n)
        texto = OFRECE_PERSONA_FICHA.format(anotado=anotado) if anotado else OFRECE_PERSONA
        opciones = contacten + ([{"label": "Seguir con eso", "value": SENT_REP_SEGUIR}] if anotado else [])
        return _resp(texto, opciones, estado=estado)
    if n == 3:
        traza_turno.marcar_decision(1, "reparacion", "ultimo_recurso", n=n)
        esc = contacto_persona.escalera(capa)
        recurso = contacto_persona._ultimo_recurso(sesion, capa, esc)
        base = TENGO_ANOTADO.format(anotado=anotado) if anotado else "Perdona la vuelta."
        if recurso is not None:
            r = recurso()
            return _resp(f"{base} {r['respuesta']}", r.get("options") or contacten, estado=estado)
        return _resp(f"{base} {contacto_persona.SIN_WHATSAPP}", contacten, estado=estado)
    traza_turno.marcar_decision(1, "reparacion", "afirmacion", n=n)
    if anotado:
        texto = _variante(SIGUIENTES, capa, "rep_siguientes").format(anotado=anotado)
    else:
        texto = _variante(SIGUIENTES_SIN_FICHA, capa, "rep_siguientes")
    return _resp(texto, contacten, estado=estado)


def responder_boton(sesion, capa: dict, valor: str) -> Optional[Callable]:
    """«Seguir con eso» / «Cambiar el trabajo» de la reparación."""
    from . import idea_primero
    if valor == SENT_REP_SEGUIR:
        traza_turno.marcar_decision(1, "reparacion", "seguir")
        return lambda: idea_primero._retomar(sesion, "¡Listo! ")
    if valor == SENT_REP_CAMBIAR:
        traza_turno.marcar_decision(1, "reparacion", "cambiar")
        turno = int(getattr(sesion, "contador_turnos", 0) or 0)

        def cambiar():
            for item in ficha_historial.elementos(sesion, capa):
                if item["tipo"] in ("pendiente", "cola"):
                    ficha_historial.deshacer(sesion, capa, item["id"], turno)
            sesion.pregunta_pendiente = None
            sesion.trabajos = []
            return idea_primero._pregunta_abierta(sesion, "Claro. ")
        return cambiar
    return None


# ---------------------------------------------------------------------------
# Punto de entrada (capa_intencion.atender, nivel 1)
# ---------------------------------------------------------------------------
def detectar(texto: str, sesion, capa: dict) -> Optional[tuple]:
    """(tipo, detalle) de una reparación del nivel 1, o None."""
    crudo = (texto or "").strip()
    if crudo in (SENT_REP_SEGUIR, SENT_REP_CAMBIAR):
        return REPARACION, crudo
    correccion = detectar_correccion(crudo, sesion, capa)
    if correccion is not None:
        return correccion
    if crudo.startswith("__"):
        return None
    if es_reparacion(crudo) and _repara_con_ficha(sesion, capa):
        return REPARACION, None
    tipo = es_charla(crudo, sesion, capa)
    if tipo is not None:
        return CHARLA, tipo
    return None


def responder(sesion, capa: dict, tipo: str, detalle) -> Callable:
    if tipo == CHARLA:
        return lambda: responder_charla(sesion, capa, detalle)
    if tipo == CORRECCION:
        return lambda: responder_correccion(sesion, capa, detalle)
    if tipo == CORRECCION_RESPUESTA:
        return lambda: responder_correccion_respuesta(sesion, capa, bool(detalle))
    if detalle in (SENT_REP_SEGUIR, SENT_REP_CAMBIAR):
        return responder_boton(sesion, capa, detalle)
    return lambda: responder_reparacion(sesion, capa)
