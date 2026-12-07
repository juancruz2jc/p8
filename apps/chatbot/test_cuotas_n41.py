# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/test_cuotas_n41.py
# -----------------------------------------------------------------------------
# N41 (sin red): capacidad del piloto.
# - Punto 1: la reserva es entrada + LLM_NUBE_RESERVA_SALIDA (250), nunca más
#   que max_tokens; al volver se cambia por el uso real.
# - Punto 1/3: la llamada del conductor (Groq y Gemini) pasa por el cupo
#   local (conductor_modelo._con_cupo); sin cupo, SinCupo -> motivo «cupo»
#   (no abre el interruptor).
# - Punto 3: Gemini («nube2:<modelo>») con RPM 60 y TPD 1.500.000 por defecto.
# - Punto 4: la etiqueta del respaldo lleva los dos motivos.
# Probar: python manage.py test apps.chatbot.test_cuotas_n41 --parallel 1
# =============================================================================
from django.test import TestCase, override_settings

from apps.chatbot.engine import conductor_modelo as cmod
from apps.chatbot.engine import presupuesto_nube as pn
from apps.chatbot.engine import traza_turno


class _Cupos(TestCase):
    def setUp(self):
        pn.reiniciar()
        self.addCleanup(pn.reiniciar)


class ReservaSalidaTests(_Cupos):
    def test_por_defecto_250_y_nunca_mas_que_el_techo(self):
        self.assertEqual(pn.salida_reservada(600), 250)
        self.assertEqual(pn.salida_reservada(180), 180)

    @override_settings(LLM_NUBE_RESERVA_SALIDA=400)
    def test_configurable(self):
        self.assertEqual(pn.salida_reservada(600), 400)

    @override_settings(LLM_NUBE_TPM_MAX=6500, LLM_NUBE_RPM_MAX=25, LLM_NUBE_TPD_MAX=10 ** 9, LLM_NUBE_RPD_MAX=10 ** 9,
                       LLM_NUBE_LIMITES_POR_MODELO="")
    def test_caben_mas_llamadas_por_minuto(self):
        """1.550 de entrada: con 600 de salida reservada caben 2 por minuto
        (90 % de 6.500); con 250, 3."""
        def cuantas(salida):
            pn.reiniciar()
            n = 0
            while pn.reservar("m", pn.estimar_contados("m", 1550, salida))[0] is not None:
                n += 1
            return n
        self.assertEqual(cuantas(600), 2)
        self.assertEqual(cuantas(pn.salida_reservada(600)), 3)

    def test_se_ajusta_con_el_uso_real(self):
        reserva, _ = pn.reservar("m", 1800)
        pn.registrar(reserva, pn.Uso(entrada=1500, salida=120))
        self.assertEqual(pn.en_uso_minuto("m"), 1620)


class Nube2Tests(_Cupos):
    def test_topes_por_defecto(self):
        lim = pn.limites("nube2:gemini-3.5-flash-lite")
        self.assertEqual((lim.rpm, lim.tpd), (60, 1_500_000))

    @override_settings(LLM_NUBE2_RPM_MAX=2)
    def test_al_tope_no_llama(self):
        self.assertIsNotNone(pn.reservar("nube2:g", 100)[0])
        self.assertIsNotNone(pn.reservar("nube2:g", 100)[0])
        self.assertEqual(pn.reservar("nube2:g", 100), (None, "llamadas_por_minuto"))

    @override_settings(LLM_NUBE2_TPD_MAX=1000)
    def test_tope_diario(self):
        reserva, _ = pn.reservar("nube2:g", 900)
        pn.registrar(reserva, pn.Uso(entrada=800, salida=100))
        self.assertEqual(pn.reservar("nube2:g", 200), (None, "tokens_por_dia"))


class ConductorConCupoTests(_Cupos):
    @override_settings(LLM_NUBE_TPM_MAX=1000, LLM_NUBE_RPM_MAX=25, LLM_NUBE_TPD_MAX=10 ** 9,
                       LLM_NUBE_RPD_MAX=10 ** 9, LLM_NUBE_LIMITES_POR_MODELO="")
    def test_sin_cupo_no_llama(self):
        llamadas = []
        with self.assertRaises(cmod.SinCupo):
            cmod._con_cupo("a", "x" * 3500, "y", 600, lambda: llamadas.append(1) or "{}")
        self.assertEqual(llamadas, [])
        self.assertEqual(cmod._motivo(cmod.SinCupo("tokens_por_minuto")), ("cupo", False))
        self.assertNotIn("cupo", cmod.FALLOS_PROVEEDOR)  # no abre el interruptor

    @override_settings(LLM_NUBE_TPM_MAX=6500, LLM_NUBE_RPM_MAX=25, LLM_NUBE_TPD_MAX=10 ** 9,
                       LLM_NUBE_RPD_MAX=10 ** 9, LLM_NUBE_LIMITES_POR_MODELO="")
    def test_con_cupo_llama_y_registra(self):
        texto = cmod._con_cupo("a", "x" * 350, "y", 600, lambda: '{"respuesta": "ok"}')
        self.assertEqual(texto, '{"respuesta": "ok"}')
        self.assertGreater(pn.en_uso_minuto("a"), 0)

    @override_settings(LLM_NUBE_MODELOS="a,b,c")
    def test_rota_todos_los_modelos(self):
        self.assertEqual(cmod._modelos(), ["a", "b", "c"])


class EtiquetaDosMotivosTests(TestCase):
    def test_rechazo_y_fallo_del_reintento(self):
        token = traza_turno.iniciar()
        try:
            traza_turno.marcar_descarte("conductor_dato_ya_sabido")
            traza_turno.marcar_fallo("cupo:nube:conductor")
            traza_turno.marcar_respaldo_primero("respaldo_por_timeout")
            etiqueta = traza_turno.motivo_del_turno()
        finally:
            traza_turno.terminar(token)
        self.assertEqual(etiqueta, "respaldo_por_timeout:ya_sabido+cupo:nube")
        self.assertLessEqual(len(etiqueta), 40)

    def test_solo_un_motivo_como_antes(self):
        token = traza_turno.iniciar()
        try:
            traza_turno.marcar_fallo("timeout:nube:conductor")
            traza_turno.marcar_respaldo_primero("respaldo_por_timeout")
            etiqueta = traza_turno.motivo_del_turno()
        finally:
            traza_turno.terminar(token)
        self.assertTrue(etiqueta.startswith("respaldo_por_timeout"))
        self.assertNotIn("+", etiqueta)
