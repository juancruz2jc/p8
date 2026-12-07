# Matriz de caminos del chat (modo conductor) — N23, actualizada en N39

Estado de la conversación × lo que hace el cliente. Cada celda dice **qué
pasa**, **quién responde** (reglas o modelo) y **qué se guarda**, con su estado:

- **IP** = implementado y probado (entre paréntesis, el camino de
  `tests/guiones/caminos/escenarios.py` o la prueba que lo cubre);
- **IS** = implementado sin prueba;
- **NI** = no implementado;
- **NA** = no aplica en ese estado.

Correr los caminos: `python manage.py test tests.guiones.caminos --parallel 1`
(modelo simulado) o `python manage.py probar_caminos` (proveedor configurado).
En todos los turnos de todos los caminos se comprueba además: sin pregunta
repetida, sin promesas de cambio, sin saludo a mitad y sin el modelo del
conductor después del envío.

Estados (`conductor_modos`): **explorando**, **recogiendo_solicitud** (fase de
datos), **contacto_con_persona** (inactivo: `CONTACTO_EN_VIVO=False`),
**solicitud_enviada**, **cerrada** (tras la despedida con la solicitud enviada).

## explorando

| Evento | Qué pasa | Quién | Qué se guarda | Estado |
|---|---|---|---|---|
| Cambiar un dato | N30: por reglas. «Mejor son 50 metros», «en realidad son 60 m2»: «Listo, actualicé el área a X m²» (+ «¿Seguimos…?»). «¿Puedo cambiar la medida?»: «¿Cuál es la nueva medida en m²?» y el número siguiente la actualiza. Acepta «metros» sin «m2». | Reglas | Medida del servicio; `idea_aplicada.area` | IP (c02, c78, c79) |
| Preguntar precio | N30: con un trabajo en la ficha lo responden siempre las reglas (sin modelo), tolerante a mayúsculas y errores («KUANTO VALE», «cuanto bale», «en cuánto me queda todo»). Sin medida: referencia por variante; con m²: total; con varios trabajos dice qué cubre. Variantes filtradas: interior (sala, cuarto, habitación, apartamento) sin exterior; fachada solo exterior; ambiguo (casa de dos pisos) ambas. Repetido: resumen en una frase. Sin rango del catálogo: respuesta guiada sin cifras. Precio de algo fuera del catálogo: no se responde con la ficha. | Reglas | `estimado` / `estimado_total` en el estado | IP (c28–c32, c37, c44, c71–c74) |
| Medida sin asignar al avanzar | N31: «¿Esos X m² son de A o de B?» quedó sin respuesta: al avanzar se pregunta una vez más; con el botón o el nombre se anota y sigue a los datos; si no, queda como nota de la solicitud «Medida indicada por el cliente: X m² (sin asignar a un servicio)». | Reglas | `notas_solicitud` → observaciones | IP (c01) |
| «Sí, sigamos», «dale», «quiero cotizar» | N30: con al menos un trabajo, la regla inicia el consentimiento aunque el modelo haya preguntado otra cosa; el área que falta queda «por medir en la visita». Con los mínimos, la respuesta del modelo termina en «¿Seguimos con la cotización?» (una vez; la regla la agrega). | Reglas | `oferta`; medida `pendiente_visita` | IP (c12, c23, c53, c75, c76) |
| «No sé» la medida | N30: por el estado (paso pendiente de medida o el área como único mínimo que falta), no por el texto del modelo: «por medir en la visita», la referencia por m² una vez y «¿Seguimos?». El área no se vuelve a preguntar (ni una tercera vez) salvo que el cliente la dé. | Reglas | medida `pendiente_visita` | IP (c01, c23, c77) |
| Pedir persona | Oferta de contacto con una persona. | Reglas | `pidio_persona` | IP (test_conductor_n14, test_3) |
| Fuera de alcance | Lo responde el modelo con el validador; si sus dos salidas se rechazan: el texto fijo de fuera de alcance. | Modelo, respaldo por reglas | — | IP (c44) |
| Saludo | En el primer turno, el modelo puede saludar; después, el saludo se quita. | Modelo + validador | — | IP (c41) |
| Despedida | Despedida corta, sin solicitud. | Reglas | Modo cerrada (sin solicitud) | IP (test_conductor_n14, test_6) |
| Repetir el mismo mensaje | No se manda dos veces el mismo texto (se cambia la entrada o lo toma la guarda de molestia). | Reglas | `molestias` | IP (c37) |
| Agregar servicio | N30: los servicios los detectan las reglas en cada mensaje (palabras del árbol: «pintarla», «enchaparla», «el piso», «el baño») con su id canónico; la lista solo crece y el modelo no la cambia. «También / además + trabajo» fuera del catálogo: texto libre «por definir en la visita». La medida de la misma frase va a ese servicio (nunca se hereda). N32: un servicio libre nunca recibe los m² de otro (resumen: «Instalar una piscina (por definir en la visita)»; la línea Área solo cuenta los del catálogo). Repetido: «Eso ya lo tengo anotado en tu solicitud: …». | Reglas | `estado["servicios"]` (`canonico`, `consulta`, `libre`) | IP (c23–c28, c81) |
| Primer mensaje con servicio y medida | N32: si la respuesta quedó en «¿Seguimos con la cotización?», antes va el acuse «Anoto: pintura interior de la sala, 40 m².» (nombre del catálogo, espacio de una lista fija y m²; sin eco del cliente). | Reglas | — | IP (test_n32) |
| Quitar servicio | N30: solo con una frase explícita («mejor no quiero pintar», «olvida el enchape»): «¿Quito X de tu solicitud?» con botones; «Sí» lo quita, «No» lo deja. | Reglas | `estado["quitar"]` (un turno) | IP (c80) |
| Negarse al consentimiento | — | — | — | NA (se pide en recogiendo_solicitud) |
| Sin teléfono o correo | — | — | — | NA |

## recogiendo_solicitud (fase de datos)

| Evento | Qué pasa | Quién | Qué se guarda | Estado |
|---|---|---|---|---|
| Cambiar un dato | «Corregir un dato» en el resumen: se elige el dato, se escribe de nuevo y vuelve el resumen corregido. | Reglas (flujo) | El dato corregido | IP (c59) |
| Preguntar precio | N32: lo responden las reglas en cualquier paso (detección tolerante): total aproximado con el área (si el interruptor está activo), si no la referencia por variante filtrada por interior / exterior; sin rango, el texto sin cifras. Después, la pregunta del paso. El modelo no responde precio aquí. | Reglas | — | IP (c60) |
| Pedir persona | Se ofrece la persona sin perder lo ya tomado. | Reglas | `pidio_persona` | IP (c36) |
| Fuera de alcance | Desvío: se responde y se retoma el paso. N31: las preguntas del modelo se quitan (queda su oración informativa) y la única pregunta es la del paso, puesta por la regla. | Modelo + reglas | — | IP (c53) |
| Consentimiento sin «Acepto / No acepto» | 1.º: «Por ahora, ¿autorizas…?»; 2.º: «Para seguir, toca…». N31: 3.º (y los impares siguientes): «Para continuar necesito tu autorización: toca «Acepto» o «No acepto». Si prefieres no darla, puedes escribirnos por WhatsApp.»; sin «Sigo aquí contigo» ni el párrafo completo. | Reglas | — | IP (c26) |
| Resumen con área por medir | N31: «• Área: por medir en la visita» (todos los trabajos sin medida) o «X m²; por medir en la visita para …» (algunos). N33: en la línea Área los servicios por definir van sin «(por definir en la visita)» (queda en la línea Servicios) y con «y» entre los dos últimos: «Área: 40 m²; por medir en la visita para Piso y Una pérgola de madera». | Reglas (flujo) | `area_pendiente` en el servicio | IP (c01, c23, c25, c26) |
| Saludo | N29: regla, sin modelo: «¡Hola de nuevo! Seguimos con tu solicitud: » + la pregunta del paso (siempre, no solo la primera vez). | Reglas | — | IP (c61) |
| Despedida | «Lo dejamos aquí. Tu solicitud todavía no se ha enviado». | Reglas | Nada se envía | IP (c52) |
| Repetir el mismo mensaje | N32: «no entiendo» (o una queja equivalente) lo decide la guarda de molestia por reglas, ANTES del modelo: 1.ª, disculpa + la pregunta del paso; 2.ª, la persona (botón) + la pregunta; 3.ª, N34: «Veo que no te estoy entendiendo y no quiero hacerte perder tiempo. ¿Prefieres que una persona del equipo te contacte?» SOLO, con el botón (sin la pregunta del paso). En el turno inmediato: «sí», «claro», «que me contacten» → el contacto con una persona, directo a sus datos (consentimiento y datos ya dados se reutilizan); «no» → «Listo, seguimos aquí.» + la pregunta del paso, sin modelo; otra cosa → respuesta normal del paso. Desde la 4.ª alterna con otra redacción + la pregunta. En el celular y el correo no se ofrece la persona (N14); en la referencia (texto libre) «no entiendo» lo atiende el flujo de siempre. | Reglas | `desvio.quejas`, `oferta_molestia` (un turno) | IP (c62, test_n34) |
| Respuesta sin la pregunta del paso | N33: la pregunta del paso se reconoce por su idea (nombre completo, celular, correo, ubicación, zona, referencia), en forma corta o larga; si ya está, no se agrega otra (c60 terminaba en «¿Cuál es tu nombre completo? Para que nuestro equipo te contacte, ¿cuál es tu nombre completo?»). N32: en toda la toma de datos, si la respuesta final (modelo, reglas, la variante de un texto repetido o las invariantes) no trae la pregunta del paso pendiente, se agrega al final (`_decidir_fase` y `despues`). Nunca «Lo siento, no entiendo.» ni una oferta de persona sin la pregunta. Excepciones: despedida, salida, el paso que avanzó, el texto fijo de la tercera «no entiendo» (N34) y las versiones cortas de los pasos cerrados (consentimiento, mapa). | Reglas | — | IP (c62, test_n32) |
| Agregar servicio | No se agrega en la toma de datos (la lista de pasos queda fija al empezar). | — | — | NI |
| Negarse al consentimiento | No se guarda nada ni se crea la solicitud. | Reglas | — | IP (c33) |
| Sin teléfono o correo | Sin correo: se sigue. Sin celular: se pide otro medio. | Reglas | El dato que haya | IP (c34, c35) |

## contacto_con_persona (inactivo)

| Evento | Qué pasa | Quién | Qué se guarda | Estado |
|---|---|---|---|---|
| Cambiar un dato | N26: en el paso del celular, «me llamo X» / «mi nombre es X» / «corrijo: X» corrige el nombre, lo confirma en una frase y vuelve a pedir el celular. | Reglas | El dato del paso | IP (c63) |
| Preguntar precio | Texto de precio de las reglas (se cotiza en la visita) con «Cotizar ese trabajo». | Reglas | — | IP (c64) |
| Pedir persona | Se confirma el contacto. | Reglas | — | IP (test_conductor_n14, test_3) |
| Fuera de alcance | N26: el texto de fuera de alcance (corto) y se retoma la oferta de contacto, con sus botones; nunca el texto de precios. | Reglas | La oferta de contacto | IP (c65) |
| Saludo | Saludo corto, se conservan los botones del paso. | Reglas | — | IP (c66) |
| Despedida | Despedida corta. | Reglas | — | IP (test_conductor_n14, test_3) |
| Repetir el mismo mensaje | La escalera sube (E1 → E2, autorización) y luego reformula el paso. | Reglas | — | IP (c67) |
| Agregar servicio | Se agrega a la ficha y (N29) se vuelve a hacer la pregunta pendiente del contacto (autorización, nombre o celular), nunca «¿Seguimos con la cotización?». Igual con una pregunta de precio. | Reglas | Servicio | IP (c68) |
| Negarse al consentimiento | «Sin problema, no guardo nada»; no se crea nada. | Reglas | — | IP (c69) |
| Sin teléfono o correo | Se vuelve a pedir el celular de 10 dígitos (con «Ya no, gracias»); no se ofrece otro medio. | Reglas | — | IP (c70) |

## solicitud_enviada

| Evento | Qué pasa | Quién | Qué se guarda | Estado |
|---|---|---|---|---|
| Cambiar un dato (área) | Pide la nueva medida en m² (o la toma del mensaje), la valida y confirma «Listo, actualicé el área a X m²». Si ya se revisó: nota. | Reglas | `area_m2` o nota + `con_cambios_cliente`; `CambioSolicitud` | IP (c03–c07) |
| Cambiar un dato (personal o visita) | «Eso lo ajusta el equipo cuando te contacte…» + «¿Quieres agregar algo para el equipo?». N32: la petición queda YA como nota «El cliente pidió corregir: correo» (celular, fecha de la visita, dirección, nombre) y la solicitud queda «con cambios del cliente», aunque después diga «no». | Reglas | Nota + `con_cambios_cliente` + `CambioSolicitud` («correccion»); la respuesta, como otra nota | IP (c09–c11) |
| Preguntar precio | N30: la misma referencia o total que antes del envío (mismo interruptor), coherente con el cierre que invita a preguntar «cuánto saldría»; no «se cotiza en la visita». | Reglas | — | IP (c45, c83) |
| Pedir persona | El flujo de contacto de siempre. | Reglas | — | IP (c46) |
| Fuera de alcance | N32: el texto de fuera de tema de las reglas: «En p8 nos dedicamos… con ese tema no puedo ayudarte. Tu solicitud ya está registrada; si necesitas algo sobre ella, dime.». Nunca «No te preocupes.». | Reglas | — | IP (c19) |
| Saludo | N30: «¡Hola! Tu solicitud ya quedó registrada. Si necesitas otra cosa, escribe «nueva»; si quieres ajustar algo, el equipo lo hace cuando te contacte.». | Reglas | — | IP (c47) |
| Despedida | Despedida; pasa a cerrada. | Reglas | Modo cerrada | IP (c20) |
| Repetir el mismo mensaje | Guarda de repetición y de molestia. | Reglas | — | IP (c51) |
| Agregar servicio | Nota para el equipo «También quiere: …» (la solicitud no cambia). | Reglas | Nota + `CambioSolicitud` | IP (c48) |
| Comentario | «¿Quieres agregar algo para el equipo?»: el mensaje queda como nota. | Reglas | Nota + `CambioSolicitud` | IP (c12) |
| Negarse al consentimiento / sin teléfono | — | — | — | NA |

## cerrada

| Evento | Qué pasa | Quién | Qué se guarda | Estado |
|---|---|---|---|---|
| Cambiar un dato | Texto fijo: «Tu solicitud ya quedó registrada y no puedo modificarla desde aquí…». | Reglas | — | IP (c01, c08, c43) |
| Preguntar precio | N30: la misma referencia o total que antes del envío (antes: texto fijo). | Reglas | — | IP (c18) |
| Pedir persona | N32: «Tu solicitud ya está registrada y el equipo te contactará. Si quieres hablar ya con una persona, puedes escribirnos directamente por WhatsApp» (el enlace del rechazo del consentimiento). | Reglas | — | IP (c49) |
| Fuera de alcance | N32: el mismo texto de fuera de tema que tras el envío; si insiste con algo que no es fuera de tema, el texto fijo de cerrada. | Reglas | — | IP (c01, c13, c14) |
| Saludo | N30: «¡Hola! Tu solicitud ya quedó registrada. Si necesitas otra cosa, escribe «nueva»; si quieres ajustar algo, el equipo lo hace cuando te contacte.». | Reglas | — | IP (c17) |
| Despedida o gracias | La despedida corta. | Reglas | — | IP (c15) |
| Repetir el mismo mensaje | Texto fijo (si es idéntico al anterior, la guarda le antepone «Sigo aquí contigo.»). | Reglas | — | IP (c01, c14) |
| Agregar servicio | Texto fijo. | Reglas | — | IP (c50) |
| «nueva» | N30: «Listo, empecemos una nueva solicitud. ¿Qué trabajo tienes en mente?» y la ficha queda vacía. | Reglas | Sesión y estado nuevos | IP (c16, c42) |
| Negarse al consentimiento / sin teléfono | — | — | — | NA |

## Resumen

| Estado | IP | IS | NI | NA |
|---|---|---|---|---|
| explorando | 13 | 0 | 0 | 2 |
| recogiendo_solicitud | 12 | 0 | 1 | 0 |
| contacto_con_persona | 10 | 0 | 0 | 0 |
| solicitud_enviada | 10 | 0 | 0 | 1 |
| cerrada | 9 | 0 | 0 | 1 |
| **Total** | **54** | **0** | **1** | **4** |

### N39: batería con el modelo real (`caminos_20261207_122142`), tras N38

Origen: c93 y c94 fallaban; c95–c97 mostraban el mismo patrón. Con el modelo
real, el turno 1 pregunta los metros de los dos trabajos, así que «30m2» queda
ambiguo («¿Esos 30 m² son de la pintura o del enchape de cerámica?»). La
respuesta siguiente se tomaba como si contestara: «El enchape solamente a cómo
está?» asignaba los 30 m² al enchape, y «también quiero un mesón y un portón»
los asignaba a la pintura. Con el modelo simulado de siempre, c93–c97 no
llegaban a la ambigüedad: el turno 1 preguntaba por la pintura.

| Punto | Defecto real | Solución |
|---|---|---|
| 1. Medida ambigua | Una pregunta de precio o un alta de servicios resolvía la ambigüedad (asignación arbitraria). Tras «cuánto cuesta el piso», la medida pasaba en silencio a `medida_sin_asignar` y el cierre preguntaba «¿cuánto mide la pintura?». | `conductor._resolver_medida_ambigua`: solo la resuelven el botón, el nombre de un candidato, «de todo / en total / los dos» o «no sé». Una pregunta o un mensaje con trabajos que no son candidatos no es respuesta (`_no_responde_ambigua`): la ambigüedad sigue pendiente (`medida_ambigua.candidatos`), el turno se atiende y el cierre la vuelve a preguntar (`reabrir_ambigua`, desde `despues`; si el turno anterior ya la hizo, con la otra forma «Y los 30 m² que me dijiste, ¿son…?»). Mientras tanto `_con_pregunta_siguiente` no pregunta la medida de un trabajo. Una medida suelta nueva actualiza la pendiente. «Sí, sigamos» la vuelve a preguntar antes de los datos (N31). `_preguntar_de_cual` ya no asigna sola la segunda vez. |
| 2. Acuse | «Listo, anoté 30 m² para la pintura» en lugar del acuse del mesón y el portón. | Efecto del punto 1: el alta sigue su camino (`_agregado_por_reglas`) y el cierre re-pregunta. |
| 3. Promesa vs. resumen | «dejo los 30 m² anotados…», pero el resumen decía solo «Área: por medir en la visita». | Nota «El cliente mencionó unos 30 m² sin precisar a qué servicio pertenecen» (observaciones; panel: «Observaciones del cliente»). Resumen: «Área: por medir en la visita (el cliente mencionó unos 30 m²)» (`conversation_manager._con_medida_mencionada`). «No sé» a la primera pregunta: «No te preocupes… Dejo los 30 m² anotados…». |
| 4. Ejemplos del prompt | «¡Claro! (ej.: sala, dormitorio, oficina, etc.) ¿Seguimos…?» (c26, c45). | Motivo `ejemplo_del_prompt` (`conductor_validador.ejemplo_del_prompt`): sin reintento, responden las reglas y las actualizaciones validadas se aplican. |
| 5. Menores | «El porton»; «Anoto: casa, 2 pisos. ¡Hola! Para poder…» (c84, c92). | `respuesta_servicios._palabra_del_cliente` conserva la tilde (la del cliente o la de la base). El validador quita el saludo del modelo también en el primer turno si el cliente no saludó. |

Caminos nuevos, con la salida real del turno 1 (`MODELO_N39`): c98 (alta de
servicios con ambigüedad), c99 (precio de un candidato: sigue pendiente) y
c100 (precio de servicios no candidatos, luego «de todo»). c01: la nota y el
resumen nuevos. Pruebas: `tests.guiones.test_n39`.

Decisiones del dueño (N39):
- **Tope contra el bucle**: `MAX_VECES_AMBIGUA = 2`, contando todas las veces
  que el cliente vio la pregunta, incluida la del cierre. Después, lo que no la
  responda («sí, sigamos», otra pregunta, otro tema) la deja como nota «por
  medir» (`_medida_como_nota`, `_avanzar`). Se le dice al cliente («Dejo los
  30 m² anotados…») y el flujo sigue. c01 y `test_n31` se ajustaron a esto: el
  «Sí, sigamos» tras «Pero quisiera antes el precio» ya pasa a los datos.
  `TopeAmbiguaTests` cubre «sí, sigamos» ×3 y los cambios de tema.
- **c57**: una medida nueva tras cerrar la ambigua con «no sé» se pregunta
  sola (sin volver a los 30 m², que siguen como nota) y el nombre de un
  servicio la asigna.
- **c93**: usa la salida real del turno 1 (`MODELO_N39`); los 30 m² quedan como
  nota (`notas_ficha`, afirmación nueva de `motor_caminos`).

### N40 — rejas duplicadas, «en general» y resumen (prueba en vivo)

| Camino | Qué cubre |
|---|---|
| c101 | «Tengo en mente poner unas rejas también»: las reglas la agregan y la acusan (el modelo solo decía «¿Seguimos…?»); «no, quiero poner unas rejas»: «Eso ya lo tengo anotado», nunca un trabajo especial. |
| c102 | «De la casa en general» responde «¿Esos 30 m² son…?»: 30 m² para los dos, sin «¿Qué trabajo tienes en mente?». |
| c103 | Resumen con pintura y enchape de 30 m² y rejas sin medida: sin duplicados, sin «Tu idea»/«Detalles» repetidos y «Área: 30 m² para pintura y enchape de cerámica; por medir en la visita para Rejas». |

Si el modelo falla con trabajos en la ficha, responden las reglas del
conductor (`_respaldo_con_ficha`), no el flujo antiguo. Pruebas:
`tests.guiones.test_n40` (clave suelta, introducciones, «de todo», conteo,
respaldo con ficha).

### N37: recorrido manual con el modelo real (7-dic-2026), tras N36

Origen: casa, pintura (30 m²) y enchape de cerámica sin medida. «¿Pero cuánto
cuesta el enchape?» y «el precio de las rejas» recibían el precio de la
PINTURA; «también quiero un mesón y unas rejas» no nombraba las rejas y
llamaba «de la cocina» al mesón; «no lo sé, son muy caras?» ignoraba la
pregunta; «Entiendo que buscas información sobre las rejas.» pasaba; el
modelo escribía «¿Cuántos metros… necesita…?». Cada cambio es una regla
general; el orden de `_decidir_turno` no cambió (los ganchos van dentro de los
bloques que ya existían).

| Parte | Defecto real | Solución |
|---|---|---|
| 1. Precio por servicio | El precio de otro servicio (la pintura) a una pregunta por el enchape o las rejas. | `precio_servicio.py`: la pregunta de precio que nombra servicios (léxico canónico, base de conocimiento, «eso» / «son caras?» = el último servicio nombrado, «¿y las rejas?» justo tras un precio, o el objeto de «precio del drywall») se responde por ESOS servicios: con medida, el total; sin medida, la referencia; sin rango, «X se cotizan en la visita técnica, según el diseño y la medida.». En exploración (`conductor._precio_nombrado`, al inicio del bloque de precio), en la toma de datos (`_precio_en_datos`) y tras el envío. `pide_precio` reconoce «a cómo está» y «son caras». |
| 2. Varias intenciones | «no lo sé, son muy caras?», «30m2, y cuánto sale?»: solo se atendía el dato. | `conductor.partir_mensaje` (dato, pregunta): primero el dato (por medir / la medida) y luego la respuesta a la pregunta, antes de la pregunta final (`_con_pregunta_contenida`). Los m² del dato no son hipotéticos. |
| 3. Alta de varios | Solo «el mesón de la cocina; lo agregué»; las rejas, ni nombradas. | `_libres_pedidos`: lo pedido que está en la base y no en el catálogo se anota libre; `_agregado_por_reglas` reconoce cada uno («Las rejas las anoté; se revisan en la visita técnica.»). `servicios_reglas._sin_espacio_no_dicho`: «Mesón» si el cliente no dijo el espacio. El detector hereda el pedido («además quiero un mesón y unas rejas»). |
| 4. Respuestas vacías | «Entiendo que buscas información sobre las rejas.» | `registro_modelo.es_vacia` → motivo `respuesta_vacia` (sin reintento): responden las reglas (precio, base de conocimiento o la pregunta siguiente, sin repetir la anterior). «Eso es de pintura, quiero saber de las rejas» → «Tienes razón, disculpa.» + lo de las rejas (frustración leve). |
| 5. Registro | «¿… necesita pintar y enchapar?» | `registro_modelo.a_tuteo` en el validador (motivo informativo `tuteo_corregido`): necesita → necesitas, usted, le ayudo, su casa. «El equipo puede», «¿Cuántos m² tiene la sala?» no cambian. |

Caminos c93–c97 (precio por servicio, el portón en lugar de las rejas, «¿y el
mesón?», «cuánto cuesta el piso», drywall y tejas). Pruebas:
`tests.guiones.test_n37` (incluye una prueba sobre TODOS los servicios de la
base: la respuesta nombra el servicio y no trae el rango de otro).

### N36: recorrido manual con el modelo real (7-dic-2026), tres conversaciones

Origen: «pintar y enchapar» + «30m2» (el modelo inventó demolición,
estructura, eléctricos y fontanería; «Área: por medir»), «¿Cuánto saldría
todo?» tras enviar (respuestas cortadas) y «nueva» (se usaban los 30 m² de la
solicitud anterior). Cada cambio es una regla general; el orden de
`_decidir_turno` no cambió.

| Parte | Defecto real | Solución |
|---|---|---|
| 1. Traza | «30m2» no tiene dos letras seguidas: `capa_intencion._es_boton` lo tomaba por botón → regla «evento» → `_flujo` (el flujo de siempre, que no conoce los servicios del conductor) colgaba los 30 m² de la casa. | `_es_boton` excluye las medidas escritas (`_MEDIDA_ESCRITA`). |
| 2. Anclaje | La respuesta libre del modelo nombraba obras y rasgos que nadie dijo. | `anclaje.fuera_de_anclaje` → motivo `respuesta_sin_anclaje`, sin reintento. Reemplazo: la base de conocimiento si la pregunta coincide; si no, «Eso lo define el equipo en la visita técnica.» + la pregunta siguiente de las reglas. |
| 3. Medida antes | Medida antes que los servicios o tras «pintar y enchapar» sin decir de cuál. | `_ubicar_medida`: sin servicios queda pendiente (`medida_sin_asignar`); un trabajo la recibe; varios: «¿Esos X m² son de A o de B?» con botón «De todo»; «de todo», «en total», «los dos» o nombrar todos: a todos. «pintar y enchapar 30m2» también pregunta. |
| 4. «nueva» | Quedaban datos de la solicitud anterior. | `reiniciar_completa` (todos los campos de `SesionChat`) + `capa.clear()` + `ce.nuevo()`. «la medida no la sé» deja por medir TODOS los trabajos sin medida; «no quiero usar esa medida» la quita (`_DESCARTA_MEDIDA`) y queda por medir. |
| 5. Variantes | La variante de un texto repetido se quedaba con la primera línea («…tras la visita técnica:» sin la lista). | `capa_intencion._variante`: frase de apoyo + el texto COMPLETO. Las tuplas de variantes llevan los mismos elementos (pregunta, lista, cifras). |
| 6. Preguntas | «Eso ya lo tengo anotado» a «¿lo hacen?» y «¿qué tipos…?»; el modelo inventaba texturas y colores. | `respuesta_servicios`: la respuesta aprobada de cada servicio (con «Qué incluye» si pide tipos o alcance); sin entrada, un texto sin rasgos. Exploración, toma de datos (+ el paso) y tras el envío (+ el cierre, sin tocar la solicitud). Lo pedido fuera del catálogo («unas rejas») queda anotado como libre. |
| 7. Precio | Tras enviar: «no tiene un precio automático». | El botón «¿Cuánto saldría todo?» va a `_precio_tras_envio` (la misma referencia o total de antes; sin rango, el texto sin cifras). Los m² dentro de la pregunta de precio dan el total y no se guardan (`medida_en_pregunta_de_precio`). |

Caminos c84–c92 (afirmaciones por servicios canónicos, medidas y ausencia de
las frases inventadas). Pruebas: `tests.guiones.test_n36`.

### N33: corrida con el modelo real del 7-dic-2026 (c60, c62, c25, c26)

| Parte | Defecto real | Solución |
|---|---|---|
| 1. Pregunta duplicada | c60: la regla dejaba la pregunta corta (`sin_preguntas_duplicadas`) y `despues` volvía a agregar la larga porque comparaba el texto exacto. | `conductor._tiene_pregunta_del_paso` compara por la idea del paso (`IDEAS_DEL_PASO`, `vd.campos_preguntados`) en cualquier pregunta de la respuesta. |
| 2. Tercera repetición | El texto fijo + la pregunta del paso: dos preguntas seguidas confunden el «sí» (c62). | Aplicado en N34 (puntos 1–3 de la propuesta; N14 se mantiene): el texto fijo va solo; «sí» → contacto con persona, «no» → «Listo, seguimos aquí.» + el paso. |
| 3. Línea Área | «para Instalar una piscina (por definir en la visita)» (c25, c26). | `ConversationManager._area_del_resumen`: sin el paréntesis y con «y». |

Pruebas: `tests.guiones.test_n33` (todas las combinaciones paso × precio / fuera de tema / «no entiendo») y c25, c26.

### N32: corrida con el modelo real del 7-dic-2026 (45/46; c62 fallaba)

| Parte | Defecto real | Solución |
|---|---|---|
| 1. Medida heredada | «Instalar una piscina de unos 40 m² (por definir en la visita)» (c25). | `conductor_estado.sincronizar` no le pasa los m² de la ficha de detalles a un servicio `libre`. |
| 2. Precio en datos | «Para darte un precio exacto necesitamos saber el espacio…» con 40 m² conocidos (c60). | `conductor._precio_en_datos` (reglas, `_texto_precio` común con el precio tras el envío) + la pregunta del paso. |
| 3. Paso sin salida | «Lo siento, no entiendo.» y una oferta de persona sin la pregunta del nombre (c62). | `_molestia_en_datos` antes del modelo; `_decidir_fase` y `despues` agregan la pregunta del paso si falta; las invariantes I2–I4 no reescriben esas reglas (`REGLAS_DATOS_PROPIAS`). |
| 4. Fuera de tema tras enviar / cerrar | «No te preocupes. ¿Te ayudo con algo más?» (c19); «quiero hablar con una persona» tras cerrar recibía el texto de cerrada (c49). | `_tras_envio_por_reglas` (FUERA_DE_ALCANCE_TRAS_ENVIO); `post_envio.PERSONA_CERRADA` con el WhatsApp. |
| 5. Correcciones tras el envío | No se guardaba nada si después decía «no» (c10, c11). | `cambios.pedir_correccion`: nota «El cliente pidió corregir: …» y `con_cambios_cliente`. |
| 6. Acuse | El primer turno quedaba en «¿Seguimos con la cotización?» a secas (c19, c62). | `conductor._acuse_primer_turno` en `despues`. |

Por qué en c19 respondió el respaldo: tras el envío, «¿Cuánto cuesta un
computador?» no era un precio de la ficha (`_precio_de_otra_cosa`) ni una
regla de `post_envio`, así que el conductor devolvía el flujo de siempre
(`tras_solicitud`). Ese flujo llama al entendimiento de nivel 3
(`decision_modelo`, no al modelo del conductor, por eso la afirmación
«sin_modelo» pasaba): el modelo respondió hablando del computador y clasificó
la intención como «no_se»; la guarda (`entendimiento_modelo.motivo_guarda`)
descartó la frase por «servicio_fuera_de_catalogo» y `respuesta_segura("no_se")`
devolvió «No te preocupes.» + «¿Te ayudo con algo más?». Con el proveedor
«ninguno» el mismo mensaje caía en el texto de precios del flujo. Ahora lo
responden las reglas antes de llegar al flujo.

Pruebas: `tests.guiones.test_n32` y las afirmaciones nuevas de c25, c60, c62,
c19, c10, c11, c49 (y c01, c09, c13, c14 ajustadas).

### N24: medida suelta con varios trabajos (explorando)

Con 2 o más trabajos por m² en la ficha y una medida suelta («Mide aprox unos
30m2»): si la última pregunta era de un trabajo concreto, se le asigna a ese
(c56); si no, las reglas preguntan **una sola vez** «¿Esos X m² son de A o de
B?» con un botón por trabajo (c54, c55; c01 en la conversación del 6-dic). No
se vuelve a preguntar en la conversación (c57); con un solo trabajo se asigna
como siempre (c58). No llama al modelo.

### N29: defectos de la batería con el modelo real (6-dic-2026, c61–c70)

| Defecto | Ejemplo real | Solución |
|---|---|---|
| Pregunta del paso duplicada | «¿Seguimos con la cotización? ¿Seguimos con la cotización?»; «Entiendo, ¿puedes decirme tu nombre completo? Para que nuestro equipo te contacte, ¿cuál es tu nombre completo?» | `conductor_validador.sin_preguntas_duplicadas` en `conductor.despues` (toda respuesta del conductor): cada pregunta de nombre, celular, correo, ubicación o «¿Seguimos…?» una sola vez, comparando por paso y por texto normalizado. Se queda la de la regla (la última); de la del modelo queda solo su entrada corta («Entiendo.»). |
| Saludo en la fase de datos | «hola» con el nombre pendiente: el modelo saludaba y el paso solo se retomaba la primera vez. | Regla sin modelo (`conductor.es_solo_saludo`): «¡Hola de nuevo! Seguimos con tu solicitud: » + la pregunta del paso. El validador quita también «¿En qué podemos ayudarte hoy?» después del primer turno. |
| Contacto con una persona: pregunta pendiente perdida | Pidió una persona, agregó un servicio en la autorización: «…lo agregué a tu solicitud. ¿Seguimos con la cotización?»; un precio cerraba el contacto. | `conductor.decidir` + `contacto_persona.pregunta_pendiente`: tras agregar un servicio, decir que ya estaba anotado o responder un precio, se quita «¿Seguimos…?» y se vuelve a pedir la autorización, el nombre o el celular, con sus botones; el flujo sigue abierto. |

Pruebas: `tests.guiones.test_n29` y los caminos c61, c62 y c68. Con el modelo real
la redacción varía: las afirmaciones de los turnos que redacta el modelo usan
`pregunta_con` (texto en la pregunta final, cualquier redacción) en vez de una
frase exacta.

### N31: repetición de la batería con el modelo real (6-dic-2026, 37/37 ok)

| Parte | Defecto | Solución |
|---|---|---|
| 1. Medida sin asignar | «Mide unos 30 m²» con pintura y cerámica, sin respuesta a «¿de cuál?»: la medida se perdía (c01). | `conductor._repreguntar_medida` al avanzar (una vez); sin respuesta, `notas_solicitud` en el estado y en las observaciones de la solicitud. |
| 2. Área por medir | El resumen no decía nada del área («no sé», «dale, sigamos»; c23). | «Área: por medir en la visita» en el resumen (`_area_del_resumen`), en la solicitud (`ProjectInquiry.area_por_medir`) y en el panel. |
| 3. Pregunta ajena en datos | El modelo preguntaba otra cosa además del paso (c53). | `conductor.sin_preguntas`: queda la oración informativa y la pregunta del paso. |
| 4. Consentimiento | La tercera respuesta sin «Acepto» repetía «Sigo aquí contigo…» y el párrafo completo (c26). | `cfg.CONSENTIMIENTO_INSISTE`, alternando con el texto corto. |
| 5. probar_caminos | No se sabía qué proveedor respondió cada turno. | Columna «modelo_usado» (.csv y .md) y «Resumen por proveedor» (turnos, fallos, p50 y p95 de ms); sin claves. |

Afirmaciones nuevas de `motor_caminos`: `observaciones` (texto en las
observaciones de la solicitud) y `area_por_medir`. Pruebas:
`tests.guiones.test_n31`.

### N30: las reglas son dueñas de los servicios, la medida y el paso siguiente (6-dic-2026)

Origen: batería de 70 caminos con el modelo real. El modelo solo redacta; no
se aumentó el número de llamadas al modelo por turno (varias reglas nuevas
responden sin llamarlo).

| Parte | Defecto real | Solución |
|---|---|---|
| 1. Servicios | La ficha quedaba vacía cuando el modelo no anotaba el servicio (c23); «pintar la sala» cambiaba de nombre en cada corrida; «Pintar de unos 40 m² (40 unidades)». | `servicios_reglas.detectar` en cada mensaje (id canónico; pintura interior / exterior / ambigua). La lista solo crece; el modelo solo agrega uno si la ficha está vacía. La medida de la misma frase va a ese servicio. Con m² nunca «(N unidades)». Quitar solo con frase explícita y confirmación. Repetido: «Eso ya lo tengo anotado». |
| 2. Avanzar | «Sí, sigamos» tras «¿En cuántos días…?» seguía en el modelo y nunca se registraba la solicitud (c12, c53). | `conductor.es_avance` inicia el consentimiento con un trabajo en la ficha (área por medir en la visita). Con los mínimos, `_paso_siguiente` termina la respuesta del modelo en «¿Seguimos con la cotización?». |
| 3. «No sé» | El modelo volvía a pedir el área (c01, c23). | `_no_sabe_medida` por el estado; `_paso_siguiente` no deja preguntar el área por medir ni una tercera vez; una pregunta repetida rechazada da «Si no tienes la medida, la tomamos en la visita técnica.» + «¿Seguimos…?». |
| 4. Precio | «El valor depende…» con servicio en la ficha (c28, c31, c32); «cuanto bale» sin entender (c39); exterior listado para la sala (c29, c30, c37); párrafo repetido con interior + exterior (c24); «se cotiza en la visita» tras el envío (c45, c18). | `pide_precio` tolerante; con trabajo en la ficha siempre reglas; variantes por `consulta` del servicio canónico; tras el envío, `_precio_tras_envio`. |
| 5. Corregir medida | «Eso ya lo tengo anotado. Cuéntame si quieres agregar algo más…» a «mejor son 50 metros» (c02, c40). | `_corregir_medida`: «Listo, actualicé el área a X m²» o «¿Cuál es la nueva medida en m²?». |
| 6. Tras cerrar | «nueva» iba al modelo (c16, c42); «hola» recibía el texto de cerrada (c17). | `_tras_envio_por_reglas`: textos fijos de nueva solicitud y saludo. |
| 7. Contacto | Verificado: sin celular ni correo se pide al menos uno; el celular dado después se guarda y se sigue (c34, c35, c82). | — |

Afirmaciones nuevas de `motor_caminos`: `canonicos` (ids de la ficha, sin
depender de la redacción del modelo) y `medidas` ({id: m²}). c24, c26 y c27
comprueban el servicio canónico; c62 ya usaba `pregunta_con`.
`probar_caminos --solo c01,c12,…` corre solo esos caminos.
Pruebas: `tests.guiones.test_n30` (incluye un modelo falso que responde mal) y
los caminos c71–c83.

