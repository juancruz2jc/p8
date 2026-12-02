# =============================================================================
# GUÍA DE MANTENIMIENTO — chatbot_p8/evaluar_chatbot.py
# -----------------------------------------------------------------------------
# Evaluación RAGAS del asesor IA (python evaluar_chatbot.py [--smoke]).
# =============================================================================
"""
evaluar_chatbot.py — Evaluación RAGAS del motor RAG del chatbot p8
===================================================================
Métricas calculadas:
  - faithfulness        : ¿la respuesta se basa solo en el contexto recuperado?
  - answer_relevancy    : ¿la respuesta contesta lo que se preguntó?
  - context_precision   : ¿los chunks recuperados eran los correctos?
  - context_recall      : ¿se recuperó todo el contexto necesario?

REQUISITOS (en el venv de chatbot_p8):
  pip install ragas langchain-ollama langchain-huggingface sentence-transformers

CÓMO EJECUTAR:
  1. ollama serve              (en otra terminal)
  2. cd chatbot_p8
  3. venv\\Scripts\\activate
  4. python evaluar_chatbot.py

SALIDA:
  resultados_YYYY-MM-DD_HHMMSS.csv  (en el mismo directorio)
"""

import sys
import json
import csv
import logging
import types
from datetime import datetime
from pathlib import Path

# ─── Parche: ragas 0.4.3 importa ChatVertexAI de forma dura en su arranque ────
# (ragas/llms/base.py), pero langchain-community 0.4.x ya eliminó ese
# submódulo al ser un paquete "sunset"/discontinuado. Nunca usamos Vertex AI
# aquí, así que inyectamos un módulo señuelo vacío para que el import de
# ragas no falle. Esto debe ejecutarse ANTES de `import ragas`.
try:
    import langchain_community.chat_models.vertexai  # noqa: F401
except ModuleNotFoundError:
    _fake = types.ModuleType("langchain_community.chat_models.vertexai")

    class ChatVertexAI:  # stand-in vacío, nunca se instancia realmente
        pass

    _fake.ChatVertexAI = ChatVertexAI
    sys.modules["langchain_community.chat_models.vertexai"] = _fake

# ─── Rutas ────────────────────────────────────────────────────────────────────
ROOT = Path(__file__).parent
SRC  = ROOT / "src"                         # chatbot_p8/src/
sys.path.insert(0, str(SRC))

DATASET_PATH  = ROOT / "dataset_evaluacion.json"
OLLAMA_URL    = "http://localhost:11434"
OLLAMA_MODEL  = "qwen2.5:7b"
EMBEDDING_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

logging.basicConfig(level=logging.WARNING)

# ─── Imports del chatbot ───────────────────────────────────────────────────────
try:
    from rag_pipeline import ChatbotRAG
except ImportError as e:
    sys.exit(
        f"\n❌ ERROR importando ChatbotRAG: {e}\n"
        "   Asegúrate de:\n"
        "   1. Estar dentro del venv de chatbot_p8\n"
        "   2. Que src/rag_pipeline.py existe en chatbot_p8/src/\n"
    )

# ─── Imports de RAGAS ─────────────────────────────────────────────────────────
try:
    from ragas import EvaluationDataset, SingleTurnSample, evaluate
    from ragas.metrics import Faithfulness, ResponseRelevancy, ContextPrecision, ContextRecall
    from ragas.llms import LangchainLLMWrapper
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from ragas.run_config import RunConfig
    from langchain_ollama import ChatOllama
    from langchain_huggingface import HuggingFaceEmbeddings
except ImportError as e:
    import traceback
    print("\n❌ ERROR: falta una dependencia. Traceback completo:\n")
    traceback.print_exc()
    sys.exit(
        f"\n(resumen: {e})\n"
        "   Revisa arriba qué archivo/línea exacta dispara el import roto.\n"
    )

# RunConfig: en hardware local modesto (GPU con poca VRAM), correr varios
# jobs de RAGAS en paralelo contra el mismo Ollama hace que todos compitan
# por la GPU y ninguno responda a tiempo -> timeouts en cascada. Bajamos la
# concurrencia a 1 (secuencial) y subimos el timeout por job generosamente.
EVAL_RUN_CONFIG = RunConfig(
    timeout=600,       # 10 min por job individual (cada métrica hace varias llamadas al LLM)
    max_workers=1,     # secuencial, sin contención de GPU
    max_retries=2,
)


# ─── Inicializar RAG ──────────────────────────────────────────────────────────
def inicializar_rag() -> ChatbotRAG:
    print("\n⏳ Inicializando ChatbotRAG (Ollama puede tardar en cargar el modelo)...")
    try:
        rag = ChatbotRAG()
        print("✅ ChatbotRAG listo.\n")
        return rag
    except Exception as e:
        sys.exit(f"❌ Error inicializando RAG: {e}\n¿Está Ollama corriendo? Ejecuta: ollama serve")


# ─── Obtener respuesta + contextos ────────────────────────────────────────────
def obtener_respuesta_y_contextos(rag: ChatbotRAG, pregunta: str) -> tuple[str, list[str]]:
    """
    Interfaz real de ChatbotRAG (confirmada por introspección):
    - rag.consultar(pregunta) -> {'respuesta', 'fuentes', 'fragmentos'}
      ('fragmentos' viene truncado a ~200 caracteres, solo para logging/debug)
    - rag._recuperar_documentos(pregunta) -> lista de Document sin truncar;
      es el método interno real que usa consultar() (búsqueda híbrida:
      pregunta original + reformulada, unión por menor distancia). Es
      determinístico, así que llamarlo de nuevo aquí devuelve exactamente
      los mismos documentos que consultar() ya usó internamente, sin pagar
      otra vez el costo de la llamada al LLM.
    """
    respuesta = ""
    contextos = []

    # -- Respuesta ---------------------------------------------------------
    try:
        resultado = rag.consultar(pregunta)
        respuesta = str(resultado.get("respuesta", "")).strip()
    except Exception as ex:
        print(f"  ⚠️  Error obteniendo respuesta: {ex}")
        return "", []

    # -- Contextos completos (sin truncar), vía el método interno real -----
    try:
        docs = rag._recuperar_documentos(pregunta)
        contextos = [doc.page_content for doc in docs]
    except Exception as ex:
        # Fallback defensivo: si el método interno cambia de nombre o falla,
        # usar los fragmentos truncados que ya trae consultar() en vez de
        # quedarnos sin nada.
        print(f"  ⚠️  No se pudo usar _recuperar_documentos ({ex}); usando fragmentos truncados.")
        contextos = resultado.get("fragmentos", [])

    return respuesta, contextos


# ─── Main ─────────────────────────────────────────────────────────────────────
def main():
    # -- Cargar dataset ---------------------------------------------------------
    if not DATASET_PATH.exists():
        sys.exit(f"❌ Dataset no encontrado: {DATASET_PATH}\n   ¿Copiaste dataset_evaluacion.json?")

    with open(DATASET_PATH, encoding="utf-8") as f:
        dataset_raw = json.load(f)

    if "--smoke" in sys.argv:
        dataset_raw = dataset_raw[:3]
        print(f"🧪 Modo smoke test: usando solo {len(dataset_raw)} preguntas.")
    else:
        print(f"📂 Dataset cargado: {len(dataset_raw)} preguntas.")

    # -- Inicializar RAG --------------------------------------------------------
    rag = inicializar_rag()

    # -- Configurar evaluador con Ollama local ----------------------------------
    print("🔧 Configurando evaluador RAGAS (Ollama + embeddings locales)...")
    evaluador_llm = LangchainLLMWrapper(
        ChatOllama(model=OLLAMA_MODEL, base_url=OLLAMA_URL, temperature=0)
    )
    evaluador_embeddings = LangchainEmbeddingsWrapper(
        HuggingFaceEmbeddings(
            model_name=EMBEDDING_MODEL,
            model_kwargs={"device": "cpu"},
        )
    )
    print("✅ Evaluador listo.\n")

    # -- Recopilar muestras evaluando cada pregunta ----------------------------
    muestras   = []
    filas_csv  = []  # Para guardar respuestas brutas también

    for i, item in enumerate(dataset_raw, 1):
        pregunta   = item["question"]
        referencia = item.get("ground_truth", "")

        print(f"[{i:02d}/{len(dataset_raw)}] {pregunta[:65]}...")
        respuesta, contextos = obtener_respuesta_y_contextos(rag, pregunta)

        muestras.append(
            SingleTurnSample(
                user_input=pregunta,
                response=respuesta,
                retrieved_contexts=contextos,
                reference=referencia,
            )
        )
        filas_csv.append({
            "pregunta":            pregunta,
            "respuesta_obtenida":  respuesta,
            "referencia":          referencia,
            "contexto_1":          contextos[0] if len(contextos) > 0 else "",
            "contexto_2":          contextos[1] if len(contextos) > 1 else "",
        })

    # -- Ejecutar métricas RAGAS -----------------------------------------------
    print(f"\n📊 Ejecutando métricas RAGAS sobre {len(muestras)} muestras...")
    print("   Concurrencia=1 (secuencial) para no saturar la GPU local.")
    print("   Esto puede tardar bien más de 15 minutos — es esperado en hardware local.\n")

    dataset_ragas = EvaluationDataset(samples=muestras)
    metricas = [
        Faithfulness(llm=evaluador_llm),
        ResponseRelevancy(llm=evaluador_llm, embeddings=evaluador_embeddings),
        ContextPrecision(llm=evaluador_llm),
        ContextRecall(llm=evaluador_llm),
    ]

    resultado = evaluate(dataset=dataset_ragas, metrics=metricas, run_config=EVAL_RUN_CONFIG)
    df = resultado.to_pandas()

    # -- Combinar mis datos (nombres legibles en español) con los puntajes ------
    # de RAGAS. Guardar df.to_csv() directo es frágil: los nombres de columna
    # internos de RAGAS (user_input, response, retrieved_contexts...) cambian
    # entre versiones de la librería. Ambos DataFrames están alineados por
    # índice (mismo orden en que se construyeron las muestras), así que los
    # concatenamos por columnas.
    import pandas as pd

    cols_metricas = ["faithfulness", "answer_relevancy", "context_precision", "context_recall"]
    cols_presentes = [c for c in cols_metricas if c in df.columns]

    df_raw = pd.DataFrame(filas_csv).reset_index(drop=True)
    df_metricas = df[cols_presentes].reset_index(drop=True)
    df_final = pd.concat([df_raw, df_metricas], axis=1)

    # -- Guardar CSV con timestamp ----------------------------------------------
    timestamp   = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    archivo_csv = ROOT / f"resultados_{timestamp}.csv"
    df_final.to_csv(archivo_csv, index=False, encoding="utf-8-sig")

    # -- Mostrar resumen en consola --------------------------------------------
    print("\n" + "=" * 60)
    print("  RESUMEN DE MÉTRICAS — CHATBOT RAG p8")
    print("  Fecha:", datetime.now().strftime("%Y-%m-%d %H:%M"))
    print("=" * 60)
    for metrica in cols_presentes:
        valor = df[metrica].mean()
        if valor >= 0.75:
            icono = "✅"
        elif valor >= 0.50:
            icono = "⚠️ "
        else:
            icono = "❌"
        print(f"  {icono}  {metrica:<28}  {valor:.4f}  ({valor*100:.1f}%)")

    print("-" * 60)
    print(f"  Total preguntas evaluadas : {len(dataset_raw)}")
    print(f"  Resultados guardados en   : {archivo_csv.name}")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    main()
