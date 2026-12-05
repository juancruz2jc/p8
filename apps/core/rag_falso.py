# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/core/rag_falso.py
# -----------------------------------------------------------------------------
# RAG FALSO POR DEFECTO EN LAS PRUEBAS (G27, A5). La batería completa se
# quedaba sin memoria: al arrancar, apps.chatbot.apps.ready() precargaba el
# RAG real (modelo de embeddings «Loading weights» + ChromaDB + torch) en cada
# proceso de pruebas, y cualquier prueba que llegara al asesor sin simularlo
# también lo cargaba. Ahora:
#   - apps.py no precarga nada durante las pruebas (settings.EN_PRUEBAS);
#   - instalar() deja este RAG falso como el singleton de adapter, así
#     _get_chatbot() nunca construye el real. Lo llaman el runner de
#     manage.py test (apps/core/test_runner.py) y conftest.py (pytest).
# - estado_limpio(): antes de CADA prueba (runner y conftest) cierra el
#   cortacircuitos global (G27, B2) y vuelve a poner el RAG falso.
# Una prueba que necesite otra respuesta sigue usando
# patch.object(adapter, "_get_chatbot", ...), como antes.
# Probar: python manage.py test apps.core.tests
# =============================================================================
"""RAG falso (sin modelo de embeddings ni Ollama) para todas las pruebas."""

RESPUESTA = "Información general del servicio (RAG falso de pruebas)."


class RAGFalso:
    """Mismo contrato que chatbot_p8 ChatbotRAG.consultar."""

    def __init__(self):
        self.consultas = []

    def consultar(self, pregunta, hint_busqueda=None, contexto=None):
        self.consultas.append(pregunta)
        return {"respuesta": RESPUESTA, "textos": [], "fuentes": []}


def estado_limpio() -> None:
    """Antes de cada prueba: el cortacircuitos global del modelo cerrado (G27,
    B2: completar() y el RAG ahora lo alimentan; una prueba que simula fallos
    no debe dejarlo abierto para la siguiente) y el RAG falso en su lugar."""
    from apps.chatbot.engine import adapter, circuito_modelo
    circuito_modelo.reiniciar()
    if not isinstance(adapter._chatbot_instance, RAGFalso):
        instalar()


def instalar() -> RAGFalso:
    from apps.chatbot.engine import adapter
    falso = RAGFalso()
    adapter._chatbot_instance = falso
    return falso
