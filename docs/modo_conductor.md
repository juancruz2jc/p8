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
| `ENTENDIMIENTO_PLAZO_S` | **6 s** (N41; antes 4) | `config/settings/base.py`; `entendimiento_modelo._llamar_rotando` | Es el **primer corte**: ese plazo se reparte entre los modelos de la rotación, así que los 8 s de `LLM_TIMEOUT_NUBE_S` nunca llegan a aplicarse en el turno. Con una nube lenta, el turno caía al respaldo a los ~4 s. |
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
     │         └─ None -> fallo del modelo: respaldo por reglas (N18); política/materiales/ya anotado: texto fijo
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
| modelo caído / plazo | ~~`RED_MODELO_CAIDO`~~ → **N18: respaldo por reglas** | sí |
| el resto | ~~`RED_SEGURIDAD`~~ → **N18: respaldo por reglas** | sí |

N18: cuando el fallo es del modelo (columna «sí»), ya no se responde con una
frase fija que pide escribir de nuevo: el turno sigue por las reglas del modo
«reglas» (`conductor._respaldo_por_reglas`, motivo `respaldo_por_timeout`;
ver «Tiempos»). Las tres primeras filas siguen igual.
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
| `respuesta_vacia` | N37/N38: acción `responder` y, tras quitar el relleno (`registro_modelo.RELLENO`), el texto **original del modelo** no tiene ninguna pregunta, cifra ni palabra de contenido nueva («Perfecto.», «Te entiendo.»). Se mide antes de quitar la pregunta del flujo: «Perfecto. ¿Me compartes tu teléfono?» no es vacía (la pregunta la quita `pregunta_del_flujo`). Sin reintento: responden las reglas. Si es el único motivo, las actualizaciones validadas se aplican igual (N38). |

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

### Plazos por proveedor (N18)

| Caso | Variable | Por defecto | Intentos |
|---|---|---|---|
| Nube | `LLM_CONDUCTOR_TIMEOUT_S` | 11 s (se acota a 10–12) | un intento y un reintento con otro modelo |
| Local tibio (modelo ya cargado) | `LLM_LOCAL_TIMEOUT_S` | 45 s | **uno solo** |
| Local frío (primera llamada tras más de 5 min sin uso o tras reiniciar) | `LLM_LOCAL_TIMEOUT_FRIO_S` | 80 s | **uno solo** |

- **Techo de 85 s**: ningún plazo lo pasa. Un valor mayor se recorta a 85 y
  se avisa una vez en el registro (`llm_cliente.plazo_con_techo`). El túnel
  de Cloudflare corta a ~100 s; con 85 s el servidor siempre responde antes.
- El turno tiene un presupuesto: la llamada de corrección (tras un rechazo
  del validador) usa solo lo que queda hasta el techo; si quedan menos de
  3 s, no se llama y el turno sigue por las reglas.
- Antes (N17) el local usaba `LLM_LOCAL_TIMEOUT` (12 s) **dos veces** (el
  reintento repetía el único modelo): ~24 s y luego «Disculpa, tuve un
  problema…». Esa variable y `LLM_LOCAL_TIMEOUT_FRIO` (40 s) siguen solo para
  el nivel de entendimiento del modo «reglas».
- Frío o tibio: `llm_cliente.local_en_frio()` (sin contacto desde el arranque
  o más de `FRIO_TRAS_S` = 300 s sin uso).

### Si el modelo no responde: respaldo por reglas (N18)

- Plazo vencido, caída, error o salida inválida tras la corrección: el turno
  **sigue por las reglas del modo «reglas»** (`conductor._respaldo_por_reglas`,
  `llm_cliente.fijar_sin_modelo(True)` para el resto del turno). Nunca se pide
  al cliente que escriba de nuevo. El mensaje queda con origen `respaldo` y
  `motivo_descarte` = `respaldo_por_timeout:<motivo>` (p. ej.
  `respaldo_por_timeout:timeout:nube`).
- Siguen como textos fijos los de políticas, materiales y «ya anotado»
  (no son fallos del modelo).
- Un mensaje repetido ya no recibe «Te lo repito en corto:»; va a las reglas
  como cualquier otro.

### Interruptor por proveedor (N18)

`engine/interruptor.py`, reutilizable (`interruptor.de("local")`,
`interruptor.de("nube")`): tras `LLM_INTERRUPTOR_FALLOS` (2) llamadas fallidas
seguidas (plazo vencido o caída; los 400/429/5xx de la rotación no cuentan)
no se llama a ese proveedor durante `LLM_INTERRUPTOR_PAUSA_S` (180 s): los
turnos van directo a las reglas, sin esperar. Pasada la pausa, **una** llamada
de prueba: si responde se cierra; si falla, otra pausa completa. Convive con
`circuito_modelo.py` (por conversación y global).

### Auditoría de latencia (N18)

Cada llamada a un modelo del turno queda en `ChatMessage.llamadas_modelo`
(migración 0013; visible en el admin de la sesión):
`{"proveedor", "tarea", "ms", "marca": "frio"|"tibio"|"nube", "resultado",
"tokens_entrada", "tokens_salida"}` (tokens del local según Ollama).

### Widget

- Indicador «escribiendo»; a los 6 s «Sigo con tu mensaje, dame unos
  segundos…» (sin duplicados).
- Con el modelo local (`data-modelo-local="1"` en `#chat-panel`, desde
  `chatbot_context`): a los 20 s «Ya casi está tu respuesta; puede tardar un
  poco más.» Nunca pide escribir de nuevo.
- El navegador corta a los 180 s (`AbortController`): por encima del techo
  de 85 s, así que el widget nunca corta antes que el servidor.

### Producción (solo documentación; no se cambió `operacion/start_produccion.ps1`)

- Waitress corre con `threads=8` y **sin plazo por petición**: el plazo lo
  pone el chat (techo 85 s). Con el local, una petición puede ocupar un hilo
  hasta 85 s; 8 hilos alcanzan para el tráfico actual, pero si se esperan
  más conversaciones simultáneas con el local, subir `threads`.
- El túnel de Cloudflare corta a ~100 s: no subir el techo.
- En la fase de datos, con o sin el modelo, siguen a la vista los botones y
  el selector del paso (mapa o franjas). Los pasos cerrados no llaman al
  modelo.

### Medir el modelo local (N18, Parte 5)

```bash
# Con Ollama encendido; nunca usa la nube (se niega sin LLM_PROVEEDOR=local)
LLM_PROVEEDOR=local python manage.py medir_modelo_local            # 5 mensajes x 3
LLM_PROVEEDOR=local python manage.py medir_modelo_local --repeticiones 5
```

Usa el mensaje de sistema real del modo conductor y cinco mensajes (pintura
de una casa, garantía, saludo, «no sé las medidas», asesor). Por llamada:
tiempo total, tokens de entrada y salida, tokens/s y frío/tibio; al final p50
y p95 y una sugerencia de `LLM_LOCAL_TIMEOUT_S` (p95 tibio x 1,5, techo 85).

Para mantener el modelo tibio (documentación; aplicar a mano):

- **Medir en frío**: `ollama stop qwen2.5:7b` (o el modelo de
  `LLM_LOCAL_MODELO`) descarga el modelo; la siguiente llamada es fría.
- **`OLLAMA_KEEP_ALIVE`** (variable del servicio de Ollama) o
  `LLM_LOCAL_KEEP_ALIVE` (el chat la manda en cada petición como
  `keep_alive`; por defecto `30m`): cuánto queda cargado el modelo tras la
  última llamada. Con `-1` no se descarga nunca (ocupa la memoria siempre).
- **Precalentar al arrancar**: `CHATBOT_PRECALENTAR_LOCAL=True` hace una
  llamada en segundo plano al iniciar el servidor.
- **Ping periódico**: una tarea programada de Windows que cada 4 minutos
  llame a `curl http://localhost:11434/api/generate -d "{\"model\":\"qwen2.5:7b\",\"keep_alive\":\"30m\"}"`
  mantiene el modelo cargado sin generar texto (alternativa a
  `OLLAMA_KEEP_ALIVE=-1`).
- **Elegir `LLM_LOCAL_TIMEOUT_S`** con el p95 tibio de `medir_modelo_local`
  (x 1,5, sin pasar de 85) y `LLM_LOCAL_TIMEOUT_FRIO_S` con lo que tarde la
  primera llamada tras `ollama stop`.

---

## Rango referencial por m² (N19)

> **N21:** qué servicios muestran rango, el tamaño del ejemplo y los nombres al
> cliente están en `apps/chatbot/engine/data/estimado_referencial.json` (sin
> tocar código). Solo: familias de superficie por m² (pisos, enchapes, repello
> y estuco, pintura interior y exterior, cielos rasos y pañete, drywall y
> superboard, fachadas, contrapisos, demolición de muros), closets por m² del
> mueble (ejemplo de 4 m²), ventanas por unidad (sin
> ejemplo: «Como referencia, {servicio} en p8 va entre {min} y {max} por
> {unidad} con materiales (solo mano de obra: {mo})…»). Ejemplos: paredes y
> pintura 50 m², pisos y cielo raso 20 m². Puertas, aparatos sanitarios,
> construcción (salvo contrapisos y drywall) y rampas: sin rango. Pintura sin
> decir cuántas manos: el rango de las tres variantes «según el número de manos».
> **N22:** rampas vuelven, los mesones salen y hay rango de solo mano de obra
> (ver «N22: solo mano de obra, mesones y lista final», al final de esta sección).
> **N24:** los mesones vuelven, por m² y solo mano de obra («el material va aparte»).
> **N25** los ocultó por error; **N26** lo restableció (por m², solo mano de obra). N26: totales
> redondeados al millar con la mitad hacia arriba ($92.500 → $93.000).

`engine/estimado_referencial.py`. Lo calcula el código con los precios de
`chatbot_p8/data/arbol_servicios.json` (documento 04). El modelo nunca ve ni
dice cifras: su política de cifras no cambia y, en el historial que recibe,
el texto del rango se reemplaza por `TEXTO_HISTORIAL` (sin cifras).

**Cuándo sale** (una sola vez por conversación, `estado["estimado"]`):
- el servicio actual de la ficha corresponde a un servicio del catálogo
  (por el árbol: `flujo_id` + `flujo_categoria`; o por el texto, con
  `lexico.resolver`), y
- la medida queda «pendiente de visita» («no sé», «ni idea», «no tengo las
  medidas», o el botón «No sé las medidas» del árbol), o el cliente pide
  precio sin medidas («cuánto vale», «cuánto me sale», «quisiera un precio»,
  «un estimado»; en ese caso no se llama al modelo).

**Texto** (máximo 55 palabras; prueba sobre todo el catálogo):

> Como referencia, {servicio} en p8 va entre {min} y {max} por m² con
> materiales (solo mano de obra: {mo} por m²). Por ejemplo, 50 m² serían entre
> {a} y {b}. El valor final lo confirmamos en la visita técnica, que es
> gratuita. ¿Seguimos con la cotización?

- Ejemplo: el rango x 50, redondeado a miles.
- Variantes (8a–8c): si el trabajo es un solo servicio, ese; si no hay
  coincidencia clara, el mínimo y el máximo de todas las que aplican y
  «…va, según el tipo de acabado, entre…». Si el nombre no cabe en 55
  palabras, «este trabajo».
- Botones: «Sí, sigamos» y «Todavía no». En el árbol, el «no sé» del paso
  del área cierra el servicio con el área pendiente (sin el paso de
  materiales: el rango ya dice las dos modalidades).

**No sale** (sigue el mensaje de siempre, sin cifras): unidad distinta de m²
(o sobrecosto o paquete); faltan precios; servicio incoherente (la mano de
obra sola supera el mínimo con materiales; hoy remodelación 2 y 10b,
construcción 1, 7 y 18 — se calcula de los datos); ya se mostró; el cliente
dio los m²; o el interruptor está apagado.

**Interruptor**: `CONDUCTOR_ESTIMADO_ACTIVO` (True en development, también en
las pruebas; False en `base.py` y producción).

**Auditoría**: `ChatMessage.eventos` (migración 0014; en el admin de la
sesión): `{"tipo": "estimado_referencial", "servicio", "claves", "min",
"max", "mo_min", "mo_max", "ejemplo_min", "ejemplo_max", "variantes"}`.

Precios 8b y 8c: tercera ronda del dueño (6-dic-2026),
`docs/fuentes_p8_2026-12/respuestas_dueno_2026-12-06_tercera_ronda.md`.

### N22: solo mano de obra, mesones y lista final

**Solo mano de obra.** Un servicio de una familia del archivo de datos que
tiene precio de mano de obra pero no con materiales, cobrado por m², muestra
(sin ejemplo multiplicado, máximo 55 palabras):

> Como referencia, {servicio} en p8 cuesta {mo} por m² solo en mano de obra;
> si también ponemos los materiales, se define en la visita técnica, que es
> gratuita. ¿Seguimos con la cotización?

Con variantes, las que tienen precio con materiales van primero; las de solo
mano de obra se juntan solo si no hay ninguna con materiales (nunca se mezclan
los dos tipos). Sin precio de mano de obra: sin rango. El evento de auditoría
lleva `tipo_rango` (`con_materiales` o `solo_mano_obra`).

**Mesones (24a–24c).** *Cambiado en N24* (sexta ronda del dueño, ver abajo):
ya no están en `precio_pendiente_del_dueno` (la lista quedó vacía). N25 los volvió a
poner por error; N26 lo deshizo.

**Lista final de servicios con rango** (`estimado_referencial.json`):

| Servicio | Tipo | Unidad | Ejemplo |
|---|---|---|---|
| Pisos 3, 4, 14–19 | con materiales | m² | 20 m² |
| Repello y estuco 6a–6c, 7a, 7b | con materiales | m² | 50 m² |
| Pintura 8a–8c («a una / dos / tres manos o más») | con materiales | m² | 50 m² |
| Pintura exterior 8d | con materiales | m² | 50 m² |
| Cielos rasos 10a, 10c, 10d | con materiales | m² | 20 m² |
| Drywall y superboard 20, 21, construcción 8 | con materiales | m² | 50 m² |
| Fachadas 28, 29 | con materiales | m² | 50 m² |
| Rampas y accesos 30 | con materiales | m² | sin ejemplo |
| Contrapisos (construcción 17) | con materiales | m² | 20 m² |
| Closets 27 | con materiales | m² del mueble | 4 m² |
| Ventanas 26a, 26b | con materiales | unidad | sin ejemplo |
| Mesones 24a–24c (N24/N26: granito, cuarzo, mármol o superficie sólida) | solo mano de obra, «el material va aparte» | m² | sin ejemplo |
| Demoliciones 1, 5 | solo mano de obra | m² | sin ejemplo |
| Enchapes 31–33 | solo mano de obra | m² | sin ejemplo |
| Lineales 34–36 (estuco, relleno, pintura) | solo mano de obra | m² | sin ejemplo |
| Empaste y pintura de muros 37 | solo mano de obra | m² | sin ejemplo |
| Desmonte de cielo raso 9 | solo mano de obra | m² | sin ejemplo |
| Pintura y masilla de cielos 38, panel de cielos 39 | solo mano de obra | m² | sin ejemplo |

**Sin rango, y por qué:** instalación de aparatos de baño 40 (se cobra por baño, no por m²); cielo raso
con material del cliente 10e (el texto de solo mano de obra le ofrecería poner
los materiales); construcción 4–6 y 10–12 (cimentación, muros de mampostería,
placas y cubierta: estructura que depende del diseño y los planos, fuera de
las familias); incoherentes R2, R10b, C1, C7 y C18; puertas, aparatos
sanitarios, paquetes y sobrecostos (unidad distinta).

Pruebas: `apps.chatbot.test_rango_n22` y `tests.guiones.test_n22`.

### N24: mesones por m², solo mano de obra

> **Vigente (N26).** N25 lo deshizo por error (leyó «cada uno vale 37.000 el m²» como
> una duda nueva); N26 lo restableció tal como está descrito abajo. N26 además redondea
> los totales al millar con la mitad hacia arriba (2,5 m² × $37.000 = $92.500 →
> «aproximadamente $93.000»; `estimado_referencial.redondear_millar`).

Sexta ronda del dueño (6-dic-2026,
`docs/fuentes_p8_2026-12/respuestas_dueno_2026-12-06_sexta_ronda.md`): «se cobra
por m², solo mano de obra, $37.000 por m² en los tres tipos». Reemplaza lo de la
cuarta ronda («por mesón, como paquete»).

- **Árbol** (`parse_arbol_servicios.py`, `MESONES_SEXTA_RONDA`): unidad m² y sin
  precio con materiales; la mano de obra sigue saliendo del 04, que todavía dice
  «por mesón (paquete)» y no se toca. Pregunta: «¿cuántos m² tiene el mesón,
  aproximadamente?» (largo × fondo, ejemplos de 1,2 / 1,8 / 3 m², con «No sé las
  medidas»). El total dice «el material va aparte».
- **Rango** (`estimado_referencial.json`, familia `mesones` con
  `solo_mano_obra` y `material_aparte`): «Como referencia, … cuesta $37.000 por
  m² solo en mano de obra; el material va aparte. …». Con m² conocidos y
  `CONDUCTOR_ESTIMADO_TOTAL_ACTIVO`: «Con 2 m², serían aproximadamente $74.000
  solo en mano de obra; el material va aparte.». Como los tres cuestan lo mismo,
  no se dice «según el material».
- **Conductor**: la pregunta de la medida del mesón trae el botón «No sé»; con
  «No sé», la referencia por m² sale una sola vez y sin total.

Pruebas: `apps.chatbot.test_mesones_n24`.

### N31: medida sin asignar, área por medir y toma de datos

- **Medida sin asignar**: si «¿Esos X m² son de A o de B?» queda sin respuesta,
  la medida se guarda (`estado["medida_sin_asignar"]`) y, cuando el cliente
  avanza, `_avanzar` la pregunta **una vez más** (`_repreguntar_medida`). Con el
  botón o el nombre del trabajo se anota y se sigue a los datos; si sigue sin
  responder, queda como nota (`estado["notas_solicitud"]`): «Medida indicada por
  el cliente: X m² (sin asignar a un servicio)», que la ficha de la solicitud
  agrega a las observaciones.
- **Área por medir**: el resumen dice «Área: por medir en la visita» (o «X m²;
  por medir en la visita para …» si solo faltan algunos); la solicitud expone
  `area_por_medir` y el panel lo muestra en «Área total aproximada» y en cada
  trabajo.
- **Toma de datos**: en un paso abierto, `sin_preguntas` quita las preguntas de
  la respuesta del modelo; queda su oración informativa y la pregunta del paso.
- **Consentimiento**: el tercer desvío seguido (y los impares siguientes) usa
  `CONSENTIMIENTO_INSISTE`; los pares, el texto corto. Nunca «Sigo aquí contigo»
  con el párrafo completo.
- **probar_caminos**: columna «modelo_usado» y resumen por proveedor.

Pruebas: `tests.guiones.test_n31`.

### N30: las reglas son dueñas de los servicios, la medida y el paso siguiente

El modelo solo redacta. No hay más llamadas al modelo por turno (varias reglas
nuevas responden sin llamarlo).

- **Servicios por reglas** (`servicios_reglas.py`, en `_servicios_por_reglas`
  antes de todo): en cada mensaje con un pedido («quiero», un verbo de obra,
  «también / además») se detectan los trabajos del catálogo con su **id
  canónico** (`canonico`: clave del catálogo o `familia:<id>`; la pintura se
  separa en `pintura_interior`, `pintura_exterior` y `pintura`). El nombre de la
  ficha, del resumen y de la solicitud es el canónico; `consulta` es el texto
  con el que `estimado_referencial` resuelve las variantes. La lista solo crece:
  `_aplicar_actualizaciones` no deja que el modelo quite, reemplace ni agregue
  (solo con la ficha vacía y nada visto por las reglas). La medida dicha en la
  misma frase va a ese servicio; la del modelo solo vale con un número en el
  mensaje del cliente y nunca como «unidades» si hay m². Quitar: solo con frase
  explícita («mejor no quiero pintar», «olvida el enchape») y confirmación
  (`cfg.CONFIRMA_QUITAR`, botones `BOTONES_QUITAR`). Repetir uno presente:
  «Eso ya lo tengo anotado en tu solicitud: …».
- **Avanzar:** `es_avance` («sí, sigamos», «dale», «continuemos», «quiero
  cotizar») con un trabajo en la ficha inicia el consentimiento (`_avanzar`;
  el área que falta queda «por medir en la visita»). El botón «Sí, sigamos»
  sin medida hace lo mismo. Con los mínimos, `_paso_siguiente` cambia la
  pregunta final del modelo por «¿Seguimos con la cotización?» (una vez).
- **«No sé» la medida:** por el estado (paso pendiente o el área como único
  mínimo que falta). El área por medir no se vuelve a preguntar; a la tercera
  pregunta del modelo queda por medir en la visita. Una pregunta repetida que
  el validador rechaza da `cfg.MEDIDA_EN_LA_VISITA` o `cfg.YA_ANOTADO_CORTO` +
  «¿Seguimos…?» (`_tras_pregunta_repetida`), nunca «Cuéntame si quieres agregar
  algo más». En los datos, una medida dada tarde se anota (`_medida_en_datos`).
- **Precio:** `pide_precio` tolera mayúsculas y errores; con un trabajo en la
  ficha responden siempre las reglas (referencia, total o, sin rango, la
  respuesta guiada). Tras el envío, la misma referencia o total
  (`_precio_tras_envio`).
- **Corregir la medida** antes de enviar: `_corregir_medida` («Listo, actualicé
  el área a X m²» o «¿Cuál es la nueva medida en m²?»).
- **Tras cerrar:** «nueva» → `cfg.NUEVA_SOLICITUD` (sesión y estado nuevos);
  saludo → `cfg.SALUDO_TRAS_ENVIO` (`_tras_envio_por_reglas`).
- **Contacto:** sin celular ni correo se pide uno; el celular dado después se
  guarda y se sigue.

Pruebas: `tests.guiones.test_n30` y los caminos c71–c83. Detalle: `docs/matriz_caminos.md`.

### N29: preguntas duplicadas, saludo en los datos y contacto con una persona

- **Una pregunta por paso:** `conductor.despues` pasa toda respuesta por
  `conductor_validador.sin_preguntas_duplicadas`: nombre, celular, correo,
  ubicación o «¿Seguimos con la cotización?» una sola vez (por paso y por texto
  normalizado); queda la última, que es la de la regla.
- **Saludo con un paso pendiente:** regla, sin modelo: `cfg.SALUDO_EN_DATOS` +
  la pregunta del paso. El validador quita «¿En qué podemos ayudarte hoy?»
  después del primer turno (con el saludo).
- **Contacto con una persona:** en la autorización, el nombre o el celular, un
  servicio agregado (o ya anotado: `cfg.YA_ANOTADO_CONTACTO`) o una pregunta de
  precio se responden y `decidir` vuelve a hacer la pregunta del flujo
  (`contacto_persona.pregunta_pendiente`), con sus botones, sin «¿Seguimos…?».
  Solo en modo conductor; con `LLM_MODO=reglas` sigue como antes.

Pruebas: `tests.guiones.test_n29`. Detalle de los defectos: `docs/matriz_caminos.md`.

### N26: mesones restablecidos, redondeo y toma de datos

- **Mesones:** como en N24 (arriba). `precio_pendiente_del_dueno` vacío otra vez.
- **Redondeo:** los totales y ejemplos del rango se redondean al millar con la mitad
  hacia arriba (`estimado_referencial.redondear_millar`, con `Decimal`): 2,5 m² ×
  $37.000 = $92.500 → «aproximadamente $93.000». `round()` de Python redondea la
  mitad al par ($92.000). El árbol muestra el producto exacto (sin cambios).
- **Fuera de alcance en la toma de datos** (`conductor._decidir_fase` y
  `contacto_persona`): «¿cuánto cuesta un computador?» (`es_fuera_de_alcance`: el
  precio de algo que no es un trabajo, o una pregunta fuera de tema) recibe
  `FUERA_DE_ALCANCE_CORTO` y la pregunta pendiente del paso; nunca el texto de
  precios. También en el contacto con una persona (oferta, nombre y celular).
- **Corrección del nombre al pedir el teléfono:** «me llamo X», «mi nombre es X»,
  «corrijo: X» (`conductor_datos.nombre_corregido`: nombre y apellido validados,
  sin palabras de datos como «celular» o «correo») actualiza el nombre, responde
  «Listo, corregí tu nombre: X.» y vuelve a pedir el teléfono. Lo mismo en el
  celular del contacto con una persona.

Pruebas: `tests.guiones.test_n26`, `apps.chatbot.test_mesones_n24`.

---

## Cadena de proveedores (N20)

Orden de intento del turno del modelo (`conductor_modelo.cadena()`):

1. **Groq** (`LLM_NUBE_*`), como antes: el primer modelo de `LLM_NUBE_MODELOS`
   y, si falla, el segundo (con un solo modelo, el mismo dos veces).
2. **Gemini** (`LLM_NUBE2_*`, API compatible con OpenAI): sus modelos de
   `LLM_NUBE2_MODELOS` (el ID del modelo Flash viene de la configuración,
   nunca del código). Sin clave o sin modelos: apagado, sin error.
3. **Local** (Ollama), solo con `LLM_RESPALDO_LOCAL=1`: una petición a la vez
   (candado); si está ocupado se pasa a las reglas sin esperar. Plazos de N18.
4. **Reglas** (`respaldo_por_reglas`, N18): nunca «escríbelo de nuevo».

Con `LLM_PROVEEDOR=local` la cadena es solo el local (como en N18).

### Presupuesto del turno

`LLM_PRESUPUESTO_TURNO_S` (85, nunca más de 85) cuenta desde
`conductor.abrir_turno()` (`cmod.iniciar_turno()`). Cada intento usa
`min(su plazo, lo que queda − 5 s)`; si quedan menos de 3 s útiles, se corta
la cadena y responde el respaldo por reglas (traza `sin_presupuesto`).

### Qué cuenta como fallo (una vez por proveedor y por turno)

Error de red, plazo vencido, 429, 5xx (incluido «sobrecargado»), respuesta
vacía (`RespuestaVacia`) o bloqueada por filtros (`RespuestaBloqueada`), y
salida sin JSON válido después del reintento de corrección del validador
(`json_invalido`, en `conductor._consultar`). Un proveedor que falló no se
vuelve a intentar en ese turno (tampoco en la corrección). Un 400 no cuenta
como fallo, pero la cadena sigue al siguiente.

### Interruptores (uno por proveedor: `nube`, `nube2`, `local`)

| Caso | Efecto |
|---|---|
| 2 fallos seguidos | abierto 3 min (`LLM_INTERRUPTOR_PAUSA_S`), luego una prueba |
| 429 por minuto | abierto 60 s (`Interruptor.abrir`) |
| 429 por cupo diario agotado (`per day`, `PerDay`, TPD, RPD) | abierto 15 min |

### JSON y parámetros

- Groq: `response_format={"type": "json_object"}` (como antes).
- Gemini: `LLM_NUBE2_JSON_MODO=prompt` (por defecto) agrega a las instrucciones
  «Responde únicamente con el objeto JSON…» y la salida pasa por el validador
  de siempre; `response_format` envía el parámetro de la API.
- Gemini recibe solo `reasoning_effort` (`LLM_NUBE2_ESFUERZO`, «low»), nunca
  combinado con otros parámetros de razonamiento.
- Si responde 400 por un parámetro opcional, UN reintento sin él; el motivo
  queda en la traza (`parametro_rechazado`).

### Enmascarado

Se arma UNA sola vez en `conductor_modelo.entrada()`: el estado pasa por
`conductor_estado.para_modelo` (contacto solo «dado»/«falta») y el historial y
el mensaje por `llm_cliente.preparar_para_nube`. Ese mismo texto va a todos
los proveedores (prueba `EnmascaradoTests` de `test_cadena_n20.py`).

### Límite de tokens de Gemini (N21)

`LLM_NUBE2_MAX_TOKENS` (500, como antes). Si el modelo de Gemini razona, los
tokens del razonamiento cuentan dentro de ese límite y el JSON puede salir
cortado (la respuesta termina con `finish_reason` «length» y el validador la
rechaza). Si pasa, probar 1500. `manage.py probar_proveedores` lo indica en la
columna del motivo: `cortada_por_longitud`.

### Auditoría

`ChatMessage.llamadas_modelo`: una fila por intento con proveedor, modelo,
latencia y resultado (`ok`, `timeout`, `http_429`, `http_429_dia`, `http_503`,
`vacia`, `bloqueada`, `json_invalido`, `circuito_abierto`, `ocupado`,
`sin_presupuesto`), más `parametro_rechazado` si lo hubo. El respaldo por
reglas queda en `motivo_detallado` (`respaldo_por_timeout:…`) y en el origen
del mensaje.

### Probar a mano (llama a los proveedores reales)

```powershell
.\operacion\probar.ps1 -Modo nube -UrlBase <url-groq> -Modelos m1,m2 -Nube2Modelos <id-flash> -RespaldoLocal
python manage.py probar_proveedores   # cada proveedor configurado; nunca muestra claves
```

Producción (solo documentación; `start_produccion.ps1` no se cambió): para
activar la cadena basta con definir `LLM_NUBE2_CLAVE`, `LLM_NUBE2_MODELOS` y,
si se quiere el local de respaldo, `LLM_RESPALDO_LOCAL=1` en el entorno del
servicio.

---

## N23: después del envío, varios servicios, total y caminos

### Después de enviar la solicitud

Las etapas posteriores al envío las deciden las **reglas**
(`apps/chatbot/engine/post_envio.py`); el modelo del conductor no se llama.

| Etapa | Mensaje | Qué pasa | Qué se guarda |
|---|---|---|---|
| Solicitud enviada | «cambiar las medidas», «el área», «en realidad son 70 m²» | Pide la nueva medida en m² (o la toma del mensaje), la valida (1 a 100.000) y confirma «Listo, actualicé el área a X m²». | Ver «Estados de la solicitud». |
| Solicitud enviada | nombre, celular, correo, ubicación, visita | «Eso lo ajusta el equipo cuando te contacte para confirmar la visita. ¿Quieres agregar algo para el equipo?» | Si responde algo: nota de la solicitud. |
| Solicitud enviada | «quiero agregar un comentario» | Pide el comentario. | Nota «Comentario del cliente después del envío: …». |
| Solicitud enviada | lo demás (dudas, costo, materiales, visita, «nueva») | El flujo de siempre tras la solicitud (sin el modelo del conductor). | — |
| Cerrada | cualquier texto | «Tu solicitud ya quedó registrada y no puedo modificarla desde aquí. Si quieres cambiar algo, el equipo lo ajusta cuando te contacte, o escribe «nueva» para crear otra solicitud.» | — |
| Cerrada | despedida o gracias | La despedida corta. | — |
| Cerrada | «nueva» | Conversación nueva. | — |

### Estados de la solicitud y el cambio después del envío

`ProjectInquiry.estado`: pendiente, contactado, descartado (y los eventos del
historial; abrir la solicitud en el panel registra «Revisada»).

- **Estado inicial** = pendiente y sin el evento «Revisada»: el área se
  **sobrescribe** (`area_m2`, y `area_o_longitud` si hay un solo servicio).
- **Después** (ya revisada, contactada o descartada): **no** se sobrescribe;
  queda la nota «El cliente indicó después del envío: área 55 m²» en las notas
  internas y la marca **«con cambios del cliente»** (`con_cambios_cliente`).
- Cada cambio queda en `CambioSolicitud` (campo, valor anterior, nuevo, fecha y
  hora, origen «Cliente por el chat», aplicado o como nota) y el panel lo
  muestra en «Cambios del cliente después del envío». Código:
  `apps/requests_mgmt/cambios.py`.

### Validador (2.5 a 2.7)

- **Promesa de cambio:** el modelo nunca puede decir «actualizamos tu
  cotización», «modifico tu solicitud», «cambio tu cita»… (motivo
  `promesa_de_cambio`, con la corrección explicada).
- **Saludo a mitad:** después del primer turno se quita «¡Hola!», «Hola,
  Daniela.», «¡Hola de nuevo!», «Buenos días» (normalización `saludo_a_mitad`).
- **Respaldo dirigido:** si las dos salidas del modelo se rechazan, se atiende
  lo que dijo el cliente: precio → la referencia o el total; una medida → se
  confirma; fuera de alcance → el texto fijo.
- **Respuesta cortada:** la ruta genérica de la nube (dudas) usa los ajustes
  por modelo y, si `finish_reason` es «length», deja solo las frases completas
  (sin ninguna, falla y sigue el respaldo).

### Varios servicios (Parte 3)

«Sí, también enchaparla», «y también…», «además quiero…» con un trabajo en la
ficha: una **regla** agrega el trabajo a `estado["servicios"]` (nunca lo ignora
ni lo reemplaza). Del catálogo, con su nombre («cerámica»); si no está, como
texto libre marcado «por definir en la visita». El modelo no lo duplica ese
turno. El resumen final y la solicitud listan todos los servicios.

### Rango por variante y total (Parte 4)

- Sin medida: el rango por variante («a una mano: $6.000–$9.000; a dos manos:
  …»), con la mano de obra en una frase; máximo 70 palabras (si no cabe, el
  rango junto de antes).
- Varios servicios: la referencia de cada uno que la tenga y «Esta referencia
  es solo de la pintura; el enchape se cotiza aparte en la visita».
- Con la medida en m² y pidiendo precio (`CONDUCTOR_ESTIMADO_TOTAL_ACTIVO`):
  «Con 30 m², serían aproximadamente entre $X y $Y con materiales (solo mano de
  obra: …). El valor final se confirma en la visita técnica, que es gratuita.»
- Si ya se mostró y vuelve a pedir el precio: el resumen en una frase y la
  pregunta de seguir una sola vez.

### Batería de caminos (Parte 5)

- Matriz de estados × eventos: `docs/matriz_caminos.md`.
- Caminos: `tests/guiones/caminos/escenarios.py` (43); prueba con el modelo
  simulado: `python manage.py test tests.guiones.caminos --parallel 1`.
- Contra el proveedor configurado: `python manage.py probar_caminos` (la nube
  solo si la corre el desarrollador; se niega sin proveedor ni clave; CSV y
  Markdown en `resultados/caminos/`, con la columna «juicio»).

## Flags

| Variable | Valor | Efecto |
|---|---|---|
| `LLM_MODO` | `conductor` | Modo conductor. Es el valor por defecto en `config.settings.development` (fuera de las pruebas). |
| `LLM_MODO` | `reglas` | Comportamiento de siempre. Por defecto en `base.py`, producción y pruebas. |
| `LLM_CONDUCTOR_TIMEOUT_S` | 10–12 (11) | Plazo de cada llamada del modo conductor con la nube. |
| `LLM_LOCAL_TIMEOUT_S` | 45 (techo 85) | Plazo del local tibio en el modo conductor (un intento). |
| `LLM_LOCAL_TIMEOUT_FRIO_S` | 80 (techo 85) | Plazo del local en frío (más de 5 min sin uso o tras reiniciar). |
| `LLM_INTERRUPTOR_FALLOS` | 2 | Fallos seguidos que abren el interruptor del proveedor. |
| `LLM_INTERRUPTOR_PAUSA_S` | 180 | Segundos sin llamar a ese proveedor; luego, una prueba. |
| `LLM_NUBE2_CLAVE` | vacía | Clave del segundo proveedor (solo en el entorno). Vacía: apagado. |
| `LLM_NUBE2_URL_BASE` | `https://generativelanguage.googleapis.com/v1beta/openai/` | URL base del segundo proveedor. |
| `LLM_NUBE2_MODELOS` | (sin valor) | Modelos del segundo proveedor, separados por coma. Vacía: apagado. |
| `LLM_NUBE2_ESFUERZO` | `low` | `reasoning_effort` que se envía. |
| `LLM_NUBE2_TIMEOUT_S` | 15 | Plazo de cada intento del segundo proveedor. |
| `LLM_NUBE2_JSON_MODO` | `prompt` | `prompt` o `response_format`. |
| `LLM_NUBE2_MAX_TOKENS` | 500 | Tokens de salida de Gemini (si razona, probar 1500). |
| `LLM_RESPALDO_LOCAL` | 0 | 1: el local como último recurso de la cadena. |
| `LLM_PRESUPUESTO_TURNO_S` | 85 (máximo 85) | Presupuesto de todos los intentos del turno. |
| `CONDUCTOR_ESTIMADO_ACTIVO` | True (development) / False (base) | Rango referencial por m² sin medidas (N19). |
| `CONDUCTOR_ESTIMADO_TOTAL_ACTIVO` | True (development) / False (base) | N23: con la medida en m² conocida, al pedir precio, el total aproximado («Con 30 m², serían aproximadamente…»). Necesita también `CONDUCTOR_ESTIMADO_ACTIVO`. |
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
python manage.py test apps.chatbot.test_n23 apps.chatbot.test_probar_caminos tests.guiones.caminos apps.requests_mgmt.test_cambios_cliente --parallel 1
python manage.py test apps.chatbot.test_timeouts_n18 tests.guiones.test_n18 --parallel 1
python manage.py test apps.chatbot.test_estimado_n19 tests.guiones.test_n19 --parallel 1
python manage.py test apps.chatbot.test_cadena_n20 --parallel 1
python manage.py test apps.chatbot.test_unidades_n21 --parallel 1
```

- N18: `apps/chatbot/test_timeouts_n18.py` (techo de 85 s, frío/tibio, un
  intento con el local, interruptor, respaldo por reglas en los turnos 2 y 3,
  mensaje repetido, `llamadas_modelo`, `medir_modelo_local`);
  `tests/guiones/test_n18.py` (conversación A hasta «Seguir con la
  cotización» sin repetir preguntas y variantes de «no sé»).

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
