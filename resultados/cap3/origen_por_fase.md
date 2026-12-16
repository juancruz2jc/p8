# Origen de las respuestas del asistente por fase de la conversación

**Periodo:** pruebas con usuarios del 10 al 12 de diciembre de 2026, hora de Colombia (de 2026-12-10 05:00 a 2026-12-13 05:00 UTC).

**Fuente:** una copia de solo lectura de la base `db.piloto.corrida1.sqlite3`.

**Alcance:**
- Se excluyen las sesiones de prueba automatizada 2194, 2195, 2196 y 2197.
- Quedan 45 sesiones. Tres de ellas (2208, 2209 y 2218) no tienen ningún mensaje del cliente.
- Se analizan **571 respuestas del asistente** en **42 conversaciones**.
- Una «respuesta» es cada mensaje del asistente que contesta un mensaje del cliente. El cliente puede haber escrito texto o pulsado un botón.

## 1. Cómo se asigna la fase

**De dónde sale la fase.** La base no guarda el modo del conductor en cada turno: solo queda el estado final de la sesión. Por eso la fase se reconstruye de la traza de la conversación, con tres marcas:
- el texto de autorización de datos en la respuesta anterior;
- la respuesta del cliente a esa autorización;
- la fecha de creación de la solicitud (`ProjectInquiry.fecha_creacion`).

**Cómo se verifica.** El campo `campo_dato` sirve de control: lo graba el sistema en el mensaje del cliente con el paso de datos que estaba en curso. Los 180 mensajes que lo tienen caen todos en la fase de toma de datos.

Reglas de asignación, en este orden:

| Fase | Modo del conductor | Regla aplicada a cada turno |
|---|---|---|
| **Después del envío** | `solicitud_enviada` o `cerrada` | El mensaje del cliente es posterior a `fecha_creacion` de la solicitud de esa sesión. |
| **Toma de datos** | Paso de autorización y fase de datos: nombre, celular, correo, ubicación, municipio, zona, dirección, referencia, resumen y franja | Se cumple una de estas dos condiciones: <br>• la respuesta anterior del asistente pedía la autorización («¿Autorizas el tratamiento de tus datos personales…?»); <br>• el cliente ya la había aceptado y no ha vuelto atrás ni la ha rechazado. |
| **Conversación del proyecto** | `explorando` o `recogiendo_solicitud`, antes de autorizar | Todos los demás turnos. Incluye los que siguen a un «Volver» o a un «No acepto» en la autorización. |

Evidencia en el código:
- **Modos del conductor:** `apps/chatbot/engine/conductor_modos.py:19-23`.
- **Fase de datos:** en ella el modelo solo puede responder; el paso lo retoman las reglas (`apps/chatbot/engine/conductor_config.py:46-55`).
- **Orden de la toma de datos:** `apps/chatbot/engine/conductor_config.py:63-64`.
- **Textos de autorización:**
  - el de la solicitud, en `apps/chatbot/engine/rules/conversation_manager.py:352-358`;
  - el de «hablar con una persona», que usa la misma pregunta, en `conversation_manager.py:359-363`.
- **Respuesta al rechazo:** `conversation_manager.py:2974-2994`.
- **Grabación de `campo_dato`:**
  - el paso en curso al empezar el turno se lee en `apps/chatbot/views.py:301` y se graba en `views.py:433-438`;
  - el cálculo está en `apps/chatbot/tablero.py:164-177`;
  - la etiqueta del paso sale de `apps/chatbot/engine/router.py:208-228`.
- **Fecha de creación de la solicitud:** `apps/portal/models.py:228`.

**Por qué no se usa el estado final.** Si el cliente vuelve atrás desde la toma de datos, el estado final pierde la fecha de autorización. Pasó en la sesión 2224: aceptó, dio el nombre, volvió dos veces y no aceptó.

### Qué significa cada origen

**Origen.** Es el campo `ChatMessage.origen` (`apps/chatbot/models.py:154-161`), que se graba al guardar la respuesta (`apps/chatbot/views.py:428-430`).
- **Modelo en la nube:** `llm_nube`. En el periodo no hubo respuestas del modelo local.
- **Reglas:** `reglas` y `validador`.
- **Respaldo:** `respaldo`.

**Ojo con «modelo en la nube».** El origen se marca en cuanto el modelo contesta (`apps/chatbot/engine/conductor_modelo.py:426`), antes de que el validador revise el texto. Por eso «modelo en la nube» quiere decir que el modelo fue consultado y respondió en ese turno. No garantiza que su texto sea el que vio el cliente: si el validador lo descarta sin reintento, la respuesta la escriben las reglas y el origen sigue siendo `llm_nube` (`apps/chatbot/engine/conductor.py:505-510`). La sección 3 separa los dos casos.

**Latencia.** Es `duracion_ms`: el tiempo del turno completo en el servidor, desde que llega el mensaje hasta que la respuesta está lista (`apps/chatbot/views.py:319` y `358`). El p95 se calcula por rango más cercano.

## 2. Origen y latencia por fase

| Fase | Respuestas | Modelo en la nube | Reglas | Respaldo |
|---|---:|---:|---:|---:|
| Conversación del proyecto | 200 | 113 (56,5 %) | 86 (43,0 %) | 1 (0,5 %) |
| Toma de datos | 312 | 4 (1,3 %) | 308 (98,7 %) | 0 (0 %) |
| Después del envío | 59 | 2 (3,4 %) | 50 (84,7 %) | 7 (11,9 %) |
| **Total** | **571** | **119 (20,8 %)** | **444 (77,8 %)** | **8 (1,4 %)** |

En la conversación del proyecto, 162 de las 200 respuestas contestan texto libre; las otras 38 contestan un botón. El modelo atendió 113 de esas 162 (70 %).

Latencia en milisegundos, mediana / p95:

| Fase | Modelo en la nube | Reglas | Respaldo |
|---|---:|---:|---:|
| Conversación del proyecto | 1.343 / 2.343 | 62,5 / 546 | 1.202 / 1.202 (n = 1) |
| Toma de datos | 1.109,5 / 1.264 (n = 4) | 46 / 140 | — |
| Después del envío | 1.054,5 / 1.156 (n = 2) | 46 / 171 | 2.139 / 2.484 (n = 7) |
| **Total** | **1.297 / 2.343** | **46 / 235** | **1.967,5 / 2.484** |

**Las 7 respuestas de respaldo después del envío** llevan el motivo `excepcion:nube:entendimiento`. En esos turnos la consulta de comprensión al modelo falló y respondió el texto de respaldo.

## 3. Respuestas del modelo que descartó el validador

**De dónde salen los descartes.** Cada salida del modelo pasa por el validador (`apps/chatbot/engine/conductor_validador.py`, función `validar`). Hay un solo reintento, que no se hace con ciertos motivos (`apps/chatbot/engine/conductor.py:490-530`). Los descartes se reconstruyen con dos fuentes:
- **Salidas por turno:** las llamadas al modelo que terminaron bien (`llamadas_modelo`, tarea `conductor`, resultado `ok`).
- **Motivos de rechazo:** se guardan en el estado de la sesión con el número de turno y si afectaron la respuesta o una actualización de datos (`apps/chatbot/engine/conductor.py:439-453`; el contador de turnos está en `conductor.py:2750`).
  - El turno *t* del estado corresponde al mensaje *t* + 1 del cliente; esa correspondencia se comprobó contra `motivo_descarte`.
  - El estado guarda como máximo 30 rechazos por sesión, y ninguna sesión llegó a ese tope.

**Cómo se cuentan.**
- Si un turno tuvo una sola salida y un rechazo de la respuesta, se cuenta 1 descartada y la respuesta la escribieron las reglas.
- Si tuvo dos salidas, la primera se descartó siempre. La segunda también si su motivo no admite reintento o si el motivo se repite.

| Fase | Salidas del modelo | Textos descartados | Turnos con descarte | Texto del modelo mostrado al cliente |
|---|---:|---:|---:|---:|
| Conversación del proyecto | 122 | **39 (32 %)** | 34 | 84 de 113 respuestas con origen modelo |
| Toma de datos | 4 | **0** | 0 | 4 de 4 |
| Después del envío | 0 registradas | **0** | 0 | 0 de 2 verificables (ver la nota de abajo) |
| **Total** | **126** | **39 (31 %)** | **34** | **88 de 119** |

**Las 34 jugadas de descarte de la conversación del proyecto se reparten así:**

| Caso | Turnos | Textos descartados | Quién escribió la respuesta final |
|---|---:|---:|---|
| Una sola salida, rechazada sin reintento | 22 | 22 | Las reglas |
| Dos salidas, la primera rechazada | 7 | 7 | La segunda salida del modelo |
| Dos salidas, ambas rechazadas | 5 | 10 | Las reglas o la frase de seguridad |

- El motivo más frecuente de rechazo sin reintento fue pedir metros lineales, en 15 de esos 22 turnos.
- **Ajustes de datos:** además de los textos descartados, el validador rechazó 13 actualizaciones de datos propuestas por el modelo sin tocar su texto (por ejemplo, una medida sin evidencia en el mensaje) y aplicó 17 normalizaciones (saludo a mitad de conversación, tuteo, acción normalizada). Esas respuestas sí se mostraron.
- **Llamadas fallidas:** en la conversación del proyecto hubo 13 llamadas rechazadas por el cupo de tokens por minuto del proveedor. No son salidas del modelo.
- **Duda segura:** hubo 2 salidas de la tarea «duda segura», que no pasa por este validador.
- **Turnos sin llamada registrada:** 4 respuestas con origen modelo (2 en la conversación del proyecto y 2 después del envío) no tienen ninguna llamada registrada en `llamadas_modelo`. El origen de su texto es **NO ENCONTRADO**.

## 4. Turnos por conversación

| Medida | Conversaciones | Mediana | Rango |
|---|---:|---:|---:|
| Turnos de la conversación del proyecto (todas) | 42 | 4 | 1 – 21 |
| Turnos de la toma de datos (las que respondieron a la autorización) | 30 | 11 | 1 – 20 |
| Turnos de la conversación del proyecto (las que enviaron solicitud) | 24 | 4,5 | 1 – 15 |
| Turnos de la toma de datos (las que enviaron solicitud) | 24 | 11 | 9 – 20 |
| Turnos después del envío | 24 | 2 | 1 – 9 |

- **Entradas a la toma de datos:** 30 de las 42 conversaciones llegaron a la autorización y la respondieron, y 24 enviaron la solicitud.
  - Las 6 que no la enviaron:
    - 3 rechazaron la autorización (2224, 2227 y 2201). La 2201 lo hizo en el camino de «hablar con una persona», que usa la misma pregunta.
    - 1 aceptó, volvió atrás y quedó en la autorización (2235).
    - 2 abandonaron en el nombre o en el celular (2192 y 2225).
- **Uso del modelo:** respondió al menos una vez en **36 de 42 conversaciones (86 %)**: en 33 durante la conversación del proyecto, en 2 durante la toma de datos y en 2 después del envío.
  - Contando solo las conversaciones en las que el cliente vio al menos un texto del modelo que pasó el validador, son **31 de 42 (74 %)**.

## 5. Conclusiones

- **Conversación del proyecto.** El modelo en la nube atiende el 56,5 % de las respuestas y el 70 % de las de texto libre, con una mediana de 1,3 s. El validador descarta el 32 % de sus salidas; en esos casos responden las reglas o una segunda salida.
- **Toma de datos.** La conducen las reglas: el 98,7 % de las respuestas, con una mediana de 46 ms. El modelo intervino solo 4 veces y ninguna fue descartada.
- **Después del envío.** Predominan las reglas (84,7 %). Aquí se concentra el respaldo: 7 de las 8 respuestas de respaldo del periodo, por fallos de la consulta de comprensión al modelo.
- **Por conversación.** Típicamente hay 4 turnos de conversación del proyecto y 11 de toma de datos. El modelo participa en el 86 % de las conversaciones.
