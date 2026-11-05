# Auditoría de trazabilidad SRS v2.1 ↔ código

**Documento auditado:** `docs/SRS_p8_v2.1_IEEE.docx` (versión 2.1, 27 de octubre de 2026)
**Código auditado:** `Web_p8/` y `Web_p8/chatbot_p8/src/`, en el mismo estado que en la auditoría de la v2.0. Ningún archivo de `apps/`, `config/`, `templates/`, `static/` ni `chatbot_p8/src/` se modificó después de esa auditoría, así que la evidencia se reutilizó y se volvió a revisar en los puntos que la v2.1 redactó de nuevo.
**Método:** lectura estática, igual que en la v2.0. No se ejecutaron el chatbot, Botium ni los tests.
**Matriz completa:** `matriz_trazabilidad.csv`, con 207 criterios vigentes (AC), 42 diferidos (D), 11 requisitos no funcionales y 3 secciones transversales. La columna de observación indica, entre corchetes, el estado que tenía cada criterio en la auditoría de la v2.0.
**Auditoría anterior:** `docs/auditoria_srs_v2/` (se conserva sin cambios).

---

## 1. Resumen

### 1.1 Criterios vigentes

| Módulo | AC vigentes | Implementado | Parcial | Distinto | No impl. | No verificable | Diferidos (confirmados no implementados) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Portal | 20 | 16 | 0 | 0 | 0 | 4 | 2 / 2 |
| Chatbot | 49 | 39 | 1 | 0 | 0 | 9 | 10 / 10 |
| Solicitudes y agenda | 51 | 49 | 2 | 0 | 0 | 0 | 13 / 13 |
| APU | 42 | 42 | 0 | 0 | 0 | 0 | 4 / 4 |
| Cotizaciones | 37 | 34 | 1 | 0 | 0 | 2 | 10 / 10 |
| Autenticación | 8 | 8 | 0 | 0 | 0 | 0 | 3 / 3 |
| **Total** | **207** | **188 (91 %)** | **4 (2 %)** | **0** | **0** | **15 (7 %)** | **42 / 42** |

### 1.2 Comparación con la v2.0

| | SRS v2.0 | SRS v2.1 |
|---|---:|---:|
| Criterios vigentes | 224 | 207 (+ 42 diferidos) |
| Implementado | 112 (50 %) | 188 (91 %) |
| Parcial | 46 | 4 |
| Distinto | 32 | **0** |
| No implementado (entre los vigentes) | 20 | **0** |
| No verificable estáticamente | 14 | 15 |

La v2.1 cumple lo que se propuso: ya no quedan criterios vigentes que describan un comportamiento distinto al real ni criterios vigentes sin implementar. Los 42 diferidos se revisaron uno por uno y **ninguno está implementado todavía**, así que su clasificación es correcta.

Los criterios que siguen sin cumplirse del todo son 4 parciales, ninguno grave, y 15 que solo se pueden verificar ejecutando el sistema (Lighthouse, navegadores, tiempos, comprensión del lenguaje y comportamiento controlado únicamente por el prompt).

### 1.3 Estado global por historia (criterios vigentes)

- **Implementado (44 historias):** todas las que no aparecen abajo.
- **No verificable estáticamente (9):** US-PP-01, US-PP-05, US-CB-01, US-CB-02, US-CB-04, US-CB-11, US-CB-13, US-CB-14 y US-CO-01. En cada caso el resto de sus AC está implementado.
- **Parcial (3):** US-CB-05, US-GS-18 y US-CO-05 (detalle en la sección 2).
- **Sin criterios vigentes (1):** US-AUTH-02. Sus tres criterios están diferidos y siguen sin implementarse.

---

## 2. Criterios vigentes que aún no se cumplen por completo

| Criterio | Estado | Qué falta | Corregir en el SRS o en el código |
|---|---|---|---|
| **US-CB-05 AC7** | Parcial | El aviso de "solo mano de obra" existe, pero solo para 9 de los 10 servicios sin precio con materiales: el servicio 7c (estuco acrílico) se excluye a propósito por un dato ambiguo (`conversation_manager.py:215-241`). | SRS: "…cuando un servicio confirmado como de solo mano de obra…", o revisar el dato del 7c en `arbol_servicios.json`. |
| **US-GS-18 AC3** | Parcial | El aviso «reprogramada» solo se ofrece si la cita ya estaba **Confirmada** (`apps/agenda/views.py:195-197`). Si se mueve una cita Propuesta, no hay aviso. | SRS: "DADO que el administrador reprograma una cita Confirmada…". |
| **US-GS-18 AC4** | Parcial | El bloqueo de cancelación por APU solo aplica si la cita está **Confirmada** (`apps/agenda/models.py:76-86`). Una cita Propuesta con APU sí se puede cancelar. Lo mismo dice la Tabla LXX para la Cita. | SRS: "…no se puede cancelar una cita Confirmada si ya existe un APU". |
| **US-CO-05 AC4** | Parcial | El enlace «Volver a Cotizaciones» no conserva la búsqueda ni el orden del listado (`quotation_detail.html:7-8`). En la v2.0 lo había marcado como Implementado: es una revisión más estricta, no un cambio del código. | SRS: "…vuelve al listado de cotizaciones", o en código pasar `?q=&orden=` en el enlace. |

Los 15 criterios no verificables están en la matriz. Hay dos que conviene tener presentes:
- **US-CB-04 AC4** (no proponer fechas de visita) y **AC3** (no inventar datos) dependen solo de las instrucciones del prompt (`prompts.py:14-23, 141-161`). La redacción ya coincide con el prompt, pero el comportamiento no es determinista y hay que respaldarlo con pruebas de Botium o RAGAS.
- **US-CB-11 AC3** y **US-CB-13 AC3** (empatía y tono) son criterios subjetivos. Conviene reformularlos con algo medible, o aceptarlos como criterios de revisión manual.

---

## 3. Inconsistencias internas del documento v2.1

Estas no son diferencias con el código: son problemas del propio documento.

| # | Ubicación | Problema | Propuesta |
|---|---|---|---|
| I-01 | Tabla LXXII (A.2) y Tabla V | Se perdieron los guiones bajos en las rutas y nombres: `Webp8/`, `chatbotp8/src/ragpipeline.py`, `conversationmanager.py`, `regexvalidators.py`, `templates/requestsmgmt/solicituddetail.html`, `solicitudlist.html`, `googleeventid`. Parece que el conversor los interpretó como cursiva de Markdown. | Escaparlos (`\_`) o ponerlos como código antes de convertir. |
| I-02 | Tabla I (control de versiones) | La fila 2.1 está antes que la 2.0. | Orden cronológico: 1.0, 1.1, 2.0, 2.1. |
| I-03 | US-APU-16 AC2 | Remite a "US-APU-13, AC3", que en la v2.1 pasó a ser el criterio diferido **D1**. | "…salvo que se actualicen de forma explícita (US-APU-13, D1, diferido)", o quitar la salvedad. |
| I-04 | US-CB-09 AC1 | Su precondición es "DADO que el usuario confirmó sus datos", pero esa confirmación está diferida (US-CB-07 D1). | "DADO que el usuario terminó el flujo…". |
| I-05 | Tabla II, "Verificación de precios", y RNF-IA-01 | Dicen que cada precio se contrasta "con arbol_servicios.json". US-CB-04 AC2 ya reconoce que, si no se identifica el servicio, se compara con los fragmentos recuperados. | Igualar la definición del glosario a la de US-CB-04 AC2. |
| I-06 | US-CB-05 AC2 | Sigue citando el protocolo `{reply, options: [{label, value}]}`, mientras que 3.1.4 ya documenta `{reply, session_id, mode, options, selector}`. | "…cada respuesta sigue el protocolo de la sección 3.1.4…". |
| I-07 | US-GS-14 AC3 vs D2 | El AC3 vigente ("incluye el motivo") y el diferido D2 ("no menciona el motivo") son **excluyentes**: si se implementa D2, el AC3 deja de cumplirse. | Dejar D2 solo en el Apéndice C (C-01) como alternativa y no como criterio diferido, o anotar en D2 que reemplaza al AC3. |
| I-08 | RNF-PT-01 | La Tabla LXIV y la sección 2.6 lo dan por diferido, pero la Tabla LXIX lo sigue listando como requisito Should vigente. | Marcarlo como diferido en la Tabla LXIX. |
| I-09 | Descripciones de historias que no se ajustaron | US-GS-02 ("decidir si **apruebo** o descarto"), US-CB-06 ("mis **horarios** disponibles", cuando es una sola franja), US-APU-06 (filtro "por estado"), US-APU-08 ("aplique **automáticamente**"), US-APU-10 ("por defecto") y US-APU-17 ("una vez **aprobada**"). El Apéndice C (C-05) las reconoce solo en parte. | Ajustar las descripciones con la misma redacción de los AC; para US-GS-02 y US-CB-06 no estaban en C-05. |
| I-10 | Tabla LXX (APU) | Dice que el APU pasa a Completo "al generar la cotización". También pasa con el botón «Marcar completo», y vuelve a Borrador con «Volver a borrador» si no hay cotización o si fue rechazada (`apps/apu/views.py:331-336, 379-384`). | Agregar esas dos transiciones manuales. |
| I-11 | Tabla III, paso 6 | "Genera la cotización desde el APU → cotización Pendiente de aprobación". Con «Enviar sin revisar» la cotización pasa directamente a Aprobada y se envía (`apps/apu/views.py:366-367`). | Agregar: "o, con «Enviar sin revisar», Aprobada y enviada en el mismo paso". |
| I-12 | Tabla III, paso 4b | "Confirma la visita **o** marca la solicitud como contactada → … paso Visita técnica completado". Marcar como contactada no completa la visita. | Separar los dos efectos. |
| I-13 | US-CB-03 AC2 y AC4 | No mencionan que, si la sesión tiene un tema recordado, antes de entrar al flujo el chatbot pregunta «¿Es sobre X?» (`router.py:300-301`). | Opcional: agregarlo como matiz o en una historia nueva (F-11). |
| I-14 | Apéndice C, C-10 | Remite a "F-01 a F-32", pero el informe tenía F-01 a F-35 (F-34, el registro CSV de precios descartados, no aparece en ninguna fila). | "F-01 a F-34". |

---

## 4. Funcionalidad en el código sin historia en el SRS

No cambia respecto a la auditoría anterior: el código es el mismo y la v2.1 no agregó historias. La lista completa (F-01 a F-35) está en la sección 4 de `docs/auditoria_srs_v2/informe.md`. La v2.1 la reconoce en el Apéndice C (C-10 y C-11) como decisión pendiente.

Las de mayor peso para el trabajo de grado, que convendría convertir en historias, son: la reserva de franjas con disponibilidad real y control de choques (F-07), la sección Aprende y el glosario (F-01 y F-02), las medidas de la visita y las sugerencias del chatbot dentro del APU (F-21 y F-23), el tablero con indicadores (F-16) y el correo al equipo por solicitud nueva (F-08).

---

## 5. Pendientes de implementación (criterios diferidos y RNF)

Los 42 diferidos y los requisitos no funcionales sin cumplir, ordenados según la prioridad MoSCoW de la historia o del requisito. Las estimaciones de esfuerzo son las de la auditoría anterior.

### Must Have

| Pendiente | Criterios | Esfuerzo |
|---|---|---|
| Expiración de sesión por inactividad, con mensaje al volver | US-AUTH-02 D1–D3 (C-06) | Bajo |
| Rechazar en el servidor «volver a borrador» si la cotización está Aprobada o Enviada | US-APU-17 D1 | Bajo — **riesgo de integridad, recomiendo hacerlo antes de la sustentación** |
| Aviso de la Política de privacidad (Ley 1581) al iniciar la captura de contacto | US-CB-07 D2, RNF-SEG-08 | Bajo |
| Botones iniciales tras la bienvenida | US-CB-03 D1, US-CB-13 D1 | Bajo |
| Confirmación del resumen y de los datos de contacto | US-CB-06 D1, US-CB-07 D1 | Medio |
| Control de información restringida en el asesor | US-CB-04 D1 | Bajo a medio |
| Aviso para servicios que solo se cotizan con materiales incluidos | US-CB-05 D1 | Bajo |
| Corrección de datos por texto libre | US-CB-05 D2 | Medio |
| Historial de cambios de estado (usuario y fecha) | US-GS-12 D2, US-GS-13 D1, US-CO-10 D1 | Medio |
| Registro del perfil interesado o proyectado | US-CB-03 D2, US-GS-01 D2 | Bajo |
| Restringir el estado inicial de la solicitud en el modelo | US-GS-01 D1 | Bajo |
| Botón «Aprobar» con diálogo de confirmación | US-GS-12 D1 (C-03) | Bajo; depende de la decisión C-03 |
| Correo automático de descarte y motivo interno separado | US-GS-14 D1–D2 (C-01) | Bajo; depende de la decisión C-01 |
| Resumen antes de confirmar la visita y correo automático al cliente | US-GS-17 D1–D2 | Bajo |
| Google Calendar, filtro por rango de fechas, aviso automático al reprogramar y motivo de cancelación | US-GS-18 D1–D4 | D1 alto; D2–D4 bajos |
| Recargo automático por zona y confirmación de porcentajes mayores a 100 % | US-APU-08 D1–D2 | Medio / bajo |
| Actualizar precios congelados de un APU en borrador | US-APU-13 D1 | Medio |
| Descuento, IVA y firma o sello en el PDF | US-CO-02 D1–D3 | Medio |
| Filtro por estado en el listado de cotizaciones | US-CO-05 D1 | Bajo |
| Diálogo de confirmación al aprobar y comentario de rechazo visible en el APU | US-CO-06 D1–D2 | Bajo |
| Próximos pasos, datos de contacto y enlace UUID en el correo de la cotización | US-CO-07 D1–D2 | Bajo |
| Redes sociales en el pie de página | US-PP-04 D1 | Bajo (faltan las URL de p8) |
| Botón del chatbot descartable | US-PP-06 D1 | Bajo |
| HTTPS con HSTS en producción | RNF-SEG-01 | Bajo |
| CSRF en los endpoints del chatbot | RNF-SEG-03 (hoy Parcial) | Bajo |
| Sin `SECRET_KEY` por defecto ni valores fijos (Ollama, WhatsApp) | RNF-SEG-06 (hoy Parcial) | Bajo |

### Should Have

| Pendiente | Criterios | Esfuerzo |
|---|---|---|
| Reorientación progresiva ante mensajes fuera de tema | US-CB-11 D1 | Bajo |
| Diálogo de confirmación al reenviar | US-CO-11 D1 | Bajo |
| Bloqueo de cuenta tras 5 intentos fallidos | RNF-SEG-07 | Bajo a medio |
| Docker Compose | RNF-PT-01 | Medio |

---

## 6. Conclusión

La v2.1 describe fielmente el sistema entregado: el 91 % de sus criterios vigentes se cumple tal como está escrito, no queda ningún criterio vigente con un comportamiento distinto al real y los 42 diferidos están correctamente marcados como pendientes.

Antes de dar el documento por cerrado, lo que queda es:
1. Corregir los 4 criterios parciales de la sección 2 (son cambios de redacción de una línea).
2. Arreglar las inconsistencias internas I-01 a I-14. Las más visibles para un jurado son I-01 (rutas sin guiones bajos), I-03 (referencia a un criterio diferido) e I-07 (dos criterios excluyentes).
3. Resolver las decisiones C-01 a C-03 con el dueño.
4. Anexar la evidencia de ejecución para los 15 criterios no verificables.
