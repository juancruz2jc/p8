# Tablero de gestión del chat

Pantalla del panel (`/admin-p8/tablero/`) con los indicadores de cómo está
funcionando el chat, un bloque de quejas y reclamos, sugerencias semanales
por reglas y un informe semanal imprimible (`/admin-p8/tablero/informe/`).

- Código: `apps/chatbot/tablero.py` (métricas), `apps/chatbot/sugerencias.py`
  (reglas S1 a S8), `apps/chatbot/views_tablero.py` (pantallas).
- Acceso: Administrador y Asesor. El Trabajador experto no entra (403).
- Todo se calcula al leer, sobre el periodo elegido: una **semana** (lunes a
  domingo, `?semana=AAAA-MM-DD`, cualquier día de la semana) o un **rango
  libre** (`?desde=…&hasta=…`). Fechas en hora de Colombia. El «periodo
  anterior» es el del mismo largo justo antes.
- Comando: `python manage.py generar_informe_semanal [--semana AAAA-MM-DD]`
  (por defecto la última semana completa): calcula, guarda las sugerencias e
  imprime el resumen.

> **Quejas de nivel bajo.** Las quejas se cuentan sobre los **mensajes del
> cliente** (`ChatMessage.es_queja`, `tipo_queja`, `nivel_queja`), no sobre
> las alertas. Las de nivel bajo **cuentan en todas las métricas de quejas**
> (total, por tipo, tasa, tendencia, últimas 15, CSV y sugerencia S4), pero
> **no generan alerta**. Las alertas solo aportan el estado, las notas y el
> enlace al detalle; en la tabla, una queja sin alerta aparece como «Sin
> alerta».

## 1. Métricas

Notación: *C* = conversaciones del periodo (ver abajo); *R* = respuestas del
asistente del periodo (`ChatMessage` con `role='assistant'` y `timestamp` en
el periodo). Los porcentajes se redondean a un decimal; sin denominador se
muestra «—».

### 1.1 Embudo

| Métrica | Fórmula | Fuente |
|---|---|---|
| Conversaciones (*C*) | Sesiones creadas en el periodo con al menos un mensaje del cliente | `ChatSession.created_at`, `ChatMessage.role='user'` |
| Con idea | Sesiones de *C* con idea: solicitud, servicios elegidos, resultado del árbol, categoría, idea o necesidad escrita, o que llegaron a la toma de datos | `ChatSession.intake_state` |
| Con datos | Sesiones de *C* que llegaron a la toma de datos de la cotización (contacto, resumen, finalizada o con solicitud). No cuenta el contacto directo | `intake_state`, `ChatSession.ultimo_paso` |
| Solicitudes de cotización | Sesiones de *C* con al menos una solicitud | `ProjectInquiry.session` |
| Visitas agendadas | Sesiones de *C* cuya solicitud tiene una cita **confirmada** | `Appointment.estado='confirmada'` |
| Contactos directos (aparte) | Sesiones de *C* que terminaron en contacto sin cotización (reclamo, flujo 6C) | `ChatSession.resultado='contacto'` |
| Tasa de solicitud | Solicitudes / *C* × 100 | — |
| Tasa de visita | Visitas / Solicitudes × 100 | — |
| Tasa de contacto directo | Contactos directos / *C* × 100 | — |
| Conversión de cada paso | Paso / paso anterior × 100 (barra: paso / *C*) | — |

### 1.2 Abandono por paso

| Métrica | Fórmula | Fuente |
|---|---|---|
| Abandonos | Sesiones de *C* que hoy se leen como abandonadas (sin solicitud ni contacto y 30 min sin actividad) | `ChatSession.con_resultado_actual()` |
| Tasa de abandono | Abandonos / *C* × 100 | — |
| Abandono por paso | Abandonos agrupados por el último paso; % = abandonos del paso / abandonos × 100 | `ChatSession.ultimo_paso` |

### 1.3 Tiempos del chat

| Métrica | Fórmula | Fuente |
|---|---|---|
| p50 y p95 | Percentil por rango más cercano de `duracion_ms` de *R* (el valor en la posición ⌈n·p/100⌉ de la lista ordenada) | `ChatMessage.duracion_ms` |
| p50 y p95 por origen | Lo mismo, separado por origen de la respuesta | `ChatMessage.origen` |

### 1.4 Origen de las respuestas

| Métrica | Fórmula | Fuente |
|---|---|---|
| Modelo | Respuestas de *R* con origen modelo local o nube; % sobre *R* | `ChatMessage.origen` |
| Reglas | Origen reglas, validador o vacío; % sobre *R* | `ChatMessage.origen` |
| Respaldo | Origen respaldo; % sobre *R*. **Incluye los turnos que fallaron con una excepción** (`motivo_descarte='excepcion'`), que también se muestran aparte | `ChatMessage.origen`, `motivo_descarte` |
| Descartes del validador | Respuestas de *R* con `motivo_descarte` distinto de vacío y de `excepcion`; % sobre *R*; desglose por motivo | `ChatMessage.motivo_descarte` |
| Tokens de la nube | Suma de tokens contados, de entrada, en caché y de salida de las respuestas con modelo de la nube (solo si hubo nube) | `ChatMessage.tokens_*`, `ConsumoNubeDia` |
| Datos rechazados | Por campo de la toma de datos: mensajes del cliente rechazados por el validador / mensajes que respondían ese campo × 100 | `ChatMessage.campo_dato`, `dato_rechazado` |

### 1.5 Gestión de solicitudes

Sobre las solicitudes creadas en el periodo (`ProjectInquiry.fecha_creacion`):

| Métrica | Fórmula | Fuente |
|---|---|---|
| Hasta la primera revisión | Mediana y p95, en horas, de (primer evento «revisada» − evento «solicitud creada»); sin revisar = solicitudes sin ese evento | `EventoSolicitud` |
| Hasta el envío de la cotización | Mediana y p95, en horas, de (primer «cotización enviada» − «solicitud creada»); sin cotización = sin ese evento | `EventoSolicitud` |

Si falta el evento «solicitud creada» se usa la fecha de creación de la solicitud.

### 1.6 Quejas

Sobre los mensajes del cliente con `es_queja=True` y `timestamp` en el
periodo (incluye las de nivel bajo, que no crean alerta):

| Métrica | Fórmula | Fuente |
|---|---|---|
| Total | Número de mensajes de queja | `ChatMessage.es_queja` |
| Por tipo y por nivel | Conteo por `tipo_queja` y por `nivel_queja`; % del tipo = tipo / total × 100 | `ChatMessage.tipo_queja`, `nivel_queja` |
| Tasa por cada 100 conversaciones | Total / *C* × 100 | — |
| Variación | (periodo − periodo anterior) / periodo anterior × 100; «—» si antes era 0 | — |
| Tendencia | Conteo por tipo en los últimos 6 periodos del mismo largo | — |
| Últimas 15 | Fecha, tipo, extracto (máx. 140 caracteres, con nombres, teléfonos y correos ocultos), nivel, estado de la alerta y enlace a la conversación | mensajes + `AlertaConversacion` |

El estado sale de la alerta de la sesión que corresponde al tipo: reclamo a
la empresa → alerta de reclamo; quiere una persona → alerta de pedido de
persona; los demás → alerta de frustración. Si no hay alerta: «Sin alerta».

### 1.7 Clientes

| Métrica | Fórmula | Fuente |
|---|---|---|
| Por tipo de cliente | Solicitudes del periodo por `perfil_cliente`; % sobre las solicitudes | `ProjectInquiry` |
| Por prioridad estratégica | Lo mismo por `prioridad_estrategica` | `ProjectInquiry` |
| Pidieron una persona | Sesiones de *C* con alerta de pedido de persona, queja «quiere una persona» o que la capa marcó; % sobre *C* | `AlertaConversacion`, `ChatMessage`, `intake_state` |

## 2. Sugerencias semanales (por reglas)

Se calculan al abrir el tablero, el informe o el comando. Con una semana se
guardan en `SugerenciaSemanal` (una por semana y regla, idempotente): si la
regla sigue cumpliéndose y la sugerencia está «nueva», se actualiza la
evidencia; si el equipo ya la marcó como aplicada o descartada, no se toca.
Con un rango libre se muestran pero no se guardan. Cada una trae prioridad,
evidencia con conteos, 2 o 3 ejemplos con enlace a la conversación y una
acción propuesta. El equipo la marca aplicada o descartada con una nota.

Umbrales por defecto (se cambian con `TABLERO_UMBRALES` en `.env`, JSON):

| Regla | Se dispara cuando | Umbrales (clave = valor por defecto) | Acción |
|---|---|---|---|
| S1 | Un paso concentra ≥ 30 % de los abandonos y tiene ≥ 5 abandonos | `S1_pct_abandonos`=30, `S1_min_conversaciones`=5 | Revisar la pregunta o su explicación |
| S2 | Un mensaje del cliente (normalizado) recibió respaldo o descarte ≥ 3 veces | `S2_min_repeticiones`=3 | Candidatas a la FAQ (las aprueba el dueño) |
| S3 | Un trabajo especial se pidió en ≥ 3 conversaciones | `S3_min_repeticiones`=3 | Candidatos al léxico o al catálogo (los valida el dueño) |
| S4 | Un tipo de queja es ≥ 20 % del total (con ≥ 5 quejas) o sube ≥ 50 % frente al periodo anterior (con ≥ 5 de ese tipo) | `S4_pct_del_total`=20, `S4_pct_subida`=50, `S4_min_quejas`=5 | Revisar las conversaciones |
| S5 | p95 > 8000 ms o respaldo > 15 % (con ≥ 10 respuestas) | `S5_p95_ms`=8000, `S5_pct_respaldo`=15, `S5_min_respuestas`=10 | Revisar el modelo o el cupo |
| S6 | Un campo se rechaza ≥ 20 % de las veces (con ≥ 5 intentos) | `S6_pct_rechazo`=20, `S6_min_intentos`=5 | Mejorar el texto de ayuda del campo |
| S7 | Descartes del validador > 10 % (con ≥ 10 respuestas) | `S7_pct_descartes`=10, `S7_min_respuestas`=10 | Revisar las respuestas descartadas |
| S8 | Más del 25 % de las conversaciones pidió una persona (con ≥ 5 conversaciones) | `S8_pct_persona`=25, `S8_min_conversaciones`=5 | Revisar los motivos |

Prioridad: S1 alta si el paso concentra el 50 % o más (si no, media); S4 alta
si el tipo es reclamo a la empresa; S5 alta; S3 baja; las demás media.

## 3. Informe semanal

`/admin-p8/tablero/informe/` (sin periodo: la última semana completa):
resumen frente al periodo anterior, métricas, últimas quejas y sugerencias.
Tiene CSS de impresión (oculta el menú y los botones). Sin dependencias
nuevas: se imprime o se guarda como PDF desde el navegador.

### Resumen con IA (opcional, apagado)

`INFORME_RESUMEN_IA=False` por defecto. Si se enciende **y** la nube está
configurada, aparece el botón «Redactar resumen». Envía al modelo **solo
cifras** (`tablero.numeros_sin_datos_personales`: sin textos de clientes,
nombres, teléfonos ni correos), pasa por las guardas de `llm_cliente`
(enmascarado, cupo y presupuesto por modelo) y el consumo queda registrado
en el presupuesto de la nube. Sin nube, el botón no aparece.

## 4. Quejas y reclamos: CSV

Botón «CSV» del bloque de quejas: todas las quejas del periodo con los
filtros (tipo y nivel), con columnas fecha, tipo, nivel, extracto
enmascarado, estado de la alerta y enlace a la conversación.

## 5. Datos que faltan o se empezaron a registrar ahora

- **Datos rechazados (S6)**: `ChatMessage.campo_dato` y `dato_rechazado` se
  registran desde esta versión; las conversaciones anteriores no los tienen.
- **Quejas**: `es_queja`, `tipo_queja` y `nivel_queja` existen desde la
  versión de alertas de conversación; los mensajes anteriores cuentan como
  sin queja.
- **Visitas agendadas**: solo cuentan las citas confirmadas por el equipo.
- **Revisión**: el evento «revisada» se registra la primera vez que alguien
  abre la ficha de la solicitud.

## 6. Turno del chat con excepción

Si un turno falla con una excepción, el chat ya no responde con error 500:
contesta una disculpa corta con la opción «Que una persona me contacte»,
guarda los dos mensajes y deja la respuesta con origen «respaldo» y
`motivo_descarte="excepcion"`. Cuenta como respaldo (no como descarte del
validador).

## 7. Datos de los gráficos (diciembre de 2026)

Agregaciones nuevas de las MISMAS fuentes; las fórmulas de las secciones 1 a 6
no cambian. Código: `apps/chatbot/tablero.py` (cálculo) y
`apps/chatbot/tablero_graficos.py` (forma de cada gráfico).

| Dato | Fórmula | Fuente |
|---|---|---|
| Serie diaria (`serie_diaria`) | Por cada día local del rango: conversaciones según el día en que empezaron (las mismas de §1.1); las que terminaron en solicitud; las que pidieron una persona (§1.6, `pidieron_persona`); quejas según el día del mensaje (§1.6). Cada serie suma lo mismo que su tarjeta. | ChatSession, ProjectInquiry, AlertaConversacion, ChatMessage |
| Actividad día x hora (`matriz_dia_hora`) | Mensajes del CLIENTE (role=user) del rango por día de la semana (lunes = fila 0) y hora local de Bogotá (0 a 23). «Más activo» = la celda con más mensajes (empate: el día y la hora más tempranos). | ChatMessage |
| Variación (`kpis`, `comparar`) | `(actual - anterior) / anterior x 100` frente al periodo anterior del mismo largo (`Rango.anterior()`), con un decimal. Si antes era 0 no hay %: se muestra la diferencia. Tono: bueno o malo según si el indicador mejora al subir (conversaciones, solicitudes) o al bajar (quejas, abandonos, tiempos, respaldo, horas de gestión); «Contactos directos» es neutro. | métricas de §1 |
| Respuestas por origen (`respuestas_por_origen`) | Respuestas del asistente por `origen`; en la barra apilada, Reglas = reglas + validador + vacío (igual que §1.4), Modelo (nube), Modelo local, Respaldo y, aparte, «Sin origen guardado» (origen nulo, respuestas antiguas). | ChatMessage |
| Consumo de la nube (`consumo_nube`) | Promedio de tokens contados por día, solo entre los días con consumo, dividido por el cupo diario: suma de `tpd` (presupuesto_nube.limites) de los modelos usados en el rango. También el día de más consumo. Solo lee la base; nunca llama a la nube. | ConsumoNubeDia |
| Tiempo de respuesta | El titular es el p50 de §1.3 en SEGUNDOS (ms / 1000, un decimal); el p95 queda como dato secundario. El medidor compara el p50 con `TABLERO_META_P50_S` (3 s por defecto): verde si está en la meta o por debajo, naranja hasta 1,5 veces la meta, rojo por encima. | ChatMessage.duracion_ms |
| Rangos rápidos | Hoy (`desde=hasta=hoy`), 7 días (hoy y los 6 anteriores), Semana (lunes a domingo de hoy), 30 días (hoy y los 29 anteriores). Usan los mismos parámetros `?semana=` / `?desde=&hasta=`. | — |
| Sugerencias: casos | El primer conteo de la evidencia (abandonos en el paso, pidieron una persona, descartes, respaldo, quejas); si no hay, la suma de «veces» o «rechazados» de sus listas; si tampoco, el número de ejemplos. | SugerenciaSemanal.evidencia |
