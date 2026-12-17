# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/config_efectiva.py  (N54)
# -----------------------------------------------------------------------------
# La configuración EFECTIVA del chatbot en este proceso (ajustes de Django más
# los interruptores que se leen del entorno), sin claves: de las claves solo
# se dice si hay una. La usan:
#   - python manage.py config_chatbot [--json]   (banner de start_produccion.ps1)
#   - tests/diagnostico/test_config_chatbot.py   (producción = piloto)
# Si agregas un ajuste que cambie cómo responde el chat, agrégalo a AJUSTES.
# DISTINTAS_A_PROPOSITO: lo que producción y el piloto tienen distinto a
# propósito (topes de solicitudes y precarga); el resto debe ser igual.
# N57B: correo() informa también CORREO_ACTIVO y la cuenta (sin la clave).
# =============================================================================
"""Configuración efectiva del chatbot (sin claves)."""

import os

from django.conf import settings

# Ajustes de settings que afectan al chat (nombre = atributo de settings).
AJUSTES = (
    # Proveedor y modo
    'LLM_MODO', 'LLM_PROVEEDOR', 'LLM_RESPALDO_LOCAL',
    # Groq (nube 1)
    'LLM_NUBE_URL_BASE', 'LLM_NUBE_MODELO', 'LLM_NUBE_MODELOS', 'LLM_NUBE_MODELO_RESPALDO',
    'LLM_NUBE_AJUSTES_POR_MODELO', 'LLM_NUBE_ESFUERZO', 'LLM_NUBE_MAX_TOKENS',
    'LLM_NUBE_OCULTAR_RAZONAMIENTO', 'LLM_NUBE_FRAGIL_MIN',
    'LLM_NUBE_TPM_MAX', 'LLM_NUBE_TPD_MAX', 'LLM_NUBE_RPM_MAX', 'LLM_NUBE_RPD_MAX',
    'LLM_NUBE_LIMITES_POR_MODELO', 'LLM_NUBE_RESERVA_SALIDA',
    'LLM_TIMEOUT_NUBE_S', 'LLM_CONDUCTOR_TIMEOUT_S', 'LLM_PRESUPUESTO_TURNO_S',
    'LLM_MAX_CONCURRENTES', 'LLM_MAX_CONCURRENTES_NUBE', 'LLM_MAX_CONCURRENTES_LOCAL',
    'LLM_INTERRUPTOR_FALLOS', 'LLM_INTERRUPTOR_PAUSA_S',
    # Gemini (nube 2)
    'LLM_NUBE2_URL_BASE', 'LLM_NUBE2_MODELOS', 'LLM_NUBE2_ESFUERZO', 'LLM_NUBE2_JSON_MODO',
    'LLM_NUBE2_TIMEOUT_S', 'LLM_NUBE2_MAX_TOKENS',
    'LLM_NUBE2_RPM_MAX', 'LLM_NUBE2_TPD_MAX', 'LLM_NUBE2_TPM_MAX', 'LLM_NUBE2_RPD_MAX',
    # Modelo local (solo cuenta con LLM_PROVEEDOR=local o LLM_RESPALDO_LOCAL=1)
    'LLM_LOCAL_MODELO', 'LLM_LOCAL_MODELO_CLASIFICADOR', 'LLM_TIMEOUT_LOCAL_S',
    'LLM_LOCAL_TIMEOUT_S', 'LLM_LOCAL_TIMEOUT_FRIO_S', 'LLM_LOCAL_TIMEOUT', 'LLM_LOCAL_TIMEOUT_FRIO',
    'LLM_TIMEOUT_CLASIFICADOR_S', 'OLLAMA_BASE_URL', 'OLLAMA_KEEP_ALIVE', 'LLM_LOCAL_KEEP_ALIVE',
    'CHATBOT_PRECALENTAR_LOCAL',
    # Entendimiento y conductor
    'INTENCION_CON_MODELO', 'ENTENDIMIENTO_CON_MODELO', 'ENTENDIMIENTO_LOCAL',
    'ENTENDIMIENTO_PLAZO_S', 'CONDUCTOR_PLAZO_TURNO_S', 'ENTENDIMIENTO_MAX_LLAMADAS_SESION',
    'ENTENDIMIENTO_ESPERA_LIMITE_S', 'ENTENDIMIENTO_INSTRUCCIONES', 'RECONOCIMIENTO_CON_MODELO',
    'CONDUCTOR_ESTIMADO_ACTIVO', 'CONDUCTOR_ESTIMADO_TOTAL_ACTIVO',
    'MODELO_CIRCUITO_FALLOS_SESION', 'MODELO_CIRCUITO_MIN_SESION', 'MODELO_CIRCUITO_FALLOS_GLOBAL',
    'MODELO_CIRCUITO_VENTANA_MIN', 'MODELO_CIRCUITO_MIN_GLOBAL',
    # Contenido y contacto
    'CHATBOT_PATH', 'CHATBOT_NO_OFRECIDOS', 'WHATSAPP_NUMBER', 'CONTACTO_PERSONA_TIEMPO',
    'CONTACTO_EN_VIVO', 'GEOCODER', 'GEOCODER_CONTACTO', 'BASE_LAT', 'BASE_LNG',
    'OPORTUNIDAD_GRANDE_M2', 'OPORTUNIDAD_GRANDE_PRESUPUESTO', 'CHATBOT_ABANDONO_MINUTOS',
    'INFORME_RESUMEN_IA',
    # Límites del chat
    'CHATBOT_LIMITE_SESION_MIN', 'CHATBOT_LIMITE_IP_MIN', 'CHATBOT_MENSAJE_MAX',
    'CHATBOT_MENSAJES_MAX_SESION', 'CHATBOT_CONFIAR_PROXY',
    'SEGURIDAD_MENSAJE_MAX', 'SEGURIDAD_MENSAJES_MAX_SESION', 'SEGURIDAD_IP_SESIONES_HORA',
    'SEGURIDAD_REPETIDOS_MIN', 'SEGURIDAD_SOLICITUDES_CONTACTO_DIA', 'SEGURIDAD_SOLICITUDES_IP_DIA',
    'SEGURIDAD_CUERPO_MAX',
)

# Interruptores que el código lee del entorno en cada uso (no están en settings).
INTERRUPTORES_SEGURIDAD = ('FILTRO_INYECCION', 'LIMITES', 'ENLACES', 'ENCABEZADOS')

# Distintos a propósito entre producción y el piloto (N54, punto 1).
DISTINTAS_A_PROPOSITO = {
    'SEGURIDAD_SOLICITUDES_IP_DIA',        # producción 5; piloto 40 (varias personas, misma red)
    'SEGURIDAD_SOLICITUDES_CONTACTO_DIA',  # por celular/correo y día
    'CHATBOT_PRECARGAR',                   # producción carga el índice de búsqueda al arrancar
}


def _valor(nombre: str):
    valor = getattr(settings, nombre, None)
    if isinstance(valor, (list, tuple)):
        return list(valor)
    if isinstance(valor, (str, int, float, bool)) or valor is None:
        return valor
    return str(valor)


def efectiva() -> dict:
    """Todo lo que decide cómo responde el chat en este proceso. Sin claves."""
    from .engine import formato_precios, llm_cliente, presupuesto_nube, seguridad

    datos = {nombre: _valor(nombre) for nombre in AJUSTES}
    for nombre in INTERRUPTORES_SEGURIDAD:
        datos[f'SEGURIDAD_{nombre}'] = seguridad.activa(nombre)
    datos['PRECIOS_EN_VINETAS'] = formato_precios.activo()
    datos['CHATBOT_PRECARGAR'] = os.getenv('CHATBOT_PRECARGAR', '1') != '0'
    # Derivados (lo que de verdad usa el código).
    datos['proveedor_efectivo'] = llm_cliente.proveedor_configurado()
    datos['modelos_nube'] = presupuesto_nube.modelos()
    datos['clave_nube'] = bool(str(getattr(settings, 'LLM_NUBE_CLAVE', '') or '').strip())
    datos['clave_nube2'] = bool(str(getattr(settings, 'LLM_NUBE2_CLAVE', '') or '').strip())
    datos['nube2_activa'] = llm_cliente.nube2_activa()
    datos['nube_faltantes'] = llm_cliente.faltantes_nube()
    return datos


def correo() -> dict:
    """Cómo sale el correo (sin contraseña; el destinatario enmascarado)."""
    destino = getattr(settings, 'NOTIFICACIONES_ADMIN_EMAIL', '') or ''
    if '@' in destino:
        usuario, dominio = destino.split('@', 1)
        destino = f'{usuario[:2]}***@{dominio}'
    backend = getattr(settings, 'EMAIL_BACKEND', '')
    return {
        'backend': backend,
        'host': getattr(settings, 'EMAIL_HOST', ''),
        'credenciales': bool(getattr(settings, 'EMAIL_HOST_USER', '') and getattr(settings, 'EMAIL_HOST_PASSWORD', '')),
        'smtp_real': 'smtp' in backend and bool(getattr(settings, 'EMAIL_HOST_USER', '')
                                                 and getattr(settings, 'EMAIL_HOST_PASSWORD', '')),
        'avisos_a': destino or '(sin definir)',
        # N57B: interruptor de producción y la cuenta que envía (sin la clave).
        'activo': bool(getattr(settings, 'CORREO_ACTIVO', False)),
        'cuenta': getattr(settings, 'EMAIL_HOST_USER', '') or '',
        'archivo': str(getattr(settings, 'EMAIL_FILE_PATH', '') or ''),
    }


def diferencias(a: dict, b: dict, *, excluir=DISTINTAS_A_PROPOSITO) -> dict:
    """{nombre: (valor en a, valor en b)} de lo que difiere, sin lo excluido."""
    claves = sorted(set(a) | set(b))
    return {k: (a.get(k), b.get(k)) for k in claves if k not in excluir and a.get(k) != b.get(k)}
