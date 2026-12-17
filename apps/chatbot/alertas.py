# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/alertas.py
# -----------------------------------------------------------------------------
# ALERTAS DE CONVERSACIÓN (no se llaman PQR). Definiciones y ejemplos:
# docs/alertas_conversacion.md.
# - senales_previas(session): lo que hay que mirar ANTES del turno (último
#   mensaje del cliente, la respuesta anterior y su duración, la queja más
#   grave hasta ahora). La vista del chat lo llama antes de guardar el
#   mensaje del cliente.
# - registrar_turno(...): DESPUÉS del turno. Clasifica el mensaje del cliente
#   (engine/quejas.py + lo que marcó el modelo en traza_turno), guarda
#   es_queja/tipo_queja/nivel_queja en el mensaje y la queja más grave en la
#   sesión, y crea o sube las alertas. Nunca rompe el chat (try/except en la
#   vista y aquí).
# - Alertas: una por sesión y tipo (AlertaConversacion, restricción única +
#   get_or_create = idempotente). Se crean con:
#     frustracion        queja de nivel medio o alto (no reclamo ni persona)
#     reclamo_empresa    reclamo a la empresa (nivel alto, aviso por correo)
#     pidio_persona      pidió hablar con una persona
#     sin_avance         TURNOS_SIN_AVANCE turnos escritos sin avanzar
#     abandono_sin_solicitud  calculada AL LEER (sincronizar_abandonos): 3+
#                        mensajes del cliente, sin solicitud ni contacto y 30
#                        min sin actividad (CHATBOT_ABANDONO_MINUTOS).
# - Historial: EventoAlerta (inmutable). registrar_evento_alerta() nunca
#   rompe a quien lo llama (savepoint), como requests_mgmt/eventos.py.
# - Aviso al administrador: notificar_admin() a NOTIFICACIONES_ADMIN_EMAIL,
#   best-effort. N57B: el correo se arma en mensaje_alerta y lo envía
#   apps/core/correo.py (guardas, auditoría, enlace con URL_PUBLICA).
# Probar: python manage.py test apps.chatbot.test_alertas
# N56: piloto o demo no avisan al administrador ni generan alertas de abandono.
# =============================================================================
"""Alertas de conversación: quejas, reclamos, abandono y pedidos de persona."""

import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Optional

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone

from apps.core import correo
from apps.core.origen import Origen
from apps.core.url_publica import url_externa

from .engine import contacto_persona, meta_intencion, quejas
from .engine.rules import conversation_manager as cmod
from .engine.rules import intencion_turno as it
from .models import AlertaConversacion, ChatMessage, ChatSession, EventoAlerta

logger = logging.getLogger(__name__)

Tipo = AlertaConversacion.Tipo
PESO = {"bajo": 1, "medio": 2, "alto": 3}
TURNOS_SIN_AVANCE = 3
MENSAJES_MIN_ABANDONO = 3
RECHAZOS_LEGALES = {cmod.SENTINEL_NO_ACEPTO_DATOS, contacto_persona.NO_ACEPTO}

PUNTO_SIN_IDEA = "sin idea"
PUNTO_CON_IDEA = "con la idea, antes de la autorización"
PUNTO_AUTORIZACION = "en la autorización"
PUNTO_DATOS = "en la toma de datos"
PUNTO_RESUMEN = "tras el resumen"


@dataclass
class Previas:
    """Lo que se sabía antes del turno."""
    texto_anterior: str = ""
    origen_anterior: str = ""
    duracion_anterior_ms: int = 0
    respaldo_reglas: bool = False
    queja_nivel: str = ""
    frustracion_veces: int = 0


def senales_previas(session: ChatSession) -> Previas:
    ultimo_cliente = session.messages.filter(role="user").order_by("-timestamp", "-pk").first()
    ultima_respuesta = session.messages.filter(role="assistant").order_by("-timestamp", "-pk").first()
    capa = ((session.intake_state or {}).get("capa") or {})
    return Previas(
        texto_anterior=(ultimo_cliente.display_content or ultimo_cliente.content) if ultimo_cliente else "",
        origen_anterior=ultima_respuesta.origen if ultima_respuesta else "",
        duracion_anterior_ms=int(ultima_respuesta.duracion_ms or 0) if ultima_respuesta else 0,
        respaldo_reglas=bool((capa.get("n3") or {}).get("prev_respaldo")),
        queja_nivel=session.queja_nivel or "",
        frustracion_veces=int((capa.get("frustracion") or {}).get("veces") or 0),
    )


def _es_clic(message: str) -> bool:
    return (message or "").startswith("__")


def senales_del_turno(session: ChatSession, message: str, previas: Previas, queja_traza: dict) -> quejas.Senales:
    capa = ((session.intake_state or {}).get("capa") or {})
    frustracion = capa.get("frustracion") or {}
    nueva_frustracion = int(frustracion.get("veces") or 0) > previas.frustracion_veces
    actual = quejas.normalizar(message)
    anterior = quejas.normalizar(previas.texto_anterior)
    return quejas.Senales(
        mensaje_repetido=bool(actual) and actual == anterior and not _es_clic(message),
        respaldo_anterior=previas.origen_anterior == ChatMessage.Origen.RESPALDO or previas.respaldo_reglas,
        respuesta_lenta=previas.duracion_anterior_ms > quejas.SEGUNDOS_LENTO * 1000,
        rechazo_legal=message in RECHAZOS_LEGALES,
        queja_previa=previas.queja_nivel,
        frustracion_nivel=int(frustracion.get("nivel") or 0) if nueva_frustracion else 0,
        frustracion_motivo=(frustracion.get("motivo") or "") if nueva_frustracion else "",
        tipo_modelo=queja_traza.get("tipo") if queja_traza.get("tipo") in quejas.TIPOS else None,
        queja_modelo=bool(queja_traza.get("es_queja")),
    )


def clasificar_turno(session: ChatSession, message: str, visible: str, previas: Previas,
                     queja_traza: dict) -> Optional[quejas.Queja]:
    senales = senales_del_turno(session, message, previas, queja_traza)
    if _es_clic(message):
        # Un clic no es una queja, salvo rechazar el texto legal (señal).
        if not senales.rechazo_legal:
            return None
        return quejas.clasificar("", quejas.Senales(rechazo_legal=True, queja_previa=senales.queja_previa))
    return quejas.clasificar(visible or message, senales)


# ---------------------------------------------------------------------------
# Turno
# ---------------------------------------------------------------------------
def registrar_turno(session: ChatSession, mensaje_cliente: ChatMessage, message: str, previas: Previas,
                    queja_traza: Optional[dict] = None, enlace=None) -> Optional[quejas.Queja]:
    """Después del turno: queja del mensaje, queja de la sesión y alertas."""
    queja_traza = queja_traza or {}
    visible = mensaje_cliente.display_content or message
    queja = clasificar_turno(session, message, visible, previas, queja_traza)
    if queja is not None:
        mensaje_cliente.es_queja = True
        mensaje_cliente.tipo_queja = queja.tipo
        mensaje_cliente.nivel_queja = queja.nivel
        mensaje_cliente.save(update_fields=["es_queja", "tipo_queja", "nivel_queja"])
        grave = quejas.mas_grave((session.queja_tipo, session.queja_nivel), (queja.tipo, queja.nivel))
        if grave != (session.queja_tipo, session.queja_nivel):
            session.queja_tipo, session.queja_nivel = grave
            ChatSession.objects.filter(pk=session.pk).update(queja_tipo=grave[0], queja_nivel=grave[1])
        _alertas_por_queja(session, queja, visible, enlace)

    capa = ((session.intake_state or {}).get("capa") or {})
    if queja is None or queja.tipo != quejas.QUIERE_PERSONA:
        if not _es_clic(message) and (it.pide_humano(visible) or meta_intencion.pide_persona(visible)):
            asegurar_alerta(session, Tipo.PIDIO_PERSONA, "medio", motivo=_recorte(visible))
    if int(capa.get("sin_avance_max") or 0) >= TURNOS_SIN_AVANCE:
        veces = int(capa["sin_avance_max"])
        asegurar_alerta(session, Tipo.SIN_AVANCE, "alto" if veces >= 2 * TURNOS_SIN_AVANCE else "medio",
                        motivo=f"{veces} mensajes seguidos sin avanzar (paso: {session.ultimo_paso or 'inicio'})")
    _contacto_registrado(session, capa, enlace)
    return queja


def _alertas_por_queja(session: ChatSession, queja: quejas.Queja, texto: str, enlace) -> None:
    motivo = f"{queja.etiqueta}: «{_recorte(texto)}»"
    if queja.tipo == quejas.RECLAMO_EMPRESA:
        alerta, creada = asegurar_alerta(session, Tipo.RECLAMO_EMPRESA, "alto", subtipo=queja.tipo, motivo=motivo)
        if creada and alerta is not None:
            notificar_admin(alerta, enlace)
    elif queja.tipo == quejas.QUIERE_PERSONA:
        asegurar_alerta(session, Tipo.PIDIO_PERSONA, queja.nivel, subtipo=queja.tipo, motivo=motivo)
    elif PESO.get(queja.nivel, 0) >= PESO["medio"]:
        asegurar_alerta(session, Tipo.FRUSTRACION, queja.nivel, subtipo=queja.tipo, motivo=motivo)


def _contacto_registrado(session: ChatSession, capa: dict, enlace) -> None:
    """Flujo 6C terminado: la sesión termina en contacto (no es abandono) y
    la alerta (de reclamo o de pedido de persona, según capa["contacto_persona"]
    ["motivo"]) guarda los datos para llamar al cliente y avisa al administrador."""
    if not contacto_persona.registrado(capa) or session.resultado == ChatSession.Resultado.CONTACTO:
        return
    if session.resultado != ChatSession.Resultado.SOLICITUD:
        session.resultado = ChatSession.Resultado.CONTACTO
        ChatSession.objects.filter(pk=session.pk).update(resultado=ChatSession.Resultado.CONTACTO)
    datos = contacto_persona.estado(capa)
    if datos.get("motivo") == "persona":
        alerta, _ = asegurar_alerta(session, Tipo.PIDIO_PERSONA, "medio", subtipo=quejas.QUIERE_PERSONA,
                                    motivo="Pidió hablar con una persona")
    else:
        alerta, _ = asegurar_alerta(session, Tipo.RECLAMO_EMPRESA, "alto", subtipo=quejas.RECLAMO_EMPRESA,
                                    motivo="Reclamo a la empresa")
    if alerta is None:
        return
    detalle = f"Contactar a {datos.get('nombre') or 'cliente'} al {datos.get('celular') or '(sin celular)'}"
    registrar_evento_alerta(alerta, EventoAlerta.Tipo.CONTACTO, detalle=detalle)
    notificar_admin(alerta, enlace, contacto=detalle)


def _recorte(texto: str, largo: int = 140) -> str:
    texto = " ".join((texto or "").split())
    return texto if len(texto) <= largo else texto[:largo - 1] + "…"


# ---------------------------------------------------------------------------
# Alertas (idempotentes) e historial
# ---------------------------------------------------------------------------
def asegurar_alerta(session: ChatSession, tipo: str, nivel: str, subtipo: str = "",
                    motivo: str = "") -> tuple:
    """(alerta, creada). Una sola por sesión y tipo: si ya existe y el nuevo
    nivel es más alto, sube el nivel (y lo deja en el historial)."""
    try:
        with transaction.atomic():
            alerta, creada = AlertaConversacion.objects.get_or_create(
                sesion=session, tipo=tipo,
                defaults={"nivel": nivel, "peso_nivel": PESO.get(nivel, 2), "subtipo": subtipo,
                          "motivo": motivo[:255]})
    except IntegrityError:
        # Dos turnos a la vez: la otra petición ya la creó.
        alerta, creada = AlertaConversacion.objects.filter(sesion=session, tipo=tipo).first(), False
    except Exception:
        logger.exception("alertas no se pudo crear la alerta tipo=%s sesion=%s", tipo, session.pk)
        return None, False
    if alerta is None:
        return None, False
    if creada:
        registrar_evento_alerta(alerta, EventoAlerta.Tipo.CREADA, detalle=alerta.motivo)
        logger.info("alertas creada tipo=%s nivel=%s sesion=%s", tipo, nivel, session.pk)
    elif PESO.get(nivel, 0) > alerta.peso_nivel:
        anterior = alerta.get_nivel_display()
        alerta.nivel, alerta.peso_nivel = nivel, PESO[nivel]
        cambios = ["nivel", "peso_nivel", "actualizada"]
        if subtipo:
            alerta.subtipo = subtipo
            cambios.append("subtipo")
        if motivo:
            alerta.motivo = motivo[:255]
            cambios.append("motivo")
        alerta.save(update_fields=cambios)
        registrar_evento_alerta(alerta, EventoAlerta.Tipo.NIVEL,
                                detalle=f"{anterior} → {alerta.get_nivel_display()}: {motivo}"[:500])
    return alerta, creada


def registrar_evento_alerta(alerta: AlertaConversacion, tipo: str, usuario=None, detalle: str = "") -> None:
    """Agrega una línea al historial de la alerta. Nunca rompe a quien lo llama."""
    try:
        with transaction.atomic():
            EventoAlerta.objects.create(alerta=alerta, tipo=tipo, usuario=usuario, detalle=detalle or "")
    except Exception:
        logger.exception("alertas no se pudo registrar el evento %s de la alerta %s", tipo, alerta.pk)


def cambiar_estado(alerta: AlertaConversacion, estado: str, usuario, nota: str = "") -> bool:
    """Cambio de estado desde el panel (con nota opcional). False si no cambió."""
    if estado not in AlertaConversacion.Estado.values or estado == alerta.estado:
        if nota:
            agregar_nota(alerta, nota, usuario)
        return False
    anterior = alerta.get_estado_display()
    alerta.estado = estado
    cambios = ["estado", "actualizada"]
    if estado != AlertaConversacion.Estado.NUEVA and alerta.atendida_por_id is None:
        alerta.atendida_por = usuario
        alerta.atendida_en = timezone.now()
        cambios += ["atendida_por", "atendida_en"]
    alerta.save(update_fields=cambios)
    detalle = f"{anterior} → {alerta.get_estado_display()}" + (f". Nota: {nota}" if nota else "")
    registrar_evento_alerta(alerta, EventoAlerta.Tipo.ESTADO, usuario=usuario, detalle=detalle)
    if nota:
        _sumar_nota(alerta, nota, usuario)
    return True


def agregar_nota(alerta: AlertaConversacion, nota: str, usuario) -> bool:
    nota = (nota or "").strip()
    if not nota:
        return False
    _sumar_nota(alerta, nota, usuario)
    registrar_evento_alerta(alerta, EventoAlerta.Tipo.NOTA, usuario=usuario, detalle=nota)
    return True


def _sumar_nota(alerta: AlertaConversacion, nota: str, usuario) -> None:
    quien = (usuario.get_full_name() or usuario.get_username()) if usuario is not None else "Sistema"
    linea = f"[{timezone.localtime():%Y-%m-%d %H:%M}] {quien}: {nota.strip()}"
    alerta.notas = (alerta.notas + "\n" + linea).strip() if alerta.notas else linea
    alerta.save(update_fields=["notas", "actualizada"])


# ---------------------------------------------------------------------------
# Abandono sin solicitud (se calcula al leer)
# ---------------------------------------------------------------------------
def punto_de_perdida(session: ChatSession) -> str:
    estado = session.intake_state or {}
    if estado.get("en_resumen"):
        return PUNTO_RESUMEN
    if estado.get("en_contacto"):
        return PUNTO_DATOS
    if estado.get("en_arbol") and estado.get("arbol_paso") == "autorizacion_datos":
        return PUNTO_AUTORIZACION
    idea = estado.get("idea") or {}
    if estado.get("servicios_acumulados") or estado.get("arbol_resultado") or idea.get("texto") \
            or idea.get("trabajo") or estado.get("arbol_categoria"):
        return PUNTO_CON_IDEA
    return PUNTO_SIN_IDEA


def sincronizar_abandonos(limite: int = 500) -> int:
    """Crea la alerta de abandono de las conversaciones que ya cuentan como
    abandonadas (30 min sin actividad, sin solicitud ni contacto, 3+
    mensajes del cliente). Idempotente; se llama al abrir el panel."""
    minutos = getattr(settings, "CHATBOT_ABANDONO_MINUTOS", 30)
    corte = timezone.now() - timedelta(minutes=minutos)
    candidatas = (ChatSession.con_resultado_actual()
                  .filter(resultado_actual=ChatSession.Resultado.ABANDONADA, updated_at__lt=corte)
                  .filter(origen=Origen.REAL)  # N56: piloto/demo no generan alertas nuevas
                  .exclude(alertas__tipo=Tipo.ABANDONO_SIN_SOLICITUD)
                  .annotate(mensajes_cliente=Count("messages", filter=Q(messages__role="user")))
                  .filter(mensajes_cliente__gte=MENSAJES_MIN_ABANDONO)
                  .order_by("-updated_at")[:limite])
    creadas = 0
    for session in candidatas:
        punto = punto_de_perdida(session)
        nivel = "medio" if punto in (PUNTO_DATOS, PUNTO_RESUMEN, PUNTO_AUTORIZACION) else "bajo"
        _, creada = asegurar_alerta(session, Tipo.ABANDONO_SIN_SOLICITUD, nivel, subtipo="",
                                    motivo=f"Se fue {punto} ({session.mensajes_cliente} mensajes)")
        creadas += int(creada)
    return creadas


# ---------------------------------------------------------------------------
# Aviso al administrador (mismo mecanismo de correo de la agenda)
# ---------------------------------------------------------------------------
def mensaje_alerta(alerta: AlertaConversacion, **_parametros) -> correo.Mensaje:
    """El contacto que dejó el cliente (flujo 6C) sale del último evento
    CONTACTO de la alerta: así un reenvío lo incluye sin guardarlo aparte."""
    from django.urls import reverse
    link_panel = url_externa(reverse("admin_panel:alerta_detalle", args=[alerta.pk]))
    contacto = (alerta.eventos.filter(tipo=EventoAlerta.Tipo.CONTACTO)
                .order_by("-id").values_list("detalle", flat=True).first() or "")
    asunto = f"Alerta de conversación: {alerta.get_tipo_display()} (nivel {alerta.get_nivel_display().lower()})"
    cuerpo = (f"Una conversación del chat de p8 necesita atención.\n\n"
              f"Tipo: {alerta.get_tipo_display()}\n"
              f"Nivel: {alerta.get_nivel_display()}\n"
              f"Motivo: {alerta.motivo or '-'}\n"
              + (f"{contacto}\n" if contacto else "")
              + f"\nVer en el panel: {link_panel}\n")
    return correo.Mensaje(para=correo.destino_equipo(), asunto=asunto, texto=cuerpo,
                          boton=("Ver la alerta en el panel", link_panel))


def notificar_admin(alerta: AlertaConversacion, enlace=None, contacto: str = "") -> bool:
    """Best-effort; nunca lanza. `enlace` y `contacto` se conservan por
    compatibilidad: el enlace sale de URL_PUBLICA y el contacto del evento
    CONTACTO (mensaje_alerta). True si el correo salió (o espera el commit)."""
    def _despues(resultado):
        if resultado.enviado:
            registrar_evento_alerta(alerta, EventoAlerta.Tipo.NOTIFICADA, detalle="Correo enviado al administrador")

    base = ""
    try:  # el host del enlace del panel, por si no hay URL_PUBLICA (túnel rápido)
        from urllib.parse import urlsplit
        partes = urlsplit(enlace(alerta) if callable(enlace) else (enlace or ""))
        base = f"{partes.scheme}://{partes.netloc}" if partes.scheme and partes.netloc else ""
    except Exception:  # noqa: BLE001
        base = ""
    envio = correo.enviar_tras_commit("alerta", alerta, despues=_despues, base=base)
    return envio.resultado is None or envio.resultado.enviado