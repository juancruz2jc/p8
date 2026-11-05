# Auditoría de trazabilidad SRS v2.0 ↔ código

**Documento auditado:** `docs/SRS_p8_v2.0_IEEE.docx` (versión 2.0, 26 de octubre de 2026)
**Código auditado:** `Web_p8/` (rama `main`, árbol de trabajo del 27 de octubre de 2026, incluidos los cambios sin commit) y `Web_p8/chatbot_p8/src/`
**Método:** lectura estática de modelos, vistas, URLs, plantillas, formularios, prompts, JS y tests. Solo se ejecutó `python manage.py check` (sin errores). No se ejecutaron el chatbot, Ollama, Botium ni la suite de tests.
**Matriz completa:** `matriz_trazabilidad.csv` (224 AC de historias + 12 filas de RNF y pila tecnológica).

Escala usada: **Implementado**, **Parcial** (falta una parte), **Distinto** (existe pero funciona diferente), **No implementado** y **No verificable estáticamente**. El estado global de una historia es el peor de sus AC, con este orden de severidad: Implementado < No verificable < Parcial < Distinto < No implementado.

---

## 1. Resumen

### 1.1 Conteo de AC por estado

| Módulo | AC | Implementado | Parcial | Distinto | No implementado | No verificable |
|---|---:|---:|---:|---:|---:|---:|
| Portal web público | 21 | 14 | 2 | 0 | 1 | 4 |
| Asistente conversacional | 55 | 18 | 13 | 8 | 8 | 8 |
| Solicitudes y agenda | 54 | 20 | 18 | 13 | 3 | 0 |
| APU y presupuestos | 44 | 31 | 4 | 6 | 3 | 0 |
| Cotizaciones | 39 | 23 | 7 | 5 | 2 | 2 |
| Autenticación | 11 | 6 | 2 | 0 | 3 | 0 |
| **Total** | **224** | **112 (50 %)** | **46 (21 %)** | **32 (14 %)** | **20 (9 %)** | **14 (6 %)** |

En resumen, la mitad de los criterios se cumplen tal como están escritos. Un 35 % existe pero no como lo describe el SRS (Parcial + Distinto). Casi todo ese grupo se corrige reescribiendo el AC, sin tocar el código.

El SRS es más fiel en APU y catálogo (70 % implementado). Se aleja más en el **chatbot** y en **solicitudes y agenda**, que son justamente las historias reescritas en la v2.0. Varias de esas historias describen un diseño que no llegó al código: botones iniciales de perfil, franjas múltiples, confirmación del resumen, "Devolver" y "En corrección", indicador de 6 pasos.

### 1.2 Estado global por historia

| Historia | Título | Prioridad | Estado global |
|---|---|---|---|
| US-PP-01 | Página de inicio con llamada a la acción | Must | No verificable (solo AC3, Lighthouse) |
| US-PP-02 | Sección Sobre nosotros | Must | Implementado |
| US-PP-03 | Galería de proyectos | Must | Parcial |
| US-PP-04 | Pie de página con contacto y redes | Must | No implementado (AC2, redes sociales) |
| US-PP-05 | Diseño adaptable | Must | No verificable |
| US-PP-06 | Acceso permanente al chatbot | Must | Parcial |
| US-PP-07 | Política de privacidad y Términos | Should | Implementado |
| US-CB-01 | Chat embebido sin registro | Must | No verificable (solo AC3, navegadores) |
| US-CB-02 | Lenguaje natural en español | Must | No verificable |
| US-CB-03 | Perfilamiento y enrutamiento | Must | No implementado |
| US-CB-04 | Asesoría informativa verificada | Must | No implementado (AC4) |
| US-CB-05 | Flujo guiado por árbol de decisión | Must | No implementado (AC7) |
| US-CB-06 | Condiciones, estimación y cierre | Must | No implementado (AC7) |
| US-CB-07 | Captura de datos de contacto | Must | No implementado |
| US-CB-08 | Validación de correo y celular | Must | Parcial |
| US-CB-09 | Confirmación y próximos pasos | Must | Distinto |
| US-CB-11 | Mensajes fuera de tema | Should | No implementado (AC3) |
| US-CB-12 | Mensaje amigable ante fallos | Must | Parcial |
| US-CB-13 | Mensaje de bienvenida | Must | No implementado (AC3) |
| US-CB-14 | Indicador de escritura y tiempos | Should | No verificable (solo AC4) |
| US-GS-01 | Registro automático de la solicitud | Must | Distinto |
| US-GS-02 | Detalle con contacto y conversación | Must | Distinto |
| US-GS-06 | Listado de solicitudes | Must | Distinto |
| US-GS-07 | Filtro por estado | Must | Implementado |
| US-GS-08 | Búsqueda por cliente | Should | Implementado |
| US-GS-11 | Paginación | Must | Parcial |
| US-GS-12 | Aprobar una solicitud | Must | No implementado (AC3) |
| US-GS-13 | Descartar con motivo | Must | Parcial |
| US-GS-14 | Notificación de descarte | Must | Distinto |
| US-GS-16 | Descartada como estado terminal | Should | Distinto |
| US-GS-17 | Programar la visita técnica | Must | No implementado (AC4) |
| US-GS-18 | Agenda de visitas | Must | No implementado (AC5, Google Calendar) |
| US-APU-01 | Gestión del catálogo | Must | Implementado |
| US-APU-03 | Fecha de última actualización de precio | Must | Implementado |
| US-APU-04 | Importación CSV | Should | Implementado |
| US-APU-05 | Historial de precios | Should | Implementado |
| US-APU-06 | Búsqueda y filtro del catálogo | Must | Implementado |
| US-APU-07 | Tarifas de mano de obra | Must | Distinto |
| US-APU-08 | Modificadores por ubicación | Must | No implementado |
| US-APU-10 | AIU por defecto | Should | Distinto |
| US-APU-13 | Cálculo del costo unitario | Must | No implementado (AC3) |
| US-APU-15 | Totales en tiempo real | Must | Implementado |
| US-APU-16 | APU como borrador | Must | Implementado |
| US-APU-17 | Bloqueo del APU tras aprobar | Must | Distinto |
| US-CO-01 | Generación del PDF | Must | Distinto |
| US-CO-02 | Contenido formal | Must | No implementado (AC4, descuento) |
| US-CO-03 | Numeración secuencial | Must | Implementado |
| US-CO-04 | Estado Pendiente de aprobación | Must | Implementado |
| US-CO-05 | Vista previa | Must | Parcial |
| US-CO-06 | Aprobación o devolución | Must | Distinto |
| US-CO-07 | Envío automático | Must | Parcial |
| US-CO-09 | Fecha de envío | Must | Implementado |
| US-CO-10 | Estados tras el envío | Must | No implementado (AC3) |
| US-CO-11 | Reenvío manual | Should | Parcial |
| US-AUTH-01 | Inicio de sesión | Must | Parcial |
| US-AUTH-02 | Expiración por inactividad | Must | No implementado |
| US-AUTH-03 | Registro de accesos | Should | Parcial |

Totales por historia: 14 Implementado, 5 No verificable, 11 Parcial, 11 Distinto, 16 No implementado. "No implementado" no siempre significa que la historia falte entera: basta con que lo esté un solo AC (indicado entre paréntesis).

---

## 2. Los diez puntos de mayor riesgo

**1. Nombres de estados.** Ninguna de las cuatro entidades coincide del todo con la sección 3.6.

| Entidad | SRS v2.0 | Código (valor interno → etiqueta) | Evidencia |
|---|---|---|---|
| Solicitud | Pendiente, Contactada, Descartada | `pendiente` → "Pendiente de revisión", `contactado` → "Contactado", `descartado` → "Descartado". Pestañas del listado: "Por revisar", "Contactadas", "Descartadas", "Todas" | `apps/portal/models.py:24-27`; `apps/requests_mgmt/views.py:23-28` |
| Cita | Programada, Cancelada | **Propuesta, Confirmada, Cancelada** (la antigua "programada" se migró a "confirmada") | `apps/agenda/models.py:7-16` |
| APU | Borrador, Completo, Aprobado | **Borrador, Completo** (no existe "Aprobado") | `apps/apu/models.py:12-14` |
| Cotización | Pendiente de aprobación, En corrección, Aprobada, Enviada | Pendiente de aprobación, **Rechazada**, Aprobada, Enviada | `apps/quotations/models.py:28-32` |

**2. Indicador "siguiente paso".** Existe y es derivado, como dice el SRS, pero tiene **3 pasos**: "Visita técnica", "Armar APU" y "Enviar cotización". El listado muestra además "Completada" o "Descartada" (`apps/requests_mgmt/flujo.py:72-117`, `templates/requests_mgmt/solicitud_list.html:89-97`). Los seis valores del SRS (Revisar, Agendar visita, Visita programada, Elaborar APU, Cotización en aprobación, Cotización enviada) no aparecen. El docstring de `flujo.py:8-14` explica que antes eran 6 pasos y se fusionaron.

**3. Fases del árbol.** El código las llama **Fase 1 "árbol de necesidad"** (categoría → submenú → servicio, más cantidad y modalidad), **Fase 2 "identificación de roles"** (interna y silenciosa) y **Fase 3 "captura de contacto"**. Esta última incluye ubicación, zona, dirección, área, plazo, observaciones, nombre, celular, correo y horario de la visita (`conversation_manager.py:8-14, 68-94`). No hay una fase de "detalle del proyecto" separada del contacto.

**4. Campos de la Solicitud al cerrar** (`apps/chatbot/views.py:76-103`):

| Dato del SRS | ¿Se guarda? | Dónde |
|---|---|---|
| Servicios | Sí | `servicio_ids`, `servicios_detalle`, `descripcion`, `categoria_servicio` |
| Cantidades | Sí, por servicio (solo los cobrados por m² o ml) | `servicios_detalle[].area_o_longitud` |
| Modalidad | Sí, por servicio | `servicios_detalle[].preferencia_precio` |
| Estimación | Sí, **congelada** (JSON con rangos mín–máx) | `precio_total_solo_mano_obra`, `precio_total_con_materiales`, `servicios_detalle[]` |
| Municipio y zona | Sí | `ubicacion_municipio`, `ubicacion_zona` |
| Viáticos | Sí | `aplica_viaticos` |
| Urgencia | Sí (NORMAL o CRÍTICA, solo a partir de "observaciones") | `urgencia_detectada` |
| Franjas horarias | **No en la Solicitud.** Se crea una Cita con la única franja elegida | `Appointment.fecha_hora`, `Appointment.preferencia_horario_cliente` |
| Conversación | Sí | `conversacion_chatbot` + FK `session` |
| Perfil | **No** | `ChatSession.mode` guarda solo el modo del turno actual (intake/ai) |
| Extra, no está en el SRS | Sí | `direccion`, `area_m2`, `plazo_dias`, `roles_identificados`, `cotizacion_tras_visita`, `creado_por_ip` |

La estimación se congela porque se guarda como valor y no como referencia. Sale de `arbol_servicios.json` y no del catálogo del APU.

**5. Aprobación de la cotización.** No existe "Devolver" ni "En corrección". Hay tres acciones (`templates/quotations/quotation_detail.html:104-131`):
- "Aprobar y enviar", que aprueba y envía en un solo paso.
- "Volver a editar el APU", que pasa la cotización a `rechazada` con un comentario fijo y el APU a borrador.
- "Rechazar con un comentario", con comentario obligatorio; el APU vuelve a borrador.

Al regenerar se conserva el número. Al aprobar, el APU queda "Completo" y la edición de líneas devuelve 403. Sin embargo, `APUVolverBorradorView` (`apps/apu/views.py:379-384`) **no verifica en el servidor** si la cotización está aprobada o enviada: solo la plantilla oculta el botón (`apu_build.html:19`).

**6. Envío de la cotización.**
- PDF adjunto: sí (`email.py:22-27`).
- Enlace público con UUID: existe (`config/urls.py:16`, `views.py:299-314`), pero **no va en el correo**, solo en el mensaje de WhatsApp.
- Enlace de WhatsApp: sí (`views.py:132-143`).
- Fecha de envío: sí, y se actualiza al reenviar (`views.py:272-276`).
- Reenvío: sí, sin diálogo de confirmación.

**7. Agenda.**
- La cita la crea el chatbot en estado "Propuesta" con la franja de lunes que eligió el cliente. El admin la ajusta (solo franjas libres de los próximos lunes) y la confirma.
- Reprogramar = elegir otra franja.
- Cancelación lógica sin motivo.
- La notificación al cliente es **manual** (botones de WhatsApp o correo); el correo automático solo va al equipo.
- `google_event_id` existe como campo reservado, sin integración (`apps/agenda/models.py:59-61`).

**8. Catálogo y APU.** Importación CSV, historial de precios y fecha de última actualización: **implementados por completo**. No hay tarifas de mano de obra por actividad: la mano de obra es un ítem del catálogo con `tipo=mano_de_obra`. Tampoco hay recargos por zona ni AIU dedicados: hay un modelo genérico `CostParameter` que se marca a mano en cada APU.

**9. Autenticación.** No hay expiración por inactividad: no existe `SESSION_COOKIE_AGE` ni `SESSION_SAVE_EVERY_REQUEST`, así que Django usa 2 semanas por defecto. Los accesos exitosos y fallidos se registran con IP en un log inmutable, que se consulta solo desde `/admin/`. **No hay bloqueo tras 5 intentos** (RNF-SEG-07).

**10. Verificación de precios y datos restringidos.** La verificación existe y es determinista (`rag_pipeline.py:126-169`). Compara contra `arbol_servicios.json` solo cuando `servicio_matcher` identifica el servicio; si no, compara contra el texto recuperado. Ante una discrepancia no corrige la cifra: reemplaza toda la respuesta por un mensaje fijo. **No hay ningún control** sobre costos internos, márgenes ni datos de otros clientes.

---

## 3. Diferencias que obligan a corregir el SRS

Cada entrada tiene tres partes: lo que dice el SRS, lo que hace el código y una propuesta de redacción. Si el comportamiento real no le sirve al proyecto, en lugar de corregir el SRS hay que pasar el ítem a la sección 5.

### 3.1 Modelo de estados (sección 3.6, Tabla LXX y Tabla III)

**D-01. Estados de la Cita**
- *SRS:* "Cita: Programada, Cancelada. Se crea como Programada."
- *Código:* `Propuesta`, `Confirmada`, `Cancelada`. Nace "Propuesta" (la crea el chatbot con la franja del cliente) y pasa a "Confirmada" con el botón "Confirmar visita".
- *Propuesta:* "Cita | Propuesta, Confirmada, Cancelada | Se crea como Propuesta al cerrar el flujo del chatbot, con la franja elegida por el cliente o sin fecha. El administrador la confirma (Confirmada), la reprograma eligiendo otra franja o la cancela (Cancelada) sin borrarla."

**D-02. Estados del APU**
- *SRS:* "Borrador, Completo, Aprobado… a Aprobado, de solo lectura, cuando se aprueba la cotización."
- *Código:* solo `Borrador` y `Completo`. El bloqueo se deriva de que esté en Completo y de la cotización asociada.
- *Propuesta:* "APU | Borrador, Completo | Pasa a Completo al generar la cotización; en Completo es de solo lectura. Vuelve a Borrador cuando la cotización se rechaza o se retira antes de aprobarse." Si se mantiene "Aprobado", hay que implementarlo (ver P-08).

**D-03. Estados de la Cotización**
- *SRS:* "Pendiente de aprobación, En corrección, Aprobada, Enviada."
- *Código:* `Pendiente de aprobación`, `Rechazada`, `Aprobada`, `Enviada`.
- *Propuesta:* "Cotización | Pendiente de aprobación, Rechazada, Aprobada, Enviada | Pendiente pasa a Aprobada (y de inmediato se intenta el envío) o a Rechazada con comentario obligatorio; al regenerarse conserva su número y vuelve a Pendiente. Aprobada pasa a Enviada cuando el correo sale; si falla, queda Aprobada con el error visible para reenviar."

**D-04. Etiquetas de la Solicitud**
- *SRS:* "Pendiente, Contactada, Descartada."
- *Código:* "Pendiente de revisión", "Contactado", "Descartado". En el listado: "Por revisar", "Contactadas", "Descartadas".
- *Propuesta:* unificar con el código, o cambiar los `TextChoices` (`apps/portal/models.py:24-27`) para que digan "Pendiente", "Contactada" y "Descartada". Como es un cambio de etiqueta, no requiere migración de datos.

**D-05. Indicador "siguiente paso"**
- *SRS:* "Revisar, Agendar visita, Visita programada, Elaborar APU, Cotización en aprobación, Cotización enviada."
- *Código:* `Visita técnica`, `Armar APU`, `Enviar cotización` (cada uno pendiente, en curso o hecho), más "Completada" y "Descartada". Los pasos se evalúan por separado: se puede armar el APU antes de la visita.
- *Propuesta:* "Siguiente paso (derivado) | Visita técnica, Armar APU, Enviar cotización, Completada | Es el primer paso no terminado: Visita técnica termina con la cita Confirmada; Armar APU, con un APU Completo; Enviar cotización, con una cotización Enviada. Una solicitud Descartada no tiene siguiente paso."

**D-06. Transición a Contactada**
- *SRS (Tabla LXX y US-GS-12):* "Pendiente pasa a Contactada al aprobarse."
- *Código:* la solicitud pasa a "Contactado" **automáticamente** al confirmar la cita, al avisar al cliente por WhatsApp o correo, o al enviar la cotización (`apps/agenda/views.py:36-43`, `apps/quotations/views.py:281-296`). También se puede cambiar a mano con el select de estado.
- *Propuesta:* "Pendiente pasa a Contactada cuando el administrador confirma la visita, le avisa al cliente o le envía la cotización, o cuando la cambia manualmente en la gestión interna."

### 3.2 Chatbot

**D-07. US-CB-03 AC1 y US-CB-13 AC3 (opciones iniciales)**
- *SRS:* tras la bienvenida, botones con al menos dos caminos (dudas o visita).
- *Código:* la bienvenida no trae botones (`static/js/chat.js:313-315`). El usuario escribe y el enrutador clasifica.
- *Propuesta para corregir el SRS:* "DADO que el usuario recibe el mensaje de bienvenida, CUANDO lo lee, ENTONCES el mensaje le indica que puede escribir su duda o pedir una cotización." Recomiendo implementarlo en lugar de corregir el SRS (P-01): cuesta poco y es la base del perfilamiento.

**D-08. US-CB-03 AC3 (enrutamiento al asesor)**
- *SRS:* las preguntas generales van al asesor RAG.
- *Código:* primero se prueban FAQ de reglas, con respuesta fija (`router.py:314-335`). Solo lo no reconocido, o una petición explícita, va al RAG.
- *Propuesta:* "…ENTONCES lo responde con la base de preguntas frecuentes del motor de reglas o, si no la reconoce, con el asesor informativo de US-CB-04."

**D-09. US-CB-03 AC4 y US-CB-04 AC6 (botones del asesor)**
- *SRS:* "Solicitar visita" y "Hacer otra pregunta".
- *Código:* un solo botón, "Quiero cotizar" (`router.py:63, 368-371`), y un gancho de texto del sistema. Si el asesor no está disponible, no hay botón.
- *Propuesta:* "…ENTONCES va acompañada de un gancho comercial y del botón «Quiero cotizar», que lleva al flujo guiado sin perder el historial."

**D-10. US-CB-03 AC5 (perfil registrado)**
- *SRS:* el perfil queda registrado en la sesión.
- *Código:* `ChatSession.mode` (intake/ai) refleja el modo del turno actual y se sobrescribe.
- *Propuesta:* "…ENTONCES el modo de atención actual (reglas o asesor IA) queda registrado en la sesión." Si se quiere el análisis por perfil, ver P-04.

**D-11. US-CB-04 AC5 (fechas de visita en el asesor)**
- *SRS:* no propone fechas y dice que el equipo confirma tras revisar.
- *Código:* el prompt prohíbe proponer fechas, pero le indica decir que las visitas son los lunes de 8 a 19 h y que el cliente elige el horario en el último paso (`prompts.py:141-161`).
- *Propuesta:* "…ENTONCES no propone fechas concretas: explica que las visitas técnicas se realizan los lunes entre 8 a. m. y 7 p. m., que el horario se elige en el último paso de la solicitud y que el equipo de p8 lo confirma después."

**D-12. US-CB-05 AC1 y Tabla II (fases)**
- *SRS:* "identificación del servicio, detalle del proyecto y captura de contacto."
- *Código:* "árbol de necesidad", "identificación de roles (interna)" y "captura de contacto". Cantidad y modalidad se piden en la Fase 1, por servicio; ubicación, dirección, área y plazo, en la Fase 3.
- *Propuesta:* "…avanza en tres fases: (1) árbol de necesidad, en la que el usuario elige categoría, servicio, cantidad y modalidad de cada servicio y puede agregar varios; (2) identificación interna de los roles técnicos requeridos, que no se muestra al usuario; (3) captura de datos del proyecto y de contacto (municipio, zona, dirección, área, plazo, observaciones, nombre, celular, correo y horario de la visita)." Hay que aplicar el mismo cambio en la Tabla II, la sección 2.1 y la introducción del módulo 2.

**D-13. US-CB-05 AC4 (Volver)**
- *Código:* en la Fase 3, "Volver" borra la respuesta del campo al que se regresa, y desde la primera pregunta descarta todos los datos de contacto (`conversation_manager.py:730-774`).
- *Propuesta:* "…ENTONCES regresa al paso anterior; en los menús del árbol se conservan las selecciones previas y en la captura de datos se vuelve a preguntar el dato anterior."

**D-14. US-CB-06 AC1 (cantidad)**
- *Código:* la cantidad se pide solo para servicios cobrados por m² o ml. Los de unidad o paquete no la piden (`conversation_manager.py:924-926`).
- *Propuesta:* "…ENTONCES, para los servicios cobrados por m² o ml, pide la cantidad (con medidas de ejemplo como botones) y solo acepta números positivos; los cobrados por unidad o paquete se estiman por unidad."

**D-15. US-CB-06 AC4 (urgencia)**
- *Código:* palabras clave detectadas solo en el campo "observaciones" (`conversation_manager.py:1440-1445`).
- *Propuesta:* "DADO que el usuario expresa urgencia en el campo de observaciones…"

**D-16. US-CB-06 AC5 (franjas)**
- *SRS:* entre dos y tres franjas preferidas, como preferencias.
- *Código:* el cliente elige **una** franja de 2 h de los próximos 4 lunes en un selector con disponibilidad real. Se crea una Cita "Propuesta" con esa fecha y el cierre dice "separé tu visita técnica para el lunes…" (`conversation_manager.py:83-93, 1463-1508`).
- *Propuesta:* "DADO que el chatbot llega al último paso, CUANDO muestra la disponibilidad, ENTONCES ofrece en un menú las franjas libres de 2 horas de los próximos cuatro lunes; el usuario elige una, que queda reservada como cita Propuesta pendiente de confirmación por p8. Si no hay franjas libres, la solicitud se registra sin horario."

**D-17. US-CB-06 AC6 (estimación)**
- *Código:* la estimación (rangos mín–máx por servicio y total) se muestra **al cerrar el árbol, antes** de pedir ubicación y contacto (`conversation_manager.py:1251-1288`).
- *Propuesta:* "DADO que el usuario terminó de elegir servicios, CUANDO pasa a la captura de datos, ENTONCES el chatbot muestra el rango estimado de cada servicio (tarifa de la fuente estructurada por cantidad) y el total, con la aclaración de que es referencial…"

**D-18. US-CB-09 AC3 (confirmación)**
- *Código:* con franja elegida dice "separé tu visita técnica para el lunes X… nuestro equipo te contactará para confirmarla". No menciona correo ni WhatsApp.
- *Propuesta:* "…ENTONCES indica la franja elegida y que el equipo la contactará para confirmarla; si no eligió franja, que el equipo lo contactará para acordar la visita."

**D-19. US-CB-08 AC1 y AC2 + US-GS-01 AC6 (salto de campos)**
- *Código:* tras 2 intentos inválidos el campo se salta y la solicitud se crea igual (`conversation_manager.py:316, 1403-1412`).
- *Propuesta para el SRS:* "…si el dato sigue siendo inválido tras dos intentos, el chatbot continúa y lo marca como pendiente de confirmar." Recomiendo implementarlo en lugar de corregir el SRS para correo **y** celular (P-06): una solicitud sin ningún medio de contacto no sirve.

### 3.3 Solicitudes y agenda

**D-20. US-GS-01 AC2 (UUID)**
- *Código:* la Solicitud usa un entero autoincremental (`BigAutoField`); el UUID lo tiene `ChatSession.session_id`.
- *Propuesta:* "…ENTONCES recibe automáticamente un identificador único asignado por la base de datos (consecutivo), sin colisiones…"

**D-21. US-GS-01 AC1 y AC5 (campos)**
- *Propuesta:* "…crea una solicitud con datos de contacto, dirección del predio, servicios seleccionados con cantidad y modalidad, estimación desglosada, municipio y zona, indicador de viáticos, indicador de urgencia, área, plazo deseado y observaciones; y crea una cita Propuesta con la franja elegida." Para el AC5: "…la transcripción completa de la conversación queda almacenada y asociada a ella."

**D-22. US-GS-02 AC1, AC2 y AC4 (detalle)**
- *Código:* secciones "Lo que pidió el cliente", "Conversación con el chatbot", "Contacto", "Visita técnica", "APU y cotización" y "Gestión interna". Las acciones son botones WhatsApp, Llamar y Correo arriba, un select de estado con "Guardar", y "Agendar visita" solo si no hay cita activa.
- *Propuesta AC1:* "…ve las secciones Lo que pidió el cliente (servicios, estimación, ubicación, plazo y observaciones), Contacto, Visita técnica (con la preferencia horaria del cliente), APU y cotización, Gestión interna y Conversación; la urgencia y los viáticos se muestran como etiquetas."
- *Propuesta AC4:* "…dispone en la misma vista de la gestión del estado (Pendiente, Contactada o Descartada, con motivo obligatorio al descartar) y del acceso a la cita."

**D-23. US-GS-06 (listado)**
- *Propuesta AC1:* "…ve las columnas: fecha de recepción, cliente (con teléfono y etiqueta de urgencia), servicio, ubicación, valor estimado de mano de obra y siguiente paso."
- *Propuesta AC2:* "…por defecto se muestran las solicitudes Pendientes, con las urgentes primero y luego por fecha de creación descendente."

**D-24. US-GS-11 AC1**
- *Propuesta:* "DADO que hay más de 25 solicitudes…" y quitar "configurable". La otra opción es mover `paginate_by` a settings.

**D-25. US-GS-12 (aprobar)**
- *SRS:* botón "Aprobar", diálogo de confirmación e historial con usuario y fecha.
- *Código:* no hay botón ni confirmación. El estado se cambia en el select, o lo cambia el sistema (D-06). No hay historial.
- *Propuesta:* reescribir la historia como "Marcar solicitud como contactada", con AC: "puede cambiar el estado a Contactada desde la gestión interna" y "el sistema la marca Contactada automáticamente al confirmar la visita, avisarle al cliente o enviarle la cotización". El AC3 (historial) pasa a pendientes (P-09).

**D-26. US-GS-13 AC1 (descartar)**
- *Propuesta:* "DADO que el administrador elige el estado «Descartada» en la gestión interna, CUANDO lo selecciona, ENTONCES aparece un campo de texto obligatorio para el motivo y la opción de avisar al cliente."

**D-27. US-GS-14 (notificación de descarte)**
- *SRS:* correo automático en menos de 1 minuto y **sin** el motivo interno.
- *Código:* el aviso es **opcional** (No avisarle, WhatsApp o correo) y **sí incluye el motivo**, que se presenta como texto para el cliente (`avisos.py:25-28`, `models.py:78-85`, `test_descarte.py:46`).
- *Propuesta:* "AC1: DADO que el administrador descarta una solicitud, CUANDO elige avisar al cliente, ENTONCES puede hacerlo por correo (envío inmediato) o por WhatsApp (enlace con el mensaje precargado). AC3: el mensaje incluye el motivo del descarte, que el administrador redacta pensando en el cliente." Es una **decisión de negocio**: si el dueño quiere un motivo interno separado, hay que implementarlo (P-10).

**D-28. US-GS-16 AC3**
- *Código:* responde 302 con un mensaje flash, no 400/403.
- *Propuesta:* "…ENTONCES rechaza el cambio, conserva el estado Descartada y muestra un mensaje explicativo." También se puede cambiar el código para devolver 400.

**D-29. US-GS-17 (programación)**
- *Propuesta AC1:* "DADO que el chatbot registra una solicitud, CUANDO se crea, ENTONCES se crea también una cita Propuesta con la franja elegida por el cliente (o sin fecha), y el administrador la abre desde la solicitud."
- *Propuesta AC2:* "…ve la preferencia horaria del cliente, la dirección y un selector de franjas libres de 2 horas de los próximos lunes."
- *Propuesta AC5:* "…ENTONCES la cita pasa a Confirmada y el paso Visita técnica queda completado."
- *Propuesta AC6:* "…ENTONCES se notifica al equipo por correo y el panel ofrece botones para avisar al cliente por WhatsApp (mensaje precargado) o por correo."
- *Propuesta AC7:* "DADO que la solicitud está Descartada…"

**D-30. US-GS-18 (agenda)**
- *Propuesta AC2:* "…puede filtrar por Sin horario, Por confirmar o Confirmadas, buscar por cliente o dirección y consultar las pasadas o canceladas."
- *Propuesta AC3:* "…ENTONCES solo puede elegir franjas libres futuras y el panel ofrece el aviso «reprogramada» por WhatsApp o correo."
- *Propuesta AC4:* "…cuando la cancela, ENTONCES pasa a Cancelada sin borrarse; no se puede cancelar si ya existe un APU."
- AC5: dejarlo explícitamente como **diferido** (sección 2.6), no como AC.

### 3.4 APU y catálogo

**D-31. US-APU-07 (tarifas de mano de obra)**
- *Código:* la mano de obra son ítems del catálogo con `tipo = Mano de obra`, agrupados por categoría.
- *Propuesta AC1:* "…ENTONCES puede registrar y editar ítems de tipo Mano de obra (por actividad, con su unidad y precio) en el mismo catálogo." AC2 a AC4 quedan como están.

**D-32. US-APU-08 y US-APU-10 (recargos y AIU)**
- *Código:* parámetros genéricos (porcentaje o valor fijo sobre materiales, mano de obra, servicios o total) que se marcan a mano en cada APU y se congelan al marcarlos.
- *Propuesta:* fusionar ambas historias en "Parámetros de costo": "puede definir parámetros porcentuales o de valor fijo (p. ej. Administración, Imprevistos, Utilidad, Recargo zona rural) y elegir sobre qué subtotal aplican"; "al construir un APU, el administrador marca los que aplican y el total se recalcula al instante"; "el valor queda congelado en el APU al marcarlo". Si el recargo automático por zona y el AIU por defecto son requisitos firmes, ver P-11 y P-12.

**D-33. US-APU-13 AC2 (insumos por ítem)**
- *Código:* lista plana de líneas por servicio, sin la estructura ítem → insumos.
- *Propuesta:* "DADO que un servicio del APU tiene varias líneas, CUANDO están ingresadas, ENTONCES el sistema muestra el subtotal por tipo (materiales, mano de obra, servicios) y el total del APU."

**D-34. US-APU-17 AC3 (indicador "Aprobado")**
- *Propuesta:* "…ve un indicador de que el APU está completo y bloqueado porque su cotización fue aprobada." También hay que corregir el bloqueo en el servidor (P-08).

### 3.5 Cotizaciones

**D-35. US-CO-01 AC3**
- *Código:* "Enviar cotización" desde el APU lo marca Completo automáticamente.
- *Propuesta:* "DADO que el APU no tiene ninguna línea, CUANDO el administrador intenta generar la cotización, ENTONCES el sistema no lo permite; al generarla, el APU pasa a Completo."

**D-36. US-CO-02 AC2 y AC3**
- *Propuesta AC2:* "…contiene la tabla de líneas, los subtotales de materiales, mano de obra y servicios, los parámetros de costo aplicados y el total."
- *Propuesta AC3:* "…incluye condiciones de pago y vigencia de 30 días." Hay que decidir si el IVA, la firma o sello y el descuento (AC4) van a pendientes o se retiran (P-13).

**D-37. US-CO-06 (aprobación o devolución)**
- *Propuesta:* renombrar la historia a "Aprobación o rechazo de la cotización".
- AC1: "…están disponibles «Aprobar y enviar», «Volver a editar el APU» y «Rechazar con comentario»."
- AC2: "…ENTONCES la cotización pasa a Aprobada, se registran fecha y usuario y se intenta el envío de inmediato."
- AC3: "…ENTONCES la cotización pasa a Rechazada, el APU vuelve a Borrador y el comentario queda visible en la cotización; al regenerarla conserva su número."
- Hay que corregir también el Apéndice A, que hoy dice "agregó la devolución con comentario".

**D-38. US-CO-07 AC4**
- *Propuesta:* "…el PDF va adjunto como COT-AAAA-NNNN.pdf; el enlace público de descarga con token UUID se comparte por WhatsApp." También se puede agregar el enlace al correo (P-14, una línea en `email.py`).

**D-39. US-CO-10 AC1 y AC2**
- *Propuesta:* "…la cotización cambia a Enviada, la solicitud queda Completada en el indicador de siguiente paso y, si seguía Pendiente, pasa a Contactada."

**D-40. US-CO-05 AC1**
- *Propuesta:* "…el administrador identifica las pendientes por su etiqueta de estado y desde el contador del tablero." También se puede agregar el filtro (P-15).

### 3.6 Autenticación, roles y restricciones

**D-41. Rol Trabajador** (sección 2.3, módulo 6, Apéndice A)
- *SRS:* rol eliminado.
- *Código:* siguen los grupos "Administrador Principal" y "Trabajador", y varias vistas distinguen permisos por rol (`apps/admin_panel/roles.py:8-11`, `mixins.py:34-61`, `apu/views.py:229-251`, plantillas con `can_write`).
- *Propuesta:* agregar en 2.3: "El código conserva un grupo técnico Trabajador sin usuarios asignados; todas las operaciones descritas las ejecuta el Administrador Principal." La otra opción es retirarlo del código (P-16).

**D-42. US-AUTH-03 AC3**
- *Propuesta:* "…puede consultarlo en el administrador de Django, filtrado por usuario, resultado y fecha, y buscar por IP."

**D-43. Tabla LXIV y sección 2.4 (pila)**
- *SRS:* PostgreSQL y Docker sobre Railway o Render.
- *Código:* SQLite en desarrollo, sin Dockerfile, más DRF y drf-spectacular (OpenAPI en `/api/docs/`). WeasyPrint requiere el runtime GTK3.
- *Propuesta:* "PostgreSQL en producción y SQLite en desarrollo"; quitar Docker o pasarlo a requisito diferido; agregar "Django REST Framework y drf-spectacular para la documentación OpenAPI".

**D-44. Interfaz de comunicación (3.1.4)**
- *SRS:* "{reply, options: [{label, value}]}".
- *Código:* `{reply, session_id, mode, options, selector}` (`apps/chatbot/views.py:117-128`). `selector` es el menú agrupado de franjas.
- *Propuesta:* documentar el contrato completo.

---

## 4. Funcionalidad en el código sin historia en el SRS

| # | Funcionalidad | Evidencia | Comentario |
|---|---|---|---|
| F-01 | Sección educativa "Aprende" (artículos en Markdown con slug estable) y comando `load_articulos` | `apps/portal/models.py:214-258`; `apps/portal/urls.py:11-12`; `apps/portal/management/commands/load_articulos.py` | Merece una historia en el módulo 1. |
| F-02 | Glosario: el chatbot resalta términos técnicos y los enlaza a "Aprende" | `apps/chatbot/engine/glosario.py` | Historia de soporte a US-CB-04. |
| F-03 | Página de cobertura geográfica | `apps/portal/urls.py:13`; `templates/portal/coverage.html` | El SRS solo nombra Portal, Proyectos, Nosotros y legales. |
| F-04 | Páginas de Servicios (remodelación y construcción) y Cómo trabajamos | `apps/portal/urls.py:7-10` | No tienen historia propia. |
| F-05 | Botón flotante de WhatsApp en todas las páginas | `templates/base.html:107` | |
| F-06 | Página de chat a pantalla completa `/chatbot/` | `apps/chatbot/urls.py:5` | |
| F-07 | Reserva de franja de visita en el chatbot con disponibilidad real (lunes, 2 h, 4 semanas) y control de choques | `apps/agenda/disponibilidad.py`; `apps/agenda/services.py` | Es central y el SRS la describe como "preferencias". |
| F-08 | Correo al equipo cuando entra una solicitud nueva | `apps/agenda/email.py:17-41`; `apps/chatbot/views.py:151-158` | |
| F-09 | Botón "Más información" del servicio dentro del árbol (consulta al RAG sin salir del flujo) | `conversation_manager.py:1098-1176`; `router.py:215-247` | |
| F-10 | Botón "Tengo una duda, hablar con el asesor" dentro del árbol y retorno "Retomamos donde quedamos" | `conversation_manager.py:119,478-491,806-815` | |
| F-11 | Memoria de tema de sesión y confirmación "¿Es sobre X?" | `router.py:102-134`; `conversation_manager.py:499-520` | |
| F-12 | Desambiguación por texto libre dentro del árbol | `conversation_manager.py:892-912` | |
| F-13 | Medidas de ejemplo como botones para quien no conoce el área | `apps/chatbot/engine/rules/medidas_ejemplo.py` | |
| F-14 | Captura de plazo deseado, área y dirección del predio | `conversation_manager.py:68-82` | |
| F-15 | Comando "nueva" para iniciar otra solicitud en la misma sesión | `conversation_manager.py:370-386` | |
| F-16 | Tablero del panel con KPI, flujo por paso y acciones pendientes | `apps/admin_panel/views.py:34-125` | |
| F-17 | Contador de solicitudes pendientes en el menú lateral | `apps/admin_panel/mixins.py:73-90` | |
| F-18 | Filtro "Solo urgentes" y filtro por paso (`?paso=`) en el listado de solicitudes | `apps/requests_mgmt/views.py:44-66` | |
| F-19 | Notas internas de la solicitud | `apps/portal/models.py:73-77` | |
| F-20 | Barra de flujo ("qué sigue") compartida entre solicitud, cita, APU y cotización | `apps/requests_mgmt/flujo.py:170-247`; `templates/requests_mgmt/_flujo.html` | |
| F-21 | Medidas de la visita en el APU (superficie, perímetro y otros tipos, con cálculo) | `apps/apu/models.py:126-145`; `apps/apu/mediciones.py` | |
| F-22 | Recomendaciones de ítems del catálogo por servicio (palabras clave) | `apps/apu/recomendaciones.py`; `apps/catalog/models.py:55-58` | |
| F-23 | "Referencia del chatbot": convierte la estimación del cliente en líneas sugeridas del APU | `apps/apu/sugerencias.py` | |
| F-24 | APU creado desde la solicitud con datos precargados y agrupación por servicio | `apps/apu/views.py:254-293,49-69` | |
| F-25 | Líneas libres en el APU (sin ítem del catálogo) | `apps/apu/views.py:486-542` | |
| F-26 | Aviso de "revisar vigencia" para precios con más de 90 días | `apps/catalog/models.py:7-13` | Complementa US-APU-03. |
| F-27 | Categorías del catálogo con activación y desactivación | `apps/catalog/models.py:16-26`; `apps/catalog/views.py:174-203` | |
| F-28 | Búsqueda y orden en los listados de APU y Cotizaciones | `apps/admin_panel/listados.py`; `apps/apu/views.py:229-251`; `apps/quotations/views.py:31-46` | |
| F-29 | Envío de la cotización en un paso desde el APU ("Enviar sin revisar") | `apps/apu/views.py:339-376`; `templates/apu/_enviar_cotizacion.html:36-39` | |
| F-30 | Bloqueo de cambios en una cita cuya visita ya se hizo (existe APU) | `apps/agenda/models.py:76-86`; `apps/agenda/forms.py:75-82` | |
| F-31 | Comando `limpiar_agenda` | `apps/agenda/management/commands/limpiar_agenda.py` | |
| F-32 | Comando `load_projects` (portafolio desde texto) | `apps/portal/management/commands/load_projects.py` | |
| F-33 | API documentada con OpenAPI (Swagger y ReDoc) | `config/urls.py:20-23`; `config/settings/base.py:133-145` | Expuesta públicamente: conviene revisarlo. |
| F-34 | Registro CSV de precios descartados por la verificación | `chatbot_p8/src/rag_pipeline.py:95-123` | Útil como evidencia de RNF-IA-01 en el trabajo de grado. |
| F-35 | Menú de prueba del protocolo de botones ("test menu"), activo en desarrollo | `apps/chatbot/engine/router.py:165-179`; `config/settings/development.py:6` | Código de depuración; retirarlo. |

---

## 5. Pendientes de implementación (por prioridad MoSCoW)

Aquí están los "No implementado" que sí deberían existir según el SRS, más dos "Parcial" con riesgo de integridad o seguridad. Donde la sección 3 propone corregir el SRS, el ítem solo hace falta si se decide mantener la redacción actual.

### Must Have

| ID | Pendiente | Origen | Esfuerzo estimado |
|---|---|---|---|
| P-01 | Botones iniciales tras la bienvenida ("Tengo una duda" / "Quiero cotizar o solicitar visita") | US-CB-03 AC1, US-CB-13 AC3 | Bajo: `chat.js:313-315` + opciones en el contexto |
| P-02 | Aviso de tratamiento de datos (Ley 1581) con enlace a la política al iniciar la captura de contacto | US-CB-07 AC3, RNF-SEG-08 | Bajo: texto en `_cerrar_fase1_e_iniciar_contacto` |
| P-03 | Confirmación del resumen del proyecto y de los datos de contacto antes de registrar | US-CB-06 AC7, US-CB-07 AC2 | Medio: dos pasos nuevos en la FSM |
| P-04 | Regla y control para información restringida (costos internos, márgenes, datos de otros clientes) | US-CB-04 AC4 | Bajo (prompt) a medio (filtro determinista) |
| P-05 | Aviso al seleccionar servicios que solo se cotizan con materiales incluidos | US-CB-05 AC7 | Bajo, si el dato existe en `arbol_servicios.json` |
| P-06 | No cerrar la solicitud sin al menos un medio de contacto válido (celular o correo) | US-CB-08, US-GS-01 AC6 | Bajo |
| P-07 | Expiración de la sesión del panel por inactividad, con mensaje al volver | US-AUTH-02 | Bajo: `SESSION_COOKIE_AGE`, `SESSION_SAVE_EVERY_REQUEST` + mensaje en el login |
| P-08 | Bloqueo del APU en el servidor cuando su cotización está Aprobada o Enviada (hoy `volver-a-borrador` lo reabre con un POST directo) | US-APU-17 AC1 y AC4 (Parcial) | Bajo: validación en `APUVolverBorradorView` |
| P-09 | Historial de cambios de estado de solicitud y cotización (usuario y fecha) | US-GS-12 AC3, US-GS-13 AC4, US-CO-10 AC3 | Medio: modelo de eventos o señales |
| P-10 | Motivo de descarte interno separado del mensaje al cliente, si se mantiene US-GS-14 AC3 | US-GS-14 AC3 | Bajo, pero requiere decisión de negocio |
| P-11 | Recargo automático por zona o distancia a partir de `ubicacion_zona` y municipio | US-APU-08 AC2 a AC4 | Medio |
| P-12 | Confirmación explícita al guardar un porcentaje mayor a 100 % y validación de negativos | US-APU-08 AC3 | Bajo |
| P-13 | Línea de descuento en el APU y el PDF; IVA y firma o sello (o retirarlos del SRS) | US-CO-02 AC2 a AC4 | Medio |
| P-14 | Enlace público de descarga (UUID) también en el correo de la cotización | US-CO-07 AC4 | Bajo |
| P-15 | Filtro por estado en el listado de cotizaciones | US-CO-05 AC1 | Bajo |
| P-16 | Acción explícita para actualizar el APU en borrador con los precios vigentes del catálogo | US-APU-13 AC3 | Medio |
| P-17 | Pantalla de resumen antes de confirmar la visita | US-GS-17 AC4 | Bajo |
| P-18 | Enlaces a redes sociales en el pie de página | US-PP-04 AC2 | Bajo: requiere las URL de p8 |
| P-19 | Redirección a HTTPS con HSTS en producción | RNF-SEG-01 | Bajo: settings de producción |

### Should Have

| ID | Pendiente | Origen | Esfuerzo estimado |
|---|---|---|---|
| P-20 | Bloqueo de cuenta 15 min tras 5 intentos fallidos (el log ya existe) | RNF-SEG-07 | Bajo a medio (django-axes o lógica sobre `RegistroAcceso`) |
| P-21 | Reorientación progresiva ante mensajes fuera de tema repetidos | US-CB-11 AC3 | Bajo: contador en `SesionChat` |
| P-22 | Retirar el rol Trabajador del código (o documentarlo, ver D-41) | Sección 2.3 | Medio: tocar permisos de varias vistas |
| P-23 | Entorno reproducible con Docker Compose | RNF-PT-01 | Medio |
| P-24 | Protección CSRF en los endpoints POST del chatbot (hoy `csrf_exempt`) | RNF-SEG-03 | Bajo: token en `chat.js` |

### Could Have

| ID | Pendiente | Origen | Esfuerzo estimado |
|---|---|---|---|
| P-25 | Integración con Google Calendar usando el campo reservado `google_event_id` | US-GS-18 AC5 | Alto: proyecto en Google Cloud y OAuth |
| P-26 | Registrar el perfil (interesado o proyectado) en la sesión y en la solicitud para análisis | US-CB-03 AC5, US-GS-01 AC5 | Bajo |

---

## 6. Observaciones finales

1. **Qué conviene decidir primero.** Antes de reescribir el SRS hay que confirmar con el dueño tres decisiones de negocio que el código tomó por su cuenta: el motivo del descarte que ve el cliente (D-27), la reserva de una sola franja de lunes en lugar de 2 o 3 preferencias (D-16) y la aprobación implícita de la solicitud (D-06 y D-25). El resto de las diferencias son de nomenclatura o de detalle.
2. **Tabla III (flujo comercial).** Los pasos 4b, 5, 8 y 9 hay que reescribirlos con los estados reales (D-01 a D-06). Es la tabla que más leerán los jurados.
3. **Apéndice A.** Atribuye a la v2.0 cambios que no están en el código: la "devolución con comentario" de US-CO-06 y el "indicador de siguiente paso" de seis valores. Hay que alinearlo con la sección 3 una vez corregida.
4. **Evidencia de pruebas.** Para los AC "No verificables" (Lighthouse, tiempos del chatbot, compatibilidad de navegadores, Botium y RAGAS) conviene anexar los reportes de ejecución que ya existen (`chatbot_p8/resultados_*.csv`, `Reporte_Pruebas_Chatbot_p8.docx`) en lugar de dejarlos sin evidencia.
