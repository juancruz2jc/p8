# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_g27_conversacion.py
# -----------------------------------------------------------------------------
# G27 (dic-2026): la conversación real C27 («Quiero a un asesor» / «casa de
# dos pisos, pintarla, ¿por cuánto?» / «Dame un esstimado» / medidas de
# paredes y fachada / «Explícame cada opción» / «no sé qué significa todo
# eso»), con un proveedor LOCAL FALSO que agota el plazo en TODAS las
# llamadas (el respaldo tiene que ser digno aunque el modelo falle).
# Verifica en cada turno I1–I4 (motor.Cliente) y además:
#   B1 ningún turno de usuario espera el plazo de arranque en frío;
#   B2 con el cortacircuitos abierto ningún camino llama al modelo;
#   B3 «esstimado» se entiende como «estimado»;
#   B4 las medidas de paredes y fachada quedan anotadas (aproximadas) y no se
#      pregunta «¿Qué le quieres hacer a las paredes?» (ya dijo pintar);
#   T9 no repite el texto de precio de T5;
#   B5/B6 «explícame» / «no sé qué es eso» explican las opciones (sin la
#      misma pregunta tal cual) con el botón «No sé, que lo defina el técnico»;
#   B7 «ya dejé tu pregunta anotada» solo con el registro en la ficha.
# Matrices: 15 tipeos de palabras críticas, 15 formas de decir medidas, 15
# «no sé qué es eso» en distintos pasos.
# Correr: python manage.py test tests.guiones.test_g27_conversacion --parallel 1
# =============================================================================
import difflib
import re
from unittest.mock import patch

from django.test import TestCase, override_settings

from apps.chatbot.engine import circuito_modelo, detalles_obra, entendimiento_modelo as em
from apps.chatbot.engine import explica_opciones, invariantes, llm_cliente, medidas_obra, router, tipeo_critico
from apps.chatbot.models import ChatSession
from tests.guiones import motor

C27 = [
    "Quiero a un asesor",                                                                      # T1
    "Prefiero contarte aquí",                                                                  # T3
    "Tengo una casa de dos pisos y quiero pintarla, por cuanto me saldría eso?",               # T5
    "Dame un esstimado",                                                                       # T7
    "O sea, ustedes no me dan precios aquí?",                                                  # T9
    "Pues es una casa de dos pisos, las paredes miden de alto 4 metros y de ancho unos 15 metros, también "
    "quisiera la fachada que es de unos 8 metros de alto y 15 de ancho aprox",                 # T11
    "Pintarlas",                                                                               # T13
    "Explícame cada opción por favor",                                                         # T15
    "No sé que es eso de las opciones",                                                        # T17
    "No puedo responder porque te digo que no sé que significa todo eso",                      # T19
]


def _sesion(cliente):
    return router._cargar_sesion_fsm(ChatSession.objects.get(session_id=cliente.session_id))


def _parecido(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, invariantes.normalizar(a), invariantes.normalizar(b)).ratio()


class EspiaLocal:
    """Modelo local falso: SIEMPRE agota el plazo. Anota el plazo pedido y
    si el cortacircuitos estaba abierto cuando lo llamaron."""

    def __init__(self):
        self.llamadas, self.plazos, self.con_circuito_abierto, self.usuarios = 0, [], 0, []

    def llamar(self, sistema, usuario, **kwargs):
        self.llamadas += 1
        self.usuarios.append(usuario)
        self.plazos.append(kwargs.get("plazo_s"))
        if circuito_modelo.abierto():
            self.con_circuito_abierto += 1
        raise llm_cliente.PlazoVencido("plazo vencido (simulado)")


class G27ConversacionTests(TestCase):
    def _correr(self, proveedor="local_lento", frio=True):
        with motor.entorno(proveedor) as modelo:
            espia = EspiaLocal()
            if proveedor == "local_lento":
                em.fijar_cliente_local(espia)
                if frio:
                    em.reiniciar_frio()  # como recién arrancado el servidor (sin precalentar)
            completar = []
            with patch.object(llm_cliente, "llamar_local",
                              side_effect=lambda *a, **k: completar.append(k.get("plazo_s")) or (_ for _ in ()).throw(
                                  llm_cliente.PlazoVencido("simulado"))):
                cliente = motor.Cliente(self, espia if proveedor == "local_lento" else modelo)
                turnos = [cliente.di(m) for m in C27]
            return turnos, cliente, espia, completar

    def test_c27_con_el_modelo_local_que_siempre_vence(self):
        turnos, cliente, espia, completar = self._correr()
        t5, t7, t9, t11, t13, t15, t17, t19 = (turnos[i] for i in range(2, 10))
        # B1: ningún turno de usuario espera más que el plazo normal (12 s).
        plazos = [p for p in espia.plazos + completar if p is not None]
        self.assertTrue(all(p <= 12.0 for p in plazos), f"plazos pedidos: {plazos}")
        # B2: con el circuito abierto no se llama a ningún modelo.
        self.assertEqual(espia.con_circuito_abierto, 0)
        # B3: «esstimado» = estimado (anotado en la ficha, sin cifras).
        self.assertTrue(detalles_obra.pide_estimado(C27[3]))
        self.assertNotIn("Buena pregunta", t7["reply"])
        self.assertNotRegex(t7["reply"], r"\$\s?\d|\d{1,3}(\.\d{3})+")
        # T9 no repite casi literal el texto de precio de T5.
        self.assertLess(_parecido(t5["reply"], t9["reply"]), 0.6, t9["reply"])
        # B4: medidas anotadas (aproximadas) y sin «¿Qué le quieres hacer a las paredes?».
        detalles = detalles_obra.de_capa(_sesion(cliente).capa)
        medidas = detalles.get("medidas") or {}
        self.assertEqual(medidas.get("paredes", {}).get("m2"), 60.0, medidas)
        self.assertEqual(medidas.get("fachada", {}).get("m2"), 120.0, medidas)
        self.assertTrue(medidas["paredes"].get("aproximado"))
        self.assertNotIn("¿Qué le quieres hacer a las paredes?", t11["reply"])
        self.assertIn("60", t11["reply"])  # reconoce la medida con el valor normalizado
        # T13: ya está en la pregunta de la pintura (o la acaba de responder).
        self.assertTrue(t13["reply"])
        # B5/B6: explícame / no sé qué es -> explica, no repite la pregunta tal cual.
        for t in (t15, t17, t19):
            self.assertIn("empaste", t["reply"].lower(), t["cliente"])
            self.assertIn(explica_opciones.ETIQUETA_TECNICO, t["botones"], t["cliente"])
            self.assertLessEqual(motor.palabras(t["reply"]), 60 + 25, t["reply"])
        for anterior, actual in ((t13, t15), (t15, t17), (t17, t19)):
            q_ant, q_act = invariantes.pregunta_final(anterior["reply"]), invariantes.pregunta_final(actual["reply"])
            self.assertFalse(q_ant and q_act and invariantes.normalizar(q_ant.group(0))
                             == invariantes.normalizar(q_act.group(0)), actual["reply"])
        # B7: «anotada» solo si el registro existe en la ficha.
        capa = _sesion(cliente).capa or {}
        anotadas = capa.get("preguntas_anotadas") or []
        for t in turnos:
            if "anotada" in t["reply"].lower():
                self.assertTrue(any(a.get("turno") for a in anotadas), t["reply"])
        self.assertNotIn("anotada", t19["reply"].lower())

    def test_c27_el_boton_del_tecnico_avanza(self):
        with motor.entorno("ninguno") as modelo:
            cliente = motor.Cliente(self, modelo)
            for m in C27[:8]:
                cliente.di(m)
            t = cliente.di(explica_opciones.ETIQUETA_TECNICO)
            self.assertNotIn("empaste antes de pintar", t["reply"])
            sesion = _sesion(cliente)
            self.assertIn("visita", t["reply"].lower())
            self.assertTrue(any("por definir" in str(x).lower() for x in (sesion.trabajos or [])
                                + list(sesion.servicios_acumulados or []) + [sesion.idea or ""])
                            or "por definir" in str(sesion.capa).lower())

    def test_c27_solo_reglas(self):
        turnos, cliente, _, _ = self._correr("ninguno")
        self.assertNotIn("¿Qué le quieres hacer a las paredes?", turnos[5]["reply"])
        for t in turnos[7:10]:
            self.assertIn(explica_opciones.ETIQUETA_TECNICO, t["botones"], t["cliente"])


class G27PlazosYCircuitoTests(TestCase):
    """B1, B2 y B8 sin la conversación completa."""

    def setUp(self):
        circuito_modelo.reiniciar()
        circuito_modelo.fijar_sesion({})

    def tearDown(self):
        circuito_modelo.reiniciar()
        em.fijar_cliente_local(None)

    @override_settings(LLM_PROVEEDOR="local", ENTENDIMIENTO_CON_MODELO=True, ENTENDIMIENTO_LOCAL=True,
                       LLM_LOCAL_TIMEOUT=12, LLM_LOCAL_TIMEOUT_FRIO=40, CHATBOT_PRECALENTAR_LOCAL=False)
    def test_b1_en_frio_el_turno_no_espera_40_segundos(self):
        espia = EspiaLocal()
        em.fijar_cliente_local(espia)
        em.reiniciar_frio()
        capa = {}
        self.assertIsNone(em.entender("quiero pintar", {}, capa=capa))
        self.assertTrue(all(p is None or p <= 12 for p in espia.plazos), espia.plazos)
        self.assertNotIn(40, espia.plazos)

    @override_settings(LLM_PROVEEDOR="local", LLM_LOCAL_TIMEOUT=12, LLM_TIMEOUT_LOCAL_S=25)
    def test_b1_completar_en_turno_usa_el_plazo_normal(self):
        vistos = []
        em.marcar_contacto_local()
        with patch.object(llm_cliente, "llamar_local", side_effect=lambda *a, **k: vistos.append(k.get("plazo_s"))
                          or "ok"):
            llm_cliente.completar("s", "u", tarea="duda_segura")
        self.assertEqual(vistos, [12.0])

    @override_settings(LLM_PROVEEDOR="local")
    def test_b2_completar_consulta_el_cortacircuitos(self):
        n3 = {}
        circuito_modelo.fijar_sesion(n3)
        circuito_modelo.registrar(n3, "timeout")
        circuito_modelo.registrar(n3, "timeout")  # 2 seguidos: abierto
        self.assertTrue(circuito_modelo.abierto(n3))
        llamadas = []
        with patch.object(llm_cliente, "llamar_local", side_effect=lambda *a, **k: llamadas.append(1) or "{}"):
            for tarea in ("clasificador_intencion", "duda_segura", "reconocimiento", "idea_cliente"):
                self.assertIsNone(llm_cliente.completar("s", "u", tarea=tarea))
        self.assertEqual(llamadas, [])

    @override_settings(LLM_PROVEEDOR="local")
    def test_b2_el_rag_consulta_el_cortacircuitos(self):
        from apps.chatbot.engine import adapter
        n3 = {}
        circuito_modelo.fijar_sesion(n3)
        circuito_modelo.registrar(n3, "timeout")
        circuito_modelo.registrar(n3, "timeout")
        with patch.object(adapter, "_get_chatbot") as rag:
            texto = adapter.get_response("¿qué incluye el estuco?")
        rag.assert_not_called()
        self.assertTrue(texto)

    @override_settings(LLM_PROVEEDOR="local")
    def test_b2_completar_cuenta_el_fallo_en_el_circuito(self):
        n3 = {}
        circuito_modelo.fijar_sesion(n3)
        em.marcar_contacto_local()
        with patch.object(llm_cliente, "llamar_local", side_effect=llm_cliente.PlazoVencido("x")):
            llm_cliente.completar("s", "u", tarea="duda_segura")
            llm_cliente.completar("s", "u", tarea="duda_segura")
        self.assertTrue(circuito_modelo.abierto(n3))

    @override_settings(LLM_PROVEEDOR="local", ENTENDIMIENTO_CON_MODELO=True, ENTENDIMIENTO_LOCAL=True,
                       LLM_LOCAL_TIMEOUT=12)
    def test_b8_el_motivo_dice_proveedor_y_fase(self):
        from apps.chatbot.engine import traza_turno
        em.fijar_cliente_local(EspiaLocal())
        em.marcar_contacto_local()
        capa = {}
        em.entender("quiero pintar", {}, capa=capa)
        self.assertEqual(capa["n3"]["fallo"], "timeout")
        self.assertEqual(em.motivo_detallado(capa["n3"]), "timeout:local:entendimiento")
        self.assertTrue(traza_turno.es_motivo_respaldo("timeout:local:entendimiento"))

    @override_settings(LLM_PROVEEDOR="nube", LLM_NUBE_URL_BASE="http://simulado.invalid", LLM_NUBE_CLAVE="x",
                       LLM_NUBE_MODELO="m", LLM_NUBE_MODELOS="", ENTENDIMIENTO_CON_MODELO=True,
                       INTENCION_CON_MODELO=True)
    def test_a1_con_la_nube_nada_llama_a_ollama(self):
        """A1: con LLM_PROVEEDOR=nube ningún camino del turno llama al modelo local."""
        from apps.chatbot.engine import adapter
        locales = []
        with patch.object(llm_cliente, "llamar_local", side_effect=lambda *a, **k: locales.append(1) or "{}"), \
                patch.object(llm_cliente, "llamar_nube", side_effect=llm_cliente.PlazoVencido("x")), \
                patch.object(adapter, "_get_chatbot") as rag:
            self.assertFalse(em.debe_precalentar())
            for tarea in ("clasificador_intencion", "duda_segura", "reconocimiento", "idea_cliente"):
                llm_cliente.completar("s", "u", tarea=tarea, sistema_nube="s", mensaje_nube="u")
                llm_cliente.completar("s", "u", tarea=tarea)
            adapter.get_response("¿qué incluye?")
        self.assertEqual(locales, [])
        rag.assert_not_called()


# ---------------------------------------------------------------------------
# Matrices
# ---------------------------------------------------------------------------
TIPEOS = [
    ("dame un esstimado", "estimado"), ("quiero un estimdo", "estimado"), ("un presupuseto", "presupuesto"),
    ("la cotizasion", "cotizacion"), ("cual es el preico", "precio"), ("el presio por favor", "precio"),
    ("cuamto vale", "cuanto"), ("cuanot me sale", "cuanto"), ("que cossto tiene", "costo"),
    ("el valro de eso", "valor"), ("quiero un asesro", "asesor"), ("con un asesoor", "asesor"),
    ("hablar con una perosna", "persona"), ("una persnoa por favor", "persona"), ("cotisacion", "cotizacion"),
]
# Palabras comunes que NO se convierten en críticas.
NO_TIPEO = ["cuarto", "cuartos", "precioso", "personal", "costa", "calor", "color", "valer", "cuanta", "costado",
            "presento", "asesino", "persiana", "estimar", "cotidiano"]

MEDIDAS = [
    ("las paredes miden de alto 4 metros y de ancho unos 15 metros", "paredes", 60.0),
    ("la fachada es de unos 8 metros de alto y 15 de ancho aprox", "fachada", 120.0),
    ("el piso es de 30 m2", "piso", 30.0),
    ("el techo tiene 25 metros cuadrados", "techo", 25.0),
    ("el piso de la sala es de 4 por 5", "piso", 20.0),
    ("las paredes son de 3 x 10", "paredes", 30.0),
    ("pared de 2,5 metros de alto por 6 de largo", "paredes", 15.0),
    ("la fachada mide 6 de ancho y 7 de alto", "fachada", 42.0),
    ("el cielo raso es de 18 m²", "techo", 18.0),
    ("unos 40 mts cuadrados de piso", "piso", 40.0),
    ("el muro tiene 3 metros de alto y 12 de largo", "paredes", 36.0),
    ("techo de 5x6", "techo", 30.0),
    ("son 50 metros cuadrados de paredes", "paredes", 50.0),
    ("la fachada de 10 por 9 metros", "fachada", 90.0),
    ("piso de 3.5 por 4 metros", "piso", 14.0),
]

# (mensajes para llegar al paso, «no sé qué es eso», palabra que debe salir en la explicación)
NO_SE_QUE_ES = [
    (["Quiero pintar las paredes de la sala", "Pintarlas"], "no sé qué es eso", "empaste"),
    (["Quiero pintar las paredes de la sala", "Pintarlas"], "explícame las opciones", "fondeo"),
    (["Quiero arreglar las paredes"], "qué significa eso", "estuco"),
    (["Quiero arreglar las paredes"], "no entiendo las opciones", "repello"),
    (["Quiero cambiar el piso"], "cuál me conviene", "porcelanato"),
    (["Quiero cambiar el piso"], "no sé qué es laminado", "laminado"),
    (["Quiero hacer un cielo raso"], "qué es eso del drywall", "drywall"),
    (["Quiero hacer un cielo raso"], "explícame cada opción", "pvc"),
    (["Quiero un mesón para la cocina"], "no sé cuál es la diferencia", "granito"),
    (["Quiero estucar la sala"], "no entiendo qué es cada uno", "acrílico"),
    (["Quiero repellar un muro"], "qué es eso", "relleno"),
    (["Quiero hacerle algo a la fachada"], "explícame", "enchap"),
    (["Necesito arreglar la tubería"], "no sé qué significa", "aguas negras"),
    (["Quiero cambiar las ventanas"], "cuál me recomiendas", "aluminio"),
    (["Quiero cambiar la cerámica del piso"], "no sé qué es eso del repello", "repello"),
]


class G27MatricesTests(TestCase):
    def test_quince_tipeos_de_palabras_criticas(self):
        for texto, palabra in TIPEOS:
            with self.subTest(texto=texto):
                self.assertIn(palabra, tipeo_critico.corregir(texto).split())
        for palabra in NO_TIPEO:
            with self.subTest(comun=palabra):
                self.assertEqual(tipeo_critico.corregir(palabra), palabra)

    def test_tipeo_con_el_modelo_caido(self):
        with motor.entorno("local_caido") as modelo:
            cliente = motor.Cliente(self, modelo)
            cliente.di("Hola")
            cliente.di("Quiero pintar mi casa")
            cliente.di("dame un esstimado")
            self.assertTrue(detalles_obra.de_capa(_sesion(cliente).capa).get("pide_estimado"))

    def test_quince_formas_de_decir_medidas(self):
        for texto, superficie, m2 in MEDIDAS:
            with self.subTest(texto=texto):
                medidas = medidas_obra.extraer(texto)
                self.assertIn(superficie, medidas, medidas)
                self.assertAlmostEqual(medidas[superficie]["m2"], m2)
                self.assertTrue(medidas[superficie]["aproximado"])

    def test_quince_formas_de_decir_medidas_pasan_por_la_ficha(self):
        # No basta con el extractor: cada forma queda en la ficha de la sesión.
        for texto, superficie, m2 in MEDIDAS:
            with self.subTest(texto=texto), motor.entorno("ninguno") as modelo:
                cliente = motor.Cliente(self, modelo)
                cliente.di("Hola")
                cliente.di(texto)
                medidas = detalles_obra.de_capa(_sesion(cliente).capa).get("medidas") or {}
                self.assertAlmostEqual((medidas.get(superficie) or {}).get("m2") or 0, m2, msg=str(medidas))

    def test_el_area_del_inmueble_no_es_de_una_superficie(self):
        # Regresión: «el piso de un apartamento de 45 m²» guardaba 45 m² como
        # medida del piso; con «paredes» habría anotado 45 m² de paredes.
        casos = [
            ("cambiar el piso de un apartamento de 45 metros cuadrados", 45.0, {}),
            ("pintar las paredes de un apartamento de 45 m2", 45.0, {}),
            ("casa de unos 120 metros cuadrados, las paredes de 3 por 10", 120.0, {"paredes": 30.0}),
            ("las paredes de la casa miden 4 por 5", None, {"paredes": 20.0}),
        ]
        for texto, m2, superficies in casos:
            with self.subTest(texto=texto):
                det = detalles_obra.extraer(texto)
                self.assertEqual(det.get("m2"), m2, det)
                self.assertEqual({k: v["m2"] for k, v in (det.get("medidas") or {}).items()}, superficies, det)

    def test_con_el_area_del_inmueble_el_precio_no_pide_medidas(self):
        with motor.entorno("ninguno") as modelo:
            cliente = motor.Cliente(self, modelo)
            cliente.di("Hola")
            t1 = cliente.di("cambiar el piso de un apartamento de 45 metros cuadrados")
            t2 = cliente.di("cuánto me sale?")
            self.assertEqual(detalles_obra.de_capa(_sesion(cliente).capa).get("m2"), 45.0)
            for t in (t1, t2):
                self.assertNotIn("si me cuentas las medidas", t["reply"].lower())
                self.assertNotIn("medidas aproximadas", t["reply"].lower())

    def test_las_medidas_no_se_vuelven_a_pedir(self):
        with motor.entorno("ninguno") as modelo:
            cliente = motor.Cliente(self, modelo)
            cliente.di("Hola")
            cliente.di("Quiero pintar mi casa, las paredes miden 3 de alto y 10 de ancho")
            t = cliente.di("cuánto me sale?")
            self.assertNotIn("si me cuentas las medidas", t["reply"].lower())
            self.assertNotIn("medidas aproximadas", t["reply"].lower())

    def test_quince_no_se_que_es_eso_en_distintos_pasos(self):
        for previos, pedido, palabra in NO_SE_QUE_ES:
            with self.subTest(previos=previos, pedido=pedido), motor.entorno("ninguno") as modelo:
                cliente = motor.Cliente(self, modelo)
                cliente.di("Hola")
                for m in previos:
                    cliente.di(m)
                antes = cliente.turnos[-1]
                t = cliente.di(pedido)
                self.assertIn(invariantes.normalizar(palabra), invariantes.normalizar(t["reply"]), t["reply"])
                self.assertIn(explica_opciones.ETIQUETA_TECNICO, t["botones"])
                self.assertLessEqual(len(re.findall(r"\w+", explica_opciones.ultima_explicacion(t["reply"]))), 60)
                self.assertNotRegex(t["reply"], r"\$\s?\d|\d{1,3}(\.\d{3})+")
                q_ant, q_act = invariantes.pregunta_final(antes["reply"]), invariantes.pregunta_final(t["reply"])
                self.assertFalse(q_ant and q_act and q_ant.group(0) == q_act.group(0), t["reply"])
