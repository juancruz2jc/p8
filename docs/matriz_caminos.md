# Matriz de caminos del chat (modo conductor) — N23, actualizada en N24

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
| Agregar servicio | N30: los servicios los detectan las reglas en cada mensaje (palabras del árbol: «pintarla», «enchaparla», «el piso», «el baño») con su id canónico; la lista solo crece y el modelo no la cambia. «También / además + trabajo» fuera del catálogo: texto libre «por definir en la visita». La medida de la misma frase va a ese servicio (nunca se hereda). Repetido: «Eso ya lo tengo anotado en tu solicitud: …». | Reglas | `estado["servicios"]` (`canonico`, `consulta`, `libre`) | IP (c23–c28, c81) |
| Quitar servicio | N30: solo con una frase explícita («mejor no quiero pintar», «olvida el enchape»): «¿Quito X de tu solicitud?» con botones; «Sí» lo quita, «No» lo deja. | Reglas | `estado["quitar"]` (un turno) | IP (c80) |
| Negarse al consentimiento | — | — | — | NA (se pide en recogiendo_solicitud) |
| Sin teléfono o correo | — | — | — | NA |

## recogiendo_solicitud (fase de datos)

| Evento | Qué pasa | Quién | Qué se guarda | Estado |
|---|---|---|---|---|
| Cambiar un dato | «Corregir un dato» en el resumen: se elige el dato, se escribe de nuevo y vuelve el resumen corregido. | Reglas (flujo) | El dato corregido | IP (c59) |
| Preguntar precio | Desvío: se responde y se retoma el paso. | Modelo + reglas | — | IP (c60) |
| Pedir persona | Se ofrece la persona sin perder lo ya tomado. | Reglas | `pidio_persona` | IP (c36) |
| Fuera de alcance | Desvío: se responde y se retoma el paso. N31: las preguntas del modelo se quitan (queda su oración informativa) y la única pregunta es la del paso, puesta por la regla. | Modelo + reglas | — | IP (c53) |
| Consentimiento sin «Acepto / No acepto» | 1.º: «Por ahora, ¿autorizas…?»; 2.º: «Para seguir, toca…». N31: 3.º (y los impares siguientes): «Para continuar necesito tu autorización: toca «Acepto» o «No acepto». Si prefieres no darla, puedes escribirnos por WhatsApp.»; sin «Sigo aquí contigo» ni el párrafo completo. | Reglas | — | IP (c26) |
| Resumen con área por medir | N31: «• Área: por medir en la visita» (todos los trabajos sin medida) o «X m²; por medir en la visita para …» (algunos). | Reglas (flujo) | `area_pendiente` en el servicio | IP (c01, c23) |
| Saludo | N29: regla, sin modelo: «¡Hola de nuevo! Seguimos con tu solicitud: » + la pregunta del paso (siempre, no solo la primera vez). | Reglas | — | IP (c61) |
| Despedida | «Lo dejamos aquí. Tu solicitud todavía no se ha enviado». | Reglas | Nada se envía | IP (c52) |
| Repetir el mismo mensaje | El paso; a la segunda, la guarda de molestia (botón de persona); a la tercera, otra vez el paso (N24: la variante ya no lo pierde). N29: con el modelo real la redacción de la tercera varía; la afirmación `pregunta_con` acepta cualquier pregunta final con «nombre completo». | Reglas | — | IP (c62) |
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
| Cambiar un dato (personal o visita) | «Eso lo ajusta el equipo cuando te contacte…» + «¿Quieres agregar algo para el equipo?». | Reglas | La respuesta, como nota | IP (c09–c11) |
| Preguntar precio | N30: la misma referencia o total que antes del envío (mismo interruptor), coherente con el cierre que invita a preguntar «cuánto saldría»; no «se cotiza en la visita». | Reglas | — | IP (c45, c83) |
| Pedir persona | El flujo de contacto de siempre. | Reglas | — | IP (c46) |
| Fuera de alcance | El flujo de siempre (sin el modelo del conductor). | Reglas | — | IP (c19) |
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
| Pedir persona | Texto fijo (el equipo contacta). | Reglas | — | IP (c49) |
| Fuera de alcance | Texto fijo. | Reglas | — | IP (c01, c13, c14) |
| Saludo | N30: «¡Hola! Tu solicitud ya quedó registrada. Si necesitas otra cosa, escribe «nueva»; si quieres ajustar algo, el equipo lo hace cuando te contacte.». | Reglas | — | IP (c17) |
| Despedida o gracias | La despedida corta. | Reglas | — | IP (c15) |
| Repetir el mismo mensaje | Texto fijo (si es idéntico al anterior, la guarda le antepone «Sigo aquí contigo.»). | Reglas | — | IP (c01, c14) |
| Agregar servicio | Texto fijo. | Reglas | — | IP (c50) |
| «nueva» | N30: «Listo, empecemos una nueva solicitud. ¿Qué trabajo tienes en mente?» y la ficha queda vacía. | Reglas | Sesión y estado nuevos | IP (c16, c42) |
| Negarse al consentimiento / sin teléfono | — | — | — | NA |

## Resumen

| Estado | IP | IS | NI | NA |
|---|---|---|---|---|
| explorando | 12 | 0 | 0 | 2 |
| recogiendo_solicitud | 11 | 0 | 1 | 0 |
| contacto_con_persona | 10 | 0 | 0 | 0 |
| solicitud_enviada | 10 | 0 | 0 | 1 |
| cerrada | 9 | 0 | 0 | 1 |
| **Total** | **52** | **0** | **1** | **4** |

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

