# Auditoría técnica del pipeline RAG — p8 Construcción & Remodelación

**Alcance:** ChromaDB + `paraphrase-multilingual-MiniLM-L12-v2` + Ollama/qwen2.5:7b (LangChain).
**Tipo:** Diagnóstico de solo lectura. No se modificó código de producción, prompt ni configuración del LLM.
**Método:** lectura de código fuente completo (`src/*.py`, `scripts/*.py`), inspección de los 7 documentos fuente, y 4 scripts de diagnóstico puntuales ejecutados contra el índice ChromaDB ya construido y contra corpus efímeros en memoria (nunca se tocó `data/chromadb/`). Los scripts se crearon en `chatbot_p8/` y se borraron al terminar.

---

## 1. Resumen ejecutivo

El problema dominante no es el retriever ni el prompt: es el **chunking de `04_Precios_Remodelacion_y_Construccion_P8.txt`**, que corta por cantidad de caracteres (800) ignorando los límites de "Servicio N", produciendo que **28 de 33 chunks (85%) mezclen 2 o 3 servicios distintos** en la misma ventana. Un chunking que respete esos límites — probado en un corpus efímero, sin tocar el índice real — subió la tasa de recuperación exacta del chunk con el precio correcto de **67% a 93%** sobre las 15 preguntas de precio del dataset, sin cambiar nada más (mismo retriever híbrido, mismo `k`, mismo modelo de embeddings). Esto explica directamente el `context_precision` bajo (60–63%) y probablemente buena parte del `faithfulness` bajo (~50%): cuando el chunk recuperado trae 3 precios de servicios distintos pegados, el riesgo de que el modelo cruce cifras aumenta aunque el prompt lo prohíba explícitamente.

El segundo hallazgo relevante es que **`07_Servicios_Remodelacion_P8.txt` (y `06_Servicios_Construccion`) compiten y a veces ganan** el primer puesto de similitud frente al chunk de precios correspondiente: en 5 de 15 preguntas de precio (33%), el resultado #1 por score fue un chunk **sin ninguna cifra**, incluyendo el caso ya conocido (Servicio 2, cambio de cerámica) donde los 4 resultados devueltos fueron descriptivos y **cero** trajeron precio.

Dos hipótesis que parecían intuitivas para arreglar esto — filtrar por metadatos hacia `04_Precios` y usar MMR en vez de similarity search puro — **rindieron peor que el retriever híbrido actual** en pruebas controladas sobre las mismas 15 preguntas (33% y 40% respectivamente, contra 67% del actual). No se recomienda adoptarlas en su forma naive; ver Hallazgo 3.

No se pudo verificar en vivo el comportamiento del LLM (num_ctx efectivo, posible fuga de etiquetas de fuente en la respuesta) porque Ollama falló con un error de memoria (`out-of-memory`) al intentar cargar qwen2.5:7b durante esta auditoría — posiblemente por presión de memoria transitoria en la máquina, no por el código. Esos puntos quedan marcados como "pendiente de validar" con una recomendación de bajo riesgo/costo aplicable de todas formas.

---

## 2. Hallazgos detallados

### Hallazgo 1 — Chunking por caracteres ignora los límites de "Servicio N" (CRÍTICO)

**Evidencia:** Con el splitter actual (`RecursiveCharacterTextSplitter(chunk_size=800, chunk_overlap=100)`, `document_loader.py:46-51`), `04_Precios_Remodelacion_y_Construccion_P8.txt` genera 33 chunks, de los cuales **28 (85%) mezclan 2 o 3 servicios distintos**. Ejemplos reales:

- Chunk con `['5', '6a', '6b']`: demolición de paredes + repello de relleno + repello fino, cada uno con sus propios precios, en un solo bloque.
- Chunk con `['8a', '8b', '8c']`: tres manos de pintura distintas con precios distintos, en un solo bloque.
- Chunk con `['24a', '24b', '24c']`: mesón en granito, cuarzo y mármol —tres precios muy distintos ($250k–400k vs $400k–650k)— mezclados.

Por contraste, `07_Servicios_Remodelacion_P8.txt` con el **mismo splitter** solo mezcla servicios en 2/36 chunks (6%), porque el texto descriptivo por servicio es naturalmente más largo (200–400 palabras) y llena la ventana de 800 caracteres con un solo tema.

**Causa raíz:** el splitter corta por conteo de caracteres con separadores genéricos (`\n\n`, `\n`, `. `, ` `), sin ningún conocimiento de la estructura semántica del documento de precios, donde cada "Servicio N:" es un bloque corto (150–250 caracteres) y autocontenido. El documento descriptivo no sufre el mismo problema simplemente porque sus bloques son más largos que el `chunk_size`, no porque el splitter sea más inteligente ahí.

**Prueba del arreglo (sin tocar el índice real):** se re-fragmentó *solo* `04_Precios...txt` con un split por regex en los límites `\nServicio N:` (70 chunks resultantes, 0/70 mezclan servicios), se mantuvo el resto del corpus con el splitter original, se generó un vectorstore efímero en memoria, y se repitió la medición de "¿el chunk con el precio exacto del Servicio-N objetivo aparece en el top-4 recuperado?" sobre las 15 preguntas de precio del dataset:

| Estrategia | Recuperación exacta del chunk de precio correcto |
|---|---|
| Actual (chunking por caracteres) | 10/15 (67%) |
| Rechunk por límites de Servicio | **14/15 (93%)** |

El único caso que sigue fallando (Servicio 6b, repello fino) es un problema de fraseo de consulta, no de chunking (ver Hallazgo 2).

**Esfuerzo:** Bajo — es un splitter alternativo acotado a un archivo (`04_Precios...txt`), con patrón de separación ya escrito y probado (`re.split(r'(?=\nServicio\s+\d+[a-z]?:)', texto)`). No requiere cambios en el retriever, el prompt ni el LLM. Requiere reindexar (`load_projects`/`indexar.py`) una vez aplicado.

**Impacto:** Alto — medido directamente (67%→93%), y es la causa más probable de que `context_precision` (60–63%) y `faithfulness` (~50%) sigan bajos pese a las dos mejoras ya implementadas.

**Nota de alcance:** no se verificó `06_Servicios_Construccion_P8.txt` con el mismo detalle que `07_Servicios_Remodelacion`, pero por su estructura visual (bloques largos por SERVICIO/FASE, igual que `07`) es razonable asumir que no tiene el mismo problema de mezcla — esto es un supuesto, no una medición, y vale la pena confirmarlo con el mismo script de conteo antes de dar por cerrado el punto.

---

### Hallazgo 2 — El chunk descriptivo (sin precio) desplaza al chunk de precio en el top-k (ALTO)

**Evidencia:** sobre las 15 preguntas de precio del dataset, ejecutadas contra el **índice real ya construido** (no el efímero), usando la lógica de recuperación híbrida tal cual está en producción (`rag_pipeline.py:47-76`):

- 1/15 preguntas (Servicio 2, "cambio de cerámica sobre repello") no trajo **ningún** chunk de `04_Precios` en el top-4: los 4 resultados fueron de `07_Servicios_Remodelacion`. Este es el caso que ya tenían anotado.
- En 5/15 preguntas (33%), el resultado **#1** (menor distancia) fue un chunk descriptivo (`07_Servicios_Remodelacion` o `06_Servicios_Construccion`) sin ninguna cifra, aunque el chunk de precio correcto sí apareciera más abajo en el top-4. Ejemplo: para "¿Cuánto vale levantar muros en mampostería, solo mano de obra?", los resultados #1 y #2 fueron ambos de `06_Servicios_Construccion` (descriptivo), y el chunk con el precio de Servicio 6 solo apareció en las posiciones #3–4.

**Causa raíz:** `07_Servicios_Remodelacion` y `06_Servicios_Construccion` describen los mismos servicios con vocabulario muy similar al de las preguntas de los clientes ("cambio de cerámica", "cielo raso en PVC"), a veces con score de similitud igual o mejor que la redacción más telegráfica de `04_Precios...txt` ("Servicio 2: Cambio de cerámica sobre repello en buen estado — Tipo de cobro: m² — Solo mano de obra: $25.000..."). Con `NUM_DOCUMENTOS=4` fijo, cada slot que ocupa un chunk descriptivo es un slot que no lleva una cifra al LLM.

**Impacto de esto sobre el Hallazgo 1:** ambos problemas se combinan. Incluso después de arreglar el chunking (Hallazgo 1), sigue habiendo casos donde el chunk descriptivo gana el primer puesto y desplaza contexto útil — por eso el rechunk por sí solo llevó la métrica a 93% y no a 100%.

**Sobre fusionar `04_Precios` y `07_Servicios`/`06_Servicios` por servicio (pregunta explícita del punto 2):**
- *A favor:* eliminaría la competencia estructural entre los dos documentos — un único chunk por servicio traería descripción + precio siempre juntos, garantizando que si el chunk correcto es recuperado, el precio está ahí. También simplificaría el chunking (ya no habría que tratar "documento de precios" distinto a "documento descriptivo").
- *En contra:* es una reescritura de contenido fuente (no solo de código), que además sirve dos propósitos distintos hoy — `07_Servicios...` es más apto para preguntas de "¿qué incluye/cómo funciona?" (13 de las 20 preguntas del dataset no son de precio) y mezclar todo en un chunk más largo por servicio podría diluir de nuevo la señal semántica para ese tipo de preguntas, el mismo problema que originó `query_rewriter.py`. Es un cambio de mayor esfuerzo y con impacto incierto sin medirlo — no se recomienda como primer paso.

**Esfuerzo:** Medio (fusión de documentos) — alto si se hace bien (requiere decidir un formato único, mantenerlo). **Impacto:** incierto sin medición adicional; probablemente mejora marginal *después* de resuelto el Hallazgo 1, no antes.

---

### Hallazgo 3 — Filtro de metadatos y MMR: probados, no recomendados en su forma actual (evidencia negativa)

Se probaron dos alternativas de recuperación pedidas explícitamente en el alcance, sobre las mismas 15 preguntas de precio y contra el mismo índice real:

| Estrategia | Recuperación exacta del chunk de precio correcto |
|---|---|
| Actual (híbrido: 2 consultas, similarity, dedup por menor score, k=4) | **10/15 (67%)** |
| Filtro de metadatos → solo `04_Precios...txt`, k=2, una sola consulta reescrita | 5/15 (33%) |
| MMR (`fetch_k=12`, `lambda_mult=0.5`), k=4, consulta reescrita | 6/15 (40%) |

**Interpretación — filtro de metadatos:** rindió peor no porque filtrar por fuente sea mala idea en principio, sino porque la prueba aísla el problema real: incluso restringiendo la búsqueda *solo* a `04_Precios...txt`, el chunk correcto no siempre gana el top-2 por similitud pura, porque ese chunk tiene 2-3 servicios mezclados (Hallazgo 1) y el ruido de los servicios vecinos diluye su score. Filtrar por metadatos no resuelve un problema de chunking — hay que arreglar el chunking primero y volver a probar el filtro con `k` comparable (la prueba aquí usó `k=2` contra el `k=4` del actual, así que la comparación no es perfectamente controlada en ese eje; aun así, el punto de que el chunking domina el resultado se sostiene, porque el filtro por sí solo no acercó los números al 67% ni con `04_Precios` garantizado en el conjunto de búsqueda).

**Interpretación — MMR:** rindió peor porque el problema actual no es "los 4 resultados son todos sobre el mismo tema irrelevante" (que es lo que MMR resuelve, diversificando), sino "cada resultado individual trae contenido mezclado o del documento equivocado". MMR reparte el presupuesto de 4 chunks entre *más* temas distintos, lo cual en este caso empeora las cosas: diluye aún más las chances de que el chunk de precio correcto entre.

**Recomendación:** no adoptar ninguna de las dos por ahora. Sí vale la pena re-probar el filtro de metadatos (pregunta de precio → restringir a `04_Precios`) *después* de resuelto el Hallazgo 1, con el mismo `k=4` y la misma lógica híbrida — en ese escenario, con chunks ya no mezclados, un filtro por tipo de pregunta podría eliminar por completo la competencia con `07_Servicios`/`06_Servicios` descrita en el Hallazgo 2, ya que directamente los saca de la búsqueda.

**Esfuerzo:** bajo para re-probar (script ya escrito y descartable). **Impacto:** depende del Hallazgo 1 (dependencia explícita).

---

### Hallazgo 4 — Modelo de embeddings: pendiente de validar empíricamente

`paraphrase-multilingual-MiniLM-L12-v2` es un modelo compacto (384 dimensiones, destilado) — razonable para similitud semántica general en español, pero con menor capacidad para distinguir matices de vocabulario técnico muy cercano (p. ej. "estuco sencillo" vs. "estuco doble mano", frases casi idénticas salvo una palabra, que es justo el patrón repetido en `04_Precios...txt`).

**Candidatos locales, sin costo, mismo ecosistema HuggingFace:**
- `sentence-transformers/paraphrase-multilingual-mpnet-base-v2`: mismo entrenamiento/familia que el actual (compatible como reemplazo directo, sin cambios de convención en el código), mayor capacidad (768 dim vs 384), suele rendir mejor en benchmarks de similitud multilingüe a cambio de ~3x el tamaño y algo más de latencia en CPU.
- `intfloat/multilingual-e5-base` (o `-large`): consistentemente mejor en benchmarks de *retrieval* multilingüe (MTEB) que ambos anteriores, pero requiere prefijar los textos con `"query: "` / `"passage: "` según su convención de entrenamiento — un cambio de código no trivial en `embeddings.py`, `vector_store.py` y el momento de indexación/consulta (hay que aplicar el prefijo correcto en cada lado o degrada el rendimiento).

**No se probó empíricamente** ninguna alternativa: cargar y comparar modelos de embeddings adicionales en esta sesión no era prioritario frente a la evidencia mucho más fuerte y barata de arreglar el chunking, y el entorno mostró presión de memoria durante la auditoría (ver Hallazgo 5). Cambiar de modelo de embeddings sin arreglar primero el chunking probablemente desperdicia esfuerzo: ningún modelo de embeddings puede "adivinar" el precio correcto si el chunk recuperado trae 3 precios distintos pegados.

**Esfuerzo:** medio (reindexar todo el corpus, medir con RAGAS o con el mismo script de recuperación exacta). **Impacto:** incierto, marcado explícitamente como **pendiente de validar con medición empírica**, y de menor prioridad que el Hallazgo 1.

---

### Hallazgo 5 — `num_ctx` no configurado explícitamente en `ChatOllama` (pendiente de validar en vivo)

`rag_pipeline.py:18-22` inicializa `ChatOllama(model=MODELO_LLM, temperature=0.0, base_url=...)` sin `num_ctx`, `top_p`, `top_k` ni `repeat_penalty`. Sin `num_ctx` explícito, el tamaño de contexto usado en cada request depende del default del servidor Ollama, que **no** es automáticamente el máximo soportado por el modelo.

Se confirmó vía `GET /api/show` que `qwen2.5:7b` (Ollama 0.32.14, corriendo localmente) soporta hasta 32.768 tokens de contexto y que su Modelfile no define `num_ctx`, por lo que el valor efectivo en runtime queda en manos del default del servidor (que en distintas versiones de Ollama ha sido 2048 o 4096, no 32768). El prompt de sistema actual (`prompts.py`) por sí solo ronda ~700–800 tokens en español; sumado a 4 chunks de contexto más la pregunta, el total es ajustado pero probablemente por debajo de 2048 en el estado actual. El riesgo crece si el Hallazgo 1 se corrige y los chunks de precio pasan a incluir consistentemente más contexto (o si se implementa la fusión de documentos del Hallazgo 2), acercándose más al límite de un default conservador.

**No se pudo confirmar en vivo:** al intentar cargar `qwen2.5:7b` durante esta auditoría (`POST /api/generate`), Ollama devolvió `"llama-server reported out-of-memory during startup"` — un problema de recursos de la máquina en ese momento, no necesariamente relacionado con el código del pipeline. No se insistió más allá de un intento porque no es el foco de esta auditoría y el hallazgo dominante (chunking) no depende de esto.

**Recomendación de bajo riesgo, independiente de la validación:** fijar `num_ctx` explícitamente (p. ej. `4096`) en la llamada a `ChatOllama` es un cambio de una línea, sin efectos secundarios negativos posibles (nunca *reduce* la capacidad efectiva frente al default desconocido, y da margen frente a los cambios sugeridos en el Hallazgo 1/2).

**Esfuerzo:** bajo. **Impacto:** medio, marcado como **pendiente de validar con confirmación en vivo** (idealmente comparando longitud de contexto real construido vs. `num_ctx` configurado, en cuanto Ollama pueda cargar el modelo de nuevo).

---

### Hallazgo 6 — Prompt: orden de instrucciones sobre precios y falta de instrucción sobre las etiquetas `[Fuente N: ...]`

Se revisó `prompts.py` completo, más allá del fix de alucinación ya aplicado. Dos observaciones:

**a) Orden de las dos instrucciones sobre precios.** El prompt presenta primero una instrucción más permisiva ("Si encuentras un precio o rango relacionado con la pregunta, compártelo...", líneas 12-16) y varias líneas después la regla estricta contra estimar por analogía (líneas 19-39, con la palabra "PROHIBIDO" en mayúsculas y ejemplos). No son contradictorias en contenido — la segunda aclara y acota a la primera — pero **sí están separadas y en el orden "regla suelta → regla estricta"**, lo cual, en un modelo de 7B cuantizado (Q4_K_M), es una estructura más propensa a que la instrucción más temprana domine la respuesta en casos límite que si estuvieran consolidadas en un solo bloque con la regla estricta primero. No se puede confirmar el efecto en las respuestas reales sin correr generación (Ollama no disponible durante la auditoría — ver Hallazgo 5), así que esto es una observación estructural, no un hallazgo confirmado con ejemplos de fallo.

**b) Sin instrucción sobre las etiquetas de fuente.** `rag_pipeline.py:30-35` (`formatear_contexto`) antepone a cada chunk un encabezado literal `"[Fuente N: nombre_archivo.txt]"` antes de pasarlo al LLM dentro de `{contexto}`. El prompt de sistema nunca le dice al modelo qué hacer con esos encabezados — no hay una línea tipo "no menciones nombres de archivo ni etiquetas de fuente en tu respuesta al cliente". Es plausible (no confirmado) que el modelo, sobre todo en casos de contexto ambiguo o mezclado, replique o parafrasee esas etiquetas en la respuesta, lo cual sería visible para el cliente y dañaría la métrica de `answer_relevancy` — que de hecho **bajó** levemente (35.2%→33.5%) tras la mejora de recuperación híbrida, un movimiento en la dirección contraria a lo esperado y que no tiene una explicación confirmada en este documento. Vale la pena revisar transcripciones reales de respuestas (o correr un smoke test con `--smoke` en `evaluar_chatbot.py`) para confirmar o descartar esta hipótesis en cuanto Ollama esté disponible.

**Esfuerzo:** bajo para ambos (reordenar/consolidar texto; agregar una línea de instrucción). **Impacto:** medio, con (a) de confianza baja/estructural y (b) marcado explícitamente como **hipótesis pendiente de validar con muestras reales de respuestas**.

---

### Hallazgo 7 — Otros hallazgos menores

**a) Doble recuperación vectorial por mensaje (rendimiento, no calidad).** `ChatbotRAG.consultar()` (`rag_pipeline.py:78-86`) llama explícitamente a `self._recuperar_documentos(pregunta)` para armar `fuentes`/`fragmentos`, y **por separado** invoca `self.cadena.invoke(pregunta)`, cuya cadena interna (`_construir_cadena`, línea 39) vuelve a llamar a `self._recuperar_documentos` vía `RunnableLambda`. Cada mensaje de un cliente dispara la búsqueda híbrida (hasta 2 consultas × embeddings + similarity search) **dos veces completas**, sin que el primer resultado se reutilice. No afecta la calidad de la respuesta (el resultado es determinístico, así que ambas llamadas devuelven lo mismo), pero duplica el costo de cómputo y la latencia por mensaje. Esfuerzo bajo (pasar los documentos ya recuperados a la cadena en vez de dejar que la cadena los vuelva a pedir); impacto en costo/latencia, no en las métricas RAGAS.

**b) Dependencias deprecadas.** `embeddings.py` y `vector_store.py` importan `HuggingFaceEmbeddings` y `Chroma` desde `langchain_community`, que LangChain marca como deprecadas desde 0.2.2/0.2.9 y programadas para removerse en 1.0 (warnings confirmados en vivo durante esta auditoría). No es un bug funcional hoy, pero es deuda técnica que romperá el pipeline en una futura actualización de dependencias si no se migra a `langchain-huggingface`/`langchain-chroma`. Esfuerzo bajo, impacto bajo hoy / alto si se posterga demasiado.

**c) Falso positivo descartado — `N_CONTEXTS` en `evaluar_chatbot.py`.** El script de evaluación define una constante `N_CONTEXTS = 3` (línea 56) que sugiere que RAGAS podría estar midiendo con `k=3` en vez del `k=4` real de producción. Se verificó que esa constante **no se usa en ningún lado del archivo** — la obtención de contextos (`obtener_respuesta_y_contextos`, líneas 112-146) llama a `rag._recuperar_documentos(pregunta)`, el método real de producción, que sí aplica `NUM_DOCUMENTOS=4`. Los números de RAGAS reportados reflejan fielmente el pipeline desplegado; `N_CONTEXTS` es código muerto / comentario desactualizado, no un problema metodológico. Vale la pena borrar la constante para evitar confusión futura, pero no invalida ninguna métrica ya medida.

---

## 3. Tabla de recomendaciones priorizadas

| # | Recomendación | Esfuerzo | Impacto | Depende de |
|---|---|---|---|---|
| 1 | Re-chunkear `04_Precios_Remodelacion_y_Construccion_P8.txt` respetando límites de "Servicio N" (y confirmar/aplicar lo mismo en `06_Servicios_Construccion` si el conteo lo justifica) | Bajo | **Alto** (medido: 67%→93%) | — |
| 2 | Fijar `num_ctx` explícito en `ChatOllama` (p. ej. 4096) | Bajo | Medio (pendiente confirmar en vivo) | — |
| 3 | Agregar instrucción al prompt: no mencionar nombres de archivo/etiquetas `[Fuente N]` en la respuesta | Bajo | Medio (hipótesis, pendiente validar con muestras reales) | — |
| 4 | Eliminar la doble recuperación vectorial en `consultar()` | Bajo | Medio (costo/latencia, no calidad) | — |
| 5 | Reordenar/consolidar las dos instrucciones de precio en el prompt (regla estricta antes o junto a la regla general) | Bajo | Bajo-medio | — |
| 6 | Borrar la constante muerta `N_CONTEXTS` en `evaluar_chatbot.py` | Bajo | Bajo (higiene de código) | — |
| 7 | Re-correr RAGAS completo tras aplicar #1 (y opcionalmente #2, #3) | Medio (~2h) | Valida todo lo anterior | 1 |
| 8 | Re-probar filtro de metadatos (pregunta de precio → restringir a `04_Precios`) con `k=4` y lógica híbrida ya sobre el chunking corregido | Bajo | Incierto — condicionado a #1 | 1 |
| 9 | Migrar imports deprecados (`langchain_community` → `langchain-huggingface`/`langchain-chroma`) | Bajo | Bajo hoy / alto si se posterga | — |
| 10 | Fusionar `04_Precios` con `07_Servicios`/`06_Servicios` por servicio (descripción + precio en un chunk) | Alto | Incierto, probablemente marginal después de #1 | 1, 7 |
| 11 | Probar modelo de embeddings alternativo (`mpnet-base-v2` o `multilingual-e5-base`) | Medio | Incierto, pendiente de validar | 1, 7 |
| — | MMR como estrategia de recuperación | — | **No recomendado** (probado, rindió peor: 40% vs 67% actual) | — |

---

## 4. Lo que NO recomiendo tocar

- **La lógica del retriever híbrido actual** (`_recuperar_documentos`, dos consultas + dedup por menor score). Ya está documentada con su propia medición previa (14/20 vs 9/20 al reemplazar la consulta original), y mis propias pruebas confirman que sigue siendo mejor que MMR y que un filtro de metadatos naive *en el estado actual del chunking*. No cambiar esta pieza hasta que el Hallazgo 1 esté resuelto y remedido.
- **El contenido/lógica de la regla anti-alucinación de precios** ("¿aparece la cifra escrita tal cual en el contexto?"). El razonamiento es correcto y ya fue validado cualitativamente. Solo su *posición* dentro del prompt es cuestionable (Hallazgo 6a), no su contenido — no reescribir la regla en sí.
- **`temperature=0.0`.** Correcto para este caso de uso (precisión sobre creatividad/variedad). No tocar.
- **`normalize_embeddings=True`** en `embeddings.py`. Consistente entre indexación y consulta, sin bug de métrica de distancia (Chroma usa L2 sobre vectores normalizados, equivalente monótono a similitud coseno). No tocar.
- **El chunking de `07_Servicios_Remodelacion_P8.txt`** con el splitter actual. Solo 2/36 chunks (6%) mezclan servicios — el texto descriptivo por servicio ya es naturalmente lo bastante largo para llenar la ventana de 800 caracteres con un solo tema. No necesita el mismo tratamiento que `04_Precios...txt`. (No verificado con el mismo detalle en `06_Servicios_Construccion`, pero por estructura visual similar es razonable extender esta misma conclusión — confirmarlo es trabajo de bajo esfuerzo si se quiere cerrar el punto con certeza.)

---

## 5. Pendientes de validar (requieren correr algo costoso o con Ollama disponible)

- Confirmar `num_ctx` efectivo en runtime y si el contexto actual se acerca a un límite silencioso (Hallazgo 5) — Ollama falló con OOM al intentar cargarlo durante esta auditoría.
- Confirmar o descartar la fuga de etiquetas `[Fuente N: archivo.txt]` en respuestas reales al cliente (Hallazgo 6b) — requiere generación real, no solo lectura de código.
- Medir el efecto real de la mejora de chunking (Hallazgo 1) con el pipeline de RAGAS completo (no solo el proxy de "chunk exacto recuperado" usado en esta auditoría) — la caída de 35.2%→33.5% en `answer_relevancy` tras la mejora de recuperación híbrida tampoco tiene explicación confirmada; vale la pena revisarla en la misma corrida.
- Probar alternativas de embeddings (Hallazgo 4) — no evaluado empíricamente en esta sesión.
