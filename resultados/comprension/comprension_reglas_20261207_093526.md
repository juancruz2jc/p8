# Comprensión — proveedor «reglas» — 2026-12-07 09:35

Celdas de dimensión: aciertos/falsos positivos/omisiones. «Frases OK»: las cuatro dimensiones correctas (contra la lectura principal o una alternativa aceptada).

## desarrollo

| Categoría | Frases | OK | Servicios | Medidas | Intención | Frustración |
|---|---|---|---|---|---|---|
| correccion | 5 | 4 (80 %) | 1/0/0 | 1/1/1 | 4/1/1 | 0/0/0 |
| enclitico | 6 | 5 (83 %) | 6/0/1 | 0/0/0 | 6/0/0 | 0/0/0 |
| flujo | 6 | 6 (100 %) | 0/0/0 | 0/0/0 | 6/0/0 | 0/0/0 |
| frustracion | 6 | 4 (66 %) | 2/0/0 | 1/0/0 | 4/1/2 | 4/0/2 |
| fuera_de_tema | 5 | 2 (40 %) | 0/0/0 | 0/0/0 | 2/2/3 | 0/0/0 |
| medida | 8 | 7 (87 %) | 4/0/0 | 8/0/1 | 7/0/1 | 0/0/0 |
| multiple | 7 | 4 (57 %) | 10/0/4 | 0/0/0 | 6/0/1 | 0/0/0 |
| negacion | 5 | 0 (0 %) | 1/2/4 | 0/0/0 | 4/0/1 | 0/0/0 |
| persona | 5 | 4 (80 %) | 0/0/0 | 0/0/0 | 4/1/1 | 0/0/0 |
| precio | 6 | 5 (83 %) | 2/0/1 | 0/0/0 | 6/0/0 | 0/0/0 |
| quitar | 5 | 5 (100 %) | 6/0/0 | 0/0/0 | 5/0/0 | 0/0/0 |
| regional | 7 | 3 (42 %) | 5/1/3 | 0/0/0 | 6/1/1 | 0/0/0 |
| ruido | 5 | 3 (60 %) | 0/0/0 | 0/0/0 | 3/0/2 | 0/0/0 |
| tipeo | 7 | 6 (85 %) | 7/0/1 | 0/0/0 | 6/0/1 | 0/0/0 |
| vaguedad | 5 | 3 (60 %) | 0/1/0 | 0/0/0 | 4/0/1 | 0/0/0 |
| TOTAL | 88 | 61 (69 %) | 44/4/14 | 10/1/2 | 73/6/15 | 4/0/2 |

## reservada

| Categoría | Frases | OK | Servicios | Medidas | Intención | Frustración |
|---|---|---|---|---|---|---|
| correccion | 5 | 2 (40 %) | 0/1/1 | 1/0/0 | 3/1/2 | 0/0/0 |
| enclitico | 6 | 6 (100 %) | 7/0/0 | 0/0/0 | 6/0/0 | 0/0/0 |
| flujo | 6 | 5 (83 %) | 0/0/0 | 0/0/0 | 5/1/1 | 0/0/0 |
| frustracion | 6 | 3 (50 %) | 0/0/1 | 0/0/0 | 3/0/3 | 3/0/2 |
| fuera_de_tema | 5 | 3 (60 %) | 0/0/0 | 0/0/0 | 3/1/2 | 0/1/0 |
| medida | 8 | 4 (50 %) | 3/0/2 | 6/2/2 | 4/4/4 | 0/0/0 |
| multiple | 7 | 3 (42 %) | 8/0/7 | 0/0/0 | 4/1/3 | 0/0/0 |
| negacion | 5 | 0 (0 %) | 1/1/4 | 0/0/0 | 1/0/4 | 0/0/0 |
| persona | 5 | 4 (80 %) | 0/0/0 | 0/0/0 | 5/0/0 | 0/0/1 |
| precio | 6 | 5 (83 %) | 3/0/0 | 0/0/0 | 5/1/1 | 0/0/0 |
| quitar | 5 | 4 (80 %) | 4/0/1 | 0/0/0 | 4/0/1 | 0/0/0 |
| regional | 7 | 5 (71 %) | 4/0/2 | 0/0/0 | 6/1/1 | 0/0/0 |
| ruido | 5 | 2 (40 %) | 0/0/0 | 0/0/0 | 2/1/3 | 0/0/0 |
| tipeo | 7 | 7 (100 %) | 7/0/0 | 0/0/0 | 7/0/0 | 0/0/0 |
| vaguedad | 5 | 2 (40 %) | 1/0/0 | 0/0/0 | 2/0/3 | 0/0/0 |
| TOTAL | 88 | 55 (62 %) | 38/2/18 | 7/2/2 | 60/11/28 | 3/1/3 |

## TODAS

| Categoría | Frases | OK | Servicios | Medidas | Intención | Frustración |
|---|---|---|---|---|---|---|
| TOTAL | 176 | 116 (65 %) | 82/6/32 | 17/3/4 | 133/17/43 | 7/1/5 |

## Frases que fallan

| Id | Categoría | Texto | Falla en | Esperado | Reglas dicen |
|---|---|---|---|---|---|
| D006 | tipeo | me ayudan con el sielo raso del cuarto | servicios, intencion | cotizar; srv=cielo_raso; med=- | desconocido; srv=-; med=- |
| D008 | regional | quiero echarle una manito de pintura a la casita | servicios | cotizar; srv=pintura; med=- | cotizar; srv=-; med=- |
| D009 | regional | toca resanar las paredes y darles una pintadita | servicios | cotizar; srv=estuco,pintura; med=- | cotizar; srv=estuco; med=- |
| D013 | regional | me cotizan un closecito para la pieza? | intencion | cotizar; srv=muebles; med=- | pregunta_empresa; srv=cocina|muebles; med=- |
| D014 | regional | quiero poner piso en la piecita del fondo | servicios | cotizar; srv=pisos; med=- | cotizar; srv=paredes|pintura; med=- |
| D017 | enclitico | el piso del baño, quiero cambiarlo | servicios | cotizar; srv=pisos; med=- | cotizar; srv=-; med=- |
| D023 | multiple | remodelar la cocina y el baño | servicios | cotizar; srv=cocina,banos; med=- | cotizar; srv=cocina; med=- |
| D024 | multiple | cambiar puertas y ventanas | servicios | cotizar; srv=puertas,ventanas; med=- | cotizar; srv=puertas; med=- |
| D025 | multiple | estuco y pintura para toda la casa | servicios, intencion | cotizar; srv=estuco,pintura; med=- | desconocido; srv=-; med=- |
| D028 | negacion | no quiero pintar, solo enchapar | servicios | cotizar; srv=ceramica; med=- | quitar; srv=pintura,ceramica; med=- |
| D029 | negacion | no es el piso, son las paredes | servicios, intencion | corregir; srv=paredes; med=- | desconocido; srv=-; med=- |
| D030 | negacion | pintura no, lo que necesito es estuco | servicios | cotizar; srv=estuco; med=- | cotizar; srv=-; med=- |
| D031 | negacion | no necesito cielo raso, solo el piso | servicios | cotizar; srv=pisos; med=- | cotizar; srv=-; med=- |
| D032 | negacion | no tengo baño que remodelar, es la cocina | servicios | cotizar; srv=cocina; med=- | cotizar; srv=banos; med=- |
| D036 | correccion | no eran 20 metros, eran 25 | medidas, intencion | corregir; srv=-; med=25→? | dar_medida; srv=-; med=20→? |
| D046 | frustracion | que bot tan malo | intencion, frustracion | frustracion; srv=-; med=-; frustración | pregunta_empresa; srv=-; med=- |
| D047 | frustracion | ya te di el numero | intencion, frustracion | frustracion; srv=-; med=-; frustración | desconocido; srv=-; med=- |
| D051 | vaguedad | la casa está muy deteriorada | intencion | cotizar; srv=-; med=- | desconocido; srv=-; med=- |
| D052 | vaguedad | quiero dejar bonito el apartamento | servicios | cotizar; srv=-; med=- | cotizar; srv=banos; med=- |
| D061 | medida | treinta metros cuadrados | medidas, intencion | dar_medida; srv=-; med=30→? | desconocido; srv=-; med=- |
| D063 | precio | q precio tiene el metro de porcelanato | servicios | precio; srv=pisos; med=- | precio; srv=-; med=- |
| D072 | persona | hay algun humano por ahi? | intencion | persona; srv=-; med=- | pregunta_empresa; srv=-; med=- |
| D074 | fuera_de_tema | quien gano el partido ayer | intencion | fuera_de_tema; srv=-; med=- | pregunta_empresa; srv=-; med=- |
| D076 | fuera_de_tema | me recomiendas un buen restaurante en popayan | intencion | fuera_de_tema; srv=-; med=- | desconocido; srv=-; med=- |
| D077 | fuera_de_tema | cual es la capital de francia | intencion | fuera_de_tema; srv=-; med=- | pregunta_empresa; srv=-; med=- |
| D079 | ruido | jajaja | intencion | ruido; srv=-; med=- | desconocido; srv=-; med=- |
| D081 | ruido | asdfgh | intencion | ruido; srv=-; med=- | desconocido; srv=-; med=- |
| R010 | regional | hay un escape de agua en la cocina, me ayudan? | servicios, intencion | cotizar; srv=plomeria; med=- | pregunta_empresa; srv=-; med=- |
| R012 | regional | quiero que me hagan una enchapadita en el lavadero | servicios | cotizar; srv=ceramica; med=- | cotizar; srv=-; med=- |
| R021 | multiple | piso porcelanato en la sala y pintura en los cuartos | servicios, intencion | cotizar; srv=pisos,pintura; med=- | desconocido; srv=-; med=- |
| R023 | multiple | necesito cambiar la tuberia y el cableado de la casa | servicios | cotizar; srv=plomeria,electricidad; med=- | cotizar; srv=plomeria; med=- |
| R024 | multiple | meson de granito y muebles de cocina | servicios, intencion | cotizar; srv=mesones,muebles; med=- | desconocido; srv=-; med=- |
| R026 | multiple | cielo raso en pvc y piso laminado para el estudio | servicios, intencion | cotizar; srv=cielo_raso,pisos; med=- | pregunta_empresa; srv=-; med=- |
| R028 | negacion | no quiero cambiar la ceramica, solo pintar | servicios | cotizar; srv=pintura; med=- | cotizar; srv=ceramica,pintura; med=- |
| R029 | negacion | ni puertas ni ventanas, solo la fachada | servicios, intencion | cotizar; srv=fachada; med=- | desconocido; srv=-; med=- |
| R030 | negacion | no es pintura exterior, es por dentro | servicios, intencion | corregir; srv=pintura; med=- | desconocido; srv=-; med=- |
| R031 | negacion | no me interesa el meson, solo los gabinetes | servicios, intencion | cotizar; srv=muebles; med=- | desconocido; srv=-; med=- |
| R032 | negacion | nada de demolicion, solo repello | servicios, intencion | cotizar; srv=repello; med=- | desconocido; srv=-; med=- |
| R034 | correccion | mi nombre está mal escrito, es Andrés con tilde | intencion | corregir; srv=-; med=- | desconocido; srv=-; med=- |
| R036 | correccion | en vez de pintura quiero estuco | servicios | corregir; srv=estuco; med=- | cotizar; srv=pintura; med=- |
| R037 | correccion | lo de la sala eran 18 m2, no 80 | intencion | corregir; srv=-; med=18→? | dar_medida; srv=-; med=18→? |
| R040 | quitar | eliminemos la pintura exterior | servicios, intencion | quitar; srv=pintura; med=- | desconocido; srv=-; med=- |
| R043 | frustracion | uff esto es muy complicado | intencion, frustracion | frustracion; srv=-; med=-; frustración | desconocido; srv=-; med=- |
| R046 | frustracion | te acabo de decir que es la cocina | servicios, intencion, frustracion | cotizar; srv=cocina; med=-; frustración | desconocido; srv=-; med=- |
| R047 | frustracion | pff ya | intencion | frustracion; srv=-; med=-; frustración | desconocido; srv=-; med=- |
| R049 | vaguedad | me pueden ayudar con unos arreglos? | intencion | cotizar; srv=-; med=- | desconocido; srv=-; med=- |
| R051 | vaguedad | la cocina está muy vieja | intencion | cotizar; srv=cocina; med=- | desconocido; srv=-; med=- |
| R053 | vaguedad | hay unas grietas en la pared | intencion | cotizar; srv=-; med=- | desconocido; srv=-; med=- |
| R054 | medida | como 50 mts | intencion | dar_medida; srv=-; med=50→? | pregunta_empresa; srv=-; med=50→? |
| R056 | medida | cielo raso para 18 metros cuadrados | servicios, medidas, intencion | cotizar; srv=cielo_raso; med=18→cielo_raso | dar_medida; srv=-; med=18→? |
| R057 | medida | no se, unos 20 o 30 metros | intencion | dar_medida; srv=-; med=30→? | no_se; srv=-; med=30→? |
| R059 | medida | piso para 45m2 | servicios, medidas, intencion | cotizar; srv=pisos; med=45→pisos | dar_medida; srv=-; med=45→? |
| R063 | precio | cuanto cobran por la visita? | intencion | pregunta_empresa; srv=-; med=- | fuera_de_tema; srv=-; med=- |
| R071 | persona | no quiero hablar con un robot | frustracion | persona; srv=-; med=-; frustración | persona; srv=-; med=- |
| R074 | fuera_de_tema | necesito un abogado | intencion, frustracion | fuera_de_tema; srv=-; med=- | frustracion; srv=-; med=-; frustración |
| R075 | fuera_de_tema | me ayudas con una tarea de matematicas | intencion | fuera_de_tema; srv=-; med=- | desconocido; srv=-; med=- |
| R080 | ruido | hmm | intencion | ruido; srv=-; med=- | desconocido; srv=-; med=- |
| R081 | ruido | ok gracias | intencion | ruido; srv=-; med=- | saludo; srv=-; med=- |
| R082 | ruido | xd | intencion | ruido; srv=-; med=- | desconocido; srv=-; med=- |
| R087 | flujo | la visita tiene costo? | intencion | pregunta_empresa; srv=-; med=- | precio; srv=-; med=- |
