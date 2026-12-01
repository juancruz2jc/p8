# Informe de registro EV3: rangos de precio devueltos por el chatbot de p8

Fecha de ejecución: 12 de noviembre de 2026.

Este informe registra los rangos de precio que devuelve el chatbot de p8 para las fichas y servicios definidos en el documento de ejecución de EV3 y describe su estabilidad. No compara los resultados con precios cotizados; esa comparación corresponde a quien revisa.

## Entorno de ejecución

**Tabla 1**

*Entorno congelado durante la prueba*

| Elemento | Valor |
|---|---|
| Commit del repositorio | `14dbf3a0cc13722452babc8e81d32373b21ef21e` (8 de noviembre de 2026) |
| Modelo de lenguaje | `qwen2.5:7b`, ID `845dbda0ea48`, 7,6 B parámetros, cuantización Q4_K_M |
| Servidor del modelo | Ollama 0.40.16 |
| Parámetros del modelo | temperature 0.0; num_ctx 4096; num_predict 320 |
| Árbol de servicios | `arbol_servicios.json`, SHA-256 `eacc7bb64f326b526516a9597bdb6e69c4cc507fe539f4539c35f4a30a91fe4d` |
| Base de datos de la aplicación | `db.sqlite3`, SHA-256 `d9ee866f89749d19c0db9437678189fe91fc5c191229facc9d94a0b256808348` antes y después de la prueba |
| Base de datos de la prueba | Copia de `db.sqlite3`; al final se conserva como `resultados/db_prueba_EV3.sqlite3`, SHA-256 `d6bb45fbcb1ea980cf6fcce3d8d5c26d1801bb8011dba00ff3eb065ce7833e67` (después de la corrida de corrección de COT-H-04) |
| Canal de consulta | Endpoints del widget del sitio (`POST /chatbot/api/sesion/nueva/` y `POST /chatbot/api/mensaje/`), invocados con el cliente de pruebas de Django sobre la copia de la base |

*Nota.* Durante la prueba no se modificó el código del chatbot, sus prompts, la base de conocimiento, `arbol_servicios.json` ni la configuración del modelo. Fuente: elaboración propia a partir del repositorio y de la instalación local de Ollama.

Hubo un intento anterior de ejecución, interrumpido por un corte de energía; se descartó completo y se archivó sin uso en `resultados/_intento_previo/`. La base de la aplicación se restauró desde su respaldo antes de esta ejecución (las únicas filas nuevas eran tres sesiones de prueba de ese intento) y su hash se verificó.

## Enmienda al diseño, fijada antes de la ejecución

El documento de ejecución supone que el chatbot recibe una ficha campo por campo y devuelve un rango total. La revisión del flujo real mostró que el chatbot no tiene ese formulario. El precio se obtiene recorriendo un árbol de botones (categoría, grupo, servicio, cantidad del servicio y modalidad de precio). Ubicación, zona, área del proyecto, plazo y observaciones se piden después del precio y no lo modifican. Por eso, antes de la ejecución válida se fijó la siguiente enmienda:

1. **Rutas.** A y C se ejecutan por la ruta árbol, porque es el mecanismo que entrega el precio al cliente. B se ejecuta por la ruta texto, con una sola pregunta por sesión: «¿Cuál es el precio de <nombre del servicio>?», sin indicar modalidad. COT-H-05 no tiene equivalente en el árbol; se registra en la tabla de cobertura y se ejecuta además por la ruta texto como componente «A-texto», con un mensaje por campo en el orden de la ficha y «Remodelación» como tipo de proyecto.
2. **Mapeo concepto → botón.** El equipo lo elaboró antes de ejecutar (archivo `mapeo_EV3.csv`, Anexo A). La columna *criterio* indica de dónde sale cada elección. «Sin equivalente» se registra como faltante de cobertura. «No se consulta (desglosado)» (los dos baños) no es un faltante: queda cubierto por sus componentes desglosados (red de agua potable y red sanitaria), para no contarlo dos veces. Los conceptos de la ficha que no están en el mapeo se registran en la cobertura como «sin área» (la ficha no da cantidad propia para el concepto) o «sin equivalente» (la ficha da cantidad, pero el mapeo no asigna botón).
3. **Cantidades.** Cada servicio recibe la cantidad de la ficha en un formato que acepta el validador. Todas las cantidades se aceptaron en su forma original (por ejemplo, «266,53 m²» o «52 m»). Los servicios por unidad o paquete se agregan una vez por unidad (dos tableros, dos veces). La canalización y el cableado se agregan una vez como paquete, que no escala con 52 m + 52 m. La losa (37,95 m²) y el mortero de nivelación (194,42 m²) usan el mismo servicio de contrapiso, agregado dos veces, cada una con su cantidad. El portón se agrega una vez, sin su área de 10,5 m², porque el servicio se cobra por unidad.
4. **Modalidad.** «Solo mano de obra» en COT-H-01, según la hoja de datos de entrada, cuya tabla de cantidades original se titula como solo mano de obra. «Mano de obra + materiales» en COT-H-04, según la ficha.
5. **Punto de registro.** En la ruta árbol se registra una fila por servicio con su primera respuesta de precio y una fila final con el «Total estimado» que aparece al elegir «Ir a la cotización». La conversación se detiene ahí, sin aceptar la autorización de datos y sin entrar a la captura de datos de contacto. Por eso no se ingresaron zona, ubicación, plazo ni observaciones, que no cambian el precio. En la ruta texto se registra la primera respuesta que contiene un precio. Si no aparece ninguna, se registra la última respuesta con los campos de rango vacíos.
6. **Componente C.** C1: tres corridas de COT-H-01 por la ruta árbol, con el mismo mapeo de A, en sesiones distintas. C2: tres corridas de COT-H-01 por la ruta árbol, cambiando solo la cantidad de «Estructura de cubierta (cerchas y correas)» a 213,22 m², 266,53 m² y 319,84 m². C1-texto: tres corridas de B07 por la ruta texto, para medir la repetibilidad del asesor RAG.
7. **Orden.** A, A-texto, C1, C2, C1-texto y B, de una consulta a la vez. COT-H-04 se ejecutó al final, por la corrección descrita más abajo.

### Corrección posterior a la ejecución principal

La primera versión del mapeo omitió la demolición del muro de 3 × 3 m (9 m²) de COT-H-04. La plantilla de mapeo solo listaba los conceptos ambiguos, y la demolición no lo es: tiene un equivalente único en el árbol («Demolición de paredes», cobro por m²). En la ejecución principal, COT-H-04 quedó sin consulta por la ruta árbol, porque su único concepto mapeado, el enchape, no tiene equivalente. Después de revisar los resultados se agregó al mapeo la fila de la demolición, con su ruta exacta de botones y el criterio «Única opción. Ficha: 'demolición de un muro de 3 × 3 m' (9 m²). Omitido en la primera versión del mapeo porque la plantilla solo listaba conceptos ambiguos.» (Anexo A). Con esa fila, COT-H-04 se ejecutó por la ruta árbol en una sesión nueva sobre la misma copia de la base, después del resto de las consultas. Se ingresaron 9 m² y la conversación se detuvo en «Ir a la cotización». El árbol no ofreció la modalidad «Mano de obra + materiales», porque el servicio se cotiza solo como mano de obra. La base de la aplicación conservó su hash antes y después de esta corrida.

## Método de registro

- **Conversaciones.** Cada consulta usó una sesión nueva creada por el mismo endpoint que usa el widget. Ninguna corrida se reutilizó entre componentes. La entrada al árbol se hizo con el mensaje «Quiero cotizar»: el botón de cotización del sitio solo abre el widget, y el cliente escribe ese texto o toca el botón homónimo. Los botones se tocaron enviando su valor y su etiqueta, igual que el widget.
- **Transcripciones.** Cada conversación quedó en `resultados/transcripciones/<componente>_<caso>_<corrida>.json`, con marcas de tiempo, mensajes enviados, botones elegidos, respuesta, modo y opciones de cada turno. Cada fila del registro remite a su transcripción.
- **Observación del asesor.** Para documentar si la respuesta del modelo fue recortada, se observó sin alterarla la función de post-proceso del asesor (que limita la extensión) y se capturaron los registros del pipeline que informan cifras descartadas. En las 17 llamadas al asesor no hubo recortes.
- **Extracción.** `minimo` y `maximo` copian el texto del chatbot. Un precio de un solo valor no es un rango: sus campos quedan vacíos y el valor se anota en la observación («Valor único, sin rango»). Hubo tres ajustes manuales, cada uno documentado en la observación de la fila: (i) en A se completó la columna `unidad` de las filas de valor único con la frase de cantidad del propio texto, por un error de la regla automática que se corrigió antes de C1; (ii) en B08 se quitó la coma de puntuación pegada al máximo y se tomó la unidad que el texto da antes del rango; (iii) en B04, B07, B10 y C1-texto se anotaron precios o rangos adicionales presentes en la misma respuesta.
- **Cálculos.** El script `resultados/calculos_EV3.py` lee `registro_chatbot.csv` y produce todas las tablas de este informe. Amplitud del rango = (máximo − mínimo) / punto medio × 100. Coeficiente de variación = desviación estándar muestral / media × 100.

## 1. Fecha y hora de las sesiones de ejecución

**Tabla 2**

*Sesiones de conversación ejecutadas*

| Transcripción | Componente | Caso | Corrida | Inicio | Fin | Mensajes enviados |
|---|---|---|---|---|---|---|
| transcripciones/A_COT-H-01_unica.json | A | COT-H-01 | — | 2026-11-12T22:23:59-05:00 | 2026-11-12T22:24:00-05:00 | 99 |
| transcripciones/A-texto_COT-H-05_unica.json | A-texto | COT-H-05 | — | 2026-11-12T22:24:41-05:00 | 2026-11-12T22:28:58-05:00 | 6 |
| transcripciones/C1_COT-H-01_1.json | C1 | COT-H-01 | 1 | 2026-11-12T22:29:31-05:00 | 2026-11-12T22:29:32-05:00 | 99 |
| transcripciones/C1_COT-H-01_2.json | C1 | COT-H-01 | 2 | 2026-11-12T22:29:32-05:00 | 2026-11-12T22:29:33-05:00 | 99 |
| transcripciones/C1_COT-H-01_3.json | C1 | COT-H-01 | 3 | 2026-11-12T22:29:33-05:00 | 2026-11-12T22:29:34-05:00 | 99 |
| transcripciones/C2_COT-H-01_1.json | C2 | COT-H-01 | 1 | 2026-11-12T22:29:36-05:00 | 2026-11-12T22:29:37-05:00 | 99 |
| transcripciones/C2_COT-H-01_2.json | C2 | COT-H-01 | 2 | 2026-11-12T22:29:37-05:00 | 2026-11-12T22:29:38-05:00 | 99 |
| transcripciones/C2_COT-H-01_3.json | C2 | COT-H-01 | 3 | 2026-11-12T22:29:38-05:00 | 2026-11-12T22:29:39-05:00 | 99 |
| transcripciones/C1-texto_B07_1.json | C1-texto | B07 | 1 | 2026-11-12T22:29:47-05:00 | 2026-11-12T22:31:01-05:00 | 1 |
| transcripciones/C1-texto_B07_2.json | C1-texto | B07 | 2 | 2026-11-12T22:31:01-05:00 | 2026-11-12T22:31:30-05:00 | 1 |
| transcripciones/C1-texto_B07_3.json | C1-texto | B07 | 3 | 2026-11-12T22:31:30-05:00 | 2026-11-12T22:31:59-05:00 | 1 |
| transcripciones/B_B01_unica.json | B | B01 | — | 2026-11-12T22:32:01-05:00 | 2026-11-12T22:32:01-05:00 | 1 |
| transcripciones/B_B02_unica.json | B | B02 | — | 2026-11-12T22:32:01-05:00 | 2026-11-12T22:32:01-05:00 | 1 |
| transcripciones/B_B03_unica.json | B | B03 | — | 2026-11-12T22:32:01-05:00 | 2026-11-12T22:32:01-05:00 | 1 |
| transcripciones/B_B04_unica.json | B | B04 | — | 2026-11-12T22:32:01-05:00 | 2026-11-12T22:32:57-05:00 | 1 |
| transcripciones/B_B05_unica.json | B | B05 | — | 2026-11-12T22:32:57-05:00 | 2026-11-12T22:33:30-05:00 | 1 |
| transcripciones/B_B06_unica.json | B | B06 | — | 2026-11-12T22:33:30-05:00 | 2026-11-12T22:34:03-05:00 | 1 |
| transcripciones/B_B07_unica.json | B | B07 | — | 2026-11-12T22:34:03-05:00 | 2026-11-12T22:34:31-05:00 | 1 |
| transcripciones/B_B08_unica.json | B | B08 | — | 2026-11-12T22:34:31-05:00 | 2026-11-12T22:35:09-05:00 | 1 |
| transcripciones/B_B09_unica.json | B | B09 | — | 2026-11-12T22:35:09-05:00 | 2026-11-12T22:35:42-05:00 | 1 |
| transcripciones/B_B10_unica.json | B | B10 | — | 2026-11-12T22:35:42-05:00 | 2026-11-12T22:36:24-05:00 | 1 |
| transcripciones/B_B11_unica.json | B | B11 | — | 2026-11-12T22:36:24-05:00 | 2026-11-12T22:37:18-05:00 | 1 |
| transcripciones/A_COT-H-04_unica.json | A | COT-H-04 | — | 2026-11-12T22:55:59-05:00 | 2026-11-12T22:55:59-05:00 | 8 |

*Nota.* Hora de Colombia (UTC−5). «Mensajes enviados» incluye cada botón tocado. La última sesión (COT-H-04) corresponde a la corrección posterior a la ejecución principal. Filas del registro: 129. Conversaciones (sesiones) ejecutadas: 23. Intentos fallidos registrados: 0. Fuente: transcripciones de la prueba.

## 2. Rangos del componente A

**Tabla 3**

*Rangos de precio por servicio y total estimado de COT-H-01 y COT-H-04 (ruta árbol)*

| Caso | Servicio (concepto → botón) | Cantidad ingresada | Mínimo | Máximo | Valor único | Amplitud |
|---|---|---|---|---|---|---|
| COT-H-01 | Cubierta: estructura de soporte de perfiles → Estructura de cubierta (cerchas y correas) | 266,53 m² | — | — | $11.993.850 | — |
| COT-H-01 | Nivelación de pisos con losa → Contrapiso o placa de piso interior | 37,95 m² | $683.100 | $948.750 | — | 32,6 % |
| COT-H-01 | Mortero de nivelación → Contrapiso o placa de piso interior | 194,42 m² | $3.499.560 | $4.860.500 | — | 32,6 % |
| COT-H-01 | Enchape cerámico de piso → Cambio de cerámica sobre repello en buen estado (la opción más económica) | 232,37 m² | — | — | $16.265.900 | — |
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
| COT-H-01 | Total estimado (Ir a la cotización) | 266,53 m² | $44.179.410 | $48.806.000 | — | 10,0 % |
| COT-H-04 | Demolición de muro de 3 × 3 m → Demolición de paredes | 9 m² | — | — | $108.000 | — |
| COT-H-04 | Total estimado (Ir a la cotización) | 9 m² | — | — | $108.000 | — |

*Nota.* Cada fila es la primera respuesta de precio del servicio, salvo las filas «Total estimado», que son el total del resumen al elegir «Ir a la cotización». Para los servicios por m² o ml el chatbot devuelve el total para la cantidad ingresada. La amplitud se calcula solo cuando hay rango. En las filas del total, la cantidad corresponde a la ingresada en la cubierta (COT-H-01) o en la demolición (COT-H-04). Modalidad: «Solo mano de obra» en COT-H-01. En COT-H-04 la modalidad prevista era «Mano de obra + materiales», pero el árbol no la ofreció: indicó que el servicio «se cotiza únicamente como mano de obra». COT-H-04 se ejecutó después del resto, por la corrección del mapeo. Fuente: `registro_chatbot.csv`, componente A.

**Tabla 4**

*Resultado de COT-H-05 por la ruta texto (A-texto)*

| Caso | Ruta | Mínimo | Máximo | Unidad | Amplitud |
|---|---|---|---|---|---|
| COT-H-05 | Asesor RAG | Sin precio | — | — | — |

*Nota.* Se enviaron los seis campos de la ficha, uno por mensaje. Los seis fueron respondidos por el asesor RAG y ninguno contiene un precio. En el segundo turno (descripción), el pipeline descartó una cifra no verificada (744000) y respondió sin precio. Fuente: `registro_chatbot.csv`, componente A-texto.

**Tabla 5**

*Cobertura de cada ficha por el mapeo del árbol*

| Ficha | Conceptos | Consultados | Cubiertos por desglose | Cobertura (consultados) | Cobertura (con desglose) |
|---|---|---|---|---|---|
| COT-H-01 | 32 | 14 | 1 | 43,8 % | 46,9 % |
| COT-H-04 | 2 | 1 | 0 | 50,0 % | 50,0 % |
| COT-H-05 | 1 | 0 | 0 | 0,0 % | 0,0 % |

*Nota.* Cobertura (consultados) = conceptos consultados / conceptos de la ficha. La columna con desglose suma los dos baños, cubiertos por sus redes. COT-H-04 tiene un concepto consultado (la demolición, agregada al mapeo en la corrección posterior) y uno sin equivalente (el enchape). COT-H-05 no tiene conceptos consultables por la ruta árbol. Fuente: `mapeo_EV3.csv` y fichas del documento de ejecución.

**Tabla 6**

*Detalle de cobertura por concepto*

| Ficha | Concepto | Cantidad de la ficha | Estado |
|---|---|---|---|
| COT-H-01 | Cubierta: estructura de soporte de perfiles | 266,53 m² | Consultado: Estructura de cubierta (cerchas y correas) |
| COT-H-01 | Nivelación de pisos con losa | 37,95 m² | Consultado: Contrapiso o placa de piso interior |
| COT-H-01 | Mortero de nivelación | 194,42 m² | Consultado: Contrapiso o placa de piso interior |
| COT-H-01 | Enchape cerámico de piso | 232,37 m² | Consultado: Cambio de cerámica sobre repello en buen estado (la opción más económica) |
| COT-H-01 | Dos baños completos | 2 baños | Cubierto por sus componentes desglosados (red de agua potable y red sanitaria) |
| COT-H-01 | Red de agua potable | 52 m | Consultado: Cambio de tubería de agua potable |
| COT-H-01 | Red sanitaria | 31 m | Consultado: Cambio de tubería de aguas negras/residuales |
| COT-H-01 | Demolición y reconstrucción de cocina | 1 cocina | Consultado: Remodelación integral de cocina (paquete) |
| COT-H-01 | Revoque | 10 m² | Consultado: Repello de relleno |
| COT-H-01 | Muro en ladrillo | 26 m² | Consultado: Levantamiento de muros en mampostería (bloque o ladrillo) |
| COT-H-01 | Instalación eléctrica: canalización y cableado | 52 m + 52 m | Consultado: Acometida eléctrica y ductería de obra |
| COT-H-01 | Instalación eléctrica: tableros | 2 tableros | Consultado: Instalación de tablero general y circuitos principales |
| COT-H-01 | Portón metálico | 10,5 m² | Consultado: Instalación/cambio de puerta metálica/seguridad |
| COT-H-01 | Estuco de muros | 15 m² | Consultado: Estuco sencillo (una sola mano) |
| COT-H-01 | Pintura vinílica | 410 m² | Consultado: Pintura — 2ª mano (acumulado) |
| COT-H-01 | Desmonte de cubierta existente | 266,53 m² (compartida con la cubierta) | Sin equivalente |
| COT-H-01 | Teja nueva y teja de barro existente con limpieza | 266,53 m² (compartida con la cubierta) | Sin equivalente |
| COT-H-01 | Cielo falso en panel | No indicada | Sin área |
| COT-H-01 | Guardaescobas | 113,91 m | Sin equivalente |
| COT-H-01 | Enchape de muros | 232,37 m² | Sin equivalente |
| COT-H-01 | Puntos hidráulicos | 6 | Sin equivalente |
| COT-H-01 | Arcos | No indicada | Sin área |
| COT-H-01 | Aperturas en bahareque y ladrillo | No indicada | Sin área |
| COT-H-01 | Consolidación de bastidores | 6 unidades | Sin equivalente |
| COT-H-01 | Dinteles | 8 m | Sin equivalente |
| COT-H-01 | Columnas | No indicada | Sin área |
| COT-H-01 | Rampa de ingreso | No indicada | Sin área |
| COT-H-01 | Fachaleta | No indicada | Sin área |
| COT-H-01 | Salidas eléctricas | 42 | Sin equivalente |
| COT-H-01 | Pintura anticorrosiva | 21 m² | Sin equivalente |
| COT-H-01 | Aseo general | 253 m² | Sin equivalente |
| COT-H-01 | Trabajo en cubierta (altura) | No indicada | Sin área |
| COT-H-04 | Enchape cerámico (parte alta de muros) | 35 m² | Sin equivalente |
| COT-H-04 | Demolición de muro de 3 × 3 m | 9 m² | Consultado: Demolición de paredes |
| COT-H-05 | Obra de antejardín de 12 m × 6 m | 72 m² | Sin equivalente |

*Nota.* «Sin área»: la ficha no da cantidad propia para el concepto. «Sin equivalente»: la ficha da cantidad, pero el mapeo no asigna botón. La cocina se consultó como paquete; sus componentes (arcos, aperturas, bastidores, dinteles y columnas) figuran aparte. La canalización y el cableado se consultaron como un paquete que no escala con 52 m + 52 m. Fuente: `mapeo_EV3.csv` y fichas del documento de ejecución.

## 3. Rangos del componente B

**Tabla 7**

*Rango unitario y unidad devueltos por servicio (ruta texto)*

| Código | Servicio | Ruta | Mínimo | Máximo | Unidad devuelta | Amplitud |
|---|---|---|---|---|---|---|
| B01 | Enchape faltante | FAQ fija | Sin precio | — | — | — |
| B02 | Enchape de lineales y guardaescoba | FAQ fija | Sin precio | — | — | — |
| B03 | Cambio de carteras de enchape | FAQ fija | Sin precio | — | — | — |
| B04 | Lineales: estuco | Asesor RAG | $18.000 | $26.000 | por metro lineal | 36,4 % |
| B05 | Lineales: relleno | Asesor RAG | Sin precio | — | — | — |
| B06 | Lineales: pintura | Asesor RAG | Sin precio | — | — | — |
| B07 | Empaste y pintura de muros | Asesor RAG | $14.000 | $22.000 | — | 44,4 % |
| B08 | Pintura y masilla de cielos | Asesor RAG | $9.000 | $13.000 | por metro cuadrado | 36,4 % |
| B09 | Panel de cielos faltantes | Asesor RAG | Sin precio | — | — | — |
| B10 | Instalación de aparatos de baño (un baño) | Asesor RAG | $1.800.000 | $3.800.000 | — | 71,4 % |
| B11 | Antejardín (obra de 12 m × 6 m) | Asesor RAG | Sin precio | — | — | — |

*Nota.* B01 a B10 provienen de COT-H-02 y B11 (antejardín) de COT-H-05. Cada servicio se consultó en una sesión nueva con un único mensaje. «FAQ fija» es una respuesta predefinida del motor de reglas, sin modelo de lenguaje; B01, B02 y B03 recibieron el mismo texto. La unidad se copia sin convertir y aparece «—» cuando la respuesta no la indica. En B04 la respuesta da además un valor único de $15.000 por metro lineal para solo mano de obra; el rango registrado corresponde a «con materiales incluidos». En B10 la respuesta da además $4.500.000 – $9.000.000 «si incluye materiales». En B07 el mismo rango se repite para la 1.ª, la 2.ª y la 3.ª mano. En B11 el pipeline descartó una cifra no verificada (180). Ninguna respuesta trajo botones distintos de «Quiero cotizar», que no se tocó. Fuente: `registro_chatbot.csv`, componente B.

## 4. Componente C

**Tabla 8**

*C1: repetibilidad del total de COT-H-01 por la ruta árbol*

| Corrida | Mínimo | Máximo | Punto medio |
|---|---|---|---|
| 1 | $44.179.410 | $48.806.000 | $46.492.705 |
| 2 | $44.179.410 | $48.806.000 | $46.492.705 |
| 3 | $44.179.410 | $48.806.000 | $46.492.705 |
| CV | 0,0 % | 0,0 % | 0,0 % |

*Nota.* CV = coeficiente de variación de cada columna entre las tres corridas. Respuestas de C1 (corridas 2 y 3) con texto literal distinto al de la corrida 1: 0 de 32. Fuente: `registro_chatbot.csv`, componente C1.

**Tabla 9**

*C2: total de COT-H-01 según el área de cubierta ingresada*

| Área de cubierta ingresada | Precio de la cubierta | Cubierta por m² | Mínimo total | Máximo total | Punto medio total | Diferencia frente a 213,22 m² |
|---|---|---|---|---|---|---|
| 213,22 m² | $9.594.900 | $45.000 | $41.780.460 | $46.407.050 | $44.093.755 | $0 |
| 266,53 m² | $11.993.850 | $45.000 | $44.179.410 | $48.806.000 | $46.492.705 | $2.398.950 |
| 319,84 m² | $14.392.800 | $45.000 | $46.578.360 | $51.204.950 | $48.891.655 | $4.797.900 |

*Nota.* Solo cambió la cantidad de «Estructura de cubierta (cerchas y correas)»; los demás servicios conservaron su cantidad. La descripción de la ficha, que no se ingresa en la ruta árbol, menciona 266,53 m² de cubierta; difiere del área ingresada en las corridas 1 y 3, y así se anota en la observación de esas filas. Fuente: `registro_chatbot.csv`, componente C2.

**Tabla 10**

*C1-texto: repetibilidad del asesor RAG para B07*

| Corrida | Ruta | Mínimo | Máximo | Unidad |
|---|---|---|---|---|
| 1 | Asesor RAG | $14.000 | $22.000 | — |
| 2 | Asesor RAG | $14.000 | $22.000 | — |
| 3 | Asesor RAG | $14.000 | $22.000 | — |
| CV |  | 0,0 % | 0,0 % |  |

*Nota.* Respuestas literales idénticas en C1-texto: 2 texto(s) distinto(s) en 3 corridas. La corrida 1 difiere de las corridas 2 y 3 en la oración sobre el empaste. Fuente: `registro_chatbot.csv`, componente C1-texto.

## 5. Consultas sin rango

**Tabla 11**

*Consultas por la ruta texto sin precio, con su respuesta literal*

| Componente | Caso | Corrida | Motivo | Respuesta literal |
|---|---|---|---|---|
| A-texto | COT-H-05 | — | Sin precio | El trabajo de mano de obra incluye: - Preparación y reparación del sustrato. - Aplicación de materiales según el servicio requerido (resina epóxica, estuco, pintura, etc.). - Integración y acabados finales. Las observaciones mencionan que también se consideran los materiales necesarios para el proyecto. ¿Quieres saber cuánto te costaría tu construcción? Toca *Quiero cotizar*: en un par de minutos te doy un precio estimado y agendas tu visita técnica aquí mismo. |
| B | B01 | — | Sin precio | Si el repello (base bajo la cerámica) está en buen estado, la opción más económica es cambiar solo la cerámica sobre ese repello. Si el repello está dañado o con humedad, hay que reponerlo antes de enchapar de nuevo, lo cual sube el costo. ¿Quieres que iniciemos una cotización para tu proyecto? Solo dime 'quiero cotizar'. |
| B | B02 | — | Sin precio | Si el repello (base bajo la cerámica) está en buen estado, la opción más económica es cambiar solo la cerámica sobre ese repello. Si el repello está dañado o con humedad, hay que reponerlo antes de enchapar de nuevo, lo cual sube el costo. ¿Quieres que iniciemos una cotización para tu proyecto? Solo dime 'quiero cotizar'. |
| B | B03 | — | Sin precio | Si el repello (base bajo la cerámica) está en buen estado, la opción más económica es cambiar solo la cerámica sobre ese repello. Si el repello está dañado o con humedad, hay que reponerlo antes de enchapar de nuevo, lo cual sube el costo. ¿Quieres que iniciemos una cotización para tu proyecto? Solo dime 'quiero cotizar'. |
| B | B05 | — | Sin precio | No tenemos información específica sobre el precio de los lineales de relleno en el contexto proporcionado. Para obtener este dato, te recomendamos que inicies tu solicitud de cotización y nos proporciones más detalles sobre tu proyecto. En p8 el precio que acordamos es fijo, sin sorpresas, y la mano de obra tiene 3 meses de garantía. ¿Arrancamos con tu cotización? |
| B | B06 | — | Sin precio | El servicio de pintura en lineales no está especificado en el contexto proporcionado. Para obtener este dato, por favor inicia tu solicitud de cotización y nuestro equipo se encargará de evaluar tu proyecto y proporcionarte el precio exacto. Si te animas con tus pisos, paredes o pintura, en un par de minutos te doy un precio estimado y separas tu visita técnica para un lunes. Precio fijo, sin sorpresas, y 3 meses de garantía en la mano de obra. |
| B | B09 | — | Sin precio | No hay información específica sobre el precio del panel de cielos faltantes en los documentos proporcionados. Para obtener este dato, por favor inicia tu solicitud de cotización y nuestro equipo revisará el servicio para darte un precio exacto. Si te animas con tus pisos, paredes o pintura, en un par de minutos te doy un precio estimado y separas tu visita técnica para un lunes. Precio fijo, sin sorpresas, y 3 meses de garantía en la mano de obra. |
| B | B11 | — | Sin precio | No tengo un precio específico confirmado para esto. Te recomendamos programar una visita de inspección gratuita para darte una cotización exacta. Si te animas con tu construcción, en un par de minutos te doy un precio estimado y separas tu visita técnica para un lunes. Precio fijo, sin sorpresas, y 3 meses de garantía en la mano de obra. |

*Nota.* La respuesta literal se transcribe sin las etiquetas HTML del glosario, que sí figuran en el registro. Fuente: `registro_chatbot.csv`.

**Tabla 12**

*Respuestas de precio de la ruta árbol con valor único en lugar de rango*

| Componente | Respuestas de precio por servicio | Valor único (sin rango) | Con rango |
|---|---|---|---|
| A (COT-H-01) | 15 | 12 | 3 |
| A (COT-H-04) | 1 | 1 | 0 |
| C1 (COT-H-01) | 45 | 36 | 9 |
| C2 (COT-H-01) | 45 | 36 | 9 |

*Nota.* En la ruta árbol todas las respuestas tienen precio. Con la modalidad «solo mano de obra», 12 de los 15 servicios de COT-H-01 devuelven un valor único («Solo mano de obra: $X»), que el registro deja sin rango. Solo los dos contrapisos y la cocina devuelven rango. Por eso la amplitud del total (10,0 %) proviene únicamente de esos tres servicios. El único servicio de COT-H-04 (demolición) también devuelve un valor único, y su total estimado es ese mismo valor. Los textos literales están en la Tabla 3 y en el registro. Fuente: `registro_chatbot.csv`.

## 6. Nota sobre la regla de lectura de C

La regla de lectura de C se fijó antes de ejecutar: los resultados se reportan como salieron y, si C mostraba inestabilidad o falta de sensibilidad al área, A y B se leerían con esa advertencia.

En C1, las tres corridas de COT-H-01 por la ruta árbol produjeron el mismo total, de $44.179.410 a $48.806.000, con coeficiente de variación de 0,0 % en el mínimo, el máximo y el punto medio. Las 32 respuestas de las corridas 2 y 3 coinciden letra por letra con las de la corrida 1. Esta repetibilidad es por construcción: el árbol aplica reglas fijas sobre el catálogo de servicios y no interviene el modelo de lenguaje. No es evidencia sobre la estabilidad del componente de IA.

En C2, el total aumentó $2.398.950 por cada 53,31 m² adicionales de cubierta. La variación proviene completa del servicio de cubierta, que se multiplica por el área ingresada a $45.000 por m² en las tres corridas; los demás servicios no cambiaron. La sensibilidad al área también es por construcción y se limita al servicio cuya cantidad se cambió. El área del proyecto como tal no interviene en el precio: el chatbot la pide después de mostrarlo y la prueba no llegó a ese paso.

En C1-texto, el asesor RAG devolvió el mismo rango para B07 en las tres corridas ($14.000 – $22.000, coeficiente de variación de 0,0 %), pero el texto no fue idéntico: dos de las tres respuestas coinciden y la primera difiere en una oración. Con temperature 0, las cifras se mantuvieron en esta muestra, pero el texto no fue determinista.

Advertencia para leer A y B: C no mostró variación en las cifras, pero esa estabilidad tiene alcances distintos según la ruta. En la ruta árbol (A y C1/C2) es una propiedad de las reglas fijas y no dice nada sobre el modelo. En la ruta texto (B), la repetibilidad se midió en un solo servicio con tres corridas, así que la estabilidad de los demás servicios de B no está medida. Además, el total de A responde a la cantidad ingresada en cada servicio y no al área de la ficha, y cubre 14 de los 32 conceptos de COT-H-01.

## 7. Limitaciones

- A tiene un caso con medidas completas (COT-H-01) y dos complementarios con área explícita (COT-H-05 y COT-H-04). COT-H-04 se consultó por la ruta árbol solo en su demolición (1 de 2 conceptos), en una corrida posterior a la ejecución principal, y con modalidad de solo mano de obra, porque el árbol no ofrece otra para ese servicio. Su enchape de 35 m² quedó sin equivalente. COT-H-05 no tiene equivalente en el árbol; se consultó por la ruta texto y no obtuvo precio.
- La cobertura de COT-H-01 por el árbol es de 14 de 32 conceptos (43,8 %); el total estimado no incluye los conceptos sin equivalente ni sin área.
- B01 a B10 tienen un solo origen de precios (COT-H-02); B11 (antejardín) proviene de COT-H-05. Los servicios de COT-H-03 no se usaron, para no duplicarlos.
- La zona urbana de COT-H-01 es un supuesto que hay que confirmar. No se ingresó al chatbot, porque la consulta se detuvo antes de la captura de ubicación; el supuesto sigue sin confirmar.
- Los plazos no están informados y tampoco se ingresaron, por el mismo motivo.
- La modalidad de precio de COT-H-01 (solo mano de obra) proviene de la hoja de datos de entrada y no de la ficha.
- El mapeo concepto → botón incorpora decisiones de equivalencia del equipo, documentadas en el Anexo A. Otro mapeo produciría otro total.
- La muestra es pequeña. Los resultados son descriptivos y no se generalizan.

## Archivos de la prueba

- `resultados/registro_chatbot.csv`: registro, una fila por respuesta de precio (UTF-8, comillas estándar de CSV).
- `resultados/transcripciones/`: 23 transcripciones completas.
- `resultados/mapeo_EV3.csv`: mapeo concepto → botón (Anexo A).
- `resultados/ejecutar_EV3.py`: script que conduce las conversaciones.
- `resultados/calculos_EV3.py`: script que reproduce las tablas (`python resultados/calculos_EV3.py --verificar` comprueba que coinciden con este informe).
- `resultados/db_prueba_EV3.sqlite3`: copia de la base usada en la prueba, como evidencia.

## Anexo A. Mapeo concepto → botón

**Tabla A1**

*Mapeo elaborado por el equipo antes de la ejecución*

| Concepto | Ficha | Cantidad | Opciones del árbol | Opción elegida | Criterio |
|---|---|---|---|---|---|
| Cubierta: estructura de soporte de perfiles | COT-H-01 | 266,53 m² | Construcción nueva desde cero > Estructura (muros, columnas, cubierta) > Estructura de cubierta (cerchas y correas) [cobro: m² de cubierta] | Construcción nueva desde cero > Estructura (muros, columnas, cubierta) > Estructura de cubierta (cerchas y correas) | Única opción. Ficha: 'estructura de soporte de perfiles (266,53 m² de cubierta y estructura)'; los perfiles corresponden a las correas de la cubierta. |
| Nivelación de pisos con losa | COT-H-01 | 37,95 m² | Construcción nueva desde cero > Pisos interiores y cierre de obra gris > Contrapiso o placa de piso interior [cobro: m²]; Construcción nueva desde cero > Estructura (muros, columnas, cubierta) > Placa de entrepiso (losa maciza) [cobro: m²]; Construcción nueva desde cero > Preparación del terreno > Nivelación de terreno [cobro: m²] | Construcción nueva desde cero > Pisos interiores y cierre de obra gris > Contrapiso o placa de piso interior | Ficha: 'nivelación de pisos con losa de 37,95 m²'. Es losa sobre terreno para nivelar el piso interior; la placa de entrepiso es losa elevada y la nivelación de terreno es movimiento de tierra. |
| Mortero de nivelación | COT-H-01 | 194,42 m² | Pisos, paredes y pintura > Paredes — repello y estuco > Demolición y repello (preparación de la pared) > Mortero (alta resistencia / zonas húmedas) [cobro: m²]; Construcción nueva desde cero > Pisos interiores y cierre de obra gris > Contrapiso o placa de piso interior [cobro: m²] | Construcción nueva desde cero > Pisos interiores y cierre de obra gris > Contrapiso o placa de piso interior | Ficha: 'mortero de nivelación de 194,42 m²', dentro de la nivelación de pisos. La opción 'Mortero' del árbol está en la rama de paredes; el contrapiso es la capa de nivelación de piso del árbol. |
| Enchape cerámico de piso | COT-H-01 | 232,37 m² | Pisos, paredes y pintura > Pisos — enchape y cerámica > Cambio de cerámica sobre repello en buen estado (la opción más económica) [cobro: m²]; Pisos, paredes y pintura > Pisos — enchape y cerámica > Reposición de repello + instalación de cerámica [cobro: m²]; Pisos, paredes y pintura > Pisos — enchape y cerámica > Construcción desde cero: primario + repello + cerámica [cobro: m²] | Pisos, paredes y pintura > Pisos — enchape y cerámica > Cambio de cerámica sobre repello en buen estado (la opción más económica) | Ficha: el enchape de 232,37 m² va sobre la base ya nivelada con losa y mortero, que se consultan aparte. Las opciones que incluyen repello contarían dos veces la preparación de la base. |
| Dos baños completos | COT-H-01 | 2 baños | Baño o cocina completos > Remodelación integral de baño (paquete) [cobro: paquete] | No se consulta (desglosado) | Ficha: 'Dos baños completos: red de agua potable de 52 m, red sanitaria de 31 m y 6 puntos hidráulicos'. Los baños se describen por sus redes, que se consultan por separado; agregar el paquete las contaría dos veces y añadiría componentes que la ficha no trae. |
| Red de agua potable | COT-H-01 | 52 m | Plomería o electricidad > Cambio de tubería de agua potable [cobro: ml]; Construcción nueva desde cero > Redes de agua, aguas negras y luz > Red hidráulica (agua potable) [cobro: ml] | Plomería o electricidad > Cambio de tubería de agua potable | Ficha: remodelación de vivienda existente, red de agua potable de 52 m. Se usa la rama de remodelación cuando existe; la de construcción nueva aplica a obra desde cero. |
| Red sanitaria | COT-H-01 | 31 m | Plomería o electricidad > Cambio de tubería de aguas negras/residuales [cobro: ml]; Construcción nueva desde cero > Redes de agua, aguas negras y luz > Red sanitaria y ventilación (aguas negras y grises) [cobro: ml] | Plomería o electricidad > Cambio de tubería de aguas negras/residuales | Ficha: remodelación de vivienda existente, red sanitaria de 31 m. Mismo criterio que la red de agua potable. |
| Demolición y reconstrucción de cocina | COT-H-01 | 1 cocina | Baño o cocina completos > Remodelación integral de cocina (paquete) [cobro: paquete] | Baño o cocina completos > Remodelación integral de cocina (paquete) | Ficha: 'demolición y reconstrucción de cocina'. Sus componentes desglosados (arcos, aperturas, bastidores, dinteles, columnas) no tienen equivalente en el árbol, así que el paquete no genera doble conteo. |
| Revoque | COT-H-01 | 10 m² | Pisos, paredes y pintura > Paredes — repello y estuco > Demolición y repello (preparación de la pared) > Repello de relleno [cobro: m²]; Pisos, paredes y pintura > Paredes — repello y estuco > Demolición y repello (preparación de la pared) > Repello fino (enrepello) [cobro: m²]; Pisos, paredes y pintura > Paredes — repello y estuco > Demolición y repello (preparación de la pared) > Mortero (alta resistencia / zonas húmedas) [cobro: m²] | Pisos, paredes y pintura > Paredes — repello y estuco > Demolición y repello (preparación de la pared) > Repello de relleno | Ficha: 'revoque de 10 m²'. Revoque equivale a repello base; la ficha no indica acabado fino ni zona húmeda. |
| Muro en ladrillo | COT-H-01 | 26 m² | Construcción nueva desde cero > Estructura (muros, columnas, cubierta) > Levantamiento de muros en mampostería (bloque o ladrillo) [cobro: m² de muro] | Construcción nueva desde cero > Estructura (muros, columnas, cubierta) > Levantamiento de muros en mampostería (bloque o ladrillo) | Única opción. Ficha: 'muro en ladrillo de 26 m²'. |
| Instalación eléctrica: canalización y cableado | COT-H-01 | 52 m + 52 m | Construcción nueva desde cero > Redes de agua, aguas negras y luz > Acometida eléctrica y ductería de obra [cobro: Paquete/fijo] | Construcción nueva desde cero > Redes de agua, aguas negras y luz > Acometida eléctrica y ductería de obra | Única opción. Ficha: 'canalización de 52 m, cableado de 52 m'. Se agrega una vez; el paquete no escala con los metros de la ficha. |
| Instalación eléctrica: tableros | COT-H-01 | 2 tableros | Construcción nueva desde cero > Redes de agua, aguas negras y luz > Instalación de tablero general y circuitos principales [cobro: Paquete/fijo] | Construcción nueva desde cero > Redes de agua, aguas negras y luz > Instalación de tablero general y circuitos principales | Única opción. Ficha: '2 tableros'. Se agrega dos veces. |
| Portón metálico | COT-H-01 | 10,5 m² | Puertas, ventanas o muebles a medida > Instalación/cambio de puerta metálica/seguridad [cobro: unidad] | Puertas, ventanas o muebles a medida > Instalación/cambio de puerta metálica/seguridad | Única opción. Ficha: 'portón metálico de 10,5 m²', un solo portón. Se agrega una vez; el árbol cobra por unidad y no por m². |
| Estuco de muros | COT-H-01 | 15 m² | Pisos, paredes y pintura > Paredes — repello y estuco > Estuco (acabado final) > Estuco sencillo (una sola mano) [cobro: m²]; Pisos, paredes y pintura > Paredes — repello y estuco > Estuco (acabado final) > Estuco doble mano (acabado premium) [cobro: m²] | Pisos, paredes y pintura > Paredes — repello y estuco > Estuco (acabado final) > Estuco sencillo (una sola mano) | Ficha: 'estuco de muros de 15 m²', sin indicación de acabado premium ni de doble mano. |
| Pintura vinílica | COT-H-01 | 410 m² | Pisos, paredes y pintura > Pintura de paredes > Pintura — 1ª mano (fondeo) [cobro: m²]; Pisos, paredes y pintura > Pintura de paredes > Pintura — 2ª mano (acumulado) [cobro: m²]; Pisos, paredes y pintura > Pintura de paredes > Pintura — 3ª mano o más (acumulado) [cobro: m²] | Pisos, paredes y pintura > Pintura de paredes > Pintura — 2ª mano (acumulado) | Ficha: 'pintura vinílica de 410 m²' como acabado final. La 1ª mano del árbol es fondeo, no acabado; la 2ª mano acumulada corresponde a un acabado vinílico estándar. |
| Enchape cerámico (parte alta de muros) | COT-H-04 | 35 m² | Pisos, paredes y pintura > Pisos — enchape y cerámica > Cambio de cerámica sobre repello en buen estado (la opción más económica) [cobro: m²]; Pisos, paredes y pintura > Pisos — enchape y cerámica > Reposición de repello + instalación de cerámica [cobro: m²]; Pisos, paredes y pintura > Pisos — enchape y cerámica > Construcción desde cero: primario + repello + cerámica [cobro: m²] | Sin equivalente | Fuente: hoja de datos de entrada de la EV3, caso COT-H-04 ('adecuación de local, con demolición de un muro pequeño y enchape en la parte alta'). El enchape es de muro y el árbol solo tiene enchape de piso; no se usa como sustituto. |
| Demolición de muro de 3 × 3 m | COT-H-04 | 9 m² | Pisos, paredes y pintura > Paredes — repello y estuco > Demolición y repello (preparación de la pared) > Demolición de paredes [cobro: m²] | Pisos, paredes y pintura > Paredes — repello y estuco > Demolición y repello (preparación de la pared) > Demolición de paredes | Única opción. Ficha: 'demolición de un muro de 3 × 3 m' (9 m²). Omitido en la primera versión del mapeo porque la plantilla solo listaba conceptos ambiguos. |

*Nota.* Transcripción de `mapeo_EV3.csv`. En la columna de opciones del árbol, las alternativas se separan con punto y coma. Fuente: equipo de la prueba.
