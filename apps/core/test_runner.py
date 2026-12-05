# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/test_runner.py
# -----------------------------------------------------------------------------
# Runner de manage.py test (settings.TEST_RUNNER). Igual al de Django, más:
# - activa la guarda de red (apps/core/guarda_red.py) para toda la corrida;
# - una prueba que intentó llamar de verdad a la nube o a Ollama FALLA con un
#   mensaje claro, aunque el código haya atrapado el error de conexión.
# - G27 (A5): instala el RAG falso (apps/core/rag_falso.py) para que ninguna
#   prueba cargue el modelo de embeddings real, y antes de cada prueba deja
#   el cortacircuitos global cerrado (rag_falso.estado_limpio).
# No cambia nada más (orden, base de pruebas, --durations, --parallel).
# =============================================================================
"""Runner de pruebas con la guarda de red."""

import unittest

from django.test.runner import DiscoverRunner

from . import guarda_red


def _con_guarda(base):
    class ResultadoConGuarda(base):
        """Si la prueba intentó una llamada real, se cuenta como falla."""

        def _fallo_de_guarda(self, test) -> bool:
            intentos = guarda_red.tomar_intentos()
            if not intentos:
                return False
            texto = "\n".join(dict.fromkeys(intentos))
            self.addFailure(test, (AssertionError, AssertionError(texto), None))
            return True

        def startTest(self, test):
            # G27: cada prueba empieza con el cortacircuitos cerrado y el RAG falso.
            from . import rag_falso
            rag_falso.estado_limpio()
            super().startTest(test)

        def addSuccess(self, test):
            if not self._fallo_de_guarda(test):
                super().addSuccess(test)

        def stopTest(self, test):
            # Si ya falló por otra cosa, el aviso de la guarda igual sale.
            self._fallo_de_guarda(test)
            super().stopTest(test)

    ResultadoConGuarda.__name__ = f"ConGuarda{base.__name__}"
    return ResultadoConGuarda


class RunnerSinRed(DiscoverRunner):
    """DiscoverRunner con la guarda de red activa."""

    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        guarda_red.activar()
        # G27 (A5): el RAG real (embeddings + ChromaDB) nunca se carga en pruebas.
        from . import rag_falso
        rag_falso.instalar()

    def teardown_test_environment(self, **kwargs):
        guarda_red.desactivar()
        super().teardown_test_environment(**kwargs)

    def get_resultclass(self):
        return _con_guarda(super().get_resultclass() or unittest.TextTestResult)
