# -*- coding: utf-8 -*-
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
from . import regex_validators as rv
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
CAMPOS_CONTACTO = [
    ("ubicacion_municipio", "¿En qué ciudad o municipio se realizaría el proyecto?"),
    ("ubicacion_zona", "¿Esa zona es urbana o rural?"),
    # Sin dirección exacta el equipo no puede llegar a la visita técnica:
    # pasa a `ProjectInquiry.direccion` y a la `Appointment.ubicacion`.
    ("direccion", "¿Cuál es la dirección exacta del lugar del trabajo? Por ejemplo: "
                  "'Carrera 9 # 4-35, barrio Valencia'. Si es zona rural, escribe la "
                  "vereda y una referencia para llegar."),
    ("area_m2", "¿Cuál es el área aproximada del proyecto, en m²?"),
    ("plazo_dias", "¿En cuánto tiempo esperas tener listo el proyecto? "
                    "Por ejemplo, '2 meses' o '15 días'."),
    ("observaciones", "¿Hay algún detalle adicional de tu proyecto que debamos tener en cuenta? (si no, escribe 'no')"),
    ("nombre", "Para que nuestro equipo te contacte, ¿cuál es tu nombre completo?"),
    ("celular", "¿Cuál es tu número de celular de contacto?"),
    ("email", "¿Cuál es tu correo electrónico?"),
    # Agendamiento de la visita: SIEMPRE el último paso, para que elegir la
    # franja y crear la cita ocurran en el mismo request (así otra
    # conversación no alcanza a tomar ese horario entre medio). Las franjas
    # (solo lunes, 8 a. m. – 7 p. m., de 2 horas) y la disponibilidad real
    # contra la agenda del panel las da el `agenda` inyectado en
    # `ConversationManager` (ver apps/agenda/disponibilidad.py); el usuario
    # elige en un menú desplegable (clave `selector` de la respuesta), no
    # escribe la fecha. Sin `agenda` (tests de lógica pura) el paso se omite.
    ("horario_visita",
     "Último paso: elige el día y la hora de tu visita técnica en el menú de abajo. "
     "Agendamos visitas los lunes, entre las 8 a. m. y las 7 p. m."),
]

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
AVISO_POLITICA_VIATICOS = (
    "Ten en cuenta: como el proyecto es fuera de Popayán o en zona rural, "
    "no cobramos una tarifa fija de visita. En su lugar, los costos de "
    "desplazamiento del equipo (transporte y, si aplica, hospedaje) se "
    "acuerdan directamente contigo antes de confirmar la visita o el "
    "proyecto — cada solicitud se evalúa caso a caso según su rentabilidad "
    "y accesibilidad."
)


def _requiere_aviso_viaticos(municipio: Optional[str], zona: Optional[str]) -> bool:
    """Regla de negocio exacta (no generada por IA): aplica viáticos si el
    municipio es distinto de Popayán, O la zona es rural — basta con una
    de las dos condiciones, no ambas. Si un dato quedó sin confirmar
    (campo saltado tras agotar reintentos, ver `MAX_REINTENTOS`), se asume
    conservadoramente el caso que SÍ requiere aviso: mejor informar de más
    en algo con implicación económica que dar por sentado que no aplica."""
    if zona != "urbana":
        return True
    return not rv.es_popayan(municipio)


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


# Botones de la confirmación de tema (ver `confirmar_tema`). Valores internos
# que ningún humano escribiría; los resuelve `router.handle_message`.
SENTINEL_TEMA_SI = "__tema_si__"
SENTINEL_TEMA_NO = "__tema_no__"


def _opciones_confirmacion_tema() -> list:
    return [
        {"label": "Sí, continuar", "value": SENTINEL_TEMA_SI},
        {"label": "No, elegir otra", "value": SENTINEL_TEMA_NO},
    ]


MAX_REINTENTOS = 2  # tras 2 intentos fallidos en un campo, se salta con gracia.

# Mensajes del paso "horario_visita" (determinísticos, nunca del LLM: es
# un compromiso de agenda con el cliente).
MENSAJE_HORARIO_USAR_MENU = (
    "Para agendar la visita, elige el día y la hora en el menú de abajo. "
    "Solo agendamos visitas los lunes, entre las 8 a. m. y las 7 p. m."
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
                 url_whatsapp: Optional[str] = None):
        """`agenda`: proveedor de franjas para el paso "horario_visita" (ver
        `apps.agenda.disponibilidad.AgendaChatbot`, que es el que inyecta
        `router.py`). Debe ofrecer `selector() -> dict | None`,
        `reservable(valor) -> dict | None` y `es_valor_de_franja(valor)`.
        `url_politica` / `url_whatsapp`: enlaces del paso de autorización de
        datos (`router.py` los resuelve con `reverse_lazy` y settings). Se
        inyectan para que este módulo siga sin depender de Django."""
        self.agenda = agenda
        self.url_politica = url_politica
        self.url_whatsapp = url_whatsapp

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
                self._resetear_sesion(sesion)
                sesion.tema_sesion = None  # otra consulta: el tema anterior ya no aplica
                return {
                    "respuesta": self.MENSAJE_BIENVENIDA,
                    "estado": "finalizado",
                    "ficha_proyecto": None,
                    "options": None,
                }
            return {
                "respuesta": "Tu solicitud ya fue registrada. Si necesitas algo más, "
                             "escribe 'nueva' para iniciar otra consulta.",
                "estado": "finalizado",
                "ficha_proyecto": None,
                "options": None,
            }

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
        quedó; si no hay nada que retomar, empieza desde cero."""
        if sesion.arbol_categoria:
            sesion.en_arbol = True
            texto, opciones = self._render_menu_actual(sesion)
            return {
                "respuesta": "Retomamos donde quedamos. " + texto,
                "estado": "arbol",
                "ficha_proyecto": None,
                "options": opciones,
            }
        return self.iniciar_arbol(sesion)

    # ------------------------------------------------------------------
    # Confirmación de tema (memoria estructurada de la sesión)
    # ------------------------------------------------------------------
    def _label_categoria(self, categoria_id: str) -> str:
        return self.CATEGORIA_LABEL_CORTO.get(categoria_id, catalogo.nombre_categoria(categoria_id))

    def confirmar_tema(self, sesion: SesionChat) -> dict:
        """El usuario quiere cotizar sin nombrar el proyecto pero la sesión ya
        tiene un `tema_sesion`: no se asume, se pregunta. La respuesta
        explícita del usuario (botones) decide — ver `responder_confirmacion_tema`."""
        categoria = sesion.tema_sesion["categoria"]
        sesion.confirmando_tema = True
        return {
            "respuesta": (
                f"Con gusto. Por lo que veníamos hablando, ¿tu solicitud es sobre "
                f"*{self._label_categoria(categoria)}*?"
            ),
            "estado": "arbol", "ficha_proyecto": None,
            "options": _opciones_confirmacion_tema(),
        }

    def responder_confirmacion_tema(self, sesion: SesionChat, valor: str) -> dict:
        sesion.confirmando_tema = False
        categoria = (sesion.tema_sesion or {}).get("categoria")
        if valor == SENTINEL_TEMA_SI and categoria and catalogo.categoria_valida(categoria):
            return self.iniciar_arbol_en_categoria(sesion, categoria)
        return self.iniciar_arbol(sesion)  # "No, elegir otra": menú normal de categorías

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
            return None
        if sesion.en_arbol:
            _, opciones = self._render_menu_actual(sesion)
            return opciones
        if sesion.en_contacto:
            campos = self._campos_contacto_efectivos(sesion)
            if 0 <= sesion.indice_contacto < len(campos):
                return self._opciones_contacto(campos[sesion.indice_contacto][0])
        if sesion.confirmando_tema and sesion.tema_sesion:
            return _opciones_confirmacion_tema()
        return None

    def selector_estado_actual(self, sesion: SesionChat) -> Optional[dict]:
        """Igual que `opciones_estado_actual`, para el menú desplegable de
        franjas: si la sesión quedó esperando el horario de la visita, se
        recalcula con la disponibilidad de AHORA (una franja pudo ocuparse
        mientras el widget estuvo cerrado)."""
        if sesion.finalizada or not sesion.en_contacto:
            return None
        campos = self._campos_contacto_efectivos(sesion)
        if 0 <= sesion.indice_contacto < len(campos):
            return self._selector_contacto(campos[sesion.indice_contacto][0])
        return None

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
        ]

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

        if sesion.indice_contacto > 0:
            sesion.indice_contacto -= 1
            sesion.reintentos_campo_actual = 0
            campo, pregunta = campos[sesion.indice_contacto]
            sesion.datos.pop(campo, None)
            # Indicadores derivados de una respuesta puntual: se recalculan
            # cuando el usuario vuelva a responder ese campo.
            if campo == "ubicacion_zona":
                sesion.datos.pop("aplica_viaticos", None)
            elif campo == "observaciones":
                sesion.datos.pop("urgencia_detectada", None)
            return {"respuesta": "Volvamos a la pregunta anterior. " + pregunta, "estado": "contacto",
                    "ficha_proyecto": None, "options": self._opciones_contacto(campo),
                    "selector": self._selector_contacto(campo)}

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
        return list(_opciones_para_campo(campo) or []) + [_opcion_volver()]

    def _selector_contacto(self, campo: str) -> Optional[dict]:
        """Menú desplegable de franjas (solo en "horario_visita")."""
        if campo != CAMPO_HORARIO_VISITA or self.agenda is None:
            return None
        return self.agenda.selector()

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
                "respuesta": intencion.respuesta_faq + "\n\nRetomando: " + texto,
                "estado": "arbol", "ficha_proyecto": None, "options": opciones,
            }

        if valor == catalogo.SENTINEL_IR_A_RAG:
            sesion.en_arbol = False
            return {
                "respuesta": (
                    "Claro, te paso con el asesor — pregúntame lo que necesites. "
                    "Cuando quieras seguir con tu cotización, solo dime "
                    "'quiero cotizar' y retomamos exactamente donde íbamos."
                ),
                "estado": "ai_handoff", "ficha_proyecto": None, "options": None,
            }

        if _es_peticion_volver(valor):
            return self._volver(sesion)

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

    def _avanzar_arbol_categoria(self, sesion: SesionChat, valor: str) -> dict:
        if valor == catalogo.ID_NO_SEGURO:
            sesion.en_arbol = False
            return {
                "respuesta": (
                    "Sin problema, te conecto con nuestro asesor para que te oriente. "
                    "Cuando ya sepas qué necesitas, dime 'quiero cotizar' para volver "
                    "al menú de opciones."
                ),
                "estado": "ai_handoff", "ficha_proyecto": None, "options": None,
            }
        if not catalogo.categoria_valida(valor):
            texto, opciones = self._render_menu_actual(sesion)
            return {"respuesta": "No reconocí esa opción. " + texto,
                    "estado": "arbol", "ficha_proyecto": None, "options": opciones}

        self._apilar_estado(sesion)
        sesion.arbol_categoria = valor
        sesion.arbol_paso = "grupo" if catalogo.grupos_de_categoria(valor) else "servicio"
        texto, opciones = self._render_menu_actual(sesion)
        return {"respuesta": texto, "estado": "arbol", "ficha_proyecto": None, "options": opciones}

    def _avanzar_arbol_grupo(self, sesion: SesionChat, valor: str) -> dict:
        grupos = catalogo.grupos_de_categoria(sesion.arbol_categoria) or {}
        if valor not in grupos:
            texto, opciones = self._render_menu_actual(sesion)
            return {"respuesta": "No reconocí esa opción. " + texto,
                    "estado": "arbol", "ficha_proyecto": None, "options": opciones}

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
            texto, opciones = self._render_menu_actual(sesion)
            return {"respuesta": "No reconocí esa opción. " + texto,
                    "estado": "arbol", "ficha_proyecto": None, "options": opciones}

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

        texto, opciones = self._render_menu_actual(sesion)
        return {"respuesta": "No reconocí esa opción. " + texto,
                "estado": "arbol", "ficha_proyecto": None, "options": opciones}

    # Prefijos de `unidad_cobro` (ver `arbol_servicios.json`) que representan
    # una tarifa POR ÁREA/LONGITUD — para estos vale la pena pedir la
    # cantidad y dar un total, a diferencia de "unidad"/"paquete"/
    # "sobrecosto" (esos precios ya son el total o no aplican por área).
    PREFIJOS_UNIDAD_AREA = ("m²", "ml")

    def _requiere_area(self, servicio: dict) -> bool:
        unidad = servicio.get("unidad_cobro") or ""
        return unidad.startswith(self.PREFIJOS_UNIDAD_AREA)

    def _tiene_precio_real(self, servicio: dict) -> bool:
        return bool(
            not servicio.get("incluido_sin_costo")
            and (servicio.get("precio_solo_mano_obra") or servicio.get("precio_con_materiales"))
        )

    def _unidad_natural(self, unidad_cobro: str) -> str:
        return "m²" if (unidad_cobro or "").startswith("m²") else "ml"

    def _resolver_servicio(self, sesion: SesionChat, servicio: dict) -> dict:
        """Cierra Fase 1 (servicio identificado) y resuelve Fase 2 (roles —
        interno, no se muestra). Si el servicio se cobra por m²/ml y tiene
        precio real, pide el área/longitud antes de cerrar (para dar un
        total, no solo la tarifa unitaria); si no, pasa directo a Fase 3."""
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
        return (
            f"Para darte un estimado del total (no solo la tarifa por {unidad_natural}), "
            f"¿cuántos {NOMBRE_UNIDAD[unidad_natural]} mide más o menos el trabajo? "
            f"Se calcula así: {perfil['como_medir']}. "
            "Si no lo sabes, elige la opción que más se parezca a tu caso."
        )

    def _opciones_area(self, sesion: SesionChat) -> list:
        unidad_natural, perfil = self._perfil_medidas(sesion)
        return [
            {"label": f"≈ {cantidad:g} {unidad_natural} · {descripcion}",
             "value": f"{PREFIJO_AREA_EJEMPLO}{cantidad:g}"}
            for cantidad, descripcion in perfil["ejemplos"]
        ] + [_opcion_volver()]

    def _avanzar_arbol_area(self, sesion: SesionChat, valor: str) -> dict:
        valor = (valor or "").strip()
        if valor.startswith(PREFIJO_AREA_EJEMPLO):
            valor = valor[len(PREFIJO_AREA_EJEMPLO):]
        cantidad = rv.extraer_cantidad(valor)
        if cantidad is None or cantidad <= 0:
            # Sin número ("no sé", "ni idea", texto suelto): nunca se deja al
            # cliente atascado — se le ofrecen las medidas de ejemplo.
            return {
                "respuesta": MENSAJE_AREA_SIN_MEDIDA,
                "estado": "arbol", "ficha_proyecto": None, "options": self._opciones_area(sesion),
            }

        self._apilar_estado(sesion)
        resultado = sesion.arbol_resultado
        resultado["area_o_longitud"] = cantidad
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
            prefijo = "" if sesion.arbol_resultado.get("area_o_longitud") else f"Perfecto: *{nombre}*.\n\n"
            return {
                "respuesta": prefijo + self._texto_pregunta_preferencia_precio(),
                "estado": "arbol", "ficha_proyecto": None,
                "options": self._opciones_preferencia_precio(),
            }
        return self._cerrar_servicio_y_preguntar_mas_info(sesion)

    def _avanzar_arbol_preferencia_precio(self, sesion: SesionChat, valor: str) -> dict:
        if valor not in (PREFERENCIA_SOLO_MANO_OBRA, PREFERENCIA_CON_MATERIALES):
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

    def _opciones_mas_info(self, sesion: SesionChat) -> list:
        # "Más información" se ofrece UNA vez por servicio: pedirla de nuevo
        # devolvería la misma respuesta y dejaba al cliente en un ciclo.
        opciones = [] if self._mas_info_ya_dada(sesion) else [
            {"label": "Más información", "value": SENTINEL_MAS_INFO},
        ]
        return opciones + [
            {"label": "Seguimos", "value": SENTINEL_SEGUIMOS},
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
        respuesta = (
            f"{self._formatear_precio_resultado(sesion.arbol_resultado)}\n\n"
            f"{self._texto_pregunta_mas_info(sesion)}"
        )
        return {"respuesta": respuesta, "estado": "arbol", "ficha_proyecto": None,
                "options": self._opciones_mas_info(sesion)}

    def _avanzar_arbol_mas_info(self, sesion: SesionChat, valor: str) -> dict:
        if valor == SENTINEL_SEGUIMOS:
            self._apilar_estado(sesion)
            sesion.arbol_paso = "agregar_servicio"
            return {
                "respuesta": self._texto_pregunta_agregar_servicio(sesion),
                "estado": "arbol", "ficha_proyecto": None,
                "options": self._opciones_agregar_servicio(),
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
            }
        texto, opciones = self._render_menu_actual(sesion)
        return {"respuesta": "No reconocí esa opción. " + texto,
                "estado": "arbol", "ficha_proyecto": None, "options": opciones}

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
        n = len(sesion.servicios_acumulados)
        plural = "servicio" if n == 1 else "servicios"
        return (
            f"Por ahora tienes {n} {plural} en tu solicitud. ¿Quieres agregar otro "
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
        texto, opciones = self._render_menu_actual(sesion)
        return {"respuesta": "No reconocí esa opción. " + texto,
                "estado": "arbol", "ficha_proyecto": None, "options": opciones}

    # ------------------------------------------------------------------
    # Autorización de tratamiento de datos (Ley 1581 de 2012)
    # ------------------------------------------------------------------
    def _texto_autorizacion_datos(self) -> str:
        return (
            "Antes de pedirte tus datos: para registrar tu solicitud necesitamos "
            "la dirección del trabajo, tu nombre, celular y correo. Los usaremos "
            "solo para contactarte y gestionar tu solicitud, tu visita técnica y tu "
            f"cotización, según nuestra [Política de privacidad]({self.url_politica}) "
            "(Ley 1581 de 2012). ¿Autorizas el tratamiento de tus datos personales "
            "para este fin?"
        )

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
        if valor == SENTINEL_ACEPTO_DATOS or frase in FRASES_ACEPTO_DATOS:
            self._apilar_estado(sesion)
            sesion.datos = {"autorizacion_datos_fecha": datetime.now(timezone.utc).isoformat()}
            resultado = self._cerrar_fase1_e_iniciar_contacto(sesion)
            resultado["respuesta"] = "¡Gracias! " + resultado["respuesta"]
            return resultado
        if valor == SENTINEL_NO_ACEPTO_DATOS or frase in FRASES_NO_ACEPTO_DATOS:
            sesion.en_arbol = False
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
                "options": [{"label": "Quiero cotizar", "value": "Quiero cotizar"}],
            }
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
        servicios = sesion.servicios_acumulados
        if len(servicios) == 1 and servicios[0].get("area_o_longitud") is not None:
            campos = [c for c in campos if c[0] != CAMPO_AREA_CONDICIONAL]
        if self.agenda is None:
            campos = [c for c in campos if c[0] != CAMPO_HORARIO_VISITA]
        return campos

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
        total_min = total_max = 0
        hay_con_precio = False
        hay_sin_precio = False
        for resultado in sesion.servicios_acumulados:
            nombre = resultado.get("nombre", "")
            if resultado.get("incluido_sin_costo"):
                lineas.append(f"• {nombre}: incluido, sin costo adicional")
                continue
            rango = self._rango_elegido_servicio(resultado)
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
        lineas.append("\n_Precio de referencia; se confirma tras la visita de inspección gratuita._")
        return "\n".join(lineas)

    def _cerrar_fase1_e_iniciar_contacto(self, sesion: SesionChat) -> dict:
        sesion.en_arbol = False
        sesion.en_contacto = True
        sesion.indice_contacto = 0
        sesion.reintentos_campo_actual = 0

        # Reutiliza el área/longitud ya capturada en Fase 1/2 (un solo
        # servicio, cobrado por m²/ml) en vez de volver a preguntarla — ver
        # `_campos_contacto_efectivos`.
        servicios = sesion.servicios_acumulados
        if len(servicios) == 1:
            area_conocida = servicios[0].get("area_o_longitud")
            if area_conocida is not None:
                sesion.datos[CAMPO_AREA_CONDICIONAL] = area_conocida

        # El resumen de servicios ya se mostró en el paso de autorización de
        # datos, justo antes de este (ver `_avanzar_arbol_agregar_servicio`).
        primer_campo, primera_pregunta = self._campos_contacto_efectivos(sesion)[0]
        respuesta = "Para que nuestro equipo revise tu solicitud y te contacte, " + primera_pregunta
        return {"respuesta": respuesta, "estado": "contacto", "ficha_proyecto": None,
                "options": self._opciones_contacto(primer_campo),
                "selector": self._selector_contacto(primer_campo)}

    def _formatear_precio_resultado(self, resultado: dict) -> str:
        nombre = resultado["nombre"]
        if resultado.get("incluido_sin_costo"):
            return f"Perfecto: *{nombre}*.\n\nEste paso no tiene costo adicional: va incluido dentro del proyecto."

        mo = resultado.get("precio_solo_mano_obra")
        con_materiales = resultado.get("precio_con_materiales")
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
            cantidad_fmt = f"{cantidad:g}"
            unidad_natural = self._unidad_natural(unidad)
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

        lineas.append("\n_Precio de referencia; se confirma tras la visita de inspección gratuita._")
        return "\n".join(lineas)

    # ------------------------------------------------------------------
    # Fase 3: captura de contacto (compartida por cualquier ruta del árbol)
    # ------------------------------------------------------------------
    def _avanzar_contacto(self, sesion: SesionChat, mensaje_usuario: str) -> dict:
        if _es_peticion_volver((mensaje_usuario or "").strip()):
            return self._volver_contacto(sesion)

        campos = self._campos_contacto_efectivos(sesion)
        campo_actual, _ = campos[sesion.indice_contacto]
        if campo_actual == CAMPO_HORARIO_VISITA:
            return self._avanzar_horario_visita(sesion, mensaje_usuario)
        resultado = rv.validar_y_normalizar(campo_actual, mensaje_usuario)

        nota_salto = ""
        if not resultado.valido:
            sesion.reintentos_campo_actual += 1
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
            sesion.datos[campo_actual] = resultado.valor_normalizado
            sesion.reintentos_campo_actual = 0
            sesion.indice_contacto += 1

        # Justo al cerrar "ubicacion_zona" (con o sin dato — ver nota_salto
        # arriba) ya se tienen ambos datos de ubicación: se resuelve la
        # política de viáticos una sola vez y se guarda el indicador para
        # la ficha final, sin esperar a que el usuario pregunte por precios.
        aviso_viaticos = ""
        if campo_actual == "ubicacion_zona":
            aplica = _requiere_aviso_viaticos(
                sesion.datos.get("ubicacion_municipio"), sesion.datos.get("ubicacion_zona")
            )
            sesion.datos["aplica_viaticos"] = aplica
            if aplica:
                aviso_viaticos = AVISO_POLITICA_VIATICOS + "\n\n"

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

        prefijo = nota_salto + aviso_viaticos + aviso_urgencia
        if sesion.indice_contacto >= len(campos):
            return self._finalizar_solicitud(sesion, prefijo)

        siguiente_campo, siguiente_pregunta = campos[sesion.indice_contacto]
        selector = self._selector_contacto(siguiente_campo)
        if siguiente_campo == CAMPO_HORARIO_VISITA and selector is None:
            # Ningún lunes del rango tiene franjas libres: no se deja al
            # cliente atascado frente a un menú vacío.
            sesion.datos[CAMPO_HORARIO_VISITA] = None
            sesion.indice_contacto += 1
            return self._finalizar_solicitud(sesion, prefijo + NOTA_HORARIO_SIN_FRANJAS)
        return {"respuesta": prefijo + siguiente_pregunta, "estado": "contacto",
                "ficha_proyecto": None, "options": self._opciones_contacto(siguiente_campo),
                "selector": selector}

    def _avanzar_horario_visita(self, sesion: SesionChat, mensaje_usuario: str) -> dict:
        """Paso "horario_visita": solo acepta una franja del menú que siga
        libre en la agenda real en este instante. Una franja que se ocupó
        mientras el cliente decidía no cuenta como reintento (no fue un
        error suyo): se le vuelve a mostrar el menú actualizado. Texto
        escrito a mano sí cuenta, y tras `MAX_REINTENTOS` se cierra la
        solicitud sin fecha (el admin la agenda desde el panel)."""
        valor = (mensaje_usuario or "").strip()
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
        ficha = self._generar_ficha_proyecto(sesion)
        sesion.finalizada = True
        etiqueta = sesion.datos.get("horario_visita_etiqueta") if sesion.datos.get(CAMPO_HORARIO_VISITA) else None
        if etiqueta:
            cierre = (
                f"¡Listo! Registré tu solicitud y separé tu visita técnica para el "
                f"{etiqueta[:1].lower()}{etiqueta[1:]}. Nuestro equipo te contactará "
                "para confirmarla. ¡Gracias por confiar en p8!"
            )
        else:
            cierre = (
                "¡Listo! Registré tu solicitud correctamente. Nuestro equipo la "
                "revisará y te contactaremos para agendar la visita técnica y "
                "confirmar los detalles. ¡Gracias por confiar en p8!"
            )
        return {"respuesta": prefijo + cierre, "estado": "finalizado", "ficha_proyecto": ficha, "options": None}

    # ------------------------------------------------------------------
    def _monto_mo(self, resultado: dict) -> Optional[dict]:
        """Monto de "solo mano de obra" de ESTE servicio (total si tenía
        área/longitud, tarifa base si no) — independiente de cuál
        preferencia haya elegido el cliente, igual que ya guardaba
        `arbol_resultado` para uso interno del equipo."""
        if resultado.get("area_o_longitud"):
            return resultado.get("precio_total_solo_mano_obra")
        return resultado.get("precio_solo_mano_obra")

    def _monto_cm(self, resultado: dict) -> Optional[dict]:
        if resultado.get("area_o_longitud"):
            return resultado.get("precio_total_con_materiales")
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
            "observaciones": datos.get("observaciones") or "",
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
            "ubicacion_zona": datos.get("ubicacion_zona"),
            "direccion": datos.get("direccion") or "",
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
        }


def normalizar_simple(texto: str) -> str:
    return (texto or "").strip().lower()
