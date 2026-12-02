# =============================================================================
# GUÍA DE MANTENIMIENTO — chatbot_p8/src/vector_store.py
# -----------------------------------------------------------------------------
# Base vectorial ChromaDB (data/chromadb). Se crea con scripts/indexar.py.
# =============================================================================
import os

from langchain_chroma import Chroma
from src.embeddings import obtener_modelo_embeddings

CHROMA_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'chromadb'
)
COLLECTION_NAME = 'p8_conocimiento'


def crear_base_vectorial(fragmentos: list):
    """Crea o actualiza la base vectorial con los fragmentos dados."""
    embeddings = obtener_modelo_embeddings()

    print(f'  Generando embeddings para {len(fragmentos)} fragmentos...')
    print('  (Esto puede tardar 1–5 minutos la primera vez)')

    vectorstore = Chroma.from_documents(
        documents=fragmentos,
        embedding=embeddings,
        persist_directory=CHROMA_PATH,
        collection_name=COLLECTION_NAME
    )

    print(f'  ✓ Base vectorial creada con {vectorstore._collection.count()} vectores')
    return vectorstore


def cargar_base_vectorial():
    """Carga una base vectorial existente desde disco."""
    embeddings = obtener_modelo_embeddings()
    return Chroma(
        persist_directory=CHROMA_PATH,
        embedding_function=embeddings,
        collection_name=COLLECTION_NAME
    )