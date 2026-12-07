# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/caminos/escenarios.py
# -----------------------------------------------------------------------------
# N23 (5.2): la batería de caminos. Cada camino es un dict:
#   id, titulo, mensajes (lo que escribe el cliente; DATOS = la toma de datos
#   completa, VISITA = la primera franja), modelo (lo que devolvería el modelo
#   del conductor en las pruebas, conductor_falso), espera (ver
#   motor_caminos.revisar_final).
# Las afirmaciones comunes (sin pregunta repetida, sin promesas, sin saludo a
# mitad, sin modelo tras el envío) corren en TODOS los turnos.
# Marcadores sin turno: <REVISADA> (el equipo abre la solicitud en el panel).
# La matriz de estados × eventos que cubren está en docs/matriz_caminos.md.
# Agregar un camino: un dict más en CAMINOS (id único). Lo corren
# tests/guiones/caminos/test_caminos.py y «python manage.py probar_caminos».
# =============================================================================
"""Caminos de conversación (N23)."""

from tests.guiones.conductor_falso import act, salida
from tests.guiones.caminos.motor_caminos import DATOS, PASOS_DATOS, VISITA

FIN = "__fin_conversacion__"
REVISADA = "<REVISADA>"

CASA = "Tengo unaa casa de dos pisos y quiero pintarla"
PINTURA = salida("Anoto: casa, 2 pisos. ¡Hola! Entiendo que quieres pintar tu casa de dos pisos. ¿Podrías "
                 "indicarme la medida aproximada en metros cuadrados?", "preguntar_dato", "medida",
                 [act("servicio", "pintura", "pintarla"), act("espacio", "casa", "casa")])
PERSONA = "Quiero hablar con una persona"
SALA = "quiero pintar la sala, son 40 metros cuadrados"
SALA_MODELO = salida("Listo: la pintura de la sala, unos 40 m².", "proponer_cotizacion", "",
                     [act("servicio", "pintar la sala", "pintar la sala"),
                      act("medida", 40, "40 metros cuadrados", unidad="m2")])
TREINTA = "Mide aprox unos 30m2"
TREINTA_MODELO = salida("¡Perfecto, 30 m²! Podemos avanzar con la cotización. ¿Seguimos con la cotización?",
                        "proponer_cotizacion", "", [act("medida", 30, "30m2", unidad="m2")])
# Salidas defectuosas del modelo (el validador debe frenarlas).
PROMETE = salida("¡Claro! Dime la nueva medida y con gusto actualizamos tu cotización.")
SALUDA = salida("¡Hola de nuevo! Claro, cuéntame.")

BASE = {CASA: PINTURA, SALA: SALA_MODELO, TREINTA: TREINTA_MODELO}

# Hasta la solicitud enviada (pintura de la sala, 40 m², con visita).
ENVIADA = [SALA, "Sí, sigamos", DATOS, VISITA]
# Hasta la conversación cerrada.
CERRADA = ENVIADA + [FIN]


def camino(ident: str, titulo: str, mensajes: list, espera: dict, modelo: dict = None) -> dict:
    return {"id": ident, "titulo": titulo, "mensajes": mensajes, "espera": espera, "modelo": {**BASE, **(modelo or {})}}


CAMINOS = [
    # -- La conversación del 6-dic-2026 (sesión 2180), completa -------------
    camino("c01", "Conversación del 6-dic completa (pintura, enchape, precio, cambios tras cerrar)", [
        CASA, "No la sé", "Si, también enchaparla, se puede?", "Listo, ahora, por cuanto me saldría eso?",
        "O sea que todo podría salirme más o menos en cuánto?", TREINTA, "Pero quisiera antes el precio",
        # N31: la medida quedó sin asignar: al avanzar se pregunta otra vez; «no sé» la deja como nota.
        "Sí, sigamos", "no sé", "Sí, sigamos", "Acepto", "Daniela Moncada", "3225044548", "danimon@ejemplo.com", "ubicacion:2.494690,-76.569816",
        "Sí, es correcto", "urbana", "si es zona rural me cobran?", "no", "Confirmar mis datos", VISITA, FIN,
        "Cuanto cuesta un computador?", "Pero necesito que me busques eso", "Puedo cambiar las medidas que te di antes?",
        "55", FIN, "puedo cambiar las medidas?", "120m2"], {
        # N24: con pintura y cerámica en la ficha, «30m2» suelto es ambiguo: se pregunta una vez.
        "contiene": {"Si, también enchaparla, se puede?": "lo agregué a tu solicitud",
                     TREINTA: "¿Esos 30 m² son de la pintura o del enchape de cerámica?",
                     "Pero quisiera antes el precio": "Como te conté",
                     "Sí, sigamos#1": "¿Esos 30 m² son de la pintura o del enchape de cerámica?",
                     "no sé#1": "dejo los 30 m² anotados en tu solicitud",
                     "no": "• Área: por medir en la visita",
                     "Cuanto cuesta un computador?": "no puedo modificarla desde aquí",
                     "55": "no puedo modificarla desde aquí", "120m2": "no puedo modificarla desde aquí"},
        "no_contiene": {"Listo, ahora, por cuanto me saldría eso?": "¿Seguimos con la cotización? ¿Seguimos",
                        "Pero necesito que me busques eso": "Sigo aquí contigo", "55": "Sigo aquí contigo",
                        "120m2": "Sigo aquí contigo"},
        "sin_modelo": ["Cuanto cuesta un computador?", "55", "120m2", "Si, también enchaparla, se puede?", TREINTA],
        "enviada": True, "servicios": ["pintura", "cerámica"], "ficha": ["pintura", "cerámica"], "cambios": 0,
        "observaciones": "Medida indicada por el cliente: 30 m² (sin asignar a un servicio)",
        "area_por_medir": True}),

    # -- Cambiar el área -------------------------------------------------------
    camino("c02", "Cambia el área dos veces antes de enviar", [
        SALA, "mejor son 50 metros", "no, en realidad son 60 m2", "Sí, sigamos", DATOS, VISITA], {
        "enviada": True, "area_m2": 60}, {
        "mejor son 50 metros": salida("Listo, unos 50 m².", "proponer_cotizacion", "",
                                      [act("medida", 50, "50 metros", unidad="m2")]),
        "no, en realidad son 60 m2": salida("Listo, unos 60 m².", "proponer_cotizacion", "",
                                            [act("medida", 60, "60 m2", unidad="m2")])}),
    camino("c03", "Cambia el área después de enviar (reglas, historial)", ENVIADA + [
        "Puedo cambiar las medidas que te di antes?", "55"], {
        "contiene": {"Puedo cambiar las medidas que te di antes?": "nueva medida en m²",
                     "55": "Listo, actualicé el área a 55 m²."},
        "sin_modelo": ["Puedo cambiar las medidas que te di antes?", "55"],
        "area_m2": 55, "cambios": 1, "con_cambios": False}),
    camino("c04", "Cambia el área en un solo mensaje tras enviar", ENVIADA + ["en realidad son 70 m2"], {
        "contiene": {"en realidad son 70 m2": "actualicé el área a 70 m²"}, "area_m2": 70, "cambios": 1}),
    camino("c05", "Cambia el área tras enviar cuando el equipo ya la revisó (nota)", ENVIADA + [
        REVISADA, "quiero cambiar el area a 55 m2"], {
        "contiene": {"quiero cambiar el area a 55 m2": "le dejé al equipo la nueva medida (55 m²)"},
        "area_m2": 40, "cambios": 1, "con_cambios": True,
        "nota": "El cliente indicó después del envío: área 55 m²"}),
    camino("c06", "Cambia el área tras enviar con una medida que no se entiende y luego la dice", ENVIADA + [
        "quiero cambiar las medidas", "como la mitad", "45"], {
        "contiene": {"como la mitad": "No logré leer la medida", "45": "actualicé el área a 45 m²"},
        "area_m2": 45, "cambios": 1}),
    camino("c07", "Pide cambiar las medidas y se arrepiente", ENVIADA + ["quiero cambiar las medidas", "no"], {
        "contiene": {"no": "la medida queda como estaba"}, "area_m2": 40, "cambios": 0}),
    camino("c08", "Cambia el área después de cerrar (rechazo fijo)", CERRADA + [
        "Puedo cambiar las medidas que te di antes?", "55"], {
        "contiene": {"Puedo cambiar las medidas que te di antes?": "no puedo modificarla desde aquí",
                     "55": "escribe «nueva» para crear otra solicitud"},
        "sin_modelo": ["Puedo cambiar las medidas que te di antes?", "55"], "area_m2": 40, "cambios": 0}),

    # -- Otros datos después de enviar -------------------------------------
    camino("c09", "Quiere cambiar el celular tras enviar (lo ajusta el equipo) y deja comentario", ENVIADA + [
        "quiero cambiar mi celular", "Mi nuevo número es 3109998877"], {
        "contiene": {"quiero cambiar mi celular": ["Eso lo ajusta el equipo", "¿Quieres agregar algo para el equipo?"],
                     "Mi nuevo número es 3109998877": "le dejé tu comentario al equipo"},
        "nota": "Mi nuevo número es 3109998877", "cambios": 1}),
    camino("c10", "Quiere cambiar la fecha de la visita tras enviar", ENVIADA + ["puedo cambiar la fecha de la visita?",
                                                                              "no"], {
        "contiene": {"puedo cambiar la fecha de la visita?": "Eso lo ajusta el equipo cuando te contacte"},
        "sin_modelo": ["puedo cambiar la fecha de la visita?"], "cambios": 0}),
    camino("c11", "Quiere cambiar el correo y la dirección tras enviar", ENVIADA + [
        "me equivoqué en el correo, lo puedo corregir?", "no gracias"], {
        "contiene": {"me equivoqué en el correo, lo puedo corregir?": "Eso lo ajusta el equipo"}}),
    camino("c12", "Deja un comentario para el equipo tras enviar", ENVIADA + [
        "quiero agregar un comentario", "Por favor llamen después de las 5 pm"], {
        "contiene": {"quiero agregar un comentario": "escríbeme lo que quieres que sepa el equipo",
                     "Por favor llamen después de las 5 pm": "le dejé tu comentario"},
        "nota": "Por favor llamen después de las 5 pm", "cambios": 1}),

    # -- Después de cerrar -------------------------------------------------
    camino("c13", "Pregunta fuera de alcance después de cerrar", CERRADA + ["Cuanto cuesta un computador?"], {
        "contiene": {"Cuanto cuesta un computador?": "Tu solicitud ya quedó registrada"},
        "no_contiene": {"Cuanto cuesta un computador?": "Hola"}, "sin_modelo": ["Cuanto cuesta un computador?"]}),
    camino("c14", "Insiste fuera de alcance después de cerrar", CERRADA + [
        "Cuanto cuesta un computador?", "Pero necesito que me busques eso"], {
        "contiene": {"Pero necesito que me busques eso": "no puedo modificarla desde aquí"},
        # N24: el texto fijo se repite tal cual, sin «Sigo aquí contigo.».
        "no_contiene": {"Pero necesito que me busques eso": "Sigo aquí contigo"},
        "sin_modelo": ["Pero necesito que me busques eso"]}),
    camino("c15", "Da las gracias después de cerrar", CERRADA + ["gracias"], {
        "no_contiene": {"gracias": "no puedo modificarla"}, "sin_modelo": ["gracias"]}),
    # N30 (Parte 6): «nueva» y el saludo tienen texto fijo.
    camino("c16", "Escribe «nueva» después de cerrar", CERRADA + ["nueva"], {
        "contiene": {"nueva": "Listo, empecemos una nueva solicitud. ¿Qué trabajo tienes en mente?"},
        "no_contiene": {"nueva": "no puedo modificarla"}, "sin_modelo": ["nueva"]}),
    camino("c17", "Saluda después de cerrar", CERRADA + ["hola"], {
        "contiene": {"hola": "¡Hola! Tu solicitud ya quedó registrada. Si necesitas otra cosa, escribe «nueva»"},
        "sin_modelo": ["hola"]}),
    # N30 (Parte 4e): tras el envío, el mismo total (antes: el texto fijo de cerrada).
    camino("c18", "Pregunta el precio después de cerrar", CERRADA + ["cuanto me va a costar?"], {
        "contiene": {"cuanto me va a costar?": "Con 40 m², serían aproximadamente"},
        "no_contiene": {"cuanto me va a costar?": ["se cotiza en la visita", "exterior"]},
        "sin_modelo": ["cuanto me va a costar?"]}),

    # -- Después de enviar, sin cerrar: el flujo de siempre ------------------
    camino("c19", "Pregunta fuera de alcance tras enviar (sin cerrar)", ENVIADA + ["Cuanto cuesta un computador?"], {
        "sin_modelo": ["Cuanto cuesta un computador?"]}),
    camino("c20", "Se despide tras enviar", ENVIADA + ["eso es todo, gracias"], {
        "sin_modelo": ["eso es todo, gracias"], "no_contiene": {"eso es todo, gracias": "no puedo modificarla"}}),
    camino("c21", "Pregunta por la visita tras enviar", ENVIADA + ["¿para cuándo queda la visita?"], {
        "sin_modelo": ["¿para cuándo queda la visita?"]}),
    camino("c22", "Pregunta por materiales tras enviar", ENVIADA + ["ustedes ponen los materiales?"], {
        "sin_modelo": ["ustedes ponen los materiales?"]}),

    # -- Varios servicios ------------------------------------------------------
    camino("c23", "Agrega un segundo servicio («sí, también enchaparla»)", [
        CASA, "No la sé", "Si, también enchaparla, se puede?", "Sí, sigamos", "no sé", "Sí, sigamos", DATOS,
        VISITA], {
        "contiene": {"Si, también enchaparla, se puede?": "lo agregué a tu solicitud",
                     "no": "• Área: por medir en la visita"},
        "sin_modelo": ["Si, también enchaparla, se puede?"],
        "ficha": ["pintura", "cerámica"], "servicios": ["pintura", "cerámica"], "enviada": True,
        "canonicos": ["pintura", "familia:ceramica"], "area_por_medir": True}),
    camino("c24", "Agrega con «además quiero…» un servicio del catálogo", [
        SALA, "además quiero pintar la fachada", "Sí, sigamos", "no sé", "Sí, sigamos", DATOS, VISITA], {
        # N30: por el id canónico, no por la redacción del modelo («pintar la sala»).
        "canonicos": ["pintura_interior", "pintura_exterior"], "servicios": ["fachada"], "enviada": True}),
    camino("c25", "Agrega un servicio que no está en el catálogo (texto libre)", [
        SALA, "y también quiero instalar una piscina", "Sí, sigamos", DATOS, VISITA], {
        "contiene": {"y también quiero instalar una piscina": "lo revisamos en la visita técnica"},
        "ficha": ["instalar una piscina"], "servicios": ["por definir en la visita"], "enviada": True}),
    camino("c26", "Agrega dos servicios más", [
        SALA, "también el piso", "además una pérgola de madera", "Sí, sigamos", "no sé", "Sí, sigamos", "no sé",
        "Sí, sigamos", DATOS, VISITA], {
        "ficha": ["pérgola"], "canonicos": ["pintura_interior", "familia:pisos", "madera pergola"],
        "enviada": True,
        # N31 (Parte 4): el tercer desvío del consentimiento, corto y sin «Sigo aquí contigo».
        "contiene": {"no sé#2": "Para continuar necesito tu autorización"},
        "no_contiene": {"no sé#2": ["Sigo aquí contigo", "Política de privacidad"],
                        "Sí, sigamos#3": "Sigo aquí contigo"}}),
    camino("c27", "Repite un servicio que ya está (no se duplica)", [SALA, "también pintar la sala"], {
        "contiene": {"también pintar la sala": "Eso ya lo tengo anotado"},
        "canonicos": ["pintura_interior"], "sin_modelo": ["también pintar la sala"]}),
    camino("c28", "Precio con dos servicios: dice qué cubre la referencia", [
        CASA, "también quiero instalar una piscina", "cuanto cuesta?"], {
        "contiene": {"cuanto cuesta?": ["Como referencia", "se cotiza aparte en la visita"]}}),

    # -- Precio y rango ------------------------------------------------------
    camino("c29", "Precio con la medida conocida: el total", [SALA, "cuanto me saldría?"], {
        "contiene": {"cuanto me saldría?": ["Con 40 m², serían aproximadamente", "visita técnica"]},
        "sin_modelo": ["cuanto me saldría?"]}),
    camino("c30", "Pide el precio dos veces: la segunda, el resumen en una frase", [
        SALA, "cuanto me saldría?", "y en cuánto queda todo?"], {
        "contiene": {"y en cuánto queda todo?": "Como te conté"}}),
    camino("c31", "Precio sin medida: la referencia por variante", [CASA, "cuanto cuesta?"], {
        "contiene": {"cuanto cuesta?": ["a una mano", "a dos manos"]}}),
    camino("c32", "Precio en mayúsculas y con errores", [CASA, "KUANTO VALE ESO?", "por cuanto me saldria"], {
        "no_contiene": {"por cuanto me saldria": "Hola"}}),

    # -- Toma de datos -------------------------------------------------------
    camino("c33", "Se niega al consentimiento", [SALA, "Sí, sigamos", "No acepto"], {
        "enviada": False, "sin_solicitud": True}),
    camino("c34", "No tiene correo", [SALA, "Sí, sigamos", "Acepto", "Ana Prueba", "3001112233", "no tengo correo",
                                       "ubicacion:2.4448,-76.6147", "Sí, es correcto", "Urbana", "no",
                                       "Confirmar mis datos", VISITA], {"enviada": True}),
    camino("c35", "No tiene celular", [SALA, "Sí, sigamos", "Acepto", "Ana Prueba", "no tengo celular"], {
        "enviada": False}),
    camino("c36", "Pide una persona en medio de los datos", [SALA, "Sí, sigamos", "Acepto", "Ana Prueba",
                                                             "quiero hablar con una persona"], {"enviada": False}),

    # -- Repeticiones y formas de escribir -------------------------------------
    camino("c37", "Repite el mismo mensaje tres veces", [SALA, "cuanto me saldría?", "cuanto me saldría?",
                                                         "cuanto me saldría?"], {}),
    camino("c38", "Mensajes en mayúsculas", ["QUIERO PINTAR LA SALA, SON 40 METROS CUADRADOS", "SÍ, SIGAMOS"], {},
           {"QUIERO PINTAR LA SALA, SON 40 METROS CUADRADOS": SALA_MODELO}),
    camino("c39", "Mensajes con errores de ortografía", ["kiero pintar la sala son 40 metros", "cuanto bale?"], {},
           {"kiero pintar la sala son 40 metros": SALA_MODELO}),

    # -- El validador frena al modelo ----------------------------------------
    camino("c40", "El modelo promete actualizar la cotización: se frena", [SALA, "puedo cambiar la medida?"], {
        "no_contiene": {"puedo cambiar la medida?": "actualizamos tu cotización"}},
           {"puedo cambiar la medida?": [PROMETE, PROMETE]}),
    camino("c41", "El modelo saluda a mitad: se quita el saludo", [SALA, "una pregunta"], {
        "no_contiene": {"una pregunta": "Hola"}}, {"una pregunta": SALUDA}),
    camino("c42", "«nueva» después de enviar sin cerrar empieza otra conversación", ENVIADA + ["nueva"], {
        "sin_modelo": ["nueva"]}),
    camino("c43", "Despedida y luego cambio de celular (cerrada: texto fijo)", CERRADA + ["quiero cambiar mi celular"], {
        "contiene": {"quiero cambiar mi celular": "Tu solicitud ya quedó registrada"}}),

    # -- Más celdas de la matriz (docs/matriz_caminos.md) --------------------
    camino("c44", "Precio de algo fuera del catálogo con la medida conocida (no da el total de la ficha)", [
        SALA, "Cuanto cuesta un computador?"], {
        "no_contiene": {"Cuanto cuesta un computador?": ["serían aproximadamente", "Como referencia"]}},
           {"Cuanto cuesta un computador?": [PROMETE, PROMETE]}),
    camino("c45", "Pregunta el precio tras enviar (flujo de siempre, sin el modelo)", ENVIADA + [
        "cuanto me saldría todo más o menos?"], {"sin_modelo": ["cuanto me saldría todo más o menos?"]}),
    camino("c46", "Pide una persona tras enviar", ENVIADA + ["quiero hablar con una persona"], {
        "sin_modelo": ["quiero hablar con una persona"]}),
    camino("c47", "Saluda tras enviar (sin cerrar)", ENVIADA + ["hola"], {"sin_modelo": ["hola"]}),
    camino("c48", "Agrega un servicio tras enviar (nota para el equipo)", ENVIADA + [
        "también quiero pintar la fachada"], {
        "contiene": {"también quiero pintar la fachada": "le dejé al equipo que también quieres «pintar la fachada»"},
        "sin_modelo": ["también quiero pintar la fachada"], "nota": "También quiere: pintar la fachada",
        "cambios": 1}),
    camino("c49", "Pide una persona después de cerrar (texto fijo)", CERRADA + ["quiero hablar con una persona"], {
        "contiene": {"quiero hablar con una persona": "el equipo lo ajusta cuando te contacte"},
        "sin_modelo": ["quiero hablar con una persona"]}),
    camino("c50", "Agrega un servicio después de cerrar (texto fijo)", CERRADA + ["también quiero pintar la fachada"], {
        "contiene": {"también quiero pintar la fachada": "Tu solicitud ya quedó registrada"}, "cambios": 0}),
    camino("c51", "Repite el mismo comentario tres veces tras enviar", ENVIADA + [
        "quiero agregar un comentario", "Llamen en la tarde", "Llamen en la tarde", "Llamen en la tarde"], {
        "sin_modelo": ["Llamen en la tarde#2", "Llamen en la tarde#3"]}),
    camino("c52", "Despedida en la toma de datos", [SALA, "Sí, sigamos", "Acepto", "chao, ya no quiero seguir"], {
        "enviada": False}),
    camino("c53", "Pregunta fuera de alcance en la toma de datos", [SALA, "Sí, sigamos", "Acepto", "Ana Prueba",
                                                                    "¿y ustedes venden celulares?"], {"enviada": False}),

    # -- N24: medida suelta con varios trabajos por m² -----------------------
    camino("c54", "Medida suelta con dos trabajos: pregunta una vez y el botón la asigna", [
        CASA, "No la sé", "Si, también enchaparla, se puede?", TREINTA, "La pintura", "cuanto me saldría?"], {
        "contiene": {TREINTA: "¿Esos 30 m² son de la pintura o del enchape de cerámica?",
                     "La pintura": "Listo, anoté 30 m² para la pintura.",
                     "cuanto me saldría?": "Para la pintura, con 30 m², serían aproximadamente"},
        "sin_modelo": [TREINTA, "La pintura"]}),
    camino("c55", "Medida suelta con dos trabajos: responde escribiendo el nombre", [
        CASA, "No la sé", "Si, también enchaparla, se puede?", TREINTA, "es de la cerámica"], {
        "contiene": {"es de la cerámica": "anoté 30 m² para el enchape de cerámica"}}),
    camino("c56", "La pregunta era de un trabajo concreto: se asigna sin preguntar", [
        SALA, "también quiero enchapar el baño", "Sí, sigamos", "son 12 metros cuadrados"], {
        "no_contiene": {"son 12 metros cuadrados": "¿Esos"},
        "contiene": {"son 12 metros cuadrados": "anoté 12 m² para"},
        # N30: «Sí, sigamos» ya inició los datos; la medida dada después se anota igual.
        "medidas": {"pintura_interior": 40, "familia:ceramica": 12}}),
    camino("c57", "No se repite la pregunta de la medida ambigua", [
        CASA, "No la sé", "Si, también enchaparla, se puede?", TREINTA, "no sé, tú dime",
        "son 20 metros cuadrados"], {
        "no_contiene": {"son 20 metros cuadrados": "¿Esos"}}),
    camino("c58", "Un solo trabajo: la medida suelta se asigna como siempre", [CASA, TREINTA], {
        "no_contiene": {TREINTA: "¿Esos"}}),

    # -- N24: las celdas que estaban «implementadas sin prueba» ---------------
    # recogiendo_solicitud
    camino("c59", "Datos: corregir el nombre en el resumen", [
        SALA, "Sí, sigamos"] + list(PASOS_DATOS[:-1]) + ["Corregir un dato", "Nombre: Ana Prueba", "Ana Pérez"], {
        "contiene": {"Corregir un dato": "¿Qué dato quieres corregir?",
                     "Nombre: Ana Prueba": "¿cuál es tu nombre completo?",
                     "Ana Pérez": "Nombre: Ana Pérez"},
        "no_contiene": {"Ana Pérez": "Nombre: Ana Prueba"}}),
    camino("c60", "Datos: pregunta el precio y se retoma el paso", [
        SALA, "Sí, sigamos", "Acepto", "cuanto me va a costar?"], {
        "contiene": {"cuanto me va a costar?": "¿cuál es tu nombre completo?"}}),
    # N29: el saludo lo responde una regla: «¡Hola de nuevo! Seguimos con tu solicitud: » + el paso.
    camino("c61", "Datos: un saludo no reinicia, se retoma el paso", [SALA, "Sí, sigamos", "Acepto", "hola"], {
        "contiene": {"hola": ["¡Hola de nuevo! Seguimos con tu solicitud:", "¿cuál es tu nombre completo?"]},
        "sin_modelo": ["hola"]}),
    camino("c62", "Datos: repite «no entiendo»: guarda de molestia y no se pierde el paso", [
        SALA, "Sí, sigamos", "Acepto", "no entiendo", "no entiendo", "no entiendo"], {
        "contiene": {"no entiendo#1": "¿cuál es tu nombre completo?",
                     "no entiendo#2": "hablar con una persona"},
        # N29: con el modelo real la redacción varía («¿Me dices tu nombre completo?»):
        # basta con que la pregunta final vuelva a pedir el nombre completo.
        "pregunta_con": {"no entiendo#3": "nombre completo"}}),
    # contacto_con_persona
    camino("c63", "Contacto: corrige el nombre cuando se pide el celular", [
        PERSONA, "Que me contacten", "Acepto", "Ana Prueba", "perdón, mi nombre es Ana Pérez", "3001112233"], {
        # N26: la corrección se confirma y se vuelve a pedir el celular (antes: «10 dígitos»).
        "contiene": {"perdón, mi nombre es Ana Pérez": "Listo, corregí tu nombre: Ana Pérez.",
                     "3001112233": "te va a contactar al +573001112233"},
        "sin_modelo": ["perdón, mi nombre es Ana Pérez"]}),
    camino("c64", "Contacto: pregunta el precio de un trabajo", [PERSONA, "cuanto cuesta pintar una casa?"], {
        "contiene": {"cuanto cuesta pintar una casa?": "visita técnica gratuita"},
        "sin_modelo": ["cuanto cuesta pintar una casa?"]}),
    camino("c65", "Contacto: pregunta fuera de alcance", [PERSONA, "cuanto cuesta un computador?"], {
        "contiene": {"cuanto cuesta un computador?": "con ese tema no puedo ayudarte"},  # N26
        "no_contiene": {"cuanto cuesta un computador?": ["$", "El valor depende"]},
        "sin_modelo": ["cuanto cuesta un computador?"]}),
    camino("c66", "Contacto: un saludo no reabre pasos", [PERSONA, "hola"], {
        "contiene": {"hola": "cuéntame qué trabajo tienes en mente"},
        "sin_modelo": ["hola"]}),
    camino("c67", "Contacto: repite la petición: sube un escalón y luego reformula", [PERSONA, PERSONA, PERSONA], {
        "contiene": {PERSONA + "#2": "¿Me autorizas?", PERSONA + "#3": "en eso estamos"}}),
    camino("c68", "Contacto: agrega un servicio", [SALA, PERSONA, "Que me contacten", "también quiero pintar la fachada"], {
        # N29: después de agregarlo se vuelve a pedir la autorización del contacto (no «¿Seguimos…?»).
        "contiene": {"también quiero pintar la fachada": ["lo agregué a tu solicitud", "¿me autorizas"]},
        "no_contiene": {"también quiero pintar la fachada": "¿Seguimos con la cotización?"},
        "ficha": ["pintura", "exterior"]}),
    camino("c69", "Contacto: no acepta el tratamiento de datos", [PERSONA, "Que me contacten", "No acepto"], {
        "contiene": {"No acepto": "no guardo nada"},
        "sin_solicitud": True}),
    camino("c70", "Contacto: dice que no tiene celular", [
        PERSONA, "Que me contacten", "Acepto", "Ana Prueba", "no tengo celular"], {
        "contiene": {"no tengo celular": "10 dígitos"},
        "sin_solicitud": True}),

    # -- N30: servicios, medida, avanzar y precio por reglas -------------------
    camino("c71", "Precio con mayúsculas y errores («KUANTO VALE»)", [CASA, "KUANTO VALE ESO?", "por cuanto me saldria"], {
        "contiene": {"KUANTO VALE ESO?": ["Como referencia", "exterior", "a dos manos"]},
        "sin_modelo": ["KUANTO VALE ESO?", "por cuanto me saldria"], "canonicos": ["pintura"]}),
    camino("c72", "«cuanto bale» con la sala de 40 metros: total sin exterior", [
        "kiero pintar la sala son 40 metros", "cuanto bale?"], {
        "contiene": {"cuanto bale?": "Con 40 m², serían aproximadamente"},
        "no_contiene": {"cuanto bale?": "exterior"},
        "sin_modelo": ["cuanto bale?"], "medidas": {"pintura_interior": 40}}),
    camino("c73", "Fachada: solo la variante exterior", ["quiero pintar la fachada", "cuanto cuesta?"], {
        "contiene": {"cuanto cuesta?": "exterior"},
        "no_contiene": {"cuanto cuesta?": ["a una mano", "a tres manos"]},
        "sin_modelo": ["cuanto cuesta?"], "canonicos": ["pintura_exterior"]}),
    camino("c74", "Pintura interior y exterior: una referencia combinada", [
        SALA, "además quiero pintar la fachada", "en cuánto me queda todo?"], {
        "contiene": {"en cuánto me queda todo?": "serían aproximadamente"},
        "sin_modelo": ["en cuánto me queda todo?"],
        "canonicos": ["pintura_interior", "pintura_exterior"]}),
    camino("c75", "«dale, sigamos» sin medida: los datos con el área por medir en la visita", [
        CASA, "dale, sigamos"], {
        "contiene": {"dale, sigamos": "datos personales"},
        "sin_modelo": ["dale, sigamos"]},
        {CASA: salida("Anoto: casa, 2 pisos. ¿En cuántos días te gustaría que terminemos?", "preguntar_dato",
                      "plazo")}),
    camino("c76", "El modelo pregunta otra cosa con los mínimos: la regla pone «¿Seguimos?»", [SALA, "Sí, sigamos"], {
        "pregunta_con": {SALA: "seguimos con la cotizacion"}, "contiene": {"Sí, sigamos": "datos personales"}},
        {SALA: salida("¿En cuántos días te gustaría que terminemos?", "preguntar_dato", "plazo",
                      [act("servicio", "pintar la sala", "pintar la sala"),
                       act("medida", {"valor": 40, "unidad": "m2"}, "40 metros cuadrados")])}),
    camino("c77", "«No la sé» a la medida: referencia una vez y «¿Seguimos?»", [CASA, "No la sé"], {
        "contiene": {"No la sé": ["Como referencia", "¿Seguimos con la cotización?"]},
        "sin_modelo": ["No la sé"]}),
    camino("c78", "Corrige la medida con número antes de enviar", [SALA, "mejor son 50 metros"], {
        "contiene": {"mejor son 50 metros": "Listo, actualicé el área a 50 m²."},
        "no_contiene": {"mejor son 50 metros": "Eso ya lo tengo anotado"},
        "sin_modelo": ["mejor son 50 metros"], "medidas": {"pintura_interior": 50}}),
    camino("c79", "Pide cambiar la medida sin número", [SALA, "¿puedo cambiar la medida?", "60"], {
        "contiene": {"¿puedo cambiar la medida?": "¿Cuál es la nueva medida en m²?",
                     "60": "Listo, actualicé el área a 60 m²."},
        "sin_modelo": ["¿puedo cambiar la medida?", "60"], "medidas": {"pintura_interior": 60}}),
    camino("c80", "Quita un servicio con confirmación", [
        SALA, "también quiero enchapar el baño", "mejor no quiero enchapar", "Sí, quitarlo"], {
        "contiene": {"mejor no quiero enchapar": "¿Quito el enchape de cerámica de tu solicitud?",
                     "Sí, quitarlo": "Listo, quité el enchape de cerámica de tu solicitud."},
        "sin_modelo": ["mejor no quiero enchapar", "Sí, quitarlo"], "canonicos": ["pintura_interior"]}),
    camino("c81", "Dos servicios con su medida en la misma frase (no se heredan)", [
        "quiero pintar la sala de 40 m2 y enchapar el baño, 12 m²"], {
        "medidas": {"pintura_interior": 40, "familia:ceramica": 12}}),
    camino("c82", "Datos: sin celular ni correo, se pide al menos uno", [
        SALA, "Sí, sigamos", "Acepto", "Ana Prueba", "no tengo celular", "no tengo correo", "3001112233"], {
        "contiene": {"no tengo celular": "Listo, sin celular.",
                     "no tengo correo": "Sin un teléfono o un correo el equipo no puede contactarte",
                     "3001112233": "mapa"}}),
    camino("c83", "Tras enviar sin cerrar: el precio con la misma referencia", ENVIADA + [
        "cuanto me saldría todo más o menos?"], {
        "contiene": {"cuanto me saldría todo más o menos?": "Con 40 m², serían aproximadamente"},
        "no_contiene": {"cuanto me saldría todo más o menos?": "se cotiza en la visita"},
        "sin_modelo": ["cuanto me saldría todo más o menos?"]}),
]
