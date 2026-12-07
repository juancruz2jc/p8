# =============================================================================
# GUÍA DE MANTENIMIENTO — tests/diagnostico/test_simular_capacidad.py
# -----------------------------------------------------------------------------
# N41: corre la simulación de capacidad (simular_capacidad.py, sin red) e
# imprime la tabla por configuración. Las aserciones solo comprueban que la
# simulación es coherente (cada turno tiene un destino) y que N41 no empeora
# la configuración actual; los porcentajes se leen en la tabla.
# Probar: python manage.py test tests.diagnostico.test_simular_capacidad --parallel 1
# =============================================================================
from django.test import TestCase

from tests.diagnostico import simular_capacidad as sc


class SimularCapacidadTests(TestCase):
    def test_tabla(self):
        resultados = sc.simular_todo()
        print("\n" + sc.tabla(resultados))
        for _nombre, r in resultados:
            self.assertEqual(r["groq"] + r["gemini"] + r["respaldo"], r["turnos"])
            self.assertEqual(r["turnos"], sc.SESIONES * sc.MENSAJES_POR_MIN * sc.MINUTOS)
        actual, con_gemini, tres = (r for _n, r in resultados)
        self.assertLessEqual(con_gemini["respaldo"], actual["respaldo"])
        self.assertLessEqual(tres["respaldo"], con_gemini["respaldo"])
