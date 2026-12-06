# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/conductor_config.py
# -----------------------------------------------------------------------------
# CONFIGURACIÓN DEL MODO CONDUCTOR (docs/modo_conductor.md, «Reparto»). El
# modelo conduce la conversación del PROYECTO; las reglas conducen la FASE DE
# DATOS (consentimiento → nombre → teléfono → correo → mapa → resumen →
# confirmación → envío). Todo lo que se ajusta a mano está aquí:
# - CAMPOS_SIN_PREGUNTAS: pasos «cerrados» de la fase de datos. Una pregunta
#   o queja en ellos recibe una respuesta fija («apenas confirmemos tus
#   datos») y la duda se atiende con el modelo tras confirmar el resumen. El
#   resto de pasos son «abiertos»: responde el modelo y el paso se retoma UNA
#   vez.
# - ACCIONES_POR_MODO: lo que el modelo puede devolver en cada modo (va en el
#   mensaje de sistema, en la entrada y en la corrección del reintento).
# - CAMPOS_PREGUNTABLES: lo único que el modelo pregunta (datos del proyecto).
# - ORDEN_DATOS: orden de la toma de datos en modo conductor
#   (ConversationManager._campos_contacto_efectivos).
# - Textos fijos de las reglas del conductor.
# Probar: python manage.py test apps.chatbot.test_conductor --parallel 1
# =============================================================================
"""Constantes del modo conductor (un solo lugar)."""

# Pasos de la fase de datos sin preguntas: respuesta fija y el paso se retoma.
# Nombres: consentimiento, nombre, telefono, correo, ubicacion (el mapa y la
# confirmación del municipio del punto), zona, direccion, referencia,
# resumen, horario. Los que no estén aquí son «abiertos».
CAMPOS_SIN_PREGUNTAS = ("consentimiento", "ubicacion")

# Acciones del modelo.
RESPONDER = "responder"
PREGUNTAR_DATO = "preguntar_dato"
OFRECER_PERSONA = "ofrecer_persona"
CERRAR = "cerrar"
PROPONER_COTIZACION = "proponer_cotizacion"
ACCIONES = (RESPONDER, PREGUNTAR_DATO, OFRECER_PERSONA, CERRAR, PROPONER_COTIZACION)

# Datos del proyecto que el modelo puede preguntar con preguntar_dato.
CAMPOS_PREGUNTABLES = ("servicio", "cantidad", "medida", "ubicacion", "plazo", "espacio")

# Por modo (conductor_modos) y en la fase de datos: fuera de ella el modelo
# conduce; en la fase de datos solo responde (el paso lo retoma la regla).
FASE_DATOS = "fase_datos"
ACCIONES_POR_MODO = {
    "explorando": ACCIONES,
    "recogiendo_solicitud": ACCIONES,
    "contacto_con_persona": (RESPONDER, CERRAR),
    "solicitud_enviada": (RESPONDER, OFRECER_PERSONA, CERRAR),
    "cerrada": (RESPONDER, CERRAR),
    FASE_DATOS: (RESPONDER, OFRECER_PERSONA, CERRAR),
}


def acciones_permitidas(modo: str, en_fase_datos: bool = False) -> tuple:
    return ACCIONES_POR_MODO[FASE_DATOS] if en_fase_datos else ACCIONES_POR_MODO.get(modo, ACCIONES)


# Orden de la toma de datos (campos de ConversationManager.CAMPOS_CONTACTO).
# El consentimiento va antes, en su propio paso. Área, plazo y detalles son
# datos del proyecto: los recoge el modelo y pasan a la solicitud al aceptar.
ORDEN_DATOS = ("nombre", "celular", "email", "ubicacion", "ubicacion_municipio", "ubicacion_zona", "direccion",
               "referencia", "horario_visita")

# Paso de la fase de datos -> nombre corto (CAMPOS_SIN_PREGUNTAS usa estos).
PASO_DE_CAMPO = {
    "nombre": "nombre", "celular": "telefono", "email": "correo", "ubicacion": "ubicacion",
    "ubicacion_municipio": "municipio", "ubicacion_zona": "zona", "direccion": "direccion",
    "referencia": "referencia", "horario_visita": "horario",
}

# «¿Seguimos con la cotización?» (regla).
SENT_SEGUIR_SI = "__seguir_cotizacion_si__"
SENT_SEGUIR_NO = "__seguir_cotizacion_no__"
PREGUNTA_SEGUIR = "¿Seguimos con la cotización?"
BOTONES_SEGUIR = ({"label": "Sí, sigamos", "value": SENT_SEGUIR_SI},
                  {"label": "Todavía no", "value": SENT_SEGUIR_NO})
TEXTO_TODAVIA_NO = ("Listo, sin afán. Sigo aquí para lo que quieras preguntar; cuando quieras seguir con la "
                    "cotización, me dices.")
INICIO_DATOS = "¡Perfecto! "

# Pasos cerrados: respuesta fija y cálida; el paso se retoma.
DUDA_DESPUES = "Con gusto te respondo esa duda apenas confirmemos tus datos."
QUEJA_PASO = "Te entiendo, y disculpa la molestia."
RETOMA_CONSENTIMIENTO = ("¿Autorizas el tratamiento de tus datos personales para registrar tu solicitud? "
                         "Toca «Acepto» o «No acepto».")
POR_AHORA = {
    "consentimiento": "Por ahora, ¿autorizas el tratamiento de tus datos personales para registrar tu solicitud? "
                      "Toca «Acepto» o «No acepto».",
    "ubicacion": "Por ahora, marca en el mapa el punto exacto de la obra y toca «Confirmar punto».",
}
POR_AHORA_MUNICIPIO = "Por ahora, confirma si la ubicación del punto es correcta."
OFRECE_PERSONA = "Si prefieres, una persona del equipo te contacta: toca el botón de abajo."
RETOMA_RESUMEN = "¿Confirmas tus datos? Toca «Confirmar mis datos» o dime qué quieres corregir."
SALIDA_EN_DATOS = ("Entendido, lo dejamos aquí. Tu solicitud todavía no se ha enviado; cuando quieras retomarla, "
                   "escríbeme.")
RETOMA_HORARIO = "Cuando quieras, elige el día y la hora de tu visita en el menú de abajo."

# Aviso, una sola vez, cuando el cliente dice el barrio, la ciudad o una
# referencia antes de tiempo.
AVISO_MAPA = "Más adelante te pediré marcar el punto exacto en el mapa."

# Red de seguridad: el modelo falló tras el reintento. Sin manejadores que
# interpreten el texto libre; a la segunda seguida, una persona.
RED_SEGURIDAD = "Disculpa, no te entendí bien, ¿me lo cuentas de otra forma?"
RED_SEGURIDAD_SALUDO = "¡Hola! Cuéntame qué te gustaría arreglar, remodelar o construir."
RED_SEGURIDAD_PERSONA = "Disculpa, se me está dificultando entenderte. " + OFRECE_PERSONA
DUDAS_SIN_MODELO = "Sobre lo que me preguntaste antes, una persona del equipo te lo responde al contactarte."
