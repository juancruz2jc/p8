# =============================================================================
# GUÍA DE MANTENIMIENTO — chatbot_p8/scripts/chatbot.py
# -----------------------------------------------------------------------------
# Chat del RAG por consola (pruebas sin Django).
# =============================================================================
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.rag_pipeline import ChatbotRAG


def main():
    print('=' * 50)
    print('Chatbot p8 Construcción & Remodelación')
    print("Escribe tu pregunta. Escribe 'salir' para terminar.")
    print('=' * 50)

    chatbot = ChatbotRAG()
    print()

    while True:
        try:
            pregunta = input('Cliente: ').strip()
        except (KeyboardInterrupt, EOFError):
            break

        if not pregunta:
            continue
        if pregunta.lower() in ['salir', 'exit', 'quit']:
            print('Hasta luego.')
            break

        print('[Buscando en base de conocimiento...]')

        resultado = chatbot.consultar(pregunta)

        print(f"\np8: {resultado['respuesta']}")
        print(f"[Fuentes: {', '.join(resultado['fuentes'])}]\n")


if __name__ == '__main__':
    main()