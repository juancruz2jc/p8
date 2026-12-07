# Preguntas para el dueño de p8 (conocimiento por confirmar)

Mientras no haya respuesta aprobada, el chat **no** responde estos temas.
Dice que el equipo los confirma, para no decir algo errado, y anota la
pregunta, que sale en la ficha y en el tablero. Con la respuesta del dueño,
el texto se copia en `respuesta_aprobada` de la entrada correspondiente de
`apps/chatbot/engine/data/conocimiento_p8.json` y su `estado` pasa a
`aprobado` (ver `docs/base_conocimiento.md`).

| Entrada | Pregunta para el dueño |
|---|---|
| `seriedad_empresa` | ¿Qué datos de respaldo podemos dar (años de trayectoria, NIT o registro, referencias)? |
| `valor_viaticos` | ¿Hay un valor de referencia para los viáticos fuera de Popayán o siempre es caso a caso? |

Respondidas en la segunda ronda (6-dic-2026, `docs/fuentes_p8_2026-12/respuestas_dueno_2026-12-06_segunda_ronda.md`)
y ya aprobadas:

| Pregunta | Respuesta del dueño |
|---|---|
| `obra_gris_vs_acabados`: ¿la obra gris incluye las redes? | **Respondida.** Sí: incluye las redes embebidas (tubería hidráulica, sanitaria y eléctrica); no incluye aparatos, acabados ni mobiliario. |
| `duracion_obra`: ¿para qué tamaño es el plazo? | **Respondida.** Casa estándar de un nivel de 80 a 120 m² en obra gris: más de cuatro trabajadores, mínimo unos dos meses y medio. |
| ¿Se pueden nombrar los batallones y el INPEC? | **Respondida.** Sí, con los nombres exactos del documento 03. |
| ¿Entregan factura? | **Respondida.** Sí, una factura por cada pago, cuando se aprueba la cotización y se acuerda la obra (entrada `factura`). |
| ¿Qué días atienden por WhatsApp? | **Respondida.** De lunes a sábado, de 7 a. m. a 8 p. m.; domingos no. |

Respondidas por el dueño el 6-dic-2026 (primera ronda) y ya aprobadas: `horario_atencion`, `formas_pago`, `fotos_obras`, más
garantía, tiempo de la cotización, cobertura y zonas aledañas, licencias, pañete, contrato y experiencia (ver
`docs/fuentes_p8_2026-12/respuestas_dueno_2026-12-06.md`).

## Para revisar con el dueño: temas que sí tienen texto aprobado (lista anterior a N16)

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

## Para revisión legal (N20, 6-dic-2026)

El chat ahora puede usar un segundo servicio externo en la nube (Google,
Gemini) cuando el primero no responde. La política de privacidad
(`templates/portal/privacy_policy.html`, sección de servicios externos) no
nombra a ningún proveedor: habla de un servicio externo ubicado fuera de
Colombia, así que no se cambió.
Conviene que quien revise la política confirme si debe decir que pueden ser
varios proveedores (hoy Groq y Google), todos fuera de Colombia, y si hay que
nombrarlos.

## Unidades de cobro para el dueño (N21, 6-dic-2026)

Comparación de los 79 servicios entre el documento 04 (fuente de verdad), el
ACTUALIZADO de remodelación y `arbol_servicios.json`. Ya se aplicó lo que el
dueño confirmó en la cuarta ronda (ventanas por unidad, mesones por mesón,
closets por m² del mueble). Lo siguiente NO se cambió:

| Servicio | 04 | ACTUALIZADO | Árbol | Pregunta |
|---|---|---|---|---|
| Remodelación 7c (estuco acrílico) y 7d (técnicas codal, bocallana…) | m² | sobrecosto | sobrecosto | ¿Es un recargo por m² sobre el estuco (así lo trata el chat, sin pedir medidas)? |
| Construcción 15 (acometida eléctrica y ductería) | ml | — | Paquete/fijo | El precio con materiales ($1.500.000 – $3.500.000) parece por obra, no por metro. ¿Se cobra por metro lineal o como paquete? |
| Remodelación 24a, 24b, 24c (mesones) | por mesón (desde N21) | por m² | m² (N24) | **CERRADA (N26).** Sexta ronda del dueño (6-dic-2026): «se cobra por m², solo mano de obra, $37.000 por m² en los tres tipos». Activo desde N24; N25 lo ocultó por error y N26 lo restableció. «Cada uno vale 37.000 el m²» (segunda parte) es la misma tarifa. Falta solo corregir el 04 («por mesón (paquete)»). Ver `docs/fuentes_p8_2026-12/respuestas_dueno_2026-12-06_sexta_ronda.md`. |
| Remodelación 26a, 26b (ventanas) | — | dice «por m²» | unidad | Corregir el documento ACTUALIZADO para que no contradiga al 04. (N24: en los mesones 24a–24c el ACTUALIZADO ya acierta con «por m²»; el que hay que corregir es el 04.) |

Observaciones sin diferencia entre documentos, para revisar con el dueño:
- ~~32 «Enchape de lineales y guardaescoba» y 34–36 «Lineales: estuco / relleno /
  pintura» se cobran por m²~~ **CERRADA** (sexta ronda, N25): todos por m². Una prueba
  lo confirma en el árbol (apps/chatbot/test_conocimiento_n25.py).
- 40 «Instalación de aparatos de baño» se cobra «por baño».

## Textos de servicios validados por el arquitecto (N27, 6-dic-2026) — CERRADA

N25 los cargó con una redacción provisional y los dejó pendientes. El arquitecto validó
los textos (fuente de cada entrada: «validación del arquitecto, 6-dic-2026»); ya no hay
nada pendiente en estas tres:

| Entrada | Estado | Qué quedó |
|---|---|---|
| srv_rampas | **CERRADA (N27)** | Evaluación previa del espacio, el desnivel y la pendiente (viabilidad técnica y normativa); pasamanos cuando el diseño o la norma lo requieren. |
| srv_redes_hidrosanitarias_obra | **CERRADA (N27)** | Redes internas según los planos, con pruebas de presión y estanqueidad, hasta el punto de entrega o conexión interna definido en el diseño. |
| srv_demolicion | **CERRADA (N27)** | Demolición controlada de muros divisorios no estructurales; un muro de carga requiere validación de un ingeniero calculista y permisos previos; acopio y retiro de escombros a un punto autorizado. |

## Nombres del árbol que pueden confundir al cliente (N21, sin cambiar)

- 8a, 8b, 8c «Pintura — 1ª mano (fondeo)», «2ª mano (acumulado)», «3ª mano o más
  (acumulado)»: en el rango referencial ya se dicen «pintura a una mano», «a dos
  manos», «a tres manos o más»; en los menús del árbol siguen igual.
- 25a, 25b, 26a, 26b «Instalación/cambio de…» (la barra).
- 6b «Repello fino (enrepello)».
- 7d «Técnicas especializadas: Codal / Periciano / Codaliado / Bocallana».
- 10b «Cielo raso en Drywall/Pañete» (dos materiales distintos en un servicio).
- 10e «Instalación con material aportado por el cliente» (no dice de qué).
- 33 «Cambio de carteras de enchape», 39 «Panel de cielos faltantes».
- Construcción 11 «Placa aligerada (vigueta y bovedilla / casetón)».
