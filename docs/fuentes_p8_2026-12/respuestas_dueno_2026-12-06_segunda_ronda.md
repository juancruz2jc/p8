# Respuestas del dueño — 6 de diciembre de 2026, segunda ronda

> GUÍA DE MANTENIMIENTO — docs/fuentes_p8_2026-12/respuestas_dueno_2026-12-06_segunda_ronda.md
> Fuente de los textos del chat que citan «respuestas del dueño, 6-dic-2026, segunda ronda» (N17-A).
> La sección 1 copia las respuestas tal como llegaron. La sección 2 trae los textos del chat derivados de ellas:
> la prueba tests/guiones/test_conocimiento.py (test_textos_aprobados_iguales_a_la_fuente) acepta cada línea
> «- `id`: texto». Si un id está aquí y en la primera ronda (respuestas_dueno_2026-12-06.md), vale el de aquí.

## 1. Respuestas (tal como llegaron)

1. Obra gris: el dueño confirmó que la obra gris incluye las redes embebidas (tubería hidráulica, sanitaria y eléctrica) y que no incluye aparatos, acabados ni mobiliario.
2. Duración: casa estándar de un nivel de 80 a 120 m² en obra gris: se necesitan más de cuatro trabajadores y toma como mínimo unos dos meses y medio; el plazo exacto depende del tamaño y de cuántas personas trabajen, y lo define el equipo en la visita. (Reemplaza la frase «de mes a mes y medio con una persona» de la primera ronda.) Para remodelaciones sigue el texto seguro.
3. Experiencia: se pueden nombrar también los clientes institucionales del documento 03 (los batallones, la Cárcel de Mujeres y el INPEC, con los nombres exactos que trae ese documento). Se mantiene «Las referencias y fotos las comparte el equipo por WhatsApp».
4. Factura: cuando apruebas la cotización y se acuerda la obra, p8 genera la factura correspondiente a cada pago.
5. Horario de atención: atención por WhatsApp de lunes a sábado, de 7 a. m. a 8 p. m.; domingos no.

## 2. Textos del chat derivados (conocimiento_p8.json)

Nombres exactos del documento 03 usados en `experiencia`: «Batallón Popayán» (Alojamiento de Oficiales — Batallón Popayán), «Batallón Girardot» (Retoques de Pintura — Batallón Girardot), «Cárcel de Mujeres» (Pintura — Cárcel de Mujeres) e «INPEC» (Pintura — Edificio del INPEC).

- `obra_gris_vs_acabados`: La obra gris es la construcción con cimentación, estructura, muros, placas y redes embebidas (tubería hidráulica, sanitaria y eléctrica), sin aparatos, acabados ni mobiliario. Los acabados se cotizan por separado como servicios de remodelación.  (respuesta 1)
- `duracion_obra`: Una casa estándar de un nivel, de 80 a 120 m² en obra gris, toma mínimo unos dos meses y medio con más de cuatro trabajadores. El plazo exacto, también en remodelaciones, lo define el equipo de p8 en la visita.  (respuesta 2)
- `experiencia`: Hemos trabajado en conjuntos como La Estación, en el SENA y la Uniautónoma, en el Batallón Popayán, el Batallón Girardot, la Cárcel de Mujeres y el INPEC. Las referencias y fotos las comparte el equipo por WhatsApp.  (respuesta 3)
- `factura`: Sí: cuando apruebas la cotización y se acuerda la obra, p8 genera la factura correspondiente a cada pago.  (respuesta 4)
- `horario_atencion`: Atendemos por WhatsApp de lunes a sábado, de 7 a. m. a 8 p. m.; los domingos no.  (respuesta 5)

`duracion_obra` deja de estar por confirmar: el texto anterior (texto seguro de la primera ronda) se reemplaza por el de arriba, que cubre también las remodelaciones con la frase segura («lo define el equipo de p8 en la visita»).

## 3. Lo que sigue sin dato

- Valor de los viáticos fuera de Popayán y de las zonas aledañas (caso a caso, sin tarifa fija).
