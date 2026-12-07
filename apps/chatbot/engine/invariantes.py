# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/invariantes.py
# -----------------------------------------------------------------------------
# INVARIANTES DE LA CONVERSACIÓN (G26, Parte 2). Guarda que actúa JUSTO ANTES
# DE ENVIAR (I5), sea cual sea la capa que produjo la respuesta (reglas,
# modelo, respaldo). La llama capa_intencion.atender después de _atender.
#   I1 Ninguna respuesta pide algo que la ficha ya tiene (el trabajo, el
#      inmueble, los pisos, las medidas, la ciudad): esa pregunta se cambia
#      por la que falta (siguiente_pregunta).
#   I2 Ninguna respuesta termina con la misma pregunta que la anterior: se
#      reconoce lo anotado y se propone otro paso (otra pregunta de la ficha;
#      con botones, invitar a elegir; sin trabajo, la lista; si no, una
#      persona). No aplica si el cliente preguntó algo o tocó un botón; en la
#      toma de datos y en pasos con botones, solo tras un reclamo explícito
#      (_reclama: «ya te dije», «no me respondiste»).
#   I3 Una disculpa nunca va seguida de una pregunta ya repetida (2 de las
#      últimas 3) o reclamada, salvo que ya se ofrezca una persona; reformular
#      UNA vez lo que el cliente no entendió (G24) sí se permite.
#   I4 A la segunda señal seguida de molestia se ofrece una persona (salvo
#      que ya la haya pedido o rechazado).
#   I5 Todo lo anterior aquí, en un solo punto, antes de enviar.
#   Además (Parte 3b): el acuse de los detalles nuevos («Anoto: casa, 2
#   pisos.») si la respuesta no los nombra; no ante una pregunta o un pedido
#   de precio.
# La toma de datos (en_contacto) y los pasos de un servicio del árbol no
# cambian de pregunta (su dato hace falta): la oferta de persona va ANTES de
# la pregunta del paso, que sigue cerrando la respuesta.
# N32: I2, I3 e I4 no reescriben los turnos que el conductor ya resolvió en la
# toma de datos (conductor.REGLAS_DATOS_PROPIAS: la guarda de molestia y el
# precio), que traen su propia escalera de persona y la pregunta del paso.
# El arnés tests/guiones/motor.verificar_invariantes repite estas reglas:
# si cambias una aquí, cámbiala allá.
# Estado: capa["invariantes"] = {"preguntas": [últimas 3], "molestia": n,
# "aplicadas": [{"turno", "regla"}]} (para la traza y las pruebas).
# Probar: python manage.py test apps.chatbot.test_g26_unidades
#         tests.guiones (verificar_invariantes en motor.py)
# =============================================================================
"""Invariantes I1–I5 aplicadas antes de enviar cada respuesta."""

import logging
import re
from typing import Optional

from . import detalles_obra, lexico, siguiente_pregunta as sp

logger = logging.getLogger(__name__)

CLAVE = "invariantes"
MAX_PREGUNTAS = 3

# Preguntas que piden algo de la ficha (I1), por campo.
PIDE_CAMPO = {
    "trabajo": re.compile(r"(que trabajo (tienes en mente|quieres|necesitas)|que te gustaria hacer|"
                          r"que tienes en mente|sobre que trabajo|de que trabajo)"),
    "inmueble": re.compile(r"es en una casa, un apartamento"),
    "pisos": re.compile(r"de cuantos pisos"),
    "medidas": re.compile(r"cuantos metros cuadrados"),
    "ubicacion": re.compile(r"en que ciudad o municipio"),
}
DISCULPA = re.compile(r"(perdona|disculpa|lo siento|tienes razon|no debi preguntar|me explique mal|"
                      r"perdon por)")
_MOLESTIA = re.compile(r"\b(ya te (lo )?dije|ya lo dije|no me entiendes|no entiendes|no me estas entendiendo|"
                       r"otra vez lo mismo|me repites|sigues preguntando|no me escuchas)\b")
_PREGUNTA = re.compile(r"¿[^¿?]*\?")
ACUSE_FICHA = "Tengo anotado: {resumen}."
OFRECE_PERSONA = "Si prefieres, una persona del equipo te contacta: toca el botón de abajo."
OTRA_SALIDA = "Si te queda más fácil, toca una de las opciones de abajo."
OFRECE_LISTA = "¿Prefieres ver la lista de servicios y elegir desde ahí?"
ELIGE_OPCION = "Toca la opción que te sirva abajo o cuéntamelo con tus palabras."


# G27 (B7): frases que dicen que la pregunta quedó anotada.
ANOTADA = re.compile(r"(?:;|,)?\s*(?:ya\s+)?(?:dej[eé]|dejo)\s+tu pregunta anotada"
                     r"|(?:;|,)?\s*tu pregunta (?:ya\s+)?(?:queda|quedó|quedo)\s+anotada", re.IGNORECASE)
_AGRADECE_PREGUNTA = re.compile(r"^(Buena pregunta|Gracias por preguntarlo)\.\s*")
CLAVE_ANOTADAS = "preguntas_anotadas"
PENDIENTE_OTRA_COSA = "otra_cosa"  # idea_primero._otra_cosa
MAX_ANOTADAS = 20


def sin_anotada(reply: str) -> str:
    """La respuesta sin «dejo tu pregunta anotada» (no hubo pregunta que anotar)."""
    texto = ANOTADA.sub("", reply or "")
    texto = re.sub(r"\s+([.;,])", r"\1", texto)
    texto = _AGRADECE_PREGUNTA.sub("Te entiendo. ", texto)
    return re.sub(r"\s{2,}", " ", texto).strip()


def normalizar(texto: str) -> str:
    return sp.normalizar(texto)


def pregunta_final(reply: str) -> Optional[re.Match]:
    preguntas = list(_PREGUNTA.finditer(reply or ""))
    return preguntas[-1] if preguntas else None


def es_molestia(texto: str, decision: Optional[dict] = None) -> bool:
    from . import ayuda_turno
    from .rules import intencion_turno as it
    if not texto or texto.startswith("__"):
        return False
    norm = lexico.normalizar(texto)
    if _MOLESTIA.search(norm) or ayuda_turno.reclama_respuesta(texto):
        return True
    try:
        frustracion = it.frustracion_por_reglas(texto)
    except Exception:
        frustracion = None
    return bool(frustracion) or str((decision or {}).get("intencion") or "") == "frustracion"


def _pregunta_precio(texto: str) -> bool:
    from . import entendimiento_modelo
    return bool(entendimiento_modelo.pregunta_precio_o_proceso(texto))


def _reclama(texto: str) -> bool:
    """Molestia explícita con la conversación («ya te dije», «no me
    respondiste»); no cuenta un fastidio con la obra («qué fastidio la gotera»)."""
    from . import ayuda_turno
    if not texto or texto.startswith("__"):
        return False
    return bool(_MOLESTIA.search(lexico.normalizar(texto))) or bool(ayuda_turno.reclama_respuesta(texto))


def _pregunto(texto: str) -> bool:
    if not texto or texto.startswith("__"):
        return False
    from . import faq_aprobada
    return "?" in texto or bool(faq_aprobada.es_pregunta(texto))


# G27 (B6): prefijos que no responden nada («Para no equivocarme: <pregunta>»).
_RELLENO_PREVIO = re.compile(
    r"^(para no equivocarme|te pregunto de otra forma|con calma vamos paso a paso y te ayudo|tranquilo|"
    r"perdona me explique mal en pocas palabras|disculpa el enredo lo que quise decir|"
    r"tienes razon no quedo claro te lo digo mas simple|claro|listo|entendido|dale|vale|ok)\b")
MIN_PALABRAS_RESPUESTA = 6


def no_entiende(texto: str) -> bool:
    """G27 (B6): pide que le expliquen o dice que no entiende."""
    from . import explica_opciones, mensaje_previo
    if not texto or texto.startswith("__"):
        return False
    return explica_opciones.pide_explicacion(texto) or bool(mensaje_previo.detectar(texto))


def reformula(reply: str) -> bool:
    """La respuesta es la reformulación de G24 («Te lo digo más sencillo:»,
    «Perdona, me expliqué mal. En pocas palabras:»): dice lo mismo en simple,
    aunque lo simple sea la misma pregunta."""
    from . import ayuda_turno, mensaje_previo
    inicio = (reply or "").lstrip()
    return inicio.startswith(tuple(p.strip() for p in ayuda_turno.REFORMULA_PREFIJO) + tuple(mensaje_previo.DISCULPAS))


def respondio_algo(antes_de_la_pregunta: str) -> bool:
    """¿Lo que va antes de la pregunta responde algo (no es solo relleno)?"""
    norm = normalizar(antes_de_la_pregunta)
    resto = _RELLENO_PREVIO.sub("", norm).strip()
    return len(resto.split()) >= MIN_PALABRAS_RESPUESTA


def i2_aplica(texto: str, reply: str, inicio_pregunta: int, decision: Optional[dict], en_ficha: bool,
              hay_botones: bool) -> bool:
    """G27 (B6): ¿terminar con la MISMA pregunta que la anterior es un bucle?
    La excepción «el cliente preguntó algo» solo vale si la respuesta responde
    algo antes de retomar; igual si pidió explicación o dijo que no entiende
    («Para no equivocarme: <la misma pregunta>» es un bucle; «Te lo digo más
    sencillo: <explicación>. <pregunta>» no)."""
    boton = (texto or "").startswith("__")
    if boton:
        return False
    pregunto = _pregunto(texto) or str((decision or {}).get("intencion") or "") == "pregunta"
    if _reclama(texto) and not pregunto:
        return True  # «sigues sin responderme»: un reclamo con la misma pregunta es bucle (como antes)
    if pregunto or no_entiende(texto):
        return not (respondio_algo(reply[:inicio_pregunta]) or reformula(reply))
    return en_ficha and not hay_botones


def _contexto_ficha(sesion) -> bool:
    """¿La siguiente pregunta puede salir de la ficha? (no en la toma de
    datos ni a mitad de un servicio del árbol)."""
    from .rules import conversation_manager as cmod
    if sesion.en_contacto or sesion.finalizada:
        return False
    if sesion.pregunta_pendiente or not sesion.en_arbol:
        return True
    return sesion.arbol_paso in cmod.PASOS_MENU_ARBOL and not sesion.idea


def _inicio_oracion(reply: str, pos: int) -> int:
    """Inicio de la oración que contiene `pos` (después de . ! ? o salto)."""
    corte = max(reply.rfind(s, 0, pos) for s in (". ", "! ", "? ", "\n", "» ", ": "))
    return 0 if corte < 0 else corte + (1 if reply[corte] == "\n" else 2)


def _reemplazar_desde(reply: str, inicio: int, nuevo: str) -> str:
    """Cambia la pregunta (y lo que sigue) por `nuevo`, conservando una oferta
    de persona que viniera después."""
    cola = reply[inicio:]
    persona = OFRECE_PERSONA if "persona del equipo" in cola else ""
    base = reply[:inicio].rstrip()
    sep = "\n\n" if base.endswith((".", "!")) and "\n\n" in reply[:inicio + 2] else " "
    return " ".join(p for p in [(base + sep + nuevo).strip() if base else nuevo, persona] if p).strip()


def _con_persona(opciones: Optional[list], capa: dict) -> list:
    from . import meta_intencion
    return meta_intencion.con_salida(opciones, capa=capa)


def _tiene_persona(opciones: Optional[list]) -> bool:
    from .capa_intencion import SENTINEL_CAPA_PERSONA
    return any(o.get("value") == SENTINEL_CAPA_PERSONA for o in opciones or [])


def _resuelto_por_el_conductor() -> bool:
    from . import conductor
    return conductor.en_modo_conductor() and conductor.regla_fijada() in conductor.REGLAS_DATOS_PROPIAS


def aplicar(session, message: str, resultado: dict, nuevos: Optional[dict] = None) -> dict:
    """La respuesta con las invariantes aplicadas (y el estado actualizado)."""
    from . import router
    sesion = router._cargar_sesion_fsm(session)
    capa = dict(sesion.capa or {})
    estado = dict(capa.get(CLAVE) or {})
    previas = list(estado.get("preguntas") or [])
    reply = resultado.get("reply") or ""
    opciones = resultado.get("options")
    texto = (message or "").strip()
    turno = int(sesion.contador_turnos or 0)
    aplicadas = []
    ficha = sp.ficha_de(sesion, capa)
    en_ficha = _contexto_ficha(sesion)

    # G27 (B7): «ya dejé tu pregunta anotada» solo si el registro existe: si
    # el cliente preguntó algo, se anota en la ficha (capa["preguntas_anotadas"]);
    # si no preguntó nada (confusión, queja), la frase va sin «anotada».
    if ANOTADA.search(reply):
        if _pregunto(texto) or _pregunta_precio(texto):
            anotadas = list(capa.get(CLAVE_ANOTADAS) or [])
            if not any(a.get("turno") == turno for a in anotadas):
                anotadas.append({"turno": turno, "texto": texto[:200]})
            capa[CLAVE_ANOTADAS] = anotadas[-MAX_ANOTADAS:]
            aplicadas.append("B7_anotada")
        else:
            reply = sin_anotada(reply)
            aplicadas.append("B7_sin_anotada")

    # Parte 3b: el acuse de los detalles nuevos, si la respuesta no los nombra.
    # No con una pregunta o un pedido de estimado: la respuesta los atiende y
    # el detalle queda igual en la ficha.
    if nuevos and detalles_obra.merece_acuse(nuevos, texto) and reply \
            and not _pregunto(texto) and not detalles_obra.pide_estimado(texto) and not _pregunta_precio(texto):
        palabras = detalles_obra.palabras_de(nuevos)
        bajo = reply.lower()
        if not palabras or not all(p in bajo for p in palabras):
            acuse = detalles_obra.acuse(nuevos, ficha)
            if acuse and acuse not in reply:
                reply = f"{acuse} {reply}"
                aplicadas.append("acuse_detalles")

    # I1: no pedir lo que la ficha ya tiene. G27: con «otra cosa» pendiente
    # (rechazó las opciones), pedirle que lo describa con sus palabras no es
    # pedir el trabajo de nuevo.
    m = pregunta_final(reply)
    if m and en_ficha and (sesion.pregunta_pendiente or {}).get("tipo") != PENDIENTE_OTRA_COSA:
        norm_q = normalizar(m.group(0))
        for campo, regex in PIDE_CAMPO.items():
            if regex.search(norm_q) and not sp._falta(campo, ficha):
                sig = sp.siguiente_pregunta(ficha, {"evitar": previas[-1:]})
                if sig is None:
                    nuevo = ACUSE_FICHA.format(resumen=ficha["trabajo"]) if ficha.get("trabajo") else ""
                    nuevo = (nuevo + " ¿Seguimos con eso o prefieres cambiarlo?").strip()
                else:
                    nuevo = sig.texto
                    if sig.opciones:
                        opciones = sig.opciones + [o for o in opciones or [] if _tiene_persona([o])]
                    elif campo == "trabajo":
                        opciones = [o for o in opciones or [] if _tiene_persona([o])] or None
                if nuevo and nuevo.strip() in reply:
                    break  # ya lo dice: no se duplica (G27, «Sin problema. Sin problema.»)
                reply = _reemplazar_desde(reply, _inicio_oracion(reply, m.start()), nuevo)
                aplicadas.append(f"I1_{campo}")
                break

    # I2 / I3: no terminar con la misma pregunta que la anterior; una
    # disculpa nunca va seguida de una pregunta ya hecha.
    m = pregunta_final(reply)
    # N32 (Parte 3): la guarda de molestia y el precio de la toma de datos ya
    # los resolvió el conductor (con la pregunta del paso al final y la persona
    # según su escalera): I2, I3 e I4 no los reescriben.
    propio = _resuelto_por_el_conductor()
    if m and previas and not propio:
        q = normalizar(m.group(0))
        # Si el cliente preguntó algo, responderlo y retomar el paso es avanzar
        # (no es un bucle): I2 no aplica; I3 sí. En la toma de datos y en un
        # paso del árbol, I2 solo cuando el turno no se resolvió (molestia o
        # ambiguo): ahí repetir la pregunta del dato es lo esperado.
        decision = capa.get("decision") or {}
        # Un clic en un botón no es un bucle (el cliente eligió). En un paso con
        # botones o de la toma de datos, solo cuenta un reclamo explícito, una
        # pregunta sin respuesta o que no entiende (G27, B6: i2_aplica).
        boton = texto.startswith("__")
        hay_botones = any(not _tiene_persona([o]) for o in opciones or [])
        atascado = _reclama(texto)
        confusion = no_entiende(texto)
        repetida = q == previas[-1] and i2_aplica(texto, reply, m.start(), decision, en_ficha, hay_botones)
        # I3: la disculpa que vuelve a una pregunta YA repetida o tras un
        # reclamo («ya te dije»). Reformular una vez la pregunta que el
        # cliente no entendió (G24, «no entiendo») sí se permite.
        disculpa_repite = bool(DISCULPA.search(lexico.normalizar(reply[:m.start()]))) and q in previas \
                and not boton and (atascado or previas.count(q) >= 2) and not _tiene_persona(opciones)
        if repetida or disculpa_repite:
            regla = "I2" if repetida else "I3"
            botones_paso = [o for o in opciones or [] if not _tiene_persona([o])]
            sig = sp.siguiente_pregunta(ficha, {"evitar": previas + [q]}) if en_ficha and not botones_paso else None
            inicio = _inicio_oracion(reply, m.start())
            lista_ya = normalizar(OFRECE_LISTA) in previas
            if en_ficha and botones_paso:
                # El paso tiene botones: siguen a la vista y la pregunta se
                # cambia por una invitación a elegir (no se repite). Si no
                # entiende (B6), además una persona.
                reply = _reemplazar_desde(reply, inicio, ELIGE_OPCION)
                if confusion and not (capa.get("pidio_persona") or capa.get("rechazo_persona")) \
                        and not _tiene_persona(opciones):
                    reply = f"{reply} {OFRECE_PERSONA}"
                    opciones = _con_persona(opciones, capa)
            elif sig is not None:
                acuse = ""
                if ficha.get("trabajo") and ficha["trabajo"] not in reply:
                    acuse = ACUSE_FICHA.format(resumen=ficha["trabajo"]) + " "
                reply = _reemplazar_desde(reply, inicio, acuse + sig.texto)
                if sig.opciones:
                    opciones = sig.opciones + [o for o in opciones or [] if _tiene_persona([o])]
                elif sig.campo != "alcance":
                    opciones = [o for o in opciones or [] if _tiene_persona([o])] or None
            elif not en_ficha:
                # Toma de datos / paso del árbol: el dato hace falta y su
                # pregunta sigue cerrando la respuesta; el otro paso (una
                # persona) va justo antes de ella.
                if (capa.get("pidio_persona") or capa.get("rechazo_persona")) and opciones:
                    # G27 (B6): sin poder ofrecer otra vez a una persona y con
                    # botones a la vista, la misma pregunta no se repite: se
                    # invita a tocar un botón («sigues sin responderme»).
                    salida = None
                    reply = _reemplazar_desde(reply, inicio, ELIGE_OPCION)
                elif capa.get("pidio_persona") or capa.get("rechazo_persona"):
                    salida = "Si no lo tienes a mano, dímelo y seguimos."
                else:
                    salida = OFRECE_PERSONA
                    opciones = _con_persona(opciones, capa)
                if salida and salida not in reply:
                    base = reply[:inicio].rstrip()
                    reply = " ".join(p for p in (base, salida, reply[inicio:].strip()) if p)
            elif not ficha.get("trabajo") and not lista_ya:
                # Sin trabajo y sin otra pregunta: otro camino, la lista.
                from .idea_primero import ETIQUETA_LISTA, SENT_LISTA
                cuerpo = reply[:inicio].rstrip() or "Entendido."
                reply = f"{cuerpo} {OFRECE_LISTA}".strip()
                # Las opciones del paso siguen a la vista; se suma la lista.
                opciones = list(opciones or [])
                if not any(o.get("value") == SENT_LISTA for o in opciones):
                    opciones.append({"label": ETIQUETA_LISTA, "value": SENT_LISTA})
            else:
                # Con la ficha completa: lo anotado y una persona.
                cuerpo = reply[:inicio].rstrip()
                if capa.get("pidio_persona") or capa.get("rechazo_persona"):
                    salida = OTRA_SALIDA if opciones else "Cuando quieras, seguimos con lo que tengo anotado."
                else:
                    salida = OFRECE_PERSONA
                    opciones = _con_persona(opciones, capa)
                if not cuerpo:
                    cuerpo = ACUSE_FICHA.format(resumen=ficha["trabajo"]) if ficha.get("trabajo") else "Entendido."
                reply = f"{cuerpo} {salida}".strip()
            aplicadas.append(regla)

    # I4: a la segunda señal seguida de molestia, ofrecer una persona.
    molestia = int(estado.get("molestia") or 0) + 1 if es_molestia(texto, capa.get("decision")) else 0
    if molestia >= 2 and not propio and not (capa.get("pidio_persona") or capa.get("rechazo_persona")) \
            and not sesion.finalizada and not _tiene_persona(opciones):
        opciones = _con_persona(opciones, capa)
        if "persona" not in reply.lower():
            reply = f"{reply} {OFRECE_PERSONA}".strip()
        aplicadas.append("I4")

    final = pregunta_final(reply)
    if final:
        previas = (previas + [normalizar(final.group(0))])[-MAX_PREGUNTAS:]
    estado.update({"preguntas": previas, "molestia": molestia})
    if aplicadas:
        estado["aplicadas"] = (list(estado.get("aplicadas") or []) + [{"turno": turno, "reglas": aplicadas}])[-20:]
        logger.info("invariantes turno=%s reglas=%s", turno, ",".join(aplicadas))
    capa[CLAVE] = estado
    session.intake_state = {**(session.intake_state or {}), "capa": capa}
    if reply != (resultado.get("reply") or "") or opciones is not resultado.get("options"):
        resultado = {**resultado, "reply": reply, "options": opciones}
    return resultado
