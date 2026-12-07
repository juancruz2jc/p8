# Respuestas del dueño — 6 de diciembre de 2026, tercera ronda

> GUÍA DE MANTENIMIENTO — docs/fuentes_p8_2026-12/respuestas_dueno_2026-12-06_tercera_ronda.md
> Fuente de las tarifas de pintura 8b y 8c aprobadas por el dueño (N19). Se aplicaron en
> chatbot_p8/data/documentos/04_Precios_Remodelacion_y_Construccion_P8.txt y se regeneró
> chatbot_p8/data/arbol_servicios.json con chatbot_p8/scripts/parse_arbol_servicios.py.
> Este archivo no trae textos del chat (no hay líneas «- `id`: texto»).

## 1. Respuestas (tal como llegaron)

1. Servicio 8b (pintura): mano de obra $12.000; con materiales de $15.000 a $25.000.
2. Servicio 8c: mano de obra $18.000; con materiales de $20.000 a $30.000.

## 2. Valores en el documento 04 (unidad: m² en los dos)

| Servicio | Solo mano de obra | Con materiales antes | Con materiales ahora |
|---|---|---|---|
| 8a. Pintura — 1.ª mano (fondeo) | $6.000 | $6.000 – $9.000 | sin cambio |
| 8b. Pintura — 2.ª mano (acumulado) | $12.000 (sin cambio) | $9.000 – $13.000 | **$15.000 – $25.000** |
| 8c. Pintura — 3.ª mano o más (acumulado) | $18.000 (sin cambio) | $13.000 – $18.000 | **$20.000 – $30.000** |
| 8d. Pintura exterior (fachada) | $8.000 | $14.000 – $22.000 | sin cambio |

Con estos valores 8b y 8c dejan de tener la mano de obra sola por encima del mínimo con
materiales. Siguen así (y el chat no muestra para ellos el rango referencial por m²):
remodelación 2 y 10b; construcción 1, 7 y 18.
