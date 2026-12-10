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
# - Textos fijos de las reglas del conductor (N14: políticas sin respaldo,
#   materiales, precio sin medidas, persona, despedidas, motivos de rechazo).
# - N32: PRECIO_EN_DATOS_SIN_CIFRAS, MOLESTIA_PRIMERA / MOLESTIA_TERCERA /
#   MOLESTIA_INSISTE (guarda de molestia en la toma de datos) y
#   FUERA_DE_ALCANCE_TRAS_ENVIO (fuera de tema tras enviar o cerrar).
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
# N14: el barrio o la ciudad NO se preguntan (se anotan solo si el cliente los
# dice; el punto exacto se marca en el mapa en la toma de datos).
CAMPOS_PREGUNTABLES = ("servicio", "cantidad", "medida", "plazo", "espacio")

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
# N45 (9): «Seguir con mis datos» tras un proyecto grande o institucional.
SENT_SEGUIR_DATOS = "__n45_seguir_datos__"
PREGUNTA_SEGUIR = "¿Seguimos con la cotización?"
# N45: la misma oferta con otra redacción, cuando la anterior ya terminó en PREGUNTA_SEGUIR
# (conductor_memoria.siguiente): nunca la misma pregunta dos veces seguidas.
PREGUNTA_SEGUIR_OTRA = "¿Te parece si seguimos con la cotización?"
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
# Segundo desvío seguido en un paso cerrado (sin pregunta: no se repite).
POR_AHORA_CORTO = {
    "consentimiento": "Para seguir, toca «Acepto» o «No acepto».",
    "ubicacion": "Para seguir, marca el punto en el mapa y toca «Confirmar punto», o toca «No puedo usar el mapa».",
    "municipio": "Para seguir, confirma si la ubicación del punto es correcta.",
}
# N31 (Parte 4): tercer desvío seguido en el consentimiento (y los impares
# siguientes; los pares, POR_AHORA_CORTO): corto, sin repetir el párrafo.
CONSENTIMIENTO_INSISTE = ("Para continuar necesito tu autorización: toca «Acepto» o «No acepto». Si prefieres "
                          "no darla, puedes escribirnos por WhatsApp.")
# N31 (Parte 1): la medida que el cliente no asignó a ningún trabajo.
# N39: el texto que pidió el dueño (va a observaciones y se ve en el panel).
NOTA_MEDIDA_SIN_ASIGNAR = "El cliente mencionó unos {m2} m² sin precisar a qué servicio pertenecen"
# N39: «no sé» a la primera pregunta de cuál trabajo es la medida.
MEDIDA_NOTA_CORTA = "Dejo los {m2} m² anotados en tu solicitud para que el equipo los revise en la visita."
TE_ENTIENDO = "Te entiendo."  # N31 (Parte 3): si al modelo solo le quedaba la pregunta
MEDIDA_COMO_NOTA = "Listo, dejo los {m2} m² anotados en tu solicitud para que el equipo los revise en la visita."
# N14, punto 7: sin «Si prefieres, una persona…» (sonaba a oferta de rutina).
OFRECE_PERSONA = "Si lo necesitas, puedes hablar con una persona del equipo: toca el botón de abajo."
# Una oferta de persona (botón) como máximo cada VENTANA_PERSONA turnos y
# nunca en dos mensajes seguidos (N14, punto 7).
VENTANA_PERSONA = 5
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
RED_MODELO_CAIDO = "Disculpa, tuve un problema para responderte. ¿Me lo escribes de nuevo en un momento?"
DUDAS_SIN_MODELO = "Sobre lo que me preguntaste antes, una persona del equipo te lo responde al contactarte."

# ---------------------------------------------------------------------------
# N14: políticas de la empresa (conductor_politicas) y textos por motivo
# ---------------------------------------------------------------------------
# Sin entrada aprobada que lo respalde, la respuesta a un tema de política
# comercial (materiales, pagos, anticipos, garantía, plazos, cobertura,
# horarios, descuentos, licencias o trámites) es esta, sin afirmar ni negar.
# N51 (B2): sin «Eso lo define el equipo…» (sonaba a comodín en el piloto).
POLITICA_SEGURA = ("Ese punto queda por escrito en la cotización, después de la visita técnica; no quiero "
                   "darte un dato que no esté confirmado.")
# Dato de p8 (las dos modalidades de cotización): confirmado por el
# desarrollador con 02_Politicas_y_Condiciones_P8.txt (sección 2) y la entrada
# aprobada «materiales» de conocimiento_p8.json; PENDIENTE DE CONFIRMAR CON EL
# DUEÑO (docs/modo_conductor.md, «Hoja de validación del dueño»).
RESPUESTA_MATERIALES = ("En p8 puedes elegir cómo cotizamos: solo mano de obra, o mano de obra más materiales. "
                        "Si es solo mano de obra, el precio no incluye los materiales. En la visita técnica "
                        "definimos contigo cuál conviene y queda detallado en la cotización.")
# N44 (5d): lugares, años, obras, garantías, pagos, días de visita o viabilidad del presupuesto.
CONFIRMA_EL_EQUIPO = "Eso te lo confirma el equipo de p8 cuando revise tu solicitud."
DATO_SIN_CONFIRMAR = "Ese detalle lo confirma el equipo de p8; prefiero no darte un dato que no esté confirmado."
YA_ANOTADO = "Eso ya lo tengo anotado. Cuéntame si quieres agregar algo más de tu proyecto."
# N45 (4a): respaldos según la situación (conductor_memoria.texto_de_respaldo).
NO_TE_ENTENDI = "No te entendí bien."
CELULAR_REVISADO = "Lo revisé de nuevo."
LO_CONFIRMA_EL_EQUIPO = "Eso te lo confirma el equipo de p8."
# N30: servicios, medida y cierre por reglas.
CONFIRMA_QUITAR = "¿Quito {servicio} de tu solicitud?"
SENT_QUITAR_SI = "__quitar_servicio_si__"
SENT_QUITAR_NO = "__quitar_servicio_no__"
BOTONES_QUITAR = ({"label": "Sí, quitarlo", "value": SENT_QUITAR_SI},
                  {"label": "No, dejarlo", "value": SENT_QUITAR_NO})
SERVICIO_QUITADO = "Listo, quité {servicio} de tu solicitud."
SERVICIO_SE_QUEDA = "Listo, {servicio} sigue en tu solicitud."
SIN_SERVICIOS = "¿Qué trabajo tienes en mente?"
MEDIDA_ACTUALIZADA = "Listo, actualicé el área a {m2} m²."
PIDE_NUEVA_MEDIDA = "¿Cuál es la nueva medida en m²?"
MEDIDA_EN_LA_VISITA = "Si no tienes la medida, la tomamos en la visita técnica."
YA_ANOTADO_CORTO = "Eso ya lo tengo anotado."
NUEVA_SOLICITUD = "Listo, empecemos una nueva solicitud. ¿Qué trabajo tienes en mente?"
SALUDO_TRAS_ENVIO = ("¡Hola! Tu solicitud ya quedó registrada. Si necesitas otra cosa, escribe «nueva»; si quieres "
                     "ajustar algo, el equipo lo hace cuando te contacte.")

# Precio sin medidas (o sin datos suficientes): respuesta guiada y dos botones.
SENT_SEGUIR_COTIZACION = "__precio_seguir_cotizacion__"
SENT_PERSONA_PRECIO = "__precio_hablar_persona__"
PRECIO_GUIADO = ("El valor depende de las medidas y del estado de la obra, por eso lo definimos en la visita "
                 "técnica, que es gratuita. ¿Cómo quieres seguir?")
BOTONES_PRECIO = ({"label": "Seguir con la cotización", "value": SENT_SEGUIR_COTIZACION},
                  {"label": "Hablar con una persona", "value": SENT_PERSONA_PRECIO})

# Persona (camino del precio, conductor_persona): consentimiento corto, nombre,
# teléfono y correo (basta uno de los dos) y la sugerencia de seguir.
SENT_PERSONA_ACEPTO = "__persona_acepto__"
SENT_PERSONA_NO_ACEPTO = "__persona_no_acepto__"
SENT_PERSONA_NO_SEGUIR = "__persona_no_seguir__"
PERSONA_PIDE_NOMBRE = "¿Cuál es tu nombre?"
PERSONA_PIDE_TELEFONO = "Gracias, {nombre}. ¿A qué celular te pueden llamar? Si no tienes, escribe «no tengo»."
PERSONA_PIDE_CORREO = "¿Y tu correo? Si no tienes, escribe «no tengo»."
# N45 (6): sin celular ni correo: reintentar el celular o una persona.
SENT_REINTENTAR_CELULAR = "__n45_reintentar_celular__"
ETIQUETA_REINTENTAR_CELULAR = "Escribir mi celular"
ETIQUETA_HABLAR_PERSONA = "Hablar con una persona"
PIDE_CELULAR_DE_NUEVO = "Listo. ¿Cuál es tu número de celular? Escríbelo con sus 10 dígitos, por ejemplo 3001234567."
PERSONA_PIDE_UNO = ("Sin un teléfono o un correo el equipo no puede contactarte. Escríbeme tu celular o tu "
                    "correo, el que prefieras.")
PERSONA_NO_ACEPTA = "Entendido, no guardo ningún dato. Si cambias de opinión, aquí estoy."
PERSONA_LISTO = ("Listo, {nombre}. Una persona del equipo de p8 te va a contactar. Si quieres, podemos seguir "
                 "con la cotización para adelantar la visita técnica. ¿Seguimos?")
BOTONES_PERSONA_SEGUIR = ({"label": "Sí, sigamos", "value": SENT_SEGUIR_SI},
                          {"label": "No, gracias", "value": SENT_PERSONA_NO_SEGUIR})
PERSONA_SIN_SEGUIR = "Listo. El equipo se pondrá en contacto contigo."
PREGUNTA_FINALIZAR = "¿Tienes alguna otra pregunta o ya finalizamos?"
SIGUE_PREGUNTANDO = "Claro, cuéntame."

# Correo o teléfono no obligatorios (basta uno de los dos).
SIN_CORREO = "Listo, sin correo. "
SIN_TELEFONO = "Listo, sin celular. "
# N48 (6a): no quiere dar el celular: para qué se pide y seguir con el correo.
CELULAR_PARA_QUE = ("El celular lo pedimos solo para coordinar la visita técnica; no lo usamos para publicidad. "
                    "Si prefieres, seguimos solo con tu correo.")

# Visita: respuesta desde el estado de la solicitud.
VISITA_CON_FECHA = "Tu visita técnica quedó para el {fecha}. El equipo te contactará para confirmarla."
VISITA_POR_COORDINAR = ("Tu visita está por coordinar: el equipo se pondrá en contacto contigo para acordar el "
                        "día.")
VISITA_SIN_SOLICITUD = "Todavía no hemos agendado la visita: el día se elige al final de la solicitud."

# Despedidas (N14, punto 8). {nombre} con coma delante si se sabe.
DESPEDIDA_SOLO_PREGUNTO = "Con gusto. Si más adelante necesitas algo, aquí estoy."
DESPEDIDA_SIN_ENVIAR = ("Con gusto{nombre}. Lo que me diste queda guardado; tu solicitud todavía no se ha "
                        "enviado y, cuando quieras retomarla, me escribes.")
DESPEDIDA_ENVIADA_FECHA = "¡Gracias{nombre}! Tu solicitud ya está registrada y tu visita quedó para el {fecha}."
DESPEDIDA_ENVIADA_SIN_FECHA = ("¡Gracias{nombre}! Tu solicitud ya está registrada; el equipo se pondrá en "
                               "contacto contigo para acordar la visita.")
DESPEDIDA_PERSONA = "¡Gracias{nombre}! El equipo se pondrá en contacto contigo."

# El nombre en las respuestas del modelo: escribe {nombre} y el código lo
# reemplaza (el nombre real nunca sale hacia el modelo). Como máximo en una de
# cada USO_NOMBRE respuestas.
MARCA_NOMBRE = "{nombre}"
USO_NOMBRE = 3

# N23 (2.6): respaldo dirigido cuando el modelo falla y el cliente preguntó algo
# fuera de alcance (texto fijo).
# N29: saludo con un paso pendiente en la fase de datos (regla, sin modelo).
SALUDO_EN_DATOS = "¡Hola de nuevo! Seguimos con tu solicitud: "
# N46b (4): saludo a mitad de la conversación del proyecto (regla, sin modelo);
# va seguido de la pregunta del paso actual.
SALUDO_EN_PROYECTO = "¡Hola de nuevo!"
# N29: «también…» en el contacto con una persona, con el trabajo ya en la ficha.
YA_ANOTADO_CONTACTO = "Eso ya lo tengo anotado en tu solicitud: {servicio}."
# N26: la versión corta, sin la pregunta final, va en la fase de datos seguida
# de la pregunta pendiente del paso.
FUERA_DE_ALCANCE_CORTO = ("En p8 nos dedicamos a la construcción y la remodelación, así que con ese tema no "
                          "puedo ayudarte.")
FUERA_DE_ALCANCE = (FUERA_DE_ALCANCE_CORTO + " ¿Tienes alguna duda sobre nuestros servicios, precios, cobertura o "
                    "quieres iniciar una cotización?")

# N32 (Parte 2): precio en la toma de datos sin rango del catálogo (sin
# cifras ni pregunta: después va la pregunta del paso).
PRECIO_EN_DATOS_SIN_CIFRAS = ("El valor depende de las medidas y del estado de la obra; lo definimos en la visita "
                              "técnica, que es gratuita.")
# N32 (Parte 3): guarda de molestia en la toma de datos («no entiendo»
# repetido), por reglas y antes del modelo. Siempre va seguida de la pregunta
# del paso.
MOLESTIA_PRIMERA = "Perdona si no fui claro."
# Las pares desde la 4.ª (no puede empezar por «Si prefieres» / «Si quieres»:
# la guarda de la persona la movería al final, sin la pregunta).
MOLESTIA_INSISTE = "Si te queda más fácil, una persona del equipo puede contactarte: toca el botón de abajo."
MOLESTIA_TERCERA = ("Veo que no te estoy entendiendo y no quiero hacerte perder tiempo. ¿Prefieres que una "
                    "persona del equipo te contacte?")
# N32 (Parte 4): fuera de tema después del envío y después del cierre.
FUERA_DE_ALCANCE_TRAS_ENVIO = (FUERA_DE_ALCANCE_CORTO + " Tu solicitud ya está registrada; si necesitas algo sobre "
                                                         "ella, dime.")

# N36 (Parte 4): «no quiero usar esa medida»: se quita y el área queda por medir.
MEDIDA_DESCARTADA = "Listo, no uso esa medida."
# N43 (B): el modelo prometió un plazo, un contacto, la agenda o retomar: el
# texto fijo de las reglas (sin plazos).
PROCESO_SIN_ENVIAR = ("Cuando envíes tu solicitud, el equipo de p8 la revisa y se pone en contacto contigo para "
                      "coordinar la visita técnica.")
PROCESO_ENVIADA = ("Tu solicitud ya está enviada: el equipo de p8 se pondrá en contacto contigo para coordinar la "
                   "visita técnica.")
# N43 (A): el cliente retira la medida que dio («no sé las medidas la verdad»).
MEDIDA_RETIRADA = "Listo: el área de {trabajos} queda por medir en la visita técnica."
# N36 (Parte 7): los m² dichos dentro de la pregunta de precio solo sirven para
# ese cálculo; la solicitud no cambia.
MEDIDA_SUPUESTA_ENVIADA = "Lo calculé con los {m2} m² que me dijiste; tu solicitud sigue con la medida que enviaste."
MEDIDA_SUPUESTA = "Lo calculé con los {m2} m² que me dijiste; si quieres que quede esa medida en tu solicitud, dime «son {m2} m²»."
# N36 (Parte 2): la respuesta del modelo nombró obras o rasgos sin anclaje y no
# hay respuesta de la base de conocimiento para la pregunta.
SIN_ANCLAJE = "Eso lo define el equipo en la visita técnica."
# N44 (6): el celular que no pasa, con la razón concreta (lo dicen las reglas).
EJEMPLO_CELULAR = "Por ejemplo 3001234567 o +57 300 123 4567."
CELULAR_DIGITOS = ("El número que me diste ({numero}) tiene {n} dígitos; un celular en Colombia tiene 10. "
                   "¿Me lo escribes completo? " + EJEMPLO_CELULAR)
CELULAR_NO_ES_CELULAR = ("El número que me diste ({numero}) no es un celular de Colombia: empiezan por 3. "
                         "¿Me lo escribes de nuevo? " + EJEMPLO_CELULAR)
CELULAR_EXTRANJERO = ("Ese número tiene el indicativo +{indicativo}, de otro país. Por ahora solo puedo registrar "
                      "celulares de Colombia (" + EJEMPLO_CELULAR[:-1].replace("Por ejemplo", "por ejemplo")
                      + "). Si no tienes uno, puedes hablar con una persona del equipo.")
CELULAR_TERCER_INTENTO = ("El número no me está pasando. Sigamos con tu correo como contacto; si prefieres, "
                          "también puedes hablar con una persona del equipo.")
# N44 (4): una pregunta o un reclamo en un paso de texto libre: para qué es el
# dato (y luego la pregunta del paso). Nunca se guarda como dato.
PARA_QUE_DEL_PASO = {
    "nombre": "Te pido tu nombre solo para que el equipo sepa con quién habla cuando te contacte.",
    "direccion": "La dirección es para que el equipo pueda llegar el día de la visita técnica.",
    "referencia": "La referencia le ayuda al equipo a encontrar el lugar el día de la visita.",
    "municipio": "El municipio nos dice dónde sería la visita técnica.",
}
