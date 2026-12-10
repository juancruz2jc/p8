# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_recuperacion_n16.py
# -----------------------------------------------------------------------------
# Pruebas N16 de la recuperación de la base de conocimiento (sin red ni modelo):
# - verbos de servicio y jerga regional recuperan la entrada esperada;
# - «pañete» va a su propia entrada (paniete_yeso), nunca a repello;
# - la tolerancia de tipeo no confunde «esta» con «estafa»;
# - «¿qué hora es?» y el horario de atención no activan horario_visita;
# - «trabajan en alturas» no activa la cobertura; «¿trabajan en Popayán
#   nomás?» no trae zona_rural; la pintura exterior no trae zona_rural;
# - campos opcionales palabras_excluyentes, sinonimos y respuesta_corta;
# - texto seguro de la duración (por confirmar) y respaldos de política con los
#   textos confirmados por el dueño (docs/fuentes_p8_2026-12/).
# Correr: python manage.py test apps.chatbot.test_recuperacion_n16 --parallel 1
# =============================================================================
from django.test import SimpleTestCase

from apps.chatbot.engine import conductor_politicas as pol
from apps.chatbot.engine import conocimiento
from apps.chatbot.engine.rules.knowledge_base import FAQ_BASE


def _ids(texto: str) -> list:
    return [r.entrada["id"] for r in conocimiento.buscar_conocimiento(texto, k=4)]


def _datos(texto: str) -> list:
    """Lo que entraría a DATOS_EMPRESA en el modo conductor."""
    return list(conocimiento.bloque_datos_empresa(texto)) + pol.respaldo(pol.tema_de(texto))


def _entrada(ident: str) -> dict:
    return next(e for e in conocimiento.entradas() if e["id"] == ident)


class SinonimosYJergaTests(SimpleTestCase):
    CASOS = {
        "¿cambian puertas?": "servicios_ofrecidos",
        "colocan rejas en las ventanas": "servicios_ofrecidos",
        "ponen porton en el garaje": "servicios_ofrecidos",
        "pintan fachadas?": "servicios_ofrecidos",
        "enchapan el piso del baño?": "servicios_ofrecidos",
        "me funden la placa del segundo piso": "fases_construccion",
        "nivelan lotes? el mio esta en pendiente": "fases_construccion",
        "me faltan unas baldosas en la cocina": "pisos_opciones",
        "cielo raso en tabla roca lo hacen": "cielo_raso_materiales",
        "quiero un techo falso": "cielo_raso_materiales",
        "empaste o masilla": "repello_vs_estuco",
        "la placa se filtra": "fases_construccion",
        "necesito cambiar una canal de 6 metros": "servicios_ofrecidos",
        "se tapó la canaleta": "servicios_ofrecidos",
        "arreglan bajantes de agua lluvia": "servicios_ofrecidos",
        "tengo una gotera": "servicios_ofrecidos",
        "tengo humedad en la pared": "servicios_ofrecidos",
        "hay una filtración en el techo": "servicios_ofrecidos",
        "cambian tejas": "servicios_ofrecidos",
        "que es el pañete": "paniete_yeso",
        "toca pañetar la pared antes de pintar": "paniete_yeso",
        "una pañetada a la sala": "paniete_yeso",
        "firman contrato?": "contrato_obra",
        "cuanto anticipo piden": "formas_pago",
        "a que hora atienden el whatsapp": "horario_atencion",
    }

    def test_cada_sinonimo_recupera_la_entrada(self):
        for texto, ident in self.CASOS.items():
            with self.subTest(texto=texto):
                self.assertIn(ident, _ids(texto))

    def test_servicios_fuera_de_la_lista_no_traen_la_lista(self):
        # Solo los servicios confirmados por el dueño: el verbo suelto («instalan»)
        # no basta para traer la lista de servicios.
        for texto in ("instalan aire acondicionado", "ponen paneles solares", "instalan gas natural en la cocina",
                      "ponen camaras de seguridad", "dan factura electronica", "pa la cocina tambien"):
            with self.subTest(texto=texto):
                self.assertNotIn("servicios_ofrecidos", _ids(texto))

    def test_tipeo_sin_falsos_parecidos(self):
        self.assertNotIn("paniete_yeso", _ids("me dejaron la pared mal pintada"))
        self.assertNotIn("horario_atencion", _ids("venden materiales? cemento, arena"))
        self.assertNotIn("horario_atencion", _ids("arreglan una ventana que no cierra bien"))

    def test_panete_no_es_repello(self):
        for palabra in ("pañete", "pañetar", "pañetada", "empañete"):
            with self.subTest(palabra=palabra):
                palabras = conocimiento._palabras(palabra)
                self.assertIn("panete", palabras)
                self.assertNotIn("repello", palabras)
        self.assertNotIn("repello_vs_estuco", _ids("que es el pañete"))


class TipeoTests(SimpleTestCase):
    def test_esta_no_es_estafa(self):
        self.assertFalse(conocimiento._parecida("esta", "estafa"))
        for texto in ("si el repello esta bueno toca tumbarlo", "pintan fachadas? la mia esta muy fea",
                      "uy no eso esta muy caro", "no solo estaba preguntando gracias"):
            with self.subTest(texto=texto):
                self.assertNotIn("seriedad_empresa", _ids(texto))
                self.assertIsNone(conocimiento.pregunta_sin_dato(texto))

    def test_palabras_cortas_y_largos_distintos(self):
        self.assertTrue(conocimiento._parecida("popaan", "popayan"))   # sigue tolerando el tipeo
        self.assertFalse(conocimiento._parecida("casa", "cosa"))       # 4 letras: solo exacta
        self.assertFalse(conocimiento._parecida("piso", "pisos"))
        self.assertFalse(conocimiento._parecida("empaste", "empanetes"))  # difieren en 2 letras


class FiltrosDePoliticaTests(SimpleTestCase):
    def test_que_hora_es_no_activa_horario_visita(self):
        for texto in ("¿qué hora es?", "que hora es", "a que hora atienden el whatsapp", "a que hora abren"):
            with self.subTest(texto=texto):
                self.assertNotEqual(pol.tema_de(texto), "horario_visita")
                self.assertNotIn("horario_visita", _ids(texto))
        self.assertEqual(pol.tema_de("¿qué días hacen las visitas?"), "horario_visita")

    def test_trabajan_en_alturas_no_activa_cobertura(self):
        texto = "trabajan en alturas con certificado?"
        self.assertNotEqual(pol.tema_de(texto), "cobertura")
        self.assertNotIn("cobertura_popayan", _ids(texto))
        self.assertIn("trabajo_alturas", _ids(texto))

    def test_popayan_nomas_no_trae_zona_rural(self):
        texto = "¿trabajan en Popayán nomás?"
        self.assertIn("cobertura_popayan", _ids(texto))
        datos = " ".join(_datos(texto))
        self.assertNotIn(conocimiento.texto_aprobado(_entrada("zona_rural")), datos)
        self.assertEqual(pol.RESPALDO["cobertura"], ("cobertura_popayan",))
        self.assertNotIn("Ten en cuenta: como el proyecto es fuera de Popayán", datos)

    def test_pintura_exterior_no_trae_zona_rural(self):
        for texto in ("que pintura usan pa afuera, la que aguanta lluvia", "pintura exterior para la casa"):
            with self.subTest(texto=texto):
                self.assertNotIn("zona_rural", _ids(texto))
                self.assertNotEqual(pol.tema_de(texto), "cobertura")

    def test_la_cobertura_sigue_funcionando(self):
        self.assertEqual(pol.tema_de("trabajan en veredas de Timbío?"), "cobertura")
        self.assertIn("cobertura_popayan", _ids("van hasta cali?"))
        self.assertIn("zona_rural", _ids("mi obra es en zona rural"))


class CamposOpcionalesTests(SimpleTestCase):
    def test_palabras_excluyentes(self):
        entrada = {"id": "x", "palabras_clave": ["cobertura"], "palabras_excluyentes": ["alturas"],
                   "estado": "aprobado", "respuesta_aprobada": "t"}
        self.assertGreater(conocimiento.puntaje(entrada, conocimiento._palabras("cual es la cobertura")), 0)
        self.assertEqual(conocimiento.puntaje(entrada, conocimiento._palabras("cobertura en alturas")), 0)

    def test_sinonimos_de_la_entrada_cuentan_como_palabras_clave(self):
        entrada = {"id": "x", "palabras_clave": ["uno"], "sinonimos": ["canales"]}
        self.assertGreater(conocimiento.puntaje(entrada, conocimiento._palabras("arreglan la canaleta")), 0)

    def test_respuesta_corta_entra_a_datos_empresa(self):
        aprobada = {"estado": "aprobado", "respuesta_aprobada": "Texto largo.", "respuesta_corta": "Corto."}
        self.assertEqual(conocimiento.texto_datos(aprobada), "Corto.")
        self.assertEqual(conocimiento.texto_datos({"estado": "aprobado", "respuesta_aprobada": "Largo."}), "Largo.")
        self.assertEqual(conocimiento.texto_seguro(aprobada), "")

    def test_json_actual_sigue_siendo_compatible(self):
        for e in conocimiento.entradas():
            with self.subTest(id=e["id"]):
                self.assertIsInstance(e.get("sinonimos", []), list)
                self.assertIsInstance(e.get("palabras_excluyentes", []), list)


class TextosConfirmadosTests(SimpleTestCase):
    def test_duracion_aprobada_con_la_frase_segura(self):
        # N17-A (segunda ronda): la duración ya está aprobada; las remodelaciones
        # siguen con la frase segura dentro del mismo texto.
        dur = _entrada("duracion_obra")
        self.assertEqual(dur["estado"], conocimiento.APROBADO)
        self.assertNotIn("respuesta_corta", dur)
        texto = dur["respuesta_aprobada"]
        self.assertIn(pol.NUCLEO_SEGURA, pol.norm(texto))
        self.assertIn("remodelaciones", texto)
        self.assertNotIn("mes y medio", texto)
        self.assertEqual(pol.respaldo("plazo_obra"), [texto])

    def test_respaldos_de_politica(self):
        # N51 (B5): «todas las formas de pago» ya no se muestra; queda el anticipo y los pagos.
        self.assertIn("anticipo", " ".join(pol.respaldo("pagos")))
        self.assertNotIn("todas las formas de pago", " ".join(pol.respaldo("pagos")))
        self.assertIn("no tramitamos planos ni licencias", " ".join(pol.respaldo("licencias")))
        self.assertTrue(pol.respaldo("descuentos"))
        self.assertTrue(pol.respaldo("horario_visita"))

    def test_sin_frases_riesgosas_y_nombres_del_documento_03(self):
        textos = {e["id"]: conocimiento.texto_aprobado(e) for e in conocimiento.entradas()}
        self.assertNotIn("referencias en la visita", textos["experiencia"])
        self.assertNotIn("Confírmanos", textos["requisitos_construccion"])
        self.assertNotIn("como el proyecto es fuera de Popayán", textos["zona_rural"])
        base = {e["id"]: e["respuesta"] for e in FAQ_BASE}
        # N17-A: los clientes institucionales del documento 03, con su nombre exacto.
        for texto in (textos["experiencia"], base["portafolio_general"]):
            for nombre in ("Batallón Popayán", "Batallón Girardot", "Cárcel de Mujeres", "INPEC"):
                self.assertIn(nombre, texto)

    def test_textos_sin_montos_ni_porcentajes(self):
        for e in conocimiento.entradas():
            if "6-dic-2026" in (e.get("fuente") or ""):
                with self.subTest(id=e["id"]):
                    texto = e.get("respuesta_aprobada") or e.get("respuesta_corta") or ""
                    # La duración trae el tamaño de referencia del dueño (80 a 120 m²).
                    self.assertNotRegex(texto.replace("80 a 120 m²", ""), r"\$|%|\d{2,}")
                    self.assertLessEqual(len(texto.split()), 45)
