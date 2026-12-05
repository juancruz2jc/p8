# =============================================================================
# GUÍA DE MANTENIMIENTO — chatbot_p8/src/rag_pipeline.py
# -----------------------------------------------------------------------------
# ASESOR IA (RAG): busca en los documentos y responde con Ollama
# (qwen2.5:7b). Aquí: modelo, temperatura, cuántos fragmentos se recuperan y
# la VERIFICACIÓN de precios (descarta respuestas con cifras no comprobadas).
# El modelo, la URL de Ollama y cuánto queda cargado el modelo salen de
# LLM_LOCAL_MODELO, OLLAMA_BASE_URL y OLLAMA_KEEP_ALIVE (settings de Django o
# variables de entorno); los usa también apps/chatbot/engine/llm_cliente.py.
# El RAG va SOLO al modelo local, también con LLM_PROVEEDOR=nube: lo que le
# llega al modelo trae fragmentos de documentos con precios y el contexto de
# la conversación, que no pueden salir del equipo.
# - Dentro de una cotización (`contexto=`): el modelo recibe lo conversado
#   (servicios, medidas, quién pone los materiales) y su respuesta pasa por
#   un REVISOR (`_revisar_coherencia`, 2ª llamada corta al modelo). Si la
#   respuesta no cuadra con el contexto o no se puede responder con
#   seguridad, se responde MENSAJE_SE_CUADRA_EN_VISITA. Cambia ese texto
#   ahí; el criterio del revisor está en PROMPT_REVISOR.
# =============================================================================
import csv
import logging
import os
import re
from datetime import datetime
from pathlib import Path

from langchain_ollama import ChatOllama
from langchain_core.output_parsers import StrOutputParser
from src.vector_store import cargar_base_vectorial
from src.prompts import obtener_prompt
from src.query_rewriter import reformular_consulta
from src import servicio_matcher



def _config(nombre: str, defecto: str) -> str:
    """settings de Django si está configurado; si no, variable de entorno
    (así este módulo también corre suelto, sin Django)."""
    try:
        from django.conf import settings
        if settings.configured and getattr(settings, nombre, None):
            return str(getattr(settings, nombre))
    except Exception:
        pass
    return os.getenv(nombre) or defecto


MODELO_LLM = _config('LLM_LOCAL_MODELO', 'qwen2.5:7b')
OLLAMA_URL = _config('OLLAMA_BASE_URL', 'http://localhost:11434')
OLLAMA_KEEP_ALIVE = _config('OLLAMA_KEEP_ALIVE', '30m')
NUM_DOCUMENTOS = 4

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Validación post-generación de precios citados (mecanismo determinístico,
# NO otra instrucción de prompt). Ver AUDITORIA_RAG.md y la memoria de las
# sesiones 2026-08-20/24 y 2026-09-08: dos rondas de refuerzo del prompt
# (REGLA DE PRECIOS, REGLA DE COLUMNA en prompts.py) redujeron pero no
# eliminaron el riesgo de que el LLM cite una cifra que no corresponde al
# campo/servicio preguntado — la frecuencia documentada subió de 1/7 a 5/5
# en la prueba de consistencia más reciente. Perseguir esto con más
# lenguaje natural tiene rendimientos decrecientes; esta capa verifica el
# TEXTO YA GENERADO contra el contexto real, en vez de confiar en que el
# LLM siga la instrucción. Aplica SOLO a `consultar()` (modo asesor RAG):
# la cotización del árbol de botones (`conversation_manager.
# _formatear_precio_resultado`) no pasa por el LLM en absoluto, ya es
# correcta por construcción y no necesita esta capa.
PRECIO_REGEX = re.compile(r'\$\s?\d{1,3}(?:\.\d{3})*')

LOG_PRECIOS_NO_VERIFICADOS = Path(__file__).resolve().parent.parent / 'logs' / 'precios_no_verificados.csv'

MENSAJE_FALLBACK_PRECIO = (
    'No tengo un precio específico confirmado para esto. Te recomendamos '
    'programar una visita de inspección gratuita para darte una cotización exacta.'
)

# Frases que indican qué columna de precio pidió/citó el texto — mismo
# criterio que la REGLA DE COLUMNA en prompts.py, reutilizado aquí para
# decidir contra cuál rango de `arbol_servicios.json` comparar (ver v2 en
# `_verificar_precios_citados`). Se buscan tanto en la pregunta como en la
# respuesta: a veces el usuario no especifica pero el LLM sí etiqueta la
# columna en su respuesta.
REGEX_SOLO_MANO_OBRA = re.compile(r'solo mano de obra|mano de obra sola|sin materiales')
REGEX_CON_MATERIALES = re.compile(r'con materiales|materiales incluidos|mano de obra\s*[+y]\s*materiales|todo incluido')


# ---------------------------------------------------------------------------
# Coherencia con la conversación (pruebas dic-2026: a "¿qué materiales
# necesito?" respondió con contradicciones y sin el contexto de lo que se
# estaba cotizando). Dentro de una cotización, la respuesta se revisa contra
# el contexto; si no cuadra, el asesor dice que eso se define en la visita.
# ---------------------------------------------------------------------------
MENSAJE_SE_CUADRA_EN_VISITA = (
    'Eso lo cuadramos contigo en la visita técnica gratuita: ahí nuestro equipo '
    've el espacio y te dice con exactitud qué se necesita.'
)
INSTRUCCION_CONTEXTO = (
    'Responde directamente a lo que dijo el cliente, en 1 a 4 oraciones, sin ofrecer '
    'servicios que no tengan que ver con lo que pidió. Sé coherente con lo que ya se '
    'conversó (los servicios que eligió y quién pone los materiales) y no te contradigas. '
    'Si la información no te alcanza para responder con seguridad, responde exactamente: '
    '"' + MENSAJE_SE_CUADRA_EN_VISITA + '"'
)
PROMPT_REVISOR = (
    'Eres el revisor de calidad de las respuestas del asesor de p8 (construcción y remodelación).\n\n'
    'SITUACIÓN DE LA CONVERSACIÓN:\n{situacion}\n\n'
    'INFORMACIÓN DE P8:\n{documentos}\n\n'
    'MENSAJE DEL CLIENTE:\n{pregunta}\n\n'
    'RESPUESTA PROPUESTA:\n{respuesta}\n\n'
    'Marca MAL solo si la respuesta: se contradice a sí misma; contradice la situación (por '
    'ejemplo, dice que p8 pone los materiales cuando el cliente eligió solo mano de obra, o '
    'habla de un servicio distinto al que cotiza); no responde a lo que preguntó el cliente; '
    'o afirma datos que no están en la información de p8. Si no, marca BIEN.\n'
    'Contesta con UNA sola palabra: BIEN o MAL.'
)


def _revisar_coherencia(llm, situacion: str, documentos: str, pregunta: str, respuesta: str) -> str:
    """Segunda llamada corta al modelo: ¿la respuesta cuadra con la
    conversación? MAL -> MENSAJE_SE_CUADRA_EN_VISITA. Si el revisor falla
    (Ollama caído a mitad), se deja la respuesta: ya pasó la verificación de
    precios. Solo se usa con `contexto` (dentro de una cotización)."""
    if respuesta.strip() in (MENSAJE_SE_CUADRA_EN_VISITA, MENSAJE_FALLBACK_PRECIO):
        return respuesta
    try:
        veredicto = llm.invoke(PROMPT_REVISOR.format(
            situacion=situacion, documentos=documentos, pregunta=pregunta, respuesta=respuesta,
        ))
        texto = str(getattr(veredicto, 'content', veredicto))
    except Exception as exc:  # noqa: BLE001 — el revisor nunca tumba la respuesta
        logger.warning('Revisor de coherencia no disponible: %s', exc)
        return respuesta
    if re.search(r'\bMAL\b', texto.upper()):
        logger.info('Respuesta descartada por el revisor — pregunta=%r respuesta=%r', pregunta, respuesta)
        return MENSAJE_SE_CUADRA_EN_VISITA
    return respuesta


def _extraer_precios(texto: str) -> list[str]:
    """Cifras con formato de precio colombiano ($55.000, $1.800.000...)
    normalizadas a solo dígitos, para comparar cifras sin importar
    separadores. Deliberadamente NO valida otro tipo de números (plazos
    como "3 meses", áreas, cantidades) — el alcance es específicamente
    cifras monetarias, identificadas por el prefijo '$'."""
    return [re.sub(r'\D', '', m) for m in PRECIO_REGEX.findall(texto)]


def _detectar_columna(pregunta: str, respuesta: str):
    """'solo_mano_obra' | 'con_materiales' | None (no especificada, o
    mencionan ambas — en ese caso las dos columnas cuentan como válidas,
    ver `_rango_valido`)."""
    texto = servicio_matcher.normalizar(f'{pregunta} {respuesta}')
    tiene_mo = bool(REGEX_SOLO_MANO_OBRA.search(texto))
    tiene_cm = bool(REGEX_CON_MATERIALES.search(texto))
    if tiene_mo and not tiene_cm:
        return 'solo_mano_obra'
    if tiene_cm and not tiene_mo:
        return 'con_materiales'
    return None


def _rango_valido_para_servicio(servicio: dict, columna) -> set[str]:
    """Cifras exactas (min/max, como string) que son válidas para citar
    dado el servicio identificado y la columna detectada. Si `columna` es
    None (no especificada o ambigua), ambas columnas cuentan como
    válidas — igual que el propio prompt permite ofrecer las dos cuando
    no se pidió una específica."""
    columnas = {
        'solo_mano_obra': servicio.get('precio_solo_mano_obra'),
        'con_materiales': servicio.get('precio_con_materiales'),
    }
    claves = [columna] if columna else list(columnas.keys())
    validos = set()
    for clave in claves:
        rango = columnas.get(clave)
        if rango:
            validos.add(str(rango['min']))
            validos.add(str(rango['max']))
    return validos


def _registrar_intervencion(pregunta: str, cifra_no_verificada: str, respuesta_original: str, mecanismo: str) -> None:
    """Deja constancia de cada vez que la respuesta se descarta por citar
    un precio no verificado — para poder cuantificar cuántas veces
    intervino el mecanismo (informe técnico del proyecto) y detectar si
    el problema de fondo del LLM empeora o mejora con el tiempo. CSV
    además del logger (mismo criterio que los reportes de
    `evaluar_chatbot.py`) para que sea trivial de contar/abrir sin
    depender de dónde termine el log de Django. `mecanismo` distingue
    "v2_catalogo" (comparó contra el precio real del servicio
    identificado — más fuerte) de "v1_contexto" (respaldo: comparó solo
    contra el contexto recuperado en esa llamada, porque no se pudo
    identificar el servicio con confianza)."""
    logger.warning(
        'Precio no verificado descartado (%s) — pregunta=%r cifra=%r',
        mecanismo, pregunta, cifra_no_verificada,
    )
    try:
        LOG_PRECIOS_NO_VERIFICADOS.parent.mkdir(parents=True, exist_ok=True)
        es_nuevo = not LOG_PRECIOS_NO_VERIFICADOS.exists()
        with open(LOG_PRECIOS_NO_VERIFICADOS, 'a', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            if es_nuevo:
                writer.writerow(['timestamp', 'pregunta', 'cifra_no_verificada', 'mecanismo', 'respuesta_original'])
            writer.writerow([
                datetime.now().isoformat(timespec='seconds'),
                pregunta, cifra_no_verificada, mecanismo, respuesta_original,
            ])
    except OSError as exc:
        logger.error('No se pudo escribir el registro de precios no verificados: %s', exc)


def _verificar_precios_citados(respuesta: str, contexto: str, pregunta: str) -> str:
    """Última barrera determinística: toda cifra de precio en `respuesta`
    debe quedar verificada, o se descarta la respuesta COMPLETA — nunca se
    intenta "corregir" solo esa cifra ni reconstruir parcialmente el
    texto, porque no hay forma confiable de saber si el resto también
    está comprometido. Dos niveles:

    v2 (fuerte): si `servicio_matcher.identificar_servicio(pregunta)`
    reconoce sin ambigüedad a qué servicio de `arbol_servicios.json` se
    refiere la pregunta, compara la cifra citada contra el precio REAL de
    ese servicio (la misma fuente de verdad que usa el árbol de botones)
    para la columna detectada — esto sí distingue "cifra real pero de la
    columna equivocada" de "cifra correcta", que la v1 no podía.

    v1 (respaldo, más débil): si no se pudo identificar el servicio con
    confianza (o se identificó pero no tiene precio real que comparar,
    ej. un servicio "cotización tras visita"), cae a verificar que la
    cifra aparezca literalmente en `contexto` — más frágil (depende de
    que el retriever haya traído el chunk correcto en esta llamada
    puntual) pero mejor que no verificar nada.
    """
    precios_respuesta = _extraer_precios(respuesta)
    if not precios_respuesta:
        return respuesta  # sin cifras monetarias que verificar

    servicio = servicio_matcher.identificar_servicio(pregunta)
    if servicio is not None:
        columna = _detectar_columna(pregunta, respuesta)
        validos = _rango_valido_para_servicio(servicio, columna)
        if validos:
            for precio in precios_respuesta:
                if precio not in validos:
                    _registrar_intervencion(pregunta, precio, respuesta, 'v2_catalogo')
                    return MENSAJE_FALLBACK_PRECIO
            return respuesta
        # Servicio identificado pero sin precio real que comparar (ej.
        # "cotización tras visita") -> sigue al respaldo v1 de abajo.

    precios_contexto = set(_extraer_precios(contexto))
    for precio in precios_respuesta:
        if precio not in precios_contexto:
            _registrar_intervencion(pregunta, precio, respuesta, 'v1_contexto')
            return MENSAJE_FALLBACK_PRECIO
    return respuesta


class ChatbotRAG:
    def __init__(self):
        print('Inicializando chatbot...')

        self.vectorstore = cargar_base_vectorial()

        self.llm = ChatOllama(
            model=MODELO_LLM,
            temperature=0.0,
            num_ctx=4096,
            # Tope de generación (~200 palabras): el prompt pide respuestas
            # cortas y apps/chatbot/engine/respuesta_rag.py las recorta en
            # una oración completa; esto además evita esperas largas cuando
            # el modelo se extiende de más.
            num_predict=320,
            base_url=OLLAMA_URL,
            keep_alive=OLLAMA_KEEP_ALIVE,
        )

        # Revisor de coherencia: mismo modelo, respuesta de una palabra.
        self.llm_revisor = ChatOllama(
            model=MODELO_LLM, temperature=0.0, num_ctx=4096, num_predict=4,
            base_url=OLLAMA_URL, keep_alive=OLLAMA_KEEP_ALIVE,
        )

        self.cadena = self._construir_cadena()
        print(f'✓ Chatbot listo con modelo {MODELO_LLM}')

    def _construir_cadena(self):
        """Construye la cadena prompt -> LLM. La recuperación de documentos
        NO vive aquí: se hace una sola vez en `consultar()` y su resultado
        ya formateado se pasa como input (`contexto`), en vez de que la
        cadena vuelva a invocar `_recuperar_documentos` por su cuenta. Antes
        cada mensaje disparaba la búsqueda vectorial dos veces completas
        (una desde `consultar()` para armar `fuentes`/`fragmentos`, otra
        desde aquí) — ver AUDITORIA_RAG.md, Hallazgo 7a.
        """
        prompt = obtener_prompt()
        return prompt | self.llm | StrOutputParser()

    @staticmethod
    def _formatear_contexto(docs: list) -> str:
        partes = []
        for i, doc in enumerate(docs, 1):
            fuente = doc.metadata.get('fuente', 'desconocido')
            partes.append(f'[Fuente {i}: {fuente}]\n{doc.page_content}')
        return '\n\n---\n\n'.join(partes)

    def _recuperar_documentos(self, pregunta: str, hint_busqueda: str | None = None) -> list:
        """Recupera documentos combinando la pregunta original con su
        reformulación (ver `reformular_consulta`), y conserva los
        NUM_DOCUMENTOS mejores resultados entre ambas búsquedas.

        Se probó reemplazar la consulta original por la reformulada
        directamente, pero al medirlo con similarity_search_with_score
        sobre las 20 preguntas de dataset_evaluacion.json el reemplazo
        arregla casos como "estuco doble mano" pero rompe más de los que
        arregla (recall bajó de 12/20 a 9/20). Combinar los resultados de
        las dos búsquedas y quedarse con los de menor distancia sí da una
        mejora neta (14/20) sin ese riesgo.

        `hint_busqueda`: palabras clave de la categoría que el usuario
        venía explorando en el árbol de botones antes de pasar a modo IA
        (ver ChatbotRAG.consultar). Se agrega como UNA CONSULTA DE BÚSQUEDA
        más —nunca se le muestra al LLM ni reemplaza `pregunta`— combinada
        con la pregunta del usuario, para sesgar el retriever hacia la
        categoría sin forzarlo: si la pregunta del usuario ya es
        específica de otro tema, esas consultas (sin el hint) recuperan
        chunks con mejor score y ganan el merge por distancia mínima de
        todas formas — degradación con gracia sin lógica extra de
        "detectar cambio de tema".
        """
        candidatos = {}
        consultas = [pregunta]
        consulta_reescrita = reformular_consulta(pregunta)
        if consulta_reescrita.strip().lower() != pregunta.strip().lower():
            consultas.append(consulta_reescrita)
        if hint_busqueda:
            consultas.append(f"{consulta_reescrita} {hint_busqueda}")

        for consulta in consultas:
            resultados = self.vectorstore.similarity_search_with_score(
                consulta, k=NUM_DOCUMENTOS
            )
            for doc, score in resultados:
                clave = doc.page_content
                if clave not in candidatos or score < candidatos[clave][1]:
                    candidatos[clave] = (doc, score)

        ordenados = sorted(candidatos.values(), key=lambda item: item[1])
        return [doc for doc, _ in ordenados[:NUM_DOCUMENTOS]]

    def consultar(self, pregunta: str, hint_busqueda: str | None = None,
                  contexto: str | None = None) -> dict:
        """Realiza una consulta RAG y retorna respuesta + documentos recuperados.

        `hint_busqueda`: ver `_recuperar_documentos`. El hint solo influye en
        qué documentos se recuperan.
        `contexto`: situación de la conversación (paso de la cotización, qué
        se le preguntó al cliente). Se le muestra al LLM como nota aparte,
        DESPUÉS del mensaje del cliente y marcada como del sistema; la
        búsqueda de documentos usa solo la pregunta del cliente.
        """
        docs_relevantes = self._recuperar_documentos(pregunta, hint_busqueda)
        contexto_docs = self._formatear_contexto(docs_relevantes)
        pregunta_llm = pregunta
        if contexto:
            pregunta_llm = (f"{pregunta}\n\n(Nota del sistema, no la escribió el cliente: {contexto} "
                            f"{INSTRUCCION_CONTEXTO})")
        situacion = contexto
        contexto = contexto_docs
        respuesta = self.cadena.invoke({'contexto': contexto, 'pregunta': pregunta_llm})
        respuesta = _verificar_precios_citados(respuesta, contexto, pregunta)
        if situacion:
            # Dentro de una cotización: ¿cuadra con lo conversado? Si no, "se
            # cuadra en la visita" (ver `_revisar_coherencia`).
            respuesta = _revisar_coherencia(self.llm_revisor, situacion, contexto, pregunta, respuesta)

        return {
            'respuesta': respuesta,
            'fuentes': [d.metadata.get('fuente', 'N/A') for d in docs_relevantes],
            'fragmentos': [d.page_content[:200] + '...' for d in docs_relevantes],
            # Texto completo consultado: el validador del asesor revisa que las
            # cifras de la respuesta salgan de aquí o del mensaje del cliente.
            'textos': [d.page_content for d in docs_relevantes] + ([situacion] if situacion else []),
        }