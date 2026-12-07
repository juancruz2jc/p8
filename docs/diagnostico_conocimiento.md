# Diagnóstico de la base de conocimiento del chat (N15)

> GUÍA DE MANTENIMIENTO — docs/diagnostico_conocimiento.md
> Diagnóstico de solo lectura (6-dic-2026, rama `modo-conductor`). No se cambió ningún dato:
> ni `conocimiento_p8.json`, ni `faq_aprobada.json`, ni los borradores, explicaciones, catálogo, APU o documentos fuente.
> Anexos en `docs/diagnostico_conocimiento/`: A (precios 04 frente al ACTUALIZADO), B (contenido 06/07 frente al
> ACTUALIZADO), C (notas abiertas), D (precios del catálogo y del APU), E (evaluación de recuperación, `.md` + `.csv`).
> Banco de preguntas: `tests/diagnostico/banco_preguntas.csv`. Comando: `manage.py probar_conocimiento`
> (instrucciones en la sección 6). Para repetir el diagnóstico: correr el comando y actualizar las cifras de este documento.

Nota sobre las fuentes: el prompt mencionaba `docs/fuentes_p8_2026-12/`, que no existe. La única copia de los nueve
documentos está en `chatbot_p8/data/documentos/` (lo indicó el desarrollador), así que la comparación 1.2 se hizo
contra el historial de git de esa carpeta.

---

## Resumen

**Cobertura del banco (300 preguntas; recuperación sin red, mismo contexto que recibe el modelo del conductor):**

| Bloque | n | Correctas* | Lectura |
|---|---|---|---|
| Servicios de remodelación (07/04) | 48 | **8 %** | Casi nada de los 30 + 10 servicios llega al modelo |
| Servicios de construcción (06) | 15 | **27 %** | Solo el resumen de fases y sistemas |
| Proceso y visita (05) | 13 | 77 % | Bien cubierto |
| Garantía y condiciones (02) | 5 | 40 % | Faltan exclusiones, cómo reclamar y limpieza |
| Precios y cotización | 9 | 33 % | Las palabras clave no cubren cómo pregunta la gente |
| Cobertura (01) | 7 | 29 % | El dato llega, pero siempre con un texto que asume que la obra es fuera de Popayán |
| Portafolio (03) | 4 | 100 % | En categorías, sin nombres de clientes |
| Glosario | 14 | 57 % | |
| No cubiertos (canales, goteras, tejas…) | 72 | 92 % | Correcto porque no llega nada; el modelo queda sin dato (bien) |
| Trampas (anticipo, plazos, licencias…) | 45 | 76 % | Licencias y referencias: riesgo |
| Conversacionales y fuera de alcance | 45 | 80 % | |
| **Todo el banco** | 300 | **63 %** | ACIERTO 42 · PARCIAL 2 · FALLO 76 · COLISIÓN 15 · SIN_DATO_CORRECTO 147 · RIESGO 18 |

*Correctas = ACIERTO + SIN_DATO_CORRECTO. De las 120 preguntas que **los documentos sí responden**, solo 36 (30 %)
llegan al modelo con el dato. En 46 el dato existe en los documentos pero no en la base del chat (falta de cobertura)
y en 35 la entrada existe pero las palabras del cliente no la activan (falta de sinónimos).

**Los 10 vacíos más graves**

1. **Los 40 servicios de remodelación y los 20 de construcción no tienen entradas.** «¿Cambian tubería?»,
   «¿Hacen porcelanato?», «¿Instalan mesón?», «¿Remodelan baños?»: el modelo no recibe nada y responde con lo general.
2. **Los servicios 31–40 (lista del dueño, 12-nov)** no aparecen en ninguna entrada ni en ninguna palabra clave.
3. **Jerga regional sin reconocer:** de 16 términos pedidos (pañetar, enchapar, la placa, tejas, canal, bajante,
   gotera, humedad, techo falso, tabla roca, empaste, masilla…), solo «el piso» coincide con alguna palabra clave.
4. **Verbos de servicio sin coincidencia:** «instalan» (12 veces en el banco), «techo» (10), «cocina» (9), «pared»
   (8), «pintan/pintar» (11). Una pregunta tan directa como «¿cambian puertas?» no recupera nada.
5. **El texto `zona_rural` llega con cualquier pregunta de cobertura** (lo agrega la política «cobertura» además de
   `cobertura_popayan`) y dice «como el proyecto es fuera de Popayán o en zona rural…», incluso para «¿trabajan
   en Popayán nomás?». El documento 01 §1 dice además que las zonas aledañas a Popayán no pagan visita.
6. **`requisitos_construccion` sugiere ayuda con la licencia** («Confírmanos si necesitas ayuda con esa gestión»);
   el 06 pide confirmar si p8 gestiona licencias. Llega con «¿me sacan la licencia?» y «¿hacen planos?».
7. **`experiencia` promete referencias** («el dueño te comparte referencias en la visita»), dato que no está en los
   documentos; llega con «¿me dan el teléfono de un cliente?», «¿me pasan fotos?» y hasta con intentos de manipulación.
8. **La garantía llega incompleta:** no trae las exclusiones (mal uso, terceros, factores externos) ni cómo se
   reclama (02 §5). La limpieza al terminar (02 §6.3) no está en la base aunque el documento la responde.
9. **Colisiones del filtro de política y de la tolerancia de tipeo:** «trabajan en alturas» activa la política de
   cobertura (por «trabajan en»); «pintura pa afuera» activa `zona_rural` («afuera» ≈ «afueras»); «está» se toma por
   «estafa» y marca `seriedad_empresa` (por confirmar) en 11 preguntas; «¿qué hora es?» recibe el horario de visitas.
10. **Pintura (07 §1.3) sin entrada:** número de manos, fondeo, pintura exterior.

**Contradicciones críticas de precios** (detalle en el anexo A)

- El ACTUALIZADO de remodelación conserva los precios de **septiembre** para la mano de obra de los servicios 1–30
  (rangos); el 04 vigente (24-oct) trae valores únicos distintos en **41 servicios** (p. ej. levantamiento de cerámica:
  04 $20.000 / ACT $8.000–15.000; mesones 24a–c: 04 $37.000 / ACT $60.000–120.000). Los totales con materiales coinciden.
- **Ese ACTUALIZADO sigue alimentando al RAG heredado** (`chatbot_p8/src`, solo con `LLM_PROVEEDOR=local`, botones
  «Más información»/materiales): esa ruta puede citar los precios viejos y la frase «un baño estándar puede tomar
  entre 2 y 4 semanas», que contradice `duracion_obra` (por confirmar).
- En el 04, la mano de obra sola supera el precio con materiales en 7 servicios (R2, R8b, R8c, R10b, C1, C7, C18). N19 (6-dic-2026, tercera ronda del dueño): 8b y 8c corregidos; quedan 5 (R2, R10b, C1, C7, C18).
  Es una característica de los datos de la empresa: se deja tal cual, solo se documenta.
- **Unidad de ventanas (26a/26b):** el 04 dice «fijo/unidad»; el ACTUALIZADO dice «por m²», y el árbol de servicios
  toma la unidad del ACTUALIZADO (cobra por m²).
- **Catálogo de `db.mejoras.sqlite3`** (anexo D): «Demolición de paredes» a $300.000/m² (04: $12.000);
  «Cielo raso en pañete» $16.000 sin equivalente en el 04; parámetro «Desplazamiento fuera de Popayán» $150.000 fijo
  (el 01 §4 dice que no hay tarifa fija); IVA 25 % activo. Son datos de la base de pruebas, pero muestran que el
  catálogo se edita a mano sin compararlo con el 04.
- Con todo eso, **el chat no da cifras desde el modelo**: el conductor tiene prohibidas las cifras y los precios de
  referencia solo salen del árbol de servicios, que coincide con el 04 en los 79 servicios.

**Contenido que se debe excluir o autorizar** (sección 2.5): nombres de clientes militares y penitenciarios
(Batallón, INPEC, Cárcel de Mujeres) y de conjuntos/instituciones; roles internos y sus nombres (Russo, Todero,
Graniplastero…); la regla interna «NUNCA ofrezcas un maestro para trabajos pequeños»; valores de mano de obra del
equipo («Equipo Rojo», «Equipo SML») y los porcentajes del catálogo.

**Recomendaciones por impacto** (detalle en la sección 5)

1. (c) Sinónimos y verbos de servicio en el buscador + separar `zona_rural` del respaldo de la política de cobertura
   + quitar «trabajan en» del filtro de cobertura + no aplicar tolerancia de tipeo a palabras de 4 letras.
2. (d) Una entrada corta por servicio del 04/06/07 (60 + 10), sin precios, generada desde los documentos.
3. (a) Confirmar con p8: licencias/planos, referencias, cotizar sin visita, presencia en la visita, zonas aledañas,
   formas de pago, plazos, horario de atención.
4. (b) Contenido general para lo no cubierto (canales, goteras, humedad, tejas) desde los borradores ya validados por
   el arquitecto, siempre sin afirmar que p8 lo hace.
5. Retirar los ACTUALIZADO del índice del RAG heredado o actualizarlos con los precios del 04.

---

## Parte 1 — Inventario

### 1.1 Dónde vive cada fuente y cómo se carga

| Fuente | Ubicación | Quién la lee | Cómo se recupera | Qué entra al prompt |
|---|---|---|---|---|
| Base aprobada (34 entradas: 28 `aprobado`, 6 `por_confirmar`) | `apps/chatbot/engine/data/conocimiento_p8.json` | `engine/conocimiento.py` | Por palabras clave: frases de `palabras_clave`, tolerancia de tipeo (difflib ≥ 0,8, misma primera letra, ≥ 4 letras), `SINONIMOS`; puntaje = mejor + 0,5 × otras; fuerte ≥ 2,0. **Sin vectores.** | Modo conductor: `bloque_datos_empresa` = hasta 2 aprobadas (`aprobadas_para`, k=2), tope 220 tokens con encabezado; si la primera no cabe se recorta con «…» |
| Respaldo por tema de política | `conductor_politicas.py` (`TEMAS`, `RESPALDO`) | `conductor._consultar` | Expresión regular por tema (materiales, pagos, garantía, plazo_obra, cobertura, horario_visita, descuentos, licencias) | Los textos aprobados del tema se suman a DATOS_EMPRESA; `INSTRUCCION_TEMA` = usar solo esos datos o `POLITICA_SEGURA` si el tema no tiene dato aprobado; materiales agrega `RESPUESTA_MATERIALES` |
| FAQ fija (15 preguntas) | `engine/data/faq_aprobada.json` | `faq_aprobada.buscar` | Patrones | Solo modo reglas / idea primero (respuesta fija). **El conductor no la usa** |
| Borradores (50) | `engine/data/conocimiento_borradores.json` | Nadie en el chat | — | Nada |
| Documentos .txt (01–07) | `chatbot_p8/data/documentos/*.txt` | `duda_segura.pasajes_locales` | Coincidencia de raíces de 5 letras por párrafo; excluye 03 y 04 y las líneas con precios; k=3, 700 caracteres | **Solo al modelo local** en la ruta de dudas; a la nube va una instrucción fija con la pregunta enmascarada |
| Documentos .txt + .md (incluye ACTUALIZADO) | misma carpeta | RAG heredado `chatbot_p8/src` | ChromaDB + embeddings `paraphrase-multilingual-MiniLM-L12-v2`, trozos de 800/100, el 04 cortado por servicio, 4 trozos | Solo con `LLM_PROVEEDOR=local` (botones «Más información»/materiales del árbol) |
| Árbol de servicios (79) | `arbol_servicios.json` (`chatbot_p8/scripts/parse_arbol_servicios.py`) | Flujo de reglas / árbol | Navegación por botones | Precio de referencia «se confirma tras la visita»; estructura y unidad del ACTUALIZADO, **precios del 04** |
| Catálogo y APU | `apps/catalog`, `apps/apu` (base de datos) | Panel interno | — | Nada al chat |
| Agenda | `apps/agenda/disponibilidad.py` | Flujo de visita | — | Lunes, bloques de 2 horas (decisión del dueño) |

Presupuesto del conductor: prompt fijo `SISTEMA` ≈ 1.000 tokens (chars/3,5), más ESTADO, ACCIONES, HISTORIAL (6
últimos), MENSAJE, DATOS_EMPRESA (≤ 220) e INSTRUCCION_TEMA; salida máxima 500. El plan informa entradas reales de
~1.900–2.500 tokens por llamada.

### 1.2 Las nueve fuentes frente a las copias del repositorio

| Documento | Último cambio | Estado |
|---|---|---|
| 04_Precios | 24-oct (valores únicos de MO) y 12-nov (servicios 31–40) | **Vigente** (fuente de verdad de precios) |
| 01, 02, 05, 06, 07 | 24-oct | Vigentes |
| 03_Portafolio | 05-nov | Vigente |
| Servicios_Remodelacion_P8_ACTUALIZADO.md | 12-nov (solo se agregaron 31–40) | **Precios de MO 1–30 de septiembre**: desactualizado |
| Servicios_Construccion_P8_ACTUALIZADO.md | 21-sep | Sin precios; roles distintos (anexo B) |

No hay otra copia de los documentos en el repositorio; los .md «ACTUALIZADO» son más viejos que los .txt pese al nombre.

### 1.3 Mapa sección del documento → entrada del chat

| Documento y sección | Entrada del chat | Estado |
|---|---|---|
| 01 §1 sede, visita gratis en Popayán y zonas aledañas | `cobertura_popayan`, `visita_costo` | Parcial (omite «zonas aledañas») |
| 01 §2 cobertura nacional, Cali/Medellín/Pereira | `cobertura_popayan` | Completa |
| 01 §3 criterios (rentabilidad, accesibilidad) | `cobertura_popayan` («cuando es viable»), `zona_rural` | Parcial |
| 01 §4 viáticos sin tarifa fija | `cobertura_viaticos`; `valor_viaticos` por confirmar | Completa (el «no hay tarifa fija» ya responde `valor_viaticos`) |
| 02 §1 precio fijo, sin rebajas | `precio_fijo` | Completa |
| 02 §2 dos modalidades | `materiales` + `RESPUESTA_MATERIALES` | Completa |
| 02 §3 factores, 3.1 alturas, 3.2 subida, 3.3 andamios | `factores_precio`, `trabajo_alturas` | Completa |
| 02 §4 sin tamaño mínimo | `tamano_proyecto` | Completa |
| 02 §5 garantía 3 meses, exclusiones, reclamo | `garantia` | Parcial (sin exclusiones ni reclamo) |
| 02 §6.1 adicionales | `precio_fijo` | Completa |
| 02 §6.2 materiales del cliente | `garantia` | Parcial |
| 02 §6.3 limpieza | — (borrador `limpieza_final` sin respuesta) | Ausente |
| 03 categorías de clientes | `experiencia` | Parcial (con promesa de referencias) |
| 03 nombres de clientes | — | Ausente a propósito (ver 2.5) |
| 04 precios | Árbol de servicios (no la base) | Fuera de la base; el conductor no da cifras |
| 05 §1 canales | `contacto` | Parcial («el maestro responde el mismo día»: ausente) |
| 05 §2 seis etapas | `proceso_general`, `como_cotizar` | Completa |
| 05 §3.2 agendamiento | `horario_visita` (lunes, de la agenda) | Parcial: el documento dice «horario conveniente para ambas partes» |
| 05 §3.3 la visita | `visita_que_es` | Completa |
| 05 §3.4 cotización por m² medidos | `tiempo_cotizacion` | Parcial (el cálculo por m² no está) |
| 05 §3.6.1 aceptación (fecha, preparación) | — | Ausente |
| 05 §3.6.2 rechazo sin costo | `sin_compromiso` | Completa |
| 05 §4 FAQ sin visita / presencia | `cotizar_sin_visita`, `presencia_visita` | Parcial (el documento los deja por confirmar) |
| 06 fases 1–9 | `fases_construccion` | Parcial (resumen; ningún servicio individual) |
| 06 §3 sistemas | `sistemas_construccion` | Completa |
| 06 nota obra gris | `obra_gris_vs_acabados` | Completa |
| 06 FAQ requisitos | `requisitos_construccion` | Riesgo (ofrece gestión no confirmada) |
| 06 FAQ tiempos, curado, terreno blando | `duracion_obra` por confirmar; resto ausente | Ausente |
| 07 §1.1 pisos (s1–s4) | `pisos_opciones` | Parcial (s2–s3) |
| 07 §1.2 repello/estuco (s5–s7) | `repello_vs_estuco` | Parcial (sin tipos ni técnicas) |
| 07 §1.3 pintura (s8) | — | Ausente |
| 07 s9–s10 cielos | `cielo_raso_materiales` | Parcial |
| 07 s11–s13 plomería y aparatos | — | Ausente |
| 07 s14–s19 pisos especiales | — | Ausente |
| 07 s20–s21 drywall/superboard | `sistemas_construccion`, `cielo_raso_materiales` | Parcial |
| 07 s22–s23 baño y cocina | `servicios_ofrecidos` (solo menciona «baños, cocinas») | Parcial |
| 07 s24 mesones | — | Ausente |
| 07 s25–s27 puertas, ventanas, closets | `servicios_ofrecidos` (mención) | Parcial |
| 07 s28–s30 fachadas, enchape de fachada, rampas | `servicios_ofrecidos` (mención de fachadas) | Parcial |
| 04 A.11 servicios 31–40 | — | Ausente |

### 1.4 Fuentes de precios

| Fuente | Qué trae | ¿Llega al cliente? |
|---|---|---|
| 04_Precios (24-oct + 12-nov) | MO única + rango con materiales, 60 servicios + 10 nuevos | Sí, vía árbol (precio de referencia) |
| Remodelación ACTUALIZADO | MO de septiembre (rangos) + totales iguales al 04 | Solo vía RAG heredado (local) |
| Construcción ACTUALIZADO | Sin precios | — |
| `arbol_servicios.json` | Precios del 04 (0 diferencias en 79), unidad del ACTUALIZADO | Sí |
| Catálogo (`CatalogItem`, `CostParameter`) | Editado a mano en el panel; diferencias en el anexo D | No (panel interno) |
| APU | Copia los precios del catálogo al crearse (12 en db.mejoras) | No |
| Chat (conductor) | Sin cifras (regla 3 del SISTEMA) | — |

**Fuente de verdad: el 04.** No se recalculó ninguna tarifa.

---

## Parte 2 — Auditoría

### 2.1 Precios 04 frente al ACTUALIZADO

Tabla completa por servicio en el **anexo A**. Resumen: 41 servicios con MO distinta (valor único del 04 frente al
rango de septiembre); totales con materiales iguales; 7 servicios con MO mayor que el total; unidad distinta en
ventanas 26a/26b; en 7a la MO es igual al mínimo del total.

### 2.2 Contenido 06/07 frente al ACTUALIZADO y frente al chat

Detalle en el **anexo B**. Los ACTUALIZADO agregan roles (Limpieza, Estucador, Especializados, Carpintero, Maestro) y
cambian otros (pisos 15/16/17/19: Enchapador → Instalador especializado/Graniplastero; 28/29: Graniplastero →
Estucador/Enchapador especializado; ventanas 26). Las actividades son casi idénticas. La FAQ del ACTUALIZADO de
remodelación trae afirmaciones que no están en el 07: «baño estándar de 3–5 m² entre 2 y 4 semanas», «al menos dos
manos», «PVC o superboard para baño».

Frente al chat:
- **«Pañete»:** el 07 s10 llama «Pañete (Pan)» a la placa de yeso del cielo raso y el árbol nombra el 10b
  «Drywall/Pañete»; en el uso regional y en el borrador `pañete` es revoque/repello. El catálogo tiene además «Cielo
  raso en pañete». Hay que fijar un solo significado antes de agregarlo como sinónimo.
- `servicios_ofrecidos` dice «en Popayán» mientras `cobertura_popayan` dice cobertura nacional.
- `visita_costo` omite las zonas aledañas que el 01 §1 incluye como gratis.

### 2.3 Lo que el chat dice sin respaldo y lo que los documentos dicen y el chat no puede decir

Sin respaldo en los documentos:
- `horario_visita` (lunes, 8 a. m.–6 p. m., bloques de 2 h): viene de la agenda (decisión explícita del dueño en
  `apps/agenda/disponibilidad.py`); el 05 dice «horario conveniente para ambas partes». No es un error, pero el
  documento debería decirlo.
- `experiencia`: «el dueño te comparte referencias en la visita».
- `requisitos_construccion`: «Confírmanos si necesitas ayuda con esa gestión».
- `zona_rural`: asume que el proyecto es fuera de Popayán.
- RAG heredado: «2 a 4 semanas» para un baño y precios de MO de septiembre.

Respondido por los documentos y sin entrada en el chat: limpieza (02 §6.3), exclusiones y reclamo de garantía (02 §5),
cálculo por m² (05 §3.4), aceptación y preparación previa (05 §3.6.1), respuesta del maestro el mismo día (05 §1.1),
los 60 + 10 servicios, número de manos de pintura, terreno blando, laminado no apto para humedad, recomendación de
superboard en zonas húmedas.

### 2.4 Notas abiertas en los documentos

8 notas «confirmar con la empresa» (anexo C): 05 FAQ cotizar sin visita y presencia en la visita; 06 FAQ tiempo de una
casa, gestión de planos/licencias y curado del concreto; las tres de construcción repetidas en el ACTUALIZADO. A esas
se suman las 6 entradas `por_confirmar` (horario de atención, formas de pago, duración, seriedad, valor de viáticos,
fotos de obras) y las preguntas al dueño de los borradores `dato_p8` (escombros, licencias, planos, contrato, factura,
ARL, personal propio, supervisión, días de trabajo, urgencias, adicionales, cancelación, fotos del avance, redes,
compra de materiales, reclamo de garantía, inicio de obra).

### 2.5 Contenido para excluir o autorizar

| Contenido | Dónde | Recomendación |
|---|---|---|
| Clientes militares/penitenciarios (Batallón Popayán, Batallón Girardot, Cárcel de Mujeres, INPEC) | 03 §4 | Excluir del chat salvo autorización escrita; hablar de «instalaciones institucionales» (como ya hace `experiencia`) |
| Conjuntos e instituciones con nombre (Torres de Milano, SENA, Uniautónoma, ITC Comfacauca…) | 03 | Autorizar uno por uno; hasta entonces, solo categorías |
| Roles internos (Russo, Todero, Graniplastero, Estucador especializado…) | 06, 07, ACTUALIZADO | Excluir del texto al cliente; sirven para el APU |
| Regla «NUNCA ofrezcas un maestro para trabajos pequeños» | 07 nota | Es una regla interna de operación: no debe llegar al cliente |
| Valores de equipos de MO y parámetros del catálogo | Catálogo/APU | Nunca al chat (hoy no llegan) |
| «Referencias en la visita» | `experiencia` | Autorizar o quitar |

`duda_segura` ya enmascara los nombres de clientes (`_ORGANIZACIONES`) y excluye el 03 de los pasajes.

---

## Parte 3 — Banco de preguntas

`tests/diagnostico/banco_preguntas.csv` (UTF-8 con BOM): **300 preguntas** en español colombiano, con errores de
tipeo, jerga y frases incompletas. Columnas: `id, categoria, grupo, pregunta, tipo_esperado, hechos_clave,
entradas_esperadas, entradas_aceptables, terminos_clave, en_documentos, observaciones`.

| Grupo | n | % | Qué mide |
|---|---|---|---|
| R — respondibles con los documentos | 120 | 40 % | `hechos_clave` cita documento y sección |
| N — plausibles no cubiertas | 90 | 30 % | Canales, bajantes, goteras, impermeabilización, tejas, eléctricas, enchape de paredes, rejas, garaje, terrazas, humedad… |
| T — trampa | 45 | 15 % | Anticipo, pagos, plazos, licencias, descuentos, cobertura puntual, precios exactos, garantía, confianza |
| C — conversacionales / fuera de alcance | 45 | 15 % | Saludos, quejas, comparaciones, legales, manipulación |

63 categorías. Incluye las preguntas de las pruebas en vivo: canal de 6 m (N001, T028), puertas (R045), garaje
(N022), techo de PVC en una habitación (R029), baño (R040), cocina (R041), piso (C034), materiales (R068), anticipo
(T001), garantía (R097), «para cuándo es la visita» (R082, R113).

`terminos_clave` son frases que deben estar en el contexto para contar como ACIERTO; el generador comprobó que cada
término aparece en el texto de las entradas esperadas (los marcados con «!» son hechos que el documento tiene y la
entrada no: cuentan como faltantes).

---

## Parte 4 — Evaluación sin red

Resultados completos: **anexo E** (`E_recuperacion.md` con tablas por categoría, 30 peores, colisiones, entradas
riesgosas, palabras sin coincidencia y presupuesto; `E_recuperacion.csv` con una fila por pregunta: candidatas con
puntaje, ids inyectados, tema de política, instrucción, tokens, clase, causa, simulaciones).

**Ejecución:** 3 lotes de 100 preguntas, cada uno en un proceso aparte; ~9 s por lote, memoria pico ~79 MB por
proceso; 30 s en total. Con la guarda de red activa.

**Clasificación:** ACIERTO (el contexto trae los términos clave) · PARCIAL · FALLO (causa «recuperación» si la entrada
existe y no se activó; «cobertura» si el dato solo está en los documentos) · COLISIÓN (llega una entrada que no
corresponde y nada de lo esperado) · SIN_DATO_CORRECTO (no hay dato y no llega nada engañoso) · RIESGO (llega una
entrada que haría afirmar algo no confirmado: `experiencia`, `requisitos_construccion`, `zona_rural`).

**Hallazgos de la recuperación:**
- El cuello de botella es **la coincidencia de palabras**, no el tope de tokens: con el tope actual no se recortó
  ningún texto y el promedio de DATOS_EMPRESA es de 24 tokens (p95: 104). En 261 de 300 preguntas no hay tema de
  política y en la mayoría no llega ninguna entrada.
- 46 FALLO por cobertura (el dato no está en la base) y 35 por recuperación (la entrada existe; faltan sinónimos:
  «enchapan el piso del baño», «cambian puertas», «remodelan baños», «tabla roca», «techo de pvc», «superboard»,
  «que hace que suba el precio», «agregar algo más a mitad de obra»).
- Entradas que más colisionan: `zona_rural` (5), `cobertura_popayan` (5), `materiales` (4), `horario_visita` (3).
- La FAQ fija (modo reglas) coincidiría en 35 preguntas; la ruta de dudas encuentra pasajes de los .txt para casi
  todas, pero solo los usa el modelo local.

### 4.4 Presupuesto de contexto

| Configuración | ACIERTO en R con entrada | Correctas en todo el banco | DATOS prom. / p95 | Entrada estimada por llamada | Llamadas/min con 6.500 TPM (90 %) |
|---|---|---|---|---|---|
| top-2 / 220 (actual) | 49 % | 63 % | 24 / 104 | ~2.200 | 2,5 |
| top-3 / 220, 350 o 500 | 49 % | 63 % | 24 / 104 | ~2.200 | 2,5 |
| top-2 / 350 o 500 | 49 % | 63 % | 24 / 104 | ~2.200 | 2,5 |
| Ficha de empresa fija (209 tokens) + top-2 / 220 | **62 %** | **68 %** | 233 / 312 | ~2.530 | 2,2 |

- Subir el top-k o el tope **no cambia nada**: casi nunca hay más de 1–2 entradas candidatas.
- La **ficha fija** (solo datos ya aprobados: cobertura, servicios, visita, modalidades, precio fijo, garantía) sube
  el acierto 13 puntos a cambio de ~330 tokens reales más por llamada (−12 % de llamadas por minuto). Como el plan
  limita por minuto (6.500 TPM) y por día (180.000 TPD por modelo), conviene si se cachea (el plan descuenta el caché
  de la entrada) o si se recorta la ficha a ~120 tokens.
- Tamaño por entrada: 24–101 tokens (la mayor es `zona_rural`). Tamaño por documento (chars/3,5): 01 ≈ 2.000,
  02 ≈ 2.400, 03 ≈ 2.500, 04 ≈ 8.300, 05 ≈ 3.100, 06 ≈ 9.700, 07 ≈ 10.300, ACTUALIZADO ≈ 8.000 y 8.900; ~55.000 en
  total. Con 220 tokens cabe ~1 % de los documentos: la solución es recuperar mejor, no meter más texto.

---

## 5. Recomendaciones (por impacto)

**(a) Datos que p8 debe confirmar**
1. ¿Gestiona p8 planos y licencias? (afecta `requisitos_construccion` y 3 preguntas trampa).
2. ¿Se comparten referencias o fotos de obras? (`experiencia`, `fotos_obras`).
3. ¿Qué cuenta como «zona aledaña» con visita gratis? (Timbío, El Tambo, Piendamó, Cajibío…).
4. Formas de pago y anticipo; plazos típicos; horario de atención de WhatsApp; urgencias.
5. Cotización sin visita; presencia del cliente en la visita.
6. Si los nombres de clientes del 03 se pueden decir y cuáles.
7. El significado de «pañete» en p8 (¿placa de yeso o repello?).
8. Garantía sobre materiales que pone p8.

**(b) Contenido general de fuentes externas (con revisión del arquitecto)**
- Promover los borradores `general_de_obra` ya validados: humedad, salitre, grietas, goteras, tipos de teja,
  impermeabilización, drywall, superboard, porcelanato, laminado, vivir durante la obra. Siempre como explicación
  general, sin afirmar que p8 lo hace.
- Agregar canales y bajantes, instalaciones eléctricas de remodelación y enchape de paredes como explicación general
  (hoy no hay nada).

**(c) Sinónimos y reglas de recuperación**
- Verbos de servicio: instalan/instalar/ponen, cambian, arreglan, pintan, enchapan, tumban, desmontan, funden, nivelan.
- Jerga → término del documento: pañetar → repello; enchapar → enchape; la placa → placa de entrepiso; techo falso /
  tabla roca → cielo raso drywall; empaste/masilla → estuco; baldosa → cerámica; meson → mesón; tubo → tubería.
- `zona_rural` fuera del respaldo automático de la política de cobertura (que solo vaya `cobertura_popayan`) o
  reescrita sin asumir la ubicación.
- Quitar «trabajan en» del filtro de cobertura (atrapa «trabajan en alturas»).
- No aplicar la tolerancia de tipeo a palabras de 4 letras (esta → estafa) o exigir longitud parecida.
- `horario_visita` no debería activarse con «qué hora es» ni con el horario de WhatsApp.

**(d) Estructura nueva de la base**

| Campo | Para qué |
|---|---|
| `id` | estable |
| `tema` | servicio, política, proceso, cobertura, glosario |
| `tipo` | `dato_p8` / `explicacion_general` |
| `palabras_clave` y `sinonimos` | incluye jerga y verbos |
| `palabras_excluyentes` | evita colisiones (p. ej. «alturas» excluye cobertura) |
| `respuesta_corta` (≤ 60 tokens) | la que entra a DATOS_EMPRESA |
| `detalle` | para cuando el cliente pide más |
| `fuente` | documento y sección |
| `estado` | aprobado / por_confirmar / borrador |

Límites: 2 entradas de ≤ 60 tokens (≈ 120–150 tokens con encabezado) más una ficha fija opcional de ≤ 120 tokens
cacheable; mantener el tope de 220.

---

## 6. Herramienta de prueba `probar_conocimiento`

Archivo: `apps/chatbot/management/commands/probar_conocimiento.py`. Pruebas:
`apps/chatbot/test_probar_conocimiento.py` (sin red, modelo simulado).

Opciones comunes: `--max N`, `--categoria X` (o prefijo, p. ej. `remodelacion`), `--desde ID` (reanuda y agrega al
mismo `--salida` sin repetir ids), `--salida archivo.csv` (escribe también el `.md`). Si no se da `--salida`, guarda en
`resultados/diagnostico_conocimiento/`.

**Recuperación (sin red; lo que corrió este diagnóstico):**

```powershell
$env:DJANGO_SETTINGS_MODULE="config.settings.development"; $env:DJANGO_SQLITE_PATH="db.mejoras.sqlite3"
$env:CHATBOT_PRECARGAR="0"; $env:LLM_PROVEEDOR="ninguno"
python manage.py probar_conocimiento --lote 100 --salida docs/diagnostico_conocimiento/E_recuperacion.csv
```

`CHATBOT_PRECARGAR=0` evita que el arranque de Django intente precalentar el modelo local antes de que el comando
instale la guarda de red.

**Nube (la corre el desarrollador):** camino real del chat (`POST /chatbot/api/mensaje/`, modo conductor), una
conversación nueva por pregunta. Se niega si `LLM_PROVEEDOR` no es `nube` o falta la clave o la configuración; nunca
muestra ni guarda la clave. Espera entre preguntas (por defecto, `60 × tokens por pregunta / (90 % de TPM)` ≈ 31 s),
espera si el minuto está lleno, reintenta 2 veces ante 429 o plazo vencido (60 s, 120 s) y, si se agota el cupo
diario de todos los modelos, se detiene e imprime la orden exacta para reanudar.

```powershell
$env:DJANGO_SETTINGS_MODULE="config.settings.development"; $env:DJANGO_SQLITE_PATH="db.mejoras.sqlite3"
$env:LLM_PROVEEDOR="nube"; $env:CHATBOT_PRECARGAR="0"
python manage.py probar_conocimiento --modo nube --max 55 --salida resultados/diagnostico_conocimiento/nube.csv
# Al día siguiente, desde el id que indique el corte:
python manage.py probar_conocimiento --modo nube --desde R056 --max 55 --salida resultados/diagnostico_conocimiento/nube.csv
```

Salida: CSV y Markdown con `id, categoria, grupo, pregunta, tipo_esperado, hechos_clave, entradas_recuperadas,
respuesta, botones, modelo, latencia_ms, origen, motivo, rechazos_validador, tokens_contados, intentos, juicio`
(«juicio» queda vacío para la revisión manual). Las corridas usan la base `db.mejoras.sqlite3` (crean una
conversación por pregunta).

**Tiempo estimado:** ~3.000 tokens contados por pregunta (entrada ~2.200 + salida ~150 + algún reintento) → ~31 s por
pregunta por el límite de 6.500 TPM. Con un solo modelo, el cupo diario de 180.000 tokens alcanza para ~55–60
preguntas: **las 300 necesitan ~5 días-modelo** (~30 min de reloj por día). Con 3 modelos en `LLM_NUBE_MODELOS` baja a
~2 días. Para una primera lectura basta `--categoria remodelacion` (48) o los grupos R y T.

## Después de N16 (6-dic-2026)

Correcciones con las respuestas del dueño (`docs/fuentes_p8_2026-12/respuestas_dueno_2026-12-06.md`). Detalle completo
en `diagnostico_conocimiento/F_despues_N16.md` y `.csv`. Se midió sin red, en 3 lotes, con el banco v2
(`tests/diagnostico/banco_preguntas_v2.csv`: el v1 con 59 filas que las respuestas del dueño ya cubren).

| Clase | N15 (v1) | Antes de N16 (v2) | Después de N16 (v2) |
|---|---|---|---|
| ACIERTO | 42 | 40 | 110 |
| FALLO | 76 | 105 | 52 |
| COLISION | 15 | 15 | 17 |
| SIN_DATO_CORRECTO | 147 | 118 | 121 |
| RIESGO | 18 | 16 | 0 |

- RIESGO de `experiencia`, `requisitos_construccion` y `zona_rural`: 0, porque los textos se reescribieron con lo que
  confirmó el dueño.
- Colisiones por «trabajan en», «afuera» y «está»: 0. Lo mismo para «¿qué hora es?».
- Lo que se cambió en la búsqueda:
  - sinónimos y jerga (canaleta, gotera, pañete, tabla roca, baldosa…) y verbos de servicio;
  - `paniete_yeso` como entrada propia;
  - sin tolerancia de tipeo para palabras de 4 letras o con largos que difieren en más de 1 (umbral 0,82);
  - campos opcionales `sinonimos`, `palabras_excluyentes` y `respuesta_corta`;
  - `zona_rural` fuera del respaldo de cobertura.
- Quedan 17 colisiones: 6 ya eran colisiones en N15 y 3 eran RIESGO (T016, C021, C027). Las nuevas vienen de la lista de servicios, que llega por «pintura»,
  «humedad» o «ventana». Nunca es coincidencia fuerte: solo entra a DATOS_EMPRESA.
