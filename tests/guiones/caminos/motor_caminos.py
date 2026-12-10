# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/caminos/motor_caminos.py
# -----------------------------------------------------------------------------
# N23 (5.2 y 5.3): lo común de la batería de caminos, lo usan las pruebas
# (test_caminos.py, con el modelo simulado) y el comando probar_caminos (con
# el proveedor configurado).
# - expandir(camino): los mensajes con DATOS desplegado (la toma de datos
#   completa). VISITA se resuelve al vuelo: la primera franja del menú o
#   «ninguno me sirve».
# - Conversador: habla por la API real del widget (POST /chatbot/api/mensaje/),
#   traduce la etiqueta de un botón a su valor y anota por turno la respuesta,
#   botones, origen, latencia, si la solicitud ya estaba enviada y cuántas
#   veces se llamó al modelo del conductor (contador()).
# - revisar_turno(turnos, i): las afirmaciones de TODOS los caminos:
#     * no promete lo que no puede (validador._PROMESA);
#     * no saluda a mitad de conversación (salvo que el cliente salude);
#     * no repite la misma pregunta con el mismo texto dos turnos seguidos;
#     * no llama al modelo después de enviar la solicitud.
# - revisar_final(camino, conversador): lo que espera cada camino (ver
#   escenarios.py, campo «espera»).
# Cambiar una afirmación común: revisar_turno. Una nueva espera: revisar_final.
# N46b: esperas por sentido para turnos que redacta el modelo real:
# «pregunta_alguna» (alguno de varios textos en la pregunta final) y
# «sentido» (cada grupo de alternativas en la respuesta).
# - N50: cada turno trae "encuesta" (la oferta de la encuesta de satisfacción
#   que devolvió la API, o None).
# =============================================================================
"""Motor común de la batería de caminos (N23)."""

import json
import re
import time
from typing import Callable, Optional

DATOS = "<DATOS>"        # la toma de datos completa (sin la visita)
VISITA = "<VISITA>"      # la primera franja del menú, o «ninguno me sirve»
NOMBRE = "Ana Prueba"
CELULAR = "3001112233"
CORREO = "ana.prueba@ejemplo.com"
PIN = "ubicacion:2.4448,-76.6147"
PASOS_DATOS = ("Acepto", NOMBRE, CELULAR, CORREO, PIN, "Sí, es correcto", "Urbana", "no", "Confirmar mis datos")
_SALUDO_CLIENTE = re.compile(r"^\W*(?:hola|holi|buen[oa]s|buenos dias|buenas tardes|buenas noches)\b", re.I)


def expandir(mensajes: list) -> list:
    salida = []
    for m in mensajes:
        salida.extend(PASOS_DATOS if m == DATOS else [m])
    return salida


class Conversador:
    """Una conversación por la API del widget. `cliente`: django.test.Client
    (o el de un TestCase); `contador()`: llamadas al modelo del conductor."""

    def __init__(self, cliente, contador: Callable[[], int] = lambda: 0):
        self.cliente, self.contador = cliente, contador
        self.session_id: Optional[str] = None
        self.opciones, self.selector, self.turnos = [], None, []

    def _valor(self, texto: str) -> str:
        from apps.chatbot.engine.rules import conversation_manager as cmg
        if texto == VISITA:
            for grupo in (self.selector or {}).get("groups") or []:
                for opcion in grupo.get("options") or grupo.get("opciones") or []:
                    if opcion.get("value"):
                        return opcion["value"]
            texto = cmg.ETIQUETA_SIN_HORARIO
        return next((o.get("value") for o in self.opciones if (o.get("label") or "").strip() == texto), texto)

    def di(self, texto: str) -> dict:
        from apps.chatbot.models import ChatMessage
        valor = self._valor(texto)
        enviada_antes = self.enviada()
        antes = self.contador()
        cuerpo = {"message": valor, **({"session_id": self.session_id} if self.session_id else {})}
        inicio = time.monotonic()
        r = self.cliente.post("/chatbot/api/mensaje/", data=json.dumps(cuerpo), content_type="application/json")
        latencia = int((time.monotonic() - inicio) * 1000)
        datos = r.json() if r.status_code == 200 else {}
        self.session_id = datos.get("session_id") or self.session_id
        self.opciones = datos.get("options") or []
        self.selector = datos.get("selector")
        ultimo = (ChatMessage.objects.filter(session__session_id=self.session_id, role="assistant")
                  .order_by("-id").first()) if self.session_id else None
        turno = {"cliente": texto, "valor": valor, "reply": datos.get("reply") or f"(HTTP {r.status_code})",
                 "botones": [o.get("label") for o in self.opciones], "origen": getattr(ultimo, "origen", "") or "",
                 "motivo": getattr(ultimo, "motivo_descarte", "") or "", "modelo": getattr(ultimo, "modelo_nube", "")
                 or "", "latencia_ms": latencia, "enviada_antes": enviada_antes,
                 "conductor": self.contador() - antes, "http": r.status_code,
                 "llamadas": list(getattr(ultimo, "llamadas_modelo", None) or []),  # N31
                 "modo": self.estado().get("modo"),  # N24: el modo del conductor tras el turno
                 "encuesta": datos.get("encuesta")}  # N50: la oferta de la encuesta (o None)
        self.turnos.append(turno)
        return turno

    # -- estado guardado -----------------------------------------------------
    def sesion(self):
        from apps.chatbot.engine import router
        from apps.chatbot.models import ChatSession
        if not self.session_id:
            return None
        sesion_db = ChatSession.objects.filter(session_id=self.session_id).first()
        return router._cargar_sesion_fsm(sesion_db) if sesion_db else None

    def enviada(self) -> bool:
        sesion = self.sesion()
        return bool(sesion and getattr(sesion, "finalizada", False))

    def estado(self) -> dict:
        from apps.chatbot.engine import conductor_estado as ce
        sesion = self.sesion()
        return ce.sincronizar(sesion, ce.de_capa(sesion.capa)) if sesion else {}

    def solicitud(self):
        from apps.chatbot.models import ChatSession
        from apps.requests_mgmt import cambios
        sesion_db = ChatSession.objects.filter(session_id=self.session_id).first() if self.session_id else None
        return cambios.solicitud_de_sesion(sesion_db) if sesion_db else None


# ---------------------------------------------------------------------------
# Afirmaciones
# ---------------------------------------------------------------------------
def revisar_turno(turnos: list, i: int) -> list:
    """Las afirmaciones comunes del turno i (lista de fallas, vacía si cumple)."""
    from apps.chatbot.engine import conductor_validador as vd
    turno, fallas = turnos[i], []
    reply = turno["reply"]
    promesa = vd._PROMESA.search(vd.norm(reply))
    if promesa:
        fallas.append(f"promete: «{promesa.group(0)}»")
    nueva = vd.norm(turno["cliente"] or "") == "nueva"  # empieza otra conversación: saludar está bien
    if i > 0 and not nueva and not _SALUDO_CLIENTE.match(turno["cliente"] or "")             and vd.quitar_saludo(reply) != reply:
        fallas.append("saluda a mitad de la conversación")
    if i > 0:
        previo = turnos[i - 1]["reply"]
        pregunta = vd.pregunta_final(reply)
        if pregunta and pregunta == vd.pregunta_final(previo) and vd.norm(reply) == vd.norm(previo) \
                and turno["cliente"] != turnos[i - 1]["cliente"]:
            fallas.append(f"repite la misma pregunta: «{pregunta[:80]}»")
    if turno.get("enviada_antes") and turno.get("conductor"):
        fallas.append("llamó al modelo después de enviar la solicitud")
    return [f"turno {i + 1} («{turno['cliente'][:40]}»): {f}" for f in fallas]


def _turno_de(turnos: list, clave: str) -> Optional[dict]:
    """«mensaje» -> el último turno con ese mensaje; «mensaje#2» -> el segundo."""
    mensaje, _, n = clave.partition("#")
    iguales = [t for t in turnos if t["cliente"] == mensaje]
    if not iguales:
        return None
    return iguales[int(n) - 1] if n and int(n) <= len(iguales) else iguales[-1]


def _texto_solicitud(solicitud) -> str:
    from django.forms.models import model_to_dict
    return " ".join(str(v) for v in model_to_dict(solicitud).values())


def revisar_final(espera: dict, conv: Conversador) -> list:
    """Lo que espera el camino. Claves de `espera`:
    contiene / no_contiene: {mensaje[#n]: texto | [textos]} en la respuesta.
    sin_modelo: [mensaje[#n]] turnos que no llaman al modelo del conductor.
    enviada: bool. area_m2: número. servicios: [textos en la solicitud].
    ficha: [textos en los servicios de la ficha]. nota: texto en notas internas.
    cambios: cantidad de cambios del cliente. con_cambios: bool.
    sin_solicitud: True (no se creó). modo: {mensaje[#n]: modo del conductor tras ese turno}.
    pregunta: {mensaje[#n]: campo} (la pregunta final del turno pide ese dato).
    pregunta_con: {mensaje[#n]: texto | [textos]} (N29): la pregunta final del
    turno contiene ese texto (normalizado, sin tildes ni mayúsculas), con
    cualquier redacción; para los turnos que el modelo real redacta distinto
    en cada corrida (p. ej. «nombre completo»).
    canonicos (N30): [ids] los servicios de la ficha por su id canónico, en
    cualquier orden y sin otros (no depende de la redacción del modelo).
    medidas (N30): {id canónico: m²} la medida de cada servicio.
    notas_ficha (N39): [textos] en las notas del conductor para la solicitud
    (estado["notas_solicitud"]), sin necesidad de enviarla.
    pregunta_alguna (N46b): {mensaje[#n]: [textos]} la pregunta final contiene
    AL MENOS UNO (normalizado): una primera pregunta del modelo por sentido.
    sentido (N46b): {mensaje[#n]: [[alternativas], ...]} cada grupo aparece
    en la respuesta con alguna de sus alternativas (normalizado)."""
    fallas = []
    turnos = conv.turnos
    for clave, textos in (espera.get("contiene") or {}).items():
        turno = _turno_de(turnos, clave)
        for texto in ([textos] if isinstance(textos, str) else textos):
            if turno is None or texto not in turno["reply"]:
                fallas.append(f"«{clave}»: falta «{texto}» en «{(turno or {}).get('reply', '(sin turno)')[:160]}»")
    for clave, textos in (espera.get("no_contiene") or {}).items():
        turno = _turno_de(turnos, clave)
        for texto in ([textos] if isinstance(textos, str) else textos):
            if turno is not None and texto in turno["reply"]:
                fallas.append(f"«{clave}»: no debía decir «{texto}»")
    for clave, modo in (espera.get("modo") or {}).items():
        turno = _turno_de(turnos, clave)
        if turno is None or turno.get("modo") != modo:
            fallas.append(f"«{clave}»: modo {(turno or {}).get('modo')} (se esperaba {modo})")
    from apps.chatbot.engine import conductor_validador as vd
    for clave, campo in (espera.get("pregunta") or {}).items():
        turno = _turno_de(turnos, clave)
        pedidos = vd.campos_preguntados(vd.pregunta_final((turno or {}).get("reply") or ""))
        if turno is None or campo not in pedidos:
            fallas.append(f"«{clave}»: la pregunta no pide «{campo}» ({(turno or {}).get('reply', '')[:120]})")
    for clave, textos in (espera.get("pregunta_con") or {}).items():
        turno = _turno_de(turnos, clave)
        final = vd.pregunta_final((turno or {}).get("reply") or "")
        for texto in ([textos] if isinstance(textos, str) else textos):
            if turno is None or vd.norm(texto) not in final:
                fallas.append(f"«{clave}»: la pregunta final no dice «{texto}» "
                              f"({(turno or {}).get('reply', '(sin turno)')[:120]})")
    for clave, textos in (espera.get("pregunta_alguna") or {}).items():
        turno = _turno_de(turnos, clave)
        final = vd.pregunta_final((turno or {}).get("reply") or "")
        if turno is None or not any(vd.norm(t) in final for t in textos):
            fallas.append(f"«{clave}»: la pregunta final no dice ninguno de {textos} "
                          f"({(turno or {}).get('reply', '(sin turno)')[:120]})")
    for clave, grupos in (espera.get("sentido") or {}).items():
        turno = _turno_de(turnos, clave)
        respuesta = vd.norm((turno or {}).get("reply") or "")
        for grupo in grupos:
            if turno is None or not any(vd.norm(t) in respuesta for t in grupo):
                fallas.append(f"«{clave}»: no dice nada de {grupo} en «{(turno or {}).get('reply', '(sin turno)')[:160]}»")
    for clave in espera.get("sin_modelo") or []:
        turno = _turno_de(turnos, clave)
        if turno is None or turno["conductor"]:
            fallas.append(f"«{clave}»: llamó al modelo (o no hubo turno)")
    if "enviada" in espera and conv.enviada() != espera["enviada"]:
        fallas.append(f"solicitud enviada={conv.enviada()} (se esperaba {espera['enviada']})")
    ficha = " | ".join(str((s.get("tipo") or {}).get("valor") or "") for s in conv.estado().get("servicios") or [])
    for texto in espera.get("ficha") or []:
        if texto.lower() not in ficha.lower():
            fallas.append(f"la ficha no tiene «{texto}» ({ficha})")
    servicios_ficha = conv.estado().get("servicios") or []
    if "canonicos" in espera:
        ids = sorted(str(s.get("canonico") or s.get("clave")) for s in servicios_ficha)
        if ids != sorted(espera["canonicos"]):
            fallas.append(f"servicios canónicos {ids} (se esperaban {sorted(espera['canonicos'])})")
    for ident, m2 in (espera.get("medidas") or {}).items():
        servicio = next((s for s in servicios_ficha if s.get("canonico") == ident), None)
        valor = (((servicio or {}).get("medida") or {}).get("valor") or {}).get("valor")
        if valor is None or float(valor) != float(m2):
            fallas.append(f"la medida de «{ident}» es {valor} (se esperaba {m2})")
    notas = " | ".join(str(n) for n in conv.estado().get("notas_solicitud") or [])
    for texto in espera.get("notas_ficha") or []:
        if texto not in notas:
            fallas.append(f"las notas de la ficha no tienen «{texto}» ({notas!r})")
    solicitud = conv.solicitud()
    if espera.get("sin_solicitud") and solicitud is not None:
        fallas.append("se creó una solicitud")
    claves_solicitud = ("area_m2", "servicios", "nota", "cambios", "con_cambios", "observaciones", "area_por_medir")
    if any(k in espera for k in claves_solicitud):
        if solicitud is None:
            return fallas + ["no hay solicitud"]
        solicitud.refresh_from_db()
        if "area_m2" in espera and (solicitud.area_m2 is None or float(solicitud.area_m2) != float(espera["area_m2"])):
            fallas.append(f"área {solicitud.area_m2} (se esperaba {espera['area_m2']})")
        texto = _texto_solicitud(solicitud).lower()
        for servicio in espera.get("servicios") or []:
            if servicio.lower() not in texto:
                fallas.append(f"la solicitud no menciona «{servicio}»")
        # N31: la nota de la medida sin asignar (observaciones) y el área por medir.
        if "observaciones" in espera and espera["observaciones"] not in (solicitud.observaciones or ""):
            fallas.append(f"las observaciones no tienen «{espera['observaciones']}» ({solicitud.observaciones!r})")
        if "area_por_medir" in espera and solicitud.area_por_medir != espera["area_por_medir"]:
            fallas.append(f"área por medir={solicitud.area_por_medir} (se esperaba {espera['area_por_medir']})")
        if "nota" in espera and espera["nota"] not in (solicitud.notas_internas or ""):
            fallas.append(f"la nota no tiene «{espera['nota']}» ({solicitud.notas_internas!r})")
        if "cambios" in espera and solicitud.cambios_cliente.count() != espera["cambios"]:
            fallas.append(f"{solicitud.cambios_cliente.count()} cambios (se esperaban {espera['cambios']})")
        if "con_cambios" in espera and solicitud.con_cambios_cliente != espera["con_cambios"]:
            fallas.append(f"con_cambios_cliente={solicitud.con_cambios_cliente}")
    return fallas


def correr(camino: dict, conv: Conversador, *, antes_de: Optional[Callable] = None) -> list:
    """Corre el camino turno a turno. Devuelve las fallas (comunes + espera).
    `antes_de(mensaje, conv)`: gancho por turno (p. ej. marcar la solicitud
    como revisada)."""
    fallas = []
    for mensaje in expandir(camino["mensajes"]):
        if antes_de:
            antes_de(mensaje, conv)
        if mensaje.startswith("<") and mensaje.endswith(">") and mensaje != VISITA:
            continue  # marcadores para el gancho (p. ej. <REVISADA>)
        conv.di(mensaje)
        fallas += revisar_turno(conv.turnos, len(conv.turnos) - 1)
    return fallas + revisar_final(camino.get("espera") or {}, conv)
