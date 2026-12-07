# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_timeouts_n18.py
# -----------------------------------------------------------------------------
# Pruebas N18 (Partes 3, 4 y 5), sin red ni modelo real (cliente simulado):
# - plazos con techo de 85 s, frío/tibio y un solo intento con el local;
# - interruptor por proveedor: cerrado, abierto tras 2 fallos, prueba única;
# - timeouts en los turnos 2 y 3: el turno sigue por las reglas
#   (respaldo_por_timeout), nunca «escríbelo de nuevo»;
# - mensaje repetido sin «Te lo repito en corto:»;
# - latencia de cada llamada en ChatMessage.llamadas_modelo;
# - manage.py medir_modelo_local (se niega sin LLM_PROVEEDOR=local; p50/p95).
# Correr: python manage.py test apps.chatbot.test_timeouts_n18 --parallel 1
# =============================================================================
import io
import json
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings

from apps.chatbot.engine import conductor_config as cfg
from apps.chatbot.engine import conductor_modelo as cmod
from apps.chatbot.engine import entendimiento_modelo as em
from apps.chatbot.engine import circuito_modelo, interruptor, llm_cliente, traza_turno
from apps.chatbot.management.commands import medir_modelo_local
from apps.chatbot.models import ChatMessage
from tests.guiones import motor
from tests.guiones.conductor_falso import activo, salida


class Reloj:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class InterruptorTests(SimpleTestCase):
    def setUp(self):
        self.reloj = Reloj()
        interruptor.fijar_reloj(self.reloj)
        self.addCleanup(interruptor.fijar_reloj, None)
        self.i = interruptor.Interruptor("prueba", fallos=2, pausa_s=180)

    def test_abre_tras_dos_fallos_seguidos(self):
        self.i.fallo()
        self.assertEqual(self.i.estado(), interruptor.CERRADO)
        self.assertTrue(self.i.permite())
        self.i.fallo()
        self.assertEqual(self.i.estado(), interruptor.ABIERTO)
        self.assertFalse(self.i.permite())

    def test_un_exito_reinicia_la_cuenta(self):
        self.i.fallo()
        self.i.exito()
        self.i.fallo()
        self.assertEqual(self.i.estado(), interruptor.CERRADO)

    def test_tras_la_pausa_una_sola_prueba(self):
        self.i.fallo()
        self.i.fallo()
        self.reloj.t += 179
        self.assertFalse(self.i.permite())
        self.reloj.t += 2
        self.assertTrue(self.i.permite())      # la prueba
        self.assertEqual(self.i.estado(), interruptor.PRUEBA)
        self.assertFalse(self.i.permite())     # las demás esperan
        self.i.exito()
        self.assertEqual(self.i.estado(), interruptor.CERRADO)
        self.assertTrue(self.i.permite())

    def test_prueba_fallida_abre_otra_pausa(self):
        self.i.fallo()
        self.i.fallo()
        self.reloj.t += 181
        self.assertTrue(self.i.permite())
        self.i.fallo()
        self.assertEqual(self.i.estado(), interruptor.ABIERTO)
        self.reloj.t += 100
        self.assertFalse(self.i.permite())
        self.reloj.t += 81
        self.assertTrue(self.i.permite())

    @override_settings(LLM_INTERRUPTOR_FALLOS=3, LLM_INTERRUPTOR_PAUSA_S=60)
    def test_configurable(self):
        i = interruptor.Interruptor("otro")
        self.assertEqual((i.fallos_para_abrir, i.pausa_s), (3, 60))

    def test_uno_por_proveedor(self):
        self.assertIs(interruptor.de("local"), interruptor.de("local"))
        self.assertIsNot(interruptor.de("local"), interruptor.de("nube"))


class PlazosTests(SimpleTestCase):
    def setUp(self):
        self.frio = em._frio["contacto"]
        self.addCleanup(self._restaurar)

    def _restaurar(self):
        em._frio["contacto"] = self.frio

    def test_por_defecto(self):
        self.assertEqual(llm_cliente.plazo_local_tibio(), 45)
        self.assertEqual(llm_cliente.plazo_local_frio_conductor(), 80)

    @override_settings(LLM_LOCAL_TIMEOUT_S=120, LLM_LOCAL_TIMEOUT_FRIO_S=300)
    def test_techo_de_85(self):
        with self.assertLogs("apps.chatbot.engine.llm_cliente", "WARNING"):
            llm_cliente._avisos_techo.clear()
            self.assertEqual(llm_cliente.plazo_local_tibio(), 85)
        self.assertEqual(llm_cliente.plazo_local_frio_conductor(), 85)

    def test_frio_y_tibio(self):
        em._frio["contacto"] = None
        self.assertTrue(llm_cliente.local_en_frio())
        self.assertEqual(cmod.plazo_turno(True), (80, "frio"))
        em.marcar_contacto_local()
        self.assertFalse(llm_cliente.local_en_frio())
        self.assertEqual(cmod.plazo_turno(True), (45, "tibio"))
        em._frio["contacto"] -= llm_cliente.FRIO_TRAS_S + 1
        self.assertTrue(llm_cliente.local_en_frio())
        self.assertEqual(cmod.plazo_turno(False)[1], "nube")


@override_settings(LLM_PROVEEDOR="local")
class LlamadaLocalTests(SimpleTestCase):
    def setUp(self):
        circuito_modelo.reiniciar()
        circuito_modelo._n3_actual.set(None)  # sin la conversación de otra prueba
        self.addCleanup(circuito_modelo.reiniciar)
        self.frio = em._frio["contacto"]
        self.addCleanup(lambda: em._frio.__setitem__("contacto", self.frio))
        self.addCleanup(cmod.fijar_cliente, None)

    def test_un_solo_intento_con_el_plazo_tibio(self):
        plazos = []

        def falla(sistema, usuario, modelo, plazo):
            plazos.append(plazo)
            raise llm_cliente.PlazoVencido("simulado")
        cmod.fijar_cliente(falla)
        em.marcar_contacto_local()
        traza_turno.iniciar()
        self.assertEqual(cmod.llamar("{}"), (None, "timeout"))
        self.assertEqual(plazos, [45])
        llamadas = traza_turno.llamadas_del_turno()
        self.assertEqual([(x["proveedor"], x["marca"], x["resultado"]) for x in llamadas],
                         [("local", "tibio", "timeout")])

    def test_dos_fallos_abren_el_interruptor_local(self):
        n = []

        def falla(*a):
            n.append(1)
            raise llm_cliente.PlazoVencido("simulado")
        cmod.fijar_cliente(falla)
        cmod.llamar("{}")
        cmod.llamar("{}")
        self.assertEqual(interruptor.de("local").estado(), interruptor.ABIERTO)
        self.assertEqual(cmod.llamar("{}"), (None, "circuito_abierto"))
        self.assertEqual(len(n), 2)  # el tercero ni siquiera llama

    def test_presupuesto_corto_no_gasta_la_prueba(self):
        cmod.fijar_cliente(lambda *a: "{}")
        self.assertEqual(cmod.llamar("{}", presupuesto_s=1), (None, "timeout"))
        self.assertEqual(interruptor.de("local").estado(), interruptor.CERRADO)


PINTAR = "quiero pintar la fachada de mi casa"


class RespaldoPorReglasTests(TestCase):
    def test_timeout_en_los_turnos_2_y_3_sigue_por_las_reglas(self):
        caido = llm_cliente.PlazoVencido("simulado")
        guion = {"Hola": salida("¡Hola! Cuéntame qué te gustaría arreglar, remodelar o construir."),
                 PINTAR: caido, "es una casa de un piso": caido, "es de dos pisos": caido}
        with motor.entorno("ninguno") as modelo, activo(guion) as falso:
            c = motor.Cliente(self, modelo)
            c.di("Hola")
            for texto in (PINTAR, "es una casa de un piso"):
                t = c.di(texto)
                self.assertNotEqual(t["reply"], cfg.RED_MODELO_CAIDO)
                self.assertNotIn("de nuevo", t["reply"].lower())
                self.assertNotIn("disculpa, tuve un problema", t["reply"].lower())
                self.assertTrue(t["motivo_detallado"].startswith("respaldo_por_timeout"), t["motivo_detallado"])
            # Turnos 2 y 3: un fallo por llamada (intento + reintento de la
            # nube) -> dos fallos seguidos: el interruptor se abre.
            self.assertEqual(falso.llamadas, 5)
            self.assertEqual(interruptor.de("nube").estado(), interruptor.ABIERTO)
            t = c.di("es de dos pisos")
            self.assertEqual(falso.llamadas, 5, "abierto: ni se llama")
            self.assertTrue(t["motivo_detallado"].startswith("respaldo_por_timeout"), t["motivo_detallado"])

    def test_interruptor_se_cierra_tras_la_pausa(self):
        reloj = Reloj()
        interruptor.fijar_reloj(reloj)
        self.addCleanup(interruptor.fijar_reloj, None)
        guion = {PINTAR: llm_cliente.PlazoVencido("simulado"),
                 "Hola": salida("¡Hola! Cuéntame qué te gustaría arreglar, remodelar o construir.")}
        with motor.entorno("ninguno") as modelo, activo(guion) as falso:
            motor.Cliente(self, modelo).di(PINTAR)
            motor.Cliente(self, modelo).di(PINTAR)
            self.assertEqual(interruptor.de("nube").estado(), interruptor.ABIERTO)
            reloj.t += 181
            t = motor.Cliente(self, modelo).di("Hola")
            self.assertEqual(interruptor.de("nube").estado(), interruptor.CERRADO)
            self.assertEqual(falso.llamadas, 5)
            self.assertEqual(t["origen"], traza_turno.LLM_NUBE)

    def test_mensaje_repetido_sin_te_lo_repito(self):
        caido = llm_cliente.PlazoVencido("simulado")
        with motor.entorno("ninguno") as modelo, activo({"hola": caido, "asdf qwer": caido}):
            c = motor.Cliente(self, modelo)
            c.di("hola")
            for _ in range(3):
                t = c.di("asdf qwer")
                self.assertNotIn("te lo repito", t["reply"].lower())
                self.assertNotIn("de nuevo", t["reply"].lower())

    def test_latencia_en_llamadas_modelo(self):
        with motor.entorno("ninguno") as modelo, activo({"Hola": salida("¡Hola! ¿Qué quieres arreglar?")}):
            c = motor.Cliente(self, modelo)
            c.di("Hola")
        m = ChatMessage.objects.filter(session__session_id=c.session_id, role="assistant").last()
        self.assertEqual(len(m.llamadas_modelo), 1)
        llamada = m.llamadas_modelo[0]
        self.assertEqual((llamada["proveedor"], llamada["marca"], llamada["resultado"]), ("nube", "nube", "ok"))
        self.assertIsInstance(llamada["ms"], int)


def _ollama(cuerpo_respuesta):
    def post(url, cuerpo, plazo):
        return {"message": {"content": json.dumps(salida("ok"))}, **cuerpo_respuesta}
    return post


class MedirModeloLocalTests(SimpleTestCase):
    @override_settings(LLM_PROVEEDOR="nube")
    def test_se_niega_sin_el_local(self):
        with mock.patch.object(llm_cliente, "llamar_nube") as nube, self.assertRaises(CommandError):
            call_command("medir_modelo_local")
        nube.assert_not_called()

    @override_settings(LLM_PROVEEDOR="local")
    def test_mide_y_resume(self):
        frio = em._frio["contacto"]
        self.addCleanup(lambda: em._frio.__setitem__("contacto", frio))
        em._frio["contacto"] = None
        datos = {"prompt_eval_count": 900, "eval_count": 60, "eval_duration": 3_000_000_000}
        salida_cmd = io.StringIO()
        with mock.patch.object(llm_cliente, "_post_con_plazo", side_effect=_ollama(datos)) as post, \
                mock.patch.object(llm_cliente, "llamar_nube") as nube:
            call_command("medir_modelo_local", repeticiones=1, stdout=salida_cmd)
        nube.assert_not_called()
        self.assertEqual(post.call_count, len(medir_modelo_local.MENSAJES))
        # El mensaje de sistema real del modo conductor.
        self.assertEqual(post.call_args_list[0].args[1]["messages"][0]["content"], cmod.SISTEMA)
        texto = salida_cmd.getvalue()
        self.assertIn("frio", texto)       # la primera, en frío
        self.assertIn("tibio", texto)      # las demás, tibias
        self.assertIn("20.0", texto)       # 60 tokens / 3 s
        self.assertIn("p95", texto)
        self.assertIn("LLM_LOCAL_TIMEOUT_S=", texto)

    def test_percentil(self):
        valores = list(range(1, 21))
        self.assertEqual(medir_modelo_local.percentil(valores, 50), 10)
        self.assertEqual(medir_modelo_local.percentil(valores, 95), 19)
        self.assertEqual(medir_modelo_local.percentil([], 95), 0)
