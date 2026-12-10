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

### N51-A — formato de precios con viñetas (9 dic)

Un solo formato (`engine/formato_precios.py`), **apagado por defecto** (interruptor
`PRECIOS_EN_VINETAS=1`). Detalle y pendiente en read2.txt, entrada 5.75. Sin caminos
nuevos: los caminos corren con el interruptor apagado. Lo que iban a ser c197–c201
está en `tests.guiones.test_n51a` (con el interruptor encendido):

| Prueba | Qué prueba |
|---|---|
| FormatoTests.test_pintura_interior_con_variantes | Pintura interior de 40 m²: título, variantes, mano de obra, cierre y pregunta en líneas aparte |
| FormatoTests.test_fachada | Fachada de 49 m²: pintura exterior + «Si hay que reparar y estucar», sin enchape |
| CortoTests.test_precio_final | «dame solo el precio final» con fachada, pintura y goteras: versión corta con total |
| CortoTests.test_muy_largo | «muy largo ese texto»: versión corta |
| FormatoTests.test_solo_mano_de_obra | Baño con materiales del cliente: solo la viñeta de mano de obra |
| LargoTests.test_largo | Ninguna respuesta de precios pasa de 450 caracteres |
| ApagadoTests.test_como_antes | Con el interruptor apagado, el texto de antes |

Capturas: `docs/evidencias/N51_precios/` (con el interruptor encendido).

### N51 — bloqueantes del piloto v3 (9 dic)

Parte B completa; la parte A (formato de precios con viñetas) quedó pendiente.
Detalle en read2.txt, entrada 5.74. Pruebas: `tests.guiones.test_n51`.

| Camino | Qué prueba | Bloqueante |
|---|---|---|
| c187 | «Donde esta ubicada esta empresa?» sin `[TELEFONO]` | B1 |
| c188 | «Cuanto vale una labadora»: fuera de alcance, nunca el lavamanos | B4 |
| c189 | «Quiero una mesita de noche»: fuera de alcance, no se anota | B4 |
| c190 | «quiero un closet a medida» sigue siendo trabajo | B4 |
| c191 | «¿Cuánto cobran por instalar porcelanato?»: precio del 04 | B6 |
| c192 | «¿Cómo calculan el costo…?»: el método en dos frases | B6 |
| c193 | Baño: «¿paquete completo o solo una parte?» y el botón | B7 |
| c194 | «Para la pintura 20m2 y para el enchape 10m2»: cada una a su trabajo | B8 |
| c195 | «que más» tras una sugerencia: sin saludo | B10 |
| c196 | «nada más gracias» tras enviar: cierre | B3 |

### N50 — encuesta de satisfacción al final de la conversación (9 dic)

Para las pruebas con usuarios del 10 y 11 de diciembre. No agrega caminos
numerados a la batería: la aparición de la tarjeta se prueba conversando por la
API del widget en `tests.guiones.test_n50` (el turno trae `encuesta`, visible en
`turno["encuesta"]` de `motor_caminos`).

| Escenario | Qué se espera |
|---|---|
| Envío + «Eso es todo, gracias» / «no» / «gracias» / `__fin_conversacion__` | La tarjeta en el turno del cierre, momento `despues_de_envio`, una sola vez. |
| «Ningún horario me sirve» + «no ya bien» / «gracias, eso era todo» | Igual: `despues_de_envio` (la solicitud queda sin fecha). |
| Envío, cierre, tema nuevo y otra despedida | Solo la primera vez (`ChatSession.encuesta_ofrecida`). |
| «hola», la sala, «solo quería información» | `cierre_sin_envio` (3 mensajes del cliente). |
| «hola», la sala, «ya no quiero cotizar» | `cierre_sin_envio`. |
| Abandono en la toma de datos («ya no quiero seguir» tras el nombre) | `cierre_sin_envio`, sin solicitud. |
| La sala + «solo quería información» / «chao» solo | Nada (menos de 3 mensajes del cliente). |
| Conversación sin cierre | Nada. |
| Encuesta ya respondida por el enlace del pie y luego el cierre | Nada; `/api/estado/` devuelve `encuesta_respondida: true`. |
| Guion completo: envío, cierre, tarjeta, respuesta | 201 y «¡Gracias por tu opinión! Nos ayuda a mejorar.»; la segunda, 409. |

Cómo detecta el cierre (apps/chatbot/encuestas.py): el turno pasa a
`conversacion_cerrada` (reglas) o al modo `cerrada` del conductor, o sube
`estado["despedidas"]` (lo suma `conductor._despedida`: abandono, «solo quería
información», cierre tras el envío). Sin modelo (árbol de reglas) solo cuentan
los cierres de las reglas tras el envío y el enlace «Calificar el asistente».
Revisar en el piloto: que la tarjeta salga después de la despedida y nunca
pegada a una pregunta pendiente; en el panel, `/admin-p8/encuestas/`.
Capturas: `docs/evidencias/N50_encuesta/`.

### N49b — ajustes de la batería 20261208_202135 (8 dic)

| Camino | Qué cubre |
|---|---|
| c183 | «¿eso es todo?» tras la lista de servicios: «trabajos principales» (reglas), no la despedida ni el comodín. |
| c184 | «¿hacen enchape de cerámica?» y «sí»: se anota y se pide la medida. |
| c185 | «¿hacen enchape de cerámica?» y «30»: el estimado de 30 m². |
| c186 | «¿hacen muros de contención?» y «no, gracias»: no se anota nada. |

Ajustados: c173 y c181 (por sentido: «mide», «tamaño», «metros»; sin «¡Claro!»),
c179 y c182 (terminan en «¿Quieres que te dé un estimado?…», nunca en «¿Qué
trabajo quieres hacer?»). Motivo nuevo del validador: `comodin_del_modelo`.

**Lista para la batería con el modelo real:**
- N47: c151–c162.
- N48: c163–c177.
- N49: c178–c182.
- N49b: c183–c186 (y c170, c173, c179, c181, c182).
- Control: c01, c112, c126, c131, c134, c144.
Revisar: que el modelo no responda «Eso lo define el equipo…» sin motivo
(motivo `comodin_del_modelo` en la traza) y que «¿Solo eso?» tras una lista
del modelo lo respondan las reglas. Pruebas: `tests.guiones.test_n49b`.

### N49 — respuestas cortas y enlaces a la página (8 dic)

| Camino | Qué cubre |
|---|---|
| c178 | «qué incluye exactamente?» del closet: «Incluye, en resumen:» con 3 puntos; nunca «Qué incluye:»; «el closet». |
| c179 | «hacen muros de contención?»: la respuesta corta, sin el detalle (lloraderos). |
| c180 | «son confiables»: dos frases con La Estación, SENA y Batallón Popayán; sin el bloque largo. |
| c181 | «hola» con la medida del closet pendiente: «¡Hola de nuevo! ¿Más o menos cuánto mide…», sin «¡Claro…!». |
| c182 | «hacen enchape de pisos en cerámica?»: explicación corta (el botón «Ver el servicio», en test_n49). |

Ajustados: c170 (por sentido: «principales» y la pregunta por el trabajo, sin
exigir reglas), c176 (el área por trabajo en el resumen), c171 (el cierre
empieza por «Con gusto.»).
Anclas del portal: /servicios/remodelacion/#pisos, #paredes, #pintura,
#cielos-rasos; /servicios/construccion/#terreno, #cimentacion, #estructura,
#instalaciones; /proyectos/#projects-grid; /sobre-nosotros/; /servicios/.

**Lista para la batería con el modelo real (N47, N48, N49 y control):**
- N47: c151–c162.
- N48: c163–c177.
- N49: c178–c182 (y c170, c171, c176 ajustados).
- Control: c01, c112, c126, c131, c134, c144.
Revisar en las respuestas reales: los botones «Ver el servicio» / «Ver
nuestros proyectos», el largo de las explicaciones y que el modelo no ofrezca
visitas ni envíos (motivo `agenda_fuera_de_flujo`). Pruebas: `tests.guiones.test_n49`.

### N48 — comprensión y alcance (8 dic)

| Camino | Qué cubre |
|---|---|
| c163 | «cuanto vale una silla» y «Una gamer»: fuera de alcance con la pregunta; nunca cantidad ni medida. |
| c164 | «cuanto cuesta una lavadora»: fuera de alcance (no el lavamanos); «instalar la lavadora»: el punto hidráulico, anotado. |
| c165 | «venden zapatos?»: fuera de alcance, nunca las zapatas. |
| c166 | Cobertura en la exploración: Palmira (viable, viáticos) y Timbío (visita gratis). |
| c167 | «ustedes solo trabajan en Popayán?» en el paso del celular: la cobertura y la pregunta del celular, sin aplazar. |
| c168 | «dónde están ubicados?»: sede en Popayán y WhatsApp; sin visitas a la oficina. |
| c169 | «quiero agendar una visita para mañana»: se agenda al final de la solicitud. |
| c170 | «Solo eso ?» tras la lista de servicios: sin «Eso lo define el equipo» ni «Con calma». |
| c171 | «no quiero seguir entonces» con la fachada de 120 m²: «Antes de irte: … estaría entre…». |
| c172 | «qué trae ese servicio?» de una habitación adicional: cimentación, muros, placa o cubierta, redes; acabados aparte. |
| c173 | «qué materiales necesito?» con un closet: melamínico o madera y herrajes, las cantidades en la visita y la medida pendiente. |
| c174 | «no quiero darlo» en el celular: para qué es (no publicidad) y sigue con el correo. |
| c175 | Referencia «Ok, no»: «Referencia: ninguna». |
| c176 | «Y lo de la cerámica?» en el resumen: «¿Quieres agregarlo…?» y, agregado, sale en el resumen. |
| c177 | «Hacen el estudio de suelos?»: lo aporta el cliente o se revisa en la visita; nunca el piso. |

Punto 7 (batería 20261208_175236): c54 ya no dice «se cotiza aparte» del
trabajo sin medida (su rango por m² y la pregunta de su medida, o «¿Quieres
agregar algo más…?» si se mide en la visita); c29/c72 terminan con la
pregunta; c157 anota la casa desde cero desde la pregunta del plazo;
«sería» en la alternativa de la fachada.
Para la batería con el modelo real: c163–c177, y como control c29, c54, c72,
c134, c144 y c157 (además, ver que el modelo no ofrezca visitas ni envíos:
motivo `agenda_fuera_de_flujo`). Pruebas: `tests.guiones.test_n48`.

### N47 — estimados en la mayoría de los casos (8 dic)

| Camino | Qué cubre |
|---|---|
| c151 | Piloto 2: goteras: «no tenemos un precio de referencia, porque depende de la causa», sin cifras ni PVC; repetida, «Como te conté, …». |
| c152 | Piloto 2: la pintura agregada no hereda los 30 m²: «¿Más o menos cuánto mide lo que quieres pintar?»; «De eso…» da exterior y manos. |
| c153 | «lo mismo» a la medida del trabajo nuevo: copia los 30 m² y da el total. |
| c154 | Piloto 6: fachada con «precios que manejan»: 8d ($14.000–$22.000) y la alternativa 28 («Remodelación con reparación y estuco: entre $40.000 y $70.000 por m²»), dentro del tope de 55 palabras. |
| c155 | Piloto 6: fachada de 20×6: $1.680.000–$2.640.000 al dar la medida; tras enviar, «me prometieron un presupuesto inicial» da el mismo estimado. |
| c156 | Piloto 9: ya compró los materiales de la cocina: «Sí, cotizamos solo la mano de obra», $2.500.000–$5.500.000 y la nota en la solicitud. |
| c157 | Casa desde cero + «Y cuanto costaría??»: los rangos por etapa. |
| c158 | «pintar la casa por fuera»: solo la exterior. |
| c159 | «pintar el interior»: por número de manos, sin la exterior. |
| c160 | Piso de la sala de 20 m²: total combinado, botones por tipo; «Porcelanato» → $1.400.000–$2.000.000. |
| c161 | «baño completo»: el rango por paquete. |
| c162 | «solo la mano de obra del enchape»: el rango de mano de obra. |

Ajustados: c29 y c30 (el total ya sale al dar la medida: la pregunta de precio
da su resumen, nunca el mismo texto), c72 (igual), c54, c55 y c57 y
`test_n31` (la medida ambigua sale de «pintar y enchapar» en un mensaje: tras
«también enchaparla» ahora se pregunta la medida del enchape). Con la medida
ambigua abierta, el trabajo agregado no pregunta la suya (c98).
Para la batería con el modelo real: c151–c162, y como control c29, c54, c72,
c98, c134 y c144. Pruebas: `tests.guiones.test_n47`.

### N46b — ajustes finales antes del piloto v2 (8 dic)

| Camino | Qué cubre |
|---|---|
| c144 | «cuánto cuestan 4 ventanas»: anota Ventana × 4, los rangos del 04 con la cantidad y «¿Seguimos con la cotización?»; nunca «¿Qué trabajo quieres hacer?». |
| c145 | «cuánto vale una puerta»: anota 1 puerta y la referencia por unidad. |
| c146 | «precio de 3 sanitarios»: anota 3 y el total de instalación; no repregunta la cantidad. |
| c147 | «cuánto cuesta un mesón»: anota 1 mesón y la referencia por mesón. |
| c148 | «hola» con un trabajo anotado: «¡Hola de nuevo!» y la pregunta pendiente, por reglas. |
| c149 | «buenas» con un trabajo anotado: igual que c148. |
| c150 | «hola?» con la medida anotada: «¡Hola de nuevo! ¿Seguimos con la cotización?» con sus botones. |

Ajustados: c132 (la cantidad del mensaje se guarda: sin «¿Cuántos sanitarios
son?»), c134 (tras los rangos por etapa, la recomendación de hablar con una
persona), c120 (`pregunta_alguna`: la cantidad o el tamaño), c142 (`sentido`:
los lunes y otra fecha con el equipo).
Documentos: el 05 y el 01 alineados con el costo de la visita; reindexado
(343 fragmentos = 343 vectores).
Para la batería con el modelo real: c144–c150, c120, c132, c134, c142, y
como control c01, c109, c112, c137 y c138. Pruebas: `tests.guiones.test_n46b`.

### N46 — decisiones del dueño (8 dic), precios de referencia y batería 20261208_113638

| Camino | Qué cubre |
|---|---|
| c131 | «cuánto cuesta pintar una fachada de 6x20»: se anotan 120 m² para la pintura exterior y, en el mismo turno, el total aproximado. |
| c132 | Sanitario: la instalación por unidad con «el aparato va aparte» y la aclaración de la reparación; «2 sanitarios» da el total de instalación. |
| c133 | Baño integral: rango del paquete con la nota del tamaño (04) y «¿paquete completo o solo una parte?» con botones. |
| c134 | «construir una casa»: referencia por etapas (cimentación, muros, placa, cubierta) con la advertencia del 04; sin ejemplo ni total. |
| c135 | «¿cuáles son sus precios?»: rangos de referencia por reglas; nunca «no damos precios». |
| c136 | Después del envío, «cuánto me costaría?»: el mismo rango que antes; sin «se cotiza en la visita técnica». |
| c137 | Costo de la visita con «¿Seguimos con la cotización?» (c112) y luego «si es rural»: viáticos acordados. |
| c138 | Hipótesis de municipio: Silvia gratis; Cali «no hay una tarifa fija». |
| c139 | «quiero hacer una bodega»: proyecto grande explicado (obra gris por etapas, planos y licencia) y la recomendación de hablar con una persona. |
| c140 | «pintar la baranda»: «Pintura de rejas, portones y estructuras metálicas», servicio adicional sin precio. |
| c141 | «¿han hecho obras en batallones?»: respuesta corta del portafolio, sin el bloque completo. |
| c142 | «¿qué días hacen las visitas?»: los lunes; si no sirve, otra fecha con el equipo. |
| c143 | «no ya bien» en el paso de la visita: registra sin fecha y se despide (c117). |

Ajustados: c109 (bodega/proyecto grande explicativo), c110 (WhatsApp
«escribirnos por WhatsApp o llamarnos al +57 312 319 8088»), c112 («¿Seguimos…?» tras el
costo), c114 (faltaba la visita), c120 («cuántas ventanas»), c121 (pintura de
metal con un solo nombre), c126 (Bogotá se afirma con el 03; bloque una vez),
c128 (sin la pregunta del correo repetida).
Para la batería con el modelo real: c131–c143 y c01, c112, c114, c117, c120,
c126. Pruebas: `tests.guiones.test_n46`; precios leídos del 04 con
`tests/guiones/precios_04.py` (prueba de congruencia de todas las filas).

### N45 — memoria y respuestas del piloto interno, segunda parte (8 dic)

| Camino | Qué cubre |
|---|---|
| c118 | Trabajo + presupuesto en el mismo mensaje: se anotan los dos; nunca si alcanza; «Si, por favor» a la medida repite la pregunta con un ejemplo. |
| c119 | «enchape para la cocina» con el modelo preguntando «¿Qué trabajo…?»: el trabajo queda anotado y la pregunta se reemplaza. |
| c120 | Ventanas: «¿Cuántas ventanas son?», 4 de 2 × 6 m (12 m² por unidad, se confirma), «ya te dije» devuelve lo anotado. |
| c121 | «pintar una reja»: servicio libre «Pintura de reja», 6 m de largo y 3 m de alto en la idea; «no sé qué es eso» explica «¿Seguimos…?». |
| c122 | Baño de 10x20: confirmación única; «no sé» lo deja por medir con nota. |
| c123 | «reparar un sanitario»: se pregunta cuántos; «2» se anota. |
| c124 | Plazo: la duración la define el equipo; «para diciembre» va a observaciones. |
| c125 | Aeropuerto / torre de control: lo revisa el dueño; sin medidas técnicas. |
| c126 | Confianza: enlaces del portal; Bogotá no se afirma. |
| c127 | Consentimiento: «cómo así» se explica; «ah bueno sí» acepta. |
| c128 | Sin celular ni correo: no hay resumen; «Escribir mi celular» vuelve al paso. |
| c129 | «me equivoqué» en el contacto con una persona: vuelve al proyecto con la ficha. |
| c130 | Piendamó urbano: sin aviso de viáticos. |

Decisiones y datos:

- **Área con cantidad**: la ficha guarda la cantidad y, en `dimension`, el área
  por unidad (`por_unidad: True`); los trabajos por m² guardan el área total.
- **Umbrales de medida poco creíble** (`medidas_cliente.UMBRALES`, m²): baño
  40, cocina 60, cuarto 60, sala 150, patio 400, ventana 8 (por unidad), puerta
  6, mesón 15, techo 400, fachada 800, general 2000.
- **Pintura de estructuras metálicas**: el catálogo (`arbol_servicios.json`)
  no tiene ningún servicio de pintura de rejas, portones o barandas; solo
  menciona «bases para portones o rejas» en los cerramientos de construcción
  nueva. Por eso «pintar una reja» es el servicio libre «Pintura de reja»
  (también portón, baranda, pasamanos).
- **Consentimiento escrito**: el flujo ya aceptaba «acepto», «autorizo» y
  «sí» escritos; el texto legal no exige el botón. Se agregan «ah bueno sí»,
  «sí, acepto», «listo, sí» (solo si el mensaje no trae nada más).
- **Textos aprobados usados** (sin cifras nuevas): entradas `experiencia`,
  `cobertura_popayan` y `visita_costo` de `conocimiento_p8.json`; enlaces
  `/proyectos/` y `/sobre-nosotros/`; los textos fijos nuevos están en
  `conductor_memoria.py` (PROYECTO_GRANDE, CONFIANZA_ENLACES,
  PRESUPUESTO_ANOTADO, PLAZO_RESPUESTA, EXPLICA_PASO).
- **Viáticos**: la contradicción de Piendamó anotada en N44 queda resuelta:
  el aviso y la respuesta de «¿la visita tiene costo?» usan la misma lista
  `costo_visita.MUNICIPIOS_SIN_VIATICOS` (zona rural: siempre aviso).

### N44 — bloqueantes del piloto interno (17 conversaciones, 7–8 dic)

| Camino | Qué cubre |
|---|---|
| c109 | «quiero hacer una bodega» y «hola» con el modelo devolviendo solo la pregunta de la medida: nunca una respuesta vacía (antes el turno salía en blanco). |
| c110 | «Dame el WhatsApp de P8»: el número configurado, sin `[TELEFONO]` ni `{nombre_cliente}`. Sin modelo. |
| c111 | Dirección escrita: «pero venga, osea que me van a cobrar» recibe primero el costo de la visita y no se guarda; «vea es carrera 8 con 45…» se guarda sin «vea es»; «pero respondame» no queda como referencia. |
| c112 | «y la visita tiene costo» en la exploración y «venga y esa tal visita es cara» en el consentimiento: primero «No, la visita técnica es gratis…» y luego la pregunta del paso. Sin modelo. |
| c113 | «es 345678909» y «pero ese es mi número» en el celular: la razón concreta (9 dígitos contra 10), nunca «registrado». Sin modelo. |
| c114 | «no se» en el correo da «Listo, sin correo.»; «si señor todo esta correcto» confirma el resumen (antes el modelo decía «será enviada»). |
| c115 | «sabe qué, mejor dejemos así» en la toma de datos: el cierre de las reglas («Lo que me diste queda guardado; tu solicitud todavía no se ha enviado…»). |
| c116 | «solo quería información»: cierre amable sin preguntar por el proyecto. |
| c117 | Enviada la solicitud, «no ya bien» da el cierre de la solicitud enviada (antes: «queda guardado… seguimos donde íbamos»). |

**Punto 7: los textos sobre la visita fuera de Popayán (sin cambiar la política).**

| Dónde | Qué dice | Municipios |
|---|---|---|
| `engine/data/conocimiento_p8.json`, `visita_costo` (aprobado; también en `faq_aprobada.json`) | Gratis en Popayán y en zonas aledañas a las que se va y vuelve en horas; más lejos, los viáticos se acuerdan. | Silvia, Piendamó, Timbío, El Tambo sin costo. |
| `conocimiento_p8.json`, `zona_rural` | En zona rural depende del lugar: aledañas gratis; más lejos se acuerda el desplazamiento. | Los mismos cuatro. |
| `conocimiento_p8.json`, `cobertura_viaticos` | Fuera de Popayán no hay tarifa fija de visita; se acuerdan viáticos. | Todo lo que no es Popayán (contradice a Piendamó gratis). |
| `rules/conversation_manager.py`, `AVISO_POLITICA_VIATICOS` (con `_requiere_aviso_viaticos`) | Fuera de Popayán **o** zona rural, no hay tarifa fija de visita; los costos de desplazamiento se acuerdan. | Todo municipio distinto de 19001 y toda zona rural (Piendamó incluido). |
| `chatbot_p8/data/documentos/01_Cobertura_Geografica_P8.txt` (fuente) | Gratis en Popayán «y sus zonas aledañas» (sin nombrarlas); fuera de Popayán, viáticos acordados. | No nombra municipios. |

La respuesta de reglas a «¿la visita tiene costo?» (`engine/costo_visita.py`) usa
una sola fuente, `visita_costo`. Pendiente del dueño: decidir si Piendamó y los
otros tres municipios llevan el aviso de viáticos en la toma de datos (hoy sí,
por `_requiere_aviso_viaticos`).

Pruebas: `tests.guiones.test_n44`.

### N43 — batería 15:52 (c84, c100) y conversación manual de las 16:00

| Camino | Qué cubre |
|---|---|
| c104 | En el resumen, «El area no es de 30m2, no sé las medidas la verdad»: las dos áreas quedan por medir, el resumen lo vuelven a mostrar las reglas («• Servicios: Pintura; Enchape de cerámica», «• Área: por medir en la visita») y el precio posterior ya no usa los 30 m². Sin modelo. |
| c105 | c84 con la salida real del turno 1: el modelo anotaba «dos pisos» como cantidad y el enchape dejaba de medirse en m² («Listo, anoté 30 m² para la pintura.» sin preguntar). Ahora «30m2» es ambiguo. |
| c106 | c100 con la pregunta real del modelo («la pintura y el enchape, ¿cuántos…?»): la coma impedía reconocer el enchape y los 30 m² iban solo a la pintura. Ahora «30m2» es ambiguo. |
| c107 | El modelo promete plazos, contacto o retomar («pronto recibirás un mensaje con la fecha y hora», «retomamos justo donde quedamos»): responden las reglas con el texto fijo. |
| c108 | «Vale, antes de la cotización, la verdad no sé las medidas» con 30 m² anotados: quedan por medir (antes pasaba al consentimiento con los 30 m² y la solicitud se guardaba con área 30). |

Causas: c84, la `cantidad` del modelo con evidencia «dos pisos» (ahora
`pisos_no_es_cantidad` en el validador); c100, `_servicio_de_la_pregunta`
partía la pregunta por espacios («enchape,» no era «enchape»); ahora
`_nombrados_en` compara palabras sin signos y por raíz. Pruebas:
`tests.guiones.test_n43`.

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

