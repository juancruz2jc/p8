# Batería de caminos del modo conductor: resumen de resultados

**Fecha de ejecución:** 13 de diciembre de 2026.

**Batería:** `tests/guiones/caminos/escenarios.py`.
- 196 caminos, 803 mensajes escritos. Al expandir los marcadores de datos de contacto y de visita quedan **1170 turnos** por corrida.
- Cada camino trae sus afirmaciones de cada turno y una verificación final de espera.

**Matriz de referencia:** `docs/matriz_caminos.md`. Cita 63 de los caminos de la batería.

**Archivos de resultados** (carpeta `resultados/cap3/caminos/`):

| Corrida | Archivos |
|---|---|
| Con modelo en la nube (operación) | `caminos_nube_20261213_093632.csv` y `.md` |
| Sin modelo: nube caída | `caminos_nube_caida_20261213_091635.csv` y `.md` |
| Sin modelo: solo reglas | `caminos_reglas_20261213_092128.csv` y `.md` |

## 1. Condiciones de la prueba

### Ejecución
- Se usó el comando `probar_caminos` (`apps/chatbot/management/commands/probar_caminos.py`):
  - con `LLM_MODO=conductor`;
  - con los límites del chatbot elevados para la prueba (`CHATBOT_LIMITE_*`).
- Cada camino corre en una transacción que se deshace al terminar. Así, ningún camino hereda el estado de otro.
- **Base de datos:** SQLite en memoria, recién migrada. No se tocó la base del piloto.
- **Seguridad:** los topes por IP y por día se elevaron a 100 000 para que la batería no se cortara por ellos. El resto de la configuración del chatbot es la del piloto.

### Proveedor y modelos (corrida con modelo)
- Variables del piloto (`operacion/start_piloto.ps1`): proveedor `nube` (Groq), `LLM_RESPALDO_LOCAL=0` y plazo de 8 s por turno.
- **Cadena de modelos configurada:** `openai/gpt-oss-20b` → `qwen/qwen3.8-27b` → `openai/gpt-oss-120b`.
- **Modelo que respondió:** solo `openai/gpt-oss-20b`, en los 148 turnos con llamada. Nunca hizo falta pasar al siguiente de la cadena.
- Entre turnos con modelo se dejó una pausa de unos 26 s, para respetar el cupo de tokens por minuto.
- **Duración:** la corrida duró unos 65 minutos (09:36 a 10:41).

### Corridas sin modelo
Se hicieron dos, porque «sin modelo» puede significar dos cosas distintas:

| Corrida | Cómo se hizo | Qué representa |
|---|---|---|
| **Nube caída** | Mismo modo conductor, con el proveedor de nube **sin clave**. Cada llamada falla antes de salir a la red y el turno lo responde el respaldo de reglas. | El servicio funcionando cuando el modelo no está disponible. **Es la comparación directa con la corrida en la nube.** |
| **Solo reglas** | El conductor queda apagado del todo. Ningún turno pasa por el conductor: solo reglas. | Cómo responde el motor de reglas solo. |

La batería se escribió para el modo conductor: el orden de los datos y los textos esperados son los de ese flujo. Por eso la corrida de solo reglas no mide errores de las reglas. Mide **cuánto del comportamiento esperado depende del conductor**.

### Tokens
- Es una estimación: caracteres enviados al modelo del conductor (sistema + usuario) más los recibidos, divididos entre 3,5.
  - Fórmula: `apps/chatbot/engine/entendimiento_modelo.py:132` y `:361-362`.
  - Columna `tokens_estimados`: `probar_caminos.py:23-26`.
- No cuenta otros modelos.

## 2. Resultado global

Un camino se aprueba si cumple **todas** sus afirmaciones: las de cada turno y la final. El intervalo de confianza es de Wilson al 95 %.

| Corrida | Aprobados / total | % | IC 95 % (Wilson) |
|---|---|---|---|
| **Nube (operación)** | **191 / 196** | **97,4 %** | **94,2 % – 98,9 %** |
| Nube caída (respaldo de reglas) | 169 / 196 | 86,2 % | 80,7 % – 90,4 % |
| Solo reglas, sin conductor | 38 / 196 | 19,4 % | 14,5 % – 25,5 % |

**Caminos citados en la matriz** (63):

| Corrida | Aprobados |
|---|---|
| Nube | 62 (falla c64) |
| Nube caída | 62 (falla c73) |
| Solo reglas | 22 |

## 3. Resultados por estado de la conversación

El estado de cada camino se dedujo de hasta dónde llega su guion:
- **explorando:** sin datos de contacto.
- **recogiendo la solicitud:** entra a pedir datos, desde el consentimiento.
- **solicitud enviada:** se envía la solicitud o se agenda la visita.
- **cerrada:** después del envío hay una despedida.

| Estado | Caminos | Nube | Nube caída | Solo reglas |
|---|---|---|---|---|
| Explorando | 124 | 119 (96,0 %; IC 90,9–98,3) | 102 (82,3 %; IC 74,6–88,0) | 22 (17,7 %; IC 12,0–25,4) |
| Recogiendo la solicitud | 21 | 21 (100 %; IC 84,5–100) | 21 (100 %; IC 84,5–100) | 7 (33,3 %; IC 17,2–54,6) |
| Solicitud enviada | 38 | 38 (100 %; IC 90,8–100) | 33 (86,8 %; IC 72,7–94,2) | 7 (18,4 %; IC 9,2–33,4) |
| Cerrada | 13 | 13 (100 %; IC 77,2–100) | 13 (100 %; IC 77,2–100) | 2 (15,4 %; IC 4,3–42,2) |

Los 5 caminos que fallan con el modelo en la nube están todos en «explorando», es decir, en la parte abierta de la conversación. Los tramos guiados (datos, envío y cierre) pasan completos.

## 4. Resultados por estado y tema de la matriz (corrida en la nube)

Solo se incluyen los caminos que `docs/matriz_caminos.md` cita en cada celda. Un camino puede aparecer en más de una celda.

| Estado de la matriz | Tema | Caminos | Aprobados | Fallidos |
|---|---|---|---|---|
| Explorando | Agregar servicio | 7 | 7 | — |
| Explorando | Cambiar un dato | 2 | 2 | — |
| Explorando | Fuera de alcance | 1 | 1 | — |
| Explorando | Preguntar precio | 11 | 11 | — |
| Explorando | Quitar servicio | 1 | 1 | — |
| Explorando | Repetir el mismo mensaje | 1 | 1 | — |
| Explorando | Saludo | 1 | 1 | — |
| Explorando | «No sé la medida» | 2 | 2 | — |
| Explorando | «Sí, sigamos», «dale», «quiero cotizar» | 5 | 5 | — |
| Recogiendo la solicitud | Cambiar un dato | 1 | 1 | — |
| Recogiendo la solicitud | Consentimiento sin «Acepto / No acepto» | 1 | 1 | — |
| Recogiendo la solicitud | Despedida | 1 | 1 | — |
| Recogiendo la solicitud | Fuera de alcance | 1 | 1 | — |
| Recogiendo la solicitud | Negarse al consentimiento | 1 | 1 | — |
| Recogiendo la solicitud | Pedir persona | 1 | 1 | — |
| Recogiendo la solicitud | Preguntar precio | 1 | 1 | — |
| Recogiendo la solicitud | Repetir el mismo mensaje | 1 | 1 | — |
| Recogiendo la solicitud | Respuesta sin la pregunta del paso | 1 | 1 | — |
| Recogiendo la solicitud | Resumen con área por medir | 3 | 3 | — |
| Recogiendo la solicitud | Saludo | 1 | 1 | — |
| Recogiendo la solicitud | Sin teléfono o correo | 2 | 2 | — |
| Contacto con persona | Agregar servicio | 1 | 1 | — |
| Contacto con persona | Cambiar un dato | 1 | 1 | — |
| Contacto con persona | Fuera de alcance | 1 | 1 | — |
| Contacto con persona | Negarse al consentimiento | 1 | 1 | — |
| Contacto con persona | Preguntar precio | 1 | 0 | c64 |
| Contacto con persona | Repetir el mismo mensaje | 1 | 1 | — |
| Contacto con persona | Saludo | 1 | 1 | — |
| Contacto con persona | Sin teléfono o correo | 1 | 1 | — |
| Solicitud enviada | Agregar servicio | 1 | 1 | — |
| Solicitud enviada | Cambiar un dato (personal o visita) | 2 | 2 | — |
| Solicitud enviada | Comentario | 1 | 1 | — |
| Solicitud enviada | Despedida | 1 | 1 | — |
| Solicitud enviada | Fuera de alcance | 1 | 1 | — |
| Solicitud enviada | Pedir persona | 1 | 1 | — |
| Solicitud enviada | Preguntar precio | 2 | 2 | — |
| Solicitud enviada | Repetir el mismo mensaje | 1 | 1 | — |
| Solicitud enviada | Saludo | 1 | 1 | — |
| Cerrada | Agregar servicio | 1 | 1 | — |
| Cerrada | Cambiar un dato | 1 | 1 | — |
| Cerrada | Despedida o gracias | 1 | 1 | — |
| Cerrada | Fuera de alcance | 2 | 2 | — |
| Cerrada | Pedir persona | 1 | 1 | — |
| Cerrada | Preguntar precio | 1 | 1 | — |
| Cerrada | Repetir el mismo mensaje | 1 | 1 | — |
| Cerrada | Saludo | 1 | 1 | — |
| Cerrada | «Nueva» | 2 | 2 | — |

**Resumen por tema** (sumando todos los estados, corrida en la nube):

| Tema | Aprobados / caminos |
|---|---|
| Preguntar precio | 15 / 16 |
| Agregar servicio | 10 / 10 |
| Cambiar un dato | 7 / 7 |
| Fuera de alcance | 6 / 6 |
| Saludo | 5 / 5 |
| Repetir el mismo mensaje | 5 / 5 |
| Pedir persona | 3 / 3 |
| Despedida | 3 / 3 |
| Negarse al consentimiento | 2 / 2 |
| Sin teléfono o correo | 3 / 3 |

Los demás temas de la tabla anterior aparecen en un solo estado y pasan todos.

## 5. Origen de las respuestas, latencia y tokens

La latencia es el tiempo de cada turno, medido de punta a punta dentro del proceso. El p95 se calculó por rango más cercano.

### Nube (operación)

| Origen | Turnos | % | Mediana | p95 |
|---|---|---|---|---|
| Reglas | 1020 | 87,2 % | 78 ms | 250 ms |
| Modelo (`llm_nube`) | 150 | 12,8 % | 1828 ms | 2953 ms |
| Respaldo | 0 | 0 % | — | — |
| **Total** | **1170** | 100 % | **93 ms** | **1937 ms** |

**Llamadas y tokens**
- Hubo 148 turnos con llamada al modelo y 161 llamadas en total; algunos turnos necesitaron un segundo intento.
- Tokens estimados: **217 811**, unos 1470 por turno con modelo.

**Respuestas del modelo descartadas por el validador** (32 en total):
- Sin respuesta útil: 8.
- Medida sin evidencia: 8.
- Pide metros lineales: 7.
- Dato ya sabido: 3.
- Copia el ejemplo de la instrucción: 2.
- Una vez cada uno: promesa de proceso, saludo a mitad de conversación, tuteo corregido y respuesta sin anclaje.

Ningún turno de esta corrida terminó en respaldo.

### Nube caída

| Origen | Turnos | % | Mediana | p95 |
|---|---|---|---|---|
| Reglas | 1010 | 86,3 % | 93 ms | 297 ms |
| Respaldo | 160 | 13,7 % | 546 ms | 702 ms |
| **Total** | **1170** | 100 % | **109 ms** | **578 ms** |

- 163 turnos intentaron llamar al modelo, con 326 intentos. Ninguno salió a la red porque no había clave.
- Los 425 134 tokens «estimados» corresponden a esos intentos que no se enviaron, así que no representan consumo real.

### Solo reglas

| Origen | Turnos | % | Mediana | p95 |
|---|---|---|---|---|
| Reglas | 1108 | 94,7 % | 234 ms | 469 ms |
| Respaldo («sin dato») | 55 | 4,7 % | 235 ms | 422 ms |
| Validador | 7 | 0,6 % | 94 ms | 202 ms |
| **Total** | **1170** | 100 % | **234 ms** | **469 ms** |

No hubo llamadas al modelo: 0 tokens.

## 6. Caminos fallidos (corrida en la nube)

En los 5 casos la falla está en la verificación final del camino: el texto esperado no aparece en la respuesta del turno indicado.

| Camino | Turno | Texto del cliente | Esperado (debe contener) | Obtenido | Quién respondió |
|---|---|---|---|---|---|
| c55: medida suelta con dos trabajos; responde escribiendo el nombre | 3 | «es de la cerámica» | «anoté 30 m² para el enchape de cerámica» | «Si no tienes la medida, la tomamos en la visita técnica. ¿Seguimos con la cotización?» | Modelo (gpt-oss-20b) |
| c64: contacto; pregunta el precio de un trabajo | 2 | «cuanto cuesta pintar una casa?» | «visita técnica gratuita» | «El precio exacto se define en la visita técnica, donde el maestro mide y revisa el estado de las paredes.» | Modelo |
| c110: «Dame el WhatsApp de P8» | 2 | «Dame el WhatsApp de P8» | «Puedes escribirnos por WhatsApp o llamarnos al +57 312 319 8088.» | «Puedes escribirnos por WhatsApp o llamarnos al +57 312 **219** 8088.» | Reglas |
| c184: «¿hacen enchape?» y «sí» | 2 | «sí» | «mide» | «¿Cuántos metros cuadrados quieres enchapar?» | Modelo (gpt-oss-20b) |
| c193: «¿Trabajan en remodelaciones de baños?»; paquete completo o una parte | 2 | botón «Paquete completo» (`__paquete_completo__`) | «el paquete completo» | «Sí remodelamos baños completos: demolición, tubería, impermeabilización, enchape, aparatos, cielo raso y pintura; el alcance y el valor se definen en la visita…» | Modelo (gpt-oss-20b); ese turno registró un descarte por respuesta sin anclaje |

**Qué falló en cada caso**

- **c55: error de contenido.** El cliente aclara que los 30 m² eran de la cerámica, no de la pintura. El modelo no reasigna la medida y responde como si el cliente no la tuviera.
- **c64: falta una palabra.** La respuesta dice «visita técnica» pero omite «gratuita». La afirmación exige ese dato porque es un compromiso comercial.
- **c110: no es del chatbot.** La copia de trabajo cambió el número de WhatsApp por defecto a `+573122198088` (`config/settings/base.py:423`), pero el camino espera el número anterior (`tests/guiones/caminos/escenarios.py:732`). El piloto no define `WHATSAPP_NUMBER` en `operacion/start_piloto.ps1`, así que se usa ese valor por defecto. Es la misma causa de las 2 pruebas unitarias que fallan en `resultados/cap3/pruebas_unitarias.md`.
  - Si el número nuevo es el correcto, lo que hay que actualizar es la afirmación del camino, y la tasa sería 192/196 (98,0 %).
- **c184 y c193: redacción.** La respuesta va en la dirección esperada (pide la medida; describe el paquete completo), pero no usa la palabra que exige la afirmación («mide», «el paquete completo»).

### Comparación con las otras corridas

- **Nube caída:** de estos 5 caminos, c55, c110, c184 y c193 también fallan. c64 pasa porque el respaldo de reglas sí dice «visita técnica gratuita».
- **Lo que el modelo resuelve:** los otros 23 caminos que fallan con la nube caída pasan con el modelo. Son c54, c57, c73, c84–c89, c92, c93, c95, c98–c100, c102, c103, c105–c108, c120, c173 y c194, en su mayoría frases abiertas en «explorando». También está el tramo «solicitud enviada», que pasa de 33/38 a 38/38.
- **Solo reglas:** fallan 158 caminos. Las causas más frecuentes son:
  - «no hay solicitud»: 21;
  - «solicitud enviada = False»: 17;
  - medidas sin registrar.

  Esto confirma que el flujo que espera la batería es el del conductor.

## 7. Relación con la suite anterior (Botium)

La suite Botium **no se volvió a ejecutar**. Los datos son del reporte guardado `resultados_evaluacion/botium_resultados_v2.json`: 29 de octubre de 2026, 13:18–13:41 UTC, 111 conversaciones en `tests_botium/convos/`.

| | Suite Botium (anterior) | Batería de caminos: nube | Batería de caminos: nube caída |
|---|---|---|---|
| Casos | 111 conversaciones | 196 caminos (1170 turnos) | 196 caminos (1170 turnos) |
| Aprobados | 104 (93,7 %) | 191 (97,4 %) | 169 (86,2 %) |
| IC 95 % (Wilson) | 87,6 % – 96,9 % | 94,2 % – 98,9 % | 80,7 % – 90,4 % |
| Fallidos | 7 | 5 | 27 |

**Fallos de Botium por tema:**
- «información bloqueada»: 2 de 8 (TC63 y TC68);
- «consistencia anti-alucinación»: 5 de 5, la misma pregunta repetida cinco veces (TC83–TC87);
- los demás temas pasaron completos.

**Correspondencia aproximada por tema.** Los guiones no son los mismos, así que es solo orientativa:

| Tema en Botium | Resultado Botium | Tema en la matriz de caminos | Resultado caminos (nube) |
|---|---|---|---|
| offtopic | 3 / 3 | Fuera de alcance | 6 / 6 |
| bienvenida | 1 / 1 | Saludo | 5 / 5 |
| cotizacion | 3 / 3 | Preguntar precio | 15 / 16 |
| info (información bloqueada) | 6 / 8 | Sin tema equivalente en la matriz | — |
| consistencia | 0 / 5 | Sin tema equivalente; la batería no repite el mismo camino varias veces | — |

Los intervalos de Botium y de la corrida en la nube se solapan (87,6–96,9 % frente a 94,2–98,9 %). Con estos tamaños de muestra no se puede afirmar una diferencia significativa entre ambas suites. Además, miden cosas distintas: conjuntos de conversaciones distintos, y la batería de caminos agrega la verificación de la solicitud guardada y de la visita agendada.
