# Modo conductor (Fase 1)

**Reparto (decisión del dueño, N13):** el **modelo** conduce la conversación
del proyecto (también el saludo): entiende, responde, pregunta datos del
proyecto y propone la cotización. Las **reglas** conducen la **fase de
datos**: consentimiento → nombre → teléfono → correo → ubicación con mapa →
resumen → confirmación → envío, con el consentimiento siempre primero. El
código **valida** cada salida del modelo antes de mostrarla.

Criterios que cumple:

1. Un dato dicho una vez no se vuelve a pedir (ni en otra forma).
2. Ninguna pregunta se repite seguida; un paso se retoma a lo sumo una vez.
3. Una queja, un desahogo o una pregunta nunca consumen ni avanzan un paso.
4. Nada de contacto, dirección ni referencia antes del consentimiento.
5. Sin bucles ni preguntas que resurgen después de pedir una persona, enviar
   la solicitud o despedirse.
6. Si el modelo falla: una frase honesta (sin reglas que interpreten el texto)
   y, a la segunda seguida, una persona.

---

## Verificación (Paso 0)

### Plazos del turno antes del modo conductor

| Límite | Valor | Dónde | Efecto |
|---|---|---|---|
| `ENTENDIMIENTO_PLAZO_S` | **4 s** | `config/settings/base.py`; `entendimiento_modelo._llamar_rotando` | Es el **primer corte**: ese plazo se reparte entre los modelos de la rotación, así que los 8 s de `LLM_TIMEOUT_NUBE_S` nunca llegan a aplicarse en el turno. Con una nube lenta, el turno caía al respaldo a los ~4 s. |
| `LLM_TIMEOUT_NUBE_S` | 8 s | `llm_cliente.llamar_nube` | Corta después del anterior (no actuaba). |
| `LLM_LOCAL_TIMEOUT` | 12 s | `llm_cliente.plazo_turno_local` | Modelo local en el turno. |
| `MODELO_CIRCUITO_*` | 2 fallos seguidos → 3 min sin modelo en la sesión | `circuito_modelo` | Cortacircuitos. |
| Navegador | 180 s | `static/js/chat.js` (`AbortController`) | Muy por encima de los anteriores. |
| Vista / servidor de desarrollo | sin corte | — | No corta antes. En producción, gunicorn corta a los **30 s** por defecto (ver «Tiempos»). |

En modo conductor el turno usa su propio plazo, `LLM_CONDUCTOR_TIMEOUT_S`
(11 s, acotado a 10–12 s), y no pasa por el corte de 4 s.

### Reglas que respondían texto libre sin el modelo

La tabla completa está en `docs/orden_decision_turno.md` («Tres niveles» y
«Manejadores que respondían texto no limpio»). En resumen, con el modo
«reglas» decidían sin el modelo:

| Nivel / manejador | Texto que atendía | Modo conductor |
|---|---|---|
| Nivel 0: botones, opción escrita igual a una visible | evento | Sigue en reglas (evento). |
| Nivel 0: `contacto_persona.atender` (escalera activa) | todo el texto mientras la escalera está activa | Reglas, **salvo** tras «Prefiero contarte aquí»: la frase con la necesidad va al modelo (`contacto_persona.cede_al_modelo`). |
| Nivel 1: `meta_intencion` — pedir persona, cancelar | intención explícita | Sigue en reglas. |
| Nivel 1: `meta_intencion` — queja, «no entiendo», «ya te dije», «no sé las medidas» | texto libre con matiz | **Al modelo** (el validador impide que la queja avance un paso). |
| Nivel 1: reclamo a la empresa (6C) | texto libre | **Al modelo** (si falla, 6C como siempre). |
| Nivel 2: dato válido del paso, sí/no, opción escrita | entrada limpia | Sigue en reglas (formato, sí/no). |
| FAQ corta (≤ 9 palabras) y trabajo exacto del catálogo (≤ 12 palabras) | texto libre corto | **Al modelo**, con DATOS_EMPRESA. |
| `preguntas_turno` (precio), clasificador, máquina de estados | texto libre | **Al modelo**; quedan como red de seguridad. |

---

## Diagnóstico N13 (Paso 0)

Prueba real con la nube (5-dic-2026, canal en Popayán). Estado guardado de la
sesión en `db.mejoras.sqlite3`, leído antes de cambiar código.

### a) Dónde viven consentimiento, mapa, contacto y solicitud

| Dato | Flujo viejo (fuente) | Conductor (antes de N13) | ¿Copia separada? |
|---|---|---|---|
| Consentimiento | `sesion.datos["autorizacion_datos_fecha"]` (lo escribe `ConversationManager._avanzar_arbol_autorizacion`; lo leen `privacidad.autorizo_datos` y la vista) | `capa["conductor"]["general"]["consentimiento"]`, copiado por `conductor_estado.sincronizar` | **Sí**: copia persistida en la capa. |
| Punto del mapa y municipio | `sesion.datos`: `latitud`, `longitud`, `fuente_ubicacion`, `municipio_sugerido`, `ubicacion_municipio`, `ubicacion_zona`, `direccion`, `referencia` | `general["ubicacion"]` y `general["referencia"]`: copia del flujo **o** lo que dijo el cliente al modelo («En popayan», «carrera 5 a con 56») | **Sí, y divergentes**: lo dicho al modelo nunca llegaba a `sesion.datos`, así que el flujo volvió a pedir el mapa, el barrio y la referencia (fallo 5). |
| Contacto | `sesion.datos`: `nombre`, `celular`, `email` | `general["nombre"/"telefono"/"correo"]` (copia) y escritura doble desde las actualizaciones del modelo | **Sí**. |
| Solicitud | `sesion.finalizada`, `sesion.datos["horario_visita_etiqueta"]`, `conversacion_cerrada` | `capa["conductor"]["solicitud"]` (copia) | **Sí**. |

### b) Cuándo salía `conductor_accion_invalida`

Condiciones (`conductor_validador.validar`, ronda N12): la acción no estaba en
`ACCIONES` (`responder`, `preguntar_dato`, `ofrecer_persona`,
`pedir_consentimiento`, `pedir_ubicacion`, `pedir_contacto`, `cerrar`), o era
`preguntar_dato` con un `campo` fuera de `CAMPOS_PREGUNTABLES` (servicio,
cantidad, medida, ubicacion, zona, referencia, plazo).

| Turno de la prueba | Rechazos guardados | Condición que se cumplió |
|---|---|---|
| «barrio alfonso lopez» | `accion_invalida` ×2 (intento y reintento) | `preguntar_dato` con un campo no preguntable: el modelo venía pidiendo calle y nombre. |
| «Francia Cauca» | `accion_invalida` ×2 + `contacto_sin_consentimiento` ×2 | El modelo quiso guardar el nombre (descartado: sin consentimiento) y pedir el celular con `preguntar_dato` (campo `telefono`, no preguntable). |
| «te di mi nombre, de que hablas» | `accion_invalida` ×2 + `sin_evidencia` ×2 | Igual: `preguntar_dato` de un dato de contacto; la actualización citaba un texto que no estaba en el mensaje. |

La acción exacta propuesta no se registraba (solo el código del motivo). Desde
N13 el log guarda la acción propuesta, el modo y el motivo, sin datos
personales.

### c) Manejadores de la red de seguridad que consumían texto libre

Cuando `conductor.atender` devolvía `None`, `_atender` seguía por todo el flujo
viejo:

| Manejador | Qué hizo en la prueba |
|---|---|
| `idea_primero.atender` / `_registrar_especial` | «barrio alfonso lopez» → «Queda anotado como trabajo especial…» y pidió el tamaño «3 por 4 metros» (ya se sabían 6 m lineales). |
| `ConversationManager._procesar_idea` (extractor de la idea) | «Francia Cauca» → «¿pintura exterior (fachada…)?» y lo pegó a la idea: «arreglar el canal de la casa / Francia Cauca». |
| `decision_modelo` / `capa_intencion` nivel 2 (`aceptar_y_avanzar`) con la pregunta pendiente `abierta` | El «no» a la referencia (una pregunta del modelo) lo tomó como respuesta a «¿Qué trabajo tienes en mente?» y volvió a preguntar el trabajo. |
| `responder_y_retomar` (asesor del flujo viejo) | «te di mi nombre» → «¿Seguimos con tu solicitud?» con un paso que no correspondía. |
| Regla `si_no` / `formato` del conductor | Mandaba al flujo viejo respuestas cortas a preguntas del modelo. |

Además, el paso del mapa no hace una pregunta, así que quedó como pendiente la
de la autorización ya respondida y se retomó «¿Autorizas…?» (fallo 3).

### Decisión aplicada (N13)

El modelo conduce el proyecto; las reglas conducen la fase de datos. Ver
«Reparto» más abajo.

## Diagnóstico N14 (Paso 0)

Escrito antes de tocar código, a partir de las pruebas en vivo de diciembre de 2026.

### a) Qué dispara `conductor_dato_empresa_no_aprobado`

El validador (`conductor_validador._revisar_respuesta`) lo marca con tres reglas:

1. **Cifras inventadas** (`validador_asesor.cifras_inventadas`): un número de la respuesta que no está en el mensaje, en el estado (`para_modelo`) ni en los datos aprobados.
2. **Precio** (`_CIFRA_PRECIO`: `$ 12`, `120.000`, `3 millones`, `50 mil pesos`) sin un precio en los datos aprobados.
3. **Afirmaciones de la empresa** (`_AFIRMACIONES`) que no aparecen en los datos aprobados del turno:
   - `garantia`: «garant…»;
   - `horario`: «horario», «atendemos de», «abrimos», «de lunes a», o una hora («8 a. m.», «2 p. m.»);
   - `cobertura`: «cobertura», «cubrimos», «llegamos a», «trabajamos en todo…»;
   - `plazo_obra`: «tarda / demora / dura / queda listo en N días | semanas | meses».

Lo que pasó en las pruebas en vivo:

- **«¿para cuándo queda la visita?»**: el modelo respondió con el día y la hora de la visita agendada («… el lunes … a las 8 a. m.»).
  - La hora activa `horario` (`\b\d{1,2}\s*(a.m|p.m)`).
  - El día del mes no está en el estado, porque la solicitud solo llevaba `visita_fecha` cuando el cliente había elegido franja. Por eso también saltaba `cifras_inventadas`.
  - Los datos de la propia solicitud no contaban como aprobados.
- **«no puedo en ninguno de los horarios»**: la respuesta del modelo decía «horario» u «horarios» («Entiendo, ¿qué otro horario te sirve?»), así que activaba `horario`.
  - El paso de agenda no tenía cómo registrar la solicitud sin fecha. El modelo intentaba proponer otro día y el validador lo rechazaba dos veces. Terminaba en «no te entendí».

**Registro:** desde N14, cada rechazo deja en el log el fragmento que lo activó (`fragmento=«…»`, ya enmascarado con `quitar_datos_de_contacto`), además de la acción, el modo y el motivo.

### b) Materiales: por qué el modelo afirmó «nosotros nos encargamos» y nada lo detuvo

- **No hay filtro de salida para materiales.** `_AFIRMACIONES` cubría garantía, horario, cobertura y plazo; pagos, descuentos, licencias y trámites tampoco tenían patrón.
- **No hay filtro de entrada.** `conocimiento.bloque_datos_empresa` solo agrega la entrada aprobada si el mensaje coincide con sus palabras clave. Las de `materiales` son «incluye materiales», «ponen los materiales», «solo mano de obra», «yo pongo los materiales», «quien compra los materiales» y «con materiales». «¿Qué materiales me toca comprar?» no coincide con ninguna, así que el modelo no recibió el dato y redactó de memoria.
- **El texto viejo de las reglas dice algo distinto.** `rules/knowledge_base.py`, `FAQ_BASE#tipos_cotizacion`, dice: «…Mano de obra + materiales, donde nosotros gestionamos y suministramos todo». Es el origen probable del «nos encargamos». **Corregido en N14b**: la FAQ y la sección 1 de `templates/portal/terms_conditions.html` dicen ahora que p8 cotiza en dos modalidades (solo mano de obra, o mano de obra más materiales), que se definen en la visita técnica y quedan detalladas en la cotización. Prueba: `apps/chatbot/test_conductor_n14.MaterialesEnAmbosModosTests` (modo reglas y modo conductor).

**Dónde está hoy el dato de las dos modalidades:**

- `engine/data/conocimiento_p8.json`, entrada `materiales`, estado **aprobado**, fuente `02_Politicas_y_Condiciones_P8.txt`, sección 2. Texto: «Tú eliges: podemos cotizarte solo la mano de obra (tú consigues los materiales) o la mano de obra con los materiales incluidos.»
- También en `faq_aprobada.json#materiales` y en `knowledge_base.FAQ_BASE#tipos_cotizacion`.
- En el flujo de reglas: `ConversationManager` (`PREFERENCIA_SOLO_MANO_OBRA` / `PREFERENCIA_CON_MATERIALES`, «¿Prefieres que te cotice solo mano de obra…?»).
- En `conocimiento_borradores.json` hay dos entradas `dato_p8` relacionadas, sin respuesta: `compra_materiales` (márgenes de los materiales) y `tramite_licencias`.

**Entradas aprobadas por tema** (`conocimiento_p8.json`):

| Tema | Entrada | Estado |
|---|---|---|
| Materiales y modalidad | `materiales` | aprobado |
| Pagos y anticipos | `formas_pago` | **por confirmar** (sin respuesta) |
| Garantía | `garantia` (3 meses sobre la mano de obra) | aprobado |
| Plazos o duración de la obra | `duracion_obra` | **por confirmar**; solo `tiempo_cotizacion` (cuándo llega la cotización) está aprobado |
| Cobertura | `cobertura_popayan`, `zona_rural`, `cobertura_viaticos` | aprobado |
| Horarios y días de visita | `horario_visita` (lunes de 8 a. m. a 6 p. m.) | aprobado; `horario_atencion` **por confirmar** |
| Descuentos | `precio_fijo` («no se hacen rebajas») | aprobado |
| Licencias o permisos | `requisitos_construccion` (qué se necesita) | aprobado; quién tramita (`tramite_licencias`, borrador `dato_p8`) **sin respuesta** |

### c) El paso del mapa llamaba a la nube

- **El camino.** En modo conductor, el pin del mapa (`ubicacion:lat,lng`) es la regla `evento_mapa`. `conductor.decidir` lo devolvía como `_flujo("evento_mapa")` **sin `directo`**, así que el turno seguía por `capa_intencion` como si fuera texto libre.
  - El pin no es un botón, y `dato_sin_relleno` no lo limpia.
  - Con la nube activa, `entendimiento_modelo.activo()` es verdadero, y `decision_modelo.turno_con_modelo` → `necesita_modelo` devolvía `texto_libre`, porque `CAMPO_DE_PASO` no tiene el paso del mapa.
  - Entonces `em.entender` llamaba a la nube con el plazo de `ENTENDIMIENTO_PLAZO_S` (4 s).
- **El costo.** El entendimiento no hace falta: `_avanzar_ubicacion` resuelve el pin por reglas. Al agotar el plazo o fallar, el turno quedaba marcado como «Respaldo» y gastaba **hasta 4 s** (más el reintento corto de `_llamar_rotando` si el primer modelo daba límite).
- **Dónde sigue vigente el plazo de 4 s** fuera del modo conductor:
  - `config/settings/base.py:275` (`ENTENDIMIENTO_PLAZO_S`, 4 por defecto);
  - lo lee `entendimiento_modelo._llamar_rotando` (`plazo_total`);
  - se usa en el modo «reglas» con la nube (nivel 3 de `capa_intencion`, `decision_modelo.turno_con_modelo`) y en `mensaje_previo`.
- **Desde N14,** en modo conductor el pin y las respuestas de la toma de datos van **directo** al flujo (`directo=True`), sin entendimiento.

### d) Dónde se generan «Paso X de Y» y «retomamos donde quedamos»

- **«Paso X de Y: »:**
  - `ConversationManager._paso_de` (`rules/conversation_manager.py`), usado por `_pregunta_de` (cada pregunta de la toma de datos);
  - `decision_modelo.py`, en la pregunta pendiente corta (`prefijo = cm._paso_de(...)`).
- **«Aquí queda todo como lo dejaste; si vuelves a escribir, retomamos justo donde quedamos.»:** `ayuda_turno.DESPEDIDAS[1]`. La primera variante también promete retomar: «Lo que me contaste queda guardado… seguimos donde íbamos». Se usaba en cualquier despedida, aunque el cliente solo hubiera preguntado.
- **«Retomamos donde quedamos. …»:** `ConversationManager` (al volver de una duda en el árbol). Es otro caso y se conserva.
- **Días de visita** («Agendamos visitas los lunes, de 8 a. m. a 6 p. m.»):
  - `rules/conversation_manager.py`: la explicación del paso de agenda y `MENSAJE_HORARIO_USAR_MENU` («Solo agendamos visitas los lunes…»);
  - además, las entradas aprobadas `horario_visita` / `presencia_visita` y `knowledge_base.FAQ_BASE`;
  - la regla real de la agenda está en `apps/agenda/disponibilidad.py`.

### e) Panel: fecha de la visita y modalidad en el APU

- **Fecha de la visita:** sí se puede fijar o cambiar.
  - Desde el detalle de la solicitud, el botón del paso «Visita» hace POST a `admin_panel:solicitud_agendar` (`apps/requests_mgmt/views.py`, `SolicitudAgendarView`). Crea la cita si no hay una activa y lleva a `admin_panel:cita_editar` para elegir el lunes y la hora.
  - Toda solicitud del chat ya crea una `Appointment` en estado «propuesta», con o sin fecha (`ChatMessageView._crear_cita_y_notificar`).
- **Lo que faltaba:**
  - distinguir en la lista las solicitudes con visita sin fecha;
  - un filtro o contador de «visitas por coordinar». El filtro `?paso=visita` mezcla las que no tienen fecha con las que tienen fecha sin confirmar.
- **APU y cotización:** **no** permiten elegir la modalidad (solo mano de obra / mano de obra más materiales). `apps/apu/models.py` y `apps/quotations/models.py` no tienen ese campo; el APU suma materiales, mano de obra y recargos. Solo la solicitud guarda los estimados del chat por modalidad (`precio_solo_mano_obra`, `precio_con_materiales`). Se reporta, sin implementarlo.

## Arquitectura

```
capa_intencion.atender
 ├─ antes del consentimiento: conductor_datos.extraer  (nombre, celular, correo y dirección
 │                                                      del mensaje -> SOLO memoria; el resto
 │                                                      del turno ve el texto enmascarado)
 └─ _atender
     ├─ conductor.decidir
     │    ├─ botones del conductor: «Sí, sigamos» / «Todavía no» / cotizar
     │    ├─ fase de datos (conductor._decidir_fase)
     │    │    ├─ respuesta del paso (conductor_datos.valor_del_paso, por formato) -> flujo directo
     │    │    ├─ datos de otro paso (fuera_de_orden) -> a su campo, se retoma el paso
     │    │    ├─ paso CERRADO (CAMPOS_SIN_PREGUNTAS) -> respuesta fija + duda guardada
     │    │    └─ paso ABIERTO -> el modelo responde + el paso se retoma UNA vez
     │    ├─ lista cerrada (regla_del_turno): eventos, pin, persona, despedida, salida -> flujo
     │    ├─ oferta pendiente + «sí» / «todavía no»; «quiero cotizar / agendar» -> reglas
     │    └─ texto libre -> conductor.atender (modelo + validador, 1 reintento)
     │         └─ None -> conductor.red_de_seguridad (una frase; a la 2.ª, una persona)
     └─ invariantes.aplicar (I1–I4)
 └─ conductor.despues  (modo, historial, dudas tras confirmar el resumen)
```

| Archivo | Qué hace |
|---|---|
| `apps/chatbot/engine/conductor_config.py` | **Un solo lugar** para lo ajustable: `CAMPOS_SIN_PREGUNTAS`, acciones por modo, campos preguntables, orden de la fase de datos y textos fijos. |
| `apps/chatbot/engine/conductor.py` | Decisión del turno, oferta, fase de datos, turno del modelo, red de seguridad y `despues`. |
| `apps/chatbot/engine/conductor_datos.py` | Fase de datos: retención en memoria antes del consentimiento, paso en curso, respuesta del paso por formato y datos fuera de orden. |
| `apps/chatbot/engine/conductor_estado.py` | Ficha del proyecto, modo, pendiente; lee (no copia) los datos del flujo. |
| `apps/chatbot/engine/conductor_modos.py` | Modos y tabla de transiciones. |
| `apps/chatbot/engine/conductor_modelo.py` | Mensaje de sistema, entrada JSON (con `ACCIONES_PERMITIDAS`), llamada con rotación y plazo. |
| `apps/chatbot/engine/conductor_validador.py` | Validación de la salida del modelo y mínimos de `proponer_cotizacion`. |
| `apps/chatbot/engine/conductor_politicas.py` | N14: temas de política comercial (pregunta del cliente y afirmaciones de la respuesta) y las entradas aprobadas que los respaldan. |
| `apps/chatbot/engine/conductor_persona.py` | N14: «Hablar con una persona» desde la pregunta de precio (consentimiento corto, nombre, teléfono o correo, sugerir seguir). |
| `apps/chatbot/engine/rules/conversation_manager.py` | En modo conductor: orden `ORDEN_DATOS`, salto de los pasos ya completos (`_saltar_conocidos`) y paso de lo retenido al aceptar. |

### Un solo estado

| Dato | Única fuente | El conductor |
|---|---|---|
| Consentimiento | `sesion.datos["autorizacion_datos_fecha"]` | lo **lee** en cada turno (`sincronizar`); no se guarda copia en la capa |
| Nombre, celular, correo, referencia | `sesion.datos` (tras «Acepto»); antes, la memoria de `conductor_datos` | igual: solo lectura; al modelo, «dado» / «falta» |
| Punto del mapa, municipio, zona | `sesion.datos` | lectura |
| Solicitud enviada y visita | `sesion.finalizada`, `sesion.datos["horario_visita_etiqueta"]` | lectura (se recalcula en cada turno) |
| Proyecto: trabajo, cantidad, medida, barrio o ciudad, plazo, tipo de espacio | `capa["conductor"]` | lo escribe (dicho, con evidencia) |

`conductor_estado.guardar` quita del estado guardado la solicitud y los datos
del flujo (`CAMPOS_DEL_FLUJO`): no puede quedar una copia vieja. Tras
«Acepto», el modelo y las reglas ven consentimiento = sí en el mismo turno.

```json
{"modo": "recogiendo_solicitud",
 "servicios": [{"clave": "...", "tipo": {"valor": "arreglar la canal", "origen": "dicho", "evidencia": "..."},
                "lineal": true,
                "medida": {"valor": {"valor": 6.0, "unidad": "ml"}, "origen": "dicho", "evidencia": "6 metros"},
                "cantidad": null}],
 "general": {"ubicacion": {...}, "zona": {...}, "plazo": {...}, "espacio": {...}},
 "pendiente": {"campo": "medida", "texto": "¿...?", "retomas": 0},
 "oferta": {"estado": "pendiente|rechazada|aceptada", "firma": "...", "turno": 4},
 "desvio": {"paso": "contacto:1:False", "n": 1}, "dudas": ["..."], "aviso_mapa": true,
 "fallos_seguidos": 0, "preguntas": ["..."], "historial": [...], "rechazos": [...], "turnos": 7}
```

- Unidades de medida: `m2`, `ml` (canal, cerca, baranda: nunca m²), `m`
  (metros sin decir de qué: «una puerta de dos metros») y `unidad`.
- «No sé las medidas» queda como respondido (`pendiente_visita`).
- Un barrio, una dirección o un nombre nunca se guardan como el trabajo
  (`conductor_validador._NO_ES_SERVICIO`).

---

## Reparto: reglas frente al modelo

| Quién | Qué decide |
|---|---|
| **Modelo** | Toda la conversación libre, **también el saludo**: lo que cuenta el cliente, preguntas, quejas, matices. Pregunta datos del **proyecto** (`preguntar_dato`): trabajo, cantidad, medida, plazo, tipo de espacio (N14: **nunca** el barrio ni la ciudad; los anota solo si el cliente los dice). Propone la cotización (`proponer_cotizacion`). En la fase de datos, responde las dudas de los pasos abiertos. |
| **Reglas del conductor** | «¿Seguimos con la cotización?» (Sí / Todavía no). Abrir la fase de datos con «Sí», con «quiero cotizar / agendar / ir a la cotización» (texto o botón). La fase de datos completa. Pasos cerrados. Retomar el paso una vez. Datos fuera de orden. Red de seguridad. |
| **Lista cerrada** (`regla_del_turno`) | Botones, pin del mapa, franjas, pedir una persona, despedida, salida («no hablo más»), la escalera de contacto activa. El saludo ya **no** es regla: solo es el texto de la red de seguridad. |

### Acciones del modelo

| Acción | Cuándo | Qué agrega el código |
|---|---|---|
| `responder` | Siempre | Nada. |
| `preguntar_dato` | Fuera de la fase de datos; campo en `CAMPOS_PREGUNTABLES` (servicio, cantidad, medida, plazo, espacio; N14 quitó `ubicacion`) | La pregunta canónica del dato. |
| `ofrecer_persona` | Solo si el cliente pidió una persona o se quejó (N14, punto 7) | El botón de una persona, sujeto a la guarda de ofertas. |
| `cerrar` | Despedida | Modo `cerrada`. |
| `proponer_cotizacion` | Con los mínimos (N14): tipo de trabajo; medida o cantidad (o «no sé»). Sin barrio ni ciudad. | «¿Seguimos con la cotización?» con Sí / Todavía no. |

Ya **no existen** `pedir_consentimiento`, `pedir_ubicacion` ni
`pedir_contacto` (si el modelo los escribe, son sinónimos de
`proponer_cotizacion`).

Acciones permitidas por modo (`conductor_config.ACCIONES_POR_MODO`; van en la
entrada como `ACCIONES_PERMITIDAS` y en la corrección del reintento):

| Modo / estado | Acciones |
|---|---|
| `explorando`, `recogiendo_solicitud` | todas |
| fase de datos (paso abierto) | responder, ofrecer_persona, cerrar |
| `solicitud_enviada` | responder, ofrecer_persona, cerrar |
| `contacto_con_persona`, `cerrada` | responder, cerrar |

### La oferta

- `proponer_cotizacion` válido → texto del modelo + **«¿Seguimos con la
  cotización?»** con **Sí, sigamos** / **Todavía no** (regla).
- **Sí** (botón, «sí» escrito o pedir cotizar o agendar) → fase de datos.
- **Todavía no** → `TEXTO_TODAVIA_NO`, sin insistir en el mismo turno. Se
  vuelve a ofrecer solo con información nueva del proyecto (cambia la
  `firma`) o si el cliente lo pide.

### Fase de datos (reglas)

Orden: **consentimiento → nombre → teléfono → correo → mapa** (municipio del
punto, zona, referencia) **→ resumen → confirmación → horario → envío**
(`conductor_config.ORDEN_DATOS`). Área, plazo y detalles son datos del
proyecto: no son pasos.

- El consentimiento se pide **una vez** y queda en `sesion.datos`; nunca se
  vuelve a pedir. Nada de contacto, dirección, calle ni referencia antes.
- Cada paso se compara con lo que ya se sabe y **se salta en silencio** si
  está completo (`ConversationManager._saltar_conocidos`).
- La referencia solo se pide en el paso del mapa. Un «no» queda como no dada
  y no se repite; el mapa sigue siendo obligatorio.
- Respuestas del paso: por reglas con validación de formato
  (`conductor_datos.valor_del_paso`). Un nombre nunca se lee como trabajo.
- Datos de otro paso (el correo cuando se pide el nombre) → a su campo
  («Anoté tu correo.») y se retoma el paso; ese paso se salta después.

### Datos dichos antes del consentimiento

- Nombre («me llamo…»), celular, correo, dirección o referencia: se sacan del
  mensaje **solo en memoria** del proceso (`conductor_datos._RETENIDOS`). El
  motor, la ficha, el modelo, la transcripción y la base ven el texto
  enmascarado (`[NOMBRE]`, `[TELEFONO]`…). Nunca se repiten en las respuestas.
- Con «Acepto» pasan a `sesion.datos` y sus pasos se saltan; el resumen los
  muestra. La referencia queda con la nota «la dijo antes de la toma de
  datos; confirmarla en la visita».
- Con «No acepto» se borran. Un reinicio del proceso también los borra (se
  piden en su paso).
- El barrio o la ciudad, **si el cliente los dice**, se guardan, y se avisa
  **una vez** que el punto exacto se marca después en el mapa
  (`AVISO_MAPA`). N14: nunca se preguntan. Una dirección («calle 5 # 10-20»)
  **no es un barrio**: el validador la rechaza como `ubicacion`
  (`direccion_no_es_barrio`) y queda retenida como referencia tentativa, que
  no se vuelve a pedir. Si la ciudad ya se sabe, el camino sin mapa salta el
  municipio.

### Preguntas durante la fase de datos

| Paso | Qué pasa con una pregunta, una queja u otra cosa |
|---|---|
| **Abierto** (nombre, teléfono, correo, zona, referencia, resumen, horario) | Responde el modelo (solo `responder` / `ofrecer_persona`) y la regla retoma el paso **una vez**. |
| **Cerrado** (`CAMPOS_SIN_PREGUNTAS`, por defecto consentimiento y mapa) | Respuesta fija y cálida: «Con gusto te respondo esa duda apenas confirmemos tus datos. Por ahora, [el paso]». La duda se guarda y el modelo la responde al confirmar el resumen. |

- Una queja nunca avanza un paso.
- Segunda desviación en el mismo paso: no se retoma la pregunta entera; en un
  paso cerrado va la versión corta (`POR_AHORA_CORTO`). N14: **no** se ofrece
  una persona por desviarse; solo a la **segunda queja** seguida, y nunca en
  el teléfono ni el correo.
- «No tengo correo» (o celular): se guarda «sin correo» y se sigue; basta uno
  de los dos. Sin ninguno, se explica que sin él no se puede contactar y se
  pide uno. No se dice «te contactará por teléfono» a mitad del flujo.
- El paso del mapa (pin) va **directo** a las reglas: sin entendimiento ni
  llamada a la nube (N14, punto 13).
- `CAMPOS_SIN_PREGUNTAS` está en `apps/chatbot/engine/conductor_config.py`.
  Para abrir el mapa a preguntas, quitar `"ubicacion"`; para cerrar el paso
  del teléfono, agregar `"telefono"`.

### Red de seguridad

Si el modelo falla tras el reintento (plazo, caída o dos salidas rechazadas):
**una** frase según el **motivo** (N14, `conductor.texto_por_motivo`):

| Motivo | Texto | ¿Fallo de comprensión? |
|---|---|---|
| `materiales_una_modalidad` (o tema materiales) | `RESPUESTA_MATERIALES` | no |
| `politica_sin_respaldo` (o tema sin entrada aprobada) | `POLITICA_SEGURA` | no |
| `dato_empresa_no_aprobado` | `DATO_SIN_CONFIRMAR` | no |
| `pregunta_repetida`, `dato_ya_sabido` | `YA_ANOTADO` | no |
| modelo caído / plazo | `RED_MODELO_CAIDO` | sí |
| el resto | `RED_SEGURIDAD` («Disculpa, no te entendí bien…»; ante un saludo, `RED_SEGURIDAD_SALUDO`) | sí |

«No te entendí» solo cuando de verdad falló la comprensión. Ningún manejador
de reglas interpreta ese texto (ni como trabajo, ni como idea, ni como paso).
Dos fallos de comprensión seguidos: se ofrece una persona. En un paso de la fase
de datos, siguen a la vista los botones y el selector del paso.

Sin proveedor (`LLM_PROVEEDOR=ninguno`), `conductor.activo()` es falso y todo
el turno va por el flujo de siempre (como «reglas»).

---

## N14: correcciones tras las pruebas en vivo

### Políticas de la empresa (prioridad máxima)

Temas: materiales, pagos y anticipos, garantía, plazos de obra, cobertura,
horarios y días de visita, descuentos, licencias y trámites, cifras. El
modelo solo afirma o niega algo de esos temas si una entrada **aprobada** de
`conocimiento_p8.json` lo respalda (`conductor_politicas.RESPALDO`) o si sale
del estado de la solicitud (la visita y su fecha: `aprobados_del_estado`).

- **Entrada** (`tema_de`): si el cliente pregunta por un tema, sus textos
  aprobados van en `DATOS_EMPRESA` y la instrucción en `INSTRUCCION_TEMA`.
  Sin entrada aprobada, el modelo debe responder exactamente
  `POLITICA_SEGURA`: «Eso lo define el equipo de p8 en la visita técnica y
  queda en la cotización; no quiero darte un dato que no esté confirmado.»
- **Salida** (`afirmaciones`): lo que la respuesta afirma de esos temas sin
  respaldo → `dato_empresa_no_aprobado`; «nosotros nos encargamos /
  gestionamos / tramitamos» también. Repetir tal cual una frase aprobada no
  cuenta (`en_frase_aprobada`). El registro guarda el fragmento que disparó
  cada rechazo (`fragmento=«…»`, enmascarado).
- **Materiales (5-bis)**: siempre las dos modalidades, texto exacto
  `RESPUESTA_MATERIALES`: «En p8 puedes elegir cómo cotizamos: solo mano de
  obra, o mano de obra más materiales. Si es solo mano de obra, el precio no
  incluye los materiales. En la visita técnica definimos contigo cuál
  conviene y queda detallado en la cotización.» Una respuesta con una sola
  modalidad → `materiales_una_modalidad`. La entrada aprobada `materiales`
  ya existía en `conocimiento_p8.json` (no se creó otra); el texto queda
  pendiente de confirmar con el dueño.
- El **APU y la cotización no tienen campo de modalidad** (solo mano de obra
  / con materiales): se reporta, no se implementó.

### Precio sin medidas

Una pregunta de precio sin medida ni cantidad recibe `PRECIO_GUIADO` (sin
cifras) y dos botones: **Seguir con la cotización** (pide el mínimo que
falte o abre la toma de datos) y **Hablar con una persona**
(`conductor_persona`). Un «ok», «sí» o «dale» justo después equivale a
seguir: la respuesta guiada no se repite.

Camino de la persona: consentimiento corto (variante de `TEXTO_AUTORIZACION`)
→ nombre → teléfono → correo (basta uno de los dos; sin ninguno se explica y
se pide uno) → queda registrado (alerta «pidió persona») y se sugiere seguir
con la cotización. **Sí**: la toma de datos saltando lo ya guardado. **No**:
«Listo. El equipo se pondrá en contacto contigo.» Después, un «gracias»,
«ok» o «vale» recibe UNA pregunta: «¿Tienes alguna otra pregunta o ya
finalizamos?»; un «no», la despedida.

### Una persona como último recurso

Una oferta de persona (botón o frase) solo en: el cliente la pidió, el
camino del precio, la segunda queja o molestia seguidas, o el segundo fallo
de comprensión seguido. Como máximo **una cada `VENTANA_PERSONA` (5)
turnos** y nunca en dos mensajes seguidos; nunca pegada a una respuesta
normal del modelo ni en los pasos de teléfono o correo. La guarda está en
`conductor.despues` (`_guarda_persona`) y quita cualquier otra, venga de la
capa que venga. El texto ya no es «Si prefieres, una persona…»
(`OFRECE_PERSONA`); las frases de otras capas se cambian por esa.

### Visita sin fecha («por coordinar»)

En el paso del horario hay un botón **«Ningún horario me sirve»**, y se
detecta escrito («no puedo en ninguno de los horarios»). La solicitud se
registra con la visita **por coordinar** (`datos.visita_por_coordinar`) y
el mensaje «Listo, registré tu solicitud sin fecha de visita. El equipo se
pondrá en contacto contigo para acordarla.» Los horarios no se vuelven a
mostrar. «Agendamos visitas los lunes…» sale de un solo lugar
(`conversation_manager.DIAS_VISITA`, marcado como dato por confirmar).

Panel: en «Solicitudes» un botón **Visitas por coordinar** con su contador
y filtro (`?visita=por_coordinar`; `flujo.visita_por_coordinar`), una
etiqueta en la fila y en el detalle; la fecha se fija con «Agendar visita»
→ el formulario de la cita.

### Preguntas a mitad del flujo y tras enviar

El estado de la solicitud va en la entrada del modelo y cuenta como
aprobado. «¿Para cuándo quedó la visita?» con la solicitud enviada se
responde desde el estado (`_texto_visita`), sin el modelo.

### Despedidas según el estado

| Estado | Texto |
|---|---|
| Solo preguntó («no, solo preguntaba, gracias») | `DESPEDIDA_SOLO_PREGUNTO`: «Con gusto. Si más adelante necesitas algo, aquí estoy.» |
| Datos dados, sin enviar | `DESPEDIDA_SIN_ENVIAR` (quedan guardados; puede retomar) |
| Enviada | `DESPEDIDA_ENVIADA_FECHA` / `_SIN_FECHA` (gracias y qué sigue) |
| Persona solicitada | `DESPEDIDA_PERSONA` |

Un «gracias» después del cierre no vuelve a lanzar opciones.

### Nombre del cliente

El nombre de pila tras el paso del nombre («Gracias, Ana.») y en los
cierres. El modelo nunca recibe el nombre: si `nombre_cliente` no es null,
escribe la marca `{nombre}` y el código la reemplaza, como máximo en una de
cada `USO_NOMBRE` (3) respuestas; si no toca, la marca se quita.

### Otros

- Sin «Paso X de Y» (`conversation_manager._paso_de` devuelve "").
- Consentimiento corto (texto exacto del dueño, `TEXTO_AUTORIZACION`) con
  variante para la persona; el detalle (mapa y OpenStreetMap,
  clasificación para priorizar, inteligencia artificial con mensajes sin
  datos de contacto, servicios externos fuera de Colombia) pasó a la
  Política de privacidad (secciones 4 a 6).
- Widget (`static/js/chat.js`): al llegar una respuesta del asistente, el
  scroll deja a la vista su **inicio** (`mostrarInicioRespuesta`); los
  mensajes del cliente y el indicador «escribiendo» siguen al final.

### Hoja de validación del dueño

Datos que hoy usa el chat y que el dueño debe confirmar (cambiarlos en un
solo lugar):

| Dato | Dónde está |
|---|---|
| Las dos modalidades de cotización (solo mano de obra / mano de obra más materiales) | `conductor_config.RESPUESTA_MATERIALES` y la entrada `materiales` de `conocimiento_p8.json` |
| Días y horarios de visita («los lunes, de 8 a. m. a 6 p. m.») | `conversation_manager.DIAS_VISITA` y la entrada `horario_visita` |
| Anticipo y formas de pago | entrada `formas_pago` (hoy **por confirmar**: el chat responde `POLITICA_SEGURA`) |
| Garantía (3 meses sobre la mano de obra) | entrada `garantia` |

---

## Esquema JSON del modelo

Entrada (mensaje de usuario):

```json
{"ESTADO": {"modo": "...", "fase_datos": "telefono|null", "servicios": [...],
            "general": {"telefono": "dado|falta", "ubicacion": {...}, "...": "..."},
            "solicitud": {...}, "pregunta_pendiente": "medida|null", "ya_sabido": ["servicio", "medida"]},
 "ACCIONES_PERMITIDAS": ["responder", "preguntar_dato", "ofrecer_persona", "cerrar", "proponer_cotizacion"],
 "DATOS_EMPRESA": ["texto aprobado", "..."],
 "HISTORIAL": [{"rol": "cliente|asistente", "texto": "... (enmascarado)"}],
 "MENSAJE": "... (enmascarado: [TELEFONO], [CORREO], [NOMBRE] ...)",
 "CORRECCION": "solo en el reintento: qué falló, las acciones permitidas y qué se espera"}
```

Salida:

```json
{"actualizaciones": [{"campo": "medida", "valor": 6, "unidad": "ml", "servicio": "", "evidencia": "6 metros"}],
 "accion": "responder|preguntar_dato|ofrecer_persona|cerrar|proponer_cotizacion",
 "campo": "medida",
 "respuesta": "Perfecto, anoto unos 6 metros de canal."}
```

Los datos de contacto nunca viajan al modelo: solo «dado» o «falta».

---

## Validador

Rechazos de la **respuesta** (se reintenta una vez con la explicación; si
vuelve a fallar, red de seguridad):

| Código | Cuándo |
|---|---|
| `sin_json` | La salida no trae un objeto JSON. |
| `sin_respuesta` | Texto vacío o de más de 600 caracteres. |
| `accion_invalida` | Acción fuera de `ACCIONES_PERMITIDAS`, o `preguntar_dato` de un dato que no es del proyecto (dirección, referencia, nombre, celular, correo). En el **último** intento no rechaza: se normaliza a `responder` (`accion_normalizada`). |
| `cotizacion_sin_minimos` | `proponer_cotizacion` sin trabajo, medida o cantidad, o barrio o ciudad. En el último intento se convierte en `preguntar_dato` del que falta. |
| `dato_empresa_no_aprobado` | Cifras o afirmaciones de la empresa (precio, garantía, horario, cobertura, plazo de obra) que no están en DATOS_EMPRESA, el mensaje o el estado. |
| `eco_datos_personales` | Repite un teléfono, correo, dirección, nombre o una marca de enmascarado. |
| `pregunta_repetida` | La pregunta final (la del modelo o la que agregará el código) es la misma que la anterior (I2). |
| `dato_ya_sabido` | Pregunta algo que ya está en el estado o que acaba de recibir (I1). |
| `pregunta_en_modo_sin_pendiente` | Pide datos o propone la cotización en contacto_con_persona, solicitud_enviada o cerrada. |

Normalizaciones (no rechazan; se auditan como descarte y la respuesta sigue):

| Código | Cuándo | Qué hace el código |
|---|---|---|
| `accion_normalizada` | Sinónimos (`aceptar_y_avanzar`, `despedirse`, `pedir_contacto`…) o el último intento con una acción no válida. | Usa el sinónimo (`SINONIMOS_ACCION`) o `responder`. |
| `pregunta_del_flujo` | El texto pregunta dirección, referencia, nombre, celular o correo (o, en la fase de datos, cualquier dato). | Quita esa pregunta: la hacen las reglas. |
| `oferta_sin_novedad` | `proponer_cotizacion` tras «Todavía no» sin información nueva. | No se muestra la oferta. |

Descartes de **actualizaciones** (la respuesta puede servir; el dato no se guarda):

| Código | Cuándo |
|---|---|
| `sin_evidencia` | La evidencia no está, tal cual, en el mensaje. |
| `tipo_invalido` | No pasa el tipado; o un barrio, una dirección o un nombre como servicio. |
| `lineal_en_m2` | Medida de una canal, cerca o baranda en m². |
| `contacto_sin_consentimiento` / `campo_solo_reglas` | Nombre, celular o correo (los toman las reglas), consentimiento o solicitud. |
| `queja_no_avanza` | El mensaje es una queja: no avanza ningún paso. |

**Auditoría**: cada rechazo queda en `capa["conductor"]["rechazos"]` (turno,
tipo, código y la acción propuesta, sin datos personales), en la traza del
turno (`traza_turno.marcar_descarte("conductor_<código>")`) y en el log
(`conductor rechazo=<código> tipo=... accion=<propuesta> modo=<modo> fase=<paso>`).

---

## Modos

| Modo | Pendiente | Entra con |
|---|---|---|
| `explorando` | no | inicio; desvío repetido; tema nuevo tras contacto, envío o despedida |
| `recogiendo_solicitud` | sí (se retoma **una** vez y se suelta) | pedir un dato |
| `contacto_con_persona` | no | pedir una persona |
| `solicitud_enviada` | no | la solicitud creada |
| `cerrada` | no | despedida o salida |

La tabla está en `conductor_modos.TRANSICIONES` y la prueban
`apps/chatbot/test_conductor.py` (`ModosTests`). Tras despedirse o tras el
contacto con una persona, «ok», «gracias», «sí» o un dato suelto reciben un
cierre corto (`conductor.CIERRES`) y ningún paso anterior vuelve a aparecer.

---

## Tiempos

- `LLM_CONDUCTOR_TIMEOUT_S` = 11 s (se acota a 10–12 s).
- Un intento y **un reintento con otro modelo** (`LLM_NUBE_MODELOS`); con un
  solo modelo, el mismo. Los 400 / 429 / 5xx de la rotación **no** abren el
  cortacircuitos; solo un plazo vencido o una caída cuentan.
- La llamada de corrección (tras un rechazo del validador) se hace una sola
  vez, sin rotación: el turno espera como máximo dos plazos (~22 s) antes de
  la red de seguridad.
- En la fase de datos, con o sin el modelo (paso abierto, paso cerrado o red
  de seguridad), siguen a la vista los botones y el selector del paso (mapa o
  franjas). Los pasos cerrados no llaman al modelo.
- Widget: indicador «escribiendo» y, a los 6 s, «Sigo con tu mensaje, dame
  unos segundos…» en el mismo indicador (sin duplicados). El navegador corta
  a los 180 s.
- **Producción**: subir el `--timeout` de gunicorn a 60 s o más (por defecto
  corta a los 30 s).

---

## Flags

| Variable | Valor | Efecto |
|---|---|---|
| `LLM_MODO` | `conductor` | Modo conductor. Es el valor por defecto en `config.settings.development` (fuera de las pruebas). |
| `LLM_MODO` | `reglas` | Comportamiento de siempre. Por defecto en `base.py`, producción y pruebas. |
| `LLM_CONDUCTOR_TIMEOUT_S` | 10–12 (11) | Plazo de cada llamada del modo conductor. |
| `LLM_PROVEEDOR` | `ninguno` | Sin modelo: el modo conductor se desactiva solo (`conductor.activo()`) y todo va por el flujo de siempre. |
| `CAMPOS_SIN_PREGUNTAS` | en `conductor_config.py` | Pasos cerrados de la fase de datos (por defecto `("consentimiento", "ubicacion")`). |

### Volver a «reglas» en un minuto

1. En `.env`: `LLM_MODO=reglas`.
2. Reiniciar el servidor (`runserver` o el servicio de gunicorn).

No hay migraciones ni datos que tocar: en modo «reglas» el estado
`capa["conductor"]` se ignora, la toma de datos vuelve a su orden de siempre
(`CAMPOS_CONTACTO`) y la transcripción vuelve a enmascarar solo celulares y
correos. Los datos retenidos en memoria se pierden con el reinicio.

---

## Pruebas

```bash
python manage.py test apps.chatbot.test_conductor --parallel 1
python manage.py test tests.guiones.test_conductor_guiones --parallel 1
python manage.py test apps.chatbot.test_conductor_n14 tests.guiones.test_conductor_n14 --parallel 1
python manage.py test apps.requests_mgmt.test_visita_por_coordinar --parallel 1
```

- N14: `apps/chatbot/test_conductor_n14.py` (políticas, materiales, mínimos
  sin barrio, dirección no es barrio, visita, ofertas de persona, texto por
  motivo, marca `{nombre}`, «no tengo», consentimiento corto);
  `tests/guiones/test_conductor_n14.py` (seis guiones con el modelo simulado
  emitiendo respuestas defectuosas); `ClienteConductor` comprueba en TODOS
  los guiones que la persona se ofrezca como máximo una vez cada
  `VENTANA_PERSONA` turnos y que no se pregunte un dato completo.

- `apps/chatbot/test_conductor.py`: modos, cada rechazo y descarte, acciones
  del modelo y por modo, mínimos de `proponer_cotizacion`, un lugar o un
  nombre nunca como servicio, metros sin asumir m², rotación y plazo, lista
  cerrada, reintento, red de seguridad sin consumir texto (y una persona a la
  segunda), orden de la fase de datos, extracción y retención,
  `CAMPOS_SIN_PREGUNTAS` e I1–I4.
- `tests/guiones/test_conductor_guiones.py` (datos falsos; modelo simulado
  `tests/guiones/conductor_falso.py`): el canal de 6 m, las puertas, la C27,
  la conversación real del 5-dic (con las acciones que se rechazaron ese
  día), el saludo y la oferta, «todavía no», preguntas en pasos abiertos y
  cerrados, datos dichos antes de tiempo, nombre y celular antes del
  consentimiento (ni en la respuesta ni en la base) y datos fuera de orden.
  `ClienteConductor` verifica en **cada** guion que la fase de datos no
  pregunte un dato ya completo, además de I1–I4.
- El resto de la batería corre en modo «reglas» (`LLM_MODO=reglas` en
  pruebas).
