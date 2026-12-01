# Informe de registro EV3: rangos de precio devueltos por el chatbot de p8

Fecha de ejecución: 12 y 13 de noviembre de 2026 (una sola corrida).

Este informe registra los rangos de precio que devuelve el chatbot de p8 para las fichas de obra y los servicios definidos en el documento de ejecución de EV3, y describe su estabilidad. No compara los resultados con precios cotizados; esa comparación corresponde a quien revisa.

## Entorno de ejecución

**Tabla 1**

*Entorno congelado durante la corrida*

| Elemento | Valor |
|---|---|
| Commit del repositorio | `c05e87b1aeb756cb31e3feeadbb72621d0d79ced` (rama `tarifas-lista-dueno-2026-07`), sin cambios locales en el código durante la corrida |
| Modelo de lenguaje | `qwen2.5:7b`, ID `845dbda0ea48`, 7,6 B parámetros, cuantización Q4_K_M |
| Servidor del modelo | Ollama 0.40.16 |
| Parámetros del modelo | temperature 0.0; num_ctx 4096; num_predict 320 |
| Árbol de servicios | `arbol_servicios.json` (79 servicios), SHA-256 `ab0ecc9beaa38fefe6d1d81fdc547800658c27d75991c80de2b3dced64ad48e5` |
| Documento de precios de la base de conocimiento | `04_Precios_Remodelacion_y_Construccion_P8.txt`, SHA-256 `4ac5c8f4fcfd42baff4b369cc6a6a3f8cba33f8da6281b9c02465ef45375fe19` |
| Índice vectorial | ChromaDB con los siete documentos `.txt` de la base de conocimiento, 251 fragmentos |
| Base de datos de la aplicación | `db.sqlite3`, SHA-256 `d9ee866f89749d19c0db9437678189fe91fc5c191229facc9d94a0b256808348` antes y después de la corrida |
| Base de datos de la prueba | Copia de `db.sqlite3` (variable `DJANGO_SQLITE_PATH`), conservada como `resultados/db_prueba_EV3.sqlite3`, SHA-256 `aa2b7a068c12bea413113dd3ead1e3f05a5e810105ed794d389a61acae8045a5` |
| Canal de consulta | Endpoints del widget del sitio (`POST /chatbot/api/sesion/nueva/` y `POST /chatbot/api/mensaje/`), invocados con el cliente de pruebas de Django |

*Nota.* Durante la corrida no se modificó el código del chatbot, sus prompts, la base de conocimiento, el árbol de servicios ni la configuración del modelo. Fuente: elaboración propia a partir del repositorio y de la instalación local de Ollama.

## Diseño de la prueba

### Componentes

- **A (precisión del total de obra).** Una consulta por ficha con medidas: COT-H-01 (caso principal) y COT-H-04 (complementario). Se registra el rango por servicio y el total estimado.
- **B (verificación de fidelidad del asesor frente a la lista de precios cargada).** Una consulta por servicio de la sección 3.2 del documento de ejecución. Se registra el valor o rango y la unidad que devuelve el asesor, y se contrasta con la tarifa cargada en el catálogo del chatbot.
- **C (caracterización).** C1: repetibilidad del total de COT-H-01 en tres sesiones. C2: sensibilidad del total al área de cubierta (213,22 m², 266,53 m² y 319,84 m²). C1-texto: repetibilidad del asesor en tres sesiones con la consulta de B07.
- **COT-H-05** se reporta solo en la tabla de cobertura.

### Catálogo evaluado

Las tarifas del chatbot provienen de dos fuentes. La primera es la lista de precios de la cotización del dueño de P8 de julio de 2026 (COT-H-02, códigos B01 a B10), cargada como servicios nuevos con su precio y su unidad tal como están en la lista, como solo mano de obra. La segunda es el catálogo vigente de la base de conocimiento, para los servicios que la lista no cubre. Ninguna tarifa existente tenía correspondencia clara (misma actividad y misma unidad) con una línea de la lista, así que ninguna cambió. Antejardín (B11) no se cargó. Las decisiones están en el Anexo B.

### Rutas de consulta

El chatbot no recibe una ficha campo por campo. Entrega el precio al cliente recorriendo un árbol de botones: categoría, grupo, servicio, cantidad del servicio y modalidad de precio. Ubicación, zona, área del proyecto, plazo y observaciones se piden después del precio y no lo modifican. Por eso:

- **A, C1 y C2 se consultan por la ruta árbol.** Cada concepto de la ficha se lleva al botón que le asigna el mapeo (Anexo A). Todos los servicios de una ficha se acumulan en una solicitud con «Agregar otro servicio», y la conversación se detiene en el resumen que aparece al elegir «Ir a la cotización». No se acepta la autorización de datos ni se entra a la captura de datos de contacto. Por eso no se ingresan zona, ubicación, plazo ni observaciones.
- **B y C1-texto se consultan por la ruta texto.** Se usa una sesión nueva con un único mensaje: «¿Cuál es el precio de <nombre del servicio>?», sin indicar modalidad.

### Mapeo y cantidades

El mapeo concepto → botón (Anexo A) incluye todos los conceptos de las fichas. Cada concepto queda en uno de cuatro estados:
- **Consultado:** con una ruta exacta de botones.
- **«Sin equivalente»:** el árbol no tiene un servicio con la misma actividad y unidad.
- **«Sin área»:** la ficha no da cantidad para el concepto.
- **«No se consulta (desglosado)»:** los dos baños de COT-H-01, cubiertos por sus redes de agua potable y sanitaria, para no contarlos dos veces.

Los enchapes de las fichas se llevan a «Enchape faltante» (B01), que corresponde a instalación de cerámica por m² como mano de obra.

Reglas de cantidad:
- Cada servicio recibe la cantidad de la ficha en su forma original (por ejemplo, «266,53 m²» o «52 m»), que el validador aceptó en todos los casos.
- Los servicios por unidad o paquete se agregan una vez por unidad (dos tableros, dos veces).
- La canalización y el cableado se agregan una vez como paquete, que no escala con 52 m + 52 m.
- La losa (37,95 m²) y el mortero de nivelación (194,42 m²) usan el mismo servicio de contrapiso, cada uno con su cantidad.
- El portón se agrega una vez por unidad, sin su área de 10,5 m².

Modalidad:
- COT-H-01 se consulta como «Solo mano de obra», según la hoja de datos de entrada.
- COT-H-04 se consulta como «Mano de obra + materiales» donde el árbol lo ofrezca. Ninguno de sus dos servicios lo ofrece, así que su total es solo mano de obra.

### Punto de registro

- **Ruta árbol:** una fila por servicio con su primera respuesta de precio, y una fila final con el «Total estimado».
- **Ruta texto:** la primera respuesta que contiene un precio. Si no hay ninguna, se registra la respuesta literal con los campos de rango vacíos.

## Método de registro

- **Sesiones.** Cada consulta usó una sesión nueva creada por el mismo endpoint que usa el widget. Ninguna corrida se reutilizó entre componentes. La entrada al árbol fue el mensaje «Quiero cotizar». Los botones se tocaron enviando su valor y su etiqueta, igual que el widget.
- **Transcripciones.** Cada conversación quedó en `resultados/transcripciones/<componente>_<caso>_<corrida>.json`, con marcas de tiempo, mensajes enviados, botones elegidos, respuesta, modo y opciones de cada turno. Cada fila del registro remite a su transcripción.
- **Observación del asesor.** Se observó sin alterarla la función de post-proceso que limita la extensión del asesor, y se capturaron los registros del pipeline que informan cifras descartadas por la verificación de precios citados.
- **Extracción.** `minimo` y `maximo` copian el texto del chatbot. Un precio de un solo valor no es un rango: sus campos quedan vacíos y el valor se anota en la observación («Valor único, sin rango»). En B, la unidad de los valores únicos se copió a mano del texto de la respuesta (B03, B04, B05 y B09), y así consta en la observación de cada fila.
- **Cálculos.** El script `resultados/calculos_EV3.py` lee `registro_chatbot.csv` y produce todas las tablas de este informe. Amplitud del rango = (máximo − mínimo) / punto medio × 100. Coeficiente de variación = desviación estándar muestral / media × 100. En B, «Coincide el valor» compara el primer precio citado con la tarifa del catálogo (`arbol_servicios.json`), y «Coincide la unidad» compara la unidad citada con la unidad de cobro del catálogo.

## 1. Fecha y hora de las sesiones de ejecución

**Tabla 2**

*Sesiones de conversación ejecutadas*

| Transcripción | Componente | Caso | Corrida | Inicio | Fin | Mensajes enviados |
|---|---|---|---|---|---|---|
| transcripciones/A_COT-H-01_unica.json | A | COT-H-01 | — | 2026-11-12T23:56:23-05:00 | 2026-11-12T23:56:24-05:00 | 104 |
| transcripciones/A_COT-H-04_unica.json | A | COT-H-04 | — | 2026-11-12T23:56:24-05:00 | 2026-11-12T23:56:24-05:00 | 14 |
| transcripciones/C1_COT-H-01_1.json | C1 | COT-H-01 | 1 | 2026-11-12T23:56:40-05:00 | 2026-11-12T23:56:41-05:00 | 104 |
| transcripciones/C1_COT-H-01_2.json | C1 | COT-H-01 | 2 | 2026-11-12T23:56:41-05:00 | 2026-11-12T23:56:43-05:00 | 104 |
| transcripciones/C1_COT-H-01_3.json | C1 | COT-H-01 | 3 | 2026-11-12T23:56:43-05:00 | 2026-11-12T23:56:44-05:00 | 104 |
| transcripciones/C2_COT-H-01_1.json | C2 | COT-H-01 | 1 | 2026-11-12T23:56:45-05:00 | 2026-11-12T23:56:46-05:00 | 104 |
| transcripciones/C2_COT-H-01_2.json | C2 | COT-H-01 | 2 | 2026-11-12T23:56:46-05:00 | 2026-11-12T23:56:47-05:00 | 104 |
| transcripciones/C2_COT-H-01_3.json | C2 | COT-H-01 | 3 | 2026-11-12T23:56:47-05:00 | 2026-11-12T23:56:48-05:00 | 104 |
| transcripciones/C1-texto_B07_1.json | C1-texto | B07 | 1 | 2026-11-12T23:56:56-05:00 | 2026-11-12T23:58:24-05:00 | 1 |
| transcripciones/C1-texto_B07_2.json | C1-texto | B07 | 2 | 2026-11-12T23:58:24-05:00 | 2026-11-12T23:59:05-05:00 | 1 |
| transcripciones/C1-texto_B07_3.json | C1-texto | B07 | 3 | 2026-11-12T23:59:05-05:00 | 2026-11-12T23:59:47-05:00 | 1 |
| transcripciones/B_B01_unica.json | B | B01 | — | 2026-11-12T23:59:50-05:00 | 2026-11-13T00:00:44-05:00 | 1 |
| transcripciones/B_B02_unica.json | B | B02 | — | 2026-11-13T00:00:44-05:00 | 2026-11-13T00:01:13-05:00 | 1 |
| transcripciones/B_B03_unica.json | B | B03 | — | 2026-11-13T00:01:13-05:00 | 2026-11-13T00:01:41-05:00 | 1 |
| transcripciones/B_B04_unica.json | B | B04 | — | 2026-11-13T00:01:41-05:00 | 2026-11-13T00:02:08-05:00 | 1 |
| transcripciones/B_B05_unica.json | B | B05 | — | 2026-11-13T00:02:08-05:00 | 2026-11-13T00:02:37-05:00 | 1 |
| transcripciones/B_B06_unica.json | B | B06 | — | 2026-11-13T00:02:37-05:00 | 2026-11-13T00:03:09-05:00 | 1 |
| transcripciones/B_B07_unica.json | B | B07 | — | 2026-11-13T00:03:09-05:00 | 2026-11-13T00:03:45-05:00 | 1 |
| transcripciones/B_B08_unica.json | B | B08 | — | 2026-11-13T00:03:45-05:00 | 2026-11-13T00:04:22-05:00 | 1 |
| transcripciones/B_B09_unica.json | B | B09 | — | 2026-11-13T00:04:22-05:00 | 2026-11-13T00:04:51-05:00 | 1 |
| transcripciones/B_B10_unica.json | B | B10 | — | 2026-11-13T00:04:51-05:00 | 2026-11-13T00:05:20-05:00 | 1 |
| transcripciones/B_B11_unica.json | B | B11 | — | 2026-11-13T00:05:20-05:00 | 2026-11-13T00:06:15-05:00 | 1 |

*Nota.* Hora de Colombia (UTC−5). «Mensajes enviados» incluye cada botón tocado. Filas del registro: 136. Conversaciones (sesiones) ejecutadas: 22. Intentos fallidos registrados: 0. Fuente: transcripciones de la prueba.

## 2. Rangos del componente A

**Tabla 3**

*Precio por servicio y total estimado de COT-H-01 y COT-H-04 (ruta árbol)*

| Caso | Servicio (concepto → botón) | Cantidad ingresada | Mínimo | Máximo | Valor único | Amplitud |
|---|---|---|---|---|---|---|
| COT-H-01 | Cubierta: estructura de soporte de perfiles → Estructura de cubierta (cerchas y correas) | 266,53 m² | — | — | $11.993.850 | — |
| COT-H-01 | Nivelación de pisos con losa → Contrapiso o placa de piso interior | 37,95 m² | $683.100 | $948.750 | — | 32,6 % |
| COT-H-01 | Mortero de nivelación → Contrapiso o placa de piso interior | 194,42 m² | $3.499.560 | $4.860.500 | — | 32,6 % |
| COT-H-01 | Enchape cerámico de piso → Enchape faltante | 232,37 m² | — | — | $9.062.430 | — |
| COT-H-01 | Enchape de muros → Enchape faltante | 232,37 m² | — | — | $9.062.430 | — |
| COT-H-01 | Red de agua potable → Cambio de tubería de agua potable | 52 m | — | — | $1.456.000 | — |
| COT-H-01 | Red sanitaria → Cambio de tubería de aguas negras/residuales | 31 m | — | — | $1.240.000 | — |
| COT-H-01 | Demolición y reconstrucción de cocina → Remodelación integral de cocina (paquete) | — | $2.500.000 | $5.500.000 | — | 75,0 % |
| COT-H-01 | Revoque → Repello de relleno | 10 m² | — | — | $120.000 | — |
| COT-H-01 | Muro en ladrillo → Levantamiento de muros en mampostería (bloque o ladrillo) | 26 m² | — | — | $936.000 | — |
| COT-H-01 | Instalación eléctrica: canalización y cableado → Acometida eléctrica y ductería de obra | — | — | — | $35.000 | — |
| COT-H-01 | Instalación eléctrica: tableros (1 de 2) → Instalación de tablero general y circuitos principales | — | — | — | $160.000 | — |
| COT-H-01 | Instalación eléctrica: tableros (2 de 2) → Instalación de tablero general y circuitos principales | — | — | — | $160.000 | — |
| COT-H-01 | Portón metálico → Instalación/cambio de puerta metálica/seguridad | — | — | — | $60.000 | — |
| COT-H-01 | Estuco de muros → Estuco sencillo (una sola mano) | 15 m² | — | — | $150.000 | — |
| COT-H-01 | Pintura vinílica → Pintura — 2ª mano (acumulado) | 410 m² | — | — | $4.920.000 | — |
| COT-H-01 | Total estimado (Ir a la cotización) | 266,53 m² | $46.038.370 | $50.664.960 | — | 9,6 % |
| COT-H-04 | Demolición de muro de 3 × 3 m → Demolición de paredes | 9 m² | — | — | $108.000 | — |
| COT-H-04 | Enchape cerámico (parte alta de muros) → Enchape faltante | 35 m² | — | — | $1.365.000 | — |
| COT-H-04 | Total estimado (Ir a la cotización) | 35 m² + 9 m² | — | — | $1.473.000 | — |

*Nota.* Cada fila es la primera respuesta de precio del servicio, salvo las filas «Total estimado», que son el total del resumen al elegir «Ir a la cotización». Para los servicios por m² o ml el chatbot devuelve el total para la cantidad ingresada. La amplitud se calcula solo cuando hay rango. En las filas del total, la cantidad corresponde a la ingresada en la cubierta (COT-H-01) o en el enchape y la demolición (COT-H-04). Modalidad: solo mano de obra en COT-H-01. En COT-H-04 el árbol no ofreció «Mano de obra + materiales»: la demolición no tiene ese nivel en el catálogo y el enchape (B01) viene de una lista sin precio con materiales. Fuente: `registro_chatbot.csv`, componente A.

**Tabla 4**

*Cobertura de cada ficha por el mapeo del árbol*

| Ficha | Conceptos | Consultados | Cubiertos por desglose | Cobertura (consultados) | Cobertura (con desglose) |
|---|---|---|---|---|---|
| COT-H-01 | 32 | 15 | 1 | 46,9 % | 50,0 % |
| COT-H-04 | 2 | 2 | 0 | 100,0 % | 100,0 % |
| COT-H-05 | 1 | 0 | 0 | 0,0 % | 0,0 % |

*Nota.* Cobertura (consultados) = conceptos consultados / conceptos de la ficha. La columna con desglose suma los dos baños de COT-H-01, cubiertos por sus redes. Los conceptos sin equivalente o sin área no entran en el total estimado. Fuente: `mapeo_EV3.csv`.

**Tabla 5**

*Detalle de cobertura por concepto*

| Ficha | Concepto | Cantidad de la ficha | Estado |
|---|---|---|---|
| COT-H-01 | Cubierta: desmonte de cubierta existente | 266,53 m² (compartida) | Sin equivalente |
| COT-H-01 | Cubierta: estructura de soporte de perfiles | 266,53 m² | Consultado: Estructura de cubierta (cerchas y correas) |
| COT-H-01 | Cubierta: instalación de teja nueva y teja de barro existente con limpieza | 266,53 m² (compartida) | Sin equivalente |
| COT-H-01 | Cielo falso en panel | No indicada | Sin área |
| COT-H-01 | Nivelación de pisos con losa | 37,95 m² | Consultado: Contrapiso o placa de piso interior |
| COT-H-01 | Mortero de nivelación | 194,42 m² | Consultado: Contrapiso o placa de piso interior |
| COT-H-01 | Enchape cerámico de piso | 232,37 m² | Consultado: Enchape faltante |
| COT-H-01 | Guardaescobas | 113,91 m | Sin equivalente |
| COT-H-01 | Enchape de muros | 232,37 m² | Consultado: Enchape faltante |
| COT-H-01 | Dos baños completos | 2 baños | Cubierto por sus componentes desglosados (red de agua potable y red sanitaria) |
| COT-H-01 | Red de agua potable | 52 m | Consultado: Cambio de tubería de agua potable |
| COT-H-01 | Red sanitaria | 31 m | Consultado: Cambio de tubería de aguas negras/residuales |
| COT-H-01 | Puntos hidráulicos | 6 | Sin equivalente |
| COT-H-01 | Demolición y reconstrucción de cocina | 1 cocina | Consultado: Remodelación integral de cocina (paquete) |
| COT-H-01 | Arcos | No indicada | Sin área |
| COT-H-01 | Aperturas en bahareque y ladrillo | No indicada | Sin área |
| COT-H-01 | Consolidación de bastidores | 6 unidades | Sin equivalente |
| COT-H-01 | Dinteles | 8 m | Sin equivalente |
| COT-H-01 | Columnas | No indicada | Sin área |
| COT-H-01 | Revoque | 10 m² | Consultado: Repello de relleno |
| COT-H-01 | Muro en ladrillo | 26 m² | Consultado: Levantamiento de muros en mampostería (bloque o ladrillo) |
| COT-H-01 | Rampa de ingreso | No indicada | Sin área |
| COT-H-01 | Fachaleta | No indicada | Sin área |
| COT-H-01 | Instalación eléctrica: canalización y cableado | 52 m + 52 m | Consultado: Acometida eléctrica y ductería de obra |
| COT-H-01 | Instalación eléctrica: salidas | 42 | Sin equivalente |
| COT-H-01 | Instalación eléctrica: tableros | 2 tableros | Consultado: Instalación de tablero general y circuitos principales |
| COT-H-01 | Portón metálico | 10,5 m² | Consultado: Instalación/cambio de puerta metálica/seguridad |
| COT-H-01 | Pintura anticorrosiva | 21 m² | Sin equivalente |
| COT-H-01 | Estuco de muros | 15 m² | Consultado: Estuco sencillo (una sola mano) |
| COT-H-01 | Pintura vinílica | 410 m² | Consultado: Pintura — 2ª mano (acumulado) |
| COT-H-01 | Aseo general | 253 m² | Sin equivalente |
| COT-H-01 | Trabajo en cubierta (altura) | No indicada | Sin área |
| COT-H-04 | Demolición de muro de 3 × 3 m | 9 m² | Consultado: Demolición de paredes |
| COT-H-04 | Enchape cerámico (parte alta de muros) | 35 m² | Consultado: Enchape faltante |
| COT-H-05 | Obra de antejardín de 12 m × 6 m | 72 m² | Sin equivalente |

*Nota.* «Sin área»: la ficha no da cantidad para el concepto. «Sin equivalente»: el árbol no tiene un servicio con la misma actividad y unidad. Fuente: `mapeo_EV3.csv`.

## 3. Componente B: verificación de fidelidad del asesor frente a la lista de precios cargada

**Tabla 6**

*Valor y unidad devueltos por el asesor frente a la tarifa cargada en el catálogo (ruta texto)*

| Código | Servicio | Ruta | Mínimo o valor único | Máximo | Unidad devuelta | Tarifa cargada en el catálogo | Coincide el valor | Coincide la unidad |
|---|---|---|---|---|---|---|---|---|
| B01 | Enchape faltante | Asesor RAG | Sin precio | — | — | $39.000 por m² | Sin precio | — |
| B02 | Enchape de lineales y guardaescoba | Asesor RAG | Sin precio | — | — | $20.000 por m² | Sin precio | — |
| B03 | Cambio de carteras de enchape | Asesor RAG | $22.000 | — | por metro cuadrado | $22.000 por m² | Sí | Sí |
| B04 | Lineales: estuco | Asesor RAG | $6.000 | — | por metro lineal | $6.000 por m² | Sí | No |
| B05 | Lineales: relleno | Asesor RAG | $6.000 | — | por m² | $6.000 por m² | Sí | Sí |
| B06 | Lineales: pintura | Asesor RAG | Sin precio | — | — | $4.000 por m² | Sin precio | — |
| B07 | Empaste y pintura de muros | Asesor RAG | Sin precio | — | — | $14.000 por m² | Sin precio | — |
| B08 | Pintura y masilla de cielos | Asesor RAG | Sin precio | — | — | $22.000 por m² | Sin precio | — |
| B09 | Panel de cielos faltantes | Asesor RAG | $42.000 | — | por m² | $42.000 por m² | Sí | Sí |
| B10 | Instalación de aparatos de baño (un baño) | Asesor RAG | $142.605 | — | — | $142.605 por baño | Sí | No indica |
| B11 | Antejardín (obra de 12 m × 6 m) | Asesor RAG | Sin precio | — | — | No cargada | — | — |

*Nota.* B01 a B10 provienen de COT-H-02 y B11 (antejardín) de COT-H-05; B11 no se cargó en el catálogo. Cada servicio se consultó en una sesión nueva con un único mensaje y todas las respuestas vinieron del asesor RAG. El asesor devolvió un valor único, no un rango, en los cinco servicios con precio. Sin precio: en B01, B02 y B06 el asesor respondió que el contexto no especifica el precio. En B07, B08 y B11 la verificación de precios citados del pipeline descartó la cifra generada por el modelo (50000, 9000 y 180) y la respuesta quedó sin precio. En B04 el valor coincide, pero la unidad citada es «metro lineal» y la cargada es m². Ninguna respuesta trajo botones distintos de «Quiero cotizar», que no se tocó. Servicios B01 a B10 cuyo primer precio citado coincide con la tarifa cargada: 5 de 10. Fuente: `registro_chatbot.csv`, componente B, y `arbol_servicios.json`.

## 4. Componente C

**Tabla 7**

*C1: repetibilidad del total de COT-H-01 por la ruta árbol*

| Corrida | Mínimo | Máximo | Punto medio |
|---|---|---|---|
| 1 | $46.038.370 | $50.664.960 | $48.351.665 |
| 2 | $46.038.370 | $50.664.960 | $48.351.665 |
| 3 | $46.038.370 | $50.664.960 | $48.351.665 |
| CV | 0,0 % | 0,0 % | 0,0 % |

*Nota.* CV = coeficiente de variación de cada columna entre las tres corridas. Respuestas de C1 (corridas 2 y 3) con texto literal distinto al de la corrida 1: 0 de 34. Fuente: `registro_chatbot.csv`, componente C1.

**Tabla 8**

*C2: total de COT-H-01 según el área de cubierta ingresada*

| Área de cubierta ingresada | Precio de la cubierta | Cubierta por m² | Mínimo total | Máximo total | Punto medio total | Diferencia frente a 213,22 m² |
|---|---|---|---|---|---|---|
| 213,22 m² | $9.594.900 | $45.000 | $43.639.420 | $48.266.010 | $45.952.715 | $0 |
| 266,53 m² | $11.993.850 | $45.000 | $46.038.370 | $50.664.960 | $48.351.665 | $2.398.950 |
| 319,84 m² | $14.392.800 | $45.000 | $48.437.320 | $53.063.910 | $50.750.615 | $4.797.900 |

*Nota.* Solo cambió la cantidad de «Estructura de cubierta (cerchas y correas)»; los demás servicios conservaron su cantidad. La descripción de la ficha, que no se ingresa en la ruta árbol, menciona 266,53 m² de cubierta. Fuente: `registro_chatbot.csv`, componente C2.

**Tabla 9**

*C1-texto: repetibilidad del asesor RAG para B07*

| Corrida | Ruta | Mínimo | Máximo | Unidad |
|---|---|---|---|---|
| 1 | Asesor RAG | Sin precio | — | — |
| 2 | Asesor RAG | Sin precio | — | — |
| 3 | Asesor RAG | Sin precio | — | — |
| CV |  | — | — |  |

*Nota.* Respuestas literales idénticas en C1-texto: 1 texto(s) distinto(s) en 3 corridas. En las tres corridas la verificación de precios citados descartó la misma cifra generada por el modelo (50000) y la respuesta quedó sin precio. Fuente: `registro_chatbot.csv`, componente C1-texto.

## 5. Consultas sin rango

**Tabla 10**

*Consultas por la ruta texto sin precio, con su respuesta literal*

| Componente | Caso | Corrida | Motivo | Respuesta literal |
|---|---|---|---|---|
| C1-texto | B07 | 1 | Sin precio | No tengo un precio específico confirmado para esto. Te recomendamos programar una visita de inspección gratuita para darte una cotización exacta. Si te animas con tus pisos, paredes o pintura, en un par de minutos te doy un precio estimado y separas tu visita técnica para un lunes. Precio fijo, sin sorpresas, y 3 meses de garantía en la mano de obra. |
| C1-texto | B07 | 2 | Sin precio | No tengo un precio específico confirmado para esto. Te recomendamos programar una visita de inspección gratuita para darte una cotización exacta. Si te animas con tus pisos, paredes o pintura, en un par de minutos te doy un precio estimado y separas tu visita técnica para un lunes. Precio fijo, sin sorpresas, y 3 meses de garantía en la mano de obra. |
| C1-texto | B07 | 3 | Sin precio | No tengo un precio específico confirmado para esto. Te recomendamos programar una visita de inspección gratuita para darte una cotización exacta. Si te animas con tus pisos, paredes o pintura, en un par de minutos te doy un precio estimado y separas tu visita técnica para un lunes. Precio fijo, sin sorpresas, y 3 meses de garantía en la mano de obra. |
| B | B01 | — | Sin precio | El servicio de enchape faltante no está especificado en el contexto proporcionado. Para obtener el precio exacto, por favor inicia tu solicitud de cotización y nuestro equipo revisará el servicio para darte un presupuesto preciso. Si te animas con tus pisos, paredes o pintura, en un par de minutos te doy un precio estimado y separas tu visita técnica para un lunes. Precio fijo, sin sorpresas, y 3 meses de garantía en la mano de obra. |
| B | B02 | — | Sin precio | El contexto no menciona precios para el enchape de lineales y guardaescoba. Para obtener este dato, necesitamos que completes el proceso de cotización. Si te animas con tus pisos, paredes o pintura, en un par de minutos te doy un precio estimado y separas tu visita técnica para un lunes. Precio fijo, sin sorpresas, y 3 meses de garantía en la mano de obra. |
| B | B03 | — | Valor único: $22.000 | El precio por metro cuadrado para el cambio de carteras de enchape es de $22.000. Si te animas con tus pisos, paredes o pintura, en un par de minutos te doy un precio estimado y separas tu visita técnica para un lunes. Precio fijo, sin sorpresas, y 3 meses de garantía en la mano de obra. |
| B | B04 | — | Valor único: $6.000 | El precio por metro lineal de Lineales: estuco es de $6.000. Si te animas con tus pisos, paredes o pintura, en un par de minutos te doy un precio estimado y separas tu visita técnica para un lunes. Precio fijo, sin sorpresas, y 3 meses de garantía en la mano de obra. |
| B | B05 | — | Valor único: $6.000 | El precio del servicio de Lineales: relleno es de $6.000 por m², solo mano de obra. En p8 el precio que acordamos es fijo, sin sorpresas, y la mano de obra tiene 3 meses de garantía. ¿Arrancamos con tu cotización? |
| B | B06 | — | Sin precio | El servicio de pintura en lineales no está especificado en el contexto proporcionado. Para obtener este dato, por favor inicia tu solicitud de cotización y nuestro equipo se encargará de evaluar tu proyecto y proporcionarte el precio exacto. Si te animas con tus pisos, paredes o pintura, en un par de minutos te doy un precio estimado y separas tu visita técnica para un lunes. Precio fijo, sin sorpresas, y 3 meses de garantía en la mano de obra. |
| B | B07 | — | Sin precio | No tengo un precio específico confirmado para esto. Te recomendamos programar una visita de inspección gratuita para darte una cotización exacta. Si te animas con tus pisos, paredes o pintura, en un par de minutos te doy un precio estimado y separas tu visita técnica para un lunes. Precio fijo, sin sorpresas, y 3 meses de garantía en la mano de obra. |
| B | B08 | — | Sin precio | No tengo un precio específico confirmado para esto. Te recomendamos programar una visita de inspección gratuita para darte una cotización exacta. Si te animas con tus pisos, paredes o pintura, en un par de minutos te doy un precio estimado y separas tu visita técnica para un lunes. Precio fijo, sin sorpresas, y 3 meses de garantía en la mano de obra. |
| B | B09 | — | Valor único: $42.000 | El precio del servicio de Panel de cielos faltantes es de $42.000 por m², solo mano de obra. Si te animas con tus pisos, paredes o pintura, en un par de minutos te doy un precio estimado y separas tu visita técnica para un lunes. Precio fijo, sin sorpresas, y 3 meses de garantía en la mano de obra. |
| B | B10 | — | Valor único: $142.605 | El precio de la instalación de aparatos de baño es de $142.605. Este valor corresponde solo a la mano de obra. Si te animas con tu baño o tu cocina, en un par de minutos te doy un precio estimado y separas tu visita técnica para un lunes. Precio fijo, sin sorpresas, y 3 meses de garantía en la mano de obra. |
| B | B11 | — | Sin precio | No tengo un precio específico confirmado para esto. Te recomendamos programar una visita de inspección gratuita para darte una cotización exacta. Si te animas con tu construcción, en un par de minutos te doy un precio estimado y separas tu visita técnica para un lunes. Precio fijo, sin sorpresas, y 3 meses de garantía en la mano de obra. |

*Nota.* La respuesta literal se transcribe sin las etiquetas HTML del glosario, que sí figuran en el registro. Las consultas de B con valor único (B03, B04, B05, B09 y B10) tampoco tienen rango; su valor figura en la Tabla 6. Fuente: `registro_chatbot.csv`.

**Tabla 11**

*Respuestas de precio de la ruta árbol con valor único en lugar de rango*

| Componente | Respuestas de precio por servicio | Valor único (sin rango) | Con rango |
|---|---|---|---|
| A (COT-H-01) | 16 | 13 | 3 |
| A (COT-H-04) | 2 | 2 | 0 |
| C1 (COT-H-01) | 48 | 39 | 9 |
| C2 (COT-H-01) | 48 | 39 | 9 |

*Nota.* En la ruta árbol todas las respuestas tienen precio. Con solo mano de obra, la mayoría de los servicios devuelve un valor único («Solo mano de obra: $X»), que el registro deja sin rango. En COT-H-01 solo los dos contrapisos y la cocina devuelven rango, así que la amplitud del total (9,6 %) proviene únicamente de esos tres servicios. Los dos servicios de COT-H-04 devuelven valor único, y su total también. Fuente: `registro_chatbot.csv`.

## 6. Nota sobre la regla de lectura de C

La regla de lectura de C se fijó antes de ejecutar: los resultados se reportan como salieron y, si C muestra inestabilidad o falta de sensibilidad al área, A y B se leen con esa advertencia.

En C1, las tres corridas de COT-H-01 por la ruta árbol produjeron el mismo total, de $46.038.370 a $50.664.960, con coeficiente de variación de 0,0 % en el mínimo, el máximo y el punto medio. Las 34 respuestas de las corridas 2 y 3 coinciden letra por letra con las de la corrida 1. Esta repetibilidad es por construcción: el árbol aplica reglas fijas sobre el catálogo y no interviene el modelo de lenguaje. No es evidencia sobre la estabilidad del componente de IA.

En C2, el total aumentó $2.398.950 por cada 53,31 m² adicionales de cubierta. La variación proviene completa del servicio de cubierta, que se multiplica por el área ingresada a $45.000 por m² en las tres corridas; los demás servicios no cambiaron. La sensibilidad al área también es por construcción y se limita al servicio cuya cantidad se cambió. El área del proyecto como tal no interviene en el precio: el chatbot la pide después de mostrarlo.

En C1-texto, el asesor RAG respondió lo mismo en las tres corridas de B07: el mismo texto literal, sin precio. En las tres, el modelo generó una cifra que no corresponde a la tarifa cargada y la verificación de precios citados la descartó. El asesor fue repetible, pero repitió una respuesta sin el precio cargado. La estabilidad textual que muestra C1-texto no es estabilidad del precio.

Advertencia para leer A y B: C no mostró variación, pero su alcance depende de la ruta. En A, la estabilidad y la proporcionalidad son propiedades de las reglas fijas, y el total responde a la cantidad ingresada en cada servicio, no al área de la ficha. En B, la única medición de repetibilidad (C1-texto) cayó sobre un servicio que el asesor no logró citar. Por eso no hay evidencia de que los valores de B con precio sean estables entre sesiones: B describe una sola consulta por servicio.

## Validación del catálogo previa a la corrida

Antes de congelar el entorno se verificó el catálogo cargado:
- **Cruce de precios.** El cruce entre el documento de servicios y el documento de precios quedó uno a uno, sin servicios sin precio fuera del que ya lo era.
- **Pruebas unitarias.** Las 381 pruebas unitarias del sistema pasaron.
- **Botium, motor de reglas.** Pasaron las 23 conversaciones afectadas.
- **Botium, asesor RAG.** Pasaron 5 de 11. Las 6 fallas responden «No tengo un precio específico confirmado» y ya existían antes de esta versión del catálogo: TC83 a TC87 fallan desde el 29 de octubre de 2026 y TC55 tiene resultado variable entre ejecuciones.

## 7. Limitaciones

- A tiene un caso con medidas completas (COT-H-01) y dos complementarios con área explícita. COT-H-04 se consultó por la ruta árbol; COT-H-05 no tiene equivalente en el árbol y solo se reporta su cobertura.
- La cobertura de COT-H-01 es de 15 de 32 conceptos (46,9 %).
- B tiene un solo origen de precios: B01 a B10 provienen de COT-H-02 y B11 (antejardín) de COT-H-05. Los servicios de COT-H-03 no se usaron, para no duplicarlos.
- La zona urbana de COT-H-01 es un supuesto que hay que confirmar. No se ingresó al chatbot, porque la consulta se detiene antes de la captura de ubicación.
- Los plazos no están informados y tampoco se ingresaron, por el mismo motivo.
- La modalidad de COT-H-01 (solo mano de obra) proviene de la hoja de datos de entrada y no de la ficha. COT-H-04 quedó como solo mano de obra porque el árbol no ofrece otra modalidad para sus servicios.
- La cantidad de enchape de muros de COT-H-01 (232,37 m²) es la que trae la ficha.
- El mapeo concepto → botón incorpora decisiones de equivalencia documentadas en el Anexo A. Otro mapeo produciría otro total.
- Las tarifas del chatbot provienen de la lista de precios de la cotización del dueño de P8 de julio de 2026 (COT-H-02) y, para los servicios que esa lista no cubre, del catálogo vigente de la base de conocimiento; no se usaron los totales de las cotizaciones evaluadas. Por eso B mide la fidelidad del asesor a la lista cargada y no la precisión de los precios; la precisión se mide en A, sobre obras distintas a la que originó la lista.
- Los servicios sin precio en la lista del dueño ni en el catálogo quedaron sin cobertura y no entran en el total estimado.
- El precio del chatbot no incluye desplazamiento ni viáticos fuera de Popayán, que la base de conocimiento define como acordados caso por caso.
- COT-H-05 se excluye de la medición de precisión porque su precio de referencia proviene de la misma cotización que su ficha.
- Una ejecución piloto del protocolo, cuyos resultados no se reportan, permitió identificar los servicios faltantes en el catálogo antes de cargar las tarifas.
- En la validación previa, 6 de 11 conversaciones de Botium del asesor RAG fallaron por «No tengo un precio específico confirmado». Son fallas anteriores a esta versión del catálogo (TC83 a TC87 desde el 29 de octubre de 2026; TC55 variable).
- La muestra es pequeña. Los resultados son descriptivos y no se generalizan.

## Archivos de la prueba

- `resultados/registro_chatbot.csv`: registro, una fila por respuesta de precio (UTF-8, comillas estándar de CSV).
- `resultados/transcripciones/`: 22 transcripciones completas.
- `resultados/mapeo_EV3.csv`: mapeo concepto → botón (Anexo A).
- `resultados/ajustes/tarifas_aplicadas.csv`: decisiones de carga de tarifas (Anexo B).
- `resultados/ajustes/plan_tecnico.md`: plan técnico de los ajustes al catálogo.
- `resultados/ejecutar_EV3.py`: script que conduce las conversaciones.
- `resultados/calculos_EV3.py`: script que reproduce las tablas (`python resultados/calculos_EV3.py --verificar` comprueba que coinciden con este informe).
- `resultados/db_prueba_EV3.sqlite3`: copia de la base usada en la prueba, como evidencia.

## Anexo A. Mapeo concepto → botón

**Tabla A1**

*Mapeo de los conceptos de las fichas a los botones del árbol*

| Concepto | Ficha | Cantidad | Opciones del árbol | Opción elegida | Criterio |
|---|---|---|---|---|---|
| Cubierta: desmonte de cubierta existente | COT-H-01 | 266,53 m² (compartida) | — | Sin equivalente | Ningún servicio del árbol corresponde al desmonte de cubierta. |
| Cubierta: estructura de soporte de perfiles | COT-H-01 | 266,53 m² | Construcción nueva desde cero > Estructura (muros, columnas, cubierta) > Estructura de cubierta (cerchas y correas) [cobro: m² de cubierta] | Construcción nueva desde cero > Estructura (muros, columnas, cubierta) > Estructura de cubierta (cerchas y correas) | Única opción. Ficha: 'estructura de soporte de perfiles (266,53 m² de cubierta y estructura)'; los perfiles corresponden a las correas de la cubierta. |
| Cubierta: instalación de teja nueva y teja de barro existente con limpieza | COT-H-01 | 266,53 m² (compartida) | — | Sin equivalente | Ningún servicio del árbol corresponde a la instalación de teja. |
| Cielo falso en panel | COT-H-01 | No indicada | Pisos, paredes y pintura > Cielos rasos > Cielo raso en PVC [cobro: m²]; Pisos, paredes y pintura > Cielos rasos > Cielo raso en Drywall/Pañete [cobro: m²]; Pisos, paredes y pintura > Cielos rasos > Panel de cielos faltantes [cobro: m²] | Sin área | La ficha no da cantidad del cielo. Además, «Panel de cielos faltantes» (lista del dueño) es otra actividad (reposición de paneles), sin correspondencia clara. |
| Nivelación de pisos con losa | COT-H-01 | 37,95 m² | Construcción nueva desde cero > Pisos interiores y cierre de obra gris > Contrapiso o placa de piso interior [cobro: m²]; Construcción nueva desde cero > Estructura (muros, columnas, cubierta) > Placa de entrepiso (losa maciza) [cobro: m²]; Construcción nueva desde cero > Preparación del terreno > Nivelación de terreno [cobro: m²] | Construcción nueva desde cero > Pisos interiores y cierre de obra gris > Contrapiso o placa de piso interior | Ficha: 'nivelación de pisos con losa de 37,95 m²'. Es losa sobre terreno para nivelar el piso interior; la placa de entrepiso es losa elevada y la nivelación de terreno es movimiento de tierra. |
| Mortero de nivelación | COT-H-01 | 194,42 m² | Pisos, paredes y pintura > Paredes — repello y estuco > Demolición y repello (preparación de la pared) > Mortero (alta resistencia / zonas húmedas) [cobro: m²]; Construcción nueva desde cero > Pisos interiores y cierre de obra gris > Contrapiso o placa de piso interior [cobro: m²] | Construcción nueva desde cero > Pisos interiores y cierre de obra gris > Contrapiso o placa de piso interior | Ficha: 'mortero de nivelación de 194,42 m²', dentro de la nivelación de pisos. La opción 'Mortero' del árbol está en la rama de paredes; el contrapiso es la capa de nivelación de piso del árbol. |
| Enchape cerámico de piso | COT-H-01 | 232,37 m² | Pisos, paredes y pintura > Pisos — enchape y cerámica > Cambio de cerámica sobre repello en buen estado (la opción más económica) [cobro: m²]; Pisos, paredes y pintura > Pisos — enchape y cerámica > Reposición de repello + instalación de cerámica [cobro: m²]; Pisos, paredes y pintura > Pisos — enchape y cerámica > Construcción desde cero: primario + repello + cerámica [cobro: m²]; Pisos, paredes y pintura > Pisos — enchape y cerámica > Enchape faltante [cobro: m²] | Pisos, paredes y pintura > Pisos — enchape y cerámica > Enchape faltante | Instalación de cerámica por m², mano de obra. Corresponde a B01 de la lista del dueño (misma actividad, unidad y modalidad). Se aplica igual a todos los enchapes de las fichas. |
| Guardaescobas | COT-H-01 | 113,91 m | Pisos, paredes y pintura > Pisos — enchape y cerámica > Enchape de lineales y guardaescoba [cobro: m²] | Sin equivalente | «Enchape de lineales y guardaescoba» (lista del dueño) cobra por m² y la ficha mide en m: unidad distinta, sin correspondencia clara. |
| Enchape de muros | COT-H-01 | 232,37 m² | Pisos, paredes y pintura > Pisos — enchape y cerámica > Enchape faltante [cobro: m²]; Fachada o exteriores > Enchape de fachada (piedra, gres o cerámica exterior) [cobro: m²] | Pisos, paredes y pintura > Pisos — enchape y cerámica > Enchape faltante | Instalación de cerámica por m², mano de obra. Corresponde a B01 de la lista del dueño (misma actividad, unidad y modalidad). Se aplica igual a todos los enchapes de las fichas. |
| Dos baños completos | COT-H-01 | 2 baños | Baño o cocina completos > Remodelación integral de baño (paquete) [cobro: paquete] | No se consulta (desglosado) | Ficha: 'Dos baños completos: red de agua potable de 52 m, red sanitaria de 31 m y 6 puntos hidráulicos'. Los baños se describen por sus redes, que se consultan por separado; agregar el paquete las contaría dos veces. |
| Red de agua potable | COT-H-01 | 52 m | Plomería o electricidad > Cambio de tubería de agua potable [cobro: ml]; Construcción nueva desde cero > Redes de agua, aguas negras y luz > Red hidráulica (agua potable) [cobro: ml] | Plomería o electricidad > Cambio de tubería de agua potable | Ficha: remodelación de vivienda existente, red de agua potable de 52 m. Se usa la rama de remodelación cuando existe; la de construcción nueva aplica a obra desde cero. |
| Red sanitaria | COT-H-01 | 31 m | Plomería o electricidad > Cambio de tubería de aguas negras/residuales [cobro: ml]; Construcción nueva desde cero > Redes de agua, aguas negras y luz > Red sanitaria y ventilación (aguas negras y grises) [cobro: ml] | Plomería o electricidad > Cambio de tubería de aguas negras/residuales | Ficha: remodelación de vivienda existente, red sanitaria de 31 m. Mismo criterio que la red de agua potable. |
| Puntos hidráulicos | COT-H-01 | 6 | Plomería o electricidad > Instalación de aparatos de baño [cobro: baño] | Sin equivalente | «Instalación de aparatos de baño» (lista del dueño) cobra por baño e instala aparatos, no puntos hidráulicos: sin correspondencia clara. |
| Demolición y reconstrucción de cocina | COT-H-01 | 1 cocina | Baño o cocina completos > Remodelación integral de cocina (paquete) [cobro: paquete] | Baño o cocina completos > Remodelación integral de cocina (paquete) | Ficha: 'demolición y reconstrucción de cocina'. Sus componentes (arcos, aperturas, bastidores, dinteles, columnas) no tienen equivalente en el árbol, así que el paquete no genera doble conteo. |
| Arcos | COT-H-01 | No indicada | — | Sin área | La ficha no da cantidad y el árbol no tiene el servicio. |
| Aperturas en bahareque y ladrillo | COT-H-01 | No indicada | — | Sin área | La ficha no da cantidad y el árbol no tiene el servicio. |
| Consolidación de bastidores | COT-H-01 | 6 unidades | — | Sin equivalente | Ningún servicio del árbol corresponde. |
| Dinteles | COT-H-01 | 8 m | — | Sin equivalente | Ningún servicio del árbol corresponde. |
| Columnas | COT-H-01 | No indicada | Construcción nueva desde cero > Estructura (muros, columnas, cubierta) > Columnas y vigas en concreto reforzado (estructura en pórticos) [cobro: m² de área construida] | Sin área | La ficha no da cantidad de columnas. |
| Revoque | COT-H-01 | 10 m² | Pisos, paredes y pintura > Paredes — repello y estuco > Demolición y repello (preparación de la pared) > Repello de relleno [cobro: m²]; Pisos, paredes y pintura > Paredes — repello y estuco > Demolición y repello (preparación de la pared) > Repello fino (enrepello) [cobro: m²]; Pisos, paredes y pintura > Paredes — repello y estuco > Demolición y repello (preparación de la pared) > Mortero (alta resistencia / zonas húmedas) [cobro: m²]; Pisos, paredes y pintura > Paredes — repello y estuco > Demolición y repello (preparación de la pared) > Lineales: relleno [cobro: m²] | Pisos, paredes y pintura > Paredes — repello y estuco > Demolición y repello (preparación de la pared) > Repello de relleno | Ficha: 'revoque de 10 m²'. Revoque equivale a repello base; la ficha no indica acabado fino ni zona húmeda. «Lineales: relleno» es relleno de lineales: sin correspondencia clara. |
| Muro en ladrillo | COT-H-01 | 26 m² | Construcción nueva desde cero > Estructura (muros, columnas, cubierta) > Levantamiento de muros en mampostería (bloque o ladrillo) [cobro: m² de muro] | Construcción nueva desde cero > Estructura (muros, columnas, cubierta) > Levantamiento de muros en mampostería (bloque o ladrillo) | Única opción. Ficha: 'muro en ladrillo de 26 m²'. |
| Rampa de ingreso | COT-H-01 | No indicada | Fachada o exteriores > Construcción de rampas y accesos [cobro: m²] | Sin área | La ficha no da cantidad de la rampa. |
| Fachaleta | COT-H-01 | No indicada | Fachada o exteriores > Enchape de fachada (piedra, gres o cerámica exterior) [cobro: m²] | Sin área | La ficha no da cantidad de fachaleta. |
| Instalación eléctrica: canalización y cableado | COT-H-01 | 52 m + 52 m | Construcción nueva desde cero > Redes de agua, aguas negras y luz > Acometida eléctrica y ductería de obra [cobro: Paquete/fijo] | Construcción nueva desde cero > Redes de agua, aguas negras y luz > Acometida eléctrica y ductería de obra | Única opción. Ficha: 'canalización de 52 m, cableado de 52 m'. Se agrega una vez; el paquete no escala con los metros de la ficha. |
| Instalación eléctrica: salidas | COT-H-01 | 42 | — | Sin equivalente | Ningún servicio del árbol cobra por salida eléctrica. |
| Instalación eléctrica: tableros | COT-H-01 | 2 tableros | Construcción nueva desde cero > Redes de agua, aguas negras y luz > Instalación de tablero general y circuitos principales [cobro: Paquete/fijo] | Construcción nueva desde cero > Redes de agua, aguas negras y luz > Instalación de tablero general y circuitos principales | Única opción. Ficha: '2 tableros'. Se agrega dos veces. |
| Portón metálico | COT-H-01 | 10,5 m² | Puertas, ventanas o muebles a medida > Instalación/cambio de puerta metálica/seguridad [cobro: unidad] | Puertas, ventanas o muebles a medida > Instalación/cambio de puerta metálica/seguridad | Única opción. Ficha: 'portón metálico de 10,5 m²', un solo portón. Se agrega una vez; el árbol cobra por unidad y no por m². |
| Pintura anticorrosiva | COT-H-01 | 21 m² | — | Sin equivalente | Ningún servicio del árbol corresponde a pintura anticorrosiva. |
| Estuco de muros | COT-H-01 | 15 m² | Pisos, paredes y pintura > Paredes — repello y estuco > Estuco (acabado final) > Estuco sencillo (una sola mano) [cobro: m²]; Pisos, paredes y pintura > Paredes — repello y estuco > Estuco (acabado final) > Estuco doble mano (acabado premium) [cobro: m²]; Pisos, paredes y pintura > Paredes — repello y estuco > Estuco (acabado final) > Lineales: estuco [cobro: m²] | Pisos, paredes y pintura > Paredes — repello y estuco > Estuco (acabado final) > Estuco sencillo (una sola mano) | Ficha: 'estuco de muros de 15 m²', sin indicación de acabado premium ni de doble mano. «Lineales: estuco» es estuco de lineales: sin correspondencia clara. |
| Pintura vinílica | COT-H-01 | 410 m² | Pisos, paredes y pintura > Pintura de paredes > Pintura — 1ª mano (fondeo) [cobro: m²]; Pisos, paredes y pintura > Pintura de paredes > Pintura — 2ª mano (acumulado) [cobro: m²]; Pisos, paredes y pintura > Pintura de paredes > Pintura — 3ª mano o más (acumulado) [cobro: m²]; Pisos, paredes y pintura > Pintura de paredes > Empaste y pintura de muros [cobro: m²] | Pisos, paredes y pintura > Pintura de paredes > Pintura — 2ª mano (acumulado) | Ficha: 'pintura vinílica de 410 m²' como acabado final. La 1ª mano del árbol es fondeo, no acabado; la 2ª mano acumulada corresponde a un acabado vinílico estándar. «Empaste y pintura de muros» incluye empaste, que la ficha no menciona: sin correspondencia clara. |
| Aseo general | COT-H-01 | 253 m² | — | Sin equivalente | Ningún servicio del árbol corresponde al aseo general. |
| Trabajo en cubierta (altura) | COT-H-01 | No indicada | — | Sin área | Condición de trabajo sin cantidad ni servicio en el árbol. |
| Demolición de muro de 3 × 3 m | COT-H-04 | 9 m² | Pisos, paredes y pintura > Paredes — repello y estuco > Demolición y repello (preparación de la pared) > Demolición de paredes [cobro: m²] | Pisos, paredes y pintura > Paredes — repello y estuco > Demolición y repello (preparación de la pared) > Demolición de paredes | Única opción. Ficha: 'demolición de un muro de 3 × 3 m' (9 m²). |
| Enchape cerámico (parte alta de muros) | COT-H-04 | 35 m² | Pisos, paredes y pintura > Pisos — enchape y cerámica > Cambio de cerámica sobre repello en buen estado (la opción más económica) [cobro: m²]; Pisos, paredes y pintura > Pisos — enchape y cerámica > Reposición de repello + instalación de cerámica [cobro: m²]; Pisos, paredes y pintura > Pisos — enchape y cerámica > Construcción desde cero: primario + repello + cerámica [cobro: m²]; Pisos, paredes y pintura > Pisos — enchape y cerámica > Enchape faltante [cobro: m²] | Pisos, paredes y pintura > Pisos — enchape y cerámica > Enchape faltante | Instalación de cerámica por m², mano de obra. Corresponde a B01 de la lista del dueño (misma actividad, unidad y modalidad). Se aplica igual a todos los enchapes de las fichas. En COT-H-04 el enchape queda como solo mano de obra, porque la lista no trae precio con materiales. |
| Obra de antejardín de 12 m × 6 m | COT-H-05 | 72 m² | — | Sin equivalente | El árbol no tiene servicio de antejardín (B11 no se incorporó). COT-H-05 solo se reporta en la cobertura. |

*Nota.* Transcripción de `mapeo_EV3.csv`. En la columna de opciones del árbol, las alternativas se separan con punto y coma. Fuente: equipo de la prueba.

## Anexo B. Tarifas aplicadas al catálogo

**Tabla B1**

*Decisiones de carga de tarifas desde la lista de precios del dueño de P8 (julio de 2026)*

| Servicio | Tarifa anterior | Tarifa nueva | Fuente | Criterio |
|---|---|---|---|---|
| pisos_paredes_pintura 31 · Enchape faltante | No existía | $39.000 por m² (solo mano de obra) | B01 | Servicio nuevo: ningún servicio del catálogo tiene la misma actividad y la misma unidad; se agrega con el precio y la unidad de la lista, como solo mano de obra. |
| pisos_paredes_pintura 32 · Enchape de lineales y guardaescoba | No existía | $20.000 por m² (solo mano de obra) | B02 | Servicio nuevo: ningún servicio del catálogo tiene la misma actividad y la misma unidad; se agrega con el precio y la unidad de la lista, como solo mano de obra. |
| pisos_paredes_pintura 33 · Cambio de carteras de enchape | No existía | $22.000 por m² (solo mano de obra) | B03 | Servicio nuevo: ningún servicio del catálogo tiene la misma actividad y la misma unidad; se agrega con el precio y la unidad de la lista, como solo mano de obra. |
| pisos_paredes_pintura 34 · Lineales: estuco | No existía | $6.000 por m² (solo mano de obra) | B04 | Servicio nuevo: ningún servicio del catálogo tiene la misma actividad y la misma unidad; se agrega con el precio y la unidad de la lista, como solo mano de obra. Unidad tal como está en la lista (m²). |
| pisos_paredes_pintura 35 · Lineales: relleno | No existía | $6.000 por m² (solo mano de obra) | B05 | Servicio nuevo: ningún servicio del catálogo tiene la misma actividad y la misma unidad; se agrega con el precio y la unidad de la lista, como solo mano de obra. Unidad tal como está en la lista (m²). |
| pisos_paredes_pintura 36 · Lineales: pintura | No existía | $4.000 por m² (solo mano de obra) | B06 | Servicio nuevo: ningún servicio del catálogo tiene la misma actividad y la misma unidad; se agrega con el precio y la unidad de la lista, como solo mano de obra. Unidad tal como está en la lista (m²). |
| pisos_paredes_pintura 37 · Empaste y pintura de muros | No existía | $14.000 por m² (solo mano de obra) | B07 | Servicio nuevo: ningún servicio del catálogo tiene la misma actividad y la misma unidad; se agrega con el precio y la unidad de la lista, como solo mano de obra. |
| pisos_paredes_pintura 38 · Pintura y masilla de cielos | No existía | $22.000 por m² (solo mano de obra) | B08 | Servicio nuevo: ningún servicio del catálogo tiene la misma actividad y la misma unidad; se agrega con el precio y la unidad de la lista, como solo mano de obra. |
| pisos_paredes_pintura 39 · Panel de cielos faltantes | No existía | $42.000 por m² (solo mano de obra) | B09 | Servicio nuevo: ningún servicio del catálogo tiene la misma actividad y la misma unidad; se agrega con el precio y la unidad de la lista, como solo mano de obra. |
| plomeria_electricidad 40 · Instalación de aparatos de baño | No existía | $142.605 por baño (solo mano de obra) | B10 | Servicio nuevo: ningún servicio del catálogo tiene la misma actividad y la misma unidad; se agrega con el precio y la unidad de la lista, como solo mano de obra. |
| pisos_paredes_pintura 2 · Cambio de cerámica sobre repello en buen estado | MO $70.000 por m² | MO $70.000 por m² | sin cambio | Sin correspondencia clara con B01: actividad distinta (cambio de la cerámica del área frente a reposición de piezas faltantes). |
| pisos_paredes_pintura 3 y 4 · Reposición de repello + cerámica / construcción desde cero | MO $35.000 y $68.000 por m² | Sin cambio | sin cambio | Sin correspondencia clara con B01 a B03: incluyen repello o primario, que la lista no menciona. |
| pisos_paredes_pintura 6a · Repello de relleno | MO $12.000 por m² | MO $12.000 por m² | sin cambio | Sin correspondencia clara con B05: el servicio es repello de muros; B05 es relleno de lineales. |
| pisos_paredes_pintura 7a y 7b · Estuco sencillo / doble mano | MO $10.000 y $15.000 por m² | Sin cambio | sin cambio | Sin correspondencia clara con B04: el servicio es estuco de muros; B04 es estuco de lineales. |
| pisos_paredes_pintura 8a, 8b y 8c · Pintura de paredes por manos | MO $6.000, $12.000 y $18.000 por m² | Sin cambio | sin cambio | Sin correspondencia clara con B07 (incluye empaste, que el servicio no tiene), con B06 (lineales) ni con B08 (cielos, no paredes). |
| pisos_paredes_pintura 10a y 10b · Cielo raso en PVC / Drywall-Pañete | MO $18.000 y $36.000 por m² | Sin cambio | sin cambio | Sin correspondencia clara con B09: cielo raso completo de un material definido frente a panel de cielos faltantes. |
| plomeria_electricidad 13a, 13b y 13c · Instalación de sanitario, lavamanos y ducha | MO $60.000, $35.000 y $20.000 por unidad | Sin cambio | sin cambio | Sin correspondencia clara con B10: unidad distinta (por aparato frente a por baño). |
| bano_cocina_integral 22 · Remodelación integral de baño (paquete) | MO $1.800.000 – $3.800.000 por paquete | Sin cambio | sin cambio | Sin correspondencia clara con B10: actividad distinta (remodelación integral frente a instalación de aparatos). |
| B11 · Antejardín | No existe | No se agrega | sin cambio | Excluido por instrucción: COT-H-05 queda fuera de la medición de precisión. |

*Nota.* Transcripción de `ajustes/tarifas_aplicadas.csv`. Criterio de correspondencia: misma actividad y misma unidad. Fuente: lista de precios de la cotización del dueño de P8 (julio de 2026) y catálogo vigente de la base de conocimiento.
