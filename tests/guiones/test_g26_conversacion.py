# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_g26_conversacion.py
# -----------------------------------------------------------------------------
# G26 (dic-2026, Parte 5a): la conversación real «casa de dos pisos / pintura
# / quiero un estimado / todas esas / toda la casa», con un proveedor FALSO
# que devuelve lo que devolvió la nube real (incluido un HTTPStatusError 429
# en T21 y un 400 json_validate_failed en T23, solo en el primer modelo).
# Se corre también solo con reglas (sin modelo). Afirma:
#   T3  anota casa y dos pisos y no pregunta «¿Qué quieres pintar?»;
#   T7/T9 no pierden la ficha ni repiten; T9 (segunda insistencia) ofrece una
#       persona;
#   T11–T15 avanzan o escalan, nunca la misma pregunta dos veces;
#   T19 resuelve «todas esas» (todas las opciones del turno anterior);
#   T21 acepta «toda la casa» y rota el modelo sin abrir el cortacircuitos;
#   T23 no pide el trabajo.
# Además, la matriz 5c: 20 mensajes con detalles que no se pierden y 15
# pedidos de estimado en distintos pasos. Las invariantes I1–I4 las verifica
# motor.Cliente en cada turno.
# Correr: python manage.py test tests.guiones.test_g26_conversacion --parallel 1
# =============================================================================
import json

import httpx
from django.test import TestCase, override_settings

from apps.chatbot.engine import circuito_modelo, detalles_obra, entendimiento_modelo as em, invariantes
from apps.chatbot.engine import presupuesto_nube, router
from apps.chatbot.models import ChatSession
from tests.guiones import motor

CONVERSACION = [
    "Hola",
    "Tengo mi casa de dos pisos, quiero cambiarle la pintura",                       # T3
    "Ya te dije",                                                                     # T5
    "Si, quisiera un precio, la casa es de dos pisos",                                # T7
    "Nono, quiero un precio estimado",                                                # T9
    "Ya te dije que quiero saber",                                                    # T11
    "No me entiendes",                                                                # T13
    "Ya te dije",                                                                     # T15
    "Tengo una casa de dos pisos, quiero pintarla, dame un estimado",                 # T17
    "Todas esas",                                                                     # T19
    "Toda la casa",                                                                   # T21
    "Pintura y ya te lo dije",                                                        # T23
]


def _j(**k) -> str:
    base = dict(intencion="otra", accion="responder_y_retomar", respuesta="", trabajo=None,
                campo_corregido=None, campos_desconocidos=[])
    base.update(k)
    return json.dumps(base, ensure_ascii=False)


# Lo que devolvió la nube real (o lo más cercano) a cada mensaje.
SALIDAS_REALES = {
    CONVERSACION[3]: _j(intencion="afirmar", respuesta="Claro, el precio exacto te lo damos en la visita técnica "
                                                         "gratuita."),
    CONVERSACION[4]: _j(intencion="negar", respuesta="Entiendo, el estimado lo definimos en la visita técnica."),
    CONVERSACION[8]: _j(intencion="describir_trabajo", accion="aceptar_y_avanzar", respuesta="Entendido: la pintura.",
                        trabajo="pintura"),
    CONVERSACION[9]: _j(intencion="afirmar", accion="aceptar_y_avanzar", respuesta="Listo, la pintura.",
                        trabajo="pintura"),
    CONVERSACION[10]: _j(intencion="afirmar", respuesta="Listo, toda la casa."),
    CONVERSACION[11]: _j(intencion="queja", respuesta="Perdona, te entiendo."),
}


def _http(codigo: int, code: str) -> httpx.HTTPStatusError:
    req = httpx.Request("POST", "http://simulado.invalid/chat/completions")
    return httpx.HTTPStatusError(str(codigo), request=req, response=httpx.Response(
        codigo, request=req, json={"error": {"code": code, "message": "x", "failed_generation": ""}}))


class NubeReal:
    """Proveedor falso con las salidas de la nube real. En T21 el primer
    modelo responde 429 y en T23 un 400 json_validate_failed."""

    def __init__(self):
        self.llamadas, self.usuarios, self.modelos = 0, [], []

    def llamar(self, sistema, usuario, *, modelo, plazo_s, max_tokens):
        self.llamadas += 1
        self.usuarios.append(usuario)
        self.modelos.append(modelo)
        mensaje = json.loads(usuario).get("mensaje_cliente") or ""
        if modelo == "modelo-a" and mensaje == CONVERSACION[10]:
            raise _http(429, "rate_limit_exceeded")
        if modelo == "modelo-a" and mensaje == CONVERSACION[11]:
            raise _http(400, "json_validate_failed")
        return SALIDAS_REALES.get(mensaje, _j(intencion="otra", respuesta="Te entiendo."))


def _detalles(cliente) -> dict:
    sesion = router._cargar_sesion_fsm(ChatSession.objects.get(session_id=cliente.session_id))
    return detalles_obra.de_capa(sesion.capa)


class G26ConversacionTests(TestCase):
    def _correr(self, proveedor: str):
        with motor.entorno(proveedor) as modelo, override_settings(LLM_NUBE_MODELOS="modelo-a,modelo-b"):
            falso = NubeReal() if proveedor == "nube_falsa" else modelo
            if proveedor == "nube_falsa":
                em.fijar_cliente(falso)
                em.reiniciar_fragiles()
                presupuesto_nube.reiniciar()
            cliente = motor.Cliente(self, falso)
            turnos = [cliente.di(m) for m in CONVERSACION]
            detalles = _detalles(cliente)
            abierto_global = circuito_modelo._global.get("abierto_hasta", 0) > circuito_modelo.ahora()
            em.reiniciar_fragiles()
            return turnos, detalles, falso, abierto_global

    def _afirmar(self, turnos, detalles, ctx: str):
        t3, t7, t9, t17, t19, t21, t23 = (turnos[i] for i in (1, 3, 4, 8, 9, 10, 11))
        # T3: anota casa y dos pisos; no «¿Qué quieres pintar?».
        self.assertNotIn("¿Qué quieres pintar?", t3["reply"], ctx)
        self.assertIn("2 pisos", t3["reply"], ctx)
        self.assertEqual((detalles.get("inmueble"), detalles.get("pisos")), ("casa", 2), ctx)
        # T7/T9: la ficha sigue con la pintura; el estimado es honesto.
        for t in (t7, t9):
            self.assertIn("pintura", t["resumen"], ctx)
            self.assertNotRegex(t["reply"], r"\$\s?\d|\d+\.\d{3}", ctx)  # sin cifras inventadas
        self.assertIn("sin ver", t7["reply"], ctx)
        self.assertTrue(any("persona" in (b or "").lower() for b in t9["botones"]), ctx)
        self.assertTrue(detalles.get("pide_estimado"), ctx)
        # T11–T15: nunca la misma pregunta dos veces seguidas (y la persona a mano).
        preguntas = [invariantes.pregunta_final(t["reply"]) for t in turnos[4:8]]
        textos = [invariantes.normalizar(m.group(0)) if m else "" for m in preguntas]
        for anterior, actual in zip(textos, textos[1:]):
            self.assertFalse(actual and actual == anterior, f"{ctx}: repite {actual!r}")
        self.assertTrue(any("persona" in t["reply"].lower() or any("persona" in (b or "").lower()
                                                                   or "contacten" in (b or "").lower()
                                                                   for b in t["botones"])
                            for t in turnos[5:8]), ctx)
        # T17: sigue con la pintura (no se pierde ni se reinicia).
        self.assertIn("pintura", t17["resumen"], ctx)
        # T19: «todas esas» = las tres opciones (una sigue, dos en la cola).
        ids = t19["ficha"]
        self.assertIn("pendiente:pintura_interior", ids, ctx)
        self.assertEqual(len([i for i in ids if i.startswith("cola:")]), 2, ctx)
        # T21: «toda la casa» aceptado (en la ficha) sin perder la pintura.
        self.assertTrue(detalles.get("toda"), ctx)
        self.assertIn("pintura", t21["resumen"], ctx)
        # T23: no pide el trabajo.
        m = invariantes.pregunta_final(t23["reply"])
        self.assertFalse(m and invariantes.PIDE_CAMPO["trabajo"].search(invariantes.normalizar(m.group(0))), ctx)
        for t in turnos[1:]:
            self.assertNotIn("¿Qué trabajo tienes en mente?", t["reply"], f"{ctx}: {t['cliente']}")

    def test_g26_con_la_nube_falsa(self):
        turnos, detalles, falso, abierto_global = self._correr("nube_falsa")
        self._afirmar(turnos, detalles, "nube")
        # T21 y T23: el primer modelo falla (429 / 400) y responde el segundo.
        self.assertEqual(turnos[10]["llamadas"], 2)
        self.assertEqual(falso.modelos[-2:], ["modelo-b", "modelo-b"] if turnos[11]["llamadas"] == 1
                         else ["modelo-a", "modelo-b"])
        self.assertFalse(turnos[10]["circuito_abierto"])
        self.assertFalse(turnos[11]["circuito_abierto"])
        self.assertFalse(abierto_global)
        self.assertNotEqual(turnos[10]["origen"], "respaldo")

    def test_g26_solo_reglas(self):
        turnos, detalles, _, _ = self._correr("ninguno")
        self._afirmar(turnos, detalles, "reglas")


# ---------------------------------------------------------------------------
# Matriz 5c
# ---------------------------------------------------------------------------
# (mensaje, campo, valor esperado en la ficha)
DETALLES = [
    ("Quiero pintar mi casa de dos pisos", "pisos", 2),
    ("Quiero pintar mi casa de dos pisos", "inmueble", "casa"),
    ("Necesito remodelar el baño de mi apartamento de 60 m2", "m2", 60.0),
    ("Necesito remodelar el baño de mi apartamento de 60 m2", "inmueble", "apartamento"),
    ("Quiero pintar toda la casa", "toda", True),
    ("pintar solo el baño", "espacio", "bano"),
    ("cambiar el piso de la oficina", "inmueble", "oficina"),
    ("pintar el local comercial por fuera", "exterior", True),
    ("pintar el local comercial por fuera", "inmueble", "local"),
    ("enchapar la cocina de mi casa de tres pisos", "pisos", 3),
    ("pintar las paredes por dentro, casa de un piso", "pisos", 1),
    ("pintar las paredes por dentro, casa de un piso", "interior", True),
    ("arreglar el techo, la casa queda en Popayán", "ciudad", "Popayán"),
    ("pintar la fachada de mi casa de 2 pisos", "pisos", 2),
    ("cambiar el piso de un apartamento de 45 metros cuadrados", "m2", 45.0),
    ("cielo raso para toda la oficina", "toda", True),
    ("pintura de un apartamento de 3 por 4", "m2", 12.0),
    ("quiero pintar mi casita de dos plantas", "pisos", 2),
    ("pintar la casa por dentro y por fuera", "exterior", True),
    ("pintar la casa por dentro y por fuera", "interior", True),
]
# Volver a pedir medidas (G27): la pregunta, el «si me cuentas las medidas».
PIDE_MEDIDAS = (r"(?i)si me cuentas las medidas|medidas aproximadas \(|cu[aá]ntos metros|largo y ancho"
                r"|¿[^?]*\bmedidas?\b[^?]*\?")
# (mensajes previos, pedido de estimado)
ESTIMADOS = [
    ([], "dame un estimado de pintar la sala"),
    (["Quiero pintar mi casa"], "dame un estimado"),
    (["Quiero pintar mi casa"], "cuánto me sale más o menos"),
    (["Quiero pintar mi casa"], "quiero un precio aproximado"),
    (["Quiero pintar mi casa de dos pisos"], "y cuánto costaría"),
    (["Quiero pintar mi casa", "Paredes por dentro"], "dame un precio estimado"),
    (["Quiero cambiar el piso de la cocina"], "quiero un estimado"),
    (["Quiero cambiar el piso de la cocina"], "más o menos cuánto vale"),
    (["Quiero pintar mi casa", "dame un estimado"], "nono, quiero un precio estimado"),
    (["Quiero pintar mi casa", "Todas esas"], "dame un estimado"),
    (["Necesito arreglar una gotera"], "cuánto me cobrarían aproximado"),
    (["Quiero un mesón para la cocina"], "dame un valor aproximado"),
    (["Quiero pintar mi casa de dos pisos", "Toda la casa"], "quiero un estimado"),
    (["hola"], "quiero un precio estimado"),
    (["Quiero pintar mi casa", "Ya te dije"], "dame un estimado por favor"),
]


class G26MatrizTests(TestCase):
    def test_veinte_detalles_no_se_pierden(self):
        for mensaje, campo, valor in DETALLES:
            with self.subTest(mensaje=mensaje, campo=campo), motor.entorno("ninguno") as modelo:
                cliente = motor.Cliente(self, modelo)
                cliente.di("Hola")
                t = cliente.di(mensaje)
                detalles = _detalles(cliente)
                self.assertEqual(detalles.get(campo), valor, detalles)
                if detalles.get("m2") or detalles.get("medidas"):
                    # G27: con la medida anotada, la respuesta no la vuelve a pedir.
                    self.assertNotRegex(t["reply"], PIDE_MEDIDAS)

    def test_quince_estimados_en_distintos_pasos(self):
        for previos, pedido in ESTIMADOS:
            with self.subTest(previos=previos, pedido=pedido), motor.entorno("ninguno") as modelo:
                cliente = motor.Cliente(self, modelo)
                cliente.di("Hola")
                for m in previos:
                    cliente.di(m)
                antes = cliente.turnos[-1]
                t = cliente.di(pedido)
                self.assertNotRegex(t["reply"], r"\$\s?\d|\d{1,3}(\.\d{3})+", "sin cifras inventadas")
                self.assertTrue(_detalles(cliente).get("pide_estimado"), "anota «pidió estimado»")
                if antes.get("trabajo_en_curso"):
                    # Con el trabajo anotado: honesto, sin pedir el trabajo otra vez.
                    self.assertTrue(t["trabajo_en_curso"], "no pierde el trabajo")
                    self.assertNotIn("Qué trabajo", t["reply"])
