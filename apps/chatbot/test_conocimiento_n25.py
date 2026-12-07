# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_conocimiento_n25.py
# -----------------------------------------------------------------------------
# Pruebas N25 (sin red, sin modelo): las 39 entradas de servicios (srv_*)
# cargadas en conocimiento_p8.json desde docs/conocimiento_propuesto/
# servicios_borrador.json, con la sexta ronda del dueño
# (docs/fuentes_p8_2026-12/respuestas_dueno_2026-12-06_sexta_ronda.md):
# - carga: 39, aprobadas, con fuente; 8 «sin_detalle» sin «que_incluye»;
# - ningún texto trae precios (tampoco srv_mesones, aunque desde N26 el
#   estimado de mesones vuelve a dar $37.000 por m² solo mano de obra);
# - DATOS_EMPRESA: la respuesta corta siempre; el «qué incluye» solo si se
#   pide (o si la coincidencia es por una palabra clave del detalle), solo
#   del primer resultado y dentro del tope de 220 tokens;
# - «sin_detalle» ante «¿qué incluye?»: el alcance se define en la visita;
# - textos ajustados con el dueño (escombros, calentador eléctrico, sin
#   certificación, estudio de suelos) y excluyentes de la medición;
# - respuesta fija de un servicio solo para «¿hacen X?» / «¿qué incluye X?»
#   (no para explicaciones ni con dos servicios empatados);
# - lineales (32, 34–36) por m² en el árbol;
# - N27: rampas, red hidrosanitaria y demolición con los textos validados por
#   el arquitecto (6-dic-2026): fuente propia, corta ≤ 35 palabras, el texto
#   completo como «qué incluye» y sin frases repetidas en una respuesta.
# Medición: docs/diagnostico_conocimiento/H_carga_servicios_N25.md.
# Correr: python manage.py test apps.chatbot.test_conocimiento_n25 --parallel 1
# =============================================================================
import json
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from apps.chatbot.engine import conocimiento, llm_cliente
from apps.chatbot.engine.rules import servicios_catalogo as sc

BORRADOR = Path(settings.BASE_DIR) / "docs" / "conocimiento_propuesto" / "servicios_borrador.json"
SIN_DETALLE = {"srv_panete_yeso", "srv_canales_bajantes", "srv_goteras_impermeabilizacion", "srv_cubierta_teja",
               "srv_electricas_remodelacion", "srv_rejas_portones", "srv_garajes", "srv_terrazas"}
ARQUITECTO = "validación del arquitecto, 6-dic-2026"
VALIDADAS = {"srv_rampas", "srv_redes_hidrosanitarias_obra", "srv_demolicion"}
PRECIO = re.compile(r"\$|\d{1,3}(?:[.,]\d{3})+|\bpesos\b|\d", re.IGNORECASE)


def _srv() -> dict:
    return {e["id"]: e for e in conocimiento.entradas() if e["id"].startswith("srv_")}


def _ids(texto: str, k: int = 2) -> list:
    return [r.entrada["id"] for r in conocimiento.buscar_conocimiento(texto, k=k)]


def _tokens(bloque: list) -> int:
    return llm_cliente.estimar_tokens(conocimiento.ENCABEZADO_DATOS, *bloque)


class CargaTests(SimpleTestCase):
    def test_las_39_aprobadas_con_fuente(self):
        borrador = {e["id"] for e in json.loads(BORRADOR.read_text(encoding="utf-8"))["entradas"]}
        srv = _srv()
        self.assertEqual(len(srv), 39)
        self.assertEqual(set(srv), borrador)
        for ident, e in srv.items():
            with self.subTest(id=ident):
                self.assertEqual(e["estado"], conocimiento.APROBADO)
                self.assertEqual(e["tema"], "servicio")
                self.assertEqual(e["respuesta_aprobada"], e["respuesta_corta"])
                self.assertIn(ARQUITECTO if ident in VALIDADAS else "N25", e["fuente"])

    def test_sin_detalle(self):
        srv = _srv()
        self.assertEqual({i for i, e in srv.items() if e.get("sin_detalle")}, SIN_DETALLE)
        for ident, e in srv.items():
            with self.subTest(id=ident):
                if ident in SIN_DETALLE:
                    self.assertNotIn("que_incluye", e)
                else:
                    self.assertTrue(e["que_incluye"])

    def test_sin_precios(self):
        for ident, e in _srv().items():
            for campo in ("respuesta_aprobada", "respuesta_corta", "que_incluye"):
                with self.subTest(id=ident, campo=campo):
                    self.assertNotRegex(e.get(campo) or "", PRECIO)

    def test_srv_mesones_sin_precio_con_estimado_activo(self):
        # N26: el precio de los mesones vive solo en el estimado, nunca en la base de conocimiento.
        from apps.chatbot.engine import estimado_referencial as er
        self.assertFalse(er.precio_oculto("bano_cocina_integral:24a"))
        mesones = _srv()["srv_mesones"]
        self.assertNotRegex(mesones["respuesta_corta"] + mesones["que_incluye"], PRECIO)
        bloque = " ".join(conocimiento.bloque_datos_empresa("¿qué incluye instalar un mesón de granito?"))
        self.assertNotIn("$", bloque)

    def test_las_demas_entradas_siguen(self):
        otras = [e for e in conocimiento.entradas() if not e["id"].startswith("srv_")]
        self.assertEqual(len(otras), 37)
        self.assertFalse(any("que_incluye" in e or "sin_detalle" in e for e in otras))


class DetalleTests(SimpleTestCase):
    def test_sin_pedirlo_solo_la_respuesta_corta(self):
        for texto in ("hacen enchape de piso", "hacen muros de contencion", "remodelan cocinas completas"):
            with self.subTest(texto=texto):
                self.assertFalse(any(conocimiento.PREFIJO_DETALLE in t for t in conocimiento.bloque_datos_empresa(texto)))

    def test_pide_detalle(self):
        for texto in ("¿qué incluye el enchape de pisos?", "en qué consiste el repello", "cual es el alcance",
                      "que trae la remodelacion de cocina"):
            with self.subTest(texto=texto):
                self.assertTrue(conocimiento.pide_detalle(texto))
        for texto in ("hacen enchape de piso", "cuanto vale pintar", "quiero cotizar un baño"):
            with self.subTest(texto=texto):
                self.assertFalse(conocimiento.pide_detalle(texto))

    def test_solo_del_primer_resultado(self):
        bloque = conocimiento.bloque_datos_empresa("que incluye remodelar la cocina completa")
        self.assertTrue(bloque[0].startswith(_srv()["srv_cocina"]["respuesta_corta"]))
        self.assertIn(conocimiento.PREFIJO_DETALLE, bloque[0])
        self.assertTrue(all(conocimiento.PREFIJO_DETALLE not in t for t in bloque[1:]))

    def test_tope_de_tokens(self):
        textos = [f"que incluye {e['palabras_clave'][0]}" for e in _srv().values()]
        textos += ["que incluye el cambio de piso de ceramica y la demolicion", "el escombro quien lo saca",
                   "en que consiste la remodelacion integral del baño y la cocina"]
        for texto in textos:
            with self.subTest(texto=texto):
                bloque = conocimiento.bloque_datos_empresa(texto)
                self.assertLessEqual(_tokens(bloque), conocimiento.MAX_TOKENS_DATOS)

    def test_sin_detalle_remite_a_la_visita(self):
        for texto, ident in (("que incluye hacer el garaje", "srv_garajes"), ("que incluye el pañete", "srv_panete_yeso")):
            with self.subTest(texto=texto):
                self.assertIn(ident, _ids(texto, 3))
                entrada = _srv()[ident]
                respuesta = conocimiento.texto_respuesta(entrada, texto)
                self.assertIn("visita técnica", respuesta)
                self.assertIn("alcance", respuesta)
                self.assertNotIn(conocimiento.PREFIJO_DETALLE, respuesta)

    def test_sin_detalle_y_sin_alcance_agrega_el_texto(self):
        entrada = {"estado": conocimiento.APROBADO, "respuesta_corta": "Sí lo hacemos.", "sin_detalle": True}
        self.assertEqual(conocimiento.detalle_para(entrada, "¿qué incluye?"), conocimiento.SIN_DETALLE)
        self.assertEqual(conocimiento.detalle_para(entrada, "¿lo hacen?"), "")

    def test_respuesta_fija_con_detalle(self):
        texto = "quien hace el estudio de suelos para el muro de contencion"
        fuerte = conocimiento.aprobada_fuerte(texto)
        self.assertEqual(fuerte["id"], "srv_muros_contencion")
        self.assertIn("preferiblemente el estudio de suelos lo aporta el cliente",
                      conocimiento.texto_respuesta(fuerte, texto))
        self.assertEqual(conocimiento.texto_respuesta(fuerte, "hacen muros de contencion"),
                         fuerte["respuesta_aprobada"])


class RespuestasDelDuenoTests(SimpleTestCase):
    def test_escombros(self):
        srv = _srv()
        for ident in ("srv_pisos_ceramica", "srv_demolicion", "srv_terreno"):
            with self.subTest(id=ident):
                self.assertIn("retiro de escombros", srv[ident]["que_incluye"])
                self.assertIn("escombros", srv[ident]["palabras_clave"])
                self.assertIn("retiro de escombros", srv[ident]["palabras_clave"])
        bloque = " ".join(conocimiento.bloque_datos_empresa("el escombro quien lo saca"))
        self.assertIn("escombros", bloque)

    def test_textos_ajustados(self):
        srv = _srv()
        aparatos = srv["srv_aparatos_sanitarios"]
        self.assertIn("calentador eléctrico", aparatos["que_incluye"])
        self.assertIn("calentadores eléctricos", aparatos["respuesta_corta"])
        self.assertNotIn("gas", aparatos["que_incluye"] + aparatos["respuesta_corta"])
        electricas = srv["srv_electricas_obra"]
        self.assertNotIn("red pública", electricas["que_incluye"])
        self.assertIn("La instalación no incluye certificación eléctrica", electricas["que_incluye"])
        self.assertIn("sin certificación eléctrica", electricas["respuesta_corta"])
        self.assertIn("Revisión en sitio del desnivel y la altura a contener; preferiblemente el estudio de suelos "
                      "lo aporta el cliente", srv["srv_muros_contencion"]["que_incluye"])
        # Rampas, redes hidrosanitarias y demolición: ver ValidacionArquitectoTests (N27).

    def test_certificacion(self):
        self.assertIn("srv_electricas_obra", _ids("la instalacion electrica de la casa nueva la certifican?"))


class ValidacionArquitectoTests(SimpleTestCase):
    """N27: textos validados por el arquitecto (6-dic-2026)."""
    INCLUYE = {
        "srv_rampas": "Construimos rampas de acceso en concreto con acabado antideslizante. Evaluamos previamente el "
                      "espacio, el desnivel y la pendiente para confirmar viabilidad técnica y normativa, e incluimos "
                      "pasamanos cuando el diseño o la norma lo requieren.",
        "srv_redes_hidrosanitarias_obra": "Ejecutamos redes hidrosanitarias internas para obra nueva (suministro, "
                      "desagües, ventilación y cajas de inspección) según los planos del proyecto. Realizamos pruebas "
                      "de presión y estanqueidad, dejando la red lista hasta el punto de entrega o conexión interna "
                      "definido en el diseño.",
        "srv_demolicion": "Realizamos demolición controlada de muros divisorios (no estructurales). Antes de intervenir, "
                      "verificamos que no sea un muro de carga; si tiene función estructural, requerirá validación de "
                      "un ingeniero calculista y permisos previos. El servicio incluye el acopio y retiro de escombros "
                      "hacia un punto autorizado.",
    }

    def test_fuente_corta_e_incluye(self):
        srv, borrador = _srv(), {e["id"]: e for e in json.loads(BORRADOR.read_text(encoding="utf-8"))["entradas"]}
        for ident, incluye in self.INCLUYE.items():
            with self.subTest(id=ident):
                e = srv[ident]
                self.assertEqual(e["fuente"], ARQUITECTO)
                self.assertEqual(borrador[ident]["fuente"], ARQUITECTO)
                self.assertEqual(e["que_incluye"], incluye)
                self.assertLessEqual(len(e["respuesta_corta"].split()), 35)
                self.assertEqual(e["respuesta_corta"], borrador[ident]["respuesta_corta"])

    def test_claves_conservadas_y_nuevas(self):
        demolicion = _srv()["srv_demolicion"]
        for clave in ("demoler", "tumbar una pared", "escombros", "muro de carga", "muro estructural"):
            self.assertIn(clave, demolicion["palabras_clave"])
        self.assertIn("permiso", demolicion["palabras_excluyentes"])
        self.assertIn("silla de ruedas", _srv()["srv_rampas"]["palabras_clave"])
        self.assertIn("pozo septico", _srv()["srv_redes_hidrosanitarias_obra"]["palabras_clave"])

    def test_muro_de_carga_llega_a_demolicion(self):
        for texto in ("pueden tumbar un muro de carga?", "tumban un muro estructural"):
            with self.subTest(texto=texto):
                self.assertEqual(_ids(texto, 1), ["srv_demolicion"])

    def test_sin_frases_repetidas(self):
        for texto in ("que incluye hacer una rampa", "que incluye la red hidrosanitaria de obra nueva",
                      "que incluye la demolicion de un muro"):
            with self.subTest(texto=texto):
                respuesta = " ".join(conocimiento.bloque_datos_empresa(texto))
                frases = [f.strip(" .;").lower() for f in re.split(r"[.;]\s+", respuesta) if len(f.split()) > 3]
                self.assertEqual(len(frases), len(set(frases)), respuesta)
        # La primera oración de rampas ya está en la corta: no se repite en «Qué incluye».
        rampa = " ".join(conocimiento.bloque_datos_empresa("que incluye hacer una rampa"))
        self.assertEqual(rampa.count("rampas de acceso en concreto"), 1, rampa)
        self.assertIn("Qué incluye: Evaluamos previamente el espacio", rampa)


class ExcluyentesTests(SimpleTestCase):
    CASOS = {
        "necesito permiso para remodelar el baño?": None,
        "en cuanto tiempo me pintan la casa": None,
        "me dejaron la pared mal pintada": None,
        "cambian el piso del balcon por madera plastica": None,
        "pintan canchas o pisos de parqueadero": None,
        "instalan cielo raso en icopor": None,
        "hacen piso en porcelanato": "srv_pisos_especiales",
        "cambian tomas y swiches viejos": "srv_electricas_remodelacion",
    }

    def test_casos_de_la_medicion(self):
        for texto, esperado in self.CASOS.items():
            with self.subTest(texto=texto):
                srv = [i for i in _ids(texto) if i.startswith("srv_")]
                if esperado is None:
                    self.assertEqual(srv, [])
                else:
                    self.assertIn(esperado, srv)


class RespuestaFijaTests(SimpleTestCase):
    def test_explicaciones_sin_respuesta_fija(self):
        for texto in ("¿Qué es la cimentación?", "¿Porcelanato o cerámica?", "¿Hay que estucar antes de pintar?",
                      "¿Por qué me sale humedad en la pared?", "¿Cómo impermeabilizo la terraza?"):
            with self.subTest(texto=texto):
                self.assertIsNone(conocimiento.aprobada_fuerte(texto))
                self.assertTrue(any(i.startswith("srv_") for i in _ids(texto)))  # sigue para el modelo

    def test_empate_entre_servicios_sin_respuesta_fija(self):
        self.assertIsNone(conocimiento.aprobada_fuerte("¿Ustedes sacan los escombros?"))
        self.assertIn("escombros", " ".join(conocimiento.bloque_datos_empresa("¿Ustedes sacan los escombros?")))

    def test_hacen_y_que_incluye_con_respuesta_fija(self):
        for texto, ident in (("hacen piso en porcelanato", "srv_pisos_especiales"),
                             ("arreglan goteras", "srv_goteras_impermeabilizacion"),
                             ("que incluye remodelar la cocina completa", "srv_cocina"),
                             ("como lo hacen el enchape de piso", "srv_pisos_ceramica")):
            with self.subTest(texto=texto):
                self.assertEqual(conocimiento.aprobada_fuerte(texto)["id"], ident)


class LinealesTests(SimpleTestCase):
    def test_lineales_por_m2(self):
        for sid in ("32", "34", "35", "36"):
            with self.subTest(sid=sid):
                self.assertEqual(sc.obtener_servicio("pisos_paredes_pintura", sid)["unidad_cobro"], "m²")
