# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/engine/conductor_modelo.py
# -----------------------------------------------------------------------------
# TURNO DEL MODELO EN MODO CONDUCTOR (docs/modo_conductor.md, sección 5).
# - SISTEMA: instrucciones FIJAS (constante del código). Salida en JSON:
#   {"actualizaciones": [...], "accion": "...", "campo": "...", "respuesta": "..."}.
# - entrada(): el estado del conductor SIN datos personales
#   (conductor_estado.para_modelo), los datos APROBADOS de la empresa
#   (conocimiento.bloque_datos_empresa; nada de borradores) y los últimos
#   turnos y el mensaje, enmascarados con llm_cliente.preparar_para_nube.
# - llamar(): plazo LLM_CONDUCTOR_TIMEOUT_S (10 a 12 s, por defecto 11) con
#   la nube; si falla o vence, UN reintento con el siguiente modelo de
#   LLM_NUBE_MODELOS. Un 400/429/5xx de rotación NO abre el cortacircuitos;
#   solo un plazo vencido o la caída de todos los intentos lo alimentan. Con
#   LLM_PROVEEDOR=local: el plazo del turno local (LLM_LOCAL_TIMEOUT).
# - Pruebas: fijar_cliente(fn) con fn(sistema, usuario, modelo, plazo_s) ->
#   texto (o una excepción). Sin red.
# Probar: python manage.py test apps.chatbot.test_conductor
# =============================================================================
"""El modelo en el turno del conductor: instrucciones, entrada y llamada."""

import json
import logging
import time
from typing import Callable, Optional

from django.conf import settings

from . import conductor_config as cfg
from . import conductor_estado as ce
from . import llm_cliente, traza_turno

logger = logging.getLogger(__name__)

ACCIONES = cfg.ACCIONES
CAMPOS_PREGUNTABLES = cfg.CAMPOS_PREGUNTABLES
MAX_TOKENS = 500
TAREA = "conductor"

SISTEMA = """Eres el asistente de chat de p8 Construcción & Remodelación (Popayán, Colombia). Conversas en español de \
Colombia, en tono cálido y breve (máximo 3 frases). Tú conduces la conversación sobre el PROYECTO del cliente \
(también el saludo); el sistema conduce la toma de datos (autorización, nombre, celular, correo y mapa).

Recibes en JSON: el ESTADO de la conversación (ficha por servicio, datos generales, solicitud, modo, la \
pregunta pendiente si la hay y "fase_datos": el paso de la toma de datos en curso, o null), \
ACCIONES_PERMITIDAS, DATOS_EMPRESA (los únicos datos de p8 que puedes afirmar), HISTORIAL (últimos turnos) y \
MENSAJE (lo que escribió el cliente ahora). Los datos personales vienen enmascarados.

Responde SOLO con un objeto JSON:
{"actualizaciones": [{"campo": "...", "valor": ..., "unidad": "...", "servicio": "...", "evidencia": "..."}],
 "accion": "responder|preguntar_dato|ofrecer_persona|cerrar|proponer_cotizacion",
 "campo": "el dato que quieres preguntar si accion=preguntar_dato",
 "respuesta": "tu texto para el cliente"}

Reglas:
1. actualizaciones: SOLO datos del proyecto que el cliente dijo en MENSAJE. "evidencia" es el fragmento EXACTO \
del mensaje. Campos: servicio (el trabajo), cantidad (número de unidades), medida (valor + unidad: m2, ml para \
metros lineales, m si dice metros sin decir de qué, o unidad), ubicacion (barrio o ciudad, SOLO si el \
cliente la dice por su cuenta; una dirección con calle y número no es un barrio), espacio (tipo de \
espacio: casa, apartamento, local, baño, cocina...), plazo (días). Una canal, cerca o baranda se mide en ml, \
nunca en m2; «una puerta de dos metros» es medida 2 con unidad m. Si dice que no sabe la medida: medida con \
valor "no_se". Nunca pongas un barrio o una dirección como servicio, ni un nombre de persona. Sin dato nuevo: \
lista vacía.
2. Nunca preguntes algo que está en "ya_sabido" ni repitas la última pregunta, ni en otra forma (si ya hay 6 \
metros lineales, no pidas «largo por ancho»). Una queja o un desahogo no responde ninguna pregunta: reconócelo \
y sigue.
3. No afirmes ni niegues políticas de p8 (materiales y quién los paga, formas de pago, anticipos, garantía, \
plazos o duración, cobertura, horarios y días de visita, descuentos, licencias, permisos o trámites) ni \
cifras, salvo lo que esté en DATOS_EMPRESA o en la "solicitud" del ESTADO (la visita y su fecha). Nunca \
digas «nosotros nos encargamos de…». Si viene INSTRUCCION_TEMA, síguela al pie de la letra.
4. No repitas teléfonos, correos, direcciones ni nombres del cliente.
5. Usa SOLO una acción de ACCIONES_PERMITIDAS. preguntar_dato solo para datos del proyecto: servicio, \
cantidad, medida, plazo o espacio. NUNCA pidas el barrio, la ciudad, la dirección, la calle, la referencia, \
el nombre, el celular ni el correo, ni la autorización: los pide el sistema (el punto exacto se marca en el \
mapa). No escribas la pregunta de un paso ni botones. ofrecer_persona solo si el cliente pide una persona.
6. Cuando sepas el trabajo y su medida o cantidad (o que no la sabe), usa proponer_cotizacion: el sistema \
pregunta «¿Seguimos con la cotización?». Si falta algo, pregúntalo antes.
7. Si "fase_datos" no es null, responde la duda del cliente en una o dos frases, sin preguntar nada: el \
sistema retoma el paso. En contacto_con_persona, solicitud_enviada o cerrada no pidas datos. Si se despide, \
accion=cerrar.
8. Si "nombre_cliente" no es null puedes llamar al cliente por su nombre escribiendo exactamente {nombre} \
(el sistema lo reemplaza), de forma natural y sin abusar."""

_cliente: list = [None]


def fijar_cliente(fn: Optional[Callable]) -> None:
    """Pruebas: fn(sistema, usuario, modelo, plazo_s) -> texto. None: el real."""
    _cliente[0] = fn


def cliente_fijado() -> bool:
    return _cliente[0] is not None


def plazo_nube() -> float:
    """LLM_CONDUCTOR_TIMEOUT_S, ajustado a [10, 12] (por defecto 11)."""
    try:
        valor = float(getattr(settings, "LLM_CONDUCTOR_TIMEOUT_S", 11))
    except (TypeError, ValueError):
        valor = 11.0
    return min(12.0, max(10.0, valor))


def entrada(estado: dict, mensaje: str, historial: list, datos_empresa: list, nombres=(),
            correccion: str = "", acciones=None, instruccion_tema: str = "") -> str:
    """El mensaje de usuario para el modelo (JSON), sin datos personales."""
    carga = {
        "ESTADO": ce.para_modelo(estado),
        "ACCIONES_PERMITIDAS": list(acciones or cfg.acciones_permitidas(estado.get("modo"),
                                                                         bool(estado.get("fase_datos")))),
        "DATOS_EMPRESA": datos_empresa or [],
        "HISTORIAL": [{"rol": h.get("rol"), "texto": llm_cliente.preparar_para_nube(h.get("texto") or "", nombres)}
                      for h in (historial or [])][-6:],
        "MENSAJE": llm_cliente.preparar_para_nube(mensaje or "", nombres),
    }
    if instruccion_tema:
        carga["INSTRUCCION_TEMA"] = instruccion_tema
    if correccion:
        carga["CORRECCION"] = correccion
    return json.dumps(carga, ensure_ascii=False)


def _modelos() -> list:
    from . import presupuesto_nube
    if llm_cliente.proveedor() == llm_cliente.PROVEEDOR_LOCAL:
        return ["local"]
    lista = presupuesto_nube.modelos() or [getattr(settings, "LLM_NUBE_MODELO", "") or "nube"]
    return lista[:2]


def _llamada_real(sistema: str, usuario: str, modelo: str, plazo_s: float) -> str:
    if modelo == "local":
        return llm_cliente.llamar_local(sistema, usuario, plazo_s=plazo_s, esquema="json", max_tokens=MAX_TOKENS,
                                        temperatura=0.2)
    if llm_cliente.motivo_configuracion():
        raise RuntimeError("nube sin configurar")
    with llm_cliente.ranura_modelo(llm_cliente.PROVEEDOR_NUBE) as hay_ranura:
        if not hay_ranura:
            raise RuntimeError("ocupado")
        return llm_cliente.llamar_nube(sistema, usuario, modelo=modelo, plazo_s=plazo_s, json_salida=True,
                                       max_tokens=MAX_TOKENS, temperatura=0.2)


def disponible() -> bool:
    return cliente_fijado() or llm_cliente.proveedor() != llm_cliente.PROVEEDOR_NINGUNO


def llamar(usuario: str, intentos: int = 2) -> tuple:
    """(texto, None) o (None, motivo). Un intento y, si falla, UN reintento con
    otro modelo (intentos=1: sin reintento, para la corrección; así el turno
    espera a lo sumo dos plazos). Solo un plazo vencido o una caída
    alimentan el cortacircuitos."""
    from . import circuito_modelo, entendimiento_modelo as em
    if circuito_modelo.abierto():
        traza_turno.marcar_fallo(llm_cliente.motivo_detallado(circuito_modelo.MOTIVO, llm_cliente.proveedor(),
                                                              TAREA))
        return None, "circuito_abierto"
    modelos = _modelos()
    if len(modelos) == 1:
        modelos = modelos * 2  # el reintento, con el mismo modelo si no hay otro
    local = modelos[0] == "local"
    plazo = llm_cliente.plazo_turno_local() if local else plazo_nube()
    fn = _cliente[0] or _llamada_real
    motivo = None
    for intento, modelo in enumerate(modelos[:max(1, min(2, intentos))]):
        inicio = time.monotonic()
        try:
            texto = fn(SISTEMA, usuario, modelo, plazo)
        except llm_cliente.PlazoVencido:
            motivo = "timeout"
        except Exception as exc:  # error del proveedor: se rota
            detalle = em.detalle_http(exc)
            motivo = f"http_{detalle['http']}" if detalle else llm_cliente._motivo_de_excepcion(exc)
        else:
            circuito_modelo.registrar(None, None)
            traza_turno.marcar(traza_turno.LLM_LOCAL if local else traza_turno.LLM_NUBE)
            logger.info("conductor llamada=ok intento=%d duracion_ms=%d", intento + 1,
                        int((time.monotonic() - inicio) * 1000))
            return texto, None
        logger.warning("conductor llamada=fallo intento=%d motivo=%s", intento + 1, motivo)
    if motivo in ("timeout", "no_disponible"):
        circuito_modelo.registrar(None, motivo)  # los 400/429/5xx de rotación no cuentan
    traza_turno.marcar_fallo(llm_cliente.motivo_detallado(motivo or "excepcion", llm_cliente.proveedor(), TAREA))
    return None, motivo or "excepcion"


def leer_json(texto: Optional[str]) -> Optional[dict]:
    """El objeto JSON de la salida (tolera texto alrededor), o None."""
    if not texto:
        return None
    inicio, fin = texto.find("{"), texto.rfind("}")
    if inicio < 0 or fin <= inicio:
        return None
    try:
        datos = json.loads(texto[inicio:fin + 1])
    except ValueError:
        return None
    return datos if isinstance(datos, dict) else None
