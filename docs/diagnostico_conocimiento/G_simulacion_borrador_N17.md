# G — Simulación del borrador de servicios (N17)

> GUÍA DE MANTENIMIENTO — docs/diagnostico_conocimiento/G_simulacion_borrador_N17.md
> Qué pasaría con el banco v2 (tests/diagnostico/banco_preguntas_v2.csv, 300 preguntas) si las 39 entradas de
> docs/conocimiento_propuesto/servicios_borrador.json se cargaran como aprobadas. (N25 lo cargó: ver
> H_carga_servicios_N25.md.) En N17 el borrador NO estaba cargado:
> la simulación arma una copia temporal fuera del repositorio y la borra al terminar; conocimiento_p8.json no
> cambia. Script: tests/diagnostico/simular_borrador_servicios.py. Detalle por pregunta:
> G_simulacion_borrador_N17.csv (borrador final) y G_simulacion_borrador_N17_v1.csv (primera versión).

## Cómo se mide

- Cada entrada del borrador se carga con su `respuesta_corta` como texto aprobado y con sus palabras clave,
  sinónimos y excluyentes.
- Una entrada del borrador cuenta como aceptable en una fila si la fila ya esperaba la entrada actual
  equivalente (p. ej. `srv_cielos_rasos` ↔ `cielo_raso_materiales`, construcción ↔ `fases_construccion`) o si la
  categoría de la fila (solo grupos R y N) es de esa familia (p. ej. `remodelacion_cielos` → `srv_cielos_rasos`).
  En las filas T (trampa) y C (conversación) una entrada del borrador siempre es colisión.
- «Base» es el árbol actual sin el borrador, ya con las respuestas de la segunda ronda (N17-A). Difiere de la línea
  de N16 en una fila (+1 ACIERTO). Para eso: el banco v2 se actualizó con esas respuestas (R063, R103, T007, T011,
  T038) y `duracion_obra` excluye «garantía», «reclamo» y «cotización».

## Totales

| Medición | ACIERTO | FALLO | COLISIÓN | RIESGO | SIN_DATO_CORRECTO |
|---|---|---|---|---|---|
| N16 (F_despues_N16) | 110 | 52 | 17 | 0 | 121 |
| Base N17 (sin borrador) | 111 | 52 | 17 | 0 | 120 |
| Borrador v1 | 104 | 54 | 31 | 0 | 111 |
| **Borrador final (v3)** | **111** | **52** | **17** | **0** | **120** |

En el borrador final, 39 preguntas que hoy no tienen respuesta de p8 recuperan la entrada correcta del borrador
(columna `familia_correcta_sin_termino`). Ejemplos: «nivelan lotes?», «instalan meson de granito», «hacen piso en
porcelanato» y «desmontan el cielo raso viejo».

Esas preguntas siguen contando como FALLO por una razón del banco: no tienen `entradas_esperadas` porque, cuando
se armó, no había entrada que las respondiera. Si el borrador se aprueba, hay que darles la entrada `srv_*` como
esperada. Así pasarían a ACIERTO.

## Por familia de categoría (ACIERTO/FALLO/COLISIÓN/RIESGO)

| Familia | N16 | Base N17 | Borrador v1 | Borrador final |
|---|---|---|---|---|
| remodelacion_* | 17/30/1/0 | 17/30/1/0 | 15/30/3/0 | 17/30/1/0 |
| construccion_* | 8/5/2/0 | 8/5/2/0 | 8/5/2/0 | 8/5/2/0 |
| no_cubiertos_* | 24/2/4/0 | 24/2/4/0 | 19/7/8/0 | 24/2/4/0 |
| trampa_* | 15/1/4/0 | 16/1/4/0 | 16/1/5/0 | 16/1/4/0 |
| glosario | 5/4/0/0 | 5/4/0/0 | 5/3/1/0 | 5/4/0/0 |
| diferencias_opciones | 1/2/0/0 | 1/2/0/0 | 1/1/2/0 | 1/2/0/0 |
| proceso_visita | 10/3/0/0 | 10/3/0/0 | 10/2/1/0 | 10/3/0/0 |
| urgencias | 1/0/1/0 | 1/0/1/0 | 1/0/2/0 | 1/0/1/0 |
| fuera_de_alcance | 0/0/1/0 | 0/0/1/0 | 0/0/2/0 | 0/0/1/0 |
| conversacional | 0/0/0/0 | 0/0/0/0 | 0/0/1/0 | 0/0/0/0 |
| cobertura, comparaciones, garantia_condiciones, legal, mixtas, objeciones, portafolio, precios_cotizacion, proceso_obra, quejas | sin cambios | sin cambios | sin cambios | sin cambios |

## Colisiones nuevas del borrador v1 y su ajuste

| Fila | Pregunta | Entrada que colisionaba | Ajuste en el borrador final |
|---|---|---|---|
| R002 | si el repello esta bueno toca tumbarlo o ponen la ceramica | srv_repello_estuco | excluyente «ceramica» |
| R005 | mi piso tiene humedad debajo de la ceramica | srv_goteras_impermeabilizacion | excluyente «ceramica» |
| R020 | que es el fondeo | srv_pintura_interior | sin la clave «fondeo» (pregunta de glosario) |
| R044 | granito o cuarzo cual aguanta mas las manchas | srv_mesones | claves de mesón compuestas; excluyentes «cual», «manchas» |
| R088 | tengo que desocupar el cuarto antes de que empiecen | srv_mesones («cuarto»≈«cuarzo») | sin «cuarzo» suelto; excluyente «cuarto» |
| N010, N026 | la placa se filtra… / humedad en la pared del cuarto | srv_mesones (segunda) | lo mismo |
| N009 | impermeabilizan terrazas? | srv_terrazas desplazaba la respuesta | excluyentes de impermeabilización en terrazas |
| N013, N020 | teja / portón en un garaje | srv_garajes | excluyentes «teja», «porton», «reja» en garajes |
| N028, C035 | moho en el techo del baño / y lo del techo? | srv_cubierta_teja | sin «techo» suelto como sinónimo |
| N038 | vidrio templado en la ducha, división de baño | srv_ventanas, srv_aparatos_sanitarios | excluyentes «ducha», «division», «vidrio» |
| N070 | laminado o vinilico cual dura mas | srv_pisos_especiales | excluyentes «cual», «dura mas» |
| N073 | se revento un tubo y se esta inundando la casa | srv_plomeria | excluyentes de urgencia («revento», «inundando»…) |
| N079 | cerramiento en malla eslabonada | srv_cerramiento | excluyentes «malla», «eslabonada», «alambre» |
| N081 | pulen y brillan pisos de marmol | srv_mesones | excluyente «piso(s)»; sin «marmol» suelto |
| T044 | si cancelo me devuelven el anticipo | srv_demolicion («devuelven»≈«demuelen») | sin el sinónimo «demuelen» |
| C026 | tienen vacantes, busco trabajo de pintor | srv_pintura_interior | excluyentes «vacante(s)», «empleo» |

Dos filas del banco no tenían entrada esperada y el borrador las responde bien: R049 (rampas, en la categoría
`remodelacion_fachadas`) y R119 (aparatos de un baño nuevo). Para ellas se ajustó la equivalencia de la simulación,
no el borrador.

Colisiones nuevas en el borrador final: **ninguna**.
