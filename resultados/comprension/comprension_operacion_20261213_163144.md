# Comprensión — proveedor «operacion» — 2026-12-13 16:31

Celdas de dimensión: aciertos/falsos positivos/omisiones. «Frases OK»: las cuatro dimensiones correctas (contra la lectura principal o una alternativa aceptada).

## desarrollo

| Categoría | Frases | OK | Servicios | Medidas | Intención | Frustración |
|---|---|---|---|---|---|---|
| correccion | 5 | 0 (0 %) | 0/0/0 | 0/0/2 | 0/0/5 | 0/0/0 |
| enclitico | 6 | 5 (83 %) | 6/0/1 | 0/0/0 | 6/0/0 | 0/0/0 |
| flujo | 6 | 3 (50 %) | 0/0/0 | 0/0/0 | 3/2/3 | 0/0/0 |
| frustracion | 6 | 3 (50 %) | 2/0/0 | 0/0/1 | 4/1/2 | 4/0/2 |
| fuera_de_tema | 5 | 1 (20 %) | 0/0/0 | 0/0/0 | 1/0/4 | 0/0/0 |
| medida | 8 | 6 (75 %) | 4/0/0 | 7/0/2 | 6/1/2 | 0/0/0 |
| multiple | 7 | 6 (85 %) | 12/0/2 | 0/0/0 | 7/0/0 | 0/0/0 |
| negacion | 5 | 1 (20 %) | 4/3/1 | 0/0/0 | 5/0/0 | 0/0/0 |
| persona | 5 | 4 (80 %) | 0/0/0 | 0/0/0 | 5/0/0 | 0/1/0 |
| precio | 6 | 0 (0 %) | 2/0/1 | 0/0/0 | 1/3/5 | 0/1/0 |
| quitar | 5 | 0 (0 %) | 2/0/4 | 0/0/0 | 0/3/5 | 0/0/0 |
| regional | 7 | 5 (71 %) | 6/1/2 | 0/0/0 | 7/0/0 | 0/0/0 |
| ruido | 5 | 0 (0 %) | 0/0/0 | 0/0/0 | 0/0/5 | 0/0/0 |
| tipeo | 7 | 6 (85 %) | 7/0/1 | 0/0/0 | 7/0/0 | 0/0/0 |
| vaguedad | 5 | 3 (60 %) | 0/1/0 | 0/0/0 | 4/0/1 | 0/0/0 |
| TOTAL | 88 | 43 (48 %) | 45/5/12 | 7/0/5 | 56/10/32 | 4/2/2 |

## reservada

| Categoría | Frases | OK | Servicios | Medidas | Intención | Frustración |
|---|---|---|---|---|---|---|
| correccion | 5 | 0 (0 %) | 1/1/0 | 1/0/0 | 1/1/4 | 0/0/0 |
| enclitico | 6 | 6 (100 %) | 8/0/0 | 0/0/0 | 6/0/0 | 0/0/0 |
| flujo | 6 | 2 (33 %) | 0/0/0 | 0/0/0 | 3/1/3 | 0/1/0 |
| frustracion | 6 | 3 (50 %) | 0/0/1 | 0/0/0 | 3/0/3 | 3/0/2 |
| fuera_de_tema | 5 | 1 (20 %) | 0/0/0 | 0/0/0 | 1/1/4 | 0/1/0 |
| medida | 8 | 5 (62 %) | 5/0/0 | 5/0/2 | 5/0/3 | 0/0/0 |
| multiple | 7 | 4 (57 %) | 11/0/4 | 0/0/0 | 5/2/2 | 0/0/0 |
| negacion | 5 | 2 (40 %) | 3/1/2 | 0/0/0 | 4/0/1 | 0/0/0 |
| persona | 5 | 4 (80 %) | 0/0/0 | 0/0/0 | 4/0/1 | 1/0/0 |
| precio | 6 | 2 (33 %) | 2/0/1 | 0/0/0 | 2/3/4 | 0/0/0 |
| quitar | 5 | 0 (0 %) | 1/0/4 | 0/0/0 | 0/2/5 | 0/0/0 |
| regional | 7 | 5 (71 %) | 4/0/2 | 0/0/0 | 5/2/2 | 0/0/0 |
| ruido | 5 | 0 (0 %) | 0/0/0 | 0/0/0 | 0/0/5 | 0/0/0 |
| tipeo | 7 | 7 (100 %) | 7/0/0 | 0/0/0 | 7/0/0 | 0/0/0 |
| vaguedad | 5 | 3 (60 %) | 1/0/0 | 0/0/0 | 3/2/2 | 0/0/0 |
| TOTAL | 88 | 44 (50 %) | 43/2/14 | 6/0/2 | 49/14/39 | 4/2/2 |

## TODAS

| Categoría | Frases | OK | Servicios | Medidas | Intención | Frustración |
|---|---|---|---|---|---|---|
| TOTAL | 176 | 87 (49 %) | 88/7/26 | 13/0/7 | 105/24/71 | 8/4/4 |

## Frases que fallan

| Id | Categoría | Texto | Falla en | Esperado | Reglas dicen |
|---|---|---|---|---|---|
| D006 | tipeo | me ayudan con el sielo raso del cuarto | servicios | cotizar; srv=cielo_raso; med=- | cotizar; srv=-; med=- |
| D009 | regional | toca resanar las paredes y darles una pintadita | servicios | cotizar; srv=estuco,pintura; med=- | cotizar; srv=estuco; med=- |
| D014 | regional | quiero poner piso en la piecita del fondo | servicios | cotizar; srv=pisos; med=- | cotizar; srv=paredes|pintura; med=- |
| D017 | enclitico | el piso del baño, quiero cambiarlo | servicios | cotizar; srv=pisos; med=- | cotizar; srv=-; med=- |
| D025 | multiple | estuco y pintura para toda la casa | servicios | cotizar; srv=estuco,pintura; med=- | cotizar; srv=-; med=- |
| D028 | negacion | no quiero pintar, solo enchapar | servicios | cotizar; srv=ceramica; med=- | cotizar; srv=pintura,ceramica; med=- |
| D029 | negacion | no es el piso, son las paredes | servicios | corregir; srv=paredes; med=- | cotizar; srv=-; med=- |
| D031 | negacion | no necesito cielo raso, solo el piso | servicios | cotizar; srv=pisos; med=- | cotizar; srv=cielo_raso,pisos; med=- |
| D032 | negacion | no tengo baño que remodelar, es la cocina | servicios | cotizar; srv=cocina; med=- | cotizar; srv=banos,cocina; med=- |
| D033 | correccion | perdon, me equivoque, son 35 metros no 30 | medidas, intencion | corregir; srv=-; med=35→? | desconocido; srv=-; med=- |
| D034 | correccion | corrijo: mi celular es 3104567890 | intencion | corregir; srv=-; med=- | desconocido; srv=-; med=- |
| D035 | correccion | escribí mal el correo | intencion | corregir; srv=-; med=- | desconocido; srv=-; med=- |
| D036 | correccion | no eran 20 metros, eran 25 | medidas, intencion | corregir; srv=-; med=25→? | desconocido; srv=-; med=- |
| D037 | correccion | me confundí, es el baño de arriba no el de abajo | intencion | corregir; srv=-; med=- | desconocido; srv=-; med=- |
| D038 | quitar | mejor quita la pintura | servicios, intencion | quitar; srv=pintura; med=- | desconocido; srv=-; med=- |
| D039 | quitar | olvida lo del enchape | servicios, intencion | quitar; srv=ceramica; med=- | cotizar; srv=-; med=- |
| D040 | quitar | ya no quiero el cielo raso | intencion | quitar; srv=cielo_raso; med=- | cotizar; srv=cielo_raso; med=- |
| D041 | quitar | saca las ventanas de la cotizacion | intencion | quitar; srv=ventanas; med=- | cotizar; srv=ventanas; med=- |
| D042 | quitar | cancela lo de la puerta, solo dejemos el piso | servicios, intencion | quitar; srv=puertas,pisos; med=- | desconocido; srv=-; med=- |
| D046 | frustracion | que bot tan malo | intencion, frustracion | frustracion; srv=-; med=-; frustración | desconocido; srv=-; med=- |
| D047 | frustracion | ya te di el numero | intencion, frustracion | frustracion; srv=-; med=-; frustración | pregunta_empresa; srv=-; med=- |
| D048 | frustracion | 30 metros, ya lo dije dos veces | medidas | dar_medida; srv=-; med=30→?; frustración | frustracion; srv=-; med=-; frustración |
| D051 | vaguedad | la casa está muy deteriorada | intencion | cotizar; srv=-; med=- | desconocido; srv=-; med=- |
| D052 | vaguedad | quiero dejar bonito el apartamento | servicios | cotizar; srv=-; med=- | cotizar; srv=banos; med=- |
| D056 | medida | unos 25 metros | medidas, intencion | dar_medida; srv=-; med=25→? | desconocido; srv=-; med=- |
| D061 | medida | treinta metros cuadrados | medidas, intencion | dar_medida; srv=-; med=30→? | cotizar; srv=-; med=- |
| D062 | precio | cuanto cuesta pintar una sala? | intencion | precio; srv=pintura; med=- | cotizar; srv=pintura; med=- |
| D063 | precio | q precio tiene el metro de porcelanato | servicios | precio; srv=pisos; med=- | precio; srv=-; med=- |
| D064 | precio | y eso cuanto me sale? | intencion | precio; srv=-; med=- | cotizar; srv=-; med=- |
| D065 | precio | cuanto vale? | intencion | precio; srv=-; med=- | desconocido; srv=-; med=- |
| D066 | precio | me da un estimado de lo que costaría? | intencion | precio; srv=-; med=- | desconocido; srv=-; med=- |
| D067 | precio | es muy caro enchapar un baño? | intencion, frustracion | precio; srv=ceramica; med=- | cotizar; srv=ceramica; med=-; frustración |
| D072 | persona | hay algun humano por ahi? | frustracion | persona; srv=-; med=- | persona; srv=-; med=-; frustración |
| D074 | fuera_de_tema | quien gano el partido ayer | intencion | fuera_de_tema; srv=-; med=- | desconocido; srv=-; med=- |
| D075 | fuera_de_tema | venden cemento? | intencion | fuera_de_tema; srv=-; med=- | desconocido; srv=-; med=- |
| D076 | fuera_de_tema | me recomiendas un buen restaurante en popayan | intencion | fuera_de_tema; srv=-; med=- | desconocido; srv=-; med=- |
| D077 | fuera_de_tema | cual es la capital de francia | intencion | fuera_de_tema; srv=-; med=- | desconocido; srv=-; med=- |
| D078 | ruido | hola | intencion | saludo; srv=-; med=- | desconocido; srv=-; med=- |
| D079 | ruido | jajaja | intencion | ruido; srv=-; med=- | desconocido; srv=-; med=- |
| D080 | ruido | ? | intencion | ruido; srv=-; med=- | desconocido; srv=-; med=- |
| D081 | ruido | asdfgh | intencion | ruido; srv=-; med=- | desconocido; srv=-; med=- |
| D082 | ruido | 👍 | intencion | ruido; srv=-; med=- | desconocido; srv=-; med=- |
| D083 | flujo | sí, sigamos | intencion | avanzar; srv=-; med=- | cotizar; srv=-; med=- |
| D085 | flujo | no sé | intencion | no_se; srv=-; med=- | cotizar; srv=-; med=- |
| D086 | flujo | ni idea de cuantos metros son | intencion | no_se; srv=-; med=- | desconocido; srv=-; med=- |
| R010 | regional | hay un escape de agua en la cocina, me ayudan? | servicios, intencion | cotizar; srv=plomeria; med=- | pregunta_empresa; srv=-; med=- |
| R012 | regional | quiero que me hagan una enchapadita en el lavadero | servicios, intencion | cotizar; srv=ceramica; med=- | pregunta_empresa; srv=-; med=- |
| R021 | multiple | piso porcelanato en la sala y pintura en los cuartos | servicios | cotizar; srv=pisos,pintura; med=- | cotizar; srv=pisos; med=- |
| R024 | multiple | meson de granito y muebles de cocina | servicios, intencion | cotizar; srv=mesones,muebles; med=- | pregunta_empresa; srv=cocina|mesones; med=- |
| R026 | multiple | cielo raso en pvc y piso laminado para el estudio | servicios, intencion | cotizar; srv=cielo_raso,pisos; med=- | pregunta_empresa; srv=-; med=- |
| R028 | negacion | no quiero cambiar la ceramica, solo pintar | servicios | cotizar; srv=pintura; med=- | cotizar; srv=ceramica,pintura; med=- |
| R029 | negacion | ni puertas ni ventanas, solo la fachada | servicios | cotizar; srv=fachada; med=- | cotizar; srv=-; med=- |
| R030 | negacion | no es pintura exterior, es por dentro | servicios, intencion | corregir; srv=pintura; med=- | desconocido; srv=-; med=- |
| R033 | correccion | quiero cambiar mi numero de telefono | intencion | corregir; srv=-; med=- | desconocido; srv=-; med=- |
| R034 | correccion | mi nombre está mal escrito, es Andrés con tilde | intencion | corregir; srv=-; med=- | desconocido; srv=-; med=- |
| R035 | correccion | puse mal la direccion | intencion | corregir; srv=-; med=- | desconocido; srv=-; med=- |
| R036 | correccion | en vez de pintura quiero estuco | servicios | corregir; srv=estuco; med=- | cotizar; srv=estuco|paredes,pintura; med=- |
| R037 | correccion | lo de la sala eran 18 m2, no 80 | intencion | corregir; srv=-; med=18→? | dar_medida; srv=-; med=18→? |
| R038 | quitar | pensandolo bien no voy a hacer lo de la cocina | intencion | quitar; srv=cocina; med=- | cotizar; srv=cocina; med=- |
| R039 | quitar | quitale el meson | servicios, intencion | quitar; srv=mesones; med=- | cotizar; srv=-; med=- |
| R040 | quitar | eliminemos la pintura exterior | servicios, intencion | quitar; srv=pintura; med=- | desconocido; srv=-; med=- |
| R041 | quitar | borra el repello, eso ya lo hice yo | servicios, intencion | quitar; srv=repello; med=- | desconocido; srv=-; med=- |
| R042 | quitar | descarta la demolicion | servicios, intencion | quitar; srv=demolicion; med=- | desconocido; srv=-; med=- |
| R043 | frustracion | uff esto es muy complicado | intencion, frustracion | frustracion; srv=-; med=-; frustración | desconocido; srv=-; med=- |
| R046 | frustracion | te acabo de decir que es la cocina | servicios, intencion, frustracion | cotizar; srv=cocina; med=-; frustración | desconocido; srv=-; med=- |
| R047 | frustracion | pff ya | intencion | frustracion; srv=-; med=-; frustración | desconocido; srv=-; med=- |
| R051 | vaguedad | la cocina está muy vieja | intencion | cotizar; srv=cocina; med=- | pregunta_empresa; srv=-; med=- |
| R053 | vaguedad | hay unas grietas en la pared | intencion | cotizar; srv=-; med=- | pregunta_empresa; srv=-; med=- |
| R054 | medida | como 50 mts | medidas, intencion | dar_medida; srv=-; med=50→? | desconocido; srv=-; med=- |
| R057 | medida | no se, unos 20 o 30 metros | intencion | dar_medida; srv=-; med=30→? | desconocido; srv=-; med=- |
| R060 | medida | el muro mide 8 metros de largo | medidas, intencion | dar_medida; srv=-; med=8→? | desconocido; srv=-; med=- |
| R062 | precio | a como el metro de estuco | servicios, intencion | precio; srv=estuco; med=- | desconocido; srv=-; med=- |
| R064 | precio | cuanto me sale todo? | intencion | precio; srv=-; med=- | cotizar; srv=-; med=- |
| R065 | precio | que valor tiene cambiar una puerta | intencion | precio; srv=puertas; med=- | cotizar; srv=puertas; med=- |
| R067 | precio | valor aproximado para remodelar la cocina | intencion | precio; srv=cocina; med=- | cotizar; srv=cocina; med=- |
| R069 | persona | me das un numero para llamar? | intencion | persona; srv=-; med=- | desconocido; srv=-; med=- |
| R074 | fuera_de_tema | necesito un abogado | intencion, frustracion | fuera_de_tema; srv=-; med=- | frustracion; srv=-; med=-; frustración |
| R075 | fuera_de_tema | me ayudas con una tarea de matematicas | intencion | fuera_de_tema; srv=-; med=- | desconocido; srv=-; med=- |
| R076 | fuera_de_tema | cuanto vale un arriendo en popayan | intencion | fuera_de_tema; srv=-; med=- | desconocido; srv=-; med=- |
| R077 | fuera_de_tema | hacen trasteos? | intencion | fuera_de_tema; srv=-; med=- | desconocido; srv=-; med=- |
| R078 | ruido | buenas tardes | intencion | saludo; srv=-; med=- | desconocido; srv=-; med=- |
| R079 | ruido | ... | intencion | ruido; srv=-; med=- | desconocido; srv=-; med=- |
| R080 | ruido | hmm | intencion | ruido; srv=-; med=- | desconocido; srv=-; med=- |
| R081 | ruido | ok gracias | intencion | ruido; srv=-; med=- | desconocido; srv=-; med=- |
| R082 | ruido | xd | intencion | ruido; srv=-; med=- | desconocido; srv=-; med=- |
| R083 | flujo | listo, continuemos | intencion | avanzar; srv=-; med=- | cotizar; srv=-; med=- |
| R085 | flujo | no se cuanto mide | intencion | no_se; srv=-; med=- | desconocido; srv=-; med=- |
| R086 | flujo | no tengo idea | intencion | no_se; srv=-; med=- | desconocido; srv=-; med=- |
| R088 | flujo | cuanto se demoran en hacer el trabajo? | frustracion | pregunta_empresa; srv=-; med=- | pregunta_empresa; srv=-; med=-; frustración |
