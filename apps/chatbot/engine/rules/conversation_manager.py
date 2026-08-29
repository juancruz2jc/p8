# -*- coding: utf-8 -*-
"""
conversation_manager.py
========================
Máquina de estados (FSM) que implementa la entrevista de diagnóstico del
motor de reglas: saludo -> FAQ libre -> entrevista de perfil de proyecto
(8 campos) -> datos de contacto -> confirmación -> ficha de proyecto.

Independiente de Django: trabaja en memoria sobre un `SesionChat` que el
llamador (`router.py`) reconstruye/persiste turno a turno a partir del
campo `ChatSession.intake_state` (JSON), en vez de depender de cookies de
sesión de Django.
"""

from dataclasses import dataclass, field
from typing import Optional

from . import regex_validators as rv
from .nlp_engine import clasificar_intencion, Intencion


# Orden de la entrevista: tipo, descripción, área, ubicación, zona,
# presupuesto, plazo, observaciones — seguido de los datos de contacto.
CAMPOS_ENTREVISTA = [
    ("tipo_proyecto", "¿Tu proyecto es una obra nueva o una remodelación? Cuéntame un poco qué tienes en mente."),
    ("descripcion", "Cuéntame con más detalle qué te gustaría hacer (ej. qué espacios, qué cambios)."),
    ("area_m2", "¿Cuál es el área aproximada del proyecto, en metros cuadrados?"),
    ("ubicacion_municipio", "¿En qué ciudad o municipio se ubica el predio?"),
    ("ubicacion_zona", "¿Esa ubicación es zona urbana o rural?"),
    ("presupuesto", "¿Tienes un presupuesto estimado para el proyecto?"),
    ("plazo_dias", "¿En cuánto tiempo esperas tener el proyecto listo?"),
    ("observaciones", "¿Alguna observación adicional que debamos tener en cuenta?"),
]

CAMPOS_CONTACTO = [
    ("nombre", "Para terminar, ¿cuál es tu nombre completo?"),
    ("celular", "¿Cuál es tu número de celular de contacto?"),
    ("email", "Por último, ¿cuál es tu correo electrónico?"),
]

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

# Se antepone a la siguiente pregunta justo cuando se captura un municipio
# distinto a Popayán (ver `_avanzar_entrevista`): en ese punto ya sabemos
# con certeza la ciudad (viene del campo `ubicacion_municipio` recién
# validado), así que es el lugar más confiable para avisar la política real
# de cobertura nacional, en vez de adivinar la ciudad a partir del mensaje
# libre con el que arrancó la entrevista.
NOTA_COBERTURA_FUERA_POPAYAN = (
    "Como el proyecto no es en Popayán: igual trabajamos en toda Colombia, "
    "evaluando cada solicitud según la rentabilidad y accesibilidad del "
    "lugar, y los viáticos de desplazamiento se acuerdan directamente "
    "contigo antes de confirmar la visita. Sigamos con el resto de datos. "
)


@dataclass
class SesionChat:
    """Estado de la entrevista para una sesión de chat. Se reconstruye en
    cada request a partir de `ChatSession.intake_state` — no conserva
    historial de mensajes (eso ya lo guarda `ChatSession`/`ChatMessage`)."""
    en_entrevista: bool = False
    indice_campo: int = 0
    en_contacto: bool = False
    indice_contacto: int = 0
    datos: dict = field(default_factory=dict)
    finalizada: bool = False
    reintentos_campo_actual: int = 0


MAX_REINTENTOS = 2  # tras 2 intentos fallidos en un campo, se salta con gracia.


class ConversationManager:
    """
    Orquesta el flujo completo: saludo -> FAQ libre -> entrevista -> datos
    de contacto -> confirmación -> ficha de proyecto (dict listo para
    persistir como `ProjectInquiry`).
    """

    MENSAJE_BIENVENIDA = MENSAJE_BIENVENIDA

    # ------------------------------------------------------------------
    # Punto de entrada principal
    # ------------------------------------------------------------------
    def procesar_mensaje(self, sesion: SesionChat, mensaje_usuario: str) -> dict:
        """
        Devuelve un dict:
            {
                "respuesta": str,
                "estado": "faq" | "entrevista" | "contacto" | "finalizado",
                "ficha_proyecto": dict | None   # solo cuando la solicitud se completa
            }
        """
        if sesion.finalizada:
            respuesta = (
                "Tu solicitud ya fue registrada. Si necesitas algo más, "
                "escribe 'nueva' para iniciar otra consulta."
            )
            if normalizar_simple(mensaje_usuario) == "nueva":
                sesion.en_entrevista = False
                sesion.indice_campo = 0
                sesion.en_contacto = False
                sesion.indice_contacto = 0
                sesion.datos = {}
                sesion.finalizada = False
                sesion.reintentos_campo_actual = 0
                respuesta = self.MENSAJE_BIENVENIDA
            return {"respuesta": respuesta, "estado": "finalizado", "ficha_proyecto": None}

        # Si está dentro de la entrevista o capturando contacto, el turno
        # se dedica primero a intentar avanzar ese flujo.
        if sesion.en_entrevista:
            return self._avanzar_entrevista(sesion, mensaje_usuario)
        if sesion.en_contacto:
            return self._avanzar_contacto(sesion, mensaje_usuario)

        # Fuera de flujo estructurado: clasificar intención libremente.
        intencion = clasificar_intencion(mensaje_usuario)
        return self._responder_por_intencion(sesion, intencion)

    # ------------------------------------------------------------------
    def _responder_por_intencion(self, sesion: SesionChat, intencion: Intencion) -> dict:
        if intencion.nombre == "vacio":
            respuesta = "No recibí ningún mensaje, ¿puedes escribir de nuevo?"

        elif intencion.nombre == "saludo":
            respuesta = self.MENSAJE_BIENVENIDA

        elif intencion.nombre == "despedida":
            respuesta = "¡Con gusto! Cualquier duda, aquí estaré. ¡Que tengas buen día!"

        elif intencion.nombre == "iniciar_entrevista":
            sesion.en_entrevista = True
            sesion.indice_campo = 0
            respuesta = (
                "¡Perfecto! Vamos a construir tu ficha de proyecto con algunas "
                "preguntas rápidas. " + CAMPOS_ENTREVISTA[0][1]
            )

        elif intencion.nombre == "faq":
            respuesta = (
                intencion.respuesta_faq
                + "\n\n¿Quieres que iniciemos una cotización para tu proyecto? "
                  "Solo dime 'quiero cotizar'."
            )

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

        return {"respuesta": respuesta, "estado": "faq", "ficha_proyecto": None}

    # ------------------------------------------------------------------
    def _avanzar_entrevista(self, sesion: SesionChat, mensaje_usuario: str) -> dict:
        # Permite responder una FAQ en medio de la entrevista sin perder
        # el estado.
        intencion = clasificar_intencion(mensaje_usuario, modo_estructurado=True)
        if intencion.nombre == "cancelar":
            sesion.en_entrevista = False
            sesion.indice_campo = 0
            respuesta = "Sin problema, cancelé la solicitud. ¿En qué más te puedo ayudar?"
            return {"respuesta": respuesta, "estado": "faq", "ficha_proyecto": None}

        if intencion.nombre == "faq":
            _, pregunta_actual = CAMPOS_ENTREVISTA[sesion.indice_campo]
            respuesta = intencion.respuesta_faq + f"\n\nRetomando: {pregunta_actual}"
            return {"respuesta": respuesta, "estado": "entrevista", "ficha_proyecto": None}

        campo_actual, _ = CAMPOS_ENTREVISTA[sesion.indice_campo]
        resultado = rv.validar_y_normalizar(campo_actual, mensaje_usuario)

        if not resultado.valido:
            sesion.reintentos_campo_actual += 1
            if sesion.reintentos_campo_actual >= MAX_REINTENTOS:
                # No romper la sesión: saltar el campo con gracia.
                respuesta = (
                    "No hay problema, seguimos con el resto y lo confirmamos "
                    "contigo más adelante. " +
                    self._siguiente_pregunta_entrevista(sesion, saltar=True)
                )
            else:
                respuesta = resultado.mensaje_error
            return {"respuesta": respuesta, "estado": "entrevista", "ficha_proyecto": None}

        sesion.datos[campo_actual] = resultado.valor_normalizado
        sesion.reintentos_campo_actual = 0
        sesion.indice_campo += 1

        nota_cobertura = ""
        if campo_actual == "ubicacion_municipio" and rv.normalizar(resultado.valor_normalizado) != "popayan":
            nota_cobertura = NOTA_COBERTURA_FUERA_POPAYAN

        if sesion.indice_campo >= len(CAMPOS_ENTREVISTA):
            # Suficiente información: cerrar entrevista y pedir contacto.
            sesion.en_entrevista = False
            sesion.en_contacto = True
            sesion.indice_contacto = 0
            respuesta = nota_cobertura + (
                "¡Gracias! Ya tengo el panorama de tu proyecto. Ahora necesito "
                "tus datos de contacto para que nuestro equipo revise la "
                "solicitud. " + CAMPOS_CONTACTO[0][1]
            )
        else:
            respuesta = nota_cobertura + self._siguiente_pregunta_entrevista(sesion)

        return {"respuesta": respuesta, "estado": "entrevista", "ficha_proyecto": None}

    def _siguiente_pregunta_entrevista(self, sesion: SesionChat, saltar: bool = False) -> str:
        if saltar:
            sesion.datos.setdefault(CAMPOS_ENTREVISTA[sesion.indice_campo][0], None)
            sesion.indice_campo += 1
            sesion.reintentos_campo_actual = 0
            if sesion.indice_campo >= len(CAMPOS_ENTREVISTA):
                sesion.en_entrevista = False
                sesion.en_contacto = True
                return CAMPOS_CONTACTO[0][1]
        _, pregunta = CAMPOS_ENTREVISTA[sesion.indice_campo]
        return pregunta

    # ------------------------------------------------------------------
    def _avanzar_contacto(self, sesion: SesionChat, mensaje_usuario: str) -> dict:
        campo_actual, _ = CAMPOS_CONTACTO[sesion.indice_contacto]
        resultado = rv.validar_y_normalizar(campo_actual, mensaje_usuario)

        nota_salto = ""
        if not resultado.valido:
            sesion.reintentos_campo_actual += 1
            if sesion.reintentos_campo_actual >= MAX_REINTENTOS:
                # Nota: se antepone a la siguiente pregunta más abajo (en vez
                # de retornarse aquí directamente) para que el usuario sí la
                # vea — antes quedaba en una variable que el `return` final
                # de esta función nunca llegaba a usar.
                nota_salto = (
                    "No hay problema, seguimos con el resto y ese dato te lo "
                    "confirmamos directamente más adelante. "
                )
                sesion.datos.setdefault(campo_actual, None)
                sesion.indice_contacto += 1
                sesion.reintentos_campo_actual = 0
            else:
                respuesta = resultado.mensaje_error
                return {"respuesta": respuesta, "estado": "contacto", "ficha_proyecto": None}
        else:
            sesion.datos[campo_actual] = resultado.valor_normalizado
            sesion.reintentos_campo_actual = 0
            sesion.indice_contacto += 1

        if sesion.indice_contacto >= len(CAMPOS_CONTACTO):
            ficha = self._generar_ficha_proyecto(sesion)
            sesion.finalizada = True
            resumen_presupuesto = ""
            if ficha.get("presupuesto_cliente"):
                resumen_presupuesto = (
                    f" (presupuesto estimado: {rv.formatear_cop(ficha['presupuesto_cliente'])})"
                )
            respuesta = nota_salto + (
                "¡Listo! Registré tu solicitud correctamente" + resumen_presupuesto +
                ". Nuestro equipo la revisará y, si es aprobada, te contactaremos "
                "por correo para agendar la visita técnica. ¡Gracias por confiar en p8!"
            )
            return {"respuesta": respuesta, "estado": "finalizado", "ficha_proyecto": ficha}

        _, siguiente_pregunta = CAMPOS_CONTACTO[sesion.indice_contacto]
        return {"respuesta": nota_salto + siguiente_pregunta, "estado": "contacto", "ficha_proyecto": None}

    # ------------------------------------------------------------------
    def _generar_ficha_proyecto(self, sesion: SesionChat) -> dict:
        """Consolida la información levantada en la entrevista, lista para
        persistir vía `ProjectInquiry` (ver `apps/portal/models.py`)."""
        datos = sesion.datos
        return {
            "cliente_nombre": datos.get("nombre"),
            "cliente_email": datos.get("email"),
            "cliente_telefono": datos.get("celular"),
            "tipo_proyecto": datos.get("tipo_proyecto"),
            "descripcion": datos.get("descripcion"),
            "area_m2": datos.get("area_m2"),
            "presupuesto_cliente": datos.get("presupuesto"),
            "ubicacion_municipio": datos.get("ubicacion_municipio"),
            "ubicacion_zona": datos.get("ubicacion_zona"),
            "plazo_dias": datos.get("plazo_dias"),
            "observaciones": datos.get("observaciones"),
        }


def normalizar_simple(texto: str) -> str:
    return (texto or "").strip().lower()
