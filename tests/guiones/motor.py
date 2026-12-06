# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/motor.py
# -----------------------------------------------------------------------------
# Cliente simulado de los GUIONES DE ACEPTACIÓN (docs/guiones_aceptacion.md):
# conversa por la API real del widget (/chatbot/api/mensaje/), con la base de
# datos de pruebas, y con un PROVEEDOR FALSO de nube que cuenta las llamadas
# (nunca sale a la red). Por cada turno devuelve la respuesta, los botones,
# el origen guardado en ChatMessage.origen y cuántas veces se llamó al modelo.
# - Un mensaje que es IGUAL a la etiqueta de un botón mostrado en el turno
#   anterior se envía como clic (el valor del botón), igual que el widget.
# - PROVEEDORES: "nube_falsa" (modelo simulado), "local_falso" (nivel 3 con
#   el modelo local simulado), "ninguno" (solo reglas) y los caídos
#   "nube_caida" / "local_caido" (el modelo no responde: respaldo cálido).
# - La ruta de dudas del asesor no llama a ningún modelo: responde lo
#   aprobado de la base de conocimiento o el respaldo cálido (sin_modelo).
# - ModeloFalso.usuarios: el mensaje completo que recibió el modelo (para
#   revisar que llegue DATOS_EMPRESA).
# - "local_vence_2" (dic-2026, G25): el modelo local agota el plazo en las DOS
#   primeras llamadas (abre el cortacircuitos) y después respondería normal.
# - Cliente.di() también devuelve la DECISIÓN del turno (capa["decision"]:
#   nivel, intención, acción, si llamó al modelo y los cambios de la ficha) y
#   la ficha resumida (ficha_historial), para afirmar cada turno.
# - G26 (Parte 5b): cada turno de TODOS los guiones verifica las invariantes
#   I1–I4 (verificar_invariantes): no pedir el trabajo ya anotado, no
#   terminar con la misma pregunta que la anterior, ninguna disculpa seguida
#   de una pregunta ya hecha y, a la segunda molestia seguida, una persona.
#   Una violación hace fallar la prueba con el turno y la regla.
# Correr: python manage.py test tests.guiones
# =============================================================================
import contextlib
import json
from unittest.mock import patch

import httpx

from django.test import override_settings

from apps.chatbot.engine import duda_segura, entendimiento_modelo as em, llm_cliente, router
from apps.chatbot.models import ChatMessage

RESPUESTA_FALSA = "Claro, te cuento con gusto."
# El modelo falso alterna frases (una frase igual a la anterior la descarta la
# guarda «repetida», como con un modelo real).
RESPUESTAS_FALSAS = (RESPUESTA_FALSA, "Con gusto te explico.", "Te respondo enseguida.")


def es_frase_modelo(texto: str) -> bool:
    return any(r in (texto or "") for r in RESPUESTAS_FALSAS)
NUBE = dict(LLM_PROVEEDOR="nube", LLM_NUBE_URL_BASE="http://simulado.invalid", LLM_NUBE_CLAVE="simulada",
            LLM_NUBE_MODELO="modelo-simulado", LLM_NUBE_MODELO_RESPALDO="", ENTENDIMIENTO_CON_MODELO=True,
            LLM_NUBE_RPM_MAX=1000, LLM_NUBE_TPM_MAX=10 ** 9, ENTENDIMIENTO_MAX_LLAMADAS_SESION=1000,
            LLM_NUBE_TPD_MAX=10 ** 9, LLM_NUBE_RPD_MAX=10 ** 9, LLM_NUBE_MODELOS="")
NINGUNO = dict(LLM_PROVEEDOR="ninguno", ENTENDIMIENTO_CON_MODELO=False, INTENCION_CON_MODELO=False)
LOCAL = dict(LLM_PROVEEDOR="local", ENTENDIMIENTO_CON_MODELO=True, ENTENDIMIENTO_LOCAL=True,
             INTENCION_CON_MODELO=False, LLM_LOCAL_TIMEOUT=12, ENTENDIMIENTO_MAX_LLAMADAS_SESION=1000)
PROVEEDORES = {"nube_falsa": NUBE, "ninguno": NINGUNO, "local_falso": LOCAL, "nube_caida": NUBE,
               "local_caido": LOCAL, "local_lento": LOCAL, "local_vence_2": LOCAL}
# "local_lento": el modelo local agota el plazo en cada llamada (como Ollama
# con 12 s vencidos). Para no esperar 12 s, el falso tarda ESPERA_FALSA y
# lanza PlazoVencido; el cortacircuitos debe evitar esa espera desde el
# segundo fallo seguido.
LENTOS = ("local_lento",)
VENCE_PRIMERAS = {"local_vence_2": 2}
ESPERA_FALSA = 0.25
CAIDOS = ("nube_caida", "local_caido")
COMUNES = dict(CHATBOT_LIMITE_IP_MIN=10 ** 6, CHATBOT_LIMITE_SESION_MIN=10 ** 6, WHATSAPP_NUMBER="+573123198088", CONTACTO_EN_VIVO=False, CONTACTO_PERSONA_TIEMPO="",
               EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
               NOTIFICACIONES_ADMIN_EMAIL="admin@p8.test")


def _sin_red(*args, **kwargs):
    raise AssertionError("los guiones no llaman a la red")


class ModeloFalso:
    """Proveedor falso: cuenta las llamadas. Una pregunta del cliente (con
    «?») la toma como pregunta sobre la empresa y responde RESPUESTA_FALSA
    (así se ve si el chat usó la frase del modelo). A lo demás responde algo
    que no es JSON válido: el chat lo descarta y deciden las reglas (igual
    que cuando el modelo no ayuda)."""

    def __init__(self, caido: bool = False, lento: bool = False, vence_primeras: int = 0):
        self.lento = lento
        self.vence_primeras = vence_primeras
        self.llamadas = 0
        self.mensajes = []
        self.usuarios = []
        self.caido = caido

    def llamar(self, sistema, usuario, **kwargs):
        self.llamadas += 1
        self.usuarios.append(usuario)
        try:
            mensaje = json.loads(usuario).get("mensaje_cliente") or ""
        except (TypeError, ValueError, AttributeError):
            mensaje = ""
        self.mensajes.append(mensaje)
        if self.caido:
            raise httpx.ConnectError("modelo apagado (simulado)")
        if self.lento or self.llamadas <= self.vence_primeras:
            import time
            time.sleep(ESPERA_FALSA)
            raise llm_cliente.PlazoVencido("plazo vencido (simulado)")
        if "?" not in mensaje:
            return "sin respuesta util"
        self.respondidas = getattr(self, "respondidas", 0) + 1
        frase = RESPUESTAS_FALSAS[(self.respondidas - 1) % len(RESPUESTAS_FALSAS)]
        return json.dumps({"intencion": "pregunta_empresa", "accion": "responder_y_retomar",
                           "respuesta": frase, "trabajo": None, "campo_corregido": None,
                           "campos_desconocidos": []})


@contextlib.contextmanager
def entorno(proveedor: str):
    """Ajustes + proveedor falso para un guion."""
    from apps.chatbot.engine import circuito_modelo
    circuito_modelo.reiniciar()
    modelo = ModeloFalso(caido=proveedor in CAIDOS, lento=proveedor in LENTOS,
                         vence_primeras=VENCE_PRIMERAS.get(proveedor, 0))
    with contextlib.ExitStack() as pila:
        pila.enter_context(override_settings(**PROVEEDORES[proveedor], **COMUNES))
        pila.enter_context(patch.object(llm_cliente, "llamar_nube", _sin_red))
        pila.enter_context(patch.object(llm_cliente, "_post_con_plazo", _sin_red))
        # La ruta de dudas (asesor) sin modelo: lo aprobado o el respaldo cálido.
        pila.enter_context(patch.object(duda_segura, "responder", return_value=None))
        pila.enter_context(patch.object(router.adapter, "get_response",
                                        side_effect=lambda message, *a, **k: duda_segura.responder_o_respaldo(message)))
        em.fijar_cliente(modelo)
        em.fijar_cliente_local(modelo)
        llm_cliente.cupo_nube.reiniciar()
        em.tokens_nube.reiniciar()
        llm_cliente._nube_pausada_hasta[0] = 0
        try:
            yield modelo
        finally:
            em.fijar_cliente(None)
            em.fijar_cliente_local(None)
            circuito_modelo.reiniciar()


class Cliente:
    """Conversa por la API del widget, turno a turno."""

    def __init__(self, test, modelo: ModeloFalso):
        self.test, self.modelo = test, modelo
        self.session_id, self.opciones, self.turnos = None, [], []
        self.selector = None

    def di(self, texto: str) -> dict:
        valor = next((o.get("value") for o in self.opciones if (o.get("label") or "").strip() == texto), texto)
        antes = self.modelo.llamadas
        cuerpo = {"message": valor, **({"session_id": self.session_id} if self.session_id else {})}
        import time
        inicio = time.monotonic()
        r = self.test.client.post("/chatbot/api/mensaje/", data=json.dumps(cuerpo), content_type="application/json")
        self.test.assertEqual(r.status_code, 200, texto)
        datos = r.json()
        self.session_id = datos.get("session_id") or self.session_id
        self.opciones = datos.get("options") or []
        self.selector = datos.get("selector")  # menú de franjas o mapa (el conductor elige una franja)
        ultimo = (ChatMessage.objects.filter(session__session_id=self.session_id, role="assistant")
                  .order_by("-id").first())
        turno = {"cliente": texto, "clic": valor != texto, "reply": datos.get("reply") or "",
                 "botones": [o.get("label") for o in self.opciones], "origen": getattr(ultimo, "origen", None),
                 # G27 (B8): el motivo guardado dice también proveedor y fase
                 # («timeout:local:entendimiento»); «motivo» es la primera parte.
                 "motivo": (getattr(ultimo, "motivo_descarte", "") or "").split(":", 1)[0],
                 "motivo_detallado": getattr(ultimo, "motivo_descarte", "") or "",
                 "llamadas": self.modelo.llamadas - antes, "modo": datos.get("mode"),
                 "usuario_modelo": self.modelo.usuarios[-1] if self.modelo.llamadas > antes else None,
                 "segundos": time.monotonic() - inicio}
        turno.update(self.estado())
        self.turnos.append(turno)
        violaciones = verificar_invariantes(self.turnos)
        if violaciones:
            self.test.fail("INVARIANTES: " + " | ".join(violaciones))
        return turno


    def estado(self) -> dict:
        """Decisión del turno, ficha y cortacircuitos (de la sesión guardada)."""
        from apps.chatbot.engine import ficha_historial, router as rt
        from apps.chatbot.models import ChatSession
        sesion_db = ChatSession.objects.filter(session_id=self.session_id).first()
        if sesion_db is None:
            return {"decision": {}, "ficha": [], "resumen": "", "circuito_abierto": False}
        sesion = rt._cargar_sesion_fsm(sesion_db)
        capa = dict(sesion.capa or {})
        hasta = float((((capa.get("n3") or {}).get("circuito")) or {}).get("abierto_hasta") or 0)
        import time as _t
        from apps.chatbot.engine import siguiente_pregunta
        return {"decision": dict(capa.get("decision") or {}),
                "trabajo_en_curso": siguiente_pregunta.trabajo_anotado(sesion, capa),
                "en_ficha": _en_ficha(sesion),
                "pendiente_tipo": (sesion.pregunta_pendiente or {}).get("tipo"),
                # Modo conductor (N14, punto 7): tampoco si ya se ofreció una
                # persona hace menos de conductor_config.VENTANA_PERSONA turnos.
                "persona_bloqueada": bool(capa.get("pidio_persona") or capa.get("rechazo_persona")
                                          or sesion.finalizada or _persona_reciente(capa)),
                "ficha": [i["id"] for i in ficha_historial.elementos(sesion, capa)],
                "resumen": ficha_historial.resumen(sesion, capa),
                "historial": ficha_historial.historial(capa),
                "circuito_abierto": hasta > _t.time()}


def _en_ficha(sesion) -> bool:
    from apps.chatbot.engine import invariantes
    return invariantes._contexto_ficha(sesion)


def verificar_invariantes(turnos: list) -> list:
    """G26 (5b): violaciones de I1–I4 en el ÚLTIMO turno de la conversación
    (texto con el turno y la regla); [] si las cumple."""
    from apps.chatbot.engine import invariantes as inv
    if not turnos:
        return []
    n = len(turnos)
    actual = turnos[-1]
    reply = actual.get("reply") or ""
    salida = []
    m = inv.pregunta_final(reply)
    q = inv.normalizar(m.group(0)) if m else ""
    previas = []
    for t in turnos[-1 - inv.MAX_PREGUNTAS:-1]:
        mp = inv.pregunta_final(t.get("reply") or "")
        if mp:
            previas.append(inv.normalizar(mp.group(0)))
    anterior = turnos[-2] if n > 1 else {}
    mp = inv.pregunta_final(anterior.get("reply") or "")
    q_anterior = inv.normalizar(mp.group(0)) if mp else ""
    # I1: con el trabajo en curso antes y después del turno, no se pide.
    # G27: salvo que el cliente acabe de rechazar las opciones («ninguno de
    # esos»): pedirle que lo describa con sus palabras no es pedirlo de nuevo.
    if q and anterior.get("trabajo_en_curso") and actual.get("trabajo_en_curso") \
            and actual.get("pendiente_tipo") != inv.PENDIENTE_OTRA_COSA and inv.PIDE_CAMPO["trabajo"].search(q):
        salida.append(f"I1 turno {n}: pide el trabajo ya anotado: {m.group(0)!r}")
    # I2: no termina con la misma pregunta que la respuesta anterior.
    decision = actual.get("decision") or {}
    atascado = inv._reclama(actual.get("cliente") or "")
    hay_botones = any(b and "persona" not in b.lower() and "contacten" not in b.lower()
                      for b in actual.get("botones") or [])
    # G27 (B6): la misma regla que invariantes.i2_aplica (preguntar algo o no
    # entender solo exime si la respuesta explicó algo antes de la pregunta).
    if q and q == q_anterior and not actual.get("clic") \
            and inv.i2_aplica(actual.get("cliente") or "", reply, m.start(), decision,
                              actual.get("en_ficha", True), hay_botones) \
            and inv.OFRECE_PERSONA not in reply:
        salida.append(f"I2 turno {n}: repite la pregunta anterior: {m.group(0)!r}")
    # I3: disculpa seguida de una pregunta ya hecha.
    if q and q in previas and inv.DISCULPA.search(inv.lexico.normalizar(reply[:m.start()])) \
            and not actual.get("clic") and (atascado or previas.count(q) >= 2) \
            and not any("persona" in (b or "").lower() for b in actual.get("botones") or []):
        salida.append(f"I3 turno {n}: disculpa y repite: {m.group(0)!r}")
    # I4: segunda molestia seguida -> se ofrece una persona.
    if n > 1 and not actual.get("clic") and not anterior.get("clic") \
            and inv.es_molestia(actual.get("cliente") or "") and inv.es_molestia(anterior.get("cliente") or "") \
            and not actual.get("persona_bloqueada"):
        con_persona = "persona" in reply.lower() or any("persona" in (b or "").lower() or "contacten" in (b or "")
                                                         .lower() for b in actual.get("botones") or [])
        if not con_persona:
            salida.append(f"I4 turno {n}: segunda molestia seguida sin ofrecer una persona")
    return salida


def _persona_reciente(capa: dict) -> bool:
    from django.conf import settings
    if getattr(settings, "LLM_MODO", "reglas") != "conductor":
        return False
    from apps.chatbot.engine import conductor
    return conductor.persona_reciente(capa)


def es_aprobado(texto: str) -> bool:
    """¿La respuesta trae un texto aprobado de la base de conocimiento?"""
    from apps.chatbot.engine import conocimiento
    return any(conocimiento.texto_aprobado(e) and conocimiento.texto_aprobado(e) in (texto or "")
               for e in conocimiento.entradas())


def datos_empresa(usuario: str) -> dict:
    """El bloque DATOS_EMPRESA del mensaje que recibió el modelo ({} si no está)."""
    try:
        return json.loads(usuario or "{}").get("DATOS_EMPRESA") or {}
    except (TypeError, ValueError):
        return {}


def palabras(texto: str) -> int:
    import re
    return len(re.findall(r"\w+", re.sub(r"\]\([^)]*\)", "]", texto or "")))
