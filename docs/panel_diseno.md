# Diseño del panel del administrador (/admin-p8/)

Sistema visual del panel, con la identidad de P8: rojo que pasa a naranja, barra
lateral carbón, fondo gris muy claro y una sola fuente, Manrope. El panel muestra
más gráficos que texto. Diciembre de 2026.

- Estilos: `static/css/panel_design.css`. Se carga en `templates/base_admin.html`
  después de `custom.css`.
- JavaScript (sin dependencias): `static/js/panel_graficos.js`.
- Gráficos SVG generados en el servidor: `apps/core/graficos_svg.py`. Las etiquetas
  de plantilla están en `apps/core/templatetags/graficos.py`.
- Gráficos del tablero: `apps/chatbot/tablero_graficos.py`.
- Capturas de revisión: `docs/capturas_panel/`.

## 0. Inventario del panel antes del cambio

| Qué | Dónde | Se reutiliza |
|---|---|---|
| Plantilla base | `templates/base_admin.html` → `admin_panel/_panel_base.html` (menú lateral, barra móvil, mensajes) | Sí, con el menú rediseñado |
| CSS | `static/css/custom.css`: variables `--color-*`, `.btn-primary` y `.btn-secondary`, `.section-tag`, `.panel-card`, `.panel-nav-link`, foco visible, barra de progreso de HTMX | Sí. Las variables nuevas `--pd-*` leen las de marca |
| Utilidades | Tailwind v3 por CDN, con su configuración en `base_admin.html` | Sí; no se agregan CDN |
| Íconos | Lucide 0.460.0 (CDN fijo) | Sí, en el menú, los KPI y los botones |
| Interacción | HTMX 2.0.3 y JavaScript propio en línea | Sí |
| Fuente | Manrope autoalojada (`static/fonts`, precarga en `components/_fonts.html`), pesos 400 a 800 | Sí |
| Colores reales | primario `#D42200`, primario oscuro `#A81800`, primario claro `#FF4422`, acento `#F06000`, acento oscuro `#C85000`, acento claro `#FF8833`, plata `#C8C8C8`, texto `#1A1A1A`, barra lateral `#171717`, fondo `#F7F7F8`, éxito `#16A34A`, error `#DC2626` | Sí |
| Componentes repetidos | Tarjetas `.panel-card`, tablas con Tailwind, chips de nivel (`bg-red-100`…), selectores y botones `btn-*`, insignias del menú | Se conservan; lo nuevo usa `pd-*` |
| Gráficos | Antes eran barras CSS (`div` con ancho en %) y mini-barras con `span` | Se reemplazan por SVG |
| Librerías de gráficos | Ninguna | No se agrega ninguna |

## 1. Tokens (`:root`)

| Grupo | Variables |
|---|---|
| Marca | `--pd-primario`, `--pd-primario-osc`, `--pd-primario-claro`, `--pd-acento`, `--pd-acento-osc`, `--pd-acento-claro`, `--pd-degradado` (`#D42200` → `#C85000`; el texto blanco queda a 4,6:1 o más), `--pd-degradado-suave`, `--pd-tinte` |
| Superficies | `--pd-carbon` (barra lateral), `--pd-fondo`, `--pd-superficie`, `--pd-superficie-2`, `--pd-borde`, `--pd-borde-fuerte` |
| Texto | `--pd-texto` (16:1), `--pd-texto-2`, `--pd-texto-3` (4,8:1 sobre blanco) |
| Semánticos | `--pd-exito`, `--pd-aviso`, `--pd-peligro` y `--pd-info`, cada uno con su `-fondo`; el texto sobre su fondo cumple AA |
| Series | `--pd-serie-1` a `--pd-serie-6` (rojo, naranja, carbón, naranja claro, gris, vino) y `--pd-pista` |
| Espaciado | `--pd-e-1` a `--pd-e-10`, escala de 4 px |
| Radios | `--pd-r-sm` 8, `--pd-r` 12, `--pd-r-lg` 16, `--pd-r-xl` 20, `--pd-r-pildora` |
| Sombras | `--pd-sombra-1` a `--pd-sombra-3` y `--pd-sombra-marca` |
| Tipografía | `--pd-fuente` y tamaños `--pd-t-xs` (12) a `--pd-t-cifra-xl` (42) |

**Tema oscuro (opcional, no activado).** El bloque `[data-tema="oscuro"]` al final
del CSS solo cambia variables. Para probarlo, ponga `data-tema="oscuro"` en `<html>`.

## 2. Catálogo de componentes

| Componente | Clases | Uso mínimo |
|---|---|---|
| Cabecera de página | `pd-cabecera`, `pd-etiqueta`, `pd-titulo`, `pd-subtitulo`, `pd-acciones` | `<header class="pd-cabecera"><div><span class="pd-etiqueta">Gestión</span><h1 class="pd-titulo">…</h1><p class="pd-subtitulo">…</p></div><div class="pd-acciones">botones</div></header>` |
| Tarjeta | `pd-tarjeta`, `pd-tarjeta-cabecera`, `pd-tarjeta-titulo`, `pd-tarjeta-sub`, `pd-tarjeta-pie` | Tarjeta de gráfico: título, subtítulo, acciones o chip a la derecha, el gráfico y la leyenda que trae la figura |
| Tarjeta destacada | `pd-tarjeta pd-destacada` | Degradado de marca con texto blanco. Usarla una sola vez por fila |
| Tarjeta KPI | `pd-kpi`, `pd-kpi-cabeza`, `pd-kpi-icono`, `pd-kpi-etiqueta`, `pd-kpi-fila`, `pd-cifra` (`--xl`, `--sm`), `pd-kpi-spark`, `pd-kpi-nota` | Ícono, cifra, variación y sparkline. En formato compacto (`pd-kpi--compacta`) el gráfico, un anillo o un medidor, va a la izquierda |
| Variación | `pd-var`, `pd-var--buena`, `pd-var--mala` | `templates/chatbot/panel/_kpi_variacion.html` con `k` (`tablero.kpis()`): flecha ▲/▼, porcentaje y, para lectores de pantalla, el valor anterior |
| Chip de estado | `pd-chip` + `--exito`, `--aviso`, `--peligro`, `--info`, `--marca`, `--oscuro`; punto `pd-chip-punto` | `<span class="pd-chip pd-chip--exito"><span class="pd-chip-punto"></span>Confirmada</span>` |
| Chip de nivel | `pd-chip pd-nivel--alto`, `--medio`, `--bajo` | Nivel de una queja |
| Pestañas | `pd-pestanas`, `pd-pestana` con `aria-selected="true"` o `aria-current="page"` | Listo para la fase 2 |
| Barra de píldoras | `pd-pildoras`, `pd-pildora` con `aria-current="true"` | Rango rápido del tablero |
| Botones | `pd-btn` + `--primario`, `--oscuro`, `--fantasma`, `--sm` | Altura mínima de 40 px (32 px en `--sm`) |
| Campos y filtros | `pd-label`, `pd-input`, `pd-select`, `pd-filtros` | Filtros de quejas y rango personalizado |
| Plegable | `details.pd-plegable` | «Rango personalizado» |
| Estado vacío | `pd-vacio`; en plantilla, `{% estado_vacio "texto" %}` | Dibujo de barras grises y el texto «Aún no hay datos en este periodo.» |
| Tabla moderna | `pd-tabla-caja` (encabezado fijo con scroll), `pd-tabla`, `pd-tabla--compacta`, `pd-num` | Hover por fila; las cifras se alinean a la derecha con `tabular-nums` |
| Tarjeta de lista | `pd-lista`, `pd-item`, `pd-avatar` (`--alto`, `--medio`, `--marca`), `pd-item-meta`, `pd-item-texto`, `pd-franja--alta`, `--media`, `--baja`, `pd-fecha` | Últimas quejas, sugerencias y agenda |
| Menú lateral | `pd-menu`, `pd-menu-grupo`, `pd-insignia`, `pd-rol`, `details.pd-usuario`, `pd-colapsar`, `pd-ocultable` | `_panel_base.html` y `_nav_links.html` |
| Acceso rápido | `pd-acceso` | Inicio |

## 3. Gráficos SVG (`apps/core/graficos_svg.py`)

Cada función devuelve una `<figure>` con:

- el SVG, con `role="img"`, `aria-label` y `<title>`;
- una tabla oculta (`div.sr-only`) con los mismos datos;
- la leyenda, cuando el gráfico la necesita.

Si no hay datos (vacío, todo en cero o `None`), la función devuelve el estado
vacío y no divide por cero. Todo texto que recibe se escapa.

| Función | Etiqueta de plantilla | Uso en el tablero o en el inicio |
|---|---|---|
| `sparkline(valores, titulo, etiquetas, clase)` | `{% sparkline %}` | KPI con la serie diaria |
| `mini_barras(...)` | `{% mini_barras %}` | Tendencia de cada tipo de queja |
| `area(series, etiquetas, titulo)` | (en la vista) | Conversaciones, solicitudes y quejas por día. Las bandas por día muestran un tooltip con todas las series |
| `donut(segmentos, titulo, centro, centro_sub)` | `{% donut %}` | Quejas por tipo (con enlace para filtrar) y niveles en el inicio |
| `anillo(porcentaje, titulo)` = `anillo_progreso` | `{% anillo %}` | Abandono, respaldo, contactos y consumo de la nube |
| `medidor(valor, meta, titulo, unidad)` | `{% medidor %}` | p50 frente a `TABLERO_META_P50_S` |
| `barras_h(filas, titulo, intensidad=True)` | `{% barras_h %}` | Abandono por paso (más oscuro = más casos), descartes, tiempos por origen y datos rechazados |
| `barras_apiladas(filas, titulo)` | `{% barras_apiladas %}` | Origen de las respuestas, tipo de cliente y prioridad |
| `embudo(etapas, titulo)` | `{% embudo %}` | Embudo con el % de paso entre etapas |
| `mapa_calor(matriz, filas, columnas, titulo)` | `{% mapa_calor %}` | Actividad por día de la semana y hora |

- **Colores:** solo clases (`pd-s1` a `pd-s6`, `pd-ok`, `pd-aviso`, `pd-peligro`, `pd-s-claro` sobre la tarjeta destacada).
- **Tooltip:** `data-tip` más `<title>`; lo muestra `panel_graficos.js` con el puntero o con el foco.
- **Animación de entrada:** la clase `pd-anim`. Se apaga con `prefers-reduced-motion` o con `data-sin-animacion` en `<html>`.
- **Blanco y negro:** al imprimir, las series pasan a grises de distinta intensidad con borde negro. Las líneas se distinguen por el trazo: continuo, guiones y puntos. Los valores también se leen como números en las leyendas y en las etiquetas.

## 4. Accesibilidad y responsivo

- **Contraste:** cumple AA en el texto. Sobre el degradado el texto es blanco, a 4,6:1 como mínimo. El texto secundario es `--pd-texto-3`.
- **Foco:** el foco visible de `custom.css` (`.panel-shell … :focus-visible`) vale también para los componentes nuevos.
- **Menú:** el colapsado se recuerda en `localStorage`, dentro de `try/catch`. En modo colapsado, cada enlace muestra su nombre en `title`, y el botón tiene `aria-expanded` y `aria-label`.
- **Animaciones:** el movimiento respeta `prefers-reduced-motion`.
- **Anchos revisados:** 1440, 1024, tablet y 380 px.
  - Las rejillas pasan de 4 columnas a 2 y a 1.
  - Los SVG escalan con su `viewBox`.
  - Por debajo de 400 px las cifras y los títulos bajan de tamaño y los botones de la cabecera ocupan el ancho.
  - El menú lateral pasa a la barra móvil desde 1024 px hacia abajo.

## 5. Datos de demostración

```
python manage.py generar_datos_demo_panel            # 4 semanas de datos sintéticos
python manage.py generar_datos_demo_panel --limpiar  # borra solo los marcados DEMO-PANEL
```

El comando se niega en cuatro casos: con los ajustes de producción, con
`db.sqlite3`, con cualquier base que no empiece por `db.mejoras` y con la base
de pruebas.

## 6. Fases siguientes (NO hechas todavía)

- **Fase 2: listas y fichas** de Solicitudes, Conversaciones, Alertas y Cotizaciones.
  - Usar `pd-tabla` con filtros en `pd-pildoras`.
  - La ficha lleva una **línea de tiempo de eventos** (EventoSolicitud) y la **conversación como burbujas** (cliente y asistente, con el origen y el tiempo de cada respuesta).
- **Fase 3:** APU, Catálogo, Parámetros de costo, Agenda y formularios, con `pd-input`, `pd-select` y validación visible.
- **Opcional:**
  - activar el **tema oscuro** (las variables ya están);
  - una **búsqueda rápida**, con atajo de teclado, sobre solicitudes y conversaciones.
