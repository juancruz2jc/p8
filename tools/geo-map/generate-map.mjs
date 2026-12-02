/*
 * GUÍA DE MANTENIMIENTO — tools/geo-map/generate-map.mjs
 * ----------------------------------------------------------------------
 * Herramienta de una sola vez para el mapa SVG de Colombia del inicio.
 */
// Genera el <path> SVG del contorno de Colombia y las coordenadas x,y de las
// ciudades de cobertura, proyectados con la MISMA proyección geografica, para
// pegar a mano en templates/portal/home.html (seccion "Donde Trabajamos").
//
// No es una dependencia del sitio: solo se corre una vez (o cuando cambien
// las ciudades) para regenerar el SVG estatico embebido en el template.
//
// Uso: npm install && npm run generate

import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { feature } from 'topojson-client';
import { geoMercator, geoPath } from 'd3-geo';

const __dirname = dirname(fileURLToPath(import.meta.url));

const VIEWBOX_WIDTH = 400;
const VIEWBOX_HEIGHT = 500;

// ISO 3166-1 numeric de Colombia = 170.
const COLOMBIA_ID = '170';

// lat/lon reales (WGS84), tal como las dio el usuario.
const CITIES = [
  { name: 'Popayán', lat: 2.4448, lon: -76.6147, sede: true },
  { name: 'Medellín', lat: 6.2442, lon: -75.5812 },
  { name: 'Pereira', lat: 4.8087, lon: -75.6906 },
  { name: 'Bogotá', lat: 4.7110, lon: -74.0721 },
  { name: 'Cali', lat: 3.4516, lon: -76.5320 },
  { name: 'Santander de Quilichao', lat: 3.0091, lon: -76.4859 },
];

function loadColombiaFeature() {
  const topoPath = join(__dirname, 'node_modules', 'world-atlas', 'countries-50m.json');
  const topology = JSON.parse(readFileSync(topoPath, 'utf-8'));
  const countries = feature(topology, topology.objects.countries);
  const colombia = countries.features.find((f) => String(f.id) === COLOMBIA_ID);
  if (!colombia) {
    throw new Error(`No se encontro el feature de Colombia (id ${COLOMBIA_ID}) en countries-50m.json`);
  }
  return colombia;
}

function main() {
  const colombia = loadColombiaFeature();

  const projection = geoMercator().fitSize([VIEWBOX_WIDTH, VIEWBOX_HEIGHT], colombia);
  const pathGenerator = geoPath(projection);

  const d = pathGenerator(colombia);

  const cityPoints = CITIES.map((c) => {
    const [x, y] = projection([c.lon, c.lat]);
    return { ...c, x: Math.round(x * 100) / 100, y: Math.round(y * 100) / 100 };
  });

  const result = {
    viewBox: `0 0 ${VIEWBOX_WIDTH} ${VIEWBOX_HEIGHT}`,
    path: d,
    cities: cityPoints,
  };

  console.log(JSON.stringify(result, null, 2));
}

main();
