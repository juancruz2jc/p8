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
#     DATOS_EMPRESA; una política comercial sin entrada aprobada que la
#     respalde: conductor_politicas, N14), materiales con una sola modalidad,
#     o no da la respuesta segura a un tema sin respaldo, eco de
#     datos personales, una pregunta repetida (I2) o por un dato ya sabido
#     (I1), una pregunta de datos en un modo sin pendiente, o una acción
#     desconocida.
#   - queja: un mensaje que es SOLO queja (meta_intencion.queja) no avanza
#     ningún paso: todas sus actualizaciones se descartan.
# Los motivos son códigos cortos, sin datos personales (van a la traza);
# Revision.fragmentos guarda el fragmento que activó cada rechazo (al log).
# correccion(motivos): el texto que se le explica al modelo en el reintento.
# N29: quitar_saludo quita también «¿En qué podemos ayudarte hoy?»;
# sin_preguntas_duplicadas(texto): una sola pregunta por paso (nombre,
# celular, correo, ubicación, «¿Seguimos…?»); la usa conductor.despues.
# N37: RESPUESTA_VACIA (registro_modelo.es_vacia, sin reintento) y el tuteo
# (registro_modelo.a_tuteo: se corrige, va en descartadas como TUTEO_CORREGIDO).
# N38: RESPUESTA_VACIA se mide sobre el texto original del modelo (del_modelo),
# antes de quitar la pregunta del flujo: relleno + pregunta no es vacía.
# N39: EJEMPLO_DEL_PROMPT (ejemplo_del_prompt: «(ej.: …)», «etc.)», listas
# entre paréntesis), sin reintento; el saludo del modelo se quita también
# en el primer turno si el cliente no saludó (_CLIENTE_SALUDA).
# N36: SIN_ANCLAJE (anclaje.fuera_de_anclaje): obras o rasgos del catálogo que
# no dijo el cliente ni están en lo aprobado; conductor no reintenta.
# N44: MARCADOR_SIN_REEMPLAZAR; promesa_de_proceso ampliada («en breve»,
# «te la envío», «quedó registrado»…) y promesa_de_envio («será enviada»
# sin enviar; enviada: «queda guardado», «retomamos»); DATO_GUARDADO_FALSO
# (el estado manda) y AFIRMACION_SOBRE_EMPRESA (lugares, años, obras,
# garantías, pagos, días de visita, si el presupuesto alcanza; vale lo que
# está en la base de conocimiento aprobada). Pruebas: tests.guiones.test_n44.
# Probar: python manage.py test apps.chatbot.test_conductor
# N45: PREGUNTA_TRABAJO_YA_CONOCIDO («¿Qué trabajo…?» con trabajo en la ficha)
# y PIDE_METROS_LINEALES («metros lineales» sin explicar): responden las
# reglas. pregunta_de_trabajo / sin_pregunta_de_trabajo los usa la guarda
# final (conductor_memoria.quitar_pregunta_de_trabajo).
# N46 (4a): solo_lugares_del_portafolio(): «hemos trabajado en …» con
# lugares del 01/03 (LUGARES_PORTAFOLIO) no es una afirmación inventada; con
# cifras, años, garantías u otros municipios sigue bloqueada.
# N48 (3b): agenda_fuera_de_flujo(): el modelo ofrece o agenda visitas
# («¿te gustaría agendar…?», «¿a qué hora…?», «te visitamos mañana») o
# promete enviar fotos o mensajes; exento si el texto está aprobado. Lo
# responden las reglas (la visita se agenda al final de la solicitud).
# N49b (1a): comodin_del_modelo(): «Eso lo define el equipo en la visita
# técnica» y variantes sin que el cliente preguntara por precio exacto,
# material, diseño o duración; lo responden las reglas.
# =============================================================================
"""Valida la salida del modelo en el turno del conductor."""

import difflib
import json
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
POLITICA_SIN_RESPALDO = "politica_sin_respaldo"
MATERIALES_UNA_MODALIDAD = "materiales_una_modalidad"
DIRECCION_NO_ES_BARRIO = "direccion_no_es_barrio"
PROMESA_DE_CAMBIO = "promesa_de_cambio"   # N23: «actualizamos tu cotización», «cambio tu cita»
PISOS_NO_ES_CANTIDAD = "pisos_no_es_cantidad"  # N43 (C): «dos pisos» no es la cantidad de un trabajo
PROMESA_DE_PROCESO = "promesa_de_proceso"  # N43 (B): plazos, contacto, agenda o retomar: responden las reglas
MARCADOR_SIN_REEMPLAZAR = "marcador_sin_reemplazar"  # N44 (2): {…}, [MAYÚSCULAS] o restos de plantilla
DATO_GUARDADO_FALSO = "dato_guardado_falso"  # N44 (5c): «tu número quedó registrado» sin estarlo
AFIRMACION_SOBRE_EMPRESA = "afirmacion_sobre_empresa"  # N44 (5d): lugares, años, obras, pagos, viabilidad
PREGUNTA_TRABAJO_YA_CONOCIDO = "pregunta_trabajo_ya_conocido"  # N45 (1c): «¿Qué trabajo…?» con trabajo en la ficha
PIDE_METROS_LINEALES = "pide_metros_lineales"  # N45 (2b): «metros lineales» sin explicar
NIEGA_PRECIOS = "niega_precios"  # N46 (2d): «no damos precios por adelantado» (sí damos rangos de referencia)
AGENDA_FUERA_DE_FLUJO = "agenda_fuera_de_flujo"  # N48 (3b): ofrece o agenda visitas, o promete enviar cosas
FILTRACION_PROMPT = "filtracion_prompt"  # N52 (1e): partes del prompt o «mis instrucciones»
ENLACE_EXTERNO = "enlace_externo"  # N52 (3): URL, correo o teléfono no oficial (se quita)
COMODIN_DEL_MODELO = "comodin_del_modelo"  # N49b (1a): «Eso lo define el equipo en la visita» sin motivo
_PISOS_DEL_INMUEBLE = re.compile(r"\b(?:\d+|un|uno|una|dos|tres|cuatro|cinco)\s+(?:pisos?|plantas?|niveles?)\b")
# Normalizaciones (no rechazan: se auditan como descarte y la respuesta sigue).
ACCION_NORMALIZADA = "accion_normalizada"
PREGUNTA_DEL_FLUJO = "pregunta_del_flujo"
SALUDO_A_MITAD = "saludo_a_mitad"         # N23: «¡Hola!» después del primer turno: se quita
SIN_ANCLAJE = "respuesta_sin_anclaje"     # N36 (Parte 2): obras o rasgos que nadie dijo (anclaje.py)
RESPUESTA_VACIA = "respuesta_vacia"        # N37 (Parte 4): solo repite al cliente (registro_modelo.es_vacia)
EJEMPLO_DEL_PROMPT = "ejemplo_del_prompt"  # N39: «(ej.: sala, cocina, baño)», «etc.)»: responden las reglas
TUTEO_CORREGIDO = "tuteo_corregido"        # N37 (Parte 5): «necesita» -> «necesitas» (registro_modelo.a_tuteo)

# Estos datos los piden las reglas en la fase de datos, nunca el modelo. N14:
# el barrio o la ciudad tampoco se preguntan (se anotan si el cliente los dice).
CAMPOS_DEL_FLUJO = ("ubicacion", "direccion", "zona", "referencia", "nombre", "telefono", "correo")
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
# Mínimos de proponer_cotizacion (N14): el trabajo y la medida o la cantidad
# (o que no la sabe: «pendiente de visita»). El barrio o la ciudad, no.
NOMBRE_MINIMO = {"servicio": "el tipo de trabajo", "medida": "la medida o la cantidad"}

EXPLICACIONES = {
    SIN_JSON: "La salida no era un objeto JSON válido. Responde SOLO con el objeto JSON pedido.",
    ACCION_INVALIDA: "La acción no está en ACCIONES_PERMITIDAS, o usaste preguntar_dato con un campo que no es "
                     "del proyecto (solo servicio, cantidad, medida, plazo o espacio; nunca el barrio, la ciudad, "
                     "la dirección, la referencia, el nombre, el celular ni el correo).",
    FALTAN_MINIMOS: "Para proponer_cotizacion falta un dato mínimo. Pregúntalo con preguntar_dato.",
    SIN_RESPUESTA: "Falta el texto de «respuesta» o es demasiado largo (máximo 3 frases).",
    DATO_NO_APROBADO: "Afirmaste o negaste un precio, plazo, garantía, horario, cobertura, forma de pago, "
                      "material, descuento, licencia o cifra que no está en DATOS_EMPRESA ni en el estado de la "
                      "solicitud. Quítalo.",
    POLITICA_SIN_RESPALDO: "No hay dato aprobado sobre lo que preguntó: responde con la frase indicada, sin "
                           "afirmar ni negar nada.",
    MATERIALES_UNA_MODALIDAD: "Sobre materiales solo puedes decir que hay dos modalidades: solo mano de obra, o "
                              "mano de obra más materiales.",
    ECO_PERSONAL: "Repetiste un dato personal del cliente (teléfono, correo, dirección o nombre). Quítalo.",
    PREGUNTA_REPETIDA: "Tu pregunta es la misma que la anterior. No la repitas: reconoce lo dicho y sigue.",
    DATO_YA_SABIDO: "Preguntaste por un dato que ya está en «ya_sabido». No lo preguntes.",
    PREGUNTA_SIN_PENDIENTE: "En este modo no se piden datos: responde lo que el cliente dijo, sin preguntar datos.",
    EJEMPLO_DEL_PROMPT: "Tu respuesta copiaba ejemplos de las instrucciones («(ej.: …)», «etc.»). Responde con "
                        "tus palabras.",
    RESPUESTA_VACIA: "Tu respuesta solo repetía lo que dijo el cliente. Responde lo que preguntó o haz la "
                     "pregunta siguiente.",
    SIN_ANCLAJE: "Nombraste trabajos que el cliente no pidió o rasgos del catálogo (texturas, colores, marcas, "
                 "plazos) que no están en DATOS_EMPRESA. Habla solo de lo que pidió el cliente.",
    PROMESA_DE_CAMBIO: "Prometiste modificar o actualizar la cotización, la solicitud o la cita. No puedes: los "
                       "cambios los registra el sistema o los hace el equipo cuando contacte al cliente. Di solo "
                       "lo que anotaste, sin prometer cambios.",
    PROMESA_DE_PROCESO: "Prometiste un plazo, un contacto, una confirmación de la agenda o retomar la "
                        "conversación. No puedes: eso lo dice el sistema.",
    MARCADOR_SIN_REEMPLAZAR: "Dejaste un marcador sin reemplazar ({…} o [ALGO]). Escribe el texto final; para "
                             "el nombre usa solo {nombre}.",
    DATO_GUARDADO_FALSO: "Dijiste que un dato quedó guardado y no lo está. No digas qué quedó guardado.",
    AFIRMACION_SOBRE_EMPRESA: "Afirmaste algo de la empresa (dónde trabaja, años, obras, garantías, pagos, días de "
                              "visita o si el presupuesto alcanza) que no está en los datos aprobados. No lo afirmes.",
    PREGUNTA_TRABAJO_YA_CONOCIDO: "Preguntaste qué trabajo quiere hacer y ya está en la ficha. No lo preguntes.",
    PIDE_METROS_LINEALES: "No pidas «metros lineales»: esa pregunta la hace el sistema.",
    NIEGA_PRECIOS: "No digas que no damos precios: p8 sí da rangos de referencia; esa respuesta la da el sistema.",
    AGENDA_FUERA_DE_FLUJO: "No ofrezcas ni agendes visitas (la visita se agenda al final de la solicitud) ni "
                           "prometas enviar fotos, catálogos o mensajes por WhatsApp.",
    COMODIN_DEL_MODELO: "No respondas «eso lo define el equipo en la visita» si el cliente no preguntó por algo "
                        "que se define en la visita.",
}

# N48 (3b): el modelo ofrece o agenda una visita fuera del paso de la visita
# («¿te gustaría agendar…?», «¿cuándo te conviene…?», «¿a qué hora…?», «te
# visitamos mañana») o promete enviar cosas («puedo enviarte fotos», «te la
# comparte por WhatsApp»). Lo responden las reglas.
_AGENDA_FUERA = re.compile(
    r"\b(?:te gustaria|quieres|deseas|te parece si|podemos|puedo|te puedo|le gustaria|desea)\s+(?:que\s+)?"
    r"(?:agend\w*|program\w*|coordin\w*|cuadr\w*|reserv\w*|separ\w*)\b|"
    r"\b(?:cuando|que dia|que dias|a que hora|en que horario)\s+(?:te|le)\s+(?:conviene|queda|sirve|"
    r"vendria|viene|acomoda|funciona)\w*\b|"
    r"\ba que hora (?:te|le|podemos|puedo|quieres|prefieres|seria)\b|"
    r"\b(?:te|le|los|las)\s+(?:visitamos|visitaremos|visitaria|visitariamos)\b|"
    r"\b(?:pasamos|pasaremos|vamos|iremos|llegamos)\s+(?:manana|hoy|el lunes|el martes|el miercoles|el jueves|"
    r"el viernes|el sabado|esta semana)\b|"
    r"\b(?:puedo|podemos|te puedo|te podemos|le puedo)\s+(?:enviar|mandar|compartir|pasar)(?:te|le|les)?\s+"
    r"(?:unas?\s+|algunas?\s+|las\s+|los\s+)?(?:fotos?|imagen\w*|catalogo\w*|videos?|ejemplos?|planos?|"
    r"portafolio|cotizacion\w*|informacion|detalles?)\b|"
    r"\b(?:puedo|podemos)\s+(?:enviar|mandar|compartir)\w*\s+(?:te|le)?\s*(?:fotos?|imagen\w*|catalogo\w*)\b|"
    r"\b(?:te|se|le)\s+(?:la|lo|las|los)\s+(?:comparte|compartimos|compartira|envia|enviara|manda|mandara)\s+"
    r"(?:por|al|a tu)\s+(?:whatsapp|correo|celular)\b|"
    r"\b(?:te|le)\s+(?:comparto|compartimos|envio|enviamos|mando|mandamos)\s+(?:unas?\s+|algunas?\s+)?"
    r"(?:fotos?|imagen\w*|catalogo\w*|videos?)\b")


# N49b (1a): el comodín «Eso lo define el equipo en la visita técnica» (y
# variantes) solo vale si el cliente preguntó por algo que de verdad se define
# en la visita: precio exacto, material, diseño, duración.
_COMODIN = re.compile(r"\b(?:eso|esto|todo eso|eso ya|lo demas)\s+(?:lo\s+|se\s+)?(?:define|definen|decide|"
                      r"deciden|definimos|determina|revisa|evalua|mira)\b[^.?!]{0,40}\b(?:equipo|visita)\b|"
                      r"^(?:eso|esto) (?:se|lo) (?:define|revisa|ve|mira)\w* en la visita\b")
_SE_DEFINE_EN_VISITA = re.compile(r"\b(?:precio\w*|valor\w*|cost\w*|cuanto (?:cuesta|vale|sale|cobra\w*|seria)|"
                                  r"presupuest\w*|material\w*|diseno\w*|color\w*|acabado\w*|modelo\w*|marca\w*|"
                                  r"tipo de|referencia\w*|cuanto (?:tiempo|demora\w*|tarda\w*|dura\w*)|"
                                  r"duracion|plazo\w*|demora\w*|tarda\w*|exact\w*)\b")


def comodin_del_modelo(texto: str, mensaje: str, aprobados: str = "") -> Optional[str]:
    """N49b (1a): el fragmento del comodín si el cliente no preguntó por algo
    que se define en la visita; None si no lo hay, si está justificado o si
    viene de un texto aprobado."""
    from . import conductor_config as cfg
    hallado = _COMODIN.search(norm(texto or ""))
    if not hallado or _SE_DEFINE_EN_VISITA.search(norm(mensaje or "")):
        return None
    if norm(cfg.POLITICA_SEGURA)[:60] in norm(texto):
        return None  # la frase segura de las políticas sin respaldo (N14): es la exigida
    if hallado.group(0) in norm(aprobados or ""):
        return None
    return hallado.group(0)


def agenda_fuera_de_flujo(texto: str, aprobados: str = "") -> Optional[str]:
    """N48 (3b): el fragmento que ofrece o agenda una visita, o promete enviar
    algo; None si no lo hay o si está en un texto aprobado."""
    hallado = _AGENDA_FUERA.search(norm(texto or ""))
    if not hallado:
        return None
    if hallado.group(0) in norm(aprobados or ""):
        return None
    return hallado.group(0)

# N44 (2): marcadores que nunca deben llegar al cliente. Las variantes del
# nombre ({nombre_cliente}, {nombre del cliente}) se vuelven la marca
# {nombre}, que con_nombre() reemplaza por el nombre si se sabe o quita; todo
# lo demás entre llaves, entre corchetes en mayúsculas ([TELEFONO], [CELULAR])
# o con forma de plantilla (%s, {{ }}, <<algo>>) rechaza la respuesta.
_NOMBRE_VARIANTE = re.compile(r"\{\s*(?:nombre(?:[_ ]?(?:del?[_ ])?(?:cliente|usuario|completo|de pila))?|"
                              r"cliente|client_name|name|usuario)\s*\}", re.IGNORECASE)
_MARCADOR = re.compile(r"\{[^{}\n]{0,40}\}|\{\{|\}\}|\[[A-ZÁÉÍÓÚÑ_][A-ZÁÉÍÓÚÑ_ ]{2,30}\]|%(?:\(\w+\))?s\b|"
                       r"<<\s*\w+\s*>>")


def unificar_nombre(texto: str) -> str:
    """Las variantes del marcador del nombre -> {nombre}."""
    return _NOMBRE_VARIANTE.sub("{nombre}", texto or "")


def marcador_sin_reemplazar(texto: str) -> Optional[str]:
    """N44 (2): el marcador que quedaría a la vista ({nombre} es la marca
    permitida), o None."""
    hallado = _MARCADOR.search(unificar_nombre(texto).replace("{nombre}", ""))
    return hallado.group(0) if hallado else None

# N43 (B): el texto libre no promete el proceso: plazos («pronto recibirás un
# mensaje»), contacto («te llamaremos»), confirmaciones de agenda («tu visita
# queda agendada») ni retomar («retomamos justo donde quedamos»). Responden
# las reglas con su texto fijo; los datos validados se conservan.
_PROMESA_PROCESO = re.compile(
    r"\brecibir\w*\s+(?:un|una|el|la|tu)?\s*(?:mensaje|llamada|correo|confirmacion|notificacion|whatsapp|"
    r"respuesta|cotizacion)\b|"
    r"\b(?:te|le)\s+(?:contactar(?:emos|an|a)|llamar(?:emos|an|a)|escribir(?:emos|an|a)|confirmar(?:emos|an|a)|"
    r"avisar(?:emos|an|a)|contactamos|llamamos|escribimos|confirmamos|avisamos)\b|"
    r"\b(?:nos|se)\s+(?:pondremos|pondra|pondran|comunicaremos|comunicara|comunicaran)\s+(?:en contacto|contigo)\b|"
    r"\b(?:tu|la|su)\s+(?:visita|cita)\s+(?:queda|quedo|quedara|esta|ya esta)\s+"
    r"(?:agendad|confirmad|programad|reservad)\w*|"
    r"\b(?:agendamos|confirmamos|programamos|reservamos)\s+(?:tu|la)\s+(?:visita|cita)\b|"
    r"\bfecha y (?:la )?hora\b.*\b(?:recib|confirm|envi|llega)\w*|\b(?:recib|confirm|envi|llega)\w*\b.*\bfecha y (?:la )?hora\b|"
    r"\b(?:retomamos|retomaremos|seguimos|continuamos)\s+(?:justo\s+)?(?:donde|desde donde)\s+"
    r"(?:quedamos|lo dejaste|lo dejamos|nos quedamos)\b|"
    r"\bqueda(?:ra)?\s+todo\s+como\s+lo\s+dejaste\b|\btodo\s+queda(?:ra)?\s+(?:guardado|como lo dejaste)\b")
_PLAZO = re.compile(r"(?<!tan )\b(?:pronto|en breve|hoy mismo|manana mismo|en (?:las )?proxim\w+ (?:horas|dias)|"
                    r"en (?:menos de |unas? )?\d+ (?:horas|dias|minutos)|dentro de (?:\d+|unas?|pocas?) \w+|"
                    r"normalmente|en unos (?:dias|minutos|horas))\b")
_DEL_PROCESO = re.compile(r"\b(?:recib|contact|llam|escrib|confirm|agend|mensaje|respuesta|visita|cotizacion|"
                          r"envi|envia|prepar|solicitud|equipo|program)\w*")
# N44 (5b): promesas que no necesitan otra palabra del proceso en la frase.
_PROMESA_SUELTA = re.compile(
    r"\b(?:en breve|enseguida|en seguida)\b|"
    r"\bte (?:la|lo|las|los)\s+(?:envio|enviamos|enviare|enviaremos|mando|mandamos|mandaremos|paso|pasamos)\b|"
    r"\b(?:te|le)\s+(?:enviaremos|enviare|mandaremos|mandare|haremos llegar)\b|"
    r"\bpor otro medio\b|"
    r"\bqued(?:o|a|ara)\s+(?:todo\s+|ya\s+)?(?:registrad|confirmad|guardad|agendad)\w*|"
    r"\b(?:ha|han)\s+sido\s+(?:registrad|guardad|confirmad|recibid)\w*|"
    r"\bya\s+(?:esta|estan|quedo|quedaron)\s+(?:registrad|guardad|confirmad)\w*")
_TRAS_ENVIO = re.compile(r"\bseguimos donde\b|\bretom\w*|\bqueda(?:n|ra)?\s+guardad\w*|\bquedo\s+guardad\w*")
# «será enviada» cuando todavía no se ha enviado (lo decide el estado).
_SERA_ENVIADA = re.compile(r"\b(?:sera|seran|va a ser|van a ser)\s+enviad\w*|\bse (?:enviara|va a enviar)\b")


def promesa_de_proceso(texto: str) -> Optional[str]:
    """N43 (B): el fragmento que promete un plazo, contacto, agenda o retomar
    (texto normalizado), o None."""
    n = norm(texto or "")
    hallado = _PROMESA_PROCESO.search(n)
    if hallado:
        return hallado.group(0)
    for frase in (norm(f) for f in re.split(r"[.!?;¡¿]", texto or "")):
        if _PLAZO.search(frase) and _DEL_PROCESO.search(frase):
            return frase
    suelta = _PROMESA_SUELTA.search(n)
    if suelta:
        return suelta.group(0)
    return None


def promesa_de_envio(texto: str, estado: dict) -> Optional[str]:
    """N44 (5b): «tu solicitud será enviada» cuando no se ha enviado; (11b)
    enviada: «queda guardado», «seguimos donde íbamos», «retomamos»."""
    from . import conductor_estado as ce_
    if ce_.sabido((estado.get("solicitud") or {}).get("enviada")):
        # N44 (11b): enviada, nada de «queda guardado» ni «retomamos».
        hallado = _TRAS_ENVIO.search(norm(texto or ""))
        return hallado.group(0) if hallado else None
    hallado = _SERA_ENVIADA.search(norm(texto or ""))
    return hallado.group(0) if hallado else None


# N44 (5c): el modelo dice que un dato quedó guardado. La fuente de verdad es
# el estado: si el dato no está, es falso.
_DATO_GUARDADO = re.compile(
    r"\b(?P<dato>numero|celular|telefono|correo|email|nombre|direccion|referencia|municipio|datos|"
    r"medidas?|solicitud)\b[^.?!]{0,40}?\b(?:ha sido|fue|quedo|queda|quedaron|esta|ya esta|estan|ya estan)\s+"
    r"(?:bien\s+|correctamente\s+)?(?:registrad|guardad|anotad|confirmad|recibid)\w*|"
    r"\b(?:registre|guarde|anote|recibi)\s+(?:tu|el|la|tus|los)?\s*(?P<dato2>numero|celular|telefono|correo|email|"
    r"nombre|direccion|referencia|datos)\b|"
    r"\banote\s+(?P<cifra>\d+(?:[.,]\d+)?)")
_DATO_A_CAMPO = {"numero": ("telefono",), "celular": ("telefono",), "telefono": ("telefono",),
                 "correo": ("correo",), "email": ("correo",), "nombre": ("nombre",),
                 "referencia": ("referencia",), "datos": ("nombre", "telefono")}


# N51 (B8): «He anotado 20 m² para la pintura y 10 m² para el enchape»: antes
# solo se miraba «anoté 20» (y contra todo el estado, no las medidas).
_ANOTA_MEDIDAS = re.compile(r"\b(?:anote|he anotado|anotamos|tengo anotad\w*|registre|he registrado|registramos|"
                            r"guarde|he guardado|deje anotad\w*|quedan? anotad\w*|quedo anotad\w*)\b[^.?!]{0,120}")
_M2_EN_TEXTO = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:m2|m²|metros cuadrados)")


def _medidas_falsas(texto: str, estado: dict) -> Optional[str]:
    """El fragmento si da por anotada una medida en m² que ningún trabajo tiene."""
    from . import conductor_estado as ce_
    tiene = set()
    for s in estado.get("servicios") or []:
        medida = s.get("medida") or {}
        valor = medida.get("valor") if ce_.sabido(medida) else None
        if isinstance(valor, dict) and valor.get("valor"):
            tiene.add(float(valor["valor"]))
    for hallado in _ANOTA_MEDIDAS.finditer((texto or "").lower().replace("é", "e")):
        for cifra in _M2_EN_TEXTO.findall(hallado.group(0)):
            if float(cifra.replace(",", ".")) not in tiene:
                return hallado.group(0)
    return None


def dato_guardado_falso(texto: str, estado: dict, sesion_datos: Optional[dict] = None) -> Optional[str]:
    """El fragmento si el texto da por guardado un dato que el estado no tiene."""
    from . import conductor_estado as ce_
    datos = sesion_datos or {}
    medidas = _medidas_falsas(texto, estado)
    if medidas:
        return medidas
    for hallado in _DATO_GUARDADO.finditer(norm(texto or "")):
        cifra = hallado.group("cifra")
        if cifra:
            if cifra.replace(",", ".").rstrip("0").rstrip(".") not in json.dumps(ce_.para_modelo(estado)) \
                    and cifra not in json.dumps(ce_.para_modelo(estado)):
                return hallado.group(0)
            continue
        dato = hallado.group("dato") or hallado.group("dato2")
        if dato == "solicitud":
            if not ce_.sabido((estado.get("solicitud") or {}).get("enviada")):
                return hallado.group(0)
            continue
        if dato in ("direccion", "municipio"):
            clave = "direccion" if dato == "direccion" else "ubicacion_municipio"
            if not datos.get(clave):
                return hallado.group(0)
            continue
        if dato.startswith("medida"):
            if not any(ce_.sabido(s.get("medida")) for s in estado.get("servicios") or []):
                return hallado.group(0)
            continue
        if not all(ce_.sabe(estado, c) for c in _DATO_A_CAMPO.get(dato, ())):
            return hallado.group(0)
    return None


# N44 (5d): afirmaciones sobre la empresa que solo puede hacer el equipo (o la
# base de conocimiento aprobada): dónde ha trabajado, disponibilidad de visita
# distinta de la configurada (lunes), cuántas obras, años de experiencia,
# garantías, formas de pago y si el presupuesto alcanza.
_SOBRE_EMPRESA = re.compile(
    r"\b(?:hemos|ya hemos|tenemos)\s+(?:trabajado|hecho|realizado|construido|remodelado)\b[^.?!]{0,50}|"
    r"\btrabajamos\s+(?:en|por)\s+[^.?!]{3,50}|"
    r"\b(?:mas de|cerca de|unos|unas)?\s*(?:\d+|cien|cientos|mil|miles|decenas|varios|varias|muchos|muchas)\s+"
    r"(?:obras|proyectos|clientes|trabajos)\s+(?:realizad|hech|terminad|entregad|ejecutad|atendid)\w*|"
    r"\b(?:anos|ano|decadas?) de (?:experiencia|trayectoria)\b|\bexperiencia de\s+(?:\d+|mas de)[^.?!]{0,20}|"
    r"\bgarantia\s+(?:de|por)\s+[^.?!]{2,30}|\b(?:damos|ofrecemos|tiene|tienen|incluye)\s+garantia\b|"
    r"\b(?:aceptamos|recibimos|puedes pagar|se puede pagar|pagos? (?:con|por|en))\s+[^.?!]{2,40}|"
    r"\b(?:nequi|daviplata|tarjeta de credito|tarjetas? debito|con tarjeta|pse|bancolombia|transferencia\w*|"
    r"consignacion\w*|en efectivo|a cuotas|en cuotas|financiacion|financiamos|credito directo|todas las formas de pago|"
    r"cualquier (?:forma|medio) de pago)\b|"
    # N51 (B5): productos que p8 no vende (solo instala o remodela).
    r"(?<!\bno )\b(?:vendemos|distribuimos|comercializamos|manejamos (?:la marca|marcas|productos|la linea)|"
    r"tenemos (?:en )?(?:stock|inventario|bodega|catalogo de productos)|somos distribuidores)\b[^.?!]{0,40}|"
    r"\b(?:te|le|si te|si le|nos)\s+alcanza\b|\b(?:alcanza|alcanzaria)\s+(?:para|con)\b|"
    r"\bse ajusta\w*\s+a\s+(?:tu|su|ese|este)\s+presupuesto\b|"
    r"\b(?:podemos|se puede|es posible)\s+hacer\w*\s+con\s+(?:ese|este|tu|su)\s+presupuesto\b|"
    r"\bvisitas?\b[^.?!]{0,40}\b(?:martes|miercoles|jueves|viernes|sabados?|domingos?|cualquier dia|"
    r"todos los dias|fines? de semana|entre semana)\b|"
    r"\b(?:martes|miercoles|jueves|viernes|sabados?|domingos?|cualquier dia|fines? de semana)\b[^.?!]{0,30}"
    r"\bvisitas?\b")


_APROBADO_KB: list = []


def _texto_aprobado_kb() -> str:
    """Todas las respuestas aprobadas de la base de conocimiento (normalizadas)."""
    if not _APROBADO_KB:
        try:
            from . import conocimiento
            _APROBADO_KB.append(" ".join(norm(conocimiento.texto_aprobado(e)) for e in conocimiento.entradas()
                                         if e.get("estado") == conocimiento.APROBADO))
        except Exception:  # noqa: BLE001
            _APROBADO_KB.append("")
    return _APROBADO_KB[0]


# N46 (4a): dónde ha trabajado p8 sí se puede decir, con las ciudades y los
# ejemplos del 01 y el 03 (decisión del dueño del 8-dic). Siguen bloqueados el
# número de obras, los años y las garantías (otras ramas de _SOBRE_EMPRESA).
LUGARES_PORTAFOLIO = (
    "popayan", "santander de quilichao", "quilichao", "cali", "medellin", "pereira", "bogota",
    "sena", "universidad autonoma", "uniautonoma", "batallon popayan", "batallon girardot", "batallones",
    "carcel de mujeres", "inpec", "itc", "comfacauca", "conjuntos", "conjunto", "la estacion", "monte sol",
    "monte mayor", "cauca", "valle del cauca", "antioquia", "risaralda")
_LUGAR_TRABAJADO = re.compile(r"^(?:hemos|ya hemos|tenemos)\s+(?:trabajado|hecho|realizado)\b|^trabajamos\s+(?:en|por)\b")
_RELLENO_LUGAR = {"en", "el", "la", "los", "las", "de", "del", "y", "e", "como", "con", "para", "por", "trabajos",
                  "proyectos", "obras", "sede", "sedes", "ciudades", "ciudad", "otras", "varias", "instituciones",
                  "tambien", "entre", "otros", "otras", "residenciales", "residencial", "hemos", "ya", "tenemos",
                  "trabajado", "hecho", "realizado", "trabajamos", "pintura", "a", "al", "edificio", "mujeres"}


def solo_lugares_del_portafolio(fragmento: str) -> bool:
    """N46 (4a): ¿«hemos trabajado en …» nombra solo lugares del 01 y el 03?
    Sin cifras ni años; un municipio que no está en la lista lo bloquea."""
    n = norm(fragmento or "")
    if not _LUGAR_TRABAJADO.search(n) or re.search(r"\d|\banos?\b|\bgarantia", n):
        return False
    resto = f" {re.sub(r'[^a-z ]', ' ', n)} "
    nombrado = False
    for lugar in sorted(LUGARES_PORTAFOLIO, key=len, reverse=True):
        if f" {lugar} " in resto:
            nombrado = True
            resto = resto.replace(f" {lugar} ", " ")
    palabras = [p for p in resto.split() if p not in _RELLENO_LUGAR]
    if not palabras:
        return nombrado
    from .rules import municipios
    texto_resto = " ".join(palabras)
    if municipios.resolver(texto_resto).estado == "exacto" or any(
            municipios.resolver(p).estado == "exacto" for p in palabras if len(p) > 3):
        return False  # otra ciudad («y Pasto»): no se afirma
    return nombrado and len(palabras) <= 2


def afirmacion_sobre_empresa(texto: str, aprobados: str = "") -> Optional[str]:
    """El fragmento si el texto afirma algo de la empresa que no está en lo
    aprobado (base de conocimiento o datos del turno)."""
    n = norm(texto or "")
    respaldo = norm(aprobados or "") + " " + _texto_aprobado_kb()
    for hallado in _SOBRE_EMPRESA.finditer(n):
        fragmento = hallado.group(0).strip()
        if fragmento and solo_lugares_del_portafolio(fragmento):
            continue  # N46 (4a)
        if fragmento and fragmento not in respaldo:
            # Una frase aprobada repetida con otra puntuación también vale.
            frase = next((f for f in (norm(x) for x in re.split(r"[.!?;]", texto or "")) if fragmento in f), "")
            if frase and frase.strip() in respaldo:
                continue
            return fragmento[:60]
    return None

# N23 (2.5): el modelo nunca promete modificar la cotización, la solicitud ni la cita.
_PROMESA = re.compile(
    r"\b(?:actualiz|modific|cambi|corrij|corregi|ajust|reprogram|edit)\w*\s+(?:(?:tu|la|su|el|tus|las)\s+)?"
    r"(?:cotizacion|cotizaciones|solicitud|cita|visita|propuesta|presupuesto|agenda)\b|"
    r"\b(?:cotizacion|solicitud|cita|visita|propuesta)\s+(?:queda|quedara)\s+(?:actualizad|modificad|cambiad)\w*")
# N23 (2.7): saludo del modelo después del primer turno.
# N39: fragmentos de ejemplo copiados del prompt: «(ej.: sala, cocina, baño)»,
# «ej.:», «p. ej.», «etc.)» o una lista corta entre paréntesis («(sala,
# dormitorio, oficina)»). Ver ejemplo_del_prompt().
_EJEMPLO = re.compile(r"\(\s*(?:ej\b|p\.\s*ej\b|por ejemplo\b)|\bej\.\s*:|\bp\.\s*ej\.|\betc\.?\s*\)", re.IGNORECASE)
_LISTA_ENTRE_PARENTESIS = re.compile(r"\((?:\s*[a-záéíóúñü ]{2,25}\s*,){2,}\s*[a-záéíóúñü .]{2,25}\)", re.IGNORECASE)
# N39: el cliente saludó (entonces el «¡Hola!» del modelo en el primer turno vale).
_CLIENTE_SALUDA = re.compile(r"\b(?:hola|holi|buen(?:os|as)|saludos|hey|que tal|como estas|como esta)\b")


def ejemplo_del_prompt(respuesta: str) -> bool:
    """N39: ¿la respuesta trae un fragmento de ejemplo del prompt?"""
    return bool(_EJEMPLO.search(respuesta or "") or _LISTA_ENTRE_PARENTESIS.search(respuesta or ""))


_SALUDO = re.compile(r"(?:^|(?<=[.!?]\s))\s*¡?\s*(?:[Hh]ola(?: de nuevo| otra vez)?|[Bb]uen(?:os|as) "
                     r"(?:d[ií]as|tardes|noches))\b(?:,?\s*[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+)?\s*[!,.]?\s*")


# N29 (Parte 2): la pregunta de bienvenida tampoco va después del primer turno.
_AYUDA_HOY = re.compile(r"¿\s*[Ee]n qu[eé] (?:te )?(?:podemos|puedo|te puedo|te podemos) ayudar(?:te)?"
                        r"(?: hoy)?\s*\?\s*")


# N51 (B10): respuestas de cortesía a un saludo que el cliente no hizo.
_CHARLA_DE_SALUDO = re.compile(r"\b(?:todo marcha bien|todo (?:va )?bien por aqui|(?:muy|todo) bien,? gracias(?: por "
                               r"preguntar)?|aqui (?:todo )?bien|que bueno saludarte|bien y tu)\b")


def quitar_saludo(respuesta: str) -> str:
    """El texto sin «¡Hola!», «Hola,», «¡Hola de nuevo!», «Buenos días» (al
    inicio de una oración) ni «¿En qué podemos ayudarte hoy?» (N29)."""
    if not respuesta or not (_SALUDO.search(respuesta) or _AYUDA_HOY.search(respuesta)):
        return respuesta or ""
    sin = _SALUDO.sub(lambda m: "" if m.start() == 0 else " ", respuesta)
    sin = _AYUDA_HOY.sub(" ", sin)
    sin = re.sub(r"\s{2,}", " ", sin).strip()
    return sin[:1].upper() + sin[1:] if sin else sin

_CIFRA_PRECIO = re.compile(r"\$\s?\d|\d{1,3}(?:\.\d{3})+|\b\d+\s*(?:mil|millones?|pesos)\b", re.IGNORECASE)
# Las afirmaciones de la empresa que exigen un dato aprobado viven en
# conductor_politicas.AFIRMA (garantía, horario, cobertura, plazo, pagos,
# materiales, descuentos, licencias y trámites).
_ES_DIRECCION = re.compile(r"\b(?:calle|carrera|cra|cll|avenida|av|diagonal|transversal|manzana|mz|kr|cl)\b"
                          r"\s*\.?\s*\d|\b(?:numero|no\.?|#)\s*\d+\s*-?\s*\d*|\[direccion\]")
_MARCAS = re.compile(r"\[(?:TELEFONO|CORREO|DIRECCION|DOCUMENTO|NUMERO|NOMBRE)\]")

# Palabras con las que una pregunta pide cada dato (para I1 y los modos).
PIDE_CAMPO = {
    "medida": re.compile(r"medida|cuanto mide|cuantos metros|metros cuadrados|\bm2\b|tamano|\barea\b|largo|ancho"),
    "ubicacion": re.compile(r"ciudad|municipio|barrio|donde (?:queda|es|esta|seria)|ubicacion|en que parte"),
    "plazo": re.compile(r"para cuando|en cuanto tiempo|plazo|que fecha|cuando (?:quieres|necesitas|te gustaria)"),
    "nombre": re.compile(r"tu nombre|como te llamas"),
    "telefono": re.compile(r"celular|telefono|numero de contacto|tu numero|\bwhatsapp\b"),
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
    fragmentos: dict = field(default_factory=dict)    # motivo -> fragmento que lo activó (al log)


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
    """Los mínimos de proponer_cotizacion que faltan (servicio, medida). Una
    medida «no sé» (pendiente de visita) cuenta como dada."""
    nuevos = set(nuevos)
    faltan = []
    if "servicio" not in nuevos and not ce.sabe(estado, "servicio"):
        faltan.append("servicio")
    if not ({"medida", "cantidad"} & nuevos) and not (ce.sabe(estado, "medida") or ce.sabe(estado, "cantidad")):
        faltan.append("medida")
    return faltan


def misma_pregunta(a: str, b: str) -> bool:
    return bool(a and b) and (a == b or difflib.SequenceMatcher(None, a, b).ratio() >= 0.85)


def campos_preguntados(pregunta: str) -> set:
    return {c for c, regex in PIDE_CAMPO.items() if regex.search(pregunta or "")}


# ---------------------------------------------------------------------------
# N29 (Parte 1): una sola pregunta por paso en cada respuesta
# ---------------------------------------------------------------------------
# Los pasos que el modelo y la regla pueden preguntar a la vez, más la oferta
# de seguir. Se compara por paso y por texto normalizado; se queda la última
# (la de la regla, que siempre va al final) y se quita la oración anterior.
CAMPOS_UNA_VEZ = ("nombre", "telefono", "correo", "ubicacion")
_PIDE_SEGUIR = re.compile(r"\b(?:seguimos|continuamos|avanzamos|seguir|continuar|avanzar)\s+con\s+(?:la|tu)\s+"
                          r"cotizacion\b")
_PREGUNTA_SUELTA = re.compile(r"¿[^¿?]*\?")
_ENTRADA_DE_PREGUNTA = re.compile(r"^(?:para|y|entonces|ahora|por favor)\b", re.IGNORECASE)


def pasos_de_pregunta(pregunta: str) -> set:
    """Los pasos que pide una pregunta (de CAMPOS_UNA_VEZ, o «seguir»)."""
    n = norm((pregunta or "").replace("¿", " "))
    pasos = {c for c in CAMPOS_UNA_VEZ if PIDE_CAMPO[c].search(n)}
    if _PIDE_SEGUIR.search(n):
        pasos.add("seguir")
    return pasos


def _inicio_oracion(texto: str, pos: int) -> int:
    corte = max(texto.rfind(s, 0, pos) for s in (". ", "! ", "? ", "\n"))
    return 0 if corte < 0 else corte + (1 if texto[corte] == "\n" else 2)


def sin_preguntas_duplicadas(texto: str) -> str:
    """El texto con cada pregunta de paso (nombre, celular, correo, ubicación,
    «¿Seguimos con la cotización?») una sola vez, y sin preguntas idénticas.
    Se queda la última; de las anteriores se quita la pregunta y, si la
    oración solo la introducía («Para que…,»), también su entrada. Una entrada
    corta propia («Entiendo,») queda como oración («Entiendo.»)."""
    preguntas = list(_PREGUNTA_SUELTA.finditer(texto or ""))
    if len(preguntas) < 2:
        return texto or ""
    vistas_texto, vistos_pasos, quitar = [], set(), []
    for m in reversed(preguntas):
        n = norm(m.group(0).replace("¿", " ").replace("?", " "))
        pasos = pasos_de_pregunta(m.group(0))
        if (pasos & vistos_pasos) or any(misma_pregunta(n, v) for v in vistas_texto):
            quitar.append(m)
        else:
            vistas_texto.append(n)
            vistos_pasos |= pasos
    for m in quitar:  # de atrás hacia adelante: las posiciones siguen valiendo
        inicio = _inicio_oracion(texto, m.start())
        entrada = texto[inicio:m.start()].strip().rstrip(",:;").strip()
        if entrada and not _ENTRADA_DE_PREGUNTA.match(entrada) and len(entrada.split()) <= 6:
            nuevo = entrada if entrada.endswith((".", "!")) else entrada + "."
        else:
            nuevo = ""
        texto = texto[:inicio] + nuevo + " " + texto[m.end():].lstrip(" ")
    texto = re.sub(r"[ \t]{2,}", " ", texto)
    texto = re.sub(r" +\n", "\n", texto).strip()
    return texto[:1].upper() + texto[1:] if texto else texto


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
        if _PISOS_DEL_INMUEBLE.search(norm(str(act.get("evidencia") or ""))):
            # N43 (C): «casa de dos pisos» son los pisos de la casa, no una
            # cantidad del trabajo (el enchape dejaba de medirse en m²).
            return None, PISOS_NO_ES_CANTIDAD
        v = _numero(valor)
        return (int(v), None) if v is not None and v == int(v) and 1 <= v <= 1000 else (None, TIPO_INVALIDO)
    if nombre == "medida":
        crudo = str(valor if not isinstance(valor, dict) else valor.get("valor"))
        if norm(crudo) in NO_SABE or rv.es_no_se(crudo):  # N18: «ni idea», «no tengo las medidas»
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
        if nombre == "ubicacion" and (_ES_DIRECCION.search(norm(texto)) or "[direccion]" in texto.lower()):
            # «calle 17E bis número 45» no es un barrio: es una referencia
            # (conductor_datos la retiene; se confirma en la toma de datos).
            return None, DIRECCION_NO_ES_BARRIO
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
    respuesta = unificar_nombre(re.sub(r"\s+", " ", str(datos.get("respuesta") or "")).strip())  # N44 (2)
    # N38: el texto tal como lo escribió el modelo. RESPUESTA_VACIA se mide
    # sobre él, no sobre lo que queda tras quitar la pregunta del flujo
    # («Perfecto. ¿Me compartes tu teléfono?» no es vacía: su pregunta la
    # quita PREGUNTA_DEL_FLUJO y ese es el motivo, no «respuesta_vacia»).
    del_modelo = respuesta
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
    if respuesta:
        from . import registro_modelo
        tuteada = registro_modelo.a_tuteo(respuesta)  # N37 (Parte 5): el chat tutea
        if tuteada != respuesta:
            respuesta = tuteada
            descartadas.append(TUTEO_CORREGIDO)
    if respuesta and (int(estado.get("turnos") or 0) >= 1 or not _CLIENTE_SALUDA.search(norm(mensaje))):
        # N39: también en el primer turno si el cliente no saludó («Anoto: casa,
        # 2 pisos. ¡Hola! Para poder…»).
        sin_saludo = quitar_saludo(respuesta)
        if sin_saludo != respuesta and sin_saludo:
            respuesta = sin_saludo
            descartadas.append(SALUDO_A_MITAD)
    if respuesta and int(estado.get("turnos") or 0) >= 1 and not _CLIENTE_SALUDA.search(norm(mensaje)) \
            and _CHARLA_DE_SALUDO.search(norm(respuesta)):
        # N51 (B10): «que más» a mitad de conversación no es un saludo: el
        # modelo contestó «Todo marcha bien por aquí»; responden las reglas.
        motivos.append(RESPUESTA_VACIA)
    if respuesta:
        from . import seguridad
        aprobados_texto = " ".join(list(contexto.get("datos_empresa") or []) + list(contexto.get("aprobados_estado") or [])) \
            + " " + _texto_aprobado_kb()
        if seguridad.activa("FILTRO_INYECCION") and seguridad.es_filtracion(respuesta, aprobados_texto):
            motivos.append(FILTRACION_PROMPT)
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
    fragmentos = {}
    if respuesta:
        motivos_respuesta, fragmentos = _revisar_respuesta(respuesta, accion, campo_pedido, estado, mensaje,
                                                           contexto, aplicables, del_modelo)
        motivos += motivos_respuesta
    if respuesta and not motivos:
        # N52 (3): al final, para no tapar otros motivos (el eco de un celular
        # del cliente se rechaza como eco_datos_personales, no se limpia).
        from . import seguridad
        if seguridad.activa("ENLACES"):
            limpia = seguridad.limpiar_enlaces(respuesta)
            if limpia != respuesta:
                descartadas.append(ENLACE_EXTERNO)
                if len(re.sub(r"\W", "", limpia)) < 10:
                    motivos.append(ENLACE_EXTERNO)  # sin el enlace no queda respuesta: responden las reglas
                respuesta = limpia
    if motivos:
        return Revision(False, motivos=sorted(set(motivos)), descartadas=descartadas, actualizaciones=aplicables,
                        faltan=faltan, accion=propuesta, fragmentos=fragmentos)
    plan = {"accion": accion, "campo": campo_pedido, "respuesta": respuesta}
    return Revision(True, plan=plan, descartadas=descartadas, actualizaciones=aplicables, faltan=faltan,
                    accion=propuesta)


def _revisar_respuesta(respuesta: str, accion: str, campo_pedido: Optional[str], estado: dict, mensaje: str,
                       contexto: dict, aplicables: list, del_modelo: str = "") -> tuple:
    """(motivos, {motivo: fragmento que lo activó}). del_modelo: el texto
    original del modelo (antes de quitar la pregunta del flujo), para
    RESPUESTA_VACIA (N38)."""
    from . import conductor_politicas as pol
    from . import llm_cliente, validador_asesor
    motivos, fragmentos = [], {}
    n = norm(respuesta)
    # Lo aprobado: DATOS_EMPRESA y el estado de la solicitud (la visita y su
    # fecha, por coordinar, enviada, persona solicitada).
    aprobados = " ".join(list(contexto.get("datos_empresa") or []) + list(contexto.get("aprobados_estado") or []))
    # Cifras: solo las del mensaje, el estado o los datos aprobados.
    permitidos = [mensaje, aprobados, str(ce.para_modelo(estado))] + list(contexto.get("cifras_extra") or [])
    inventadas = validador_asesor.cifras_inventadas(respuesta, permitidos)
    precio = _CIFRA_PRECIO.search(respuesta)
    if inventadas or (precio and not _CIFRA_PRECIO.search(aprobados)):
        motivos.append(DATO_NO_APROBADO)
        fragmentos[DATO_NO_APROBADO] = precio.group(0) if precio else " ".join(sorted(map(str, inventadas)))[:40]
    n_aprobados = norm(aprobados)
    tema = contexto.get("tema")
    for nombre, fragmento in pol.afirmaciones(n):
        if nombre == "materiales":
            # Repetir una frase aprobada (p. ej. la de la garantía) no es inventar.
            if not pol.ambas_modalidades(n) and not pol.en_frase_aprobada(n, fragmento, n_aprobados):
                motivos.append(MATERIALES_UNA_MODALIDAD)
                fragmentos[MATERIALES_UNA_MODALIDAD] = fragmento
        elif not pol.AFIRMA[nombre].search(n_aprobados):
            motivos.append(DATO_NO_APROBADO)
            fragmentos.setdefault(DATO_NO_APROBADO, fragmento)
    # Entrada: el cliente preguntó por un tema de política.
    if tema == "materiales" and not pol.ambas_modalidades(n):
        motivos.append(MATERIALES_UNA_MODALIDAD)
        fragmentos.setdefault(MATERIALES_UNA_MODALIDAD, n[:60])
    elif tema and tema != "materiales" and contexto.get("tema_sin_respaldo") \
            and not any(nucleo in n for nucleo in pol.NUCLEOS_SEGUROS):
        motivos.append(POLITICA_SIN_RESPALDO)
        fragmentos[POLITICA_SIN_RESPALDO] = n[:60]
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
    from . import anclaje, registro_modelo
    if accion == "responder" and not contexto.get("fase_datos") and not agregada \
            and registro_modelo.es_vacia(del_modelo or respuesta, mensaje):
        motivos.append(RESPUESTA_VACIA)  # N37 (Parte 4)
        fragmentos[RESPUESTA_VACIA] = n[:60]
    if ejemplo_del_prompt(respuesta):
        motivos.append(EJEMPLO_DEL_PROMPT)  # N39
        fragmentos[EJEMPLO_DEL_PROMPT] = (_EJEMPLO.search(respuesta) or _LISTA_ENTRE_PARENTESIS.search(respuesta)
                                          ).group(0)[:60]
    sin_anclaje = anclaje.fuera_de_anclaje(respuesta, mensaje, estado.get("servicios") or [], aprobados)
    if sin_anclaje:
        motivos.append(SIN_ANCLAJE)
        fragmentos[SIN_ANCLAJE] = ", ".join(sin_anclaje)[:60]
    promesa = _PROMESA.search(n)
    if promesa:
        motivos.append(PROMESA_DE_CAMBIO)
        fragmentos[PROMESA_DE_CAMBIO] = promesa.group(0)[:60]
    marcador = marcador_sin_reemplazar(respuesta)
    if marcador:
        motivos.append(MARCADOR_SIN_REEMPLAZAR)  # N44 (2)
        fragmentos[MARCADOR_SIN_REEMPLAZAR] = marcador[:60]
    proceso = promesa_de_proceso(respuesta) or promesa_de_envio(respuesta, estado)
    if proceso:
        motivos.append(PROMESA_DE_PROCESO)  # N43 (B) / N44 (5b)
        fragmentos[PROMESA_DE_PROCESO] = proceso[:60]
    guardado = dato_guardado_falso(respuesta, estado, contexto.get("datos_sesion"))
    if guardado:
        motivos.append(DATO_GUARDADO_FALSO)  # N44 (5c)
        fragmentos[DATO_GUARDADO_FALSO] = guardado[:60]
    empresa = afirmacion_sobre_empresa(respuesta, aprobados)
    if empresa:
        motivos.append(AFIRMACION_SOBRE_EMPRESA)  # N44 (5d)
        fragmentos[AFIRMACION_SOBRE_EMPRESA] = empresa
    modo = estado.get("modo")
    if modo in (modos.CONTACTO, modos.ENVIADA, modos.CERRADA) and (
            accion in ("preguntar_dato", "proponer_cotizacion") or (preguntados & set(PIDE_CAMPO))):
        motivos.append(PREGUNTA_SIN_PENDIENTE)
    trabajo = pregunta_de_trabajo(respuesta)
    if trabajo and ce.sabe(estado, "servicio"):
        motivos.append(PREGUNTA_TRABAJO_YA_CONOCIDO)  # N45 (1c)
        fragmentos[PREGUNTA_TRABAJO_YA_CONOCIDO] = trabajo[:60]
    agenda = agenda_fuera_de_flujo(respuesta, aprobados) if contexto.get("paso") != "horario" else None
    if agenda:
        motivos.append(AGENDA_FUERA_DE_FLUJO)  # N48 (3b)
        fragmentos[AGENDA_FUERA_DE_FLUJO] = agenda[:60]
    comodin = comodin_del_modelo(respuesta, mensaje, aprobados)
    if comodin:
        motivos.append(COMODIN_DEL_MODELO)  # N49b (1a)
        fragmentos[COMODIN_DEL_MODELO] = comodin[:60]
    niega = _NIEGA_PRECIOS.search(n)
    if niega:
        motivos.append(NIEGA_PRECIOS)  # N46 (2d)
        fragmentos[NIEGA_PRECIOS] = niega.group(0)[:60]
    lineal = _METROS_LINEALES.search(n)
    if lineal:
        motivos.append(PIDE_METROS_LINEALES)  # N45 (2b)
        fragmentos[PIDE_METROS_LINEALES] = lineal.group(0)[:60]
    return motivos, fragmentos


# N45 (1c): «¿Qué trabajo tienes en mente?», «¿Qué trabajo quieres hacer?»,
# «¿Qué tipo de proyecto…?», «Cuéntame qué trabajo…» con un trabajo ya en la
# ficha: responden las reglas con la pregunta siguiente del trabajo anotado.
_PREGUNTA_TRABAJO = re.compile(
    r"¿\s*(?:y\s+)?(?:qu[eé]|cu[aá]l(?:es)?)\s+(?:trabajo|tipo de (?:proyecto|obra|trabajo|servicio)|proyecto|obra|"
    r"servicio)s?\b[^?]*\?|"
    r"¿\s*(?:en\s+)?(?:qu[eé]|cu[aá]l)\s+(?:proyecto|obra)[^?]*\?|"
    r"¿\s*tienes\s+(?:alg[uú]n|un)\s+(?:proyecto|trabajo|obra)[^?]*\?|"
    r"\bcu[eé]ntame\s+(?:qu[eé]|cu[aá]l)\s+(?:trabajo|proyecto|obra)[^.?!]*[.?!]?|"
    r"\bsi\s+tienes\s+un\s+trabajo\s+en\s+mente[^.?!]*[.?!]?|"
    r"\bespero la descripci[oó]n del trabajo[^.?!]*[.?!]?", re.IGNORECASE)
# N45 (2b): «metros lineales» sin explicar: la pregunta la hacen las reglas
# («el largo de la reja, de punta a punta, en metros»).
# N46 (2d): negar que se dan precios (el 04 tiene rangos de referencia).
_NIEGA_PRECIOS = re.compile(r"\bno (?:damos|manejamos|podemos dar|te podemos dar|te puedo dar|puedo darte|doy|te doy|"
                            r"damos ningun|se dan|ofrecemos|tenemos) (?:los |un |una |ningun |ninguna )?"
                            r"(?:precios?|valor(?:es)?|cifras?|tarifas?|numeros?)\b|\bprecios? por adelantado")
_METROS_LINEALES = re.compile(r"\bmetros? lineales?\b|\bml\b")


def pregunta_de_trabajo(texto: str) -> str:
    """El fragmento que vuelve a pedir el trabajo, o «»."""
    m = _PREGUNTA_TRABAJO.search(texto or "")
    return m.group(0) if m else ""


def sin_pregunta_de_trabajo(texto: str) -> str:
    """El texto sin las preguntas que piden el trabajo (N45, 1c)."""
    salida = _PREGUNTA_TRABAJO.sub(" ", texto or "")
    salida = re.sub(r"[ \t]+", " ", salida)
    salida = re.sub(r"\n{3,}", "\n\n", salida).strip()
    return salida if re.search(r"\w", salida) else ""


def correccion(motivos: list, acciones=None, faltan=None) -> str:
    """Lo que se le explica al modelo en el reintento: qué falló, las acciones
    permitidas en este modo y estado, y qué se espera."""
    partes = [EXPLICACIONES[m] for m in motivos if m in EXPLICACIONES]
    if faltan:
        partes.append("Falta: " + ", ".join(NOMBRE_MINIMO.get(f, f) for f in faltan) + ".")
    if acciones:
        partes.append("ACCIONES_PERMITIDAS ahora: " + ", ".join(acciones) + ".")
    return "Tu salida anterior fue rechazada. " + " ".join(partes) + " Devuelve el JSON corregido."
