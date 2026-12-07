# Entendimiento por modelo (N3): qué turno va al modelo

Con `LLM_PROVEEDOR=nube` (y la nube configurada) cada mensaje escrito pasa
primero por `decision_modelo.necesita_modelo(turno, paso)`. Las reglas
deciden **solo** cuando el mensaje es una respuesta limpia a la pregunta
pendiente; todo lo demás va al modelo, en cualquier paso. Con el modelo local
o sin modelo, el turno sigue con las reglas de siempre
(`docs/orden_decision_turno.md`).

El modelo **entiende y redacta una frase**; el código decide el paso, valida
los datos y controla los precios (`decision_modelo.aplicar`).

## Señales: deciden las reglas

| Señal | Cuándo | Ejemplo propio |
|---|---|---|
| `boton_escrito` | El texto es igual a la etiqueta de una opción a la vista. | "Acepto" |
| `dato_limpio` | El mensaje es solo el dato del paso, con relleno corto ("es", "mi número es", "me llamo"), y lo valida el validador local. Al flujo va el dato sin el relleno. | "es 3001234567", "me llamo Ana Ruiz", "20 m2" |
| `si_no_corto` | Sí o no de hasta 3 palabras (lista cerrada) a una pregunta de sí o no. | "si", "sí está bien", "no gracias" |
| `no_se_ofrecido` | "No sé" corto donde la pregunta lo ofrece (área y plazo). | "no se", "ni idea" |
| `saludo_despedida` | Saludo o despedida de hasta 4 palabras. | "hola", "gracias, chao" |
| `faq_clara` | Pregunta con respuesta en la FAQ aprobada, sin queja y sin un trabajo descrito. En la toma de datos: la respuesta aprobada + la pregunta pendiente en corto. | "¿cuánto cuesta la visita?" |
| `trabajo_limpio` | Un servicio exacto del catálogo, sin queja, sin pregunta y sin pedir precio (pasos de inicio y árbol). | "quiero pintar la fachada" |

## Salvaguardas: van al modelo aunque parezcan limpias

| Salvaguarda | Cuándo |
|---|---|
| `salvaguarda_respaldo` | La respuesta anterior fue de respaldo (aclaración, "no reconocí", respuesta segura, frase descartada) o el cliente se quejó en el turno anterior. |
| `salvaguarda_repeticion` | El cliente repite casi lo mismo que en el turno anterior (parecido ≥ 0,6). |

Las salvaguardas no desvían un dato limpio ni un botón escrito: esos siguen
con las reglas.

## Configurar

`settings.ENTENDIMIENTO_SENALES` (diccionario) apaga o prende cada señal, por
ejemplo `{"faq_clara": False}`. Lo que no esté en el diccionario usa
`decision_modelo.SENALES`. Constantes: `MAX_PALABRAS_SI_NO = 3`,
`MAX_PALABRAS_SALUDO = 4`, `UMBRAL_REPETICION = 0.6`.

Otros ajustes (`config/settings/base.py`, por variable de entorno):

| Ajuste | Por defecto | Para qué |
|---|---|---|
| `ENTENDIMIENTO_CON_MODELO` | `True` | Apagar el entendimiento por modelo sin cambiar de proveedor. |
| `ENTENDIMIENTO_PLAZO_S` | 6 (N41; antes 4) | Plazo total del turno con modelo (incluye el reintento). |
| `ENTENDIMIENTO_MAX_LLAMADAS_SESION` | 40 | Tope de llamadas por sesión; después, reglas. |
| `LLM_NUBE_MODELOS` | vacío | Modelos de la nube en orden de uso, separados por coma; se usa el primero con cupo. Vacía: `LLM_NUBE_MODELO` y `LLM_NUBE_MODELO_RESPALDO`. |
| `LLM_NUBE_TPM_MAX` | 6500 | Tokens contados (entrada − caché + salida) por minuto, POR MODELO (margen del 90 %). |
| `LLM_NUBE_TPD_MAX` | 180000 | Tokens contados por día (UTC), por modelo; se guarda en `ConsumoNubeDia`. |
| `LLM_NUBE_RPM_MAX` / `LLM_NUBE_RPD_MAX` | 25 / 950 | Llamadas por minuto y por día, por modelo. |
| `LLM_NUBE_LIMITES_POR_MODELO` | vacío | JSON con cupos propios de un modelo (`tpm`, `tpd`, `rpm`, `rpd`). |
| `ENTENDIMIENTO_INSTRUCCIONES` | `completa` | `completa` (6 ejemplos) o `corta` (3 ejemplos, menos de 600 tokens): la corta cuando el cupo diario no alcanza (ver `evaluar_modelo.py --estimar`), tras comprobar la calidad con `evaluar_modelo.py`. |
| `ENTENDIMIENTO_ESPERA_LIMITE_S` | 1,5 | Espera corta antes de reintentar tras "límite excedido" (429) por minuto. Un 429 del límite diario no se reintenta: el modelo queda agotado hasta el otro día. |
| `LLM_NUBE_MODELO_RESPALDO` | vacío | Modelo de respaldo (compatibilidad; mejor `LLM_NUBE_MODELOS`). |
| `LLM_NUBE_ESFUERZO` | vacío | Esfuerzo de razonamiento del proveedor (p. ej. `low`), para respuestas en menos de 2 s. |

## Qué hace el código con lo que entendió el modelo

- Acción no permitida en el paso → `aclarar` (frase + pregunta pendiente).
- `pedir_persona` → contacto con una persona; `despedir` → despedida sin menú.
- `corregir_campo` → reabre el campo nombrado; si es el campo que se está
  pidiendo, se toma el dato o se vuelve a pedir en corto.
- `marcar_pendiente`, `no_se`, o `ya_lo_dije` en área, plazo, referencia u
  observaciones → queda pendiente para la visita y no se vuelve a preguntar.
  Un "no sé las medidas" dicho antes de su paso deja el paso saltado
  (`capa["pendientes"]`, también con las reglas). El correo es obligatorio en
  el flujo: no queda pendiente.
- `describir_trabajo` / `cambiar_tema` con `trabajo` → la frase limpia del
  modelo (nunca el texto crudo ni la queja) entra a la solicitud: servicio del
  catálogo si el léxico la entiende completa; si no, trabajo especial.
- `responder_y_retomar` / `aclarar` → la frase del modelo si pasa las guardas
  (si no, una frase fija) + la pregunta pendiente en corto ("Paso X de N:
  ..."), alternando dos variantes para no repetir el mismo texto.
- Guardas sobre la frase: cifra o plazo no aprobado, servicio fuera del
  catálogo, promesa, más de 50 palabras o de 2 frases, parecida a la anterior,
  otro idioma o instrucciones, "visita técnica" fuera de lugar. El motivo se
  guarda por mensaje (`ChatMessage.motivo_descarte`).

## Medir

`python scripts/evaluar_modelo.py` (lo ejecuta el dueño del proyecto con la
nube configurada) mide el % de turnos enviados al modelo (meta: 50 % o
menos), latencia, descartes, tokens por llamada y por sesión, y llamadas por
minuto con 4 sesiones a la vez. Salida: `scripts/resultados/despues_N3`.
