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
        -> Fase 3: captura de contacto (observaciones, nombre, celular,
           correo) -> ficha de proyecto

En cualquier punto de la Fase 1/2, el usuario puede tocar "Tengo una duda,
hablar con el asesor" para pasar a modo IA sin perder el punto del árbol
donde iba (`router.py` lo retoma con `reanudar_o_iniciar_arbol`).

Independiente de Django: trabaja en memoria sobre un `SesionChat` que el
llamador (`router.py`) reconstruye/persiste turno a turno a partir del
campo `ChatSession.intake_state` (JSON), en vez de depender de cookies de
sesión de Django.
"""

from dataclasses import dataclass, field
from typing import Optional

from . import regex_validators as rv
from . import servicios_catalogo as catalogo
from .nlp_engine import clasificar_intencion, Intencion


# Fase 3: reutiliza la captura de contacto que ya existía para la vieja
# entrevista de 8 preguntas (retirada — ver Paso 3 del rediseño). Los dos
# primeros campos (ubicación) son nuevos: se piden antes de "observaciones"
# porque son información del PROYECTO, no de contacto personal, y disparan
# la política de viáticos (ver `_requiere_aviso_viaticos`) antes de seguir.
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
    ("observaciones", "¿Hay algún detalle adicional de tu proyecto que debamos tener en cuenta? (si no, escribe 'no')"),
    ("nombre", "Para que nuestro equipo te contacte, ¿cuál es tu nombre completo?"),
    ("celular", "¿Cuál es tu número de celular de contacto?"),
    ("email", "Por último, ¿cuál es tu correo electrónico?"),
]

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


# Valores de botón para la pregunta de preferencia de modelo de precio (ver
# `_resolver_precio_o_continuar`): solo se pregunta cuando el servicio
# resuelto tiene AMBOS niveles de precio disponibles; si solo tiene uno
# (ej. demoliciones, "solo mano de obra"), se sigue dando ese único total
# directo, sin preguntar nada.
PREFERENCIA_SOLO_MANO_OBRA = "solo_mano_obra"
PREFERENCIA_CON_MATERIALES = "con_materiales"


@dataclass
class SesionChat:
    """Estado de la conversación estructurada para una sesión de chat. Se
    reconstruye en cada request a partir de `ChatSession.intake_state` — no
    conserva historial de mensajes (eso ya lo guarda `ChatSession`/
    `ChatMessage`)."""

    # --- Fase 1/2: árbol de servicios ---
    en_arbol: bool = False
    arbol_paso: str = "categoria"  # "categoria" | "grupo" | "servicio" | "desambiguacion"
    arbol_categoria: Optional[str] = None
    arbol_grupo: Optional[str] = None
    arbol_candidatos: list = field(default_factory=list)
    arbol_resultado: Optional[dict] = None  # servicio resuelto + roles + precio, listo para Fase 3

    # --- Fase 3: captura de contacto (compartida por cualquier ruta) ---
    en_contacto: bool = False
    indice_contacto: int = 0
    datos: dict = field(default_factory=dict)

    finalizada: bool = False
    reintentos_campo_actual: int = 0


MAX_REINTENTOS = 2  # tras 2 intentos fallidos en un campo, se salta con gracia.


class ConversationManager:
    """
    Orquesta el flujo completo: saludo -> FAQ libre -> árbol de servicios
    (Fase 1/2) -> datos de contacto (Fase 3) -> ficha de proyecto (dict
    listo para persistir, ver `apps/chatbot/views.py`).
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
        sesion.arbol_candidatos = []
        sesion.arbol_resultado = None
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
        sesion.arbol_candidatos = []
        sesion.arbol_resultado = None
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

    def es_token_de_arbol(self, valor: str) -> bool:
        """True si `valor` es exactamente el id de una categoría del árbol
        (o el sentinel "no estoy seguro") — cadenas que ningún humano
        escribiría a mano, solo pueden venir de tocar un botón. Usado por
        `router.py` como red de seguridad: ver `recuperar_token_arbol`."""
        valor = (valor or "").strip()
        return bool(valor) and (valor == catalogo.ID_NO_SEGURO or catalogo.categoria_valida(valor))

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
        if sesion.en_arbol:
            _, opciones = self._render_menu_actual(sesion)
            return opciones
        return None

    def _render_menu_actual(self, sesion: SesionChat) -> tuple[str, Optional[list]]:
        if sesion.arbol_paso == "grupo" and sesion.arbol_categoria:
            return self._texto_menu_grupo(sesion), self._opciones_grupo(sesion)
        if sesion.arbol_paso in ("servicio", "desambiguacion") and sesion.arbol_categoria:
            return self._texto_menu_servicio(sesion), self._opciones_servicio(sesion)
        if sesion.arbol_paso == "area" and sesion.arbol_resultado:
            return self._texto_pregunta_area(sesion), None
        if sesion.arbol_paso == "preferencia_precio" and sesion.arbol_resultado:
            return self._texto_pregunta_preferencia_precio(), self._opciones_preferencia_precio()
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
        return opciones

    def _texto_menu_servicio(self, sesion: SesionChat) -> str:
        return "Elige la opción que mejor describa el trabajo específico:"

    def _servicios_del_menu_actual(self, sesion: SesionChat) -> list:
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
        return opciones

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

        if sesion.arbol_paso == "categoria":
            return self._avanzar_arbol_categoria(sesion, valor)
        if sesion.arbol_paso == "grupo":
            return self._avanzar_arbol_grupo(sesion, valor)
        if sesion.arbol_paso == "area":
            return self._avanzar_arbol_area(sesion, valor)
        if sesion.arbol_paso == "preferencia_precio":
            return self._avanzar_arbol_preferencia_precio(sesion, valor)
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

        sesion.arbol_grupo = valor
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
            sesion.arbol_paso = "desambiguacion"
            sesion.arbol_candidatos = [c["id"] for c in candidatos]
            opciones = [{"label": c["nombre"], "value": c["id"]} for c in candidatos]
            opciones.append(_opcion_ir_a_rag())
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
                "estado": "arbol", "ficha_proyecto": None, "options": None,
            }

        return self._resolver_precio_o_continuar(sesion)

    def _texto_pregunta_area(self, sesion: SesionChat) -> str:
        unidad_natural = self._unidad_natural(sesion.arbol_resultado.get("unidad_cobro"))
        return (
            f"Para darte un estimado del total (no solo la tarifa por {unidad_natural}), "
            f"¿cuál es el área o longitud aproximada del trabajo, en {unidad_natural}?"
        )

    def _avanzar_arbol_area(self, sesion: SesionChat, valor: str) -> dict:
        cantidad = rv.extraer_cantidad(valor)
        if cantidad is None or cantidad <= 0:
            return {
                "respuesta": "No logré leer esa cantidad. " + self._texto_pregunta_area(sesion),
                "estado": "arbol", "ficha_proyecto": None, "options": None,
            }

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
        ]

    def _resolver_precio_o_continuar(self, sesion: SesionChat) -> dict:
        """Cierra Fase 1/2 y decide si hace falta preguntar preferencia de
        modelo de precio antes de pasar a Fase 3: solo cuando el servicio
        resuelto tiene AMBOS niveles disponibles (addendum). Si solo tiene
        uno, sigue directo a contacto con el único total posible, como ya
        funcionaba antes de este cambio."""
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
        return self._cerrar_fase1_e_iniciar_contacto(sesion)

    def _avanzar_arbol_preferencia_precio(self, sesion: SesionChat, valor: str) -> dict:
        if valor not in (PREFERENCIA_SOLO_MANO_OBRA, PREFERENCIA_CON_MATERIALES):
            return {
                "respuesta": "No reconocí esa opción. " + self._texto_pregunta_preferencia_precio(),
                "estado": "arbol", "ficha_proyecto": None,
                "options": self._opciones_preferencia_precio(),
            }
        sesion.arbol_resultado["preferencia_precio"] = valor
        return self._cerrar_fase1_e_iniciar_contacto(sesion)

    def _cerrar_fase1_e_iniciar_contacto(self, sesion: SesionChat) -> dict:
        sesion.en_arbol = False
        sesion.en_contacto = True
        sesion.indice_contacto = 0
        sesion.reintentos_campo_actual = 0

        primer_campo, primera_pregunta = CAMPOS_CONTACTO[0]
        respuesta = (
            f"{self._formatear_precio_resultado(sesion.arbol_resultado)}\n\n"
            "Para que nuestro equipo revise tu solicitud y te contacte, "
            + primera_pregunta
        )
        return {"respuesta": respuesta, "estado": "contacto", "ficha_proyecto": None,
                "options": _opciones_para_campo(primer_campo)}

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
                lineas.append(
                    f"• Solo mano de obra: {rv.formatear_cop(total_mo['min'])} – {rv.formatear_cop(total_mo['max'])}"
                )
            if total_con_mat and mostrar_materiales:
                lineas.append(
                    f"• Mano de obra + materiales: {rv.formatear_cop(total_con_mat['min'])} – "
                    f"{rv.formatear_cop(total_con_mat['max'])}"
                )
        else:
            sufijo_unidad = f" por {unidad}" if unidad and unidad not in ("paquete", "sobrecosto") else ""
            lineas.append("Rango de referencia:")
            if mo and mostrar_mo:
                lineas.append(
                    f"• Solo mano de obra: {rv.formatear_cop(mo['min'])} – {rv.formatear_cop(mo['max'])}{sufijo_unidad}"
                )
            if con_materiales and mostrar_materiales:
                lineas.append(
                    f"• Mano de obra + materiales: {rv.formatear_cop(con_materiales['min'])} – "
                    f"{rv.formatear_cop(con_materiales['max'])}{sufijo_unidad}"
                )

        lineas.append("\n_Precio de referencia; se confirma tras la visita de inspección gratuita._")
        return "\n".join(lineas)

    # ------------------------------------------------------------------
    # Fase 3: captura de contacto (compartida por cualquier ruta del árbol)
    # ------------------------------------------------------------------
    def _avanzar_contacto(self, sesion: SesionChat, mensaje_usuario: str) -> dict:
        campo_actual, _ = CAMPOS_CONTACTO[sesion.indice_contacto]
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
                        "ficha_proyecto": None, "options": _opciones_para_campo(campo_actual)}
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

        if sesion.indice_contacto >= len(CAMPOS_CONTACTO):
            ficha = self._generar_ficha_proyecto(sesion)
            sesion.finalizada = True
            respuesta = nota_salto + aviso_viaticos + aviso_urgencia + (
                "¡Listo! Registré tu solicitud correctamente. Nuestro equipo la "
                "revisará y te contactaremos para agendar la visita técnica y "
                "confirmar los detalles. ¡Gracias por confiar en p8!"
            )
            return {"respuesta": respuesta, "estado": "finalizado", "ficha_proyecto": ficha, "options": None}

        siguiente_campo, siguiente_pregunta = CAMPOS_CONTACTO[sesion.indice_contacto]
        return {"respuesta": nota_salto + aviso_viaticos + aviso_urgencia + siguiente_pregunta, "estado": "contacto",
                "ficha_proyecto": None, "options": _opciones_para_campo(siguiente_campo)}

    # ------------------------------------------------------------------
    def _generar_ficha_proyecto(self, sesion: SesionChat) -> dict:
        """Consolida lo levantado por el árbol + Fase 3, lista para
        persistir vía `ProjectInquiry` (ver `apps/portal/models.py`)."""
        datos = sesion.datos
        resultado = sesion.arbol_resultado or {}

        sin_precio = (
            bool(resultado)
            and not resultado.get("incluido_sin_costo")
            and resultado.get("precio_solo_mano_obra") is None
            and resultado.get("precio_con_materiales") is None
        )

        tipo_proyecto = "otro"
        if resultado.get("documento_fuente", "").startswith("Servicios_Remodelacion"):
            tipo_proyecto = "remodelacion"
        elif resultado.get("documento_fuente", "").startswith("Servicios_Construccion"):
            tipo_proyecto = "obra_nueva"

        return {
            "cliente_nombre": datos.get("nombre"),
            "cliente_email": datos.get("email"),
            "cliente_telefono": datos.get("celular"),
            "observaciones": datos.get("observaciones") or "",
            "ubicacion_municipio": datos.get("ubicacion_municipio") or "",
            "ubicacion_zona": datos.get("ubicacion_zona"),
            "aplica_viaticos": bool(datos.get("aplica_viaticos")),
            "tipo_proyecto": tipo_proyecto,
            "descripcion": resultado.get("nombre") or "",
            "servicio_ids": [resultado["servicio_id"]] if resultado.get("servicio_id") else [],
            "categoria_servicio": resultado.get("categoria") or "",
            "roles_identificados": resultado.get("roles") or [],
            "precio_solo_mano_obra": resultado.get("precio_solo_mano_obra"),
            "precio_con_materiales": resultado.get("precio_con_materiales"),
            "area_o_longitud": resultado.get("area_o_longitud"),
            "precio_total_solo_mano_obra": resultado.get("precio_total_solo_mano_obra"),
            "precio_total_con_materiales": resultado.get("precio_total_con_materiales"),
            "cotizacion_tras_visita": sin_precio,
            "urgencia_detectada": datos.get("urgencia_detectada") or rv.URGENCIA_NORMAL,
        }


def normalizar_simple(texto: str) -> str:
    return (texto or "").strip().lower()
