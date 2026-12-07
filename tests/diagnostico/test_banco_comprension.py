# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/diagnostico/test_banco_comprension.py
# -----------------------------------------------------------------------------
# N35 (Parte 4): formato del banco tests/diagnostico/banco_comprension.json
# y comportamiento del script medir_comprension.py (comparación, resumen,
# proveedor de reglas sin red, proveedor externo y la bandera --permitir-red).
# No mide la calidad: la línea base se corre a mano con el script.
# Correr: python manage.py test tests.diagnostico --parallel 1
# =============================================================================
import copy
import socket
import tempfile
from pathlib import Path
from unittest import mock

from django.test import TestCase

from tests.diagnostico import medir_comprension as mc


class ProveedorFalso:
    """Proveedor externo de prueba: siempre «cotizar» con pintura."""
    nombre = "falso"
    usa_red = False

    def comprender(self, texto):
        return {"servicios": ["pintura"], "medidas": [], "intencion": "cotizar", "frustracion": False}


class ProveedorConRed(ProveedorFalso):
    nombre = "con_red"
    usa_red = True


def _sin_red():
    def _no(*_a, **_k):
        raise AssertionError("la medición intentó abrir una conexión")
    return mock.patch.multiple(socket.socket, connect=_no, connect_ex=_no)


class FormatoDelBancoTests(TestCase):
    def setUp(self):
        self.banco = mc.cargar_banco()

    def test_sin_errores(self):
        self.assertEqual(mc.validar_banco(self.banco), [])

    def test_tamano_y_mitades(self):
        dev, res = self.banco["desarrollo"], self.banco["reservada"]
        self.assertGreaterEqual(len(dev) + len(res), 150)
        self.assertLessEqual(abs(len(dev) - len(res)), 10)
        self.assertTrue(all(f["id"].startswith("D") for f in dev))
        self.assertTrue(all(f["id"].startswith("R") for f in res))
        textos_dev = {f["texto"].lower() for f in dev}
        self.assertFalse(textos_dev & {f["texto"].lower() for f in res})

    def test_cada_categoria_en_las_dos_mitades(self):
        cats = lambda m: {f["categoria"] for f in self.banco[m]}  # noqa: E731
        self.assertEqual(cats("desarrollo"), cats("reservada"))
        for cat in ("tipeo", "regional", "enclitico", "multiple", "negacion", "correccion", "quitar",
                    "frustracion", "vaguedad", "medida", "precio", "persona", "fuera_de_tema", "ruido"):
            self.assertIn(cat, cats("desarrollo"))

    def test_cubre_lo_pedido(self):
        todas = self.banco["desarrollo"] + self.banco["reservada"]
        esperado = [f["esperado"] for f in todas]
        self.assertTrue(any(len(e["servicios"]) >= 3 for e in esperado))
        self.assertTrue(any(m["servicio"] is None for e in esperado for m in e["medidas"]))
        self.assertTrue(any(m["servicio"] for e in esperado for m in e["medidas"]))
        self.assertGreaterEqual(sum(f["ambigua"] for f in todas), 20)
        self.assertEqual({e["intencion"] for e in esperado}, set(self.banco["_meta"]["intenciones"]))
        self.assertIn("Tengo una casa y quiero pintar y enchaparla", {f["texto"] for f in todas})

    def test_detecta_errores_de_formato(self):
        casos = {
            "servicio desconocido": lambda b: b["desarrollo"][0]["esperado"].update(servicios=["jacuzzi"]),
            "intención fuera de la lista": lambda b: b["desarrollo"][0]["esperado"].update(intencion="comprar"),
            "frase en las dos mitades": lambda b: b["reservada"].append(copy.deepcopy(b["desarrollo"][0])),
            "ambigua sin alternativas": lambda b: b["desarrollo"][0].update(ambigua=True),
            "falta un campo": lambda b: b["desarrollo"][0]["esperado"].pop("frustracion"),
            "medida sin valor": lambda b: b["desarrollo"][0]["esperado"].update(medidas=[{"valor": 0, "servicio": None}]),
            "alternativa con campo raro": lambda b: b["desarrollo"][1].update(
                ambigua=True, alternativas=[{"servicioz": []}]),
        }
        for nombre, mutar in casos.items():
            with self.subTest(nombre):
                banco = copy.deepcopy(self.banco)
                mutar(banco)
                self.assertTrue(mc.validar_banco(banco), nombre)


class ComparacionTests(TestCase):
    FRASE = {"id": "D999", "categoria": "x", "texto": "t", "ambigua": True,
             "esperado": {"servicios": ["pintura", "ceramica"], "medidas": [{"valor": 30, "servicio": None}],
                          "intencion": "cotizar", "frustracion": False},
             "alternativas": [{"medidas": [{"valor": 30, "servicio": "pintura"}]}]}

    def test_acierto_con_candidatos(self):
        ev = mc.evaluar_frase(self.FRASE, {"servicios": [["pintura", "fachada"], "ceramica"],
                                           "medidas": [{"valor": 30.0, "servicio": None}],
                                           "intencion": "cotizar", "frustracion": False})
        self.assertTrue(ev["ok"])
        self.assertEqual(ev["lectura"], 0)

    def test_acepta_la_alternativa(self):
        ev = mc.evaluar_frase(self.FRASE, {"servicios": ["pintura", "ceramica"],
                                           "medidas": [{"valor": 30, "servicio": ["pintura"]}],
                                           "intencion": "cotizar"})
        self.assertTrue(ev["ok"])
        self.assertEqual(ev["lectura"], 1)

    def test_falsos_positivos_y_omisiones(self):
        ev = mc.evaluar_frase(self.FRASE, {"servicios": ["pintura", "pisos"], "medidas": [],
                                           "intencion": "precio", "frustracion": True})
        c = ev["cuentas"]
        self.assertFalse(ev["ok"])
        self.assertEqual((c["servicios"]["tp"], c["servicios"]["fp"], c["servicios"]["fn"]), (1, 1, 1))
        self.assertEqual((c["medidas"]["fp"], c["medidas"]["fn"]), (0, 1))
        self.assertEqual((c["intencion"]["fp"], c["intencion"]["fn"]), (1, 1))
        self.assertEqual(c["frustracion"]["fp"], 1)

    def test_desconocido_es_omision_no_falso_positivo(self):
        c = mc.comparar(self.FRASE["esperado"], {"intencion": mc.DESCONOCIDO})["intencion"]
        self.assertEqual((c["fp"], c["fn"]), (0, 1))

    def test_resumen_por_mitad_y_categoria(self):
        banco = {"desarrollo": [dict(self.FRASE)], "reservada": [dict(self.FRASE, id="R999", categoria="y")]}
        filas = mc.medir(banco, ProveedorFalso())
        tabla = mc.resumen(filas)
        self.assertEqual(tabla[("desarrollo", "x")]["frases"], 1)
        self.assertEqual(tabla[("reservada", "y")]["frases"], 1)
        self.assertEqual(tabla[("TODAS", "TOTAL")]["frases"], 2)
        self.assertEqual(tabla[("TODAS", "TOTAL")]["servicios"]["fn"], 2)  # falta la cerámica en las dos
        self.assertIn("## Frases que fallan", mc.informe_md(filas, "falso"))


class ProveedorReglasTests(TestCase):
    def test_sin_red_y_sin_errores(self):
        banco = mc.cargar_banco()
        muestra = {m: banco[m][:12] for m in mc.MITADES}
        with _sin_red():
            filas = mc.medir(muestra, mc.ProveedorReglas())
        self.assertEqual(len(filas), 24)
        self.assertEqual([f["frase"]["id"] for f in filas if f["predicho"].get("errores")], [])

    def test_frase_del_recorrido_manual(self):
        with _sin_red():
            p = mc.ProveedorReglas().comprender("Tengo una casa y quiero pintar y enchaparla")
        self.assertEqual(p["servicios"], [["pintura"], ["ceramica"]])
        self.assertEqual(p["intencion"], "cotizar")

    def test_medida_suelta_sin_asignar(self):
        with _sin_red():
            p = mc.ProveedorReglas().comprender("30m2")
        self.assertEqual(p["medidas"], [{"valor": 30.0, "servicio": None}])
        self.assertEqual(p["intencion"], "dar_medida")

    def test_familias_de_los_ids_del_detector(self):
        r = mc.ProveedorReglas()
        self.assertEqual(r.familias("familia:ceramica"), ["ceramica"])
        self.assertEqual(r.familias("pintura_exterior"), ["pintura", "fachada"])
        self.assertEqual(r.familias("carpinteria:26a"), ["ventanas"])
        self.assertIn("aparatos_bano", r.familias("plomeria_electricidad:13a"))


class ScriptTests(TestCase):
    def test_proveedor_externo(self):
        self.assertIsInstance(mc.cargar_proveedor("tests.diagnostico.test_banco_comprension:ProveedorFalso"),
                              ProveedorFalso)
        self.assertIsInstance(mc.cargar_proveedor("reglas"), mc.ProveedorReglas)

    def test_con_red_exige_la_bandera(self):
        with mock.patch.object(mc, "bloquear_red") as bloquear, tempfile.TemporaryDirectory() as tmp:
            codigo = mc.main(["--proveedor", "tests.diagnostico.test_banco_comprension:ProveedorConRed",
                              "--salida", tmp])
            self.assertEqual(codigo, 2)
            self.assertEqual(list(Path(tmp).iterdir()), [])
        bloquear.assert_called()

    def test_corre_y_escribe_el_informe(self):
        with mock.patch.object(mc, "bloquear_red"), tempfile.TemporaryDirectory() as tmp:
            codigo = mc.main(["--proveedor", "tests.diagnostico.test_banco_comprension:ProveedorFalso",
                              "--mitad", "desarrollo", "--salida", tmp])
            self.assertEqual(codigo, 0)
            nombres = sorted(p.suffix for p in Path(tmp).iterdir())
            self.assertEqual(nombres, [".csv", ".md"])
            md = next(Path(tmp).glob("*.md")).read_text(encoding="utf-8")
            self.assertIn("## desarrollo", md)
            self.assertNotIn("## reservada", md)

    def test_bloquear_red(self):
        with mock.patch.multiple(socket.socket, connect=socket.socket.connect, connect_ex=socket.socket.connect_ex), \
                mock.patch.object(socket, "create_connection", socket.create_connection):
            mc.bloquear_red()
            with self.assertRaises(mc.RedBloqueada):
                socket.create_connection(("127.0.0.1", 11434))
