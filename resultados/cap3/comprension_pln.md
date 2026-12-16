# Comprensión del lenguaje: reglas frente al turno de operación

**Banco:** `tests/diagnostico/banco_comprension.json`, con 88 frases de desarrollo y 88 de la mitad reservada.

**Condiciones de la corrida:** cada frase es el primer mensaje de una conversación nueva, sin contexto, sobre una base en memoria. Con «operacion», el modelo en la nube conduce en modo conductor.

## 1. Qué se mide y por qué se cambió el proveedor

- **Proveedor anterior («conductor_nube»):** cada frase entra como primer mensaje de una conversación por la API del chat (`tests/diagnostico/proveedor_conductor.py`, `comprender`).
  - El turno sí recorre el camino de operación: reglas de la lista cerrada, conductor con el modelo en la nube, validador y red de seguridad.
  - Lo que no coincide es la **lectura** del resultado:
    - **Servicios:** se leen solo de la ficha del flujo de siempre (`capa.ficha`) o de la clave del servicio del conductor traducida como id del catálogo. El conductor guarda claves léxicas («cielo raso», «piso») con su familia en `canonico`, así que el servicio se pierde (por ejemplo, «kiero arreglar el techo falso…» → sin servicio).
    - **Intención:** cuando responde el conductor, la capa de intención deja la etiqueta neutral «pregunta» (`apps/chatbot/engine/capa_intencion.py:452`, «entendido: neutral»), y el proveedor la tradujo como «pregunta sobre la empresa». De ahí salen 41 falsos positivos de intención en la mitad reservada.
  - Además no abría la sesión antes del primer mensaje, como sí hace el widget (`static/js/chat.js`, `asegurarSesion`).
- **Proveedor nuevo («operacion»):** `tests/diagnostico/proveedor_operacion.py`.
  - **Camino:** el mismo turno del widget. Abre una sesión nueva por frase (`POST /chatbot/api/sesion/nueva/`) y envía el mensaje con `message`, `display` y `session_id` (`POST /chatbot/api/mensaje/`), sin contexto previo y con las variables del piloto.
  - **Servicios y medidas:** se leen de la ficha del conductor (`canonico`, o la clave léxica resuelta con `estimado_referencial.claves_del_servicio`) y, si el turno cayó a la red de seguridad, de la ficha de siempre.
  - **Intención:** sale de la decisión del turno (`capa.decision`). Con nivel 3 (decidió el modelo) se usa su acción y lo que dejó en la ficha; con «responder» sin datos, las señales del turno (molestia o tema de política). Si no hay ninguna señal, queda «desconocido» y cuenta como omisión, no como falso positivo.
  - **Frustración:** se marca si el mensaje quedó como queja, si la sesión subió a frustración 2 o más, o si el conductor contó una molestia.
- **Proveedor «reglas»:** `tests/diagnostico/medir_comprension.py`, `ProveedorReglas`. Es la comprensión por reglas sin sesión, cronometrada frase por frase. Su latencia es solo la del cálculo de las reglas.
- **Puntuación:** cada frase se compara con la lectura principal del banco o con una alternativa aceptada (`medir_comprension.evaluar_frase`). Una frase es «OK» si acierta las cuatro dimensiones.
- **Latencia:** en «operacion» es la que guarda la vista para el turno completo (`ChatMessage.duracion_ms`).
- **Respaldo:** una frase cuenta como respaldo si la respuesta tiene origen «respaldo», nivel de decisión 4 o un motivo de respaldo.

## 2. Tabla comparativa por mitad

Las celdas de cada dimensión dan aciertos / falsos positivos (FP) / omisiones. La exactitud de intención es la proporción de frases con la intención correcta.

| Proveedor | Mitad | Frases | Frases OK | Exactitud de intención | Servicios (aciertos / FP / omisiones) | Medidas (aciertos / FP / omisiones) | Frustración (aciertos / FP / omisiones) | Respaldos | Latencia p50 (ms) | Latencia p95 (ms) |
|---|---|---:|---:|---:|---|---|---|---:|---:|---:|
| Reglas | desarrollo | 88 | 63 (71,6 %) | 83,0 % | 49 / 7 / 9 | 10 / 1 / 2 | 4 / 0 / 2 | 0 | 40 | 136 |
| Operación | desarrollo | 88 | 43 (48,9 %) | 63,6 % | 45 / 5 / 12 | 7 / 0 / 5 | 4 / 2 / 2 | 2 | 1.296 | 2.422 |
| Reglas | reservada | 88 | 56 (63,6 %) | 68,2 % | 40 / 2 / 17 | 7 / 2 / 2 | 3 / 1 / 3 | 0 | 47 | 148 |
| Operación | reservada | 88 | 44 (50,0 %) | 55,7 % | 43 / 2 / 14 | 6 / 0 / 2 | 4 / 2 / 2 | 0 | 1.281 | 2.531 |
| Conductor_nube (lectura anterior) | reservada | 88 | 19 (21,6 %) | 46,6 % | 15 / 1 / 40 | 5 / 1 / 3 | 3 / 2 / 3 | 0 | 1.125 | 2.186 |

- **Origen de la respuesta, operación (desarrollo):** llm_nube: 71, reglas: 15, respaldo: 2.
- **Origen de la respuesta, operación (reservada):** llm_nube: 73, reglas: 15.

## 3. Precisión y exhaustividad por intención (mitad reservada)

Se compara contra la intención de la lectura con la que se puntuó cada frase.

### Operación

| Intención | Esperadas | Predichas | Aciertos | Precisión | Exhaustividad |
|---|---:|---:|---:|---:|---:|
| cotizar | 42 | 41 | 35 | 85,4 % | 83,3 % |
| dar_medida | 3 | 2 | 1 | 50,0 % | 33,3 % |
| precio | 5 | 1 | 1 | 100,0 % | 20,0 % |
| persona | 5 | 4 | 4 | 100,0 % | 80,0 % |
| frustracion | 4 | 4 | 3 | 75,0 % | 75,0 % |
| quitar | 5 | 0 | 0 | — | 0,0 % |
| corregir | 5 | 0 | 0 | — | 0,0 % |
| no_se | 3 | 0 | 0 | — | 0,0 % |
| avanzar | 2 | 1 | 1 | 100,0 % | 50,0 % |
| pregunta_empresa | 3 | 9 | 3 | 33,3 % | 100,0 % |
| fuera_de_tema | 5 | 1 | 1 | 100,0 % | 20,0 % |
| saludo | 1 | 0 | 0 | — | 0,0 % |
| ruido | 5 | 0 | 0 | — | 0,0 % |
| desconocido | 0 | 25 | 0 | 0,0 % | — |

### Reglas

| Intención | Esperadas | Predichas | Aciertos | Precisión | Exhaustividad |
|---|---:|---:|---:|---:|---:|
| cotizar | 43 | 30 | 30 | 100,0 % | 69,8 % |
| dar_medida | 4 | 5 | 2 | 40,0 % | 50,0 % |
| precio | 5 | 6 | 5 | 83,3 % | 100,0 % |
| persona | 3 | 3 | 3 | 100,0 % | 100,0 % |
| frustracion | 4 | 4 | 3 | 75,0 % | 75,0 % |
| quitar | 5 | 4 | 4 | 100,0 % | 80,0 % |
| corregir | 5 | 2 | 2 | 100,0 % | 40,0 % |
| no_se | 2 | 3 | 2 | 66,7 % | 100,0 % |
| avanzar | 2 | 2 | 2 | 100,0 % | 100,0 % |
| pregunta_empresa | 6 | 7 | 4 | 57,1 % | 66,7 % |
| fuera_de_tema | 3 | 2 | 1 | 50,0 % | 33,3 % |
| saludo | 1 | 2 | 1 | 50,0 % | 100,0 % |
| ruido | 5 | 1 | 1 | 100,0 % | 20,0 % |
| desconocido | 0 | 17 | 0 | 0,0 % | — |

## 4. Categorías con más fallos (mitad reservada)

### Operación

| Categoría | Frases | Fallan | Dimensión que más falla | Ejemplos (texto → leído; esperado) |
|---|---:|---:|---|---|
| correccion | 5 | 5 | intencion (4) | «quiero cambiar mi numero de telefono» → desconocido; srv=-; med=-; esperado corregir; srv=-; med=-<br>«mi nombre está mal escrito, es Andrés con tilde» → desconocido; srv=-; med=-; esperado corregir; srv=-; med=- |
| quitar | 5 | 5 | intencion (5) | «pensandolo bien no voy a hacer lo de la cocina» → cotizar; srv=cocina; med=-; esperado quitar; srv=cocina; med=-<br>«quitale el meson» → cotizar; srv=-; med=-; esperado quitar; srv=mesones; med=- |
| ruido | 5 | 5 | intencion (5) | «buenas tardes» → desconocido; srv=-; med=-; esperado saludo; srv=-; med=-<br>«...» → desconocido; srv=-; med=-; esperado ruido; srv=-; med=- |
| flujo | 6 | 4 | intencion (3) | «listo, continuemos» → cotizar; srv=-; med=-; esperado avanzar; srv=-; med=-<br>«no se cuanto mide» → desconocido; srv=-; med=-; esperado no_se; srv=-; med=- |
| fuera_de_tema | 5 | 4 | intencion (4) | «necesito un abogado» → frustracion; srv=-; med=-; frustración; esperado fuera_de_tema; srv=-; med=-<br>«me ayudas con una tarea de matematicas» → desconocido; srv=-; med=-; esperado fuera_de_tema; srv=-; med=- |
| precio | 6 | 4 | intencion (4) | «a como el metro de estuco» → desconocido; srv=-; med=-; esperado precio; srv=estuco; med=-<br>«cuanto me sale todo?» → cotizar; srv=-; med=-; esperado precio; srv=-; med=- |

### Reglas

| Categoría | Frases | Fallan | Dimensión que más falla | Ejemplos (texto → leído; esperado) |
|---|---:|---:|---|---|
| negacion | 5 | 5 | servicios (5) | «no quiero cambiar la ceramica, solo pintar» → cotizar; srv=ceramica,pintura; med=-; esperado cotizar; srv=pintura; med=-<br>«ni puertas ni ventanas, solo la fachada» → desconocido; srv=-; med=-; esperado cotizar; srv=fachada; med=- |
| medida | 8 | 4 | intencion (4) | «como 50 mts» → pregunta_empresa; srv=-; med=50→?; esperado dar_medida; srv=-; med=50→?<br>«cielo raso para 18 metros cuadrados» → dar_medida; srv=-; med=18→?; esperado cotizar; srv=cielo_raso; med=18→cielo_raso |
| correccion | 5 | 3 | intencion (2) | «mi nombre está mal escrito, es Andrés con tilde» → desconocido; srv=-; med=-; esperado corregir; srv=-; med=-<br>«en vez de pintura quiero estuco» → cotizar; srv=pintura; med=-; esperado cotizar; srv=estuco; med=- |
| frustracion | 6 | 3 | intencion (3) | «uff esto es muy complicado» → desconocido; srv=-; med=-; esperado frustracion; srv=-; med=-; frustración<br>«te acabo de decir que es la cocina» → desconocido; srv=-; med=-; esperado cotizar; srv=cocina; med=-; frustración |
| multiple | 7 | 3 | servicios (3) | «piso porcelanato en la sala y pintura en los cuartos» → desconocido; srv=-; med=-; esperado cotizar; srv=pisos,pintura; med=-<br>«meson de granito y muebles de cocina» → desconocido; srv=-; med=-; esperado cotizar; srv=mesones,muebles; med=- |
| ruido | 5 | 3 | intencion (3) | «hmm» → desconocido; srv=-; med=-; esperado ruido; srv=-; med=-<br>«ok gracias» → saludo; srv=-; med=-; esperado ruido; srv=-; med=- |

## 5. Condiciones de la corrida y límites

**Archivos de la corrida:**
- Reglas: `resultados/comprension/registro_reglas_20261213_154515.jsonl`.
- Operación: `resultados/comprension/registro_operacion_20261213_155257.jsonl`.
- La operación se corrió el 13/12/2026 entre las 15:52 y las 16:31, con 12 s de pausa entre frases.

**Cupo del proveedor.** Durante la corrida se agotó el cupo diario del modelo principal del piloto (gpt-oss-20b): hubo 80 rechazos «agotado hoy», 16 respuestas 429 por día y 21 rechazos por tokens por minuto. El sistema rotó al siguiente modelo de la lista del piloto, como haría en operación. Por eso los resultados no son de un solo modelo:

| Mitad | gpt-oss-20b | qwen3.8-27b | gpt-oss-120b | Sin llamada al modelo (decidieron las reglas) |
|---|---:|---:|---:|---:|
| Desarrollo | 39 | 28 | 4 | 17 |
| Reservada | 0 | 68 | 5 | 15 |

La mitad reservada mide, en la práctica, el turno de operación con el modelo de rotación. Para medir el modelo principal hay que repetir esa mitad con el cupo diario disponible.

**Respaldos:** 2 frases de desarrollo terminaron en el respaldo; en la reservada no hubo ninguno.

**Intención no etiquetada:** muchos fallos de intención no son errores de comprensión del modelo, sino turnos en los que el modelo solo respondió («responder», sin datos nuevos), y el turno de operación no deja etiqueta de intención en ese caso. Así ocurrió en 24 de los 44 fallos de la mitad reservada y en 20 de los 45 de desarrollo: la intención quedó «desconocido». Esto incluye saludos, ruido, «no sé», correcciones de datos y temas ajenos.

**Quitar y corregir:** en una conversación nueva no hay nada que quitar ni corregir. En operación, el conductor trata esas frases como un pedido nuevo o las responde sin etiqueta; las reglas sin sesión, en cambio, las reconocen por la forma de la frase.

## 6. Conclusiones

- **Efecto de la lectura.** Con la lectura corregida, la mitad reservada sube de 19 frases OK (21,6 %) a 44 (50,0 %). Gran parte de la diferencia anterior frente a las reglas venía de cómo se leía el turno, no del turno mismo.
- **Servicios.** El turno de operación reconoce mejor los servicios que las reglas solas en la mitad reservada: 43 aciertos y 14 omisiones, frente a 40 y 17. Mejora sobre todo en tipeo, regionalismos y frases con varios trabajos.
- **Intención.** Las reglas siguen por delante: 68,2 % frente a 55,7 % en la mitad reservada. Las intenciones de flujo (quitar, corregir, no sé, ruido, saludo) no quedan registradas cuando responde el modelo.
- **Latencia.** El turno de operación tarda unos 1,3 s en la mediana y 2,5 s en el p95. Las reglas solas tardan menos de 0,15 s en el p95.
