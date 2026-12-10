# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/conductor.py
# -----------------------------------------------------------------------------
# N32 (dic-2026), toma de datos: el precio lo arman las reglas (_precio_en_datos,
# _texto_precio) y se retoma el paso; «no entiendo» lo decide la guarda de
# molestia antes del modelo (_molestia_en_datos: disculpa, persona, texto fijo
# MOLESTIA_TERCERA); _decidir_fase (envoltura de _decidir_fase_reglas) y
# despues() agregan la pregunta del paso si falta (_paso_a_conservar). Tras el
# envío o el cierre, fuera de tema: FUERA_DE_ALCANCE_TRAS_ENVIO
# (_tras_envio_por_reglas). Primer turno reducido a «¿Seguimos…?»: el acuse
# «Anoto: …» (_acuse_primer_turno, _ESPACIOS).
# N37: precio por servicio nombrado (_precio_nombrado, precio_servicio.py)
# al inicio del bloque de precio, en datos y tras el envío; mensajes con dato
# + pregunta (partir_mensaje, _con_pregunta_contenida); alta de libres en el
# mismo mensaje (_libres_pedidos, _texto_libres); corrección de referente
# (_correccion_de_referente: «Tienes razón, disculpa.»); respuesta vacía del
# modelo -> respuesta_sin_anclaje(por_defecto="") sin repetir la pregunta.
# N38: con respuesta_vacia como único motivo, las actualizaciones validadas
# se aplican igual (_consultar); la pregunta de precio que pide el trabajo
# anota el libre (_anotar_libres) y cierra con la pregunta del paso.
# N39: la medida ambigua solo se resuelve con respuesta explícita (botón,
# candidato, «de todo», «no sé»); una pregunta o un alta de servicios la deja
# pendiente y el cierre la vuelve a preguntar (_no_responde_ambigua,
# reabrir_ambigua desde despues, _ambigua_abierta en _con_pregunta_siguiente).
# N36: medida suelta sin servicios -> pendiente (medida_sin_asignar) hasta que
# lleguen; con un trabajo se asigna; con varios «¿Esos X m² son de A o de B?»
# o «de todo» (_ubicar_medida, _medida_por_ubicar). «pintar y enchapar 30m2»
# también pregunta. «nueva» reinicia sesión + capa (_nueva_solicitud).
# «no quiero usar esa medida» (_DESCARTA_MEDIDA) la quita; «no sé» deja por
# medir todos los trabajos sin medida. Preguntas de servicios:
# _respuesta_de_servicios (respuesta_servicios.py) en exploración, datos y tras
# el envío. Respuesta sin anclaje (anclaje.py): sin reintento,
# respuesta_sin_anclaje. Precio: el botón tras enviar = _precio_tras_envio;
# los m² de la pregunta (medida_en_pregunta_de_precio) no se guardan.
# N34: la 3.ª «no entiendo» (y las impares siguientes) es MOLESTIA_TERCERA SOLA,
# con el botón de persona y la marca estado["oferta_molestia"]; en el turno
# inmediato «sí» / «que me contacten» = el botón (contacto con persona, directo
# a sus datos) y «no» = SEGUIMOS_AQUI + la pregunta del paso
# (_tras_oferta_molestia). En el celular y el correo no se ofrece (N14).
# N33: la pregunta del paso se reconoce por su idea (IDEAS_DEL_PASO), en forma
# corta o larga (_tiene_pregunta_del_paso): nunca se agrega dos veces.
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
# N46b (dic-2026): «hola» con un trabajo anotado (fase del proyecto):
# SALUDO_EN_PROYECTO + la misma pregunta pendiente (_saludo_en_proyecto, regla
# «saludo_en_proyecto», exenta de I2); _precio_nombrado anota el trabajo y la
# cantidad de «¿cuánto cuestan 4 ventanas?» con la ficha vacía
# (_anotar_de_la_pregunta) o la cantidad del trabajo ya anotado (c132);
# decidir() agrega la recomendación de una persona tras los rangos por etapa.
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
# N50: _despedida suma estado["despedidas"]; la encuesta de satisfacción
# (apps/chatbot/encuestas.py) mira si subió en el turno. No lo quites.
# N44: es_cierre (abandono en cualquier paso; «solo quería información»
# fuera de los datos) -> _despedida; _costo_visita en cualquier paso;
# _celular_por_reglas (también el número escrito solo); sin correo, «sí»
# del resumen y «no puedo esos días» por reglas; despedida_enviada para
# los cierres tras el envío. Pruebas: tests.guiones.test_n44.
# Probar: python manage.py test apps.chatbot.test_conductor tests.guiones.test_conductor_guiones
# N45: conductor_memoria.atender_exploracion corre antes del modelo en la
# exploración (regla «memoria», exenta de I2 en REGLAS_DATOS_PROPIAS);
# _si_a_seguir: «sí / dale» tras «¿Seguimos…?» pasa al consentimiento;
# despues() aplica la guarda final del trabajo ya conocido; los trabajos por
# unidad se preguntan por cantidad (_por_unidad); red_de_seguridad usa
# «No te entendí bien.» + la pregunta del paso; en la toma de datos:
# explicar_paso, la aceptación escrita («ah bueno sí») y pide_un_contacto
# (sin celular ni correo: reintentar el celular o una persona). Pruebas:
# tests/guiones/test_n45.py.
# N46: _respaldo_con_ficha sin repetir el trabajo ya completo (3a);
# «no ya bien» en el paso de la visita registra sin fecha (3d,
# _cierre_en_horario); hipótesis del costo de la visita (3f); «¿Seguimos
# con la cotización?» tras el costo (3g); «¿cuánto me costaría?» es
# pregunta de precio (2f); el paquete sin el rango repetido (2g).
# N47 (estimados en la mayoría de los casos, ver estimado_siempre.py): la
# respuesta guiada sin cifras (_precio_guiado) solo sin ningún trabajo; con
# trabajos, estimado_siempre.respuesta_precio (el estimado o, sin fila del
# 04, decirlo con honestidad y los botones de seguir o una persona; también
# tras rechazar al modelo y con el trabajo del mensaje anterior). La
# modalidad («ya compré los materiales») y «lo mismo» a la medida, por
# reglas antes del modelo; decidir() pone los botones de variante (más de
# 4 filas) y el total al recibir la medida (total_al_medir). Un trabajo
# agregado sin medida pregunta la suya (_trabajo_a_medir: «lo que quieres
# pintar»); _anotar_libres no duplica el mismo trabajo («cambiar el piso»
# con el piso anotado). preferencia_precio de la solicitud = la modalidad.
# Pruebas: tests/guiones/test_n47.py.
# N48 (comprensión y alcance, ver preguntas_reglas.py): _pregunta_por_reglas
# (tras el costo de la visita, en cualquier paso menos el de la visita):
# fuera de alcance, punto de un aparato, estudio de suelos, cobertura,
# ubicación, materiales, visita fuera del flujo, «Solo eso?», «qué incluye»
# y otro servicio en los datos (botones «Agregar a mi solicitud»);
# _responder_en_paso pone la pregunta del paso. Pasos cerrados: la respuesta
# aprobada antes que DUDA_DESPUES. «no quiero darlo» (_NO_QUIERE_DAR) en el
# celular. Despedida por abandono con el estimado (_estimado_al_irse). El
# mismo comodín dos veces: la persona (_comodin_repetido). _nombrados_en:
# palabra entera o FAMILIAS_VERBO. Motivo agenda_fuera_de_flujo -> reglas.
# Pruebas: tests/guiones/test_n48.py.
# N49 (ver enlaces_servicios.py): despues pone «Ver el servicio» a la
# explicación de un servicio (_con_boton_servicio; nunca en la toma de datos)
# y «Ver nuestros proyectos» a CONFIANZA_CORTA; minúscula tras coma en una
# pregunta pegada (minuscula_tras_coma); nombre corto en las preguntas
# (nombre_corto) y «miden» con plural (_pregunta_medida_de); «¡Hola de
# nuevo!» sin el arranque de la pregunta anterior; el cierre por abandono:
# «Con gusto.», el estimado y el resto. Pruebas: tests/guiones/test_n49.py.
# N49b: sin_arranque (la pregunta pendiente reutilizada sin «¡Claro!»,
# «Entendido.»…); «¿hacen X?» sin trabajos: _ofrecer_estimado y, en el turno
# siguiente, texto_tras_oferta («sí» o la medida anotan el trabajo; otra cosa
# olvida la oferta). Pruebas: tests/guiones/test_n49b.py.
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
from . import costo_visita, llm_cliente, traza_turno
from . import precio_servicio as ps
from . import estimado_siempre  # N47
from . import preguntas_reglas  # N48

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


# N44 (6e): abandono en cualquier paso; (11a) cierre de quien solo quería
# información (fuera de la toma de datos). Mensaje completo, sin puntuación.
_RELLENO_CIERRE = r"^(?:(?:no|bueno|ok|listo|vale|sabe que|sabes que|mejor|gracias|muchas gracias|pues)\s+)*"
_CIERRE_ABANDONO = re.compile(
    _RELLENO_CIERRE + r"(?:ya no(?: quiero(?: cotizar| seguir| nada| mas)?| estamos interesados| me interesa| "
    r"estoy interesad[oa])?|dejelo asi|dejalo asi|dejemos(?:lo)? asi|mejor dejemos asi|mejor no|"
    r"no quiero seguir|no quiero cotizar|no estamos interesados|chao|chau|adios)"
    # N48 (4a): «no quiero seguir entonces», «ya no quiero nada más así».
    r"(?:\s+(?:gracias|muchas gracias|entonces|asi|mejor|por ahora|con esto|con eso))*$")
_CIERRE_INFORMACION = re.compile(
    _RELLENO_CIERRE + r"(?:solo (?:queria|quiero|era) (?:informacion|saber|preguntar|una pregunta|una consulta|eso)|"
    r"eso era todo|eso es todo|no por ahora|por ahora no|(?:despues|luego|mas tarde) (?:les|le|te) escribo|"
    r"ya no gracias|que no|no gracias|(?:no )?ya (?:bien|esta|esta bien)|asi esta bien|"
    r"(?:no )?nada mas|eso seria todo|seria todo|es todo)"  # N51 (B3): «nada más (gracias)»
    r"(?:\s+(?:gracias|muchas gracias))?$")


def es_abandono(texto: str) -> bool:
    """N48 (4a): «no quiero seguir (entonces)», «ya no quiero cotizar»: el
    cierre por abandono (no «solo quería información»)."""
    from .rules import regex_validators as rv
    n = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", rv.normalizar(texto or ""))).strip()
    return bool(n) and bool(_CIERRE_ABANDONO.match(n)) and not _CIERRE_INFORMACION.match(n)


def es_cierre(texto: str, paso: Optional[str]) -> bool:
    """N44 (6e, 11a): «ya no quiero cotizar», «chao», «solo quería información»."""
    from .rules import regex_validators as rv
    n = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", rv.normalizar(texto or ""))).strip()
    if not n or n.startswith("__"):
        return False
    return bool(_CIERRE_ABANDONO.match(n) or (paso is None and _CIERRE_INFORMACION.match(n)))


# Frases que no van pegadas a una respuesta normal (N14, puntos 6 y 7).
_FRASE_PERSONA = re.compile(r"\s*(?:Si (?:lo )?prefieres|Si quieres),?\s+(?:que\s+)?una persona del equipo[^.!?]*[.!?]",
                            re.IGNORECASE)
_FRASE_CANAL = re.compile(r"[^.!?]*\b(?:te|lo|la)\s+(?:contactar\w*|llamar\w*|escribir\w*)\s+por\s+"
                          r"(?:tel[eé]fono|whatsapp|correo|celular)[^.!?]*[.!?]", re.IGNORECASE)
_SIN_HORARIO = re.compile(r"\b(?:no puedo (?:en )?ningun\w*|ningun\w* (?:horario |dia |de esos )?me sirve|"
                          r"no me sirve ningun\w*|otro dia|otra fecha|no puedo (?:ese|los|el) (?:dia|lunes)|"
                          r"no puedo los lunes|ningun horario|"
                          # N44 (10)
                          r"no puedo|(?:esos|ese|los) (?:dias|lunes|dia) no puedo|ningun\w* me sirve|"
                          r"trabajo (?:los|el) lunes|no tengo tiempo|no hay otro dia|otros dias)\b")
_PIDE_PRECIO = re.compile(r"\b(?:cuanto (?:cuesta|cuestan|vale|valen|sale|salen|cobran|me cobran|me sale|me saldria|"
                          r"costaria|valdria|seria|es)|precios?|valor|costos?|tarifas?|un estimado|estimados?|"
                          # N45 (4): «quisiera una cifra antes de seguir».
                          r"(?:una|alguna|la) cifra|un numero aproximado)\b|"
                          # N47 (3b): «me prometieron un presupuesto inicial».
                          r"\b(?:un|el|algun|ningun) presupuesto (?:inicial|aproximado|estimado|previo|de referencia)\b|"
                          r"\bprometieron (?:un |el )?(?:presupuesto|estimado|precio)\b|"
                          # N23: «en cuánto», «por cuánto me saldría», «cuánto podría salirme».
                          r"\b(?:en|por) cuanto\b|\bcuanto (?:podria|puede|va a|iria a|me va a|me podria) "
                          r"(?:salir|costar|valer|cobrar)\w*|\bsalirme\b|\bsaldria\b")
# N30 (Parte 4a): «KUANTO VALE», «cuanto bale», «en cuánto me queda todo».
_TIPEOS_PRECIO = ((re.compile(r"\bk(?=[uw]?[aeiou])"), "c"), (re.compile(r"\bq(?=an)"), "cu"),
                  (re.compile(r"\bcua?mto\b|\bcuant\b|\bcuantoo+\b|\bcunto\b|\bcaunto\b"), "cuanto"),
                  (re.compile(r"\bbal(e|en|dria|ga)\b"), r"val\1"), (re.compile(r"\bsald?ria\b"), "saldria"),
                  (re.compile(r"\bcuest(?:e|a+)\b"), "cuesta"))
# N46 (2f): también «¿cuánto me costaría?», «cuánto nos cobrarían».
_PRECIO_QUEDA = re.compile(r"\bcuanto (?:me |nos )?(?:queda|quedaria|sale|saldria|va a salir|vale|cuesta|costaria|"
                           r"costarian|cobrarian|cobraria|valdria|valdrian)\b")
# N37: «a cómo está el enchape», «son muy caras?», «qué tan caro es».
_PRECIO_COLOQUIAL = re.compile(r"\ba como (?:esta|estan|sale|salen|va|van|lo deja|me lo deja)\b|"
                               r"\b(?:es|son|sale|salen|seria|serian|resulta|resultan|queda|quedan) "
                               r"(?:muy |tan |mas |bastante |algo )?(?:car[oa]s?|costos[oa]s?)\b|\bque tan car[oa]s?\b")


def pide_precio(norm: str) -> bool:
    """¿Pregunta un precio? Tolera mayúsculas y errores de escritura (N30)."""
    texto = (norm or "").lower()
    for patron, cambio in _TIPEOS_PRECIO:
        texto = patron.sub(cambio, texto)
    return bool(_PIDE_PRECIO.search(texto) or _PRECIO_QUEDA.search(texto) or _PRECIO_COLOQUIAL.search(texto))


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
# N32 (Parte 3): la tercera molestia en la toma de datos ofrece la persona con
# su botón aunque se haya ofrecido hace poco (texto fijo MOLESTIA_TERCERA).
_persona_forzada: ContextVar = ContextVar("conductor_persona_forzada", default=False)
# N32 (Parte 3): la pregunta del paso que la respuesta de este turno debe
# conservar al final (la revisa despues(), tras las invariantes y la variante).
_paso_a_conservar: ContextVar = ContextVar("conductor_paso_a_conservar", default="")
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
    _persona_forzada.set(False)
    from . import enlaces_servicios
    enlaces_servicios.tomar_marcado()  # N49: sin la marca de otro turno
    _paso_a_conservar.set("")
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


def activo_configurado() -> bool:
    """N44 (3): como activo(), pero sin el corte del turno de respaldo
    (llm_cliente.fijar_sin_modelo). Lo usa el flujo de reglas para el orden
    de la toma de datos: si cambiara en el respaldo, el mismo índice apunta a
    otro paso («¿En qué ciudad…?» en el paso del celular)."""
    return en_modo_conductor() and (cmod.cliente_fijado()
                                    or llm_cliente.proveedor_configurado() != llm_cliente.PROVEEDOR_NINGUNO)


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
    from . import conductor_memoria
    if campo == "medida" and conductor_memoria.preguntar_paquete(estado, ce.servicio_actual(estado)):
        # N46 (2g): un baño o una cocina integral: el rango del paquete y si lo
        # quiere completo o solo una parte (antes de la medida).
        return conductor_memoria.pregunta_paquete(ce.servicio_actual(estado), estado)
    if campo == "medida" and _por_unidad(ce.servicio_actual(estado)):
        # N45 (2c, 8): un trabajo por unidad (sanitario, puertas, ventanas) se
        # pregunta por cantidad, nunca «¿cuánto mide?».
        from . import conductor_memoria
        return conductor_memoria.pregunta_cantidad(ce.servicio_actual(estado))
    if campo == "medida" and (ce.servicio_actual(estado) or {}).get("lineal"):
        return PREGUNTA_MEDIDA_LINEAL
    if campo == "medida" and es_meson(ce.servicio_actual(estado)):
        return PREGUNTA_MEDIDA_MESON
    return PREGUNTAS.get(campo or "", "")


def _por_unidad(servicio_: Optional[dict]) -> bool:
    from . import medidas_cliente
    return bool(servicio_) and not ce.sabido(servicio_.get("cantidad")) and medidas_cliente.unidad(servicio_) == "unidad"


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
        "datos_sesion": dict(getattr(sesion, "datos", None) or {}),  # N44 (5c): la fuente de verdad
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
        if {vd.SIN_ANCLAJE, vd.RESPUESTA_VACIA, vd.EJEMPLO_DEL_PROMPT, vd.PROMESA_DE_PROCESO,
                vd.DATO_GUARDADO_FALSO, vd.PREGUNTA_TRABAJO_YA_CONOCIDO, vd.PIDE_METROS_LINEALES,
                vd.NIEGA_PRECIOS, vd.AGENDA_FUERA_DE_FLUJO, vd.COMODIN_DEL_MODELO} \
                & set(revision.motivos):
            # N36 (Parte 2): sin reintento: la respuesta la ponen las reglas
            # (base de conocimiento o «lo define el equipo en la visita»).
            # N45: también la pregunta del trabajo ya anotado y «metros lineales».
            if set(revision.motivos) <= {vd.RESPUESTA_VACIA, vd.EJEMPLO_DEL_PROMPT, vd.PROMESA_DE_PROCESO,
                                              vd.DATO_GUARDADO_FALSO, vd.PREGUNTA_TRABAJO_YA_CONOCIDO,
                                              vd.PIDE_METROS_LINEALES, vd.NIEGA_PRECIOS,
                                              vd.AGENDA_FUERA_DE_FLUJO, vd.COMODIN_DEL_MODELO} \
                    and revision.actualizaciones:
                # N38: «vacía» juzga el texto, no los datos: las actualizaciones
                # ya validadas (con evidencia) se aplican; si no, «quiero
                # instalar una piscina» + «Claro.» perdía la piscina y las
                # reglas preguntaban «¿Qué trabajo quieres hacer?».
                _aplicar_actualizaciones(sesion, estado, revision.actualizaciones, texto)
                ce.espejo_detalles(capa, estado)
                ce.espejo_idea(sesion, estado)
            break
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
            retomar = sin_arranque(pendiente.get("texto") or "")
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
        # N44 (1): solo con trabajos anotados (sin ninguno, «todos tienen
        # medida» era cierto en vacío y la respuesta quedaba en blanco).
        if estado["servicios"] and (not sin_medida or veces >= 3):
            _marcar_medidas_pendientes(sesion, estado)
            respuesta = vd.quitar_pregunta_final(respuesta).strip()
            from . import guarda_final
            if guarda_final.es_vacia(respuesta):
                respuesta = cfg.MEDIDA_EN_LA_VISITA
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


# N45 (1d): el «sí» a «¿Seguimos con la cotización?» (o a la pregunta del
# modelo que ofrece la cotización: «¿Te gustaría que preparemos una
# cotización?»). Corto, sin otra pregunta ni un «pero».
_SI_SEGUIR = re.compile(r"^(?:si|sii+|sip|si senor|si senora|dale|claro|listo|ok|okey|bueno|de una|por favor|porfa|"
                        r"hagamoslo|de acuerdo|perfecto|va|vale)\b")
_OFRECE_COTIZAR = re.compile(r"\b(?:seguimos|continuamos|avanzamos|preparemos|prepare|preparamos|hacemos|armemos|"
                             r"armamos|empezamos|iniciamos)\b.{0,40}\bcotizaci\w*|\bcotizaci\w*.{0,30}\b(?:seguimos|"
                             r"te gustaria|quieres)\b|\bte gustaria (?:una|la|que (?:te )?(?:hagamos|preparemos) "
                             r"(?:una|la)) cotizaci\w*")


def _si_a_seguir(estado: dict, capa: dict, crudo: str, norm: str) -> bool:
    if not ce.sabe(estado, "servicio") or (estado.get("oferta") or {}).get("estado") == "aceptada":
        return False
    limpio = re.sub(r"[^\w\s]", " ", norm or "").strip()
    if not _SI_SEGUIR.match(limpio) or len(limpio.split()) > 8 or "?" in (crudo or "") \
            or re.search(r"\b(?:pero|no|antes|cuanto|precio)\b", limpio):
        return False
    pregunta = vd.pregunta_final(capa.get("ultima") or "")
    return bool(pregunta) and (vd.misma_pregunta(vd.norm(cfg.PREGUNTA_SEGUIR), pregunta)
                               or bool(_OFRECE_COTIZAR.search(pregunta)))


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
    pendiente = estado.get("medida_ambigua") or {}
    if pendiente.get("valor") and _ambigua_agotada(pendiente):
        # N39 (tope): ya se preguntó dos veces: queda como nota y sigue a los datos.
        _guardar_nota_medida(estado, pendiente["valor"])
        estado["aviso_nota_medida"] = pendiente["valor"]
        estado["medida_ambigua"] = None
        pendiente = {}
    if pendiente.get("valor") and not pendiente.get("repregunta") and len(_candidatos_ambigua(estado)) > 1:
        # N39: la medida ambigua sigue pendiente: antes de los datos se pregunta
        # (una vez más; la siguiente respuesta que no la resuelva la deja como nota).
        estado["medida_ambigua"] = {**pendiente, "repregunta": True, "veces": _veces(pendiente) + 1}
        estado["pendiente"] = None
        _guardar(sesion, capa, estado)
        traza_turno.marcar_decision(1, "medida_ambigua", "repregunta", campos=["medida"])
        return _forma_ambigua(estado, _pregunta_ambigua(estado, _candidatos_ambigua(estado), pendiente["valor"],
                                                       todo=False), pendiente["valor"])
    _marcar_medidas_pendientes(sesion, estado)
    traza_turno.marcar_decision(1, "avanzar", "iniciar_fase_datos")
    aviso = estado.pop("aviso_nota_medida", None)
    resultado = iniciar_fase_datos(sesion, capa, estado)
    if aviso:
        resultado = {**resultado, "respuesta": cfg.MEDIDA_COMO_NOTA.format(m2=_m2_txt(aviso)) + " "
                     + resultado["respuesta"]}
    return resultado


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
    from . import estimado_referencial as er
    er.opciones_del_turno()  # N47: sin opciones de variante de otro turno
    estimado_siempre.recordar_firma(ce.de_capa(capa))  # N47 (1c): lo usa despues (total_al_medir)
    paso_contacto = contacto_persona.paso_de_datos(capa)
    decision = _decidir_turno(session, sesion, capa, texto, opciones, paso_texto, es_boton=es_boton, limpio=limpio)
    if (paso_contacto and "respuesta" in decision and decision.get("regla") in REGLAS_LATERALES
            and contacto_persona.paso_de_datos(capa) == paso_contacto):
        decision = {**decision, "respuesta": retomar_contacto(capa, decision["respuesta"])}
        traza_turno.marcar_decision(1, "retoma_contacto", paso_contacto, campos=[])
    elif "respuesta" in decision and not paso_contacto:
        # N46b (6), c134: después de los rangos por etapa de una obra nueva,
        # la recomendación de hablar con una persona (como la bodega).
        from . import conductor_memoria
        nueva = conductor_memoria.obra_nueva_con_persona(sesion, capa, decision["respuesta"])
        if nueva is not None:
            decision = {**decision, "respuesta": nueva}
        # N47 (1b): con más de 4 variantes del 04, los botones para elegir una.
        decision = {**decision, "respuesta": estimado_siempre.botones_variantes(sesion, capa, decision["respuesta"])}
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
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    from . import conductor_memoria as _cmem
    if estado.get("estimado_ofrecido") and (not es_boton or _SOLO_NUMERO.match(rv.normalizar(crudo))
                                            or crudo in (_cmem.SENT_PAQUETE_COMPLETO, _cmem.SENT_PAQUETE_PARTE)):
        tras_oferta = texto_tras_oferta(estado, crudo)  # N49b (3)
        _guardar(sesion, capa, estado)
        if tras_oferta:
            traza_turno.marcar_decision(1, "acepta_estimado", tras_oferta[:40], campos=[])
            crudo, es_boton = tras_oferta, False
    norm = rv.normalizar(crudo)
    paso = cd.paso_fase(sesion)
    finalizada = bool(getattr(sesion, "finalizada", False))
    if not es_boton and crudo and not crudo.startswith("__"):
        # N37: el último servicio que nombró el cliente («eso», «son caras?»).
        antes = estado.get("ultimo_servicio")
        ps.recordar(estado, crudo)
        if estado.get("ultimo_servicio") != antes:
            _guardar(sesion, capa, estado)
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
    if crudo.startswith(estimado_siempre.SENT_VARIANTE):
        elegida = estimado_siempre.elegir_variante(sesion, capa, estado, crudo)  # N47 (1b)
        if elegida is not None:
            return _propio("variante_elegida", elegida)
    if crudo == cfg.SENT_SEGUIR_DATOS:
        # N45 (9): «Seguir con mis datos» tras un proyecto grande (la ficha ya
        # tiene el proyecto como trabajo libre, por medir con el dueño).
        return _propio("seguir_si", _avanzar(sesion, capa, estado))
    if crudo == cfg.SENT_SEGUIR_NO:
        return _propio("seguir_no", _todavia_no(sesion, capa, estado))
    if paso is None and not finalizada:
        from . import conductor_memoria
        paquete = conductor_memoria.respuesta_paquete(sesion, capa, estado, crudo, norm)  # N46 (2g)
        if paquete is not None:
            return _propio("paquete", paquete)
    if crudo in (preguntas_turno.SENT_COTIZAR_TEMA, cmg.SENTINEL_IR_COTIZACION) and paso is None \
            and ce.sabe(estado, "servicio") and not finalizada:
        return _propio("cotizar", iniciar_fase_datos(sesion, capa, estado))
    if not es_boton and es_cierre(crudo, paso) and not cp.activo(estado) \
            and not (paso is None and preguntas_reglas.solo_eso(crudo, capa.get("ultima") or "", finalizada)):
        # N49b (1b): «¿eso es todo?» justo después de una lista de servicios es una pregunta.
        # N44 (6e, 11): abandono o cierre: la despedida de las reglas según el
        # estado (sin enviar: «Lo que me diste queda guardado…»; enviada: el
        # texto de la solicitud enviada; solo preguntó: sin preguntar por el proyecto).
        traza_turno.marcar_decision(1, "cierre", paso or ("enviada" if finalizada else "exploracion"), campos=[])
        return _propio("cierre_cliente", _despedida(sesion, capa, estado, abandono=es_abandono(crudo)))
    if crudo in (preguntas_reglas.SENT_AGREGAR, preguntas_reglas.SENT_NO_AGREGAR):
        agregado = _agregar_ofrecido(sesion, capa, estado, paso, crudo == preguntas_reglas.SENT_AGREGAR)  # N48 (6c)
        if agregado is not None:
            return _propio("agregar_en_datos", agregado)
    if not es_boton:
        fija = _pregunta_por_reglas(sesion, capa, estado, paso, finalizada, crudo)  # N48
        if fija is not None:
            return _propio(fija[0], fija[1])
    hip_visita = None if es_boton else costo_visita.hipotesis(crudo, capa.get("ultima"))  # N46 (3f)
    if hip_visita is not None or (not es_boton and costo_visita.es_pregunta(crudo, en_datos=paso is not None
                                                                            or finalizada)):
        return _propio("costo_visita", _costo_visita(sesion, capa, estado, paso, finalizada, hip_visita))  # N44 (7)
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
    if not es_boton and not finalizada and not contacto_persona_activo(capa):
        # N45: proyecto grande, confianza, medida poco creíble, «no sé qué es
        # eso», presupuesto y plazo, medidas y cantidades, «ya te dije».
        # N47 (2b): «ya compré los materiales… ¿solo la mano de obra?» y (4)
        # «lo mismo» a la medida de un trabajo nuevo: por reglas.
        modalidad = estimado_siempre.atender_modalidad(sesion, capa, estado, crudo)
        if modalidad is not None:
            return _propio("modalidad", modalidad)
        igual = estimado_siempre.medida_igual(sesion, capa, estado, crudo)
        if igual is not None:
            return _propio("medida_igual", igual)
        from . import conductor_memoria
        memoria = conductor_memoria.atender_exploracion(sesion, capa, estado, crudo)
        if memoria is not None:
            return _propio("memoria", memoria)
        if _si_a_seguir(estado, capa, crudo, norm) and not getattr(sesion, "en_arbol", False):
            # N45 (1d): «sí», «dale», «si ya te dije que si» después de
            # «¿Seguimos con la cotización?» (de las reglas o del modelo).
            return _propio("seguir_si", _avanzar(sesion, capa, estado))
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
        return _propio("no_sabe_medida", _con_pregunta_contenida(  # N37 (Parte 2): «no lo sé, son caras?»
            sesion, capa, estado, crudo, _medida_pendiente(sesion, capa, estado, crudo)))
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
    if not es_boton and not finalizada and estado["servicios"] and es_solo_saludo(crudo) \
            and not contacto_persona_activo(capa):
        # N46b (4): «hola», «buenas», «hola?» con un trabajo anotado: regla,
        # sin modelo (nunca «No te entendí bien»): saludo corto y la pregunta
        # del paso actual.
        texto, botones = _saludo_en_proyecto(sesion, capa, estado)
        _guardar(sesion, capa, estado)
        traza_turno.marcar_decision(1, "saludo_en_proyecto", "saludo", campos=[])
        return _propio("saludo_en_proyecto", {"respuesta": texto, "options": botones, "selector": None})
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
    if precio and not es_boton:
        nombrado = _precio_nombrado(sesion, capa, estado, crudo)  # N37 (Parte 1): el precio de ESE servicio
        if nombrado is not None:
            return _propio("precio_servicio", nombrado)
    if precio and (_sabe_medida(sesion, capa) or _alguna_medida(estado) or medida_en_pregunta_de_precio(crudo)):
        respuesta = _total_por_precio(sesion, capa, crudo)  # N23 (4.3); N24: con la medida de cualquier trabajo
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
    if precio and not es_boton:
        from . import conductor_memoria
        if any(s.get("canonico_base") == conductor_memoria.CANONICO_PINTURA_METAL for s in estado["servicios"]):
            # N46 (7): «¿cuánto cuesta pintar la baranda?»: servicio adicional
            # sin precio de referencia y la pregunta siguiente (el largo).
            traza_turno.marcar_decision(1, "precio", "pintura_metal_sin_precio", campos=[])
            _marcar_precio(estado)
            return _propio("precio_servicio", conductor_memoria.siguiente(
                sesion, capa, estado, conductor_memoria.METAL_SIN_PRECIO))
    if precio and ce.sabe(estado, "servicio"):
        # N30 (Parte 4b): con un trabajo en la ficha el precio no depende del
        # modelo. N47 (3a): el estimado que haya (o, sin fila del 04, decirlo
        # con honestidad); la respuesta guiada sin cifras solo sin trabajos.
        siempre = estimado_siempre.respuesta_precio(sesion, capa, estado, crudo)
        if siempre is not None:
            return _propio("estimado_siempre", siempre)
        return _propio("precio_guiado", _precio_guiado(sesion, capa))
    if precio and not es_boton:
        # N47 (3e): sin trabajo en la ficha pero con uno en el mensaje anterior
        # («¿cuánto tarda una casa desde cero?» + «Y cuánto costaría??»): el
        # estimado de las reglas, sin pasar por el modelo.
        siempre = estimado_siempre.respuesta_precio(sesion, capa, estado, crudo)
        if siempre is not None:
            return _propio("estimado_siempre", siempre)
    respuesta = atender(session, sesion, capa, crudo, opciones, paso_texto)
    if precio and not _sabe_medida(sesion, capa):
        # Preguntó el precio sin medidas: respuesta guiada (sin cifras) y dos botones.
        estado = ce.sincronizar(sesion, ce.de_capa(capa))
        siempre = estimado_siempre.respuesta_precio(sesion, capa, estado, crudo)  # N47 (3e)
        if siempre is not None:
            return _propio("estimado_siempre", siempre)
        return _propio("precio_guiado", _precio_guiado(sesion, capa))
    if respuesta is not None:
        return _propio(None, respuesta)
    dirigido = _respaldo_dirigido(sesion, capa, crudo)  # N23 (2.6)
    if dirigido is not None:
        return _propio("respaldo_dirigido", dirigido)
    if respaldo_por_reglas(capa):
        con_ficha = _respaldo_con_ficha(sesion, capa, crudo)  # N40
        if con_ficha is not None:
            return _propio("respaldo_con_ficha", con_ficha)
        return _respaldo_por_reglas(capa)
    return _propio("red_de_seguridad", red_de_seguridad(sesion, capa, crudo))


def _respaldo_con_ficha(sesion, capa: dict, crudo: str) -> Optional[dict]:
    """N40: el modelo falló (plazo, cupo) con trabajos ya en la ficha del
    conductor: responden las reglas del conductor (base de conocimiento y la
    pregunta siguiente, o la medida ambigua pendiente). El flujo antiguo no
    conoce esa ficha: preguntaba «¿Qué trabajo tienes en mente?», anotaba el
    mensaje como trabajo especial («Poner unas rejas») y contaba «1 servicio»."""
    from . import servicios_reglas as sr
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    if not ce.sabe(estado, "servicio") or getattr(sesion, "en_arbol", False) \
            or getattr(sesion, "en_contacto", False) or estado.get("fase_datos"):
        return None
    detectados = sr.detectar(crudo, exigir_pedido=False)
    # N46 (3a, c114): si las reglas ya anotaron esos trabajos CON su medida o
    # cantidad, el flujo antiguo no tiene nada que guiar: preguntaba «¿Qué
    # quieres pintar?» y dejaba «La pintura» como un segundo servicio.
    completos = bool(detectados) and all(
        (p := sr.presente(estado, d["id"])) is not None and (ce.sabido(p.get("medida")) or ce.sabido(p.get("cantidad")))
        for d in detectados)
    if not _ambigua_abierta(estado) and detectados and not completos:
        # N41b: el mensaje nombra un trabajo del catálogo («quiero pintar mi
        # casa de dos pisos»): el flujo de siempre lo guía con sus botones
        # («Toda la casa», «No sé las medidas», el estimado). Solo se evita el
        # flujo antiguo cuando no tiene con qué guiar (preguntaría «¿Qué
        # trabajo tienes en mente?» o anotaría el mensaje como trabajo
        # especial) o con la medida ambigua pendiente, que no conoce.
        return None
    llm_cliente.fijar_sin_modelo(True)
    motivos = estado.get("motivos_fallo") or []
    detalle = next((str(m)[len("modelo_"):] for m in motivos if str(m).startswith("modelo_")), "invalido")
    if traza_turno.motivo_del_turno():
        traza_turno.marcar_respaldo_primero(REGLA_RESPALDO)
    else:
        traza_turno.marcar_respaldo(f"{REGLA_RESPALDO}:{detalle}"[:40])
    logger.info("conductor %s con_ficha motivos=%s", REGLA_RESPALDO, ",".join(map(str, motivos)))
    return respuesta_sin_anclaje(sesion, capa, estado, crudo, None, por_defecto="")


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
    if _descarta_medida(estado, rv.normalizar(crudo)):
        return True  # N36 (Parte 4): «no quiero usar esa medida»: queda por medir
    if not rv.es_no_se(crudo) or not ce.sabe(estado, "servicio"):
        return False
    # N39: si la pregunta pendiente era de un trabajo concreto («¿Cuántos m²
    # tiene el mesón?»), se mira ese, no el último de la ficha.
    de_uno = (estado.get("pendiente") or {}).get("servicio")
    actual = next((s for s in estado["servicios"] if de_uno and s.get("clave") == de_uno), None)
    actual = actual or ce.servicio_actual(estado) or {}
    if ce.sabido(actual.get("medida")) or ce.sabido(actual.get("cantidad")):
        retirar = _retira_medidas(estado, crudo)
        if not retirar:
            return False
        # N43 (A): «no sé las medidas la verdad» con la medida ya anotada: se
        # retira (por medir en la visita) y la estimación deja de usarla.
        _quitar_medidas(sesion, estado, retirar, crudo)
        estado["medida_descartada"] = [s["clave"] for s in retirar]
        return True
    # N30 (Parte 3): por el estado (el paso pendiente o el mínimo que falta),
    # no por el texto del modelo.
    pendiente = (estado.get("pendiente") or {}).get("campo")
    return (pendiente in ("medida", "cantidad") or vd.faltan_minimos(estado) == ["medida"]
            or bool(_HABLA_DE_MEDIDA.search(rv.normalizar(crudo))))


_DESCARTA_MEDIDA = re.compile(
    r"\bno (?:quiero |voy a )?(?:usar|tomar|dejar|poner|tener en cuenta) (?:esa|esta|la|las|esas|esos) "
    r"(?:medida|medidas|metros|m2)\b|"
    # «esa medida no», pero no «la medida no la sé» (eso es «no sé»).
    r"\b(?:esa|esta|la) medida no\b(?! (?:la |lo |me )?(?:se|sabe|sabemos|tengo|conozco|recuerdo))|"
    r"\bno es (?:esa|esta|la) medida\b|"
    r"\b(?:quita|quitale|borra|olvida|elimina)(?:r)? (?:esa |la |las |esos |esas |los )?(?:medida|medidas|metros)\b|"
    r"\b(?:esa|esta|la) medida no (?:es|sirve|aplica|va)\b|\b(?:esos|esas) metros no\b")


def _descarta_medida(estado: dict, norm: str) -> bool:
    """N36 (Parte 4): pidió no usar la medida anotada: se quita de cada trabajo
    que la tenía (queda «por medir en la visita»)."""
    if not _DESCARTA_MEDIDA.search(norm or ""):
        return False
    con_medida = [s for s in estado["servicios"] if ce.sabido(s.get("medida"))
                  and (s["medida"].get("valor") or {}).get("valor")]
    for s in con_medida:
        s["medida"] = None
    estado["medida_sin_asignar"] = None
    estado["medida_ambigua"] = None
    estado["estimado_total"] = None
    estado["medida_descartada"] = [s.get("clave") for s in con_medida]
    return bool(estado["servicios"])


def _medida_pendiente(sesion, capa: dict, estado: dict, crudo: str) -> dict:
    """La medida queda «pendiente de visita» (cumple los mínimos) y, si no se
    rechazó ya sin novedad, se ofrece seguir con la cotización."""
    from . import meta_intencion
    actual = ce.servicio_actual(estado)
    descartadas = estado.pop("medida_descartada", None)
    # N36 (Parte 4): «la medida no la sé» deja por medir TODOS los trabajos
    # sin medida (no solo el último), salvo que la pregunta era de uno.
    de_uno = (estado.get("pendiente") or {}).get("servicio")
    sin_medida = [s for s in estado["servicios"] if not (ce.sabido(s.get("medida")) or ce.sabido(s.get("cantidad")))
                  and (not de_uno or s.get("clave") == de_uno)]
    por_medir = [s for s in estado["servicios"] if s.get("clave") in (descartadas or [])] + \
        [s for s in sin_medida if s.get("clave") not in (descartadas or [])]
    por_medir = por_medir or [actual]
    for s in por_medir:
        s["medida"] = ce.campo({"valor": None, "unidad": None, "pendiente_visita": True}, ce.DICHO, crudo)
        ce.marcar_pendiente_en_flujo(sesion, s)
    if estado.get("pendiente") and estado["modo"] == modos.RECOGIENDO:
        modos.aplicar(estado, modos.DATO_RECIBIDO)
    estado["pendiente"] = None
    ce.espejo_idea(sesion, estado)
    from . import ayuda_turno
    partes, botones = [meta_intencion.NO_SE_MEDIDAS_TEXTO], None
    if descartadas is not None:
        partes.insert(0, cfg.MEDIDA_DESCARTADA)  # N36 (Parte 4)
    if ayuda_turno.reclama_respuesta(crudo):
        partes.insert(0, "Tienes razón, perdona.")  # «ya te dije que no sé»
    oferta = estado.get("oferta") or {}
    # N39: si el mensaje traía otra pregunta («no lo sé, son muy caras?»), esa
    # se responde (N37, Parte 2); el estimado general de la ficha no es lo que
    # preguntó.
    con_pregunta = partir_mensaje(crudo)[1] is not None
    estimado = _estimado(estado) if not vd.faltan_minimos(estado) and not con_pregunta else None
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
        pregunta = _pregunta_medida_de(_nombre_trabajo(actual))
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


def _cierre_en_horario(texto: str) -> bool:
    """N46 (3d): ¿cierra la conversación en el paso de la visita? («no ya
    bien», «así está bien», «no gracias»). No cuenta «no puedo» (eso es
    «Ningún horario me sirve», que ya registra sin fecha con su texto)."""
    from .rules import regex_validators as rv
    n = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", rv.normalizar(texto or ""))).strip()
    return bool(n) and not n.startswith("__") and bool(_CIERRE_INFORMACION.match(n))


def despedida_enviada(sesion) -> str:
    """N44 (11b): el cierre de una solicitud ya enviada (con la fecha de la
    visita o «el equipo te contactará para acordar la visita»)."""
    estado = ce.sincronizar(sesion, ce.de_capa(getattr(sesion, "capa", None) or {}))
    nombre = _primer_nombre(sesion)
    coma = f", {nombre}" if nombre else ""
    fecha = ((estado.get("solicitud") or {}).get("visita_fecha") or {}).get("valor")
    return (cfg.DESPEDIDA_ENVIADA_FECHA.format(nombre=coma, fecha=fecha[:1].lower() + fecha[1:]) if fecha
            else cfg.DESPEDIDA_ENVIADA_SIN_FECHA.format(nombre=coma))


def _despedida(sesion, capa: dict, estado: dict, abandono: bool = False) -> dict:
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
    if abandono and not getattr(sesion, "finalizada", False) and not contacto_persona.registrado(capa):
        antes = _estimado_al_irse(estado)  # N48 (4a): solo en el abandono
        if antes:
            # N49 (8c): «Con gusto.», el estimado y luego el resto de la despedida.
            primera, _, resto = texto.partition(". ")
            texto = f"{primera}. {antes} {resto}".strip() if resto else f"{antes} {texto}"
    estado["cierre"] = None
    estado["pendiente"] = None
    # N50: cuántas despedidas dio el chat; si sube en un turno, ese turno
    # cerró la conversación (apps/chatbot/encuestas.py ofrece la encuesta).
    estado["despedidas"] = int(estado.get("despedidas") or 0) + 1
    _guardar(sesion, capa, estado)
    return {"respuesta": texto, "options": None, "selector": None}


def _estimado_al_irse(estado: dict) -> str:
    """N48 (4a): «Antes de irte: la pintura exterior de 120 m² estaría entre…»
    con los trabajos anotados que tienen medida y referencia; "" si no hay."""
    from . import estimado_referencial as er
    if not (er.activo() and er.total_activo()):
        return ""
    try:
        calculo = er.total_para_ficha(list(estado.get("servicios") or []))
    except Exception:  # noqa: BLE001 — la despedida nunca se rompe por el estimado
        return ""
    frases = (calculo or {}).get("al_irse") or []
    if not frases:
        return ""
    return "Antes de irte: " + "; ".join(frases) + ", como referencia."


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


POR_REGLAS = "__responden_las_reglas__"  # N37: marca interna (nunca se muestra)
POR_REGLAS_PROCESO = "__responden_las_reglas_proceso__"  # N43 (B): ídem, con el texto fijo del proceso

_TEXTO_MOTIVO = (
    # (motivo, texto, cuenta como fallo de comprensión)
    (vd.MATERIALES_UNA_MODALIDAD, cfg.RESPUESTA_MATERIALES, False),
    (vd.SIN_ANCLAJE, cfg.SIN_ANCLAJE, False),  # N36: antes que el dato no aprobado (trae la pregunta siguiente)
    (vd.RESPUESTA_VACIA, POR_REGLAS, False),   # N37: responden las reglas (sin texto de relleno)
    (vd.EJEMPLO_DEL_PROMPT, POR_REGLAS, False),  # N39: ejemplos del prompt: responden las reglas
    (vd.PROMESA_DE_PROCESO, POR_REGLAS_PROCESO, False),  # N43 (B): promesas del proceso: el texto fijo
    (vd.MARCADOR_SIN_REEMPLAZAR, POR_REGLAS, False),  # N44 (2): marcadores a la vista: responden las reglas
    (vd.DATO_GUARDADO_FALSO, POR_REGLAS, False),  # N44 (5c): «quedó registrado» sin estarlo: las reglas
    (vd.PREGUNTA_TRABAJO_YA_CONOCIDO, POR_REGLAS, False),  # N45 (1c): la pregunta siguiente del trabajo anotado
    (vd.PIDE_METROS_LINEALES, POR_REGLAS, False),  # N45 (2b): la pregunta del largo, explicada
    (vd.NIEGA_PRECIOS, POR_REGLAS, False),  # N46 (2d): sí damos rangos de referencia
    (vd.AGENDA_FUERA_DE_FLUJO, POR_REGLAS, False),  # N48 (3b): la visita se agenda al final; nada de envíos
    (vd.COMODIN_DEL_MODELO, POR_REGLAS, False),  # N49b (1a): el comodín sin motivo: responden las reglas
    (vd.AFIRMACION_SOBRE_EMPRESA, cfg.CONFIRMA_EL_EQUIPO, False),  # N44 (5d)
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
    if tema == "pagos" and vd.AFIRMACION_SOBRE_EMPRESA in (motivos or []):
        from . import conocimiento
        pagos = conocimiento.texto_pagos()  # N51 (B5): el texto aprobado del anticipo y los pagos
        if pagos:
            return pagos, False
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


OTRA_COSA_O_SEGUIR = "¿Quieres agregar algo más o seguimos con la cotización?"  # N37


def _texto_del_proceso(estado: dict, texto: str) -> str:
    """N43 (B): el texto fijo cuando el modelo prometió un plazo, un contacto,
    la agenda o retomar. Si el cliente no preguntó nada («Ya es todo»), sin
    texto: solo la pregunta siguiente de las reglas."""
    if "?" not in (texto or "") and not cd.es_pregunta(texto or ""):
        return ""
    enviada = ce.sabido((estado.get("solicitud") or {}).get("enviada"))
    return cfg.PROCESO_ENVIADA if enviada else cfg.PROCESO_SIN_ENVIAR


_PIDE_EXPLICACION = re.compile(r"\b(?:expli\w*|exliq\w*|explq\w*|proceso|como (?:es|funciona|trabajan)|"
                               r"(?:que|q) (?:hacen|haces|hace|incluye|trae)|en (?:que|q) consiste)\b")


_PIDE_VERSION_CORTA = re.compile(r"\b(?:mucho texto|muy largo|demasiado (?:largo|texto)|mas corto|mas resumido|"
                                 r"en un listado|mas bonito|en lista|solo el (?:precio|valor) final|el precio final|"
                                 r"el total|en total cuanto|cuanto es todo|cuanto (?:saldria|sale|seria) todo)\b")


def _respaldo_sin_anclaje(estado: dict, texto: str) -> str:
    """N51 (B2): el texto cuando se descarta la respuesta del modelo y no hay
    base de conocimiento: objeto fuera de alcance -> ese texto; pregunta por
    el trabajo anotado (o el proceso) -> el «qué incluye» corto (o el proceso);
    lo demás -> «No te entendí bien.» (la pregunta del paso va después)."""
    from .rules import regex_validators as rv
    if preguntas_reglas.objeto_fuera(texto, estado, en_datos=bool(estado.get("fase_datos"))) is not None:
        return cfg.FUERA_DE_ALCANCE_CORTO
    norm = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", rv.normalizar(texto or ""))).strip()
    if _PIDE_EXPLICACION.search(norm):
        if re.search(r"\bproceso\b|\bcomo (?:es|funciona|trabajan)\b", norm):
            enviada = ce.sabido((estado.get("solicitud") or {}).get("enviada"))
            return cfg.PROCESO_ENVIADA if enviada else cfg.PROCESO_SIN_ENVIAR
        incluye = preguntas_reglas.que_incluye(texto, estado) or (preguntas_reglas.que_incluye("que incluye", estado)
                                                     if estado.get("servicios") else None)
        if incluye:
            return incluye
    return cfg.NO_TE_ENTENDI


def respuesta_sin_anclaje(sesion, capa: dict, estado: dict, texto: str, extra: Optional[dict] = None,
                          por_defecto: Optional[str] = None) -> dict:
    """N36 (Parte 2): el modelo nombró obras o rasgos sin anclaje: su texto se
    descarta. Si la pregunta coincide con la base de conocimiento, esa
    respuesta; si no, «Eso lo define el equipo en la visita técnica.». Y la
    pregunta siguiente de las reglas (el dato que falta o «¿Seguimos…?»)."""
    from . import conocimiento
    from .rules import regex_validators as rv
    texto_kb = None
    if pide_precio(rv.normalizar(texto)) and not _precio_de_otra_cosa(rv.normalizar(texto)):
        menciones = ps.menciones(texto, estado)  # N37: lo que preguntó, por reglas
        texto_kb = ps.texto(estado, menciones, crudo=texto) if menciones else (_texto_precio(estado)[0] or None)
        if texto_kb:
            _marcar_precio(estado)
    from . import respuesta_servicios as rs
    pregunto = por_defecto is None or "?" in (texto or "") or rs.es_pregunta_de_servicio(texto)
    if not pregunto:
        texto_kb = texto_kb or ""  # N37: respuesta vacía sin pregunta del cliente: solo la pregunta siguiente
    texto_kb = texto_kb if texto_kb is not None else _respuesta_de_servicios(estado, texto)
    if texto_kb is None:
        entrada = conocimiento.aprobada_fuerte(texto)
        texto_kb = conocimiento.texto_respuesta(entrada, texto) if entrada else None
    if texto_kb is None and por_defecto is None:
        # N51 (B2): ya no «Eso lo define el equipo en la visita técnica».
        por_defecto = _respaldo_sin_anclaje(estado, texto)
    respuesta = texto_kb or por_defecto
    traza_turno.marcar_decision(1, "sin_anclaje", "base_de_conocimiento" if texto_kb else "respaldo", campos=[])
    if estado.get("fase_datos"):
        # En la toma de datos la pregunta del paso la retoma quien llama.
        _guardar(sesion, capa, estado)
        return {"respuesta": respuesta, "options": (extra or {}).get("options"),
                "selector": (extra or {}).get("selector")}
    respuesta, botones = _con_pregunta_siguiente(sesion, capa, estado, respuesta)
    anterior = vd.pregunta_final(capa.get("ultima") or "")
    if por_defecto == "" and not texto_kb and anterior and vd.misma_pregunta(vd.pregunta_final(respuesta), anterior):
        respuesta = ""  # N37: sin nada nuevo, no se repite la pregunta del turno anterior (I2)
        estado["pendiente"] = None
    if not respuesta.strip():
        # N37: nada que decir y la pregunta siguiente ya se hizo: igual hay una pregunta.
        pendiente = (estado.get("pendiente") or {}).get("texto")
        if pendiente:
            respuesta = pendiente  # la pregunta que quedó sin responder
        elif estado["servicios"] and not vd.misma_pregunta(vd.norm(cfg.PREGUNTA_SEGUIR), anterior):
            respuesta, botones = cfg.PREGUNTA_SEGUIR, _ofrecer(estado)
        elif estado["servicios"]:
            respuesta, botones = OTRA_COSA_O_SEGUIR, _ofrecer(estado)
        else:
            respuesta = PREGUNTAS["servicio"]
    _guardar(sesion, capa, estado)
    return {"respuesta": respuesta, "options": botones, "selector": None}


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
        return _tras_pregunta_repetida(sesion, capa, estado, texto)  # N30
    if texto_red == cfg.SIN_ANCLAJE:
        return respuesta_sin_anclaje(sesion, capa, estado, texto, extra)  # N36 (Parte 2)
    if texto_red == POR_REGLAS:
        return respuesta_sin_anclaje(sesion, capa, estado, texto, extra, por_defecto="")  # N37 (Parte 4)
    if texto_red == POR_REGLAS_PROCESO:
        return respuesta_sin_anclaje(sesion, capa, estado, texto, extra,  # N43 (B)
                                     por_defecto=_texto_del_proceso(estado, texto))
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
    elif estado["servicios"] and texto_red == cfg.RED_SEGURIDAD and not getattr(sesion, "finalizada", False):
        # N45 (4a): «No te entendí bien.» y la pregunta del paso (nunca un
        # texto sin pregunta cuando hay un trabajo en curso).
        from . import conductor_memoria
        _guardar(sesion, capa, estado)
        return conductor_memoria.siguiente(sesion, capa, estado, cfg.NO_TE_ENTENDI)
    _guardar(sesion, capa, estado)
    return {"respuesta": texto_red, "options": botones, "selector": (extra or {}).get("selector")}


def _responder_en_paso(sesion, capa: dict, estado: dict, paso: Optional[str], finalizada: bool, texto: str,
                       sin_servicios: Optional[str] = None) -> dict:
    """N48: la respuesta de las reglas y luego la pregunta del paso (como el
    costo de la visita, N44 punto 7): en la toma de datos, la del paso; tras
    enviar, «¿Tienes alguna otra pregunta…?»; sin trabajos, «¿Qué trabajo
    tienes en mente?» (o `sin_servicios`); con trabajos, la siguiente."""
    if paso is not None:
        texto_paso, opciones_paso, selector = _paso_vigente(sesion)
        _guardar(sesion, capa, estado)
        return {"respuesta": f"{texto} {texto_paso or ''}".strip(), "options": opciones_paso, "selector": selector}
    if finalizada:
        _guardar(sesion, capa, estado)
        return {"respuesta": f"{texto} {cfg.PREGUNTA_FINALIZAR}", "options": None, "selector": None}
    if not estado["servicios"]:
        _guardar(sesion, capa, estado)
        cola = cfg.SIN_SERVICIOS if sin_servicios is None else sin_servicios
        return {"respuesta": f"{texto} {cola}".strip(), "options": None, "selector": None}
    respuesta, botones = _paso_siguiente(sesion, capa, estado, texto, None, "responder")
    pendiente = estado.get("pendiente") or {}
    if "?" not in respuesta and pendiente.get("texto"):
        respuesta = f"{respuesta} {sin_arranque(pendiente['texto'])}"  # la pregunta abierta (p. ej. la medida)
    oferta = estado.get("oferta") or {}
    if "?" not in respuesta and oferta.get("estado") == "pendiente" and not vd.faltan_minimos(estado):
        respuesta = f"{respuesta} {cfg.PREGUNTA_SEGUIR}"
        botones = [dict(b) for b in cfg.BOTONES_SEGUIR]
    if "?" not in respuesta:
        respuesta = f"{respuesta} {OTRA_COSA_O_SEGUIR}"  # siempre con la pregunta del paso
    _guardar(sesion, capa, estado)
    return {"respuesta": respuesta, "options": botones, "selector": None}


def _pregunta_por_reglas(sesion, capa: dict, estado: dict, paso: Optional[str], finalizada: bool,
                         crudo: str) -> Optional[tuple]:
    """N48: (regla, respuesta) para las preguntas que responden las reglas en
    cualquier paso (preguntas_reglas.py), o None."""
    pr = preguntas_reglas
    if not crudo or crudo.startswith("__"):
        return None
    if paso == "horario":
        return None  # el paso de la visita lo atienden sus reglas
    from . import contacto_persona
    if cp.activo(estado) or contacto_persona.activo(capa):
        return None  # «Hablar con una persona»: lo atiende su propio flujo (N26)
    turnos = int(estado.get("turnos") or 0)
    enviada = finalizada or estado.get("modo") in (modos.ENVIADA, modos.CERRADA)
    # Tras enviar, el fuera de alcance lo atiende su texto propio (N32).
    objeto = None if enviada else pr.objeto_fuera(crudo, estado, en_datos=paso is not None)
    if objeto is not None:
        # 1a: nunca cantidad ni medida de algo que no es obra.
        estado["fuera_alcance_turno"] = turnos
        estado["pendiente"] = None
        traza_turno.marcar_decision(1, "fuera_de_alcance", objeto, campos=[])
        return "fuera_de_alcance", _responder_en_paso(sesion, capa, estado, paso, finalizada,
                                                      cfg.FUERA_DE_ALCANCE_CORTO,
                                                      sin_servicios=cfg.FUERA_DE_ALCANCE[len(cfg.FUERA_DE_ALCANCE_CORTO):]
                                                      .strip())
    if _PIDE_VERSION_CORTA.search(vd.norm(crudo)) and estado.get("servicios"):
        # N51-A: «mucho texto», «muy largo», «en un listado más bonito»: los
        # precios en su versión corta (formato_precios), con la pregunta del paso.
        from . import formato_precios
        corto = formato_precios.texto([s for s in estado["servicios"] if ce.sabido(s.get("tipo"))], corto=True)
        if corto:
            traza_turno.marcar_decision(1, "precio", "version_corta", campos=[])
            return "precio_corto", _responder_en_paso(sesion, capa, estado, paso, finalizada, corto)
    lista = pr.texto_servicios() if pr.pide_servicios(crudo) else None
    if lista:
        # N52b: «qué servicios tienen?»: la lista aprobada por reglas, sin el modelo.
        traza_turno.marcar_decision(1, "servicios_ofrecidos", paso or "exploracion", campos=[])
        return "servicios_ofrecidos", _responder_en_paso(sesion, capa, estado, paso, finalizada, lista,
                                                         sin_servicios=pr.PREGUNTA_SERVICIOS)
    if pr.como_se_calcula(crudo):
        # N51 (B6): cómo se arma el precio, no el rango de un servicio.
        traza_turno.marcar_decision(1, "como_se_calcula", paso or "exploracion", campos=[])
        return "como_se_calcula", _responder_en_paso(sesion, capa, estado, paso, finalizada, pr.COMO_SE_CALCULA)
    punto = pr.punto_de_aparato(crudo) if not finalizada else None
    if punto is not None and paso is None:
        # 1a (excepción): «instalar la lavadora» es el punto hidráulico; se anota.
        texto_punto, trabajo = punto
        if not any(rv_norm(trabajo) == rv_norm(str((s.get("tipo") or {}).get("valor") or ""))
                   for s in estado["servicios"]):
            nuevo = ce.agregar_servicio(estado, trabajo, ce.DICHO, crudo[:80])
            nuevo["libre"] = True
            estado["servicio_por_regla"] = estado.get("turnos")
        traza_turno.marcar_decision(1, "punto_de_aparato", trabajo, campos=[])
        return "punto_de_aparato", _responder_en_paso(sesion, capa, estado, paso, finalizada, texto_punto)
    if pr.estudio_suelos(crudo):
        traza_turno.marcar_decision(1, "estudio_suelos", paso or "exploracion", campos=[])
        return "estudio_suelos", _responder_en_paso(sesion, capa, estado, paso, finalizada, pr.ESTUDIO_SUELOS)
    hallado = pr.cobertura(crudo)
    if hallado is not None:
        traza_turno.marcar_decision(1, "cobertura", hallado.get("lugar") or "general", campos=[])
        return "cobertura", _responder_en_paso(sesion, capa, estado, paso, finalizada, pr.texto_cobertura(hallado))
    if pr.ubicacion_empresa(crudo):
        traza_turno.marcar_decision(1, "ubicacion_empresa", paso or "exploracion", campos=[])
        return "ubicacion_empresa", _responder_en_paso(sesion, capa, estado, paso, finalizada, pr.texto_ubicacion())
    materiales = pr.materiales_necesarios(crudo, estado)
    if materiales is not None:
        traza_turno.marcar_decision(1, "materiales_necesarios", paso or "exploracion", campos=[])
        return "materiales_necesarios", _responder_en_paso(sesion, capa, estado, paso, finalizada, materiales)
    if not finalizada and paso is None and pr.quiere_visita(crudo):
        if estado["servicios"] and not vd.faltan_minimos(estado):
            # Con lo mínimo del trabajo: la visita se agenda al final, y se empieza.
            inicio = iniciar_fase_datos(sesion, capa, estado)
            inicio["respuesta"] = f"{pr.VISITA_AL_FINAL} {inicio.get('respuesta') or ''}".strip()
            traza_turno.marcar_decision(1, "visita_al_final", "datos", campos=[])
            return "visita_al_final", inicio
        traza_turno.marcar_decision(1, "visita_al_final", "exploracion", campos=[])
        return "visita_al_final", _responder_en_paso(sesion, capa, estado, paso, finalizada, pr.VISITA_AL_FINAL)
    if paso is None and pr.solo_eso(crudo, capa.get("ultima") or "", enviada):
        traza_turno.marcar_decision(1, "solo_eso", "lista", campos=[])
        return "solo_eso", _responder_en_paso(sesion, capa, estado, paso, finalizada, pr.SOLO_ESO,
                                              sin_servicios="¿Qué trabajo necesitas?")
    # En la toma de datos, «qué incluye» lo responde la base de conocimiento (N36).
    incluye = pr.que_incluye(crudo, estado, tuple(capa.get("anteriores") or ())) if paso is None else None
    if incluye is not None:
        traza_turno.marcar_decision(1, "que_incluye", paso or "exploracion", campos=[])
        return "que_incluye", _responder_en_paso(sesion, capa, estado, paso, finalizada, incluye)
    if paso is not None and paso not in ("consentimiento",):
        det = pr.otro_servicio_en_datos(crudo, estado)
        if det is not None:
            return "otro_servicio_en_datos", _ofrecer_agregar(sesion, capa, estado, det, crudo)
    return None


def rv_norm(texto: str) -> str:
    from .rules import regex_validators as rv
    return rv.normalizar(texto or "").strip()


def _ofrecer_agregar(sesion, capa: dict, estado: dict, det: dict, crudo: str) -> dict:
    """N48 (6c): responde por el servicio y ofrece agregarlo (botones)."""
    from . import conocimiento
    entrada = conocimiento.aprobada_fuerte(crudo)
    texto = conocimiento.texto_respuesta(entrada, crudo) if entrada and str(entrada.get("id", "")).startswith("srv_") \
        else f"Sí, también hacemos {det.get('nombre', 'ese trabajo').lower()}."
    estado["agregar_ofrecido"] = {k: det.get(k) for k in ("id", "nombre", "consulta", "segmento", "m2")}
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "otro_servicio_en_datos", "ofrecer", campos=[])
    return {"respuesta": f"{texto} {preguntas_reglas.OFRECE_AGREGAR}",
            "options": [dict(b) for b in preguntas_reglas.BOTONES_AGREGAR], "selector": None}


def _agregar_ofrecido(sesion, capa: dict, estado: dict, paso: Optional[str], agregar: bool) -> Optional[dict]:
    """N48 (6c): «Agregar a mi solicitud» / «No, gracias»: se agrega (y sale
    en el resumen) o no, y sigue el paso."""
    from . import router
    from . import servicios_reglas as sr
    det = estado.pop("agregar_ofrecido", None)
    if not det:
        return None
    texto = preguntas_reglas.NO_AGREGADO
    if agregar:
        servicio_, _ = sr.agregar(estado, det, str(det.get("consulta") or det.get("nombre") or "")[:80])
        _servicios_a_la_solicitud(sesion, estado)
        ce.espejo_idea(sesion, estado)
        texto = preguntas_reglas.AGREGADO.format(servicio=_con_articulo(servicio_))
    if paso == "resumen":
        texto_paso, opciones_paso, selector = _paso_vigente(sesion)
        _guardar(sesion, capa, estado)
        resumen = router._manager._texto_resumen(sesion)
        return {"respuesta": f"{texto}\n\n{resumen}", "options": opciones_paso, "selector": selector}
    return _responder_en_paso(sesion, capa, estado, paso, bool(getattr(sesion, "finalizada", False)), texto)


def _costo_visita(sesion, capa: dict, estado: dict, paso: Optional[str], finalizada: bool,
                  hipotesis: Optional[dict] = None) -> dict:
    """N44 (7): «¿la visita tiene costo?»: primero la respuesta (una sola
    fuente, costo_visita.texto) y luego la pregunta del paso. N46 (3f): con
    una hipótesis («si es rural», «y en Cali?») responde por ese lugar."""
    texto = (costo_visita.texto_hipotesis(hipotesis) if hipotesis
             else costo_visita.texto(costo_visita.municipio_de(sesion)))
    traza_turno.marcar_decision(1, "costo_visita", paso or ("enviada" if finalizada else "exploracion"), campos=[])
    if paso is not None:
        texto_paso, opciones_paso, selector = _paso_vigente(sesion)
        _guardar(sesion, capa, estado)
        return {"respuesta": f"{texto} {texto_paso or ''}".strip(), "options": opciones_paso, "selector": selector}
    if finalizada:
        _guardar(sesion, capa, estado)
        return {"respuesta": f"{texto} {cfg.PREGUNTA_FINALIZAR}", "options": None, "selector": None}
    if not estado["servicios"]:
        _guardar(sesion, capa, estado)
        return {"respuesta": f"{texto} {cfg.SIN_SERVICIOS}", "options": None, "selector": None}
    respuesta, botones = _paso_siguiente(sesion, capa, estado, texto, None, "responder")
    oferta = estado.get("oferta") or {}
    if "?" not in respuesta and oferta.get("estado") == "pendiente" and not vd.faltan_minimos(estado):
        # N46 (3g, c112): la oferta seguía abierta (la hizo el turno anterior):
        # tras responder el costo de la visita se vuelve a preguntar.
        respuesta = f"{respuesta} {cfg.PREGUNTA_SEGUIR}"
        botones = [dict(b) for b in cfg.BOTONES_SEGUIR]
    _guardar(sesion, capa, estado)
    return {"respuesta": respuesta, "options": botones, "selector": None}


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
        # N40: un trabajo especial del flujo antiguo con el mismo trabajo
        # («Poner unas rejas» y «Rejas»): se fusiona en el de la ficha.
        from .rules.conversation_manager import _nombre_sin_marcas
        duplicado = next((x for x in acumulados if x.get("personalizado") and not x.get("conductor_clave")
                          and ce.clave_suelta(_nombre_sin_marcas(x.get("nombre") or "")) == ce.clave_suelta(s["clave"])),
                         None)
        if duplicado is not None:
            acumulados.remove(duplicado)
        numero = 1 + sum(1 for x in acumulados if x.get("personalizado"))
        acumulados.append({
            "servicio_id": f"personalizado-{numero}", "documento_fuente": "", "nombre": nombre[:1].upper() + nombre[1:],
            "categoria": None, "roles": [], "unidad_cobro": None, "precio_solo_mano_obra": None,
            "precio_con_materiales": None, "incluido_sin_costo": False, "area_o_longitud": None,
            "precio_total_solo_mano_obra": None, "precio_total_con_materiales": None,
            "preferencia_precio": s.get("modalidad") or estado.get("modalidad"),  # N47 (2a): el campo del flujo antiguo
            "personalizado": True, "descripcion_cliente": nombre, "conductor_clave": s["clave"],
            # N40: un libre sin medida («Rejas») también queda por medir en la visita.
            **({"area_pendiente": True} if (ce.sabido(medida) and medida["valor"].get("pendiente_visita"))
               or (s.get("libre") and not ce.sabido(medida) and not ce.sabido(cantidad)) else {}),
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


# N32 (Parte 3): respuestas de la toma de datos que no necesitan la pregunta
# del paso al final: se despide o sale, avanzó a otro paso con su propia
# pregunta, o es la versión corta del paso cerrado (POR_AHORA_CORTO,
# CONSENTIMIENTO_INSISTE: ya piden «Acepto / No acepto» o el mapa).
# N32: reglas de la toma de datos que las invariantes (I2–I4) no reescriben.
# N45: «memoria» (conductor_memoria) tampoco: su respuesta ya es la pregunta siguiente
# de las reglas (si no, I2 la cambiaba por la del flujo antiguo: «¿Qué trabajo…?»).
# N46b (4): «saludo_en_proyecto» repite a propósito la pregunta pendiente tras el saludo.
REGLAS_DATOS_PROPIAS = ("molestia_en_datos", "precio_en_datos", "molestia_persona", "molestia_no", "memoria",
                        "saludo_en_proyecto")
# N34: «molestia_persona» (el texto fijo de la tercera «no entiendo») va solo:
# dos preguntas seguidas confunden el «sí».
_SIN_PREGUNTA_DEL_PASO = ("salida", "despedida", "sin_telefono", "sin_correo", "paso_cerrado",
                          "molestia_persona", "persona", "medida_retirada",
                          "resumen_de_nuevo", "explica_paso", "sin_contacto")  # N43: ya traen el paso o el resumen
# N34: respuestas al texto fijo, solo en el turno inmediato.
_QUE_ME_CONTACTEN = re.compile(r"^(?:si,?\s+)?(?:que me (?:contacten|llamen)|que me contacte (?:una persona|alguien))\b")
SEGUIMOS_AQUI = "Listo, seguimos aquí."


def _decidir_fase(session, sesion, capa: dict, estado: dict, paso: str, crudo: str, opciones, paso_texto: str,
                  es_boton: bool, limpio: bool) -> dict:
    """N32 (Parte 3): la fase de datos (_decidir_fase_reglas) y, si la
    respuesta propia no tiene la pregunta del paso pendiente, se agrega al
    final: ningún turno termina en «Lo siento, no entiendo.» ni en una oferta
    de persona sin la pregunta."""
    decision = _decidir_fase_reglas(session, sesion, capa, estado, paso, crudo, opciones, paso_texto, es_boton, limpio)
    if "respuesta" not in decision or decision.get("regla") in _SIN_PREGUNTA_DEL_PASO:
        return decision
    if cd.paso_fase(sesion) is None:
        return decision  # el turno cerró la toma de datos
    respuesta = dict(decision["respuesta"] or {})
    texto = respuesta.get("respuesta") or ""
    texto_paso, opciones_paso, selector = _paso_vigente(sesion)
    _paso_a_conservar.set(texto_paso or "")
    if not texto_paso or _tiene_pregunta_del_paso(texto, texto_paso):
        return decision
    respuesta["respuesta"] = f"{texto.strip()} {texto_paso}".strip()
    botones = list(respuesta.get("options") or [])
    for opcion in opciones_paso or []:
        if opcion not in botones:
            botones.insert(0, opcion)
    respuesta["options"] = botones or None
    respuesta["selector"] = respuesta.get("selector") or selector
    traza_turno.marcar_decision(1, "pregunta_del_paso", "agregada", campos=[])
    return {**decision, "respuesta": respuesta}


# N33 (Parte 1): la idea de cada paso, para reconocer la pregunta corta
# («¿Cuál es tu nombre completo?») y la larga («Para que nuestro equipo te
# contacte, ¿cuál es tu nombre completo?») como la misma.
IDEAS_DEL_PASO = ("nombre", "telefono", "correo", "ubicacion", "zona", "referencia", "direccion")
_PREGUNTA_CON_SIGNOS = re.compile(r"¿[^¿?]*\?")


def _ideas(pregunta: str) -> set:
    return vd.campos_preguntados(vd.norm((pregunta or "").replace("¿", " "))) & set(IDEAS_DEL_PASO)


def _tiene_pregunta_del_paso(texto: str, texto_paso: str) -> bool:
    """¿La respuesta ya trae la pregunta del paso? N33: por la idea del paso
    (nombre completo, celular, correo, ubicación, zona, referencia), en su
    forma corta o larga; si el paso no pregunta por un dato (el mapa, el
    horario, el municipio), por su texto."""
    pregunta = vd.pregunta_final(texto_paso)
    ideas = _ideas(pregunta)
    if ideas:
        preguntas = [m.group(0) for m in _PREGUNTA_CON_SIGNOS.finditer(texto or "")]
        preguntas.append(vd.pregunta_final(texto))
        return any(ideas & _ideas(q) for q in preguntas if q)
    clave = pregunta or vd.norm(texto_paso)[:60]
    return bool(clave) and clave in vd.norm(texto)


def _precio_en_datos(sesion, capa: dict, estado: dict, crudo: str = "") -> dict:
    """N32 (Parte 2): pidió el precio en un paso de la toma de datos: lo
    responden las reglas (total aproximado con el área y el interruptor; si
    no, la referencia por variante, filtrada por interior / exterior; sin
    rango, el texto sin cifras) y se retoma la pregunta del paso. El modelo
    no responde sobre precio aquí."""
    menciones = ps.menciones(crudo, estado)  # N37 (Parte 1): el precio del servicio nombrado
    if menciones:
        ps.anotar_medida(estado, menciones, crudo)  # N46
        texto, calculo = ps.texto(estado, menciones, medida_en_pregunta_de_precio(crudo), crudo), None
        _marcar_precio(estado)
    else:
        texto, calculo = _texto_precio(estado, medida_en_pregunta_de_precio(crudo))  # N36 (Parte 7)
    if calculo is not None and vd.norm(texto)[:60] in vd.norm(capa.get("ultima") or ""):
        texto = sin_preguntas(calculo.get("resumen") or texto)  # ya se lo dijo: en una frase
    texto = texto or estimado_siempre.texto_precio(estado, crudo)[0] or cfg.PRECIO_EN_DATOS_SIN_CIFRAS  # N47
    texto_paso, opciones_paso, selector = _paso_vigente(sesion)
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "precio", "precio_en_datos", campos=[])
    return {"respuesta": f"{texto} {texto_paso or ''}".strip(), "options": opciones_paso, "selector": selector}


def _con_medida_supuesta(servicios: list, m2: Optional[float]) -> list:
    """N36 (Parte 7): copias de los servicios con la medida que el cliente dijo
    DENTRO de la pregunta de precio («si es de unos 30m2»). La solicitud no
    cambia: solo sirve para ese cálculo."""
    if not m2:
        return servicios
    import copy
    copias = copy.deepcopy(servicios)
    for s in copias:
        if not s.get("lineal") and not s.get("libre") and not ce.sabido(s.get("cantidad")):
            s["medida"] = ce.campo({"valor": float(m2), "unidad": "m2"}, ce.DICHO, "")
    return copias


def medida_en_pregunta_de_precio(crudo: str) -> Optional[float]:
    """N36 (Parte 7): «¿cuánto saldría si es de unos 30m2?»: los m² de la
    pregunta, o None."""
    from . import servicios_reglas as sr
    from .rules import regex_validators as rv
    if not crudo or crudo.startswith("__") or not pide_precio(rv.normalizar(crudo)):
        return None
    dato, pregunta = partir_mensaje(crudo)
    if pregunta is not None and sr.medida_de(dato, solo_cuadrados=True) is not None:
        return None  # N37 (Parte 2): «30m2, y cuánto sale?»: los m² son un dato, no una suposición
    m2 = sr.medida_de(crudo, solo_cuadrados=True)
    return m2 if m2 is not None and 1 <= m2 <= 100000 else None


def _texto_precio(estado: dict, m2: Optional[float] = None) -> tuple:
    """(texto sin preguntas, cálculo) del precio de la ficha: el total con la
    medida en m² (si el interruptor del total está activo) o la referencia por
    variante; ("", None) si no hay rango del catálogo o está apagado. N36: con
    `m2` (dicho en la pregunta de precio), el total con esa medida."""
    from . import estimado_referencial as er
    if not er.activo():
        return "", None
    servicios = _con_medida_supuesta([s for s in estado["servicios"] if ce.sabido(s.get("tipo"))], m2)
    if not servicios:
        return "", None
    calculo = er.total_para_ficha(servicios) if er.total_activo() else None
    calculo = calculo or er.para_ficha(servicios)
    if calculo is None:
        return "", None
    from . import formato_precios
    formateado = formato_precios.texto(servicios)  # N51-A: el formato único
    if formateado:
        return formateado, calculo
    texto = calculo["texto"].replace(er.CIERRE_SEGUIR, "").replace(er.CIERRE_CON_MATERIALES, er.CIERRE_TOTAL).strip()
    if calculo.get("sin_referencia") and "aparte en la visita" not in texto:
        texto += " " + er._cobertura(er.COBERTURA, calculo.get("cubre") or [], calculo["sin_referencia"])
    return sin_preguntas(texto), calculo


def _tras_oferta_molestia(sesion, capa: dict, estado: dict, crudo: str) -> Optional[dict]:
    """N34: la respuesta al texto fijo MOLESTIA_TERCERA, solo en el turno
    inmediato. «Sí» (o «que me contacten»): lo mismo que el botón de persona,
    directo a los datos del contacto (consentimiento y datos ya dados se
    reutilizan). «No»: «Listo, seguimos aquí.» + la pregunta del paso, sin
    modelo. Cualquier otra cosa: None (respuesta normal del paso)."""
    from . import capa_intencion, preguntas_turno
    from .rules import regex_validators as rv
    marca = estado.pop("oferta_molestia", None)
    if marca is None or int(estado.get("turnos") or 0) != int(marca) + 1 or crudo.startswith("__"):
        return None
    respuesta = preguntas_turno.si_o_no(crudo)
    if respuesta == "si" or _QUE_ME_CONTACTEN.match(rv.normalizar(crudo).strip(" .!¡")):
        _persona_ok.set(True)
        _guardar(sesion, capa, estado)
        traza_turno.marcar_decision(1, "molestia_en_datos", "persona_si", campos=[])
        return _flujo("persona", capa_intencion.SENTINEL_CAPA_PERSONA)  # como el botón
    if respuesta == "no":
        texto_paso, opciones_paso, selector = _paso_vigente(sesion)
        estado["desvio"] = None
        _guardar(sesion, capa, estado)
        traza_turno.marcar_decision(1, "molestia_en_datos", "persona_no", campos=[])
        return _propio("molestia_no", {"respuesta": f"{SEGUIMOS_AQUI} {texto_paso or ''}".strip(),
                                       "options": opciones_paso, "selector": selector})
    return None


def _molestia_en_datos(sesion, capa: dict, estado: dict, paso: str, quejas: int) -> dict:
    """N32 (Parte 3): «no entiendo» (o una queja equivalente) en la toma de
    datos, por reglas y antes del modelo. 1.ª: disculpa + la pregunta del
    paso; 2.ª: la persona (botón) + la pregunta; 3.ª y siguientes: el texto
    fijo MOLESTIA_TERCERA + la pregunta, con el botón aunque se haya ofrecido
    hace poco. La persona nunca en el teléfono ni el correo (N14) ni si ya la
    pidió."""
    from . import meta_intencion
    texto_paso, opciones_paso, selector = _paso_vigente(sesion)
    botones = list(opciones_paso or [])
    puede = paso not in ("telefono", "correo") and not capa.get("pidio_persona")
    if quejas >= 3 and quejas % 2 and puede:
        # N34: la 3.ª (y las impares siguientes): el texto fijo SOLO, con el
        # botón de persona; el turno siguiente acepta «sí» / «no» (_tras_oferta_molestia).
        _persona_forzada.set(True)
        estado["oferta_molestia"] = int(estado.get("turnos") or 0)
        _guardar(sesion, capa, estado)
        traza_turno.marcar_decision(1, "molestia_en_datos", "3", campos=[])
        return {"respuesta": cfg.MOLESTIA_TERCERA, "options": [meta_intencion.boton_persona()], "selector": selector}
    if quejas >= 3 and puede:
        # Las pares desde la 4.ª: otra redacción + la pregunta del paso.
        _persona_forzada.set(True)
        partes = [cfg.MOLESTIA_INSISTE, texto_paso]
        botones.append(meta_intencion.boton_persona())
    elif quejas == 2 and puede:
        _persona_ok.set(True)
        partes = [cfg.QUEJA_PASO, cfg.OFRECE_PERSONA, texto_paso]
        botones.append(meta_intencion.boton_persona())
    elif quejas == 1 and paso in conductor_memoria_explica():
        # N45 (5): la 1.ª «no entiendo» explica el paso (la escalera sigue contando).
        partes = [cfg.MOLESTIA_PRIMERA, conductor_memoria_explica()[paso], texto_paso]
    else:
        partes = [cfg.MOLESTIA_PRIMERA if quejas % 2 else cfg.QUEJA_PASO, texto_paso]
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "molestia_en_datos", str(min(quejas, 3)), campos=[])
    return {"respuesta": " ".join(p for p in partes if p), "options": botones or None, "selector": selector}


def conductor_memoria_explica() -> dict:
    from . import conductor_memoria
    return conductor_memoria.EXPLICA_PASO


def _cuenta_como_queja(crudo: str) -> bool:
    """«no entiendo» y equivalentes los cuenta la escalera de molestia."""
    from . import invariantes, meta_intencion
    return meta_intencion.queja(crudo) is not None or invariantes.es_molestia(crudo)


def rv_normalizar(texto: str) -> str:
    from .rules import regex_validators as rv
    return rv.normalizar(texto or "").strip()


def cmg_acepta_escrito(crudo: str) -> bool:
    """N45 (5): «ah bueno sí», «sí, acepto», «sí autorizo» = «Acepto»."""
    from .rules import conversation_manager as cmg
    return cmg.acepta_escrito(crudo)


def _flujo_consentimiento(session, sesion, capa: dict, estado: dict, crudo: str) -> dict:
    """La aceptación escrita la resuelve el flujo (como el botón «Acepto»)."""
    from .rules import conversation_manager as cmg
    traza_turno.marcar_decision(1, "acepta_escrito", "consentimiento", campos=[])
    return _flujo("acepta_escrito", cmg.SENTINEL_ACEPTO_DATOS, directo=True)


def _decidir_fase_reglas(session, sesion, capa: dict, estado: dict, paso: str, crudo: str, opciones,
                         paso_texto: str, es_boton: bool, limpio: bool) -> dict:
    """La fase de datos: las reglas resuelven la respuesta del paso; el resto
    es un desvío (paso cerrado: respuesta fija; abierto: el modelo + retomar)."""
    from . import meta_intencion
    tras_oferta = None if es_boton else _tras_oferta_molestia(sesion, capa, estado, crudo)  # N34
    if tras_oferta is not None:
        return tras_oferta
    if crudo == cfg.SENT_REINTENTAR_CELULAR:
        return _propio("reintentar_celular", _reintentar_celular(sesion, capa, estado))  # N45 (6)
    if paso in ("telefono", "correo") and sin_ningun_contacto(sesion) and _NEGATIVA_CORTA.match(
            rv_normalizar(crudo)):
        return _propio("sin_contacto", pide_un_contacto(sesion))  # N45 (6): «tampoco»
    if paso == "consentimiento" and not es_boton and cmg_acepta_escrito(crudo):
        return _flujo_consentimiento(session, sesion, capa, estado, crudo)  # N45 (5): «ah bueno sí»
    # En un paso cerrado (consentimiento, mapa…) no hay escalera de molestia:
    # «no entiendo» también recibe la explicación.
    if not es_boton and (not _cuenta_como_queja(crudo) or cd.es_cerrado(paso)):
        from . import conductor_memoria
        explicada = conductor_memoria.explicar_paso(sesion, capa, estado, paso, crudo)  # N45 (5)
        if explicada is not None:
            # La explicación y la pregunta del paso (la corta en el
            # consentimiento, el horario y el resumen; la del flujo en los demás).
            from . import capa_intencion
            texto_paso, opciones_paso, selector = _paso_vigente(sesion)
            if paso not in ("consentimiento", "horario", "resumen"):
                texto_paso = capa_intencion.paso_actual(sesion)[0] or texto_paso
            _guardar(sesion, capa, estado)
            return _propio("explica_paso", {"respuesta": f"{explicada['respuesta']} {texto_paso or ''}".strip(),
                                            "options": opciones_paso, "selector": selector})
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
    if paso == "telefono" and not crudo.startswith("__"):
        # N44 (6): también el número escrito solo (sin letras, que la capa
        # toma como valor de botón): la razón concreta la dan las reglas.
        celular = _celular_por_reglas(sesion, capa, estado, crudo)
        if celular is not None:
            return _propio("celular_invalido", celular)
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
    retirada = None if es_boton else _medida_retirada_en_datos(sesion, capa, estado, paso, crudo)  # N43 (A)
    if retirada is not None:
        return _propio("medida_retirada", retirada)
    if paso == "resumen" and not es_boton and cd.confirma_resumen(crudo):
        # N44 (8): «sí señor, todo está correcto» confirma como el botón.
        return _flujo("formato", cmg.SENTINEL_CONFIRMAR_RESUMEN, directo=True)
    if paso == "resumen" and not es_boton and (_PIDE_RESUMEN.search(rv.normalizar(crudo))
                                               or cd.pide_resumen(crudo)):
        # N43 (A): «muéstrame los datos de nuevo»: el resumen de las reglas,
        # con su formato (antes lo redactaba el modelo a su manera).
        from .rules.conversation_manager import ConversationManager
        _, opciones_paso, selector = _paso_vigente(sesion)
        _guardar(sesion, capa, estado)
        traza_turno.marcar_decision(1, "resumen_de_nuevo", paso, campos=[])
        return _propio("resumen_de_nuevo", {"respuesta": ConversationManager()._texto_resumen(sesion),
                                            "options": opciones_paso, "selector": selector})
    norm = rv.normalizar(crudo)
    if paso == "horario" and not es_boton and _cierre_en_horario(crudo):
        # N46 (3d, c117): «no ya bien», «así está bien», «no gracias» en el paso
        # de la visita: la solicitud se registra sin fecha (visita por
        # coordinar) y la respuesta es la despedida de solicitud registrada.
        traza_turno.marcar_decision(1, "cierre_en_horario", paso, campos=[])
        return {**_flujo("formato", cmg.SENTINEL_SIN_HORARIO, directo=True), "despedida_enviada": True}
    if paso == "horario" and not es_boton and (_SIN_HORARIO.search(norm) or cd.dia_preferido(crudo)):
        # «Ningún horario me sirve» escrito: la solicitud queda con la visita
        # por coordinar. N44 (10): un día que no está en el menú («¿pueden un
        # sábado?») queda como observación; nunca se dice que quedó agendada.
        preferido = cd.dia_preferido(crudo)
        if preferido:
            # Va a las observaciones de la solicitud (notas_solicitud).
            nota = f"El cliente prefiere: {preferido}"
            notas = list(estado.get("notas_solicitud") or [])
            if nota not in notas:
                estado["notas_solicitud"] = notas + [nota]
            _guardar(sesion, capa, estado)
            from . import router
            router._guardar_sesion_fsm(session, sesion)  # el flujo la vuelve a leer al cerrar
        return _flujo("formato", cmg.SENTINEL_SIN_HORARIO, directo=True)
    if paso == "correo" and not es_boton and cd.sin_correo(crudo):
        return _propio("sin_correo", _sin_dato(sesion, capa, estado, paso, []))  # N44 (9): «Listo, sin correo.»
    if not es_boton and cd.no_es_dato_libre(paso, crudo) and not cd.es_pregunta(crudo) \
            and meta_intencion.queja(crudo) is None and not _es_molestia(crudo) \
            and not (pide_precio(norm) and not _precio_de_otra_cosa(norm) and ce.sabe(estado, "servicio")):
        # N44 (4): una pregunta o un reclamo en un paso de texto libre no se
        # guarda como dato: se explica para qué es y se repite la pregunta.
        texto_paso, opciones_paso, selector = _paso_vigente(sesion)
        _guardar(sesion, capa, estado)
        traza_turno.marcar_decision(1, "pregunta_en_paso", paso, campos=[])
        respuesta = " ".join(p for p in (cfg.PARA_QUE_DEL_PASO.get(paso, cfg.TE_ENTIENDO), texto_paso) if p)
        return _propio("pregunta_en_paso", {"respuesta": respuesta, "options": opciones_paso, "selector": selector})
    if paso == "telefono" and not es_boton and _NO_QUIERE_DAR.search(norm):
        # N48 (6a): «no quiero darlo»: para qué se pide y seguir solo con el
        # correo (nunca «cuando te sientas cómodo» y la misma pregunta).
        respuesta = _sin_dato(sesion, capa, estado, paso, [])
        if respuesta["respuesta"].startswith(cfg.SIN_TELEFONO):
            respuesta["respuesta"] = cfg.CELULAR_PARA_QUE + " " + respuesta["respuesta"][len(cfg.SIN_TELEFONO):]
        traza_turno.marcar_decision(1, "celular_reservado", paso, campos=[])
        return _propio("celular_reservado", respuesta)
    valor = cd.valor_del_paso(sesion, paso, crudo)
    guardados = cd.fuera_de_orden(sesion, paso, crudo)
    if valor is not None:
        return _flujo("formato", valor, directo=True)
    if paso in ("telefono", "correo") and (cp.no_tiene(crudo) or (paso == "correo" and "celular" in guardados)):
        return _propio("sin_" + paso, _sin_dato(sesion, capa, estado, paso, guardados))
    if not es_boton and pide_precio(norm) and not _precio_de_otra_cosa(norm) and ce.sabe(estado, "servicio"):
        return _propio("precio_en_datos", _precio_en_datos(sesion, capa, estado, crudo))  # N32 (Parte 2)
    if not es_boton and cd.es_pregunta(crudo):
        sobre_servicios = _respuesta_de_servicios(estado, crudo)  # N36 (Parte 6)
        if sobre_servicios is not None:
            ce.espejo_idea(sesion, estado)
            texto_paso, opciones_paso, selector = _paso_vigente(sesion)
            _guardar(sesion, capa, estado)
            return _propio("pregunta_servicio", {"respuesta": f"{sobre_servicios} {texto_paso or ''}".strip(),
                                                  "options": opciones_paso, "selector": selector})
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
    from . import capa_intencion, invariantes
    clave = capa_intencion.clave_paso(sesion)
    previo = estado.get("desvio") or {}
    n = int(previo.get("n") or 0) + 1 if previo.get("paso") == clave else 1
    # N32 (Parte 3): «no entiendo» y equivalentes cuentan como queja (por reglas).
    queja = meta_intencion.queja(crudo) is not None or invariantes.es_molestia(crudo)
    quejas = int(previo.get("quejas") or 0) + 1 if queja and previo.get("paso") == clave else int(queja)
    estado["desvio"] = {"paso": clave, "n": n, "quejas": quejas}
    if queja and not cd.es_cerrado(paso):
        molestia = _molestia_en_datos(sesion, capa, estado, paso, quejas)
        regla_molestia = "molestia_persona" if molestia["respuesta"] == cfg.MOLESTIA_TERCERA else "molestia_en_datos"
        return _propio(regla_molestia, molestia)
    pregunta = cd.es_pregunta(crudo)
    texto_paso, opciones_paso, selector = _paso_vigente(sesion)
    # La persona, solo como último recurso: la segunda queja seguida en el
    # paso (nunca en el teléfono ni el correo; N14, puntos 6 y 7).
    ofrecer = quejas >= 2 and paso not in ("telefono", "correo") and not capa.get("pidio_persona")
    persona = [meta_intencion.boton_persona()] if ofrecer else []
    if cd.es_cerrado(paso) and pregunta and not queja:
        # N48 (2): una pregunta con respuesta aprobada se responde ya; «te
        # respondo esa duda apenas confirmemos tus datos» solo si no la hay.
        from . import conocimiento
        entrada = conocimiento.aprobada_fuerte(crudo)
        if entrada is not None:
            _guardar(sesion, capa, estado)
            traza_turno.marcar_decision(1, "duda_aprobada_en_paso", str(entrada.get("id") or ""), campos=[])
            respuesta = f"{conocimiento.texto_respuesta(entrada, crudo)} {texto_paso or ''}".strip()
            return _propio("duda_aprobada_en_paso", {"respuesta": respuesta, "options": opciones_paso,
                                                     "selector": selector})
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


_RECLAMO_NUMERO = re.compile(r"\b(?:numero|celular|telefono|ese es|ya (?:te|le) (?:lo )?di|ya (?:te|le) (?:lo )?dije|"
                             r"por que no|no (?:lo )?(?:acepta|recibe|sirve|toma)|esta bien|es correcto|es ese)\b")


def _es_molestia(texto: str) -> bool:
    from . import invariantes
    return invariantes.es_molestia(texto)


def _celular_por_reglas(sesion, capa: dict, estado: dict, crudo: str) -> Optional[dict]:
    """N44 (6): en el paso del celular, un número que no pasa lo explican las
    reglas (cuántas cifras, indicativo de otro país); el modelo no responde.
    Un reclamo sin número repite la razón del número anterior. Al tercer
    intento seguido, el correo como contacto o una persona."""
    from . import invariantes, meta_intencion
    from .rules import regex_validators as rv
    if cd.celular_en(crudo):
        estado.pop("celular_invalido", None)
        return None
    info = cd.celular_invalido(crudo)
    if info is None:
        previo = estado.get("celular_invalido")
        norm = rv.normalizar(crudo)
        if not previo or not (cd.es_pregunta(crudo) or meta_intencion.queja(crudo) is not None
                              or invariantes.es_molestia(crudo) or _RECLAMO_NUMERO.search(norm)):
            return None
        info = previo
        intentos = int(previo.get("intentos") or 1)
        reclamo = True
    else:
        intentos = int((estado.get("celular_invalido") or {}).get("intentos") or 0) + 1
        estado["celular_invalido"] = {**info, "intentos": intentos}
        reclamo = False
    traza_turno.marcar_decision(1, "celular_invalido", "telefono", campos=[])
    persona = [meta_intencion.boton_persona()] if not capa.get("pidio_persona") else []
    if intentos >= 3 and not sesion.datos.get("email"):
        # Tercer intento seguido: se sigue con el correo como contacto.
        estado.pop("celular_invalido", None)
        _persona_ok.set(bool(persona))
        from . import router
        sesion.datos.setdefault("celular", None)
        sesion.datos["celular_no_tiene"] = True
        sesion.reintentos_campo_actual = 0
        sesion.indice_contacto += 1
        resultado = router._manager._continuar_tras_campo(sesion, "celular", cfg.CELULAR_TERCER_INTENTO)
        _guardar(sesion, capa, estado)
        return {"respuesta": resultado.get("respuesta") or cfg.CELULAR_TERCER_INTENTO,
                "options": (_sin_volver(resultado.get("options")) or []) + persona, "selector": None}
    _guardar(sesion, capa, estado)
    if info["razon"] == "extranjero" and persona:
        _persona_ok.set(True)
        return {"respuesta": cd.texto_celular_invalido(info), "options": persona, "selector": None}
    texto = cd.texto_celular_invalido(info)
    if reclamo:
        # N45 (4c): ante el reclamo, la misma razón con otra entrada (sin «Sigo
        # aquí contigo.»), para no repetir el mensaje anterior tal cual.
        texto = f"{cfg.CELULAR_REVISADO} {texto}"
    return {"respuesta": texto, "options": None, "selector": None}


def pide_un_contacto(sesion) -> dict:
    """N45 (6): sin celular ni correo: se explica y se ofrece reintentar el
    celular o hablar con una persona; el resumen no se muestra hasta tener
    uno de los dos (conversation_manager._tiene_contacto)."""
    from . import meta_intencion
    traza_turno.marcar_decision(1, "sin_contacto", "pide_uno", campos=[])
    botones = [{"label": cfg.ETIQUETA_REINTENTAR_CELULAR, "value": cfg.SENT_REINTENTAR_CELULAR},
               meta_intencion.boton_persona(cfg.ETIQUETA_HABLAR_PERSONA)]
    _persona_forzada.set(True)
    return {"respuesta": cfg.PERSONA_PIDE_UNO, "options": botones, "selector": None}


def sin_ningun_contacto(sesion) -> bool:
    datos = getattr(sesion, "datos", None) or {}
    return bool(datos.get("celular_no_tiene") and datos.get("email_no_tiene")
                and not datos.get("celular") and not datos.get("email"))


def _reintentar_celular(sesion, capa: dict, estado: dict) -> dict:
    """«Escribir mi celular»: vuelve al paso del celular (sin borrar nada más)."""
    from . import router
    cm = router._manager
    datos = sesion.datos
    datos.pop("celular_no_tiene", None)
    datos.pop("email_no_tiene", None)
    campos = cm._campos_contacto_efectivos(sesion)
    indice = next((i for i, c in enumerate(campos) if c[0] == "celular"), None)
    if indice is not None:
        sesion.indice_contacto = indice
    sesion.en_resumen = False
    sesion.reintentos_campo_actual = 0
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "sin_contacto", "reintentar_celular", campos=["celular"])
    return {"respuesta": cfg.PIDE_CELULAR_DE_NUEVO, "options": None, "selector": None}


_NEGATIVA_CORTA = re.compile(r"^(?:no|tampoco|ninguno|ninguna|nada|no tengo|no tengo ninguno|tampoco tengo|"
                             r"no tengo ninguna|ni uno ni otro|ninguno de los dos)[.!]*$")


# N48 (6a): no quiere dar el celular (no es «no tengo»).
_NO_QUIERE_DAR = re.compile(
    r"\b(?:no (?:lo |la |te lo |se lo )?(?:quiero|deseo|quisiera|voy a) (?:dar\w*|compartir\w*|poner\w*|pasar\w*)|"
    r"prefiero no (?:dar\w*|compartir\w*|poner\w*|pasar\w*)|no (?:lo |la )?doy|no me gusta dar\w*|"
    r"(?:sin|no) dar (?:mi |el )?(?:celular|numero|telefono)|no quiero que me llamen)\b")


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
        return pide_un_contacto(sesion)  # N45 (6): con la salida a una persona o reintentar el celular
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
    minuscula = minuscula_tras_coma(reply)
    if minuscula != reply:
        # N49 (8d): «Para la habitación adicional, ¿Qué…» -> «¿qué…».
        reply = minuscula
        resultado = {**resultado, "reply": reply}
    sin_duplicadas = vd.sin_preguntas_duplicadas(reply)
    if sin_duplicadas != reply:
        # N29 (Parte 1): la pregunta del paso una sola vez (la de la regla).
        reply = sin_duplicadas
        resultado = {**resultado, "reply": reply}
        traza_turno.marcar_decision(1, "pregunta_duplicada", "quitada", campos=[])
    acuse = _acuse_primer_turno(estado, reply) if estado["turnos"] == 1 else ""
    if acuse:
        # N32 (Parte 6): el primer turno quedó en «¿Seguimos con la cotización?»:
        # antes, lo entendido («Anoto: pintura interior de la sala, 40 m².»).
        reply = reply.replace(cfg.PREGUNTA_SEGUIR, f"{acuse} {cfg.PREGUNTA_SEGUIR}", 1)
        resultado = {**resultado, "reply": reply}
        traza_turno.marcar_decision(1, "acuse_primer_turno", "agregado", campos=[])
    con_total = estimado_siempre.total_al_medir(sesion, estado, reply)
    if con_total != reply:
        # N47 (1c): el turno dejó la medida de un trabajo con precio: su total.
        reply = con_total
        resultado = {**resultado, "reply": reply}
        capa["ultima"] = reply
    aviso = estado.pop("aviso_nota_medida", None)
    if aviso and reply and "anotados en tu solicitud" not in reply:
        # N39 (tope): la medida ambigua quedó como nota en este turno: se dice.
        reply = insertar_antes_de_la_pregunta(reply, cfg.MEDIDA_NOTA_CORTA.format(m2=_m2_txt(aviso)))
        resultado = {**resultado, "reply": reply}
    reabierta = reabrir_ambigua(sesion, capa, estado, reply, (resultado or {}).get("options"))
    if reabierta is not None:
        # N39: la medida ambigua sigue pendiente: el cierre la vuelve a preguntar.
        reply, opciones_ambigua = reabierta
        resultado = {**resultado, "reply": reply, "options": opciones_ambigua}
        capa["ultima"] = reply  # la que vio el cliente (capa_intencion la guardó antes del cierre)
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
    resultado = _comodin_repetido(estado, resultado)  # N48 (4c)
    resultado = _guarda_persona(estado, capa, regla, resultado)
    reply = (resultado or {}).get("reply") or ""
    conservar = _paso_a_conservar.get()
    if conservar and reply and not _tiene_pregunta_del_paso(reply, conservar):
        # N32 (Parte 3): otra capa (la variante de un texto repetido, las
        # invariantes) le quitó la pregunta del paso: vuelve al final.
        reply = f"{reply.strip()} {conservar}"
        resultado = {**resultado, "reply": reply}
        traza_turno.marcar_decision(1, "pregunta_del_paso", "restaurada", campos=[])
    from . import conductor_memoria
    resultado = conductor_memoria.quitar_pregunta_de_trabajo(sesion, capa, estado, resultado)  # N45 (1c)
    resultado = _con_boton_servicio(sesion, resultado)  # N49 (2)
    reply = (resultado or {}).get("reply") or ""
    if regla != "evento" and texto and not texto.startswith("__"):
        estado["historial"] = (list(estado.get("historial") or []) + [
            {"rol": "cliente", "texto": idea_cliente.quitar_datos_de_contacto(texto)[:200]}])
    if reply:
        from . import estimado_referencial as er
        # N19: el modelo nunca ve las cifras del rango referencial.
        visible = er.TEXTO_HISTORIAL if er.es_texto_estimado(reply) or "$" in reply else reply  # N47: cifras en medio
        estado["historial"] = (list(estado.get("historial") or []) + [{"rol": "asistente", "texto": visible[:300]}])
    estado["historial"] = estado["historial"][-MAX_HISTORIAL:]
    if pregunta:
        estado["preguntas"] = (list(estado.get("preguntas") or []) + [pregunta])[-5:]
    ce.guardar(capa, estado)
    sesion.capa = capa
    router._guardar_sesion_fsm(session, sesion)
    return resultado


# N32 (Parte 6): el espacio del trabajo, de una lista fija (nunca el texto del
# cliente): «pintura interior de la sala».
_ESPACIOS = (("sala", "de la sala"), ("comedor", "del comedor"), ("cocina", "de la cocina"),
             ("bano", "del baño"), ("banos", "de los baños"), ("cuarto", "del cuarto"), ("alcoba", "de la alcoba"),
             ("habitacion", "de la habitación"), ("patio", "del patio"), ("terraza", "de la terraza"),
             ("apartamento", "del apartamento"), ("oficina", "de la oficina"), ("local", "del local"))


def _acuse_primer_turno(estado: dict, reply: str) -> str:
    """N32 (Parte 6): «Anoto: pintura interior de la sala, 40 m².» si la
    respuesta al primer mensaje quedó reducida a «¿Seguimos con la
    cotización?» y la ficha tiene un trabajo con medida. Solo valores
    validados: el nombre del catálogo, un espacio de la lista y los m²."""
    if vd.quitar_saludo(reply or "").strip() != cfg.PREGUNTA_SEGUIR:
        return ""
    partes = []
    for servicio_ in estado.get("servicios") or []:
        if not ce.sabido(servicio_.get("tipo")) or servicio_.get("libre"):
            continue
        nombre = str(servicio_["tipo"]["valor"])
        nombre = nombre[:1].lower() + nombre[1:]
        palabras = set(vd.norm(str(servicio_["tipo"].get("evidencia") or "")).replace(",", " ").split())
        espacio = next((texto for palabra, texto in _ESPACIOS if palabra in palabras), "")
        if espacio and palabras & {"fachada", "exterior"} == set():
            nombre = f"{nombre} {espacio}"
        medida = servicio_.get("medida")
        if ce.sabido(medida) and (medida["valor"] or {}).get("unidad") == "m2"                 and not medida["valor"].get("pendiente_visita"):
            nombre += f", {_m2_texto(float(medida['valor']['valor']))} m²"
        partes.append(nombre)
    if not partes or not any("m²" in p for p in partes):
        return ""
    return "Anoto: " + "; ".join(partes) + "."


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


_ARRANQUE = re.compile(r"^(?:(?:¡[^!¿?]*!|(?:entendido|perfecto|claro(?: que s[ií])?|listo|genial|de acuerdo|"
                       r"muy bien|qu[eé] bien|excelente|vale|ok|okay)\s*[.,!]+)\s*)+", re.IGNORECASE)


def sin_arranque(texto: str) -> str:
    """N49/N49b (2): la pregunta pendiente que se reutiliza, sin el arranque
    del mensaje en que salió («¡Claro! ¿De qué tamaño…?» -> «¿De qué
    tamaño…?»; también «¡Claro que sí!», «¡Perfecto!», «Entendido.»)."""
    limpio = _ARRANQUE.sub("", texto or "").strip()
    if not limpio:
        return texto or ""
    return limpio[:1].upper() + limpio[1:] if limpio[:1].isalpha() else limpio


_MAYUSCULA_TRAS_COMA = re.compile(r"([,;:]\s*[¿¡])([A-ZÁÉÍÓÚÑ])(?=[a-záéíóúñ])")


def minuscula_tras_coma(texto: str) -> str:
    """N49 (8d): una pregunta pegada detrás de una coma va en minúscula
    («Para la habitación adicional, ¿qué dimensiones…?»)."""
    return _MAYUSCULA_TRAS_COMA.sub(lambda m: m.group(1) + m.group(2).lower(), texto or "")


def _con_boton_servicio(sesion, resultado: dict) -> dict:
    """N49 (2): la explicación de un servicio lleva el botón «Ver el servicio»
    a su sección de la página (no en la toma de datos ni si ya hay un enlace)."""
    from . import enlaces_servicios
    marcado = enlaces_servicios.tomar_marcado()
    reply = (resultado or {}).get("reply") or ""
    if not reply or getattr(sesion, "en_contacto", False):
        return resultado
    opciones = list(resultado.get("options") or [])
    if any(isinstance(o, dict) and o.get("href") for o in opciones):
        return resultado
    from . import conductor_memoria
    if conductor_memoria.CONFIANZA_CORTA in reply:
        return {**resultado, "options": opciones + [conductor_memoria.boton_proyectos()]}  # N49 (3)
    ident = enlaces_servicios.servicio_en_texto(reply)
    if ident is None and marcado and marcado[1] in reply:
        ident = marcado[0]  # respuesta_servicios explicó este servicio (sin entrada propia)
    if ident is None:
        return resultado
    traza_turno.marcar_decision(1, "boton_servicio", ident, campos=[])
    return {**resultado, "options": opciones + [enlaces_servicios.boton(ident)]}


# N48 (4c): respuestas comodín. La misma dos veces seguidas: la segunda
# ofrece «Hablar con una persona».
COMODINES = (cfg.SIN_ANCLAJE, "Con calma, vamos paso a paso y te ayudo.",
             "Eso prefiero que te lo confirme el equipo para no decirte algo errado", cfg.CONFIRMA_EL_EQUIPO,
             cfg.DATO_SIN_CONFIRMAR, cfg.LO_CONFIRMA_EL_EQUIPO, cfg.YA_ANOTADO,
             "No estoy seguro de haberte entendido")
COMODIN_PERSONA = "Para no darte vueltas, si quieres te pongo en contacto con una persona del equipo."


def _comodin_de(texto: str) -> Optional[str]:
    return next((c for c in COMODINES if c in (texto or "")), None)


def _comodin_repetido(estado: dict, resultado: dict) -> dict:
    from . import meta_intencion
    reply = (resultado or {}).get("reply") or ""
    comodin = _comodin_de(reply)
    if not comodin:
        return resultado
    anteriores = [h for h in estado.get("historial") or [] if h.get("rol") == "asistente"]
    if not anteriores or _comodin_de(anteriores[-1].get("texto") or "") != comodin:
        return resultado
    opciones = [o for o in (resultado.get("options") or []) if not es_oferta_persona(o)]
    opciones.append(meta_intencion.boton_persona(cfg.ETIQUETA_HABLAR_PERSONA))
    _persona_forzada.set(True)
    traza_turno.marcar_decision(1, "comodin_repetido", comodin[:40], campos=[])
    nuevo = reply.replace(comodin, COMODIN_PERSONA, 1)
    return {**resultado, "reply": nuevo, "options": opciones}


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
    if (_persona_ok.get() and not reciente) or _persona_forzada.get():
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


def _saludo_en_proyecto(sesion, capa: dict, estado: dict) -> tuple:
    """N46b (4): (texto, botones): «¡Hola de nuevo!» y la MISMA pregunta que
    quedó pendiente (no cuenta como una pregunta repetida ni marca nada «por
    medir»); con la oferta pendiente, «¿Seguimos con la cotización?»."""
    from . import conductor_memoria
    pendiente = estado.get("pendiente") or {}
    oferta = estado.get("oferta") or {}
    if pendiente.get("texto"):
        # N49 (5): sin el arranque del mensaje anterior («¡Claro que sí! ¿Cuántos…?»).
        pregunta, botones = sin_arranque(pendiente["texto"]), None
        if pregunta == PREGUNTA_MEDIDA_MESON:
            botones = [dict(BOTON_NO_SE)]
        elif pregunta.endswith(conductor_memoria.PREGUNTA_PAQUETE):
            botones = [dict(b) for b in conductor_memoria.BOTONES_PAQUETE]
        return f"{cfg.SALUDO_EN_PROYECTO} {pregunta}", botones
    if oferta.get("estado") == "pendiente" or not vd.faltan_minimos(estado):
        return f"{cfg.SALUDO_EN_PROYECTO} {cfg.PREGUNTA_SEGUIR}", _ofrecer(estado)
    return _con_pregunta_siguiente(sesion, capa, estado, cfg.SALUDO_EN_PROYECTO)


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


def _total_por_precio(sesion, capa: dict, crudo: str = "") -> Optional[dict]:
    """4.3: pidió el precio y ya dio los m²: el total aproximado (lo calcula el
    código). Si ya se mostró este mismo total, su resumen en una frase. N36
    (Parte 7): con los m² dichos en la misma pregunta, el total con esa medida
    (sin guardarla en la solicitud)."""
    from . import estimado_referencial as er
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    if not er.activo() or not er.total_activo():
        return None
    supuesta = medida_en_pregunta_de_precio(crudo)
    servicios = _con_medida_supuesta([s for s in estado["servicios"] if ce.sabido(s.get("tipo"))], supuesta)
    calculo = er.total_para_ficha(servicios)
    if calculo is None:
        return None
    if supuesta is not None:
        _guardar(sesion, capa, estado)
        traza_turno.marcar_decision(1, "precio", "total_con_medida_de_la_pregunta")
        from . import formato_precios
        bloque = formato_precios.texto(servicios) or calculo["texto"]  # N51-A
        texto = bloque + " " + cfg.MEDIDA_SUPUESTA.format(m2=_m2_txt(supuesta))
        return {"respuesta": texto, "options": _ofrecer(estado), "selector": None}
    from . import formato_precios
    previo = estado.get("estimado_total") or {}
    texto = (formato_precios.texto(servicios) or calculo["texto"].replace(cfg.PREGUNTA_SEGUIR, "")).rstrip() \
        + " " + cfg.PREGUNTA_SEGUIR  # N51-A: el formato único
    if formato_precios.activo() and formato_precios.pide_corto():
        texto = formato_precios.texto(servicios, corto=True) + " " + cfg.PREGUNTA_SEGUIR  # «el total», «muy largo»
    elif previo.get("texto") == calculo["texto"]:
        texto = _resumen_una_vez(calculo["resumen"], capa)
    else:
        traza_turno.registrar_evento("estimado_total", claves=calculo["claves"], sin_referencia=calculo["sin_referencia"])
    estado["estimado_total"] = {"texto": calculo["texto"], "turno": estado.get("turnos", 0)}
    estado["estimado"] = estado.get("estimado") or {"claves": calculo["claves"], "turno": estado.get("turnos", 0),
                                                    "resumen": calculo["resumen"]}
    botones = _ofrecer(estado)
    por_medir = [s for s in estado["servicios"] if s.get("clave") in (calculo.get("por_medir") or [])
                 and not ((s.get("medida") or {}).get("valor") or {}).get("pendiente_visita")]
    if texto.endswith(cfg.PREGUNTA_SEGUIR) and not por_medir \
            and vd.misma_pregunta(vd.norm(cfg.PREGUNTA_SEGUIR), vd.pregunta_final(capa.get("ultima") or "")):
        # N48 (7b): la pregunta del paso en su otra forma (la anterior ya era «¿Seguimos…?»).
        texto = texto[:-len(cfg.PREGUNTA_SEGUIR)].rstrip() + " " + OTRA_COSA_O_SEGUIR
    if por_medir and texto.endswith(cfg.PREGUNTA_SEGUIR):
        # N48 (7a): el trabajo con precio y sin medida: su rango (en el texto) y su medida.
        objetivo = por_medir[0]
        pregunta = _pregunta_medida_de(_trabajo_a_medir(objetivo))
        texto = texto[:-len(cfg.PREGUNTA_SEGUIR)].rstrip() + " " + pregunta
        estado["oferta"] = {}
        estado["pendiente"] = {"campo": "medida", "texto": pregunta, "retomas": 0, "servicio": objetivo["clave"]}
        botones = None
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
    # N48 (7b): siempre con la pregunta del paso; si la anterior ya era
    # «¿Seguimos…?», su otra forma (sin repetir la misma pregunta seguida).
    pregunta = (" " + OTRA_COSA_O_SEGUIR if vd.misma_pregunta(vd.norm(cfg.PREGUNTA_SEGUIR), vd.pregunta_final(ultima))
                else er.CIERRE_SEGUIR)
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
    nuevos, repetidos = deteccion.get("nuevos") or [], deteccion.get("repetidos") or []
    libres = deteccion.get("libres") or []
    if (nuevos or libres) and _solo_pide_servicios(crudo):
        # N40: «Tengo en mente poner unas rejas también» («también» al final):
        # las reglas ya lo agregaron; se acusa aquí, no lo decide el modelo.
        return _agregado_por_reglas(sesion, capa, estado, crudo, nuevos, repetidos, libres, forzar=True)
    trabajo = _trabajo_agregado(crudo)
    if len(trabajo) < 3:
        return None
    if nuevos or repetidos or libres:
        return _agregado_por_reglas(sesion, capa, estado, crudo, nuevos, repetidos, libres)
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


_PRONOMBRE = {"el": "lo", "la": "la", "los": "los", "las": "las"}
LIBRES_ANOTADOS = "{nombres} {pronombre} anoté; se {verbo} en la visita técnica."


def _texto_libres(libres: list) -> str:
    """N37 (Parte 3): «Las rejas las anoté; se revisan en la visita técnica.»"""
    from . import estimado_referencial as er
    if not libres:
        return ""
    con_articulo = [er._nombre_con_articulo(n.lower()) for n in libres]
    articulo = con_articulo[0].split()[0] if len(libres) == 1 else "los"
    plural = len(libres) > 1 or ps._plural(libres[0])
    nombres = _lista(con_articulo)
    return LIBRES_ANOTADOS.format(nombres=nombres[:1].upper() + nombres[1:],
                                  pronombre=_PRONOMBRE.get(articulo, "lo"),
                                  verbo="revisan" if plural else "revisa")


# N40: «quiero saber de las rejas», «eso es de pintura…»: preguntas o
# correcciones, no un pedido repetido.
_NO_ES_PEDIDO = re.compile(r"\b(?:saber|informacion|info|precio|cuanto|cuesta|cuestan|vale|valen|eso es|es de)\b")


def _libre_repetido(sesion, capa: dict, estado: dict, crudo: str) -> Optional[dict]:
    """N40: el cliente vuelve a pedir un servicio de la base que ya está en la
    ficha («no, quiero poner unas rejas»): «Eso ya lo tengo anotado en tu
    solicitud: las rejas.» (nunca un trabajo especial duplicado)."""
    from . import contacto_persona
    from . import respuesta_servicios as rs
    from . import servicios_reglas as sr
    from .rules import regex_validators as rv
    if not sr.pide_trabajo(crudo) or not _solo_pide_servicios(crudo) or contacto_persona.paso_de_datos(capa) \
            or _NO_ES_PEDIDO.search(rv.normalizar(crudo)):
        return None
    menciones = rs.servicios_mencionados(crudo, estado)
    repetidos = [s for s in estado["servicios"] for m in menciones
                 if m.clave_ficha == s["clave"] and not m.del_detector and s.get("libre")]
    if not repetidos or any(m.clave_ficha is None for m in menciones):
        return None
    texto = cfg.YA_ANOTADO_CONTACTO.format(servicio=_lista([_con_articulo(s) for s in repetidos]))
    botones = None
    if not vd.faltan_minimos(estado) and (estado.get("oferta") or {}).get("estado") != "aceptada":
        botones = _ofrecer(estado)
        if not vd.misma_pregunta(vd.norm(cfg.PREGUNTA_SEGUIR), vd.pregunta_final(capa.get("ultima") or "")):
            texto += " " + cfg.PREGUNTA_SEGUIR
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "servicio_repetido", "ya_anotado", campos=["servicio"])
    return {"respuesta": texto, "options": botones, "selector": None}


def _solo_pide_servicios(crudo: str) -> bool:
    """N40: un mensaje corto que solo pide trabajos («Tengo en mente poner unas
    rejas también»): sin pregunta, sin precio y sin cifras (esos los atienden
    otras reglas o el modelo)."""
    from .rules import regex_validators as rv
    norm = rv.normalizar(crudo)
    return (len(norm.split()) <= 10 and "?" not in crudo and not pide_precio(norm) and not re.search(r"\d", norm)
            and not cd.es_pregunta(crudo))


def _agregado_por_reglas(sesion, capa: dict, estado: dict, crudo: str, nuevos: list, repetidos: list,
                         libres: Optional[list] = None, forzar: bool = False) -> Optional[dict]:
    """N30: «también X» con X del catálogo, ya en la ficha por las reglas.
    N37: y los libres del mismo mensaje («y unas rejas»), cada uno reconocido.
    N40: `forzar`: un mensaje que solo pide trabajos se acusa aunque el
    «también» no vaya al principio."""
    from . import contacto_persona
    from .rules import regex_validators as rv
    silencioso = not forzar and _AGREGA.search(" ".join(rv.normalizar(crudo).split()[:4])) is None
    if silencioso:
        return {"silencioso": True}
    libres = libres or []
    if not nuevos and not libres:
        if contacto_persona.paso_de_datos(capa):
            # N29: en el contacto con una persona no se cierra el flujo por
            # algo que ya está anotado; decidir retoma su pregunta.
            nombres = _lista([_con_articulo(s) for s in repetidos])
            return {"respuesta": cfg.YA_ANOTADO_CONTACTO.format(servicio=nombres), "options": None, "selector": None}
        return None
    partes = []
    if nuevos:
        partes.append(f"Sí, también hacemos {_lista([_con_articulo(s) for s in nuevos])}; lo agregué a tu solicitud.")
    partes.append(_texto_libres(libres))
    texto = " ".join(p for p in partes if p)
    botones = None
    oferta = estado.get("oferta") or {}
    sin_medida = next((s for s in reversed(estado["servicios"]) if nuevos and not s.get("libre")
                       and not (ce.sabido(s.get("medida")) or ce.sabido(s.get("cantidad")))), None)
    if sin_medida is not None and oferta.get("estado") != "aceptada" and not contacto_persona.paso_de_datos(capa)             and not _ambigua_abierta(estado):  # con la medida ambigua abierta, primero esa (N39)
        # N47 (4): el trabajo nuevo no hereda la medida de otro: se pregunta la suya.
        if _por_unidad(sin_medida):
            from . import conductor_memoria
            campo, pregunta = "cantidad", conductor_memoria.pregunta_cantidad(sin_medida)
        else:
            campo, pregunta = "medida", _pregunta_medida_de(_trabajo_a_medir(sin_medida))
        estado["pendiente"] = {"campo": campo, "texto": pregunta, "retomas": 0, "servicio": sin_medida["clave"]}
        _guardar(sesion, capa, estado)
        traza_turno.marcar_decision(1, "servicio_agregado", "pide_medida", campos=["servicio"])
        return {"respuesta": f"{texto} {pregunta}", "options": None, "selector": None}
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
    if {vd.SIN_ANCLAJE, vd.RESPUESTA_VACIA, vd.EJEMPLO_DEL_PROMPT, vd.PROMESA_DE_PROCESO, vd.DATO_GUARDADO_FALSO} \
            & set(estado.get("motivos_fallo") or []):
        return None  # N36/N37: lo responde respuesta_sin_anclaje (base de conocimiento o reglas)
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
    if estado.get("medida_por_regla") == estado.get("turnos"):
        medidas = None  # N37: las reglas ya ubicaron la medida de este mensaje (no se pisa)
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
SENT_MEDIDA_TODO = "__medida_todo__"  # N36: «De todo»
PREGUNTA_MEDIDA_DE = "¿Más o menos cuánto mide {trabajo}? Si no lo sabes, lo medimos en la visita."
PREGUNTA_AMBIGUA = "¿Esos {m2} m² son {opciones}?"
PREGUNTA_AMBIGUA_OTRA = "Y los {m2} m² que me dijiste, ¿son {opciones}?"  # N39: re-pregunta seguida
ANOTADA = "Listo, anoté {m2} m² para {trabajo}."
# N36 (Parte 3): la medida llegó antes que los servicios; la recibe el primero
# que se fije (uno solo) o se pregunta de cuál es (varios).
MEDIDA_SIN_SERVICIO = "Listo, anoto unos {m2} m². ¿Qué trabajo quieres hacer en esa área?"
ANOTADA_TODOS = "Listo, anoté {m2} m² para {trabajos}."
_DE_TODO = re.compile(r"\b(?:de todo|en total|para todo|todo eso|de los dos|de las dos|los dos|las dos|ambos|ambas|"
                      r"de ambos|de ambas|para ambos|para los dos|todos|todo junto|cada uno)\b")
# N40: respuestas a «¿Esos X m² son de A o de B?» que valen por «de todo»
# (solo con la ambigüedad pendiente; «todo bien» o «todo listo» no cuentan).
_DE_TODO_RESPUESTA = re.compile(
    r"\b(?:en general|de toda la casa|toda la casa|de la casa|la casa completa|casa entera|completa|completo|"
    r"entera|entero|de todo|todo(?! (?:bien|listo|claro|ok|perfecto|correcto)))\b")


def _de_todo_respuesta(texto: str) -> bool:
    norm = vd.norm(texto)
    return bool(_DE_TODO.search(norm) or _DE_TODO_RESPUESTA.search(norm)) and "?" not in (texto or "") \
        and not pide_precio(norm)


_RELLENO_MEDIDA = re.compile(r"\b(?:mide|miden|medida|son|es|como|unos|unas|aprox\w*|mas|menos|o|metros?|"
                             r"cuadrados?|mts?2?|m2|de|mas o menos|en total|mas bien|bueno|pues|y|el|la|total|"
                             r"area|todo|seria|serian|creo|que|al rededor|alrededor|cerca|casi)\b")


# N49 (5): en las preguntas, el nombre corto del trabajo («la ventana en
# PVC», «el closet»), nunca el del catálogo («Instalación/cambio de …»).
_PREFIJO_CATALOGO = re.compile(r"^(?:instalaci[oó]n\s*/\s*cambio de|instalaci[oó]n o cambio de|instalaci[oó]n de|"
                               r"cambio de|suministro e instalaci[oó]n de|fabricaci[oó]n de)\s+")
NOMBRES_CORTOS = {"closets y muebles a medida": "el closet", "closets": "el closet"}


def nombre_corto(nombre: str) -> str:
    from . import estimado_referencial as er
    sin_articulo = re.sub(r"^(?:el|la|los|las)\s+", "", (nombre or "").strip())
    if sin_articulo.lower() in NOMBRES_CORTOS:
        return NOMBRES_CORTOS[sin_articulo.lower()]
    corto = _PREFIJO_CATALOGO.sub("", sin_articulo)
    if corto == sin_articulo:
        return nombre
    if re.match(r"(?:lava|pasa)manos\b", corto):
        return f"el {corto}"  # singular terminado en s
    return er._nombre_con_articulo(corto)


def _nombre_trabajo(servicio_: dict) -> str:
    from . import estimado_referencial as er
    return nombre_corto(er._nombre_ficha(servicio_))


def _pregunta_medida_de(trabajo: str) -> str:
    """N49 (5): «¿Más o menos cuánto miden los muros…?» con plural."""
    verbo = "miden" if re.match(r"(?:los|las)\s", trabajo or "") else "mide"
    return PREGUNTA_MEDIDA_DE.replace("cuánto mide ", f"cuánto {verbo} ").format(trabajo=trabajo)


def _trabajo_a_medir(servicio_: dict) -> str:
    """N47 (4): «lo que quieres pintar» para la pintura; si no, el nombre."""
    if "pintura" in str(servicio_.get("clave") or "") and not servicio_.get("lineal"):
        return "lo que quieres pintar"
    return _nombre_trabajo(servicio_)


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
    # N43 (C): si la pregunta nombra dos trabajos, no es de uno solo y la
    # medida queda ambigua.
    nombrados = _nombrados_en(pregunta, servicios)
    return nombrados[0] if len(nombrados) == 1 else None


# N48 (1b): la raíz solo vale para estos pares verbo–sustantivo; lo demás
# necesita la palabra entera (o su singular). «zapatos» no es «zapatas»,
# «lavadora» no es «lavamanos». Sin verbos genéricos (instalar, cambiar…).
FAMILIAS_VERBO = (
    ("pintar", "pintura", "pinturas", "pinte", "pinten", "pintado", "pintada", "pintamos", "pintemos"),
    ("enchapar", "enchape", "enchapes", "enchapado", "enchapada", "enchapen"),
    ("estucar", "estuco", "estucado", "estucada", "estuquen"),
    ("repellar", "repello", "repellado", "repellada"),
    ("impermeabilizar", "impermeabilizacion", "impermeabilizado", "impermeabilizada"),
    ("demoler", "demolicion", "demolido", "demolida"),
    ("remodelar", "remodelacion", "remodelado", "remodelada"),
    ("techar", "techo", "techos", "techado"),
    ("embaldosar", "baldosa", "baldosas"),
    ("enmallar", "malla", "mallas"),
    ("cercar", "cerca", "cercas", "cerramiento"),
)
_GENERICAS_NOMBRADOS = frozenset({"instalacion", "instalar", "cambio", "cambiar", "arreglo", "arreglar",
                                  "reparacion", "reparar", "trabajo", "servicio", "obra", "nuevo", "nueva",
                                  "para", "con", "del", "los", "las", "una", "uno"})


def _formas(palabra: str) -> set:
    formas = {palabra}
    for corte in ("es", "s"):
        if palabra.endswith(corte) and len(palabra) - len(corte) > 3:
            formas.add(palabra[:-len(corte)])
    for familia in FAMILIAS_VERBO:
        if palabra in familia:
            formas |= set(familia)
    return formas


def _nombrados_en(texto: str, servicios: list) -> list:
    """N43 (C), N48 (1b): los trabajos que nombra el texto: por palabra entera
    o su singular («el enchape, ¿cuántos…?») y por los pares verbo–sustantivo
    de FAMILIAS_VERBO («pintar» = «pintura»). Nunca por cuatro letras sueltas."""
    del_texto = set()
    for p in re.findall(r"\w+", vd.norm(texto or "")):
        if len(p) > 3 and p not in _GENERICAS_NOMBRADOS:
            del_texto |= _formas(p)
    return [s for s in servicios
            if any(len(p) > 3 and p not in _GENERICAS_NOMBRADOS and _formas(p) & del_texto
                   for p in re.findall(r"\w+", vd.norm(f"{s['clave']} {_nombre_trabajo(s)}")))]


def _retira_medidas(estado: dict, crudo: str) -> list:
    """N43 (A): «no sé las medidas la verdad» con trabajos ya medidos: el
    cliente retira la medida que dio. Los trabajos afectados: los que nombra
    («no sé la medida del enchape») o, si no nombra ninguno, todos los medidos.
    [] si el mensaje no es eso."""
    from .rules import regex_validators as rv
    if not crudo or not rv.es_no_se(crudo) or not _HABLA_DE_MEDIDA.search(rv.normalizar(crudo)):
        return []
    medidos = [s for s in estado["servicios"] if ce.sabido(s.get("medida"))
               and (s["medida"].get("valor") or {}).get("valor")]
    if not medidos:
        return []
    return _nombrados_en(crudo, medidos) or medidos


def _quitar_medidas(sesion, estado: dict, servicios: list, evidencia: str) -> None:
    """N43 (A): los trabajos quedan «por medir en la visita» en la ficha y en
    la solicitud (nombre sin «de unos X m²», área pendiente); si ya no queda
    ningún trabajo medido, tampoco el «Área» del resumen. La nota de una
    medida sin asignar que ya existía se conserva; no se crea otra."""
    for s in servicios:
        s["medida"] = ce.campo({"valor": None, "unidad": None, "pendiente_visita": True}, ce.DICHO, evidencia[:80])
        for entrada in getattr(sesion, "servicios_acumulados", None) or []:
            if entrada.get("conductor_clave") != s["clave"] and not (
                    s.get("flujo_id") and entrada.get("servicio_id") == s["flujo_id"]):
                continue
            nombre = ce.texto_servicio(s)
            if entrada.get("personalizado"):
                entrada["nombre"] = nombre[:1].upper() + nombre[1:]
                entrada["descripcion_cliente"] = nombre
            entrada["area_o_longitud"] = None
            entrada["area_pendiente"] = True
    quedan = [s for s in estado["servicios"] if ce.sabido(s.get("medida"))
              and (s["medida"].get("valor") or {}).get("valor")]
    if not quedan:
        datos = getattr(sesion, "datos", None)
        if isinstance(datos, dict):
            datos.pop("area_m2", None)
        idea = dict(getattr(sesion, "idea_aplicada", None) or {})
        if idea.pop("area", None) is not None:
            sesion.idea_aplicada = idea
    estado["medida_ambigua"] = None
    estado["medida_sin_asignar"] = None
    estado["estimado_total"] = None


_PIDE_RESUMEN = re.compile(r"\b(?:muestra|muestrame|mostrar|mostrame|ver|veo|repite|repiteme|ensena|ensename|"
                           r"vuelve a mostrar|otra vez)\w*\b.*\b(?:datos|resumen|solicitud)\b")


def _medida_retirada_en_datos(sesion, capa: dict, estado: dict, paso: str, crudo: str) -> Optional[dict]:
    """N43 (A): en la toma de datos (también en el resumen) el cliente dice que
    no sabe las medidas que dio: quedan por medir en la visita y, en el paso
    del resumen, el resumen se vuelve a mostrar con el formato de siempre."""
    retirar = _retira_medidas(estado, crudo)
    if not retirar:
        return None
    _quitar_medidas(sesion, estado, retirar, crudo)
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "medida_retirada", paso or "", campos=["medida"])
    if paso == "resumen":
        from .rules.conversation_manager import ConversationManager
        texto_paso = ConversationManager()._texto_resumen(sesion)
        _, opciones_paso, selector = _paso_vigente(sesion)
    else:
        texto_paso, opciones_paso, selector = _paso_vigente(sesion)
    texto = re.sub(r"\bde el\b", "del", cfg.MEDIDA_RETIRADA.format(trabajos=_lista([_nombre_trabajo(s) for s in retirar])))
    return {"respuesta": f"{texto}\n\n{texto_paso}" if paso == "resumen" else f"{texto} {texto_paso or ''}".strip(),
            "options": opciones_paso, "selector": selector}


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
        pregunta = _pregunta_medida_de(_nombre_trabajo(otro))
        estado["pendiente"] = {"campo": "medida", "texto": pregunta, "retomas": 0, "servicio": otro["clave"]}
        texto += " " + pregunta
    elif not faltan and not vd.misma_pregunta(vd.norm(cfg.PREGUNTA_SEGUIR),
                                              vd.pregunta_final(capa.get("ultima") or "")):
        texto += " " + cfg.PREGUNTA_SEGUIR
        botones = _ofrecer(estado)
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "medida_ambigua", "asignada", campos=["medida"])
    return {"respuesta": texto, "options": botones, "selector": None}


def _asignar_a_todos(sesion, capa: dict, estado: dict, servicios: list, m2: float, evidencia: str) -> dict:
    """N36 (Parte 3): «de todo», «en total»: la misma medida para cada trabajo."""
    for s in servicios:
        s["medida"] = ce.campo({"valor": float(m2), "unidad": "m2"}, ce.DICHO, evidencia[:80])
    estado["medida_ambigua"] = None
    estado["medida_sin_asignar"] = None
    estado["pendiente"] = None
    ce.espejo_idea(sesion, estado)
    texto, botones = ANOTADA_TODOS.format(m2=_m2_txt(m2), trabajos=_lista([_nombre_trabajo(s) for s in servicios])), None
    if not vd.faltan_minimos(estado):
        texto += " " + cfg.PREGUNTA_SEGUIR
        botones = _ofrecer(estado)
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "medida_ambigua", "todos", campos=["medida"])
    return {"respuesta": texto, "options": botones, "selector": None}


def _ubicar_medida(sesion, capa: dict, estado: dict, m2: float, crudo: str) -> Optional[dict]:
    """N36 (Parte 3): dónde va una medida que no nombra su trabajo. Sin
    trabajos por m²: queda pendiente (medida_sin_asignar). Uno: la recibe.
    Varios: «de todo» / «en total» los cubre a todos; si la última pregunta
    era de uno, va a ese; si no, «¿Esos X m² son de A o de B?» (una vez)."""
    servicios = _servicios_m2(estado)
    pendiente = estado.get("medida_ambigua") or {}
    if pendiente.get("valor") and len(_candidatos_ambigua(estado)) > 1 and not _DE_TODO.search(vd.norm(crudo)):
        # N39: otra medida suelta con la ambigüedad pendiente: tampoco dice de
        # cuál es; se actualiza y se pregunta otra vez (nunca se asigna sola).
        estado["medida_ambigua"] = {**pendiente, "valor": float(m2), "evidencia": crudo[:80], "veces": 1,
                                    "repregunta": False}  # una medida nueva: se cuenta de nuevo
        _guardar(sesion, capa, estado)
        traza_turno.marcar_decision(1, "medida_ambigua", "pregunta", campos=["medida"])
        return _pregunta_ambigua(estado, _candidatos_ambigua(estado), m2)
    if not servicios:
        if estado["servicios"]:
            return None  # trabajos por unidad o lineales: no es una medida en m² de ellos
        estado["medida_sin_asignar"] = {"valor": float(m2), "evidencia": crudo[:80]}
        estado["pendiente"] = None
        _guardar(sesion, capa, estado)
        traza_turno.marcar_decision(1, "medida_ambigua", "sin_servicio", campos=["medida"])
        return {"respuesta": MEDIDA_SIN_SERVICIO.format(m2=_m2_txt(m2)), "options": None, "selector": None}
    # N37: un área «por medir en la visita» también puede recibir la medida.
    sin_medida = [s for s in servicios if not (ce.sabido(s.get("medida")) and s["medida"]["valor"].get("valor"))]
    if len(servicios) == 1:
        if ce.sabido(servicios[0].get("medida")) and servicios[0]["medida"]["valor"].get("valor"):
            return None  # ya tenía medida: lo atiende la corrección
        return _asignar_medida(sesion, capa, estado, servicios[0], m2, crudo)
    if _DE_TODO.search(vd.norm(crudo)):
        return _asignar_a_todos(sesion, capa, estado, servicios, m2, crudo)
    if not sin_medida:
        return None
    if len(sin_medida) == 1 and len(servicios) > 1 and not estado.get("medida_sin_asignar"):
        destino = _servicio_de_la_pregunta(estado, capa, servicios)
        if destino is not None:
            return _asignar_medida(sesion, capa, estado, destino, m2, crudo)
    return _preguntar_de_cual(sesion, capa, estado, servicios, m2, crudo)


def _preguntar_de_cual(sesion, capa: dict, estado: dict, servicios: list, m2: float, crudo: str) -> dict:
    destino = _servicio_de_la_pregunta(estado, capa, servicios)
    if destino is not None:
        return _asignar_medida(sesion, capa, estado, destino, m2, crudo)
    # N39: sin respuesta explícita la medida nunca se asigna sola (antes, la
    # segunda vez iba al primer trabajo sin medida).
    estado["medida_ambigua"] = {"valor": m2, "evidencia": crudo[:80], "candidatos": [s["clave"] for s in servicios],
                                "veces": 1}
    estado["medida_sin_asignar"] = None
    estado["ambigua_preguntada"] = True
    estado["pendiente"] = None
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "medida_ambigua", "pregunta", campos=["medida"])
    return _pregunta_ambigua(estado, servicios, m2)


def _candidatos_ambigua(estado: dict) -> list:
    """N39: los trabajos entre los que se preguntó «¿Esos X m² son de A o de
    B?» (los de ese momento; un trabajo agregado después no es candidato)."""
    servicios = _servicios_m2(estado)
    claves = (estado.get("medida_ambigua") or {}).get("candidatos")
    if not claves:
        return servicios
    elegidos = [s for s in servicios if s["clave"] in claves]
    return elegidos if len(elegidos) >= 2 else servicios


MAX_VECES_AMBIGUA = 2  # N39 (tope): tras la segunda pregunta sin respuesta, nota «por medir»


def _veces(pendiente: dict) -> int:
    """Cuántas veces se le mostró al cliente «¿Esos X m² son de A o de B?»."""
    return int(pendiente.get("veces") or 1)


def _ambigua_agotada(pendiente: dict) -> bool:
    return _veces(pendiente) >= MAX_VECES_AMBIGUA


def _ambigua_abierta(estado: dict) -> bool:
    """N39: ¿hay una medida ambigua pendiente entre dos o más trabajos?"""
    return bool((estado.get("medida_ambigua") or {}).get("valor")) and len(_candidatos_ambigua(estado)) > 1


def _pregunta_ambigua(estado: dict, candidatos: list, m2, todo: bool = True) -> dict:
    """«¿Esos X m² son de A o de B?» con un botón por trabajo (y «De todo»)."""
    nombres = [_nombre_trabajo(s) for s in candidatos]
    opciones = ", ".join(f"de {n}" for n in nombres[:-1]) + f" o de {nombres[-1]}"
    opciones = re.sub(r"\bde el\b", "del", opciones)  # N30: «del enchape de cerámica»
    botones = [{"label": (n[:1].upper() + n[1:])[:40], "value": f"{SENT_MEDIDA_DE}{estado['servicios'].index(s)}"}
               for n, s in zip(nombres, candidatos)]
    if todo:
        botones.append({"label": "De todo", "value": SENT_MEDIDA_TODO})
    return {"respuesta": PREGUNTA_AMBIGUA.format(m2=_m2_txt(m2), opciones=opciones),
            "options": botones, "selector": None}


def _forma_ambigua(estado: dict, pregunta: dict, m2) -> dict:
    """N39: si el turno anterior ya preguntó así, la otra forma («Y los X m² que
    me dijiste, ¿son…?»), para no repetir el mismo texto dos veces seguidas (I2)."""
    anterior = next((h.get("texto") or "" for h in reversed(estado.get("historial") or [])
                     if h.get("rol") == "asistente"), "")
    if not vd.misma_pregunta(vd.pregunta_final(anterior), vd.norm(pregunta["respuesta"])):
        return pregunta
    opciones = pregunta["respuesta"].split(" son ", 1)[1].rstrip("?")
    return {**pregunta, "respuesta": PREGUNTA_AMBIGUA_OTRA.format(m2=_m2_txt(m2), opciones=opciones)}


def _no_responde_ambigua(estado: dict, texto: str, candidatos: list) -> bool:
    """N39: ¿el mensaje NO es una respuesta a «¿Esos X m² son de A o de B?»?
    Una pregunta (precio, «cuánto…», «a cómo», «¿lo hacen?») o un mensaje que
    nombra o agrega trabajos que no son candidatos."""
    from . import respuesta_servicios as rs
    from .rules import regex_validators as rv
    norm = rv.normalizar(texto)
    if "?" in texto or "¿" in texto or pide_precio(norm) or cd.es_pregunta(texto) \
            or rs.es_pregunta_de_servicio(texto):
        return True
    claves = {s["clave"] for s in candidatos}
    try:
        menciones = rs.servicios_mencionados(texto, estado)
    except Exception:  # noqa: BLE001 — la detección nunca rompe el turno
        menciones = []
    return any(m.clave_ficha not in claves for m in menciones)


def _no_sabe_ambigua(sesion, capa: dict, estado: dict, pendiente: dict) -> dict:
    """N39: «no sé» a la primera pregunta de cuál es la medida: queda como nota
    para el equipo (observaciones y resumen) y las áreas, por medir."""
    from . import meta_intencion
    estado["medida_ambigua"] = None
    _guardar_nota_medida(estado, pendiente["valor"])
    _marcar_medidas_pendientes(sesion, estado)
    texto = f"{meta_intencion.NO_SE_MEDIDAS_TEXTO} {cfg.MEDIDA_NOTA_CORTA.format(m2=_m2_txt(pendiente['valor']))}"
    texto, botones = _con_pregunta_siguiente(sesion, capa, estado, texto)
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "medida_ambigua", "nota_solicitud", campos=["medida"])
    return {"respuesta": texto, "options": botones, "selector": None}


def reabrir_ambigua(sesion, capa: dict, estado: dict, reply: str, opciones) -> Optional[tuple]:
    """N39: al final de un turno que no resolvió la medida ambigua (una pregunta
    de precio, servicios agregados…), el cierre vuelve a preguntarla en lugar
    de la pregunta del paso. (reply, opciones) o None si no aplica."""
    pendiente = estado.get("medida_ambigua") or {}
    candidatos = _candidatos_ambigua(estado)
    if not pendiente.get("valor") or len(candidatos) < 2 or getattr(sesion, "finalizada", False) \
            or getattr(sesion, "en_contacto", False) or getattr(sesion, "en_arbol", False):
        return None
    pregunta = _pregunta_ambigua(estado, candidatos, pendiente["valor"], todo=not pendiente.get("repregunta"))
    if pregunta["respuesta"] in (reply or "") or PREGUNTA_AMBIGUA_OTRA.split("{")[0] in (reply or ""):
        return None
    pregunta = _forma_ambigua(estado, pregunta, pendiente["valor"])  # I2
    texto = (reply or "").strip()
    final = vd.pregunta_final(texto)
    if final:
        del_paso = (vd.misma_pregunta(final, vd.norm(cfg.PREGUNTA_SEGUIR))
                    or vd.misma_pregunta(final, vd.norm(OTRA_COSA_O_SEGUIR))
                    or {"medida", "servicio", "cantidad"} & vd.campos_preguntados(final)
                    or "cuanto mide" in final or "que trabajo" in final)
        if not del_paso:
            return None  # otra pregunta (p. ej. «¿Quito…?»): no se pisa
        recortado = _sin_ultima_pregunta(texto)
        # N40: si el texto era solo la pregunta del paso («¿Seguimos con la
        # cotización?»), no queda nada de ella delante de la ambigua.
        texto = "" if recortado == texto else recortado
        texto = re.sub(r"\s*Si no lo sabes, lo medimos en la visita\.?\s*$", "", texto).strip()
        if vd.pregunta_final(texto):
            texto = _sin_ultima_pregunta(texto)
    texto = f"{texto} {pregunta['respuesta']}".strip()
    estado["pendiente"] = None  # la pregunta abierta es la de la medida ambigua
    estado["medida_ambigua"] = {**pendiente, "veces": _veces(pendiente) + 1}
    traza_turno.marcar_decision(1, "medida_ambigua", "repregunta_cierre", campos=["medida"])
    return texto, pregunta["options"]


# N51 (B8): «para la pintura son unos 20m2 y para el enchape unos 10m2»: cada
# tramo con su número en m² y la palabra de su trabajo.
_TRAMO_MEDIDA = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:m2|m²|mts2|metros cuadrados|metros|mts|m)\b")
_SEPARA_TRAMOS = re.compile(r"\s*(?:;|,|\by\s+(?=(?:para|el|la|lo|los|las|en)\b)|\by\s+(?=\d))\s*")


def medidas_por_trabajo(estado: dict, crudo: str) -> list:
    """N51 (B8): [(servicio, m2)] cuando el mensaje trae 2+ medidas, cada una
    con la palabra de un trabajo distinto de la ficha; [] si no."""
    from . import precio_servicio as ps
    from .rules import regex_validators as rv
    texto = rv.normalizar(crudo or "").replace("²", "2")
    if len(_TRAMO_MEDIDA.findall(texto)) < 2:
        return []
    servicios = [s for s in estado.get("servicios") or [] if ce.sabido(s.get("tipo"))]
    pares, usados = [], set()
    for tramo in _SEPARA_TRAMOS.split(texto):
        numeros = _TRAMO_MEDIDA.findall(tramo)
        palabras = _TRAMO_MEDIDA.sub(" ", tramo)
        if len(numeros) != 1:
            continue
        candidatos = [sv for sv in servicios if sv["clave"] not in usados
                      and ps.mismo_trabajo(palabras, f"{sv.get('clave') or ''} {_nombre_trabajo(sv)}")]
        if len(candidatos) != 1:
            continue
        valor = float(numeros[0].replace(",", "."))
        if 0 < valor <= 100000:
            pares.append((candidatos[0], valor))
            usados.add(candidatos[0]["clave"])
    return pares if len(pares) >= 2 else []


def _varias_medidas(sesion, capa: dict, estado: dict, crudo: str) -> Optional[dict]:
    """N51 (B8): cada medida a su trabajo y la pregunta siguiente."""
    pares = medidas_por_trabajo(estado, crudo)
    if not pares:
        return None
    for servicio_, m2 in pares:
        servicio_["medida"] = ce.campo({"valor": float(m2), "unidad": "m2"}, ce.DICHO, crudo[:80])
    estado["medida_ambigua"] = None
    estado["medida_sin_asignar"] = None
    estado["pendiente"] = None
    estado["estimado_total"] = None
    ce.espejo_idea(sesion, estado)
    partes = [f"{_m2_txt(m2)} m² para {_nombre_trabajo(sv)}" for sv, m2 in pares]
    texto = f"Listo, anoté {', '.join(partes[:-1])} y {partes[-1]}."
    traza_turno.marcar_decision(1, "varias_medidas", str(len(pares)), campos=["medida"])
    from . import conductor_memoria
    return conductor_memoria.siguiente(sesion, capa, estado, texto)


def _medida_ambigua(sesion, capa: dict, estado: dict, crudo: str) -> Optional[dict]:
    """N24: con 2+ trabajos por m² y una medida suelta: si la última pregunta
    era de un trabajo concreto, se le asigna a ese; si no, se pregunta UNA vez
    «¿Esos X m² son de A o de B?» con botones. Lo deciden las reglas."""
    if getattr(sesion, "en_arbol", False) or getattr(sesion, "en_contacto", False):
        return None
    varias = _varias_medidas(sesion, capa, estado, crudo)
    if varias is not None:
        return varias
    dato, _ = partir_mensaje(crudo)  # N37 (Parte 2): «30m2, y cuánto sale?»: primero el dato
    m2 = _medida_suelta(dato, pide_medida=(estado.get("pendiente") or {}).get("campo") == "medida")
    if m2 is None or not 1 <= m2 <= 100000:
        return None
    # N36 (Parte 3): también sin trabajos (queda pendiente) y con uno solo.
    return _con_pregunta_contenida(sesion, capa, estado, crudo, _ubicar_medida(sesion, capa, estado, m2, dato))


def _resolver_medida_ambigua(sesion, capa: dict, estado: dict, crudo: str) -> Optional[dict]:
    """La respuesta a «¿Esos X m² son de A o de B?». N39: SOLO la resuelve una
    respuesta explícita: el botón, el nombre de uno de los trabajos candidatos,
    «de todo / en total / los dos» o «no sé». Una pregunta (precio, «cuánto»,
    «a cómo») o un mensaje que nombra o agrega trabajos que no son candidatos
    NO es respuesta: la ambigüedad sigue pendiente, el turno se atiende como
    siempre (None) y despues() vuelve a preguntarla al cierre. En la segunda
    pregunta (al avanzar, «repregunta»), seguir o cualquier otro texto la deja
    como nota (N31)."""
    from .rules import regex_validators as rv
    pendiente = estado.get("medida_ambigua") or {}
    valor = pendiente.get("valor")
    candidatos = _candidatos_ambigua(estado)
    if crudo.startswith(SENT_MEDIDA_DE):
        try:
            elegido = estado["servicios"][int(crudo[len(SENT_MEDIDA_DE):])]
        except (ValueError, IndexError):
            elegido = None
        if elegido is None or not valor:
            estado["medida_ambigua"] = None
            _guardar(sesion, capa, estado)
            return None
        return _anotar_elegida(sesion, capa, estado, pendiente, elegido, crudo)
    if not pendiente:
        return None
    if not valor:
        estado["medida_ambigua"] = None
        _guardar(sesion, capa, estado)
        return None
    if crudo == SENT_MEDIDA_TODO and len(candidatos) > 1:
        return _anotar_todos(sesion, capa, estado, pendiente, candidatos, crudo)
    if crudo.startswith("__"):
        if crudo == cfg.SENT_SEGUIR_SI and pendiente.get("repregunta"):
            return _medida_como_nota(sesion, capa, estado, pendiente, crudo)
        return None
    dato, pregunta = partir_mensaje(crudo)
    texto = dato if pregunta is not None else crudo
    if rv.es_no_se(texto):
        if pendiente.get("repregunta"):
            return _medida_como_nota(sesion, capa, estado, pendiente, texto)
        return _con_pregunta_contenida(sesion, capa, estado, crudo, _no_sabe_ambigua(sesion, capa, estado, pendiente))
    if len(candidatos) > 1 and _de_todo_respuesta(texto):
        # N40: «De la casa en general», «toda la casa», «entera»: de todos.
        return _con_pregunta_contenida(sesion, capa, estado, crudo,
                                       _anotar_todos(sesion, capa, estado, pendiente, candidatos, crudo))
    no_responde = _no_responde_ambigua(estado, texto, candidatos)
    if no_responde and (pendiente.get("repregunta") or _ambigua_agotada(pendiente)):
        # N39 (tope): ya se preguntó dos veces y el cliente sigue sin responder
        # (sigue, pregunta otra cosa o cambia de tema): nota «por medir».
        return _medida_como_nota(sesion, capa, estado, pendiente, crudo)
    if no_responde:
        # N39: no es respuesta: sigue pendiente (despues la vuelve a preguntar).
        traza_turno.marcar_decision(1, "medida_ambigua", "sigue_pendiente", campos=[])
        _guardar(sesion, capa, estado)
        return None
    if _DE_TODO.search(vd.norm(texto)) and len(candidatos) > 1:
        return _con_pregunta_contenida(sesion, capa, estado, crudo,
                                       _anotar_todos(sesion, capa, estado, pendiente, candidatos, crudo))
    palabras = set(vd.norm(texto).split())
    nombrados = [s for s in candidatos if any(len(p) > 3 and p in palabras for p in s["clave"].split())]
    # N36: también por el detector de servicios («pintar y enchapar»).
    from . import servicios_reglas as sr
    ids = {d["id"] for d in sr.detectar(texto, exigir_pedido=False)}
    nombrados += [s for s in candidatos if s.get("canonico") in ids and s not in nombrados]
    if len(nombrados) > 1:
        return _con_pregunta_contenida(sesion, capa, estado, crudo,
                                       _anotar_todos(sesion, capa, estado, pendiente, nombrados, crudo))
    if len(nombrados) == 1:
        return _con_pregunta_contenida(sesion, capa, estado, crudo,
                                       _anotar_elegida(sesion, capa, estado, pendiente, nombrados[0], crudo))
    if pendiente.get("repregunta") or _ambigua_agotada(pendiente):
        return _medida_como_nota(sesion, capa, estado, pendiente, crudo)  # N31/N39: la segunda vez, nota
    # N39: cualquier otro texto tampoco la resuelve: sigue pendiente.
    traza_turno.marcar_decision(1, "medida_ambigua", "sigue_pendiente", campos=[])
    _guardar(sesion, capa, estado)
    return None


def _anotar_todos(sesion, capa: dict, estado: dict, pendiente: dict, servicios: list, crudo: str) -> dict:
    resultado = _asignar_a_todos(sesion, capa, estado, servicios, pendiente["valor"],
                                 pendiente.get("evidencia") or crudo)  # N36
    if pendiente.get("repregunta"):
        avance = _avanzar(sesion, capa, estado)
        return {**avance, "respuesta": resultado["respuesta"].replace(" " + cfg.PREGUNTA_SEGUIR, "")
                + " " + avance["respuesta"]}
    return resultado


def _anotar_elegida(sesion, capa: dict, estado: dict, pendiente: dict, elegido: dict, crudo: str) -> dict:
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
    estado["medida_mencionada"] = float(valor)  # N39: «Área: por medir en la visita (el cliente mencionó…)»


def _medida_como_nota(sesion, capa: dict, estado: dict, pendiente: dict, crudo: str) -> Optional[dict]:
    """N31 (Parte 1): segunda vez sin responder a quién es la medida: queda como
    nota de la solicitud. Si quiere seguir, sigue; con «no sé», se le dice.
    N39: es también el tope contra el bucle: la medida ambigua deja de estar
    pendiente, las áreas quedan «por medir» y, si el cliente preguntó otra cosa,
    el turno la atiende y despues avisa de la nota antes de la pregunta final."""
    from .rules import regex_validators as rv
    estado["medida_ambigua"] = None
    _guardar_nota_medida(estado, pendiente["valor"])
    traza_turno.marcar_decision(1, "medida_ambigua", "nota_solicitud", campos=["medida"])
    norm = vd.norm(crudo)
    texto = cfg.MEDIDA_COMO_NOTA.format(m2=_m2_txt(pendiente["valor"]))
    if es_avance(norm) or crudo == cfg.SENT_SEGUIR_SI or rv.es_no_se(crudo):
        _guardar(sesion, capa, estado)  # N39: iniciar_fase_datos relee el estado guardado
        resultado = _avanzar(sesion, capa, estado)
        return {**resultado, "respuesta": texto + " " + resultado["respuesta"]}
    _marcar_medidas_pendientes(sesion, estado)
    estado["aviso_nota_medida"] = pendiente["valor"]
    _guardar(sesion, capa, estado)
    return None


def _repreguntar_medida(sesion, capa: dict, estado: dict) -> Optional[dict]:
    """N31 (Parte 1): antes de los datos, la medida sin asignar se pregunta UNA
    vez más («¿Esos X m² son de A o de B?»)."""
    pendiente = estado.get("medida_sin_asignar") or {}
    servicios = _servicios_m2(estado)
    if not pendiente.get("valor") or getattr(sesion, "en_contacto", False):
        return None
    if len(servicios) == 1 and not ce.sabido(servicios[0].get("medida")):
        # N36: un solo trabajo por m²: recibe la medida pendiente.
        servicios[0]["medida"] = ce.campo({"valor": float(pendiente["valor"]), "unidad": "m2"}, ce.DICHO,
                                          str(pendiente.get("evidencia") or "")[:80])
        estado["medida_sin_asignar"] = None
        ce.espejo_idea(sesion, estado)
        return None
    if len(servicios) < 2:
        estado["medida_sin_asignar"] = None
        return None
    estado["medida_sin_asignar"] = None
    estado["medida_ambigua"] = {"valor": pendiente["valor"], "evidencia": pendiente.get("evidencia") or "",
                                "repregunta": True, "candidatos": [s["clave"] for s in servicios],
                                "veces": MAX_VECES_AMBIGUA}  # N31: ya se preguntó una vez antes
    estado["pendiente"] = None
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "medida_ambigua", "repregunta", campos=["medida"])
    return _pregunta_ambigua(estado, servicios, pendiente["valor"], todo=False)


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
    from . import conductor_memoria
    metal = conductor_memoria.anotar_pintura_de_metal(estado, crudo)  # N45 (8): «pintar una reja»
    salida["libres"] = _libres_pedidos(estado, crudo, norm)  # N37 (Parte 3): «y unas rejas»
    if metal is not None:
        salida["nuevos"].append(metal)
        ce.espejo_idea(sesion, estado)
        _guardar(sesion, capa, estado)
    detectados = sr.detectar(crudo)
    if not detectados and not salida["libres"]:
        repetido = _libre_repetido(sesion, capa, estado, crudo)  # N40: «no, quiero poner unas rejas»
        if repetido is not None:
            salida.update(regla="servicio_repetido", respuesta=repetido)
            return salida
    if not detectados:
        if salida["libres"]:
            ce.espejo_idea(sesion, estado)
            _guardar(sesion, capa, estado)
        return _pregunta_de_servicios_en_exploracion(sesion, capa, estado, crudo, salida)  # N36 (Parte 6)
    turno = estado.get("turnos")
    con_m2 = [d for d in detectados if d.get("m2")]
    if len(detectados) >= 2 and len(con_m2) == 1 and con_m2[0] is detectados[-1]             and len(re.findall(r"\d+(?:[.,]\d+)?\s*(?:m2|m²|mts?2?|metros?)", crudo.lower())) == 1:
        # N36 (Parte 3): «pintar y enchapar 30m2»: los m² van al final de la
        # lista; no se sabe si son del último o de todos: se pregunta.
        con_m2[0]["m2"] = None
    for det in detectados:
        servicio_, es_nuevo = sr.agregar(estado, det, crudo[:80])
        salida["nuevos" if es_nuevo else "repetidos"].append(servicio_)
        if det.get("m2"):
            sr.asignar_m2(servicio_, det["m2"], crudo[:80])
            salida["m2"] = True
    if salida["nuevos"]:
        estado["servicio_por_regla"] = turno
        conductor_memoria.nota_reparacion(estado, salida["nuevos"], crudo)  # N45 (8): «reparar un sanitario»
        conductor_memoria.cantidad_del_pedido(estado, salida["nuevos"], crudo)  # N45 (2c): «cambiar 3 puertas»
        if estado.get("estimado"):
            estado["estimado"] = dict(estado["estimado"], nuevo_servicio=True)
    if salida["m2"]:
        estado["medida_por_regla"] = turno
        estado["estimado_total"] = None
    ce.espejo_idea(sesion, estado)
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "servicios_por_reglas", "detectados",
                                campos=["servicio"] + (["medida"] if salida["m2"] else []))
    varias = _varias_medidas(sesion, capa, estado, crudo)
    if varias is not None:
        salida.update(regla="varias_medidas", respuesta=varias)  # N51 (B8)
        return salida
    medida = _medida_por_ubicar(estado, crudo, salida)
    if medida is not None:
        # N36 (Parte 3): la medida llegó antes que los servicios (pendiente) o
        # en el mismo mensaje sin decir de cuál: un trabajo la recibe; varios,
        # «de todo» o la pregunta de cuál.
        respuesta = _ubicar_medida(sesion, capa, estado, medida, crudo)
        if respuesta is not None:
            salida.update(regla="medida_ambigua", respuesta=respuesta)
            return salida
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
    return _pregunta_de_servicios_en_exploracion(sesion, capa, estado, crudo, salida)  # N36 (Parte 6)


def _con_pregunta_siguiente(sesion, capa: dict, estado: dict, texto: str) -> tuple:
    """(texto, botones): la respuesta y la pregunta siguiente de las reglas (el
    dato que falta, con el trabajo si hay varios, o «¿Seguimos…?»)."""
    if _ambigua_abierta(estado):
        # N39: con la medida ambigua pendiente, la pregunta del cierre es esa
        # (la pone despues/reabrir_ambigua); no se pregunta la medida de uno
        # ni se cuenta como medida repetida.
        return texto, None
    botones, accion, campo = None, "responder", None
    faltan = vd.faltan_minimos(estado)
    if faltan:
        campo, accion = faltan[0], "preguntar_dato"
        pregunta = _pregunta_de(estado, campo)
        estado["pendiente"] = {"campo": campo, "texto": pregunta, "retomas": 0}
        objetivo = next((s for s in estado["servicios"] if not s.get("libre")
                         and not (ce.sabido(s.get("medida")) or ce.sabido(s.get("cantidad")))), None)
        if campo == "medida" and _por_unidad(objetivo if objetivo is not None else ce.servicio_actual(estado)):
            # N45 (2c): por unidad, la cantidad (nunca la medida).
            from . import conductor_memoria
            destino = objetivo if objetivo is not None else ce.servicio_actual(estado)
            campo = "cantidad"
            pregunta = conductor_memoria.pregunta_cantidad(destino)
            estado["pendiente"] = {"campo": campo, "texto": pregunta, "retomas": 0, "servicio": destino["clave"]}
            objetivo = None
        if campo == "medida" and objetivo is not None and len(estado["servicios"]) >= 2:
            # Con varios trabajos, la pregunta dice de cuál (el mesón, con su botón «No sé»).
            pregunta = PREGUNTA_MEDIDA_MESON if es_meson(objetivo) else \
                _pregunta_medida_de(_trabajo_a_medir(objetivo))  # N47: «lo que quieres pintar»
            estado["pendiente"] = {"campo": campo, "texto": pregunta, "retomas": 0, "servicio": objetivo["clave"]}
        from . import conductor_memoria as _cmem
        if pregunta.endswith(_cmem.PREGUNTA_PAQUETE) and "por paquete" in texto:
            pregunta = _cmem.PREGUNTA_PAQUETE  # N46 (2g): el rango ya está en la respuesta: no se repite
        texto = f"{texto} {pregunta}".strip()
        botones = [dict(BOTON_NO_SE)] if pregunta == PREGUNTA_MEDIDA_MESON else None
        from . import conductor_memoria
        if pregunta.endswith(conductor_memoria.PREGUNTA_PAQUETE):
            botones = [dict(b) for b in conductor_memoria.BOTONES_PAQUETE]  # N46 (2g)
    texto, botones = _paso_siguiente(sesion, capa, estado, texto, botones, accion, campo)
    if campo:
        # Si las reglas quitaron la pregunta (área por medir), no queda su cola
        # suelta («Si no lo sabes, lo medimos en la visita.»).
        cola = pregunta.split("?", 1)[1].strip() if "?" in pregunta else ""
        if cola and pregunta.split("?", 1)[0] not in texto and cola in texto:
            texto = re.sub(r"\s{2,}", " ", texto.replace(cola, "")).strip()
    return texto, botones


def _marcar_precio(estado: dict) -> None:
    estado["ultimo_tema"] = {"tema": "precio", "turno": estado.get("turnos")}


def _tema_anterior_precio(estado: dict) -> bool:
    tema = estado.get("ultimo_tema") or {}
    return tema.get("tema") == "precio" and int(tema.get("turno") or -9) >= int(estado.get("turnos") or 0) - 1


def _precio_nombrado(sesion, capa: dict, estado: dict, crudo: str, prefijo: str = "") -> Optional[dict]:
    """N37 (Parte 1): la pregunta de precio nombra uno o varios servicios (o
    «eso»): el precio de ESOS servicios (precio_servicio) y la pregunta
    siguiente. None si no nombra ninguno (se sigue como antes)."""
    from . import contacto_persona
    from . import meta_intencion
    from .rules import regex_validators as rv
    dato, pregunta = partir_mensaje(crudo)
    menciones = ps.menciones(pregunta or crudo, estado)
    if not menciones or contacto_persona.activo(capa):
        return None
    ps.anotar_medida(estado, menciones, crudo)  # N46: «son 10 metros» queda anotado
    anotado = _anotar_de_la_pregunta(estado, pregunta or crudo, crudo)  # N46b (2)
    if anotado is None:
        # N46b (3), c132: «¿cuánto cuestan 2 sanitarios?» con el sanitario ya
        # anotado: la cantidad queda guardada (no se vuelve a preguntar).
        from . import conductor_memoria
        conductor_memoria.cantidad_del_pedido(estado, list(estado["servicios"]), crudo)
    texto = ps.texto(estado, menciones, medida_en_pregunta_de_precio(crudo), crudo)
    if anotado is not None and ps.SIN_RANGO_MEDIDA in texto:
        # N46b (2): «cuánto cuestan 4 ventanas» (la familia, sin material):
        # el nombre suelto no trae rango; con el trabajo y la cantidad ya en la
        # ficha, el texto de la ficha (los rangos del 04 con la cantidad).
        parte, calculo = _texto_precio(estado)
        if calculo is not None:
            texto = parte
    if pregunta is not None and rv.es_no_se(dato):
        # N37 (Parte 2): «no lo sé, son muy caras?»: primero el dato (el área
        # queda por medir) y luego la pregunta.
        _marcar_medidas_pendientes(sesion, estado)
        prefijo = f"{prefijo} {meta_intencion.NO_SE_MEDIDAS_TEXTO}".strip()
    texto = f"{prefijo} {texto}".strip()
    _anotar_libres(estado, crudo, menciones)  # N38: «cuánto cuesta arreglar la canal»: la canal queda anotada
    _marcar_precio(estado)
    if "$" not in texto and "no tenemos un precio de referencia" in texto:
        # N47 (3c): goteras: sin fila del 04 (depende de la causa): seguir o una persona.
        return estimado_siempre.respuesta_sin_fila(sesion, capa, estado, texto)
    texto, botones = _con_pregunta_siguiente(sesion, capa, estado, texto)
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "precio", "precio_servicio", campos=[])
    return {"respuesta": texto, "options": botones, "selector": None}


_ARTICULO_UNO = r"\b(?:un|una)\s+(?:\w+\s+)?{raiz}\w*"


def _anotar_de_la_pregunta(estado: dict, texto: str, crudo: str) -> Optional[dict]:
    """N46b (2): «¿cuánto cuestan 4 ventanas?», «¿cuánto vale una puerta?»
    con la ficha vacía: la pregunta de precio nombra UN trabajo del catálogo;
    se anota con la cantidad del mensaje («un / una» en una pregunta de precio
    = 1) para dar el total y seguir con la pregunta siguiente (nunca «¿Qué
    trabajo quieres hacer?»). None si la ficha ya tiene trabajos o el mensaje
    nombra varios o ninguno."""
    from . import conductor_memoria
    from . import medidas_cliente as mc
    from . import servicios_reglas as sr
    if estado["servicios"]:
        return None
    detectados = sr.detectar(texto, exigir_pedido=False)
    if not detectados and re.search(r"\b\d{1,3}\s+[a-záéíóúñ]", texto, re.IGNORECASE):
        # «cuánto cuestan 4 ventanas»: sin verbo, «4 ventanas» parece la
        # descripción del lugar («dos baños»); en una pregunta de precio es lo
        # que se cotiza. Se busca sin el número; la cantidad se lee abajo.
        detectados = sr.detectar(re.sub(r"\b\d{1,3}\s+", "", texto), exigir_pedido=False)
    if len(detectados) != 1:
        return None
    servicio_, _ = sr.agregar(estado, detectados[0], crudo[:80])
    if detectados[0].get("m2"):
        sr.asignar_m2(servicio_, detectados[0]["m2"], crudo[:80])
        estado["medida_por_regla"] = estado.get("turnos")
    conductor_memoria.nota_reparacion(estado, [servicio_], crudo)
    conductor_memoria.cantidad_del_pedido(estado, [servicio_], crudo)
    if mc.unidad(servicio_) == "unidad" and not ce.sabido(servicio_.get("cantidad")):
        raiz = conductor_memoria._norm(conductor_memoria.plural(servicio_)).split(" ")[0][:5]
        if len(raiz) >= 4 and re.search(_ARTICULO_UNO.format(raiz=re.escape(raiz)), mc.normalizar(crudo)):
            servicio_["cantidad"] = ce.campo(1, ce.DICHO, crudo[:80])
            servicio_["por_unidad"] = True
            conductor_memoria._reconocer(estado, servicio_)
    estado["servicio_por_regla"] = estado.get("turnos")
    return servicio_


_SEPARA = re.compile(r"\s*(?:[,;]|\.\s|\bpero\b|\by\b)\s*")
_INICIO_PREGUNTA = re.compile(r"^(?:y|pero|antes|entonces|ademas|además|primero)\b[\s,]*", re.IGNORECASE)


def _es_pregunta_contenida(texto: str) -> bool:
    from . import respuesta_servicios as rs
    from .rules import regex_validators as rv
    return pide_precio(rv.normalizar(texto)) or rs.es_pregunta_de_servicio(texto)


def partir_mensaje(crudo: str) -> tuple:
    """N37 (Parte 2): (dato, pregunta) de «no lo sé, son muy caras?», «30m2, y
    cuánto sale?»: el dato va primero y la pregunta después. (crudo, None) si
    el mensaje no trae una pregunta detrás de otro contenido."""
    for m in _SEPARA.finditer(crudo or ""):
        izq, der = crudo[:m.start()].strip(" ,.;"), crudo[m.end():].strip()
        der = _INICIO_PREGUNTA.sub("", der).strip()
        if izq and der and not _es_pregunta_contenida(izq) and _es_pregunta_contenida(der):
            return izq, der
    return crudo, None


def _respuesta_contenida(estado: dict, pregunta: str) -> Optional[str]:
    """La respuesta (sin pregunta final) a la pregunta que venía detrás del
    dato: el precio (por servicio nombrado, por «eso» / «son caras?», o de la
    ficha) o la de servicios."""
    from .rules import regex_validators as rv
    norm = rv.normalizar(pregunta)
    if pide_precio(norm) and not _precio_de_otra_cosa(norm):
        menciones = ps.menciones(pregunta, estado)
        texto = ps.texto(estado, menciones) if menciones else _texto_precio(estado)[0]
        _marcar_precio(estado)
        return texto or estimado_siempre.texto_precio(estado, "")[0] or cfg.PRECIO_EN_DATOS_SIN_CIFRAS  # N47
    return _respuesta_de_servicios(estado, pregunta)


def insertar_antes_de_la_pregunta(texto: str, extra: str) -> str:
    """«A. ¿B?» + «C» = «A. C ¿B?»: la pregunta final queda al final."""
    texto, extra = (texto or "").strip(), (extra or "").strip()
    if not extra:
        return texto
    i = texto.rfind("¿")
    if i >= 0 and texto.endswith("?"):
        return f"{texto[:i].rstrip()} {extra} {texto[i:]}".strip()
    return f"{texto} {extra}".strip()


def _con_pregunta_contenida(sesion, capa: dict, estado: dict, crudo: str, resultado: Optional[dict]) -> Optional[dict]:
    """N37 (Parte 2): el dato ya se atendió (resultado); si el mensaje traía
    además una pregunta, su respuesta va antes de la pregunta final. Nunca se
    descarta la pregunta."""
    if resultado is None or not crudo or crudo.startswith("__"):
        return resultado
    _, pregunta = partir_mensaje(crudo)
    if pregunta is None:
        return resultado
    estado = ce.sincronizar(sesion, ce.de_capa(capa))
    extra = _respuesta_contenida(estado, pregunta)
    if not extra:
        return resultado
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "pregunta_contenida", "atendida", campos=[])
    return {**resultado, "respuesta": insertar_antes_de_la_pregunta(resultado.get("respuesta") or "", extra)}


def _respuesta_de_servicios(estado: dict, crudo: str) -> Optional[str]:
    """N36 (Parte 6): una pregunta sobre uno o varios servicios («¿lo hacen?»,
    «¿qué incluye?», «¿qué tipos de enchape tienen?»): la respuesta de la base
    de conocimiento para cada uno (respuesta_servicios), nunca «Eso ya lo
    tengo anotado». Lo que el cliente pidió y no está en el catálogo (p. ej.
    «quiero poner unas rejas») queda anotado para revisarlo en la visita."""
    from . import idea_primero
    from . import respuesta_servicios as rs
    from .rules import regex_validators as rv
    menciones = rs.pregunta_de_servicios(crudo, estado)
    if not menciones:
        return None
    if idea_primero._PEDIDO_EXPLICITO.search(rv.normalizar(crudo)):
        for m in menciones:
            if not m.del_detector and m.clave_ficha is None and m.entrada is not None:
                nuevo = ce.agregar_servicio(estado, m.palabra or m.nombre, ce.DICHO, crudo[:80])
                nuevo["libre"] = True
                estado["servicio_por_regla"] = estado.get("turnos")
    traza_turno.marcar_decision(1, "pregunta_servicio", "base_de_conocimiento", campos=[])
    return rs.texto_respuesta(menciones, crudo)


_CORRIGE_REFERENTE = re.compile(
    r"\b(?:eso|ese|esa|esto|este|esta) (?:es|era|fue|son|eran) (?:de|del|para|sobre|lo de)\b|"
    r"\bno (?:te )?(?:pregunte|pregunto|preguntaba|era) (?:por|de|sobre|eso)\b|"
    r"\byo (?:pregunte|preguntaba|te pregunte) (?:por|de|sobre)\b|\bte (?:pregunte|estoy preguntando) (?:por|de)\b")
_LO_QUE_PIDE = re.compile(r"\b(?:quiero|queria|quisiera|necesito|preguntaba|pregunte|pregunto|es|era) "
                          r"(?:saber |preguntar |el precio |info\w* )?(?:de|del|por|sobre)\b(.*)$")
DISCULPA_REFERENTE = "Tienes razón, disculpa."


def _correccion_de_referente(sesion, capa: dict, estado: dict, crudo: str) -> Optional[dict]:
    """N37 (Parte 4): «eso es de pintura, quiero saber de las rejas»: cuenta
    como frustración leve; se reconoce («Tienes razón, disculpa.») y se
    responde sobre lo que de verdad preguntó (precio si veníamos del precio;
    si no, la respuesta de servicios)."""
    from . import respuesta_servicios as rs
    from .rules import regex_validators as rv
    norm = rv.normalizar(crudo or "")
    if not _CORRIGE_REFERENTE.search(norm):
        return None
    pedido = _LO_QUE_PIDE.search(norm[_CORRIGE_REFERENTE.search(norm).end():])
    objetivo = pedido.group(1) if pedido else ""
    menciones = rs.servicios_mencionados(objetivo, estado) if objetivo.strip() else []
    if not menciones:
        return None
    estado["frustracion_leve"] = int(estado.get("frustracion_leve") or 0) + 1
    if _tema_anterior_precio(estado) or pide_precio(norm):
        texto = ps.texto(estado, menciones)
        _marcar_precio(estado)
    else:
        texto = rs.texto_respuesta(menciones, objetivo)
    texto, botones = _con_pregunta_siguiente(sesion, capa, estado, f"{DISCULPA_REFERENTE} {texto}")
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "correccion_referente", "frustracion_leve", campos=[])
    return {"respuesta": texto, "options": botones, "selector": None}


OFRECE_ESTIMADO_M2 = "¿Quieres que te dé un estimado? Dime más o menos cuánto mide."
OFRECE_ESTIMADO_CANTIDAD = "¿Quieres que te dé un estimado? Dime más o menos cuántos necesitas."
_ACEPTA_ESTIMADO = re.compile(r"^(?:si|sii+|claro|dale|ok|okay|vale|de una|bueno|listo|por favor|porfa|"
                              r"me gustaria|quiero|si quiero|si por favor|si claro|si señor|si senor)\b")
_NUMERO = re.compile(r"\d")
_SOLO_NUMERO = re.compile(r"^(?:unos |como |mas o menos |aprox\w* )?\d+(?:[.,]\d+)?$")


def _ofrecer_estimado(estado: dict, crudo: str) -> str:
    """N49b (3): la oferta del estimado tras «¿hacen X?» (un servicio del
    catálogo, sin trabajos anotados ni pedido explícito); "" si no aplica."""
    from . import idea_primero
    from . import respuesta_servicios as rs
    from . import servicios_reglas as sr
    from .rules import regex_validators as rv
    if estado.get("servicios") or idea_primero._PEDIDO_EXPLICITO.search(rv.normalizar(crudo)):
        return ""
    menciones = rs.pregunta_de_servicios(crudo, estado)
    if len(menciones) != 1 or (menciones[0].entrada is None and not menciones[0].det):
        return ""
    nombre = menciones[0].palabra or menciones[0].nombre
    detectados = [menciones[0].det] if menciones[0].det else sr.detectar(f"quiero {nombre}", exigir_pedido=False)
    if len(detectados) != 1:
        return ""
    por_m2 = sr._por_m2(detectados[0])
    from . import conductor_memoria as cmem
    paquete = detectados[0]["id"] in cmem.CLAVES_PAQUETE
    estado["estimado_ofrecido"] = {"id": detectados[0]["id"], "consulta": nombre, "m2": por_m2, "paquete": paquete}
    if paquete:
        return cmem.PREGUNTA_PAQUETE  # N51 (B7): un paquete no se mide «cuántos necesitas»
    return OFRECE_ESTIMADO_M2 if por_m2 else OFRECE_ESTIMADO_CANTIDAD


def texto_tras_oferta(estado: dict, crudo: str) -> Optional[str]:
    """N49b (3): la respuesta a la oferta del estimado: «sí» -> «quiero X»;
    con la medida -> «quiero X, <medida>»; otra cosa: None (y la oferta se
    olvida)."""
    from .rules import regex_validators as rv
    oferta = estado.pop("estimado_ofrecido", None)
    from . import conductor_memoria as cmem
    paquete_boton = crudo in (cmem.SENT_PAQUETE_COMPLETO, cmem.SENT_PAQUETE_PARTE)
    if not oferta or not crudo or (crudo.startswith("__") and not (paquete_boton and oferta.get("paquete"))):
        return None
    norm = rv.normalizar(crudo)
    if oferta.get("paquete"):
        # N51 (B7): «¿paquete completo o solo una parte?» (botón o escrito).
        from . import conductor_memoria as cmem
        limpio = norm.strip(" .!¡¿?")
        if crudo == cmem.SENT_PAQUETE_PARTE or cmem._PARTE.search(limpio):
            estado["paquete_elegido"] = "parte"
            return f"quiero {oferta['consulta']}"
        if crudo == cmem.SENT_PAQUETE_COMPLETO or cmem._COMPLETO.search(limpio):
            estado["paquete_elegido"] = "completo"
            return f"quiero {oferta['consulta']}"
    if _NUMERO.search(norm) and len(norm) <= 60:
        if oferta.get("m2") and _SOLO_NUMERO.match(norm):
            return f"quiero {oferta['consulta']}, {crudo} m2"  # «30» -> 30 m²
        return f"quiero {oferta['consulta']}, {crudo}"
    if _ACEPTA_ESTIMADO.match(norm) and len(norm) <= 40:
        return f"quiero {oferta['consulta']}"
    return None


def _pregunta_de_servicios_en_exploracion(sesion, capa: dict, estado: dict, crudo: str, salida: dict) -> dict:
    """N36 (Parte 6): en la exploración, la respuesta por servicio y la
    pregunta siguiente de las reglas (el dato que falta o «¿Seguimos…?»)."""
    from . import contacto_persona
    from . import respuesta_servicios as rs
    if contacto_persona.activo(capa):
        return salida
    corregido = _correccion_de_referente(sesion, capa, estado, crudo)  # N37 (Parte 4)
    if corregido is not None:
        salida.update(regla="correccion_referente", respuesta=corregido)
        return salida
    if rs.es_y_el(crudo) and _tema_anterior_precio(estado):
        # N37: «¿y las rejas?» justo después de un precio: el precio de las rejas.
        nombrado = _precio_nombrado(sesion, capa, estado, crudo)
        if nombrado is not None:
            salida.update(regla="precio_servicio", respuesta=nombrado)
            return salida
    texto = _respuesta_de_servicios(estado, crudo)
    if texto is None:
        return salida
    ce.espejo_idea(sesion, estado)
    ofrecido = _ofrecer_estimado(estado, crudo)
    if ofrecido:
        # N49b (3): «¿hacen X?» sin trabajos anotados: la explicación corta (el
        # botón «Ver el servicio» lo pone despues) y la oferta del estimado; el
        # trabajo se anota solo si responde que sí o da la medida.
        _guardar(sesion, capa, estado)
        traza_turno.marcar_decision(1, "ofrece_estimado", estado["estimado_ofrecido"]["id"], campos=[])
        from . import conductor_memoria as cmem
        opciones = list(cmem.BOTONES_PAQUETE) if estado["estimado_ofrecido"].get("paquete") else None
        salida.update(regla="pregunta_servicio", respuesta={"respuesta": f"{texto} {ofrecido}", "options": opciones,
                                                           "selector": None})
        return salida
    texto, botones = _con_pregunta_siguiente(sesion, capa, estado, texto)
    _guardar(sesion, capa, estado)
    salida.update(regla="pregunta_servicio", respuesta={"respuesta": texto, "options": botones, "selector": None})
    return salida


def _libres_pedidos(estado: dict, crudo: str, norm: str) -> list:
    """N37 (Parte 3): servicios que el cliente PIDE y que no están en el
    catálogo pero sí en la base de conocimiento («también quiero unas rejas»):
    se anotan como libres (se revisan en la visita), con su palabra. Solo con
    un pedido explícito y si no es una pregunta de precio."""
    from . import respuesta_servicios as rs
    from . import servicios_reglas as sr
    # N40: cualquier introducción de pedido («tengo en mente poner…»,
    # «estoy pensando en…», «instalar…»), no solo «quiero» / «también».
    if not sr.pide_trabajo(crudo) or pide_precio(norm) or rs.es_pregunta_de_servicio(crudo):
        return []
    return _anotar_libres(estado, crudo, rs.servicios_mencionados(crudo, estado), exigir_pedido=False)


def _anotar_libres(estado: dict, crudo: str, menciones: list, exigir_pedido: bool = True) -> list:
    """Anota como libres las menciones de la base de conocimiento que no están
    en la ficha. N38: desde una pregunta de precio («necesito saber cuánto
    cuesta arreglar la canal») solo si el mensaje también pide el trabajo
    (servicios_reglas.pide_trabajo: un verbo de obra o de pedido); «¿cuánto
    cuestan las rejas?» no anota nada. Así el cierre del precio no pregunta
    «¿Qué trabajo quieres hacer?» por un trabajo que el cliente ya dijo."""
    from . import servicios_reglas as sr
    if exigir_pedido and not sr.pide_trabajo(crudo):
        return []
    libres = []
    for m in menciones:
        if m.del_detector or m.clave_ficha is not None or m.entrada is None:
            continue
        canonico = m.entrada.get("id")
        if any(s.get("canonico_base") == canonico for s in estado["servicios"]):
            continue  # N40: el mismo servicio de la base, con otra palabra
        if any(ps.mismo_trabajo(m.palabra or m.nombre, ce.texto_servicio(s)) for s in estado["servicios"]):
            continue  # N47: «cambiar el piso» con el piso ya anotado (no un trabajo libre aparte)
        if canonico == "srv_rejas_portones" and any(s.get("canonico_base") == "pintura_metal"
                                                    for s in estado["servicios"]):
            continue  # N45 (8): «pintar una reja» ya es la pintura de la reja, no la reja
        nombre = m.palabra or m.nombre
        nuevo = ce.agregar_servicio(estado, nombre, ce.DICHO, crudo[:80])
        nuevo["libre"] = True
        nuevo["canonico_base"] = canonico  # N40: id canónico de la base («srv_rejas_portones»)
        estado["servicio_por_regla"] = estado.get("turnos")
        libres.append(nombre)
    return libres


def _medida_por_ubicar(estado: dict, crudo: str, salida: dict) -> Optional[float]:
    """N36 (Parte 3): los m² que quedan por ubicar tras fijar los servicios del
    mensaje: los del mismo mensaje (si ningún servicio los tomó) o la medida
    pendiente de antes (si llegó algún servicio nuevo)."""
    from . import servicios_reglas as sr
    if salida["m2"] or not salida["nuevos"] and not salida["repetidos"]:
        return None
    en_mensaje = sr.medida_de(crudo)
    if en_mensaje is not None and 1 <= en_mensaje <= 100000:
        return en_mensaje
    pendiente = estado.get("medida_sin_asignar") or {}
    if salida["nuevos"] and pendiente.get("valor"):
        return float(pendiente["valor"])
    return None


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
    from .rules.conversation_manager import reiniciar_completa
    reiniciar_completa(sesion)  # N36 (Parte 4): todo, campo por campo
    capa.clear()  # la capa del turno es la misma: también vacía
    estado = ce.nuevo()
    _guardar(sesion, capa, estado)
    traza_turno.marcar_decision(1, "nueva_solicitud", "reinicio")
    return {"respuesta": cfg.NUEVA_SOLICITUD, "options": None, "selector": None}


def _precio_tras_envio(sesion, capa: dict, estado: dict, crudo: str = "") -> Optional[dict]:
    """Parte 4e: después del envío, la misma referencia o total que antes
    (mismo interruptor), coherente con el cierre que invita a preguntar
    «cuánto saldría». N36 (Parte 7): también el botón «¿Cuánto saldría
    todo?» y con los m² dichos en la pregunta."""
    from . import post_envio
    supuesta = medida_en_pregunta_de_precio(crudo)
    texto, calculo = _texto_precio(estado, supuesta)  # N32: el mismo texto
    if calculo is not None and supuesta is not None:
        texto += " " + cfg.MEDIDA_SUPUESTA_ENVIADA.format(m2=_m2_txt(supuesta))
    if calculo is None:
        from . import estimado_referencial as er
        if not er.activo() or not any(ce.sabido(s.get("tipo")) for s in estado["servicios"]):
            return None
        # N36 (Parte 7): como antes del envío. N47 (3d): sin fila, dicho con honestidad.
        texto = estimado_siempre.texto_precio(estado, "")[0] or cfg.PRECIO_EN_DATOS_SIN_CIFRAS
    traza_turno.marcar_decision(1, "precio", "estimado_tras_envio")
    return {"respuesta": texto + post_envio.CIERRE_ENVIADA, "options": None, "selector": None}


def _tras_envio_por_reglas(sesion, capa: dict, estado: dict, crudo: str, norm: str, es_boton: bool) -> Optional[dict]:
    """Partes 4e y 6: «nueva», un saludo y el precio, después del envío. N32:
    y una pregunta fuera de tema (también con la conversación cerrada)."""
    from .rules import conversation_manager as cmg
    if crudo == cmg.SENTINEL_COSTO_TOTAL:
        # N36 (Parte 7): el botón «¿Cuánto saldría todo?»: el mismo precio que
        # antes del envío (antes, el flujo decía «no tiene un precio automático»).
        respuesta = _precio_tras_envio(sesion, capa, estado)
        if respuesta is not None:
            _guardar(sesion, capa, estado)
            return _propio("estimado_tras_envio", respuesta)
        return None
    if es_boton or crudo.startswith("__"):
        return None
    if _NUEVA.match(norm.strip(" .!¡?¿")):
        return _propio("nueva_solicitud", _nueva_solicitud(sesion, capa))
    if es_solo_saludo(crudo):
        _guardar(sesion, capa, estado)
        return _propio("saludo_tras_envio", {"respuesta": cfg.SALUDO_TRAS_ENVIO, "options": None, "selector": None})
    if pide_precio(norm) and not _precio_de_otra_cosa(norm) and ps.menciones(crudo, estado):
        # N37 (Parte 1): el precio del servicio nombrado (aunque no esté en la solicitud).
        from . import post_envio
        texto = ps.texto(estado, ps.menciones(crudo, estado), medida_en_pregunta_de_precio(crudo), crudo)
        _marcar_precio(estado)
        _guardar(sesion, capa, estado)
        return _propio("precio_servicio", {"respuesta": texto + post_envio.CIERRE_ENVIADA, "options": None,
                                           "selector": None})
    if pide_precio(norm) and not _precio_de_otra_cosa(norm):
        respuesta = _precio_tras_envio(sesion, capa, estado, crudo)
        if respuesta is not None:
            _guardar(sesion, capa, estado)
            return _propio("estimado_tras_envio", respuesta)
    if not (estado.get("post_envio") or {}).get("paso") and cd.es_pregunta(crudo):
        sobre_servicios = _respuesta_de_servicios(dict(estado, servicios=list(estado["servicios"])), crudo)
        if sobre_servicios is not None:
            # N36 (Parte 6): tras el envío se responde, sin tocar la solicitud
            # enviada (un trabajo nuevo va en «nueva»).
            from . import post_envio
            _guardar(sesion, capa, estado)
            return _propio("pregunta_servicio", {"respuesta": sobre_servicios + post_envio.CIERRE_ENVIADA,
                                                 "options": None, "selector": None})
    if not (estado.get("post_envio") or {}).get("paso") and es_fuera_de_alcance(crudo):
        # N32 (Parte 4): fuera de tema tras el envío o tras el cierre: el texto
        # de las reglas (antes, en c19, el flujo de siempre llamaba al
        # entendimiento y su frase descartada caía en «No te preocupes.»).
        _guardar(sesion, capa, estado)
        traza_turno.marcar_decision(1, "fuera_de_alcance", "tras_envio", campos=[])
        return _propio("fuera_de_alcance", {"respuesta": cfg.FUERA_DE_ALCANCE_TRAS_ENVIO, "options": None,
                                            "selector": None})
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


def _tras_pregunta_repetida(sesion, capa: dict, estado: dict, crudo: str = "") -> dict:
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
        # N45 (4a): «Eso ya lo tengo anotado» solo si lo que repite el cliente
        # está de verdad en la ficha; una pregunta sin respuesta conocida, el
        # equipo; si no, «No te entendí bien.» (y la pregunta siguiente).
        from . import conductor_memoria
        texto = conductor_memoria.texto_de_respaldo(estado, crudo)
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
