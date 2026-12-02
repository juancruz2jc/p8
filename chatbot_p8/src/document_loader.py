# =============================================================================
# GUÍA DE MANTENIMIENTO — chatbot_p8/src/document_loader.py
# -----------------------------------------------------------------------------
# Carga y parte en fragmentos los documentos de data/documentos/.
# Documento nuevo: ponlo en esa carpeta y reindexa (scripts/indexar.py).
# =============================================================================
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
#
# El archivo nombra cada servicio como "REMODELACIÓN — SERVICIO N." o
# "CONSTRUCCIÓN — SERVICIO N." (versión anterior: "Servicio N:"; se aceptan
# ambos). También se corta antes de cada encabezado de sección (bloque
# ===/### con un título), para que el título de la sección siguiente no
# quede pegado al último servicio de la anterior.
_ARCHIVO_PRECIOS = '04_Precios_Remodelacion_y_Construccion_P8.txt'
_SERVICIO_BOUNDARY_RE = re.compile(
    r'(?=\n(?:(?:REMODELACIÓN|CONSTRUCCIÓN)\s+—\s+SERVICIO\s+\d+[a-z]?\.'
    r'|Servicio\s+\d+[a-z]?:'
    r'|([=#])\1{19,}\n[^=#\n][^\n]*\n\1{20,}\n))'
)
_SEPARADOR_RE = re.compile(r'^([=#])\1{19,}$')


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


def _es_solo_encabezado(parte: str) -> bool:
    """True si la parte es solo un título de sección entre separadores."""
    lineas = [l for l in parte.splitlines() if l.strip() and not _SEPARADOR_RE.match(l.strip())]
    return len(lineas) <= 1


def _dividir_por_servicio(documento, splitter) -> list:
    """Divide el documento de precios respetando los límites de cada servicio
    y de cada encabezado de sección, en vez de cortar por cantidad de
    caracteres (ver AUDITORIA_RAG.md, Hallazgo 1). Cada fragmento resultante
    contiene un único servicio con su precio, nunca 2-3 mezclados. Las
    partes que no son servicios (introducciones de sección) y superan el
    chunk_size se dividen además con el splitter genérico.
    """
    texto = documento.page_content
    cortes = [0] + [m.start() for m in _SERVICIO_BOUNDARY_RE.finditer(texto)] + [len(texto)]
    fragmentos = []
    for inicio, fin in zip(cortes, cortes[1:]):
        parte = texto[inicio:fin].strip()
        if len(parte) < 20 or _es_solo_encabezado(parte):
            continue
        doc = Document(page_content=parte, metadata=dict(documento.metadata))
        if len(parte) > splitter._chunk_size:
            fragmentos.extend(splitter.split_documents([doc]))
        else:
            fragmentos.append(doc)
    return fragmentos


def dividir_documentos(documentos: list) -> list:
    """Divide documentos en fragmentos óptimos para RAG.

    `04_Precios_Remodelacion_y_Construccion_P8.txt` se divide por límites
    de servicio y de sección (ver `_dividir_por_servicio`); el resto de documentos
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
        fragmentos.extend(_dividir_por_servicio(doc, splitter))

    return fragmentos