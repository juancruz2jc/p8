# geo-map — generador del mapa de cobertura

Herramienta de build para regenerar el `<path>` SVG del contorno de Colombia y las
coordenadas `x,y` de las ciudades que aparecen en la sección "¿Dónde Trabajamos?" de
`templates/portal/home.html`.

**No es una dependencia del sitio.** El resultado de este script se pega a mano como
SVG estático dentro del template Django — el sitio en producción no ejecuta Node en
ningún momento. Solo hace falta correr esto de nuevo si:

- Cambia la lista de ciudades de cobertura, o
- Se quiere ajustar el tamaño del viewBox / tipo de proyección del mapa.

## Cómo funciona

Usa datos de fronteras de países de [Natural Earth](https://www.naturalearthdata.com/)
(dominio público, sin atribución requerida) empaquetados en el paquete npm
[`world-atlas`](https://www.npmjs.com/package/world-atlas), y proyecta el contorno de
Colombia + las coordenadas lat/lon reales de cada ciudad con la misma proyección
geográfica (`d3-geo`, `geoMercator().fitSize(...)`), para que el contorno y los puntos
queden geométricamente consistentes entre sí.

## Uso

```bash
cd tools/geo-map
npm install
npm run generate
```

Esto imprime un JSON por stdout con:

- `viewBox`: el viewBox a usar en el `<svg>` (`0 0 400 500` por defecto).
- `path`: el string `d` del `<path>` del contorno de Colombia.
- `cities`: `{ name, lat, lon, x, y }` de cada ciudad, ya proyectada.

Copiá el `path` y las coordenadas `x,y` de cada ciudad a mano dentro del bloque
`<!-- Colombia SVG Map -->` de `templates/portal/home.html`.

## Agregar o quitar ciudades

Editá el arreglo `CITIES` al inicio de `generate-map.mjs` (lat/lon en WGS84, los
mismos que da Google Maps al hacer clic derecho → "¿Qué hay aquí?") y volvé a correr
`npm run generate`.

## Notas

- `node_modules/` de esta carpeta está en `.gitignore` — no se commitea, solo el
  script y este README.
- El contorno incluye alguna isla pequeña del territorio colombiano si el dataset la
  trae como anillo separado del polígono principal (ej. Malpelo) — es geografía real,
  no un error del script.
