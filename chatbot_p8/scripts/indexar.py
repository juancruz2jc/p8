# =============================================================================
# GUÍA DE MANTENIMIENTO — chatbot_p8/scripts/indexar.py
# -----------------------------------------------------------------------------
# Reindexa los documentos: (desde chatbot_p8/) python scripts/indexar.py.
# Córrelo cada vez que cambie algo en data/documentos/.
# =============================================================================
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.document_loader import cargar_documentos, dividir_documentos
from src.vector_store import crear_base_vectorial


def main():
    print('INDEXADOR DE CONOCIMIENTO p8')
    print('-' * 50)

    print('\n1. Cargando documentos...')
    documentos = cargar_documentos('./data/documentos')
    print(f'   Total documentos cargados: {len(documentos)}')

    if not documentos:
        print('No se encontraron documentos en ./data/documentos')
        return

    print('\n2. Dividiendo en fragmentos...')
    fragmentos = dividir_documentos(documentos)
    print(f'   Total fragmentos generados: {len(fragmentos)}')

    print('\n3. Generando embeddings y almacenando...')
    crear_base_vectorial(fragmentos)

    print('\n✓ Indexación completada exitosamente')
    print('Ya puedes ejecutar: python scripts\\chatbot.py')


if __name__ == '__main__':
    main()