import re
from pathlib import Path
from langchain_community.document_loaders import (
    PyPDFLoader,
    Docx2txtLoader,
    UnstructuredExcelLoader,
    TextLoader,
)
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

# Archivo donde el splitter genérico por caracteres mezcla 2-3 servicios
# distintos (con precios distintos) en un mismo chunk: 28/33 chunks (85%),
# medido en AUDITORIA_RAG.md (Hallazgo 1). Cada "Servicio N:" ahí es un
# bloque corto y autocontenido (150-250 caracteres), muy por debajo del
# chunk_size=800, así que varios caben en la misma ventana. Se divide por
# esos límites en vez de por cantidad de caracteres. Otros documentos con
# el mismo patrón ("Servicio N"/"SERVICIO N") no lo necesitan: sus bloques
# de texto ya son más largos que 800 caracteres y el splitter genérico casi
# no los mezcla (medido: 06_Servicios_Construccion 0/34, 07_Servicios_
# Remodelacion 2/36).
_ARCHIVO_PRECIOS = '04_Precios_Remodelacion_y_Construccion_P8.txt'
_SERVICIO_BOUNDARY_RE = re.compile(r'(?=\nServicio\s+\d+[a-z]?:)')


def cargar_documentos(carpeta: str) -> list:
    """Carga todos los documentos de una carpeta y sus subcarpetas."""
    documentos = []
    ruta = Path(carpeta)

    for archivo in ruta.rglob('*'):
        if archivo.is_file():
            ext = archivo.suffix.lower()
            loader = None

            if ext == '.pdf':
                loader = PyPDFLoader(str(archivo))
            elif ext == '.docx':
                loader = Docx2txtLoader(str(archivo))
            elif ext in ['.xlsx', '.xls']:
                loader = UnstructuredExcelLoader(str(archivo))
            elif ext in ['.txt', '.md']:
                loader = TextLoader(str(archivo), encoding='utf-8')

            if loader:
                try:
                    docs = loader.load()
                    for doc in docs:
                        doc.metadata['fuente'] = archivo.name
                        doc.metadata['tipo'] = ext[1:]
                    documentos.extend(docs)
                    print(f'  ✓ Cargado: {archivo.name} ({len(docs)} fragmentos)')
                except Exception as e:
                    print(f'  ✗ Error en {archivo.name}: {e}')

    return documentos


def _dividir_por_servicio(documento) -> list:
    """Divide el documento de precios respetando los límites de "Servicio N:"
    en vez de cortar por cantidad de caracteres (ver AUDITORIA_RAG.md,
    Hallazgo 1). Cada fragmento resultante contiene un único servicio con
    su precio, nunca 2-3 mezclados.
    """
    partes = _SERVICIO_BOUNDARY_RE.split(documento.page_content)
    fragmentos = []
    for parte in partes:
        parte = parte.strip()
        if len(parte) < 20:
            continue
        fragmentos.append(Document(page_content=parte, metadata=dict(documento.metadata)))
    return fragmentos


def dividir_documentos(documentos: list) -> list:
    """Divide documentos en fragmentos óptimos para RAG.

    `04_Precios_Remodelacion_y_Construccion_P8.txt` se divide por límites
    de "Servicio N:" (ver `_dividir_por_servicio`); el resto de documentos
    usa el splitter genérico por caracteres.
    """
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=800,
        chunk_overlap=100,
        separators=['\n\n', '\n', '. ', ' '],
    )

    doc_precios = [d for d in documentos if d.metadata.get('fuente') == _ARCHIVO_PRECIOS]
    otros_documentos = [d for d in documentos if d.metadata.get('fuente') != _ARCHIVO_PRECIOS]

    fragmentos = splitter.split_documents(otros_documentos)
    for doc in doc_precios:
        fragmentos.extend(_dividir_por_servicio(doc))

    return fragmentos