# Base de conocimiento de p8 (diciembre de 2026)

La base de conocimiento reúne en un solo archivo las respuestas que el dueño
de p8 ya aprobó: `apps/chatbot/engine/data/conocimiento_p8.json`. El chat la
usa de tres maneras:

1. **Con modelo** (nube o local): las dos entradas aprobadas más parecidas al
   mensaje van al modelo en el bloque DATOS_EMPRESA, en la parte dinámica del
   prompt (después de las instrucciones fijas, para no romper la caché).
2. **Sin modelo**, o si el modelo falló: si una entrada aprobada coincide con
   fuerza, el chat responde ese texto tal cual. Si gana una entrada por
   confirmar o no hay coincidencia, responde el respaldo cálido y la pregunta
   queda anotada.
3. **Para las reglas**: una pregunta corta solo se responde por reglas si la
   FAQ aprobada y la base de conocimiento coinciden en el tema, sin empate.

Código: `apps/chatbot/engine/conocimiento.py`. Pruebas:
`tests/guiones/test_conocimiento.py`.

## Estructura de una entrada

```json
{
  "id": "cobertura_popayan",
  "tema": "cobertura",
  "palabras_clave": ["popayan", "solo popayan", "timbio", "el tambo", "en el campo", "..."],
  "respuesta_aprobada": "Nuestra sede está en Popayán y trabajamos en cualquier municipio de Colombia cuando el proyecto es viable; ...",
  "estado": "aprobado",
  "fuente": "faq_aprobada.json#cobertura (01_Cobertura_Geografica_P8.txt); también en knowledge_base.FAQ_BASE#cobertura_sede, #cobertura_nacional"
}
```

| Campo | Qué es |
|---|---|
| `id` | Nombre único, sin espacios. |
| `tema` | Grupo (cobertura, visita, plazos, pagos…). |
| `palabras_clave` | Frases **sin tildes**. Una frase de varias palabras cuenta si todas aparecen en el mensaje, en cualquier orden y con errores pequeños de tipeo. |
| `respuesta_aprobada` | El texto del dueño, **copiado sin cambios** de su fuente. Vacío si la entrada está por confirmar. |
| `estado` | `aprobado` o `por_confirmar`. |
| `fuente` | De dónde sale el texto (archivo y sección). |
| `pregunta_dueno` | Solo en las entradas por confirmar: la pregunta, en una línea, para el dueño. |
| `sinonimos` | Opcional (N16). Más frases que recuperan la entrada, como las palabras clave. Si solo coinciden sinónimos, el puntaje no llega a fuerte (`TOPE_SOLO_SINONIMOS`): la entrada entra a DATOS_EMPRESA pero no dispara una respuesta fija. |
| `palabras_excluyentes` | Opcional (N16). Si el mensaje trae una de estas palabras o frases (exacta, sin tolerancia de tipeo), la entrada no se recupera; p. ej. `cobertura_popayan` con «alturas». |
| `que_incluye` | Solo servicios (N25). El detalle del trabajo: entra a DATOS_EMPRESA (y a la respuesta fija) únicamente si el mensaje pregunta qué incluye o coincide por una palabra clave que solo está aquí. |
| `sin_detalle` | Solo servicios (N25). `true` si no hay contenido general: ante «¿qué incluye?», «el alcance se define en la visita técnica». |
| `nombre`, `servicios_04` | Solo servicios (N25). Nombre de la familia y servicios del documento 04 que cubre (sin precios). |
| `respuesta_corta` | Opcional (N16). En una entrada aprobada, la versión que entra a DATOS_EMPRESA. En una por confirmar, el texto seguro que se dice mientras no hay dato; debe contener «lo define el equipo de p8» (p. ej. `duracion_obra`). |

## Estados

- **aprobado**: el chat puede usar el texto y el modelo lo recibe. Desde N16
  también entran los textos derivados de las respuestas del dueño del
  6-dic-2026 (`docs/fuentes_p8_2026-12/respuestas_dueno_2026-12-06.md`) y, desde
  N17, los de la segunda ronda (`respuestas_dueno_2026-12-06_segunda_ronda.md`:
  obra gris, duración, experiencia, horario y la entrada nueva `factura`). Antes solo
  entraban textos que ya existían aprobados: `faq_aprobada.json`, `FAQ_BASE`
  de `rules/knowledge_base.py` y los avisos de `conversation_manager.py`
  (viáticos y zona rural). Cuando el mismo tema estaba en dos archivos, se
  tomó el de `faq_aprobada.json` (más corto) y la fuente nombra el otro.
- **borrador_revision** (N17): estado del borrador de servicios mientras no estaba
  cargado. Desde N25 el borrador dice `aprobado_n25` y sus 39 entradas están en
  `conocimiento_p8.json` como `aprobado` (`tests/diagnostico/cargar_servicios_borrador.py`).
- **por_confirmar**: el tema no tiene respuesta aprobada. El chat **no** lo
  responde, ni siquiera con el modelo. Dice con honestidad que el equipo lo
  confirma y anota la pregunta (origen `respaldo` o motivo `sin_dato`; se ve
  en la ficha, en «Preguntas del cliente sin responder», y en la sugerencia
  S2 del tablero). La lista para el dueño está en
  `docs/conocimiento_por_confirmar.md`.

## Cómo busca (sin modelo, también con `LLM_PROVEEDOR=ninguno`)

`buscar_conocimiento(texto, k=2)` devuelve las entradas más parecidas, cada
una con su puntaje:

1. Normaliza el mensaje: quita tildes y signos, lo pasa a minúsculas y deja
   en una sola letra las repetidas de más («holaaa» → «hola»).
2. Agrega sinónimos (`SINONIMOS`). Por ejemplo, únicamente/solamente/también
   → solo; demoran/tardan/demora → demoran; seria/confiable/trayectoria →
   seriedad; vereda/finca/rural → campo; abren/cierran → horario; ciudad →
   popayan; x → por; q → que. Desde N16 también hay jerga y verbos de servicio:
   canaleta → canales, goteras/humedad/filtración → gotera, baldosa → cerámica,
   pañetar → pañete, tabla roca/techo falso → cielo raso (`FRASES_SINONIMOS`).
3. Compara cada frase clave palabra por palabra. Solo las palabras de 5
   letras o más aceptan errores pequeños, si tienen la misma primera letra, el
   largo difiere en una letra como mucho y el parecido (difflib) es ≥ 0,82:
   «Popaán» → popayan. «esta» ya no se toma por «estafa».
4. Puntaje: la mejor frase pesa sus palabras con contenido, y una sola
   palabra específica (6 letras o más, o 5 dentro de una frase como «el
   tambo» o «en el campo») ya cuenta como fuerte. Cada frase adicional que
   coincide suma medio punto. **Fuerte** = 2 puntos o más.

`corregir_tipeo` es otra cosa: corrige palabras sueltas («holas» → hola,
«otra vex» → otra vez, «grasias» → gracias, «kiero» → quiero) **solo para
comparar con las reglas** (saludo, despedida, «otra vez»). Nunca se muestra
ni se guarda. Si duda entre dos palabras, no corrige.

## Cómo agregar una entrada

1. Confirma que el dato está aprobado por el dueño y anota de dónde sale. Si
   no lo está, agrégalo como `por_confirmar`, con `respuesta_aprobada` vacía
   y `pregunta_dueno`.
2. Agrega la entrada al final de `entradas`, con un `id` nuevo y frases
   clave sin tildes. Incluye variantes y errores comunes («cuanto cobran»,
   «cobran x»).
3. Si el texto también debe salir por reglas en preguntas cortas, agrégalo
   igual en `faq_aprobada.json`, con el mismo `id`.
4. Corre `python manage.py test tests.guiones`. La prueba
   `test_textos_aprobados_iguales_a_la_fuente` revisa que el texto aprobado
   sea idéntico al de su fuente.

Para regenerar el archivo desde las fuentes se usó un script que copia los
textos literalmente; si cambias un texto aprobado en su fuente, cámbialo
igual aquí (la prueba avisa si difieren).

## Ejemplos

| El cliente escribe | Entrada que gana | Con modelo | Sin modelo |
|---|---|---|---|
| «Solo prestan sus servicios en Popaán?» | `cobertura_popayan` (aprobada) | El modelo responde con ese dato en DATOS_EMPRESA | El texto aprobado de cobertura |
| «trabajan en el campo?» | `cobertura_popayan` (aprobada) | Igual | El texto aprobado |
| «¿hasta qué hora atienden?» | `horario_atencion` (por confirmar) | El modelo dice que lo confirma el equipo; queda anotada (`sin_dato`) | Respaldo cálido, anotada |
| «¿son una empresa seria?» | `seriedad_empresa` (por confirmar) | Igual | Respaldo cálido, anotada |
| «cuanto cobran x una visita?» | `visita_costo` (aprobada) | Corta y clara: la responden las reglas | El texto aprobado |

## Entradas (76: 37 generales y 39 de servicios)

**Servicios (N25).** Las 39 entradas `srv_*` (tema `servicio`, todas aprobadas,
sin precios) no se listan aquí: su vista de revisión es
`docs/conocimiento_propuesto/servicios_borrador.md`. Se editan en
`servicios_borrador.json` y se cargan con
`python tests/diagnostico/cargar_servicios_borrador.py`, que reemplaza solo las
`srv_*`. Medición: `docs/diagnostico_conocimiento/H_carga_servicios_N25.md`.

**Generales** (la tabla puede no tener las últimas; la lista vigente es el JSON):

| id | tema | estado | fuente |
|---|---|---|---|
| `cobertura_popayan` | cobertura | aprobado | respuestas del dueño, 6-dic-2026 |
| `zona_rural` | cobertura | aprobado | respuestas del dueño, 6-dic-2026 |
| `cobertura_viaticos` | viaticos | aprobado | FAQ_BASE#cobertura_viaticos |
| `visita_costo` | visita | aprobado | respuestas del dueño, 6-dic-2026 |
| `visita_que_es` | visita | aprobado | faq_aprobada.json#visita_que_es |
| `horario_visita` | visita | aprobado | faq_aprobada.json#horario_visita |
| `presencia_visita` | visita | aprobado | respuestas del dueño, 6-dic-2026 |
| `como_cotizar` | proceso | aprobado | faq_aprobada.json#como_cotizar |
| `proceso_general` | proceso | aprobado | FAQ_BASE#proceso_general |
| `tiempo_cotizacion` | plazos | aprobado | respuestas del dueño, 6-dic-2026 |
| `servicios_ofrecidos` | servicios | aprobado | respuestas del dueño, 6-dic-2026 |
| `experiencia` | experiencia | aprobado | respuestas del dueño, 6-dic-2026 |
| `garantia` | garantia | aprobado | respuestas del dueño, 6-dic-2026 |
| `precio_fijo` | precio | aprobado | faq_aprobada.json#precio_fijo |
| `materiales` | materiales | aprobado | faq_aprobada.json#materiales |
| `contacto` | contacto | aprobado | faq_aprobada.json#contacto |
| `sin_compromiso` | proceso | aprobado | faq_aprobada.json#sin_compromiso |
| `contrato_obra` | proceso | aprobado | respuestas del dueño, 6-dic-2026 |
| `tamano_proyecto` | servicios | aprobado | faq_aprobada.json#tamano_proyecto |
| `cotizar_sin_visita` | visita | aprobado | respuestas del dueño, 6-dic-2026 |
| `trabajo_alturas` | seguridad | aprobado | FAQ_BASE#trabajo_alturas |
| `factores_precio` | precio | aprobado | FAQ_BASE#factores_precio |
| `fases_construccion` | construccion | aprobado | FAQ_BASE#fases_construccion |
| `sistemas_construccion` | construccion | aprobado | FAQ_BASE#sistemas_construccion |
| `obra_gris_vs_acabados` | construccion | aprobado | FAQ_BASE#obra_gris_vs_acabados |
| `requisitos_construccion` | construccion | aprobado | respuestas del dueño, 6-dic-2026 |
| `cielo_raso_materiales` | remodelacion | aprobado | FAQ_BASE#cielo_raso_materiales |
| `pisos_opciones` | remodelacion | aprobado | FAQ_BASE#pisos_opciones |
| `repello_vs_estuco` | remodelacion | aprobado | FAQ_BASE#repello_vs_estuco |
| `paniete_yeso` | glosario | aprobado | respuestas del dueño, 6-dic-2026 |
| `horario_atencion` | horario | aprobado | respuestas del dueño, 6-dic-2026 |
| `formas_pago` | pagos | aprobado | respuestas del dueño, 6-dic-2026 |
| `duracion_obra` | plazos | por_confirmar | respuestas del dueño, 6-dic-2026 |
| `seriedad_empresa` | confianza | por_confirmar | sin fuente: pregunta para el dueño |
| `valor_viaticos` | viaticos | por_confirmar | sin fuente: pregunta para el dueño |
| `fotos_obras` | experiencia | aprobado | respuestas del dueño, 6-dic-2026 |

## Bloque DATOS_EMPRESA

```json
"DATOS_EMPRESA": {
  "nota": "Datos aprobados de la empresa (úsalos para responder; si no alcanzan, dilo y ofrece anotar la pregunta; no inventes):",
  "datos": ["<texto aprobado 1>", "<texto aprobado 2>"]
}
```

- Va en **cada** llamada del nivel 3, justo antes de `mensaje_cliente`. Si
  nada coincide, `datos` va vacío y la nota le pide al modelo decirlo.
- N25, respuesta fija (`aprobada_fuerte`, sin modelo o como respaldo): una entrada de
  servicio solo la da a «¿hacen X?» o «¿qué incluye X?»; no a «¿qué es…?», «¿por qué…?»,
  «¿cómo hago…?», «¿A o B?», ni si dos servicios empatan (`servicio_responde_fijo`).
- N25: primero la respuesta corta de cada resultado (top 2); después, si el
  mensaje pide el «qué incluye», el detalle del **primer** resultado en lo que
  quede del tope (se recorta el detalle, nunca las cortas; si quedan menos de
  `MIN_TOKENS_DETALLE`, no va).
- Máximo unos 220 tokens (`MAX_TOKENS_DATOS`). Su costo entra solo en el
  estimador de la nube (`scripts/evaluar_modelo.py` usa el mismo
  `estado_para_modelo` y `armar_prompt`).
- Las instrucciones cortas (`instrucciones_modelo_corta.md`, 596 de 600
  tokens) **no** se tocaron.
- Guarda (4b): si la frase del modelo nombra un municipio o departamento que
  no está en el mensaje ni en los datos aprobados (`lugar_no_aprobado`), o
  promete una garantía que no está aprobada en el turno, o trae cifras o
  plazos no aprobados, se descarta. En ese caso el chat da el texto aprobado,
  si lo hay, o el respaldo cálido.

## Índice ChromaDB del RAG heredado (N21, 6-dic-2026)

**Quién lo consulta hoy.** Solo `adapter.get_response(...)` SIN `segura=True`
(`adapter._consultar_rag` → `chatbot_p8/src/rag_pipeline.py` → ChromaDB en
`chatbot_p8/data/chromadb`), y solo con `LLM_PROVEEDOR=local` (con `nube` o
`ninguno` responde `MENSAJE_NO_DISPONIBLE` sin abrir el índice). Eso pasa en
`router.py` con los botones **«Más información»** y **«¿Qué materiales
necesito?»** del árbol. Las preguntas escritas por el cliente van por la ruta
segura (`segura=True`, `duda_segura.py`), que no usa el índice; el modo
conductor tampoco lo usa. Al arrancar el servidor (`apps.py`, salvo
`CHATBOT_PRECARGAR=0`) el índice se carga en memoria, pero no se consulta si
el proveedor no es el local.

**Qué está desactualizado** (el índice no se regeneró desde N19):
- precios de pintura 8b y 8c (tercera ronda del dueño): el índice tiene los
  anteriores ($9.000 – $13.000 y $13.000 – $18.000 con materiales);
- mesones por mesón (cuarta ronda): el índice los tiene por m².
- Ojo: `Servicios_Remodelacion_P8_ACTUALIZADO.md` sigue diciendo ventanas y
  mesones «por m²» (el árbol toma la unidad del 04 desde N21); aunque se
  reindexe, ese documento seguirá diciéndolo hasta que se corrija.

**Reindexar** (con el entorno del chatbot; tarda unos minutos y carga el modelo
de embeddings; no llama a Ollama):

```powershell
cd chatbot_p8
..\venv\Scripts\python.exe scripts\indexar.py
```

Luego reiniciar el servidor (el índice se carga al arrancar).
