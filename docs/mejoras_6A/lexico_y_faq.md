# Léxico y FAQ aprobada del chat de p8

Generado con `python scripts/generar_tabla_lexico_faq.py`. No se edita a mano: se editan los JSON de `apps/chatbot/engine/data/` y se vuelve a generar.

**AMBIGUA** = la palabra sola nunca elige: el chat pregunta.

## 1. Familias (una pregunta con máx. 4 opciones + «Otra cosa»)

| Familia | Palabras | Pregunta | Opción | Destino | Palabras que la eligen |
|---|---|---|---|---|---|
| pisos | piso, suelo, pisos nuevos | ¿Qué tipo de piso quieres poner? | Cerámica o baldosa | familia: ceramica | ceramica, baldosa, azulejo, tableta, enchape |
|  |  |  | Porcelanato | servicio: pisos_paredes_pintura:14 | porcelanato |
|  |  |  | Laminado o vinílico | servicios: pisos_paredes_pintura:15, pisos_paredes_pintura:16 | laminado, vinilico, madera |
|  |  |  | Epóxico, antideslizante o concreto | servicios: pisos_paredes_pintura:17, pisos_paredes_pintura:18, pisos_paredes_pintura:19 | epoxico, antideslizante, concreto, pulido |
| ceramica | ceramica, enchape, enchapar, enchapado, baldosa, azulejo, tableta | ¿Cómo está la superficie donde va la cerámica? | Buena: solo cambiar la cerámica | servicio: pisos_paredes_pintura:2 | repello en buen estado, buen estado, solo cambiar |
|  |  |  | Hay que rehacer el repello | servicio: pisos_paredes_pintura:3 | repello, repellar, reponer, reposicion, rehacer, pañete |
|  |  |  | En obra negra: desde cero | servicio: pisos_paredes_pintura:4 | obra negra, desde cero, primario |
|  |  |  | Arreglos puntuales | servicios: pisos_paredes_pintura:31, pisos_paredes_pintura:32, pisos_paredes_pintura:33 |  |
| paredes | pared, muro, tapia, paredes interiores | ¿Qué le quieres hacer a las paredes? | Pintarlas | familia: pintura_interior | pintar, pintura |
|  |  |  | Estuco o resanes | familia: estuco | estucar, resanar, estuco, resane |
|  |  |  | Repello o pañete | familia: repello | repellar, panetar, repello, panete |
|  |  |  | Muros nuevos livianos | servicios: pisos_paredes_pintura:20, pisos_paredes_pintura:21 | dividir, division, levantar |
| pintura | pintura, pintar, pintada, pintado, pintarla, pintarlas | ¿Qué quieres pintar? | Paredes por dentro | familia: pintura_interior |  |
|  |  |  | Fachada o exterior | servicio: fachada_exteriores:8d |  |
|  |  |  | Techos o cielos | servicio: pisos_paredes_pintura:38 |  |
| pintura_interior |  | ¿Las paredes necesitan empaste antes de pintar, o solo pintura? | Empaste y pintura | servicio: pisos_paredes_pintura:37 |  |
|  |  |  | Solo pintura, dos manos | servicio: pisos_paredes_pintura:8b |  |
|  |  |  | Solo una mano (fondeo) | servicio: pisos_paredes_pintura:8a |  |
|  |  |  | Tres manos o más | servicio: pisos_paredes_pintura:8c |  |
| estuco | estuco, estucar, estucado, resane, resanar | ¿Qué acabado de estuco buscas? | Sencillo (una mano) | servicio: pisos_paredes_pintura:7a |  |
|  |  |  | Doble mano | servicio: pisos_paredes_pintura:7b |  |
|  |  |  | Acrílico | servicio: pisos_paredes_pintura:7c |  |
|  |  |  | Técnica decorativa | servicio: pisos_paredes_pintura:7d |  |
| repello | repello, repellar, panete, panetar, revoque, revocar | ¿Qué tipo de repello necesitas? | De relleno | servicio: pisos_paredes_pintura:6a |  |
|  |  |  | Fino | servicio: pisos_paredes_pintura:6b |  |
|  |  |  | Mortero para zonas húmedas | servicio: pisos_paredes_pintura:6c |  |
|  |  |  | Lineales de relleno | servicio: pisos_paredes_pintura:35 |  |
| cielo_raso | cielo raso, cielorraso, cielo razo, cielo, falso techo, techo falso, plafon | ¿En qué material quieres el cielo raso? | PVC | servicio: pisos_paredes_pintura:10a |  |
|  |  |  | Drywall o pañete | servicio: pisos_paredes_pintura:10b |  |
|  |  |  | Superboard | servicio: pisos_paredes_pintura:10c |  |
|  |  |  | Policarbonato | servicio: pisos_paredes_pintura:10d |  |
| banos | bano, banio, banito, unidad sanitaria | ¿Qué quieres hacer en el baño? | Remodelarlo completo | servicio: bano_cocina_integral:22 | remodelar, remodelacion, renovar, completo, todo |
|  |  |  | Cambiar aparatos | familia: aparatos_bano |  |
|  |  |  | Enchape o piso | familia: ceramica | enchapar, enchape |
|  |  |  | Cielo raso | familia: cielo_raso |  |
| aparatos_bano | aparatos, aparato sanitario, sanitario, inodoro, taza bano, lavamanos, lavabo, ducha, griferia, grifo, regadera, calentador, boiler | ¿Qué aparatos quieres cambiar? | Todos los del baño | servicio: plomeria_electricidad:40 | todos, completo |
|  |  |  | Sanitario | servicio: plomeria_electricidad:13a | sanitario, inodoro, taza |
|  |  |  | Lavamanos | servicio: plomeria_electricidad:13b | lavamanos, lavabo |
|  |  |  | Ducha o grifería | servicio: plomeria_electricidad:13c | ducha, griferia, grifo, regadera |
| cocina | cocina | ¿Qué quieres hacer en la cocina? | Remodelarla completa | servicio: bano_cocina_integral:23 | remodelar, remodelacion, renovar, completa, toda |
|  |  |  | Mesón | familia: mesones |  |
|  |  |  | Muebles o gabinetes | servicio: carpinteria:27 |  |
|  |  |  | Enchape o piso | familia: ceramica | enchapar, enchape |
| mesones | meson, mesada, encimera, extension meson, barra cocina | ¿En qué material quieres el mesón? | Granito | servicio: bano_cocina_integral:24a |  |
|  |  |  | Cuarzo | servicio: bano_cocina_integral:24b |  |
|  |  |  | Mármol o superficie sólida | servicio: bano_cocina_integral:24c |  |
| plomeria | tuberia, tubo, caneria, fuga, desague, plomeria, escape agua | ¿Qué tubería es? | Agua potable | servicio: plomeria_electricidad:11 |  |
|  |  |  | Aguas negras o desagüe | servicio: plomeria_electricidad:12 |  |
| electricidad | electrico, electrica, electricidad, cableado, tomacorriente, enchufe, breaker, instalacion electrica, switch, suiche, interruptor, electricista, lampara, punto electrico | ¿Es para una obra nueva o un arreglo en un lugar ya construido? | Obra nueva: acometida | servicio: construccion_nueva:15 |  |
|  |  |  | Obra nueva: tablero y circuitos | servicio: construccion_nueva:16 |  |
|  |  |  | Arreglo en un lugar construido | especial: electrico |  |
| puertas | puerta | ¿Qué tipo de puerta? | Interior (madera o PVC) | servicio: carpinteria:25a |  |
|  |  |  | Metálica o de seguridad | servicio: carpinteria:25b |  |
| ventanas | ventana, ventaneria | ¿En qué material quieres la ventana? | Aluminio | servicio: carpinteria:26a |  |
|  |  |  | PVC | servicio: carpinteria:26b |  |
| muebles | closet, armario, mueble, gabinete, alacena, repisa, mueble cocina |  | Closets y muebles a medida | servicio: carpinteria:27 |  |
| fachada | fachada, frente casa, exterior casa | ¿Qué le quieres hacer a la fachada? | Reparar, estucar y pintar | servicio: fachada_exteriores:28 | reparar, arreglar, remodelar, estucar |
|  |  |  | Solo pintarla | servicio: fachada_exteriores:8d | pintar, pintura |
|  |  |  | Enchaparla | servicio: fachada_exteriores:29 | enchapar, enchape, piedra |
| rampas | rampa, acceso discapacitados |  | Rampas y accesos | servicio: fachada_exteriores:30 |  |
| demolicion | demoler, demolicion, tumbar, derribar | ¿Qué quieres demoler? | Un piso de cerámica | servicio: pisos_paredes_pintura:1 |  |
|  |  |  | Paredes | servicio: pisos_paredes_pintura:5 |  |
| construccion | obra nueva, construccion nueva, construir casa, construir vivienda, construir lote, levantar casa, obra gris, obra negra, casa desde cero, construir bodega, construir local, construccion casa, construccion bodega, construccion local | ¿En qué parte de la obra necesitas ayuda? | Preparar el terreno | servicios: construccion_nueva:1, construccion_nueva:2, construccion_nueva:3 |  |
|  |  |  | Cimentación | servicios: construccion_nueva:4, construccion_nueva:5 |  |
|  |  |  | Estructura, muros o placas | servicios: construccion_nueva:6, construccion_nueva:7, construccion_nueva:8, construccion_nueva:9, construccion_nueva:10, construccion_nueva:11 |  |
|  |  |  | Cubierta, redes o cierre | servicios: construccion_nueva:12, construccion_nueva:13, construccion_nueva:14, construccion_nueva:15, construccion_nueva:16, construccion_nueva:17, construccion_nueva:18, construccion_nueva:20 |  |

## 2. Palabras AMBIGUAS (siempre preguntan)

| Grupo | Palabras (AMBIGUA) | Se resuelve sola si dice | Pregunta | Opciones |
|---|---|---|---|---|
| techo | techo, techar, tejado, teja, gotera, cubierta, goteo techo, filtracion techo | pvc, drywall, superboard, panete, cielo, raso, cielorraso, policarbonato, falso → familia: cielo_raso | ¿El trabajo es en el techo por dentro (cielo raso) o en el tejado por fuera (tejas, goteras)? | Cielo raso por dentro → familia: cielo_raso; Tejado o goteras por fuera → especial: tejado; Estructura de cubierta nueva → servicio: construccion_nueva:12 |
| cocina_integral | cocina integral |  | ¿Quieres remodelar toda la cocina o solo hacer los muebles de cocina? | Remodelar toda la cocina → servicio: bano_cocina_integral:23; Solo los muebles → servicio: carpinteria:27 |

## 3. Trabajos especiales (no están en el catálogo: se anotan con sus palabras)

| Grupo | Palabras | Pregunta útil |
|---|---|---|
| herreria | reja, porton, herreria, baranda, barandal, pasamanos, hierro forjado, soldar, soldadura, estructura metalica, malla | ¿Más o menos cuántos metros mide? |
| exterior | antejardin, jardin, zona verde, prado, grama | ¿Más o menos de qué tamaño es? Por ejemplo, 3 por 5 metros. |
| tejado |  | ¿Más o menos de qué tamaño es el tejado o la zona con goteras? |
| electrico |  | ¿Qué necesitas arreglar o cambiar? Por ejemplo, unas tomas o un circuito. |

## 4. Espacios (dicen DÓNDE, no QUÉ trabajo)

| Espacio | Palabras |
|---|---|
| cuarto | cuarto, pieza, alcoba, habitacion, dormitorio, recamara |
| cocina | cocina |
| bano | bano, banio |
| sala | sala, comedor, sala comedor, estudio |
| antejardin | antejardin, jardin |
| patio | patio, terraza, balcon, garaje, parqueadero |
| zona_de_ropas | zona ropa, patio ropa, lavadero |
| casa | casa, vivienda |
| apartamento | apartamento, apto, apartaestudio |
| local | local, negocio, tienda |
| oficina | oficina, consultorio |
| bodega | bodega |
| finca | finca, casa campestre |
| lote | lote, terreno |

## 5. Servicios del catálogo (79, generados desde el catálogo)

| Clave | Servicio | Palabras del nombre | Sinónimos (* = cualquier terminación) |
|---|---|---|---|
| pisos_paredes_pintura:1 | Levantamiento de cerámica (demolición de piso existente) | ceramica, demolicion, piso | azulejo*, baldosa*, ceramic*, demol*, derrib*, enchap*, suelo*, tumbar* |
| pisos_paredes_pintura:2 | Cambio de cerámica sobre repello en buen estado (la opción más económica) | ceramica, repello | azulejo*, baldosa*, ceramic*, enchap*, panete*, repell*, revoque* |
| pisos_paredes_pintura:3 | Reposición de repello + instalación de cerámica | repello, ceramica | azulejo*, baldosa*, ceramic*, enchap*, panete*, repell*, revoque* |
| pisos_paredes_pintura:4 | Construcción desde cero: primario + repello + cerámica | primario, repello, ceramica | azulejo*, baldosa*, ceramic*, enchap*, panete*, repell*, revoque* |
| pisos_paredes_pintura:31 | Enchape faltante | enchape, faltante | enchap* |
| pisos_paredes_pintura:32 | Enchape de lineales y guardaescoba | enchape, lineales, guardaescoba | enchap* |
| pisos_paredes_pintura:33 | Cambio de carteras de enchape | carteras, enchape | enchap* |
| pisos_paredes_pintura:5 | Demolición de paredes | demolicion, paredes | demol*, derrib*, pared*, tumbar* |
| pisos_paredes_pintura:6a | Repello de relleno | repello, relleno | panete*, repell*, revoque* |
| pisos_paredes_pintura:6b | Repello fino (enrepello) | repello, fino, enrepello | panete*, repell*, revoque* |
| pisos_paredes_pintura:6c | Mortero (alta resistencia / zonas húmedas) | mortero |  |
| pisos_paredes_pintura:7a | Estuco sencillo (una sola mano) | estuco, sencillo | estuc* |
| pisos_paredes_pintura:7b | Estuco doble mano (acabado premium) | estuco | estuc* |
| pisos_paredes_pintura:7c | Estuco acrílico (en vez de polvo) | estuco, acrilico | estuc* |
| pisos_paredes_pintura:7d | Técnicas especializadas: Codal / Periciano / Codaliado / Bocallana | codal, periciano, codaliado, bocallana |  |
| pisos_paredes_pintura:34 | Lineales: estuco | lineales, estuco | estuc* |
| pisos_paredes_pintura:35 | Lineales: relleno | lineales, relleno |  |
| pisos_paredes_pintura:8a | Pintura — 1ª mano (fondeo) | pintura, fondeo | pint* |
| pisos_paredes_pintura:8b | Pintura — 2ª mano (acumulado) | pintura | pint* |
| pisos_paredes_pintura:8c | Pintura — 3ª mano o más (acumulado) | pintura | pint* |
| pisos_paredes_pintura:36 | Lineales: pintura | lineales, pintura | pint* |
| pisos_paredes_pintura:37 | Empaste y pintura de muros | empaste, pintura, muros | empast*, muro*, pared*, pint*, tabique* |
| pisos_paredes_pintura:9 | Desmonte de cielo raso existente | desmonte, cielo, raso | cielorraso*, techo* |
| pisos_paredes_pintura:10a | Cielo raso en PVC | cielo, raso, pvc | cielorraso*, techo* |
| pisos_paredes_pintura:10b | Cielo raso en Drywall/Pañete | cielo, raso, drywall, panete | cielorraso*, tabique*, techo* |
| pisos_paredes_pintura:10c | Cielo raso en Superboard (fibrocemento) | cielo, raso, superboard, fibrocemento | cielorraso*, techo* |
| pisos_paredes_pintura:10d | Cielo raso en Policarbonato | cielo, raso, policarbonato | cielorraso*, techo* |
| pisos_paredes_pintura:10e | Instalación con material aportado por el cliente |  |  |
| pisos_paredes_pintura:38 | Pintura y masilla de cielos | pintura, masilla, cielos | pint* |
| pisos_paredes_pintura:39 | Panel de cielos faltantes | cielos, faltantes |  |
| pisos_paredes_pintura:14 | Piso en porcelanato | piso, porcelanato | porcelanat*, suelo* |
| pisos_paredes_pintura:15 | Piso laminado (madera sintética) | piso, laminado, madera | laminad*, suelo* |
| pisos_paredes_pintura:16 | Piso vinílico (PVC) | piso, vinilico, pvc | suelo*, vinil* |
| pisos_paredes_pintura:17 | Piso epóxico | piso, epoxico | epoxi*, suelo* |
| pisos_paredes_pintura:18 | Piso antideslizante (cerámica/porcelanato tratado) | piso, antideslizante, ceramica, porcelanato | antidesliz*, azulejo*, baldosa*, ceramic*, enchap*, porcelanat*, suelo* |
| pisos_paredes_pintura:19 | Piso en concreto pulido / endurecido | piso, concreto, pulido, endurecido | suelo* |
| pisos_paredes_pintura:20 | Muros en drywall (2 caras) | muros, drywall | muro*, pared*, tabique* |
| pisos_paredes_pintura:21 | Muros en Superboard (fibrocemento) | muros, superboard, fibrocemento | muro*, pared*, tabique* |
| bano_cocina_integral:22 | Remodelación integral de baño (paquete) | bano |  |
| bano_cocina_integral:23 | Remodelación integral de cocina (paquete) | cocina |  |
| bano_cocina_integral:24a | Instalación de mesón en granito | meson, granito | encimera*, granit*, mesada* |
| bano_cocina_integral:24b | Instalación de mesón en cuarzo | meson, cuarzo | encimera*, mesada* |
| bano_cocina_integral:24c | Instalación de mesón en mármol / superficie sólida | meson, marmol | encimera*, mesada* |
| plomeria_electricidad:11 | Cambio de tubería de agua potable | tuberia, potable | caneria*, fuga*, tubo* |
| plomeria_electricidad:12 | Cambio de tubería de aguas negras/residuales | tuberia, negras, residuales | caneria*, fuga*, tubo* |
| plomeria_electricidad:13a | Instalación de sanitario (inodoro) | sanitario, inodoro | sanitari*, taza* |
| plomeria_electricidad:13b | Instalación de lavamanos | lavamanos | lavabo*, lavamano* |
| plomeria_electricidad:13c | Instalación de ducha / grifería | ducha, griferia | grifo*, llave*, regadera* |
| plomeria_electricidad:13d | Instalación de calentador de agua | calentador | boiler* |
| plomeria_electricidad:40 | Instalación de aparatos de baño | aparatos, bano |  |
| carpinteria:25a | Instalación/cambio de puerta interior (madera/PVC) | puerta, madera, pvc | chapa*, porton* |
| carpinteria:25b | Instalación/cambio de puerta metálica/seguridad | puerta, metalica | chapa*, porton* |
| carpinteria:26a | Instalación/cambio de ventana en aluminio | ventana, aluminio | ventan*, vidrio* |
| carpinteria:26b | Instalación/cambio de ventana en PVC | ventana, pvc | ventan*, vidrio* |
| carpinteria:27 | Closets y muebles a medida | closets, muebles | armario*, closet*, gabinete*, mueble* |
| fachada_exteriores:8d | Pintura exterior (fachada, tipo caucho/elastomérica) | pintura, fachada, caucho, elastomerica | frente*, pint* |
| fachada_exteriores:28 | Remodelación de fachadas (reparación + estuco + pintura) | fachadas, estuco, pintura | estuc*, pint* |
| fachada_exteriores:29 | Enchape de fachada (piedra, gres o cerámica exterior) | enchape, fachada, piedra, gres, ceramica | azulejo*, baldosa*, ceramic*, enchap*, frente* |
| fachada_exteriores:30 | Construcción de rampas y accesos | rampas, accesos | acceso*, rampa* |
| construccion_nueva:1 | Nivelación de terreno | nivelacion, terreno | lote*, nivelar* |
| construccion_nueva:2 | Descapote y limpieza del terreno | descapote, terreno | descapot*, lote* |
| construccion_nueva:3 | Instalación de redes de aguas negras (tubería sanitaria preliminar) | negras, tuberia, sanitaria | caneria*, fuga*, tubo* |
| construccion_nueva:4 | Cimentación tradicional: zapatas, columnas y vigas de amarre | cimentacion, zapatas, columnas, vigas, amarre | cimient*, column*, viga*, zapata* |
| construccion_nueva:5 | Cimentación en losa (placa de cimentación) | cimentacion, losa, placa | cimient*, plancha* |
| construccion_nueva:6 | Levantamiento de muros en mampostería (bloque o ladrillo) | muros, mamposteria, bloque, ladrillo | mamposter*, muro*, pared*, tabique* |
| construccion_nueva:7 | Columnas y vigas en concreto reforzado (estructura en pórticos) | columnas, vigas, concreto, reforzado, estructura, porticos | column*, viga* |
| construccion_nueva:8 | Construcción liviana con panel yeso | yeso |  |
| construccion_nueva:9 | Construcción mixta (tradicional + liviana) | mixta |  |
| construccion_nueva:10 | Placa de entrepiso (losa maciza) | placa, entrepiso, losa, maciza | plancha* |
| construccion_nueva:11 | Placa aligerada (vigueta y bovedilla / casetón) | placa, aligerada, vigueta, bovedilla, caseton | plancha* |
| construccion_nueva:12 | Estructura de cubierta (cerchas y correas) | estructura, cubierta, cerchas, correas | cercha*, techo*, teja*, tejado* |
| construccion_nueva:13 | Red hidráulica (agua potable) | hidraulica, potable |  |
| construccion_nueva:14 | Red sanitaria y ventilación (aguas negras y grises) | sanitaria, ventilacion, negras, grises |  |
| construccion_nueva:15 | Acometida eléctrica y ductería de obra | acometida, electrica, ducteria | electric* |
| construccion_nueva:16 | Instalación de tablero general y circuitos principales | tablero, circuitos | cableado*, tomacorriente* |
| construccion_nueva:17 | Contrapiso o placa de piso interior | contrapiso, placa, piso | plancha*, suelo* |
| construccion_nueva:18 | Muros de contención | muros, contencion | muro*, pared*, tabique* |
| construccion_nueva:19 | Cerramiento y obras exteriores en obra nueva | cerramiento |  |
| construccion_nueva:20 | Control de calidad y entrega de obra gris |  |  |

## 6. FAQ aprobada (15 preguntas, respuesta fija)

| Id | Pregunta | Respuesta | Fuente | Solo sin trabajo |
|---|---|---|---|---|
| servicios_ofrecidos | ¿Qué servicios ofrecen? | En p8 hacemos construcción, remodelación y acabados para casas y negocios en Popayán: pisos, paredes, pintura, cielos rasos, baños, cocinas, puertas y ventanas, fachadas y obra nueva. Cuéntame qué quieres hacer y te digo cómo lo trabajamos. | chatbot_p8/data/arbol_servicios.json (categorías del catálogo) y 01_Cobertura_Geografica_P8.txt (sede en Popayán) | sí |
| visita_que_es | ¿Cómo es la visita técnica? | En la visita el maestro mide el espacio, revisa cómo está y aclara contigo los materiales y el resultado que esperas. De esa visita sale el precio exacto de tu cotización. | 05_Proceso_Trabajo_P8.txt, sección 3.3 (visita de inspección) |  |
| visita_costo | ¿La visita tiene costo? | La visita de inspección es gratis cuando la obra está en Popayán. Fuera de Popayán los viáticos se acuerdan caso a caso con el dueño. | 01_Cobertura_Geografica_P8.txt y 05_Proceso_Trabajo_P8.txt (preguntas frecuentes) |  |
| cobertura | ¿Dónde trabajan? | Nuestra sede está en Popayán y trabajamos en cualquier municipio de Colombia cuando el proyecto es viable; ya hemos trabajado en ciudades como Cali, Medellín y Pereira. Fuera de Popayán los viáticos se acuerdan caso a caso. | 01_Cobertura_Geografica_P8.txt |  |
| garantia | ¿Qué garantía tienen? | Todos los trabajos tienen 3 meses de garantía sobre la mano de obra, desde la entrega. Si los materiales los pone el cliente, la garantía cubre la instalación, no el material. | 02_Politicas_y_Condiciones_P8.txt, sección 5 (garantía) |  |
| precio_fijo | ¿El precio puede cambiar? | El precio de la cotización es fijo: no cambia después de entregarla y no se hacen rebajas. Si durante la obra pides trabajos adicionales, esos se cotizan aparte. | 02_Politicas_y_Condiciones_P8.txt, sección 1 (precio fijo); knowledge_base.py, cambios_alcance |  |
| materiales | ¿La cotización incluye materiales? | Tú eliges: podemos cotizarte solo la mano de obra (tú consigues los materiales) o la mano de obra con los materiales incluidos. | 02_Politicas_y_Condiciones_P8.txt, sección 2 (tipos de cotización) | sí |
| como_cotizar | ¿Cómo pido una cotización? | Me cuentas aquí con tus palabras qué quieres hacer, tomo tus datos y agendas la visita técnica. Después de la visita el maestro te envía la cotización por WhatsApp. | 05_Proceso_Trabajo_P8.txt, pasos 1 a 5; flujo del chat (conversation_manager.py) | sí |
| horario_visita | ¿Qué días hacen las visitas? | Las visitas técnicas se hacen los lunes, de 8 a. m. a 6 p. m., en bloques de 2 horas. Al final de tu solicitud eliges el horario que te sirva. | apps/agenda/disponibilidad.py (reglas de horario de visitas) |  |
| tiempo_cotizacion | ¿Cuánto tarda la cotización? | Después de la visita, la cotización llega desde el día siguiente hasta unos pocos días, según lo complejo del proyecto. | 05_Proceso_Trabajo_P8.txt, sección 3.4 y preguntas frecuentes |  |
| contacto | ¿Cómo los contacto? | Nuestro canal principal es WhatsApp: {whatsapp}. También puedes seguir aquí y dejar tu solicitud para que el equipo te contacte. | 05_Proceso_Trabajo_P8.txt, sección 1.1 (WhatsApp, canal principal); número en settings.WHATSAPP_NUMBER |  |
| sin_compromiso | ¿Si no acepto la cotización pago algo? | No. Si no aceptas la cotización, el proceso termina ahí sin ningún costo para ti. | 05_Proceso_Trabajo_P8.txt, sección 3.6.2 y preguntas frecuentes |  |
| tamano_proyecto | ¿Hacen trabajos pequeños? | Sí. No tenemos tamaño mínimo ni máximo: atendemos desde un arreglo pequeño hasta una construcción completa, y el precio se ajusta al alcance real. | 02_Politicas_y_Condiciones_P8.txt, sección 4 (magnitud y alcance) | sí |
| experiencia | ¿Qué experiencia tienen? | Hemos hecho obras en conjuntos residenciales, sedes educativas, instalaciones institucionales y empresas, en Popayán y en otras ciudades del país. Si quieres, el dueño te comparte referencias en la visita. | 03_Portafolio_Proyectos_P8.txt, sección 1 (categorías de proyectos, sin nombres de clientes) | sí |
| cotizar_sin_visita | ¿Pueden cotizar sin visita? | La visita es la parte más importante, porque de ella depende que el precio sea exacto. Si en tu caso se puede cotizar sin visita, eso lo confirma el dueño. | 05_Proceso_Trabajo_P8.txt, preguntas frecuentes (el propio documento marca este dato como por confirmar) | sí |

### Por confirmar con el dueño (sin fuente: el chat no lo responde con dato fijo)

- Formas de pago y si se pide anticipo (no aparece en la base de conocimiento).
- Cuánto dura la obra según el tipo de trabajo (no hay plazos de ejecución en la base de conocimiento).
- Si se puede cotizar sin visita, por fotos (el documento 05 lo marca como dato por confirmar).
- Horario de atención por WhatsApp o teléfono (solo está el horario de visitas).
- Valor de los viáticos fuera de Popayán (el documento 01 dice que no hay tarifa fija).
- Si se pueden ver fotos de obras anteriores en el chat o en la web.

## 7. Catálogo por nivel (árbol del chat)

| Categoría | Grupos | Subgrupos | Servicios |
|---|---|---|---|
| Pisos, paredes y pintura (acabados generales) | 6 | 2 | 38 |
| Baño o cocina completos (paquetes integrales) | 0 | 0 | 5 |
| Plomería o electricidad | 0 | 0 | 7 |
| Puertas, ventanas o muebles a medida (carpintería) | 0 | 0 | 5 |
| Fachada o exteriores | 0 | 0 | 4 |
| Construcción nueva desde cero (obra gris) | 5 | 0 | 20 |
| No estoy seguro / hablar con un asesor | 0 | 0 | 0 |
| **Total (7 categorías)** | 11 | 2 | 79 |
