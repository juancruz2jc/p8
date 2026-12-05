# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/conductor_modos.py
# -----------------------------------------------------------------------------
# MODOS DEL CONDUCTOR y sus transiciones, en UNA tabla (TRANSICIONES).
# Modos: explorando, recogiendo_solicitud, contacto_con_persona,
# solicitud_enviada, cerrada.
# - Solo en «recogiendo_solicitud» hay pregunta pendiente. Si el cliente se
#   desvía, se atiende lo que dijo y la pregunta se retoma UNA vez; si se
#   desvía otra vez, se suelta (evento «desvio_repetido» -> explorando).
# - «contacto_con_persona» y «cerrada»: sin pregunta pendiente; solo se sale
#   con un tema nuevo (evento «tema_nuevo»).
# - «solicitud_enviada»: el modelo conoce la visita y la fecha y no vuelve a
#   pedir datos.
# Un evento que no está en la tabla deja el modo igual.
# Probar: python manage.py test apps.chatbot.test_conductor
# =============================================================================
"""Tabla de transiciones de los modos del conductor."""

EXPLORANDO = "explorando"
RECOGIENDO = "recogiendo_solicitud"
CONTACTO = "contacto_con_persona"
ENVIADA = "solicitud_enviada"
CERRADA = "cerrada"
MODOS = (EXPLORANDO, RECOGIENDO, CONTACTO, ENVIADA, CERRADA)

# Eventos (los produce el código, nunca el texto del modelo tal cual).
PIDE_DATO = "pide_dato"                  # el conductor deja una pregunta obligatoria o útil
DATO_RECIBIDO = "dato_recibido"          # la respuesta llenó lo pendiente
DESVIO = "desvio"                        # dijo otra cosa: se atiende y se retoma una vez
DESVIO_REPETIDO = "desvio_repetido"      # segunda vez: se suelta la pregunta
PIDE_PERSONA = "pide_persona"
SOLICITUD_CREADA = "solicitud_creada"
DESPEDIDA = "despedida"
TEMA_NUEVO = "tema_nuevo"

TRANSICIONES = {
    (EXPLORANDO, PIDE_DATO): RECOGIENDO,
    (EXPLORANDO, PIDE_PERSONA): CONTACTO,
    (EXPLORANDO, SOLICITUD_CREADA): ENVIADA,
    (EXPLORANDO, DESPEDIDA): CERRADA,
    (RECOGIENDO, PIDE_DATO): RECOGIENDO,
    (RECOGIENDO, DATO_RECIBIDO): RECOGIENDO,
    (RECOGIENDO, DESVIO): RECOGIENDO,
    (RECOGIENDO, DESVIO_REPETIDO): EXPLORANDO,
    (RECOGIENDO, PIDE_PERSONA): CONTACTO,
    (RECOGIENDO, SOLICITUD_CREADA): ENVIADA,
    (RECOGIENDO, DESPEDIDA): CERRADA,
    (CONTACTO, TEMA_NUEVO): EXPLORANDO,
    (CONTACTO, SOLICITUD_CREADA): ENVIADA,
    (CONTACTO, DESPEDIDA): CERRADA,
    (ENVIADA, PIDE_PERSONA): CONTACTO,
    (ENVIADA, DESPEDIDA): CERRADA,
    (ENVIADA, TEMA_NUEVO): EXPLORANDO,
    (CERRADA, TEMA_NUEVO): EXPLORANDO,
}

# Modos en los que nunca queda una pregunta pendiente.
SIN_PENDIENTE = (EXPLORANDO, CONTACTO, ENVIADA, CERRADA)


def siguiente(modo: str, evento: str) -> str:
    return TRANSICIONES.get((modo, evento), modo)


def aplicar(estado: dict, evento: str) -> str:
    """Cambia el modo del estado según la tabla; suelta la pendiente donde no cabe."""
    nuevo = siguiente(estado.get("modo") or EXPLORANDO, evento)
    estado["modo"] = nuevo
    if nuevo in SIN_PENDIENTE:
        estado["pendiente"] = None
    return nuevo
