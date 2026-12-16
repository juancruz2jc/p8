# Perfilamiento, calificación de prospectos y gestión de solicitudes: pruebas con usuarios del 10 al 12 de diciembre de 2026

## 1. Fuente y método

- **Datos.** Se usó la base de datos del piloto de esta corrida de pruebas con usuarios, `db.piloto.sqlite3`, que al cerrar la corrida quedó guardada como `db.piloto.corrida1.sqlite3`. La base del piloto se reinició el 13 de diciembre. Se trabajó sobre una copia en una carpeta temporal fuera del repositorio, abierta solo en lectura (`?mode=ro`). No se modificó ningún dato ni código.
- **Corte de la copia.** El último mensaje registrado es del 13/12/2026 a las 12:10 (hora de Colombia). Los tiempos de gestión se midieron hasta ese corte.
- **Periodo.** Del 10/12/2026 00:00 al 12/12/2026 23:59, hora de Colombia (America/Bogota). En la base, que guarda las horas en UTC, corresponde al intervalo del 10/12 05:00 al 13/12 05:00. Las conversaciones del 13/12 (sesiones 2238 a 2241) quedan fuera.
- **Cálculo.** El embudo, el abandono por paso, los orígenes de las respuestas y las quejas se calcularon con las funciones del tablero de `apps/chatbot/tablero.py`, ejecutadas sobre la copia:
  - `conversaciones()`, `tiene_idea()`, `tiene_datos()` y `embudo()` (líneas 183-230);
  - `abandono_por_paso()` (línea 232);
  - `origenes()` (línea 262);
  - `mensajes_queja()` y `quejas()` (líneas 340-377).

  Para quitar las conversaciones excluidas se les pasó la lista de sesiones ya filtrada. Donde la función filtra por fecha (orígenes y quejas), se aplicó el mismo filtro del tablero y se quitaron esas sesiones.
- **Privacidad.** El informe no incluye nombres, teléfonos, correos ni direcciones. Las sesiones y solicitudes se identifican por su número interno.

## 2. Reglas del código

### 2.1 Tipo de cliente (`perfil_cliente`)

| Elemento | Regla | Evidencia |
|---|---|---|
| Valores posibles | Propietario de vivienda, propietario de negocio, empresa privada, entidad pública, intermediario y «por definir» | `apps/chatbot/engine/rules/perfiles.py:25-32` |
| Detección | Palabras clave en lo que escribe el cliente, antes de la toma de datos. Ejemplos: «mi casa» → vivienda; «mi local» → negocio; «empresa» → empresa privada; «alcaldía» → entidad pública; «arquitecto» → intermediario | `perfiles.py:68-102` (`PALABRAS_CLAVE`); `perfiles.py:174` (`acumular`); se llama en `conversation_manager.py:997` |
| Ambigüedad | Si aparecen palabras de dos perfiles distintos, el tipo queda «por definir» | `perfiles.py:174-190` |
| Pregunta directa | La pregunta «¿el trabajo es en tu casa, en un negocio, o es para una empresa o una entidad?» va después del correo y solo si no hubo detección. Se hace una sola vez y lo que no se entienda queda «por definir» | `perfiles.py:43-48`; `conversation_manager.py:160-167`, `3040-3043`, `3426-3434` |
| Pregunta en modo conductor | **No se hace.** La toma de datos sigue `ORDEN_DATOS`: nombre, celular, correo, ubicación, municipio, zona, dirección, referencia y franja. Esa lista no incluye `perfil_cliente` | `apps/chatbot/engine/conductor_config.py:66-67`; `conversation_manager.py:3018-3023` |
| Sin detección | La solicitud se guarda con «por definir» y origen vacío | `apps/chatbot/views.py:388-389` |
| Corrección | El equipo lo corrige a mano en el panel, y queda el evento «perfil del cliente corregido» | `apps/requests_mgmt/models.py:39-41` |
| Efecto | No cambia el puntaje ni ningún precio; solo alimenta la prioridad estratégica | `perfiles.py:6-8` |

### 2.2 Prioridad estratégica

| Regla | Resultado | Evidencia |
|---|---|---|
| El tipo de cliente es empresa privada o entidad pública | **Alta** | `perfiles.py:41`, `perfiles.py:200-213` |
| El área supera `OPORTUNIDAD_GRANDE_M2` | Alta | `perfiles.py:209-210` |
| El presupuesto supera `OPORTUNIDAD_GRANDE_PRESUPUESTO`. Se compara con el presupuesto que registró el equipo o, si no hay, con el mínimo del estimado del chatbot | Alta | `perfiles.py:211-212`, `perfiles.py:216-226` |
| Ninguna de las anteriores | **Normal** | `perfiles.py:213` |
| Umbrales | Se leen del entorno y quedan vacíos si no se definen; vacíos, la regla no aplica. En el piloto no estaban definidos | `config/settings/base.py:402-403` |
| Momento del cálculo | Al crear la solicitud desde el chatbot, y de nuevo cuando el equipo corrige el perfil | `apps/requests_mgmt/prioridad.py:21-34`; `apps/chatbot/views.py:390` |

### 2.3 Puntaje de calificación (1 a 100)

`calificar()` está en `apps/chatbot/engine/rules/calificacion.py:95`. La llama `actualizar_calificacion()` (`conversation_manager.py:923-961`) con lo que el cliente dejó en la conversación, sin modelo de lenguaje. Los pesos están en `calificacion.py:24-58` y las reglas de urgencia en `calificacion.py:80-92`.

| Criterio | Máximo | Señales y puntos |
|---|---|---|
| Intención | 25 | Solo cuenta el paso más avanzado: eligió franja de visita 25; llegó a la toma de datos 15; eligió un servicio 10 |
| Definición del proyecto | 20 | Se suman: servicio 8, área o medidas 5, plazo 3, detalles u observaciones 4 |
| Urgencia | 15 | Situación urgente o plazo de hasta 30 días 15; de 31 a 90 días 10; de 91 a 180 días 5; más de 180 días o sin plazo 0 |
| Datos de contacto y ubicación | 15 | Se suman: punto en el mapa 8, celular 4, correo 3 |
| Perfil (eje del puntaje) | 15 | Profesional o empresa 15; propietario 10; llegó a sus datos sin señales de perfil 10 (valor neutro, `conversation_manager.py:963-973`); solo explorando 0. Se infiere de frases como «mi casa» o «soy maestro de obra» (`regex_validators.py:788-821`), o de tres o más términos técnicos |
| Relación con p8 | 10 | Por celular o correo: tiene una cotización aprobada anterior 10; tiene una solicitud anterior 5 |

**Niveles** (`calificacion.py:65`):

| Nivel | Puntaje |
|---|---|
| Curioso | 1-25 |
| Explorador | 26-50 |
| Calificado | 51-75 |
| Prioritario | 76-100 |

El eje «perfil» del puntaje es distinto del tipo de cliente de la sección 2.1. Tienen reglas y palabras propias (`perfiles.py:6-8`).

## 3. Exclusiones

En el periodo se crearon 49 sesiones de chat. El tablero cuenta como conversación solo la sesión con al menos un mensaje del cliente (`tablero.py:183-187`), así que quedan 46.

**Excluidas por ser prueba interna o automatizada (4 conversaciones, 3 solicitudes y 1 encuesta):**

| Sesión | Solicitud | Motivo |
|---|---|---|
| 2194 | 599 | La encuesta trae la observación «Prueba QA automatizada - ignorar». El nombre registrado y la referencia incluyen «QA», y la referencia lleva una carga de prueba de inyección de código (`<img src=x onerror=…>`) |
| 2195 | 600 | La dirección incluye «prueba» y «QA» |
| 2196 | — (terminó en contacto) | El nombre registrado incluye «Prueba QA» |
| 2197 | 602 | El nombre y la dirección incluyen «Prueba QA» |

Las cuatro se crearon entre las 10:17 y las 10:22 del 10/12 desde la misma dirección IP y el mismo navegador. Entre un mensaje y el siguiente pasaron una mediana de 2,7 a 4,3 s y un mínimo de 0,2 a 0,4 s, un ritmo propio de un guion automatizado; en las demás conversaciones la mediana va de 6 a 15 s. También se descartó la única queja registrada en esas sesiones.

**Revisadas y conservadas:**

| Sesión | Por qué se revisó | Por qué se conserva |
|---|---|---|
| 2200 | Sale de la misma IP que el bloque automatizado | Ritmo humano (mediana de 12,3 s entre mensajes) y sin marcas de prueba |
| 2212 | El nombre registrado contiene la palabra «Prueba» | Ritmo humano (8,9 s), otro dispositivo y otra IP, y una conversación normal |

**Quedan fuera por definición del tablero, no por ser pruebas:** las sesiones 2208, 2209 y 2218, abiertas sin ningún mensaje del cliente.

## 4. Volumen del periodo

| Elemento | Total del periodo | Excluidos | **Analizados** |
|---|---|---|---|
| Conversaciones (con al menos un mensaje del cliente) | 46 | 4 | **42** |
| Solicitudes de cotización | 27 | 3 | **24** |
| Encuestas de satisfacción | 22 | 1 | **21** |

Todas las solicitudes analizadas vienen del chatbot. Las 21 encuestas corresponden a conversaciones con solicitud:
- **Momento:** 18 después del envío y 3 desde el enlace del pie.
- **Calificación** (escala de 1 a 10, `apps/chatbot/models.py:385-386`): mediana 10, rango 7 a 10. Hubo doce de 10, dos de 9, cinco de 8 y dos de 7.
- **Recomendación:** las 21 respondieron que recomendarían el servicio.

## 5. Perfilamiento y calificación de las 24 solicitudes

### 5.1 Tipo de cliente

| Tipo de cliente | Solicitudes | % |
|---|---|---|
| Propietario de vivienda (detectado en la conversación) | 12 | 50,0 |
| Por definir | 12 | 50,0 |
| Propietario de negocio, empresa privada, entidad pública o intermediario | 0 | 0,0 |

**Dónde se pierde el dato.** Las 12 solicitudes «por definir» son las de las sesiones 2191, 2193, 2198, 2199, 2200, 2210, 2212, 2215, 2219, 2223, 2230 y 2236.
- **No hubo ambigüedad.** Ninguna tiene señales guardadas (`perfil_cliente` vacío en el estado de la sesión): en lo que escribieron antes de la toma de datos no apareció ninguna palabra clave.
- **No hubo pregunta.** El paso que debía preguntarlo nunca ocurrió: en toda la base no hay ningún mensaje con la pregunta de perfil ni ningún botón de respuesta. El piloto funcionó en modo conductor, cuya toma de datos no incluye ese campo (`conductor_config.py:66-67`).
- **Resultado.** El dato se pierde en el **paso de toma de datos**, entre el correo y la ubicación, donde el flujo base lo preguntaría.
- **Sin corrección manual.** El equipo no corrigió ningún perfil a mano en el periodo: hay 0 eventos «perfil del cliente corregido».

### 5.2 Prioridad estratégica

| Prioridad | Solicitudes |
|---|---|
| Normal | 24 (100 %) |
| Alta | 0 |

Ninguna solicitud cumplió las reglas de prioridad alta: no hubo empresas ni entidades detectadas y los umbrales de área y presupuesto no estaban definidos. Dos solicitudes describían proyectos institucionales o grandes:
- **Sesión 2230:** el cliente pidió una cotización «para un colegio».
- **Sesión 2200:** el cliente pidió la mejora de la fachada de varias torres de un conjunto.

Las dos quedaron «por definir» y en prioridad normal, porque «colegio» sin «público» o «privado» y «torres» no figuran entre las palabras clave. Sus observaciones sí llevan la nota «Proyecto grande o institucional», que viene de otra regla del chatbot.

### 5.3 Puntaje

- **Mediana:** 58.
- **Rango:** 45 a 71.

| Tramo | Nivel | Solicitudes |
|---|---|---|
| 1-25 | Curioso | 0 |
| 26-50 | Explorador | 4 |
| 51-75 | Calificado | 20 |
| 76-100 | Prioritario | 0 |

**Puntos por criterio:**

| Criterio | Máximo | Distribución de puntos (solicitudes) | Media |
|---|---|---|---|
| Intención | 25 | 25 (eligió franja): 19; 15 (llegó a sus datos): 5 | 22,9 |
| Definición | 20 | 13: 14; 11: 1; 8: 9. Las 24 con servicio, 14 con área o medidas, 1 con plazo, ninguna con detalles | 11,0 |
| Urgencia | 15 | 0: 23; 10 (plazo de 90 días): 1 | 0,4 |
| Datos | 15 | 15: 13; 12: 7; 7: 3; 4: 1. Las 24 dejaron celular, 20 marcaron el punto en el mapa y 16 dejaron correo | 12,7 |
| Perfil | 15 | 10: 24 (12 propietario y 12 sin señales, con el valor neutro) | 10,0 |
| Relación | 10 | 0: 24 (sin solicitudes anteriores) | 0,0 |

Ninguna solicitud llegó a «Prioritario» por dos motivos:
- **Urgencia y plazo.** En modo conductor el plazo no es un paso de la toma de datos, y solo una solicitud lo indicó en la conversación (0,4 puntos de media sobre 15).
- **Relación con p8.** Todos los clientes eran nuevos.

## 6. Embudo y abandono

### 6.1 Embudo

Se usan las definiciones del tablero (`tablero.py:183-230`):

| Paso | Definición en el tablero |
|---|---|
| Conversación | Sesión iniciada en el periodo con al menos un mensaje del cliente |
| Con idea | Eligió un servicio o una categoría, contó su idea o necesidad, o llegó a la toma de datos |
| Con datos | Llegó a la toma de datos de la cotización (no cuenta el contacto directo) |
| Solicitud | La sesión tiene una solicitud |
| Visita | El tablero la rotula «Visitas agendadas», pero solo cuenta citas en estado **confirmada** |

| Paso | n | % del total | % del paso anterior | Se pierden respecto del paso anterior |
|---|---|---|---|---|
| Conversaciones | 42 | 100,0 | — | — |
| Con idea | 33 | 78,6 | 78,6 | 9 (21,4 %) |
| Con datos | 26 | 61,9 | 78,8 | 7 (21,2 %) |
| Solicitudes de cotización | 24 | 57,1 | 92,3 | 2 (7,7 %) |
| Visitas confirmadas | 0 | 0,0 | 0,0 | 24 (100 %) |

Las 24 solicitudes tienen una cita creada con la franja que eligió el cliente, pero todas siguen en estado «propuesta»: el equipo no confirmó ninguna. No hubo contactos directos (conversaciones que terminan pidiendo hablar con una persona).

### 6.2 Abandono por último paso

Con la regla del tablero (`tablero.py:232-240`), una sesión sin solicitud cuenta como abandonada tras 30 minutos sin actividad (`config/settings/base.py:175`; `apps/chatbot/models.py:92-112`). De las 42 conversaciones, 18 quedaron abandonadas (42,9 %) y 24 terminaron en solicitud.

| Último paso | Abandonadas | % de las abandonadas |
|---|---|---|
| Hablando con el asesor (preguntas, sin entrar a cotizar) | 11 | 61,1 |
| Cotización: autorización de datos | 3 | 16,7 |
| Cotización: más información | 1 | 5,6 |
| Datos: celular | 1 | 5,6 |
| Datos: nombre | 1 | 5,6 |
| Inicio | 1 | 5,6 |

## 7. Tiempos de gestión

Se tomaron del historial de eventos de cada solicitud (`requests_mgmt_eventosolicitud`), con el mismo criterio que `tablero.gestion()` (`tablero.py:311-337`). El tiempo se mide desde el evento «solicitud creada» hasta la primera vez que aparece cada hito.

| Hito | Solicitudes con el hito (de 24) | Mediana | Rango |
|---|---|---|---|
| Primera revisión del equipo | 5 | 25,5 h | 2 min a 73,5 h |
| Visita confirmada | **0** | — | — |
| Cotización enviada | **0** | — | — |

- **Revisiones.** Las cinco revisiones tardaron 2 min, 4,4 h, 25,5 h, 45,2 h y 73,5 h. Las otras 19 solicitudes no se habían revisado al corte de la copia.
- **Hitos que no ocurrieron.** Ninguna solicitud tuvo visita confirmada, APU, cotización creada ni cotización enviada en el periodo ni hasta el corte de la copia. No hay ninguna cotización en la base.
- **Estado de las solicitudes.** Las 24 siguen en estado «pendiente».
- **Otros eventos.** Además de «solicitud creada» y «revisada», solo aparecen 2 eventos de tipo «cambio del cliente» (`cambio_cliente`).

## 8. Conversaciones que terminaron en solicitud

| Medida (24 conversaciones) | Mediana | Rango |
|---|---|---|
| Mensajes del cliente en toda la conversación | 18 | 13 a 32 |
| Mensajes del cliente hasta el envío de la solicitud | 15 | 12 a 28 |
| Tiempo del primer mensaje del cliente al envío de la solicitud | 4 min 28 s | 1 min 12 s a 25 min 25 s |

Los mensajes del cliente incluyen los botones que tocó (por ejemplo «Acepto» o la franja de visita), porque el sistema los guarda como mensajes suyos. Los mensajes posteriores al envío son la conversación de cierre.

## 9. Quejas y origen de las respuestas

### 9.1 Quejas

Son mensajes del cliente que el sistema marcó como queja (`tablero.py:340-377`).

| Tipo | Nivel | Mensajes |
|---|---|---|
| Datos o textos | Bajo | 3 |
| No entiende | Medio | 2 |
| **Total** | | **5** |

- **Alcance:** las 5 quejas se reparten en 4 conversaciones, un 11,9 por cada 100.
- **Tipos y niveles sin quejas:** no hubo quejas de nivel alto, ni de los tipos «quiere una persona», «reclamo a la empresa», «precio», «lento», «repite», «opciones y menús» u «otro».

### 9.2 Respuestas del asistente por origen

Son las respuestas del asistente en el periodo, agrupadas como en `tablero.origenes()` (`tablero.py:262-291`).

| Origen | Respuestas | % |
|---|---|---|
| Reglas (incluye 5 ajustadas por el validador) | 444 | 77,8 |
| Modelo de lenguaje (en la nube) | 119 | 20,8 |
| Respaldo | 8 | 1,4 |
| **Total** | **571** | 100 |

No hubo respuestas del modelo local en el periodo.

## 10. Conclusiones

1. **Calificación.** Funcionó de forma homogénea: el 83 % de las solicitudes quedó como «Calificado» (mediana de 58 puntos). Ninguna llegó a «Prioritario», porque en modo conductor casi nunca se registra el plazo y porque todos los clientes eran nuevos.
2. **Tipo de cliente.** Quedó sin definir en la mitad de las solicitudes. La causa es de flujo, no de comprensión: en modo conductor la pregunta de respaldo no se hace, y solo se detecta el perfil cuando el cliente usa una palabra clave antes de la toma de datos.
   - Por eso la prioridad estratégica fue normal en todos los casos, incluso en dos proyectos de corte institucional o de mayor tamaño.
   - Las correcciones posibles son dos: incluir `perfil_cliente` en `ORDEN_DATOS`, o ampliar las palabras clave («colegio», «torres», «conjunto»).
3. **Embudo.** Llevó al 57 % de las conversaciones a una solicitud. Las mayores pérdidas están en el paso de «idea» (conversaciones que solo hicieron preguntas al asesor) y en el de «datos». Una vez en la toma de datos, el 92 % terminó la solicitud.
4. **Gestión posterior.** Fue el cuello de botella del periodo. Solo 5 de las 24 solicitudes tuvieron revisión, con una mediana de 25,5 h, y ninguna llegó a visita confirmada ni a cotización enviada antes del corte. El sistema dejó registrada la franja pedida, pero el proceso humano no la cerró.
5. **Respuestas y satisfacción.** Casi 4 de cada 5 respuestas salieron de reglas y solo el 1,4 % del respaldo. Las quejas fueron pocas y de nivel bajo o medio, y la satisfacción fue alta: mediana de 10 sobre 10, y las 21 encuestas recomendarían el servicio.
