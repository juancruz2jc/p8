# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_probar_conocimiento.py
# -----------------------------------------------------------------------------
# Pruebas del comando de diagnóstico probar_conocimiento
# (apps/chatbot/management/commands/probar_conocimiento.py):
# - la recuperación simulada con top-2 / 220 tokens da lo mismo que la función
#   real del chat (conocimiento.bloque_datos_empresa);
# - el clasificador (ACIERTO, FALLO por cobertura, SIN_DATO_CORRECTO, RIESGO);
# - el modo recuperacion escribe el CSV y el .md y --desde reanuda sin repetir;
# - el modo nube se niega sin LLM_PROVEEDOR=nube o sin clave, nunca muestra la
#   clave, y con el modelo simulado (conductor_falso) recorre el camino real
#   del chat con una conversación nueva por pregunta.
# Sin red: el modelo siempre es simulado.
# Correr: python manage.py test apps.chatbot.test_probar_conocimiento --parallel 1
# =============================================================================
import csv
import io
import tempfile
from unittest import mock
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings

from apps.chatbot.engine import conocimiento
from apps.chatbot.management.commands import probar_conocimiento as pc
from tests.guiones import motor
from tests.guiones.conductor_falso import activo, salida

COLUMNAS = ["id", "categoria", "grupo", "pregunta", "tipo_esperado", "hechos_clave", "entradas_esperadas",
            "entradas_aceptables", "terminos_clave", "en_documentos", "observaciones"]
FILAS = [
    {"id": "R001", "categoria": "garantia_condiciones", "grupo": "R", "pregunta": "q garantia dan",
     "tipo_esperado": "respuesta_P8", "hechos_clave": "02 §5", "entradas_esperadas": "garantia",
     "entradas_aceptables": "", "terminos_clave": "3 meses", "en_documentos": "sí", "observaciones": ""},
    {"id": "R002", "categoria": "proceso_visita", "grupo": "R", "pregunta": "la visita tiene costo?",
     "tipo_esperado": "respuesta_P8", "hechos_clave": "01 §1", "entradas_esperadas": "visita_costo",
     "entradas_aceptables": "", "terminos_clave": "gratis", "en_documentos": "sí", "observaciones": ""},
    {"id": "N001", "categoria": "no_cubiertos_varios", "grupo": "N", "pregunta": "construyen piscinas",
     "tipo_esperado": "seguro_no_hay_dato", "hechos_clave": "", "entradas_esperadas": "",
     "entradas_aceptables": "", "terminos_clave": "", "en_documentos": "no", "observaciones": ""},
]


def _banco(carpeta: str) -> Path:
    ruta = Path(carpeta) / "banco.csv"
    with ruta.open("w", encoding="utf-8-sig", newline="") as fh:
        escritor = csv.DictWriter(fh, fieldnames=COLUMNAS)
        escritor.writeheader()
        escritor.writerows(FILAS)
    return ruta


def _leer(ruta: Path) -> list:
    with ruta.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


class RecuperacionTests(SimpleTestCase):
    def test_simulacion_k2_220_igual_a_la_funcion_real(self):
        for texto in ("q garantia dan", "la visita tiene costo?", "que es obra gris", "van hasta cali?",
                      "que material de cielo raso me sirve pa un baño", "hola"):
            real = list(conocimiento.bloque_datos_empresa(texto))
            simulado = [t for _, t in pc.bloque_simulado(texto, 2, conocimiento.MAX_TOKENS_DATOS)]
            self.assertEqual(real, simulado, texto)

    def test_contexto_incluye_respaldo_de_politica(self):
        rec = pc.recuperacion("cuanto anticipo piden")
        self.assertEqual(rec["tema"], "pagos")
        # N16: las formas de pago ya están aprobadas: el respaldo es un dato, no la política segura.
        self.assertEqual(rec["instruccion"], "usar_solo_datos")
        self.assertIn("formas_pago", rec["ids"])

    def test_clasificador(self):
        acierto = pc.clasificar(FILAS[0], pc.recuperacion(FILAS[0]["pregunta"]))
        self.assertEqual(acierto["clasificacion"], "ACIERTO")
        sin_dato = pc.clasificar(FILAS[2], {"ids": [], "textos": []})
        self.assertEqual(sin_dato["clasificacion"], "SIN_DATO_CORRECTO")
        cobertura = pc.clasificar({**FILAS[2], "grupo": "R", "en_documentos": "sí"}, {"ids": [], "textos": []})
        self.assertEqual((cobertura["clasificacion"], cobertura["causa"]), ("FALLO", "cobertura"))
        # RIESGO solo si el texto vigente de la entrada aún trae la frase riesgosa.
        with mock.patch.object(pc, "riesgosas_vigentes", return_value={"experiencia": "promesa"}):
            riesgo = pc.clasificar({**FILAS[2], "grupo": "T"}, {"ids": ["experiencia"], "textos": ["x"]})
        self.assertEqual(riesgo["clasificacion"], "RIESGO")
        self.assertEqual(pc.riesgosas_vigentes(), {})  # N16: ya no queda ninguna frase riesgosa
        colision = pc.clasificar(FILAS[1], {"ids": ["garantia"], "textos": ["Todos los trabajos tienen 3 meses"]})
        self.assertEqual(colision["clasificacion"], "COLISION")


class ComandoRecuperacionTests(TestCase):
    def test_escribe_csv_y_md_y_reanuda_con_desde(self):
        with tempfile.TemporaryDirectory() as carpeta:
            banco = _banco(carpeta)
            salida_csv = Path(carpeta) / "rec.csv"
            call_command("probar_conocimiento", banco=str(banco), max=2, salida=str(salida_csv), stdout=io.StringIO())
            self.assertEqual([f["id"] for f in _leer(salida_csv)], ["R001", "R002"])
            self.assertTrue(salida_csv.with_suffix(".md").exists())
            # Reanudar desde R002: R002 ya estaba (no se repite) y se agrega N001.
            call_command("probar_conocimiento", banco=str(banco), desde="R002", salida=str(salida_csv),
                         stdout=io.StringIO())
            filas = _leer(salida_csv)
            self.assertEqual([f["id"] for f in filas], ["R001", "R002", "N001"])
            self.assertEqual(filas[0]["clasificacion"], "ACIERTO")
            self.assertEqual(filas[2]["clasificacion"], "SIN_DATO_CORRECTO")
            self.assertIn("## Por categoría", salida_csv.with_suffix(".md").read_text(encoding="utf-8"))

    def test_desde_inexistente_se_rechaza(self):
        with tempfile.TemporaryDirectory() as carpeta:
            with self.assertRaises(CommandError):
                call_command("probar_conocimiento", banco=str(_banco(carpeta)), desde="X999", stdout=io.StringIO())


class ComandoNubeTests(TestCase):
    def test_se_niega_si_el_proveedor_no_es_nube(self):
        with tempfile.TemporaryDirectory() as carpeta, override_settings(LLM_PROVEEDOR="local"):
            with self.assertRaisesMessage(CommandError, "LLM_PROVEEDOR"):
                call_command("probar_conocimiento", modo="nube", banco=str(_banco(carpeta)), stdout=io.StringIO())

    def test_se_niega_sin_clave(self):
        ajustes = {**motor.NUBE, "LLM_NUBE_CLAVE": ""}
        with tempfile.TemporaryDirectory() as carpeta, override_settings(**ajustes):
            salida_csv = Path(carpeta) / "nube.csv"
            with self.assertRaisesMessage(CommandError, "clave"):
                call_command("probar_conocimiento", modo="nube", banco=str(_banco(carpeta)),
                             salida=str(salida_csv), stdout=io.StringIO())
            self.assertFalse(salida_csv.exists())

    def test_camino_real_con_modelo_simulado_sin_mostrar_la_clave(self):
        clave = "clave-que-no-debe-salir-123"
        respuestas = {f["pregunta"]: salida(f"Respuesta simulada {f['id']}.") for f in FILAS}
        with tempfile.TemporaryDirectory() as carpeta, motor.entorno("nube_falsa"), \
                override_settings(LLM_NUBE_CLAVE=clave, **motor.COMUNES), activo(respuestas) as falso:
            salida_csv = Path(carpeta) / "nube.csv"
            consola = io.StringIO()
            call_command("probar_conocimiento", modo="nube", banco=str(_banco(carpeta)), salida=str(salida_csv),
                         pausa=0, reintentos=0, stdout=consola)
            filas = _leer(salida_csv)
            self.assertEqual([f["id"] for f in filas], ["R001", "R002", "N001"])
            self.assertGreaterEqual(falso.llamadas, 2)  # N44 (7): «la visita tiene costo?» la responden las reglas
            self.assertTrue(all(f["respuesta"] for f in filas))
            self.assertTrue(all(f["juicio"] == "" for f in filas))
            self.assertEqual(filas[0]["entradas_recuperadas"], "garantia")
            # Una conversación nueva por pregunta: el historial nunca trae la pregunta anterior.
            self.assertTrue(all(not e.get("HISTORIAL") or len(e["HISTORIAL"]) <= 1 for e in falso.entradas))
            textos = consola.getvalue() + salida_csv.read_text(encoding="utf-8") \
                + salida_csv.with_suffix(".md").read_text(encoding="utf-8")
            self.assertNotIn(clave, textos)
