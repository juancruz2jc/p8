from langchain_huggingface import HuggingFaceEmbeddings


def obtener_modelo_embeddings():
    """
    Carga el modelo de embeddings multilingüe.
    La primera vez descarga ~120 MB. Las siguientes usa caché local.
    """
    return HuggingFaceEmbeddings(
        model_name='paraphrase-multilingual-MiniLM-L12-v2',
        model_kwargs={'device': 'cpu'},
        encode_kwargs={'normalize_embeddings': True}
    )