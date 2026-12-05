# Preguntas para el dueño de p8 (conocimiento por confirmar)

Mientras no haya respuesta aprobada, el chat **no** responde estos temas.
Dice que el equipo los confirma, para no decir algo errado, y anota la
pregunta, que sale en la ficha y en el tablero. Con la respuesta del dueño,
el texto se copia en `respuesta_aprobada` de la entrada correspondiente de
`apps/chatbot/engine/data/conocimiento_p8.json` y su `estado` pasa a
`aprobado` (ver `docs/base_conocimiento.md`).

| Entrada | Pregunta para el dueño |
|---|---|
| `horario_atencion` | ¿En qué horario atienden por WhatsApp y teléfono (días y horas)? |
| `formas_pago` | ¿Qué formas de pago aceptan y cuánto anticipo piden? |
| `duracion_obra` | ¿Cuánto dura normalmente una obra según el tipo de trabajo (rangos que se puedan decir)? |
| `seriedad_empresa` | ¿Qué datos de respaldo podemos dar (años de trayectoria, NIT o registro, referencias)? |
| `valor_viaticos` | ¿Hay un valor de referencia para los viáticos fuera de Popayán o siempre es caso a caso? |
| `fotos_obras` | ¿Se pueden mostrar fotos de obras anteriores en el chat o en la web? ¿Cuáles? |

## Para revisar con el dueño: temas que sí tienen texto aprobado

La lista de la tarea marcaba estos temas como «sin respuesta aprobada», pero
ya hay un texto aprobado. Se dejaron **aprobados** con ese texto, sin
cambiarlo, y conviene que el dueño los confirme:

| Entrada | Texto vigente (fuente) | Pregunta |
|---|---|---|
| `garantia` | «Todos los trabajos tienen 3 meses de garantía sobre la mano de obra, desde la entrega…» (`faq_aprobada.json`, documento 02, sección 5) | ¿Sigue vigente la garantía de 3 meses sobre la mano de obra? |
| `horario_visita` | «Las visitas técnicas se hacen los lunes, de 8 a. m. a 6 p. m.…» (`faq_aprobada.json`, agenda) | ¿Las visitas siguen siendo solo los lunes? |
| `tiempo_cotizacion` | «Después de la visita, la cotización llega desde el día siguiente hasta unos pocos días…» | ¿Ese plazo de la cotización sigue igual? |
| `cobertura_popayan` | «…trabajamos en cualquier municipio de Colombia cuando el proyecto es viable; ya hemos trabajado en ciudades como Cali, Medellín y Pereira…» | Fuera del Cauca, ¿qué tipo de obra sí atienden y desde qué tamaño vale la pena el viaje? |

## De dónde salen las preguntas nuevas

Las preguntas que los clientes hacen y el chat no puede responder quedan en:

- la ficha de la solicitud y la de la conversación, en «Preguntas del cliente
  sin responder»;
- el tablero de gestión, en la sugerencia S2, cuando una pregunta se repite.

Conviene revisar esa lista cada semana y traer aquí las que se repitan.
