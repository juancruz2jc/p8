# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_n23.py
# -----------------------------------------------------------------------------
# N23, pruebas unitarias (sin red):
# - 2.5 el validador rechaza las promesas de cambiar la cotización, la
#   solicitud o la cita, con su corrección explicada;
# - 2.7 quita el saludo del modelo después del primer turno;
# - 2.8 la respuesta cortada por longitud (finish_reason=length) en la ruta
#   genérica de la nube: solo frases completas; sin ninguna, falla (y los
#   ajustes por modelo viajan en la llamada);
# - 3 «también / además»: el trabajo agregado, con o sin catálogo;
# - 4 rango por variante (≤ 70 palabras), varios servicios con cobertura,
#   total con la medida y su resumen en una frase;
# - post-envío: lectura de la medida y textos fijos.
# Probar: python manage.py test apps.chatbot.test_n23 --parallel 1
# =============================================================================
import re
from unittest import mock

from django.test import SimpleTestCase, override_settings

from apps.chatbot.engine import conductor, conductor_estado as ce, conductor_validador as vd
from apps.chatbot.engine import estimado_referencial as er
from apps.chatbot.engine import llm_cliente, post_envio
from tests.guiones import motor
from tests.guiones import precios_04 as p04


def _ficha(tipo: str, m2=None, **extra) -> dict:
    servicio = {"tipo": ce.campo(tipo, ce.DICHO, tipo), **extra}
    if m2 is not None:
        servicio["medida"] = ce.campo({"valor": float(m2), "unidad": "m2"}, ce.DICHO, f"{m2} m2")
    return servicio


def _estado(turnos: int = 3) -> dict:
    estado = ce.nuevo()
    estado["turnos"] = turnos
    ce.agregar_servicio(estado, "pintura", ce.DICHO, "pintura")
    return estado


def _datos(respuesta: str) -> str:
    import json
    return json.dumps({"actualizaciones": [], "accion": "responder", "campo": "", "respuesta": respuesta},
                      ensure_ascii=False)


def _validar(respuesta: str, estado: dict, mensaje: str):
    contexto = {"datos_empresa": [], "ultima_pregunta": "", "es_queja": False, "nombres": [],
                "pregunta_para": lambda accion, campo: ""}
    return vd.validar(_datos(respuesta), estado, mensaje, contexto)


class PromesasYSaludosTests(SimpleTestCase):
    def test_promesas_detectadas(self):
        for texto in ("Con gusto actualizamos tu cotización", "Modifico tu solicitud ya mismo", "Cambio tu cita",
                      "Tu solicitud queda actualizada", "Reprogramamos la visita"):
            with self.subTest(texto=texto):
                self.assertTrue(vd._PROMESA.search(vd.norm(texto)))

    def test_no_son_promesas(self):
        for texto in ("Anoté que quieres cambiar la pintura", "El equipo revisa la medida", "Actualizo la medida",
                      "La visita técnica es gratuita"):
            with self.subTest(texto=texto):
                self.assertFalse(vd._PROMESA.search(vd.norm(texto)))

    def test_el_validador_rechaza_la_promesa_con_correccion(self):
        revision = _validar(("¡Claro! Dime la nueva medida y actualizamos tu cotización."), _estado(),
                              "puedo cambiar la medida?")
        self.assertFalse(revision.ok)
        self.assertIn(vd.PROMESA_DE_CAMBIO, revision.motivos)
        self.assertIn("No puedes", vd.EXPLICACIONES[vd.PROMESA_DE_CAMBIO])

    def test_saludo_tras_el_primer_turno_se_quita(self):
        revision = _validar(("¡Hola de nuevo! Claro, te cuento que la visita es gratuita."), _estado(3),
                              "una pregunta")
        self.assertTrue(revision.ok, revision.motivos)
        self.assertEqual(revision.plan["respuesta"], "Claro, te cuento que la visita es gratuita.")
        self.assertIn(vd.SALUDO_A_MITAD, revision.descartadas)

    def test_saludo_en_el_primer_turno_se_deja(self):
        revision = _validar(("¡Hola! Cuéntame qué te gustaría arreglar."), _estado(0), "hola")
        self.assertTrue(revision.plan["respuesta"].startswith("¡Hola!"))

    def test_quitar_saludo(self):
        casos = {"Anoto: casa, 2 pisos. ¡Hola! Entiendo que quieres pintar.": "Anoto: casa, 2 pisos. Entiendo que "
                 "quieres pintar.", "Hola, Daniela. Claro que sí.": "Claro que sí.", "Buenos días. Te cuento.":
                 "Te cuento.", "Te cuento: hola es una palabra.": "Te cuento: hola es una palabra."}
        for entrada, esperado in casos.items():
            with self.subTest(entrada=entrada):
                self.assertEqual(vd.quitar_saludo(entrada), esperado)
        texto = "Revisa tus datos:\n\n• Nombre: Ana"
        self.assertEqual(vd.quitar_saludo(texto), texto, "sin saludo, el texto queda intacto (saltos incluidos)")


class CortadaPorLongitudTests(SimpleTestCase):
    def test_solo_frases_completas(self):
        self.assertEqual(llm_cliente.sin_frase_cortada("Para un proyecto de 55"), "")
        self.assertEqual(llm_cliente.sin_frase_cortada("Claro, se define en la visita. Para un proyecto de 55"),
                         "Claro, se define en la visita.")
        self.assertEqual(llm_cliente.sin_frase_cortada('{"a": 1', json_salida=True), "")

    def _respuesta(self, contenido: str, final: str) -> dict:
        return {"choices": [{"finish_reason": final, "message": {"content": contenido}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5}}

    def _completar(self, datos: dict):
        enviados = []

        def falso(url, cuerpo, plazo, encabezados):
            enviados.append(cuerpo)
            return datos
        with override_settings(**{**motor.NUBE, "LLM_NUBE_MODELO": "openai/gpt-oss-20b"}, **motor.COMUNES), \
                mock.patch.object(llm_cliente, "_post_con_plazo", side_effect=falso):
            llm_cliente.cupo_nube.reiniciar()
            llm_cliente._nube_pausada_hasta[0] = 0
            r = llm_cliente.completar("s", "u", tarea="duda", sistema_nube="s", mensaje_nube="u", max_tokens=160,
                                      en_turno=False)
        return r, enviados

    def test_cortada_sin_frase_completa_no_se_usa(self):
        r, enviados = self._completar(self._respuesta("Para un proyecto de 55", "length"))
        self.assertIsNone(r)
        self.assertEqual(len(enviados), 1)
        # Los ajustes del modelo que razona viajan en la llamada (esfuerzo bajo).
        self.assertTrue(any(k.startswith("reasoning") for k in enviados[0]), enviados[0].keys())
        self.assertGreater(enviados[0]["max_tokens"], 160)

    def test_cortada_con_frase_completa_se_recorta(self):
        r, _ = self._completar(self._respuesta("En la visita se mide todo. Para un proyecto de 55", "length"))
        self.assertEqual(r.texto, "En la visita se mide todo.")

    def test_completa_queda_igual(self):
        r, _ = self._completar(self._respuesta("En la visita se mide todo y se define el precio.", "stop"))
        self.assertEqual(r.texto, "En la visita se mide todo y se define el precio.")


class ServicioAgregadoTests(SimpleTestCase):
    def test_trabajo_agregado(self):
        casos = {"Si, también enchaparla, se puede?": "enchapar", "y también cambiar el piso": "cambiar el piso",
                 "además quiero instalar una piscina": "instalar una piscina", "pintar las paredes": ""}
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(conductor._trabajo_agregado(texto), esperado)


class RangoN23Tests(SimpleTestCase):
    @override_settings(CONDUCTOR_ESTIMADO_ACTIVO=True)
    def test_por_variante_y_maximo_70_palabras(self):
        r = er.calcular(_ficha("pintar las paredes"))
        self.assertIn("a una mano: $6.000–$9.000; a dos manos: $15.000–$25.000; a tres manos o más: "
                      "$20.000–$30.000", r["texto"])
        mo = p04.mano_de_obra("pisos_paredes_pintura:8a", "pisos_paredes_pintura:8b", "pisos_paredes_pintura:8c")
        self.assertIn(f"solo mano de obra: {p04.valor(*mo)} por m²", r["texto"])  # N46: del 04
        self.assertLessEqual(len(r["texto"].split()), er.MAX_PALABRAS_VARIANTES)
        self.assertTrue(er.es_texto_estimado(r["texto"]))

    def test_varios_servicios_dice_que_cubre(self):
        r = er.para_ficha([_ficha("pintar las paredes"), _ficha("instalar una piscina", libre=True)])
        self.assertIn("Esta referencia es solo de la pintura de las paredes; instalar una piscina se cotiza aparte "
                      "en la visita.", r["texto"])
        self.assertEqual(r["sin_referencia"], ["instalar una piscina"])

    def test_dos_servicios_con_referencia(self):
        r = er.para_ficha([_ficha("pintar las paredes"), _ficha("enchapar")])
        self.assertIn("pintura de las paredes", r["texto"])
        self.assertIn("cerámica", r["texto"])
        self.assertTrue(r["resumen"].startswith("Como te conté, "))

    def test_total_con_la_medida(self):
        r = er.total_para_ficha([_ficha("pisos_paredes_pintura:8b", m2=30, flujo_id="8b",
                                        flujo_categoria="pisos_paredes_pintura")])
        self.assertTrue(r["texto"].startswith("Con 30 m², serían aproximadamente entre $450.000 y $750.000 con "
                                              "materiales (solo mano de obra:"), r["texto"])
        self.assertIn("El valor final se confirma en la visita técnica, que es gratuita.", r["texto"])
        self.assertTrue(er.es_texto_estimado(r["texto"]))
        self.assertEqual(len(re.findall(r"\.(?:\s|$)", r["resumen"])), 1, "el resumen es una sola frase")

    def test_total_solo_mano_de_obra(self):
        r = er.total_para_ficha([_ficha("empaste", m2=30, flujo_id="37", flujo_categoria="pisos_paredes_pintura")])
        self.assertIn("$420.000 solo en mano de obra", r["texto"])

    def test_total_sin_medida_no_aplica(self):
        self.assertIsNone(er.total_para_ficha([_ficha("pintar las paredes")]))

    def test_interruptor_del_total(self):
        with override_settings(CONDUCTOR_ESTIMADO_TOTAL_ACTIVO=False):
            self.assertFalse(er.total_activo())
        with override_settings(CONDUCTOR_ESTIMADO_TOTAL_ACTIVO=True):
            self.assertTrue(er.total_activo())

    def test_valores_por_defecto(self):
        """False en base y True en development (sin la variable en el entorno)."""
        from pathlib import Path
        from django.conf import settings
        carpeta = Path(settings.BASE_DIR) / "config" / "settings"
        self.assertIn("os.getenv('CONDUCTOR_ESTIMADO_TOTAL_ACTIVO', 'False')",
                      (carpeta / "base.py").read_text(encoding="utf-8"))
        self.assertIn("os.getenv('CONDUCTOR_ESTIMADO_TOTAL_ACTIVO', 'True')",
                      (carpeta / "development.py").read_text(encoding="utf-8"))


class PostEnvioTextosTests(SimpleTestCase):
    def test_leer_m2(self):
        self.assertEqual(post_envio.leer_m2("55", suelto=False), 55.0)
        self.assertEqual(post_envio.leer_m2("120m2", suelto=False), 120.0)
        self.assertEqual(post_envio.leer_m2("quiero cambiar el area a 55 m2", suelto=True), 55.0)
        self.assertIsNone(post_envio.leer_m2("como la mitad", suelto=True))

    def test_texto_cerrada_exacto(self):
        self.assertEqual(post_envio.TEXTO_CERRADA, "Tu solicitud ya quedó registrada y no puedo modificarla desde "
                         "aquí. Si quieres cambiar algo, el equipo lo ajusta cuando te contacte, o escribe «nueva» "
                         "para crear otra solicitud.")
        self.assertEqual(post_envio.MEDIDA_APLICADA.format(m2="55"), "Listo, actualicé el área a 55 m².")
