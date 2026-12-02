# =============================================================================
# GUÍA DE MANTENIMIENTO — chatbot_p8/scripts/debug_retrieval.py
# -----------------------------------------------------------------------------
# Muestra qué fragmentos recupera el RAG para una pregunta (diagnóstico).
# =============================================================================
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.vector_store import cargar_base_vectorial

vectorstore = cargar_base_vectorial()

pregunta = "cuánto cuesta cambiar la cerámica de un baño"

print(f"Pregunta: {pregunta}\n")
print("=" * 60)

# Recuperar con score de similitud visible
resultados = vectorstore.similarity_search_with_score(pregunta, k=4)

for i, (doc, score) in enumerate(resultados, 1):
    print(f"\n[Resultado {i}] Score: {score:.4f}")
    print(f"Fuente: {doc.metadata.get('fuente')}")
    print(f"Contenido: {doc.page_content[:300]}...")