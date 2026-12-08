# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n46.py
# -----------------------------------------------------------------------------
# Pruebas N46 (decisiones del dueño del 8-dic, precios de referencia y
# hallazgos de la batería 20261208_113638). Sin red ni modelo real.
# 1. El 04: prueba de congruencia de TODAS las filas (precios_04.py) y el
#    árbol igual al 04.
# 2. Rangos de referencia por unidad de cobro (fachada 6x20, sanitario 1 y 2,
#    4 ventanas, paquetes, techo, mesón, construcción por etapas, preguntas
#    generales, después del envío).
# 3. Hallazgos: respaldo sin servicio duplicado (c114), plazo del turno,
#    visita repetida por sentido, cierre en el paso de la visita (c117),
#    hipótesis del costo de la visita, «¿Seguimos…?» tras el costo (c112).
# 4. Portafolio y cobertura (01 y 03), botón «Ver nuestros proyectos».
# 5. Textos de la visita (cobertura y viáticos, lunes, WhatsApp).
# 6. Proyecto grande explicativo; «bodega».
# 7. Pintura de rejas, portones y estructuras metálicas (adicional, sin precio).
# 8. c128: sin la pregunta del correo repetida tras «tampoco».
# Correr: python manage.py test tests.guiones.test_n46 --parallel 1
# =============================================================================
import time
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings

from apps.chatbot.engine import conductor
from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import conductor_memoria as cm
from apps.chatbot.engine import conductor_validador as vd
from apps.chatbot.engine import contacto_persona, costo_visita, guarda_final, llm_cliente
from apps.chatbot.engine import estimado_referencial as er
from apps.chatbot.engine.rules import conversation_manager as cmg
from apps.chatbot.engine.rules import regex_validators as rv
from tests.guiones import motor
from tests.guiones import precios_04 as p04
from tests.guiones.caminos.motor_caminos import DATOS, VISITA
from tests.guiones.conductor_falso import activo
from tests.guiones.test_n30 import _Conversacion

SALA = "quiero pintar la sala, son 40 metros cuadrados"
ADV = "no reemplaza un presupuesto con planos y estudio de suelos"


# ---------------------------------------------------------------------------
# 1. El 04
# ---------------------------------------------------------------------------
class Congruencia04Tests(SimpleTestCase):
    # 7d: la mano de obra (+$8.000–$18.000) no es menor que el mínimo con
    # materiales (+$9.000). No estaba en las filas autorizadas: decisión del dueño.
    PENDIENTES_DEL_DUENO = ["R7d"]

    def test_todas_las_filas(self):
        self.assertEqual(len(p04.filas_04()), 79)
        self.assertEqual(p04.incongruentes_04(), self.PENDIENTES_DEL_DUENO)

    def test_la_regla_detecta_una_fila_incoherente(self):
        filas = [{"id": "X1", "nombre": "", "mo": "$70.000", "cm": "$55.000 – $80.000"},
                 {"id": "X2", "nombre": "", "mo": "$20.000 – $60.000", "cm": "$55.000 – $80.000"},
                 {"id": "X3", "nombre": "", "mo": "$54.999", "cm": "$55.000 – $80.000"},
                 {"id": "X4", "nombre": "", "mo": "similar a 7a/7b", "cm": "+$6.000 – $10.000"},
                 {"id": "X5", "nombre": "", "mo": "N/A", "cm": "$1.000"},
                 {"id": "X6", "nombre": "", "mo": "sin costo adicional", "cm": "sin costo adicional"},
                 {"id": "X7", "nombre": "", "mo": "según proporción", "cm": "según proporción"}]
        with mock.patch.object(p04, "filas_04", return_value=filas):
            self.assertEqual(p04.incongruentes_04(), ["X1", "X2"])

    def test_filas_corregidas_en_el_arbol(self):
        # Las 8 filas autorizadas: el árbol (recargado) dice lo mismo que el 04.
        filas = {f["id"]: f for f in p04.filas_04()}
        claves = {"R2": "pisos_paredes_pintura:2", "R7a": "pisos_paredes_pintura:7a",
                  "R8a": "pisos_paredes_pintura:8a", "R10b": "pisos_paredes_pintura:10b",
                  "C1": "construccion_nueva:1", "C7": "construccion_nueva:7", "C18": "construccion_nueva:18",
                  "C15": "construccion_nueva:15"}
        for ident, clave in claves.items():
            with self.subTest(ident=ident):
                cifras = p04._cifras(filas[ident]["mo"])
                mo = p04.servicio(clave)["precio_solo_mano_obra"]
                self.assertEqual((mo["min"], mo["max"]), (min(cifras), max(cifras)))
        self.assertIn("Paquete", p04.servicio("construccion_nueva:15")["unidad_cobro"])

    def test_ya_no_hay_incoherentes_en_el_catalogo(self):
        self.assertEqual(er.incoherentes(), [])


# ---------------------------------------------------------------------------
# 2. Precios de referencia
# ---------------------------------------------------------------------------
class PreciosReferenciaTests(_Conversacion):
    def _di(self, *mensajes):
        return self.charla(list(mensajes))

    def test_fachada_6x20(self):
        reply = self._di("cuánto cuesta pintar una fachada de 6x20").turnos[-1]["reply"]
        cm8d = p04.servicio("fachada_exteriores:8d")["precio_con_materiales"]
        self.assertIn("unos 120 m² para la pintura exterior", reply)
        self.assertIn(f"entre {p04.pesos(cm8d['min'] * 120)} y {p04.pesos(cm8d['max'] * 120)}", reply)

    def test_sanitario_reparar_y_dos(self):
        uno = self._di("cuánto cuesta reparar un sanitario").turnos[-1]["reply"]
        mo = p04.servicio("plomeria_electricidad:13a")["precio_solo_mano_obra"]["min"]
        self.assertIn(f"{p04.pesos(mo)} por unidad; es el precio de instalación", uno)
        self.assertIn(er.REPARACION.strip(), uno)
        self.assertNotIn("según el diseño y la medida", uno)
        dos = self._di("cuánto cuestan 2 sanitarios").turnos[-1]["reply"]
        self.assertIn(f"{p04.pesos(mo * 2)} de instalación; los aparatos van aparte", dos)

    def test_cuatro_ventanas(self):
        reply = self._di("cuánto cuestan 4 ventanas en aluminio").turnos[-1]["reply"]
        cm26 = p04.servicio("carpinteria:26a")["precio_con_materiales"]
        self.assertIn("con 4 unidades", reply)
        self.assertIn(f"entre {p04.pesos(cm26['min'] * 4)} y {p04.pesos(cm26['max'] * 4)}", reply)

    def test_paquete_bano_completo(self):
        conv = self._di("cuánto cuesta remodelar el baño", "El paquete completo")
        primero = conv.turnos[0]
        self.assertIn("por paquete con materiales", primero["reply"])
        self.assertIn("baño estándar de 3 a 5 m²", primero["reply"])
        self.assertEqual(primero["reply"].count("Como referencia"), 1)  # sin el rango repetido
        self.assertTrue(primero["reply"].endswith(cm.PREGUNTA_PAQUETE))
        self.assertEqual(primero["botones"], ["El paquete completo", "Solo una parte"])
        self.assertIn(cm.PAQUETE_COMPLETO, conv.turnos[1]["reply"])

    def test_paquete_cocina_una_parte(self):
        conv = self._di("quiero remodelar la cocina", "Solo una parte")
        self.assertIn("cocina estándar de 8 a 12 m²", conv.turnos[0]["reply"])
        self.assertEqual(conv.turnos[1]["reply"], cm.PAQUETE_PARTE)

    def test_techo_y_meson(self):
        # El techo (cubierta) no es un cielo raso: sin los precios de cielo raso.
        techo = self._di("cuánto cuesta cambiar el techo").turnos[-1]["reply"]
        self.assertNotIn("PVC", techo)
        self.assertNotIn("$", techo)
        meson = self._di("cuánto cuesta un mesón en granito").turnos[-1]["reply"]
        cm24 = p04.servicio("bano_cocina_integral:24a")["precio_con_materiales"]
        self.assertIn(f"entre {p04.pesos(cm24['min'])} y {p04.pesos(cm24['max'])} por mesón con materiales", meson)

    def test_construccion_por_etapas_sin_total(self):
        reply = self._di("cuánto cuesta construir una casa").turnos[-1]["reply"]
        self.assertIn("se cotiza por etapas", reply)
        self.assertIn("la cimentación, entre", reply)
        self.assertIn("no reemplazan un presupuesto basado en planos y estudio de suelos", reply)
        self.assertNotIn("Por ejemplo", reply)
        placa = er.calcular({"flujo_id": "10", "flujo_categoria": "construccion_nueva",
                             "tipo": {"valor": "x", "origen": "confirmado"}})
        self.assertIn(ADV, placa["texto"])
        self.assertNotIn("Por ejemplo", placa["texto"])
        self.assertIsNone(er.total_para_ficha([{"flujo_id": "10", "flujo_categoria": "construccion_nueva",
                                                "tipo": {"valor": "x", "origen": "confirmado"},
                                                "medida": {"valor": {"valor": 80, "unidad": "m2"},
                                                           "origen": "dicho"}}]))

    def test_unidades_de_cobro(self):
        def texto(clave):
            categoria, _, ident = clave.partition(":")
            return er.calcular({"flujo_id": ident, "flujo_categoria": categoria,
                                "tipo": {"valor": "x", "origen": "confirmado"}})["texto"]
        self.assertIn("por metro lineal con materiales (solo mano de obra:", texto("plomeria_electricidad:11"))
        self.assertIn("por metro lineal)", texto("plomeria_electricidad:11"))
        self.assertIn("los aparatos van aparte", texto("plomeria_electricidad:40"))
        self.assertIn("solo en mano de obra", texto("pisos_paredes_pintura:31"))  # 31–40: solo mano de obra
        self.assertIn("la red hidráulica", texto("construccion_nueva:13"))
        self.assertIn("por paquete", texto("construccion_nueva:15"))

    def test_preguntas_generales_de_precio(self):
        for frase in ("¿cuáles son sus precios?", "precios?", "me pueden dar precios", "cuánto cobran?"):
            with self.subTest(frase=frase):
                reply = self._di(frase).turnos[-1]["reply"]
                self.assertIn("rangos de referencia", reply)
                self.assertEqual(self._di(frase).turnos[-1]["conductor"], 0)

    def test_validador_rechaza_no_damos_precios(self):
        for texto in ("No damos precios por aquí.", "No manejamos precios en el chat."):
            with self.subTest(texto=texto):
                self.assertTrue(vd._NIEGA_PRECIOS.search(rv.normalizar(texto)))
        for texto in ("Te damos rangos de referencia.", "El precio final se confirma en la visita."):
            with self.subTest(texto=texto):
                self.assertFalse(vd._NIEGA_PRECIOS.search(rv.normalizar(texto)))

    def test_despues_del_envio(self):
        conv = self._di(SALA, "Sí, sigamos", DATOS, VISITA, "cuánto me costaría?")
        reply = conv.turnos[-1]["reply"]
        self.assertIn("Con 40 m²", reply)
        self.assertIn(f"a una mano: {p04.pesos(6000 * 40)}", reply.replace("–", " "))
        conv = self._di("quiero pintar el portón", "Sí, sigamos", DATOS, VISITA, "y cuánto vale?")
        reply = conv.turnos[-1]["reply"]
        self.assertNotIn("Precio de referencia", reply)
        self.assertNotIn("$", reply)


# ---------------------------------------------------------------------------
# 3. Hallazgos de la batería
# ---------------------------------------------------------------------------
class RespaldoSinDuplicadoTests(TestCase):
    """3a (c114): el modelo vence y la ficha ya tiene el trabajo con su medida."""

    def test_plazo_vencido(self):
        guion = {SALA: llm_cliente.PlazoVencido("plazo")}
        with motor.entorno("nube_falsa") as modelo, activo(guion):
            cliente = motor.Cliente(self, modelo)
            turno = cliente.di(SALA)
        self.assertIn("Anoto: pintura interior", turno["reply"])
        self.assertIn("40 m²", turno["reply"])
        self.assertTrue(turno["reply"].endswith("¿Seguimos con la cotización?"))
        self.assertNotIn("¿Qué quieres pintar?", turno["reply"])


class PlazoDelTurnoTests(SimpleTestCase):
    """3b: CONDUCTOR_PLAZO_TURNO_S."""

    def test_por_defecto_8(self):
        self.assertEqual(llm_cliente.plazo_turno_s(), 8.0)

    @override_settings(CONDUCTOR_PLAZO_TURNO_S=3)
    def test_configurable(self):
        self.assertEqual(llm_cliente.plazo_turno_s(), 3.0)

    def test_recorta_y_vence(self):
        self.assertEqual(llm_cliente.recortar_al_turno(12.0), 12.0)  # fuera de un turno: igual
        with llm_cliente.plazo_del_turno(2.0):
            self.assertLessEqual(llm_cliente.recortar_al_turno(12.0), 2.0)
        with llm_cliente.plazo_del_turno(0.01):
            time.sleep(0.02)
            with self.assertRaises(llm_cliente.PlazoVencido):
                llm_cliente.recortar_al_turno(12.0)

    def test_la_llamada_usa_lo_que_queda(self):
        plazos = []

        def post(url, cuerpo, plazo_s, encabezados=None):
            plazos.append(plazo_s)
            return {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}
        with mock.patch.object(llm_cliente, "_post_con_plazo", post), llm_cliente.plazo_del_turno(1.5):
            llm_cliente.llamar_nube("s", "u", url_base="http://x", clave="k", modelo="m", plazo_s=10)
        self.assertLessEqual(plazos[0], 1.5)


class VisitaRepetidaTests(SimpleTestCase):
    """3c (c117): la invitación a la visita dicha con otras palabras."""

    def test_por_sentido(self):
        texto = ("Entendido, Ana. Cuando estés listo, elige la fecha y hora de la visita técnica. "
                 + cfg.RETOMA_HORARIO)
        self.assertNotIn(cfg.RETOMA_HORARIO, guarda_final._sin_retoma_duplicada(texto))

    def test_no_quita_si_no_la_pide(self):
        texto = "Claro, la visita es gratis. " + cfg.RETOMA_HORARIO
        self.assertEqual(guarda_final._sin_retoma_duplicada(texto), texto)


class CierreEnLaVisitaTests(_Conversacion):
    """3d (c117): «no ya bien» en el paso de la visita registra sin fecha."""

    def test_no_ya_bien(self):
        conv = self.charla([SALA, "Sí, sigamos", DATOS, "no ya bien"])
        self.assertIn("Tu solicitud ya está registrada", conv.turnos[-1]["reply"])
        self.assertIsNotNone(conv.solicitud())

    def test_frases(self):
        for frase in ("no ya bien", "así está bien", "no gracias"):
            self.assertTrue(conductor._cierre_en_horario(frase), frase)
        for frase in ("no puedo", "el lunes a las 8", "¿la visita tiene costo?"):
            self.assertFalse(conductor._cierre_en_horario(frase), frase)


class HipotesisVisitaTests(SimpleTestCase):
    """3f: hipótesis sobre el costo de la visita."""
    ANTERIOR = costo_visita.RESPALDO

    def test_reconoce(self):
        casos = {"si es rural": {"rural": True}, "si es en Cajibío": {"municipio": "Cajibío"},
                 "y en una vereda?": {"rural": True}, "si es en el campo me cobran?": {"rural": True},
                 "y si es en Silvia?": {"municipio": "Silvia"}, "y en Cali?": {"municipio": "Cali"}}
        for frase, esperado in casos.items():
            with self.subTest(frase=frase):
                self.assertEqual(costo_visita.hipotesis(frase, self.ANTERIOR), esperado)
        self.assertEqual(costo_visita.hipotesis("si es zona rural me cobran?"), {"rural": True})

    def test_textos(self):
        self.assertIn("viáticos", costo_visita.texto_hipotesis({"rural": True}))
        self.assertIn("En Cali no hay una tarifa fija", costo_visita.texto_hipotesis({"municipio": "Cali"}))
        self.assertIn("No, en Silvia la visita técnica es gratis", costo_visita.texto_hipotesis({"municipio": "Silvia"}))

    def test_no_activa(self):
        otra = "¿Esa zona es urbana o rural?"
        for frase in ("si es rural", "y en Cali?", "Popayán", "rural", "y en la cocina?", "trabajan en Cali?",
                      "quiero pintar una finca"):
            with self.subTest(frase=frase):
                self.assertIsNone(costo_visita.hipotesis(frase, otra))


class CostoVisitaConversacionTests(_Conversacion):
    def test_rural_tras_el_costo(self):
        conv = self.charla([SALA, "y la visita tiene costo", "si es rural"])
        self.assertIn("¿Seguimos con la cotización?", conv.turnos[1]["reply"])  # 3g (c112)
        self.assertIn(costo_visita.RURAL, conv.turnos[2]["reply"])


# ---------------------------------------------------------------------------
# 4. Portafolio y cobertura
# ---------------------------------------------------------------------------
class PortafolioTests(_Conversacion):
    def test_validador_permite_el_01_y_03(self):
        for texto in ("Sí, hemos trabajado en Bogotá, en la Cárcel de Mujeres y el INPEC.",
                      "Hemos trabajado en Cali, Medellín y Pereira.", "Hemos trabajado en el SENA de Santander de Quilichao.",
                      "Hemos trabajado en el Batallón Girardot en Medellín."):
            with self.subTest(texto=texto):
                self.assertIsNone(vd.afirmacion_sobre_empresa(texto))

    def test_validador_sigue_bloqueando(self):
        for texto in ("Hemos trabajado en Pasto.", "Hemos trabajado en Cali y Pasto.",
                      "Hemos realizado más de 100 obras realizadas.", "Tenemos 10 años de experiencia.",
                      "Damos garantía de un año.", "Hemos hecho más de 200 proyectos en Bogotá"):
            with self.subTest(texto=texto):
                self.assertIsNotNone(vd.afirmacion_sobre_empresa(texto))

    def test_respuestas_cortas(self):
        casos = {"Han trabajado en Bogotá?": "Sí, hemos trabajado en Bogotá: pintura en la Cárcel de Mujeres",
                 "han hecho obras en batallones?": "Batallón Girardot",
                 "Cuantas obras han realizado ustedes?": "No tengo un conteo de obras",
                 "han trabajado en Pasto?": "Para una obra en Pasto, el equipo de p8 evalúa cada caso"}
        for frase, esperado in casos.items():
            with self.subTest(frase=frase):
                turno = self.charla([frase]).turnos[-1]
                self.assertIn(esperado, turno["reply"])
                self.assertIn(cm.ETIQUETA_PROYECTOS, turno["botones"])
                self.assertEqual(turno["conductor"], 0)

    def test_bloque_una_sola_vez(self):
        conv = self.charla(["quisiera saber si son confiables", "tienen experiencia?", "han trabajado en Bogotá?"])
        bloque = "Hemos trabajado en conjuntos como La Estación"
        self.assertEqual(sum(bloque in t["reply"] for t in conv.turnos), 1)

    def test_boton_proyectos(self):
        self.assertEqual(cm.boton_proyectos(), {"label": "Ver nuestros proyectos", "value": "/proyectos/#projects-grid",
                                                "href": "/proyectos/#projects-grid"})


# ---------------------------------------------------------------------------
# 5. Visita: cobertura, días y WhatsApp
# ---------------------------------------------------------------------------
class TextosVisitaTests(SimpleTestCase):
    def test_cobertura_viaticos(self):
        from apps.chatbot.engine import conocimiento
        entrada = next(e for e in conocimiento.entradas() if e["id"] == "cobertura_viaticos")
        self.assertIn("Fuera de Popayán, Silvia, Piendamó, Timbío y El Tambo, o si la obra queda en zona rural",
                      entrada["respuesta_aprobada"])

    def test_dias(self):
        from apps.chatbot.engine import conocimiento
        entrada = next(e for e in conocimiento.entradas() if e["id"] == "horario_visita")
        self.assertEqual(entrada["respuesta_aprobada"], "Las visitas técnicas son los lunes, de 8 a. m. a 6 p. m.; "
                                                        "si ese día no te sirve, el equipo acuerda otra fecha contigo.")
        self.assertIn("el equipo acuerda otra fecha contigo", cmg.MENSAJE_SIN_HORARIO)

    @override_settings(WHATSAPP_NUMBER="+573123198088")
    def test_whatsapp(self):
        self.assertEqual(contacto_persona.whatsapp_legible(), "+57 312 319 8088")
        self.assertEqual(contacto_persona.WHATSAPP_TEXTO.format(whatsapp=contacto_persona.whatsapp_legible()),
                         "Puedes escribirnos por WhatsApp o llamarnos al +57 312 319 8088.")

    @override_settings(WHATSAPP_NUMBER="+573001112233")
    def test_whatsapp_de_relleno(self):
        self.assertIsNone(contacto_persona.whatsapp_legible())


# ---------------------------------------------------------------------------
# 6. Proyecto grande
# ---------------------------------------------------------------------------
class ProyectoGrandeTests(_Conversacion):
    def test_bodega(self):
        for frase in ("bodega", "quiero hacer una bodega", "Quiero construir una bodega de 300 m2"):
            self.assertTrue(cm.es_proyecto_grande(rv.normalizar(frase)), frase)
        for frase in ("quiero pintar la bodega", "arreglar el piso de la bodega", "han hecho bodegas?"):
            self.assertFalse(cm.es_proyecto_grande(rv.normalizar(frase)), frase)

    def test_texto_explicativo(self):
        reply = self.charla(["quiero hacer una bodega"]).turnos[-1]["reply"]
        self.assertIn("obra gris por etapas", reply)
        self.assertIn("Te recomiendo hablar con una persona del equipo", reply)
        self.assertNotRegex(reply, r"(?i)tramit|gestionamos|nosotros hacemos los planos")


# ---------------------------------------------------------------------------
# 7. Pintura de rejas, portones y estructuras metálicas
# ---------------------------------------------------------------------------
class PinturaMetalTests(_Conversacion):
    def test_variantes(self):
        for frase in ("quiero pintar el portón", "necesito pintar la baranda de la escalera",
                      "quiero pintar la reja de la ventana", "quiero aplicar anticorrosivo a la reja"):
            with self.subTest(frase=frase):
                self.assertEqual(cm.pintura_de_metal(frase), cm.NOMBRE_PINTURA_METAL)

    def test_no_activa(self):
        for frase in ("quiero instalar una reja nueva", "quiero hacer un portón", "pintar la sala"):
            self.assertIsNone(cm.pintura_de_metal(frase), frase)

    def test_precio_y_largo(self):
        conv = self.charla(["cuánto cuesta pintar la baranda de la escalera", "son 6 metros"])
        self.assertIn(cm.METAL_SIN_PRECIO, conv.turnos[0]["reply"])
        self.assertIn("anoté 6 m de largo", conv.turnos[1]["reply"])

    def test_seis_metros_por_m2_sigue_ambiguo(self):
        # En un trabajo por m² «6 metros» no se toma como largo (N46 solo para lineales).
        reply = self.charla(["quiero pintar la sala", "son 6 metros"]).turnos[-1]["reply"]
        self.assertNotIn("6 m de largo", reply)

    def test_primera_respuesta(self):
        reply = self.charla(["Hola por cuanto me sale pintar una reja"]).turnos[-1]["reply"]
        self.assertIn(cm.METAL_SIN_PRECIO, reply)
        self.assertNotIn("La reja se cotiza", reply)
        self.assertNotIn("$", reply)
