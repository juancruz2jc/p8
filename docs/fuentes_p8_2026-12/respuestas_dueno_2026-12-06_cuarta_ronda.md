# Respuestas del dueño — 6 de diciembre de 2026, cuarta ronda

> GUÍA DE MANTENIMIENTO — docs/fuentes_p8_2026-12/respuestas_dueno_2026-12-06_cuarta_ronda.md
> Fuente de las unidades de cobro de ventanas, mesones y closets (N21). Se aplicaron en
> chatbot_p8/data/documentos/04_Precios_Remodelacion_y_Construccion_P8.txt (mesones) y en
> chatbot_p8/scripts/parse_arbol_servicios.py (UNIDAD_DESDE_04_REMODELACION); luego se
> regeneró chatbot_p8/data/arbol_servicios.json con ese script.
> Este archivo no trae textos del chat (no hay líneas «- `id`: texto»).
> N24: lo de los MESONES quedó reemplazado por la sexta ronda (por m², solo mano de obra):
> respuestas_dueno_2026-12-06_sexta_ronda.md.

## 1. Respuestas (tal como llegaron)

Las ventanas se cobran por unidad; los mesones no se cobran por m² sino por mesón
realizado, como paquete; los closets se cobran por m² del mueble.

## 2. Cómo quedó cada servicio

| Servicio | Unidad antes en el árbol | Unidad ahora | Documento 04 |
|---|---|---|---|
| 26a. Ventana en aluminio | m² (del ACTUALIZADO) | unidad | «Fijo/unidad» (sin cambio) |
| 26b. Ventana en PVC | m² (del ACTUALIZADO) | unidad | «Fijo/unidad» (sin cambio) |
| 24a. Mesón en granito | m² | mesón | «m²» → «Por mesón (mesón completo, como paquete)» |
| 24b. Mesón en cuarzo | m² | mesón | igual que 24a |
| 24c. Mesón en mármol / superficie sólida | m² | mesón | igual que 24a |
| 27. Closets y muebles a medida | m² de mueble | m² de mueble (sin cambio) | «m² de mueble» (sin cambio) |

## 3. Pendiente de confirmar

Los valores de 24a, 24b y 24c no cambiaron: siguen los del 04 (solo mano de obra $37.000;
con materiales $250.000 – $400.000, $350.000 – $550.000 y $400.000 – $650.000). Antes estaban
escritos por m²; ahora el chat los muestra por mesón. Falta que el dueño confirme que son
valores por mesón completo (ver docs/conocimiento_por_confirmar.md).
