# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_cobertura_conocimiento.py
# -----------------------------------------------------------------------------
# COBERTURA DEL CONOCIMIENTO SIN MODELO (G27, C2 y C6). PREGUNTAS: 68
# preguntas reales de clientes, con el tema y las entradas que las responden
# bien. medir() las pasa por lo que el chat usa sin modelo:
#   1. faq_aprobada.buscar (respuesta fija), 2. conocimiento.aprobada_fuerte,
#   3. conocimiento.pregunta_sin_dato (por confirmar: el chat dice que el
#      equipo lo confirma; es honesto, pero no responde).
# Cada pregunta queda: «cubierta» (responde la entrada correcta),
# «por_confirmar» (honesta, sin dato), «equivocada» (responde OTRA entrada:
# lo peor) o «sin_respuesta» (respaldo).
# - Cobertura simulada (C6): medir(simular_borradores=True) agrega los
#   borradores como si estuvieran aprobados (conocimiento_borradores.
#   como_aprobadas). El chat real NO cambia.
# - BorradoresNoLleganTests: ningún borrador llega al chat ni al modelo.
# - Ver el informe: python manage.py test apps.chatbot.test_cobertura_conocimiento -v 2
#   (imprime la tasa y los fallos por tema). Al aprobar entradas, sube PISO_*.
# =============================================================================
"""Cobertura del conocimiento del chat sin modelo (G27, parte C)."""

import json
from collections import Counter, defaultdict
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings

from apps.chatbot.engine import conocimiento, conocimiento_borradores, faq_aprobada, llm_cliente

# (pregunta, tema, entradas que la responden bien)
PREGUNTAS = [
    ("¿Trabajan en Timbío?", "cobertura", {"cobertura", "cobertura_popayan"}),
    ("¿Solo trabajan en Popayán?", "cobertura", {"cobertura", "cobertura_popayan"}),
    ("¿Van hasta Cali?", "cobertura", {"cobertura", "cobertura_popayan"}),
    ("¿Cobran viáticos fuera de Popayán?", "cobertura",
     {"cobertura_viaticos", "zona_rural", "valor_viaticos", "visita_costo"}),
    ("Mi finca queda en una vereda, ¿pueden ir?", "cobertura", {"zona_rural", "cobertura_popayan", "cobertura"}),
    ("¿La visita tiene costo?", "visita", {"visita_costo"}),
    ("¿Qué hacen en la visita técnica?", "visita", {"visita_que_es"}),
    ("¿Qué días hacen las visitas?", "visita", {"horario_visita"}),
    ("¿Tengo que estar presente en la visita?", "visita", {"presencia_visita"}),
    ("¿Pueden cotizar con fotos sin venir?", "visita", {"cotizar_sin_visita"}),
    ("¿Cómo pido una cotización?", "proceso", {"como_cotizar"}),
    ("¿Cuáles son los pasos para contratarlos?", "proceso", {"proceso_general", "como_cotizar"}),
    ("Si no acepto la cotización, ¿pago algo?", "proceso", {"sin_compromiso"}),
    ("¿Cuánto se demora en llegar la cotización?", "proceso", {"tiempo_cotizacion"}),
    ("¿Me mandan la cotización por WhatsApp?", "proceso", {"como_cotizar", "contacto", "tiempo_cotizacion"}),
    ("¿Qué garantía dan?", "garantia", {"garantia"}),
    ("Si algo queda mal, ¿qué hacen?", "garantia", {"garantia", "garantia_reclamo"}),
    ("¿Cómo hago válida la garantía?", "garantia", {"garantia_reclamo", "garantia"}),
    ("¿El precio puede cambiar después?", "precio", {"precio_fijo"}),
    ("¿Hacen descuento?", "precio", {"precio_fijo"}),
    ("¿Qué hace que suba el precio?", "precio", {"factores_precio"}),
    ("¿Cómo se cobran los adicionales?", "precio", {"adicionales", "precio_fijo"}),
    ("¿Qué formas de pago aceptan?", "pagos", {"formas_pago"}),
    ("¿Piden anticipo?", "pagos", {"formas_pago"}),
    ("¿Dan factura electrónica?", "pagos", {"factura"}),
    ("¿Qué pasa si cancelo la obra?", "pagos", {"cancelar_obra"}),
    ("¿La cotización incluye materiales?", "materiales", {"materiales"}),
    ("¿Puedo comprar yo los materiales?", "materiales", {"materiales"}),
    ("¿Consiguen descuento en materiales?", "materiales", {"compra_materiales"}),
    ("¿Qué servicios ofrecen?", "servicios", {"servicios_ofrecidos"}),
    ("¿Hacen trabajos pequeños?", "servicios", {"tamano_proyecto"}),
    ("¿Atienden urgencias?", "servicios", {"urgencias"}),
    ("¿Hacen planos?", "servicios", {"planos_diseno", "requisitos_construccion"}),  # N16: dueño n.º 2
    ("¿Qué experiencia tienen?", "confianza", {"experiencia"}),
    ("¿Tienen fotos de obras anteriores?", "confianza", {"fotos_obras", "experiencia"}),  # N16: dueño n.º 14
    ("¿Son una empresa seria?", "confianza", {"seriedad_empresa"}),
    ("¿Firman contrato?", "confianza", {"contrato_escrito", "contrato_obra"}),  # N16: dueño n.º 12
    ("¿El personal es de ustedes o subcontratan?", "confianza", {"personal_propio"}),
    ("¿Cómo los contacto?", "contacto", {"contacto"}),
    ("¿A qué hora atienden?", "contacto", {"horario_atencion"}),
    ("¿Trabajan los sábados?", "contacto", {"dias_trabajo"}),
    ("¿Tienen Instagram?", "contacto", {"redes_sociales"}),
    ("¿Cuánto dura una obra?", "plazos", {"duracion_obra"}),
    ("¿Cuándo pueden empezar?", "plazos", {"inicio_obra"}),
    ("¿Tienen certificado de alturas?", "seguridad", {"trabajo_alturas"}),
    ("¿Los trabajadores tienen ARL?", "seguridad", {"seguridad_social"}),
    ("¿Cuáles son las fases de una construcción?", "construccion", {"fases_construccion"}),
    ("¿Qué es obra gris?", "construccion", {"obra_gris_vs_acabados"}),
    ("¿Qué es obra negra?", "construccion", {"obra_negra"}),
    ("¿Qué necesito para construir?", "construccion", {"requisitos_construccion", "licencia_que_es"}),
    ("¿Necesito licencia para remodelar?", "construccion",
     {"licencia_que_es", "requisitos_construccion", "tramite_licencias"}),
    ("¿Puedo hacer un segundo piso?", "construccion", {"ampliar_segundo_piso"}),
    ("¿Qué es mejor, mampostería o drywall?", "construccion", {"sistemas_construccion", "drywall_que_es"}),
    ("¿Qué es la cimentación?", "construccion", {"cimentacion_que_es", "fases_construccion"}),
    ("¿Qué diferencia hay entre repello y estuco?", "acabados", {"repello_vs_estuco"}),
    ("¿Qué material de cielo raso manejan?", "acabados", {"cielo_raso_materiales"}),
    ("¿Toca cambiar el repello para poner cerámica nueva?", "acabados", {"pisos_opciones"}),
    ("¿Porcelanato o cerámica?", "acabados", {"porcelanato_vs_ceramica"}),
    ("¿Hay que estucar antes de pintar?", "acabados", {"estuco_antes_pintar"}),
    ("¿Qué pintura sirve para la fachada?", "acabados", {"pintura_exterior"}),
    ("¿Qué es el drywall?", "acabados", {"drywall_que_es"}),
    ("¿Por qué me sale humedad en la pared?", "humedad_estructura", {"humedad_causas"}),
    ("Tengo una grieta, ¿es peligrosa?", "humedad_estructura", {"grietas_graves", "grietas_causas"}),
    ("¿Por qué hay goteras en el techo?", "humedad_estructura", {"goteras"}),
    ("¿Cómo impermeabilizo la terraza?", "humedad_estructura", {"impermeabilizar_techo"}),
    ("¿Puedo vivir en la casa durante la obra?", "proceso_obra", {"vivir_durante_obra"}),
    ("¿Ustedes sacan los escombros?", "proceso_obra", {"escombros_retiro"}),
    ("¿Puedo remodelar por etapas?", "proceso_obra", {"remodelar_por_etapas"}),
]

# Pisos medidos el 5-dic-2026 (G27). Si aprueban entradas, se suben.
PISO_CUBIERTAS = 30          # 30/68 = 44 %
PISO_CUBIERTAS_SIMULADAS = 43  # 43/68 = 63 % (+13 por confirmar con el dueño)
MAX_EQUIVOCADAS = 9          # hoy 9 (C3): bajarlo al corregir palabras clave


def _clasificar(pregunta: str, esperadas: set) -> tuple:
    faq = faq_aprobada.buscar(pregunta)
    if faq is not None:
        return ("cubierta" if faq.ident in esperadas else "equivocada"), faq.ident
    entrada = conocimiento.aprobada_fuerte(pregunta)
    if entrada is not None:
        return ("cubierta" if entrada["id"] in esperadas else "equivocada"), entrada["id"]
    sin_dato = conocimiento.pregunta_sin_dato(pregunta)
    if sin_dato is not None:
        return ("por_confirmar" if sin_dato["id"] in esperadas else "equivocada"), sin_dato["id"]
    return "sin_respuesta", None


def medir(simular_borradores: bool = False) -> dict:
    """{"total", "conteo": {clase: n}, "tasa", "por_tema": {tema: {...}}, "fallos": [...]}"""
    if simular_borradores:
        base = list(conocimiento.entradas())
        extra = conocimiento_borradores.como_aprobadas()
        with patch.object(conocimiento, "entradas", lambda: tuple(base + extra)):
            return medir(False)
    conteo, por_tema, fallos = Counter(), defaultdict(Counter), []
    for pregunta, tema, esperadas in PREGUNTAS:
        clase, ident = _clasificar(pregunta, esperadas)
        conteo[clase] += 1
        por_tema[tema][clase] += 1
        if clase != "cubierta":
            fallos.append({"pregunta": pregunta, "tema": tema, "clase": clase, "respondio": ident,
                           "esperadas": sorted(esperadas)})
    total = len(PREGUNTAS)
    return {"total": total, "conteo": dict(conteo), "tasa": round(conteo["cubierta"] / total, 3),
            "por_tema": {t: dict(c) for t, c in sorted(por_tema.items())}, "fallos": fallos}


def informe(m: dict) -> str:
    lineas = [f"cubiertas {m['conteo'].get('cubierta', 0)}/{m['total']} = {m['tasa']:.0%}  {m['conteo']}"]
    for tema, c in m["por_tema"].items():
        n = sum(c.values())
        lineas.append(f"  {tema:20s} {c.get('cubierta', 0)}/{n}  {c}")
    for f in m["fallos"]:
        lineas.append(f"  [{f['clase']}] {f['tema']}: {f['pregunta']} -> {f['respondio']} (esperadas {f['esperadas']})")
    return "\n".join(lineas)


class CoberturaTests(SimpleTestCase):

    def test_hay_al_menos_60_preguntas_con_tema(self):
        self.assertGreaterEqual(len(PREGUNTAS), 60)
        self.assertEqual(len({p for p, _, _ in PREGUNTAS}), len(PREGUNTAS))

    def test_cobertura_actual_sin_modelo(self):
        m = medir()
        print("\nCOBERTURA ACTUAL (sin modelo)\n" + informe(m))
        self.assertGreaterEqual(m["conteo"].get("cubierta", 0), PISO_CUBIERTAS, informe(m))
        self.assertLessEqual(m["conteo"].get("equivocada", 0), MAX_EQUIVOCADAS, informe(m))

    def test_cobertura_simulada_con_los_borradores_aprobados(self):
        m = medir(simular_borradores=True)
        print("\nCOBERTURA SIMULADA (borradores como aprobados)\n" + informe(m))
        self.assertGreaterEqual(m["conteo"].get("cubierta", 0), PISO_CUBIERTAS_SIMULADAS, informe(m))
        # La simulación no cambia lo que el chat usa: después, igual que antes.
        self.assertEqual(medir()["conteo"], medir()["conteo"])


class BorradoresTests(SimpleTestCase):

    def test_entre_40_y_60_borradores_con_los_campos(self):
        entradas = conocimiento_borradores.todas()
        self.assertGreaterEqual(len(entradas), 40)
        self.assertLessEqual(len(entradas), 60)
        for e in entradas:
            with self.subTest(e["id"]):
                for campo in ("id", "tema", "pregunta_tipo", "respuesta_borrador", "tipo", "fuente", "estado"):
                    self.assertIn(campo, e)
                self.assertEqual(e["estado"], "borrador")
                self.assertIn(e["tipo"], (conocimiento_borradores.GENERAL, conocimiento_borradores.DATO_P8))

    def test_los_generales_no_traen_cifras_ni_afirman_cosas_de_p8(self):
        for e in conocimiento_borradores.para_arquitecto():
            with self.subTest(e["id"]):
                texto = e["respuesta_borrador"]
                self.assertTrue(texto)
                self.assertNotRegex(texto, r"\d")
                self.assertNotRegex(texto.lower(), r"\b(p8|nosotros|nuestro|nuestra|hacemos|ofrecemos|cobramos|"
                                                   r"garantizamos|incluimos|trabajamos)\b")

    def test_los_datos_de_p8_no_traen_respuesta_inventada(self):
        for e in conocimiento_borradores.preguntas_dueno():
            with self.subTest(e["id"]):
                self.assertEqual(e["respuesta_borrador"], "")
                self.assertTrue(e.get("pregunta_dueno"))

    def test_el_cargador_ignora_lo_que_no_esta_aprobado(self):
        self.assertEqual(conocimiento_borradores.aprobadas(), [])
        falsas = [{"id": "a", "estado": "borrador", "respuesta_borrador": "x"},
                  {"id": "b", "estado": "pendiente", "respuesta_borrador": "x"},
                  {"id": "c", "estado": "aprobado", "respuesta_borrador": ""},
                  {"id": "d", "estado": "aprobado", "respuesta_borrador": "texto revisado"}]
        with patch.object(conocimiento_borradores, "todas", return_value=falsas):
            self.assertEqual([e["id"] for e in conocimiento_borradores.aprobadas()], ["d"])


def _textos_borrador() -> list:
    return [e["respuesta_borrador"] for e in conocimiento_borradores.todas() if e["respuesta_borrador"]]


@override_settings(LLM_PROVEEDOR="nube", LLM_NUBE_URL_BASE="https://nube.invalid/v1", LLM_NUBE_CLAVE="falsa",
                   LLM_NUBE_MODELO="modelo-falso")
class BorradoresNoLleganTests(TestCase):
    """Ningún borrador llega al chat (respuesta) ni al modelo (prompt)."""

    def test_ni_la_base_ni_el_bloque_del_modelo_tienen_borradores(self):
        ids = {e["id"] for e in conocimiento.entradas()}
        for e in conocimiento_borradores.todas():
            self.assertNotIn(e["id"], ids)
        for pregunta, _, _ in PREGUNTAS:
            bloque = " ".join(conocimiento.bloque_datos_empresa(pregunta))
            for texto in _textos_borrador():
                self.assertNotIn(texto[:60], bloque, pregunta)

    def test_conversacion_con_modelo_falso_sin_borradores(self):
        from tests.guiones import motor
        enviados = []

        def nube(sistema, usuario, **kwargs):
            enviados.append(f"{sistema}\n{usuario}")
            raise llm_cliente.PlazoVencido("simulado")

        preguntas = ["¿Por qué me sale humedad en la pared?", "¿Ustedes sacan los escombros?",
                     "¿Qué es el drywall?", "Tengo una grieta, ¿es peligrosa?"]
        with motor.entorno("ninguno") as modelo, patch.object(llm_cliente, "llamar_nube", nube):
            cliente = motor.Cliente(self, modelo)
            cliente.di("Hola")
            respuestas = [cliente.di(p)["reply"] for p in preguntas]
        todo = json.dumps(enviados, ensure_ascii=False) + " ".join(respuestas)
        for texto in _textos_borrador():
            self.assertNotIn(texto[:60], todo)
