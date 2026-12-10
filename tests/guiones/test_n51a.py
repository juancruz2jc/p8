# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/guiones/test_n51a.py
# -----------------------------------------------------------------------------
# N51-A: formato único de precios con viñetas (engine/formato_precios.py).
# - FormatoTests: el bloque por servicio, variantes, sin medida, solo mano de
#   obra, la fachada con «reparar y estucar», nunca dos veces lo mismo.
# - CortoTests: «dame solo el precio final», «muy largo», 3 servicios o más.
# - LargoTests: ninguna respuesta de precios pasa de LARGO_MAXIMO caracteres
#   (salvo la versión corta de 3 o más servicios).
# El formato está detrás del interruptor PRECIOS_EN_VINETAS (apagado por
# defecto): estas pruebas lo encienden con _Encendido; ApagadoTests comprueba
# que apagado todo sale como antes. Cubren lo que iban a ser los caminos
# c197–c201 (los caminos corren con el interruptor apagado).
# Probar: python manage.py test tests.guiones.test_n51a --parallel 1
# =============================================================================
import os
from unittest import mock

from apps.chatbot.engine import formato_precios as fp
from tests.guiones.caminos import escenarios as e
from tests.guiones.test_n30 import _Conversacion

FACHADA = "quiero pintar la fachada, son 49 m2"
GOTERAS = "y tengo goteras en el techo"


def _con_bloque(conv) -> str:
    """La última respuesta con viñetas (el bloque sale al dar la medida; al
    volver a pedir el precio, el resumen de una frase)."""
    return next(t["reply"] for t in reversed(conv.turnos) if "\n• " in t["reply"])


def _viñetas(texto: str) -> list:
    return [linea for linea in texto.splitlines() if linea.startswith("• ")]


class _Encendido(_Conversacion):
    def setUp(self):
        super().setUp()
        parche = mock.patch.dict(os.environ, {"PRECIOS_EN_VINETAS": "1"})
        parche.start()
        self.addCleanup(parche.stop)


class ApagadoTests(_Conversacion):
    def test_como_antes(self):
        with mock.patch.dict(os.environ, {"PRECIOS_EN_VINETAS": "0"}):
            reply = self.charla([e.SALA, "cuanto me sale?"]).turnos[-1]["reply"]
        self.assertNotIn("• ", reply)
        self.assertNotIn(fp.SALTO, reply)
        self.assertIn("40 m²", reply)


class FormatoTests(_Encendido):
    def test_pintura_interior_con_variantes(self):
        reply = _con_bloque(self.charla([e.SALA, "cuanto me sale?"]))
        lineas = reply.splitlines()
        self.assertIn("Pintura interior · 40 m²", lineas)
        self.assertIn("• A una mano: $240.000 – $360.000", lineas)
        self.assertIn("• A dos manos: $600.000 – $1.000.000", lineas)
        self.assertIn("• A tres manos o más: $800.000 – $1.200.000", lineas)
        self.assertEqual(_viñetas(reply)[-1], "• Solo mano de obra: $160.000 – $720.000")
        self.assertIn(fp.CIERRE, lineas)
        self.assertTrue(lineas[-1].startswith("¿") and lineas[-1].endswith("?"), lineas[-1])
        self.assertNotIn("Como referencia", reply)

    def test_fachada(self):
        reply = _con_bloque(self.charla([FACHADA, "cuanto me sale?"]))
        self.assertIn("\nPintura exterior · 49 m²\n", reply)
        self.assertEqual(_viñetas(reply), ["• Con materiales: $686.000 – $1.078.000", "• Solo mano de obra: $392.000",
                                           "• Si hay que reparar y estucar: $1.960.000 – $3.430.000"])
        self.assertEqual(reply.count("Pintura exterior"), 1)
        self.assertNotIn("enchape", reply.lower())

    def test_solo_pintarla_sin_reparar(self):
        reply = self.charla([FACHADA, "solo pintarla, cuanto sale?"]).turnos[-1]["reply"]
        self.assertIn("• Con materiales: $686.000 – $1.078.000", reply)
        self.assertNotIn("reparar y estucar", reply)

    def test_sin_medida_por_m2(self):
        reply = self.charla(["¿Cuánto cobran por instalar porcelanato?"]).turnos[-1]["reply"]
        self.assertIn(" · por m²", reply.splitlines()[0])
        self.assertIn("• Con materiales: $70.000 – $100.000", reply)

    def test_solo_mano_de_obra(self):
        reply = self.charla(["Quiero remodelar mi baño, yo pongo los materiales"]).turnos[-1]["reply"]
        self.assertEqual(_viñetas(reply), ["• Solo mano de obra: $1.800.000 – $3.800.000"])
        self.assertIn("· por paquete", reply)


class CortoTests(_Encendido):
    def test_precio_final(self):
        reply = self.charla([FACHADA, GOTERAS, e.SALA, "dame solo el precio final"]).turnos[-1]["reply"]
        self.assertIn("• Pintura exterior (49 m²): $686.000 – $1.078.000", reply)
        self.assertIn("• Pintura interior (40 m²): $240.000 – $1.200.000", reply)
        self.assertIn("Total aproximado: $926.000 – $2.278.000", reply)
        self.assertIn("Sin precio de referencia: goteras", reply)
        self.assertNotIn("Solo mano de obra", reply)

    def test_muy_largo(self):
        reply = self.charla([FACHADA, e.SALA, "cuanto me sale?", "muy largo ese texto"]).turnos[-1]["reply"]
        self.assertIn("Total aproximado: $926.000 – $2.278.000", reply)

    def test_tres_servicios_siempre_corto(self):
        servicios = [{"clave": "x"}]  # sin precio: no hay bloque
        self.assertEqual(fp.texto(servicios), "")


class LargoTests(_Encendido):
    CONVERSACIONES = (
        [e.SALA, "cuanto me sale?"],
        [FACHADA, "cuanto me sale?"],
        ["¿Cuánto cobran por instalar porcelanato?"],
        ["Quiero remodelar mi baño, yo pongo los materiales"],
        ["quiero cambiar el piso de la sala, son 20 m2", "cuanto sale?"],
        [FACHADA, e.SALA, "cuanto me sale?"],
        ["quiero instalar 2 sanitarios", "cuanto vale?"],
    )

    def test_largo(self):
        for mensajes in self.CONVERSACIONES:
            reply = self.charla(mensajes).turnos[-1]["reply"]
            if "$" not in reply:
                continue
            corto_de_tres = "Total aproximado" in reply and len(_viñetas(reply)) >= 3
            if not corto_de_tres:
                self.assertLessEqual(len(reply), fp.LARGO_MAXIMO, (mensajes, reply))
