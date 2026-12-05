# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/meta_intencion.py
# -----------------------------------------------------------------------------
# NIVEL 1 DEL TURNO (docs/orden_decision_turno.md): meta-intenciones que se
# reconocen SIN modelo y ANTES de cualquier manejador de paso:
#   pedir_persona   «quiero hablar con un asesor», «kiero hablar con alguien»,
#                   «me pasas con un humano», «quiero que me llamen»… ->
#                   contacto con una persona SIN cotización
#                   (contacto_persona.iniciar_persona).
#   queja           quejas.py (nivel medio o alto, o «no me entiendes» /
#                   «ya te lo dije» sin más contenido) -> una frase que
#                   reconoce + la pregunta del paso en una frase + los
#                   botones del paso y «Prefiero hablar con una persona».
#   no_entiendo     «no entiendo», «¿qué?», «¿cómo así?» -> igual, con
#                   una frase de explicación.
#   sobre_mensaje_previo «no entiendo bien tu mensaje», «está mal redactado»,
#                   «qué quisiste decir», «repítelo» -> disculpa + el mensaje
#                   anterior del chat en simple (engine/mensaje_previo.py).
#   cancelar        «cancelar», «ya no quiero» (mensaje completo) -> la
#                   máquina de estados de siempre.
# Tolerancia a errores de tipeo: quejas.normalizar (kiero, ablar, letras
# repetidas) + parecido de palabras (difflib, >= 0,8) contra VOCABULARIO.
# Respuestas: máximo MAX_PALABRAS palabras, sin texto legal, sin «Resumen de
# tu solicitud» y sin «visita técnica» como respuesta genérica.
# Comentarios sobre el mensaje anterior del chat («no entiendo tu mensaje»,
# «está mal redactado», «qué quisiste decir»): SOBRE_MENSAJE_PREVIO, que
# responde mensaje_previo.py (disculpa + reformulación). Va antes de la queja.
# G26 (dic-2026): reformulacion() consulta siguiente_pregunta: con el trabajo
#   anotado nunca devuelve «¿Qué trabajo tienes en mente?».
# Probar: python manage.py test apps.chatbot.test_meta_intencion
#         python manage.py test tests.guiones.test_mensaje_previo
# =============================================================================
"""Nivel 1 del turno: pedir persona, queja, no entiendo y cancelar."""

import difflib
import re
from typing import Optional

from . import quejas
from .rules import intencion_turno as it
from .rules import regex_validators as rv
from .rules.nlp_engine import CANCELAR_REGEX

PEDIR_PERSONA = "pedir_persona"
QUEJA = "queja"
NO_ENTIENDO = "no_entiendo"
CANCELAR = "cancelar"
NO_SE_MEDIDAS = "no_se_medidas"
SOBRE_MENSAJE_PREVIO = "sobre_mensaje_previo"  # engine/mensaje_previo.py
RECHAZA_PERSONA = "rechaza_persona"
RECHAZO_PERSONA_TEXTO = "Listo, seguimos por aquí."

MAX_PALABRAS = 45
ETIQUETA_PREFIERO_PERSONA = "Prefiero hablar con una persona"
PARECIDO = 0.8
# Repetición (parte 4): mismo mensaje (casi) en el mismo paso sin avanzar.
UMBRAL_REPETICION = 0.6

# Palabras clave para corregir errores de tipeo («asesr», «persna», «humnao»).
VOCABULARIO = ("asesor", "asesora", "asesores", "persona", "humano", "humana", "hablar", "comunicarme",
               "comunicar", "conversar", "contacten", "contacte", "llamen", "llame", "alguien", "dueno",
               "gerente", "encargado", "encargada", "quiero", "necesito", "pasame", "pasenme", "pasas", "real",
               "verdad", "atienda", "atiendan", "agente", "operador", "representante", "ingeniero", "arquitecto")
_ARTICULOS = r"(?:(?:un|una|el|la|al|mi|algun|alguna|a|ese|esa|otro|otra)\s+)*"
_QUIEN = (r"(?:asesor\w*|persona(?:\s+(?:real|humana|de verdad|del equipo))?|humano\w*|alguien"
          r"(?:\s+(?:real|de verdad|del equipo|de ustedes|de la empresa))?|dueno|gerente|encargad\w|agente|"
          r"operador\w*|representante|ingenier\w*|arquitect\w*|gente de (?:p8|la empresa|ustedes))")
_VERBO = (r"(?:hablar|habla|hablo|comunicar\w*|comuniqu\w*|conversar|chatear|pasar\w*|pasa|pasas|pasame|pasenme|"
          r"paseme|pasan|contactar\w*|atend\w*|atiend\w*)")
_PERSONA = re.compile(
    rf"\b{_VERBO}(?:\s+(?:me|conmigo|nos))?\s+(?:con\s+)?{_ARTICULOS}{_QUIEN}\b|"
    r"\bque\s+(?:me|nos)\s+(?:llamen|llame|contacten|contacte|escriban|escriba|marquen|timbren|atienda|atiendan)\b|"
    rf"\b(?:quiero|quisiera|necesito|deseo|prefiero|pido|solicito|dame|denme|ponme)\s+{_ARTICULOS}{_QUIEN}\b|"
    rf"^(?:hola\s+|buenas\s+)?{_ARTICULOS}(?:asesor\w*|humano|persona(?:\s+real)?|agente)"
    r"(?:\s+(?:por favor|porfa|ya))?$"
)
_NO_QUIERE_PERSONA = re.compile(
    rf"^no\s+(?:quiero|necesito|me interesa|deseo)\s+(?:hablar\s+)?(?:con\s+)?(?:ningun\w*\s+)?{_ARTICULOS}"
    r"(?:asesor\w*|persona|humano|llamada)")
# «No, quiero hablar con el asesor»: el «no» rechaza lo anterior (con coma).
_NO_CON_COMA = re.compile(r"^\s*no\s*[,.;:!]+\s*", re.IGNORECASE)
_NO_ENTIENDO = re.compile(
    r"^(?:pero\s+|es que\s+|perdon\s+|disculpa\s+)?(?:no\s+(?:entiendo|entendi|comprendo|comprendi|capto|cacho)"
    r"(?:\s+(?:nada|bien|que|lo que|eso|esto|la pregunta|que hago|que hacer|que tengo que hacer|que debo hacer))*"
    r"|que|como|como asi|que es eso|que quiere decir eso|no se que (?:hacer|responder|poner|elegir)|"
    r"explicame|me explicas|no me queda claro|no es claro|estoy perdid\w|me perdi|me enrede|que hago)$")
# Un trabajo dentro de la queja («no me entiendes, quiero pintar la sala»).
_TRABAJO = re.compile(
    r"\b(pint\w*|cambi\w*|instal\w*|arregl\w*|repar\w*|constru\w*|remodel\w*|enchap\w*|impermeabiliz\w*|"
    r"resan\w*|ampli\w*|demol\w*|tumb\w*|cotiz\w*|piso|pisos|pared|paredes|bano|banos|cocina|techo|fachada|"
    r"cielo|ceramica|porcelanato|gotera|humedad)\b")
_MEDIDAS = re.compile(r"\b(medidas?|metros?|tamano|area|cuanto mide|dimensiones)\b")
_TIPOS_QUEJA_SIEMPRE = (quejas.NO_ENTIENDE, quejas.REPITE)
_TIPOS_FUERA = (quejas.RECLAMO_EMPRESA, quejas.QUIERE_PERSONA, quejas.PRECIO)

RECONOCE = {
    quejas.NO_ENTIENDE: ("Perdona, me expliqué mal.", "Tienes razón, perdona."),
    quejas.REPITE: ("Tienes razón, perdona la repetición.", "Perdona, no debí preguntarte otra vez."),
    quejas.OPCIONES: ("Perdona las vueltas.", "Tienes razón, vamos más directo."),
    quejas.LENTO: ("Perdona la demora.",),
    quejas.DATOS_O_TEXTOS: ("Perdona, te lo digo más corto.",),
    quejas.OTRO: ("Siento mucho la molestia.", "Perdona, quiero ayudarte mejor."),
}
RECONOCE_NO_ENTIENDO = ("Te lo explico más sencillo.", "Claro, te lo digo de otra forma.")
NO_SE_MEDIDAS_TEXTO = "No te preocupes: si no sabes las medidas, las tomamos en la visita."
OFRECE_PERSONA_QUEJA = "Si prefieres, una persona del equipo te contacta: toca el botón de abajo."
SIN_PASO = "Cuéntame con tus palabras qué necesitas o toca una opción."
# Reformulación del paso de autorización (parte 3): una frase.
REFORMULA_AUTORIZACION = "Necesito tu permiso solo para guardar tus datos y que el equipo te contacte."


# ---------------------------------------------------------------------------
# Detección
# ---------------------------------------------------------------------------
def _corregir(norm: str) -> str:
    """Cada palabra de 4+ letras parecida a una del VOCABULARIO se reemplaza
    por ella («asesr» -> «asesor»)."""
    palabras = []
    for p in norm.split():
        if len(p) >= 4 and p not in VOCABULARIO:
            cercana = difflib.get_close_matches(p, VOCABULARIO, n=1, cutoff=PARECIDO)
            if cercana:
                p = cercana[0]
        palabras.append(p)
    return " ".join(palabras)


def normalizar(texto: str) -> str:
    # G27 (B3): además, las palabras críticas («asesro», «perosna»).
    from . import tipeo_critico
    return _corregir(tipeo_critico.corregir_normalizado(quejas.normalizar(texto or "")))


def pide_persona(texto: str) -> bool:
    """¿Pide hablar con una persona? (con artículos, errores de tipeo y la
    forma «No, quiero hablar con el asesor»)."""
    crudo = (texto or "").strip()
    if not crudo or crudo.startswith("__"):
        return False
    con_coma = bool(_NO_CON_COMA.match(crudo))
    if con_coma:
        crudo = _NO_CON_COMA.sub("", crudo, count=1)
    norm = normalizar(crudo)
    if not norm:
        return False
    if not con_coma and _NO_QUIERE_PERSONA.match(norm):
        return False
    if it.PERSONA_AMBIGUA_REGEX.search(it.limpiar(crudo)):
        # Cuándo llamar o quién hace la obra: lo ambiguo va al nivel 2/3.
        return False
    if it.QUEJA_CON_PERSONA_REGEX.search(norm) and not con_coma:
        # «¿Para qué sirves si me vas a mandar con un asesor?»: es una queja.
        return False
    if _PERSONA.search(norm) or it.pide_humano(norm):
        return True
    return quejas.QUIERE_PERSONA in quejas.tipos_por_palabras(crudo)


def rechaza_persona(texto: str) -> bool:
    """«No quiero hablar con un asesor», «prefiero seguir por aquí»: rechaza
    la oferta de persona. «No, quiero hablar con el asesor» (con coma) no."""
    crudo = (texto or "").strip()
    if not crudo or crudo.startswith("__") or _NO_CON_COMA.match(crudo):
        return False
    return bool(it.RECHAZA_PERSONA_REGEX.match(it.limpiar(crudo)))


def no_entiende_cliente(texto: str) -> bool:
    """El cliente dice que no entiende lo que se le pregunta (sin más contenido)."""
    norm = quejas.normalizar(texto or "")
    return bool(norm) and len(norm.split()) <= 9 and bool(_NO_ENTIENDO.match(norm))


def _sin_contenido(texto: str) -> bool:
    """¿El mensaje es solo la queja? Si trae un trabajo o un dato («ya te dije
    que quiero pintar la sala»), lo atiende el flujo con su disculpa."""
    from . import ayuda_turno
    resto = ayuda_turno.resto_tras_queja(texto)
    if re.search(r"@|\d{3,}", texto or ""):
        return False
    if resto and resto != (texto or "").strip():
        # «ya te dije que es en Popayán»: después de la queja viene un dato.
        return len(quejas.normalizar(resto).split()) <= 2 and not _TRABAJO.search(quejas.normalizar(resto))
    return not _TRABAJO.search(quejas.normalizar(texto))


def queja(texto: str) -> Optional[quejas.Queja]:
    """Queja del nivel 1: medio o alto, o «no me entiendes» / «ya te lo
    dije» (cualquier nivel), sin un trabajo o un dato dentro."""
    from . import ayuda_turno
    q = quejas.clasificar(texto)
    if q is None and ayuda_turno.reclama_respuesta(texto):
        q = quejas.Queja(tipo=quejas.NO_ENTIENDE, nivel=quejas.MEDIO, fuente="palabras")
    if q is None or q.tipo in _TIPOS_FUERA:
        return None
    if q.tipo not in _TIPOS_QUEJA_SIEMPRE and quejas.PESO_NIVEL.get(q.nivel, 0) < quejas.PESO_NIVEL[quejas.MEDIO]:
        return None
    return q if _sin_contenido(texto) else None


def detectar(texto: str, sesion=None) -> Optional[tuple]:
    """(tipo, detalle) del nivel 1, o None. No llama al modelo."""
    crudo = (texto or "").strip()
    if not crudo or crudo.startswith("__"):
        return None
    if rechaza_persona(crudo):
        return RECHAZA_PERSONA, None
    from . import contacto_persona
    if pide_persona(crudo) or contacto_persona.pide_canal(crudo):
        return PEDIR_PERSONA, None
    from . import mensaje_previo
    if mensaje_previo.detectar(crudo):
        # «No entiendo bien tu mensaje», «está mal redactado»: es sobre el
        # mensaje del chat, no una pregunta de la empresa ni una queja.
        return SOBRE_MENSAJE_PREVIO, crudo
    q = queja(crudo)
    if q is not None:
        return QUEJA, q
    if no_entiende_cliente(crudo):
        return NO_ENTIENDO, None
    norm = rv.normalizar(crudo)
    if CANCELAR_REGEX.fullmatch(re.sub(r"[^\w\s]", "", norm).strip()):
        return CANCELAR, None
    # Solo si el mensaje es eso y nada más: "frente al parque, y las medidas
    # no las sé" es la referencia (la toma el paso) con un pendiente.
    if (sesion is not None and rv.es_no_se(crudo) and _MEDIDAS.search(norm) and "," not in crudo
            and " y " not in f" {norm} " and len(norm.split()) <= 9 and not _en_paso_de_medidas(sesion)):
        return NO_SE_MEDIDAS, crudo
    return None


def _en_paso_de_medidas(sesion) -> bool:
    from . import ayuda_turno
    paso = ayuda_turno.tipo_paso(sesion)
    return paso in ("medidas", "dato:area_m2")


# ---------------------------------------------------------------------------
# Respuestas
# ---------------------------------------------------------------------------
def palabras(texto: str) -> int:
    """Palabras que ve el cliente (sin la URL de los enlaces markdown)."""
    visible = re.sub(r"\]\([^)]*\)", "]", texto or "")
    return len(re.findall(r"\w+", visible))


YA_LO_DIJO = "Tienes razón, perdona; ese dato lo dejamos pendiente."


def pendiente_tras_repetir(sesion, tipo: str, detalle) -> Optional[str]:
    """"Ya te dije" (queja de repetición) en un dato que puede quedar
    pendiente: el valor pendiente para el flujo; si no, None."""
    if tipo != QUEJA or getattr(detalle, "tipo", None) != quejas.REPITE or not sesion.en_contacto             or sesion.correccion or sesion.en_resumen:
        return None
    from . import decision_modelo as dm, preguntas_turno
    campo = preguntas_turno._campo_contacto(sesion) or ""
    return dm.VALOR_PENDIENTE.get(campo) if campo in dm.PENDIENTE_TRAS_YA_LO_DIJE else None


_COTIZAR = re.compile(r"\b(cotiz\w*|presupuesto|mi idea|contar mi idea|ver (los |la lista de )?servicios|"
                      r"remodel\w*|constru\w*|arregl\w*|instal\w*|cambiar|hacer un|hacer una)\b")


def cambia_a_cotizar(texto: str) -> bool:
    """Durante el contacto con una persona: ¿el cliente pasó a cotizar o a
    contar un trabajo? (entonces el contacto se cierra)."""
    norm = normalizar(texto)
    return bool(_COTIZAR.search(norm) or _TRABAJO.search(norm))


def reformulacion(sesion) -> str:
    """La pregunta del paso en una frase (sin texto legal): en la toma de
    datos, la pregunta corta del paso; si no hay, la explicación simple."""
    from . import ayuda_turno, decision_modelo as dm, siguiente_pregunta
    paso = ayuda_turno.tipo_paso(sesion)
    if paso == "autorizacion":
        return REFORMULA_AUTORIZACION
    if dm.paso_de(sesion) == "inicio" and siguiente_pregunta.trabajo_anotado(sesion):
        # G26 (Parte 1b): con el trabajo anotado, la pregunta que falta en la
        # ficha; nunca «¿Qué trabajo tienes en mente?».
        return siguiente_pregunta.pregunta_de_trabajo(sesion, None, dm.PREGUNTAS_CORTAS["inicio"][0])[0]
    # La pregunta corta del paso (toma de datos, inicio, agregar servicio);
    # en el árbol de servicios, la explicación simple (sus botones guían).
    corta = dm.PREGUNTAS_CORTAS.get(dm.paso_de(sesion))
    if corta and (sesion.en_contacto or dm.paso_de(sesion) != "arbol"):
        return corta[0]
    simple, _ = ayuda_turno.explicacion(sesion)
    if paso == "inicio":
        # Esperando la idea: que termine en una pregunta concreta.
        return dm.PREGUNTAS_CORTAS["inicio"][0]
    return simple


def _variante(opciones: tuple, capa: dict, clave: str) -> str:
    n = int((capa.get("n_meta") or {}).get(clave) or 0)
    capa.setdefault("n_meta", {})[clave] = n + 1
    return opciones[n % len(opciones)]


def boton_persona(etiqueta: str = ETIQUETA_PREFIERO_PERSONA) -> dict:
    from .capa_intencion import SENTINEL_CAPA_PERSONA
    return {"label": etiqueta, "value": SENTINEL_CAPA_PERSONA}


def con_salida(opciones: Optional[list], etiqueta: str = ETIQUETA_PREFIERO_PERSONA, capa: Optional[dict] = None,
               persona: bool = True) -> list:
    """Los botones del paso + el de hablar con una persona (sin repetirlo).
    Sin el de persona si ya la pidió en la sesión (P3) o si `persona` es
    False y el paso tiene botones (la respuesta siempre deja una salida)."""
    from .capa_intencion import SENTINEL_CAPA_PERSONA
    lista = [o for o in opciones or [] if o.get("value") != SENTINEL_CAPA_PERSONA]
    if (capa or {}).get("pidio_persona"):
        # Ya la pidió (P3): no se vuelve a ofrecer; la salida es ver los servicios.
        if lista:
            return lista
        from .idea_primero import ETIQUETA_LISTA, SENT_LISTA
        return [{"label": ETIQUETA_LISTA, "value": SENT_LISTA}]
    if not persona and lista:
        return lista
    return lista + [boton_persona(etiqueta)]


def opciones_paso(sesion, capa: Optional[dict] = None):
    """(opciones, selector) del paso; si el paso no los expone (una pregunta
    pendiente de la idea), los botones que el cliente tiene a la vista."""
    from . import capa_intencion as ci
    _, opciones, selector = ci.paso_actual(sesion)
    if not opciones:
        opciones = [dict(o) for o in (capa or sesion.capa or {}).get("opciones_vistas") or []
                    if o.get("value") != ci.SENTINEL_CAPA_PERSONA] or None
    return opciones, selector


def explicar(sesion, capa: dict) -> str:
    """«No entiendo» (A2): la primera vez, más sencillo; si vuelve a no
    entender en el mismo paso, un ejemplo. En la autorización, el permiso
    en una frase (nunca «Por ejemplo, toca Acepto»)."""
    from . import ayuda_turno, capa_intencion as ci
    if ayuda_turno.tipo_paso(sesion) == "autorizacion":
        return f"{_variante(RECONOCE_NO_ENTIENDO, capa, 'no_entiendo')} {REFORMULA_AUTORIZACION}"
    paso = ci.clave_paso(sesion)
    previo = capa.get("no_entendi") or {}
    veces = int(previo.get("veces") or 0) + 1 if previo.get("paso") == paso else 1
    capa["no_entendi"] = {"paso": paso, "veces": veces}
    simple, ejemplo = ayuda_turno.explicacion(sesion)
    if veces >= 2 and ejemplo:
        texto = _variante(ayuda_turno.EJEMPLO_PREFIJO, capa, "ejemplo") + ejemplo[:1].upper() + ejemplo[1:]
    else:
        texto = _variante(ayuda_turno.REFORMULA_PREFIJO, capa, "sencillo") + simple
        if "?" not in simple and ayuda_turno.tipo_paso(sesion) == "inicio":
            texto = f"{texto} {reformulacion(sesion)}"
    if palabras(texto) > MAX_PALABRAS:
        texto = f"{_variante(RECONOCE_NO_ENTIENDO, capa, 'no_entiendo')} {reformulacion(sesion)}"
    return texto


def responder(sesion, capa: dict, tipo: str, detalle=None) -> dict:
    """Respuesta corta de queja / no entiendo / no sé las medidas: reconoce
    + la pregunta del paso en una frase + botones del paso y de persona."""
    from . import ayuda_turno, capa_intencion as ci
    oferta = ""
    if tipo == SOBRE_MENSAJE_PREVIO:
        if ayuda_turno.tipo_paso(sesion) != "autorizacion":
            from . import mensaje_previo
            return mensaje_previo.responder(sesion, capa, str(detalle or ""))
        tipo = NO_ENTIENDO  # en la autorización: la respuesta corta de siempre
    if tipo == QUEJA:
        frases = RECONOCE.get(detalle.tipo) or RECONOCE[quejas.OTRO]
        frase = _variante(frases, capa, f"q_{detalle.tipo}")
        turno = int(getattr(sesion, "contador_turnos", 0) or 0)
        if capa.get("queja_turno") == turno - 1 and not capa.get("pidio_persona"):
            # Segunda queja seguida: además de reformular, se ofrece la persona.
            oferta = OFRECE_PERSONA_QUEJA
        capa["queja_turno"] = turno
        nivel = 3 if detalle.nivel == quejas.ALTO else 2
        motivo = {quejas.OPCIONES: "menus_repetidos", quejas.DATOS_O_TEXTOS: "confusion"}.get(
            detalle.tipo, "molestia_fuerte" if nivel == 3 else "no_responde_lo_pedido")
        ayuda_turno._registrar_molestia(sesion, capa, nivel, motivo)
    elif tipo == NO_SE_MEDIDAS:
        frase = NO_SE_MEDIDAS_TEXTO
        from . import decision_modelo as dm, preguntas_turno
        if (not sesion.en_contacto and preguntas_turno.servicio_actual(sesion)
                and preguntas_turno.SENT_COTIZAR_TEMA in (capa.get("valores") or [])):
            # Acaba de preguntar el precio de un trabajo y no sabe las medidas:
            # se avanza con ESE trabajo (como «Cotizar ese trabajo») y las
            # medidas quedan pendientes para la visita.
            dm.registrar_pendientes(sesion, capa, str(detalle or ""), ["area_m2"])
            siguiente = preguntas_turno.atender_boton(sesion, preguntas_turno.SENT_COTIZAR_TEMA)()
            capa_viva = dict(sesion.capa or {})
            capa_viva["pendientes"] = sorted(set(capa_viva.get("pendientes") or []) | {"area_m2"})
            sesion.capa = capa_viva
            capa.update(capa_viva)
            return {**siguiente, "respuesta": f"{frase} {siguiente.get('respuesta') or ''}".strip()}
        if sesion.en_contacto:
            # Queda pendiente: cuando llegue su paso no se vuelve a preguntar.
            from . import decision_modelo as dm
            dm.registrar_pendientes(sesion, capa, str(detalle or ""), ["area_m2"])
    else:
        ayuda_turno._registrar_molestia(sesion, capa, 1, "confusion")
        frase = None
    opciones, selector = opciones_paso(sesion, capa)
    if frase is None:
        texto = explicar(sesion, capa)
    else:
        texto = f"{frase} {reformulacion(sesion)}".strip()
        if palabras(texto) > MAX_PALABRAS:
            texto = f"{frase} {SIN_PASO}"
        if oferta and palabras(f"{texto} {oferta}") <= MAX_PALABRAS:
            texto = f"{texto} {oferta}"
    estado = "contacto" if sesion.en_contacto else ("arbol" if sesion.en_arbol else "ai")
    # Queja: siempre la salida a una persona (parte 3). «No entiendo»: solo
    # si el paso no tiene botones (la persona sigue siendo el último recurso).
    return ci._resp(texto, con_salida(opciones, capa=capa, persona=tipo == QUEJA), selector, estado=estado)


def responder_rechazo(sesion, capa: dict) -> dict:
    """Rechazo de la persona: «Listo, seguimos por aquí.» + la pregunta del
    paso en una frase, con los botones del paso y sin el de persona."""
    from . import capa_intencion as ci
    capa["rechazo_persona"] = True
    sesion.capa = capa
    opciones, selector = opciones_paso(sesion, capa)
    botones = [o for o in opciones or [] if o.get("value") != ci.SENTINEL_CAPA_PERSONA] or None
    texto = f"{RECHAZO_PERSONA_TEXTO} {reformulacion(sesion)}".strip()
    if palabras(texto) > MAX_PALABRAS:
        texto = f"{RECHAZO_PERSONA_TEXTO} {SIN_PASO}"
    estado = "contacto" if sesion.en_contacto else ("arbol" if sesion.en_arbol else "ai")
    return ci._resp(texto, botones, selector, estado=estado)


def respaldo_honesto(sesion, capa: dict, repeticiones: int) -> dict:
    """Nivel 3 sin modelo para un mensaje repetido: no se adivina. A la
    segunda repetición se ofrece a una persona primero."""
    from . import capa_intencion as ci
    opciones, selector = opciones_paso(sesion, capa)
    if repeticiones >= 2:
        texto = ("Veo que no te estoy entendiendo y no quiero hacerte perder tiempo. ¿Prefieres que una "
                 "persona del equipo te contacte?")
        botones = [boton_persona(ci.ETIQUETA_PERSONA)] + [o for o in opciones or []
                                                           if o.get("value") != ci.SENTINEL_CAPA_PERSONA]
    else:
        texto = f"Perdona, creo que no te entendí bien. {reformulacion(sesion)}"
        if palabras(texto) > MAX_PALABRAS:
            texto = f"Perdona, creo que no te entendí bien. {SIN_PASO}"
        botones = con_salida(opciones, capa=capa)
    estado = "contacto" if sesion.en_contacto else ("arbol" if sesion.en_arbol else "ai")
    return ci._resp(texto, botones, selector, estado=estado)


def es_repeticion(previo: str, texto: str) -> bool:
    """¿Casi el mismo mensaje? Similitud >= UMBRAL_REPETICION, 2+ palabras y
    ninguna palabra de contenido nueva (con tolerancia a errores de tipeo):
    «Solo quiero construir el segundo piso» tras «¿qué ofrecen para el
    segundo piso?» es una aclaración, no una repetición."""
    a, b = quejas.normalizar(previo or ""), quejas.normalizar(texto or "")
    if not a or not b or len(b.split()) < 2:
        return False
    if difflib.SequenceMatcher(None, a, b).ratio() < UMBRAL_REPETICION:
        return False
    antes = a.split()
    nuevas = [p for p in b.split() if len(p) > 3 and not difflib.get_close_matches(p, antes, n=1, cutoff=0.8)]
    return not nuevas
