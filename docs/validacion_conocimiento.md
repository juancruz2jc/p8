# Validación del conocimiento del chat (G27, parte C)

> Auditoría y plan. **Nada de esto cambia lo que el chat usa hoy**: el chat sigue
> leyendo solo `conocimiento_p8.json`, `faq_aprobada.json` y el catálogo. Los
> borradores viven en `apps/chatbot/engine/data/conocimiento_borradores.json` y
> `conocimiento_borradores.aprobadas()` no devuelve ninguno mientras no estén
> aprobados (prueba: `apps.chatbot.test_cobertura_conocimiento`).
>
> Medido el 5-dic-2026 sin modelo (`LLM_PROVEEDOR=ninguno`).

## C1. Inventario de fuentes

| # | Fuente | Qué tiene | Quién la usa | Estado |
|---|---|---|---|---|
| 1 | `engine/data/conocimiento_p8.json` | 34 entradas: 28 aprobadas, 6 por confirmar | `conocimiento.py`: respuesta sin modelo (`aprobada_fuerte`), bloque DATOS_EMPRESA del modelo (≤220 tokens), «por confirmar» | Texto del dueño, literal |
| 2 | `engine/data/faq_aprobada.json` | 15 preguntas con respuesta fija y 6 notas por confirmar | `faq_aprobada.buscar` (reglas, antes que todo) | Aprobada |
| 3 | `engine/rules/knowledge_base.py` (`FAQ_BASE`) | FAQ antigua | `nlp_engine` (árbol de reglas); copiada a la fuente 1 | Heredada |
| 4 | Catálogo (app `catalog`, `servicios_catalogo.py`) | Servicios y tarifas (lista del dueño, doc 04) | Precios del árbol y del estimado | Aprobada |
| 5 | `engine/data/lexico_servicios.json` | 21 familias, 79 servicios, 14 espacios, especiales | Entender qué trabajo pide el cliente | Interna |
| 6 | `engine/data/explicaciones_opciones.json` (nuevo, B5) | 66 explicaciones de opciones | `explica_opciones.py` | **66 pendientes de arquitecto** (aviso W002 en producción) |
| 7 | `engine/data/instrucciones_modelo*.md` | Reglas del modelo (larga y corta) | Nivel 3 (modelo) | Interna (no se agrega texto) |
| 8 | `chatbot_p8/data/documentos/*.txt` + ChromaDB | 7 documentos (cobertura, políticas, portafolio, precios, proceso, servicios) | RAG, solo con `LLM_PROVEEDOR=local` y los botones «Más información» / materiales | Fuente original del dueño |
| 9 | Textos del flujo (`conversation_manager.py`, `preguntas_turno.py`, `duda_segura.RESPALDOS`) | Avisos, respuestas de precio, respaldo | Reglas | Aprobados en guiones anteriores |
| 10 | `rules/data/divipola.json`, `municipios.py` | Municipios de Colombia | Ubicación | Dato público |
| 11 | `engine/data/conocimiento_borradores.json` (nuevo, C4) | 50 borradores (32 generales, 18 dato_p8) | **Nadie** (solo la prueba de cobertura simulada) | Borrador |

## C2. Cobertura actual sin modelo

Prueba: `apps/chatbot/test_cobertura_conocimiento.py` (68 preguntas reales de
clientes, 16 temas). Una pregunta está **cubierta** si lo que el chat usa sin
modelo (FAQ fija → entrada aprobada fuerte) responde con la entrada correcta;
**por confirmar** si cae en una entrada sin dato (el chat dice que el equipo lo
confirma: honesto, pero no responde); **equivocada** si responde OTRA entrada
(lo más grave); **sin respuesta** si va al respaldo.

**Tasa actual: 30/68 = 44%** (por confirmar 4, equivocadas 9, sin respuesta 25).

| Tema | Cubiertas | Por confirmar | Equivocadas | Sin respuesta |
|---|---|---|---|---|
| acabados | 2/7 | 0 | 2 | 3 |
| cobertura | 3/5 | 0 | 1 | 1 |
| confianza | 1/5 | 1 | 1 | 2 |
| construccion | 4/8 | 0 | 1 | 3 |
| contacto | 1/4 | 1 | 1 | 1 |
| garantia | 3/3 | 0 | 0 | 0 |
| humedad_estructura | 0/4 | 0 | 0 | 4 |
| materiales | 1/3 | 0 | 1 | 1 |
| pagos | 0/4 | 2 | 0 | 2 |
| plazos | 0/2 | 0 | 0 | 2 |
| precio | 2/4 | 0 | 0 | 2 |
| proceso | 5/5 | 0 | 0 | 0 |
| proceso_obra | 0/3 | 0 | 1 | 2 |
| seguridad | 1/2 | 0 | 0 | 1 |
| servicios | 2/4 | 0 | 1 | 1 |
| visita | 5/5 | 0 | 0 | 0 |

### Fallos por tema (hoy)

| Tema | Pregunta | Resultado | Respondió | Debía |
|---|---|---|---|---|
| cobertura | ¿Van hasta Cali? | sin_respuesta | — | cobertura, cobertura_popayan |
| cobertura | ¿Cobran viáticos fuera de Popayán? | equivocada | cobertura | cobertura_viaticos, valor_viaticos, visita_costo, zona_rural |
| precio | ¿Qué hace que suba el precio? | sin_respuesta | — | factores_precio |
| precio | ¿Cómo se cobran los adicionales? | sin_respuesta | — | adicionales, precio_fijo |
| pagos | ¿Qué formas de pago aceptan? | por_confirmar | formas_pago | formas_pago |
| pagos | ¿Piden anticipo? | por_confirmar | formas_pago | formas_pago |
| pagos | ¿Dan factura electrónica? | sin_respuesta | — | factura |
| pagos | ¿Qué pasa si cancelo la obra? | sin_respuesta | — | cancelar_obra |
| materiales | ¿Puedo comprar yo los materiales? | sin_respuesta | — | materiales |
| materiales | ¿Consiguen descuento en materiales? | equivocada | precio_fijo | compra_materiales |
| servicios | ¿Atienden urgencias? | sin_respuesta | — | urgencias |
| servicios | ¿Hacen planos? | equivocada | requisitos_construccion | planos_diseno |
| confianza | ¿Tienen fotos de obras anteriores? | equivocada | experiencia | fotos_obras |
| confianza | ¿Son una empresa seria? | por_confirmar | seriedad_empresa | seriedad_empresa |
| confianza | ¿Firman contrato? | sin_respuesta | — | contrato_escrito |
| confianza | ¿El personal es de ustedes o subcontratan? | sin_respuesta | — | personal_propio |
| contacto | ¿A qué hora atienden? | por_confirmar | horario_atencion | horario_atencion |
| contacto | ¿Trabajan los sábados? | equivocada | horario_visita | dias_trabajo |
| contacto | ¿Tienen Instagram? | sin_respuesta | — | redes_sociales |
| plazos | ¿Cuánto dura una obra? | sin_respuesta | — | duracion_obra |
| plazos | ¿Cuándo pueden empezar? | sin_respuesta | — | inicio_obra |
| seguridad | ¿Los trabajadores tienen ARL? | sin_respuesta | — | seguridad_social |
| construccion | ¿Qué es obra negra? | equivocada | obra_gris_vs_acabados | obra_negra |
| construccion | ¿Necesito licencia para remodelar? | sin_respuesta | — | licencia_que_es, requisitos_construccion, tramite_licencias |
| construccion | ¿Puedo hacer un segundo piso? | sin_respuesta | — | ampliar_segundo_piso |
| construccion | ¿Qué es la cimentación? | sin_respuesta | — | cimentacion_que_es, fases_construccion |
| acabados | ¿Toca cambiar el repello para poner cerámica nueva? | equivocada | repello_vs_estuco | pisos_opciones |
| acabados | ¿Porcelanato o cerámica? | sin_respuesta | — | porcelanato_vs_ceramica |
| acabados | ¿Hay que estucar antes de pintar? | sin_respuesta | — | estuco_antes_pintar |
| acabados | ¿Qué pintura sirve para la fachada? | sin_respuesta | — | pintura_exterior |
| acabados | ¿Qué es el drywall? | equivocada | sistemas_construccion | drywall_que_es |
| humedad_estructura | ¿Por qué me sale humedad en la pared? | sin_respuesta | — | humedad_causas |
| humedad_estructura | Tengo una grieta, ¿es peligrosa? | sin_respuesta | — | grietas_causas, grietas_graves |
| humedad_estructura | ¿Por qué hay goteras en el techo? | sin_respuesta | — | goteras |
| humedad_estructura | ¿Cómo impermeabilizo la terraza? | sin_respuesta | — | impermeabilizar_techo |
| proceso_obra | ¿Puedo vivir en la casa durante la obra? | sin_respuesta | — | vivir_durante_obra |
| proceso_obra | ¿Ustedes sacan los escombros? | sin_respuesta | — | escombros_retiro |
| proceso_obra | ¿Puedo remodelar por etapas? | equivocada | proceso_general | remodelar_por_etapas |

## C3. Vacíos probables por tema

- **Respuestas equivocadas (9, lo más urgente).** Son coincidencias de palabras
  clave, no falta de datos: «¿Trabajan los sábados?» responde el horario de
  VISITAS; «¿Hacen planos?» responde los requisitos de construcción; «¿Tienen
  fotos de obras?» responde experiencia; «¿Consiguen descuento en materiales?»
  responde «no se hacen rebajas»; «¿Cobran viáticos?» responde la cobertura
  general; «¿Qué es obra negra?» responde obra gris; «¿Qué es el drywall?»
  responde sistemas constructivos; «¿Toca cambiar el repello para la cerámica?»
  responde repello vs. estuco; «¿Por etapas?» responde el proceso de 6 pasos.
  Se arreglan con palabras clave negativas o más específicas (desarrollador) y,
  donde falta el dato, con su entrada.
- **Sinónimos que faltan en entradas que YA existen:** «¿Van hasta Cali?»
  (cobertura), «¿Qué hace que suba el precio?» (factores_precio), «¿Puedo
  comprar yo los materiales?» (materiales). Bajo esfuerzo, sin contenido nuevo.
- **Pagos (0/4):** formas de pago, anticipo, factura y cancelación: todo es
  dato de p8 → dueño.
- **Plazos (0/2):** duración de obra e inicio → dueño (rangos que se puedan decir).
- **Humedad y estructura (0/4):** humedad, grietas, goteras, impermeabilización:
  contenido general de obra → borradores para el arquitecto.
- **Acabados (2/7):** porcelanato vs. cerámica, estuco antes de pintar, pintura
  de fachada, drywall → arquitecto.
- **Confianza (1/5):** contrato, personal propio, seriedad, fotos → dueño.
- **Proceso de obra (0/3):** vivir durante la obra, por etapas (arquitecto) y
  escombros (dueño).
- **Construcción (4/8):** obra negra, cimentación, segundo piso, licencia →
  arquitecto (licencia: el trámite que haga p8 es del dueño).
- **Contacto y horario (1/4):** horario de atención, días de trabajo en obra,
  redes sociales → dueño.

## C4. Borradores

`apps/chatbot/engine/data/conocimiento_borradores.json`: 50 entradas (32 `general_de_obra`, 18 `dato_p8`), todas en estado `borrador`. Campos: `id`, `tema`, `pregunta_tipo`, `palabras_clave`, `respuesta_borrador`, `tipo`, `fuente`, `estado` (y `pregunta_dueno` en los `dato_p8`). Los `general_de_obra` no traen cifras ni afirman nada de p8 (lo revisa la prueba); los `dato_p8` **no traen respuesta**: lo que falta queda como pregunta para el dueño.

Para que una entrada llegue al chat: se aprueba aquí (`estado: aprobado`), se copia a `conocimiento_p8.json` con su fuente, y se sube el piso de la prueba de cobertura.

## C5. Tablas por tema para validar

### carpinteria

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `aluminio_vs_pvc` | ¿Ventanas de aluminio o de PVC? | general_de_obra | arquitecto | borrador |

### cocinas

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `granito_vs_cuarzo` | ¿Qué es mejor para el mesón, granito o cuarzo? | general_de_obra | arquitecto | borrador |

### confianza

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `contrato_escrito` | ¿Firman contrato? | dato_p8 | dueno | borrador |
| `personal_propio` | ¿El personal es de ustedes? | dato_p8 | dueno | borrador |

### construccion

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `obra_negra` | ¿Qué es obra negra? | general_de_obra | arquitecto | borrador |
| `cimentacion_que_es` | ¿Qué es la cimentación? | general_de_obra | arquitecto | borrador |
| `vigas_columnas` | ¿Para qué sirven las vigas y columnas? | general_de_obra | arquitecto | borrador |
| `sismo_resistente` | ¿La casa tiene que ser sismorresistente? | general_de_obra | arquitecto | borrador |
| `ampliar_segundo_piso` | ¿Puedo construir un segundo piso? | general_de_obra | arquitecto | borrador |

### contacto

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `redes_sociales` | ¿Tienen Instagram o Facebook? | dato_p8 | dueno | borrador |

### cubiertas

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `impermeabilizar_techo` | ¿Cómo se impermeabiliza una terraza o techo? | general_de_obra | arquitecto | borrador |
| `goteras` | ¿Por qué hay goteras en el techo? | general_de_obra | arquitecto | borrador |
| `tipos_teja` | ¿Qué tipos de teja hay? | general_de_obra | arquitecto | borrador |

### estructura

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `grietas_causas` | ¿Por qué se agrieta una pared? | general_de_obra | arquitecto | borrador |
| `grietas_graves` | ¿Cuándo una grieta es peligrosa? | general_de_obra | arquitecto | borrador |

### garantia

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `garantia_reclamo` | ¿Cómo hago válida la garantía? | dato_p8 | dueno | borrador |

### horario

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `dias_trabajo` | ¿Trabajan fines de semana? | dato_p8 | dueno | borrador |

### humedad

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `humedad_causas` | ¿Por qué salen manchas de humedad en la pared? | general_de_obra | arquitecto | borrador |
| `humedad_solucion` | ¿Cómo se arregla la humedad de una pared? | general_de_obra | arquitecto | borrador |
| `salitre` | ¿Qué es el salitre en la pared? | general_de_obra | arquitecto | borrador |

### mantenimiento

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `mantenimiento_fachada` | ¿Cada cuánto se pinta una fachada? | general_de_obra | arquitecto | borrador |

### materiales

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `compra_materiales` | ¿Ustedes consiguen mejores precios en materiales? | dato_p8 | dueno | borrador |

### pagos

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `factura` | ¿Dan factura? | dato_p8 | dueno | borrador |
| `cancelar_obra` | ¿Qué pasa si cancelo la obra ya empezada? | dato_p8 | dueno | borrador |

### pintura

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `estuco_antes_pintar` | ¿Hay que estucar antes de pintar? | general_de_obra | arquitecto | borrador |
| `pintura_exterior` | ¿Qué pintura sirve para fachadas? | general_de_obra | arquitecto | borrador |
| `pintura_humedos` | ¿Qué pintura usar en baños y cocinas? | general_de_obra | arquitecto | borrador |
| `pintura_tipos` | ¿Qué tipos de pintura hay? | general_de_obra | arquitecto | borrador |

### pisos

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `porcelanato_vs_ceramica` | ¿Qué diferencia hay entre porcelanato y cerámica? | general_de_obra | arquitecto | borrador |
| `laminado_humedad` | ¿El piso laminado aguanta la humedad? | general_de_obra | arquitecto | borrador |
| `piso_sobre_piso` | ¿Se puede poner piso nuevo encima del viejo? | general_de_obra | arquitecto | borrador |

### plazos

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `inicio_obra` | ¿Cuándo pueden empezar? | dato_p8 | dueno | borrador |

### precio

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `adicionales` | ¿Cómo se cobran los cambios durante la obra? | dato_p8 | dueno | borrador |

### proceso_obra

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `remodelar_por_etapas` | ¿Se puede remodelar por partes? | general_de_obra | arquitecto | borrador |
| `vivir_durante_obra` | ¿Puedo vivir en la casa durante la remodelación? | general_de_obra | arquitecto | borrador |
| `preparar_casa` | ¿Qué debo preparar antes de que empiece la obra? | general_de_obra | arquitecto | borrador |
| `escombros_retiro` | ¿Ustedes sacan los escombros? | dato_p8 | dueno | borrador |
| `limpieza_final` | ¿Dejan limpio al terminar? | dato_p8 | dueno | borrador |
| `supervision_obra` | ¿Quién supervisa la obra? | dato_p8 | dueno | borrador |
| `avance_fotos` | ¿Me mandan fotos del avance? | dato_p8 | dueno | borrador |

### redes

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `tuberia_senales` | ¿Cómo sé si hay que cambiar la tubería? | general_de_obra | arquitecto | borrador |
| `electrica_senales` | ¿Cuándo hay que cambiar la instalación eléctrica? | general_de_obra | arquitecto | borrador |

### remodelacion

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `drywall_que_es` | ¿Qué es el drywall? | general_de_obra | arquitecto | borrador |
| `superboard_que_es` | ¿Qué es el superboard? | general_de_obra | arquitecto | borrador |
| `panete_que_es` | ¿Qué es el pañete? | general_de_obra | arquitecto | borrador |

### seguridad

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `seguridad_social` | ¿Los trabajadores tienen ARL? | dato_p8 | dueno | borrador |

### servicios

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `urgencias` | ¿Atienden urgencias? | dato_p8 | dueno | borrador |

### tramites

| id | Pregunta tipo | Tipo | Valida | Estado |
|---|---|---|---|---|
| `licencia_que_es` | ¿Necesito licencia para construir o remodelar? | general_de_obra | arquitecto | borrador |
| `tramite_licencias` | ¿Ustedes me ayudan con la licencia? | dato_p8 | dueno | borrador |
| `planos_diseno` | ¿Hacen planos o diseño? | dato_p8 | dueno | borrador |

### Sección para el dueño (datos de p8: sin respuesta inventada)

Responder cada una con el dato real (o «no se dice en el chat»). Incluye las 6 que ya estaban por confirmar en `conocimiento_p8.json`.

| # | id | Pregunta para el dueño | Respuesta del dueño |
|---|---|---|---|
| 1 | `horario_atencion` (ya existente) | ¿En qué horario atienden por WhatsApp y teléfono (días y horas)? | |
| 2 | `formas_pago` (ya existente) | ¿Qué formas de pago aceptan y cuánto anticipo piden? | |
| 3 | `duracion_obra` (ya existente) | ¿Cuánto dura normalmente una obra según el tipo de trabajo (rangos que se puedan decir)? | |
| 4 | `seriedad_empresa` (ya existente) | ¿Qué datos de respaldo podemos dar (años de trayectoria, NIT o registro, referencias)? | |
| 5 | `valor_viaticos` (ya existente) | ¿Hay un valor de referencia para los viáticos fuera de Popayán o siempre es caso a caso? | |
| 6 | `fotos_obras` (ya existente) | ¿Se pueden mostrar fotos de obras anteriores en el chat o en la web? ¿Cuáles? | |
| 7 | `escombros_retiro` | ¿El retiro de escombros va incluido en la cotización o se cobra aparte? ¿Quién lo hace? | |
| 8 | `limpieza_final` | ¿Al terminar la obra se hace limpieza? ¿Qué incluye? | |
| 9 | `tramite_licencias` | ¿P8 tramita licencias o solo orienta? ¿Tiene costo? | |
| 10 | `planos_diseno` | ¿P8 hace planos arquitectónicos, estructurales o diseños/renders? ¿Con quién? | |
| 11 | `contrato_escrito` | ¿Se firma contrato u orden de trabajo? ¿Qué incluye? | |
| 12 | `factura` | ¿Emiten factura electrónica o cuenta de cobro? | |
| 13 | `seguridad_social` | ¿Todo el personal trabaja con ARL y seguridad social? ¿Se puede mostrar al cliente? | |
| 14 | `personal_propio` | ¿El equipo es propio o se subcontrata parte del trabajo? ¿Quién supervisa? | |
| 15 | `supervision_obra` | ¿Quién supervisa la obra y cada cuánto la visita? | |
| 16 | `dias_trabajo` | ¿Qué días y horas trabaja el equipo en obra? ¿Sábados, domingos o festivos? | |
| 17 | `urgencias` | ¿Atienden urgencias (fugas, goteras, daños)? ¿En cuánto tiempo y con qué costo de visita? | |
| 18 | `adicionales` | Además de «se cotizan aparte», ¿cómo se aprueba un adicional (por escrito, por WhatsApp)? | |
| 19 | `cancelar_obra` | ¿Qué pasa con el anticipo y el trabajo hecho si el cliente cancela la obra empezada? | |
| 20 | `avance_fotos` | ¿Se envían fotos o reportes de avance por WhatsApp durante la obra? | |
| 21 | `redes_sociales` | ¿Qué redes sociales oficiales tiene P8 y se pueden mostrar en el chat? | |
| 22 | `compra_materiales` | Si P8 pone los materiales, ¿cómo se cotizan (precio de lista, con margen)? ¿Se muestran las facturas? | |
| 23 | `garantia_reclamo` | ¿Cuál es el proceso para reclamar la garantía (canal, tiempo de respuesta)? | |
| 24 | `inicio_obra` | ¿Con cuánta anticipación se agenda normalmente el inicio de obra después de aceptar? | |

### Sección para el arquitecto (contenido general de obra)

Marcar ✔ (aprobada tal cual), ✎ (con corrección) o ✘ (no usar). Revisar también las 66 explicaciones de `explicaciones_opciones.json` (B5): mientras sigan `pendiente`, `manage.py check` avisa W002 en producción.

| id | Pregunta tipo | Borrador | ✔/✎/✘ |
|---|---|---|---|
| `humedad_causas` | ¿Por qué salen manchas de humedad en la pared? | La humedad suele venir del suelo (sube por capilaridad), de filtraciones de lluvia por fachadas o techos, o de tuberías con fugas. Antes de pintar hay que encontrar el origen; si no, la mancha vuelve. | |
| `humedad_solucion` | ¿Cómo se arregla la humedad de una pared? | Primero se corta el origen (fuga, filtración o humedad del suelo); luego se retira el material dañado, se deja secar, se aplica un tratamiento impermeabilizante y al final se resana y pinta. | |
| `salitre` | ¿Qué es el salitre en la pared? | El salitre son sales que arrastra la humedad y quedan como polvo blanco; levantan la pintura y el estuco. Se trata cortando la humedad, retirando lo dañado y usando productos para muros húmedos. | |
| `grietas_causas` | ¿Por qué se agrieta una pared? | Las fisuras finas suelen ser de retracción del pañete o del estuco. Las grietas que crecen, las diagonales o las que aparecen junto a puertas y ventanas pueden indicar asentamientos y conviene que las revise un técnico. | |
| `grietas_graves` | ¿Cuándo una grieta es peligrosa? | Es señal de alerta si la grieta se abre con el tiempo, atraviesa el muro, va en diagonal, aparece en vigas o columnas, o si puertas y ventanas empiezan a trabarse. En esos casos se necesita revisión estructural. | |
| `estuco_antes_pintar` | ¿Hay que estucar antes de pintar? | Si la pared está lisa y sana, se puede pintar directo tras limpiarla. Si tiene huecos, fisuras o textura irregular, se estuca o se resana antes para que la pintura quede pareja. | |
| `pintura_exterior` | ¿Qué pintura sirve para fachadas? | Para exteriores se usa pintura para fachadas (acrílica o elastomérica) que resiste sol y lluvia. La de interiores se deteriora rápido afuera. | |
| `pintura_humedos` | ¿Qué pintura usar en baños y cocinas? | En baños y cocinas conviene pintura lavable con protección contra hongos, que resiste el vapor y la limpieza frecuente. | |
| `pintura_tipos` | ¿Qué tipos de pintura hay? | Las más comunes son el vinilo (paredes interiores, por tipos según durabilidad), el esmalte (madera y metal, más resistente y brillante) y las pinturas para fachadas o zonas húmedas. | |
| `porcelanato_vs_ceramica` | ¿Qué diferencia hay entre porcelanato y cerámica? | El porcelanato es más denso, absorbe menos agua y resiste más el desgaste; la cerámica es más liviana y económica. Para zonas de mucho tráfico o exteriores suele recomendarse porcelanato. | |
| `laminado_humedad` | ¿El piso laminado aguanta la humedad? | El laminado tradicional no tolera bien el agua y no se recomienda en baños ni cocinas; el piso vinílico sí resiste mejor la humedad. | |
| `piso_sobre_piso` | ¿Se puede poner piso nuevo encima del viejo? | A veces sí, si el piso actual está firme, nivelado y sin humedad, y la altura extra no afecta puertas ni desagües. Si hay piezas sueltas o huecas, lo correcto es retirarlo. | |
| `drywall_que_es` | ¿Qué es el drywall? | Es un sistema de placas de yeso sobre una estructura metálica liviana. Sirve para muros divisorios y cielos rasos; es rápido de instalar y deja poco escombro, pero no es para zonas mojadas sin placas especiales. | |
| `superboard_que_es` | ¿Qué es el superboard? | Es una placa de fibrocemento: más resistente a la humedad y al golpe que el yeso, por eso se usa en exteriores, baños y fachadas livianas. | |
| `panete_que_es` | ¿Qué es el pañete? | El pañete (o repello) es la capa de mortero que se aplica sobre el ladrillo para emparejar la pared. Sobre él va el estuco y luego la pintura. | |
| `impermeabilizar_techo` | ¿Cómo se impermeabiliza una terraza o techo? | Se limpia la superficie, se reparan fisuras y se aplica un sistema impermeable (manto asfáltico, membrana líquida u otro según el uso). Lo importante es que el agua tenga pendiente para salir. | |
| `goteras` | ¿Por qué hay goteras en el techo? | Las goteras suelen venir de tejas rotas o corridas, uniones mal selladas, canales tapadas o sin pendiente. Se revisa la cubierta desde arriba para encontrar el punto exacto antes de reparar. | |
| `tipos_teja` | ¿Qué tipos de teja hay? | Las más usadas son la de barro, la de fibrocemento, la metálica o termoacústica y la de PVC. Cambian en peso, aislamiento del ruido y del calor, y en la estructura que necesitan. | |
| `obra_negra` | ¿Qué es obra negra? | Se le dice obra negra a la estructura y los muros sin pañetes ni acabados: la casa levantada, pero sin terminar por dentro. | |
| `cimentacion_que_es` | ¿Qué es la cimentación? | Es la base que reparte el peso de la casa sobre el suelo (zapatas, vigas de cimentación o losa). Su tipo depende del suelo y del tamaño de la obra; la define un ingeniero. | |
| `vigas_columnas` | ¿Para qué sirven las vigas y columnas? | Las columnas llevan el peso hacia la cimentación y las vigas lo reparten entre ellas; juntas forman la estructura que sostiene la casa y la protege en un sismo. | |
| `sismo_resistente` | ¿La casa tiene que ser sismorresistente? | En Colombia las construcciones deben cumplir la norma sismorresistente vigente (NSR). Eso define estructura, materiales y refuerzos; por eso se necesitan planos estructurales. | |
| `licencia_que_es` | ¿Necesito licencia para construir o remodelar? | Para construir, ampliar o modificar la estructura normalmente se necesita licencia de la curaduría o de planeación del municipio. Las reparaciones locativas menores pueden no necesitarla; depende del municipio. | |
| `ampliar_segundo_piso` | ¿Puedo construir un segundo piso? | Depende de si la estructura y la cimentación actuales lo soportan; eso lo revisa un ingeniero. Además se necesita licencia de construcción del municipio. | |
| `tuberia_senales` | ¿Cómo sé si hay que cambiar la tubería? | Las señales son fugas repetidas, manchas de humedad, poca presión, agua con óxido o tuberías antiguas de hierro galvanizado. Se revisa y se decide si basta un arreglo puntual o hay que cambiar el tramo. | |
| `electrica_senales` | ¿Cuándo hay que cambiar la instalación eléctrica? | Si los tacos se disparan seguido, hay enchufes calientes, chispas o cables antiguos, conviene revisarla. En Colombia las instalaciones deben cumplir el RETIE. | |
| `granito_vs_cuarzo` | ¿Qué es mejor para el mesón, granito o cuarzo? | El granito es piedra natural, muy resistente al calor; el cuarzo es un material compuesto, más parejo de color y menos poroso. Los dos son buenos para cocina; cambia el gusto y el presupuesto. | |
| `aluminio_vs_pvc` | ¿Ventanas de aluminio o de PVC? | El aluminio es liviano y durable; el PVC aísla mejor el ruido y el calor. La elección depende de qué tanto ruido o clima hay y del presupuesto. | |
| `remodelar_por_etapas` | ¿Se puede remodelar por partes? | Sí, es común hacerlo por etapas. Conviene empezar por lo que afecta a lo demás: redes, humedad y estructura antes que pisos y pintura, para no dañar acabados nuevos. | |
| `vivir_durante_obra` | ¿Puedo vivir en la casa durante la remodelación? | Muchas veces sí, organizando por zonas. En obras de baño, cocina o pisos generales hay polvo, ruido y cortes de agua o luz por ratos; se coordina para afectar lo menos posible. | |
| `preparar_casa` | ¿Qué debo preparar antes de que empiece la obra? | En general: despejar y proteger la zona, guardar objetos frágiles, acordar por dónde entra el material y dónde se dejan las herramientas, y avisar a vecinos o administración si aplica. | |
| `mantenimiento_fachada` | ¿Cada cuánto se pinta una fachada? | Depende del sol, la lluvia y la calidad de la pintura. Conviene revisarla periódicamente y repintar cuando pierde color, se descascara o empiezan manchas de humedad. | |

## C6. Cobertura simulada y contexto del modelo

**Simulada (borradores generales como aprobados, `dato_p8` como por confirmar):
43/68 = 63%** (por confirmar 13,
equivocadas 7, sin respuesta 5). Si además el dueño responde
las 13 por confirmar, el techo es
56/68 = 82%.
Las equivocadas que quedan son de palabras clave de la FAQ (C3), no de contenido.

**Contexto actual del modelo (DATOS_EMPRESA):** hasta 2 entradas aprobadas
relacionadas con el mensaje, tope 220 tokens. Medido (estimador del proyecto,
3,5 caracteres por token): garantía 84, Timbío 98, visita 72, precio 80, obra
gris 98; «¿Cuánto dura una obra?», «¿Puedo comprar yo los materiales?» y «Hola
quiero pintar»: **0** (el modelo no recibe ningún dato de la empresa). Máximo 98, promedio 54.
En la práctica llega 1 entrada, y cuando el mensaje no nombra el tema el modelo
no sabe ni la garantía ni la cobertura.

**Propuesta: ficha fija de la empresa (~130 tokens medidos)**, siempre presente,
armada SOLO con textos aprobados, además del bloque por tema:

> Ficha p8 (solo esto se afirma): sede Popayán; obras en toda Colombia si son
> viables; fuera de Popayán, viáticos caso a caso. Visita técnica gratis en
> Popayán, lunes 8 a. m.-6 p. m.; de ella sale el precio exacto. Cotización por
> WhatsApp desde el día siguiente. Precio fijo, sin rebajas; adicionales aparte.
> Garantía: 3 meses en mano de obra. Con o sin materiales, a elección. Sin costo
> si no acepta. Por confirmar: pagos, anticipo, duración, horario.

Medida: **129 tokens** (450 caracteres). Con el bloque por tema (≤98 medido)
quedan ≈230 tokens por turno: +129 sobre el promedio actual. A la nube solo va
si el dueño acepta que estos datos (sin precios) salgan en el prompt; hoy la
nube recibe un prompt fijo sin datos de la empresa (llm_cliente). No se
implementa en G27.

## C7. Las 15 entradas de mayor impacto

| # | Entrada | Por qué | Esfuerzo | Valida |
|---|---|---|---|---|
| 1 | Corregir las 9 equivocadas (palabras clave de FAQ y conocimiento) | Hoy responde OTRA cosa: peor que no responder | Medio (patrones + prueba) | Desarrollador |
| 2 | `formas_pago` (pagos y anticipo) | 2 de 68 preguntas; decide la compra | Bajo (una respuesta) | Dueño |
| 3 | `duracion_obra` (rangos) | Pregunta muy común; hoy sin respuesta | Medio (rangos por tipo) | Dueño |
| 4 | Sinónimos en entradas existentes (Cali, «suba el precio», «comprar yo los materiales») | 3 preguntas que ya tienen respuesta aprobada | Bajo | Desarrollador |
| 5 | `humedad_causas` + `humedad_solucion` + `salitre` | Problema más común de obra en la región | Bajo (revisar borrador) | Arquitecto |
| 6 | `grietas_causas` + `grietas_graves` | Seguridad: decir cuándo es grave | Bajo | Arquitecto |
| 7 | `goteras` + `impermeabilizar_techo` | Temporada de lluvias | Bajo | Arquitecto |
| 8 | `horario_atencion` + `dias_trabajo` | Hoy «sábados» responde el horario de visitas | Bajo | Dueño |
| 9 | `inicio_obra` | «¿Cuándo empiezan?» cierra ventas | Bajo | Dueño |
| 10 | `licencia_que_es` + `tramite_licencias` | Obra nueva y segundos pisos | Medio | Arquitecto + dueño |
| 11 | `estuco_antes_pintar` + `pintura_exterior` + `pintura_humedos` | Pintura es el trabajo más pedido | Bajo | Arquitecto |
| 12 | `contrato_escrito` + `factura` | Confianza de clientes institucionales | Bajo | Dueño |
| 13 | `escombros_retiro` + `limpieza_final` | Pregunta frecuente al cotizar | Bajo | Dueño |
| 14 | `seguridad_social` (ARL) | Clientes empresariales lo exigen | Bajo | Dueño |
| 15 | Las 66 explicaciones de opciones (B5) | Las ve todo cliente que dice «no sé qué es eso»; quita el aviso W002 | Medio | Arquitecto |

