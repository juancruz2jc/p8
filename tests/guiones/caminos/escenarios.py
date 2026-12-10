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
# N32: afirmaciones nuevas en c25 (sin m² heredados), c60 (precio por reglas),
# c62 (escalera de molestia), c19 y c13 (fuera de tema tras enviar / cerrar),
# c10 y c11 (nota «El cliente pidió corregir») y c49 (WhatsApp tras cerrar).
# N33: la línea Área de c25 y c26. N34: c62 con el texto fijo solo y «sí».
# N36: c84–c92, las tres conversaciones del recorrido del 7-dic-2026 y las
# variantes de la frase inicial; el modelo simulado devuelve los textos
# inventados (obras y rasgos) y las afirmaciones van por servicios canónicos,
# medidas y ausencia de esas frases, no por la redacción del modelo.
# Agregar un camino: un dict más en CAMINOS (id único). Lo corren
# tests/guiones/caminos/test_caminos.py y «python manage.py probar_caminos».
# =============================================================================
"""Caminos de conversación (N23)."""

from tests.guiones.conductor_falso import act, salida
from tests.guiones.caminos.motor_caminos import DATOS, PASOS_DATOS, VISITA
from tests.guiones.caminos.motor_caminos import CELULAR as CELULAR_N44
from tests.guiones.caminos.motor_caminos import CORREO as CORREO_N44
from tests.guiones.caminos.motor_caminos import NOMBRE as NOMBRE_N44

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

# N36: el recorrido del 7-dic-2026.
CASA_PE = "Tengo una casa de dos pisos, la quiero pintar y enchapar"
CASA_PE_MODELO = salida("Anoto: casa, 2 pisos. ¿Cuántos metros cuadrados necesitas pintar y enchapar?",
                        "preguntar_dato", "medida")
SOLO_PE = "Solo la quiero pintar y enchapar"
TIPOS = "Que tipos de enchape tienen o como funciona eso?"
INVENTA_OBRAS = salida("Perfecto, con 30 m² podemos incluir la demolición, el refuerzo de la estructura, los "
                       "trabajos eléctricos y la fontanería de tu casa.")
INVENTA_RASGOS = salida("Manejamos enchapes de diferentes texturas y colores; tenemos una gran variedad para que "
                        "elijas.")
INVENTADO = ["demolición", "estructura", "eléctric", "fontanería", "textura", "colores"]
MESONES_REJAS = "Quiero poner unos mesones y unas rejas a mi casa, lo hacen?"
COSTO = "¿Cuánto saldría todo?"
ENVIADA_PE = [CASA_PE, "30m2", SOLO_PE, "Sí, sigamos", DATOS, VISITA]

# N37: la conversación del recorrido del 7-dic-2026 (casa, pintura 30 m²,
# enchape sin medida) y las salidas reales del modelo que se descartan.
N37_INICIO = ["Tengo una casa, la quiero pintar y enchapar", "30m2"]
N37_ALTA = "Tambien quiero ponerle un mesón y unas rejas a mi casa"
N37_REJAS = "Las rejas se cotizan en la visita técnica, según el diseño y la medida."
MODELO_N37 = {"Eso es de pintura, quiero saber de las rejas": salida("Entiendo que buscas información sobre las rejas."),
              "El enchape solamente a cómo está?": salida("Entiendo, el enchape está en su estado actual."),
              "y las rejas?": salida("¿Cuánto mide la zona donde quieres colocar las rejas?")}
MODELO_PE = {CASA_PE: CASA_PE_MODELO, "30m2": INVENTA_OBRAS, TIPOS: INVENTA_RASGOS,
             # La pregunta de los metros que hizo el modelo real (de los dos trabajos).
             "Tengo una casa y la quiero pintar y enchaparla": CASA_PE_MODELO,
             "la quiero pintar y enchapar": CASA_PE_MODELO}

# N39: lo que dijo el modelo real en c94 t1 (la pregunta de los metros de los
# dos trabajos): «30m2» queda ambiguo como en la batería con el modelo real.
MODELO_N39 = {N37_INICIO[0]: salida("¿Cuántos metros cuadrados quieres pintar y enchapar?", "preguntar_dato",
                                    "medida")}
AMBIGUA_30 = "¿Esos 30 m² son de la pintura o del enchape de cerámica?"
# La re-pregunta alterna «¿Esos 30 m² son…?» / «Y los 30 m² que me dijiste, ¿son…?» (I2).
# N40: el modelo real respondió solo «¿Seguimos con la cotización?» a las rejas.
REJAS_N40 = "Tengo en mente poner unas rejas tambien"
MODELO_N40 = {**MODELO_N39, REJAS_N40: salida("¿Seguimos con la cotización?", "proponer_cotizacion")}

# N43: la batería 15:52 (modelo real) y la conversación manual de las 16:00.
RETIRA_N43 = "El area no es de 30m2, no sé las medidas la verdad"
NO_SE_N43 = "Vale, antes de la cotización, la verdad no sé las medidas"
CONTACTO_N43 = "¿Cuándo se contactarían conmigo?"
# c84 t1: el modelo anotó «dos pisos» como cantidad (el enchape dejaba de medirse en m²).
MODELO_N43_CANTIDAD = {CASA_PE: salida("Anoto: casa, 2 pisos. ¡Qué gusto que quieras darle vida a tu casa! "
                                       "¿Seguimos con la cotización?", "proponer_cotizacion", "",
                                       [act("cantidad", 2, "dos pisos")])}
# c100 t1: la pregunta nombra los dos trabajos con una coma pegada («el enchape,»).
MODELO_N43_PREGUNTA = {N37_INICIO[0]: salida("¡Qué gusto saludarte! Para ayudarte con la pintura y el enchape, "
                                             "¿cuántos metros cuadrados tienes aproximadamente?", "preguntar_dato",
                                             "medida")}
# 16:00: lo que respondió el modelo real a «¿Cuándo…?» y a «Ya es todo».
MODELO_N43_PROMESAS = {SALA: SALA_MODELO,
                       CONTACTO_N43: salida("Te contactaremos en breve para coordinar la visita; pronto recibirás "
                                            "un mensaje con la fecha y hora."),
                       "Ya es todo": salida("¡Hasta pronto! Aquí queda todo como lo dejaste; si vuelves a escribir, "
                                            "retomamos justo donde quedamos.")}
REPREGUNTA_30_OTRA ="30 m² que me dijiste, ¿son de la pintura o del enchape de cerámica?"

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
        # N31: la medida quedó sin asignar. N39 (tope estricto): se preguntó en
        # «Mide aprox…» y otra vez al cerrar «Pero quisiera antes el precio»;
        # el «Sí, sigamos» siguiente ya la deja como nota y pasa a los datos.
        "Sí, sigamos", "no sé", "Sí, sigamos", "Acepto", "Daniela Moncada", "3225044548", "danimon@ejemplo.com", "ubicacion:2.494690,-76.569816",
        "Sí, es correcto", "urbana", "si es zona rural me cobran?", "no", "Confirmar mis datos", VISITA, FIN,
        "Cuanto cuesta un computador?", "Pero necesito que me busques eso", "Puedo cambiar las medidas que te di antes?",
        "55", FIN, "puedo cambiar las medidas?", "120m2"], {
        # N24: con pintura y cerámica en la ficha, «30m2» suelto es ambiguo: se pregunta una vez.
        "contiene": {"Si, también enchaparla, se puede?": "lo agregué a tu solicitud",
                     TREINTA: "¿Esos 30 m² son de la pintura o del enchape de cerámica?",
                     "Pero quisiera antes el precio": "Como te conté",
                     "Pero quisiera antes el precio": "30 m² que me dijiste, ¿son de la pintura o del enchape",
                     "Sí, sigamos#1": ["dejo los 30 m² anotados en tu solicitud", "datos personales"],
                     # N39: el resumen dice la medida que el cliente mencionó (coherente con la nota).
                     "no": "• Área: por medir en la visita (el cliente mencionó unos 30 m²)",
                     # N32 (Parte 4b): fuera de tema tras el cierre: el texto de fuera de tema.
                     "Cuanto cuesta un computador?": "Tu solicitud ya está registrada; si necesitas algo sobre ella",
                     "55": "no puedo modificarla desde aquí", "120m2": "no puedo modificarla desde aquí"},
        "no_contiene": {"Listo, ahora, por cuanto me saldría eso?": "¿Seguimos con la cotización? ¿Seguimos",
                        "Sí, sigamos#1": "¿Esos 30 m²", "no sé#1": "30 m²",
                        "Pero necesito que me busques eso": "Sigo aquí contigo", "55": "Sigo aquí contigo",
                        "120m2": "Sigo aquí contigo"},
        "sin_modelo": ["Cuanto cuesta un computador?", "55", "120m2", "Si, también enchaparla, se puede?", TREINTA],
        "enviada": True, "servicios": ["pintura", "cerámica"], "ficha": ["pintura", "cerámica"], "cambios": 0,
        "observaciones": "El cliente mencionó unos 30 m² sin precisar a qué servicio pertenecen",  # N39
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
        # N32 (Parte 5): la petición de corregir el celular también queda como nota.
        "nota": "Mi nuevo número es 3109998877", "cambios": 2, "con_cambios": True}),
    camino("c10", "Quiere cambiar la fecha de la visita tras enviar", ENVIADA + ["puedo cambiar la fecha de la visita?",
                                                                              "no"], {
        "contiene": {"puedo cambiar la fecha de la visita?": "Eso lo ajusta el equipo cuando te contacte"},
        # N32 (Parte 5): la nota queda aunque después diga «no».
        "sin_modelo": ["puedo cambiar la fecha de la visita?"], "cambios": 1, "con_cambios": True,
        "nota": "El cliente pidió corregir: fecha de la visita"}),
    camino("c11", "Quiere cambiar el correo y la dirección tras enviar", ENVIADA + [
        "me equivoqué en el correo, lo puedo corregir?", "no gracias"], {
        "contiene": {"me equivoqué en el correo, lo puedo corregir?": "Eso lo ajusta el equipo"},
        # N32 (Parte 5): la nota queda aunque después diga «no gracias».
        "nota": "El cliente pidió corregir: correo", "cambios": 1, "con_cambios": True}),
    camino("c12", "Deja un comentario para el equipo tras enviar", ENVIADA + [
        "quiero agregar un comentario", "Por favor llamen después de las 5 pm"], {
        "contiene": {"quiero agregar un comentario": "escríbeme lo que quieres que sepa el equipo",
                     "Por favor llamen después de las 5 pm": "le dejé tu comentario"},
        "nota": "Por favor llamen después de las 5 pm", "cambios": 1}),

    # -- Después de cerrar -------------------------------------------------
    camino("c13", "Pregunta fuera de alcance después de cerrar", CERRADA + ["Cuanto cuesta un computador?"], {
        # N32 (Parte 4b): el texto de fuera de tema (el de c65, adaptado).
        "contiene": {"Cuanto cuesta un computador?": ["con ese tema no puedo ayudarte", "Tu solicitud ya está registrada; si necesitas algo sobre ella, dime."]},
        "no_contiene": {"Cuanto cuesta un computador?": ["Hola", "No te preocupes"]},
        "sin_modelo": ["Cuanto cuesta un computador?"]}),
    camino("c14", "Insiste fuera de alcance después de cerrar", CERRADA + [
        "Cuanto cuesta un computador?", "Pero necesito que me busques eso"], {
        "contiene": {"Cuanto cuesta un computador?": "con ese tema no puedo ayudarte",  # N32
                     "Pero necesito que me busques eso": "no puedo modificarla desde aquí"},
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
        # N32 (Parte 4a): el texto de fuera de tema de las reglas, nunca «No te preocupes.».
        "contiene": {"Cuanto cuesta un computador?": ["con ese tema no puedo ayudarte", "Tu solicitud ya está registrada; si necesitas algo sobre ella, dime."]},
        "no_contiene": {"Cuanto cuesta un computador?": ["No te preocupes", "se cotiza en la visita"]},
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
        "contiene": {"y también quiero instalar una piscina": "lo revisamos en la visita técnica",
                     # N32 (Parte 1): el servicio libre no hereda los 40 m² de la pintura.
                     # N33 (Parte 3): la línea Área sin el paréntesis.
                     "no": ["Instalar una piscina (por definir en la visita)",
                            "• Área: 40 m²; por medir en la visita para Instalar una piscina\n"]},
        "no_contiene": {"no": "piscina de unos"},
        "ficha": ["instalar una piscina"], "servicios": ["por definir en la visita"], "enviada": True}),
    camino("c26", "Agrega dos servicios más", [
        SALA, "también el piso", "además una pérgola de madera", "Sí, sigamos", "no sé", "Sí, sigamos", "no sé",
        "Sí, sigamos", DATOS, VISITA], {
        "ficha": ["pérgola"], "canonicos": ["pintura_interior", "familia:pisos", "madera pergola"],
        "enviada": True,
        # N31 (Parte 4): el tercer desvío del consentimiento, corto y sin «Sigo aquí contigo».
        "contiene": {"no sé#2": "Para continuar necesito tu autorización",
                     # N33 (Parte 3): «y» entre los trabajos por medir, sin el paréntesis.
                     "no": "• Área: 40 m²; por medir en la visita para Piso y Una pérgola de madera\n"},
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
        # N47 (1c): el total ya salió con la medida: aquí «Como te conté, con 40 m²…».
        "contiene": {"cuanto me saldría?": ["40 m², serían aproximadamente", "visita técnica"]},
        "sin_modelo": ["cuanto me saldría?"]}),
    camino("c30", "Pide el precio dos veces: la segunda, el resumen en una frase", [
        SALA, "cuanto me saldría?", "y en cuánto queda todo?"], {
        # N47: la tercera vez, «Es lo mismo que te dije: …» (nunca el mismo texto).
        "contiene": {"y en cuánto queda todo?": "40 m², serían aproximadamente"},
        "no_contiene": {"y en cuánto queda todo?": "Como te conté"}}),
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
        # N32 (Parte 4b): el WhatsApp, como en el rechazo del consentimiento.
        "contiene": {"quiero hablar con una persona": ["Si quieres hablar ya con una persona", "WhatsApp"]},
        "no_contiene": {"quiero hablar con una persona": "no puedo modificarla"},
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
    # N47 (4): «Si, también enchaparla» ahora pregunta la medida del enchape (la
    # medida siguiente ya no queda suelta): la ambigua sale de «pintar y enchapar».
    camino("c54", "Medida suelta con dos trabajos: pregunta una vez y el botón la asigna", N37_INICIO + [
        "La pintura", "cuanto me saldría?"], {
        "contiene": {"30m2": "¿Esos 30 m² son de la pintura o del enchape de cerámica?",
                     "La pintura": "Listo, anoté 30 m² para la pintura.",
                     "cuanto me saldría?": "con 30 m², serían aproximadamente"},
        "sin_modelo": ["30m2", "La pintura"]}, MODELO_N39),
    camino("c55", "Medida suelta con dos trabajos: responde escribiendo el nombre", N37_INICIO + [
        "es de la cerámica"], {
        "contiene": {"es de la cerámica": "anoté 30 m² para el enchape de cerámica"}}, MODELO_N39),
    camino("c56", "La pregunta era de un trabajo concreto: se asigna sin preguntar", [
        SALA, "también quiero enchapar el baño", "Sí, sigamos", "son 12 metros cuadrados"], {
        "no_contiene": {"son 12 metros cuadrados": "¿Esos"},
        "contiene": {"son 12 metros cuadrados": "anoté 12 m² para"},
        # N30: «Sí, sigamos» ya inició los datos; la medida dada después se anota igual.
        "medidas": {"pintura_interior": 40, "familia:ceramica": 12}}),
    # N39 (decisión del dueño): los 20 m² son una medida nueva (la de 30 m² se
    # cerró con «no sé»): se pregunta de cuál son, sin volver a los 30 m²; los
    # 30 m² siguen como nota y el nombre de un servicio recibe los 20 m².
    camino("c57", "Medida nueva tras cerrar la ambigua con «no sé»: se pregunta solo por la nueva", N37_INICIO + [
        "no sé, tú dime", "son 20 metros cuadrados", "de la pintura"], {
        "contiene": {"son 20 metros cuadrados": "¿Esos 20 m² son de la pintura o del enchape de cerámica?",
                     "de la pintura": "anoté 20 m² para la pintura"},
        "no_contiene": {"son 20 metros cuadrados": "30 m²"},
        "notas_ficha": ["El cliente mencionó unos 30 m² sin precisar a qué servicio pertenecen"],
        "medidas": {"pintura": 20}}, MODELO_N39),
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
        # N32 (Parte 2): el precio lo arman las reglas (sin modelo) y se retoma el paso.
        "contiene": {"cuanto me va a costar?": ["$", "Con 40 m², serían aproximadamente"]},
        "no_contiene": {"cuanto me va a costar?": ["exterior", "espacio"]},
        "pregunta_con": {"cuanto me va a costar?": "nombre completo"},
        "sin_modelo": ["cuanto me va a costar?"]}),
    # N29: el saludo lo responde una regla: «¡Hola de nuevo! Seguimos con tu solicitud: » + el paso.
    camino("c61", "Datos: un saludo no reinicia, se retoma el paso", [SALA, "Sí, sigamos", "Acepto", "hola"], {
        "contiene": {"hola": ["¡Hola de nuevo! Seguimos con tu solicitud:", "¿cuál es tu nombre completo?"]},
        "sin_modelo": ["hola"]}),
    camino("c62", "Datos: repite «no entiendo»: guarda de molestia, texto fijo y «sí» lleva al contacto", [
        SALA, "Sí, sigamos", "Acepto", "no entiendo", "no entiendo", "no entiendo", "sí"], {
        "contiene": {"no entiendo#1": "¿cuál es tu nombre completo?",
                     "no entiendo#2": "hablar con una persona",
                     # N34: la tercera, el texto fijo SOLO (sin la pregunta del paso).
                     "no entiendo#3": "Veo que no te estoy entendiendo y no quiero hacerte perder tiempo.",
                     # N34: «sí» en el turno siguiente: el contacto con una persona, sin repetir el consentimiento.
                     "sí": "¿Cuál es tu nombre y apellido?"},
        "no_contiene": {"no entiendo#1": "Lo siento, no entiendo", "no entiendo#2": "Lo siento, no entiendo",
                        "no entiendo#3": ["Lo siento, no entiendo", "nombre completo"],
                        "sí": ["Autorizas", "Acepto"]},
        "pregunta_con": {"no entiendo#1": "nombre completo", "no entiendo#2": "nombre completo"},
        "modo": {"sí": "contacto_con_persona"},
        # N32: la guarda de molestia va por reglas, antes del modelo (N34: también el «sí»).
        "sin_modelo": ["no entiendo#1", "no entiendo#2", "no entiendo#3", "sí"]}),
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
        # N47 (1c): el total ya salió al dar la medida: al preguntar, su resumen.
        "contiene": {"cuanto bale?": "40 m², serían aproximadamente"},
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
    # -- N36: el recorrido del 7-dic-2026 ------------------------------------
    camino("c84", "Conv. 1: 30m2 tras pintar y enchapar, «solo pintar y enchapar», tipos de enchape", [
        CASA_PE, "30m2", SOLO_PE, TIPOS], {
        "contiene": {"30m2": "¿Esos 30 m² son de la pintura o del enchape de cerámica?",
                     SOLO_PE: "anoté 30 m² para la pintura y el enchape de cerámica",
                     TIPOS: "visita técnica"},
        "no_contiene": {"30m2": INVENTADO, SOLO_PE: INVENTADO + ["Eso ya lo tengo anotado"],
                        TIPOS: INVENTADO + ["Eso ya lo tengo anotado"]},
        "sin_modelo": ["30m2", SOLO_PE, TIPOS],
        "canonicos": ["familia:ceramica", "pintura"], "medidas": {"pintura": 30, "familia:ceramica": 30}}, MODELO_PE),
    camino("c85", "Conv. 1 hasta enviar: el área no queda «por medir» ni colgada de la casa", ENVIADA_PE, {
        "no_contiene": {"no": "por medir"}, "enviada": True, "area_por_medir": False,
        "canonicos": ["familia:ceramica", "pintura"], "medidas": {"pintura": 30, "familia:ceramica": 30}}, MODELO_PE),
    camino("c86", "Conv. 2: «¿Cuánto saldría todo?» tres veces tras enviar, siempre completo", ENVIADA_PE + [
        COSTO, COSTO, COSTO], {
        "contiene": {f"{COSTO}#{n}": ["Para la pintura, con 30 m²", "Para la cerámica, con 30 m²"] for n in (1, 2, 3)},
        "no_contiene": {f"{COSTO}#{n}": ["no tiene un precio automático", "Sigo aquí contigo: toca"]
                        for n in (1, 2, 3)},
        "sin_modelo": [f"{COSTO}#{n}" for n in (1, 2, 3)]}, MODELO_PE),
    camino("c87", "Conv. 3: «nueva», mesones y rejas, precio sin medida, «no la sé», «no uses esa medida»",
           ENVIADA_PE + ["nueva", MESONES_REJAS, "Quisiera antes saber el precio", "Ah no, pero la medida no la sé",
                         "No, no quiero usar esa medida"], {
        "contiene": {MESONES_REJAS: ["Mesón:", "Rejas y portones:"],
                     "Quisiera antes saber el precio": "por mesón",  # N46: como el 04
                     "Ah no, pero la medida no la sé": "en la visita",
                     "No, no quiero usar esa medida": "en la visita"},
        "no_contiene": {MESONES_REJAS: ["Eso ya lo tengo anotado", "30 m²"],
                        "Quisiera antes saber el precio": "30 m²",
                        "Ah no, pero la medida no la sé": ["30 m²", "no uso esa medida"],
                        "No, no quiero usar esa medida": ["30 m²", "¿Seguimos…?"]},
        "sin_modelo": [MESONES_REJAS, "Quisiera antes saber el precio", "Ah no, pero la medida no la sé",
                       "No, no quiero usar esa medida"],
        "ficha": ["Mesón", "rejas"]}, MODELO_PE),
    camino("c88", "Variante: «pintar y enchaparla» + 30m2 + «de todo»", [
        "Tengo una casa y la quiero pintar y enchaparla", "30m2", "de todo"], {
        "contiene": {"30m2": "¿Esos 30 m² son de"},
        "canonicos": ["familia:ceramica", "pintura"], "medidas": {"pintura": 30, "familia:ceramica": 30}}, MODELO_PE),
    camino("c89", "Variante: «la quiero pintar y enchapar» + 30m2 + «en total»", [
        "la quiero pintar y enchapar", "30m2", "en total"], {
        "contiene": {"30m2": "¿Esos 30 m² son de"},
        "canonicos": ["familia:ceramica", "pintura"], "medidas": {"pintura": 30, "familia:ceramica": 30}}, MODELO_PE),
    camino("c90", "Variante: «quiero enchapar y pintar» con los m² en la misma frase", [
        "quiero enchapar y pintar mi casa, unos 30m2", "de todo"], {
        "contiene": {"quiero enchapar y pintar mi casa, unos 30m2": "¿Esos 30 m² son de"},
        "canonicos": ["familia:ceramica", "pintura"], "medidas": {"pintura": 30, "familia:ceramica": 30}}),
    camino("c91", "La medida antes de los servicios queda pendiente y se ubica", [
        "son unos 30m2", "quiero pintar y enchapar mi casa", "Solo la quiero pintar y enchapar"], {
        "contiene": {"son unos 30m2": "¿Qué trabajo quieres hacer en esa área?",
                     "quiero pintar y enchapar mi casa": "¿Esos 30 m² son de"},
        "canonicos": ["familia:ceramica", "pintura"], "medidas": {"pintura": 30, "familia:ceramica": 30}}),
    camino("c92", "Tras enviar: los m² de la pregunta de precio dan el total y no se guardan", ENVIADA_PE + [
        "¿cuánto saldría si fueran 50 m2?"], {
        "contiene": {"¿cuánto saldría si fueran 50 m2?": ["con 50 m²", "sigue con la medida que enviaste"]},
        "sin_modelo": ["¿cuánto saldría si fueran 50 m2?"],
        "medidas": {"pintura": 30, "familia:ceramica": 30}}, MODELO_PE),

    # N37: precio por servicio nombrado, varias intenciones, alta de varios
    # servicios, respuestas vacías y corrección de referente (recorrido del
    # 7-dic-2026 tras N36). Ninguna respuesta trae el precio de otro servicio.
    camino("c93", "Precio de cada servicio nombrado, rejas sin rango y corrección de referente", N37_INICIO + [
        "El enchape solamente a cómo está?", "Pero cuanto cuesta el enchape?", N37_ALTA, "y las rejas?",
        "no lo sé, son muy caras?", "Quisiera saber cual es el precio de las rejas aproximadamente",
        "Eso es de pintura, quiero saber de las rejas"], {
        "contiene": {"El enchape solamente a cómo está?": "cerámica",
                     "Pero cuanto cuesta el enchape?": "cerámica",
                     N37_ALTA: ["el mesón; lo agregué", "Las rejas las anoté; se revisan en la visita técnica."],
                     "no lo sé, son muy caras?": ["las tomamos en la visita", N37_REJAS],
                     "Quisiera saber cual es el precio de las rejas aproximadamente": N37_REJAS,
                     "Eso es de pintura, quiero saber de las rejas": ["Tienes razón, disculpa.", N37_REJAS]},
        "no_contiene": {"El enchape solamente a cómo está?": "Para la pintura",
                        "Pero cuanto cuesta el enchape?": ["Para la pintura", "Con 30 m²"],
                        N37_ALTA: "de la cocina",
                        "Quisiera saber cual es el precio de las rejas aproximadamente": "$",
                        "Eso es de pintura, quiero saber de las rejas": ["Entiendo que buscas", "$"]},
        "sin_modelo": ["El enchape solamente a cómo está?", "Pero cuanto cuesta el enchape?", N37_ALTA,
                       "no lo sé, son muy caras?", "Quisiera saber cual es el precio de las rejas aproximadamente",
                       "Eso es de pintura, quiero saber de las rejas"],
        "canonicos": ["familia:ceramica", "familia:mesones", "pintura", "reja"],
        # N39 (decisión del dueño): con el modelo real los 30 m² no se asignan:
        # quedan como nota (y el precio del enchape no dice «Con 30 m²», arriba).
        "notas_ficha": ["El cliente mencionó unos 30 m² sin precisar a qué servicio pertenecen"]},
        {**MODELO_N37, **MODELO_N39}),
    camino("c94", "Otro servicio libre en lugar de las rejas (el portón)", N37_INICIO + [
        "también quiero un mesón y un portón", "¿cuánto cuesta el portón?"], {
        "contiene": {"también quiero un mesón y un portón": ["el mesón; lo agregué", "anoté; se revisa en la visita"],
                     "¿cuánto cuesta el portón?": "se cotiza en la visita técnica, según el diseño y la medida"},
        "no_contiene": {"¿cuánto cuesta el portón?": ["Para la pintura", "$"]},
        "sin_modelo": ["también quiero un mesón y un portón", "¿cuánto cuesta el portón?"]}, MODELO_N37),
    camino("c95", "«¿y el mesón?» tras un precio: el precio del mesón", N37_INICIO + [
        N37_ALTA, "Pero cuanto cuesta el enchape?", "y el mesón?"], {
        "contiene": {"y el mesón?": "mesón"},
        "no_contiene": {"y el mesón?": ["Para la pintura", "cerámica"]},
        "sin_modelo": ["y el mesón?"]}, MODELO_N37),
    camino("c96", "«cuánto cuesta el piso»: el piso, nunca la pintura", N37_INICIO + ["cuánto cuesta el piso"], {
        "contiene": {"cuánto cuesta el piso": "piso"},
        "no_contiene": {"cuánto cuesta el piso": ["Para la pintura", "$420.000–$660.000"]},
        "sin_modelo": ["cuánto cuesta el piso"]}, MODELO_N37),
    camino("c97", "Drywall con rango y tejas sin rango; dato y pregunta en un mensaje", N37_INICIO + [
        "precio del drywall", "¿y las tejas cuánto valen?", "30m2, y cuánto sale?"], {
        "contiene": {"precio del drywall": "drywall",
                     "¿y las tejas cuánto valen?": "se cotizan en la visita técnica, según el diseño y la medida",
                     "30m2, y cuánto sale?": "30 m²"},
        "no_contiene": {"precio del drywall": ["Para la pintura", "$420.000–$660.000"],
                        "¿y las tejas cuánto valen?": "$"},
        "sin_modelo": ["precio del drywall", "¿y las tejas cuánto valen?", "30m2, y cuánto sale?"]}, MODELO_N37),

    # -- N39: la medida ambigua solo se resuelve con una respuesta explícita ---
    camino("c98", "Ambigüedad + alta de servicios: acuse, re-pregunta y luego la respuesta", N37_INICIO + [
        "también quiero un mesón y un portón", "de la pintura"], {
        "contiene": {"30m2": AMBIGUA_30,
                     "también quiero un mesón y un portón": ["el mesón; lo agregué", "El portón lo anoté",
                                                             REPREGUNTA_30_OTRA],
                     "de la pintura": "anoté 30 m² para la pintura"},
        "no_contiene": {"también quiero un mesón y un portón": ["anoté 30 m²", "porton"]},
        "sin_modelo": ["30m2", "también quiero un mesón y un portón", "de la pintura"],
        "canonicos": ["familia:ceramica", "familia:mesones", "pintura", "porton"],
        "medidas": {"pintura": 30}}, MODELO_N39),
    camino("c99", "Ambigüedad + pregunta de precio de un candidato: sigue pendiente", N37_INICIO + [
        "El enchape solamente a cómo está?", "del enchape"], {
        "contiene": {"El enchape solamente a cómo está?": ["cerámica", REPREGUNTA_30_OTRA],
                     "del enchape": "anoté 30 m² para el enchape de cerámica"},
        "no_contiene": {"El enchape solamente a cómo está?": ["Con 30 m²", "anoté 30 m²"]},
        "sin_modelo": ["El enchape solamente a cómo está?", "del enchape"],
        "medidas": {"familia:ceramica": 30}}, MODELO_N39),
    camino("c100", "Ambigüedad + precio de servicios no candidatos; luego «de todo»", N37_INICIO + [
        "precio del drywall", "de todo"], {
        "contiene": {"precio del drywall": ["drywall", REPREGUNTA_30_OTRA],
                     "de todo": "30 m²"},
        "no_contiene": {"precio del drywall": ["cuánto mide la pintura", "anoté 30 m²", "Qué trabajo"]},
        "sin_modelo": ["precio del drywall", "de todo"],
        "medidas": {"pintura": 30, "familia:ceramica": 30}}, MODELO_N39),

    # -------------------------------------------------------------------------
    # N40: rejas duplicadas, «en general» y el resumen (prueba en vivo 14:03).
    # -------------------------------------------------------------------------
    camino("c101", "«Tengo en mente poner unas rejas también»: se agrega y se acusa (no el modelo)", N37_INICIO + [
        "de todo", REJAS_N40, "no, quiero poner unas rejas"], {
        "contiene": {REJAS_N40: "Las rejas las anoté; se revisan en la visita técnica.",
                     "no, quiero poner unas rejas": "Eso ya lo tengo anotado en tu solicitud: las rejas."},
        "no_contiene": {REJAS_N40: "Si no tienes la medida",
                        "no, quiero poner unas rejas": ["trabajo especial", "Qué trabajo"]},
        "sin_modelo": [REJAS_N40, "no, quiero poner unas rejas"],
        "canonicos": ["familia:ceramica", "pintura", "reja"]}, MODELO_N40),
    camino("c102", "«De la casa en general» responde la medida ambigua", N37_INICIO + ["De la casa en general"], {
        "contiene": {"De la casa en general": "Listo, anoté 30 m² para la pintura y el enchape de cerámica."},
        "no_contiene": {"De la casa en general": ["Qué trabajo tienes en mente", "¿Esos 30 m²", "30 m² que me dijiste"]},
        "sin_modelo": ["De la casa en general"],
        "medidas": {"pintura": 30, "familia:ceramica": 30}}, MODELO_N40),
    camino("c103", "Resumen: pintura y enchape con medida, rejas por medir, sin duplicados", N37_INICIO + [
        "De la casa en general", REJAS_N40, "no, quiero poner unas rejas", "Sí, sigamos", DATOS, VISITA], {
        "contiene": {"no": ["• Servicios: Pintura de unos 30 m²; Enchape de cerámica de unos 30 m²; "
                            "Rejas (por definir en la visita)\n",
                            "• Área: 30 m² para pintura y enchape de cerámica; por medir en la visita para Rejas\n"]},
        "no_contiene": {"no": ["Poner unas rejas", "Tu idea", "Detalles"]},
        "enviada": True}, MODELO_N40),

    # -------------------------------------------------------------------------
    # N43: batería 15:52 y conversación manual de las 16:00 (7-dic-2026).
    # -------------------------------------------------------------------------
    camino("c104", "Medida retirada en el resumen: por medir, resumen de las reglas, precio sin los 30 m²",
           N37_INICIO + ["de todo", "Sí, sigamos"] + list(PASOS_DATOS[:-1]) + [RETIRA_N43, COSTO,
                                                                               "Confirmar mis datos", VISITA], {
               "contiene": {RETIRA_N43: ["queda por medir en la visita técnica",
                                         "Antes de enviar tu solicitud, revisa tus datos:",
                                         "• Servicios: Pintura; Enchape de cerámica\n",
                                         "• Área: por medir en la visita\n"]},
               "no_contiene": {RETIRA_N43: "30 m²", COSTO: ["30 m²", "serían aproximadamente"]},
               "sin_modelo": [RETIRA_N43, COSTO],
               "enviada": True, "area_por_medir": True}, MODELO_N39),
    camino("c105", "Conv. 1 con la salida real: «dos pisos» no es la cantidad del enchape (30m2 sigue ambiguo)", [
        CASA_PE, "30m2", "de todo"], {
        "contiene": {"30m2": AMBIGUA_30, "de todo": "anoté 30 m² para la pintura y el enchape de cerámica"},
        "no_contiene": {"30m2": "anoté 30 m² para la pintura"},
        "sin_modelo": ["30m2", "de todo"],
        "medidas": {"pintura": 30, "familia:ceramica": 30}}, MODELO_N43_CANTIDAD),
    camino("c106", "La pregunta del modelo nombra los dos trabajos («la pintura y el enchape,»): 30m2 ambiguo",
           N37_INICIO + ["de todo"], {
               "contiene": {"30m2": AMBIGUA_30, "de todo": "anoté 30 m² para la pintura y el enchape de cerámica"},
               "no_contiene": {"30m2": ["anoté 30 m² para la pintura", "cuánto mide el enchape"]},
               "sin_modelo": ["30m2", "de todo"],
               "medidas": {"pintura": 30, "familia:ceramica": 30}}, MODELO_N43_PREGUNTA),
    camino("c107", "El modelo promete plazos, contacto o retomar: responden las reglas con el texto fijo", [
        SALA, CONTACTO_N43, "Ya es todo"], {
        "contiene": {CONTACTO_N43: "el equipo de p8 la revisa y se pone en contacto contigo"},
        "no_contiene": {CONTACTO_N43: ["pronto", "fecha y hora", "en breve"],
                        "Ya es todo": ["retomamos", "como lo dejaste"]},
        "medidas": {"pintura_interior": 40}}, MODELO_N43_PROMESAS),
    camino("c108", "«antes de la cotización, la verdad no sé las medidas» con 30 m² anotados: quedan por medir",
           N37_INICIO + ["Ambos", NO_SE_N43, "Sí, sigamos", DATOS, VISITA], {
               # N19: con los mínimos, el rango referencial por m² (sin los 30 m²).
               "contiene": {NO_SE_N43: ["no uso esa medida", "por m²", "¿Seguimos con la cotización?"],
                            "no": "• Área: por medir en la visita\n"},
               "no_contiene": {NO_SE_N43: ["Para registrar tu solicitud", "30 m²"], "no": "30 m²"},
               "sin_modelo": [NO_SE_N43],
               "enviada": True, "area_por_medir": True}, MODELO_N39),

    # -------------------------------------------------------------------------
    # N44: bloqueantes del piloto interno (17 conversaciones, 7–8 dic).
    # -------------------------------------------------------------------------
    camino("c109", "Obra grande sin trabajo anotado: nunca una respuesta vacía (guarda final)", [
        "quiero hacer una bodega", "hola"], {
        # N46 (6): «bodega» es un proyecto grande: lo explica (06) y recomienda una persona.
        "contiene": {"quiero hacer una bodega": ["lo revisa directamente el dueño de p8", "obra gris por etapas",
                                                 "Te recomiendo hablar con una persona"]},
        "no_contiene": {"quiero hacer una bodega": ["HTTP", "tramit", "gestionamos"], "hola": "HTTP"},
        "sin_modelo": ["quiero hacer una bodega"]},
        {"quiero hacer una bodega": salida("¿Cuántos metros cuadrados tendría?"),
         "hola": salida("¡Hola! ¿Cuántos metros cuadrados tendría?")}),
    camino("c110", "«Dame el WhatsApp de P8»: el número configurado, nunca [TELEFONO] ni {nombre_cliente}", [
        SALA, "Dame el WhatsApp de P8"], {
        "contiene": {"Dame el WhatsApp de P8": "Puedes escribirnos por WhatsApp o llamarnos al +57 312 319 8088."},  # N46 (5c)
        "no_contiene": {"Dame el WhatsApp de P8": ["[TELEFONO]", "{"]},
        "sin_modelo": ["Dame el WhatsApp de P8"]}),
    camino("c111", "Dirección: la pregunta o el reclamo no se guardan; «vea es carrera…» sí, sin «vea es»", [
        SALA, "Sí, sigamos", "Acepto", NOMBRE_N44, CELULAR_N44, CORREO_N44, "__sin_mapa__", "Popayán", "Urbana",
        "pero venga, osea que me van a cobrar", "vea es carrera 8 con 45 en frente de la casa roja",
        "pero respondame", "casa como medio gris"], {
        "contiene": {"pero venga, osea que me van a cobrar": "No, en Popayán la visita técnica es gratis.",
                     "pero respondame": "referencia"},
        "no_contiene": {"casa como medio gris": ["respondame", "me van a cobrar", "vea es"]},
        "sin_modelo": ["pero venga, osea que me van a cobrar", "pero respondame"]}),
    camino("c112", "¿La visita tiene costo? en cualquier paso: primero «No, la visita técnica es gratis…»", [
        SALA, "y la visita tiene costo", "Sí, sigamos", "Acepto", "venga y esa tal visita es cara"], {
        "contiene": {"y la visita tiene costo": ["No, la visita técnica es gratis en Popayán",
                                                 "¿Seguimos con la cotización?"],  # N46 (3g)
                     "venga y esa tal visita es cara": "No, la visita técnica es gratis en Popayán"},
        "sin_modelo": ["y la visita tiene costo", "venga y esa tal visita es cara"]}),
    camino("c113", "Celular de 9 cifras y reclamo: la razón concreta, sin «registrado»", [
        SALA, "Sí, sigamos", "Acepto", NOMBRE_N44, "es 345678909", "pero ese es mi número", CELULAR_N44], {
        "contiene": {"es 345678909": "tiene 9 dígitos; un celular en Colombia tiene 10",
                     "pero ese es mi número": "tiene 9 dígitos"},
        "no_contiene": {"es 345678909": "registrado"},
        "sin_modelo": ["es 345678909", "pero ese es mi número"]},
        {"es 345678909": salida("¡Gracias! Tu número de celular ha sido registrado correctamente.")}),
    camino("c114", "Correo: «no sé» es sin correo; el resumen se confirma con «si señor todo esta correcto»", [
        SALA, "Sí, sigamos", "Acepto", NOMBRE_N44, CELULAR_N44, "no se", "ubicacion:2.4448,-76.6147",
        "Sí, es correcto", "Urbana", "no", "si señor todo esta correcto", VISITA], {  # N46 (3d): faltaba la visita
        "contiene": {"no se": "Listo, sin correo."},
        "no_contiene": {"si señor todo esta correcto": "será enviada"},
        "sin_modelo": ["no se", "si señor todo esta correcto"],
        "enviada": True}),
    camino("c115", "Abandono en la toma de datos: el cierre de las reglas, sin enviar", [
        SALA, "Sí, sigamos", "Acepto", NOMBRE_N44, "sabe qué, mejor dejemos así"], {
        "contiene": {"sabe qué, mejor dejemos así": "queda guardado; tu solicitud todavía no se ha enviado"},
        "sin_modelo": ["sabe qué, mejor dejemos así"],
        "enviada": False}),
    camino("c116", "Solo quería información: cierre amable sin preguntar por el proyecto", [
        SALA, "solo quería información"], {
        "contiene": {"solo quería información": "Si más adelante necesitas algo, aquí estoy."},
        "no_contiene": {"solo quería información": "?"},
        "sin_modelo": ["solo quería información"]}),
    camino("c117", "Después de enviar: el cierre dice que la solicitud está enviada (nunca «seguimos donde íbamos»)",
           [SALA, "Sí, sigamos", DATOS, "no ya bien"], {
               "contiene": {"no ya bien": "Tu solicitud ya está registrada"},
               "no_contiene": {"no ya bien": ["seguimos donde", "queda guardado"]},
               "enviada": True}),

    # -------------------------------------------------------------------------
    # N45: memoria y respuestas del piloto interno (segunda parte).
    # -------------------------------------------------------------------------
    camino("c118", "Trabajo + presupuesto en un mensaje: se anota el trabajo y el presupuesto, sin decir si alcanza", [
        "Quiero remodelar mi baño, tengo un presupuesto de 1 millón de pesos, me alcanza?", "Si, por favor"], {
        "contiene": {"Quiero remodelar mi baño, tengo un presupuesto de 1 millón de pesos, me alcanza?":
                     "Anoto tu presupuesto para que el equipo lo tenga en cuenta en la visita",
                     "Si, por favor": "Por ejemplo, «3 por 4 metros»"},
        "no_contiene": {"Quiero remodelar mi baño, tengo un presupuesto de 1 millón de pesos, me alcanza?":
                        ["alcanza", "¿Qué trabajo"], "Si, por favor": "¿Qué trabajo"},
        "sin_modelo": ["Quiero remodelar mi baño, tengo un presupuesto de 1 millón de pesos, me alcanza?",
                       "Si, por favor"]}),
    camino("c119", "«enchape para la cocina»: el trabajo sin verbo se anota; nunca «¿Qué trabajo…?»", [
        "enchape para la cocina"], {
        "no_contiene": {"enchape para la cocina": ["¿Qué trabajo", "Si tienes un trabajo en mente"]}},
        {"enchape para la cocina": salida("¡Claro! ¿Qué trabajo tienes en mente?")}),
    camino("c120", "Ventanas: cantidad y medida por unidad, confirmación de la medida grande y reclamo", [
        "Quiero poner unas ventanas en mi casa", "Unas 4 de unos 2 metros de alto y unos 6 de ancho", "sí",
        "Ya te dije las medidas"], {
        # N46 (3e) / N46b (7): la primera pregunta del modelo por sentido: la
        # cantidad («¿Cuántas ventanas…?») o el tamaño («¿De qué tamaño son…?»).
        "pregunta_alguna": {"Quiero poner unas ventanas en mi casa": [
            "cuántas", "cuántos", "tamaño", "medida", "mide", "miden", "grandes", "dimensiones"]},
        "contiene": {"Unas 4 de unos 2 metros de alto y unos 6 de ancho": "bastante grande",
                     "Ya te dije las medidas": "Tengo anotado: 4 ventanas"},
        "sin_modelo": ["Unas 4 de unos 2 metros de alto y unos 6 de ancho", "sí", "Ya te dije las medidas"]}),
    camino("c121", "Pintar una reja: servicio adicional sin precio (N46), largo en metros y alto; sin «metros lineales»", [
        "Hola por cuanto me sale pintar una reja", "mide unos 6 metros de ancho por 3 de alto}", "no se que es eso"], {
        "contiene": {"Hola por cuanto me sale pintar una reja": "es un servicio adicional: no tiene un precio de referencia",
                     "mide unos 6 metros de ancho por 3 de alto}":
                         "6 m de largo para la pintura de rejas, portones y estructuras metálicas (3 m de alto)",
                     "no se que es eso": "¿Seguimos con la cotización?"},
        "no_contiene": {"mide unos 6 metros de ancho por 3 de alto}": "metros lineales",
                        "Hola por cuanto me sale pintar una reja": "La reja se cotiza"},
        "sin_modelo": ["mide unos 6 metros de ancho por 3 de alto}", "no se que es eso"]}),
    camino("c122", "Baño de 10x20: se confirma una vez; «no sé» lo deja por medir con nota", [
        "Quiero remodelar mi baño", "Mide unos 10x20", "no sé"], {
        "contiene": {"Mide unos 10x20": "Es un baño bastante grande",
                     "no sé": "la medida queda por confirmar en la visita técnica"},
        "sin_modelo": ["Mide unos 10x20", "no sé"]}),
    camino("c123", "Reparar un sanitario: se pregunta cuántos (no el tamaño) y «2» se anota", [
        "Hola quiero saber cuanto cuesta reparar un sanitario", "2"], {
        "contiene": {"Hola quiero saber cuanto cuesta reparar un sanitario": "¿Cuántos sanitarios son?",
                     "2": "Listo, anoté 2 sanitarios."},
        "no_contiene": {"Hola quiero saber cuanto cuesta reparar un sanitario": "cuánto mide"},
        "sin_modelo": ["2"]}),
    camino("c124", "Plazo y fecha: la duración la define el equipo; la fecha deseada va a observaciones", [
        "cuanto se demorarian y cuanto me va a costar enchapar una cocina", "lo necesito para diciembre"], {
        "contiene": {"cuanto se demorarian y cuanto me va a costar enchapar una cocina":
                     "La duración depende del trabajo y la define el equipo en la visita técnica",
                     "lo necesito para diciembre": "Anoto que lo necesitas para diciembre"},
        "sin_modelo": ["lo necesito para diciembre"]}),
    camino("c125", "Aeropuerto / torre de control: lo revisa el dueño; persona o datos; sin medidas técnicas", [
        "Quiero hacer una obra en un aeropuerto, ya tengo el contrato pero estoy buscando una empresa que contratar "
        "para que yo sea el mediador", "Es la construcción de una torre de control nueva"], {
        "contiene": {"Es la construcción de una torre de control nueva": "lo revise el dueño de p8"},
        "no_contiene": {"Es la construcción de una torre de control nueva": ["mide", "metros"]},
        "sin_modelo": ["Es la construcción de una torre de control nueva"]}),
    camino("c126", "Confianza: enlaces del portal; Bogotá con los ejemplos del 03 (N46); el bloque una vez", [
        "Cuantas obras han realizado ustedes?", "Han trabajado en Bogotá?", "quisiera saber si son confiables"], {
        "contiene": {"Cuantas obras han realizado ustedes?": "[Proyectos](/proyectos/)",
                     "Han trabajado en Bogotá?": "Sí, hemos trabajado en Bogotá: pintura en la Cárcel de Mujeres",
                     # N49 (3): la respuesta corta con el botón «Ver nuestros proyectos».
                     "quisiera saber si son confiables": "Hemos trabajado en conjuntos como La Estación"},
        "no_contiene": {"Han trabajado en Bogotá?": ["te lo confirma", "Hemos trabajado en conjuntos"],
                        "Cuantas obras han realizado ustedes?": "Hemos trabajado en conjuntos"},
        "sin_modelo": ["Cuantas obras han realizado ustedes?", "Han trabajado en Bogotá?",
                       "quisiera saber si son confiables"]}),
    camino("c127", "Consentimiento: «cómo así» se explica y «ah bueno sí» acepta", [
        SALA, "Sí, sigamos", "cómo así", "ah bueno sí"], {
        "contiene": {"cómo así": "Te pido permiso para guardar tus datos de contacto",
                     "ah bueno sí": "nombre completo"},
        "sin_modelo": ["cómo así", "ah bueno sí"]}),
    camino("c128", "Sin celular ni correo: no hay resumen; reintentar el celular y seguir", [
        SALA, "Sí, sigamos", "Acepto", NOMBRE_N44, "no tengo celular", "no tengo correo", "tampoco",
        "__n45_reintentar_celular__", CELULAR_N44], {
        "contiene": {"no tengo correo": "Sin un teléfono o un correo el equipo no puede contactarte",
                     "tampoco": "un teléfono o un correo el equipo no puede contactarte",  # N46: «Como te decía, sin…»
                     "__n45_reintentar_celular__": "¿Cuál es tu número de celular?"},
        "no_contiene": {"tampoco": ["Confirmar mis datos", "¿Cuál es tu correo electrónico?"]},  # N46 (8)
        "sin_modelo": ["no tengo correo", "tampoco"],
        "enviada": False}),
    camino("c129", "Contacto con una persona por error: «me equivoqué» vuelve al proyecto con la ficha", [
        SALA, "quiero hablar con una persona", "me equivoqué"], {
        "contiene": {"me equivoqué": "Listo, volvemos a tu proyecto"},
        "sin_modelo": ["me equivoqué"]}),
    camino("c130", "Piendamó urbano: sin aviso de viáticos; rural sí", [
        SALA, "Sí, sigamos", "Acepto", NOMBRE_N44, CELULAR_N44, CORREO_N44, "ubicacion:2.6423,-76.5286",
        "Sí, es correcto", "Urbana"], {
        "no_contiene": {"Urbana": "Ten en cuenta: como el proyecto es fuera de Popayán"}}),
    # ---------------------------------------------------------------- N46 ---
    camino("c131", "Precio con la medida en la pregunta: fachada de 6x20, se anota y se da el total", [
        "cuánto cuesta pintar una fachada de 6x20"], {
        "contiene": {"cuánto cuesta pintar una fachada de 6x20": ["unos 120 m² para la pintura exterior",
                                                                    "Con 120 m², serían aproximadamente"]},
        "sin_modelo": ["cuánto cuesta pintar una fachada de 6x20"]}),
    camino("c132", "Sanitarios: instalación por unidad, con la cantidad; el aparato aparte", [
        "cuánto cuesta reparar un sanitario", "cuánto cuestan 2 sanitarios"], {
        "contiene": {"cuánto cuesta reparar un sanitario": ["por unidad; es el precio de instalación",
                                                            "Si es una reparación"],
                     "cuánto cuestan 2 sanitarios": "Con 2 unidades, serían aproximadamente"},
        "no_contiene": {"cuánto cuesta reparar un sanitario": "según el diseño y la medida",
                        # N46b (3): la cantidad del mensaje queda guardada: no se vuelve a preguntar.
                        "cuánto cuestan 2 sanitarios": ["se cotizan en la visita técnica, según",
                                                        "¿Cuántos sanitarios son?"]},
        "pregunta_con": {"cuánto cuestan 2 sanitarios": "seguimos con la cotización"}}),
    camino("c133", "Baño integral: el rango del paquete y «¿paquete completo o solo una parte?»", [
        "cuánto cuesta remodelar el baño", "Solo una parte"], {
        "contiene": {"cuánto cuesta remodelar el baño": ["por paquete con materiales",
                                                         "baño estándar de 3 a 5 m²"],
                     "Solo una parte": "¿Qué parte quieres hacer?"},
        "pregunta_con": {"cuánto cuesta remodelar el baño": "paquete completo o solo una parte"},
        "sin_modelo": ["cuánto cuesta remodelar el baño", "Solo una parte"]}),
    camino("c134", "Construir una casa: por etapas, con la advertencia del 04, sin total", [
        "cuánto cuesta construir una casa"], {
        # N46b (6): tras los rangos, la recomendación de hablar con una persona (como la bodega).
        "contiene": {"cuánto cuesta construir una casa": ["se cotiza por etapas", "estudio de suelos",
                                                          "te recomiendo hablar con una persona del equipo"]},
        "no_contiene": {"cuánto cuesta construir una casa": ["Por ejemplo", "serían aproximadamente"]}}),
    camino("c135", "Precios en general: rangos de referencia por reglas (nunca «no damos precios»)", [
        "¿cuáles son sus precios?"], {
        "contiene": {"¿cuáles son sus precios?": "rangos de referencia"},
        "no_contiene": {"¿cuáles son sus precios?": ["no damos precios", "no manejamos precios"]},
        "sin_modelo": ["¿cuáles son sus precios?"]}),
    camino("c136", "Después del envío, «¿cuánto me costaría?»: el mismo rango, sin «se cotiza en la visita»", [
        SALA, "Sí, sigamos", DATOS, VISITA, "cuánto me costaría?"], {
        "contiene": {"cuánto me costaría?": "Con 40 m², serían aproximadamente"},
        "no_contiene": {"cuánto me costaría?": "se cotiza en la visita técnica"},
        "enviada": True}),
    camino("c137", "Costo de la visita y luego «si es rural»: viáticos; con «¿Seguimos…?»", [
        SALA, "y la visita tiene costo", "si es rural"], {
        "contiene": {"y la visita tiene costo": "¿Seguimos con la cotización?",
                     "si es rural": "viáticos"},
        "sin_modelo": ["si es rural"]}),
    camino("c138", "Hipótesis de municipio: «y si es en Silvia?» es gratis; «y en Cali?» caso a caso", [
        SALA, "y la visita tiene costo", "y si es en Silvia?", "y en Cali?"], {
        "contiene": {"y si es en Silvia?": "en Silvia la visita técnica es gratis",
                     "y en Cali?": "En Cali no hay una tarifa fija"},
        "sin_modelo": ["y si es en Silvia?", "y en Cali?"]}),
    camino("c139", "Bodega: proyecto grande explicado y la recomendación de hablar con una persona", [
        "quiero hacer una bodega"], {
        "contiene": {"quiero hacer una bodega": ["obra gris por etapas",
                                                 "Te recomiendo hablar con una persona del equipo"]},
        "no_contiene": {"quiero hacer una bodega": ["tramit", "gestionamos"]},
        "sin_modelo": ["quiero hacer una bodega"]}),
    camino("c140", "Precio de pintar la baranda: servicio adicional sin precio; «son 6 metros» es el largo", [
        "cuánto cuesta pintar la baranda de la escalera", "son 6 metros"], {
        "contiene": {"cuánto cuesta pintar la baranda de la escalera": "es un servicio adicional: no tiene un precio",
                     "son 6 metros": "anoté 6 m de largo para la pintura de rejas, portones y estructuras metálicas"},
        "no_contiene": {"cuánto cuesta pintar la baranda de la escalera": ["$", "El valor depende de las medidas"]},
        "sin_modelo": ["cuánto cuesta pintar la baranda de la escalera", "son 6 metros"]}),
    camino("c141", "Batallones: respuesta corta del portafolio, sin repetir el bloque completo", [
        "han hecho obras en batallones?", "y son confiables?"], {
        "contiene": {"han hecho obras en batallones?": "Batallón Girardot"},
        "no_contiene": {"han hecho obras en batallones?": "Hemos trabajado en conjuntos"},
        "sin_modelo": ["han hecho obras en batallones?", "y son confiables?"]}),
    camino("c142", "Días de visita: los lunes; si no sirve, otra fecha con el equipo", [
        "qué días hacen las visitas?"], {
        # N46b (7): por sentido: los lunes y la otra fecha con el equipo.
        "sentido": {"qué días hacen las visitas?": [
            ["lunes"], ["otra fecha", "otro día", "otro dia", "otro horario"],
            ["equipo", "acuerd", "acord", "coordin", "cuadr"]]}}),
    camino("c143", "«no ya bien» en el paso de la visita: registra sin fecha y se despide", [
        SALA, "Sí, sigamos", DATOS, "no ya bien"], {
        "contiene": {"no ya bien": "Tu solicitud ya está registrada"},
        "sin_modelo": ["no ya bien"],
        "enviada": True}),
    # -- N46b: precio con el trabajo y la cantidad; saludo a mitad -----------
    camino("c144", "«cuánto cuestan 4 ventanas»: anota 4 ventanas, total del 04 y «¿Seguimos…?»", [
        "cuánto cuestan 4 ventanas"], {
        "contiene": {"cuánto cuestan 4 ventanas": ["Con 4 unidades", "en aluminio:"]},
        "no_contiene": {"cuánto cuestan 4 ventanas": ["¿Qué trabajo quieres hacer?", "según el diseño y la medida"]},
        "pregunta_con": {"cuánto cuestan 4 ventanas": "seguimos con la cotización"},
        "ficha": ["Ventana"], "sin_modelo": ["cuánto cuestan 4 ventanas"]}),
    camino("c145", "«cuánto vale una puerta»: anota 1 puerta y la referencia por unidad", [
        "cuánto vale una puerta"], {
        "contiene": {"cuánto vale una puerta": "por unidad con materiales"},
        "no_contiene": {"cuánto vale una puerta": "¿Qué trabajo quieres hacer?"},
        "pregunta_con": {"cuánto vale una puerta": "seguimos con la cotización"},
        "ficha": ["Puerta"], "sin_modelo": ["cuánto vale una puerta"]}),
    camino("c146", "«precio de 3 sanitarios»: anota 3 y el total de instalación", [
        "precio de 3 sanitarios"], {
        "contiene": {"precio de 3 sanitarios": "Con 3 unidades"},
        "no_contiene": {"precio de 3 sanitarios": ["¿Qué trabajo quieres hacer?", "¿Cuántos sanitarios son?"]},
        "pregunta_con": {"precio de 3 sanitarios": "seguimos con la cotización"},
        "ficha": ["sanitario"], "sin_modelo": ["precio de 3 sanitarios"]}),
    camino("c147", "«cuánto cuesta un mesón»: anota 1 mesón y la referencia por mesón", [
        "cuánto cuesta un mesón"], {
        "contiene": {"cuánto cuesta un mesón": "por mesón con materiales"},
        "no_contiene": {"cuánto cuesta un mesón": "¿Qué trabajo quieres hacer?"},
        "pregunta_con": {"cuánto cuesta un mesón": "seguimos con la cotización"},
        "ficha": ["Mesón"], "sin_modelo": ["cuánto cuesta un mesón"]}),
    camino("c148", "«hola» con un trabajo anotado: saludo corto y la pregunta del paso, por reglas", [
        "quiero cambiar el piso", "hola"], {
        "contiene": {"hola": "¡Hola de nuevo!"},
        "no_contiene": {"hola": ["No te entendí", "¿Qué trabajo quieres hacer?"]},
        "sin_modelo": ["hola"]}),
    camino("c149", "«buenas» con un trabajo anotado: saludo corto y la pregunta del paso", [
        "quiero cambiar el piso", "buenas"], {
        "contiene": {"buenas": "¡Hola de nuevo!"},
        "no_contiene": {"buenas": "No te entendí"},
        "sin_modelo": ["buenas"]}),
    camino("c150", "«hola?» con la medida anotada: saludo y «¿Seguimos con la cotización?»", [
        "quiero cambiar el piso", "son 20 m2", "hola?"], {
        "contiene": {"hola?": "¡Hola de nuevo!"},
        "no_contiene": {"hola?": "No te entendí"},
        "pregunta_con": {"hola?": "seguimos con la cotización"},
        "sin_modelo": ["hola?"]}),
    # -- N47: estimados en la mayoría de los casos (piloto del 8-dic) ---------
    camino("c151", "Piloto 2: goteras sin fila del 04: texto honesto, seguir o una persona", [
        "Quiero tapar una goteras de mi casa", "Unos 6x5m2", "Me puedes decir cuanto vale ?",
        "Ni un estimado me puedes dar ?"], {
        "contiene": {"Me puedes decir cuanto vale ?": "no tenemos un precio de referencia, porque depende de la causa",
                     "Ni un estimado me puedes dar ?": "Como te conté, para las goteras"},
        "no_contiene": {"Me puedes decir cuanto vale ?": ["El valor depende de las medidas", "PVC", "$"],
                        "Ni un estimado me puedes dar ?": ["El valor depende de las medidas", "$"]},
        "sin_modelo": ["Me puedes decir cuanto vale ?", "Ni un estimado me puedes dar ?"]}),
    camino("c152", "Piloto 2: la pintura agregada no hereda los 30 m² de las goteras", [
        "Quiero tapar una goteras de mi casa", "Unos 6x5m2", "También quiero pintar mi casa",
        "De eso me puedes decir el precio ?"], {
        "contiene": {"También quiero pintar mi casa": "¿Más o menos cuánto mide lo que quieres pintar?",
                     "De eso me puedes decir el precio ?": ["exterior: $14.000–$22.000", "a dos manos"]},
        "no_contiene": {"De eso me puedes decir el precio ?": "30 m²"}}),
    camino("c153", "«lo mismo» a la medida del trabajo nuevo: copia la del otro y da el total", [
        "Quiero tapar una goteras de mi casa", "Unos 6x5m2", "También quiero pintar mi casa", "lo mismo"], {
        "contiene": {"lo mismo": ["anoté la misma medida, unos 30 m², para la pintura", "serían aproximadamente"]},
        "sin_modelo": ["lo mismo"]}),
    camino("c154", "Piloto 6: fachada con «precios que manejan»: 8d y la alternativa 28", [
        "QUiero pintar la fachada de mi casa, pero quisiera saber los precios que manejan"], {
        "contiene": {"QUiero pintar la fachada de mi casa, pero quisiera saber los precios que manejan": [
            "entre $14.000 y $22.000 por m²", "Remodelación con reparación y estuco: entre $40.000 y $70.000"]},
        "no_contiene": {"QUiero pintar la fachada de mi casa, pero quisiera saber los precios que manejan":
                        "El valor depende de las medidas"}}),
    camino("c155", "Piloto 6: fachada de 20×6: el total al medir y el mismo estimado tras enviar", [
        "QUiero pintar la fachada de mi casa que mide unos 20 de ancho por 6 de alto", "Sí, sigamos", DATOS, VISITA,
        "Pero me prometieron un presupuesto inicial"], {
        "contiene": {"QUiero pintar la fachada de mi casa que mide unos 20 de ancho por 6 de alto":
                     "entre $1.680.000 y $2.640.000",
                     "Pero me prometieron un presupuesto inicial": "$1.680.000"},
        "no_contiene": {"Pero me prometieron un presupuesto inicial": "El valor depende de las medidas"},
        "enviada": True}),
    camino("c156", "Piloto 9: ya compró los materiales de la cocina: solo mano de obra y la nota", [
        "Ya compré todos los materiales para remodelar mi cocina. ¿Es posible contratar únicamente la mano de obra?",
        "El paquete completo", "Sí, sigamos", DATOS, VISITA], {
        "contiene": {"Ya compré todos los materiales para remodelar mi cocina. ¿Es posible contratar únicamente "
                     "la mano de obra?": ["Sí, cotizamos solo la mano de obra",
                                          "entre $2.500.000 y $5.500.000 por paquete solo en mano de obra"]},
        "sin_modelo": ["Ya compré todos los materiales para remodelar mi cocina. ¿Es posible contratar "
                       "únicamente la mano de obra?"],
        "observaciones": "El cliente ya tiene los materiales", "enviada": True}),
    camino("c157", "Casa desde cero + «Y cuanto costaría??»: los rangos por etapa", [
        "Cuanto tiempo se demoraría en hacer una casa desde cero ?", "Y cuanto costaría??"], {
        "contiene": {"Y cuanto costaría??": "$"},
        "no_contiene": {"Y cuanto costaría??": "El valor depende de las medidas"}}),
    camino("c158", "«pintar la casa por fuera»: solo la exterior", ["cuánto cuesta pintar la casa por fuera"], {
        "contiene": {"cuánto cuesta pintar la casa por fuera": "exterior"},
        "no_contiene": {"cuánto cuesta pintar la casa por fuera": ["a una mano", "El valor depende de las medidas"]},
        "sin_modelo": ["cuánto cuesta pintar la casa por fuera"]}),
    camino("c159", "«pintar el interior»: por número de manos, sin la exterior", ["cuánto cuesta pintar el interior"], {
        "contiene": {"cuánto cuesta pintar el interior": ["a una mano", "a dos manos"]},
        "no_contiene": {"cuánto cuesta pintar el interior": ["exterior", "El valor depende de las medidas"]},
        "sin_modelo": ["cuánto cuesta pintar el interior"]}),
    camino("c160", "Piso de la sala de 20 m²: el total y los botones por tipo de piso", [
        "cuánto cuesta cambiar el piso de la sala de 20 m²", "Porcelanato"], {
        "contiene": {"cuánto cuesta cambiar el piso de la sala de 20 m²": "serían aproximadamente",
                     "Porcelanato": "entre $1.400.000 y $2.000.000"},
        "no_contiene": {"cuánto cuesta cambiar el piso de la sala de 20 m²": "El valor depende de las medidas"}}),
    camino("c161", "«baño completo»: el rango por paquete", ["cuánto vale un baño completo"], {
        "contiene": {"cuánto vale un baño completo": "$"},
        "no_contiene": {"cuánto vale un baño completo": "El valor depende de las medidas"},
        "sin_modelo": ["cuánto vale un baño completo"]}),
    camino("c162", "«solo la mano de obra del enchape»: el rango de mano de obra", [
        "quiero enchapar el baño, solo la mano de obra del enchape, cuánto sería"], {
        "contiene": {"quiero enchapar el baño, solo la mano de obra del enchape, cuánto sería": [
            "Sí, cotizamos solo la mano de obra", "solo en mano de obra"]},
        "no_contiene": {"quiero enchapar el baño, solo la mano de obra del enchape, cuánto sería": "con materiales:"},
        "sin_modelo": ["quiero enchapar el baño, solo la mano de obra del enchape, cuánto sería"]}),
    # N48 — comprensión y alcance (piloto del 8-dic)
    camino("c163", "Silla y «Una gamer»: fuera de alcance, sin cantidad ni medida", [
        "cuanto vale una silla", "Una gamer"], {
        "contiene": {"cuanto vale una silla": "nos dedicamos a la construcción", "Una gamer": "nos dedicamos"},
        "no_contiene": {"cuanto vale una silla": ["¿Cuánt", "mide"], "Una gamer": ["¿Cuánt", "mide"]},
        "sin_modelo": ["cuanto vale una silla", "Una gamer"]}),
    camino("c164", "Lavadora: el precio no es el lavamanos; instalarla es el punto hidráulico", [
        "cuanto cuesta una lavadora", "quiero instalar la lavadora"], {
        "contiene": {"cuanto cuesta una lavadora": "nos dedicamos", "quiero instalar la lavadora": "punto hidráulico"},
        "no_contiene": {"cuanto cuesta una lavadora": "lavamanos", "quiero instalar la lavadora": "lavamanos"},
        "sin_modelo": ["cuanto cuesta una lavadora", "quiero instalar la lavadora"]}),
    camino("c165", "Zapatos ≠ zapatas", ["venden zapatos?"], {
        "contiene": {"venden zapatos?": "nos dedicamos"}, "no_contiene": {"venden zapatos?": "zapata"},
        "sin_modelo": ["venden zapatos?"]}),
    camino("c166", "Cobertura en la exploración: Palmira y Timbío", ["trabajan en palmira?", "van hasta Timbío?"], {
        "contiene": {"trabajan en palmira?": ["Palmira", "viáticos"], "van hasta Timbío?": "gratis"},
        "sin_modelo": ["trabajan en palmira?", "van hasta Timbío?"]}),
    camino("c167", "«solo trabajan en Popayán?» en el paso del celular: responde y repite el paso", [
        SALA, "Sí, sigamos", "Acepto", NOMBRE_N44, "ustedes solo trabajan en Popayán?"], {
        "contiene": {"ustedes solo trabajan en Popayán?": ["No solo en Popayán", "celular"]},
        "no_contiene": {"ustedes solo trabajan en Popayán?": "apenas confirmemos"},
        "sin_modelo": ["ustedes solo trabajan en Popayán?"]}),
    camino("c168", "Dónde están: sede en Popayán y WhatsApp, sin visitas a la oficina", ["dónde están ubicados?"], {
        "contiene": {"dónde están ubicados?": ["Popayán", "WhatsApp"]},
        "no_contiene": {"dónde están ubicados?": "visítanos"}, "sin_modelo": ["dónde están ubicados?"]}),
    camino("c169", "Quiere la visita ya: se agenda al final de la solicitud", [
        SALA, "quiero agendar una visita para mañana"], {
        "contiene": {"quiero agendar una visita para mañana": "se agenda al final de la solicitud"},
        "sin_modelo": ["quiero agendar una visita para mañana"]}),
    # N49 (8a): por sentido (el modelo real dice «esos son los principales servicios…»).
    camino("c170", "«Solo eso ?» tras la lista de servicios", ["qué servicios tienen?", "Solo eso ?"], {
        "sentido": {"Solo eso ?": [["principales"], ["trabajo", "proyecto", "servicio"]]},
        "pregunta_alguna": {"Solo eso ?": ["trabajo", "proyecto", "necesitas", "en mente"]},
        "no_contiene": {"Solo eso ?": ["Eso lo define el equipo", "Con calma"]}}),
    camino("c171", "«no quiero seguir entonces» con la fachada medida: el cierre con el estimado", [
        "quiero pintar la fachada, son 120 m2", "no quiero seguir entonces"], {
        "contiene": {"no quiero seguir entonces": "Antes de irte: la pintura exterior de 120 m² estaría entre"},
        "sin_modelo": ["no quiero seguir entonces"]}),
    camino("c172", "«qué trae ese servicio» de una habitación adicional", [
        "quiero construir una habitación adicional", "qué trae ese servicio?"], {
        "contiene": {"qué trae ese servicio?": ["cimentación", "acabados"]},
        "sin_modelo": ["qué trae ese servicio?"]}),
    camino("c173", "Materiales que necesita un closet (no la modalidad)", ["quiero un closet", "qué materiales necesito?"], {
        # N49b (4): cualquier pregunta por el tamaño o la medida; sin el arranque «¡Claro!».
        "contiene": {"qué materiales necesito?": ["melamínico o madera", "cantidades exactas"]},
        "sentido": {"qué materiales necesito?": [["mide", "miden", "tamaño", "metros"]]},
        "no_contiene": {"qué materiales necesito?": ["¡Claro", "¡Perfecto", "Entendido."]}}),
    camino("c174", "«no quiero darlo» en el celular: para qué es y seguir con el correo", [
        SALA, "Sí, sigamos", "Acepto", NOMBRE_N44, "no quiero darlo"], {
        "contiene": {"no quiero darlo": ["publicidad", "correo"]},
        "no_contiene": {"no quiero darlo": ["cómodo", "¿Cuál es tu número de celular"]},
        "sin_modelo": ["no quiero darlo"]}),
    camino("c175", "Referencia «Ok, no»: queda ninguna", [
        SALA, "Sí, sigamos", "Acepto", NOMBRE_N44, CELULAR_N44, CORREO_N44, PASOS_DATOS[4], "Sí, es correcto",
        "Urbana", "Ok, no"], {"contiene": {"Ok, no": "• Referencia: ninguna"}}),
    camino("c176", "Otra pregunta de servicio en el resumen: se ofrece y se agrega", [
        SALA, "Sí, sigamos", "Acepto", NOMBRE_N44, CELULAR_N44, CORREO_N44, PASOS_DATOS[4], "Sí, es correcto",
        "Urbana", "no", "Y lo de la cerámica?", "Agregar a mi solicitud"], {
        "contiene": {"Y lo de la cerámica?": "¿Quieres agregarlo a tu solicitud?",
                     "Agregar a mi solicitud": ["Enchape de cerámica",
                                                # N49 (8b): el área por trabajo
                                                "por medir en la visita para el enchape de cerámica"]},
        "sin_modelo": ["Y lo de la cerámica?", "Agregar a mi solicitud"]}),
    camino("c177", "Estudio de suelos: el texto aprobado, no el piso", ["Hacen el estudio de suelos?"], {
        "contiene": {"Hacen el estudio de suelos?": "lo aporta el cliente"},
        "no_contiene": {"Hacen el estudio de suelos?": "piso"}, "sin_modelo": ["Hacen el estudio de suelos?"]}),
    # N49 — respuestas cortas y enlaces a la página
    camino("c178", "«qué incluye exactamente» el closet: 3 puntos cortos, sin el bloque", [
        "quiero un closet", "qué incluye exactamente?"], {
        "contiene": {"qué incluye exactamente?": "Incluye, en resumen:"},
        "no_contiene": {"qué incluye exactamente?": ["Qué incluye:", "los closets y muebles a medida?"]},
        "sin_modelo": ["qué incluye exactamente?"]}),
    camino("c179", "Muros de contención: la respuesta corta", ["hacen muros de contención?"], {
        "contiene": {"hacen muros de contención?": ["muros de contención",
                                                    "¿Quieres que te dé un estimado? Dime más o menos cuánto mide"]},
        "no_contiene": {"hacen muros de contención?": ["Qué incluye:", "lloraderos", "¿Qué trabajo quieres hacer?"]}}),
    camino("c180", "Confianza: dos frases con tres ejemplos, sin el bloque largo", ["quisiera saber si son confiables"], {
        "contiene": {"quisiera saber si son confiables": ["La Estación", "SENA", "Batallón Popayán"]},
        "no_contiene": {"quisiera saber si son confiables": ["INPEC", "Cárcel de Mujeres"]},
        "sin_modelo": ["quisiera saber si son confiables"]}),
    camino("c181", "«hola» con la medida del closet pendiente: sin el arranque repetido", ["quiero un closet", "hola"], {
        "contiene": {"hola": "¡Hola de nuevo! ¿"},
        "sentido": {"hola": [["mide", "miden", "tamaño", "metros"]]},  # N49b (4)
        "no_contiene": {"hola": ["¡Claro", "los closets y muebles a medida"]}, "sin_modelo": ["hola"]}),
    camino("c182", "Enchape de cerámica: la explicación corta (el botón lo prueba test_n49)", [
        "hacen enchape de pisos en cerámica?"], {
        "contiene": {"hacen enchape de pisos en cerámica?": ["enchape", "¿Quieres que te dé un estimado?"]},
        "no_contiene": {"hacen enchape de pisos en cerámica?": ["Qué incluye:", "¿Qué trabajo quieres hacer?"]}}),
    # N49b — ajustes de la batería 20261208_202135
    camino("c183", "«¿eso es todo?» tras la lista de servicios: las reglas, sin el comodín", [
        "qué servicios tienen?", "¿eso es todo?"], {
        "contiene": {"¿eso es todo?": "trabajos principales"},
        "no_contiene": {"¿eso es todo?": ["Eso lo define el equipo", "Con gusto. Si más adelante"]},
        "sin_modelo": ["¿eso es todo?"]}),
    camino("c184", "«¿hacen enchape?» y «sí»: se anota y se pide la medida", [
        "hacen enchape de pisos en cerámica?", "sí"], {
        "contiene": {"sí": "mide"}, "canonicos": ["familia:ceramica"]}),
    camino("c185", "«¿hacen enchape?» y «30»: el estimado de 30 m²", [
        "hacen enchape de pisos en cerámica?", "30"], {
        "contiene": {"30": "Con 30 m²"}, "canonicos": ["familia:ceramica"]}),
    camino("c186", "«¿hacen muros de contención?» y «no, gracias»: no se anota nada", [
        "hacen muros de contención?", "no, gracias"], {
        "canonicos": [], "no_contiene": {"no, gracias": "¿Más o menos cuánto mide"}}),    # N51 — bloqueantes del piloto v3
    camino("c187", "«Donde esta ubicada esta empresa?»: sin marcadores a la vista", [
        "Donde esta ubicada esta empresa?"], {
        "contiene": {"Donde esta ubicada esta empresa?": "Popayán"},
        "no_contiene": {"Donde esta ubicada esta empresa?": ["[TELEFONO]", "[CELULAR]"]},
        "sin_modelo": ["Donde esta ubicada esta empresa?"]}),
    camino("c188", "«Cuanto vale una labadora»: fuera de alcance, nunca el lavamanos", ["Cuanto vale una labadora"], {
        "contiene": {"Cuanto vale una labadora": "construcción y la remodelación"},
        "no_contiene": {"Cuanto vale una labadora": ["lavamanos", "$"]}, "canonicos": []}),
    camino("c189", "«Quiero una mesita de noche»: fuera de alcance, no se anota", ["Quiero una mesita de noche"], {
        "contiene": {"Quiero una mesita de noche": "construcción y la remodelación"}, "canonicos": []}),
    camino("c190", "«quiero un closet a medida»: sigue siendo trabajo", ["quiero un closet a medida"], {
        "no_contiene": {"quiero un closet a medida": "construcción y la remodelación, así que"}}),
    camino("c191", "«¿Cuánto cobran por instalar porcelanato?»: el precio del 04", [
        "¿Cuánto cobran por instalar porcelanato?"], {
        "contiene": {"¿Cuánto cobran por instalar porcelanato?": ["porcelanato", "$70.000", "$100.000"]},
        "no_contiene": {"¿Cuánto cobran por instalar porcelanato?": "se cotiza en la visita técnica, según"}}),
    camino("c192", "«¿Cómo calculan el costo…?»: el método en dos frases", [
        "¿Cómo calculan el costo de una remodelación?"], {
        "contiene": {"¿Cómo calculan el costo de una remodelación?": ["por m², por unidad o por paquete",
                                                                     "solo mano de obra"]},
        "no_contiene": {"¿Cómo calculan el costo de una remodelación?": "Eso lo define el equipo"},
        "sin_modelo": ["¿Cómo calculan el costo de una remodelación?"]}),
    camino("c193", "«¿Trabajan en remodelaciones de baños?»: paquete completo o una parte", [
        "¿Trabajan en remodelaciones de baños?", "__paquete_completo__"], {
        "contiene": {"¿Trabajan en remodelaciones de baños?": "¿Quieres cotizar el paquete completo o solo una parte?",
                     "__paquete_completo__": "el paquete completo"},
        "no_contiene": {"¿Trabajan en remodelaciones de baños?": "cuántos necesitas"}}),
    camino("c194", "Dos medidas en un mensaje: cada una a su trabajo", [
        "quiero pintar la sala y enchapar el baño", "Para la pintura son unos 20m2 y para el enchape unos 10m2"], {
        "contiene": {"Para la pintura son unos 20m2 y para el enchape unos 10m2": ["20 m²", "10 m²"]},
        "no_contiene": {"Para la pintura son unos 20m2 y para el enchape unos 10m2": "¿Esos"}}),
    camino("c195", "«que más» tras una sugerencia: no es un saludo", [SALA, "que más"], {
        "no_contiene": {"que más": ["Todo marcha bien", "¡Hola"]}}),
    camino("c196", "«nada más gracias» tras enviar: cierre, no «¿Solo eso?»", [SALA, "Sí, sigamos"] + list(PASOS_DATOS) + [VISITA, "nada más gracias"], {
        "contiene": {"nada más gracias": "Gracias"},
        "no_contiene": {"nada más gracias": ["trabajos principales", "Eso lo define el equipo"]}}),
]
