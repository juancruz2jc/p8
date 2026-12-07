# N35 — Diagnóstico de la comprensión (7-dic-2026)

Solo lectura: no cambia ningún comportamiento. Las rutas son relativas a `apps/chatbot/engine/`.

## (a) Quién decide hoy cada cosa

Casi todo lo deciden **reglas**, y casi todas actúan **antes** de llamar al modelo, dentro de `conductor._decidir_turno` (conductor.py:702-860). El modelo del conductor no devuelve ninguna intención.

| Decisión | Hoy | Dónde | ¿Y el modelo? |
|---|---|---|---|
| Servicios | Reglas | `_servicios_por_reglas` → `servicios_reglas.detectar` (idea_primero + lexico); «también/además» → `_agregar_servicio` | Su `servicio` solo entra si la ficha está vacía o si precisa uno genérico; si no, se rechaza como `servicio_del_modelo` (conductor.py:403-420) |
| Medida y su servicio | Reglas | m² en la misma frase (`sr.medida_de`). Medida suelta con 2 o más servicios: `_medida_suelta`/`_medida_ambigua` (botones). `sincronizar` copia los m² si hay un solo servicio | Solo si el mensaje trae un número y ninguna regla asignó medida; va al servicio que diga o al último |
| Avanzar | Reglas | `es_avance`, `si_o_no`, `_TODAVIA_NO`, `_PIDE_COTIZAR`, `_paso_siguiente` | `proponer_cotizacion` solo agrega «¿Seguimos…?» |
| Precio | Reglas | `pide_precio`, `_precio_de_otra_cosa` (conductor.py:828-853) | Sin trabajo en la ficha se llama al modelo y su respuesta se reemplaza por `_precio_guiado`: **llamada gastada** (conductor.py:851-853) |
| Pedir persona | Reglas | `meta_intencion.pide_persona`, `contacto_persona.pide_canal` | `ofrecer_persona` solo vale si el cliente la pidió o se quejó |
| Frustración | Reglas | `meta_intencion.queja`, `invariantes.es_molestia`; en la toma de datos `_molestia_en_datos`; al final I3/I4 | Redacta el texto; con queja se descartan sus actualizaciones |
| Negar o quitar | Reglas | `sr.quitar_pedido` + confirmación | No puede quitar servicios |
| Fuera de tema | Reglas en la toma de datos (`es_fuera_de_alcance` + `nlp_engine.clasificar_intencion`) | conductor.py:1524 | En la conversación normal lo atiende el modelo, sin campo propio |
| «No sé» | Reglas | `rv.es_no_se`, `_no_sabe_medida` (depende del estado) | Puede mandar `medida="no_se"` |
| Corrección | Reglas | `_corregir_medida`, `conductor_datos.nombre_corregido`, `post_envio.atender` | Puede sobrescribir una medida si el mensaje trae número |

## (b) Lo que devuelve hoy la llamada del conductor

Esquema pedido en `conductor_modelo.SISTEMA` (conductor_modelo.py:57-61):
`{"actualizaciones":[{campo, valor, unidad, servicio, evidencia}], "accion": "responder|preguntar_dato|ofrecer_persona|cerrar|proponer_cotizacion", "campo", "respuesta"}`.
Lo leen `leer_json` y `conductor_validador.validar`.

- **Se usan:**
  - `accion`.
  - `campo` (solo con `preguntar_dato`; la pregunta la pone el código).
  - `respuesta`, después de varios filtros.
  - `actualizaciones`, solo si la `evidencia` aparece en el mensaje y el valor pasa `tipar`.
- **Se descartan:**
  - Contacto y consentimiento, siempre.
  - Casi todas las actualizaciones de `servicio`.
  - Las de medida o cantidad cuando ya actuó una regla.

  Lo descartado no se reintenta: queda en `rechazos`.

## (c) La capa de «entendimiento»

- `capa_intencion` llama primero a `conductor.decidir`. Si el conductor responde, el turno termina.
- Solo cuando devuelve `_flujo` (formato, sí/no, persona, salida, tras la solicitud, «no sé» de la medida, respaldo) sigue el flujo de siempre. Ese flujo puede llamar a `decision_modelo` → `entendimiento_modelo.entender`, que devuelve 20 intenciones más trabajo, campo corregido y tipo de queja.
- El clasificador con modelo de `intencion_turno` solo corre fuera del modo conductor.
- **Solapamiento:** son dos comprensiones distintas (la del conductor y la de entendimiento) con listas de intención diferentes. Por diseño no se llaman en el mismo turno.
- `_consultar` sí puede hacer 2 llamadas (la de corrección), con hasta 2 intentos por proveedor.

## (d) Extracción estructurada en la misma llamada

- **Qué haría falta:**
  - Agregar un bloque `"entendimiento"` al JSON de `SISTEMA`: `intencion` de una lista cerrada (la del banco o `entendimiento_modelo.INTENCIONES`), `servicios:[{id, evidencia}]`, `medidas:[{valor, unidad, servicio_id|null, evidencia}]`, `corrige` y `frustracion`.
  - Poner el catálogo compacto en la parte fija del prompt, para que quede en caché.
  - Leerlo en `conductor_validador.validar`.
  - Reordenar `_decidir_turno`: con texto libre, llamar al modelo primero y que las reglas validen y actúen sobre la extracción, en vez de decidir antes. Este es el cambio grande.
- **Tamaño** (tokens ≈ caracteres/4, aproximado para español):
  - Prompt de hoy: unos 1.170–1.510 tokens (`SISTEMA` ≈ 890, mensaje ≈ 280–620).
  - Esquema más reglas: +230 tokens.
  - Lista compacta de 21 familias más 3 ids de pintura: +120–190 tokens.
  - **Total: unos +420 tokens (+30 %).** Con los 79 servicios y su nombre serían +1.550 (+100-130 %); no conviene, las reglas (`lexico.resolver`) bajan de familia a servicio.
  - La salida crece unos 60–120 tokens; `MAX_TOKENS=500` alcanza.

## (e) Dónde validarían las reglas

| Punto | Validación | Respaldo hoy |
|---|---|---|
| `conductor_validador.validar`/`tipar` | Evidencia literal en el mensaje, rangos, nada de m² en trabajos lineales, una queja no avanza | Descarta sin reintentar |
| Id de servicio | `sr.detectar(evidencia, exigir_pedido=False)` debe contener ese id | Rechazo `servicio_del_modelo` |
| `_aplicar_actualizaciones` | La lista solo crece; la medida exige un número | Rechazo `medida_sin_evidencia`/`sin_servicio` |
| Medida con `servicio_id` null y 2 o más servicios | `_medida_ambigua` | Pregunta con botones |
| `conductor_estado.sincronizar` | El flujo y los detalles de la obra son la fuente de verdad, más `refinar` | — |
| `invariantes.aplicar` (I1-I4) | Justo antes de enviar | — |
| Si el modelo falla | — | `_respaldo_dirigido` → `_respaldo_por_reglas` → `red_de_seguridad` |

## El caso que originó N35

Mensaje por mensaje, las reglas **sí** entienden las dos frases. En el banco, «Tengo una casa y quiero pintar y enchaparla» da pintura + cerámica, y «30m2» da 30 sin asignar. El defecto está en el **contexto entre turnos**.

Hipótesis sin verificar: `regla_del_turno` solo deja al modelo un dato suelto si `capa["decision"]["intencion"]=="conductor"` (conductor.py:235). Pero en `traza_turno.marcar_decision` gana la primera marca, y `_servicios_por_reglas` marca primero. Así «30m2» puede irse al flujo de siempre (formato o sí/no). Con la sesión `en_arbol`, además, se saltan `_servicios_por_reglas` y `_medida_ambigua`. Para confirmarlo hace falta la traza de ese turno (`capa.decision` y la regla). El banco no lo cubre porque mide un solo mensaje.

## Línea base sin modelo (banco de 176 frases)

Ver `tests/diagnostico/medir_comprension.py` y `resultados/comprension/`. Celdas: aciertos/falsos positivos/omisiones.

| Mitad | Frases OK | Servicios | Medidas | Intención | Frustración |
|---|---|---|---|---|---|
| desarrollo (88) | 61 (69 %) | 44/4/14 | 10/1/2 | 73/6/15 | 4/0/2 |
| reservada (88) | 55 (62 %) | 38/2/18 | 7/2/2 | 60/11/28 | 3/1/3 |
| total (176) | 116 (65 %) | 82/6/32 | 17/3/4 | 133/17/43 | 7/1/5 |

Lo más débil:
- **Negación: 0 de 10.** «no quiero pintar, solo enchapar» se lee como quitar, con los dos servicios.
- **Varios servicios sin verbo para cada uno:** 7 de 14. «remodelar la cocina y el baño» solo da la cocina, y «estuco y pintura para toda la casa» no da nada.
- **Vaguedad:** 5 de 10.
- **Fuera de tema:** 5 de 10 (se confunde con preguntas de la empresa).
- **Ruido:** 5 de 10.
- **Frustración sin palabras clave:** 7 de 12.

Lo más fuerte: verbos con pronombre pegado (11 de 12), quitar (9 de 10), tipeo (13 de 14) y precio (10 de 12).

El proveedor «reglas» es una aproximación de un solo mensaje y sin sesión: el orden de la intención copia el de `_decidir_turno`. No reproduce lo que depende del estado (paso abierto, medida pendiente).
