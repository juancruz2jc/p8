from src.rag_pipeline import ChatbotRAG
import traceback
 
rag = ChatbotRAG()
try:
    r = rag.consultar('¿La visita de inspección tiene costo?')
    print('OK:', r['respuesta'])
except Exception:
    traceback.print_exc()
 