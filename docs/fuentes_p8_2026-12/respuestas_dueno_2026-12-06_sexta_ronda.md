# Respuestas del dueño — 6 de diciembre de 2026, sexta ronda

> GUÍA DE MANTENIMIENTO — docs/fuentes_p8_2026-12/respuestas_dueno_2026-12-06_sexta_ronda.md
> Fuente de: la unidad y el precio de los mesones 24a–24c (N24; N25 lo ocultó por error, N26 lo restableció),
> el alcance de varios servicios del borrador de conocimiento (N25:
> docs/conocimiento_propuesto/servicios_borrador.json y .md, cargados en
> apps/chatbot/engine/data/conocimiento_p8.json) y las unidades de los lineales.
> El documento 04 NO se cambió.
> Este archivo no trae textos del chat (no hay líneas «- `id`: texto»).

## 1. Respuestas (tal como llegaron)

### Primera parte (N24)

«Se cobra por m², solo mano de obra, $37.000 por m² en los tres tipos.» (mesones)

### Segunda parte (N25)

1. El retiro de escombros está incluido en demolición, cambio de piso y limpieza de terreno.
2. Calentadores: solo eléctricos.
3. Obra eléctrica: solo la instalación, sin certificación.
4. Estudio de suelos: preferiblemente lo aporta el cliente.
5. Mesones: «cada uno vale 37.000 el m²».
6. Lineales (32, 34–36): todos por m².

## 2. Cómo se aplicó

| Tema | Dónde | Qué quedó |
|---|---|---|
| Retiro de escombros (1) | srv_pisos_ceramica, srv_demolicion, srv_terreno | Se conserva «retiro de escombros» en su «qué incluye»; «escombros» y «retiro de escombros» se agregaron a sus palabras clave. |
| Calentadores (2) | srv_aparatos_sanitarios | «conexión del calentador eléctrico» (se quitó «o a gas»). |
| Obra eléctrica (3) | srv_electricas_obra | Se quitó «desde la red pública»; se agregó «La instalación no incluye certificación eléctrica». |
| Estudio de suelos (4) | srv_muros_contencion | «Revisión en sitio del desnivel y la altura a contener; preferiblemente el estudio de suelos lo aporta el cliente.» |
| Mesones (5) | estimado_referencial.json, árbol | Misma tarifa de la primera parte: $37.000 por m², solo mano de obra, en los tres tipos. Activo desde N24 (familia «mesones», solo mano de obra, «el material va aparte»). N25 lo ocultó por error; N26 lo restableció. |
| Lineales (6) | árbol (32, 34, 35, 36) | Ya estaban por m²; una prueba lo confirma (apps/chatbot/test_conocimiento_n25.py). |

Además, sin respuesta del dueño (redacción de N25; N27: reemplazada por los textos validados por el
arquitecto el 6-dic-2026):
srv_rampas («según el desnivel», sin «según la norma de accesibilidad»),
srv_redes_hidrosanitarias_obra («hasta el punto de conexión definido en el diseño») y
srv_demolicion («según el caso», sin «manual o mecánica»).

## 3. Pendiente

- Corregir el 04 en los mesones: unidad «m²» (sigue diciendo «por mesón (paquete)»).
