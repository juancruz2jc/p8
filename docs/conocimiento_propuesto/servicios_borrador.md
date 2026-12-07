# Borrador de entradas de servicios (N17)

> GUÍA DE MANTENIMIENTO — docs/conocimiento_propuesto/servicios_borrador.md
> Vista para revisión humana de servicios_borrador.json (mismo contenido). Estado de todas las entradas:
> N25 (6-dic-2026): ajustadas con la sexta ronda del dueño y CARGADAS en conocimiento_p8.json con estado
> «aprobado» (tests/diagnostico/cargar_servicios_borrador.py). Las 8 sin contenido general entran solo con la
> respuesta corta y «sin_detalle». Rampas, red hidrosanitaria y demolición: textos validados por el
> arquitecto (6-dic-2026, N27). Medición: docs/diagnostico_conocimiento/H_carga_servicios_N25.md.

Fuentes: documento 04 (nombres, unidades y numeración; sin precios), 06, 07, los ACTUALIZADO de construcción y
de remodelación (solo actividades incluidas), los servicios 31–40 (04, sección A.11) y la respuesta 1 del dueño
(6-dic-2026). Se excluyen precios, roles internos, nombres de clientes, tarifas de equipos y porcentajes.

Entradas: **39** (remodelación 20, servicios del dueño sin contenido 7, construcción 12).

Servicios del 04 sin entrada: ninguno (R = remodelación, C = construcción).

## Familias

| id | Familia | Servicios del 04 | Falta contenido general |
|---|---|---|---|
| `srv_pisos_ceramica` | Pisos en cerámica (enchape de pisos) | R1, R2, R3, R4 |  |
| `srv_enchape_paredes` | Enchape de paredes | R31, R32, R33 |  |
| `srv_demolicion` | Demolición de paredes | R5 |  |
| `srv_repello_estuco` | Repello y estuco de paredes | R6a, R6b, R6c, R7a, R7b, R7c, R7d, R34, R35 |  |
| `srv_panete_yeso` | Pañete (capa de yeso) | — | sí |
| `srv_pintura_interior` | Pintura de paredes interiores | R8a, R8b, R8c, R36, R37 |  |
| `srv_pintura_exterior` | Pintura exterior | R8d |  |
| `srv_cielos_rasos` | Cielos rasos | R9, R10a, R10b, R10c, R10d, R10e, R38, R39 |  |
| `srv_plomeria` | Plomería (cambio de tubería) | R11, R12 |  |
| `srv_aparatos_sanitarios` | Aparatos sanitarios | R13a, R13b, R13c, R13d, R40 |  |
| `srv_pisos_especiales` | Pisos especiales | R14, R15, R16, R17, R18, R19 |  |
| `srv_drywall_superboard` | Muros y divisiones en drywall o superboard | R20, R21 |  |
| `srv_bano` | Remodelación integral de baño | R22 |  |
| `srv_cocina` | Remodelación integral de cocina | R23 |  |
| `srv_mesones` | Mesones | R24a, R24b, R24c |  |
| `srv_puertas` | Puertas | R25a, R25b |  |
| `srv_ventanas` | Ventanas | R26a, R26b |  |
| `srv_closets` | Closets y muebles a medida | R27 |  |
| `srv_fachadas` | Remodelación y enchape de fachadas | R28, R29 |  |
| `srv_rampas` | Rampas y accesos | R30 |  |
| `srv_canales_bajantes` | Canales y bajantes | — | sí |
| `srv_goteras_impermeabilizacion` | Goteras e impermeabilización | — | sí |
| `srv_cubierta_teja` | Cubierta con teja | — | sí |
| `srv_electricas_remodelacion` | Instalaciones eléctricas en remodelación | — | sí |
| `srv_rejas_portones` | Rejas y portones | — | sí |
| `srv_garajes` | Garajes | — | sí |
| `srv_terrazas` | Terrazas | — | sí |
| `srv_terreno` | Preparación del terreno | C1, C2 |  |
| `srv_cimentacion` | Cimentación | C4, C5 |  |
| `srv_estructura_muros` | Muros y estructura (mampostería, columnas y vigas) | C6, C7 |  |
| `srv_construccion_liviana` | Construcción liviana y mixta | C8, C9 |  |
| `srv_entrepisos` | Placas de entrepiso | C10, C11 |  |
| `srv_estructura_cubierta` | Estructura de cubierta | C12 |  |
| `srv_redes_hidrosanitarias_obra` | Redes hidráulicas y sanitarias de obra nueva | C3, C13, C14 |  |
| `srv_electricas_obra` | Instalaciones eléctricas de obra nueva | C15, C16 |  |
| `srv_contrapisos` | Contrapisos | C17 |  |
| `srv_muros_contencion` | Muros de contención | C18 |  |
| `srv_cerramiento` | Cerramiento en obra nueva | C19 |  |
| `srv_obra_gris` | Entrega de obra gris | C20 |  |

## Entradas

### `srv_pisos_ceramica` — Pisos en cerámica (enchape de pisos)

- **Respuesta corta:** Sí hacemos enchape de pisos en cerámica: levantamos la vieja, revisamos o rehacemos la base e instalamos la nueva; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Según el estado del piso: levantamiento de la cerámica existente con retiro de escombros; cambio de cerámica sobre un repello en buen estado; reposición del repello dañado y cerámica nueva; o piso desde cero con primario (arena, cemento y triturado), repello fino y cerámica. Incluye limpieza, pegante adecuado, fraguado y sellado de juntas.
- **Palabras clave:** enchape de piso, enchapar el piso, cambiar ceramica, cambio de ceramica, levantar ceramica, levantamiento de ceramica, piso en ceramica, ceramica del piso, cambiar el piso, escombros, retiro de escombros
- **Sinónimos:** baldosa, baldosas, azulejo, enchapar, primario
- **Excluyentes:** pared, paredes, fachada, porcelanato, laminado, vinilico, epoxico, madera plastica, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt A.1, servicios 1–4; 07_Servicios_Remodelacion_P8.txt §1.1, servicios 1–4; Servicios_Remodelacion_P8_ACTUALIZADO.md sección 1

### `srv_enchape_paredes` — Enchape de paredes

- **Respuesta corta:** Sí hacemos enchape de paredes: baños, cocinas, piezas faltantes, lineales, guardaescobas y carteras; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Enchape de pared en baños y cocinas con el material que elijas; reposición de piezas de enchape faltantes; enchape de lineales y guardaescoba; cambio de carteras de enchape.
- **Palabras clave:** enchape de pared, enchape de paredes, enchapar la pared, enchapar paredes, enchape faltante, guardaescoba, carteras de enchape, enchape de lineales
- **Sinónimos:** guardaescobas, carteras, enchapan
- **Excluyentes:** fachada, fachadas, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** Respuestas del dueño, 6-dic-2026, n.º 1; 04_Precios_Remodelacion_y_Construccion_P8.txt A.11, servicios 31–33; 07_Servicios_Remodelacion_P8.txt §1.8, servicios 22 y 23 (enchape de pared); Servicios_Remodelacion_P8_ACTUALIZADO.md servicios 31–33

### `srv_demolicion` — Demolición de paredes

- **Respuesta corta:** Hacemos demolición controlada de muros divisorios no estructurales y retiramos los escombros; si el muro es de carga, requiere validación de un ingeniero calculista; el valor se define en la visita técnica.
- **Qué incluye:** Realizamos demolición controlada de muros divisorios (no estructurales). Antes de intervenir, verificamos que no sea un muro de carga; si tiene función estructural, requerirá validación de un ingeniero calculista y permisos previos. El servicio incluye el acopio y retiro de escombros hacia un punto autorizado.
- **Palabras clave:** demoler, demolicion, tumbar una pared, tumbar paredes, derribar, quitar una pared, unir dos cuartos, escombros, retiro de escombros, muro de carga, muro estructural
- **Sinónimos:** tumban, tumbar
- **Excluyentes:** cielo raso, casa completa, edificio, ceramica, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** validación del arquitecto, 6-dic-2026

### `srv_repello_estuco` — Repello y estuco de paredes

- **Respuesta corta:** Sí hacemos repello y estuco de paredes: repello de relleno, fino o mortero, y estuco sencillo o premium; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Repello: capa de mezcla sobre el bloque o ladrillo para nivelar la pared; de relleno para irregularidades grandes, fino (el más común) o mortero para zonas húmedas y muros exteriores. Estuco: preparación del repello y aplicación en polvo o acrílico, con llana o codal; sencillo, o premium con lijado entre manos; técnicas especiales como veneciano o bocallana. También relleno y estuco de lineales.
- **Palabras clave:** repello, repellar, estuco, estucar, enrepello, repello fino, repello de relleno, estuco veneciano, lineales de estuco
- **Sinónimos:** empaste, masilla, mortero, codal, bocallana
- **Excluyentes:** panete, panetar, yeso, cielos, cielo, ceramica, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt A.2, servicios 6a–7d y A.11, servicios 34 y 35; 07_Servicios_Remodelacion_P8.txt §1.2, servicios 6 y 7

### `srv_panete_yeso` — Pañete (capa de yeso)

- **Respuesta corta:** Sí hacemos pañete, la capa de yeso que va sobre las paredes; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** — (falta contenido general: lo aporta el dueño con revisión del arquitecto)
- **Palabras clave:** panete, panetar, panetada, capa de yeso
- **Sinónimos:** yeso en las paredes
- **Excluyentes:** repello, drywall, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** Respuestas del dueño, 6-dic-2026, n.º 3 (los documentos 04, 06 y 07 no lo describen)

### `srv_pintura_interior` — Pintura de paredes interiores

- **Respuesta corta:** Sí pintamos paredes interiores: preparación, fondeo y las manos que elijas, también lineales y empaste; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Se verifica que el estuco esté listo y lijado; fondeo (primera mano de base y sellado); segunda y tercera mano según el acabado que quieras; pintura de lineales; empaste y pintura de muros; entrega con el área limpia.
- **Palabras clave:** pintar paredes, pintura de paredes, pintar la casa, pintar el apartamento, pintar un cuarto, pintura interior, manos de pintura, pintura de lineales, empaste y pintura
- **Sinónimos:** pintar, pintan, pintura
- **Excluyentes:** fachada, fachadas, exterior, exteriores, afuera, rejas, reja, cielo, cielos, puertas, vacante, vacantes, empleo, mal pintada, mal pintado, me dejaron, permiso, permisos, licencia, licencias, construyen, cuanto tiempo, cancha, canchas, parqueadero
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt A.3, servicios 8a–8c y A.11, servicios 36 y 37; 07_Servicios_Remodelacion_P8.txt §1.3, servicio 8

### `srv_pintura_exterior` — Pintura exterior

- **Respuesta corta:** Sí hacemos pintura exterior de fachadas, con pintura tipo caucho o elastomérica; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Pintura de fachada con pintura tipo caucho o elastomérica, en el número de manos acordado; si hace falta, antes se revisan y reparan fisuras y desprendimientos (ver fachadas).
- **Palabras clave:** pintura exterior, pintar la fachada, pintar fachada, pintura de fachada, pintan fachadas, pintura para exteriores, pintar por fuera
- **Sinónimos:** elastomerica, caucho, afuera
- **Excluyentes:** interior, cuarto, habitacion, sala, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** Respuestas del dueño, 6-dic-2026, n.º 1; 04_Precios_Remodelacion_y_Construccion_P8.txt A.3, servicio 8d; 07_Servicios_Remodelacion_P8.txt §1.10, servicio 28

### `srv_cielos_rasos` — Cielos rasos

- **Respuesta corta:** Sí instalamos, desmontamos y reparamos cielos rasos, con materiales como PVC, drywall, superboard o policarbonato; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Desmonte del cielo raso existente y revisión de la estructura de soporte; estructura en perfilería metálica o madera y el material elegido: PVC, drywall (placa de yeso), superboard (fibrocemento) o policarbonato, también con material que compres tú; acabado de juntas y bordes; pintura y masilla de cielos; reposición de paneles faltantes.
- **Palabras clave:** cielo raso, cielos rasos, techo falso, desmonte de cielo raso, masilla de cielos, pintura de cielos, panel de cielo, cielo en pvc, cielo en drywall
- **Sinónimos:** drywall, superboard, pvc, policarbonato, icopor
- **Excluyentes:** muro, muros, division, divisiones, teja, tejas, permiso, permisos, licencia, licencias, cuanto tiempo, icopor
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt A.4, servicios 9–10e y A.11, servicios 38 y 39; 07_Servicios_Remodelacion_P8.txt §1.4, servicios 9 y 10

### `srv_plomeria` — Plomería (cambio de tubería)

- **Respuesta corta:** Sí cambiamos tubería de agua potable y de aguas negras, con prueba de fugas y resane; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Agua potable: cierre del suministro, apertura de regatas, retiro de la tubería dañada, tubería nueva en PVC presión o CPVC, prueba de presión y resane. Aguas negras: recorrido con la pendiente correcta, tubería sanitaria con sus accesorios (codos, yees, sifones), prueba con agua y resane.
- **Palabras clave:** tuberia, cambio de tuberia, cambiar tuberia, tuberia de agua, aguas negras, desague, fuga de agua, plomeria
- **Sinónimos:** tubos, caneria, fontaneria, plomero
- **Excluyentes:** obra nueva, casa nueva, construir, revento, inundando, inundacion, urgente, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt A.5, servicios 11 y 12; 07_Servicios_Remodelacion_P8.txt §1.5, servicios 11 y 12

### `srv_aparatos_sanitarios` — Aparatos sanitarios

- **Respuesta corta:** Sí instalamos sanitarios, lavamanos, duchas, grifería y calentadores eléctricos que elijas, con pruebas de funcionamiento; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Verificación de los puntos de agua y desagüe; instalación o cambio de sanitario, lavamanos, ducha o grifería (el aparato lo eliges y lo compras aparte); sellado de uniones; conexión del calentador eléctrico si aplica; pruebas de llenado, descarga y presión. También la instalación de los aparatos de un baño completo.
- **Palabras clave:** sanitario, inodoro, lavamanos, ducha, griferia, calentador, aparatos sanitarios, aparatos de bano
- **Sinónimos:** taza, grifo
- **Excluyentes:** vidrio, division, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt A.5, servicios 13a–13d y A.11, servicio 40; 07_Servicios_Remodelacion_P8.txt §1.5, servicio 13

### `srv_pisos_especiales` — Pisos especiales

- **Respuesta corta:** Sí instalamos pisos en porcelanato, laminado, vinílico, epóxico, antideslizante y concreto pulido; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Porcelanato con nivelación pieza por pieza; laminado flotante tipo madera (no recomendado con humedad constante); vinílico en rollo o baldosa, resistente al agua; epóxico continuo sobre concreto; antideslizante para zonas húmedas o de alto tránsito; concreto pulido o endurecido para locales y parqueaderos.
- **Palabras clave:** porcelanato, piso laminado, laminado, piso vinilico, vinilico, piso epoxico, epoxico, antideslizante, concreto pulido, madera sintetica
- **Sinónimos:** piso flotante, piso de madera
- **Excluyentes:** pared, paredes, cielo, cual, dura mas, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt A.6, servicios 14–19; 07_Servicios_Remodelacion_P8.txt §1.6, servicios 14–19

### `srv_drywall_superboard` — Muros y divisiones en drywall o superboard

- **Respuesta corta:** Sí construimos muros y divisiones en drywall o superboard, listos para estuco y pintura; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Estructura metálica de parales y canales; láminas de drywall (yeso) o superboard (fibrocemento, resistente a la humedad, para baños, cocinas y fachadas); paso de instalaciones eléctricas por dentro si aplica; tratamiento de juntas y lijado.
- **Palabras clave:** muro en drywall, muros en drywall, division en drywall, divisiones en drywall, division liviana, pared en drywall, muro en superboard, pared en superboard
- **Sinónimos:** drywall, superboard, fibrocemento, divisiones
- **Excluyentes:** cielo, techo, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt A.7, servicios 20 y 21; 07_Servicios_Remodelacion_P8.txt §1.7, servicios 20 y 21

### `srv_bano` — Remodelación integral de baño

- **Respuesta corta:** Sí remodelamos baños completos: demolición, tubería, impermeabilización, enchape, aparatos, cielo raso y pintura; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Demolición del enchape y los aparatos existentes; cambio o adecuación de tubería de agua y desagüe; impermeabilización de piso y muros antes del enchape; puntos eléctricos (toma, luz, extractor); enchape de piso y pared; aparatos y grifería nuevos; cielo raso en PVC o superboard; pintura o estuco donde no hay enchape; limpieza final.
- **Palabras clave:** remodelar el bano, remodelacion de bano, remodelacion integral de bano, bano completo, banos completos, remodelan banos
- **Sinónimos:** bano nuevo
- **Excluyentes:** permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt A.8, servicio 22; 07_Servicios_Remodelacion_P8.txt §1.8, servicio 22

### `srv_cocina` — Remodelación integral de cocina

- **Respuesta corta:** Sí remodelamos cocinas completas: demolición, redes, enchape, mesón, muebles, grifería, cielo raso y pintura; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Demolición del mueble, el enchape y el mesón existentes; redes eléctricas para electrodomésticos e hidráulicas para el lavaplatos; enchape de piso y pared; mesón en el material elegido; mueble alto y bajo; grifería y accesorios; cielo raso y pintura de las zonas sin enchape; limpieza final.
- **Palabras clave:** remodelar la cocina, remodelacion de cocina, cocina completa, cocina integral, remodelacion integral de cocina
- **Sinónimos:** mueble de cocina
- **Excluyentes:** permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt A.8, servicio 23; 07_Servicios_Remodelacion_P8.txt §1.8, servicio 23

### `srv_mesones` — Mesones

- **Respuesta corta:** Sí instalamos mesones en granito, cuarzo, mármol o superficie sólida para cocinas y baños; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Toma de medidas en obra; fabricación o corte en el material elegido; perforaciones para grifería, lavaplatos o lavamanos; instalación y nivelación sobre el mueble o soporte; sellado de uniones.
- **Palabras clave:** meson, mesones, meson de granito, meson en granito, meson en cuarzo, meson de cuarzo, meson en marmol, superficie solida
- **Sinónimos:** mezon, encimera, granito
- **Excluyentes:** cuarto, piso, pisos, cual, manchas, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt A.8, servicios 24a–24c; 07_Servicios_Remodelacion_P8.txt §1.8, servicio 24

### `srv_puertas` — Puertas

- **Respuesta corta:** Sí instalamos o cambiamos puertas en madera, PVC, metálicas o de seguridad, con marco, bisagras y cerradura; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Toma de medidas del vano; retiro de la puerta y el marco existentes si aplica; ajuste o construcción del marco nuevo; instalación de la puerta, bisagras y cerradura; ajustes de nivelación y cierre.
- **Palabras clave:** puerta, puertas, cambiar puerta, instalar puerta, puerta metalica, puerta de seguridad, marco de puerta, chapa
- **Sinónimos:** cerradura, bisagras
- **Excluyentes:** closet, closets, mueble, porton, portones, garaje, pintar, pintan, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt A.9, servicios 25a y 25b; 07_Servicios_Remodelacion_P8.txt §1.9, servicio 25

### `srv_ventanas` — Ventanas

- **Respuesta corta:** Sí instalamos o cambiamos ventanas en aluminio o PVC, con vidrio sencillo, laminado o templado; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Toma de medidas del vano; retiro de la ventana existente y del marco si está deteriorado; marco nuevo en aluminio o PVC; vidrio sencillo, laminado o templado según el uso; sellado perimetral contra agua y aire.
- **Palabras clave:** ventana, ventanas, ventaneria, cambiar ventana, ventana en aluminio, ventana en pvc, vidrio templado
- **Sinónimos:** vidrio, vidrios
- **Excluyentes:** rejas, reja, tapar, ducha, division, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt A.9, servicios 26a y 26b; 07_Servicios_Remodelacion_P8.txt §1.9, servicio 26

### `srv_closets` — Closets y muebles a medida

- **Respuesta corta:** Sí hacemos closets y muebles a medida en madera o melamínico, con su instalación y herrajes; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Toma de medidas; diseño según lo que necesites (divisiones, cajones, puertas); fabricación en melamínico o madera; instalación con herrajes (bisagras, correderas, tiradores); ajustes finales.
- **Palabras clave:** closet, closets, mueble a medida, muebles a medida, mueble de madera
- **Sinónimos:** armario, melaminico, escaparate
- **Excluyentes:** permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt A.9, servicio 27; 07_Servicios_Remodelacion_P8.txt §1.9, servicio 27

### `srv_fachadas` — Remodelación y enchape de fachadas

- **Respuesta corta:** Sí remodelamos fachadas: reparación de fisuras, estuco, pintura exterior e impermeabilización, y enchape en piedra, gres o cerámica; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Revisión del repello y el estuco; reparación de fisuras y desprendimientos; estuco nuevo donde se requiera; pintura exterior tipo caucho o elastomérica; impermeabilización de juntas, remates y encuentros con la cubierta. Enchape de fachadas, zócalos o muros exteriores en piedra, gres o cerámica, con pegante y fraguado para exteriores.
- **Palabras clave:** fachada, fachadas, remodelar fachada, arreglar fachada, enchape de fachada, piedra en la fachada, grietas en la fachada
- **Sinónimos:** gres, zocalo
- **Excluyentes:** pintar, pintura, pintan, lavar, hidrolavadora, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt A.10, servicios 28 y 29; 07_Servicios_Remodelacion_P8.txt §1.10, servicios 28 y 29

### `srv_rampas` — Rampas y accesos

- **Respuesta corta:** Construimos rampas de acceso en concreto con acabado antideslizante y pasamanos cuando el diseño o la norma lo requieren; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Construimos rampas de acceso en concreto con acabado antideslizante. Evaluamos previamente el espacio, el desnivel y la pendiente para confirmar viabilidad técnica y normativa, e incluimos pasamanos cuando el diseño o la norma lo requieren.
- **Palabras clave:** rampa, rampas, rampa de acceso, accesibilidad, silla de ruedas, pasamanos
- **Sinónimos:** —
- **Excluyentes:** permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** validación del arquitecto, 6-dic-2026

### `srv_canales_bajantes` — Canales y bajantes

- **Respuesta corta:** Sí lo hacemos; el alcance se define en la visita técnica.
- **Qué incluye:** — (falta contenido general: lo aporta el dueño con revisión del arquitecto)
- **Palabras clave:** canal, canales, canaleta, bajante, bajantes, agua lluvia, canal galvanizada
- **Sinónimos:** canaletas, canoa
- **Excluyentes:** permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** Respuestas del dueño, 6-dic-2026, n.º 1 (sin contenido en los documentos 04, 06 y 07)

### `srv_goteras_impermeabilizacion` — Goteras e impermeabilización

- **Respuesta corta:** Sí lo hacemos; el alcance se define en la visita técnica.
- **Qué incluye:** — (falta contenido general: lo aporta el dueño con revisión del arquitecto)
- **Palabras clave:** gotera, goteras, impermeabilizar, impermeabilizacion, filtracion, se filtra, gotea, humedad en la pared, humedad en el techo
- **Sinónimos:** humedad, impermeabilizante
- **Excluyentes:** terreno, lote, laminado, ceramica, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** Respuestas del dueño, 6-dic-2026, n.º 1 (los documentos solo la nombran dentro de otros servicios: baño, 07 §1.8; fachadas, 07 §1.10)

### `srv_cubierta_teja` — Cubierta con teja

- **Respuesta corta:** Sí lo hacemos; el alcance se define en la visita técnica.
- **Qué incluye:** — (falta contenido general: lo aporta el dueño con revisión del arquitecto)
- **Palabras clave:** teja, tejas, techo de teja, cambiar el techo, cubierta, tejado, teja de barro, termoacustica
- **Sinónimos:** techar
- **Excluyentes:** cielo raso, techo falso, cerchas, correas, estructura, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** Respuestas del dueño, 6-dic-2026, n.º 1 (el 04 A.4, servicio 10d, solo nombra la instalación de tejas junto al cielo raso en policarbonato)

### `srv_electricas_remodelacion` — Instalaciones eléctricas en remodelación

- **Respuesta corta:** Sí lo hacemos; el alcance se define en la visita técnica.
- **Qué incluye:** — (falta contenido general: lo aporta el dueño con revisión del arquitecto)
- **Palabras clave:** instalacion electrica, instalaciones electricas, puntos electricos, tomacorriente, tomas, interruptor, cableado, lamparas
- **Sinónimos:** electricista, enchufe
- **Excluyentes:** casa nueva, obra nueva, acometida, tablero, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** Respuestas del dueño, 6-dic-2026, n.º 1 (los documentos solo nombran puntos eléctricos dentro del baño y la cocina, 07 §1.8)

### `srv_rejas_portones` — Rejas y portones

- **Respuesta corta:** Sí lo hacemos; el alcance se define en la visita técnica.
- **Qué incluye:** — (falta contenido general: lo aporta el dueño con revisión del arquitecto)
- **Palabras clave:** reja, rejas, porton, portones, porton metalico, reja de ventana
- **Sinónimos:** —
- **Excluyentes:** cerramiento, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** Respuestas del dueño, 6-dic-2026, n.º 1 (el 06, servicio 19, solo nombra las bases para portones y rejas del cerramiento)

### `srv_garajes` — Garajes

- **Respuesta corta:** Sí lo hacemos; el alcance se define en la visita técnica.
- **Qué incluye:** — (falta contenido general: lo aporta el dueño con revisión del arquitecto)
- **Palabras clave:** garaje, garajes, cochera
- **Sinónimos:** garage
- **Excluyentes:** teja, tejas, porton, portones, reja, rejas, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** Respuestas del dueño, 6-dic-2026, n.º 1 (sin contenido en los documentos 04, 06 y 07)

### `srv_terrazas` — Terrazas

- **Respuesta corta:** Sí lo hacemos; el alcance se define en la visita técnica.
- **Qué incluye:** — (falta contenido general: lo aporta el dueño con revisión del arquitecto)
- **Palabras clave:** terraza, terrazas, azotea
- **Sinónimos:** —
- **Excluyentes:** impermeabilizan, impermeabilizar, impermeabilizacion, gotea, filtra, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** Respuestas del dueño, 6-dic-2026, n.º 1 (sin contenido en los documentos 04, 06 y 07)

### `srv_terreno` — Preparación del terreno

- **Respuesta corta:** Sí preparamos el terreno: descapote, limpieza, corte o relleno, compactación y nivelación del lote; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Evaluación del terreno y del nivel de piso terminado; corte de la tierra sobrante o relleno con material granular; compactación por capas; nivelación y verificación; descapote (retiro de vegetación, raíces y capa orgánica) y retiro de escombros; terreno listo para el trazado.
- **Palabras clave:** nivelacion de terreno, nivelar el lote, nivelan lotes, descapote, limpieza del terreno, lote en pendiente, relleno del lote, compactacion, escombros, retiro de escombros
- **Sinónimos:** lote, lotes, terreno, nivelacion
- **Excluyentes:** muro de contencion, cerramiento, humedad, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt B.1, servicios 1 y 2; 06_Servicios_Construccion_P8.txt fase 1, servicios 1 y 2; Servicios_Construccion_P8_ACTUALIZADO.md fase 1

### `srv_cimentacion` — Cimentación

- **Respuesta corta:** Sí hacemos cimentación tradicional con zapatas y vigas de amarre, o en losa, según el terreno y el diseño; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Tradicional: replanteo, excavación y zapatas en concreto reforzado, pedestales de columnas y vigas de cimentación que las conectan. En losa: subbase compactada, primario, barrera de vapor, refuerzo y vaciado de una placa que reparte las cargas en todo el terreno. En ambos casos, curado del concreto.
- **Palabras clave:** cimentacion, cimientos, zapatas, vigas de amarre, losa de cimentacion, placa de cimentacion, cimentar
- **Sinónimos:** fundaciones
- **Excluyentes:** permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt B.2, servicios 4 y 5; 06_Servicios_Construccion_P8.txt fase 2, servicios 4 y 5; Servicios_Construccion_P8_ACTUALIZADO.md fase 2

### `srv_estructura_muros` — Muros y estructura (mampostería, columnas y vigas)

- **Respuesta corta:** Sí levantamos muros en bloque o ladrillo y hacemos columnas y vigas en concreto reforzado; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Replanteo de muros sobre la cimentación; pega de bloque o ladrillo con mortero; amarres en esquinas; vanos para puertas y ventanas con sus dinteles; canalizaciones eléctricas embebidas. Columnas y vigas: refuerzo en acero, formaleta, vaciado, desencofrado y curado.
- **Palabras clave:** levantar muros, muros en bloque, muros en ladrillo, mamposteria, columnas y vigas, estructura de la casa, porticos
- **Sinónimos:** bloque, ladrillo, columnas, vigas
- **Excluyentes:** contencion, cerramiento, drywall, fachada, tapar, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt B.3, servicios 6 y 7; 06_Servicios_Construccion_P8.txt fase 3, servicios 6 y 7; Servicios_Construccion_P8_ACTUALIZADO.md fase 3

### `srv_construccion_liviana` — Construcción liviana y mixta

- **Respuesta corta:** Sí hacemos construcción liviana con perfiles de acero y placas de yeso o fibrocemento, y construcción mixta para ampliaciones; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Estructura de perfiles de acero galvanizado con refuerzos; canalizaciones eléctricas por dentro; placas de drywall o superboard; juntas masilladas y lijadas, lista para pintura. Mixta: evaluación de la estructura existente, parte en mampostería y parte liviana, con impermeabilización en los encuentros.
- **Palabras clave:** construccion liviana, steel framing, panel yeso, segundo piso liviano, ampliacion liviana, construccion mixta
- **Sinónimos:** perfiles de acero, ampliacion, ampliar
- **Excluyentes:** cielo raso, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt B.3, servicios 8 y 9; 06_Servicios_Construccion_P8.txt fase 3, servicios 8 y 9; Servicios_Construccion_P8_ACTUALIZADO.md fase 3

### `srv_entrepisos` — Placas de entrepiso

- **Respuesta corta:** Sí hacemos placas de entrepiso, maciza o aligerada, con las tuberías que deben quedar embebidas; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Formaleta y puntales; refuerzo en acero; paso de las canalizaciones eléctricas e hidrosanitarias que quedan embebidas; vaciado, vibrado, nivelación y curado del concreto; desencofrado. La aligerada usa viguetas y bloques de aligeramiento con una capa de compresión.
- **Palabras clave:** placa de entrepiso, entrepiso, fundir la placa, funden la placa, placa aligerada, placa del segundo piso, losa maciza
- **Sinónimos:** fundir, boveda, bovedilla, caseton
- **Excluyentes:** cimentacion, contrapiso, filtra, gotea, gotera, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt B.4, servicios 10 y 11; 06_Servicios_Construccion_P8.txt fase 4, servicios 10 y 11; Servicios_Construccion_P8_ACTUALIZADO.md fase 4

### `srv_estructura_cubierta` — Estructura de cubierta

- **Respuesta corta:** Sí armamos la estructura de cubierta con cerchas y correas, en madera o metálicas, lista para la teja; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Cálculo de la pendiente según la cubierta; cerchas en madera o metálicas sobre muros o vigas; correas que soportan la teja; nivelación y alineación; tratamiento anticorrosivo o inmunizante; estructura lista para la teja.
- **Palabras clave:** estructura de cubierta, estructura del techo, cerchas, cercha, correas
- **Sinónimos:** —
- **Excluyentes:** permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt B.4, servicio 12; 06_Servicios_Construccion_P8.txt fase 4, servicio 12; Servicios_Construccion_P8_ACTUALIZADO.md fase 4

### `srv_redes_hidrosanitarias_obra` — Redes hidráulicas y sanitarias de obra nueva

- **Respuesta corta:** Ejecutamos las redes hidrosanitarias internas de obra nueva (suministro, desagües, ventilación y cajas de inspección) según los planos, con pruebas; el alcance y el valor se definen en la visita técnica.
- **Qué incluye:** Ejecutamos redes hidrosanitarias internas para obra nueva (suministro, desagües, ventilación y cajas de inspección) según los planos del proyecto. Realizamos pruebas de presión y estanqueidad, dejando la red lista hasta el punto de entrega o conexión interna definido en el diseño.
- **Palabras clave:** red hidraulica, red sanitaria, redes hidrosanitarias, instalacion hidraulica, redes de agua, pozo septico, alcantarillado, tuberia sanitaria preliminar
- **Sinónimos:** hidrosanitaria, hidrosanitarias
- **Excluyentes:** cambiar, arreglar, fuga, reviento, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** validación del arquitecto, 6-dic-2026

### `srv_electricas_obra` — Instalaciones eléctricas de obra nueva

- **Respuesta corta:** Sí hacemos la acometida, la ductería, el tablero y los circuitos de obra nueva (sin certificación eléctrica); el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Recorrido de la acometida; ductería embebida en muros y placas; caja del medidor; tablero general con breakers por circuito; cableado principal; puesta a tierra; pruebas; red lista para tomas, interruptores e iluminación en los acabados. La instalación no incluye certificación eléctrica.
- **Palabras clave:** acometida, acometida electrica, tablero electrico, tablero general, circuitos, ducteria, puesta a tierra, red electrica, certificacion electrica, certificado electrico, certifican instalacion
- **Sinónimos:** breakers, medidor
- **Excluyentes:** remodelacion, lampara, lamparas, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt B.6, servicios 15 y 16; 06_Servicios_Construccion_P8.txt fase 6, servicios 15 y 16

### `srv_contrapisos` — Contrapisos

- **Respuesta corta:** Sí hacemos contrapisos o placas de piso interior en concreto, nivelados para el piso de acabado; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Compactación y nivelación de la base; barrera de vapor si va sobre terreno; malla o refuerzo; vaciado, nivelación y curado del concreto antes de los acabados.
- **Palabras clave:** contrapiso, contrapisos, placa de piso, base del piso
- **Sinónimos:** alistado
- **Excluyentes:** pulido, epoxico, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt B.7, servicio 17; 06_Servicios_Construccion_P8.txt fase 7, servicio 17

### `srv_muros_contencion` — Muros de contención

- **Respuesta corta:** Sí construimos muros de contención para lotes con desnivel, con sus drenajes; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Revisión en sitio del desnivel y la altura a contener; preferiblemente el estudio de suelos lo aporta el cliente; excavación y base; refuerzo en acero; vaciado en concreto o mampostería confinada según el diseño; drenajes (lloraderos) para que no se acumule agua detrás del muro.
- **Palabras clave:** muro de contencion, muros de contencion, contener el terreno, talud, deslizamiento, estudio de suelos
- **Sinónimos:** —
- **Excluyentes:** permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt B.8, servicio 18; 06_Servicios_Construccion_P8.txt fase 8, servicio 18

### `srv_cerramiento` — Cerramiento en obra nueva

- **Respuesta corta:** Sí hacemos cerramientos en obra nueva: muro perimetral y bases para portones o rejas; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Replanteo según los linderos; cimentación corrida; muro perimetral en mampostería u otro sistema; bases o columnas para portones y rejas; listo para acabados exteriores.
- **Palabras clave:** cerramiento, muro perimetral, muro de cerramiento, encerrar el lote, lindero
- **Sinónimos:** tapia
- **Excluyentes:** malla, eslabonada, alambre, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt B.8, servicio 19; 06_Servicios_Construccion_P8.txt fase 8, servicio 19

### `srv_obra_gris` — Entrega de obra gris

- **Respuesta corta:** Sí entregamos obra gris: estructura, muros, placas y redes embebidas revisadas, sin aparatos, acabados ni mobiliario; el alcance y el valor se definen en la visita técnica y quedan en la cotización.
- **Qué incluye:** Verificación de niveles, plomos y escuadras; revisión de que las redes hidráulica, sanitaria y eléctrica pasaron sus pruebas; sin fisuras pendientes; limpieza general; entrega para la etapa de acabados.
- **Palabras clave:** obra gris, entrega de obra gris, obra negra
- **Sinónimos:** —
- **Excluyentes:** que es, diferencia, permiso, permisos, licencia, licencias, cuanto tiempo
- **Fuente:** 04_Precios_Remodelacion_y_Construccion_P8.txt B.9, servicio 20; 06_Servicios_Construccion_P8.txt fase 9, servicio 20; respuestas del dueño, 6-dic-2026, segunda ronda, n.º 1

