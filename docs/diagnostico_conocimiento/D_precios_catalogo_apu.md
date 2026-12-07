# Anexo D — Precios: documento 04, arbol_servicios.json (chat) y catálogo de la plataforma (db.mejoras.sqlite3)

arbol_servicios.json toma los precios del 04 (parse_arbol_servicios.py) y la estructura/roles/unidad del ACTUALIZADO.
El catálogo (CatalogItem) es una tabla aparte, editada a mano en el panel; los APU copian su precio (precio_unitario_snapshot).

## arbol_servicios.json frente al 04

| id | documento | nombre | unidad árbol | MO árbol | Total árbol | MO 04 | Total 04 | ¿coincide? |
|---|---|---|---|---|---|---|---|---|
| 1 | R | Levantamiento de cerámica (demolición de piso exis | m² | 20000–20000 | None–None | $20.000 | N/A — no aplica material, es demolición | sí |
| 2 | R | Cambio de cerámica sobre repello en buen estado (l | m² | 70000–70000 | 55000–80000 | $70.000 | $55.000 – $80.000 | sí |
| 3 | R | Reposición de repello + instalación de cerámica | m² | 35000–35000 | 80000–110000 | $35.000 | $80.000 – $110.000 | sí |
| 4 | R | Construcción desde cero: primario + repello + cerá | m² | 68000–68000 | 110000–150000 | $68.000 | $110.000 – $150.000 | sí |
| 31 | R | Enchape faltante | m² | 39000–39000 | None–None | $39.000 |  | sí |
| 32 | R | Enchape de lineales y guardaescoba | m² | 20000–20000 | None–None | $20.000 |  | sí |
| 33 | R | Cambio de carteras de enchape | m² | 22000–22000 | None–None | $22.000 |  | sí |
| 5 | R | Demolición de paredes | m² | 12000–12000 | None–None | $12.000 | N/A — no aplica material, es demolición | sí |
| 6a | R | Repello de relleno | m² | 12000–12000 | 22000–32000 | $12.000 | $22.000 – $32.000 | sí |
| 6b | R | Repello fino (enrepello) | m² | 14000–14000 | 18000–26000 | $14.000 | $18.000 – $26.000 | sí |
| 6c | R | Mortero (alta resistencia / zonas húmedas) | m² | 14000–14000 | 26000–38000 | $14.000 | $26.000 – $38.000 | sí |
| 7a | R | Estuco sencillo (una sola mano) | m² | 10000–10000 | 10000–15000 | $10.000 | $10.000 – $15.000 | sí |
| 7b | R | Estuco doble mano (acabado premium) | m² | 15000–15000 | 18000–26000 | $15.000 | $18.000 – $26.000 | sí |
| 7c | R | Estuco acrílico (en vez de polvo) | sobrecosto | None–None | 6000–10000 | similar a 7a/7b | +$6.000 – $10.000 adicional por m² | sí |
| 7d | R | Técnicas especializadas: Codal / Periciano / Codal | sobrecosto | 8000–18000 | 9000–20000 | +$8.000 – $18.000 adicional por m² | +$9.000 – $20.000 adicional por m² | sí |
| 34 | R | Lineales: estuco | m² | 6000–6000 | None–None | $6.000 |  | sí |
| 35 | R | Lineales: relleno | m² | 6000–6000 | None–None | $6.000 |  | sí |
| 8a | R | Pintura — 1ª mano (fondeo) | m² | 6000–6000 | 6000–9000 | $6.000 | $6.000 – $9.000 | sí |
| 8b | R | Pintura — 2ª mano (acumulado) | m² | 12000–12000 | 9000–13000 | $12.000 | $9.000 – $13.000 | sí |
| 8c | R | Pintura — 3ª mano o más (acumulado) | m² | 18000–18000 | 13000–18000 | $18.000 | $13.000 – $18.000 | sí |
| 8d | R | Pintura exterior (fachada, tipo caucho/elastoméric | m² | 8000–8000 | 14000–22000 | $8.000 | $14.000 – $22.000 | sí |
| 36 | R | Lineales: pintura | m² | 4000–4000 | None–None | $4.000 |  | sí |
| 37 | R | Empaste y pintura de muros | m² | 14000–14000 | None–None | $14.000 |  | sí |
| 9 | R | Desmonte de cielo raso existente | m² | 20000–20000 | None–None | $20.000 | N/A — no aplica material, es desmonte | sí |
| 10a | R | Cielo raso en PVC | m² | 18000–18000 | 35000–50000 | $18.000 | $35.000 – $50.000 | sí |
| 10b | R | Cielo raso en Drywall/Pañete | m² | 36000–36000 | 35000–55000 | $36.000 | $35.000 – $55.000 | sí |
| 10c | R | Cielo raso en Superboard (fibrocemento) | m² | 40000–40000 | 55000–75000 | $40.000 | $55.000 – $75.000 | sí |
| 10d | R | Cielo raso en Policarbonato | m² | 27000–27000 | 60000–95000 | $27.000 | $60.000 – $95.000 | sí |
| 10e | R | Instalación con material aportado por el cliente | m² | 20000–30000 | None–None | $20.000 – $30.000 | N/A — el cliente pone el material | sí |
| 38 | R | Pintura y masilla de cielos | m² | 22000–22000 | None–None | $22.000 |  | sí |
| 39 | R | Panel de cielos faltantes | m² | 42000–42000 | None–None | $42.000 |  | sí |
| 11 | R | Cambio de tubería de agua potable | ml | 28000–28000 | 35000–55000 | $28.000 | $35.000 – $55.000 | sí |
| 12 | R | Cambio de tubería de aguas negras/residuales | ml | 40000–40000 | 45000–70000 | $40.000 | $45.000 – $70.000 | sí |
| 13a | R | Instalación de sanitario (inodoro) | unidad | 60000–60000 | None–None | $60.000 | N/A — sanitario aparte | sí |
| 13b | R | Instalación de lavamanos | unidad | 35000–35000 | None–None | $35.000 | N/A — lavamanos aparte | sí |
| 13c | R | Instalación de ducha / grifería | unidad | 20000–20000 | None–None | $20.000 | N/A — grifería aparte | sí |
| 13d | R | Instalación de calentador de agua | unidad | 40000–40000 | None–None | $40.000 | N/A — calentador aparte | sí |
| 40 | R | Instalación de aparatos de baño | baño | 142605–142605 | None–None | $142.605 |  | sí |
| 14 | R | Piso en porcelanato | m² | 40000–40000 | 70000–100000 | $40.000 | $70.000 – $100.000 | sí |
| 15 | R | Piso laminado (madera sintética) | m² | 45000–45000 | 55000–80000 | $45.000 | $55.000 – $80.000 | sí |
| 16 | R | Piso vinílico (PVC) | m² | 45000–45000 | 50000–75000 | $45.000 | $50.000 – $75.000 | sí |
| 17 | R | Piso epóxico | m² | 55000–55000 | 65000–130000 | $55.000 | $65.000 – $130.000 | sí |
| 18 | R | Piso antideslizante (cerámica/porcelanato tratado) | m² | 55000–55000 | 60000–95000 | $55.000 | $60.000 – $95.000 | sí |
| 19 | R | Piso en concreto pulido / endurecido | m² | 25000–25000 | 45000–90000 | $25.000 | $45.000 – $90.000 | sí |
| 20 | R | Muros en drywall (2 caras) | m² | 50000–50000 | 55000–75000 | $50.000 | $55.000 – $75.000 | sí |
| 21 | R | Muros en Superboard (fibrocemento) | m² | 60000–60000 | 65000–90000 | $60.000 | $65.000 – $90.000 | sí |
| 22 | R | Remodelación integral de baño (paquete) | paquete | 1800000–3800000 | 4500000–9000000 | $1.800.000 – $3.800.000 | $4.500.000 – $9.000.000 | sí |
| 23 | R | Remodelación integral de cocina (paquete) | paquete | 2500000–5500000 | 6000000–14000000 | $2.500.000 – $5.500.000 | $6.000.000 – $14.000.000 | sí |
| 24a | R | Instalación de mesón en granito | m² | 37000–37000 | 250000–400000 | $37.000 | $250.000 – $400.000 | sí |
| 24b | R | Instalación de mesón en cuarzo | m² | 37000–37000 | 350000–550000 | $37.000 | $350.000 – $550.000 | sí |
| 24c | R | Instalación de mesón en mármol / superficie sólida | m² | 37000–37000 | 400000–650000 | $37.000 | $400.000 – $650.000 | sí |
| 25a | R | Instalación/cambio de puerta interior (madera/PVC) | unidad | 60000–60000 | 250000–450000 | $60.000 | $250.000 – $450.000 | sí |
| 25b | R | Instalación/cambio de puerta metálica/seguridad | unidad | 60000–60000 | 500000–900000 | $60.000 | $500.000 – $900.000 | sí |
| 26a | R | Instalación/cambio de ventana en aluminio | m² | 50000–80000 | 180000–280000 | $50.000 – $80.000 | $180.000 – $280.000 | sí |
| 26b | R | Instalación/cambio de ventana en PVC | m² | 60000–90000 | 250000–400000 | $60.000 – $90.000 | $250.000 – $400.000 | sí |
| 27 | R | Closets y muebles a medida | m² de mueble | 120000–200000 | 500000–950000 | $120.000 – $200.000 | $500.000 – $950.000 | sí |
| 28 | R | Remodelación de fachadas (reparación + estuco + pi | m² | 36000–36000 | 40000–70000 | $36.000 | $40.000 – $70.000 | sí |
| 29 | R | Enchape de fachada (piedra, gres o cerámica exteri | m² | 50000–50000 | 60000–100000 | $50.000 | $60.000 – $100.000 | sí |
| 30 | R | Construcción de rampas y accesos | m² | 100000–100000 | 180000–280000 | $100.000 | $180.000 – $280.000 | sí |
| 1 | C | Nivelación de terreno | m² | 22000–22000 | 18000–40000 | $22.000 | $18.000 – $40.000 | sí |
| 2 | C | Descapote y limpieza del terreno | m² | 20000–20000 | None–None | $20.000 | N/A — no aplica material, es retiro de c | sí |
| 3 | C | Instalación de redes de aguas negras (tubería sani | ml | 40000–40000 | 45000–70000 | $40.000 | $45.000 – $70.000 | sí |
| 4 | C | Cimentación tradicional: zapatas, columnas y vigas | m² de área construida | 70000–100000 | 180000–260000 | $70.000 – $100.000 | $180.000 – $260.000 | sí |
| 5 | C | Cimentación en losa (placa de cimentación) | m² de área construida | 90000–120000 | 220000–320000 | $90.000 – $120.000 | $220.000 – $320.000 | sí |
| 6 | C | Levantamiento de muros en mampostería (bloque o la | m² de muro | 36000–36000 | 55000–80000 | $36.000 | $55.000 – $80.000 | sí |
| 7 | C | Columnas y vigas en concreto reforzado (estructura | m² de área construida | 250000–250000 | 150000–220000 | $250.000 | $150.000 – $220.000 | sí |
| 8 | C | Construcción liviana con panel yeso | m² de muro/panel | 50000–50000 | 70000–100000 | $50.000 | $70.000 – $100.000 | sí |
| 9 | C | Construcción mixta (tradicional + liviana) | Paquete (combinado) | None–None | None–None | según proporción | según proporción | sí |
| 10 | C | Placa de entrepiso (losa maciza) | m² | 80000–80000 | 160000–230000 | $80.000 | $160.000 – $230.000 | sí |
| 11 | C | Placa aligerada (vigueta y bovedilla / casetón) | m² | 65000–65000 | 130000–190000 | $65.000 | $130.000 – $190.000 | sí |
| 12 | C | Estructura de cubierta (cerchas y correas) | m² de cubierta | 45000–45000 | 70000–120000 | $45.000 | $70.000 – $120.000 | sí |
| 13 | C | Red hidráulica (agua potable) | ml | 28000–28000 | 35000–55000 | $28.000 | $35.000 – $55.000 | sí |
| 14 | C | Red sanitaria y ventilación (aguas negras y grises | ml | 40000–40000 | 45000–70000 | $40.000 | $45.000 – $70.000 | sí |
| 15 | C | Acometida eléctrica y ductería de obra | Paquete/fijo | 35000–35000 | 1500000–3500000 | $35.000 | $1.500.000 – $3.500.000 | sí |
| 16 | C | Instalación de tablero general y circuitos princip | Paquete/fijo | 160000–160000 | 1200000–2500000 | $160.000 | $1.200.000 – $2.500.000 | sí |
| 17 | C | Contrapiso o placa de piso interior | m² | 18000–25000 | 35000–50000 | $18.000 – $25.000 | $35.000 – $50.000 | sí |
| 18 | C | Muros de contención | m² de muro | 466000–466000 | 220000–350000 | $466.000 | $220.000 – $350.000 | sí |
| 19 | C | Cerramiento y obras exteriores en obra nueva | ml de cerramiento | 60000–90000 | 150000–250000 | $60.000 – $90.000 | $150.000 – $250.000 | sí |
| 20 | C | Control de calidad y entrega de obra gris | Incluido en el proyecto | None–None | None–None | sin costo adicional | sin costo adicional | sí |

## Catálogo de la plataforma (CatalogItem activos) frente al 04

| id | nombre | unidad | tipo | precio_base | servicio del 04 más parecido | MO 04 | observación |
|---|---|---|---|---|---|---|---|
| 3 | Desmonte de cielo raso | m2 | servicio | 20,000 | R9 Desmonte de cielo raso existente | $20.000 |  |
| 5 | Lozas de Porcelanato | m2 | material | 12,000 | — | — | material (el 04 no lista materiales sueltos) |
| 6 | Brocha | unidad | material | 12,000 | — | — | material (el 04 no lista materiales sueltos) |
| 7 | Estucolisto | unidad | material | 49,900 | — | — | material (el 04 no lista materiales sueltos) |
| 8 | drywall | unidad | material | 100,000 | — | — | material (el 04 no lista materiales sueltos) |
| 9 | Cinta de Drywall | unidad | material | 55,500 | — | — | material (el 04 no lista materiales sueltos) |
| 10 | Demolicion de Paredes | m2 | servicio | 300,000 | R5 Demolición de paredes | $12.000 | PRECIO DISTINTO AL 04 |
| 11 | Pintura  cuñete 30kl | unidad | material | 349,000 | — | — | material (el 04 no lista materiales sueltos) |
| 12 | Remodelación integral de cocina | paquete | servicio | 2,500,000 | R23 Remodelación integral de cocina (paquete | $2.500.000 – $5.500.000 |  |
| 13 | Instalación de mesón en granito | m2 | servicio | 37,100 | R24a Instalación de mesón en granito | $37.000 | PRECIO DISTINTO AL 04 |
| 14 | Levantamiento de cerámica | m2 | servicio | 20,000 | R1 Levantamiento de cerámica (demolición de | $20.000 |  |
| 15 | Cambio de cerámica sobre repello en buen estado | m2 | servicio | 70,000 | R2 Cambio de cerámica sobre repello en buen | $70.000 |  |
| 16 | Reposición de repello + instalación de cerámica | m2 | servicio | 35,000 | R3 Reposición de repello + instalación de c | $35.000 |  |
| 17 | Construcción desde cero: primario + repello + cerámica | m2 | servicio | 68,000 | R4 Construcción desde cero: primario + repe | $68.000 |  |
| 18 | Estuco sencillo | m2 | servicio | 10,000 | R7a Estuco sencillo | $10.000 |  |
| 19 | Estuco codaliado | m2 | servicio | 15,000 | R7b Estuco acabado premium | $15.000 |  |
| 20 | Pintura de 1ª mano (fondeo) | m2 | servicio | 6,000 | R8a Pintura — 1.ª mano (fondeo) | $6.000 |  |
| 21 | Pintura de 2ª mano (acumulado) | m2 | servicio | 12,000 | R8b Pintura — 2.ª mano (acumulado) | $12.000 |  |
| 22 | Pintura de 3ª mano o más | m2 | servicio | 18,000 | R8c Pintura — 3.ª mano o más (acumulado) | $18.000 |  |
| 23 | Cielo raso en PVC | m2 | servicio | 18,000 | R10a Cielo raso en PVC | $18.000 |  |
| 24 | Cielo raso en drywall | m2 | servicio | 36,000 | R10b Cielo raso en drywall (placa de yeso) | $36.000 |  |
| 25 | Cielo raso en pañete | m2 | servicio | 16,000 | R10b Cielo raso en drywall (el árbol lo llama «Drywall/Pañete») | $36.000 | PRECIO DISTINTO AL 04 (corrección manual: el emparejador automático lo había asignado a R10a) |
| 26 | Cielo raso en superboard | m2 | servicio | 40,000 | R10c Cielo raso en superboard (fibrocemento) | $40.000 |  |
| 27 | Cielo raso en policarbonato | m2 | servicio | 27,000 | R10d Cielo raso en policarbonato / instalació | $27.000 |  |
| 28 | Cambio de tubería de agua potable | ml | servicio | 28,000 | R11 Cambio de tubería de agua potable | $28.000 |  |
| 29 | Cambio de tubería de aguas negras | ml | servicio | 40,000 | R12 Cambio de tubería de aguas negras/residu | $40.000 |  |
| 30 | Instalación de sanitario | unidad | servicio | 60,000 | R13a Instalación de sanitario | $60.000 |  |
| 31 | Instalación de lavamanos | unidad | servicio | 35,000 | R13b Instalación de lavamanos | $35.000 |  |
| 32 | Instalación de ducha | unidad | servicio | 20,000 | R13c Instalación de ducha / grifería | $20.000 |  |
| 33 | Instalación de calentador de agua | unidad | servicio | 40,000 | R13d Instalación de calentador de agua | $40.000 |  |
| 34 | Piso en porcelanato | m2 | servicio | 40,000 | R14 Piso en porcelanato | $40.000 |  |
| 35 | Piso laminado | m2 | servicio | 45,000 | R15 Piso laminado (madera sintética) | $45.000 |  |
| 36 | Piso vinílico | m2 | servicio | 45,000 | R16 Piso vinílico (PVC) | $45.000 |  |
| 37 | Instalación de mesón en cuarzo | m2 | servicio | 37,000 | R24b Instalación de mesón en cuarzo | $37.000 |  |
| 38 | Pintura exterior/ fachada | m2 | servicio | 8,000 | R8d Pintura exterior (fachada, tipo caucho/e | $8.000 |  |
| 39 | Porcelanato económico | m2 | material | 60,000 | — | — | material (el 04 no lista materiales sueltos) |
| 40 | Porcelanato de gama media | m2 | material | 80,000 | — | — | material (el 04 no lista materiales sueltos) |
| 41 | Pegante especial para porcelanato | paquete | material | 45,000 | — | — | material (el 04 no lista materiales sueltos) |
| 42 | Separadores y niveladores | paquete | material | 10,000 | — | — | material (el 04 no lista materiales sueltos) |
| 43 | Pintura exterior | unidad | material | 180,000 | — | — | material (el 04 no lista materiales sueltos) |
| 44 | Sellador | unidad | material | 40,000 | — | — | material (el 04 no lista materiales sueltos) |
| 45 | Rodillos, brochas y bandeja | unidad | material | 40,000 | — | — | material (el 04 no lista materiales sueltos) |
| 46 | Cinta y plástico protector | paquete | material | 20,000 | — | — | material (el 04 no lista materiales sueltos) |
| 47 | Pegante o adhesivo para piedra | unidad | material | 30,000 | — | — | material (el 04 no lista materiales sueltos) |
| 48 | Mesón de cuarzo | m2 | material | 7,000,000 | — | — | material (el 04 no lista materiales sueltos) |
| 49 | Cuñas y elementos de nivelación | unidad | material | 20,000 | — | — | material (el 04 no lista materiales sueltos) |

## Parámetros de costo (CostParameter) en db.mejoras.sqlite3

| nombre | tipo | aplica a | valor | activo |
|---|---|---|---|---|
| Zona Rural | porcentaje | total_general | 10 | 1 |
| Mano de Obra Equipo Rojo | valor_fijo | subtotal_mano_obra | 600000 | 0 |
| Mano de obra Equipo SML | valor_fijo | total_general | 5000000 | 0 |
| IVA | porcentaje | total_general | 25 | 1 |
| Carpintería | valor_fijo | total_general | 300000 | 1 |
| Desplazamiento fuera de Popayán | valor_fijo | total_general | 150000 | 1 |

APU guardados en db.mejoras.sqlite3: 12. No se leyó db.sqlite3 (regla de la tarea).
