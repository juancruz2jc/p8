# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/conductor.py
# -----------------------------------------------------------------------------
# N24 (dic-2026): medida suelta con 2+ trabajos por m² (_medida_ambigua): si la
# última pregunta era de un trabajo, se le asigna; si no, «¿Esos X m² son de A
# o de B?» con botones, UNA vez por conversación (estado["ambigua_preguntada"]).
# Mesones: PREGUNTA_MEDIDA_MESON con el botón «No sé» (es_meson).
# N30 (dic-2026): las reglas son dueñas de los servicios, la medida y el paso
# siguiente; el modelo solo redacta. _servicios_por_reglas (servicios_reglas:
# id canónico, la lista solo crece, quitar con confirmación), es_avance /
# _avanzar, _paso_siguiente («¿Seguimos…?» con los mínimos; el área no se
# repite), pide_precio (tolerante), _corregir_medida, _tras_envio_por_reglas
# («nueva», saludo, precio tras el envío), _tras_pregunta_repetida.
# N31 (dic-2026): la medida sin asignar se pregunta otra vez al avanzar
# (_repreguntar_medida) y, sin respuesta, queda como nota de la solicitud
# (estado["notas_solicitud"] → observaciones); en la toma de datos las preguntas
# del modelo se quitan (sin_preguntas) y queda la del paso; tercer desvío del
# consentimiento: CONSENTIMIENTO_INSISTE (alterna con POR_AHORA_CORTO).
# N29 (dic-2026): despues() deja una sola pregunta por paso
# (vd.sin_preguntas_duplicadas); «hola» en la fase de datos: SALUDO_EN_DATOS
# + el paso, sin modelo (es_solo_saludo); decidir() retoma la pregunta del
# contacto con una persona tras un servicio o un precio (retomar_contacto).
# N26 (dic-2026), fase de datos (_decidir_fase): una pregunta fuera de alcance
# (es_fuera_de_alcance) recibe FUERA_DE_ALCANCE_CORTO + la pregunta pendiente
# (nunca el texto de precios); al pedir el teléfono, «me llamo X» corrige el
# nombre (conductor_datos.nombre_corregido), lo confirma y vuelve a pedirlo.
# N18 (dic-2026): si el modelo falla (plazo, caída, salida inválida) el turno
# sigue por las reglas (_respaldo_por_reglas, motivo «respaldo_por_timeout»);
# «no sé / ni idea» a la medida con un trabajo anotado lo resuelve una regla
# (_no_sabe_medida -> «pendiente de visita»). docs/modo_conductor.md, «Tiempos».
# N16 (dic-2026): sin dato aprobado, texto_por_motivo usa
# conductor_politicas.texto_seguro(tema) (POLITICA_SEGURA o el texto seguro de
# la entrada por confirmar del tema, p. ej. la duración de la obra).
# MODO CONDUCTOR (LLM_MODO="conductor"; docs/modo_conductor.md, «Reparto»).
# El MODELO conduce la conversación del proyecto (también el saludo): entiende,
# responde, pregunta datos del proyecto y propone la cotización. Las REGLAS
# conducen la FASE DE DATOS (conductor_datos; orden en conductor_config):
# consentimiento → nombre → teléfono → correo → mapa → resumen → envío.
# - decidir(): el turno en modo conductor. Devuelve {"regla", "respuesta"}
#   (la responde el conductor) o {"regla", "mensaje"} (sigue el flujo de
#   siempre con ese texto: botones, pin del mapa, el dato del paso ya
#   validado por formato, persona, despedida o salida).
# - Oferta: proponer_cotizacion válido -> «¿Seguimos con la cotización?» con
#   Sí / Todavía no (regla). «Sí» (o pedir cotizar o agendar) abre la fase de
#   datos; «Todavía no» vuelve a conversar y no se insiste sin datos nuevos.
# - Fase de datos: el texto que no responde el paso es un desvío. En un paso
#   CERRADO (conductor_config.CAMPOS_SIN_PREGUNTAS) respuesta fija y la duda
#   se guarda (la responde el modelo tras confirmar el resumen); en uno
#   ABIERTO responde el modelo y el paso se retoma UNA vez. Al segundo desvío
#   en el mismo paso, se ofrece una persona.
# - Red de seguridad: si el modelo falla tras el reintento, UNA frase honesta
#   (conductor_config.RED_SEGURIDAD), sin manejadores que interpreten el texto;
#   a la segunda seguida, una persona.
# - N14: políticas sin respaldo (conductor_politicas: entrada y salida), el
#   precio sin medidas (respuesta guiada + «Seguir con la cotización» /
#   «Hablar con una persona», conductor_persona), la visita «por coordinar»,
#   «¿para cuándo quedó la visita?» desde el estado, despedidas según el
#   estado, el nombre con la marca {nombre}, un texto por motivo de rechazo y
#   la persona como último recurso (guarda en despues: una oferta cada
#   conductor_config.VENTANA_PERSONA turnos, solo en los casos permitidos).
# - despues(): tras CUALQUIER turno: modo, historial, dudas tras el resumen.
# Rechazos: capa["conductor"]["rechazos"] y el registro (acción propuesta,
# modo y motivo; sin datos personales).
# Probar: python manage.py test apps.chatbot.test_conductor tests.guiones.test_conductor_guiones
# =============================================================================
"""Modo conductor: el modelo conversa, el código decide lo concreto y valida."""

import copy
import logging
import re
import time
from contextvars import ContextVar
from typing import Optional

from django.conf import settings

from . import conductor_config as cfg
from . import conductor_datos as cd
from . import conductor_persona as cp
from . import conductor_politicas as pol
from . import conductor_estado as ce
from . import conductor_modelo as cmod
from . import conductor_modos as modos
from . import conductor_validador as vd
from . import llm_cliente, traza_turno

logger = logging.getLogger(__name__)

MAX_HISTORIAL = 6
MAX_RECHAZOS = 30

# Pregunta canónica de cada dato (la agrega el código con preguntar_dato).
PREGUNTAS = {
    "servicio": "¿Qué trabajo quieres hacer?",
    "cantidad": "¿Cuántas unidades son?",
    "medida": "¿Más o menos cuánto mide? Si no lo sabes, lo medimos en la visita.",
    "zona": "¿Es zona urbana o rural?",
    "referencia": "¿Alguna referencia para llegar?",
    "plazo": "¿Para cuándo te gustaría tenerlo listo?",
    "espacio": "¿En qué espacio es: casa, apartamento, local...?",
}
PREGUNTA_MEDIDA_LINEAL = "¿Más o menos cuántos metros de largo son? Si no lo sabes, lo medimos en la visita."
# N24: mesones (sexta ronda del dueño: por m², solo mano de obra), con el botón «No sé».
PREGUNTA_MEDIDA_MESON = "¿Cuántos m² tiene el mesón, aproximadamente? Si no lo sabes, lo medimos en la visita."
BOTON_NO_SE = {"label": "No sé", "value": "No sé"}

# Tras despedirse (o con el contacto con una persona ya hecho) estas reglas
# no reabren un paso: «ok», «gracias», «sí», «no», un dato suelto.
REGLAS_SIN_REABRIR = ("si_no", "despedida", "salida", "formato")
CIERRES = ("Con gusto. Si necesitas algo más, aquí estoy.",
           "Listo. Cuando quieras retomar, escríbeme.")

_PIN = re.compile(r"^\s*(?:ubicacion:\s*-?\d|📍)")
_SALIDA = re.compile(r"\b(?:no quiero (?:hablar|seguir|conversar)(?: mas)?|ya no quiero (?:hablar|seguir)|"
                     r"no (?:hablo|sigo|escribo|converso) mas|"
                     r"dejemos(?:lo)? (?:asi|hasta aqui)|no me escribas mas)\b")


# Frases que no van pegadas a una respuesta normal (N14, puntos 6 y 7).
_FRASE_PERSONA = re.compile(r"\s*(?:Si (?:lo )?prefieres|Si quieres),?\s+(?:que\s+)?una persona del equipo[^.!?]*[.!?]",
                            re.IGNORECASE)
_FRASE_CANAL = re.compile(r"[^.!?]*\b(?:te|lo|la)\s+(?:contactar\w*|llamar\w*|escribir\w*)\s+por\s+"
                          r"(?:tel[eé]fono|whatsapp|correo|celular)[^.!?]*[.!?]", re.IGNORECASE)
_SIN_HORARIO = re.compile(r"\b(?:no puedo (?:en )?ningun\w*|ningun\w* (?:horario |dia |de esos )?me sirve|"
                          r"no me sirve ningun\w*|otro dia|otra fecha|no puedo (?:ese|los|el) (?:dia|lunes)|"
                          r"no puedo los lunes|ningun horario)\b")
_PIDE_PRECIO = re.compile(r"\b(?:cuanto (?:cuesta|cuestan|vale|valen|sale|salen|cobran|me cobran|me sale|me saldria|"
                          r"costaria|valdria|seria|es)|precios?|valor|costos?|tarifas?|un estimado|estimados?)\b|"
                          # N23: «en cuánto», «por cuánto me saldría», «cuánto podría salirme».
                          r"\b(?:en|por) cuanto\b|\bcuanto (?:podria|puede|va a|iria a|me va a|me podria) "
                          r"(?:salir|costar|valer|cobrar)\w*|\bsalirme\b|\bsaldria\b")
# N30 (Parte 4a): «KUANTO VALE», «cuanto bale», «en cuánto me queda todo».
_TIPEOS_PRECIO = ((re.compile(r"\bk(?=[uw]?[aeiou])"), "c"), (re.compile(r"\bq(?=an)"), "cu"),
                  (re.compile(r"\bcua?mto\b|\bcuant\b|\bcuantoo+\b|\bcunto\b|\bcaunto\b"), "cuanto"),
                  (re.compile(r"\bbal(e|en|dria|ga)\b"), r"val\1"), (re.compile(r"\bsald?ria\b"), "saldria"),
                  (re.compile(r"\bcuest(?:e|a+)\b"), "cuesta"))
_PRECIO_QUEDA = re.compile(r"\bcuanto (?:me |nos )?(?:queda|quedaria|sale|saldria|va a salir|vale|cuesta)\b")


def pide_precio(norm: str) -> bool:
    """¿Pregunta un precio? Tolera mayúsculas y errores de escritura (N30)."""
    texto = (norm or "").lower()
    for patron, cambio in _TIPEOS_PRECIO:
        texto = patron.sub(cambio, texto)
    return bool(_PIDE_PRECIO.search(texto) or _PRECIO_QUEDA.search(texto))


_PREGUNTA_VISITA = re.compile(r"\b(?:para )?cuando (?:queda|quedo|es|seria|sera|va a ser|vienen|viene|van a venir)\b|"
                              r"\bque dia (?:es|queda|quedo|vienen|viene)\b|\bfecha de (?:la|mi) visita\b")
_AGRADECE = {"bueno", "ok", "okey", "okay", "vale", "listo", "perfecto", "dale", "de", "acuerdo", "entendido",
             "genial", "super", "muchas", "mil", "gracias", "bien", "muy", "esta", "ya", "va"}
_SOLO_PREGUNTO = re.compile(r"\bsolo (?:estaba )?pregunt\w*|\bera (?:solo )?(?:una )?(?:pregunta|duda)\b|"
                            r"\bsolo (?:queria )?(?:saber|averiguar)\b")
_FINALIZA = re.compile(r"^(?:no|nada|nada mas|ya|ya no|no gracias|ya finalizamos|finalicemos|finalizamos|"
                       r"eso es todo|es todo|ya esta|listo|ninguna|no tengo mas|no mas)\b")

_regla: ContextVar = ContextVar("conductor_regla", default=None)
# Una oferta de persona permitida en este turno (los casos de N14, punto 7).
_persona_ok: ContextVar = ContextVar("conductor_persona_ok", default=False)
# Rechazos de un turno que terminó en la red de seguridad: el flujo vuelve a
# leer la sesión, así que se guardan aquí y `despues` los suma al estado.
_rechazos_turno: ContextVar = ContextVar("conductor_rechazos", default=None)


def fijar_regla(regla: Optional[str]) -> None:
    """La regla que decidió este turno (None: el modelo; "red_de_seguridad")."""
    _regla.set(regla)
    if regla is None:
        _rechazos_turno.set(None)


def abrir_turno() -> None:
    """Al empezar el turno: sin regla, sin rechazos y sin permiso para ofrecer
    una persona (lo dan decidir, la red de seguridad o despues)."""
    fijar_regla(None)
    _persona_ok.set(False)
    llm_cliente.fijar_sin_modelo(False)
    cmod.iniciar_turno()  # N20: presupuesto del turno y proveedores fallidos


def regla_fijada() -> Optional[str]:
    return _regla.get()


def activo() -> bool:
    """Modo conductor con un modelo disponible. Sin proveedor, el modo
    conductor se comporta como «reglas» (el flujo de siempre)."""
    return getattr(settings, "LLM_MODO", "reglas") == "conductor" and cmod.disponible()


def en_modo_conductor() -> bool:
    return getattr(settings, "LLM_MODO", "reglas") == "conductor"


# ---------------------------------------------------------------------------
# Lo que deciden las reglas (lista cerrada)
# ---------------------------------------------------------------------------
def regla_del_turno(sesion, capa: dict, texto: str, *, es_boton: bool, limpio: bool) -> Optional[str]:
    """El motivo si este turno lo deciden las reglas; None si va al modelo."""
    from . import ayuda_turno, contacto_persona, meta_intencion
    from .rules import regex_validators as rv
    crudo = (texto or "").strip()
    if not crudo or es_boton or crudo.startswith("__"):
        return "evento"
    if _PIN.match(rv.normalizar(crudo)) or crudo.startswith("📍"):
        return "evento_mapa"
    if contacto_persona.activo(capa):
        return "contacto_persona"
    # Un «sí», un «no» o un dato suelto responden a la última pregunta: si la
    # hizo el modelo (fuera del flujo), los entiende el modelo; si la hizo el
    # flujo, las reglas.
    pregunto_modelo = ((capa.get("decision") or {}).get("intencion") == "conductor"
                       and not getattr(sesion, "en_contacto", False) and not getattr(sesion, "en_arbol", False))
    if limpio and not pregunto_modelo:
        return "formato"
    if rv.respuesta_corta(crudo) and not pregunto_modelo:
        return "si_no"
    norm = rv.normalizar(crudo)
    palabras = len(norm.split())
    if meta_intencion.rechaza_persona(crudo):
        return None  # matiz: lo entiende el modelo
    if meta_intencion.pide_persona(crudo) or contacto_persona.pide_canal(crudo):
        return "persona"
    if _SALIDA.search(norm) or meta_intencion.detectar(crudo, sesion) == (meta_intencion.CANCELAR, None):
        return "salida"
    if ayuda_turno.es_despedida(crudo) or (rv.es_despedida(crudo) and palabras <= 5):
        return "despedida"
    return None  # el saludo también lo responde el modelo


# ---------------------------------------------------------------------------
# Turno del modelo
# ---------------------------------------------------------------------------
def _pregunta_de(estado: dict, campo: Optional[str]) -> str:
    if campo == "medida" and (ce.servicio_actual(estado) or {}).get("lineal"):
        return PREGUNTA_MEDIDA_LINEAL
    if campo == "medida" and es_meson(ce.servicio_actual(estado)):
        return PREGUNTA_MEDIDA_MESON
    return PREGUNTAS.get(campo or "", "")


CLAVES_MESON = frozenset({"bano_cocina_integral:24a", "bano_cocina_integral:24b", "bano_cocina_integral:24c"})


def es_meson(servicio_: Optional[dict]) -> bool:
    """N24: el trabajo de la ficha es un mesón (24a–24c del catálogo). N25: no
    depende del rango referencial (el precio de los mesones volvió a ocultarse)."""
    if not servicio_ or servicio_.get("libre"):
        return False
    from . import estimado_referencial as er
    claves, _, _ = er.claves_del_servicio(servicio_)
    return bool(claves) and all(c in CLAVES_MESON for c in claves)


def _registrar_rechazos(estado: dict, motivos: list, tipo: str, accion: str = "", fragmentos=None) -> None:
    """Traza, registro (acción propuesta, modo, motivo y el fragmento que lo
    activó, enmascarado; sin datos personales) y estado."""
    from .rules.idea_cliente import quitar_datos_de_contacto
    for motivo in motivos:
        traza_turno.marcar_descarte(f"conductor_{motivo}")
        fragmento = quitar_datos_de_contacto(str((fragmentos or {}).get(motivo) or ""))[:60]
        logger.info("conductor rechazo=%s tipo=%s accion=%s modo=%s fase=%s fragmento=«%s»", motivo, tipo,
                    accion or "-", estado.get("modo"), estado.get("fase_datos") or "-", fragmento)
    estado["rechazos"] = (list(estado.get("rechazos") or []) + [
        {"turno": estado.get("turnos", 0), "tipo": tipo, "motivo": m, **({"accion": accion} if accion else {})}
        for m in motivos])[-MAX_RECHAZOS:]


def _acciones(estado: dict) -> tuple:
    return cfg.acciones_permitidas(estado.get("modo"), bool(estado.get("fase_datos")))


def _consultar(sesion, capa: dict, estado: dict, texto: str):
    """El modelo + el validador, con UN reintento con la corrección. La
    revisión válida, o None (falló el modelo o dos salidas rechazadas)."""
    from . import conocimiento, detalles_obra, meta_intencion
    nombres = [v for v in [(getattr(sesion, "datos", None) or {}).get("nombre"), cd.retenidos().get("nombre")] if v]
    acciones = _acciones(estado)
    # Políticas (N14, punto 5): el tema de la pregunta y lo aprobado que lo respalda.
    tema = pol.tema_de(texto)
    datos_empresa = list(conocimiento.bloque_datos_empresa(texto))
    for extra in pol.respaldo(tema) + ([cfg.RESPUESTA_MATERIALES] if tema == "materiales" else []):
        if extra not in datos_empresa:
            datos_empresa.append(extra)
    estado["tema_turno"] = tema
    estado["motivos_fallo"] = []
    estado["puede_usar_nombre"] = _puede_usar_nombre(estado)
    contexto = {
        "datos_empresa": datos_empresa,
        "aprobados_estado": ce.aprobados_del_estado(estado),
        "tema": tema,
        "tema_sin_respaldo": bool(tema and tema != "materiales" and not pol.respaldo(tema)),
        "ultima_pregunta": vd.pregunta_final(capa.get("ultima") or ""),
        "es_queja": meta_intencion.queja(texto) is not None,
        # Cifras calculadas por el código desde el mensaje (60 m² = 4 x 15).
        "cifras_extra": [str(detalles_obra.de_capa(capa))],
        "nombres": nombres,
        "acciones": acciones,
        "fase_datos": estado.get("fase_datos"),
        "pregunta_para": lambda accion, campo: _pregunta_de(estado, campo) if accion == "preguntar_dato" else "",
    }
    instruccion = pol.instruccion(tema)
    usuario = cmod.entrada(estado, texto, estado.get("historial"), contexto["datos_empresa"], nombres,
                           acciones=acciones, instruccion_tema=instruccion)
    inicio = time.monotonic()  # N18: el turno completo no pasa del techo
    for intento in range(2):
        resta = None if intento == 0 else llm_cliente.TECHO_PLAZO_S - (time.monotonic() - inicio)
        salida, fallo = cmod.llamar(usuario, intentos=2 if intento == 0 else 1, presupuesto_s=resta)
        if salida is None:
            _registrar_rechazos(estado, [f"modelo_{fallo}"], "modelo")
            estado["motivos_fallo"] = [f"modelo_{fallo}"]
            return None
        contexto["ultimo_intento"] = intento == 1
        revision = vd.validar(salida, estado, texto, contexto)
        if revision.descartadas:
            _registrar_rechazos(estado, revision.descartadas, "actualizacion", revision.accion)
        if revision.ok:
            return revision
        _registrar_rechazos(estado, revision.motivos, "respuesta", revision.accion, revision.fragmentos)
        estado["motivos_fallo"] = list(revision.motivos)
        if intento == 1 and vd.SIN_JSON in revision.motivos and cmod.proveedor_que_respondio():
            # N20 (2.2): salida sin JSON válido tras la corrección: fallo del proveedor.
            cmod.fallo_del_turno(cmod.proveedor_que_respondio(), "json_invalido")
        if intento == 0:
            usuario = cmod.entrada(estado, texto, estado.get("historial"), contexto["datos_empresa"], nombres,
                                   correccion=vd.correccion(revision.motivos, acciones, revision.faltan),
                                   acciones=acciones, instruccion_tema=instruccion)
    logger.info("conductor red_de_seguridad modo=%s", estado.get("modo"))
    return None


def atender(session, sesion, capa: dict, texto: str, opciones: Optional[list], paso_texto: str) -> Optional[dict]:
    """El turno del modelo fuera de la fase de datos: {"respuesta", "options",
    "selector"}, o None si el modelo falló (la red de seguridad la pone decidir)."""
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    estado["fase_datos"] = None
    if estado["modo"] in (modos.CONTACTO, modos.CERRADA):
        from . import contacto_persona
        if not contacto_persona.activo(capa):
            # Texto libre nuevo tras el contacto o la despedida: se vuelve a explorar.
            modos.aplicar(estado, modos.TEMA_NUEVO)
    revision = _consultar(sesion, capa, estado, texto)
    if revision is None:
        ce.guardar(capa, estado)
        sesion.capa = capa
        return None
    estado["fallos_seguidos"] = 0
    respuesta = _aplicar(sesion, capa, estado, revision, opciones, paso_texto, texto)
    traza_turno.marcar_decision(3, "conductor", revision.plan["accion"],
                                campos=[a["campo"] for a in revision.actualizaciones])
    return respuesta


def _servicio_del_modelo(estado: dict, tipo: str) -> Optional[dict]:
    """El servicio de la ficha al que se refiere el modelo (nunca uno nuevo)."""
    from . import servicios_reglas as sr
    for det in sr.detectar(str(tipo or "")):
        existente = sr.presente(estado, det["id"])
        if existente is not None:
            return existente
    return ce.servicio(estado, str(tipo or ""))


def _aplicar_actualizaciones(sesion, estado: dict, actualizaciones: list, crudo: str = "") -> set:
    """Datos del proyecto en la ficha (dichos). Una referencia va a su campo
    del flujo (o, sin autorización, solo a la memoria de conductor_datos).
    N30: los servicios los ponen las reglas; el modelo no quita, no reemplaza
    y solo agrega uno si la ficha está vacía y las reglas no lo vieron. Una
    medida del modelo solo vale si el cliente dio un número en este mensaje
    y las reglas no la asignaron ya; nunca «unidades» cuando hay m²."""
    from . import servicios_reglas as sr
    llenos = set()
    turno = estado.get("turnos")
    con_numero = bool(re.search(r"\d|\b(?:un|una|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|"
                                r"quince|veinte|treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa|cien|"
                                r"ciento|doscientos|trescientos|mil|medio)\b", (crudo or "").lower()))
    habla_m2 = bool(re.search(r"\b(?:m2|m²|metros?|mts?)\b", (crudo or "").lower()))
    for act in actualizaciones:
        nombre, valor, evidencia = act["campo"], act["valor"], act["evidencia"]
        if nombre == "servicio":
            if estado.get("servicio_por_regla") == turno:
                continue  # N23: lo agregó la regla en este turno (no se duplica con otro nombre)
            detectados = sr.detectar(str(valor or ""), exigir_pedido=False)
            prueba = {"tipo": ce.campo(str(valor or ""), ce.DICHO)}
            if detectados:
                nuevos = [d for d in detectados if sr.presente(estado, d["id"]) is None]
                precisa = all(sr.refina(estado, {"canonico": d["id"], "consulta": d["consulta"],
                                                 "tipo": ce.campo(d["nombre"], ce.DICHO)}) for d in nuevos)
                if nuevos and estado["servicios"] and not precisa:
                    _registrar_rechazos(estado, ["servicio_del_modelo"], "actualizacion")
                    continue  # el cliente no lo nombró: el modelo no cambia la lista
                for det in detectados:
                    sr.agregar(estado, det, evidencia)
            elif not estado["servicios"] or sr.refina(estado, prueba):
                ce.agregar_servicio(estado, valor, ce.DICHO, evidencia)
            elif ce.servicio(estado, str(valor or "")) is None:
                _registrar_rechazos(estado, ["servicio_del_modelo"], "actualizacion")
                continue
            sr.refinar(estado)
        elif nombre in ce.CAMPOS_SERVICIO:
            destino = (_servicio_del_modelo(estado, act["servicio"]) if act.get("servicio") else None) \
                or ce.servicio_actual(estado)
            if destino is None:
                _registrar_rechazos(estado, ["sin_servicio"], "actualizacion")
                continue
            if nombre in ("medida", "cantidad") and (estado.get("medida_por_regla") == turno or not con_numero):
                _registrar_rechazos(estado, ["medida_sin_evidencia"], "actualizacion")
                continue  # nunca hereda la medida de otro servicio ni la inventa
            medida_m2 = ce.sabido(destino.get("medida")) and (destino["medida"]["valor"] or {}).get("unidad") == "m2"
            if nombre == "cantidad" and (medida_m2 or habla_m2):
                _registrar_rechazos(estado, ["unidades_con_m2"], "actualizacion")
                continue  # «40 unidades» de unos m²
            destino[nombre] = ce.campo(valor, ce.DICHO, evidencia)
            if nombre == "medida":
                destino.pop("cantidad", None)
        elif nombre == "referencia":
            if ce.sabido(estado["general"].get("consentimiento")):
                sesion.datos.setdefault("referencia", valor + cd.NOTA_REFERENCIA)
            else:
                cd.retener(referencia=valor)
        else:
            estado["general"][nombre] = ce.campo(valor, ce.DICHO, evidencia)
        llenos.add(nombre)
    return llenos


def _firma(estado: dict) -> str:
    """Lo que se sabe del proyecto: si cambia, hay información nueva."""
    import json
    servicios = [[s["clave"], (s.get("medida") or {}).get("valor"), (s.get("cantidad") or {}).get("valor")]
                 for s in estado["servicios"]]
    general = {n: (estado["general"].get(n) or {}).get("valor") for n in ("ubicacion", "plazo", "espacio")}
    return json.dumps([servicios, general], sort_keys=True, default=str)


def _aplicar(sesion, capa: dict, estado: dict, revision, opciones: Optional[list], paso_texto: str,
            texto: str = "") -> dict:
    from . import meta_intencion
    plan = dict(revision.plan)
    # La persona solo si el cliente la pidió o se quejó (N14, punto 7): nunca
    # pegada a una respuesta normal.
    pidio = bool(texto) and (meta_intencion.pide_persona(texto) or meta_intencion.queja(texto) is not None)
    if not (plan["accion"] == "ofrecer_persona" and pidio):
        plan["respuesta"] = _FRASE_PERSONA.sub("", plan["respuesta"]).strip() or plan["respuesta"]
    plan["respuesta"] = con_nombre(sesion, estado, plan["respuesta"])
    llenos = _aplicar_actualizaciones(sesion, estado, revision.actualizaciones, texto)
    if (llenos & {"servicio"}) and estado["modo"] in (modos.CONTACTO, modos.ENVIADA, modos.CERRADA):
        modos.aplicar(estado, modos.TEMA_NUEVO)
    ce.espejo_detalles(capa, estado)
    ce.espejo_idea(sesion, estado)
    partes = [plan["respuesta"]]
    botones = None
    # El barrio, la ciudad o una referencia dichos antes de tiempo: se avisa
    # UNA vez que el punto exacto se marca en el mapa más adelante.
    if ("ubicacion" in llenos or "referencia" in llenos or cd.retenidos().get("referencia")) \
            and not estado.get("aviso_mapa") and not ce.sabido(estado["general"].get("consentimiento")):
        partes.append(cfg.AVISO_MAPA)
        estado["aviso_mapa"] = True
    # La pregunta pendiente del modelo: se llenó, o se retoma UNA vez, o se suelta.
    pendiente = estado.get("pendiente") if estado["modo"] == modos.RECOGIENDO else None
    retomar = ""
    if pendiente:
        if pendiente.get("campo") in llenos:
            modos.aplicar(estado, modos.DATO_RECIBIDO)
            estado["pendiente"] = None
        elif int(pendiente.get("retomas") or 0) == 0:
            modos.aplicar(estado, modos.DESVIO)
            pendiente["retomas"] = 1
            retomar = pendiente.get("texto") or ""
        else:
            modos.aplicar(estado, modos.DESVIO_REPETIDO)
    accion, campo = plan["accion"], plan.get("campo")
    if accion == "preguntar_dato" and campo:
        pregunta = "" if vd.pregunta_final(plan["respuesta"]) else _pregunta_de(estado, campo)
        if pregunta:
            partes.append(pregunta)
        modos.aplicar(estado, modos.PIDE_DATO)
        estado["pendiente"] = {"campo": campo, "texto": pregunta or plan["respuesta"], "retomas": 0}
        retomar = ""
        if pregunta == PREGUNTA_MEDIDA_MESON:
            botones = [dict(BOTON_NO_SE)]  # N24
    elif accion == "ofrecer_persona":
        if pidio and not capa.get("pidio_persona"):
            _persona_ok.set(True)
            botones = [meta_intencion.boton_persona()]
    elif accion == "proponer_cotizacion":
        oferta = estado.get("oferta") or {}
        if oferta.get("estado") == "rechazada" and oferta.get("firma") == _firma(estado):
            # «Todavía no» y nada nuevo del proyecto: no se insiste.
            _registrar_rechazos(estado, ["oferta_sin_novedad"], "actualizacion", accion)
        else:
            partes[0] = vd.quitar_pregunta_final(plan["respuesta"]) or plan["respuesta"]
            # N23: nunca la misma pregunta dos veces seguidas; N30: salvo que
            # haya algo nuevo del proyecto (la firma cambió).
            if not (vd.misma_pregunta(vd.norm(cfg.PREGUNTA_SEGUIR), vd.pregunta_final(capa.get("ultima") or ""))
                    and oferta.get("firma") == _firma(estado)):
                partes.append(cfg.PREGUNTA_SEGUIR)
            botones = [dict(b) for b in cfg.BOTONES_SEGUIR]
            estado["oferta"] = {"estado": "pendiente", "firma": _firma(estado), "turno": estado.get("turnos", 0)}
            estado["pendiente"] = None
        retomar = ""
    elif accion == "cerrar":
        modos.aplicar(estado, modos.DESPEDIDA)
        retomar = ""
    if retomar and not vd.misma_pregunta(vd.pregunta_final(retomar) or vd.norm(retomar),
                                         vd.pregunta_final(capa.get("ultima") or "")):
        partes.append(retomar)
    respuesta = " ".join(p.strip() for p in partes if p and p.strip())
    respuesta, botones = _paso_siguiente(sesion, capa, estado, respuesta, botones, accion, campo)
    ce.guardar(capa, estado)
    sesion.capa = capa
    return {"respuesta": respuesta, "options": botones, "selector": None}


def _paso_siguiente(sesion, capa: dict, estado: dict, respuesta: str, botones, accion: str,
                    campo: Optional[str] = None) -> tuple:
    """N30: el paso siguiente lo ponen las reglas, no el modelo.
    - Parte 3: el área «por medir en la visita» no se vuelve a preguntar, y
      tampoco una tercera vez (queda por medir en la visita).
    - Parte 2: con los mínimos, la respuesta termina en «¿Seguimos con la
      cotización?» (una sola vez; no si la anterior ya la hizo o si el
      cliente dijo «todavía no» sin nada nuevo)."""
    from . import contacto_persona
    if accion in ("ofrecer_persona", "cerrar") or estado["modo"] in (modos.CONTACTO, modos.ENVIADA, modos.CERRADA) \
            or contacto_persona.activo(capa):
        return respuesta, botones
    if accion == "preguntar_dato" and campo == "cantidad" and not ce.sabe(estado, "cantidad"):
        return respuesta, botones  # «¿Cuántas puertas?»: un dato del trabajo que falta
    if vd.PIDE_CAMPO["medida"].search(vd.pregunta_final(respuesta) or ""):
        veces = int(estado.get("medida_preguntada") or 0) + 1
        estado["medida_preguntada"] = veces
        sin_medida = [s for s in estado["servicios"]
                      if not (ce.sabido(s.get("medida")) or ce.sabido(s.get("cantidad")))]
        if not sin_medida or veces >= 3:
            _marcar_medidas_pendientes(sesion, estado)
            respuesta = vd.quitar_pregunta_final(respuesta).strip()
            estado["pendiente"] = None
            botones = None
            traza_turno.marcar_decision(1, "medida_no_se_repite", "por_medir_en_visita", campos=["medida"])
    if vd.faltan_minimos(estado) or respuesta.rstrip().endswith(cfg.PREGUNTA_SEGUIR):
        return respuesta, botones
    oferta = estado.get("oferta") or {}
    misma_oferta = oferta.get("firma") == _firma(estado)
    if (oferta.get("estado") == "rechazada" and misma_oferta) or oferta.get("estado") == "aceptada" \
            or (misma_oferta and vd.misma_pregunta(vd.norm(cfg.PREGUNTA_SEGUIR),
                                                   vd.pregunta_final(capa.get("ultima") or ""))):
        return respuesta, botones
    respuesta = (vd.quitar_pregunta_final(respuesta).strip() + " " + cfg.PREGUNTA_SEGUIR).strip()
    estado["oferta"] = {"estado": "pendiente", "firma": _firma(estado), "turno": estado.get("turnos", 0)}
    estado["pendiente"] = None
    traza_turno.marcar_decision(1, "seguir_agregado", "proponer_cotizacion")
    return respuesta, [dict(b) for b in cfg.BOTONES_SEGUIR]


# ---------------------------------------------------------------------------
# Decisión del turno en modo conductor (reglas del conductor + modelo)
# ---------------------------------------------------------------------------
_TODAVIA_NO = re.compile(r"^(?:no,?\s+)?(?:todavia|aun|aún)\s+no\b|^(?:mas tarde|despues|luego|ahora no|"
                         r"otro dia|mejor despues|no por ahora|por ahora no)\b|"
                         r"^(?:yo )?no (?:quiero|me interesa)(?: eso| seguir)?$")
_PIDE_COTIZAR = re.compile(r"\b(?:cotiz\w*|agend\w*|ir a la cotizacion|programar la visita|"
                           r"(?:quiero|pedir|sacar) (?:la )?(?:visita|cita))\b")


# N30 (Parte 2): «sí, sigamos», «dale», «continuemos», «quiero cotizar».
_AVANCE = (r"(?:sigamos|continuemos|continua|continuar|sigue|siga|seguimos|seguir|avancemos|avanza|avanzar|"
           r"adelante|dale|hagamosle|hagamoslo|vamos|vamos a cotizar|vamos con eso|de una|"
           r"(?:quiero|quisiera|me gustaria|deseo) (?:cotizar|seguir|continuar|la cotizacion|avanzar)|"
           r"(?:sigamos|continuemos|seguir|continuar) con (?:la cotizacion|eso))")
_AVANZA = re.compile(r"^(?:(?:si|sii+|ok|okey|okay|listo|bueno|claro|perfecto|vale|de acuerdo)[,.!\s]+)*"
                     + _AVANCE + r"(?:[,.!\s]+(?:" + _AVANCE + r"|pues|entonces|por favor|porfa|ya|"
                     r"con la cotizacion))*[.!\s]*$")


def es_avance(norm: str) -> bool:
    return bool(_AVANZA.match((norm or "").strip(" ¡!.,")))


def _marcar_medidas_pendientes(sesion, estado: dict) -> None:
    """N30: los trabajos sin medida quedan «por medir en la visita»."""
    for servicio_ in estado["servicios"]:
        if not (ce.sabido(servicio_.get("medida")) or ce.sabido(servicio_.get("cantidad"))):
            servicio_["medida"] = ce.campo({"valor": None, "unidad": None, "pendiente_visita": True}, ce.DICHO,
                                           "por medir en la visita")
            ce.marcar_pendiente_en_flujo(sesion, servicio_)


def _avanzar(sesion, capa: dict, estado: dict) -> dict:
    """N30 (Parte 2): el cliente quiere seguir y hay al menos un trabajo: el
    paso de consentimiento, aunque el modelo haya preguntado otra cosa.
    N31 (Parte 1): si quedó una medida sin asignar, antes se pregunta una vez."""
    repregunta = _repreguntar_medida(sesion, capa, estado)
    if repregunta is not None:
        return repregunta
    _marcar_medidas_pendientes(sesion, estado)
    traza_turno.marcar_decision(1, "avanzar", "iniciar_fase_datos")
    return iniciar_fase_datos(sesion, capa, estado)


_PREGUNTA_ABIERTA = re.compile(r"¿[^?]*\?")
_PREGUNTA_SIN_SIGNO = re.compile(r"(?:^|(?<=[.!:;]))[^.!?:;¿]*\?")


def sin_preguntas(texto: str) -> str:
    """N31 (Parte 3): el texto sin sus preguntas («Claro, ¿me das tu correo?»
    → «Claro.»); las oraciones informativas quedan."""
    salida = _PREGUNTA_ABIERTA.sub(" ", texto or "")
    salida = _PREGUNTA_SIN_SIGNO.sub(" ", salida)
    salida = re.sub(r"\s+", " ", salida).strip()
    salida = re.sub(r"\s+([.,;:!])", r"\1", salida)
    salida = re.sub(r"[,;:]+(\s*)$", ".", salida).strip()
    salida = re.sub(r"([.!])[.,;:]+", r"\1", salida)
    return salida if re.search(r"\w", salida) else ""


def _propio(regla: str, respuesta: dict) -> dict:
    return {"regla": regla, "respuesta": respuesta}


def _flujo(regla: str, mensaje: Optional[str] = None, directo: bool = False) -> dict:
    return {"regla": regla, "mensaje": mensaje, "directo": directo}


def _sin_volver(opciones: Optional[list]) -> Optional[list]:
    from .rules import servicios_catalogo as catalogo
    if not opciones:
        return opciones
    return [o for o in opciones if o.get("value") != catalogo.SENTINEL_VOLVER] or None


def _selector(sesion) -> Optional[dict]:
    from . import router
    try:
        return router._manager.selector_estado_actual(sesion)
    except Exception:
        logger.exception("conductor selector_fallo")
        return None


def _guardar(sesion, capa: dict, estado: dict) -> None:
    ce.guardar(capa, estado)
    sesion.capa = capa


# N29 (Parte 3): respuestas que atienden una acción lateral en el contacto con
# una persona; después va la pregunta pendiente de ese flujo.
REGLAS_LATERALES = (None, "servicio_agregado", "estimado_total", "estimado_referencial", "estimado_resumen",
                    "precio_guiado")


def decidir(session, sesion, capa: dict, texto: str, opciones: Optional[list], paso_texto: str, *,
            es_boton: bool, limpio: bool) -> dict:
    """Qué pasa en este turno (ver la guía del archivo). N29: si el contacto
    con una persona esperaba la autorización, el nombre o el celular y el
    turno atendió una acción lateral, se vuelve a hacer esa pregunta (nunca
    «¿Seguimos con la cotización?»)."""
    from . import contacto_persona
    paso_contacto = contacto_persona.paso_de_datos(capa)
    decision = _decidir_turno(session, sesion, capa, texto, opciones, paso_texto, es_boton=es_boton, limpio=limpio)
    if (paso_contacto and "respuesta" in decision and decision.get("regla") in REGLAS_LATERALES
            and contacto_persona.paso_de_datos(capa) == paso_contacto):
        decision = {**decision, "respuesta": retomar_contacto(capa, decision["respuesta"])}
        traza_turno.marcar_decision(1, "retoma_contacto", paso_contacto, campos=[])
    return decision


def retomar_contacto(capa: dict, respuesta: dict) -> dict:
    """N29: la respuesta sin «¿Seguimos con la cotización?» y con la pregunta
    pendiente del contacto con una persona (y sus botones)."""
    from . import contacto_persona
    pendiente = contacto_persona.pregunta_pendiente(capa)
    if pendiente is None:
        return respuesta
    pregunta, botones = pendiente
    texto = re.sub(r"\s{2,}", " ", (respuesta.get("respuesta") or "").replace(cfg.PREGUNTA_SEGUIR, "")).strip()
    return {**respuesta, "respuesta": f"{texto} {pregunta}".strip(), "options": botones, "selector": None}


def _decidir_turno(session, sesion, capa: dict, texto: str, opciones: Optional[list], paso_texto: str, *,
                   es_boton: bool, limpio: bool) -> dict:
    """El turno sin la retoma del contacto con una persona (ver decidir)."""
    from . import contacto_persona, preguntas_turno
    from .rules import conversation_manager as cmg
    from .rules import regex_validators as rv
    crudo = (texto or "").strip()
    norm = rv.normalizar(crudo)
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    paso = cd.paso_fase(sesion)
    finalizada = bool(getattr(sesion, "finalizada", False))
    # «Hablar con una persona» desde la pregunta de precio (conductor_persona).
    if cp.activo(estado):
        respuesta = cp.atender(sesion, capa, estado, crudo)
        if respuesta is not None:
            _guardar(sesion, capa, estado)
            return _propio("persona_precio", respuesta)
        estado[cp.CLAVE] = {"paso": "suelto"}
    if crudo == cfg.SENT_PERSONA_PRECIO:
        _persona_ok.set(True)
        respuesta = cp.iniciar(sesion, capa, estado)
        _guardar(sesion, capa, estado)
        return _propio("persona_precio", respuesta)
    if crudo == cfg.SENT_SEGUIR_COTIZACION:
        return _propio("seguir_cotizacion", _seguir_cotizacion(sesion, capa, estado))
    if crudo.startswith(SENT_MEDIDA_DE) or estado.get("medida_ambigua"):
        respuesta = _resolver_medida_ambigua(sesion, capa, estado, crudo)  # N24
        if respuesta is not None:
            return _propio("medida_ambigua", respuesta)
    if crudo == cfg.SENT_SEGUIR_SI:
        return _propio("seguir_si", _avanzar(sesion, capa, estado))  # N30: sin medida, por medir en la visita
    if crudo == cfg.SENT_SEGUIR_NO:
        return _propio("seguir_no", _todavia_no(sesion, capa, estado))
    if crudo in (preguntas_turno.SENT_COTIZAR_TEMA, cmg.SENTINEL_IR_COTIZACION) and paso is None \
            and ce.sabe(estado, "servicio") and not finalizada:
        return _propio("cotizar", iniciar_fase_datos(sesion, capa, estado))
    if paso is not None:
        return _decidir_fase(session, sesion, capa, estado, paso, crudo, opciones, paso_texto, es_boton, limpio)
    if finalizada:
        tras_cierre = _tras_envio_por_reglas(sesion, capa, estado, crudo, norm, es_boton)  # N30 (Partes 4e y 6)
        if tras_cierre is not None:
            return tras_cierre
        # N23: después del envío deciden las reglas (cambio de medida, datos
        # que ajusta el equipo, comentario; cerrada: el texto fijo).
        from . import post_envio
        tras_envio = post_envio.atender(session, sesion, estado, crudo, es_boton=es_boton,
                                        despedirse=lambda: _despedida(sesion, capa, estado))
        if tras_envio is not None:
            _guardar(sesion, capa, estado)
            return _propio("post_envio", tras_envio)
    # El cierre tras la persona: una sola pregunta y, si no hay más, la despedida.
    cierre = _cierre(sesion, capa, estado, crudo, norm)
    if cierre is not None:
        return cierre
    turnos = int(estado.get("turnos") or 0)
    # N30 (Parte 1): quitar un servicio (con confirmación) y los servicios del
    # mensaje por reglas, antes de cualquier otra cosa.
    quitado = _quitar_confirmado(sesion, capa, estado, crudo)
    if quitado is not None:
        return _propio("quitar_servicio", quitado)
    deteccion = None
    if not es_boton and not finalizada and not getattr(sesion, "en_arbol", False) \
            and not getattr(sesion, "en_contacto", False):
        deteccion = _servicios_por_reglas(sesion, capa, estado, crudo, norm)
        if deteccion.get("respuesta") is not None:
            return _propio(deteccion["regla"], deteccion["respuesta"])
    if not finalizada and not crudo.startswith("__") and (
            deteccion is not None or (estado.get("pendiente") or {}).get("correccion")):
        corregida = _corregir_medida(sesion, capa, estado, crudo, norm, deteccion)  # N30 (Parte 5)
        if corregida is not None:
            return _propio("medida_corregida", corregida)
    # N18 (Parte 2.1): «no sé», «ni idea», «no tengo las medidas» a la medida,
    # con un trabajo en la ficha: pendiente de visita y la oferta de seguir.
    if (crudo == cmg.SENTINEL_AREA_NO_SE or not es_boton) and _no_sabe_area_del_arbol(sesion, crudo):
        # N19: con rango referencial, el servicio se cierra con el área
        # pendiente y se ofrece seguir; si no, el «No sé las medidas» del árbol.
        respuesta = _estimado_en_el_arbol(sesion, capa)
        if respuesta is not None:
            return _propio("estimado_referencial", respuesta)
        if not es_boton:
            return _flujo("no_sabe_medida", cmg.SENTINEL_AREA_NO_SE, directo=True)
    # N24: el botón «No sé» de la pregunta del mesón vale como «no sé» escrito.
    if (not es_boton or crudo == BOTON_NO_SE["value"]) and _no_sabe_medida(sesion, capa, estado, crudo):
        return _propio("no_sabe_medida", _medida_pendiente(sesion, capa, estado, crudo))
    # «ok», «sí», «dale» justo después de la respuesta guiada de precio: seguir.
    if int(estado.get("precio_guiado", -9)) == turnos - 1 and not es_boton and (
            preguntas_turno.si_o_no(crudo) == "si" or set(norm.split()) <= _AGRADECE and norm):
        return _propio("seguir_cotizacion", _seguir_cotizacion(sesion, capa, estado))
    if not es_boton and not finalizada and estado.get("medida_por_regla") != turnos:
        ambigua = _medida_ambigua(sesion, capa, estado, crudo)  # N24
        if ambigua is not None:
            return _propio("medida_ambigua", ambigua)
    if not es_boton and not finalizada:
        agregado = _agregar_servicio(sesion, capa, estado, crudo, deteccion)  # N23 (3.1)
        if agregado is not None and not agregado.get("silencioso"):
            return _propio("servicio_agregado", agregado)
    if not es_boton and not finalizada and es_avance(norm) and ce.sabe(estado, "servicio") \
            and not contacto_persona_activo(capa) and not getattr(sesion, "en_arbol", False):
        return _propio("avanzar", _avanzar(sesion, capa, estado))  # N30 (Parte 2)
    regla = regla_del_turno(sesion, capa, crudo, es_boton=es_boton, limpio=limpio)
    if (regla == "contacto_persona" and contacto_persona.paso_de_datos(capa) and not es_boton
            and pide_precio(norm) and not _precio_de_otra_cosa(norm)):
        # N29 (Parte 3): preguntó un precio en la autorización, el nombre o el
        # celular del contacto: se responde el precio y el flujo sigue abierto
        # (decidir vuelve a hacer su pregunta).
        regla = None
    agradece = bool(norm) and set(re.sub(r"[^\w\s]", " ", norm).split()) <= _AGRADECE and len(norm.split()) <= 5
    if (regla == "despedida" or (_SOLO_PREGUNTO.search(norm) and not cd.es_pregunta(crudo))
            or (agradece and (finalizada or "gracias" in norm) and estado["modo"] != modos.CERRADA)) \
            and not contacto_persona_activo(capa):
        return _propio("despedida", _despedida(sesion, capa, estado))
    if regla is not None:
        return _flujo(regla)
    # «¿Para cuándo quedó la visita?»: desde el estado de la solicitud.
    if finalizada and _PREGUNTA_VISITA.search(norm):
        _guardar(sesion, capa, estado)
        return _propio("visita", {"respuesta": _texto_visita(estado), "options": None, "selector": None})
    oferta = estado.get("oferta") or {}
    if oferta.get("estado") == "pendiente" and int(oferta.get("turno", -9)) == turnos - 1:
        if _TODAVIA_NO.search(norm) or preguntas_turno.si_o_no(crudo) == "no":
            return _propio("seguir_no", _todavia_no(sesion, capa, estado))
        if preguntas_turno.si_o_no(crudo) == "si":
            return _propio("seguir_si", _avanzar(sesion, capa, estado))
    if _PIDE_COTIZAR.search(norm) and not cd.es_pregunta(crudo) and ce.sabe(estado, "servicio") \
            and not finalizada:
        return _propio("cotizar", _avanzar(sesion, capa, estado))
    precio = pide_precio(norm) and not finalizada and not _precio_de_otra_cosa(norm)
    if precio and (_sabe_medida(sesion, capa) or _alguna_medida(estado)):
        respuesta = _total_por_precio(sesion, capa)  # N23 (4.3); N24: con la medida de cualquier trabajo
        if respuesta is not None:
            return _propio("estimado_total", respuesta)
    if precio and not _sabe_medida(sesion, capa):
        respuesta = _estimado_por_precio(sesion, capa)
        if respuesta is not None:
            return _propio("estimado_referencial", respuesta)
    if precio:
        respuesta = _resumen_del_estimado(sesion, capa)  # N23 (4.4)
        if respuesta is not None:
            return _propio("estimado_resumen", respuesta)
    if finalizada:
        # N23: tras el envío el modelo del conductor no se llama: sigue el
        # flujo de siempre tras la solicitud (dudas, costo total, materiales).
        _guardar(sesion, capa, estado)
        return _flujo("tras_solicitud")
    if precio and ce.sabe(estado, "servicio"):
        # N30 (Parte 4b): con un trabajo en la ficha el precio no depende del
        # modelo: sin rango del catálogo, la respuesta guiada (sin cifras).
        return _propio("precio_guiado", _precio_guiado(sesion, capa))
    respuesta = atender(session, sesion, capa, crudo, opciones, paso_texto)
    if precio and not _sabe_medida(sesion, capa):
        # Preguntó el precio sin medidas: respuesta guiada (sin cifras) y dos botones.
        return _propio("precio_guiado", _precio_guiado(sesion, capa))
    if respuesta is not None:
        return _propio(None, respuesta)
    dirigido = _respaldo_dirigido(sesion, capa, crudo)  # N23 (2.6)
    if dirigido is not None:
        return _propio("respaldo_dirigido", dirigido)
    if respaldo_por_reglas(capa):
        return _respaldo_por_reglas(capa)
    return _propio("red_de_seguridad", red_de_seguridad(sesion, capa, crudo))


def contacto_persona_activo(capa: dict) -> bool:
    from . import contacto_persona
    return contacto_persona.activo(capa)


def _sabe_medida(sesion, capa: dict) -> bool:
    """¿Hay medida (no «pendiente de visita») o cantidad del trabajo actual?"""
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    actual = ce.servicio_actual(estado) or {}
    medida = actual.get("medida")
    return (ce.sabido(medida) and not medida["valor"].get("pendiente_visita")) or ce.sabido(actual.get("cantidad"))


_HABLA_DE_MEDIDA = re.compile(r"\b(?:medid\w*|mide|miden|metros?|m2|tamano|area|grande)\b")


def _estimado(estado: dict) -> Optional[dict]:
    """N19: el rango referencial por m² del servicio actual, o None (apagado,
    ya mostrado, sin servicio del catálogo, unidad distinta de m², sin precios
    o incoherente). Lo marca como mostrado y lo deja en la auditoría."""
    from . import estimado_referencial as er
    actual = ce.servicio_actual(estado)
    if not er.activo() or estado.get("estimado") or not actual or not ce.sabido(actual.get("tipo")):
        return None
    # N23 (4.2): todos los servicios de la ficha; dice cuáles cubre y cuáles no.
    calculo = er.para_ficha([s for s in estado["servicios"] if ce.sabido(s.get("tipo"))])
    if calculo is None:
        return None
    estado["estimado"] = {"claves": calculo["claves"], "turno": estado.get("turnos", 0),
                          "resumen": calculo.get("resumen") or ""}
    datos = {k: calculo[k] for k in ("claves", "min", "max", "mo_min", "mo_max", "ejemplo_min", "ejemplo_max",
                                     "variantes")}
    datos["tipo_rango"] = calculo["tipo"]  # N22: con_materiales o solo_mano_obra
    datos["sin_referencia"] = list(calculo.get("sin_referencia") or [])  # N23 (4.2)
    traza_turno.registrar_evento("estimado_referencial", servicio=str(actual["tipo"]["valor"])[:60], **datos)
    logger.info("conductor estimado_referencial claves=%s min=%s max=%s", ",".join(calculo["claves"]),
                calculo["min"], calculo["max"])
    return calculo


def _estimado_en_el_arbol(sesion, capa: dict) -> Optional[dict]:
    """«No sé» en el paso del área del árbol, con rango: el servicio queda en
    la solicitud con el área pendiente (sin el paso de materiales: el rango
    ya dice las dos modalidades) y se ofrece seguir con la cotización."""
    from . import estimado_referencial as er
    resultado = getattr(sesion, "arbol_resultado", None) or {}
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    if not er.activo() or estado.get("estimado") or not resultado.get("servicio_id"):
        return None
    clave = f"{resultado.get('categoria')}:{resultado.get('servicio_id')}"
    actual = next((s for s in estado["servicios"] if s.get("flujo_id") == resultado.get("servicio_id")), None)
    if actual is None or not er.apto(er._por_clave(clave), clave):
        return None
    resultado.pop("medida_parcial", None)
    resultado["area_pendiente"] = True
    sesion.servicios_acumulados.append(copy.deepcopy(resultado))
    sesion.arbol_resultado = None
    sesion.en_arbol = False
    sesion.arbol_paso = None
    actual["medida"] = ce.campo({"valor": None, "unidad": None, "pendiente_visita": True}, ce.DICHO, "flujo")
    estado["pendiente"] = None
    calculo = _estimado(estado)
    if calculo is None:
        return None
    estado["oferta"] = {"estado": "pendiente", "firma": _firma(estado), "turno": estado.get("turnos", 0)}
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "no_sabe_medida", "estimado_referencial", campos=["medida"])
    return {"respuesta": calculo["texto"], "options": [dict(b) for b in cfg.BOTONES_SEGUIR], "selector": None}


def _estimado_por_precio(sesion, capa: dict) -> Optional[dict]:
    """«¿Cuánto vale?» sin medidas, con un servicio del catálogo en la ficha:
    el rango y la oferta de seguir. «Sí, sigamos» pide la medida si falta."""
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    calculo = _estimado(estado)
    if calculo is None:
        return None
    estado["oferta"] = {"estado": "pendiente", "firma": _firma(estado), "turno": estado.get("turnos", 0)}
    estado["pendiente"] = None
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "precio", "estimado_referencial")
    return {"respuesta": calculo["texto"], "selector": None, "options": [dict(b) for b in cfg.BOTONES_SEGUIR]}


def _no_sabe_area_del_arbol(sesion, crudo: str) -> bool:
    from .rules import regex_validators as rv
    from .rules import conversation_manager as cmg
    return (bool(crudo) and getattr(sesion, "en_arbol", False) and getattr(sesion, "arbol_paso", "") == "area"
            and (crudo == cmg.SENTINEL_AREA_NO_SE or rv.es_no_se(crudo)))


def _no_sabe_medida(sesion, capa: dict, estado: dict, crudo: str) -> bool:
    """¿Respondió que no sabe la medida? Solo con un trabajo en la ficha, sin
    medida numérica, fuera del árbol (el árbol tiene su «No sé las medidas»)
    y cuando se habla de la medida (la pregunta pendiente o la última, o el
    mismo mensaje)."""
    from .rules import regex_validators as rv
    if not crudo or getattr(sesion, "en_arbol", False) or getattr(sesion, "en_contacto", False):
        return False
    if not rv.es_no_se(crudo) or not ce.sabe(estado, "servicio"):
        return False
    actual = ce.servicio_actual(estado) or {}
    if ce.sabido(actual.get("medida")) or ce.sabido(actual.get("cantidad")):
        return False
    # N30 (Parte 3): por el estado (el paso pendiente o el mínimo que falta),
    # no por el texto del modelo.
    pendiente = (estado.get("pendiente") or {}).get("campo")
    return (pendiente in ("medida", "cantidad") or vd.faltan_minimos(estado) == ["medida"]
            or bool(_HABLA_DE_MEDIDA.search(rv.normalizar(crudo))))


def _medida_pendiente(sesion, capa: dict, estado: dict, crudo: str) -> dict:
    """La medida queda «pendiente de visita» (cumple los mínimos) y, si no se
    rechazó ya sin novedad, se ofrece seguir con la cotización."""
    from . import meta_intencion
    actual = ce.servicio_actual(estado)
    actual["medida"] = ce.campo({"valor": None, "unidad": None, "pendiente_visita": True}, ce.DICHO, crudo)
    ce.marcar_pendiente_en_flujo(sesion, actual)
    if estado.get("pendiente") and estado["modo"] == modos.RECOGIENDO:
        modos.aplicar(estado, modos.DATO_RECIBIDO)
    estado["pendiente"] = None
    ce.espejo_idea(sesion, estado)
    from . import ayuda_turno
    partes, botones = [meta_intencion.NO_SE_MEDIDAS_TEXTO], None
    if ayuda_turno.reclama_respuesta(crudo):
        partes.insert(0, "Tienes razón, perdona.")  # «ya te dije que no sé»
    oferta = estado.get("oferta") or {}
    estimado = _estimado(estado) if not vd.faltan_minimos(estado) else None
    if estimado is not None:
        # N19: el rango referencial ya dice que el valor se confirma en la visita.
        partes[partes.index(meta_intencion.NO_SE_MEDIDAS_TEXTO)] = estimado["texto"]
        estado["oferta"] = {"estado": "pendiente", "firma": _firma(estado), "turno": estado.get("turnos", 0)}
        _guardar(sesion, capa, estado)
        traza_turno.marcar_decision(1, "no_sabe_medida", "estimado_referencial", campos=["medida"])
        return {"respuesta": " ".join(partes), "options": [dict(b) for b in cfg.BOTONES_SEGUIR], "selector": None}
    if not vd.faltan_minimos(estado) and not (oferta.get("estado") == "rechazada"
                                               and oferta.get("firma") == _firma(estado)):
        partes.append(cfg.PREGUNTA_SEGUIR)
        botones = [dict(b) for b in cfg.BOTONES_SEGUIR]
        estado["oferta"] = {"estado": "pendiente", "firma": _firma(estado), "turno": estado.get("turnos", 0)}
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "no_sabe_medida", "pendiente_visita", campos=["medida"])
    return {"respuesta": " ".join(partes), "options": botones, "selector": None}


def _precio_guiado(sesion, capa: dict) -> dict:
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    estado["precio_guiado"] = int(estado.get("turnos") or 0)
    estado["pendiente"] = None
    _persona_ok.set(True)
    _guardar(sesion, capa, estado)
    return {"respuesta": cfg.PRECIO_GUIADO, "options": [dict(b) for b in cfg.BOTONES_PRECIO], "selector": None}


def _seguir_cotizacion(sesion, capa: dict, estado: dict) -> dict:
    """«Seguir con la cotización»: con los mínimos, la toma de datos; si no, el
    primer dato que falta (una vez)."""
    estado["precio_guiado"] = -9
    faltan = vd.faltan_minimos(estado)
    if not faltan:
        return iniciar_fase_datos(sesion, capa, estado)
    campo = faltan[0]
    pregunta = _pregunta_de(estado, campo)
    modos.aplicar(estado, modos.PIDE_DATO)
    estado["pendiente"] = {"campo": campo, "texto": pregunta, "retomas": 0}
    if campo == "medida" and len(_servicios_m2(estado)) >= 2:
        # N24: con varios trabajos, la pregunta dice de cuál (y la respuesta
        # suelta se le asigna a ese).
        actual = ce.servicio_actual(estado)
        pregunta = PREGUNTA_MEDIDA_DE.format(trabajo=_nombre_trabajo(actual))
        estado["pendiente"] = {"campo": campo, "texto": pregunta, "retomas": 0, "servicio": actual["clave"]}
    _guardar(sesion, capa, estado)
    botones = [dict(BOTON_NO_SE)] if pregunta == PREGUNTA_MEDIDA_MESON else None  # N24
    return {"respuesta": pregunta, "options": botones, "selector": None}


def _cierre(sesion, capa: dict, estado: dict, crudo: str, norm: str) -> Optional[dict]:
    """Tras «El equipo se pondrá en contacto contigo»: un «gracias» u «ok» recibe
    UNA pregunta («¿Tienes alguna otra pregunta o ya finalizamos?»); un «no»
    a esa pregunta, la despedida."""
    from . import preguntas_turno
    cierre = estado.get("cierre")
    palabras = set(re.sub(r"[^\w\s]", " ", norm).split())
    if cierre == "pendiente" and palabras and palabras <= _AGRADECE:
        estado["cierre"] = "preguntado"
        _guardar(sesion, capa, estado)
        return _propio("cierre", {"respuesta": cfg.PREGUNTA_FINALIZAR, "options": None, "selector": None})
    if cierre == "preguntado":
        estado["cierre"] = None
        if _FINALIZA.search(norm) or (palabras and palabras <= _AGRADECE):
            return _propio("despedida", _despedida(sesion, capa, estado))
        if preguntas_turno.si_o_no(crudo) == "si" and not cd.es_pregunta(crudo):
            _guardar(sesion, capa, estado)
            return _propio("cierre", {"respuesta": cfg.SIGUE_PREGUNTANDO, "options": None, "selector": None})
    return None


def _primer_nombre(sesion) -> str:
    datos = getattr(sesion, "datos", None) or {}
    if not datos.get("autorizacion_datos_fecha"):
        return ""
    nombre = (datos.get("nombre") or "").strip()
    return nombre.split()[0].capitalize() if nombre else ""


def _despedida(sesion, capa: dict, estado: dict) -> dict:
    """La despedida según el estado (N14, punto 8): solo preguntó, datos sin
    enviar, solicitud enviada o persona solicitada."""
    from . import contacto_persona
    nombre = _primer_nombre(sesion)
    coma = f", {nombre}" if nombre else ""
    solicitud = estado.get("solicitud") or {}
    if getattr(sesion, "finalizada", False):
        fecha = (solicitud.get("visita_fecha") or {}).get("valor")
        texto = (cfg.DESPEDIDA_ENVIADA_FECHA.format(nombre=coma, fecha=fecha[:1].lower() + fecha[1:]) if fecha
                 else cfg.DESPEDIDA_ENVIADA_SIN_FECHA.format(nombre=coma))
    elif contacto_persona.registrado(capa):
        texto = cfg.DESPEDIDA_PERSONA.format(nombre=coma)
    elif (getattr(sesion, "datos", None) or {}).get("autorizacion_datos_fecha") or getattr(sesion, "en_contacto",
                                                                                           False):
        texto = cfg.DESPEDIDA_SIN_ENVIAR.format(nombre=coma)
    else:
        texto = cfg.DESPEDIDA_SOLO_PREGUNTO
    estado["cierre"] = None
    estado["pendiente"] = None
    _guardar(sesion, capa, estado)
    return {"respuesta": texto, "options": None, "selector": None}


def _texto_visita(estado: dict) -> str:
    solicitud = estado.get("solicitud") or {}
    fecha = (solicitud.get("visita_fecha") or {}).get("valor")
    if fecha:
        return cfg.VISITA_CON_FECHA.format(fecha=fecha[:1].lower() + fecha[1:])
    if ce.sabido(solicitud.get("visita_por_coordinar")):
        return cfg.VISITA_POR_COORDINAR
    return cfg.VISITA_SIN_SOLICITUD


def _puede_usar_nombre(estado: dict) -> bool:
    usos = list(estado.get("nombre_turnos") or [])
    return not usos or int(estado.get("turnos") or 0) - int(usos[-1]) >= cfg.USO_NOMBRE


def con_nombre(sesion, estado: dict, texto: str) -> str:
    """La marca {nombre} del modelo -> el nombre de pila (como máximo en una de
    cada USO_NOMBRE respuestas); si no toca o no se sabe, se quita."""
    if cfg.MARCA_NOMBRE not in (texto or ""):
        return texto
    nombre = _primer_nombre(sesion)
    if nombre and _puede_usar_nombre(estado):
        texto = texto.replace(cfg.MARCA_NOMBRE, nombre, 1)
        estado["nombre_turnos"] = (list(estado.get("nombre_turnos") or []) + [int(estado.get("turnos") or 0)])[-3:]
    texto = re.sub(r"\s*,?\s*\{nombre\}\s*(?=[,.!?¡¿]|$)", "", texto)
    texto = re.sub(r"\{nombre\}\s*,?\s*", "", texto)
    texto = re.sub(r"\s+([,.!?])", r"\1", texto)
    texto = re.sub(r"^([¡¿]?)\s*,\s*", r"\1", texto)
    return re.sub(r"\s{2,}", " ", texto).strip()


_TEXTO_MOTIVO = (
    # (motivo, texto, cuenta como fallo de comprensión)
    (vd.MATERIALES_UNA_MODALIDAD, cfg.RESPUESTA_MATERIALES, False),
    (vd.POLITICA_SIN_RESPALDO, cfg.POLITICA_SEGURA, False),
    (vd.DATO_NO_APROBADO, cfg.DATO_SIN_CONFIRMAR, False),
    (vd.PREGUNTA_REPETIDA, cfg.YA_ANOTADO, False),
    (vd.DATO_YA_SABIDO, cfg.YA_ANOTADO, False),
)


def texto_por_motivo(motivos: list, tema: Optional[str] = None) -> tuple:
    """(texto, es_fallo) para el turno que el modelo no pudo resolver. «No te
    entendí» solo cuando de verdad falló la comprensión (N14, punto 4)."""
    if tema == "materiales":
        return cfg.RESPUESTA_MATERIALES, False
    if tema and not pol.respaldo(tema):
        return pol.texto_seguro(tema), False
    for motivo, texto, fallo in _TEXTO_MOTIVO:
        if motivo in (motivos or []):
            return texto, fallo
    if any(str(m).startswith("modelo_") for m in motivos or []):
        return cfg.RED_MODELO_CAIDO, True
    return cfg.RED_SEGURIDAD, True


REGLA_RESPALDO = "respaldo_por_timeout"


def respaldo_por_reglas(capa: dict) -> bool:
    """N18 (Parte 4.1): ¿el modelo no respondió a tiempo, falló o devolvió algo
    inválido? Entonces el turno lo procesan las reglas (nunca se le pide al
    cliente que reescriba). Las respuestas fijas por motivo (materiales,
    política sin respaldo, dato sin confirmar, dato ya anotado) se conservan:
    son la respuesta correcta, no un fallo."""
    previo = ce.de_capa(capa)
    return texto_por_motivo(previo.get("motivos_fallo") or [], previo.get("tema_turno"))[1]


def _respaldo_por_reglas(capa: dict) -> dict:
    """El resto del turno sin modelo: el flujo de siempre (como «reglas»)
    guarda lo que reconozca y avanza. Queda registrado como respaldo."""
    motivos = ce.de_capa(capa).get("motivos_fallo") or []
    llm_cliente.fijar_sin_modelo(True)
    detalle = next((str(m)[len("modelo_"):] for m in motivos if str(m).startswith("modelo_")), "invalido")
    if traza_turno.motivo_del_turno():
        traza_turno.marcar_respaldo_primero(REGLA_RESPALDO)
    else:
        traza_turno.marcar_respaldo(f"{REGLA_RESPALDO}:{detalle}"[:40])
    logger.info("conductor %s motivos=%s", REGLA_RESPALDO, ",".join(map(str, motivos)))
    return _flujo(REGLA_RESPALDO)


def red_de_seguridad(sesion, capa: dict, texto: str, extra: Optional[dict] = None) -> dict:
    """El modelo falló tras el reintento: UN texto según el motivo (N14); si
    falló la comprensión dos veces seguidas, una persona. Ningún manejador
    interpreta el texto libre."""
    from . import meta_intencion
    from .rules import regex_validators as rv
    previo = ce.de_capa(capa)
    estado = ce.sincronizar(sesion, previo)
    texto_red, es_fallo = texto_por_motivo(previo.get("motivos_fallo") or [], previo.get("tema_turno"))
    botones = list((extra or {}).get("options") or []) or None
    if texto_red == cfg.YA_ANOTADO:
        return _tras_pregunta_repetida(sesion, capa, estado)  # N30
    if not es_fallo:
        _guardar(sesion, capa, estado)
        return {"respuesta": texto_red, "options": botones, "selector": (extra or {}).get("selector")}
    fallos = int(estado.get("fallos_seguidos") or 0) + 1
    estado["fallos_seguidos"] = fallos
    if fallos >= 2 and not capa.get("pidio_persona"):
        texto_red = cfg.RED_SEGURIDAD_PERSONA
        botones = (botones or []) + [meta_intencion.boton_persona()]
        _persona_ok.set(True)
    elif rv.es_saludo(texto) and len(rv.normalizar(texto).split()) <= 4:
        texto_red = cfg.RED_SEGURIDAD_SALUDO
    _guardar(sesion, capa, estado)
    return {"respuesta": texto_red, "options": botones, "selector": (extra or {}).get("selector")}


def _todavia_no(sesion, capa: dict, estado: dict) -> dict:
    estado["oferta"] = {"estado": "rechazada", "firma": _firma(estado), "turno": estado.get("turnos", 0)}
    estado["pendiente"] = None
    if estado["modo"] == modos.RECOGIENDO:
        modos.aplicar(estado, modos.DESVIO_REPETIDO)
    _guardar(sesion, capa, estado)
    return {"respuesta": cfg.TEXTO_TODAVIA_NO, "options": None, "selector": None}


def _servicios_a_la_solicitud(sesion, estado: dict) -> None:
    """Los trabajos de la ficha del conductor, como servicios de la solicitud
    (sin precio: se cotizan en la visita)."""
    acumulados = sesion.servicios_acumulados
    for s in estado["servicios"]:
        if s.get("flujo_id") or any(x.get("conductor_clave") == s["clave"] for x in acumulados):
            continue  # ya está en la solicitud (lo eligió el árbol) o ya se pasó
        nombre = ce.texto_servicio(s)
        cantidad = s.get("cantidad")
        medida_m2 = ce.sabido(s.get("medida")) and (s["medida"]["valor"] or {}).get("unidad") == "m2"
        if ce.sabido(cantidad) and not medida_m2:  # N30: con m², nunca «(N unidades)»
            nombre += f" ({cantidad['valor']} unidades)"
        if s.get("libre"):
            nombre += " (por definir en la visita)"  # N23 (3.2): no está en el catálogo
        medida = s.get("medida") or {}
        numero = 1 + sum(1 for x in acumulados if x.get("personalizado"))
        acumulados.append({
            "servicio_id": f"personalizado-{numero}", "documento_fuente": "", "nombre": nombre[:1].upper() + nombre[1:],
            "categoria": None, "roles": [], "unidad_cobro": None, "precio_solo_mano_obra": None,
            "precio_con_materiales": None, "incluido_sin_costo": False, "area_o_longitud": None,
            "precio_total_solo_mano_obra": None, "precio_total_con_materiales": None, "preferencia_precio": None,
            "personalizado": True, "descripcion_cliente": nombre, "conductor_clave": s["clave"],
            **({"area_pendiente": True} if ce.sabido(medida) and medida["valor"].get("pendiente_visita") else {}),
        })


def iniciar_fase_datos(sesion, capa: dict, estado: dict) -> dict:
    """«Sí» a la cotización (o pidió cotizar): la fase de datos por reglas,
    con el consentimiento primero (una sola vez)."""
    from . import router
    from .rules import conversation_manager as cmg
    cm = router._manager
    estado["oferta"] = {"estado": "aceptada", "firma": _firma(estado), "turno": estado.get("turnos", 0)}
    estado["pendiente"] = None
    estado["desvio"] = None
    if getattr(sesion, "en_contacto", False):
        _guardar(sesion, capa, estado)
        texto, opciones, selector = _paso_vigente(sesion)
        return {"respuesta": cfg.INICIO_DATOS + (texto or ""), "options": opciones, "selector": selector}
    _servicios_a_la_solicitud(sesion, estado)
    sesion.idea = None
    sesion.pregunta_pendiente = None
    if ce.sabido(estado["general"].get("consentimiento")):
        resultado = cm._cerrar_fase1_e_iniciar_contacto(sesion)
        _guardar(sesion, capa, estado)
        return {"respuesta": cfg.INICIO_DATOS + resultado["respuesta"], "options": resultado.get("options"),
                "selector": resultado.get("selector")}
    sesion.en_arbol = True
    sesion.arbol_paso = "autorizacion_datos"
    _guardar(sesion, capa, estado)
    opciones = [{"label": "Acepto", "value": cmg.SENTINEL_ACEPTO_DATOS},
                {"label": "No acepto", "value": cmg.SENTINEL_NO_ACEPTO_DATOS}]
    return {"respuesta": cfg.INICIO_DATOS + cm._texto_autorizacion_datos(), "options": opciones, "selector": None}


def _paso_vigente(sesion) -> tuple:
    """(texto corto del paso, opciones, selector) para retomarlo."""
    from . import capa_intencion
    paso = cd.paso_fase(sesion)
    texto, opciones, selector = capa_intencion.paso_actual(sesion)
    if paso == "consentimiento":
        texto = cfg.RETOMA_CONSENTIMIENTO
    elif paso == "resumen":
        texto = cfg.RETOMA_RESUMEN
    elif paso == "horario":
        texto = cfg.RETOMA_HORARIO
    return texto, _sin_volver(opciones), selector or _selector(sesion)


def _decidir_fase(session, sesion, capa: dict, estado: dict, paso: str, crudo: str, opciones, paso_texto: str,
                  es_boton: bool, limpio: bool) -> dict:
    """La fase de datos: las reglas resuelven la respuesta del paso; el resto
    es un desvío (paso cerrado: respuesta fija; abierto: el modelo + retomar)."""
    from . import meta_intencion
    from .rules import conversation_manager as cmg
    from .rules import regex_validators as rv
    if paso == "correo" and not crudo.startswith("__") and sesion.datos.get("celular_no_tiene") and not sesion.datos.get("celular"):
        celular = cd.extraer(crudo)[1].get("celular")
        if celular:
            # N30 (Parte 7): dijo que no tenía celular ni correo y ahora da el
            # celular: se guarda y se sigue (basta un medio de contacto).
            sesion.datos["celular"] = celular
            sesion.datos.pop("celular_no_tiene", None)
            sesion.datos.pop("email_no_tiene", None)
            return _propio("sin_correo", _sin_dato(sesion, capa, estado, paso, ["celular"]))
    regla = regla_del_turno(sesion, capa, crudo, es_boton=es_boton, limpio=False)
    if regla == "salida":
        # «No hablo más» en la toma de datos: se respeta, sin repetir el paso.
        _guardar(sesion, capa, estado)
        return _propio("salida", {"respuesta": cfg.SALIDA_EN_DATOS, "options": None, "selector": None})
    if regla == "despedida":
        return _propio("despedida", _despedida(sesion, capa, estado))
    if regla == "evento_mapa":
        # El pin del mapa lo resuelven las reglas: directo, sin entendimiento (N14, punto 13).
        return _flujo(regla, directo=True)
    if regla in ("evento", "contacto_persona", "persona"):
        return _flujo(regla)
    if not es_boton and es_solo_saludo(crudo):
        # N29 (Parte 2): «hola» con un paso pendiente: regla, sin modelo.
        texto, opciones_paso, selector = _paso_vigente(sesion)
        _guardar(sesion, capa, estado)
        traza_turno.marcar_decision(1, "saludo_en_datos", paso, campos=[])
        respuesta = cfg.SALUDO_EN_DATOS + minuscula_inicial(texto or "")
        return _propio("saludo_en_datos", {"respuesta": respuesta.strip(), "options": opciones_paso,
                                           "selector": selector})
    medida_tardia = None if es_boton else _medida_en_datos(sesion, capa, estado, crudo)  # N30
    if medida_tardia is not None:
        return _propio("medida_en_datos", medida_tardia)
    norm = rv.normalizar(crudo)
    if paso == "horario" and _SIN_HORARIO.search(norm):
        # «Ningún horario me sirve» escrito: la solicitud queda con la visita por coordinar.
        return _flujo("formato", cmg.SENTINEL_SIN_HORARIO, directo=True)
    valor = cd.valor_del_paso(sesion, paso, crudo)
    guardados = cd.fuera_de_orden(sesion, paso, crudo)
    if valor is not None:
        return _flujo("formato", valor, directo=True)
    if paso in ("telefono", "correo") and (cp.no_tiene(crudo) or (paso == "correo" and "celular" in guardados)):
        return _propio("sin_" + paso, _sin_dato(sesion, capa, estado, paso, guardados))
    if limpio or (paso in ("consentimiento", "municipio", "resumen", "correccion")
                  and rv.respuesta_corta(crudo)):
        return _flujo("formato", directo=True)
    if paso == "correccion":
        return _flujo("formato", directo=True)  # «Corregir un dato»: lo resuelve el flujo
    if guardados:
        texto, opciones_paso, selector = _paso_vigente(sesion)
        _guardar(sesion, capa, estado)
        return _propio("fuera_de_orden", {"respuesta": cd.nota_guardados(guardados) + (texto or ""),
                                          "options": opciones_paso, "selector": selector})
    if paso == "telefono":
        nombre = cd.nombre_corregido(crudo)
        if nombre:
            # N26: «me llamo X» mientras se pide el teléfono: se corrige el
            # nombre, se confirma en una frase y se vuelve a pedir el teléfono.
            sesion.datos = {**(sesion.datos or {}), "nombre": nombre}
            texto, opciones_paso, selector = _paso_vigente(sesion)
            _guardar(sesion, capa, estado)
            traza_turno.marcar_decision(1, "corrige_nombre", "telefono", campos=["nombre"])
            respuesta = " ".join(p for p in (cd.NOMBRE_CORREGIDO.format(nombre=nombre), texto) if p)
            return _propio("corrige_nombre", {"respuesta": respuesta, "options": opciones_paso,
                                              "selector": selector})
    if es_fuera_de_alcance(crudo):
        # N26: «¿cuánto cuesta un computador?» en la toma de datos: el texto de
        # fuera de alcance (nunca el de precios) y se retoma la pregunta pendiente.
        texto, opciones_paso, selector = _paso_vigente(sesion)
        _guardar(sesion, capa, estado)
        respuesta = " ".join(p for p in (cfg.FUERA_DE_ALCANCE_CORTO, texto) if p)
        return _propio("fuera_de_alcance", {"respuesta": respuesta, "options": opciones_paso,
                                            "selector": selector})
    # Desvío: una pregunta, una queja u otra cosa en este paso.
    from . import capa_intencion
    clave = capa_intencion.clave_paso(sesion)
    previo = estado.get("desvio") or {}
    n = int(previo.get("n") or 0) + 1 if previo.get("paso") == clave else 1
    queja = meta_intencion.queja(crudo) is not None
    quejas = int(previo.get("quejas") or 0) + 1 if queja and previo.get("paso") == clave else int(queja)
    estado["desvio"] = {"paso": clave, "n": n, "quejas": quejas}
    pregunta = cd.es_pregunta(crudo)
    texto_paso, opciones_paso, selector = _paso_vigente(sesion)
    # La persona, solo como último recurso: la segunda queja seguida en el
    # paso (nunca en el teléfono ni el correo; N14, puntos 6 y 7).
    ofrecer = quejas >= 2 and paso not in ("telefono", "correo") and not capa.get("pidio_persona")
    persona = [meta_intencion.boton_persona()] if ofrecer else []
    if cd.es_cerrado(paso):
        if pregunta and not queja:
            estado["dudas"] = (list(estado.get("dudas") or []) + [cd.enmascarar(crudo)[:200]])[-3:]
        inicio = cfg.QUEJA_PASO if queja else (cfg.DUDA_DESPUES if pregunta else "")
        if ofrecer:
            _persona_ok.set(True)
            respuesta = " ".join(p for p in (inicio, cfg.OFRECE_PERSONA) if p)
        elif n >= 3 and paso == "consentimiento" and n % 2 == 1:
            # N31 (Parte 4): sin «Sigo aquí contigo…» ni el párrafo completo;
            # alterna con el corto para no repetir el mismo texto seguido.
            respuesta = " ".join(p for p in (inicio, cfg.CONSENTIMIENTO_INSISTE) if p)
        elif n >= 2:
            clave_corto = "municipio" if paso == "municipio" else paso
            respuesta = " ".join(p for p in (inicio, cfg.POR_AHORA_CORTO.get(clave_corto, "")) if p)
        else:
            por_ahora = cfg.POR_AHORA_MUNICIPIO if paso == "municipio" else cfg.POR_AHORA.get(paso, texto_paso or "")
            respuesta = " ".join(p for p in (inicio, por_ahora) if p)
        _guardar(sesion, capa, estado)
        return _propio("paso_cerrado", {"respuesta": respuesta, "options": ((opciones_paso or []) + persona) or None,
                                        "selector": selector})
    # Paso abierto: responde el modelo y el paso se retoma UNA vez.
    estado["fase_datos"] = paso
    revision = _consultar(sesion, capa, estado, crudo)
    if revision is None:
        _guardar(sesion, capa, estado)
        if respaldo_por_reglas(capa):
            return _respaldo_por_reglas(capa)
        red = red_de_seguridad(sesion, capa, crudo, {"options": opciones_paso, "selector": selector})
        if not red.get("respuesta", "").endswith("?") and texto_paso and n == 1:
            red["respuesta"] = red["respuesta"] + " " + texto_paso
        return _propio("red_de_seguridad", red)
    estado["fallos_seguidos"] = 0
    _aplicar_actualizaciones(sesion, estado, revision.actualizaciones)
    respuesta = _FRASE_PERSONA.sub("", revision.plan["respuesta"]).strip() or revision.plan["respuesta"]
    respuesta = _FRASE_CANAL.sub("", respuesta).strip() or respuesta
    # N31 (Parte 3): las preguntas del modelo se quitan (la del paso la pone
    # la regla); queda la oración informativa.
    informativa = sin_preguntas(respuesta)
    quito = informativa != respuesta.strip()
    partes = [con_nombre(sesion, estado, informativa or cfg.TE_ENTIENDO)]
    botones = list(opciones_paso or [])
    if ofrecer:
        _persona_ok.set(True)
        partes.append(cfg.OFRECE_PERSONA)
        botones += persona
    elif (n == 1 or quito) and texto_paso:
        partes.append(texto_paso)
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(3, "conductor", "responder_en_paso", campos=[])
    return _propio(None, {"respuesta": " ".join(p.strip() for p in partes if p and p.strip()),
                          "options": botones or None, "selector": selector})


def _sin_dato(sesion, capa: dict, estado: dict, paso: str, guardados: list) -> dict:
    """«No tengo correo» (o celular): se guarda «sin correo» y se sigue; basta
    uno de los dos. Sin ninguno, se explica y se pide uno (N14, punto 6)."""
    from . import router
    cm = router._manager
    datos = sesion.datos
    campo = "email" if paso == "correo" else "celular"
    otro = "celular" if campo == "email" else "email"
    if "celular" in guardados and campo == "email":
        # Dio el celular cuando se le pidió «el celular o el correo».
        datos.pop("celular_no_tiene", None)
        prefijo = cd.nota_guardados(["celular"])
    elif not datos.get(otro) and datos.get(f"{otro}_no_tiene"):
        datos[f"{campo}_no_tiene"] = True
        _guardar(sesion, capa, estado)
        return {"respuesta": cfg.PERSONA_PIDE_UNO, "options": None, "selector": None}
    else:
        prefijo = cfg.SIN_CORREO if campo == "email" else cfg.SIN_TELEFONO
    datos.setdefault(campo, None)
    if not datos.get(campo):
        datos[f"{campo}_no_tiene"] = True
    sesion.reintentos_campo_actual = 0
    sesion.indice_contacto += 1
    resultado = cm._continuar_tras_campo(sesion, campo, prefijo)
    _guardar(sesion, capa, estado)
    return {"respuesta": resultado.get("respuesta") or "", "options": _sin_volver(resultado.get("options")),
            "selector": resultado.get("selector")}


# ---------------------------------------------------------------------------
# Después de cada turno (también los de reglas)
# ---------------------------------------------------------------------------
def despues(session, texto: str, regla: Optional[str], resultado: dict) -> dict:
    """Modo, pendiente del flujo e historial; en «cerrada» y en
    «contacto_con_persona» (terminado) quita una pregunta de datos que resurja."""
    from . import contacto_persona, router
    from .rules import idea_cliente
    sesion = router._cargar_sesion_fsm(session)
    capa = dict(sesion.capa or {})
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    modo_previo = estado["modo"]
    if _rechazos_turno.get():
        estado["rechazos"] = list(_rechazos_turno.get())[-MAX_RECHAZOS:]  # turno en la red de seguridad
        _rechazos_turno.set(None)
    estado["turnos"] = int(estado.get("turnos") or 0) + 1
    ce.espejo_idea(sesion, estado)  # el flujo pudo rehacer idea_aplicada (p. ej. al tocar «Cotizar»)
    reply = (resultado or {}).get("reply") or ""
    sin_duplicadas = vd.sin_preguntas_duplicadas(reply)
    if sin_duplicadas != reply:
        # N29 (Parte 1): la pregunta del paso una sola vez (la de la regla).
        reply = sin_duplicadas
        resultado = {**resultado, "reply": reply}
        traza_turno.marcar_decision(1, "pregunta_duplicada", "quitada", campos=[])
    if regla == "persona" or contacto_persona.activo(capa):
        modos.aplicar(estado, modos.PIDE_PERSONA)
    elif regla is None and modo_previo in (modos.CONTACTO, modos.ENVIADA, modos.CERRADA):
        # El modelo atendió texto libre nuevo (contó su necesidad): se explora.
        modos.aplicar(estado, modos.TEMA_NUEVO)
    if getattr(sesion, "finalizada", False) and estado["modo"] not in (modos.ENVIADA, modos.CERRADA):
        modos.aplicar(estado, modos.SOLICITUD_CREADA)
    if regla in ("despedida", "salida") or getattr(sesion, "conversacion_cerrada", False):
        modos.aplicar(estado, modos.DESPEDIDA)
    pregunta = vd.pregunta_final(reply)
    if getattr(sesion, "en_contacto", False) or getattr(sesion, "en_arbol", False):
        # En la fase de datos el paso lo retoman las reglas (conductor_datos):
        # ninguna pregunta del flujo queda como pendiente del modelo.
        estado["pendiente"] = None
    if estado.get("dudas") and getattr(sesion, "resumen_confirmado", False):
        # Las dudas de los pasos cerrados, tras confirmar el resumen.
        respuesta_dudas = _responder_dudas(sesion, capa, estado)
        reply = respuesta_dudas + "\n\n" + reply if reply else respuesta_dudas
        resultado = {**resultado, "reply": reply}
    if (modo_previo in (modos.CERRADA, modos.CONTACTO) and estado["modo"] == modo_previo
            and not contacto_persona.activo(capa) and regla in REGLAS_SIN_REABRIR):
        # «ok», «gracias», «sí» tras despedirse o tras el contacto con una
        # persona: se agradece; ningún paso anterior vuelve a aparecer.
        reply = CIERRES[1] if (capa.get("ultima") or "") == CIERRES[0] else CIERRES[0]
        resultado = {**resultado, "reply": reply, "options": None, "selector": None}
        sesion.pregunta_pendiente = None
    quitar = (estado["modo"] == modos.CERRADA
              or (estado["modo"] == modos.CONTACTO and not contacto_persona.activo(capa)))
    if quitar and pregunta and vd.campos_preguntados(pregunta) and regla != "evento":
        reply = _sin_ultima_pregunta(reply)
        resultado = {**resultado, "reply": reply, "options": None}
        sesion.pregunta_pendiente = None
    from . import invariantes
    molestia = bool(texto) and not texto.startswith("__") and invariantes.es_molestia(texto, capa.get("decision"))
    estado["molestias"] = int(estado.get("molestias") or 0) + 1 if molestia else 0
    if estado["molestias"] >= 2:
        _persona_ok.set(True)  # la segunda queja o molestia seguida (I4)
    resultado = _guarda_persona(estado, capa, regla, resultado)
    reply = (resultado or {}).get("reply") or ""
    if regla != "evento" and texto and not texto.startswith("__"):
        estado["historial"] = (list(estado.get("historial") or []) + [
            {"rol": "cliente", "texto": idea_cliente.quitar_datos_de_contacto(texto)[:200]}])
    if reply:
        from . import estimado_referencial as er
        # N19: el modelo nunca ve las cifras del rango referencial.
        visible = er.TEXTO_HISTORIAL if er.es_texto_estimado(reply) else reply
        estado["historial"] = (list(estado.get("historial") or []) + [{"rol": "asistente", "texto": visible[:300]}])
    estado["historial"] = estado["historial"][-MAX_HISTORIAL:]
    if pregunta:
        estado["preguntas"] = (list(estado.get("preguntas") or []) + [pregunta])[-5:]
    ce.guardar(capa, estado)
    sesion.capa = capa
    router._guardar_sesion_fsm(session, sesion)
    return resultado


def persona_reciente(capa: dict) -> bool:
    """¿Se ofreció una persona en los últimos turnos (antes de este)? Entonces
    no se vuelve a ofrecer (N14, punto 7)."""
    estado = ce.de_capa(capa)
    ultimo = estado.get("persona_turno")
    if ultimo is None:
        return False
    distancia = int(estado.get("turnos") or 0) - int(ultimo)
    return 0 < distancia < cfg.VENTANA_PERSONA


def es_oferta_persona(opcion: dict) -> bool:
    from . import capa_intencion
    return (opcion or {}).get("value") in (capa_intencion.SENTINEL_CAPA_PERSONA, cfg.SENT_PERSONA_PRECIO)


def _guarda_persona(estado: dict, capa: dict, regla: Optional[str], resultado: dict) -> dict:
    """La persona como último recurso (N14, punto 7): una oferta solo en los
    casos permitidos (_persona_ok: lo pidió, el camino del precio, la segunda
    queja o el segundo fallo seguidos), como máximo una cada VENTANA_PERSONA
    turnos y nunca en dos mensajes seguidos. Cualquier otra (botón o frase)
    se quita, venga de donde venga."""
    from . import contacto_persona
    reply = (resultado or {}).get("reply") or ""
    opciones = list((resultado or {}).get("options") or [])
    ofertas = [o for o in opciones if es_oferta_persona(o)]
    frase = cfg.OFRECE_PERSONA in reply or bool(_FRASE_PERSONA.search(reply))
    if not (ofertas or frase) or regla == "persona" or contacto_persona.activo(capa):
        return resultado
    turno = int(estado.get("turnos") or 0)
    ultimo = estado.get("persona_turno")
    reciente = ultimo is not None and turno - int(ultimo) < cfg.VENTANA_PERSONA
    if _persona_ok.get() and not reciente:
        estado["persona_turno"] = turno
        if _FRASE_PERSONA.search(reply):
            # La frase de otras capas («Si prefieres, una persona…») -> la del conductor.
            reply = _FRASE_PERSONA.sub("", reply).strip()
            if cfg.OFRECE_PERSONA not in reply:
                reply = f"{reply} {cfg.OFRECE_PERSONA}".strip()
            return {**resultado, "reply": reply}
        return resultado
    limpio = _FRASE_PERSONA.sub("", reply.replace(cfg.OFRECE_PERSONA, "")).strip() or reply
    restantes = [o for o in opciones if not es_oferta_persona(o)]
    logger.info("conductor persona_quitada reciente=%s permitida=%s", reciente, _persona_ok.get())
    return {**resultado, "reply": limpio, "options": restantes or None}


def _responder_dudas(sesion, capa: dict, estado: dict) -> str:
    """El modelo responde las dudas guardadas en los pasos cerrados (sin
    preguntar nada); si falla, una persona las responde al contactarlo."""
    dudas = list(estado.get("dudas") or [])
    estado["dudas"] = []
    estado["fase_datos"] = "dudas"
    revision = _consultar(sesion, capa, estado, " ".join(dudas))
    estado["fase_datos"] = None
    if revision is None:
        return cfg.DUDAS_SIN_MODELO
    texto = vd.quitar_pregunta_final(revision.plan["respuesta"]) or revision.plan["respuesta"]
    return "Sobre tu duda: " + texto


def _ultima_oracion_pregunta(texto: str) -> str:
    """La última oración con «?» (las oraciones se cortan en «. », «! » o un
    salto de línea; el punto de un correo no corta)."""
    lineas = [ln for ln in (texto or "").splitlines() if "?" in ln]
    if not lineas:
        return ""
    oraciones = re.split(r"(?<=[.!?])\s+", lineas[-1])
    preguntas = [o for o in oraciones if "?" in o]
    return preguntas[-1].strip() if preguntas else ""


def _sin_ultima_pregunta(texto: str) -> str:
    """El texto sin su última oración con pregunta (si queda algo)."""
    ultima = _ultima_oracion_pregunta(texto)
    if not ultima:
        return texto
    limpio = texto[: texto.rfind(ultima)].rstrip(" ¿")
    return limpio.strip() or texto


# ---------------------------------------------------------------------------
# N23: total con la medida, resumen del precio, servicio agregado y respaldo
# ---------------------------------------------------------------------------
_PRECIO_DE_ALGO = re.compile(r"\bcuanto (?:cuesta|cuestan|vale|valen|sale|salen|cobran por)\s+"
                             r"(?:un|una|unos|unas|el|la|los|las)\s+(\w+(?:\s+\w+)?)")
_NO_ES_OTRA_COSA = re.compile(r"^(?:mano de obra|materiales?|metro|m2|trabajo|obra|proyecto|total|todo)\b")


def minuscula_inicial(texto: str) -> str:
    """«Para que…» -> «para que…», «¿Cuál…?» -> «¿cuál…?» (tras dos puntos)."""
    texto = (texto or "").strip()
    i = 1 if texto.startswith("¿") else 0
    return texto[:i] + texto[i:i + 1].lower() + texto[i + 1:]


def es_solo_saludo(crudo: str) -> bool:
    """N29: «hola», «buenas tardes», «hola, ¿cómo estás?»: solo un saludo
    (empieza por un saludo y no trae nada más que charla)."""
    from . import idea_primero
    from .rules import regex_validators as rv
    return bool(crudo) and not crudo.startswith("__") and rv.es_saludo(crudo) and         idea_primero.es_saludo_o_charla(crudo)


def es_fuera_de_alcance(crudo: str) -> bool:
    """N26: ¿pregunta por algo ajeno a construcción y remodelación? El precio
    de algo que no es un trabajo («¿cuánto cuesta un computador?») o una
    pregunta que las reglas clasifican como fuera de tema."""
    from .rules import regex_validators as rv
    from .rules.conversation_manager import clasificar_intencion
    if not crudo or crudo.startswith("__"):
        return False
    norm = rv.normalizar(crudo)
    if pide_precio(norm):
        return _precio_de_otra_cosa(norm)
    if not cd.es_pregunta(crudo):
        return False
    intencion = clasificar_intencion(crudo)
    return intencion is not None and intencion.nombre == "off_topic"


def _precio_de_otra_cosa(norm: str) -> bool:
    """«¿Cuánto cuesta un computador?»: pregunta el precio de algo que no es
    un trabajo del catálogo (no se le responde con la referencia ni el total
    de la ficha; lo atiende el modelo, o el respaldo, como fuera de alcance)."""
    from . import lexico
    m = _PRECIO_DE_ALGO.search(norm)
    if not m or _NO_ES_OTRA_COSA.match(norm[m.start(1):]):
        return False
    return lexico.resolver(m.group(1)).tipo == "nada" and lexico.resolver(m.group(1).split()[0]).tipo == "nada"


def _ofrecer(estado: dict) -> list:
    """N30: «Sí, sigamos» siempre inicia los datos (sin medida: por medir en la visita)."""
    estado["oferta"] = {"estado": "pendiente", "firma": _firma(estado), "turno": estado.get("turnos", 0)}
    estado["pendiente"] = None
    return [dict(b) for b in cfg.BOTONES_SEGUIR]


def _total_por_precio(sesion, capa: dict) -> Optional[dict]:
    """4.3: pidió el precio y ya dio los m²: el total aproximado (lo calcula el
    código). Si ya se mostró este mismo total, su resumen en una frase."""
    from . import estimado_referencial as er
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    if not er.activo() or not er.total_activo():
        return None
    servicios = [s for s in estado["servicios"] if ce.sabido(s.get("tipo"))]
    calculo = er.total_para_ficha(servicios)
    if calculo is None:
        return None
    previo = estado.get("estimado_total") or {}
    texto = calculo["texto"]
    if previo.get("texto") == texto:
        texto = _resumen_una_vez(calculo["resumen"], capa)
    else:
        traza_turno.registrar_evento("estimado_total", claves=calculo["claves"], sin_referencia=calculo["sin_referencia"])
    estado["estimado_total"] = {"texto": calculo["texto"], "turno": estado.get("turnos", 0)}
    estado["estimado"] = estado.get("estimado") or {"claves": calculo["claves"], "turno": estado.get("turnos", 0),
                                                    "resumen": calculo["resumen"]}
    botones = _ofrecer(estado)
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "precio", "estimado_total")
    return {"respuesta": texto, "options": botones, "selector": None}


def _resumen_del_estimado(sesion, capa: dict) -> Optional[dict]:
    """4.4: vuelve a pedir el precio y la referencia ya se mostró: la referencia
    resumida en una frase y la pregunta de seguir, una sola vez."""
    from . import estimado_referencial as er
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    resumen = (estado.get("estimado") or {}).get("resumen")
    if not resumen:
        return None
    # Con los servicios de hoy (pudo agregarse otro después de la referencia).
    actual = er.para_ficha([s for s in estado["servicios"] if ce.sabido(s.get("tipo"))])
    if actual is not None:
        resumen = actual["resumen"]
        if actual.get("sin_referencia"):
            resumen += " " + er._cobertura(er.COBERTURA, actual["cubre"], actual["sin_referencia"])
    botones = _ofrecer(estado)
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "precio", "estimado_resumen")
    return {"respuesta": _resumen_una_vez(resumen, capa), "options": botones, "selector": None}


_COMO_TE_CONTE = "Como te conté, "
_LO_MISMO = "Es lo mismo que te dije: "


def _resumen_una_vez(resumen: str, capa: dict) -> str:
    """4.4: el resumen en una frase y la pregunta de seguir UNA vez (no si fue
    la última). Si la respuesta anterior ya era este resumen, cambia la
    entrada para no mandar dos veces el mismo texto."""
    from . import estimado_referencial as er
    ultima = capa.get("ultima") or ""
    nucleo = resumen[len(_COMO_TE_CONTE):] if resumen.startswith(_COMO_TE_CONTE) else resumen
    if vd.norm(nucleo)[:60] in vd.norm(ultima) and not ultima.startswith(_LO_MISMO):
        resumen = _LO_MISMO + nucleo
    pregunta = "" if vd.misma_pregunta(vd.norm(cfg.PREGUNTA_SEGUIR), vd.pregunta_final(ultima)) else er.CIERRE_SEGUIR
    return resumen + pregunta


_AGREGA = re.compile(r"\b(?:tambien|ademas|aparte|de paso)\b")
_RELLENO_AGREGA = re.compile(r"^(?:y\s+|e\s+)?(?:quiero|quisiera|me gustaria|necesito|deseo|que|me|nos|hacer|"
                             r"tambien|ademas|aparte|de paso|se puede|seria|el|la|los|las|si|claro|ok|dale|,|\s)+")
_COLA_AGREGA = re.compile(r"(?:\s*,?\s*(?:se puede|se podria|es posible|por favor|tambien|porfa|cierto|"
                          r"verdad|no))+\s*$")
_CLITICO = re.compile(r"\b(\w+(?:ar|er|ir))(?:la|lo|las|los|le|les|me|nos)\b")


def _trabajo_agregado(crudo: str) -> str:
    """El trabajo que dijo después de «también» / «además» («enchaparla» ->
    «enchapar»), sin relleno."""
    from .rules import regex_validators as rv
    norm = rv.normalizar(crudo)
    m = _AGREGA.search(norm)
    if not m:
        return ""
    cola = re.sub(r"[¿?¡!.]", " ", norm[m.end():])
    cola = _RELLENO_AGREGA.sub("", cola.strip(" ,"))
    cola = _COLA_AGREGA.sub("", cola).strip(" ,")
    return _CLITICO.sub(r"\1", cola)[:60].strip()


def _agregar_servicio(sesion, capa: dict, estado: dict, crudo: str,
                      deteccion: Optional[dict] = None) -> Optional[dict]:
    """3.1: «sí, también enchaparla», «y también…», «además quiero…» con un
    trabajo en la ficha: el trabajo se AGREGA a la lista (no se ignora ni
    reemplaza). Del catálogo, con su nombre canónico (N30: ya lo puso
    _servicios_por_reglas); si no, como texto libre «por definir en la
    visita». Lo deciden las reglas (no depende del modelo)."""
    from . import lexico
    deteccion = deteccion or {}
    tenia = deteccion.get("previos", len(estado["servicios"]))
    if not tenia or getattr(sesion, "en_arbol", False) or getattr(sesion, "en_contacto", False):
        return None
    trabajo = _trabajo_agregado(crudo)
    if len(trabajo) < 3:
        return None
    nuevos, repetidos = deteccion.get("nuevos") or [], deteccion.get("repetidos") or []
    if nuevos or repetidos:
        return _agregado_por_reglas(sesion, capa, estado, crudo, nuevos, repetidos)
    # «Sí, también enchaparla», «además quiero…»: lo responden las reglas. Si
    # el «también» va a mitad de un mensaje con más datos («las paredes miden…,
    # también quisiera la fachada…»), el servicio se agrega en silencio (solo
    # si está en el catálogo) y el turno sigue al modelo, que atiende el resto.
    from .rules import regex_validators as rv
    silencioso = _AGREGA.search(" ".join(rv.normalizar(crudo).split()[:4])) is None
    if silencioso:
        trabajo = re.split(r"\s(?:que|de unos|de \d|\d)", trabajo)[0].strip()
    resolucion = lexico.resolver(trabajo)
    nombre, libre = "", False
    if resolucion.tipo == "servicio" and resolucion.clave:
        nombre = resolucion.nombre or lexico.nombre_servicio(resolucion.clave)
    elif resolucion.tipo == "elegir" and resolucion.nombre:
        nombre = resolucion.nombre
    else:
        if silencioso:
            return None  # a mitad de un mensaje, solo trabajos del catálogo
        nombre, libre = trabajo, True
        # Con sus tildes, como lo escribió («una pérgola de madera»).
        from .rules import regex_validators as rv
        normal, bajo = rv.normalizar(crudo), crudo.lower()
        inicio = normal.find(trabajo)
        if inicio >= 0 and len(normal) == len(bajo):
            nombre = bajo[inicio:inicio + len(trabajo)]
    nombre = re.sub(r"^(?:el|la|los|las)\s+", "", nombre)  # «cerámica» (el artículo lo pone el texto)
    existentes = {s["clave"] for s in estado["servicios"]}
    resueltos = {lexico.resolver(str(s["tipo"]["valor"])).nombre for s in estado["servicios"]} - {"", None}
    if ce.clave_servicio(nombre) in existentes or (not libre and nombre in resueltos):
        from . import contacto_persona
        if contacto_persona.paso_de_datos(capa) and not silencioso and not libre:  # libre: sin eco
            # N29: en el contacto con una persona no se cierra el flujo por
            # algo que ya está anotado; decidir retoma su pregunta.
            from . import estimado_referencial as er
            return {"respuesta": f"{cfg.YA_ANOTADO_CONTACTO.format(servicio=er._nombre_con_articulo(nombre))}",
                    "options": None, "selector": None}
        return None  # ya está en la ficha
    nuevo = ce.agregar_servicio(estado, nombre, ce.DICHO, crudo[:80])
    if libre:
        nuevo["libre"] = True
    estado["servicio_por_regla"] = estado.get("turnos")
    if silencioso:
        _guardar(sesion, capa, estado)
        traza_turno.marcar_decision(1, "servicio_agregado", "en_silencio", campos=["servicio"])
        return {"silencioso": True}
    from . import estimado_referencial as er
    texto = (f"Listo, anoté también «{nombre}»; como no está en nuestra lista, lo revisamos en la visita técnica."
             if libre else f"Sí, también hacemos {er._nombre_con_articulo(nombre)}; lo agregué a tu solicitud.")
    botones = None
    oferta = estado.get("oferta") or {}
    from . import contacto_persona
    if oferta.get("estado") != "aceptada" and not contacto_persona.paso_de_datos(capa):
        # N29: en el contacto con una persona, decidir retoma su pregunta.
        botones = _ofrecer(estado)
        if not vd.misma_pregunta(vd.norm(cfg.PREGUNTA_SEGUIR), vd.pregunta_final(capa.get("ultima") or "")):
            texto += " " + cfg.PREGUNTA_SEGUIR
    estado["estimado"] = None if not estado.get("estimado") else dict(estado["estimado"], nuevo_servicio=True)
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "servicio_agregado", "libre" if libre else "catalogo", campos=["servicio"])
    return {"respuesta": texto, "options": botones, "selector": None}


def _agregado_por_reglas(sesion, capa: dict, estado: dict, crudo: str, nuevos: list, repetidos: list) -> Optional[dict]:
    """N30: «también X» con X del catálogo, ya en la ficha por las reglas."""
    from . import contacto_persona
    from .rules import regex_validators as rv
    silencioso = _AGREGA.search(" ".join(rv.normalizar(crudo).split()[:4])) is None
    if silencioso:
        return {"silencioso": True}
    if not nuevos:
        if contacto_persona.paso_de_datos(capa):
            # N29: en el contacto con una persona no se cierra el flujo por
            # algo que ya está anotado; decidir retoma su pregunta.
            nombres = _lista([_con_articulo(s) for s in repetidos])
            return {"respuesta": cfg.YA_ANOTADO_CONTACTO.format(servicio=nombres), "options": None, "selector": None}
        return None
    texto = f"Sí, también hacemos {_lista([_con_articulo(s) for s in nuevos])}; lo agregué a tu solicitud."
    botones = None
    oferta = estado.get("oferta") or {}
    if oferta.get("estado") != "aceptada" and not contacto_persona.paso_de_datos(capa):
        botones = _ofrecer(estado)
        if not vd.misma_pregunta(vd.norm(cfg.PREGUNTA_SEGUIR), vd.pregunta_final(capa.get("ultima") or "")):
            texto += " " + cfg.PREGUNTA_SEGUIR
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "servicio_agregado", "catalogo", campos=["servicio"])
    return {"respuesta": texto, "options": botones, "selector": None}


def _respaldo_dirigido(sesion, capa: dict, crudo: str) -> Optional[dict]:
    """2.6: el modelo falló o el validador rechazó sus dos salidas: se atiende
    lo que dijo el cliente (precio: la referencia o el total; un dato de
    medida: se confirma; fuera de alcance: el texto fijo). None: lo de siempre."""
    from .rules import regex_validators as rv
    from .rules.conversation_manager import clasificar_intencion
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    norm = rv.normalizar(crudo)
    if pide_precio(norm) and _precio_de_otra_cosa(norm):
        _guardar(sesion, capa, estado)
        return {"respuesta": cfg.FUERA_DE_ALCANCE, "options": None, "selector": None}
    if pide_precio(norm):
        for funcion in (_total_por_precio, _estimado_por_precio, _resumen_del_estimado):
            respuesta = funcion(sesion, capa)
            if respuesta is not None:
                return respuesta
        return None
    medidas = rv.interpretar_medidas(crudo)
    actual = ce.servicio_actual(estado)
    if actual is not None and medidas and medidas.get("tipo") == "area" and medidas.get("valor"):
        actual["medida"] = ce.campo({"valor": float(medidas["valor"]), "unidad": "m2"}, ce.DICHO, crudo[:80])
        estado["pendiente"] = None
        texto = f"Anoté {medidas['texto']}."
        botones = None
        if not vd.faltan_minimos(estado) and not vd.misma_pregunta(
                vd.norm(cfg.PREGUNTA_SEGUIR), vd.pregunta_final(capa.get("ultima") or "")):
            texto += " " + cfg.PREGUNTA_SEGUIR
            botones = _ofrecer(estado)
        _guardar(sesion, capa, estado)
        return {"respuesta": texto, "options": botones, "selector": None}
    intencion = clasificar_intencion(crudo)
    if intencion is not None and intencion.nombre == "off_topic":
        _guardar(sesion, capa, estado)
        return {"respuesta": cfg.FUERA_DE_ALCANCE, "options": None, "selector": None}
    return None


# ---------------------------------------------------------------------------
# N24: medida suelta con varios trabajos por m²
# ---------------------------------------------------------------------------
SENT_MEDIDA_DE = "__medida_de__"
PREGUNTA_MEDIDA_DE = "¿Más o menos cuánto mide {trabajo}? Si no lo sabes, lo medimos en la visita."
PREGUNTA_AMBIGUA = "¿Esos {m2} m² son {opciones}?"
ANOTADA = "Listo, anoté {m2} m² para {trabajo}."
_RELLENO_MEDIDA = re.compile(r"\b(?:mide|miden|medida|son|es|como|unos|unas|aprox\w*|mas|menos|o|metros?|"
                             r"cuadrados?|mts?2?|m2|de|mas o menos|en total|mas bien|bueno|pues|y|el|la|total|"
                             r"area|todo|seria|serian|creo|que|al rededor|alrededor|cerca|casi)\b")


def _nombre_trabajo(servicio_: dict) -> str:
    from . import estimado_referencial as er
    return er._nombre_ficha(servicio_)


def _alguna_medida(estado: dict) -> bool:
    """¿Algún trabajo de la ficha tiene su medida en m² (numérica)?"""
    for s in estado["servicios"]:
        medida = s.get("medida") or {}
        valor = medida.get("valor") if ce.sabido(medida) else None
        if isinstance(valor, dict) and valor.get("unidad") == "m2" and valor.get("valor"):
            return True
    return False


def _servicios_m2(estado: dict) -> list:
    """Los trabajos de la ficha que se miden en m² (ni lineales, ni por
    unidad, ni de texto libre)."""
    from . import estimado_referencial as er
    salida = []
    for s in estado["servicios"]:
        if not ce.sabido(s.get("tipo")) or s.get("lineal") or s.get("libre") or ce.sabido(s.get("cantidad")):
            continue
        calculo = er.calcular(s)
        if calculo is None or calculo["unidad"] == "m2":
            salida.append(s)
    return salida


_NUMERO_SOLO = re.compile(r"^\s*(\d{1,6}(?:[.,]\d{1,2})?)\s*$")
_UNIDAD_M2 = re.compile(r"\d+(?:[.,]\d+)?\s*(?:m2|m²|mts2|mt2|metros? cuadrados?|metros?|mts?)?(?:\s*(?:x|por|\*|×)\s*"
                        r"\d+(?:[.,]\d+)?\s*(?:m|metros?|mts?)?)?")


def _medida_suelta(crudo: str, *, pide_medida: bool = False) -> Optional[float]:
    """«Mide aprox unos 30m2», «son 30 metros cuadrados» (o «30» si la
    pregunta pendiente era la medida): los m² sin decir de qué trabajo. None
    si el mensaje dice algo más."""
    from .rules import regex_validators as rv
    solo = _NUMERO_SOLO.match(crudo or "")
    if solo and pide_medida:
        return float(solo.group(1).replace(",", "."))
    medidas = rv.interpretar_medidas(crudo or "")
    if not medidas or medidas.get("tipo") != "area" or not medidas.get("valor"):
        return None
    resto = _UNIDAD_M2.sub(" ", rv.normalizar(crudo).replace("m²", "m2"))
    resto = _RELLENO_MEDIDA.sub(" ", resto)
    if resto.replace("por", " ").split():
        return None  # nombra algo más («30 m² de piso», «la cocina mide 30»)
    return float(medidas["valor"])


def _servicio_de_la_pregunta(estado: dict, capa: dict, servicios: list) -> Optional[dict]:
    """El trabajo del que trataba la última pregunta, si era de uno concreto."""
    pendiente = estado.get("pendiente") or {}
    if pendiente.get("servicio"):
        for s in servicios:
            if s["clave"] == pendiente["servicio"]:
                return s
    pregunta = vd.norm(vd.pregunta_final(capa.get("ultima") or ""))
    if not pregunta:
        return None
    palabras = set(pregunta.split())
    nombrados = [s for s in servicios if any(len(p) > 3 and p in palabras for p in s["clave"].split())]
    return nombrados[0] if len(nombrados) == 1 else None


def _asignar_medida(sesion, capa: dict, estado: dict, servicio_: dict, m2: float, evidencia: str) -> dict:
    servicio_["medida"] = ce.campo({"valor": float(m2), "unidad": "m2"}, ce.DICHO, evidencia[:80])
    estado["medida_ambigua"] = None
    estado["pendiente"] = None
    ce.espejo_idea(sesion, estado)
    texto, botones = ANOTADA.format(m2=f"{m2:g}".replace(".", ","), trabajo=_nombre_trabajo(servicio_)), None
    faltan = vd.faltan_minimos(estado)
    sin_medida = [s for s in _servicios_m2(estado) if not ce.sabido(s.get("medida"))]
    if sin_medida:
        # Otro trabajo sigue sin medida: se pregunta por ese, con su nombre.
        otro = sin_medida[0]
        pregunta = PREGUNTA_MEDIDA_DE.format(trabajo=_nombre_trabajo(otro))
        estado["pendiente"] = {"campo": "medida", "texto": pregunta, "retomas": 0, "servicio": otro["clave"]}
        texto += " " + pregunta
    elif not faltan and not vd.misma_pregunta(vd.norm(cfg.PREGUNTA_SEGUIR),
                                              vd.pregunta_final(capa.get("ultima") or "")):
        texto += " " + cfg.PREGUNTA_SEGUIR
        botones = _ofrecer(estado)
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "medida_ambigua", "asignada", campos=["medida"])
    return {"respuesta": texto, "options": botones, "selector": None}


def _medida_ambigua(sesion, capa: dict, estado: dict, crudo: str) -> Optional[dict]:
    """N24: con 2+ trabajos por m² y una medida suelta: si la última pregunta
    era de un trabajo concreto, se le asigna a ese; si no, se pregunta UNA vez
    «¿Esos X m² son de A o de B?» con botones. Lo deciden las reglas."""
    if getattr(sesion, "en_arbol", False) or getattr(sesion, "en_contacto", False):
        return None
    servicios = _servicios_m2(estado)
    if len(servicios) < 2:
        return None
    m2 = _medida_suelta(crudo, pide_medida=(estado.get("pendiente") or {}).get("campo") == "medida")
    if m2 is None or not 1 <= m2 <= 100000:
        return None
    destino = _servicio_de_la_pregunta(estado, capa, servicios)
    if destino is None and estado.get("ambigua_preguntada"):
        # Ya se preguntó una vez en la conversación: no se repite. Va al
        # primer trabajo que no tiene medida (o al último).
        sin_medida = [s for s in servicios if not ce.sabido(s.get("medida"))]
        destino = sin_medida[0] if sin_medida else servicios[-1]
    if destino is not None:
        return _asignar_medida(sesion, capa, estado, destino, m2, crudo)
    nombres = [_nombre_trabajo(s) for s in servicios]
    opciones = ", ".join(f"de {n}" for n in nombres[:-1]) + f" o de {nombres[-1]}"
    opciones = re.sub(r"\bde el\b", "del", opciones)  # N30: «del enchape de cerámica»
    estado["medida_ambigua"] = {"valor": m2, "evidencia": crudo[:80]}
    estado["ambigua_preguntada"] = True
    estado["pendiente"] = None
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "medida_ambigua", "pregunta", campos=["medida"])
    botones = [{"label": (n[:1].upper() + n[1:])[:40], "value": f"{SENT_MEDIDA_DE}{estado['servicios'].index(s)}"}
               for n, s in zip(nombres, servicios)]
    return {"respuesta": PREGUNTA_AMBIGUA.format(m2=f"{m2:g}".replace(".", ","), opciones=opciones),
            "options": botones, "selector": None}


def _resolver_medida_ambigua(sesion, capa: dict, estado: dict, crudo: str) -> Optional[dict]:
    """La respuesta a «¿Esos X m² son de A o de B?»: el botón o el nombre del
    trabajo. Cualquier otra cosa: la medida queda sin asignar (no se vuelve a
    preguntar) y el turno sigue como siempre."""
    pendiente = estado.get("medida_ambigua") or {}
    servicios = _servicios_m2(estado)
    elegido = None
    if crudo.startswith(SENT_MEDIDA_DE):
        try:
            elegido = estado["servicios"][int(crudo[len(SENT_MEDIDA_DE):])]
        except (ValueError, IndexError):
            elegido = None
    elif pendiente:
        palabras = set(vd.norm(crudo).split())
        nombrados = [s for s in servicios if any(len(p) > 3 and p in palabras for p in s["clave"].split())]
        elegido = nombrados[0] if len(nombrados) == 1 else None
    if elegido is None or not pendiente.get("valor"):
        estado["medida_ambigua"] = None
        if pendiente.get("valor"):
            if pendiente.get("repregunta"):
                return _medida_como_nota(sesion, capa, estado, pendiente, crudo)
            # N31 (Parte 1): no se pierde; se pregunta otra vez antes de los datos.
            estado["medida_sin_asignar"] = {"valor": pendiente["valor"], "evidencia": pendiente.get("evidencia")}
        _guardar(sesion, capa, estado)
        return None
    if pendiente.get("repregunta"):
        # N31: la asignó al avanzar: se anota y sigue a los datos.
        _asignar_medida(sesion, capa, estado, elegido, pendiente["valor"], pendiente.get("evidencia") or crudo)
        anotada = ANOTADA.format(m2=_m2_txt(pendiente["valor"]), trabajo=_nombre_trabajo(elegido))
        resultado = _avanzar(sesion, capa, estado)
        return {**resultado, "respuesta": anotada + " " + resultado["respuesta"]}
    return _asignar_medida(sesion, capa, estado, elegido, pendiente["valor"], pendiente.get("evidencia") or crudo)


def _m2_txt(valor) -> str:
    return f"{float(valor):g}".replace(".", ",")


def _guardar_nota_medida(estado: dict, valor) -> None:
    notas = list(estado.get("notas_solicitud") or [])
    nota = cfg.NOTA_MEDIDA_SIN_ASIGNAR.format(m2=_m2_txt(valor))
    if nota not in notas:
        notas.append(nota)
    estado["notas_solicitud"] = notas
    estado["medida_sin_asignar"] = None


def _medida_como_nota(sesion, capa: dict, estado: dict, pendiente: dict, crudo: str) -> Optional[dict]:
    """N31 (Parte 1): segunda vez sin responder a quién es la medida: queda como
    nota de la solicitud. Si quiere seguir, sigue; con «no sé», se le dice."""
    from .rules import regex_validators as rv
    _guardar_nota_medida(estado, pendiente["valor"])
    traza_turno.marcar_decision(1, "medida_ambigua", "nota_solicitud", campos=["medida"])
    norm = vd.norm(crudo)
    if es_avance(norm) or crudo == cfg.SENT_SEGUIR_SI:
        return _avanzar(sesion, capa, estado)
    if rv.es_no_se(crudo):
        resultado = _avanzar(sesion, capa, estado)
        texto = cfg.MEDIDA_COMO_NOTA.format(m2=_m2_txt(pendiente["valor"]))
        return {**resultado, "respuesta": texto + " " + resultado["respuesta"]}
    _guardar(sesion, capa, estado)
    return None


def _repreguntar_medida(sesion, capa: dict, estado: dict) -> Optional[dict]:
    """N31 (Parte 1): antes de los datos, la medida sin asignar se pregunta UNA
    vez más («¿Esos X m² son de A o de B?»)."""
    pendiente = estado.get("medida_sin_asignar") or {}
    servicios = _servicios_m2(estado)
    if not pendiente.get("valor") or getattr(sesion, "en_contacto", False):
        return None
    if len(servicios) < 2:
        estado["medida_sin_asignar"] = None
        return None
    estado["medida_sin_asignar"] = None
    estado["medida_ambigua"] = {"valor": pendiente["valor"], "evidencia": pendiente.get("evidencia") or "",
                                "repregunta": True}
    estado["pendiente"] = None
    nombres = [_nombre_trabajo(s) for s in servicios]
    opciones = ", ".join(f"de {n}" for n in nombres[:-1]) + f" o de {nombres[-1]}"
    opciones = re.sub(r"\bde el\b", "del", opciones)
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "medida_ambigua", "repregunta", campos=["medida"])
    botones = [{"label": (n[:1].upper() + n[1:])[:40], "value": f"{SENT_MEDIDA_DE}{estado['servicios'].index(s)}"}
               for n, s in zip(nombres, servicios)]
    return {"respuesta": PREGUNTA_AMBIGUA.format(m2=_m2_txt(pendiente["valor"]), opciones=opciones),
            "options": botones, "selector": None}


# ---------------------------------------------------------------------------
# N30: servicios, medida y cierre por reglas
# ---------------------------------------------------------------------------
_NUEVA = re.compile(r"^(?:quiero |quisiera |hacer |crear |empezar )?(?:una )?(?:nueva|otra)(?: solicitud| cotizacion)?$|"
                    r"^empezar de nuevo$")


def _con_articulo(servicio_: dict) -> str:
    from . import estimado_referencial as er
    from . import servicios_reglas as sr
    return er._nombre_con_articulo(sr.nombre(servicio_))


def _lista(nombres: list) -> str:
    return nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]


def _servicios_por_reglas(sesion, capa: dict, estado: dict, crudo: str, norm: str) -> dict:
    """Parte 1: los servicios del mensaje van a la ficha con su id canónico
    (la lista solo crece) y la medida dicha en la misma frase va a ese
    servicio. Un pedido explícito de quitar uno pide confirmación; repetir
    uno que ya está: «Eso ya lo tengo anotado»."""
    from . import contacto_persona
    from . import servicios_reglas as sr
    previos = len(estado["servicios"])
    salida = {"previos": previos, "nuevos": [], "repetidos": [], "m2": False, "respuesta": None, "regla": None}
    objetivo = sr.quitar_pedido(crudo, estado)
    if objetivo is not None:
        estado["quitar"] = {"clave": objetivo["clave"], "turno": estado.get("turnos", 0)}
        _guardar(sesion, capa, estado)
        traza_turno.marcar_decision(1, "quitar_servicio", "confirmar", campos=["servicio"])
        salida.update(regla="quitar_servicio", respuesta={
            "respuesta": cfg.CONFIRMA_QUITAR.format(servicio=_con_articulo(objetivo)),
            "options": [dict(b) for b in cfg.BOTONES_QUITAR], "selector": None})
        return salida
    detectados = sr.detectar(crudo)
    if not detectados:
        return salida
    turno = estado.get("turnos")
    for det in detectados:
        servicio_, es_nuevo = sr.agregar(estado, det, crudo[:80])
        salida["nuevos" if es_nuevo else "repetidos"].append(servicio_)
        if det.get("m2"):
            sr.asignar_m2(servicio_, det["m2"], crudo[:80])
            salida["m2"] = True
    if salida["nuevos"]:
        estado["servicio_por_regla"] = turno
        if estado.get("estimado"):
            estado["estimado"] = dict(estado["estimado"], nuevo_servicio=True)
    if salida["m2"]:
        estado["medida_por_regla"] = turno
        estado["estimado_total"] = None
    ce.espejo_idea(sesion, estado)
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "servicios_por_reglas", "detectados",
                                campos=["servicio"] + (["medida"] if salida["m2"] else []))
    from . import idea_primero
    vuelve_a_pedir = bool(_AGREGA.search(norm) or idea_primero._PEDIDO_EXPLICITO.search(norm))
    solo_repite = (salida["repetidos"] and not salida["nuevos"] and not salida["m2"] and previos and vuelve_a_pedir
                   and not pide_precio(norm) and not cd.es_pregunta(crudo) and len(norm.split()) <= 6
                   and not re.search(r"\d", norm) and not contacto_persona.paso_de_datos(capa))
    if solo_repite:
        texto = cfg.YA_ANOTADO_CONTACTO.format(servicio=_lista([_con_articulo(s) for s in salida["repetidos"]]))
        botones = None
        oferta = estado.get("oferta") or {}
        if not vd.faltan_minimos(estado) and oferta.get("estado") != "aceptada":
            botones = _ofrecer(estado)
            texto += " " + cfg.PREGUNTA_SEGUIR
            _guardar(sesion, capa, estado)
        salida.update(regla="servicio_repetido", respuesta={"respuesta": texto, "options": botones, "selector": None})
    return salida


def _quitar_confirmado(sesion, capa: dict, estado: dict, crudo: str) -> Optional[dict]:
    """La respuesta a «¿Quito X de tu solicitud?» (solo el turno siguiente)."""
    from . import preguntas_turno
    pedido = estado.get("quitar")
    if not pedido:
        return None
    estado["quitar"] = None
    servicio_ = next((s for s in estado["servicios"] if s.get("clave") == pedido.get("clave")), None)
    if servicio_ is None or int(pedido.get("turno", -9)) != int(estado.get("turnos") or 0) - 1:
        _guardar(sesion, capa, estado)
        return None
    respuesta = "si" if crudo == cfg.SENT_QUITAR_SI else "no" if crudo == cfg.SENT_QUITAR_NO \
        else preguntas_turno.si_o_no(crudo)
    if respuesta not in ("si", "no"):
        _guardar(sesion, capa, estado)
        return None
    nombre = _con_articulo(servicio_)
    botones = None
    if respuesta == "no":
        texto = cfg.SERVICIO_SE_QUEDA.format(servicio=nombre)
    else:
        estado["servicios"].remove(servicio_)
        sesion.servicios_acumulados = [x for x in sesion.servicios_acumulados
                                       if x.get("conductor_clave") != servicio_["clave"]]
        estado["estimado"] = None
        estado["estimado_total"] = None
        texto = cfg.SERVICIO_QUITADO.format(servicio=nombre)
        ce.espejo_idea(sesion, estado)
        traza_turno.marcar_decision(1, "quitar_servicio", "quitado", campos=["servicio"])
    if not estado["servicios"]:
        texto += " " + cfg.SIN_SERVICIOS
    elif not vd.faltan_minimos(estado) and (estado.get("oferta") or {}).get("estado") != "aceptada":
        botones = _ofrecer(estado)
        texto += " " + cfg.PREGUNTA_SEGUIR
    _guardar(sesion, capa, estado)
    texto = texto[:1].upper() + texto[1:]
    return {"respuesta": texto, "options": botones, "selector": None}


def _m2_texto(m2: float) -> str:
    return f"{float(m2):g}".replace(".", ",")


def _corregir_medida(sesion, capa: dict, estado: dict, crudo: str, norm: str, deteccion: Optional[dict]) -> Optional[dict]:
    """Parte 5: «mejor son 50 metros», «en realidad son…», «¿puedo cambiar la
    medida?» antes de enviar: con número, se actualiza; sin número, se pide
    la nueva medida en m² (y el número siguiente la actualiza)."""
    from . import post_envio
    from . import servicios_reglas as sr
    if not estado["servicios"] or (deteccion or {}).get("nuevos"):
        return None
    pendiente = estado.get("pendiente") or {}
    m2 = post_envio.leer_m2(crudo, suelto=True)
    if pendiente.get("correccion"):
        if not post_envio._valida(m2):
            estado["pendiente"] = None
            _guardar(sesion, capa, estado)
            return None
        destino = next((s for s in estado["servicios"] if s["clave"] == pendiente.get("servicio")), None)
    elif post_envio._CAMBIA_MEDIDA.search(norm):
        con_m2 = [s for s in estado["servicios"]
                  if ce.sabido(s.get("medida")) and (s["medida"]["valor"] or {}).get("unidad") == "m2"]
        destino = con_m2[0] if len(con_m2) == 1 else ce.servicio_actual(estado)
        if (deteccion or {}).get("m2"):
            destino = None  # el servicio nombrado ya recibió su medida en este mensaje
            m2 = next((s["medida"]["valor"]["valor"] for s in (deteccion or {}).get("repetidos") or []
                       if ce.sabido(s.get("medida"))), m2)
        if not post_envio._valida(m2):
            estado["pendiente"] = {"campo": "medida", "texto": cfg.PIDE_NUEVA_MEDIDA, "retomas": 0,
                                   "correccion": True, "servicio": (destino or ce.servicio_actual(estado))["clave"]}
            modos.aplicar(estado, modos.PIDE_DATO)
            _guardar(sesion, capa, estado)
            traza_turno.marcar_decision(1, "medida_corregida", "pide_nueva", campos=["medida"])
            return {"respuesta": cfg.PIDE_NUEVA_MEDIDA, "options": None, "selector": None}
    else:
        return None
    if destino is not None:
        sr.asignar_m2(destino, m2, crudo[:80])
    estado["pendiente"] = None
    estado["estimado_total"] = None
    if estado["modo"] == modos.RECOGIENDO:
        modos.aplicar(estado, modos.DATO_RECIBIDO)
    ce.espejo_idea(sesion, estado)
    texto = cfg.MEDIDA_ACTUALIZADA.format(m2=_m2_texto(m2))
    botones = None
    if not vd.faltan_minimos(estado) and (estado.get("oferta") or {}).get("estado") != "aceptada":
        botones = _ofrecer(estado)
        texto += " " + cfg.PREGUNTA_SEGUIR
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "medida_corregida", "actualizada", campos=["medida"])
    return {"respuesta": texto, "options": botones, "selector": None}


def _nueva_solicitud(sesion, capa: dict) -> dict:
    """Parte 6: «nueva» tras cerrar: otra solicitud desde cero."""
    from . import router
    router._manager._resetear_sesion(sesion)
    sesion.tema_sesion = None
    sesion.necesidad = None
    sesion.pregunta_pendiente = None
    estado = ce.nuevo()
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "nueva_solicitud", "reinicio")
    return {"respuesta": cfg.NUEVA_SOLICITUD, "options": None, "selector": None}


def _precio_tras_envio(sesion, capa: dict, estado: dict) -> Optional[dict]:
    """Parte 4e: después del envío, la misma referencia o total que antes
    (mismo interruptor), coherente con el cierre que invita a preguntar
    «cuánto saldría»."""
    from . import estimado_referencial as er
    from . import post_envio
    if not er.activo():
        return None
    servicios = [s for s in estado["servicios"] if ce.sabido(s.get("tipo"))]
    if not servicios:
        return None
    calculo = er.total_para_ficha(servicios) if er.total_activo() else None
    calculo = calculo or er.para_ficha(servicios)
    if calculo is None:
        return None
    texto = calculo["texto"].replace(er.CIERRE_SEGUIR, "").replace(er.CIERRE_CON_MATERIALES, er.CIERRE_TOTAL).strip()
    if calculo.get("sin_referencia") and "aparte en la visita" not in texto:
        texto += " " + er._cobertura(er.COBERTURA, calculo.get("cubre") or [], calculo["sin_referencia"])
    traza_turno.marcar_decision(1, "precio", "estimado_tras_envio")
    return {"respuesta": texto + post_envio.CIERRE_ENVIADA, "options": None, "selector": None}


def _tras_envio_por_reglas(sesion, capa: dict, estado: dict, crudo: str, norm: str, es_boton: bool) -> Optional[dict]:
    """Partes 4e y 6: «nueva», un saludo y el precio, después del envío."""
    if es_boton or crudo.startswith("__"):
        return None
    if _NUEVA.match(norm.strip(" .!¡?¿")):
        return _propio("nueva_solicitud", _nueva_solicitud(sesion, capa))
    if es_solo_saludo(crudo):
        _guardar(sesion, capa, estado)
        return _propio("saludo_tras_envio", {"respuesta": cfg.SALUDO_TRAS_ENVIO, "options": None, "selector": None})
    if pide_precio(norm) and not _precio_de_otra_cosa(norm):
        respuesta = _precio_tras_envio(sesion, capa, estado)
        if respuesta is not None:
            _guardar(sesion, capa, estado)
            return _propio("estimado_tras_envio", respuesta)
    return None


def _medida_en_datos(sesion, capa: dict, estado: dict, crudo: str) -> Optional[dict]:
    """N30: el área quedó «por medir en la visita» y el cliente la da ya en la
    toma de datos («son 12 metros cuadrados»): se anota en ese trabajo (y en
    la solicitud) y se retoma el paso."""
    from . import servicios_reglas as sr
    m2 = sr.medida_de(crudo)
    pendientes = [s for s in estado["servicios"]
                  if ce.sabido(s.get("medida")) and (s["medida"]["valor"] or {}).get("pendiente_visita")]
    if m2 is None or not pendientes or "@" in crudo or len(crudo.split()) > 8:
        return None
    servicio_ = pendientes[-1]
    sr.asignar_m2(servicio_, m2, crudo[:80])
    for entrada in sesion.servicios_acumulados:
        if entrada.get("conductor_clave") == servicio_["clave"]:
            nombre = ce.texto_servicio(servicio_)
            entrada["nombre"] = nombre[:1].upper() + nombre[1:]
            entrada["descripcion_cliente"] = nombre
            entrada.pop("area_pendiente", None)
    ce.espejo_idea(sesion, estado)
    texto, opciones_paso, selector = _paso_vigente(sesion)
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "medida_en_datos", "anotada", campos=["medida"])
    anotada = ANOTADA.format(m2=_m2_texto(m2), trabajo=_nombre_trabajo(servicio_))
    return {"respuesta": f"{anotada} {texto or ''}".strip(), "options": opciones_paso, "selector": selector}


def _tras_pregunta_repetida(sesion, capa: dict, estado: dict) -> dict:
    """N30: el validador rechazó una pregunta repetida (o un dato ya sabido).
    Si era la medida, queda «por medir en la visita»; con los mínimos, sigue
    «¿Seguimos con la cotización?». Nunca «Cuéntame si quieres agregar algo
    más» como respaldo."""
    pendiente = (estado.get("pendiente") or {}).get("campo")
    sin_medida = [s for s in estado["servicios"] if not (ce.sabido(s.get("medida")) or ce.sabido(s.get("cantidad")))]
    if sin_medida and (pendiente in ("medida", "cantidad") or vd.faltan_minimos(estado) == ["medida"]):
        _marcar_medidas_pendientes(sesion, estado)
        texto = cfg.MEDIDA_EN_LA_VISITA
    else:
        texto = cfg.YA_ANOTADO_CORTO
    estado["pendiente"] = None
    botones = None
    oferta = estado.get("oferta") or {}
    if not vd.faltan_minimos(estado) and oferta.get("estado") != "aceptada" \
            and not (oferta.get("estado") == "rechazada" and oferta.get("firma") == _firma(estado)):
        botones = _ofrecer(estado)
        texto += " " + cfg.PREGUNTA_SEGUIR
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "pregunta_repetida", "paso_siguiente", campos=[pendiente] if pendiente else [])
    return {"respuesta": texto, "options": botones, "selector": None}
