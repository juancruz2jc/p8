# -*- coding: utf-8 -*-
# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/rules/conversation_manager.py
# -----------------------------------------------------------------------------
# MOTOR DE REGLAS (máquina de estados) del chatbot: árbol de servicios
# (Fase 1), autorización de datos, captura de datos (Fase 3), resumen, cierre y
# dudas finales. Aquí están casi TODOS los textos que ve el cliente.
# - Modo conductor (conductor.activo()): la toma de datos va en el orden de
#   conductor_config.ORDEN_DATOS (nombre, celular, correo, mapa), sin área,
#   plazo ni detalles, y salta los pasos ya completos (_saltar_conocidos);
#   al aceptar, conductor_datos.al_aceptar pasa lo retenido a sesion.datos.
# - Cambiar una pregunta de datos: CAMPOS_CONTACTO (orden = orden en que se
#   pregunta). Campo NUEVO: agrégalo ahí + su validación en
#   regex_validators.validar_y_normalizar + ETIQUETAS_CAMPO + en
#   _generar_ficha_proyecto + en apps/chatbot/views.py + modelo ProjectInquiry.
# - Botones de un paso: OPCIONES_CAMPO_CONTACTO o el método _opciones_<paso>.
# - Proyecto especial (no es un servicio del catálogo): PROYECTOS_ESPECIALES;
#   objeto que no se maneja: OBJETOS_FUERA_DE_CATALOGO_REGEX.
# - Campo nuevo de la sesión: en SesionChat + router._ESTADO_FIELDS +
#   router._cargar_sesion_fsm.
# - Precios: NUNCA aquí; salen de chatbot_p8/data/arbol_servicios.json.
# - Texto escrito que no es una opción: lo responde el asesor IA con
#   contexto (_al_asesor / _contexto_paso), nunca "No reconocí" si es frase.
# - Paquetes (¿completo o una parte?): _ofrecer_paquete / _avanzar_paquete.
# - Corregir datos: SOLO en el resumen final («Corregir un dato»), medidas
#   incluidas. A mitad de la toma de datos se responde
#   MENSAJE_CORREGIR_AL_FINAL (_diferir_correccion) y se anota en
#   datos["correcciones_pedidas"] para recordárselo en el resumen.
# - Lo que el asesor IA sabe de la cotización: contexto_conversacion().
# - PERFIL DEL CLIENTE (casa, negocio, empresa, entidad, intermediario):
#   se detecta en lo que escribe antes de la toma de datos
#   (analizar_mensaje_cliente -> perfiles.acumular) y, si no quedó claro,
#   se pregunta UNA vez después del correo (_avanzar_perfil_cliente). Las
#   palabras y la pregunta están en perfiles.py. No toca el puntaje.
# - TOMA DE DATOS: cada pregunta lleva "Paso X de N: " (_paso_de); no al
#   corregir un dato desde el resumen.
# - N33: la línea «Área» del resumen (_area_del_resumen) nombra los trabajos
#   por medir sin «(por definir en la visita)» y con «y» entre los dos últimos.
# Probar: python manage.py test apps.chatbot  y
#         python -m pytest apps/chatbot/test_volver_arbol.py apps/chatbot/test_mejoras_conversacion.py
#         apps/chatbot/test_respuestas_modelo.py
# N45: aceptación escrita del consentimiento (acepta_escrito: «ah bueno sí»);
# sin un celular ni un correo válidos no hay resumen ni envío
# (_tiene_contacto); aviso de viáticos con costo_visita.MUNICIPIOS_SIN_VIATICOS;
# la nota «Precio de referencia…» solo con un rango; sin «pronto».
# =============================================================================
"""
conversation_manager.py
========================
Máquina de estados (FSM) del motor de reglas. Implementa:

    saludo / FAQ libre
        -> Fase 1: árbol de necesidad (categoría -> [submenú] -> servicio),
           navegado por botones (ver `apps.chatbot.engine.rules.servicios_catalogo`)
        -> Fase 2: identificación de roles (interna/silenciosa; solo se
           vuelve pregunta visible si la navegación no resolvió un único
           servicio — ver `_avanzar_arbol`, rama de desambiguación)
        -> autorización de tratamiento de datos (Ley 1581 de 2012; ver
           `_avanzar_arbol_autorizacion`)
        -> Fase 3: captura de contacto (observaciones, nombre, celular,
           correo, horario de la visita) -> ficha de proyecto

En cualquier punto de la Fase 1/2, el usuario puede tocar "Tengo una duda,
hablar con el asesor" para pasar a modo IA sin perder el punto del árbol
donde iba (`router.py` lo retoma con `reanudar_o_iniciar_arbol`).

Todos los menús salvo el primero (categorías), y cada pregunta de Fase 3,
ofrecen "← Volver": retrocede UN paso restaurando un snapshot de
`SesionChat.arbol_historial` (ver `_apilar_estado` / `_volver` /
`_volver_contacto`). El historial vive en `intake_state`, así que sobrevive
al cierre/reapertura del widget igual que el resto del estado del árbol.

Independiente de Django: trabaja en memoria sobre un `SesionChat` que el
llamador (`router.py`) reconstruye/persiste turno a turno a partir del
campo `ChatSession.intake_state` (JSON), en vez de depender de cookies de
sesión de Django.
"""

import copy
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from . import medidas_ejemplo as medidas
from . import municipios as mun
from . import idea_cliente
from . import perfiles as pf
from .calificacion import calificar
from .comprension_turno import (Comprension, ComprensionTurno, comprender_por_reglas, es_interrogativa,
                                parece_pregunta)
from . import regex_validators as rv
from . import ubicacion as ub
from . import servicios_catalogo as catalogo
from .nlp_engine import clasificar_intencion, Intencion


# Fase 3: reutiliza la captura de contacto que ya existía para la vieja
# entrevista de 8 preguntas (retirada — ver Paso 3 del rediseño). Los dos
# primeros campos (ubicación) son nuevos: se piden antes de "observaciones"
# porque son información del PROYECTO, no de contacto personal, y disparan
# la política de viáticos (ver `_requiere_aviso_viaticos`) antes de seguir.
# "area_m2"/"plazo_dias" (addendum: reconstrucción del Módulo 3)
# reutilizan validadores que ya existían en `regex_validators.py` desde la
# vieja entrevista de 8 preguntas, sin tocarlos — solo se re-conectaron
# aquí. El presupuesto del cliente ya NO se pregunta (addendum posterior:
# con la política de precio fijo, sin rebajas ni negociación, no aporta
# valor accionable); `ProjectInquiry.presupuesto_cliente` sigue existiendo
# para registrarlo a mano desde el admin, y el validador
# `rv.extraer_presupuesto` se conserva sin uso desde el chatbot. Van después de la ubicación (siguen siendo datos del PROYECTO) y
# antes de "observaciones", que queda como cierre de la parte de proyecto
# antes de pasar a los datos de contacto personal.
# "observaciones" reemplaza a las demás preguntas de perfilamiento que el
# árbol de botones ya resolvió estructuralmente sin necesidad de
# preguntarlas en texto libre.
#
# Fuera de alcance explícito para esta etapa (ver TEMPLATE_SISTEMA en
# `chatbot_p8/src/prompts.py`, sección "INFORMACIÓN FUERA DE ALCANCE"): la
# Fase 3 NUNCA debe pedir cédula del ejecutor/contratista, certificados de
# trabajo en alturas, afiliación a ARL, ni términos de pago — eso se
# gestiona en el proceso administrativo, después de la visita técnica. Si
# se amplía esta lista en el futuro, mantener esa restricción.
# Días y horario de visita: UN SOLO LUGAR para los textos del paso de agenda.
# DATO POR CONFIRMAR con el dueño (docs/modo_conductor.md, «Hoja de validación
# del dueño»); la regla real de franjas está en apps/agenda/disponibilidad.py.
DIAS_VISITA = "los lunes, de 8 a. m. a 6 p. m."
TEXTO_DIAS_VISITA = f"Agendamos visitas {DIAS_VISITA}"

CAMPOS_CONTACTO = [
    # El PERFIL del cliente ya NO se pregunta (un cliente leyó "¿cuál de estas
    # opciones te describe mejor?" como discriminación: "¿si soy maestro me
    # tratan mejor?"). Ahora se INFIERE de la conversación desde el primer
    # mensaje (ver `analizar_mensaje_cliente` y `rv.inferir_perfil`) y nunca
    # se le muestra al cliente. Si algún día se quiere volver a preguntar,
    # agregar aquí ("perfil", "<pregunta>") y sus botones en
    # OPCIONES_CAMPO_CONTACTO["perfil"] (siguen definidos).
    # Punto en el mapa (solo después de la autorización de datos). Con el
    # punto se estima el municipio (que el cliente confirma) y la dirección
    # aproximada; "No puedo usar el mapa" lleva al camino escrito
    # (municipio del catálogo DIVIPOLA + dirección). Ver `_avanzar_ubicacion`.
    ("ubicacion", "Marca en el mapa el lugar de la obra: toca «Usar mi ubicación» o toca el "
                  "mapa y arrastra el punto, y luego «Confirmar punto». Si no puedes usar el "
                  "mapa, toca «No puedo usar el mapa»."),
    ("ubicacion_municipio", "¿En qué ciudad o municipio se realizaría el proyecto?"),
    ("ubicacion_zona", "¿Esa zona es urbana o rural?"),
    # Sin dirección exacta el equipo no puede llegar a la visita técnica:
    # pasa a `ProjectInquiry.direccion` y a la `Appointment.ubicacion`.
    ("direccion", "¿Cuál es la dirección exacta del lugar del trabajo? Por ejemplo: "
                  "'Carrera 9 # 4-35, barrio Valencia'. Si es zona rural, escribe la "
                  "vereda y una referencia para llegar."),
    # Texto libre, tratado como "observaciones" (se puede guardar tal cual).
    ("referencia", "¿Alguna referencia para llegar? Por ejemplo: 'casa de dos pisos frente a "
                   "la cancha'. Si no hace falta, escribe 'no'."),
    ("area_m2", "¿Cuál es el área aproximada del proyecto? Puede ser en m² (por ejemplo, 40) "
                "o el ancho por el largo (por ejemplo, 6 por 12). Si no la sabes, escribe "
                "'no sé' y la tomamos en la visita técnica."),
    ("plazo_dias", "¿En cuánto tiempo esperas tener listo el proyecto? "
                    "Por ejemplo, '2 meses' o '15 días'. Si aún no lo sabes, escribe 'no sé'."),
    ("observaciones", "¿Hay algún detalle adicional de tu proyecto que debamos tener en cuenta? (si no, escribe 'no')"),
    ("nombre", "Para que nuestro equipo te contacte, ¿cuál es tu nombre completo?"),
    ("celular", "¿Cuál es tu número de celular de contacto?"),
    ("email", "¿Cuál es tu correo electrónico?"),
    # Perfil del cliente: solo si no se detectó en la conversación, UNA vez
    # y sin reintentos (lo que no se entienda queda "por definir"). No sale
    # en el resumen ni en «Corregir un dato»: lo corrige el equipo en el
    # panel. Ver _avanzar_perfil_cliente y perfiles.py.
    ("perfil_cliente", pf.PREGUNTA_PERFIL),
    # Agendamiento de la visita: SIEMPRE el último paso, para que elegir la
    # franja y crear la cita ocurran en el mismo request (así otra
    # conversación no alcanza a tomar ese horario entre medio). Las franjas
    # (solo lunes, de 8 a. m. a 6 p. m., de 2 horas) y la disponibilidad real
    # contra la agenda del panel las da el `agenda` inyectado en
    # `ConversationManager` (ver apps/agenda/disponibilidad.py); el usuario
    # elige en un menú desplegable (clave `selector` de la respuesta), no
    # escribe la fecha. Sin `agenda` (tests de lógica pura) el paso se omite.
    ("horario_visita",
     "Último paso: elige el día y la hora de tu visita técnica en el menú de abajo. "
     + TEXTO_DIAS_VISITA),
]

# "Contar mi idea con mis palabras" (ver `idea_cliente.py` y `_procesar_idea`).
SENTINEL_CONTAR_IDEA = "__contar_idea__"
ETIQUETA_CONTAR_IDEA = "Contar mi idea con mis palabras"
SENTINEL_IDEA_CONFIRMAR = "__idea_confirmar__"
SENTINEL_IDEA_CORREGIR = "__idea_corregir__"
# Botones de "Entendí esto: ... ¿es correcto?" (capa de intención y "Contar mi idea").
ETIQUETA_IDEA_CONFIRMAR = "Confirmar"
ETIQUETA_IDEA_AJUSTAR = "Ajustar"
SENTINEL_IDEA_NINGUNO = "__idea_ninguno__"
SENTINEL_IDEA_CORREGIR_AREA = "__idea_corregir_area__"
SENTINEL_IDEA_VER_MAS = "__idea_ver_mas__"
# Un grupo de servicios dudosos muestra primero los 5 más probables.
MAX_OPCIONES_DUDOSO = 5
MENSAJE_PIDE_AREA_IDEA = ("¿Cuál es el área en m²? Escribe el número (por ejemplo, 12) "
                          "o las medidas (por ejemplo, 3 por 4).")
PREFIJO_IDEA_SERVICIO = "__idea_servicio__"
# Pasos de menú del árbol donde una descripción libre larga se trata como idea.
PASOS_MENU_ARBOL = ("categoria", "grupo", "subgrupo", "servicio", "desambiguacion")
MENSAJE_PIDE_IDEA = (
    "Cuéntame tu idea con tus palabras: qué quieres hacer, más o menos de qué tamaño y "
    "para cuándo. Por ahora no escribas tus datos de contacto; te los pido después."
)

# ---------------------------------------------------------------------------
# Mejoras de conversación (diciembre de 2026, pruebas con clientes):
# medidas en lenguaje natural, "no sé" -> pendiente para la visita, servicios
# que no están en el catálogo ("trabajo especial"), materiales cuando el
# cliente elige solo mano de obra, dudas después de registrar la solicitud y
# memoria de lo que el cliente contó al asesor ("necesidad").
# Pruebas: apps/chatbot/test_mejoras_conversacion.py.
# ---------------------------------------------------------------------------
SENTINEL_AREA_NO_SE = "__area_no_se__"
ETIQUETA_AREA_NO_SE = "No sé las medidas"
SENTINEL_MATERIALES = "__materiales__"
ETIQUETA_MATERIALES = "¿Qué materiales necesito?"
SENTINEL_PERSONALIZADO_SI = "__personalizado_si__"
SENTINEL_PERSONALIZADO_LISTA = "__personalizado_lista__"
SENTINEL_SEGUIR_SOLICITUD = "__seguir_solicitud__"
ETIQUETA_SEGUIR_SOLICITUD = "Seguir con mi solicitud"
SENTINEL_COSTO_TOTAL = "__costo_total__"
SENTINEL_FIN_CONVERSACION = "__fin_conversacion__"
# Al registrar la solicitud no se corta la charla: se invita a preguntar.
PREGUNTA_DUDAS_FINAL = (
    "¿Te queda alguna duda? Por ejemplo, cuánto saldría todo más o menos o qué "
    "materiales podrías necesitar. Escríbeme o toca una opción; si no, ya terminamos."
)
# Campos de Fase 3 que, si el cliente no los sabe, quedan para la visita
# técnica (no se insiste ni se cuentan como error). Valor: cómo se nombran.
CAMPOS_PENDIENTES_VISITA = {"area_m2": "las medidas", "plazo_dias": "el plazo"}
AREA_POR_MEDIR = "por medir en la visita"  # N31 (Parte 2): resumen, solicitud y panel
MEDIDA_MENCIONADA_RESUMEN = " (el cliente mencionó unos {m2})"  # N39: solo el número normalizado


def _notas_del_conductor(sesion) -> list:
    """N31 (Parte 1): las notas que dejó el conductor en su estado (p. ej. una
    medida que el cliente no asignó a ningún trabajo)."""
    from .. import conductor_estado
    estado = (getattr(sesion, "capa", None) or {}).get(conductor_estado.CLAVE) or {}
    return [str(n) for n in estado.get("notas_solicitud") or []]


def _estado_conductor(sesion) -> dict:
    from .. import conductor_estado
    return (getattr(sesion, "capa", None) or {}).get(conductor_estado.CLAVE) or {}


def _nombre_sin_marcas(nombre: str) -> str:
    """«Pintura de unos 30 m²» / «Rejas (por definir en la visita)» -> el trabajo."""
    nombre = re.sub(r"\s*\(por definir en la visita\)", "", nombre or "")
    return re.sub(r"\s+de unos \d.*$", "", nombre).strip()


def servicios_de_la_solicitud(sesion) -> list:
    """N40: los nombres de los servicios de la solicitud: los ya pasados a ella
    y los de la ficha del conductor que aún no, sin repetir (por la clave sin
    palabras de introducción: «Poner unas rejas» = «Rejas»)."""
    from .. import conductor_estado as ce
    nombres, claves = [], set()
    for s in sesion.servicios_acumulados:
        nombre = re.sub(r"\s*\(por definir en la visita\)", "", s.get("nombre") or "").strip()
        clave = ce.clave_suelta(_nombre_sin_marcas(nombre))
        if not nombre or clave in claves:
            continue
        claves.add(clave)
        if s.get("conductor_clave"):
            claves.add(ce.clave_suelta(s["conductor_clave"]))
        nombres.append(nombre)
    for s in _estado_conductor(sesion).get("servicios") or []:
        if not ce.sabido(s.get("tipo")) or ce.clave_suelta(s.get("clave") or "") in claves:
            continue
        claves.add(ce.clave_suelta(s.get("clave") or ""))
        nombres.append(str(s["tipo"]["valor"]))
    return nombres


def repite_servicio_listado(sesion, texto: str) -> bool:
    """N40: ¿«Tu idea» / «Detalles» solo repiten un servicio ya listado
    («poner unas rejas» con «Rejas» en la lista)?"""
    from .. import conductor_estado as ce
    clave = ce.clave_suelta(texto or "")
    return bool(clave) and any(ce.clave_suelta(_nombre_sin_marcas(s.get("nombre") or "")) == clave
                               for s in sesion.servicios_acumulados)


def _medida_mencionada_m2(sesion) -> str:
    """N39: «30 m²» (el número ya analizado por el conductor, con coma decimal)
    si el cliente dijo una medida sin precisar de qué trabajo; si no, "".
    Nunca lleva la frase del cliente: solo el número normalizado."""
    from .. import conductor_estado
    estado = (getattr(sesion, "capa", None) or {}).get(conductor_estado.CLAVE) or {}
    valor = estado.get("medida_mencionada")
    if not valor:
        return ""
    return f"{float(valor):g}".replace(".", ",") + " m²"


NOTA_SIN_CANTIDAD = (  # N21: ventanas y mesones
    "_Como todavía no sabemos cuántos son, no puedo calcular un total: te dejo el "
    "precio de referencia por unidad, y el total lo calculamos con la cantidad que "
    "confirmemos en la visita técnica gratuita._"
)
NOTA_SIN_MEDIDAS = (
    "_Como todavía no tenemos las medidas, no puedo calcular un total: te dejo la "
    "tarifa de referencia, y el total lo calculamos en la visita técnica gratuita "
    "cuando tomemos las medidas._"
)
# Proyectos que el cliente pide con frecuencia y que NO son un servicio del
# catálogo sino una mezcla de varios: se ofrecen como "trabajo especial" (se
# cotiza tras la visita). Para agregar otro: (regex sobre texto normalizado,
# nombre que verá el cliente y el panel, categoría del árbol, explicación).
PROYECTOS_ESPECIALES = (
    (re.compile(r"\b((segundo|tercer|cuarto) (piso|nivel|planta)|otro piso|un piso mas|piso adicional|"
                r"ampliar (la casa|la vivienda|hacia arriba)|ampliacion de (la )?(casa|vivienda)|"
                r"subir (un|otro) piso|construir (arriba|encima))\b"),
     "Construcción de un piso adicional (segundo piso o ampliación)", "construccion_nueva",
     "Construir un piso adicional combina varios trabajos (placa de entrepiso, columnas, "
     "muros y cubierta) y depende de la estructura actual de la casa, así que no tiene un "
     "precio único en nuestra lista."),
)
# Objetos que NO están en el catálogo aunque el verbo sí calce ("pintar una
# reja" no es pintura de paredes): van directo a trabajo especial en vez de
# mostrar servicios parecidos. Si el catálogo llega a tener uno de estos,
# quitarlo de aquí.
# ---------------------------------------------------------------------------
# Segunda ronda de pruebas (dic-2026): el modelo responde lo que no es una
# opción, paquetes confirmados antes de cotizarlos y botones sin ambigüedad.
# Pruebas: apps/chatbot/test_respuestas_modelo.py.
# ---------------------------------------------------------------------------
# Servicios "paquete" (baño o cocina integral): antes de agregarlos se
# pregunta si quiere TODO el paquete o solo una parte (ej. solo los muebles).
SENTINEL_PAQUETE_COMPLETO = "__paquete_completo__"
SENTINEL_PAQUETE_PARTE = "__paquete_parte__"
# Lo que se agrega tras la respuesta del asesor cuando el cliente escribió
# algo que no era una opción del paso actual (antes: "No reconocí esa opción").
PREFIJO_SEGUIR_COTIZACION = "Cuando quieras, seguimos con tu cotización. "

OBJETOS_FUERA_DE_CATALOGO_REGEX = re.compile(
    r"\b(rejas?|barandas?|barandal(es)?|pasamanos|piscinas?|canchas?|tanques?|kioscos?|pergolas?|"
    r"marquesinas?|domos?|claraboyas?|chimeneas?|jacuzzi|sauna|ascensor(es)?|porton(es)? electric\w*|"
    r"cercas? electric\w*|paneles? solares?)\b"
)

CAMPO_MUNICIPIO = "ubicacion_municipio"
CAMPO_UBICACION = "ubicacion"
# Solo con LLM_PROVEEDOR=nube. ÚNICA fuente de la frase sobre la inteligencia
# artificial y el servicio externo: la usan el texto completo de autorización
# (una sola vez, _texto_autorizacion_datos) y el aviso superior del widget
# (apps/chatbot/context_processors.py). Debe decir lo mismo que la sección 6
# de templates/portal/privacy_policy.html. El texto final lo valida el asesor.
# Autorización de datos (N14, punto 11): texto corto, borrador a validar por el
# asesor. Ver ConversationManager._texto_autorizacion_datos.
TEXTO_AUTORIZACION = (
    "Para registrar tu solicitud te pediré datos personales (nombre, celular, correo y la ubicación de la obra) "
    "para contactarte, agendar tu visita técnica y preparar tu cotización. También usamos inteligencia "
    "artificial en esta conversación. Los detalles de cómo tratamos tus datos, el uso del mapa y de servicios "
    "externos están en nuestra [Política de privacidad]({url}) (Ley 1581 de 2012). ¿Autorizas el tratamiento "
    "de tus datos personales para estos fines?"
)
TEXTO_AUTORIZACION_PERSONA = (
    "Para que una persona del equipo te contacte te pediré datos personales (tu nombre y un celular o un "
    "correo). También usamos inteligencia artificial en esta conversación. Los detalles de cómo tratamos tus "
    "datos y de los servicios externos están en nuestra [Política de privacidad]({url}) (Ley 1581 de 2012). "
    "¿Autorizas el tratamiento de tus datos personales para estos fines?"
)
AVISO_NUBE_AUTORIZACION = (
    "Usamos inteligencia artificial. Algunos mensajes (sin tus datos de contacto) pueden procesarse en un "
    "servicio externo ubicado fuera de Colombia."
)
CAMPO_PERFIL_CLIENTE = "perfil_cliente"
# Todo lo que describe la ubicación de la obra (respaldo de una corrección).
CLAVES_UBICACION = (
    "ubicacion", "fuente_ubicacion", "latitud", "longitud", "distancia_km", "direccion",
    "ubicacion_municipio", "municipio_codigo", "departamento", "municipio_sugerido", "aplica_viaticos",
)

# Fase 3, municipio (catálogo DIVIPOLA, ver `municipios.py`). Textos
# determinísticos: el municipio decide los viáticos.
MENSAJE_MUNICIPIO_AMBIGUO = "Encontré varios municipios con ese nombre. Elige el del proyecto:"
MENSAJE_MUNICIPIO_INEXISTENTE = (
    "No encuentro ese lugar en mi listado. ¿Me lo escribes de otra forma? Si es una "
    "vereda, escribe su municipio."
)
MENSAJE_MUNICIPIO_SELECTOR = (
    "No logro dar con ese lugar. Búscalo en el menú de abajo: primero elige el "
    "departamento y luego tu municipio o centro poblado, o escribe su nombre en el "
    "buscador. Si es una vereda, elige su municipio."
)
INDICACION_SELECTOR_TRAS_SUGERENCIA = (
    "Si no, búscalo en el menú de abajo: primero elige el departamento y luego tu "
    "municipio o centro poblado. Si es una vereda, elige su municipio."
)

# p8 solo hace obras dentro de Colombia (ver `ubicacion.menciona_fuera_de_colombia`).
SENTINEL_CANCELAR_SOLICITUD = "__cancelar_solicitud__"
MENSAJE_SOLO_COLOMBIA = (
    "Por ahora p8 solo hace obras dentro de Colombia, así que no podemos tomar "
    "proyectos en otro país. Si la obra sí es en Colombia, seguimos con tu "
    "solicitud; si no, puedes cancelarla."
)
MENSAJE_PUNTO_FUERA_DE_COLOMBIA = (
    "Ese punto queda fuera de Colombia, y p8 solo hace obras dentro de Colombia. Si "
    "la obra es en Colombia, mueve el punto al lugar correcto y toca «Confirmar "
    "punto»; si no, puedes cancelar la solicitud."
)
# El celular es obligatorio: sin él no hay cómo coordinar la visita.
CAMPOS_OBLIGATORIOS = {"celular"}
MENSAJE_CELULAR_OBLIGATORIO = (
    "Necesitamos un número de celular para coordinar la visita técnica: sin él no "
    "podemos contactarte. Escríbelo con sus 10 dígitos, por ejemplo: 3001234567."
)

# Paso "ubicacion" (punto en el mapa).
SENTINEL_SIN_MAPA = "__sin_mapa__"
# «Ningún horario me sirve» en el paso de agenda (N14): la solicitud se
# registra con la visita «por coordinar» (sin fecha) y no vuelven los horarios.
SENTINEL_SIN_HORARIO = "__sin_horario__"
ETIQUETA_SIN_HORARIO = "Ningún horario me sirve"
SIN_HORARIO_REGEX = re.compile(
    r"\b(?:no puedo (?:en )?ningun\w*|ningun\w* (?:horario |dia |de esos )?me sirve|no me sirve ningun\w*|"
    r"otro dia|otra fecha|no puedo (?:ese|los|el) (?:dia|lunes)|no puedo los lunes|ningun horario)\b")
# N46 (5b): mismo sentido que el texto de los días de visita.
MENSAJE_SIN_HORARIO = ("Listo, registré tu solicitud sin fecha de visita. Las visitas técnicas son los lunes; como "
                       "ese día no te sirve, el equipo acuerda otra fecha contigo.")
SENTINEL_OTRO_MUNICIPIO = "__otro_municipio__"
ETIQUETA_SIN_MAPA = "No puedo usar el mapa"
MENSAJE_UBICACION_INVALIDA = (
    "Ese punto no quedó dentro de Colombia. Muévelo al lugar de la obra y toca "
    "«Confirmar punto», o toca «No puedo usar el mapa»."
)
MENSAJE_UBICACION_USAR_MAPA = (
    "Para seguir, marca el lugar en el mapa y toca «Confirmar punto». Si no puedes "
    "usar el mapa, toca «No puedo usar el mapa» y lo escribimos."
)
# Campos de texto libre cuyo texto se puede guardar tal cual aunque parezca
# corrección, pregunta o molestia.
CAMPOS_GUARDAR_TAL_CUAL = {"observaciones": "observación", "referencia": "referencia"}

# Corrección dirigida de un dato ya capturado en Fase 3 (ver
# `_iniciar_correccion`): botones con los datos dados, el último primero.
ETIQUETAS_CAMPO = {
    "perfil": "Perfil", "ubicacion": "Ubicación", "referencia": "Referencia",
    "ubicacion_municipio": "Municipio", "ubicacion_zona": "Zona", "direccion": "Dirección",
    "area_m2": "Área", "plazo_dias": "Plazo", "observaciones": "Detalles",
    "nombre": "Nombre", "celular": "Celular", "email": "Correo",
    "perfil_cliente": "Tipo de cliente",
}
_FEMENINOS_CAMPO = {"ubicacion", "referencia", "ubicacion_zona", "direccion"}


def _con_articulo(campo: str) -> str:
    """"el correo", "la dirección", "los detalles" (para los mensajes)."""
    etiqueta = ETIQUETAS_CAMPO.get(campo, campo).lower()
    articulo = "los" if etiqueta.endswith("s") else ("la" if campo in _FEMENINOS_CAMPO else "el")
    return f"{articulo} {etiqueta}"


def _enumerar(partes: list) -> str:
    """["el correo", "el celular"] -> "el correo y el celular"."""
    return partes[0] if len(partes) == 1 else ", ".join(partes[:-1]) + " y " + partes[-1]


# Pruebas con clientes (dic-2026): los datos YA dados no se corrigen a mitad
# de la toma de datos (se perdía el hilo): se corrigen todos al final, en el
# resumen («Corregir un dato»), incluidas las medidas. Ver `_diferir_correccion`.
_AREA_CON_UNIDAD = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:m2|m²|mts2|metros cuadrados)")


def _varias_areas(valor: str) -> list:
    """N51 (B8): las áreas en m² si el texto trae dos o más; [] si no."""
    cifras = [float(c.replace(",", ".")) for c in _AREA_CON_UNIDAD.findall(rv.normalizar(valor or "").replace("²", "2"))]
    return cifras if len(cifras) >= 2 and all(0 < c <= 100000 for c in cifras) else []


MENSAJE_CORREGIR_AL_FINAL = (
    "Antes de enviar tu solicitud te muestro todos tus datos y ahí podrás {que}."
)
SENTINEL_CORREGIR_CANCELAR = "__corregir_cancelar__"
ETIQUETA_SEGUIR_SIN_CAMBIOS = "No era una corrección"
SENTINEL_CONFIRMAR_CORRECCION = "__confirmar_correccion__"

# Comprensión del turno (ver `comprension_turno.py`): menú cuando el texto
# no se entiende o el cliente está confundido. Nada de esto cuenta como
# reintento del campo.
SENTINEL_MENU_CORREGIR = "__menu_corregir__"
SENTINEL_MENU_PREGUNTA = "__menu_pregunta__"
SENTINEL_GUARDAR_OBSERVACION = "__guardar_observacion__"
ETIQUETA_GUARDAR_OBSERVACION = "Guardar como observación"
MENSAJE_NO_ENTENDIDO = "No estoy seguro de haberte entendido. Elige una opción o responde la pregunta: "
MENSAJE_NO_TE_ENTENDI = "No te entendí bien. Elige una opción o responde la pregunta: "
MENSAJE_CONFUSION = (
    "Perdón por la confusión. Puedo responder una pregunta o volver al paso anterior; "
    "si algún dato quedó mal, lo corriges al final, antes de enviar la solicitud. "
    "Si prefieres seguir: "
)
MENSAJE_ESCRIBE_PREGUNTA = "Claro, escribe tu pregunta. Después retomamos tu solicitud."

# Resumen antes de crear la solicitud (y antes del horario de la visita, que
# sigue siendo el último paso para reservar la franja en el mismo request).
SENTINEL_CONFIRMAR_RESUMEN = "__confirmar_resumen__"
SENTINEL_CORREGIR_DATO = "__corregir_dato__"
FRASES_CONFIRMAR_RESUMEN = {"confirmar", "confirmo", "si", "si confirmo", "correcto", "todo bien",
                            "esta bien", "ok", "listo"}
AVISO_SIN_VIATICOS = (
    "Con este cambio el proyecto queda en Popayán, en zona urbana, así que no "
    "aplican costos de desplazamiento."
)

CAMPO_HORARIO_VISITA = "horario_visita"

# Campo que se puede omitir de `CAMPOS_CONTACTO` según el estado de la
# sesión (ver `_campos_contacto_efectivos`) — no forma parte de la lista
# estática porque su presencia depende de si el árbol ya preguntó el área
# (servicios cobrados por m²/ml, `arbol_resultado['area_o_longitud']`).
CAMPO_AREA_CONDICIONAL = "area_m2"

# Botones (no texto libre) para "ubicacion_zona" — mismo criterio de UI que
# el resto del árbol (categoría/grupo/servicio): el valor del botón es el
# propio texto "urbana"/"rural", que `rv.extraer_zona` ya reconoce.
OPCIONES_CAMPO_CONTACTO = {
    "perfil": [
        {"label": "Propietario", "value": "propietario"},
        {"label": "Maestro de obra o profesional", "value": "profesional"},
        {"label": "Empresa o entidad", "value": "empresa"},
        {"label": "Solo estoy explorando", "value": "explorando"},
    ],
    "perfil_cliente": pf.OPCIONES_PERFIL,
    "ubicacion_zona": [
        {"label": "Urbana", "value": "urbana"},
        {"label": "Rural", "value": "rural"},
    ],
}


def _opciones_para_campo(campo: str) -> Optional[list]:
    return OPCIONES_CAMPO_CONTACTO.get(campo)


MENSAJE_TENGO_DUDA = "Tengo una duda, hablar con el asesor"

# Única fuente de verdad del mensaje de bienvenida: el backend lo expone al
# frontend vía `apps.chatbot.context_processors.chatbot_context` (inyectado
# como data-attribute en el widget), en vez de que static/js/chat.js tenga
# su propia copia hardcodeada que se desincroniza en cuanto cambia el copy.
MENSAJE_BIENVENIDA = (
    "¡Hola! Soy el asistente virtual de p8, Construcción & Remodelación. "
    "Puedo resolver tus dudas sobre nuestros servicios, precios de "
    "referencia, cobertura y garantías, o ayudarte a iniciar una "
    "solicitud de cotización. ¿En qué te puedo ayudar hoy?"
)

# Política de viáticos (ver `chatbot_p8/data/documentos/
# 01_Cobertura_Geografica_P8.txt`, sección "VIÁTICOS PARA PROYECTOS FUERA
# DE POPAYÁN"): mensaje determinístico, NUNCA generado por el LLM, porque
# tiene implicación económica directa para el cliente — mismo criterio que
# ya se sigue con los precios (ver `_formatear_precio_resultado`).
# N49 (4): una sola frase. La variante rural es para la zona rural de
# Popayán o de un municipio cercano (ahí la obra no queda «fuera»).
AVISO_POLITICA_VIATICOS = ("Como la obra queda fuera de Popayán y sus municipios cercanos, los viáticos de la "
                           "visita se acuerdan contigo antes de confirmarla.")
AVISO_VIATICOS_RURAL = ("Como la obra queda en zona rural, los viáticos de la visita se acuerdan contigo antes de "
                        "confirmarla.")


def texto_aviso_viaticos(municipio_codigo: Optional[str], zona: Optional[str]) -> str:
    """N49 (4): el aviso de una frase según por qué aplica."""
    from .. import costo_visita
    if zona == "rural" and costo_visita.sin_viaticos(municipio_codigo):
        return AVISO_VIATICOS_RURAL
    return AVISO_POLITICA_VIATICOS


def _requiere_aviso_viaticos(municipio_codigo: Optional[str], zona: Optional[str]) -> bool:
    """Regla de negocio exacta (no generada por IA): aplica viáticos si el
    municipio (código DANE) es distinto de Popayán (19001), O la zona es
    rural — basta con una de las dos condiciones, no ambas. Si un dato
    quedó sin confirmar (campo saltado tras agotar reintentos, ver
    `MAX_REINTENTOS`), se asume conservadoramente el caso que SÍ requiere
    aviso: mejor informar de más en algo con implicación económica que dar
    por sentado que no aplica."""
    if zona != "urbana":
        return True
    # N45 (12): sin aviso en Popayán y en los municipios cercanos sin viáticos
    # (Silvia, Piendamó, Timbío, El Tambo), en zona urbana: la misma lista que
    # responde «¿la visita tiene costo?» (costo_visita.MUNICIPIOS_SIN_VIATICOS).
    from .. import costo_visita
    return not costo_visita.sin_viaticos(municipio_codigo)


def _opcion_ir_a_rag() -> dict:
    return {"label": MENSAJE_TENGO_DUDA, "value": catalogo.SENTINEL_IR_A_RAG}


# Botón de retroceso (un nivel): presente en todos los menús del árbol salvo
# el primero (categorías) y en cada paso de Fase 3. Ver `_volver`.
ETIQUETA_VOLVER = "← Volver"

# Frases que, escritas como mensaje COMPLETO (no dentro de otra frase), se
# tratan igual que tocar el botón — el campo de texto libre siempre está
# activo, y en pasos de texto libre (área, Fase 3) el usuario tiende a
# escribir "atrás" en vez de buscar el botón. Se comparan contra el mensaje
# entero normalizado, así "volver a pintar el techo" nunca se confunde.
FRASES_VOLVER = {"volver", "atras", "regresar", "volver atras", "regresar atras", "anterior", "paso anterior"}


def _opcion_volver() -> dict:
    return {"label": ETIQUETA_VOLVER, "value": catalogo.SENTINEL_VOLVER}


def _es_peticion_volver(valor: str) -> bool:
    if valor == catalogo.SENTINEL_VOLVER:
        return True
    # Sin puntuación ("¡atrás!", "volver.") pero conservando todo el mensaje.
    return re.sub(r"[^\w\s]", "", rv.normalizar(valor)).strip() in FRASES_VOLVER


# Valores de botón para la pregunta de preferencia de modelo de precio (ver
# `_resolver_precio_o_continuar`): solo se pregunta cuando el servicio
# resuelto tiene AMBOS niveles de precio disponibles; si solo tiene uno
# (ej. demoliciones, "solo mano de obra"), se sigue dando ese único total
# directo, sin preguntar nada.
PREFERENCIA_SOLO_MANO_OBRA = "solo_mano_obra"
PREFERENCIA_CON_MATERIALES = "con_materiales"

# Paso "area" del árbol: medidas de ejemplo como botones, para quien no
# sabe la medida exacta (sin una cantidad no hay cómo calcular el total; la
# medida real se toma en la visita técnica). Los ejemplos dependen del
# servicio — ver `medidas_ejemplo.py`. El value lleva prefijo propio para
# no confundirse con ids de servicio numéricos ("5", "15"...).
PREFIJO_AREA_EJEMPLO = "__area__"
NOMBRE_UNIDAD = {"m²": "metros cuadrados (m²)", "ml": "metros lineales (ml)"}
MENSAJE_AREA_SIN_MEDIDA = (
    "No hay problema si no la sabes exacta: con una medida aproximada basta para "
    "darte el estimado, y en la visita técnica gratuita la medimos bien. "
    "Elige la opción que más se parezca a tu caso, o escribe tu propio número."
)

# Selección de múltiples servicios (addendum): dos decisiones secuenciales
# tras resolver cada servicio — ver `_cerrar_servicio_y_preguntar_mas_info`,
# `_avanzar_arbol_mas_info` y `_avanzar_arbol_agregar_servicio`.
SENTINEL_MAS_INFO = "__mas_info__"
SENTINEL_SEGUIMOS = "__seguimos__"
SENTINEL_AGREGAR_SERVICIO = "__agregar_servicio__"
SENTINEL_IR_COTIZACION = "__ir_cotizacion__"

# Autorización de tratamiento de datos (Ley 1581 de 2012, arts. 9 y 12):
# paso "autorizacion_datos" del árbol, entre "Ir a la cotización" y la
# primera pregunta de Fase 3 — antes de pedir cualquier dato personal. Es un
# paso del árbol (no una bandera aparte) para que "← Volver" use la misma
# pila de snapshots que el resto. Ver `_avanzar_arbol_autorizacion`.
SENTINEL_ACEPTO_DATOS = "__acepto_datos__"
SENTINEL_NO_ACEPTO_DATOS = "__no_acepto_datos__"
FRASES_ACEPTO_DATOS = {"acepto", "si acepto", "autorizo", "si autorizo", "si"}
FRASES_NO_ACEPTO_DATOS = {"no acepto", "no autorizo", "no"}

# N45 (5): «ah bueno sí», «sí, acepto», «sí autorizo», «listo, sí» = «Acepto»
# (solo si el mensaje no trae nada más). El texto legal no exige el botón: el
# flujo ya aceptaba «acepto / autorizo / sí» escritos.
_ACEPTA_ESCRITO = re.compile(r"^(?:(?:ah|a|bueno|ok|okay|listo|vale|claro|dale|pues|entonces|si|ya)\s+)*"
                             r"(?:si|acepto|autorizo|de acuerdo|esta bien|claro que si|si senor|si senora)"
                             r"(?:\s+(?:acepto|autorizo|claro|senor|senora|por favor|de una|gracias|esta bien))*$")


def acepta_escrito(valor: str) -> bool:
    frase = re.sub(r"[^\w\s]", "", rv.normalizar(valor or "")).strip()
    return bool(frase) and bool(_ACEPTA_ESCRITO.match(frase))


# (categoria, id) de los 9 servicios (de los 10 totales en
# arbol_servicios.json con `precio_con_materiales` null) donde la fuente
# original dice literalmente "N/A" en la columna de materiales:
# demoliciones/desmontes (pisos_paredes_pintura 1, 5, 9; construccion_nueva
# 2), instalación con material del cliente (pisos_paredes_pintura 10e) y
# aparatos sanitarios que el cliente aporta aparte (plomeria_electricidad
# 13a-13d). Para estos, `_formatear_precio_resultado` agrega un aviso
# explicando por qué no hay un segundo nivel de precio. Se incluye la
# categoría (no solo el id) porque varios ids se repiten entre categorías
# con servicios distintos (ej. "1", "2", "5", "9" existen tanto en
# pisos_paredes_pintura como en construccion_nueva).
# Se excluye deliberadamente "7c" (estuco acrílico, pisos_paredes_pintura):
# su advertencia en el JSON señala que el dato es ambiguo (sobrecosto sin
# distinguir mano de obra vs. total, asignado a `precio_solo_mano_obra` solo
# por convención del parser) y sigue pendiente de revisión manual — no
# lleva este aviso todavía.
SERVICIOS_SOLO_MANO_OBRA_CONFIRMADOS = frozenset({
    ("pisos_paredes_pintura", "1"),
    ("pisos_paredes_pintura", "5"),
    ("pisos_paredes_pintura", "9"),
    ("pisos_paredes_pintura", "10e"),
    ("plomeria_electricidad", "13a"),
    ("plomeria_electricidad", "13b"),
    ("plomeria_electricidad", "13c"),
    ("plomeria_electricidad", "13d"),
    ("construccion_nueva", "2"),
})

# N24: mesones (sexta ronda del dueño, 6-dic-2026): por m², solo mano de obra,
# y el material va aparte (no lo pone p8).
SERVICIOS_MATERIAL_APARTE = frozenset({
    ("bano_cocina_integral", "24a"),
    ("bano_cocina_integral", "24b"),
    ("bano_cocina_integral", "24c"),
})
NOTA_MATERIAL_APARTE = "\n_Este valor es solo de mano de obra: el material va aparte._"


def reiniciar_completa(sesion: "SesionChat") -> None:
    """N36 (Parte 4): «nueva»: cada campo del estado vuelve al de una sesión
    recién creada (servicios, medidas, área por medir, precio, preguntas
    pendientes, contadores, repeticiones, etapa, ofertas de persona y la
    capa entera). Lo de cada turno lo vuelve a llenar el turno mismo."""
    import copy
    from ..router import _ESTADO_FIELDS
    fresca = SesionChat()
    for campo in _ESTADO_FIELDS:
        setattr(sesion, campo, copy.deepcopy(getattr(fresca, campo)))


@dataclass
class SesionChat:
    """Estado de la conversación estructurada para una sesión de chat. Se
    reconstruye en cada request a partir de `ChatSession.intake_state` — no
    conserva historial de mensajes (eso ya lo guarda `ChatSession`/
    `ChatMessage`)."""

    # --- Fase 1/2: árbol de servicios ---
    en_arbol: bool = False
    # "categoria" | "grupo" | "subgrupo" | "servicio" | "desambiguacion" |
    # "area" | "preferencia_precio" | "mas_info" | "agregar_servicio"
    arbol_paso: str = "categoria"
    arbol_categoria: Optional[str] = None
    arbol_grupo: Optional[str] = None
    # Solo se usa cuando el grupo elegido tiene un nivel adicional de
    # submenú (ver `servicios_catalogo.SUBGRUPOS_GRUPO`) — la gran mayoría
    # de grupos no lo necesitan y esto se queda en None.
    arbol_subgrupo: Optional[str] = None
    arbol_candidatos: list = field(default_factory=list)
    arbol_resultado: Optional[dict] = None  # servicio resuelto + roles + precio, listo para Fase 3
    # Selección de múltiples servicios (addendum): cada servicio resuelto
    # se acumula aquí (mismo shape que `arbol_resultado`) al llegar al paso
    # "mas_info" — ver `_cerrar_servicio_y_preguntar_mas_info`. Fase 3 solo
    # arranca una vez, cuando el cliente elige "Ir a la cotización" en el
    # paso "agregar_servicio", cubriendo TODOS los servicios acumulados.
    servicios_acumulados: list = field(default_factory=list)
    # Servicios ("categoria:id") que ya recibieron la respuesta de "Más
    # información" en ESTA solicitud: el RAG respondería lo mismo otra vez,
    # así que el botón no se vuelve a ofrecer para ellos (ni siquiera si el
    # cliente vuelve atrás y reelige el mismo servicio, o lo agrega de
    # nuevo). Se vacía solo al empezar una solicitud desde cero (ver
    # `iniciar_arbol` / `_resetear_sesion`).
    servicios_con_mas_info: list = field(default_factory=list)
    # Pila de estados previos del árbol para el botón "Volver": cada avance
    # apila un snapshot del estado desde el que se avanzó (ver
    # `_apilar_estado`); volver desapila y restaura (ver `_volver`).
    arbol_historial: list = field(default_factory=list)

    # --- Fase 3: captura de contacto (compartida por cualquier ruta) ---
    en_contacto: bool = False
    indice_contacto: int = 0
    datos: dict = field(default_factory=dict)

    finalizada: bool = False
    reintentos_campo_actual: int = 0
    # Corrección dirigida en curso (ver `_iniciar_correccion`): None,
    # {"etapa": "elegir"} o {"etapa": "campo", "campo": <nombre>, "reintentos": n}.
    # `indice_contacto` no se mueve: al terminar se retoma el paso pendiente.
    correccion: Optional[dict] = None
    # Códigos DANE ofrecidos como botones en el paso del municipio (nombre
    # repetido o "¿Quisiste decir...?"), para reconstruirlos al reabrir.
    municipio_candidatos: list = field(default_factory=list)
    # Resumen de datos antes de crear la solicitud (ver `_avanzar_resumen`).
    en_resumen: bool = False
    resumen_confirmado: bool = False
    # Texto que el cliente escribió en "observaciones" y que pareció
    # corrección o pregunta: se ofrece "Guardar como observación" tal cual.
    observacion_pendiente: Optional[str] = None
    # El cliente tocó "Hacer una pregunta": el próximo texto es una pregunta.
    esperando_pregunta: bool = False
    # Veces seguidas que el LLM respondió "no_entendido" en el paso actual:
    # la 1ª muestra "No te entendí bien" + menú; la 2ª, validación normal.
    no_entendidos_llm_seguidos: int = 0
    # Calificación progresiva (ver `calificacion.py`), también sin solicitud:
    # {"puntaje", "nivel", "desglose", "relacion", "relacion_clave"}.
    calificacion: Optional[dict] = None
    # "Contar mi idea con mis palabras" (ver `idea_cliente.py`): extracción en
    # curso, sin aplicar: {"etapa": "esperando"|"elegir"|"confirmar", ...}.
    idea: Optional[dict] = None
    # Lo que el cliente CONFIRMÓ de su descripción: {"area", "plazo_dias",
    # "detalles", "pendientes": ["categoria:id", ...]}. Pasa a `datos` (y a la
    # solicitud) solo al aceptar la autorización de datos.
    idea_aplicada: Optional[dict] = None

    # --- Memoria estructurada de la sesión (NO es memoria de texto) ---
    # Último tema con categoría real que el usuario mencionó al asesor RAG:
    # {"categoria": <id del árbol>, "turno": <n° de mensaje de la sesión>}.
    # Solo sesga la recuperación del RAG y permite preguntar "¿es sobre X?"
    # al pedir cotizar sin nombrar el tema; el LLM nunca recibe frases de
    # turnos anteriores. Ver `router._recordar_tema`.
    tema_sesion: Optional[dict] = None
    contador_turnos: int = 0
    # True mientras la pregunta "¿Es sobre X?" está esperando respuesta (solo
    # para reconstruir sus botones al reabrir el widget).
    confirmando_tema: bool = False

    # --- Mejoras de conversación (dic-2026) ---
    # Lo que el cliente contó al asesor que quiere hacer ("cuánto me cuesta un
    # techo de 3 por 4"): {"texto", "turno", "medida", "usada"}. Al pedir
    # cotizar, se le ofrece cotizar ESO sin volver a elegir en los menús.
    # Ver `recordar_necesidad` / `cotizar_necesidad`.
    necesidad: Optional[dict] = None
    # Perfil inferido de la conversación (ya no se pregunta): {"valor",
    # "motivo"}. Ver `analizar_mensaje_cliente`.
    perfil_inferido: Optional[dict] = None
    # Perfil del cliente (otro eje, no suma al puntaje): {"valor", "origen"
    # ("detectado" | "preguntado"), "senales", "palabras"}. Ver perfiles.py.
    perfil_cliente: Optional[dict] = None
    # Palabras técnicas de obra que usó el cliente (señal de experto).
    terminos_tecnicos: list = field(default_factory=list)
    # Mensajes fuera de tema seguidos sin elegir servicio (señal de curioso).
    fuera_de_tema: int = 0
    # Tras registrar la solicitud: el cliente dijo "eso es todo".
    conversacion_cerrada: bool = False
    # Estado de la capa de intención (engine/capa_intencion.py), que va
    # delante de esta máquina de estados sin cambiarla: contador anti-bucle por
    # paso, última respuesta enviada, últimos mensajes del cliente (sin datos
    # de contacto), duda pendiente y frustración {"nivel", "motivo", "turno"}.
    capa: dict = field(default_factory=dict)
    # Idea primero (engine/idea_primero.py): la pregunta que el asistente
    # dejó abierta (para entender un "sí"/"no" corto), los trabajos que el
    # cliente contó y faltan por resolver (en orden) y sus palabras tal cual
    # (se muestran como "Tu idea:" en el resumen).
    pregunta_pendiente: Optional[dict] = None
    trabajos: list = field(default_factory=list)
    idea_texto: list = field(default_factory=list)


# Botones de la confirmación de tema (ver `confirmar_tema`). Valores internos
# que ningún humano escribiría; los resuelve `router.handle_message`.
SENTINEL_TEMA_SI = "__tema_si__"
SENTINEL_TEMA_NO = "__tema_no__"


def _opciones_confirmacion_tema(con_necesidad: bool = False) -> list:
    # Etiquetas que se entienden solas (antes "No, elegir otra": un cliente
    # creyó que era "otra cosa" de lo que hablaban, no otro servicio).
    return [
        {"label": "Sí, cotizar eso" if con_necesidad else "Sí, es eso", "value": SENTINEL_TEMA_SI},
        {"label": "No, quiero otro servicio", "value": SENTINEL_TEMA_NO},
    ]


MAX_REINTENTOS = 2  # tras 2 intentos fallidos en un campo, se salta con gracia.

# Mensajes del paso "horario_visita" (determinísticos, nunca del LLM: es
# un compromiso de agenda con el cliente).
MENSAJE_HORARIO_USAR_MENU = (
    "Para agendar la visita, elige el día y la hora en el menú de abajo. "
    f"Solo agendamos visitas {DIAS_VISITA}"
)
MENSAJE_HORARIO_OCUPADO = (
    "Ese horario se acaba de ocupar. Por favor elige otro de los que siguen disponibles."
)
NOTA_HORARIO_SIN_FRANJAS = (
    "Por ahora no nos quedan horarios libres los próximos lunes, así que nuestro "
    "equipo te contactará para acordar el día de la visita. "
)
NOTA_HORARIO_SALTADO = (
    "No hay problema: nuestro equipo te contactará para acordar el día y la hora "
    "de la visita. "
)


class ConversationManager:
    """
    Orquesta el flujo completo: saludo -> FAQ libre -> árbol de servicios
    (Fase 1/2) -> datos de contacto (Fase 3) -> ficha de proyecto (dict
    listo para persistir, ver `apps/chatbot/views.py`).
    """

    MENSAJE_BIENVENIDA = MENSAJE_BIENVENIDA

    def __init__(self, agenda=None, url_politica: str = "/politica-privacidad/",
                 url_whatsapp: Optional[str] = None,
                 comprension: Optional[ComprensionTurno] = None,
                 geocodificador=None, base_coordenadas: tuple = (2.4448, -76.6147),
                 consultar_relacion=None, extractor_idea=None, procesa_en_nube=None):
        """`consultar_relacion`: callable(celular, correo) ->
        "cotizacion_aprobada" | "solicitud_anterior" | None, sin contar la
        solicitud actual (router.py consulta la base). Sin él: None.
        `geocodificador`: callable(lat, lng) -> {"direccion",
        "nombres_municipio", "departamento"} | None (ver
        `engine/geocodificador.py`); sin él, el municipio se estima con el
        centro poblado más cercano. `base_coordenadas`: desde dónde se mide
        la distancia en línea recta a la obra (sede de p8).
        `comprension`: decide si un texto libre es dato, corrección,
        pregunta, navegación o confusión (ver `comprension_turno.py`).
        `router.py` inyecta una con el cliente LLM real; sin ella (pruebas
        de lógica pura) solo aplican reglas y validadores, sin LLM.
        `agenda`: proveedor de franjas para el paso "horario_visita" (ver
        `apps.agenda.disponibilidad.AgendaChatbot`, que es el que inyecta
        `router.py`). Debe ofrecer `selector() -> dict | None`,
        `reservable(valor) -> dict | None` y `es_valor_de_franja(valor)`.
        `url_politica` / `url_whatsapp`: enlaces del paso de autorización de
        datos (`router.py` los resuelve con `reverse_lazy` y settings). Se
        inyectan para que este módulo siga sin depender de Django.
        `procesa_en_nube`: callable() -> bool; True si algunos mensajes van a
        un modelo en la nube (LLM_PROVEEDOR=nube): agrega AVISO_NUBE_AUTORIZACION
        al texto de autorización. Sin él: False."""
        self.agenda = agenda
        self.url_politica = url_politica
        self.url_whatsapp = url_whatsapp
        self.comprension = comprension or ComprensionTurno()
        self.geocodificador = geocodificador
        self.base_coordenadas = base_coordenadas
        self.consultar_relacion = consultar_relacion
        # Cliente LLM de "Contar mi idea" (callable(texto, servicios) -> dict);
        # sin él solo aplican las reglas.
        self.extractor_idea = extractor_idea
        self.procesa_en_nube = procesa_en_nube or (lambda: False)

    # ------------------------------------------------------------------
    # Calificación de la solicitud (prioridad interna, sin LLM)
    # ------------------------------------------------------------------
    def actualizar_calificacion(self, sesion: SesionChat) -> Optional[dict]:
        """Recalcula el puntaje con lo que la sesión tenga hasta ahora. No se
        recalcula tras crear la solicitud: la relación con p8 contaría la
        solicitud recién creada."""
        if sesion.finalizada:
            return sesion.calificacion
        datos = sesion.datos
        servicios = sesion.servicios_acumulados or ([sesion.arbol_resultado] if sesion.arbol_resultado else [])
        celular, correo = datos.get("celular"), datos.get("email")
        previa = sesion.calificacion or {}
        clave = f"{celular or ''}|{correo or ''}"
        relacion = previa.get("relacion") if previa.get("relacion_clave") == clave else None
        if previa.get("relacion_clave") != clave and (celular or correo) and self.consultar_relacion:
            try:
                relacion = self.consultar_relacion(celular, correo)
            except Exception:
                relacion = None
        # Solo lo CONFIRMADO de la idea del cliente (nunca una extracción pendiente).
        idea = sesion.idea_aplicada or {}
        entrada = {
            "eligio_servicio": bool(servicios),
            "llego_a_contacto": sesion.en_contacto or sesion.finalizada,
            "eligio_franja": bool(datos.get(CAMPO_HORARIO_VISITA)),
            "area": (datos.get("area_m2") is not None or bool(idea.get("area"))
                     or any(s.get("area_o_longitud") for s in servicios if s)),
            "plazo_dias": datos.get("plazo_dias") if datos.get("plazo_dias") is not None else idea.get("plazo_dias"),
            "detalles": bool(datos.get("observaciones") or idea.get("detalles")),
            "urgente": datos.get("urgencia_detectada") == rv.URGENCIA_CRITICA,
            "punto_en_mapa": datos.get("latitud") is not None,
            "celular": bool(celular),
            "correo": bool(correo),
            "perfil": self._perfil_efectivo(sesion),
            "relacion": relacion,
        }
        puntaje, nivel, desglose = calificar(entrada)
        sesion.calificacion = {"puntaje": puntaje, "nivel": nivel, "desglose": desglose,
                               "relacion": relacion, "relacion_clave": clave, "entrada": entrada}
        return sesion.calificacion

    @staticmethod
    def _perfil_efectivo(sesion: SesionChat) -> Optional[str]:
        """Perfil para la calificación: el inferido de la conversación. Si el
        cliente ya llegó a dejar sus datos y no dio ninguna señal, se usa el
        valor neutro "sin_senales" (mismos puntos que "propietario", que era
        la respuesta típica cuando se preguntaba): no saber el perfil no debe
        bajarle la prioridad a nadie."""
        # `datos["perfil"]` solo existe en sesiones viejas (cuando se preguntaba).
        perfil = (sesion.perfil_inferido or {}).get("valor") or sesion.datos.get("perfil")
        if perfil:
            return perfil
        return "sin_senales" if (sesion.en_contacto or sesion.finalizada) else None

    def analizar_mensaje_cliente(self, sesion: SesionChat, mensaje: str, intencion: Optional[str] = None) -> None:
        """Perfilamiento PROGRESIVO desde el primer mensaje (lo llama
        `router.handle_message` en cada turno). Nunca se le pregunta ni se le
        dice al cliente; solo alimenta la prioridad interna (calificacion.py).
        Señales, de más fuerte a más débil:
          1. Lo que dice de sí mismo ("soy maestro de obra", "mi empresa",
             "mi casa", "solo estoy mirando"): gana lo último que dijo.
          2. Vocabulario técnico de obra (3 o más términos distintos): experto.
          3. 3+ mensajes fuera de tema seguidos sin elegir servicio: curioso.
        Para cambiar las palabras: `rv.inferir_perfil` y `rv.TERMINOS_TECNICOS`."""
        valor = (mensaje or "").strip()
        if not valor or valor.startswith("__"):
            return
        # La respuesta escrita a la pregunta del perfil del cliente ("para una
        # empresa", "mi casa") no cambia el perfil del PUNTAJE (B7): la
        # pregunta es para preparar la visita, no para calificar.
        if sesion.en_contacto and not sesion.correccion and self._campo_pendiente(sesion) == CAMPO_PERFIL_CLIENTE:
            return
        # Perfil del cliente: solo con lo que cuenta ANTES de la toma de datos
        # (una dirección "frente al hospital" no dice quién es el cliente).
        if not (sesion.en_contacto or sesion.finalizada) and (sesion.perfil_cliente or {}).get(
                "origen") != pf.ORIGEN_PREGUNTADO:
            sesion.perfil_cliente = pf.acumular(sesion.perfil_cliente, valor)
        dicho = rv.inferir_perfil(valor)
        if dicho:
            sesion.perfil_inferido = {"valor": dicho[0], "motivo": dicho[1]}
        for termino in rv.terminos_tecnicos(valor):
            if termino not in sesion.terminos_tecnicos and len(sesion.terminos_tecnicos) < 20:
                sesion.terminos_tecnicos.append(termino)
        actual = (sesion.perfil_inferido or {}).get("motivo", "")
        explicito = actual.startswith("dijo")
        if not explicito and len(sesion.terminos_tecnicos) >= 3:
            sesion.perfil_inferido = {"valor": "profesional", "motivo": "usa vocabulario técnico de obra"}
        if intencion == "off_topic":
            sesion.fuera_de_tema += 1
        elif intencion is not None:
            sesion.fuera_de_tema = 0
        sin_servicio = not (sesion.servicios_acumulados or sesion.arbol_resultado)
        if not sesion.perfil_inferido and sesion.fuera_de_tema >= 3 and sin_servicio:
            sesion.perfil_inferido = {"valor": "explorando", "motivo": "varios mensajes fuera de tema"}

    def recalificar_sin_franja(self, sesion: SesionChat) -> Optional[dict]:
        """La franja elegida se ocupó al crear la cita: "eligió franja" no
        cuenta (la intención queda en "llegó a contacto")."""
        calificacion = sesion.calificacion or {}
        if "entrada" not in calificacion:
            return None
        entrada = dict(calificacion["entrada"], eligio_franja=False)
        puntaje, nivel, desglose = calificar(entrada)
        sesion.calificacion = {**calificacion, "puntaje": puntaje, "nivel": nivel,
                               "desglose": desglose, "entrada": entrada}
        return sesion.calificacion

    # ------------------------------------------------------------------
    # Punto de entrada principal
    # ------------------------------------------------------------------
    def procesar_mensaje(self, sesion: SesionChat, mensaje_usuario: str) -> dict:
        """
        Devuelve un dict:
            {
                "respuesta": str,
                "estado": "faq" | "arbol" | "contacto" | "finalizado" | "ai_handoff",
                "ficha_proyecto": dict | None,   # solo cuando la solicitud se completa
                "options": list[dict] | None,    # [{label, value}, ...] o None
            }
        `estado == "ai_handoff"` es la única señal que `router.py` traduce
        a `mode="ai"` en la respuesta HTTP — el resto de estados viajan
        siempre como `mode="intake"`.
        """
        if sesion.finalizada:
            if normalizar_simple(mensaje_usuario) == "nueva":
                reiniciar_completa(sesion)  # N36 (Parte 4): igual que una sesión recién creada
                return {
                    "respuesta": self.MENSAJE_BIENVENIDA,
                    "estado": "finalizado",
                    "ficha_proyecto": None,
                    "options": None,
                }
            return self._responder_tras_solicitud(sesion, mensaje_usuario)

        if sesion.en_arbol:
            return self._avanzar_arbol(sesion, mensaje_usuario)
        if sesion.en_contacto:
            return self._avanzar_contacto(sesion, mensaje_usuario)

        # Fuera de flujo estructurado: clasificar intención libremente.
        intencion = clasificar_intencion(mensaje_usuario)
        return self._responder_por_intencion(sesion, intencion)

    def _resetear_sesion(self, sesion: SesionChat) -> None:
        sesion.en_arbol = False
        sesion.arbol_paso = "categoria"
        sesion.arbol_categoria = None
        sesion.arbol_grupo = None
        sesion.arbol_subgrupo = None
        sesion.arbol_candidatos = []
        sesion.arbol_resultado = None
        sesion.servicios_acumulados = []
        sesion.servicios_con_mas_info = []
        sesion.arbol_historial = []
        sesion.en_contacto = False
        sesion.indice_contacto = 0
        sesion.datos = {}
        sesion.finalizada = False
        sesion.reintentos_campo_actual = 0
        sesion.correccion = None
        sesion.municipio_candidatos = []
        sesion.calificacion = None
        sesion.idea = None
        sesion.idea_aplicada = None
        sesion.conversacion_cerrada = False
        self._limpiar_estado_fase3(sesion)

    @staticmethod
    def _limpiar_estado_fase3(sesion: SesionChat) -> None:
        sesion.en_resumen = False
        sesion.resumen_confirmado = False
        sesion.observacion_pendiente = None
        sesion.esperando_pregunta = False
        sesion.no_entendidos_llm_seguidos = 0

    # ------------------------------------------------------------------
    # Fuera de flujo estructurado
    # ------------------------------------------------------------------
    def _responder_por_intencion(self, sesion: SesionChat, intencion: Intencion) -> dict:
        if intencion.nombre == "iniciar_entrevista":
            return self.reanudar_o_iniciar_arbol(sesion)

        options = None
        if intencion.nombre == "vacio":
            respuesta = "No recibí ningún mensaje, ¿puedes escribir de nuevo?"

        elif intencion.nombre == "saludo":
            respuesta = self.MENSAJE_BIENVENIDA

        elif intencion.nombre == "despedida":
            respuesta = "¡Con gusto! Cualquier duda, aquí estaré. ¡Que tengas buen día!"

        elif intencion.nombre == "faq":
            # Máximo 45 palabras (un mensaje, una idea): si la respuesta
            # aprobada es larga, la invitación queda solo en el botón
            # «Quiero cotizar» que agrega el router.
            gancho = "\n\n¿Quieres que iniciemos una cotización para tu proyecto? Solo dime 'quiero cotizar'."
            if len((intencion.respuesta_faq + gancho).split()) > 45:
                gancho = ""
            respuesta = intencion.respuesta_faq + gancho

        elif intencion.nombre == "off_topic":
            respuesta = (
                "Soy un asistente especializado en construcción y remodelación de "
                "p8, así que no puedo ayudarte con ese tema. ¿Tienes alguna duda "
                "sobre nuestros servicios, precios, cobertura o quieres iniciar "
                "una cotización?"
            )

        else:  # desconocido / cancelar fuera de contexto
            respuesta = (
                "No estoy seguro de haber entendido. Puedo contarte sobre "
                "nuestros servicios, precios de referencia, cobertura, garantías "
                "o ayudarte a iniciar una cotización. ¿Qué te gustaría saber?"
            )

        return {"respuesta": respuesta, "estado": "faq", "ficha_proyecto": None, "options": options}

    # ------------------------------------------------------------------
    # Fase 1/2: árbol de servicios
    # ------------------------------------------------------------------
    def iniciar_arbol(self, sesion: SesionChat) -> dict:
        """(Re)inicia el árbol desde cero, en el menú de categorías."""
        sesion.en_arbol = True
        sesion.arbol_paso = "categoria"
        sesion.arbol_categoria = None
        sesion.arbol_grupo = None
        sesion.arbol_subgrupo = None
        sesion.arbol_candidatos = []
        sesion.arbol_resultado = None
        sesion.servicios_acumulados = []
        sesion.servicios_con_mas_info = []
        sesion.arbol_historial = []
        sesion.idea = None
        sesion.idea_aplicada = None
        texto, opciones = self._render_menu_actual(sesion)
        return {
            "respuesta": "¡Perfecto! " + texto,
            "estado": "arbol",
            "ficha_proyecto": None,
            "options": opciones,
        }

    def reanudar_o_iniciar_arbol(self, sesion: SesionChat) -> dict:
        """Si ya había una navegación en curso (el usuario se fue al asesor
        RAG a mitad de camino y ahora vuelve), la retoma exactamente donde
        quedó; si no hay nada que retomar, empieza desde cero.
        Con servicios ya elegidos también se retoma aunque no haya categoría
        en curso (ej. tocó "Agregar otro servicio" y luego se fue al asesor):
        antes eso reiniciaba el árbol y se perdían los servicios."""
        if self.hay_solicitud_en_pausa(sesion):
            sesion.en_arbol = True
            texto, opciones = self._render_menu_actual(sesion)
            return {
                "respuesta": "Retomamos donde quedamos. " + texto,
                "estado": "arbol",
                "ficha_proyecto": None,
                "options": opciones,
            }
        return self.iniciar_arbol(sesion)

    @staticmethod
    def hay_solicitud_en_pausa(sesion: SesionChat) -> bool:
        """El cliente dejó el árbol a mitad de camino (se fue al asesor) y hay
        algo que retomar: una categoría en curso o servicios ya elegidos."""
        return bool(not sesion.finalizada and not sesion.en_contacto
                    and (sesion.arbol_categoria or sesion.servicios_acumulados))

    def nombre_solicitud_en_pausa(self, sesion: SesionChat) -> Optional[str]:
        """Cómo nombrar la solicitud en pausa en el gancho del asesor."""
        if sesion.servicios_acumulados:
            nombres = [s.get("nombre") for s in sesion.servicios_acumulados if s.get("nombre")]
            return nombres[0] if len(nombres) == 1 else f"{len(nombres)} servicios"
        if sesion.arbol_categoria:
            return self._label_categoria(sesion.arbol_categoria)
        return None

    # ------------------------------------------------------------------
    # Necesidad: lo que el cliente contó al asesor (memoria para cotizar)
    # ------------------------------------------------------------------
    # Verbos/expresiones que convierten una mención en un PEDIDO de obra
    # ("cuánto me cuesta un techo", "quiero cambiar el piso"), a diferencia de
    # una pregunta informativa ("qué tipos de pintura manejan").
    _PEDIDO_REGEX = re.compile(
        r"\b(quiero|quisiera|necesito|me gustaria|deseo|pienso|vamos a|toca|tengo que|hay que|"
        r"cambiar|instalar|poner|pintar|arreglar|reparar|construir|hacer|remodelar|enchapar|"
        r"levantar|tumbar|demoler|cotizar|"
        r"cuanto (me |nos )?(cuesta|cuestan|vale|valen|sale|salen|saldria|costaria|costarian|cobran|cobrarian))\b"
    )

    @staticmethod
    def _proyecto_especial(texto: str) -> Optional[tuple]:
        normalizado = rv.normalizar(texto)
        for regex, nombre, categoria, explicacion in PROYECTOS_ESPECIALES:
            if regex.search(normalizado):
                return nombre, categoria, explicacion
        return None

    def recordar_necesidad(self, sesion: SesionChat, mensaje: str) -> Optional[dict]:
        """Lo llama el router cuando el asesor (o una FAQ) responde un mensaje
        suelto. Si el mensaje describe una obra que se puede cotizar (un
        servicio del catálogo, un proyecto especial o medidas), se guarda para
        ofrecer cotizar ESO cuando el cliente pida cotizar, sin volver a
        elegir en los menús. Un mensaje que solo trae medidas ("es de 3 por
        4") se suma a la necesidad anterior. No se guardan datos de contacto.
        Devuelve la necesidad SOLO si este mensaje la creó o la completó (para
        no repetir "Anoté lo que me contaste" en cada pregunta); si no, None."""
        if sesion.finalizada or ub.menciona_fuera_de_colombia(mensaje or ""):
            return None
        limpio = idea_cliente.quitar_datos_de_contacto(mensaje or "")[:400]
        medida = rv.interpretar_medidas(limpio)
        especial = self._proyecto_especial(limpio)
        # Un proyecto especial ("¿qué me ofrecen para el segundo piso?") se
        # recuerda aunque venga como pregunta: es una obra concreta.
        describe_obra = self.describe_obra(limpio) or bool(especial)
        previa = sesion.necesidad if sesion.necesidad and not sesion.necesidad.get("usada") else None
        if describe_obra:
            sesion.necesidad = {"texto": limpio, "turno": sesion.contador_turnos, "medida": medida, "usada": False,
                                "especial": bool(especial)}
        elif medida and previa:
            previa["texto"] = (previa["texto"] + ". " + limpio)[:600]
            previa["medida"] = medida if medida["tipo"] == "area" or not previa.get("medida") else previa["medida"]
            if previa.get("medida", {}).get("tipo") in ("lado", "metros_sueltos") and medida["tipo"] != "area":
                otra = previa["medida"]
                if otra["valor"] != medida["valor"] or otra.get("eje") != medida.get("eje"):
                    a, b = otra["valor"], medida["valor"]
                    previa["medida"] = {"tipo": "area", "valor": round(a * b, 2), "lados": [a, b],
                                        "texto": f"{a:g} × {b:g} = {a * b:g} m²".replace(".", ",")}
        else:
            return None  # este mensaje no aportó nada a la necesidad
        return sesion.necesidad

    def describe_obra(self, texto: str) -> bool:
        """¿El mensaje PIDE una obra concreta (servicio del catálogo, proyecto
        especial u objeto fuera de catálogo) y no es solo una consulta?
        "Necesito una reja en hierro", "quiero cambiar el piso de la cocina"."""
        limpio = idea_cliente.quitar_datos_de_contacto(texto or "")[:400]
        normalizado = rv.normalizar(limpio)
        candidatos = idea_cliente.candidatos_por_regla(limpio, maximo=1)
        fuera_de_catalogo = bool(OBJETOS_FUERA_DE_CATALOGO_REGEX.search(normalizado))
        return (bool(candidatos or self._proyecto_especial(limpio) or fuera_de_catalogo)
                and bool(self._PEDIDO_REGEX.search(normalizado)))

    def proyecto_especial(self, texto: str) -> Optional[dict]:
        """Para router.py: {"nombre", "categoria", "explicacion"} si el texto
        habla de un proyecto especial (ej. segundo piso)."""
        especial = self._proyecto_especial(texto or "")
        if not especial:
            return None
        nombre, categoria, explicacion = especial
        return {"nombre": nombre, "categoria": categoria, "explicacion": explicacion}

    def cotizar_descripcion(self, sesion: SesionChat, texto: str) -> Optional[dict]:
        """El cliente abrió la conversación (o pidió cotizar) diciendo QUÉ
        necesita, sin preguntar nada: "Necesito una reja en hierro de 12
        metros", "solo quiero construir el segundo piso de mi casa". Se va
        directo a ese servicio (o a "trabajo especial") en vez de mostrar el
        menú de categorías. Con servicios ya elegidos, se agrega como otro.
        None si no hay nada concreto que cotizar (el router sigue como antes)."""
        if sesion.finalizada or sesion.en_contacto or not self.describe_obra(texto):
            return None
        if sesion.servicios_acumulados:
            sesion.en_arbol = True
            sesion.arbol_paso = "agregar_servicio"
            self._avanzar_arbol_agregar_servicio(sesion, SENTINEL_AGREGAR_SERVICIO)
        else:
            self.iniciar_arbol(sesion)
        if sesion.necesidad:
            sesion.necesidad["usada"] = True  # ya se está cotizando: no se vuelve a ofrecer
        return self._procesar_idea(sesion, texto)

    @staticmethod
    def resumen_necesidad(necesidad: dict) -> str:
        """Lo que contó el cliente, sin la forma de pregunta: "cuánto me
        cuesta un techo de 3 por 4?" -> "un techo de 3 por 4"."""
        texto = (necesidad or {}).get("texto") or ""
        texto = re.sub(r"[¿?¡!]", "", texto).strip()
        texto = re.sub(r"^(y\s+|pero\s+|hola,?\s+|buenas,?\s+)?((cuanto|cuánto)\s+(me\s+|nos\s+)?\w+\s+|"
                       r"(quiero|quisiera|necesito|me gustaría|me gustaria)\s+(saber\s+)?(cuánto|cuanto)?\s*"
                       r"(me\s+)?(cuesta|vale|sale|saldría|saldria|costaría|costaria)?\s*)", "", texto,
                       flags=re.IGNORECASE).strip(" ,.")
        return (texto[:117] + "…") if len(texto) > 120 else texto

    def texto_gancho_necesidad(self, necesidad: dict) -> str:
        """Cierre del asesor cuando el cliente ya contó qué quiere: confirma
        lo anotado (con el área calculada) o pide aclarar una medida suelta."""
        medida = (necesidad or {}).get("medida") or {}
        especial = self._proyecto_especial((necesidad or {}).get("texto") or "")
        if especial:
            # Proyecto especial: sin precio de lista; se dice claro qué sigue.
            return (f"La {especial[0][:1].lower() + especial[0][1:]} no tiene un precio único en nuestra lista: la "
                    "agregamos a tu solicitud como *trabajo especial* y el dueño de p8 te da el precio "
                    "después de la visita técnica gratuita. Si quieres hacerlo, toca *Contar mi idea*.")
        anotado = f" ({medida['texto']})" if medida.get("tipo") == "area" else ""
        texto = (f"Anoté lo que me contaste{anotado}. Si quieres seguir con eso, toca *Contar mi idea* "
                 "y lo armamos.")
        if medida.get("tipo") in ("lado", "metros_sueltos"):
            texto += (f" Sobre la medida: ¿esos {medida['valor']:g} metros son de ancho, de largo o el área "
                      "total? Si me das la otra medida (por ejemplo, 3 por 4) calculo el área; si no la "
                      "sabes, la tomamos en la visita técnica.")
        return texto

    def cotizar_necesidad(self, sesion: SesionChat) -> dict:
        """"Sí" a cotizar lo que el cliente contó: se entiende como si lo
        hubiera escrito en "Contar mi idea" (servicios + área + plazo, con la
        confirmación "Esto fue lo que entendí"), o como trabajo especial si
        no está en el catálogo."""
        necesidad = sesion.necesidad or {}
        sesion.necesidad = dict(necesidad, usada=True)
        self.iniciar_arbol(sesion)
        texto = necesidad.get("texto") or ""
        medida = necesidad.get("medida") or {}
        if medida.get("tipo") == "area" and not idea_cliente.area_por_regla(texto):
            texto = f"{texto}. Área {medida['valor']:g} m2"  # medida que llegó en otro mensaje
        resultado = self._procesar_idea(sesion, texto)
        resultado["respuesta"] = "Retomo lo que me contaste. " + resultado["respuesta"]
        return resultado

    # ------------------------------------------------------------------
    # Confirmación de tema (memoria estructurada de la sesión)
    # ------------------------------------------------------------------
    def _label_categoria(self, categoria_id: str) -> str:
        return self.CATEGORIA_LABEL_CORTO.get(categoria_id, catalogo.nombre_categoria(categoria_id))

    def confirmar_tema(self, sesion: SesionChat) -> dict:
        """El usuario quiere cotizar sin nombrar el proyecto pero la sesión ya
        tiene un `tema_sesion`: no se asume, se pregunta. La respuesta
        explícita del usuario (botones) decide — ver `responder_confirmacion_tema`.
        Si además el cliente ya contó QUÉ quiere (`necesidad`), se pregunta por
        eso: "Sí" lo lleva directo a ese servicio con sus medidas."""
        sesion.confirmando_tema = True
        necesidad = self.necesidad_vigente(sesion)
        if necesidad:
            return {
                "respuesta": ("Con gusto. Por lo que veníamos hablando, ¿quieres cotizar el trabajo que me "
                              "contaste?"),
                "estado": "arbol", "ficha_proyecto": None,
                "options": _opciones_confirmacion_tema(con_necesidad=True),
            }
        categoria = sesion.tema_sesion["categoria"]
        return {
            "respuesta": (
                f"Con gusto. Por lo que veníamos hablando, ¿tu solicitud es sobre "
                f"*{self._label_categoria(categoria)}*?"
            ),
            "estado": "arbol", "ficha_proyecto": None,
            "options": _opciones_confirmacion_tema(),
        }

    @staticmethod
    def necesidad_vigente(sesion: SesionChat) -> Optional[dict]:
        necesidad = sesion.necesidad
        return necesidad if necesidad and not necesidad.get("usada") and necesidad.get("texto") else None

    def responder_confirmacion_tema(self, sesion: SesionChat, valor: str) -> dict:
        sesion.confirmando_tema = False
        if self.necesidad_vigente(sesion):
            if valor == SENTINEL_TEMA_SI:
                return self.cotizar_necesidad(sesion)
            sesion.necesidad["usada"] = True  # "No, quiero otro servicio": no se vuelve a ofrecer
            return self.iniciar_arbol(sesion)
        categoria = (sesion.tema_sesion or {}).get("categoria")
        if valor == SENTINEL_TEMA_SI and categoria and catalogo.categoria_valida(categoria):
            return self.iniciar_arbol_en_categoria(sesion, categoria)
        return self.iniciar_arbol(sesion)  # "No, quiero otro servicio": menú normal de categorías

    def iniciar_arbol_en_categoria(self, sesion: SesionChat, categoria: str) -> dict:
        """Arranca el árbol ya dentro de `categoria` (salta solo la elección de
        categoría de la Fase 1). Pasa por `_avanzar_arbol_categoria`, así que
        apila el estado y "← Volver" regresa al menú de categorías."""
        self.iniciar_arbol(sesion)
        resultado = self._avanzar_arbol_categoria(sesion, categoria)
        resultado["respuesta"] = (
            f"Perfecto, continuamos con *{self._label_categoria(categoria)}*. " + resultado["respuesta"]
        )
        return resultado

    def es_token_de_arbol(self, valor: str) -> bool:
        """True si `valor` es exactamente el id de una categoría del árbol
        (o el sentinel "no estoy seguro") — cadenas que ningún humano
        escribiría a mano, solo pueden venir de tocar un botón. Usado por
        `router.py` como red de seguridad: ver `recuperar_token_arbol`."""
        valor = (valor or "").strip()
        return bool(valor) and (
            valor in (catalogo.ID_NO_SEGURO, catalogo.SENTINEL_VOLVER) or catalogo.categoria_valida(valor)
        )

    def recuperar_token_arbol(self, sesion: SesionChat, valor: str) -> dict:
        """Red de seguridad ante pérdida de continuidad de sesión: si llega
        un mensaje que es literalmente el id de una categoría del árbol
        pero la sesión no está marcada como `en_arbol` (ej. el `session_id`
        del turno anterior no resolvió a la fila esperada y el backend creó
        una sesión nueva en blanco), en vez de clasificarlo como texto libre
        desconocido y escalarlo a la IA, se arranca el árbol y se procesa
        ese click inmediatamente — el usuario nunca debería notar que hubo
        un problema de continuidad."""
        self.iniciar_arbol(sesion)
        return self._avanzar_arbol(sesion, valor)

    def opciones_estado_actual(self, sesion: SesionChat) -> Optional[list]:
        """Reconstrucción de solo lectura: qué `options` deberían acompañar
        al último mensaje del bot si la sesión se recupera ahora mismo (sin
        mutar la sesión ni generar un nuevo mensaje). Usada por el endpoint
        de estado (`GET /chatbot/api/estado/`) para que el frontend
        reconstruya el menú visible correcto al reabrir el widget — el
        texto de los mensajes ya vive en `ChatMessage`, solo hacen falta
        los botones."""
        if sesion.finalizada:
            return None if sesion.conversacion_cerrada else self._opciones_tras_solicitud(sesion)
        if sesion.en_arbol and sesion.idea:
            etapa = sesion.idea.get("etapa")
            if etapa == "confirmar":
                return self._opciones_confirmar_idea(sesion.idea)
            if etapa == "personalizado":
                return self._opciones_personalizado(sesion.idea)
            if etapa == "paquete":
                return self._opciones_paquete()
            if etapa == "elegir":
                return self._siguiente_paso_idea(copy.deepcopy(sesion))["options"]
            return [_opcion_volver()]
        if sesion.en_arbol:
            _, opciones = self._render_menu_actual(sesion)
            return opciones
        if sesion.en_contacto:
            opciones, _ = self._controles_paso_actual(sesion)
            if opciones is not None:
                return opciones
        if sesion.confirmando_tema and (sesion.tema_sesion or self.necesidad_vigente(sesion)):
            return _opciones_confirmacion_tema(con_necesidad=bool(self.necesidad_vigente(sesion)))
        return None

    def selector_estado_actual(self, sesion: SesionChat) -> Optional[dict]:
        """Igual que `opciones_estado_actual`, para el menú desplegable de
        franjas: si la sesión quedó esperando el horario de la visita, se
        recalcula con la disponibilidad de AHORA (una franja pudo ocuparse
        mientras el widget estuvo cerrado)."""
        if sesion.finalizada or not sesion.en_contacto:
            return None
        _, selector = self._controles_paso_actual(sesion)
        return selector

    def _render_menu_actual(self, sesion: SesionChat) -> tuple[str, Optional[list]]:
        if sesion.arbol_paso == "grupo" and sesion.arbol_categoria:
            return self._texto_menu_grupo(sesion), self._opciones_grupo(sesion)
        if sesion.arbol_paso == "subgrupo" and sesion.arbol_categoria and sesion.arbol_grupo:
            return self._texto_menu_subgrupo(sesion), self._opciones_subgrupo(sesion)
        if sesion.arbol_paso in ("servicio", "desambiguacion") and sesion.arbol_categoria:
            return self._texto_menu_servicio(sesion), self._opciones_servicio(sesion)
        if sesion.arbol_paso == "area" and sesion.arbol_resultado:
            return self._texto_pregunta_area(sesion), self._opciones_area(sesion)
        if sesion.arbol_paso == "preferencia_precio" and sesion.arbol_resultado:
            return self._texto_pregunta_preferencia_precio(), self._opciones_preferencia_precio()
        if sesion.arbol_paso == "mas_info" and sesion.arbol_resultado:
            return self._texto_pregunta_mas_info(sesion), self._opciones_mas_info(sesion)
        if sesion.arbol_paso == "agregar_servicio":
            return self._texto_pregunta_agregar_servicio(sesion), self._opciones_agregar_servicio()
        if sesion.arbol_paso == "autorizacion_datos":
            return self._texto_autorizacion_datos(), self._opciones_autorizacion_datos()
        return self._texto_menu_categoria(), self._opciones_categoria()

    # Etiquetas cortas de una sola línea para los BOTONES del menú de
    # categorías. El `nombre` completo de `arbol_servicios.json` (con la
    # aclaración entre paréntesis, ej. "... (acabados generales)") se
    # conserva tal cual para uso en texto plano (ver `_texto_menu_grupo`,
    # que sí tiene espacio para una frase completa) — la aclaración no se
    # perdió, solo se sacó de dentro del botón, donde forzaba un wrap
    # inconsistente entre opciones de distinta longitud.
    CATEGORIA_LABEL_CORTO = {
        "pisos_paredes_pintura": "Pisos, paredes y pintura",
        "bano_cocina_integral": "Baño o cocina completos",
        "plomeria_electricidad": "Plomería o electricidad",
        "carpinteria": "Puertas, ventanas o muebles a medida",
        "fachada_exteriores": "Fachada o exteriores",
        "construccion_nueva": "Construcción nueva desde cero",
        catalogo.ID_NO_SEGURO: "No estoy seguro",
    }

    def _texto_menu_categoria(self) -> str:
        return "¿Qué tipo de proyecto tienes en mente? Elige la opción que más se acerque:"

    def _opciones_categoria(self) -> list:
        return [
            {"label": self.CATEGORIA_LABEL_CORTO.get(c["id"], c["nombre"]), "value": c["id"]}
            for c in catalogo.listar_categorias()
        ] + [{"label": ETIQUETA_CONTAR_IDEA, "value": SENTINEL_CONTAR_IDEA}]

    def _texto_menu_grupo(self, sesion: SesionChat) -> str:
        nombre_cat = catalogo.nombre_categoria(sesion.arbol_categoria)
        return f"Dentro de \"{nombre_cat}\", ¿cuál de estas opciones se ajusta más a lo que necesitas?"

    def _opciones_grupo(self, sesion: SesionChat) -> list:
        grupos = catalogo.grupos_de_categoria(sesion.arbol_categoria) or {}
        opciones = [{"label": g["label"], "value": gid} for gid, g in grupos.items()]
        opciones.append(_opcion_ir_a_rag())
        opciones.append(_opcion_volver())
        return opciones

    def _texto_menu_subgrupo(self, sesion: SesionChat) -> str:
        grupos = catalogo.grupos_de_categoria(sesion.arbol_categoria) or {}
        nombre_grupo = grupos.get(sesion.arbol_grupo, {}).get("label", "")
        return f"Dentro de \"{nombre_grupo}\", ¿cuál de estas opciones se ajusta más a lo que necesitas?"

    def _opciones_subgrupo(self, sesion: SesionChat) -> list:
        subgrupos = catalogo.subgrupos_de_grupo(sesion.arbol_categoria, sesion.arbol_grupo) or {}
        opciones = [{"label": sg["label"], "value": sgid} for sgid, sg in subgrupos.items()]
        opciones.append(_opcion_ir_a_rag())
        opciones.append(_opcion_volver())
        return opciones

    def _texto_menu_servicio(self, sesion: SesionChat) -> str:
        return "Elige la opción que mejor describa el trabajo específico:"

    def _servicios_del_menu_actual(self, sesion: SesionChat) -> list:
        if sesion.arbol_subgrupo:
            subgrupos = catalogo.subgrupos_de_grupo(sesion.arbol_categoria, sesion.arbol_grupo) or {}
            return subgrupos.get(sesion.arbol_subgrupo, {}).get("servicios", [])
        grupos = catalogo.grupos_de_categoria(sesion.arbol_categoria)
        if grupos:
            return grupos.get(sesion.arbol_grupo, {}).get("servicios", [])
        return list(catalogo.servicios_de_categoria(sesion.arbol_categoria).values())

    def _opciones_servicio(self, sesion: SesionChat) -> list:
        if sesion.arbol_paso == "desambiguacion":
            servicios = [
                catalogo.obtener_servicio(sesion.arbol_categoria, sid)
                for sid in sesion.arbol_candidatos
            ]
            servicios = [s for s in servicios if s]
        else:
            servicios = self._servicios_del_menu_actual(sesion)
        opciones = [{"label": s["nombre"], "value": s["id"]} for s in servicios]
        opciones.append(_opcion_ir_a_rag())
        opciones.append(_opcion_volver())
        return opciones

    # ------------------------------------------------------------------
    # Botón "← Volver" (un nivel hacia atrás, sin reiniciar el árbol)
    # ------------------------------------------------------------------
    def _apilar_estado(self, sesion: SesionChat) -> None:
        """Guarda el estado ACTUAL del árbol (el menú/paso desde el que se
        está a punto de avanzar) para que `_volver` pueda restaurarlo tal
        cual. Debe llamarse antes de mutar cualquier campo `arbol_*`. Es una
        copia profunda: `arbol_resultado` se muta después (área, preferencia)
        y el snapshot no debe verse afectado."""
        sesion.arbol_historial.append({
            "paso": sesion.arbol_paso,
            "categoria": sesion.arbol_categoria,
            "grupo": sesion.arbol_grupo,
            "subgrupo": sesion.arbol_subgrupo,
            "candidatos": list(sesion.arbol_candidatos),
            "resultado": copy.deepcopy(sesion.arbol_resultado),
            "servicios_acumulados": copy.deepcopy(sesion.servicios_acumulados),
        })

    def _restaurar_estado(self, sesion: SesionChat) -> None:
        snap = sesion.arbol_historial.pop()
        sesion.arbol_paso = snap["paso"]
        sesion.arbol_categoria = snap["categoria"]
        sesion.arbol_grupo = snap["grupo"]
        # `.get`: compatibilidad con snapshots guardados antes de que
        # existiera el nivel de subgrupo (ver `SUBGRUPOS_GRUPO`) o la
        # selección de múltiples servicios.
        sesion.arbol_subgrupo = snap.get("subgrupo")
        sesion.arbol_candidatos = list(snap["candidatos"])
        sesion.arbol_resultado = snap["resultado"]
        sesion.servicios_acumulados = list(snap.get("servicios_acumulados") or [])
        sesion.en_arbol = True

    def _volver(self, sesion: SesionChat) -> dict:
        """Retrocede UN paso del árbol restaurando el snapshot anterior.
        Como el snapshot incluye `arbol_resultado`, volver desde el paso de
        área/preferencia descarta automáticamente el servicio resuelto y
        cualquier total ya calculado: si el usuario elige otro servicio, la
        ficha final se arma desde cero, sin datos del servicio anterior."""
        if not sesion.arbol_historial:
            # Primer nivel (o estado anterior a esta función): no hay a
            # dónde retroceder, se re-muestra el menú vigente.
            texto, opciones = self._render_menu_actual(sesion)
            prefijo = "Ya estás en el menú principal. " if sesion.arbol_paso == "categoria" else ""
            return {"respuesta": prefijo + texto, "estado": "arbol", "ficha_proyecto": None, "options": opciones}

        self._restaurar_estado(sesion)
        texto, opciones = self._render_menu_actual(sesion)
        return {"respuesta": "Volvamos un paso atrás. " + texto,
                "estado": "arbol", "ficha_proyecto": None, "options": opciones}

    def _volver_contacto(self, sesion: SesionChat) -> dict:
        """Retrocede UNA pregunta de Fase 3, descartando la respuesta que se
        había dado a la pregunta a la que se vuelve (y los indicadores que
        se derivaron de ella). Desde la primera pregunta de Fase 3 vuelve al
        último paso del árbol, descartando TODO lo capturado en Fase 3
        (incluida el área copiada desde el árbol, que se vuelve a copiar si
        el usuario reelige un servicio por m²/ml)."""
        campos = self._campos_contacto_efectivos(sesion)
        sesion.correccion = None
        sesion.municipio_candidatos = []
        self._limpiar_estado_fase3(sesion)

        if sesion.indice_contacto > 0:
            sesion.indice_contacto -= 1
            sesion.reintentos_campo_actual = 0
            campo, pregunta = campos[sesion.indice_contacto]
            sesion.datos.pop(campo, None)
            sesion.datos.pop("area_parcial", None)
            if campo in (sesion.datos.get("pendientes_visita") or []):
                sesion.datos["pendientes_visita"].remove(campo)
            # Indicadores derivados de una respuesta puntual: se recalculan
            # cuando el usuario vuelva a responder ese campo.
            if campo == CAMPO_UBICACION:
                self._borrar_ubicacion(sesion)
            elif campo == CAMPO_MUNICIPIO:
                sesion.datos.pop("municipio_codigo", None)
                sesion.datos.pop("departamento", None)
            elif campo == "ubicacion_zona":
                sesion.datos.pop("aplica_viaticos", None)
            elif campo == "observaciones":
                sesion.datos.pop("urgencia_detectada", None)
            elif campo == CAMPO_PERFIL_CLIENTE:
                # Volvió a esa pregunta por su cuenta: su respuesta anterior
                # se descarta (no es repetirla: la pidió él).
                sesion.perfil_cliente = None
            return self._respuesta_contacto(sesion, "Volvamos a la pregunta anterior. "
                                            + self._pregunta_de(sesion, campo))

        sesion.en_contacto = False
        sesion.indice_contacto = 0
        sesion.reintentos_campo_actual = 0
        sesion.datos = {}
        if sesion.arbol_historial:
            self._restaurar_estado(sesion)
            prefijo = "Volvamos un paso atrás. "
        else:
            # Sesión previa a esta función, sin historial: no hay paso
            # exacto al que volver, se reinicia al primer menú.
            sesion.arbol_paso = "categoria"
            sesion.arbol_categoria = None
            sesion.arbol_grupo = None
            sesion.arbol_subgrupo = None
            sesion.arbol_candidatos = []
            sesion.arbol_resultado = None
            sesion.servicios_acumulados = []
            sesion.en_arbol = True
            prefijo = "Volvamos al inicio del menú. "
        texto, opciones = self._render_menu_actual(sesion)
        return {"respuesta": prefijo + texto, "estado": "arbol", "ficha_proyecto": None, "options": opciones}

    def _opciones_contacto(self, campo: str) -> list:
        """Botones de un paso de Fase 3: los propios del campo (ej. zona
        urbana/rural) + siempre "← Volver"."""
        propias = list(_opciones_para_campo(campo) or [])
        if campo == CAMPO_UBICACION:
            propias = [{"label": ETIQUETA_SIN_MAPA, "value": SENTINEL_SIN_MAPA}]
        if campo == CAMPO_HORARIO_VISITA:
            propias = [{"label": ETIQUETA_SIN_HORARIO, "value": SENTINEL_SIN_HORARIO}]
        return propias + [_opcion_volver()]

    def _selector_contacto(self, campo: str, sesion: Optional[SesionChat] = None) -> Optional[dict]:
        """Menú desplegable de franjas ("horario_visita") o mapa ("ubicacion")."""
        if campo == CAMPO_UBICACION:
            return self._selector_mapa(sesion)
        if campo != CAMPO_HORARIO_VISITA or self.agenda is None:
            return None
        return self.agenda.selector()

    def _selector_mapa(self, sesion: Optional[SesionChat]) -> dict:
        """Mismo protocolo `selector` (sin endpoint nuevo): el widget dibuja
        un mapa Leaflet y manda "ubicacion:<lat>,<lng>" al confirmar."""
        datos = sesion.datos if sesion else {}
        punto = None
        if datos.get("latitud") is not None and datos.get("longitud") is not None:
            punto = [datos["latitud"], datos["longitud"]]
        return {
            "tipo": "mapa",
            "centro": punto or list(self.base_coordenadas),
            "zoom": 17 if punto else 13,
            "punto": punto,
            "placeholder": "Marca el lugar de la obra",
            "confirm_label": "Confirmar punto",
            "aria_label": "Mapa para marcar el lugar de la obra",
            "groups": [],
        }

    def _borrar_ubicacion(self, sesion: SesionChat) -> None:
        fuente = sesion.datos.get("fuente_ubicacion")
        for clave in ("ubicacion", "latitud", "longitud", "distancia_km", "fuente_ubicacion",
                      "municipio_sugerido"):
            sesion.datos.pop(clave, None)
        if fuente == "mapa":
            sesion.datos.pop("direccion", None)  # era la geocodificada

    def _pregunta_de(self, sesion: SesionChat, campo: str) -> str:
        """Pregunta de un campo de Fase 3; la del municipio cambia cuando
        hay uno estimado a partir del punto del mapa."""
        sugerido = sesion.datos.get("municipio_sugerido")
        if campo == CAMPO_MUNICIPIO and sugerido and mun.existe(sugerido.get("codigo")):
            etiqueta = mun.etiqueta(sugerido["codigo"])
            if sugerido.get("origen") == "centro_poblado" and sugerido.get("lugar"):
                return (f"Por el punto que marcaste, la obra parece quedar cerca de "
                        f"{sugerido['lugar']}, municipio de {etiqueta}. ¿Es correcto? Si no, "
                        "escribe el municipio.")
            return f"Según el punto que marcaste, la obra queda en {etiqueta}. ¿Es correcto?"
        return self._paso_de(sesion, campo) + dict(CAMPOS_CONTACTO)[campo]

    def _paso_de(self, sesion: SesionChat, campo: str) -> str:
        """N14: sin numeración («Paso X de N») en la toma de datos; se deja la
        función para quien la llame (devuelve siempre "")."""
        return ""

    def _avanzar_arbol(self, sesion: SesionChat, mensaje_usuario: str) -> dict:
        valor = (mensaje_usuario or "").strip()

        # Permite cancelar o preguntar una FAQ sin perder el punto del árbol
        # (mismo patrón que ya usaba la entrevista vieja para esto).
        intencion = clasificar_intencion(mensaje_usuario, modo_estructurado=True)
        if intencion.nombre == "cancelar":
            self._resetear_sesion(sesion)
            return {
                "respuesta": "Sin problema, cancelé la solicitud. ¿En qué más te puedo ayudar?",
                "estado": "faq", "ficha_proyecto": None, "options": None,
            }
        if intencion.nombre == "faq":
            texto, opciones = self._render_menu_actual(sesion)
            return {
                "respuesta": intencion.respuesta_faq + "\n\n" + PREFIJO_SEGUIR_COTIZACION + texto,
                "estado": "arbol", "ficha_proyecto": None, "options": opciones,
            }

        # "Contar mi idea": va después de la clasificación de arriba (que no
        # cambia) y antes de "Volver", porque la confirmación usa ese botón
        # para deshacer la extracción.
        if sesion.idea:
            resultado = self._avanzar_idea(sesion, valor)
            if resultado is not None:
                return resultado
        if valor == SENTINEL_CONTAR_IDEA:
            sesion.idea = {"etapa": "esperando"}
            return {"respuesta": MENSAJE_PIDE_IDEA, "estado": "arbol", "ficha_proyecto": None,
                    "options": [_opcion_volver()]}

        if valor == catalogo.SENTINEL_IR_A_RAG:
            sesion.en_arbol = False
            return {
                # Sin frases especiales: el botón retoma la cotización donde iba
                # (antes había que escribir "quiero cotizar").
                "respuesta": (
                    "Claro, cuéntame tu duda y te respondo. Tu cotización queda guardada "
                    "justo donde íbamos."
                ),
                "estado": "ai_handoff", "ficha_proyecto": None,
                "options": [{"label": ETIQUETA_SEGUIR_SOLICITUD, "value": SENTINEL_SEGUIR_SOLICITUD}],
            }

        if _es_peticion_volver(valor):
            return self._volver(sesion)

        # "No sé" a la pregunta de medidas: quedan pendientes para la visita
        # (antes se repetían los ejemplos sin fin). Va antes que la detección
        # de preguntas: "no lo sé, ¿cuánto me costaría?" también es un "no sé".
        if (sesion.arbol_paso == "area" and not valor.startswith("__") and rv.es_no_se(valor)
                and not rv.interpretar_medidas(valor)):
            return self._area_pendiente(sesion, valor)

        # "¿Cuánto me saldría todo?" con servicios ya elegidos: números del
        # sistema (nunca del LLM), y se retoma el mismo paso.
        if (not valor.startswith("__") and rv.es_pregunta_costo(valor) and self._es_pregunta_general(valor)
                and self._servicios_de_la_solicitud(sesion)):
            texto, opciones = self._render_menu_actual(sesion)
            return {"respuesta": self.texto_costo_solicitud(sesion) + "\n\n" + PREFIJO_SEGUIR_COTIZACION + texto,
                    "estado": "arbol", "ficha_proyecto": None, "options": opciones}

        # Después de la clasificación de intención de arriba (que no cambia):
        # una pregunta que no fue FAQ va al asesor RAG y se re-muestra el
        # mismo menú; una molestia recibe disculpa y el menú. Solo reglas.
        # `parece_pregunta` también reconoce preguntas sin "¿?" ("quiero saber
        # si el laminado aguanta humedad"), salvo en el paso de medidas, donde
        # "no sé cuántos metros son" es una respuesta.
        if not valor.startswith("__"):
            comprension = comprender_por_reglas(valor)
            if comprension is None and sesion.arbol_paso != "area" and parece_pregunta(valor):
                comprension = Comprension("pregunta")
            if comprension is not None and comprension.tipo in ("pregunta", "confusion"):
                texto, opciones = self._render_menu_actual(sesion)
                if comprension.tipo == "confusion":
                    return {"respuesta": "Perdón por la confusión. Elige una opción de abajo o "
                                         "escríbeme tu pregunta. " + texto,
                            "estado": "arbol", "ficha_proyecto": None, "options": opciones}
                return self._al_asesor(sesion, valor)
            # Descripción libre (8+ palabras, sin pregunta/corrección/navegación)
            # en un paso de menú: se intenta entender como idea del cliente; si
            # no se reconoce nada, le responde el asesor IA con contexto.
            if (comprension is None and sesion.arbol_paso in PASOS_MENU_ARBOL
                    and len(valor.split()) >= idea_cliente.MIN_PALABRAS_DESCRIPCION):
                return self._procesar_idea(sesion, valor, asesor_si_vacia=True)

        if sesion.arbol_paso == "categoria":
            return self._avanzar_arbol_categoria(sesion, valor)
        if sesion.arbol_paso == "grupo":
            return self._avanzar_arbol_grupo(sesion, valor)
        if sesion.arbol_paso == "subgrupo":
            return self._avanzar_arbol_subgrupo(sesion, valor)
        if sesion.arbol_paso == "area":
            return self._avanzar_arbol_area(sesion, valor)
        if sesion.arbol_paso == "preferencia_precio":
            return self._avanzar_arbol_preferencia_precio(sesion, valor)
        if sesion.arbol_paso == "mas_info":
            return self._avanzar_arbol_mas_info(sesion, valor)
        if sesion.arbol_paso == "agregar_servicio":
            return self._avanzar_arbol_agregar_servicio(sesion, valor)
        if sesion.arbol_paso == "autorizacion_datos":
            return self._avanzar_arbol_autorizacion(sesion, valor)
        # "servicio" o "desambiguacion"
        return self._avanzar_arbol_servicio(sesion, valor)

    # ------------------------------------------------------------------
    # "Contar mi idea con mis palabras"
    # ------------------------------------------------------------------
    def _menu_tras_idea(self, sesion: SesionChat, prefijo: str) -> dict:
        texto, opciones = self._render_menu_actual(sesion)
        return {"respuesta": prefijo + texto, "estado": "arbol", "ficha_proyecto": None, "options": opciones}

    def _procesar_idea(self, sesion: SesionChat, texto: str, desde_menu: bool = False,
                       asesor_si_vacia: bool = False) -> dict:
        """Extrae (reglas + LLM verificado) y pide confirmación. Si no está en
        el catálogo pero describe una obra ("pintar una reja", "un segundo
        piso"), ofrece agregarla como TRABAJO ESPECIAL (se cotiza tras la
        visita). Si no se entiende nada, sigue el menú sin contar reintento.
        `desde_menu`: el texto llegó en vez de tocar un botón.
        `asesor_si_vacia`: si no se reconoce ningún servicio ni obra ("no es
        construcción nueva", "estos servicios no me sirven"), le responde el
        asesor IA con el contexto del paso y luego se repite el menú (antes:
        "No reconocí esa opción" y el menú, sin responderle nada)."""
        if ub.menciona_fuera_de_colombia(texto):
            sesion.idea = None
            return self._menu_tras_idea(sesion, ub.MENSAJE_SOLO_COLOMBIA_INFO + "\n\n")
        limpio = idea_cliente.quitar_datos_de_contacto(texto)  # lo único que se guarda
        especial = self._proyecto_especial(limpio)
        if especial:
            return self._ofrecer_personalizado(sesion, limpio, *especial)
        if OBJETOS_FUERA_DE_CATALOGO_REGEX.search(rv.normalizar(limpio)):
            return self._ofrecer_personalizado(sesion, limpio)
        extraccion = idea_cliente.extraer(limpio, self.extractor_idea)
        if not extraccion.servicios and not extraccion.dudosos and extraccion.candidatos:
            # Solo palabras ambiguas ("un techo": cubierta o cielo raso): se
            # le muestran los candidatos para que elija, en vez de perderlos.
            extraccion.dudosos = [list(extraccion.candidatos)]
        if extraccion.vacia:
            sesion.idea = None
            if self._parece_pedido_de_obra(limpio):
                return self._ofrecer_personalizado(sesion, limpio)
            if desde_menu or asesor_si_vacia:
                return self._al_asesor(sesion, limpio)
            prefijo = "Gracias por contarme. Para ubicar bien tu proyecto, "
            return self._menu_tras_idea(sesion, prefijo)
        sesion.idea = {"etapa": "confirmar", **extraccion.como_dict()}
        return self._siguiente_paso_idea(sesion)

    # ------------------------------------------------------------------
    # Trabajo especial: lo que el cliente pide y no está en el catálogo
    # ------------------------------------------------------------------
    # Verbo de obra CONCRETO + algo sobre qué hacerlo: "pintar una reja",
    # "arreglar la canal", "hacer una piscina". "Hacer algo bonito en la casa"
    # no es un trabajo concreto (no se ofrece como trabajo especial).
    _VERBO_OBRA_REGEX = re.compile(
        r"\b(cambiar|instalar|poner|pintar|arreglar|reparar|construir|remodelar|enchapar|levantar|tumbar|"
        r"demoler|impermeabilizar|soldar|resanar|tapar|techar|ampliar|adecuar|montar|fabricar|forrar|"
        r"hacer (un|una|el|la|los|las|unos|unas|mi|su) (?!cosa|algo)\w{4,})\b"
    )

    def _parece_pedido_de_obra(self, texto: str) -> bool:
        """¿El texto pide un trabajo concreto? Para ofrecerlo como trabajo
        especial. Un saludo o una idea vaga siguen al menú normal."""
        if rv.es_saludo(texto) or rv.es_despedida(texto):
            return False
        normalizado = rv.normalizar(texto)
        return bool(self._VERBO_OBRA_REGEX.search(normalizado) or OBJETOS_FUERA_DE_CATALOGO_REGEX.search(normalizado))

    @staticmethod
    def _nombre_trabajo_especial(texto: str) -> str:
        # Sin quejas, sin "quiero saber cuánto me sale" ni la pregunta del final.
        texto = idea_cliente.limpiar_trabajo(texto) or texto
        nombre = re.sub(r"^(quiero|quisiera|necesito|me gustaria|me gustaría|deseo|toca|tengo que|hay que)\s+",
                        "", (texto or "").strip(" .,¿?¡!"), flags=re.IGNORECASE).strip()
        nombre = nombre[:1].upper() + nombre[1:]
        return (nombre[:77] + "…") if len(nombre) > 80 else nombre

    def _opciones_personalizado(self, idea: dict) -> list:
        lista = ("Ver servicios de construcción" if idea.get("especial") and idea.get("categoria")
                 else "Elegir de la lista de servicios")
        return [{"label": "Agregarlo a mi solicitud", "value": SENTINEL_PERSONALIZADO_SI},
                {"label": lista, "value": SENTINEL_PERSONALIZADO_LISTA}, _opcion_volver()]

    def _ofrecer_personalizado(self, sesion: SesionChat, texto: str, nombre: Optional[str] = None,
                               categoria: Optional[str] = None, explicacion: Optional[str] = None) -> dict:
        """No está en la lista de precios: se dice así, se ofrece agregarlo a
        la solicitud (el dueño lo cotiza tras la visita) y, como la cotización
        automática no funciona para este trabajo, se da también el WhatsApp
        para cuadrarlo directamente con el dueño."""
        nombre = nombre or self._nombre_trabajo_especial(texto)
        sesion.idea = {"etapa": "personalizado", "nombre": nombre, "texto": (texto or "")[:300],
                       "categoria": categoria or sesion.arbol_categoria, "especial": bool(explicacion)}
        motivo = explicacion or (f"«{nombre}» no está en nuestra lista de precios de referencia, así que "
                                 "no te puedo dar un estimado automático.")
        contacto = f"por [WhatsApp]({self.url_whatsapp})" if self.url_whatsapp else "por WhatsApp"
        respuesta = (f"{motivo} Puedo agregarlo a tu solicitud como trabajo especial: el dueño de p8 lo "
                     "revisa y te da el precio después de la visita técnica gratuita. Si prefieres "
                     f"cuadrarlo directamente con él, escríbenos {contacto}.")
        return {"respuesta": respuesta, "estado": "arbol", "ficha_proyecto": None,
                "options": self._opciones_personalizado(sesion.idea)}

    def _agregar_servicio_personalizado(self, sesion: SesionChat) -> dict:
        """Lo agrega a la solicitud como un servicio más, sin precio
        (`cotizacion_tras_visita`). "← Volver" lo quita, como a cualquier otro."""
        idea = sesion.idea or {}
        sesion.idea = None
        self._apilar_estado(sesion)
        categoria = idea.get("categoria") if catalogo.categoria_valida(idea.get("categoria") or "") else None
        if categoria:
            sesion.arbol_categoria = categoria
        numero = 1 + sum(1 for s in sesion.servicios_acumulados if s.get("personalizado"))
        sesion.arbol_candidatos = []
        sesion.arbol_resultado = {
            "servicio_id": f"personalizado-{numero}", "documento_fuente": "",
            "nombre": idea.get("nombre") or "Trabajo especial", "categoria": categoria,
            "roles": [], "unidad_cobro": None, "precio_solo_mano_obra": None, "precio_con_materiales": None,
            "incluido_sin_costo": False, "area_o_longitud": None, "precio_total_solo_mano_obra": None,
            "precio_total_con_materiales": None, "preferencia_precio": None,
            "personalizado": True, "descripcion_cliente": idea.get("texto") or "",
        }
        # Sin "Más información": el asesor no tiene datos de un trabajo que
        # no está en la lista.
        sesion.servicios_con_mas_info.append(self._clave_servicio(sesion.arbol_resultado))
        return self._cerrar_servicio_y_preguntar_mas_info(sesion)

    def _ir_a_categoria(self, sesion: SesionChat, categoria: str) -> dict:
        """Abre el submenú de `categoria` sin reiniciar el árbol (conserva los
        servicios ya elegidos). "← Volver" regresa a donde estaba."""
        self._apilar_estado(sesion)
        sesion.arbol_categoria = categoria
        sesion.arbol_grupo = None
        sesion.arbol_subgrupo = None
        sesion.arbol_candidatos = []
        sesion.arbol_resultado = None
        sesion.arbol_paso = "grupo" if catalogo.grupos_de_categoria(categoria) else "servicio"
        texto, opciones = self._render_menu_actual(sesion)
        return {"respuesta": texto, "estado": "arbol", "ficha_proyecto": None, "options": opciones}

    def _siguiente_paso_idea(self, sesion: SesionChat) -> dict:
        idea = sesion.idea
        servicios = idea_cliente.catalogo_servicios()
        if idea.get("dudosos"):
            idea["etapa"] = "elegir"
            grupo = [c for c in idea["dudosos"][0] if c in servicios]
            ver_mas = len(grupo) > MAX_OPCIONES_DUDOSO and not idea.get("ver_mas")
            visibles = grupo[:MAX_OPCIONES_DUDOSO] if ver_mas else grupo
            opciones = [{"label": servicios[c]["nombre"], "value": PREFIJO_IDEA_SERVICIO + c} for c in visibles]
            if ver_mas:
                opciones.append({"label": "Ver más servicios", "value": SENTINEL_IDEA_VER_MAS})
            opciones += [{"label": "Ninguno de estos servicios", "value": SENTINEL_IDEA_NINGUNO}, _opcion_volver()]
            return {"respuesta": "Para entenderte bien: ¿cuál de estos servicios se parece más a lo que necesitas?",
                    "estado": "arbol", "ficha_proyecto": None, "options": opciones}
        if not (idea.get("servicios") or idea.get("area") or idea.get("plazo_dias")):
            # Tocó "Ninguno de estos" en todo: se ofrece como trabajo especial.
            texto = idea.get("detalles") or ""
            sesion.idea = None
            if texto and self._parece_pedido_de_obra(texto):
                return self._ofrecer_personalizado(sesion, texto)
            return self._menu_tras_idea(sesion, "Gracias por contarme. Para ubicar bien tu proyecto, ")
        idea["etapa"] = "confirmar"
        return {"respuesta": self._texto_confirmar_idea(idea), "estado": "arbol", "ficha_proyecto": None,
                "options": self._opciones_confirmar_idea(idea)}

    @staticmethod
    def _servicios_por_m2(idea: dict) -> list:
        servicios = idea_cliente.catalogo_servicios()
        return [c for c in idea.get("servicios") or []
                if c in servicios and (servicios[c].get("unidad_cobro") or "").startswith("m²")]

    def _opciones_confirmar_idea(self, idea: Optional[dict] = None) -> list:
        opciones = [{"label": ETIQUETA_IDEA_CONFIRMAR, "value": SENTINEL_IDEA_CONFIRMAR},
                    {"label": ETIQUETA_IDEA_AJUSTAR, "value": SENTINEL_IDEA_CORREGIR}]
        if idea and idea.get("area") and len(self._servicios_por_m2(idea)) >= 2:
            opciones.append({"label": "Corregir área", "value": SENTINEL_IDEA_CORREGIR_AREA})
        return opciones + [_opcion_volver()]

    def _texto_confirmar_idea(self, idea: dict) -> str:
        servicios = idea_cliente.catalogo_servicios()
        lineas = ["Entendí esto:", ""]
        for clave in idea.get("servicios") or []:
            if clave in servicios:
                lineas.append(f"• Servicio: {servicios[clave]['nombre']}")
        if idea.get("area"):
            # Un solo número de área y varios servicios por m²: se dice que
            # aplica a todos (y se puede corregir con «Corregir área»).
            n_m2 = len(self._servicios_por_m2(idea))
            aplica = "" if n_m2 < 2 else (" para ambos" if n_m2 == 2 else f" para los {n_m2} servicios")
            lineas.append(f"• Área: {idea['area']['texto']}{aplica}")
        if idea.get("plazo_dias"):
            lineas.append(f"• Plazo: {idea['plazo_dias']} días")
        if idea.get("detalles"):
            lineas.append(f"• Detalles: {idea['detalles']}")
        lineas += ["", "¿Es correcto?"]
        return "\n".join(lineas)

    def _avanzar_idea(self, sesion: SesionChat, valor: str) -> Optional[dict]:
        """None = el mensaje no es de la idea (ej. tocó una categoría del
        menú mientras se le pedía la descripción): se descarta la idea y el
        árbol lo procesa como siempre."""
        idea = sesion.idea
        if idea.get("etapa") == "area":
            return self._avanzar_area_idea(sesion, valor)
        if _es_peticion_volver(valor):
            sesion.idea = None  # "Volver" deshace: no se aplica nada
            if idea.get("etapa") in ("paquete", "paquete_parte"):
                return self._menu_tras_idea(sesion, "Claro. ")
            return self._menu_tras_idea(sesion, "Listo, no apliqué nada de eso. ")
        etapa = idea.get("etapa")
        if etapa in ("paquete", "paquete_parte"):
            return self._avanzar_paquete(sesion, valor)
        if etapa == "esperando":
            if valor.startswith("__"):
                sesion.idea = None
                return None
            return self._procesar_idea(sesion, valor, asesor_si_vacia=True)
        if etapa == "personalizado":
            if valor == SENTINEL_PERSONALIZADO_SI or (not valor.startswith("__") and rv.si_corto(valor)):
                return self._agregar_servicio_personalizado(sesion)
            if valor == SENTINEL_PERSONALIZADO_LISTA:
                categoria = idea.get("categoria") if idea.get("especial") else None
                sesion.idea = None
                if categoria and catalogo.categoria_valida(categoria):
                    return self._ir_a_categoria(sesion, categoria)
                return self._menu_tras_idea(sesion, "Claro. ")
            valores_menu = {o["value"] for o in (self._render_menu_actual(sesion)[1] or [])}
            if valor.startswith("__") or valor in valores_menu:  # tocó otra opción: se procesa normal
                sesion.idea = None
                return None
            return self._procesar_idea(sesion, valor, desde_menu=True)  # otra descripción
        if etapa == "elegir":
            if valor == SENTINEL_IDEA_VER_MAS:
                idea["ver_mas"] = True
                return self._siguiente_paso_idea(sesion)
            if valor.startswith(PREFIJO_IDEA_SERVICIO) or valor == SENTINEL_IDEA_NINGUNO:
                grupo = idea["dudosos"].pop(0)
                idea.pop("ver_mas", None)
                elegido = valor[len(PREFIJO_IDEA_SERVICIO):] if valor.startswith(PREFIJO_IDEA_SERVICIO) else None
                if elegido in grupo and elegido not in idea["servicios"]:
                    idea["servicios"].append(elegido)
                    # En el orden en que el cliente los mencionó.
                    orden = idea.get("orden") or {}
                    idea["servicios"].sort(key=lambda c: orden.get(c, 10 ** 6))
                return self._siguiente_paso_idea(sesion)
            respuesta = self._siguiente_paso_idea(sesion)
            respuesta["respuesta"] = "Elige una de las opciones, por favor. " + respuesta["respuesta"]
            return respuesta
        # etapa == "confirmar"
        if valor == SENTINEL_IDEA_CONFIRMAR or rv.si_corto(valor):
            return self._aplicar_idea(sesion)
        if valor == SENTINEL_IDEA_CORREGIR_AREA and idea.get("area"):
            idea["etapa"] = "area"
            return {"respuesta": MENSAJE_PIDE_AREA_IDEA, "estado": "arbol", "ficha_proyecto": None,
                    "options": [_opcion_volver()]}
        if valor == SENTINEL_IDEA_CORREGIR:
            sesion.idea = {"etapa": "esperando"}
            return {"respuesta": "Claro. Cuéntamelo de nuevo, con lo que quieras cambiar.",
                    "estado": "arbol", "ficha_proyecto": None, "options": [_opcion_volver()]}
        if not valor.startswith("__") and len(valor.split()) >= idea_cliente.MIN_PALABRAS_DESCRIPCION:
            return self._procesar_idea(sesion, valor)  # una nueva descripción reemplaza la anterior
        return {"respuesta": f"Para seguir, toca «{ETIQUETA_IDEA_CONFIRMAR}», «{ETIQUETA_IDEA_AJUSTAR}» o «Volver».\n\n"
                             + self._texto_confirmar_idea(idea),
                "estado": "arbol", "ficha_proyecto": None, "options": self._opciones_confirmar_idea(idea)}

    def _avanzar_area_idea(self, sesion: SesionChat, valor: str) -> dict:
        """«Corregir área»: «Volver» regresa a la confirmación sin cambiarla."""
        idea = sesion.idea
        if _es_peticion_volver(valor):
            idea["etapa"] = "confirmar"
            return self._siguiente_paso_idea(sesion)
        area = idea_cliente.area_por_regla(valor)
        if area is None:
            numero = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*(?:m2|m²|mts2|metros?(?:\s+cuadrados?)?)?\s*",
                                  valor or "", re.IGNORECASE)
            if numero and 0 < float(numero.group(1).replace(",", ".")) <= 100000:
                valor_m2 = float(numero.group(1).replace(",", "."))
                area = {"valor": valor_m2, "texto": f"{valor_m2:g} m²".replace(".", ",")}
        if area is None:
            return {"respuesta": "No te entendí el área. " + MENSAJE_PIDE_AREA_IDEA, "estado": "arbol",
                    "ficha_proyecto": None, "options": [_opcion_volver()]}
        idea["area"] = area
        idea["etapa"] = "confirmar"
        return self._siguiente_paso_idea(sesion)

    def _aplicar_idea(self, sesion: SesionChat) -> dict:
        """Solo tras confirmar: servicios a la cola del árbol (el primero ya),
        y área/plazo/detalles guardados para omitir esas preguntas."""
        idea = sesion.idea
        sesion.idea = None
        servicios = [c for c in idea.get("servicios") or [] if c in idea_cliente.catalogo_servicios()]
        sesion.idea_aplicada = {
            "area": (idea.get("area") or {}).get("valor"),
            "plazo_dias": idea.get("plazo_dias"),
            "detalles": idea.get("detalles") or "",
            "pendientes": servicios[1:],
        }
        if not servicios:
            return self._menu_tras_idea(sesion, "Listo, lo tengo en cuenta. Ahora, ")
        return self._resolver_servicio_de_idea(sesion, servicios[0], "Perfecto, empecemos con lo que me contaste. ")

    def _resolver_servicio_de_idea(self, sesion: SesionChat, clave: str, prefijo: str) -> dict:
        categoria, sid = clave.split(":", 1)
        servicio = catalogo.obtener_servicio(categoria, sid)
        sesion.arbol_categoria = categoria
        sesion.arbol_grupo = None
        sesion.arbol_subgrupo = None
        respuesta = self._resolver_servicio(sesion, servicio)
        area = (sesion.idea_aplicada or {}).get("area")
        if sesion.arbol_paso == "area" and sesion.en_arbol and area and not self._es_conteo(sesion.arbol_resultado):
            # El área ya la dio el cliente: no se vuelve a preguntar.
            respuesta = self._avanzar_arbol_area(sesion, f"{area:g}")
            prefijo += f"Usé el área que me diste ({area:g} m²). "
        respuesta["respuesta"] = prefijo + (respuesta.get("respuesta") or "")
        return respuesta

    def _avanzar_arbol_categoria(self, sesion: SesionChat, valor: str) -> dict:
        if valor == catalogo.ID_NO_SEGURO:
            sesion.en_arbol = False
            return {
                "respuesta": (
                    "Sin problema. Cuéntame con tus palabras qué quieres hacer, o pregúntame "
                    "lo que necesites, y te ayudo a ubicarlo."
                ),
                "estado": "ai_handoff", "ficha_proyecto": None, "options": None,
            }
        if not catalogo.categoria_valida(valor):
            return self._opcion_no_reconocida(sesion, valor)

        self._apilar_estado(sesion)
        sesion.arbol_categoria = valor
        sesion.arbol_paso = "grupo" if catalogo.grupos_de_categoria(valor) else "servicio"
        texto, opciones = self._render_menu_actual(sesion)
        return {"respuesta": texto, "estado": "arbol", "ficha_proyecto": None, "options": opciones}

    def _avanzar_arbol_grupo(self, sesion: SesionChat, valor: str) -> dict:
        grupos = catalogo.grupos_de_categoria(sesion.arbol_categoria) or {}
        if valor not in grupos:
            return self._opcion_no_reconocida(sesion, valor)

        self._apilar_estado(sesion)
        sesion.arbol_grupo = valor
        sesion.arbol_subgrupo = None
        tiene_subgrupos = catalogo.subgrupos_de_grupo(sesion.arbol_categoria, valor)
        sesion.arbol_paso = "subgrupo" if tiene_subgrupos else "servicio"
        texto, opciones = self._render_menu_actual(sesion)
        return {"respuesta": texto, "estado": "arbol", "ficha_proyecto": None, "options": opciones}

    def _avanzar_arbol_subgrupo(self, sesion: SesionChat, valor: str) -> dict:
        subgrupos = catalogo.subgrupos_de_grupo(sesion.arbol_categoria, sesion.arbol_grupo) or {}
        if valor not in subgrupos:
            return self._opcion_no_reconocida(sesion, valor)

        self._apilar_estado(sesion)
        sesion.arbol_subgrupo = valor
        sesion.arbol_paso = "servicio"
        texto, opciones = self._render_menu_actual(sesion)
        return {"respuesta": texto, "estado": "arbol", "ficha_proyecto": None, "options": opciones}

    def _avanzar_arbol_servicio(self, sesion: SesionChat, valor: str) -> dict:
        servicio = catalogo.obtener_servicio(sesion.arbol_categoria, valor)
        if servicio:
            return self._resolver_servicio(sesion, servicio)

        # Fase 2 — excepción de desambiguación: el usuario escribió texto
        # libre en vez de tocar un botón y coincide con más de un servicio
        # del menú visible (ej. "repello" en Pisos calza con dos ids).
        candidatos = catalogo.buscar_candidatos_por_texto(
            self._servicios_del_menu_actual(sesion) if sesion.arbol_paso != "desambiguacion"
            else [catalogo.obtener_servicio(sesion.arbol_categoria, sid) for sid in sesion.arbol_candidatos],
            valor,
        )
        if len(candidatos) == 1:
            return self._resolver_servicio(sesion, candidatos[0])
        if len(candidatos) > 1:
            self._apilar_estado(sesion)
            sesion.arbol_paso = "desambiguacion"
            sesion.arbol_candidatos = [c["id"] for c in candidatos]
            opciones = [{"label": c["nombre"], "value": c["id"]} for c in candidatos]
            opciones.append(_opcion_ir_a_rag())
            opciones.append(_opcion_volver())
            return {
                "respuesta": "Encontré varias opciones que podrían aplicar. ¿Cuál se ajusta mejor?",
                "estado": "arbol", "ficha_proyecto": None, "options": opciones,
            }

        return self._opcion_no_reconocida(sesion, valor)

    def _opcion_no_reconocida(self, sesion: SesionChat, valor: str) -> dict:
        """Texto escrito que no es ninguna opción del menú visible. Antes
        siempre respondía "No reconocí esa opción" y repetía el menú (el
        cliente que escribía "pintar una reja" quedaba en un ciclo). Ahora se
        intenta entender como descripción de obra (`_procesar_idea`): puede
        dar con un servicio del catálogo, o se ofrece agregarlo como trabajo
        especial. Un botón viejo o una palabra suelta sin sentido siguen
        recibiendo "No reconocí esa opción"."""
        if (not valor.startswith("__") and sesion.arbol_paso in PASOS_MENU_ARBOL
                and re.search(r"[a-záéíóúñ]{4,}", valor.lower())):
            return self._procesar_idea(sesion, valor, desde_menu=True)
        texto, opciones = self._render_menu_actual(sesion)
        return {"respuesta": "No reconocí esa opción. " + texto,
                "estado": "arbol", "ficha_proyecto": None, "options": opciones}

    # ------------------------------------------------------------------
    # Lo que no es una opción lo responde el asesor IA (con contexto)
    # ------------------------------------------------------------------
    # Regla de diseño (pruebas con el jurado, dic-2026): el motor de reglas
    # solo maneja la cotización lineal (tocar opciones) y la captura de datos.
    # Si en medio el cliente escribe algo que no es una opción ("no es eso",
    # "solo necesito los materiales de la cocina"), responde el modelo con el
    # contexto del paso y después se repite la pregunta pendiente.
    @staticmethod
    def _es_texto_libre(valor: str) -> bool:
        """Texto escrito por el cliente (no un botón, no un número suelto)."""
        return bool(valor) and not valor.startswith("__") and bool(re.search(r"[a-záéíóúñ]{3,}", valor.lower()))

    def _contexto_paso(self, sesion: SesionChat) -> str:
        """Para el asesor IA: qué se le preguntó al cliente y con qué opciones.
        Nunca incluye datos personales (solo servicios y el paso del árbol)."""
        texto, opciones = self._render_menu_actual(sesion)
        etiquetas = [o["label"] for o in (opciones or []) if o.get("value") != catalogo.SENTINEL_VOLVER]
        partes = [self.contexto_conversacion(sesion)]
        partes.append(f"Se le acaba de preguntar: «{texto}»")
        if etiquetas:
            partes.append("Opciones que tiene: " + "; ".join(etiquetas) + ".")
        partes.append("Si dice que ninguna opción le sirve o que no es eso, pregúntale qué trabajo necesita o "
                      "dile en cuál opción cabe; si pide algo puntual (por ejemplo, solo una parte de un "
                      "servicio), responde sobre eso puntual.")
        return " ".join(partes)

    def contexto_conversacion(self, sesion: SesionChat) -> str:
        """Lo que el asesor IA debe tener presente en TODA respuesta dentro de
        una cotización (pruebas dic-2026: a "¿qué materiales necesito?"
        respondía con contradicciones porque no sabía qué se estaba
        cotizando): lo que contó el cliente, los servicios elegidos con sus
        medidas y si él pone los materiales. Nunca datos personales."""
        partes = ["El cliente está pidiendo una cotización en el chat de p8."]
        contado = (sesion.necesidad or {}).get("texto")
        if contado:
            partes.append(f"Al empezar contó: «{contado[:160]}».")
        detalles = (sesion.idea_aplicada or {}).get("detalles")
        if detalles:
            partes.append(f"Detalles que dio: «{str(detalles)[:160]}».")
        servicios = []
        for servicio in self._servicios_de_la_solicitud(sesion):
            if not servicio.get("nombre"):
                continue
            texto = f"«{servicio['nombre']}»"
            cantidad = servicio.get("area_o_longitud")
            if cantidad:
                texto += f" ({self._texto_cantidad(float(cantidad), self._unidad_natural(servicio.get('unidad_cobro')))})"
            preferencia = servicio.get("preferencia_precio")
            if preferencia == PREFERENCIA_SOLO_MANO_OBRA:
                texto += ", solo mano de obra: los materiales los compra el cliente"
            elif preferencia == PREFERENCIA_CON_MATERIALES:
                texto += ", con materiales: p8 pone los materiales"
            servicios.append(texto)
        if servicios:
            partes.append("Servicios de su cotización: " + "; ".join(servicios) + ".")
        if sesion.finalizada:
            partes.append("Su solicitud ya quedó registrada; falta la visita técnica.")
        return " ".join(partes)

    def _al_asesor(self, sesion: SesionChat, valor: str) -> dict:
        """Estado "pregunta_rag": router.py le pasa `valor` al asesor (con
        `contexto_rag`) y pega `respuesta` (la misma pregunta del paso)."""
        texto, opciones = self._render_menu_actual(sesion)
        if rv.detectar_correccion(valor):
            # "Quiero cambiar las medidas" en plena cotización: los datos se
            # corrigen al final (resumen), no ahora. Respuesta fija, sin LLM.
            que = f"cambiar {_con_articulo(rv.detectar_correccion(valor))}"
            return {"respuesta": "Entendido. " + MENSAJE_CORREGIR_AL_FINAL.format(que=que)
                                 + " Si lo que quieres cambiar es el servicio que elegiste, toca «Volver».\n\n" + texto,
                    "estado": "arbol", "ficha_proyecto": None, "options": opciones}
        seguir = "" if texto.startswith("¿Seguimos") else PREFIJO_SEGUIR_COTIZACION
        return {"respuesta": seguir + texto, "estado": "pregunta_rag", "pregunta_rag": valor,
                "contexto_rag": self._contexto_paso(sesion), "ficha_proyecto": None, "options": opciones}

    # ------------------------------------------------------------------
    # Paquetes (baño o cocina integral): ¿todo el paquete o solo una parte?
    # ------------------------------------------------------------------
    @staticmethod
    def _es_paquete(servicio: dict) -> bool:
        return (servicio.get("unidad_cobro") or "") == "paquete"

    @staticmethod
    def _opciones_paquete() -> list:
        return [{"label": "Sí, el paquete completo", "value": SENTINEL_PAQUETE_COMPLETO},
                {"label": "Solo una parte del paquete", "value": SENTINEL_PAQUETE_PARTE}, _opcion_volver()]

    def _ofrecer_paquete(self, sesion: SesionChat, servicio: dict) -> dict:
        """Antes de cotizar un paquete se dice qué PUEDE incluir y se pregunta
        si lo quiere completo (un cliente quería solo los muebles de la cocina
        y terminó cotizando el paquete con mesón, techo y redes)."""
        sesion.en_arbol = True
        sesion.idea = {"etapa": "paquete", "clave": f"{sesion.arbol_categoria}:{servicio['id']}"}
        descripcion = (servicio.get("descripcion") or "").strip()
        incluye = re.sub(r"^Servicio integral que incluye\s+", "", descripcion, flags=re.IGNORECASE).rstrip(".")
        que_incluye = f" Puede incluir {incluye}." if incluye else ""
        objeto = "la cocina" if "cocina" in rv.normalizar(servicio["nombre"]) else "el baño"
        ejemplo = "solo los muebles o solo el mesón" if objeto == "la cocina" else "solo el enchape o solo los sanitarios"
        return {"respuesta": (f"*{servicio['nombre']}* es un paquete que junta varios trabajos.{que_incluye}\n\n"
                              f"¿Quieres cotizar el paquete completo, o solo una parte de {objeto} "
                              f"(por ejemplo, {ejemplo})?"),
                "estado": "arbol", "ficha_proyecto": None, "options": self._opciones_paquete()}

    def _avanzar_paquete(self, sesion: SesionChat, valor: str) -> Optional[dict]:
        idea = sesion.idea
        categoria, sid = idea["clave"].split(":", 1)
        servicio = catalogo.obtener_servicio(categoria, sid)
        if idea.get("etapa") == "paquete":
            if servicio and (valor == SENTINEL_PAQUETE_COMPLETO
                             or (not valor.startswith("__") and rv.si_corto(valor))):
                sesion.idea = None
                sesion.arbol_categoria = categoria
                return self._resolver_servicio(sesion, servicio, paquete_confirmado=True)
            if valor == SENTINEL_PAQUETE_PARTE:
                idea["etapa"] = "paquete_parte"
                return {"respuesta": ("Claro. ¿Qué parte necesitas? Escríbela con tus palabras, por ejemplo: "
                                      "«solo los muebles de la cocina» o «solo cambiar el mesón»."),
                        "estado": "arbol", "ficha_proyecto": None, "options": [_opcion_volver()]}
            if valor.startswith("__"):  # tocó otra opción del menú: se procesa normal
                sesion.idea = None
                return None
        # Escribió qué parte quiere ("solo los muebles"): se busca ESE servicio.
        if not self._es_texto_libre(valor):
            return {"respuesta": "Elige una opción, o escríbeme qué parte necesitas.",
                    "estado": "arbol", "ficha_proyecto": None,
                    "options": self._opciones_paquete() if idea.get("etapa") == "paquete" else [_opcion_volver()]}
        sesion.idea = None
        nombre = rv.normalizar((servicio or {}).get("nombre") or "")
        objeto = "cocina" if "cocina" in nombre else "bano" if "bano" in nombre else ""
        texto = valor if not objeto or objeto in rv.normalizar(valor) else f"{valor} ({'cocina' if objeto == 'cocina' else 'baño'})"
        resultado = self._procesar_idea(sesion, texto, asesor_si_vacia=True)
        # La parte pedida no puede volver a ser el mismo paquete.
        if (sesion.idea or {}).get("servicios") == [idea["clave"]]:
            sesion.idea = None
            return self._al_asesor(sesion, valor)
        return resultado

    # Prefijos de `unidad_cobro` (ver `arbol_servicios.json`) que representan
    # una tarifa POR ÁREA/LONGITUD — para estos vale la pena pedir la
    # cantidad y dar un total, a diferencia de "unidad"/"paquete"/
    # "sobrecosto" (esos precios ya son el total o no aplican por área).
    PREFIJOS_UNIDAD_AREA = ("m²", "ml")

    def _requiere_area(self, servicio: dict) -> bool:
        unidad = servicio.get("unidad_cobro") or ""
        return unidad.startswith(self.PREFIJOS_UNIDAD_AREA) or self._es_conteo(servicio)

    @staticmethod
    def _es_conteo(servicio: dict) -> bool:
        """N21: ventanas (por unidad) y mesones (por mesón): se pregunta
        cuántos, no los m². Los demás servicios por unidad no preguntan."""
        unidad = servicio.get("unidad_cobro") or ""
        sid = servicio.get("servicio_id") or servicio.get("id")
        return unidad in ("unidad", "mesón") and medidas.es_conteo(servicio.get("categoria"), sid)

    @staticmethod
    def _precio_oculto(categoria: Optional[str], sid: Optional[str]) -> bool:
        """N22: servicio cuyo precio no se muestra (estimado_referencial.json,
        «precio_pendiente_del_dueno»)."""
        from .. import estimado_referencial
        return estimado_referencial.precio_oculto(f"{categoria}:{sid}")

    def _tiene_precio_real(self, servicio: dict) -> bool:
        return bool(
            not servicio.get("incluido_sin_costo")
            and (servicio.get("precio_solo_mano_obra") or servicio.get("precio_con_materiales"))
        )

    def _unidad_natural(self, unidad_cobro: str) -> str:
        unidad = unidad_cobro or ""
        if unidad in ("unidad", "mesón"):
            return unidad
        return "m²" if unidad.startswith("m²") else "ml"

    @staticmethod
    def _texto_cantidad(cantidad: float, unidad_natural: str) -> str:
        """«2 ventanas», «1 mesón», «12 m²» (N21)."""
        if unidad_natural == "mesón":
            return f"{cantidad:g} {'mesón' if cantidad == 1 else 'mesones'}"
        if unidad_natural == "unidad":
            return f"{cantidad:g} {'unidad' if cantidad == 1 else 'unidades'}"
        return f"{cantidad:g} {unidad_natural}".replace(".", ",")  # N25: «2,5 m²»

    def _resolver_servicio(self, sesion: SesionChat, servicio: dict, paquete_confirmado: bool = False) -> dict:
        """Cierra Fase 1 (servicio identificado) y resuelve Fase 2 (roles —
        interno, no se muestra). Si el servicio se cobra por m²/ml y tiene
        precio real, pide el área/longitud antes de cerrar (para dar un
        total, no solo la tarifa unitaria); si no, pasa directo a Fase 3.
        Un paquete (baño/cocina integral) primero pregunta si lo quiere
        completo o solo una parte (ver `_ofrecer_paquete`)."""
        if self._es_paquete(servicio) and not paquete_confirmado:
            return self._ofrecer_paquete(sesion, servicio)
        # Se apila el menú de servicio/desambiguación desde el que se eligió
        # ANTES de borrar `arbol_candidatos` y fijar `arbol_resultado`: es a
        # donde vuelve el usuario desde el paso de área, de preferencia o de
        # Fase 3, según cuál sea el primero que se le muestre.
        self._apilar_estado(sesion)
        sesion.en_arbol = False
        sesion.arbol_candidatos = []
        sesion.arbol_resultado = {
            "servicio_id": servicio["id"],
            "documento_fuente": servicio["documento_fuente"],
            "nombre": servicio["nombre"],
            "categoria": sesion.arbol_categoria,
            "roles": servicio.get("roles", []),  # Fase 2: interno, uso de la empresa
            "unidad_cobro": servicio.get("unidad_cobro"),
            "precio_solo_mano_obra": servicio.get("precio_solo_mano_obra"),
            "precio_con_materiales": servicio.get("precio_con_materiales"),
            "incluido_sin_costo": bool(servicio.get("incluido_sin_costo")),
            "area_o_longitud": None,
            "precio_total_solo_mano_obra": None,
            "precio_total_con_materiales": None,
            "preferencia_precio": None,
        }
        if self._precio_oculto(sesion.arbol_categoria, servicio["id"]):
            # N22 (mesones): valores pendientes del dueño. Se pregunta la
            # cantidad igual, pero el cliente no ve precio: se confirma tras
            # la visita (sin precios en el resultado, ni en el resumen).
            sesion.arbol_resultado.update(precio_solo_mano_obra=None, precio_con_materiales=None,
                                          precio_pendiente=True)

        if self._requiere_area(servicio) and self._tiene_precio_real(servicio):
            sesion.en_arbol = True
            sesion.arbol_paso = "area"
            return {
                "respuesta": f"Perfecto: *{servicio['nombre']}*.\n\n" + self._texto_pregunta_area(sesion),
                "estado": "arbol", "ficha_proyecto": None, "options": self._opciones_area(sesion),
            }

        return self._resolver_precio_o_continuar(sesion)

    def _perfil_medidas(self, sesion: SesionChat) -> tuple[str, dict]:
        resultado = sesion.arbol_resultado
        unidad_natural = self._unidad_natural(resultado.get("unidad_cobro"))
        perfil = medidas.perfil_de_servicio(
            resultado.get("categoria"), resultado.get("servicio_id"), unidad_natural
        )
        return unidad_natural, perfil

    def _texto_pregunta_area(self, sesion: SesionChat) -> str:
        unidad_natural, perfil = self._perfil_medidas(sesion)
        if self._es_conteo(sesion.arbol_resultado) and sesion.arbol_resultado.get("precio_pendiente"):
            return (f"Para tu solicitud, {perfil['pregunta']} Escribe el número (por ejemplo, 2). "
                    "Si no lo sabes, elige la opción que más se parezca a tu caso.")
        if sesion.arbol_resultado.get("precio_pendiente") and perfil.get("pregunta") and unidad_natural == "m²":
            # N25 (mesones): se piden los m² para la solicitud, sin prometer un estimado (precio pendiente).
            como_escribir = perfil.get("como_escribir") or "el ancho por el largo (por ejemplo, 3 por 4)"
            return (f"Para tu solicitud, {perfil['pregunta']} Se calcula así: {perfil['como_medir']}. "
                    f"Puedes escribir {como_escribir}. Si no lo sabes, elige la opción que más se parezca a tu caso.")
        if self._es_conteo(sesion.arbol_resultado):  # N21: ventanas se cuentan
            return (f"Para darte un estimado del total (no solo el precio por {unidad_natural}), "
                    f"{perfil['pregunta']} Escribe el número (por ejemplo, 2). "
                    "Si no lo sabes, elige la opción que más se parezca a tu caso.")
        if perfil.get("pregunta") and unidad_natural == "m²":  # closets (m² del mueble) y mesones (N24)
            como_escribir = perfil.get("como_escribir") or "el ancho por el alto (por ejemplo, 2 por 2,4)"
            return (f"Para darte un estimado del total (no solo la tarifa por m²), {perfil['pregunta']} "
                    f"Se calcula así: {perfil['como_medir']}. Puedes escribir {como_escribir}. "
                    "Si no lo sabes, elige la opción que más se parezca a tu caso.")
        como_escribir = (" Puedes escribir el ancho por el largo (por ejemplo, 3 por 4)."
                         if unidad_natural == "m²" else "")
        return (
            f"Para darte un estimado del total (no solo la tarifa por {unidad_natural}), "
            f"¿cuántos {NOMBRE_UNIDAD[unidad_natural]} mide más o menos el trabajo? "
            f"Se calcula así: {perfil['como_medir']}.{como_escribir} "
            "Si no lo sabes, elige la opción que más se parezca a tu caso."
        )

    def _opciones_area(self, sesion: SesionChat) -> list:
        unidad_natural, perfil = self._perfil_medidas(sesion)
        if self._es_conteo(sesion.arbol_resultado):
            return [{"label": descripcion, "value": f"{PREFIJO_AREA_EJEMPLO}{cantidad:g}"}
                    for cantidad, descripcion in perfil["ejemplos"]] + [
                {"label": ETIQUETA_AREA_NO_SE, "value": SENTINEL_AREA_NO_SE}, _opcion_volver()]
        return [
            {"label": f"≈ {cantidad:g} {unidad_natural} · {descripcion}".replace(".", ","),  # N24: 1,2 m²
             "value": f"{PREFIJO_AREA_EJEMPLO}{cantidad:g}"}
            for cantidad, descripcion in perfil["ejemplos"]
        ] + [{"label": ETIQUETA_AREA_NO_SE, "value": SENTINEL_AREA_NO_SE}, _opcion_volver()]

    _OTRO_EJE = {"ancho": "largo", "largo": "ancho", "alto": "ancho", "altura": "ancho", "fondo": "frente",
                 "frente": "fondo", "profundidad": "ancho", "longitud": "ancho"}

    def _pedir_otra_medida(self, sesion: SesionChat, medidas: dict) -> dict:
        """Llegó UN solo lado ("6 metros de ancho") o "6 metros" a secas: no
        es un área. Se pregunta la otra medida (o si eran m² en total)."""
        valor = f"{medidas['valor']:g}"
        if medidas["tipo"] == "lado":
            otro = self._OTRO_EJE.get(medidas.get("eje"), "largo")
            texto = (f"Anoté {valor} m de {medidas['eje']}. ¿Y cuánto mide de {otro}? Escribe solo el "
                     f"número (por ejemplo, 4). Si no lo sabes, toca «{ETIQUETA_AREA_NO_SE}» y la tomamos "
                     "en la visita técnica.")
            opciones = [{"label": ETIQUETA_AREA_NO_SE, "value": SENTINEL_AREA_NO_SE}, _opcion_volver()]
        else:
            texto = (f"¿Esos {valor} metros son el área total ({valor} m²) o la medida de un lado? Si es un "
                     "lado, escríbeme la otra medida (por ejemplo, 4) y calculo el área.")
            opciones = [{"label": f"Son {valor} m² en total", "value": f"{PREFIJO_AREA_EJEMPLO}{valor}"},
                        {"label": ETIQUETA_AREA_NO_SE, "value": SENTINEL_AREA_NO_SE}, _opcion_volver()]
        return {"respuesta": texto, "estado": "arbol", "ficha_proyecto": None, "options": opciones}

    @staticmethod
    def _combinar_lados(a: float, b: float) -> tuple[float, str]:
        valor = round(a * b, 2)
        return valor, f"{a:g} × {b:g} = {valor:g} m²".replace(".", ",")

    def _area_pendiente(self, sesion: SesionChat, mensaje: str = "") -> dict:
        """El cliente no sabe las medidas: quedan para la visita técnica y se
        sigue con la tarifa unitaria (sin total, ver NOTA_SIN_MEDIDAS). Si en
        el mismo mensaje preguntó cuánto le costaría, se le dice por qué aún
        no hay un total."""
        resultado = sesion.arbol_resultado
        resultado.pop("medida_parcial", None)
        self._apilar_estado(sesion)
        resultado["area_pendiente"] = True
        respuesta = self._resolver_precio_o_continuar(sesion)
        sobre_precio = ""
        if self._es_conteo(resultado):  # N21: ventanas y mesones
            if rv.es_pregunta_costo(mensaje) and not resultado.get("precio_pendiente"):
                sobre_precio = ("Sobre el precio: sin la cantidad no puedo calcular un total estimado; te "
                                "muestro el precio por unidad y el total sale de lo que confirmemos en la visita. ")
            respuesta["respuesta"] = ("Sin problema: la cantidad queda pendiente y la confirmamos en la visita "
                                      "técnica gratuita. " + sobre_precio + respuesta["respuesta"])
            return respuesta
        if rv.es_pregunta_costo(mensaje):
            sobre_precio = ("Sobre el precio: sin las medidas no puedo calcular un total estimado; te muestro "
                            "la tarifa de referencia y el total sale de las medidas que tomemos en la visita. ")
        respuesta["respuesta"] = ("Sin problema: las medidas quedan pendientes y las tomamos en la visita "
                                  "técnica gratuita. " + sobre_precio + respuesta["respuesta"])
        return respuesta

    def _avanzar_arbol_area(self, sesion: SesionChat, valor: str) -> dict:
        """Medidas del trabajo. Entiende "30", "30 m2", "6 por 12", "6 metros
        de ancho por 12 de largo" (= 72 m², ver `rv.interpretar_medidas`), un
        solo lado (pregunta el otro) y "no sé" (queda pendiente). En servicios
        por metro lineal (ml) cuenta el largo, no se multiplica."""
        valor = (valor or "").strip()
        resultado = sesion.arbol_resultado
        unidad = self._unidad_natural(resultado.get("unidad_cobro"))
        parcial = resultado.get("medida_parcial")
        if valor == SENTINEL_AREA_NO_SE:
            return self._area_pendiente(sesion)
        if self._es_conteo(resultado):  # N21: ventanas y mesones se cuentan
            return self._avanzar_conteo(sesion, valor)
        cantidad, texto_area = None, None
        if valor.startswith(PREFIJO_AREA_EJEMPLO):
            cantidad = rv.extraer_cantidad(valor[len(PREFIJO_AREA_EJEMPLO):])
        else:
            medidas = rv.interpretar_medidas(valor)
            if medidas and unidad == "ml":
                if medidas["tipo"] == "area" and medidas.get("lados"):
                    return {"respuesta": "Este trabajo se cobra por metro lineal, o sea, por el largo total "
                                         "del recorrido. ¿Cuántos metros de largo son? Por ejemplo, 15.",
                            "estado": "arbol", "ficha_proyecto": None, "options": self._opciones_area(sesion)}
                cantidad = medidas["valor"]
            elif medidas and medidas["tipo"] == "area":
                cantidad = medidas["valor"]
                texto_area = medidas["texto"] if medidas.get("lados") else None
            elif medidas:  # un solo lado, "6 metros" a secas o metros lineales
                if parcial and (medidas["tipo"] != "lado" or medidas.get("eje") != parcial.get("eje")):
                    cantidad, texto_area = self._combinar_lados(parcial["valor"], medidas["valor"])
                else:
                    resultado["medida_parcial"] = {"valor": medidas["valor"], "eje": medidas.get("eje")}
                    return self._pedir_otra_medida(sesion, medidas)
            elif parcial:
                numero = rv.extraer_cantidad(valor)
                if numero:
                    cantidad, texto_area = self._combinar_lados(parcial["valor"], numero)
            else:
                cantidad = rv.extraer_cantidad(valor)
        if cantidad is None or cantidad <= 0:
            # Sin número: si escribió una frase ("es para el baño del segundo
            # piso, el pequeño"), le responde el asesor y se repite la pregunta.
            if len(valor.split()) >= 7 and self._es_texto_libre(valor):
                return self._al_asesor(sesion, valor)
            # Sin número (texto suelto): nunca se deja al cliente atascado —
            # se le ofrecen las medidas de ejemplo y "No sé las medidas".
            return {
                "respuesta": MENSAJE_AREA_SIN_MEDIDA,
                "estado": "arbol", "ficha_proyecto": None, "options": self._opciones_area(sesion),
            }

        resultado.pop("medida_parcial", None)
        self._apilar_estado(sesion)
        resultado["area_o_longitud"] = cantidad
        resultado["area_texto"] = texto_area
        if texto_area:  # se calculó de "ancho por largo": se le confirma
            respuesta = self._continuar_con_area(sesion, cantidad)
            respuesta["respuesta"] = f"Calculé el área: {texto_area}. " + respuesta["respuesta"]
            return respuesta
        return self._continuar_con_area(sesion, cantidad)

    _NUMEROS_ESCRITOS = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6,
                         "siete": 7, "ocho": 8, "nueve": 9, "diez": 10}

    def _avanzar_conteo(self, sesion: SesionChat, valor: str) -> dict:
        """N21: cuántas ventanas o cuántos mesones («2», «dos», «3 ventanas»)."""
        resultado = sesion.arbol_resultado
        if not valor.startswith("__") and rv.es_no_se(valor):
            return self._area_pendiente(sesion, valor)
        cantidad = None
        if valor.startswith(PREFIJO_AREA_EJEMPLO):
            cantidad = rv.extraer_cantidad(valor[len(PREFIJO_AREA_EJEMPLO):])
        elif not valor.startswith("__"):
            normalizado = rv.normalizar(valor)
            numero = re.search(r"\d+", normalizado)
            if numero:
                cantidad = float(numero.group())
            else:
                for palabra in normalizado.split():
                    if palabra in self._NUMEROS_ESCRITOS:
                        cantidad = float(self._NUMEROS_ESCRITOS[palabra])
                        break
        if not cantidad or cantidad <= 0:
            if len(valor.split()) >= 7 and self._es_texto_libre(valor):
                return self._al_asesor(sesion, valor)
            return {"respuesta": ("Escríbeme solo el número (por ejemplo, 2). Si todavía no lo sabes, toca "
                                  f"«{ETIQUETA_AREA_NO_SE}» y lo confirmamos en la visita técnica gratuita."),
                    "estado": "arbol", "ficha_proyecto": None, "options": self._opciones_area(sesion)}
        resultado.pop("medida_parcial", None)
        self._apilar_estado(sesion)
        resultado["area_o_longitud"] = float(round(cantidad))
        resultado["area_texto"] = None
        return self._continuar_con_area(sesion, float(round(cantidad)))

    def _continuar_con_area(self, sesion: SesionChat, cantidad: float) -> dict:
        resultado = sesion.arbol_resultado
        resultado["precio_total_solo_mano_obra"] = self._multiplicar_rango(
            resultado.get("precio_solo_mano_obra"), cantidad
        )
        resultado["precio_total_con_materiales"] = self._multiplicar_rango(
            resultado.get("precio_con_materiales"), cantidad
        )
        return self._resolver_precio_o_continuar(sesion)

    def _multiplicar_rango(self, rango: Optional[dict], cantidad: float) -> Optional[dict]:
        if not rango:
            return None
        return {"min": round(rango["min"] * cantidad), "max": round(rango["max"] * cantidad)}

    def _tiene_ambos_niveles(self, resultado: dict) -> bool:
        return bool(resultado.get("precio_solo_mano_obra") and resultado.get("precio_con_materiales"))

    def _texto_pregunta_preferencia_precio(self) -> str:
        return (
            "¿Prefieres que te cotice solo mano de obra (tú pones los materiales) "
            "o mano de obra más materiales?"
        )

    def _opciones_preferencia_precio(self) -> list:
        return [
            {"label": "Solo mano de obra", "value": PREFERENCIA_SOLO_MANO_OBRA},
            {"label": "Mano de obra + materiales", "value": PREFERENCIA_CON_MATERIALES},
            _opcion_volver(),
        ]

    def _resolver_precio_o_continuar(self, sesion: SesionChat) -> dict:
        """Cierra Fase 1/2 y decide si hace falta preguntar preferencia de
        modelo de precio antes de preguntar "¿más información o
        seguimos?": solo cuando el servicio resuelto tiene AMBOS niveles
        disponibles (addendum). Si solo tiene uno, sigue directo a esa
        pregunta con el único total posible."""
        if self._tiene_ambos_niveles(sesion.arbol_resultado):
            sesion.en_arbol = True
            sesion.arbol_paso = "preferencia_precio"
            nombre = sesion.arbol_resultado["nombre"]
            # Mismo patrón que la pregunta de área (`_resolver_servicio`):
            # confirma el servicio resuelto antes de la siguiente pregunta,
            # en vez de dejar la pregunta de preferencia "seca".
            ya_confirmado = (sesion.arbol_resultado.get("area_o_longitud")
                             or sesion.arbol_resultado.get("area_pendiente"))
            prefijo = "" if ya_confirmado else f"Perfecto: *{nombre}*.\n\n"
            return {
                "respuesta": prefijo + self._texto_pregunta_preferencia_precio(),
                "estado": "arbol", "ficha_proyecto": None,
                "options": self._opciones_preferencia_precio(),
            }
        return self._cerrar_servicio_y_preguntar_mas_info(sesion)

    def _avanzar_arbol_preferencia_precio(self, sesion: SesionChat, valor: str) -> dict:
        # Escrito en vez de tocado: "solo la mano de obra", "con materiales".
        normalizado = rv.normalizar(valor) if not valor.startswith("__") else ""
        if normalizado and len(normalizado.split()) <= 8:
            if re.search(r"\bmateriales?\b", normalizado) and not re.search(r"\b(sin|no)\b.{0,12}materiales?", normalizado):
                valor = PREFERENCIA_CON_MATERIALES
            elif re.search(r"\b(solo|sin)\b.*\bmano de obra\b|\bmano de obra\b", normalizado):
                valor = PREFERENCIA_SOLO_MANO_OBRA
        if valor not in (PREFERENCIA_SOLO_MANO_OBRA, PREFERENCIA_CON_MATERIALES):
            if self._es_texto_libre(valor):
                return self._al_asesor(sesion, valor)
            return {
                "respuesta": "No reconocí esa opción. " + self._texto_pregunta_preferencia_precio(),
                "estado": "arbol", "ficha_proyecto": None,
                "options": self._opciones_preferencia_precio(),
            }
        self._apilar_estado(sesion)
        sesion.arbol_resultado["preferencia_precio"] = valor
        return self._cerrar_servicio_y_preguntar_mas_info(sesion)

    # ------------------------------------------------------------------
    # Selección de múltiples servicios (addendum): tras resolver CADA
    # servicio (con su área/preferencia si aplica), dos preguntas
    # secuenciales antes de Fase 3 — ver el diseño en el docstring del
    # módulo/PR. "← Volver" en ambas usa el mismo mecanismo de snapshot que
    # el resto del árbol (`servicios_acumulados` ahora forma parte del
    # snapshot — ver `_apilar_estado`/`_restaurar_estado`), así que la
    # semántica sale correcta sin casos especiales:
    #   - Volver desde "agregar_servicio" -> vuelve a "mas_info" del
    #     servicio recién resuelto, que SIGUE en la lista acumulada (solo
    #     se deshace la decisión "Seguimos", no la resolución del servicio).
    #   - Un Volver ADICIONAL desde "mas_info" sí descarta ese servicio —
    #     misma semántica que ya existía para volver desde área/preferencia.
    # ------------------------------------------------------------------
    def _clave_servicio(self, resultado: Optional[dict]) -> str:
        resultado = resultado or {}
        return f"{resultado.get('categoria')}:{resultado.get('servicio_id')}"

    def _mas_info_ya_dada(self, sesion: SesionChat) -> bool:
        return self._clave_servicio(sesion.arbol_resultado) in sesion.servicios_con_mas_info

    def _texto_pregunta_mas_info(self, sesion: SesionChat) -> str:
        if self._mas_info_ya_dada(sesion):
            return "¿Seguimos con tu solicitud?"
        return "¿Quieres más información sobre este servicio, o seguimos?"

    def _ofrecer_materiales(self, sesion: SesionChat) -> bool:
        """Eligió solo mano de obra: los materiales los pone el cliente, así
        que se le ofrece (una vez por servicio) saber cuáles podría necesitar."""
        resultado = sesion.arbol_resultado or {}
        return (resultado.get("preferencia_precio") == PREFERENCIA_SOLO_MANO_OBRA
                and self._clave_servicio(resultado) + ":materiales" not in sesion.servicios_con_mas_info)

    def _opciones_mas_info(self, sesion: SesionChat) -> list:
        # "Más información" se ofrece UNA vez por servicio: pedirla de nuevo
        # devolvería la misma respuesta y dejaba al cliente en un ciclo.
        opciones = [] if self._mas_info_ya_dada(sesion) else [
            {"label": "Más información del servicio", "value": SENTINEL_MAS_INFO},
        ]
        if self._ofrecer_materiales(sesion):
            opciones.append({"label": ETIQUETA_MATERIALES, "value": SENTINEL_MATERIALES})
        return opciones + [
            {"label": "Seguir con la cotización", "value": SENTINEL_SEGUIMOS},
            _opcion_volver(),
        ]

    def _cerrar_servicio_y_preguntar_mas_info(self, sesion: SesionChat) -> dict:
        """Cierra Fase 1/2 de ESTE servicio: lo acumula en la lista de la
        solicitud y pregunta si el cliente quiere más información o seguir
        (agregar otro servicio / ir a la cotización) — Fase 3 (contacto) ya
        no arranca aquí directamente, solo cuando el cliente elige "Ir a la
        cotización" en el paso siguiente (ver `_avanzar_arbol_agregar_servicio`)."""
        sesion.en_arbol = True
        sesion.arbol_paso = "mas_info"
        sesion.servicios_acumulados.append(copy.deepcopy(sesion.arbol_resultado))
        nota_materiales = ""
        if self._ofrecer_materiales(sesion):
            nota_materiales = ("Como elegiste solo mano de obra, los materiales los consigues tú. Si "
                               f"quieres, toca «{ETIQUETA_MATERIALES}» y te digo cuáles podrías necesitar.\n\n")
        respuesta = (
            f"{self._formatear_precio_resultado(sesion.arbol_resultado)}\n\n"
            f"{nota_materiales}{self._texto_pregunta_mas_info(sesion)}"
        )
        return {"respuesta": respuesta, "estado": "arbol", "ficha_proyecto": None,
                "options": self._opciones_mas_info(sesion)}

    def _avanzar_arbol_mas_info(self, sesion: SesionChat, valor: str) -> dict:
        pendientes = (sesion.idea_aplicada or {}).get("pendientes") or []
        if valor == SENTINEL_SEGUIMOS and pendientes:
            # Siguiente servicio que el cliente mencionó en su idea.
            siguiente = pendientes.pop(0)
            return self._resolver_servicio_de_idea(
                sesion, siguiente, "Ahora sigamos con el otro servicio que mencionaste. "
            )
        if valor == SENTINEL_SEGUIMOS and sesion.trabajos:
            # Otro trabajo que el cliente contó con sus palabras (idea_primero.py).
            from ..idea_primero import siguiente_trabajo
            return siguiente_trabajo(sesion)
        if valor == SENTINEL_SEGUIMOS:
            self._apilar_estado(sesion)
            sesion.arbol_paso = "agregar_servicio"
            return {
                "respuesta": self._texto_pregunta_agregar_servicio(sesion),
                "estado": "arbol", "ficha_proyecto": None,
                "options": self._opciones_agregar_servicio(),
            }
        if valor == SENTINEL_MATERIALES:
            # Igual que "Más información" (lo resuelve router.py con el
            # asesor), pero preguntando por los materiales típicos.
            servicio = sesion.arbol_resultado or {}
            clave = self._clave_servicio(servicio) + ":materiales"
            if clave not in sesion.servicios_con_mas_info:
                sesion.servicios_con_mas_info.append(clave)
            return {
                "respuesta": None, "estado": "mas_info_rag", "ficha_proyecto": None, "options": None,
                "mas_info_categoria": servicio.get("categoria"), "mas_info_nombre": servicio.get("nombre"),
                "mas_info_pregunta": self.pregunta_materiales(sesion, [servicio]),
                "contexto_rag": self.contexto_conversacion(sesion),
            }
        if valor == SENTINEL_MAS_INFO and self._mas_info_ya_dada(sesion):
            # Botón viejo del historial (o el valor reenviado a mano): la
            # información de este servicio ya se dio, no se repite.
            return {
                "respuesta": "Ya te compartí la información de este servicio. "
                             + self._texto_pregunta_mas_info(sesion),
                "estado": "arbol", "ficha_proyecto": None,
                "options": self._opciones_mas_info(sesion),
            }
        if valor == SENTINEL_MAS_INFO:
            sesion.servicios_con_mas_info.append(self._clave_servicio(sesion.arbol_resultado))
            # Señal especial: este turno lo resuelve `router.py` (necesita
            # invocar al asesor RAG, algo que este módulo no hace — ver
            # docstring de arriba). `router.py` llama a `adapter.get_response`
            # con estos datos y luego a `continuar_tras_mas_info` para volver
            # a mostrar esta misma pregunta pegado a la respuesta del RAG,
            # todo en UN solo turno — así "no rompe el ritmo" de la charla.
            servicio = sesion.arbol_resultado or {}
            return {
                "respuesta": None, "estado": "mas_info_rag",
                "ficha_proyecto": None, "options": None,
                "mas_info_categoria": servicio.get("categoria"),
                "mas_info_nombre": servicio.get("nombre"),
                "contexto_rag": self.contexto_conversacion(sesion),
            }
        if self._es_texto_libre(valor) and self._SEGUIR_ESCRITO_REGEX.match(rv.normalizar(valor)):
            return self._avanzar_arbol_mas_info(sesion, SENTINEL_SEGUIMOS)  # "sí, sigamos"
        if self._es_texto_libre(valor):
            # "Solo necesito los materiales de la cocina en sí": el asesor
            # responde con el servicio en contexto (antes: "No reconocí").
            return self._al_asesor(sesion, valor)
        texto, opciones = self._render_menu_actual(sesion)
        return {"respuesta": "No reconocí esa opción. " + texto,
                "estado": "arbol", "ficha_proyecto": None, "options": opciones}

    # "Sí", "sigamos", "continuemos"... escrito en vez de tocar el botón.
    _SEGUIR_ESCRITO_REGEX = re.compile(
        r"^\s*(si|dale|ok|listo|de una|sigamos|seguimos|sigue|siga|continuemos|continuar|continua|"
        r"seguir|adelante)\b[\s\w,.!]{0,25}$"
    )

    def continuar_tras_mas_info(self, sesion: SesionChat) -> dict:
        """Vuelve a preguntar si seguimos tras la respuesta del RAG — llamado
        por `router.py`, no cambia ningún estado (ya se apiló/acumuló todo en
        `_cerrar_servicio_y_preguntar_mas_info`). Ya sin "Más información":
        ese servicio quedó marcado en `_avanzar_arbol_mas_info`."""
        return {
            "respuesta": self._texto_pregunta_mas_info(sesion),
            "estado": "arbol", "ficha_proyecto": None,
            "options": self._opciones_mas_info(sesion),
        }

    def _texto_pregunta_agregar_servicio(self, sesion: SesionChat) -> str:
        # N40: los de la solicitud y los de la ficha del conductor que aún no
        # pasaron a ella (antes contaba solo la lista antigua: «1 servicio»
        # con 3 en la ficha), sin repetir y nombrados.
        nombres = servicios_de_la_solicitud(sesion)
        n = len(nombres)
        plural = "servicio" if n == 1 else "servicios"
        lista = f": {_enumerar([nombre[:1].lower() + nombre[1:] for nombre in nombres])}" if nombres else ""
        return (
            f"Por ahora tienes {n} {plural} en tu solicitud{lista}. ¿Quieres agregar otro "
            "servicio, o vamos a la cotización?"
        )

    def _opciones_agregar_servicio(self) -> list:
        return [
            {"label": "Agregar otro servicio", "value": SENTINEL_AGREGAR_SERVICIO},
            {"label": "Ir a la cotización", "value": SENTINEL_IR_COTIZACION},
            _opcion_volver(),
        ]

    def _avanzar_arbol_agregar_servicio(self, sesion: SesionChat, valor: str) -> dict:
        if valor == SENTINEL_AGREGAR_SERVICIO:
            self._apilar_estado(sesion)
            sesion.arbol_paso = "categoria"
            sesion.arbol_categoria = None
            sesion.arbol_grupo = None
            sesion.arbol_subgrupo = None
            sesion.arbol_resultado = None
            texto, opciones = self._render_menu_actual(sesion)
            return {"respuesta": "¡Perfecto! " + texto, "estado": "arbol",
                    "ficha_proyecto": None, "options": opciones}
        if valor == SENTINEL_IR_COTIZACION:
            self._apilar_estado(sesion)
            sesion.arbol_paso = "autorizacion_datos"
            respuesta = (
                f"{self._formatear_resumen_servicios(sesion)}\n\n"
                + self._texto_autorizacion_datos()
            )
            return {"respuesta": respuesta, "estado": "arbol", "ficha_proyecto": None,
                    "options": self._opciones_autorizacion_datos()}
        if self._es_texto_libre(valor):
            normalizado = rv.normalizar(valor)
            if re.search(r"\b(agregar|anadir|otro servicio|algo mas)\b", normalizado) and len(normalizado.split()) <= 5:
                return self._avanzar_arbol_agregar_servicio(sesion, SENTINEL_AGREGAR_SERVICIO)
            if re.search(r"\b(cotizacion|cotizar|eso es todo|nada mas|solo eso|ya esta)\b", normalizado) \
                    and len(normalizado.split()) <= 6:
                return self._avanzar_arbol_agregar_servicio(sesion, SENTINEL_IR_COTIZACION)
            if self.describe_obra(valor):
                # "También quiero pintar la sala": se agrega como otro servicio.
                self._avanzar_arbol_agregar_servicio(sesion, SENTINEL_AGREGAR_SERVICIO)
                return self._procesar_idea(sesion, valor, asesor_si_vacia=True)
            return self._al_asesor(sesion, valor)
        texto, opciones = self._render_menu_actual(sesion)
        return {"respuesta": "No reconocí esa opción. " + texto,
                "estado": "arbol", "ficha_proyecto": None, "options": opciones}

    # ------------------------------------------------------------------
    # Autorización de tratamiento de datos (Ley 1581 de 2012)
    # ------------------------------------------------------------------
    def _texto_autorizacion_datos(self) -> str:
        # N14: texto corto (borrador, a validar por el asesor). El detalle
        # (OpenStreetMap y el envío de coordenadas, servicios externos fuera de
        # Colombia, clasificación para priorizar la atención y el procesamiento
        # de mensajes sin datos de contacto) está en la Política de privacidad
        # (templates/portal/privacy_policy.html, secciones 4 a 6).
        return TEXTO_AUTORIZACION.format(url=self.url_politica)

    def texto_autorizacion_persona(self) -> str:
        """El mismo texto corto, para el camino de «hablar con una persona»."""
        return TEXTO_AUTORIZACION_PERSONA.format(url=self.url_politica)

    def _opciones_autorizacion_datos(self) -> list:
        return [
            {"label": "Acepto", "value": SENTINEL_ACEPTO_DATOS},
            {"label": "No acepto", "value": SENTINEL_NO_ACEPTO_DATOS},
            _opcion_volver(),
        ]

    def _avanzar_arbol_autorizacion(self, sesion: SesionChat, valor: str) -> dict:
        """"Acepto": registra la fecha de la autorización y arranca Fase 3
        (apilando este paso, para que "← Volver" desde la primera pregunta
        de contacto regrese aquí). "No acepto": no se pide ni guarda ningún
        dato personal; sale del árbol al asesor sin perder este punto, igual
        que "Tengo una duda" — "quiero cotizar" vuelve a mostrar este paso."""
        frase = re.sub(r"[^\w\s]", "", rv.normalizar(valor)).strip()
        if valor == SENTINEL_ACEPTO_DATOS or frase in FRASES_ACEPTO_DATOS or acepta_escrito(valor):
            self._apilar_estado(sesion)
            sesion.datos = {"autorizacion_datos_fecha": datetime.now(timezone.utc).isoformat()}
            if self._modo_conductor():
                # Lo que dijo antes de autorizar (solo en memoria) pasa a sus
                # campos: esos pasos se saltan (conductor_datos).
                from .. import conductor_datos
                conductor_datos.al_aceptar(sesion)
            resultado = self._cerrar_fase1_e_iniciar_contacto(sesion)
            resultado["respuesta"] = "¡Gracias! " + resultado["respuesta"]
            return resultado
        if valor == SENTINEL_NO_ACEPTO_DATOS or frase in FRASES_NO_ACEPTO_DATOS:
            sesion.en_arbol = False
            if self._modo_conductor():
                from .. import conductor_datos
                conductor_datos.descartar()  # lo retenido antes de autorizar se borra
            contacto = (
                f"por [WhatsApp]({self.url_whatsapp})" if self.url_whatsapp else "por WhatsApp"
            )
            return {
                "respuesta": (
                    "Entiendo, y respetamos tu decisión. Sin tu autorización no podemos "
                    "registrar la solicitud. No registraremos tu solicitud ni te "
                    "pediremos datos personales. "
                    f"Si prefieres, puedes escribirnos directamente {contacto}, o "
                    "seguir preguntándome lo que necesites sobre nuestros servicios. "
                    "Si cambias de opinión, dime 'quiero cotizar' y retomamos aquí."
                ),
                "estado": "ai_handoff", "ficha_proyecto": None,
                "options": [{"label": "Contar mi idea", "value": "Quiero cotizar"}],
            }
        if self._es_texto_libre(valor) and len(valor.split()) >= 3:
            # "¿Para qué quieren mi correo?": responde el asesor y se repite
            # la pregunta en corto (el texto legal completo ya está arriba).
            resultado = self._al_asesor(sesion, valor)
            resultado["respuesta"] = (PREFIJO_SEGUIR_COTIZACION + "¿Autorizas el tratamiento de tus datos "
                                      "personales para registrar tu solicitud? Toca «Acepto» o «No acepto».")
            return resultado
        return {"respuesta": "Para continuar, elige una de las opciones. "
                             + self._texto_autorizacion_datos(),
                "estado": "arbol", "ficha_proyecto": None,
                "options": self._opciones_autorizacion_datos()}

    def _campos_contacto_efectivos(self, sesion: SesionChat) -> list:
        """Filtra `CAMPOS_CONTACTO` según lo que ya se sabe de la sesión.
        Hoy la única condicional es "area_m2": si la solicitud tiene
        EXACTAMENTE un servicio, se cobra por m²/ml y ya se le preguntó la
        cantidad al cliente (`area_o_longitud`), no tiene sentido volver a
        preguntar el área del proyecto en Fase 3 — ese mismo valor ya se
        copió a `sesion.datos['area_m2']` al cerrar Fase 1/2 (ver
        `_cerrar_fase1_e_iniciar_contacto`). Con 2+ servicios acumulados no
        se intenta adivinar cuál área "representa" el proyecto completo —
        la pregunta se mantiene, igual que si el servicio es por unidad/
        paquete (no se preguntó área para la cotización)."""
        campos = CAMPOS_CONTACTO
        if self._modo_conductor():
            # Modo conductor: nombre, celular, correo y luego el mapa
            # (conductor_config.ORDEN_DATOS). Área, plazo y detalles son datos
            # del proyecto: los recoge la conversación y van al resumen.
            from .. import conductor_config
            por_campo = dict(CAMPOS_CONTACTO)
            campos = [(c, por_campo[c]) for c in conductor_config.ORDEN_DATOS if c in por_campo]
        servicios = sesion.servicios_acumulados
        if len(servicios) == 1 and (servicios[0].get("area_o_longitud") is not None
                                    or servicios[0].get("area_pendiente")):
            # Ya se preguntó en el árbol (o el cliente dijo que no la sabe).
            campos = [c for c in campos if c[0] != CAMPO_AREA_CONDICIONAL]
        if self.agenda is None:
            campos = [c for c in campos if c[0] != CAMPO_HORARIO_VISITA]
        # Con punto en el mapa, la dirección es la geocodificada (o queda
        # vacía si el servicio no respondió): no se pregunta. El paso
        # "direccion" va después de "ubicacion", así que el índice de los
        # pasos ya respondidos no se mueve al cambiar este filtro.
        if sesion.datos.get("fuente_ubicacion") == "mapa":
            campos = [c for c in campos if c[0] != "direccion"]
        # Perfil del cliente ya detectado (sin ambigüedad) antes de la toma
        # de datos: no se pregunta. La detección no corre durante la toma de
        # datos, así que este filtro no cambia a mitad de ella.
        perfil = sesion.perfil_cliente or {}
        if perfil.get("origen") == pf.ORIGEN_DETECTADO and perfil.get("valor") not in (None, pf.POR_DEFINIR):
            campos = [c for c in campos if c[0] != CAMPO_PERFIL_CLIENTE]
        # Ya respondido en la idea confirmada: no se vuelve a preguntar (sigue
        # en el resumen y se puede corregir). Fijo desde antes de Fase 3.
        ya_respondidos = self._datos_de_idea(sesion)
        if ya_respondidos:
            campos = [c for c in campos if c[0] not in ya_respondidos]
        return campos

    @staticmethod
    def _modo_conductor() -> bool:
        from .. import conductor
        return conductor.activo_configurado()  # N44 (3): estable en el turno de respaldo

    def _campo_ya_dado(self, sesion: SesionChat, campo: str) -> bool:
        """Modo conductor: el paso ya tiene su dato (dicho antes, fuera de
        orden o retenido hasta la autorización): no se pregunta."""
        datos = sesion.datos
        if campo in ("email", "celular") and datos.get(f"{campo}_no_tiene"):
            return True  # «no tengo correo» (o celular): no se vuelve a pedir
        if campo == CAMPO_MUNICIPIO and not datos.get(campo) and datos.get("fuente_ubicacion") == "escrito":
            # Camino «No puedo usar el mapa»: si ya dijo la ciudad, no se repregunta.
            return self._municipio_dicho(sesion)
        if campo == CAMPO_UBICACION:
            return bool(datos.get("fuente_ubicacion"))
        if campo in ("ubicacion_zona", "referencia"):
            return campo in datos  # un «no» a la referencia también cuenta
        if campo == CAMPO_HORARIO_VISITA:
            return False
        return bool(datos.get(campo))

    def _municipio_dicho(self, sesion: SesionChat) -> bool:
        """La ciudad que el cliente dijo en la conversación (ficha del
        conductor), si es UN municipio de DIVIPOLA: se guarda y el paso se salta."""
        from .. import conductor_estado
        general = conductor_estado.de_capa(sesion.capa).get("general") or {}
        dicho = (general.get("ubicacion") or {}).get("valor")
        if not dicho or not isinstance(dicho, str):
            return False
        datos_municipio, _, _ = self._procesar_municipio(sesion, dicho, 0)
        if datos_municipio is None:
            sesion.municipio_candidatos = []
            return False
        self._guardar_campo(sesion, CAMPO_MUNICIPIO, datos_municipio)
        return True

    def _saltar_conocidos(self, sesion: SesionChat, campos: list) -> None:
        while sesion.indice_contacto < len(campos) and self._campo_ya_dado(sesion, campos[sesion.indice_contacto][0]):
            sesion.indice_contacto += 1

    @staticmethod
    def _datos_de_idea(sesion: SesionChat) -> dict:
        idea = sesion.idea_aplicada or {}
        datos = {}
        if idea.get("area"):
            datos[CAMPO_AREA_CONDICIONAL] = idea["area"]
        if idea.get("plazo_dias"):
            datos["plazo_dias"] = idea["plazo_dias"]
        if idea.get("detalles"):
            datos["observaciones"] = idea["detalles"]
        return datos

    def _rango_elegido_servicio(self, resultado: dict) -> Optional[dict]:
        """El rango de precio que aplica a ESTE servicio acumulado: ya
        resuelta la preferencia (si tenía ambos niveles) y ya multiplicado
        por área/longitud si aplicaba — el mismo número que se le mostró al
        cliente al resolver el servicio. None si no tiene precio (cae al
        fallback de "se cotiza en la visita técnica")."""
        if resultado.get("incluido_sin_costo"):
            return None
        preferencia = resultado.get("preferencia_precio")
        if resultado.get("area_o_longitud"):
            mo = resultado.get("precio_total_solo_mano_obra")
            cm = resultado.get("precio_total_con_materiales")
        else:
            mo = resultado.get("precio_solo_mano_obra")
            cm = resultado.get("precio_con_materiales")
        if preferencia == PREFERENCIA_CON_MATERIALES:
            return cm
        if preferencia == PREFERENCIA_SOLO_MANO_OBRA:
            return mo
        return mo or cm

    def _formatear_resumen_servicios(self, sesion: SesionChat) -> str:
        """Resumen de TODOS los servicios acumulados en la solicitud, con
        desglose individual + total sumado — reemplaza el mensaje de un
        solo servicio (`_formatear_precio_resultado`) al cerrar Fase 1/2 e
        iniciar Fase 3, sin importar si hay uno o varios servicios (el
        precio de cada uno ya se mostró una vez al resolverlo — ver
        `_cerrar_servicio_y_preguntar_mas_info` — esto es el recap final
        antes de pedir los datos de contacto)."""
        lineas = ["Resumen de tu solicitud:", ""]
        from ..idea_primero import texto_tu_idea
        if texto_tu_idea(sesion):
            lineas += [texto_tu_idea(sesion), ""]
        total_min = total_max = 0
        hay_con_precio = False
        hay_sin_precio = False
        for resultado in sesion.servicios_acumulados:
            nombre = resultado.get("nombre", "")
            if resultado.get("incluido_sin_costo"):
                lineas.append(f"• {nombre}: incluido, sin costo adicional")
                continue
            rango = self._rango_elegido_servicio(resultado)
            if rango and resultado.get("area_pendiente") and not resultado.get("area_o_longitud"):
                # Sin medidas la tarifa es POR m²/ml: no se suma al total.
                hay_sin_precio = True
                unidad = self._unidad_natural(resultado.get("unidad_cobro"))
                lineas.append(f"• {nombre}: {rv.formatear_rango_cop(rango)} por {unidad} "
                              + ("(el total se calcula con la cantidad que confirmemos en la visita)"
                                 if unidad in ("unidad", "mesón") else
                                 "(el total se calcula con las medidas de la visita)"))
                continue
            if rango:
                hay_con_precio = True
                total_min += rango["min"]
                total_max += rango["max"]
                lineas.append(f"• {nombre}: {rv.formatear_rango_cop(rango)}")
            else:
                hay_sin_precio = True
                lineas.append(f"• {nombre}: se cotiza en la visita técnica")

        if hay_con_precio:
            lineas.append("")
            lineas.append(f"Total estimado: {rv.formatear_rango_cop({'min': total_min, 'max': total_max})}")
        if hay_sin_precio:
            lineas.append(
                "\n_Uno o más servicios de tu solicitud se cotizan directamente en "
                "la visita técnica gratuita — no están incluidos en el total de arriba._"
            )
        if hay_con_precio:  # N45 (13): sin rango no va la nota del precio de referencia
            lineas.append("\n_Precio de referencia; se confirma tras la visita de inspección gratuita._")
        return "\n".join(lineas)

    def _cerrar_fase1_e_iniciar_contacto(self, sesion: SesionChat) -> dict:
        sesion.en_arbol = False
        sesion.en_contacto = True
        sesion.indice_contacto = 0
        sesion.reintentos_campo_actual = 0
        sesion.correccion = None
        sesion.municipio_candidatos = []
        self._limpiar_estado_fase3(sesion)

        # Reutiliza el área/longitud ya capturada en Fase 1/2 (un solo
        # servicio, cobrado por m²/ml) en vez de volver a preguntarla — ver
        # `_campos_contacto_efectivos`.
        servicios = sesion.servicios_acumulados
        if len(servicios) == 1:
            area_conocida = servicios[0].get("area_o_longitud")
            if area_conocida is not None:
                sesion.datos[CAMPO_AREA_CONDICIONAL] = area_conocida
            elif servicios[0].get("area_pendiente"):
                sesion.datos[CAMPO_AREA_CONDICIONAL] = None
                sesion.datos["pendientes_visita"] = [CAMPO_AREA_CONDICIONAL]

        # Lo que el cliente confirmó de su idea pasa a los datos (y a la
        # solicitud) solo ahora, tras aceptar la autorización de datos.
        for campo, valor in self._datos_de_idea(sesion).items():
            sesion.datos.setdefault(campo, valor)
        if "observaciones" in self._datos_de_idea(sesion):
            sesion.datos["urgencia_detectada"] = rv.detectar_urgencia(sesion.datos["observaciones"])

        if self._modo_conductor():
            # Sin volver a pedir lo que ya se sabe (el primer paso pendiente).
            return self._continuar_tras_campo(sesion, "", "")
        # El resumen de servicios ya se mostró en el paso de autorización de
        # datos, justo antes de este (ver `_avanzar_arbol_agregar_servicio`).
        primer_campo, primera_pregunta = self._campos_contacto_efectivos(sesion)[0]
        if primer_campo == "perfil":
            respuesta = primera_pregunta
        elif primer_campo == CAMPO_UBICACION:
            respuesta = "Para que nuestro equipo pueda llegar a la visita, " + primera_pregunta[0].lower() + primera_pregunta[1:]
        else:
            respuesta = "Para que nuestro equipo revise tu solicitud y te contacte, " + primera_pregunta
        return {"respuesta": respuesta, "estado": "contacto", "ficha_proyecto": None,
                "options": self._opciones_contacto(primer_campo),
                "selector": self._selector_contacto(primer_campo)}

    def _formatear_precio_resultado(self, resultado: dict) -> str:
        nombre = resultado["nombre"]
        if resultado.get("personalizado"):
            return (f"Listo, agregué a tu solicitud: *{nombre}*.\n\n"
                    "Como no está en nuestra lista de precios, el dueño de p8 lo revisa y te da el "
                    "precio después de la visita técnica gratuita.")
        if resultado.get("incluido_sin_costo"):
            return f"Perfecto: *{nombre}*.\n\nEste paso no tiene costo adicional: va incluido dentro del proyecto."

        mo = resultado.get("precio_solo_mano_obra")
        con_materiales = resultado.get("precio_con_materiales")
        if resultado.get("precio_pendiente"):
            cantidad = resultado.get("area_o_longitud")
            anotado = ""
            if cantidad:
                unidad_natural = self._unidad_natural(resultado.get("unidad_cobro"))
                anotado = f"Anoté {self._texto_cantidad(cantidad, unidad_natural)}. "
            return (f"Perfecto: *{nombre}*.\n\n{anotado}El precio de este trabajo se confirma tras la visita "
                    "técnica gratuita, cuando veamos el espacio y el material que quieres.")
        if mo is None and con_materiales is None:
            # Decisión #4: fallback honesto de "cotización tras visita" —
            # nunca se inventa ni fuerza un rango cuando el dato es null.
            return (
                f"Perfecto: *{nombre}*.\n\n"
                "Este tipo de trabajo depende mucho del proyecto específico "
                "(diseño, planos, condiciones del terreno o del inmueble), así "
                "que no manejamos un rango automático para él — lo cotizamos "
                "después de revisar planos o hacer una visita técnica, sin costo."
            )

        cantidad = resultado.get("area_o_longitud")
        unidad = resultado.get("unidad_cobro") or ""
        # Adenda de preferencia de precio: si se preguntó (solo ocurre
        # cuando el servicio tenía AMBOS niveles — ver
        # `_resolver_precio_o_continuar`), se muestra ÚNICAMENTE el total
        # correspondiente a la elección, no ambos. Si no se preguntó
        # (`None`, porque el servicio solo tenía un nivel disponible), se
        # muestra el que exista, igual que antes de este cambio.
        preferencia = resultado.get("preferencia_precio")
        mostrar_mo = preferencia != PREFERENCIA_CON_MATERIALES
        mostrar_materiales = preferencia != PREFERENCIA_SOLO_MANO_OBRA

        lineas = [f"Perfecto: *{nombre}*.", ""]
        if cantidad:
            # Ítem #4 del addendum: cotización TOTAL estimada (tarifa
            # unitaria × cantidad), no solo la tarifa por m²/ml — es lo que
            # el cliente necesita para saber "cuánto se le va a ir la obra".
            total_mo = resultado.get("precio_total_solo_mano_obra")
            total_con_mat = resultado.get("precio_total_con_materiales")
            cantidad_fmt = f"{cantidad:g}".replace(".", ",")  # N24: «2,5 m²»
            unidad_natural = self._unidad_natural(unidad)
            if resultado.get("area_texto"):  # calculada de "ancho por largo"
                lineas.append(f"Con {resultado['area_texto']} aproximados, el total estimado es:")
            elif unidad_natural in ("unidad", "mesón"):  # N21: ventanas y mesones
                lineas.append(f"Con {self._texto_cantidad(cantidad, unidad_natural)}, el total estimado es:")
            else:
                lineas.append(f"Con {cantidad_fmt} {unidad_natural} aproximados, el total estimado es:")
            if total_mo and mostrar_mo:
                lineas.append(f"• Solo mano de obra: {rv.formatear_rango_cop(total_mo)}")
            if total_con_mat and mostrar_materiales:
                lineas.append(f"• Mano de obra + materiales: {rv.formatear_rango_cop(total_con_mat)}")
        else:
            sufijo_unidad = f" por {unidad}" if unidad and unidad not in ("paquete", "sobrecosto") else ""
            lineas.append("Rango de referencia:")
            if mo and mostrar_mo:
                lineas.append(f"• Solo mano de obra: {rv.formatear_rango_cop(mo)}{sufijo_unidad}")
            if con_materiales and mostrar_materiales:
                lineas.append(f"• Mano de obra + materiales: {rv.formatear_rango_cop(con_materiales)}{sufijo_unidad}")

        if (
            con_materiales is None
            and (resultado.get("categoria"), resultado.get("servicio_id"))
            in SERVICIOS_SOLO_MANO_OBRA_CONFIRMADOS
        ):
            lineas.append(
                "\n_Este servicio se cotiza únicamente como mano de obra: no maneja "
                "un segundo nivel de precio con materiales._"
            )
        if con_materiales is None and (resultado.get("categoria"), resultado.get("servicio_id")) \
                in SERVICIOS_MATERIAL_APARTE:
            lineas.append(NOTA_MATERIAL_APARTE)  # N24: mesones

        if resultado.get("area_pendiente") and not cantidad:
            lineas.append("\n" + (NOTA_SIN_CANTIDAD if self._es_conteo(resultado) else NOTA_SIN_MEDIDAS))
        if any("$" in linea for linea in lineas):  # N45 (13): solo con un rango a la vista
            lineas.append("\n_Precio de referencia; se confirma tras la visita de inspección gratuita._")
        return "\n".join(lineas)

    # ------------------------------------------------------------------
    # Fase 3: captura de contacto (compartida por cualquier ruta del árbol)
    # ------------------------------------------------------------------
    def _avanzar_contacto(self, sesion: SesionChat, mensaje_usuario: str) -> dict:
        valor = (mensaje_usuario or "").strip()
        if valor == SENTINEL_CANCELAR_SOLICITUD:
            self._resetear_sesion(sesion)
            return {"respuesta": "Listo, cancelé la solicitud. Si más adelante tienes una obra en "
                                 "Colombia, aquí estaré. ¿En qué más te puedo ayudar?",
                    "estado": "faq", "ficha_proyecto": None, "options": None}
        if valor == SENTINEL_GUARDAR_OBSERVACION:
            return self._guardar_observacion_pendiente(sesion)
        # Obra fuera de Colombia: respuesta fija (nunca del LLM) y la opción de
        # cancelar; no se sigue preguntando como si nada.
        if not valor.startswith("__") and ub.menciona_fuera_de_colombia(valor):
            if self._campo_pendiente(sesion) in CAMPOS_GUARDAR_TAL_CUAL and not sesion.correccion:
                sesion.observacion_pendiente = valor
            return self._respuesta_solo_colombia(sesion, MENSAJE_SOLO_COLOMBIA)
        if sesion.correccion:
            return self._avanzar_correccion(sesion, valor)
        if _es_peticion_volver(valor):
            return self._volver_contacto(sesion)
        if valor == SENTINEL_MENU_CORREGIR:
            # Botón de un mensaje viejo: corregir se hace en el resumen final.
            if sesion.en_resumen:
                return self._iniciar_correccion(sesion, "")
            return self._diferir_correccion(sesion, "")
        if valor == SENTINEL_MENU_PREGUNTA:
            sesion.esperando_pregunta = True
            return self._respuesta_contacto(sesion, MENSAJE_ESCRIBE_PREGUNTA)
        if valor == SENTINEL_CORREGIR_CANCELAR:  # "No era una corrección" (clic viejo)
            return self._respuesta_contacto(sesion, self._pregunta_pendiente(sesion))
        if sesion.en_resumen:
            return self._avanzar_resumen(sesion, valor)
        if sesion.esperando_pregunta and not valor.startswith("__"):
            sesion.esperando_pregunta = False
            return self._responder_pregunta(sesion, valor)
        sesion.esperando_pregunta = False

        campos = self._campos_contacto_efectivos(sesion)
        campo_actual, _ = campos[sesion.indice_contacto]

        # Perfil del cliente: una sola vez, sin reintentos ni modelo.
        if campo_actual == CAMPO_PERFIL_CLIENTE:
            return self._avanzar_perfil_cliente(sesion, valor)

        # Medidas / plazo: "no sé" queda pendiente para la visita; un solo lado
        # ("6 de ancho") pide el otro. Antes de la comprensión del turno, para
        # que "no lo sé, ¿cuánto costaría?" no se vaya entero al asesor.
        if campo_actual in CAMPOS_PENDIENTES_VISITA and not valor.startswith("__"):
            desvio = self._medida_o_no_se_en_fase3(sesion, campo_actual, valor)
            if desvio is not None:
                return desvio

        # Antes de tratar el texto como dato: ¿es respuesta, corrección,
        # pregunta, navegación o confusión? (ver `comprension_turno.py`). En
        # el horario y el mapa (menús) solo aplican reglas: nunca el LLM.
        if campo_actual in (CAMPO_HORARIO_VISITA, CAMPO_UBICACION):
            comprension = (None if valor.startswith("__") or ub.es_valor_de_mapa(valor)
                           else comprender_por_reglas(valor))
        else:
            comprension = self.comprension.comprender(valor, campo_actual, self._campos_capturados(sesion))
        if comprension is not None and comprension.tipo != "respuesta":
            desvio = self._atender_comprension(sesion, campo_actual, valor, comprension)
            if desvio is not None:
                return desvio
        else:
            sesion.no_entendidos_llm_seguidos = 0

        if campo_actual == CAMPO_HORARIO_VISITA:
            return self._avanzar_horario_visita(sesion, mensaje_usuario)
        if campo_actual == CAMPO_UBICACION:
            return self._avanzar_ubicacion(sesion, valor)

        nota_municipio = ""
        if campo_actual == CAMPO_MUNICIPIO and valor == SENTINEL_OTRO_MUNICIPIO:
            sesion.datos.pop("municipio_sugerido", None)
            return self._respuesta_contacto(sesion, "Entendido. " + self._pregunta_de(sesion, CAMPO_MUNICIPIO))
        if campo_actual == CAMPO_MUNICIPIO:
            # Nunca se salta ni se acepta "sin verificar": tras 2 intentos
            # fallidos se muestra el selector de municipios por departamento.
            datos_municipio, mensaje, intentos = self._procesar_municipio(
                sesion, valor, sesion.reintentos_campo_actual
            )
            if datos_municipio is None:
                sesion.reintentos_campo_actual = intentos
                return self._respuesta_contacto(sesion, mensaje)
            resultado = rv.ResultadoValidacion(True, datos_municipio)
            nota_municipio = mensaje
        else:
            resultado = rv.validar_y_normalizar(campo_actual, mensaje_usuario)

        nota_salto = ""
        if not resultado.valido:
            sesion.reintentos_campo_actual += 1
            if campo_actual in CAMPOS_OBLIGATORIOS:
                # Nunca se salta: sin celular no hay cómo coordinar la visita.
                mensaje = (MENSAJE_CELULAR_OBLIGATORIO if sesion.reintentos_campo_actual >= MAX_REINTENTOS
                           else resultado.mensaje_error)
                return self._respuesta_contacto(sesion, mensaje)
            if sesion.reintentos_campo_actual >= MAX_REINTENTOS:
                nota_salto = (
                    "No hay problema, seguimos con el resto y ese dato te lo "
                    "confirmamos directamente más adelante. "
                )
                sesion.datos.setdefault(campo_actual, None)
                sesion.indice_contacto += 1
                sesion.reintentos_campo_actual = 0
            else:
                return {"respuesta": resultado.mensaje_error, "estado": "contacto",
                        "ficha_proyecto": None, "options": self._opciones_contacto(campo_actual),
                        "selector": self._selector_contacto(campo_actual)}
        else:
            self._guardar_campo(sesion, campo_actual, resultado.valor_normalizado)
            sesion.reintentos_campo_actual = 0
            sesion.indice_contacto += 1

        return self._continuar_tras_campo(sesion, campo_actual, nota_municipio + nota_salto)

    def _avanzar_perfil_cliente(self, sesion: SesionChat, valor: str) -> dict:
        """Respuesta a la pregunta de perfil (botón o texto): se guarda lo que
        se entienda y se sigue. Si no se entiende o es ambigua queda "por
        definir" y NO se vuelve a preguntar (lo corrige el equipo)."""
        sesion.perfil_cliente = {"valor": pf.mapear_respuesta(valor), "origen": pf.ORIGEN_PREGUNTADO}
        sesion.reintentos_campo_actual = 0
        sesion.indice_contacto += 1
        return self._continuar_tras_campo(sesion, CAMPO_PERFIL_CLIENTE, "")

    def _medida_o_no_se_en_fase3(self, sesion: SesionChat, campo: str, valor: str) -> Optional[dict]:
        """None = seguir con la validación normal del campo."""
        if campo == "area_m2":
            medidas = rv.interpretar_medidas(valor)
            parcial = sesion.datos.get("area_parcial")
            numero = None if medidas else rv.extraer_cantidad(valor)
            if parcial and (numero or (medidas and medidas["tipo"] != "area")):
                otro = numero or medidas["valor"]
                area, texto = self._combinar_lados(parcial, otro)
                return self._guardar_area_fase3(sesion, area, f"Calculé el área: {texto}. ")
            if medidas and medidas["tipo"] == "area" and medidas.get("lados"):
                return self._guardar_area_fase3(sesion, medidas["valor"], f"Calculé el área: {medidas['texto']}. ")
            if medidas and medidas["tipo"] in ("lado", "metros_sueltos"):
                sesion.datos["area_parcial"] = medidas["valor"]
                if medidas["tipo"] == "lado":
                    otro_eje = self._OTRO_EJE.get(medidas.get("eje"), "largo")
                    texto = (f"Anoté {medidas['valor']:g} m de {medidas['eje']}. ¿Y cuánto mide de {otro_eje}? "
                             "Si no lo sabes, escribe 'no sé' y lo medimos en la visita técnica.")
                else:
                    texto = (f"¿Esos {medidas['valor']:g} metros son el área total o la medida de un lado? Si "
                             f"son el total, escribe «{medidas['valor']:g} m2»; si es un lado, escríbeme la "
                             "otra medida (por ejemplo, 4).")
                return self._respuesta_contacto(sesion, texto)
            if medidas or numero:
                return None
        elif rv.extraer_plazo_dias(valor) is not None:
            return None
        if rv.es_no_se(valor):
            return self._dejar_pendiente(sesion, campo, valor)
        return None

    def _guardar_area_fase3(self, sesion: SesionChat, area: float, prefijo: str) -> dict:
        sesion.datos.pop("area_parcial", None)
        self._guardar_campo(sesion, "area_m2", area)
        sesion.reintentos_campo_actual = 0
        sesion.indice_contacto += 1
        return self._continuar_tras_campo(sesion, "area_m2", prefijo)

    def _dejar_pendiente(self, sesion: SesionChat, campo: str, valor: str) -> dict:
        """"No sé" a las medidas o al plazo: no es un error ni un reintento.
        El dato queda en None, se anota en `datos["pendientes_visita"]` y se
        sigue. Si además preguntó cuánto le costaría, se le explica por qué
        todavía no hay estimado (`texto_costo_solicitud`)."""
        sesion.datos[campo] = None
        pendientes = sesion.datos.setdefault("pendientes_visita", [])
        if campo not in pendientes:
            pendientes.append(campo)
        sesion.datos.pop("area_parcial", None)
        sesion.reintentos_campo_actual = 0
        sesion.indice_contacto += 1
        nombre = CAMPOS_PENDIENTES_VISITA[campo]
        verbo = "quedan pendientes" if nombre.startswith("las ") else "queda pendiente"
        prefijo = f"Sin problema: {nombre} {verbo} y lo aclaramos en la visita técnica. "
        if rv.es_pregunta_costo(valor):
            prefijo += "\n\n" + self.texto_costo_solicitud(sesion) + "\n\n"
        return self._continuar_tras_campo(sesion, campo, prefijo)

    def _continuar_tras_campo(self, sesion: SesionChat, campo_actual: str, prefijo_inicial: str) -> dict:
        """Lo que pasa después de cerrar un campo de Fase 3 (con dato o
        saltado): indicadores derivados, resumen y siguiente pregunta."""
        campos = self._campos_contacto_efectivos(sesion)
        sesion.observacion_pendiente = None
        sesion.no_entendidos_llm_seguidos = 0

        # Justo al cerrar "ubicacion_zona" (con o sin dato — ver nota_salto
        # arriba) ya se tienen ambos datos de ubicación: se resuelve la
        # política de viáticos una sola vez y se guarda el indicador para
        # la ficha final, sin esperar a que el usuario pregunte por precios.
        aviso_viaticos = ""
        if campo_actual == "ubicacion_zona":
            aplica = _requiere_aviso_viaticos(
                sesion.datos.get("municipio_codigo"), sesion.datos.get("ubicacion_zona")
            )
            sesion.datos["aplica_viaticos"] = aplica
            if aplica:
                aviso_viaticos = texto_aviso_viaticos(
                    sesion.datos.get("municipio_codigo"), sesion.datos.get("ubicacion_zona")) + "\n\n"

        # Bandera interna de urgencia (addendum): se escanea el texto de
        # "observaciones" con palabras clave determinísticas (nunca el LLM)
        # al cerrar ese campo. Es solo para que el equipo de p8 priorice al
        # revisar `ProjectInquiry` — no cambia el árbol ni la validación del
        # campo, solo agrega un reconocimiento de tono breve si aplica.
        aviso_urgencia = ""
        if campo_actual == "observaciones":
            urgencia = rv.detectar_urgencia(sesion.datos.get("observaciones") or "")
            sesion.datos["urgencia_detectada"] = urgencia
            if urgencia == rv.URGENCIA_CRITICA:
                aviso_urgencia = "Entiendo que esto es urgente — lo marcaremos como prioritario.\n\n"

        prefijo = prefijo_inicial + aviso_viaticos + aviso_urgencia
        if self._modo_conductor():
            if campo_actual == "nombre" and sesion.datos.get("nombre") and not prefijo:
                prefijo = f"Gracias, {sesion.datos['nombre'].split()[0]}. "
            self._saltar_conocidos(sesion, campos)
        # Antes de crear la solicitud (y antes del horario, que reserva la
        # franja en el mismo request que la crea): resumen para confirmar.
        fin_de_datos = (sesion.indice_contacto >= len(campos)
                        or campos[sesion.indice_contacto][0] == CAMPO_HORARIO_VISITA)
        if fin_de_datos and self._modo_conductor() and not self._tiene_contacto(sesion):
            # N45 (6): sin un celular ni un correo válidos no hay resumen ni envío.
            from .. import conductor
            return conductor.pide_un_contacto(sesion)
        if fin_de_datos and not sesion.resumen_confirmado:
            sesion.en_resumen = True
            return self._respuesta_contacto(sesion, prefijo + self._texto_resumen(sesion))
        return self._siguiente_tras_resumen(sesion, prefijo)

    @staticmethod
    def _tiene_contacto(sesion: SesionChat) -> bool:
        """N45 (6): un celular o un correo válido (basta uno)."""
        datos = sesion.datos or {}
        return bool(rv.validar_celular(str(datos.get("celular") or ""))
                    or rv.validar_email(str(datos.get("email") or "")))

    def _siguiente_tras_resumen(self, sesion: SesionChat, prefijo: str) -> dict:
        campos = self._campos_contacto_efectivos(sesion)
        if sesion.indice_contacto >= len(campos):
            return self._finalizar_solicitud(sesion, prefijo)

        siguiente_campo, _ = campos[sesion.indice_contacto]
        if siguiente_campo == CAMPO_HORARIO_VISITA:
            selector = self._selector_contacto(siguiente_campo)
            if selector is None:
                # Ningún lunes del rango tiene franjas libres: no se deja al
                # cliente atascado frente a un menú vacío.
                sesion.datos[CAMPO_HORARIO_VISITA] = None
                sesion.indice_contacto += 1
                return self._finalizar_solicitud(sesion, prefijo + NOTA_HORARIO_SIN_FRANJAS)
            return {"respuesta": prefijo + self._pregunta_de(sesion, siguiente_campo), "estado": "contacto",
                    "ficha_proyecto": None, "options": self._opciones_contacto(siguiente_campo),
                    "selector": selector}
        return self._respuesta_contacto(sesion, prefijo + self._pregunta_de(sesion, siguiente_campo))

    def _avanzar_ubicacion(self, sesion: SesionChat, valor: str, en_correccion: bool = False) -> dict:
        """Paso "ubicacion": valor del mapa ("ubicacion:<lat>,<lng>") o
        "No puedo usar el mapa" (camino escrito). Un punto inválido o un
        texto suelto no avanzan ni se saltan: el mapa sigue disponible."""
        if valor == SENTINEL_SIN_MAPA:
            if en_correccion:
                # Corrección sin mapa: se escribe el dato que se quería corregir.
                objetivo = (sesion.correccion or {}).get("objetivo") or CAMPO_MUNICIPIO
                return self._pedir_campo_correccion(sesion, objetivo, directo=True, escrito=True)
            self._borrar_ubicacion(sesion)
            sesion.datos["ubicacion"] = "escrito"
            sesion.datos["fuente_ubicacion"] = "escrito"
            sesion.reintentos_campo_actual = 0
            sesion.indice_contacto += 1
            return self._continuar_tras_campo(sesion, CAMPO_UBICACION, "Sin problema, lo escribimos. ")
        coordenadas = ub.parsear(valor)
        if coordenadas is None:
            mensaje = MENSAJE_UBICACION_INVALIDA if ub.es_valor_de_mapa(valor) else MENSAJE_UBICACION_USAR_MAPA
            return self._respuesta_contacto(sesion, mensaje)
        nota = self._registrar_punto(sesion, *coordenadas)
        if nota is None:  # fuera de Colombia: no se guarda nada del punto
            return self._respuesta_solo_colombia(sesion, MENSAJE_PUNTO_FUERA_DE_COLOMBIA)
        if en_correccion:
            # El municipio estimado se confirma igual que en el flujo normal.
            sesion.correccion = {"etapa": "campo", "campo": CAMPO_MUNICIPIO, "reintentos": 0}
            sesion.municipio_candidatos = []
            return self._respuesta_contacto(sesion, nota + self._pregunta_de(sesion, CAMPO_MUNICIPIO))
        sesion.reintentos_campo_actual = 0
        sesion.indice_contacto += 1
        return self._continuar_tras_campo(sesion, CAMPO_UBICACION, nota)

    def _registrar_punto(self, sesion: SesionChat, lat: float, lng: float) -> Optional[str]:
        """Guarda el punto, la distancia en línea recta desde la sede, la
        dirección geocodificada (si el servicio respondió) y el municipio
        estimado, que el cliente confirma en el paso siguiente. None (y no
        guarda nada) si el punto queda fuera de Colombia: lo dice el
        geocodificador, o no hay ningún centro poblado colombiano cerca (el
        rango de `ubicacion.parsear` es un rectángulo que incluye parte de
        Ecuador, Venezuela y Panamá)."""
        geo = None
        if self.geocodificador is not None:
            try:
                geo = self.geocodificador(lat, lng)
            except Exception:  # el flujo sigue aunque el servicio falle
                geo = None
        if geo and geo.get("fuera_de_colombia"):
            return None
        estimado = ub.estimar_municipio(lat, lng, geo)
        if estimado is None:
            return None
        datos = sesion.datos
        if datos.get("fuente_ubicacion") == "escrito":
            datos.pop("direccion", None)  # la escrita describía otro lugar
        self._cambiar_fuente_ubicacion(sesion, "mapa")
        datos.update({
            "latitud": round(lat, 6), "longitud": round(lng, 6),
            "distancia_km": round(mun.distancia_km(*self.base_coordenadas, lat, lng), 2),
            "direccion": (geo or {}).get("direccion") or "",
        })
        datos["municipio_sugerido"] = {"codigo": estimado.codigo, "origen": estimado.origen,
                                       "lugar": estimado.lugar}
        if datos["direccion"]:
            return f"Listo, ubiqué el punto: {datos['direccion']} (dirección aproximada, datos © OpenStreetMap). "
        return "Listo, guardé el punto del mapa. "

    def _cambiar_fuente_ubicacion(self, sesion: SesionChat, fuente: str) -> None:
        """Mapa <-> escrito cambia la lista de pasos (con mapa no hay paso
        "direccion"): `indice_contacto` se recoloca en el MISMO paso
        pendiente para no saltarse ni repetir ninguno."""
        antes = [c for c, _ in self._campos_contacto_efectivos(sesion)]
        pendiente = antes[sesion.indice_contacto] if sesion.indice_contacto < len(antes) else None
        sesion.datos["ubicacion"] = fuente
        sesion.datos["fuente_ubicacion"] = fuente
        despues = [c for c, _ in self._campos_contacto_efectivos(sesion)]
        if pendiente is None:
            sesion.indice_contacto = len(despues)
        elif pendiente in despues:
            sesion.indice_contacto = despues.index(pendiente)
        else:  # el pendiente era "direccion" y desapareció: sigue el próximo
            sesion.indice_contacto = antes.index(pendiente)

    def _pasar_a_camino_escrito(self, sesion: SesionChat) -> None:
        """Corrección por el camino escrito: el punto ya no describe la obra.
        Sin coordenadas viejas en la ficha, el panel ni el correo."""
        if sesion.datos.get("fuente_ubicacion") == "mapa":
            sesion.datos.pop("direccion", None)  # era la geocodificada
        for clave in ("latitud", "longitud", "distancia_km", "municipio_sugerido"):
            sesion.datos.pop(clave, None)
        self._cambiar_fuente_ubicacion(sesion, "escrito")

    # ------------------------------------------------------------------
    # Fase 3: controles del paso, municipio y corrección dirigida
    # ------------------------------------------------------------------
    def _guardar_campo(self, sesion: SesionChat, campo: str, valor) -> None:
        """El municipio llega como dict (nombre + código DANE + departamento,
        ver `municipios.datos_para_ficha`); el resto, como valor simple."""
        if campo == CAMPO_MUNICIPIO and isinstance(valor, dict):
            sesion.datos.update(valor)
        else:
            sesion.datos[campo] = valor

    def _pregunta_pendiente(self, sesion: SesionChat) -> str:
        if sesion.en_resumen:
            return self._texto_resumen(sesion)
        campos = self._campos_contacto_efectivos(sesion)
        return self._pregunta_de(sesion, campos[sesion.indice_contacto][0])

    def _controles_paso_actual(self, sesion: SesionChat) -> tuple[Optional[list], Optional[dict]]:
        """(options, selector) que acompañan la pregunta vigente de Fase 3:
        la del dato que se está corrigiendo o, si no hay corrección, la del
        paso pendiente (o el resumen). Única fuente para las respuestas y
        para reconstruir el widget (`opciones_estado_actual` /
        `selector_estado_actual`)."""
        campos = self._campos_contacto_efectivos(sesion)
        correccion = sesion.correccion
        if correccion and correccion.get("etapa") == "elegir":
            return self._opciones_elegir_correccion(sesion), None
        if correccion and correccion.get("etapa") == "confirmar":
            return [
                {"label": "Sí, cambiarlo", "value": SENTINEL_CONFIRMAR_CORRECCION},
                {"label": "No, lo escribo yo", "value": f"{rv.PREFIJO_CORREGIR}{correccion['campo']}"},
                {"label": ETIQUETA_SEGUIR_SIN_CAMBIOS, "value": SENTINEL_CORREGIR_CANCELAR},
            ], None
        if sesion.en_resumen and not correccion:
            return [{"label": "Confirmar mis datos", "value": SENTINEL_CONFIRMAR_RESUMEN},
                    {"label": "Corregir un dato", "value": SENTINEL_CORREGIR_DATO}], None
        if not correccion and not 0 <= sesion.indice_contacto < len(campos):
            return None, None
        if correccion:
            campo = correccion["campo"]
            opciones = list(_opciones_para_campo(campo) or [])
            reintentos = correccion.get("reintentos", 0)
            extra = [{"label": ETIQUETA_SEGUIR_SIN_CAMBIOS, "value": SENTINEL_CORREGIR_CANCELAR}]
            selector = None
            if campo == CAMPO_UBICACION:
                opciones = [{"label": ETIQUETA_SIN_MAPA, "value": SENTINEL_SIN_MAPA}]
                selector = self._selector_mapa(sesion)
        else:
            campo = campos[sesion.indice_contacto][0]
            opciones = self._opciones_contacto(campo)
            reintentos = sesion.reintentos_campo_actual
            extra = self._opcion_guardar_observacion(sesion)
            selector = self._selector_contacto(campo, sesion)
        if campo == CAMPO_MUNICIPIO:
            sugerido = sesion.datos.get("municipio_sugerido")
            if sugerido and mun.existe(sugerido.get("codigo")):
                opciones = [{"label": "Sí, es correcto", "value": mun.valor_boton(sugerido["codigo"])},
                            {"label": "Es otro municipio", "value": SENTINEL_OTRO_MUNICIPIO}] + opciones
            opciones = mun.opciones(sesion.municipio_candidatos) + opciones
            if reintentos >= MAX_REINTENTOS:
                selector = mun.selector()
        return extra + opciones, selector

    def _opcion_guardar_observacion(self, sesion: SesionChat) -> list:
        if sesion.observacion_pendiente is None:
            return []
        campo = self._campo_pendiente(sesion)
        nombre = CAMPOS_GUARDAR_TAL_CUAL.get(campo, "observación")
        return [{"label": f"Guardar como {nombre}", "value": SENTINEL_GUARDAR_OBSERVACION}]

    def _respuesta_contacto(self, sesion: SesionChat, texto: str) -> dict:
        opciones, selector = self._controles_paso_actual(sesion)
        return {"respuesta": texto, "estado": "contacto", "ficha_proyecto": None,
                "options": opciones, "selector": selector}

    def _procesar_municipio(self, sesion: SesionChat, valor: str,
                            intentos: int) -> tuple[Optional[dict], str, int]:
        """Resuelve el municipio contra DIVIPOLA. Devuelve (datos, mensaje,
        intentos): `datos` solo si quedó UN municipio; si no, `mensaje` es lo
        que se le responde. Un nombre repetido (botones por departamento) no
        cuenta como intento fallido: el cliente escribió un municipio real."""
        resultado = mun.resolver(valor)
        if resultado.estado == "exacto":
            sesion.municipio_candidatos = []
            codigo = resultado.codigos[0]
            nota = ""
            if resultado.centro_poblado:
                nota = (f"{resultado.centro_poblado} pertenece al municipio de "
                        f"{mun.etiqueta(codigo)}; así lo dejo anotado. ")
            return mun.datos_para_ficha(codigo), nota, intentos
        if resultado.estado == "ambiguo":
            sesion.municipio_candidatos = resultado.codigos
            return None, MENSAJE_MUNICIPIO_AMBIGUO, intentos

        intentos += 1
        if resultado.estado == "parecido":
            sesion.municipio_candidatos = resultado.codigos
            if len(resultado.codigos) == 1:
                mensaje = f"No lo encontré tal cual. ¿Quisiste decir {mun.etiqueta(resultado.codigos[0])}?"
            else:
                mensaje = "No lo encontré tal cual. ¿Quisiste decir alguno de estos?"
            mensaje += " " + (INDICACION_SELECTOR_TRAS_SUGERENCIA if intentos >= MAX_REINTENTOS
                              else "Si no, escríbelo de nuevo.")
        else:
            sesion.municipio_candidatos = []
            mensaje = MENSAJE_MUNICIPIO_SELECTOR if intentos >= MAX_REINTENTOS else MENSAJE_MUNICIPIO_INEXISTENTE
        return None, mensaje, intentos

    def _campos_capturados(self, sesion: SesionChat) -> list:
        """Campos de Fase 3 ya respondidos con un dato (no saltados), en el
        orden en que se preguntaron. El horario no se corrige por aquí."""
        campos = self._campos_contacto_efectivos(sesion)
        escrito = sesion.datos.get("fuente_ubicacion") == "escrito"
        # Los datos de la idea confirmada no son pasos de Fase 3, pero se
        # pueden corregir (van primero: se dieron antes que los demás).
        datos = sesion.datos

        def tiene_dato(campo: str) -> bool:
            # Las medidas y el plazo "pendientes para la visita" (None) también
            # se pueden corregir: en el resumen el cliente puede darlos.
            return datos.get(campo) is not None or (campo in CAMPOS_PENDIENTES_VISITA and campo in datos)

        de_idea = [c for c in self._datos_de_idea(sesion) if tiene_dato(c)]
        de_fase3 = [
            campo for campo, _ in campos[:sesion.indice_contacto]
            if campo != CAMPO_HORARIO_VISITA and tiene_dato(campo)
            # En el camino escrito la ubicación ES municipio + dirección.
            and not (campo == CAMPO_UBICACION and escrito)
        ]
        # Medidas dadas en la cotización (un solo servicio por m²/ml): no son un
        # paso de Fase 3, pero se corrigen al final como cualquier otro dato.
        del_arbol = [CAMPO_AREA_CONDICIONAL] if (
            tiene_dato(CAMPO_AREA_CONDICIONAL) and CAMPO_AREA_CONDICIONAL not in de_idea + de_fase3
        ) else []
        return de_idea + del_arbol + de_fase3

    def _valor_legible(self, sesion: SesionChat, campo: str) -> str:
        if campo == CAMPO_UBICACION:
            if sesion.datos.get("fuente_ubicacion") != "mapa":
                return "escrita"
            return self._formatear_valor("direccion", sesion.datos.get("direccion") or "punto en el mapa")
        if campo == "referencia" and not sesion.datos.get(campo):
            return "ninguna"
        if campo == CAMPO_MUNICIPIO:
            return self._formatear_valor(campo, {"municipio_codigo": sesion.datos.get("municipio_codigo"),
                                                 "ubicacion_municipio": sesion.datos.get(campo)})
        if campo == "email" and not sesion.datos.get(campo) and sesion.datos.get("email_no_tiene"):
            return "sin correo"  # N51 (B9)
        return self._formatear_valor(campo, sesion.datos.get(campo))

    def _formatear_valor(self, campo: str, valor) -> str:
        if campo == CAMPO_MUNICIPIO and isinstance(valor, dict):
            if mun.existe(valor.get("municipio_codigo")):
                return mun.etiqueta(valor["municipio_codigo"])
            return str(valor.get("ubicacion_municipio") or "")
        if valor is None and campo == "area_m2":
            return AREA_POR_MEDIR  # N31 (Parte 2)
        if valor is None and campo in CAMPOS_PENDIENTES_VISITA:
            return "pendiente para la visita técnica"
        if valor is None:
            return "lo confirmamos contigo"
        if campo == "area_m2":
            return f"{float(valor):g} m²"
        if campo == "plazo_dias":
            return f"{valor} días"
        if campo == "perfil":
            etiquetas = {o["value"]: o["label"] for o in OPCIONES_CAMPO_CONTACTO["perfil"]}
            return etiquetas.get(valor, str(valor))
        if campo == "observaciones" and not valor:
            return "ninguno"
        texto = str(valor)
        return texto if len(texto) <= 32 else texto[:31] + "…"

    def _opciones_elegir_correccion(self, sesion: SesionChat) -> list:
        opciones = [
            {"label": f"{ETIQUETAS_CAMPO.get(campo, campo)}: {self._valor_legible(sesion, campo)}",
             "value": f"{rv.PREFIJO_CORREGIR}{campo}"}
            for campo in reversed(self._campos_capturados(sesion))
        ]
        return (opciones + self._opcion_guardar_observacion(sesion)
                + [{"label": ETIQUETA_SEGUIR_SIN_CAMBIOS, "value": SENTINEL_CORREGIR_CANCELAR}])

    def _campo_pendiente(self, sesion: SesionChat) -> Optional[str]:
        campos = self._campos_contacto_efectivos(sesion)
        if sesion.en_resumen or not 0 <= sesion.indice_contacto < len(campos):
            return None
        return campos[sesion.indice_contacto][0]

    def _validar_valor_campo(self, campo: str, texto: str):
        """Valor normalizado si `texto` es válido para `campo` (municipio:
        solo si DIVIPOLA da UN municipio), o None. Determinístico."""
        if campo == CAMPO_MUNICIPIO:
            resultado = mun.resolver(texto)
            return mun.datos_para_ficha(resultado.codigos[0]) if resultado.estado == "exacto" else None
        resultado = rv.validar_y_normalizar(campo, texto)
        return resultado.valor_normalizado if resultado.valido else None

    def _iniciar_correccion(self, sesion: SesionChat, pedido: str, valor_nuevo: Optional[str] = None) -> dict:
        """"me equivoqué" / "cambiar mi correo": no valida el paso actual ni
        cuenta como reintento. Si nombra un dato ya dado, lo pregunta de una;
        si no, muestra botones con los datos capturados (el último primero).
        `indice_contacto` no cambia: al corregir se vuelve al paso pendiente
        sin borrar nada más (a diferencia de "← Volver", que retrocede).
        `valor_nuevo` (propuesto por el LLM) se valida con el validador del
        campo y se le pide confirmación al cliente; nunca se guarda directo."""
        capturados = self._campos_capturados(sesion)
        # Con punto en el mapa, la dirección no es un paso propio: corregirla
        # es corregir la ubicación.
        if pedido == "direccion" and pedido not in capturados and CAMPO_UBICACION in capturados:
            # Vuelve al mapa, pero si elige el camino escrito, escribe la dirección.
            return self._pedir_campo_correccion(sesion, "direccion")
        if pedido and pedido in capturados:
            if valor_nuevo and pedido not in (CAMPO_UBICACION, "direccion"):
                valor = self._validar_valor_campo(pedido, valor_nuevo)
                if valor is not None:
                    sesion.correccion = {"etapa": "confirmar", "campo": pedido, "valor": valor}
                    return self._respuesta_contacto(
                        sesion, f"¿Cambio {ETIQUETAS_CAMPO.get(pedido, pedido).lower()} a "
                                f"{self._formatear_valor(pedido, valor)}?"
                    )
            return self._pedir_campo_correccion(sesion, pedido)
        if not capturados or (pedido and pedido == self._campo_pendiente(sesion)):
            return self._respuesta_contacto(sesion, "Claro, escríbelo de nuevo. " + self._pregunta_pendiente(sesion))
        sesion.correccion = {"etapa": "elegir"}
        return self._respuesta_contacto(
            sesion, "Claro. ¿Qué dato quieres corregir? Elígelo abajo; los demás se conservan."
        )

    def _diferir_correccion(self, sesion: SesionChat, pedido: str) -> dict:
        """El cliente quiere cambiar un dato a mitad de la toma de datos: no se
        corrige ya (se perdía el hilo); se le dice que al final, en el resumen,
        podrá corregir todo, y se sigue con la pregunta pendiente. El dato que
        nombró se anota en `datos["correcciones_pedidas"]` y se le recuerda en
        el resumen. Si se refiere al dato que se le está pidiendo ahora (o aún
        no ha dado ninguno), simplemente lo vuelve a escribir."""
        capturados = self._campos_capturados(sesion)
        if pedido == "direccion" and pedido not in capturados and CAMPO_UBICACION in capturados:
            pedido = CAMPO_UBICACION  # con mapa, la dirección va en la ubicación
        if not capturados or (pedido and pedido == self._campo_pendiente(sesion)):
            return self._respuesta_contacto(sesion, "Claro, escríbelo de nuevo. " + self._pregunta_pendiente(sesion))
        if pedido == "email" and pedido in capturados:
            # N51 (B9): «ese no es mi correo» abre la corrección del correo ya
            # (un correo equivocado deja al cliente sin la confirmación).
            return self._pedir_campo_correccion(sesion, "email")
        nombre = ""
        if pedido in capturados:
            pedidas = sesion.datos.setdefault("correcciones_pedidas", [])
            if pedido not in pedidas:
                pedidas.append(pedido)
            nombre = _con_articulo(pedido)
        que = f"cambiar {nombre}" if nombre else "corregir lo que necesites"
        return self._respuesta_contacto(
            sesion, f"Entendido. {MENSAJE_CORREGIR_AL_FINAL.format(que=que)} Por ahora sigamos: "
            + self._pregunta_pendiente(sesion)
        )

    def _pedir_campo_correccion(self, sesion: SesionChat, campo: str, directo: bool = False,
                                escrito: bool = False) -> dict:
        """Corregir municipio o dirección vuelve al paso del mapa (con "No
        puedo usar el mapa" para el camino escrito); `directo` pregunta el
        campo escrito sin pasar por el mapa. `escrito`: el cliente eligió el
        camino escrito; el punto del mapa se borra solo cuando la corrección
        se aplica (si la cancela, se conserva)."""
        if not directo and campo in (CAMPO_MUNICIPIO, "direccion", CAMPO_UBICACION):
            objetivo = "direccion" if campo == "direccion" else CAMPO_MUNICIPIO
            sesion.correccion = {"etapa": "campo", "campo": CAMPO_UBICACION, "objetivo": objetivo,
                                 "reintentos": 0}
            return self._respuesta_contacto(
                sesion, "Claro, corrijamos la ubicación. " + dict(CAMPOS_CONTACTO)[CAMPO_UBICACION]
            )
        sesion.correccion = {"etapa": "campo", "campo": campo, "reintentos": 0}
        if escrito:
            sesion.correccion["escrito"] = True
        if campo == CAMPO_MUNICIPIO:
            sesion.municipio_candidatos = []
        pregunta = dict(CAMPOS_CONTACTO)[campo]
        return self._respuesta_contacto(sesion, "Claro, corrijamos ese dato. " + pregunta)

    def _avanzar_correccion(self, sesion: SesionChat, valor: str) -> dict:
        if valor == SENTINEL_CORREGIR_CANCELAR or _es_peticion_volver(valor):
            respaldo = (sesion.correccion or {}).get("respaldo")
            sesion.correccion = None
            sesion.municipio_candidatos = []
            if respaldo:
                # Cancelar la dirección deshace también el municipio: el punto,
                # la dirección, la distancia y los viáticos vuelven como estaban.
                for clave in CLAVES_UBICACION:
                    sesion.datos.pop(clave, None)
                sesion.datos.update(copy.deepcopy(respaldo["datos"]))
                sesion.indice_contacto = respaldo["indice_contacto"]
                return self._respuesta_contacto(
                    sesion, "Listo, dejé la ubicación como estaba. " + self._pregunta_pendiente(sesion)
                )
            return self._respuesta_contacto(sesion, "Listo, seguimos. " + self._pregunta_pendiente(sesion))

        pedido = rv.detectar_correccion(valor)
        capturados = self._campos_capturados(sesion)
        if pedido and pedido in capturados:
            return self._pedir_campo_correccion(sesion, pedido)

        if sesion.correccion.get("etapa") == "elegir":
            # También vale escribir el nombre del dato: "el municipio".
            for palabra in re.sub(r"[^\w\s]", " ", rv.normalizar(valor)).split():
                campo = rv.PALABRAS_CAMPO.get(palabra)
                if campo in capturados:
                    return self._pedir_campo_correccion(sesion, campo)
            return self._respuesta_contacto(
                sesion, f"Elige abajo cuál dato quieres corregir, o toca «{ETIQUETA_SEGUIR_SIN_CAMBIOS}»."
            )

        campo = sesion.correccion["campo"]
        pregunta = dict(CAMPOS_CONTACTO)[campo]
        if sesion.correccion.get("etapa") == "confirmar":
            if valor == SENTINEL_CONFIRMAR_CORRECCION or rv.si_corto(valor):
                return self._aplicar_correccion(sesion, campo, sesion.correccion["valor"], "")
            return self._pedir_campo_correccion(sesion, campo)
        if pedido is not None:  # otra frase de corrección: se repite la pregunta
            return self._respuesta_contacto(sesion, "Claro. " + self._pregunta_de(sesion, campo))
        if campo == CAMPO_UBICACION:
            return self._avanzar_ubicacion(sesion, valor, en_correccion=True)
        if campo == CAMPO_MUNICIPIO and valor == SENTINEL_OTRO_MUNICIPIO:
            sesion.datos.pop("municipio_sugerido", None)
            return self._respuesta_contacto(sesion, "Entendido. " + pregunta)

        nota = ""
        if campo == "email" and "@" not in valor:
            from .. import conductor_datos
            if conductor_datos.sin_correo(valor) or rv.es_no_se(valor):
                # N51 (B9): «no tengo correo», «no sé», «paso» al corregir el
                # correo: queda sin correo (si hay celular; sin ninguno, se pide).
                if not sesion.datos.get("celular"):
                    return self._respuesta_contacto(
                        sesion, "Necesito al menos el celular o el correo para contactarte. " + pregunta)
                sesion.datos["email_no_tiene"] = True
                return self._aplicar_correccion(sesion, campo, None, "")
        if campo in CAMPOS_PENDIENTES_VISITA and rv.es_no_se(valor):
            # Medidas o plazo: "no sé" las deja pendientes para la visita.
            return self._aplicar_correccion(sesion, campo, None, "")
        if campo == CAMPO_MUNICIPIO:
            nuevo, mensaje, intentos = self._procesar_municipio(
                sesion, valor, sesion.correccion.get("reintentos", 0)
            )
            if nuevo is None:
                sesion.correccion["reintentos"] = intentos
                return self._respuesta_contacto(sesion, mensaje)
            nota = mensaje
        elif campo == "area_m2" and _varias_areas(valor):
            # N51 (B8): «para la pintura 20 m² y para el enchape 10 m²»: el área
            # del proyecto es la suma (cada trabajo con la suya lo anota el conductor).
            nuevo = sum(_varias_areas(valor))
        else:
            resultado = rv.validar_y_normalizar(campo, valor)
            if not resultado.valido:
                return self._respuesta_contacto(sesion, resultado.mensaje_error)
            nuevo = resultado.valor_normalizado
        return self._aplicar_correccion(sesion, campo, nuevo, nota)

    def _aplicar_correccion(self, sesion: SesionChat, campo: str, nuevo, nota: str) -> dict:
        por_escrito = bool((sesion.correccion or {}).get("escrito")) and campo in (CAMPO_MUNICIPIO, "direccion")
        venia_del_mapa = sesion.datos.get("fuente_ubicacion") == "mapa"
        # Municipio escrito viniendo del mapa = dos pasos (municipio y luego
        # dirección): se guarda un respaldo para que, si cancela la
        # dirección, todo vuelva como estaba (todo o nada).
        respaldo = None
        if por_escrito and campo == CAMPO_MUNICIPIO and venia_del_mapa:
            respaldo = {
                "datos": {k: copy.deepcopy(sesion.datos[k]) for k in CLAVES_UBICACION if k in sesion.datos},
                "indice_contacto": sesion.indice_contacto,
            }
        if por_escrito:
            # Antes de guardar: borra el punto y la dirección geocodificada.
            self._pasar_a_camino_escrito(sesion)
        self._guardar_campo(sesion, campo, nuevo)
        sesion.correccion = None
        sesion.municipio_candidatos = []
        pedidas = sesion.datos.get("correcciones_pedidas") or []
        if campo in pedidas or (campo in (CAMPO_MUNICIPIO, "direccion") and CAMPO_UBICACION in pedidas):
            sesion.datos["correcciones_pedidas"] = [
                c for c in pedidas if c != campo and not (c == CAMPO_UBICACION and campo in (CAMPO_MUNICIPIO, "direccion"))
            ]
        if campo == CAMPO_MUNICIPIO:
            sesion.datos.pop("municipio_sugerido", None)
        avisos = self._recalcular_derivados(sesion, CAMPO_MUNICIPIO if por_escrito else campo)
        confirmacion = (f"Listo, quedó corregido — {ETIQUETAS_CAMPO.get(campo, campo)}: "
                        f"{self._valor_legible(sesion, campo)}. ")
        if por_escrito and campo == CAMPO_MUNICIPIO and venia_del_mapa:
            # La dirección era la del punto: sin punto, hay que escribirla.
            respuesta = self._pedir_campo_correccion(sesion, "direccion", directo=True, escrito=True)
            sesion.correccion["respaldo"] = respaldo
            respuesta["respuesta"] = (nota + confirmacion + avisos + "Como ya no usamos el punto del "
                                      "mapa, escríbeme la dirección. " + dict(CAMPOS_CONTACTO)["direccion"])
            return respuesta
        return self._respuesta_contacto(
            sesion, nota + confirmacion + avisos + self._pregunta_pendiente(sesion)
        )

    # ------------------------------------------------------------------
    # Fase 3: comprensión del turno (preguntas, confusión, resumen)
    # ------------------------------------------------------------------
    def _atender_comprension(self, sesion: SesionChat, campo_actual: str, valor: str, c) -> Optional[dict]:
        """Desvía el turno según `comprension_turno`. None = seguir con la
        validación normal del campo (respuesta o no entendido por reglas).
        Nada de esto toca `reintentos_campo_actual`."""
        no_entendido_llm = c.tipo == "no_entendido" and c.origen == "llm"
        seguidos = sesion.no_entendidos_llm_seguidos
        sesion.no_entendidos_llm_seguidos = 0
        # Volver/cancelar por reglas: solo si el mensaje COMPLETO es el
        # comando (ver `comprension_turno.comprender_por_reglas`), así
        # "quiero volver a pintar la fachada" nunca borra datos.
        if c.tipo == "navegacion" and c.origen != "llm":
            if c.campo == "cancelar":
                self._resetear_sesion(sesion)
                return {"respuesta": "Sin problema, cancelé la solicitud. ¿En qué más te puedo ayudar?",
                        "estado": "faq", "ficha_proyecto": None, "options": None}
            return self._volver_contacto(sesion)
        # 2ª vez seguida que el LLM no entiende: validación normal del campo.
        if no_entendido_llm and seguidos >= 1:
            return None
        # En observaciones, cualquier detección (corrección, pregunta,
        # molestia, menú) ofrece además guardar el texto tal cual.
        if campo_actual in CAMPOS_GUARDAR_TAL_CUAL and (
            c.tipo != "no_entendido" or no_entendido_llm or c.origen == "llm_fallo"
        ):
            sesion.observacion_pendiente = valor
        if c.tipo == "correccion":
            # Datos ya dados: se corrigen en el resumen final (no a mitad de la
            # toma de datos). Solo el dato que se está pidiendo ahora se vuelve
            # a escribir de una.
            return self._diferir_correccion(sesion, c.campo or "")
        if c.tipo == "pregunta":
            return self._responder_pregunta(sesion, valor)
        if c.tipo == "confusion":
            return self._menu_ayuda(sesion, MENSAJE_CONFUSION)
        if no_entendido_llm:
            sesion.no_entendidos_llm_seguidos = 1
            return self._menu_ayuda(sesion, MENSAJE_NO_TE_ENTENDI)
        # Navegación propuesta por el LLM (no se ejecuta a ciegas: "Volver"
        # borra un dato) o LLM caído / salida inválida: menú de opciones.
        if c.tipo == "navegacion" or c.origen == "llm_fallo":
            return self._menu_ayuda(sesion, MENSAJE_NO_ENTENDIDO)
        return None

    def _respuesta_solo_colombia(self, sesion: SesionChat, texto: str) -> dict:
        """Mensaje fijo + "Cancelar la solicitud"; el paso pendiente (mapa,
        selector, botones) sigue disponible por si la obra sí es en Colombia."""
        respuesta = self._respuesta_contacto(sesion, texto)
        respuesta["options"] = (respuesta.get("options") or []) + [
            {"label": "Cancelar la solicitud", "value": SENTINEL_CANCELAR_SOLICITUD},
        ]
        return respuesta

    def _menu_ayuda(self, sesion: SesionChat, texto: str) -> dict:
        respuesta = self._respuesta_contacto(sesion, texto + self._pregunta_pendiente(sesion))
        # Sin «Corregir un dato»: corregir se hace en el resumen final.
        respuesta["options"] = self._opcion_guardar_observacion(sesion) + [
            {"label": "Hacer una pregunta", "value": SENTINEL_MENU_PREGUNTA},
            _opcion_volver(),
        ]
        return respuesta

    def _responder_pregunta(self, sesion: SesionChat, pregunta: str) -> dict:
        """FAQ de reglas si la hay; si no, el asesor RAG (con su verificador
        de precios) vía `router.py` (estado "pregunta_rag"). En ambos casos
        se repite la pregunta pendiente; los servicios elegidos no cambian."""
        retomando = "Retomando: " + self._pregunta_pendiente(sesion)
        if ub.menciona_fuera_de_colombia(pregunta):  # nunca al LLM
            return self._respuesta_contacto(sesion, ub.MENSAJE_SOLO_COLOMBIA_INFO + "\n\n" + retomando)
        if rv.es_pregunta_costo(pregunta) and self._es_pregunta_general(pregunta):
            # "¿Cuánto me saldría todo?": con los números del sistema.
            return self._respuesta_contacto(sesion, self.texto_costo_solicitud(sesion) + "\n\n" + retomando)
        intencion = clasificar_intencion(pregunta)
        if intencion.nombre == "faq" and intencion.respuesta_faq:
            return self._respuesta_contacto(sesion, intencion.respuesta_faq + "\n\n" + retomando)
        respuesta = self._respuesta_contacto(sesion, retomando)
        respuesta["estado"] = "pregunta_rag"
        if re.search(r"\bmateriales?\b", rv.normalizar(pregunta)) and self._es_pregunta_general(pregunta):
            pregunta = self.pregunta_materiales(sesion)  # "¿qué materiales necesito?" -> de SU cotización
        respuesta["pregunta_rag"] = pregunta
        respuesta["contexto_rag"] = self.contexto_conversacion(sesion)
        return respuesta

    def _guardar_observacion_pendiente(self, sesion: SesionChat) -> dict:
        texto = sesion.observacion_pendiente
        campo = self._campo_pendiente(sesion)
        if texto is None or campo not in CAMPOS_GUARDAR_TAL_CUAL:
            sesion.observacion_pendiente = None
            return self._respuesta_contacto(sesion, self._pregunta_pendiente(sesion))
        sesion.correccion = None
        sesion.esperando_pregunta = False
        sesion.datos[campo] = texto[:255] if campo == "referencia" else texto  # tal cual lo escribió
        sesion.reintentos_campo_actual = 0
        sesion.indice_contacto += 1
        return self._continuar_tras_campo(sesion, campo, f"Listo, lo guardé como {CAMPOS_GUARDAR_TAL_CUAL[campo]}. ")

    def _texto_resumen(self, sesion: SesionChat) -> str:
        lineas = ["Antes de enviar tu solicitud, revisa tus datos:", ""]
        datos = sesion.datos
        en_mapa = datos.get("fuente_ubicacion") == "mapa"
        # Qué pidió, con sus palabras y el servicio (idea_primero.texto_tu_idea).
        from ..idea_primero import texto_tu_idea
        nombres = [s.get("nombre") for s in sesion.servicios_acumulados if s.get("nombre")]
        if nombres:
            lineas.append("• Servicios: " + "; ".join(nombres))
        if "area_m2" not in datos and self._por_medir(sesion):
            lineas.append(f"• Área: {self._area_del_resumen(sesion, '')}")  # N31 (Parte 2)
        partes_idea = [p for p in (getattr(sesion, "idea_texto", None) or []) if p]
        if texto_tu_idea(sesion) and not all(repite_servicio_listado(sesion, p) for p in partes_idea):
            lineas.append("• " + texto_tu_idea(sesion))  # N40: no si solo repite un servicio listado
        for campo, _ in CAMPOS_CONTACTO:
            if campo == CAMPO_HORARIO_VISITA or campo not in datos:
                continue
            if campo == "observaciones" and repite_servicio_listado(sesion, str(datos.get(campo) or "")):
                continue  # N40: «Detalles: poner unas rejas» con «Rejas» ya en Servicios
            if campo == CAMPO_UBICACION:
                if not en_mapa:
                    continue
                direccion = datos.get("direccion")
                valor = "punto marcado en el mapa" + (f" ({direccion})" if direccion else "")
            elif campo == "direccion" and en_mapa:
                continue  # ya va en la línea de la ubicación
            elif campo in ("direccion", "referencia", "observaciones") and datos.get(campo):
                valor = str(datos[campo])  # completo, sin recortar
            else:
                valor = self._valor_legible(sesion, campo)
            if campo == "area_m2":
                valor = self._area_del_resumen(sesion, valor)
            lineas.append(f"• {ETIQUETAS_CAMPO.get(campo, campo)}: {valor}")
        # Lo que pidió cambiar a mitad de la toma de datos (ver `_diferir_correccion`).
        pedidas = [c for c in datos.get("correcciones_pedidas") or [] if c in self._campos_capturados(sesion)]
        if pedidas:
            lineas += ["", "Me dijiste que querías cambiar " + _enumerar([_con_articulo(c) for c in pedidas])
                       + ": toca «Corregir un dato» y elígelo."]
        lineas += ["", "¿Está todo bien? Si quieres cambiar algo, toca «Corregir un dato»."]
        return "\n".join(lineas)

    @staticmethod
    def _por_medir(sesion: SesionChat) -> list:
        """N31: los servicios con el área «por medir en la visita»."""
        return [s for s in sesion.servicios_acumulados
                if s.get("area_pendiente") and s.get("area_o_longitud") in (None, "")]

    def _area_del_resumen(self, sesion: SesionChat, valor: str) -> str:
        """N31 (Parte 2): «por medir en la visita» si todos los trabajos la
        tienen pendiente; con unos medidos y otros no, cuáles faltan. N39: con
        la medida que el cliente no asignó, «(el cliente mencionó unos X m²)»."""
        linea_area = self._area_del_resumen_base(sesion, valor)
        m2 = _medida_mencionada_m2(sesion)
        if not m2 or AREA_POR_MEDIR not in linea_area or "mencionó" in linea_area:
            return linea_area
        return linea_area + MEDIDA_MENCIONADA_RESUMEN.format(m2=m2)

    @staticmethod
    def _area_medida_del_conductor(sesion: SesionChat) -> tuple:
        """N40: («30 m² para pintura y enchape de cerámica», ¿más de un trabajo
        medido?): los trabajos con m² de la ficha del conductor, agrupados por
        medida ("" si no hay)."""
        from .. import conductor_estado as ce
        grupos: dict = {}
        for s in _estado_conductor(sesion).get("servicios") or []:
            medida = s.get("medida")
            if not ce.sabido(medida) or medida["valor"].get("pendiente_visita") \
                    or medida["valor"].get("unidad") != "m2" or not ce.sabido(s.get("tipo")):
                continue
            nombre = str(s["tipo"]["valor"])
            grupos.setdefault(f"{float(medida['valor']['valor']):g}".replace(".", ","), []).append(
                nombre[:1].lower() + nombre[1:])
        texto = ", ".join(f"{m2} m² para {_enumerar(nombres)}" for m2, nombres in grupos.items())
        return texto, sum(len(n) for n in grupos.values()) > 1

    @staticmethod
    def _area_por_trabajo(sesion: SesionChat) -> str:
        """N49 (8b): con varios trabajos en la ficha del conductor y medidas
        distintas o faltantes, el área por trabajo: «40 m² para la pintura
        interior; por medir en la visita para el enchape de cerámica». "" si
        no hace falta (un trabajo, o todos con la misma medida)."""
        from .. import conductor_estado as ce
        from .. import estimado_referencial as er
        medidos: dict = {}
        sin_medida = []
        trabajos = 0
        for s in _estado_conductor(sesion).get("servicios") or []:
            if not ce.sabido(s.get("tipo")) or ce.sabido(s.get("cantidad")):
                continue
            medida = s.get("medida")
            valor = (medida or {}).get("valor") if ce.sabido(medida) else None
            if isinstance(valor, dict) and valor.get("unidad") not in (None, "m2") and not valor.get("pendiente_visita"):
                continue  # lineal o por unidad: no va en el área
            trabajos += 1
            nombre = er._nombre_con_articulo(str(s["tipo"]["valor"]))
            if isinstance(valor, dict) and valor.get("valor") and not valor.get("pendiente_visita"):
                medidos.setdefault(f"{float(valor['valor']):g}".replace(".", ","), []).append(nombre)
            else:
                sin_medida.append(nombre)
        if trabajos < 2 or (len(medidos) <= 1 and not sin_medida):
            return ""
        partes = [f"{m2} m² para {_enumerar(nombres)}" for m2, nombres in medidos.items()]
        if sin_medida:
            partes.append(f"{AREA_POR_MEDIR} para {_enumerar(sin_medida)}")
        return "; ".join(partes)

    def _area_del_resumen_base(self, sesion: SesionChat, valor: str) -> str:
        por_medir = self._por_medir(sesion)
        if not por_medir:
            return self._area_por_trabajo(sesion) or valor
        if len(por_medir) < len(sesion.servicios_acumulados):
            # N40: varios trabajos medidos por el conductor (pintura y enchape de
            # 30 m²) y otros por medir: «30 m² para pintura y enchape de
            # cerámica; por medir en la visita para Rejas» (el dato «área» del
            # flujo, «30 m²», no dice de cuáles). Con uno solo medido, como antes.
            medidos, varios = self._area_medida_del_conductor(sesion)
            if medidos and (varios or not valor or valor == AREA_POR_MEDIR):
                valor = medidos
        if len(por_medir) == len(sesion.servicios_acumulados) or not valor or valor == AREA_POR_MEDIR:
            return AREA_POR_MEDIR
        # N33 (Parte 3): sin «(por definir en la visita)» (queda en la línea
        # Servicios) y con «y» entre los dos últimos.
        nombres = [re.sub(r"\s*\(por definir en la visita\)", "", s.get("nombre") or "").strip()
                   for s in por_medir]
        nombres = [n for n in nombres if n]
        if not nombres:
            return f"{valor}; {AREA_POR_MEDIR}"
        lista =nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]
        return f"{valor}; {AREA_POR_MEDIR} para {lista}"

    def _avanzar_resumen(self, sesion: SesionChat, valor: str) -> dict:
        frase = re.sub(r"[^\w\s]", "", rv.normalizar(valor)).strip()
        if valor == SENTINEL_CONFIRMAR_RESUMEN or frase in FRASES_CONFIRMAR_RESUMEN:
            sesion.en_resumen = False
            sesion.resumen_confirmado = True
            return self._siguiente_tras_resumen(sesion, "")
        if valor == SENTINEL_CORREGIR_DATO:
            return self._iniciar_correccion(sesion, "")
        c = comprender_por_reglas(valor)
        if c is not None and c.tipo == "correccion":
            return self._iniciar_correccion(sesion, c.campo or "")
        if c is not None and c.tipo == "pregunta":
            return self._responder_pregunta(sesion, valor)
        if c is not None and c.tipo == "navegacion" and c.campo == "volver":
            return self._volver_contacto(sesion)
        return self._respuesta_contacto(
            sesion, "Para enviar tu solicitud, toca «Confirmar mis datos» o «Corregir un dato».\n\n"
                    + self._texto_resumen(sesion)
        )

    def _recalcular_derivados(self, sesion: SesionChat, campo: str) -> str:
        """Tras corregir un dato, recalcula lo que dependía de él (solo si
        ese indicador ya se había calculado) y devuelve el aviso que toque."""
        datos = sesion.datos
        if campo in CAMPOS_PENDIENTES_VISITA:
            # Dio la medida/plazo que tenía pendiente (o ahora dice "no sé").
            pendientes = datos.get("pendientes_visita") or []
            if datos.get(campo) is None and campo not in pendientes:
                datos["pendientes_visita"] = pendientes + [campo]
            elif datos.get(campo) is not None and campo in pendientes:
                datos["pendientes_visita"] = [c for c in pendientes if c != campo]
        if campo == CAMPO_AREA_CONDICIONAL:
            return self._recalcular_precio_por_area(sesion)
        if campo in (CAMPO_MUNICIPIO, "ubicacion_zona") and "aplica_viaticos" in datos:
            antes = datos["aplica_viaticos"]
            ahora = _requiere_aviso_viaticos(datos.get("municipio_codigo"), datos.get("ubicacion_zona"))
            datos["aplica_viaticos"] = ahora
            if ahora and not antes:
                return texto_aviso_viaticos(datos.get("municipio_codigo"), datos.get("ubicacion_zona")) + "\n\n"
            if antes and not ahora:
                return AVISO_SIN_VIATICOS + "\n\n"
        if campo == "observaciones" and "urgencia_detectada" in datos:
            datos["urgencia_detectada"] = rv.detectar_urgencia(datos.get("observaciones") or "")
            if datos["urgencia_detectada"] == rv.URGENCIA_CRITICA:
                return "Entiendo que esto es urgente — lo marcaremos como prioritario.\n\n"
        return ""

    def _recalcular_precio_por_area(self, sesion: SesionChat) -> str:
        """Medidas corregidas en el resumen: si la solicitud es UN servicio
        cobrado por m²/ml (sus medidas son las del proyecto, ver
        `_campos_contacto_efectivos`), su total estimado se recalcula con la
        nueva medida, igual que en `_continuar_con_area`."""
        servicios = sesion.servicios_acumulados
        if len(servicios) != 1:
            return ""
        servicio = servicios[0]
        if servicio.get("area_o_longitud") is None and not servicio.get("area_pendiente"):
            return ""
        cantidad = sesion.datos.get(CAMPO_AREA_CONDICIONAL)
        servicio["area_o_longitud"] = cantidad
        servicio["area_texto"] = None
        servicio["area_pendiente"] = cantidad is None
        servicio["precio_total_solo_mano_obra"] = (
            self._multiplicar_rango(servicio.get("precio_solo_mano_obra"), cantidad) if cantidad else None)
        servicio["precio_total_con_materiales"] = (
            self._multiplicar_rango(servicio.get("precio_con_materiales"), cantidad) if cantidad else None)
        rango = self._rango_elegido_servicio(servicio) if cantidad else None
        if not rango:
            return ""
        return (f"Con la nueva medida, el estimado de *{servicio.get('nombre')}* queda "
                f"{rv.formatear_rango_cop(rango)} (precio de referencia).\n\n")

    def _avanzar_horario_visita(self, sesion: SesionChat, mensaje_usuario: str) -> dict:
        """Paso "horario_visita": solo acepta una franja del menú que siga
        libre en la agenda real en este instante. Una franja que se ocupó
        mientras el cliente decidía no cuenta como reintento (no fue un
        error suyo): se le vuelve a mostrar el menú actualizado. Texto
        escrito a mano sí cuenta, y tras `MAX_REINTENTOS` se cierra la
        solicitud sin fecha (el admin la agenda desde el panel)."""
        valor = (mensaje_usuario or "").strip()
        if valor == SENTINEL_SIN_HORARIO or SIN_HORARIO_REGEX.search(rv.normalizar(valor)):
            # Ningún horario le sirve: visita por coordinar (sin fecha).
            sesion.datos[CAMPO_HORARIO_VISITA] = None
            sesion.datos["visita_por_coordinar"] = True
            sesion.reintentos_campo_actual = 0
            sesion.indice_contacto += 1
            return self._finalizar_solicitud(sesion, "")
        reserva = self.agenda.reservable(valor)
        if reserva:
            sesion.datos[CAMPO_HORARIO_VISITA] = reserva["valor"]
            sesion.datos["horario_visita_etiqueta"] = reserva["etiqueta"]
            sesion.reintentos_campo_actual = 0
            sesion.indice_contacto += 1
            return self._finalizar_solicitud(sesion, "")

        selector = self.agenda.selector()
        if selector is None:
            sesion.datos[CAMPO_HORARIO_VISITA] = None
            sesion.reintentos_campo_actual = 0
            sesion.indice_contacto += 1
            return self._finalizar_solicitud(sesion, NOTA_HORARIO_SIN_FRANJAS)

        if self.agenda.es_valor_de_franja(valor):
            mensaje = MENSAJE_HORARIO_OCUPADO
        else:
            sesion.reintentos_campo_actual += 1
            if sesion.reintentos_campo_actual >= MAX_REINTENTOS:
                sesion.datos[CAMPO_HORARIO_VISITA] = None
                sesion.reintentos_campo_actual = 0
                sesion.indice_contacto += 1
                return self._finalizar_solicitud(sesion, NOTA_HORARIO_SALTADO)
            mensaje = MENSAJE_HORARIO_USAR_MENU
        return {"respuesta": mensaje, "estado": "contacto", "ficha_proyecto": None,
                "options": self._opciones_contacto(CAMPO_HORARIO_VISITA), "selector": selector}

    def _finalizar_solicitud(self, sesion: SesionChat, prefijo: str) -> dict:
        if self._modo_conductor() and not self._tiene_contacto(sesion):
            from .. import conductor
            return conductor.pide_un_contacto(sesion)  # N45 (6): nunca se envía sin un medio de contacto
        calificacion = self.actualizar_calificacion(sesion)  # final, antes de crear la solicitud
        ficha = self._generar_ficha_proyecto(sesion)
        sesion.finalizada = True
        # Cierre preferente (Prioritario): sin puntaje, sin descuentos ni fechas.
        preferente = (
            " Como nos diste todo lo necesario, la revisaremos de forma preferente."
            if calificacion and calificacion["nivel"] == "Prioritario" else ""
        )
        etiqueta = sesion.datos.get("horario_visita_etiqueta") if sesion.datos.get(CAMPO_HORARIO_VISITA) else None
        nombre = ((sesion.datos.get("nombre") or "").split() or [""])[0] if self._modo_conductor() else ""
        if sesion.datos.get("visita_por_coordinar"):
            cierre = MENSAJE_SIN_HORARIO + f"{preferente} ¡Gracias por confiar en p8!"
        elif etiqueta:
            cierre = (
                f"¡Listo{', ' + nombre if nombre else ''}! Registré tu solicitud y separé tu visita técnica "
                f"para el {etiqueta[:1].lower()}{etiqueta[1:]}. Nuestro equipo te contactará "
                f"para confirmarla.{preferente} ¡Gracias por confiar en p8!"
            )
        elif nombre:
            cierre = (
                f"¡Listo, {nombre}! Registré tu solicitud correctamente. Nuestro equipo la "
                "revisará y te contactaremos para agendar la visita técnica y "
                f"confirmar los detalles.{preferente} ¡Gracias por confiar en p8!"
            )
        else:
            cierre = (
                "¡Listo! Registré tu solicitud correctamente. Nuestro equipo la "
                "revisará y te contactaremos para agendar la visita técnica y "
                f"confirmar los detalles.{preferente} ¡Gracias por confiar en p8!"
            )
        # La charla no se corta: se invita a preguntar (costo total, materiales).
        return {"respuesta": prefijo + cierre + "\n\n" + PREGUNTA_DUDAS_FINAL, "estado": "finalizado",
                "ficha_proyecto": ficha, "options": self._opciones_tras_solicitud(sesion)}

    # ------------------------------------------------------------------
    # Después de registrar la solicitud: dudas finales
    # ------------------------------------------------------------------
    def _servicios_de_la_solicitud(self, sesion: SesionChat) -> list:
        """Servicios elegidos (los acumulados; si aún no se acumuló el que se
        está resolviendo en el árbol, también ese)."""
        servicios = list(sesion.servicios_acumulados)
        actual = sesion.arbol_resultado
        if actual and self._clave_servicio(actual) not in {self._clave_servicio(s) for s in servicios}:
            servicios.append(actual)
        return servicios

    def _hay_solo_mano_obra(self, sesion: SesionChat) -> bool:
        return any(s.get("preferencia_precio") == PREFERENCIA_SOLO_MANO_OBRA
                   for s in self._servicios_de_la_solicitud(sesion))

    def _opciones_tras_solicitud(self, sesion: SesionChat) -> list:
        opciones = [{"label": "¿Cuánto saldría todo?", "value": SENTINEL_COSTO_TOTAL}]
        if self._hay_solo_mano_obra(sesion):
            opciones.append({"label": ETIQUETA_MATERIALES, "value": SENTINEL_MATERIALES})
        return opciones + [{"label": "Eso es todo, gracias", "value": SENTINEL_FIN_CONVERSACION}]

    def pregunta_materiales(self, sesion: SesionChat, servicios: Optional[list] = None) -> str:
        """Pregunta que se le hace al asesor RAG cuando el cliente pide los
        materiales (botón o texto). Sin precios: solo la lista típica."""
        servicios = servicios or [s for s in self._servicios_de_la_solicitud(sesion)
                                  if s.get("preferencia_precio") == PREFERENCIA_SOLO_MANO_OBRA] \
            or self._servicios_de_la_solicitud(sesion)
        nombres = ", ".join(f'"{s.get("nombre")}"' for s in servicios if s.get("nombre")) or "la obra"
        return (f"¿Qué materiales se necesitan normalmente para {nombres}? Da una lista corta de los "
                "materiales típicos de ese trabajo, sin precios ni cantidades exactas (las cantidades "
                "se definen en la visita técnica).")

    def _responder_tras_solicitud(self, sesion: SesionChat, mensaje_usuario: str) -> dict:
        """La solicitud ya quedó registrada: el cliente puede seguir
        preguntando (costo total, materiales, cualquier duda) o despedirse.
        Estado "pregunta_rag": el router le pasa `pregunta_rag` al asesor y
        pega `respuesta` (la invitación a seguir) al final."""
        valor = (mensaje_usuario or "").strip()
        algo_mas = "¿Te ayudo con algo más? Si no, ya terminamos."

        def responder(texto, estado="finalizado", **extra):
            opciones = None if sesion.conversacion_cerrada else self._opciones_tras_solicitud(sesion)
            return {"respuesta": texto, "estado": estado, "ficha_proyecto": None, "options": opciones, **extra}

        intencion = clasificar_intencion(valor) if not valor.startswith("__") else None
        if valor == SENTINEL_FIN_CONVERSACION or (intencion and intencion.nombre in ("despedida", "cancelar")) \
                or rv.normalizar(valor) in ("no", "nada", "ninguna", "eso es todo", "no gracias", "listo"):
            sesion.conversacion_cerrada = True
            return responder("¡Con gusto! Gracias por confiar en p8: nuestro equipo te contactará. "
                             "Si más adelante necesitas otra cosa, escribe 'nueva'.")
        sesion.conversacion_cerrada = False
        if valor == SENTINEL_COSTO_TOTAL or (rv.es_pregunta_costo(valor) and self._es_pregunta_general(valor)):
            return responder(self.texto_costo_solicitud(sesion) + "\n\n" + algo_mas)
        if valor == SENTINEL_MATERIALES:
            return responder(algo_mas, estado="pregunta_rag", pregunta_rag=self.pregunta_materiales(sesion),
                             contexto_rag=self.contexto_conversacion(sesion))
        if valor.startswith("__") or (intencion and intencion.nombre in ("iniciar_entrevista", "vacio")):
            return responder("Tu solicitud ya quedó registrada. Si quieres pedir otra cotización, escribe "
                             "'nueva'; si tienes una duda, escríbemela.")
        if intencion and intencion.nombre == "saludo":
            return responder("¡Hola de nuevo! Tu solicitud ya quedó registrada. " + PREGUNTA_DUDAS_FINAL)
        if intencion and intencion.nombre == "faq" and intencion.respuesta_faq:
            return responder(intencion.respuesta_faq + "\n\n" + algo_mas)
        if intencion and intencion.nombre == "off_topic":
            return responder("Soy un asistente especializado en construcción y remodelación de p8, así "
                             "que no puedo ayudarte con ese tema. " + algo_mas)
        pregunta = valor
        if re.search(r"\bmateriales?\b", rv.normalizar(valor)) and self._es_pregunta_general(valor):
            pregunta = self.pregunta_materiales(sesion)  # "¿qué materiales necesito?" -> de SU solicitud
        return responder(algo_mas, estado="pregunta_rag", pregunta_rag=pregunta,
                         contexto_rag=self.contexto_conversacion(sesion))

    @staticmethod
    def _es_pregunta_general(texto: str) -> bool:
        """True si la pregunta no nombra otro servicio o categoría ("¿cuánto
        es todo?", "¿qué materiales necesito?"): se responde sobre la
        solicitud del cliente. "¿Cuánto cuesta el porcelanato?" no lo es."""
        return (catalogo.detectar_categoria_en_texto(texto) is None
                and not idea_cliente.candidatos_por_regla(texto, maximo=1))

    # ------------------------------------------------------------------
    # Pregunta por el costo: SIEMPRE con números del sistema, nunca del LLM
    # ------------------------------------------------------------------
    def texto_costo_solicitud(self, sesion: SesionChat) -> str:
        """Respuesta a "¿cuánto me saldría todo?" con los servicios que el
        cliente eligió. Si faltan las medidas, NO se da un total (no se puede
        calcular) y se explica por qué; si falta el plazo, se aclara que puede
        mover el precio (más personal si es muy rápido). Precios: los mismos
        del árbol (`_rango_elegido_servicio`)."""
        servicios = self._servicios_de_la_solicitud(sesion)
        if not servicios:
            return ("Todavía no hemos elegido ningún servicio, así que aún no tengo un estimado. "
                    "Cuéntame qué quieres hacer y lo calculamos.")
        lineas, total_min, total_max = [], 0, 0
        faltan_medidas = False
        for s in servicios:
            nombre = s.get("nombre", "")
            if s.get("incluido_sin_costo"):
                lineas.append(f"• {nombre}: incluido, sin costo adicional")
                continue
            if self._requiere_area(s) and not s.get("area_o_longitud") and self._tiene_precio_real(s):
                faltan_medidas = True
                tarifa = self._rango_elegido_servicio(s)
                unidad = self._unidad_natural(s.get("unidad_cobro"))
                lineas.append(f"• {nombre}: {rv.formatear_rango_cop(tarifa)} por {unidad} "
                              + ("(el total depende de la cantidad)" if unidad in ("unidad", "mesón")
                                 else "(el total depende de las medidas)")
                              if tarifa else f"• {nombre}: depende de las medidas")
                continue
            rango = self._rango_elegido_servicio(s)
            if rango:
                total_min += rango["min"]
                total_max += rango["max"]
                lineas.append(f"• {nombre}: {rv.formatear_rango_cop(rango)}")
            else:
                lineas.append(f"• {nombre}: se cotiza en la visita técnica")
        pendientes = set(sesion.datos.get("pendientes_visita") or [])
        falta_plazo = "plazo_dias" in pendientes
        faltan_medidas = faltan_medidas or "area_m2" in pendientes and not total_min
        if faltan_medidas:
            que_falta = "las medidas ni el plazo" if falta_plazo else "las medidas"
            cabeza = (f"Por ahora no te puedo dar un estimado del total porque todavía no conocemos "
                      f"{que_falta}: quedaron pendientes para la visita técnica gratuita, y con esos datos "
                      "te damos el precio exacto. Lo que sí tengo:")
        elif total_min:
            cabeza = (f"Con lo que me contaste, el total estimado de tu solicitud es "
                      f"{rv.formatear_rango_cop({'min': total_min, 'max': total_max})}:")
        else:
            # N46 (2f): sin decir que no hay precio; el equipo la cotiza tras la visita.
            cabeza = "El equipo de p8 cotiza tu solicitud tras la visita técnica, que es gratuita:"
        partes = [cabeza, ""] + lineas
        if falta_plazo and not faltan_medidas:
            partes.append("\nEl plazo quedó pendiente: si la obra se necesita muy rápido, puede requerir "
                          "más personal y eso cambia el precio.")
        if total_min or any("$" in linea for linea in lineas):  # N45 (13): sin rango, sin la nota
            partes.append("\n_Precio de referencia; se confirma tras la visita de inspección gratuita._")
        return "\n".join(partes)

    # ------------------------------------------------------------------
    def _monto_mo(self, resultado: dict) -> Optional[dict]:
        """Monto de "solo mano de obra" de ESTE servicio (total si tenía
        área/longitud, tarifa base si no) — independiente de cuál
        preferencia haya elegido el cliente, igual que ya guardaba
        `arbol_resultado` para uso interno del equipo."""
        if resultado.get("area_o_longitud"):
            return resultado.get("precio_total_solo_mano_obra")
        if resultado.get("area_pendiente"):
            return None  # tarifa por m² sin medidas: no es un total
        return resultado.get("precio_solo_mano_obra")

    def _monto_cm(self, resultado: dict) -> Optional[dict]:
        if resultado.get("area_o_longitud"):
            return resultado.get("precio_total_con_materiales")
        if resultado.get("area_pendiente"):
            return None
        return resultado.get("precio_con_materiales")

    def _sumar_rangos(self, rangos: list) -> Optional[dict]:
        rangos = [r for r in rangos if r]
        if not rangos:
            return None
        return {"min": sum(r["min"] for r in rangos), "max": sum(r["max"] for r in rangos)}

    def _tipo_proyecto_de(self, resultado: dict) -> str:
        doc = resultado.get("documento_fuente", "") or ""
        if doc.startswith("Servicios_Remodelacion"):
            return "remodelacion"
        if doc.startswith("Servicios_Construccion"):
            return "obra_nueva"
        return "otro"

    def _generar_ficha_proyecto(self, sesion: SesionChat) -> dict:
        """Consolida lo levantado por el árbol (uno o varios servicios
        acumulados) + Fase 3, lista para persistir vía `ProjectInquiry`
        (ver `apps/portal/models.py`).

        Los campos "unitarios" legacy (`precio_solo_mano_obra`,
        `precio_con_materiales`, `area_o_longitud`) quedan con los datos
        del PRIMER servicio acumulado — comportamiento idéntico a antes
        cuando hay uno solo, y un punto de partida razonable para quien
        todavía los lea así (ej. el pre-llenado de APU, ver
        `apps/apu/views.py`) cuando hay varios. `servicios_detalle` es la
        fuente completa y autoritativa para CUALQUIER cantidad de
        servicios — ver el nuevo campo en el modelo."""
        datos = sesion.datos
        servicios = sesion.servicios_acumulados or (
            [sesion.arbol_resultado] if sesion.arbol_resultado else []
        )
        primero = servicios[0] if servicios else {}

        servicios_detalle = []
        algun_sin_precio = False
        for resultado in servicios:
            sin_precio_este = (
                not resultado.get("incluido_sin_costo")
                and resultado.get("precio_solo_mano_obra") is None
                and resultado.get("precio_con_materiales") is None
            )
            algun_sin_precio = algun_sin_precio or sin_precio_este
            servicios_detalle.append({
                "servicio_id": resultado.get("servicio_id"),
                "nombre": resultado.get("nombre"),
                "categoria": resultado.get("categoria"),
                "unidad_cobro": resultado.get("unidad_cobro"),
                "area_o_longitud": resultado.get("area_o_longitud"),
                "preferencia_precio": resultado.get("preferencia_precio"),
                "roles": resultado.get("roles") or [],
                "incluido_sin_costo": bool(resultado.get("incluido_sin_costo")),
                "precio_solo_mano_obra": resultado.get("precio_solo_mano_obra"),
                "precio_con_materiales": resultado.get("precio_con_materiales"),
                "precio_total_solo_mano_obra": resultado.get("precio_total_solo_mano_obra"),
                "precio_total_con_materiales": resultado.get("precio_total_con_materiales"),
                "cotizacion_tras_visita": sin_precio_este,
                # Trabajo especial (no está en el catálogo): lo que escribió el cliente.
                "personalizado": bool(resultado.get("personalizado")),
                "descripcion_cliente": resultado.get("descripcion_cliente") or "",
                # El cliente no sabía las medidas: se toman en la visita.
                "area_pendiente": bool(resultado.get("area_pendiente")),
            })

        categorias_unicas = []
        roles_unicos = []
        for resultado in servicios:
            cat = resultado.get("categoria")
            if cat and cat not in categorias_unicas:
                categorias_unicas.append(cat)
            for rol in resultado.get("roles") or []:
                if rol not in roles_unicos:
                    roles_unicos.append(rol)

        return {
            "cliente_nombre": datos.get("nombre"),
            "cliente_email": datos.get("email"),
            "cliente_telefono": datos.get("celular"),
            # N31: las notas del conductor (p. ej. una medida sin asignar) van
            # con las observaciones del cliente.
            "observaciones": "\n".join(t for t in [datos.get("observaciones") or ""]
                                       + _notas_del_conductor(sesion) if t),
            # Valor interno de la franja elegida (ver
            # `apps.agenda.disponibilidad.parsear_valor_franja`) o None si
            # la solicitud se cerró sin horario.
            "horario_visita": datos.get(CAMPO_HORARIO_VISITA),
            # ISO 8601 (UTC) del momento en que el cliente tocó "Acepto" en
            # el paso de autorización de datos (Ley 1581 de 2012).
            "autorizacion_datos_fecha": datos.get("autorizacion_datos_fecha"),
            "area_m2": datos.get("area_m2"),
            "plazo_dias": datos.get("plazo_dias"),
            "ubicacion_municipio": datos.get("ubicacion_municipio") or "",
            # Código DANE (DIVIPOLA) y departamento del municipio validado.
            "municipio_codigo": datos.get("municipio_codigo") or "",
            "departamento": datos.get("departamento") or "",
            "ubicacion_zona": datos.get("ubicacion_zona"),
            "direccion": datos.get("direccion") or "",
            # Punto en el mapa (P3): None en el camino escrito.
            "latitud": datos.get("latitud"),
            "longitud": datos.get("longitud"),
            "distancia_km": datos.get("distancia_km"),
            "referencia": datos.get("referencia") or "",
            "fuente_ubicacion": datos.get("fuente_ubicacion") or "",
            "aplica_viaticos": bool(datos.get("aplica_viaticos")),
            "tipo_proyecto": self._tipo_proyecto_de(primero),
            "descripcion": "; ".join(r.get("nombre") or "" for r in servicios),
            "servicio_ids": [r["servicio_id"] for r in servicios if r.get("servicio_id")],
            "categoria_servicio": ", ".join(categorias_unicas)[:60],
            "roles_identificados": roles_unicos,
            "precio_solo_mano_obra": primero.get("precio_solo_mano_obra"),
            "precio_con_materiales": primero.get("precio_con_materiales"),
            "area_o_longitud": primero.get("area_o_longitud"),
            "precio_total_solo_mano_obra": self._sumar_rangos([self._monto_mo(r) for r in servicios]),
            "precio_total_con_materiales": self._sumar_rangos([self._monto_cm(r) for r in servicios]),
            "cotizacion_tras_visita": algun_sin_precio,
            "urgencia_detectada": datos.get("urgencia_detectada") or rv.URGENCIA_NORMAL,
            "servicios_detalle": servicios_detalle,
            # Calificación interna (nunca se le muestra al cliente). El perfil
            # es el INFERIDO de la conversación ("" si no hubo señales).
            "perfil": (sesion.perfil_inferido or {}).get("valor") or datos.get("perfil") or "",
            # Perfil del cliente (otro eje: no cambia puntaje ni precios).
            "perfil_cliente": (sesion.perfil_cliente or {}).get("valor") or pf.POR_DEFINIR,
            "perfil_origen": (sesion.perfil_cliente or {}).get("origen") or "",
            "puntaje": (sesion.calificacion or {}).get("puntaje"),
            "nivel": (sesion.calificacion or {}).get("nivel") or "",
            "desglose": (sesion.calificacion or {}).get("desglose") or {},
        }


def normalizar_simple(texto: str) -> str:
    return (texto or "").strip().lower()
