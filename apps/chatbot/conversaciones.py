# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/conversaciones.py
# -----------------------------------------------------------------------------
# Apoyo de la pantalla "Conversaciones" del panel (views_panel.py):
# - etiqueta_ultimo_paso: texto legible de ChatSession.ultimo_paso. Paso
#   nuevo en router._ultimo_paso -> agrega aquí su etiqueta.
# - transcripcion: mensajes como los vio el cliente (display_content), con
#   celulares y correos ocultos si la sesión no autorizó sus datos.
# - preguntas_sin_responder: lo que el cliente preguntó y el chat no pudo
#   responder (respuesta con el respaldo cálido o motivo "sin_dato"). Se lee
#   de los mensajes, sin campos nuevos; lo muestra la ficha de la solicitud.
# Probar: python manage.py test apps.chatbot.test_conversaciones
# =============================================================================
from .engine.quejas import ETIQUETAS as ETIQUETAS_QUEJA
from .engine.rules.conversation_manager import ETIQUETAS_CAMPO
from .privacidad import autorizo_datos, texto_para_transcripcion

ETIQUETAS_PASO = {
    'inicio': 'Inicio',
    'asesor_ia': 'Hablando con el asesor',
    'resumen': 'Revisando el resumen',
    'contacto': 'Datos de contacto',
    'conversacion_cerrada': 'Conversación cerrada',
    'solicitud_registrada': 'Solicitud registrada',
}
ETIQUETAS_ARBOL = {
    'categoria': 'elegir categoría',
    'grupo': 'elegir grupo',
    'subgrupo': 'elegir subgrupo',
    'servicio': 'elegir servicio',
    'desambiguacion': 'aclarar el servicio',
    'area': 'medidas',
    'preferencia_precio': 'materiales o solo mano de obra',
    'mas_info': 'más información',
    'agregar_servicio': 'agregar otro servicio',
    'autorizacion_datos': 'autorización de datos',
}
ETIQUETAS_CONTACTO = {**ETIQUETAS_CAMPO, 'horario_visita': 'Horario de la visita'}


def preguntas_sin_responder(session) -> list[str]:
    """Mensajes del cliente cuya respuesta fue el respaldo (respaldo cálido
    o pregunta sin dato aprobado), en orden y sin repetir."""
    from .engine import duda_segura
    from .models import ChatMessage
    if session is None:
        return []
    autorizada = autorizo_datos(session)
    salida, ultimo_cliente = [], None
    for m in session.messages.order_by('timestamp', 'pk'):
        if m.role == 'user':
            ultimo_cliente = m
            continue
        sin_responder = (m.motivo_descarte == duda_segura.MOTIVO_SIN_DATO
                         or (m.origen == ChatMessage.Origen.RESPALDO and duda_segura.es_respaldo(m.content)))
        if not sin_responder or ultimo_cliente is None:
            continue
        texto = (ultimo_cliente.display_content or ultimo_cliente.content or '').strip()
        if not texto or texto.startswith('__'):
            continue
        if not autorizada:
            texto = texto_para_transcripcion(session, texto)
        if texto not in salida:
            salida.append(texto)
        ultimo_cliente = None
    return salida


def etiqueta_ultimo_paso(valor: str) -> str:
    if not valor:
        return 'Sin registrar'
    if valor in ETIQUETAS_PASO:
        return ETIQUETAS_PASO[valor]
    if valor.startswith('arbol_'):
        paso = valor[len('arbol_'):]
        return f"Cotización: {ETIQUETAS_ARBOL.get(paso, paso.replace('_', ' '))}"
    if valor.startswith('contacto_'):
        campo = valor[len('contacto_'):]
        return f"Datos: {ETIQUETAS_CONTACTO.get(campo, campo.replace('_', ' ')).lower()}"
    return valor.replace('_', ' ').capitalize()


def transcripcion(session) -> list[dict]:
    """[{role, texto, timestamp, origen, duracion_ms, motivo_descarte, es_queja, tipo_queja,
    nivel_queja}] en orden. El texto es
    el que vio el cliente (etiqueta del botón, no su valor interno) y, si
    la sesión no autorizó el tratamiento de datos, sin celulares ni correos
    (aunque un mensaje viejo se hubiera guardado completo)."""
    autorizada = autorizo_datos(session)
    mensajes = []
    for m in session.messages.all():
        texto = m.display_content or m.content
        if not autorizada:
            texto = texto_para_transcripcion(session, texto)
        mensajes.append({
            'role': m.role, 'texto': texto, 'timestamp': m.timestamp,
            'origen': m.get_origen_display() if m.origen else '', 'duracion_ms': m.duracion_ms,
            'motivo_descarte': m.motivo_descarte,
            # Alertas de conversación: queja del cliente (tipo y nivel).
            'es_queja': m.es_queja, 'tipo_queja': ETIQUETAS_QUEJA.get(m.tipo_queja, m.tipo_queja),
            'nivel_queja': m.nivel_queja,
        })
    return mensajes
