# Contexto técnico — Sección 2.6 (Portal web público)

- **Fecha de la revisión:** 2026-11-04
- **Alcance:** código actual en disco de `Web_p8/` (rama `main`, incluidos los cambios sin commit). Rutas relativas a `Web_p8/`.
- **Modo:** solo lectura. No se modificó ningún archivo del proyecto ni se hizo commit. El servidor se levantó en local (Waitress, configuración de producción, puerto 8799, sin túnel), se usó solo para medir y se detuvo al terminar (`taskkill /T`).
- **Entorno medido:** Django 6.0.6, WhiteNoise 6.12.0, Waitress 3.0.2 (`venv/Scripts/pip show …`). Navegador: Chromium 1243 de Playwright 1.63.0 (caché de npx `npm-cache/_npx/e41f203b7505f1fb`).
- **Cambios sin commit que afectan al portal** (`git status`/`git diff --stat`): `apps/portal/admin.py`, `apps/portal/models.py`, `templates/components/footer.html`, `templates/components/whatsapp_button.html` (cambia el número de WhatsApp a 573123198088), `templates/portal/privacy_policy.html` (73 líneas cambiadas) y las migraciones nuevas `0012`/`0013` de `apps/portal`.

---

## 1. Páginas y contenido

### 1a) Inventario de páginas

Todas las vistas están en `apps/portal/views.py`, las rutas en `apps/portal/urls.py:4-18` y todas las plantillas heredan de `templates/base.html`.

| Página | URL | Vista | Plantilla | Secciones, en orden |
|---|---|---|---|---|
| Inicio | `/` | `HomeView` (TemplateView, `views.py:5-13`) | `portal/home.html` | Hero · banda de estadísticas · servicios · proyectos destacados · proceso · CTA del chatbot · cobertura con mapa · garantías (ver 1b) |
| Sobre nosotros | `/sobre-nosotros/` | `AboutView` (`views.py:16`) | `portal/about.html` | Encabezado (`:14`) · historia (`:22-26`, ilustración SVG `:17` del bloque) · misión/visión/valores (`:61-81`) · sectores en los que trabajamos (`:93`) · CTA al chat (`:120`) |
| Servicios | `/servicios/` | `ServicesView` (`:20`) | `portal/services.html` | Encabezado (`:16`) · tarjeta Remodelación con foto (`:29-39`) · tarjeta Construcción Nueva con foto (`:57-67`) · CTA al chat (`:88`) |
| Remodelación | `/servicios/remodelacion/` | `ServicesRemodelingView` (`:24`) | `portal/services_remodeling.html` | Encabezado (`:18`) · nota de precios de referencia 2026 (`:30`) · Pisos (`:40`) · Paredes (repello y estuco) (`:90`) · Pintura (`:160`) · Cielos rasos (`:203`) · CTA al chat (`:248`). Bloques seguidos, **sin acordeón ni pestañas** |
| Construcción | `/servicios/construccion/` | `ServicesConstructionView` (`:28`) | `portal/services_construction.html` | Encabezado (`:18`) · Preparación del terreno (`:37`) · Cimentación (`:68`) · Estructura y mampostería (`:92`) · Instalaciones hidrosanitarias (`:130`) · CTA al chat (`:154`) |
| Proyectos | `/proyectos/` | `ProjectsView` (ListView, `:32-49`) | `portal/projects.html` | Encabezado (`:16`) · barra de filtros (`:24-38`) · cuadrícula de 14 tarjetas (`:41-`) · mensaje "sin resultados" (`:96`) · CTA al chat (`:105`) |
| Cómo trabajamos | `/como-trabajamos/` | `ProcessView` (`:52`) | `portal/process.html` | Encabezado (`:14`) · línea de tiempo de 6 pasos (`:38-112`) · preguntas frecuentes en acordeón, 4 ítems (`:134-177`) · CTA al chat (`:190`) |
| Aprende (índice) | `/aprende/` | `LearnIndexView` (ListView, `:72-78`) | `portal/learn_index.html` | Encabezado (`:18`) · tarjetas de artículos publicados (`:26-44`) · CTA al chat (`:46-51`) |
| Aprende (artículo) | `/aprende/<slug>/` | `LearnDetailView` (DetailView, `:81-95`) | `portal/learn_detail.html` | Miga de pan y título (`:11-22`) · cuerpo Markdown (`:28-30`) · anterior/siguiente (`:33-48`) · "Ver todas las guías" (`:50-54`) · CTA al chat (`:57-64`) |
| Cobertura | `/cobertura/` | `CoverageView` (`:56`) | `portal/coverage.html` | Encabezado (`:14`) · sede principal Popayán (`:23-37`) · cobertura nacional con 6 ciudades (`:41-61`) · viáticos (`:64-78`) · mapa SVG (`:86-`) · CTA al chat (`:131`) |
| Contacto | `/contacto/` | `ContactView` (`:60`) | `portal/contact.html` | Encabezado (`:14`) · información de contacto: WhatsApp, sede y cobertura (`:26-60`) · "¿Prefieres chatear?" (`:70-80`) · preguntas rápidas que abren el chat con un texto ya escrito (`:84-95`) |
| Política de privacidad | `/politica-privacidad/` | `PrivacyPolicyView` (`:64`) | `portal/privacy_policy.html` | Encabezado con fecha de vigencia (`:7-8`) · aviso Ley 1581/Decreto 1377 (`:15-19`) · secciones 1-8 (`:21-81`) · enlace a Términos (`:84`) |
| Términos y condiciones | `/terminos-condiciones/` | `TermsView` (`:68`) | `portal/terms_conditions.html` | Encabezado (`:7`) · secciones 1-8: precios, garantía, alturas, subida de materiales, cambios de alcance, materiales del cliente, limpieza, visita (`:15-54`) · enlace a Privacidad (`:60`) |

### 1b) Inicio (`templates/portal/home.html`)

| # | Sección (líneas) | Origen de los datos | Llamados a la acción |
|---|---|---|---|
| 1 | Hero (`:16-86`): eyebrow, H1 "Construimos espacios / que perduran." (`:30-33`), insignia "+20 años" (`:36-39`), descripción, 3 beneficios (`:63-76`), "Popayán · Cauca · Toda Colombia" | Fijos en la plantilla. La foto de fondo es un fondo CSS (`static/css/custom.css:234-242`, `hero-bg.jpg`) | "Cotiza tu proyecto" → `openChatWidget()`, **abre el chat** (`:47-53`). "Ver proyectos" → `{% url 'projects' %}`, **otra página** (`:54-59`) |
| 2 | Banda de estadísticas (`:92-122`): 20 años, 100 proyectos, 5+ ciudades, 3 meses de garantía | Fijos (`data-target="20"`, `"100"`). La animación de conteo está en `:529-553` (IntersectionObserver) | — |
| 3 | Servicios (`:128-210`): 4 tarjetas, Remodelación / Construcción Nueva / Acabados Premium / Instalaciones (`h3` en `:147,161,175,189`) | Fijos | "Ver más" → `services_remodeling`, `services_construction`, `services_remodeling`, `services_construction` (`:151,165,179,193`); "Ver todos los servicios" → `services` (`:201`) |
| 4 | Proyectos destacados (`:214-284`) | **Base de datos**: `GalleryProject.objects.filter(is_featured=True)[:6]` (`views.py:10`). Hoy hay 8 destacados en la base y se muestran los 6 primeros por `order` | "Ver todos los proyectos" → `projects` (`:277`) |
| 5 | ¿Cómo trabajamos? (`:290-359`): 6 pasos | Fijos | "Ver proceso completo" → `process` (`:352`) |
| 6 | CTA del chatbot (`:365-390`) | Fijo | "Hablar con el Asistente" → `openChatWidget()`, **abre el chat** (`:381`) |
| 7 | ¿Dónde trabajamos? (`:396-474`): texto, lista de ciudades y mapa SVG | Lista de ciudades **fija en la vista** (`views.py:12`, 6 ciudades). El mapa es SVG fijo en la plantilla (`:432-469`) | "Ver cobertura completa" → `coverage` (`:421`) |
| 8 | Trabajamos con Seriedad (`:480-524`): garantía de 3 meses, precio fijo, visita gratis | Fijos | — |

Siempre presentes, desde `base.html:98-107`: navbar (botón "Solicitar Cotización" → chat, `navbar.html:31`), pie de página, widget de chat flotante (**abre el chat**) y botón flotante de **WhatsApp** (`whatsapp_button.html:2-3`, `https://wa.me/573123198088`).

`all_projects_count` se envía al contexto (`views.py:11`), pero `home.html` no lo usa (NO ENCONTRADO en la plantilla).

### 1c) Portafolio

- **Filtrado:** **JavaScript del lado del cliente, sin recarga ni HTMX.** Los botones llaman a `filterProjects(cat)` (`projects.html:25-37`), que oculta o muestra los `.project-item` según su `data-category` y actualiza `aria-pressed` (`projects.html:117-136`). La plantilla siempre pinta **todos** los proyectos (`{% for project in all_projects %}`, `:42`).
- La vista también acepta `?categoria=` y filtra `projects` (`views.py:37-42`), y pasa `active_category` (`:48`). **La plantilla no usa ninguno de los dos.** Comprobado: `/proyectos/?categoria=militar` muestra los 14 proyectos (prueba con Playwright). Al hacer clic en "Militar / Seguridad" quedan 4 visibles y la URL no cambia.
- **Imagen de cada tarjeta:** `GalleryProject.get_image_url()` (`apps/portal/models.py:201-208`) sigue este orden: 1) la foto subida desde el admin (`image`, `upload_to='projects/'`); 2) si no hay, `static/images/projects/<slugify(name)>.webp`, solo si el archivo existe (`finders.find`); 3) si tampoco existe, `None`, y la plantilla dibuja un SVG con el color de la categoría (`projects.html:49-60`, `home.html:233-248`).
- **Conteo actual** (consulta ORM sobre `db.sqlite3` de desarrollo, script de solo lectura): **14 proyectos: 0 con foto subida, 14 con foto del repositorio, 0 con ilustración SVG.** Por categoría: residencial 6, militar 4, educativo 3, empresarial 1. Destacados: 8. Concuerda con los 14 `.webp` de `static/images/projects/`.
- **NO CONFIRMADO:** si la base de producción (`DJANGO_SQLITE_PATH` de `.env.produccion`) tiene los mismos 14 proyectos. La medición en producción cargó 16 imágenes en `/proyectos/` en escritorio (14 proyectos + 2 logos), lo que lo sugiere.

### 1d) Cobertura y mapa

- **Generador:** `tools/geo-map/generate-map.mjs`. Usa `world-atlas` (`countries-50m.json`, Natural Earth 1:50m) y extrae Colombia (ISO 170, `:22,34-43`) con `topojson-client`. Proyecta con `d3-geo`, `geoMercator().fitSize([400,500])` (`:48`), y escribe por stdout un JSON con `viewBox`, `path` y las ciudades con sus `x,y` (`:58-64`). Las dependencias están en `tools/geo-map/package.json`.
- **Ciudades** (`generate-map.mjs:25-32`, lat/lon WGS84): Popayán (sede), Medellín, Pereira, Bogotá, Cali y Santander de Quilichao.
- **Tipo:** **SVG estático generado una sola vez y pegado a mano** en la plantilla (`tools/geo-map/README.md`: "No es una dependencia del sitio… se pega a mano"). No es interactivo: no tiene JavaScript, tooltips ni enlaces. El mismo SVG está duplicado en `home.html:432-469` y en `coverage.html:86-125` (aprox.). El README solo menciona `home.html` como destino.
- **Qué muestra:** el contorno de Colombia (`fill #E5E7EB`); Popayán como punto rojo con halo y la etiqueta "Popayán ★"; Bogotá, Medellín y Cali en naranja; Pereira y Santander de Quilichao en gris; y una leyenda de "Sede principal" y "Ciudades atendidas" (`coverage.html`, bloque `<svg>`). La página de cobertura añade texto sobre la sede, la cobertura nacional evaluada caso a caso (rentabilidad y accesibilidad), una lista de 6 ciudades más "Otras ciudades" (`:55-60`) y los viáticos (`:64-78`).
- **Inconsistencia de la leyenda:** Pereira y Santander de Quilichao se dibujan en gris `#C8C8C8`, un color que la leyenda no explica.

### 1e) Aprende

- **Modelo:** `ArticuloEducativo` (`apps/portal/models.py:220-264`), con `slug` único, `titulo`, `resumen_corto` (300), `contenido` (Markdown), `orden`, `publicado` y fechas.
- **Edición:** desde el admin de Django (`apps/portal/admin.py:17-27`): lista con `orden`/`publicado` editables, filtro por `publicado`, búsqueda y `prepopulated_fields = {'slug': ('titulo',)}`. La carga inicial se hace con `python manage.py load_articulos [--actualizar]` desde `docs/contenido_educativo/contenido_educativo_ampliado.md` (`management/commands/load_articulos.py:26`). Es idempotente y por defecto no sobrescribe ediciones hechas en el admin (`:9-14,62-72`).
- **Render del Markdown:** `contenido_html` → `render_markdown()` (`models.py:262-264`, `apps/portal/articulos.py:135-139`) con `markdown-it-py`, preset `commonmark`, `html: False` (`articulos.py:44`). **Saneamiento:** no se usa un sanitizador aparte. La seguridad depende de que `html: False` escape el HTML crudo, y el resultado se marca con `mark_safe` (`articulos.py:136-139`). **NO CONFIRMADO** si se filtran URLs `javascript:` en los enlaces Markdown: markdown-it valida los enlaces por defecto (`validateLink`), pero no se verificó en este proyecto.
- **Slugs estables:** el slug se genera con `slugify(titulo)` solo al crear (`articulos.py:112`, `load_articulos.py:62-64`). Con `--actualizar` se cambian título, resumen, contenido y orden, pero nunca el slug (`load_articulos.py:10-12,56-61`). El `help_text` del modelo advierte que no se cambie (`models.py:232-234`). Motivo documentado: el slug es el identificador para enlazar desde el chatbot (`models.py:224-227`). En el admin, `prepopulated_fields` solo sugiere el slug al crear.
- **Relación con el glosario del chatbot:** `apps/chatbot/engine/glosario.py` lleva un mapa fijo `TERMINOS_GLOSARIO` de slug → frases gatillo, con 8 entradas (`:49-60`). Cuando una de esas frases aparece en respuestas del RAG o de las FAQ (y solo ahí, `:10-13`; llamadas en `router.py:241,363` y `rules/nlp_engine.py:155`), la convierte en `<a href="/aprende/<slug>/" class="chat-glosario-term" title="resumen_corto">`. Solo enlaza artículos con `publicado=True`, consultados en vivo (`:98-112`), y escapa todo el texto original (`:15-26,183`). En el navegador pasa por `marked` + `DOMPurify` (`static/js/chat.js:64-66`).
- **Datos actuales:** 8 artículos, todos publicados. Sus slugs coinciden uno a uno con las claves de `TERMINOS_GLOSARIO`: `como-tomar-medidas-para-tu-proyecto`, `tipos-de-cubierta-y-techo`, `que-es-enchapar`, `como-es-el-proceso-de-instalar-un-piso`, `que-es-el-estuco-y-sus-acabados`, `repello-que-es-y-por-que-es-necesario`, `drywall-vs-construccion-tradicional` y `que-son-los-viaticos-y-quien-los-paga` (consulta ORM).
- Hay pruebas en `apps/portal/test_aprende.py` y `apps/chatbot/tests.py:960-1022`. **No se ejecutaron** en esta revisión.

### 1f) Páginas legales

- **Dónde se enlazan:**
  - Pie de página, barra inferior (`footer.html:90,92`).
  - Enlaces cruzados entre ambas páginas (`privacy_policy.html:84`, `terms_conditions.html:60`).
  - En el chatbot, el paso de autorización de datos enlaza a la Política: `[Política de privacidad]({self.url_politica})` (`apps/chatbot/engine/rules/conversation_manager.py:1247-1248`), con `url_politica=reverse_lazy("privacy_policy")` (`router.py:53`).
  - Términos y condiciones **no** se enlaza desde el chatbot (NO ENCONTRADO).
  - Las dos páginas no aparecen en la navbar.
- **Datos por completar:**
  - `privacy_policy.html:8`: **"Fecha de entrada en vigencia: [día] de [mes] de 2026."**, marcador pendiente.
  - La política sí trae NIT `10290459-6`, la dirección `CLL 13 NRO 11A 06`, el correo y el teléfono (`:23-28`).
  - En `terms_conditions.html` no se encontraron marcadores entre corchetes (`grep "\["`).
- Ninguna de las dos define `meta_description` propia (heredan la de `base.html:7`).

### 1g) Páginas de error

- **404 y 500 personalizadas: NO ENCONTRADO.** No existen `templates/404.html` ni `templates/500.html`, y no hay `handler404`/`handler500` en `config/urls.py`. Solo existe `templates/403.html`.
- Con DEBUG=False, `/no-existe/` devuelve la página genérica de Django: `<html lang="en">… <h1>Not Found</h1>`, 179 bytes (`curl` al servidor local de producción).

---

## 2. Diseño y adaptabilidad

### 2a) Sistema de diseño

- **Colores:** hay dos fuentes paralelas con los mismos valores.
  - Variables CSS en `static/css/custom.css:5-31`: `--color-primary #D42200`, `--color-primary-dark #A81800`, `--color-primary-light #FF4422`, `--color-accent #F06000`, `--color-accent-light #FF8833`, `--color-silver #C8C8C8`, `--color-dark #1A1A1A`, la escala de grises de Tailwind y success/error.
  - `tailwind.config` en línea en `templates/base.html:25-57`, con hexadecimales repetidos en lugar de referencias a las variables.
  - Además hay colores fijos sueltos: `navbar.html:77,82`, el estilo de filtros que se inyecta por JS (`projects.html:139-152`), los degradados en línea (`home.html:365`) y los colores por categoría en `models.py:192-199`.
- **Tipografía:** una sola familia, Manrope 400-800, cargada en `templates/components/_fonts.html:7-9` y referenciada como `--font-primary` (`custom.css:37-39`; Tailwind `heading`/`body` → `var(--font-primary)`, `base.html:42-43`). La escala `--text-xs…--text-hero` está en `custom.css:40-56`.
- **Componentes reutilizables:**
  - Parciales en `templates/components/`: `_fonts`, `navbar`, `footer`, `chat_widget`, `whatsapp_button`.
  - **No existen** los parciales `hero`, `service_card`, `project_card`, `stats_bar`, `cta_banner` ni `chat_bubble` que lista el CLAUDE.md; esas piezas se repiten en cada plantilla.
  - Clases propias en `custom.css`: `.btn-primary` (`:155`), `.btn-secondary` (`:178`), `.nav-link` (`:125`), `.hero*` (`:203-356`), `.stats-bar` (`:358`), `.section-tag` (`:365`), `.service-card`/`.service-icon` (`:389,422`), `.project-card`/`.project-placeholder` (`:443,456`), `.process-step`/`.step-number` (`:497,501`), los del widget de chat (`:520-1000`), `.footer`/`.footer-link` (`:1108-1121`), `.fade-up` (`:1126-1139`) y `.page-hero` (`:1169`).
  - Las plantillas marcan los componentes con comentarios `<!-- COMPONENTE: … -->`.

### 2b) Diseño adaptable

- **Puntos de quiebre:** los de Tailwind por defecto (`sm` 640, `md` 768, `lg` 1024, `xl` 1280). La config no los redefine (`base.html:25-57`). En CSS propio se usan `min-width:1024px`, `max-width:1023.98px`, `min-width:640px`, `max-width:640px` y `max-height:520px` (`custom.css:214,273,323,334,343,598,1028,1309`).
- **Menú en móvil:** por debajo de `md` aparece la hamburguesa (`navbar.html:37-45`). El menú es un desplegable bajo la barra, **no una superposición a pantalla completa**: anima `max-height` de 0 a `scrollHeight` (`navbar.html:51-53`, `static/js/main.js:16-41`), actualiza `aria-expanded`/`aria-hidden`, convierte las líneas en una X y se cierra con un clic fuera (`main.js:44-50`). Los enlaces tienen un alto mínimo de 44px (`navbar.html:80`). En `md` hay navegación horizontal, y el botón CTA aparece solo desde `lg` (`navbar.html:31`). El estado activo se marca con la clase `.active` (`custom.css:146-151`) y no con `aria-current`. En el menú móvil solo Inicio y Aprende marcan su estado activo (`navbar.html:55-60`).
- **Widget de chat:** en escritorio es un panel de 380×600 px abajo a la derecha (`custom.css:565-584`; medido 380×600 a 1440×900). En modo compacto (`max-width:640px` o `max-height:520px`) ocupa la pantalla completa (`custom.css:598-617`; medido 320×640 en una ventana de 320×640). La altura se ajusta al *visual viewport* cuando aparece el teclado (`chat.js:411-444`) y se bloquea el scroll del fondo con `html.chat-abierto` (`custom.css:614-616`).
- **Comprobado con Playwright:** no hay scroll horizontal a 320 px en ninguna de las 13 páginas (`scrollWidth = clientWidth = 320`). La cuadrícula de proyectos tiene 2 columnas a 768 px (`348px 348px`) y 3 a 1440 px.

### 2c) Accesibilidad

| Aspecto | Estado | Evidencia |
|---|---|---|
| Idioma declarado | `lang="es-CO"` | `base.html:3`. La página 404 de Django está en `lang="en"` |
| Texto alternativo | Logos (`navbar.html:10`, `footer.html:11`), fotos de proyecto (`"{{name}}, {{city}}"`, `projects.html:51`, `home.html:234`) y fotos de servicios (`services.html:30,58`) tienen `alt`. Los SVG decorativos usan `aria-hidden="true"`. Los mapas usan `aria-label` sin `role="img"` (`home.html:433`, `coverage.html:87`) | Playwright: las 8 imágenes de inicio tienen `alt` no vacío |
| ARIA | `aria-label` en navbar, CTA y botones flotantes. `aria-labelledby` en las secciones de inicio. `aria-pressed` en los filtros. `aria-expanded` en el acordeón (`process.html:141…`) y en la hamburguesa. El chat tiene `role="dialog"`, `aria-hidden`, `role="log"` + `aria-live="polite"` (`chat_widget.html:17-21,47`) y un selector de horarios con `listbox`/`aria-activedescendant` (`chat.js:129-211`) | — |
| Saltar al contenido | **NO ENCONTRADO** en el portal. `<main>` no tiene `id` (`base.html:100`). Solo hay `.panel-skip-link` para el panel de administración (`custom.css:1295-1300`) | Playwright: 0 enlaces de salto en las 13 páginas |
| Teclado: menú móvil | **Problema:** con el menú cerrado, sus 7 elementos siguen recibiendo el foco con Tab, porque solo se ocultan con `max-height:0` + `overflow:hidden`, sin `hidden`/`inert`. No hay cierre con Escape | Playwright a 320 px: Tab 3-9 cae dentro de `#mobile-menu` cerrado |
| Teclado: widget | Escape cierra el chat y devuelve el foco al botón (`chat.js:620-622,484`); al abrir en escritorio el foco va al campo de texto (`:472`); Enter envía (`:607`). **Sin trampa de foco ni `aria-modal`**: con el chat abierto, Tab sale del panel hacia el botón de WhatsApp y la página | Playwright: secuencia `chat-send-btn → whatsapp-btn → BODY → A…` |
| Movimiento reducido | Se respeta `prefers-reduced-motion` | `custom.css:489,987,1302` |

**Contraste** (fórmula WCAG 2.1 de luminancia relativa, calculada con Python a partir de los hexadecimales de `custom.css`/Tailwind; umbrales AA: 4.5:1 para texto normal, 3:1 para texto grande o componentes):

| Par texto / fondo | Colores | Razón | AA texto normal |
|---|---|---|---|
| Blanco sobre primario (inicio del degradado de `.btn-primary`, burbuja del usuario) | #FFFFFF / #D42200 | 5.21:1 | Cumple |
| Blanco sobre acento (final del degradado de `.btn-primary` y `.stats-bar`) | #FFFFFF / #F06000 | 3.29:1 | **No cumple** (solo texto grande) |
| Blanco sobre primary-dark (`.stats-bar`, cabecera del chat) | #FFFFFF / #A81800 | 7.51:1 | Cumple |
| Primario sobre blanco (enlaces, `.section-tag`, `.btn-secondary`) | #D42200 / #FFFFFF | 5.21:1 | Cumple |
| Primario sobre gray-50 | #D42200 / #F9FAFB | 4.99:1 | Cumple |
| dark sobre blanco (títulos) | #1A1A1A / #FFFFFF | 17.40:1 | Cumple |
| gray-800 sobre blanco (cuerpo) | #1F2937 / #FFFFFF | 14.68:1 | Cumple |
| gray-700 sobre blanco (`.nav-link`) | #374151 / #FFFFFF | 10.31:1 | Cumple |
| gray-500 sobre blanco (descripciones) | #6B7280 / #FFFFFF | 4.83:1 | Cumple |
| gray-500 sobre gray-50 | #6B7280 / #F9FAFB | 4.63:1 | Cumple (justo) |
| gray-400 sobre blanco (ciudad en las tarjetas de proyecto, `home.html:261`) | #9CA3AF / #FFFFFF | 2.54:1 | **No cumple** |
| gray-400 sobre gray-900 (enlaces del pie) | #9CA3AF / #111827 | 6.99:1 | Cumple |
| gray-500 sobre gray-900 (copyright y enlaces legales del pie, `footer.html:86-92`) | #6B7280 / #111827 | 3.67:1 | **No cumple** |
| gray-300 sobre dark (descripción del hero) | #D1D5DB / #1A1A1A | 11.81:1 | Cumple |
| accent-light sobre dark (hero) | #FF8833 / #1A1A1A | 7.31:1 | Cumple |
| Acento sobre blanco (términos del glosario en el chat) | #F06000 / #FFFFFF | 3.29:1 | **No cumple** |
| Blanco sobre green-600 (botón de WhatsApp del pie) | #FFFFFF / #16A34A | 3.30:1 | **No cumple** |
| Blanco sobre #25D366 (ícono del botón flotante de WhatsApp) | #FFFFFF / #25D366 | 1.98:1 | No cumple 3:1 para ícono |
| Blanco sobre los colores de categoría (insignias, aproximado: en realidad llevan alfa `CC` sobre la foto) | azul 5.17 · morado 5.70 · verde 3.30 · ámbar 3.19 | — | Verde y ámbar **no cumplen** |

El contraste del texto del hero sobre la foto con overlay **no se calculó** porque depende de los píxeles de la imagen (NO CONFIRMADO). El CSS afirma que se pensó para AA (`custom.css:244-250`).

### 2d) Dependencias externas en las plantillas del portal

| Recurso | URL (plantilla:línea) | ¿Versión fija? | SRI | Versión servida (medida) |
|---|---|---|---|---|
| Tailwind CSS (CDN Play) | `https://cdn.tailwindcss.com` (`base.html:24`) | **No** | No | 302 → 3.4.17. La consola avisa "should not be used in production" |
| Google Fonts, Manrope | `fonts.googleapis.com/css2?family=Manrope:wght@400;500;600;700;800&display=swap` (`_fonts.html:9`) | N/A (servicio) | No (no aplica a CSS dinámico) | v23 |
| Lucide | `https://unpkg.com/lucide@latest/dist/umd/lucide.min.js` (`base.html:63`) | **No (`@latest`)** | No | 302 → 1.68.0 |
| HTMX | `https://unpkg.com/htmx.org@2.0.3/dist/htmx.min.js` (`base.html:66`) | Sí | No | 2.0.3. **No se encontró uso de atributos `hx-` en el portal** |
| marked | `https://unpkg.com/marked@12/marked.min.js` (`base.html:70`) | Parcial (mayor) | No | 302 → 12.0.2 |
| DOMPurify | `https://unpkg.com/dompurify@3/dist/purify.min.js` (`base.html:71`) | Parcial (mayor) | No | 302 → 3.4.17 |

No hay ningún atributo `integrity` en `templates/base.html` ni en `components/`. Todos los scripts usan `defer` salvo Tailwind, que se carga de forma síncrona en `<head>`.

---

## 3. Aspectos técnicos

### 3a) SEO

| Elemento | Estado | Evidencia |
|---|---|---|
| `<title>` por página | Sí, las 13 páginas definen `{% block title %}` | grep `block title` en `templates/portal/*.html` |
| Meta descripción | Sí en 11 páginas. **Privacidad y Términos heredan la genérica.** En los artículos sale de `resumen_corto` | `base.html:7`; `learn_detail.html:5` |
| Open Graph | `og:type`, `og:locale`, `og:site_name`, `og:title`, `og:description`, `og:image` en la base. Solo Aprende sobrescribe `og_title`/`og_description` (`learn_index.html:6-7`, `learn_detail.html:6-7`). **`og:image` es una ruta relativa** (`/static/images/logo/logo-p8.jpeg`), cuando la especificación OG pide una URL absoluta | `base.html:11-16`; Playwright |
| JSON-LD | `LocalBusiness` sin URL, teléfono ni dirección exacta | `base.html:77-92` |
| robots.txt | **NO ENCONTRADO** (404) | `curl /robots.txt`; sin ruta en `config/urls.py` |
| sitemap.xml | **NO ENCONTRADO** (404). `django.contrib.sitemaps` no está instalado (grep) | `curl /sitemap.xml` |
| URL canónica | **NO ENCONTRADO** (`link[rel=canonical]` ausente en todas las páginas medidas) | grep `canonical`; Playwright |
| URLs semánticas | Sí, en español (`/servicios/remodelacion/`, `/aprende/<slug>/`…) | `apps/portal/urls.py` |

### 3b) Imágenes

- **Formatos:** WebP para los proyectos (14) y los servicios (2); JPEG para el fondo del hero (`hero-bg.jpg`, 190 852 B) y el logo del pie (`logo-p8.jpeg`, 18 105 B); PNG para el logo de la navbar (`logo-p8-cropped.png`, 89 434 B, mostrado a 44×44). El favicon es un SVG en línea (`base.html:74`).
- **Tamaño total de las imágenes que usa el portal:** **1 911 955 B ≈ 1,82 MB** (`du -cb` de `projects/*`, `services/*`, `logo/*` y `hero-bg.jpg`).
- **Archivo sin uso:** `static/images/hero/Fondo Hero P8 HQ.png` (9 614 642 B) no se referencia en ninguna plantilla ni CSS (grep), pero está en `static/` y por tanto `collectstatic` lo publica. Con él, `static/images` suma 11 526 597 B.
- **Carga diferida:** `loading="lazy"` + `decoding="async"` en las fotos de proyectos (`home.html:235`, `projects.html:52`). Las fotos de servicios **no** tienen `loading="lazy"` (`services.html:29-31,57-59`). Los logos tampoco, y es correcto porque están en la parte visible al cargar. Confirmado: en inicio móvil solo se piden 7 imágenes frente a 9 en escritorio.
- **Dimensiones declaradas:** todas las `<img>` del portal tienen `width`/`height` (proyectos 960×600, servicios 1200×522, logos 44×44 y 48×48). CLS medido ≤ 0,016.
- No se usa `srcset`/`<picture>` ni se generan variantes de tamaño (NO ENCONTRADO).

### 3c) Caché de estáticos y WhiteNoise en producción

- **Cómo se sirve:** `WhiteNoiseMiddleware` va justo después de `SecurityMiddleware` (`config/settings/base.py:56-58`). `operacion/start_produccion.ps1:32,40-43` ejecuta `collectstatic` y luego Waitress en `127.0.0.1:8765` detrás de un túnel de Cloudflare. Las fotos de `media/projects/` se sirven con `django.views.static.serve` solo para esa carpeta (`config/urls.py:30-33`).
- **Hallazgo importante:** `base.py:138` define `STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'`, pero **Django 5.1 eliminó ese ajuste y el proyecto corre con Django 6.0.6**. El valor efectivo es `STORAGES['staticfiles'] = django.contrib.staticfiles.storage.StaticFilesStorage` (comprobado con `settings.STORAGES`). Consecuencias, verificadas:
  - no hay manifiesto ni nombres con hash: `staticfiles/staticfiles.json` no existe;
  - no hay precompresión: 0 archivos `.gz`/`.br` en `staticfiles/`, y las respuestas no traen `Content-Encoding` aunque se envíe `Accept-Encoding: gzip, br`;
  - la caché queda en `Cache-Control: max-age=60, public`, el valor por defecto de WhiteNoise para archivos sin hash, con `ETag` y `Last-Modified` (`curl -D -` a `custom.css`, `chat.js` y `hero-bg.jpg`).
- **Anulación de caché propia:** se agrega `?v=<mtime>` a `custom.css`, `main.js` y `chat.js` (`apps/portal/context_processors.py:6-30`, `base.html:60,114-115`).
- **Seguridad en producción:** redirección a HTTPS, HSTS de 3600 s, cookies seguras, `X_FRAME_OPTIONS=DENY` (`production.py:24-37`). Comprobado: `Strict-Transport-Security: max-age=3600`. **No hay Content-Security-Policy** (NO ENCONTRADO).
- **`{% cache %}`** en plantillas: NO ENCONTRADO.

### 3d) Peso de las páginas (Playwright, sin Lighthouse)

Condiciones: producción local (`config.settings.production`, Waitress, `X-Forwarded-Proto: https` añadido solo a las peticiones locales), **sin limitación de red ni CPU**, caché vacía en cada contexto y una corrida previa de calentamiento descartada. Se hizo scroll hasta el final para disparar la carga diferida. Los bytes son cuerpo + cabeceras (`request.sizes()`). Script: `medir.cjs` en la carpeta temporal de la sesión.

| Página / vista | Peticiones | Transferido | Documento | Scripts | Imágenes | FCP | LCP (PerformanceObserver) | CLS |
|---|---|---|---|---|---|---|---|---|
| Inicio, móvil 390×844 | 22 | 1 078 KB | 60 KB | 11 / 301 KB | 7 / 654 KB | 780 ms | 852 ms | 0,006 |
| Inicio, escritorio 1440×900 | 24 | 1 223 KB | 60 KB | 11 / 301 KB | 9 / 798 KB | 688 ms | 748 ms | 0,001 |
| Proyectos, móvil | 27 | 1 450 KB | 42 KB | 11 / 301 KB | 12 / 1 044 KB | 660 ms | 660 ms | 0,002 |
| Proyectos, escritorio | 31 | 1 924 KB | 42 KB | 11 / 301 KB | 16 / 1 517 KB | 664 ms | 664 ms | 0,000 |
| Aprende `/aprende/que-es-enchapar/`, móvil | 17 | 495 KB | 24 KB | 11 / 301 KB | 2 / 106 KB | 652 ms | 652 ms | 0,016 |
| Aprende, escritorio | 17 | 494 KB | 24 KB | 11 / 301 KB | 2 / 106 KB | 676 ms | 676 ms | 0,007 |
| Cobertura, móvil / escritorio | 17 / 17 | 507 / 506 KB | 36 KB | 11 / ~301 KB | 2 / 106 KB | 652 / 660 ms | 652 / 660 ms | 0,002 / 0,000 |

Los scripts pesan lo mismo en todas las páginas (≈301 KB): Tailwind CDN 127 KB (br) + Lucide 113 KB (gzip) + HTMX 17 KB + DOMPurify 12 KB + marked 11 KB + `chat.js` 25 KB + `main.js` 3,5 KB, más 4 redirecciones 302 por las versiones flotantes. `custom.css` viaja sin comprimir (38,8 KB). Las tres páginas medidas no registraron errores de consola salvo el aviso de Tailwind CDN.

---

## 4. Medición con Lighthouse

**No se ejecutó Lighthouse.** No está instalado: no aparece en `npm ls -g` (solo `botium-cli`, `eas-cli`, `firebase-tools`, `npm` y `ui-ux-pro-max-cli`), no está en el PATH y no está en la caché de npx. Ejecutar `npx lighthouse` lo descargaría, es decir, una instalación, y no se hizo sin tu autorización. Por tanto **no hay puntuaciones de Rendimiento, Accesibilidad, Buenas prácticas ni SEO, ni LCP/CLS/TBT de Lighthouse ni lista de hallazgos de Lighthouse.** La tabla de 3d es una medición aproximada sin limitación de red y **no sustituye** a Lighthouse ni sirve para el AC3 de US-PP-01 ("Lighthouse en 4G").

**Qué haría falta (con tu permiso):**
1. Instalar o descargar Lighthouse con una versión fija, por ejemplo `npm i -D lighthouse@<versión>` en una carpeta aparte, o `npx --yes lighthouse@<versión>`.
2. Reutilizar el Chromium de Playwright ya instalado: `CHROME_PATH=%LOCALAPPDATA%\ms-playwright\chromium-1243\chrome-win64\chrome.exe`.
3. Levantar producción en local como se hizo aquí. Como `SECURE_SSL_REDIRECT=True`, hay que pasar `--extra-headers "{\"X-Forwarded-Proto\":\"https\"}"`; ojo, eso rompe el CORS de Google Fonts (pasó en esta revisión). Alternativa: un pequeño proxy local que añada la cabecera solo hacia Waitress.
4. Ejecutar por URL: `lighthouse http://127.0.0.1:8799/ --preset=desktop` y la configuración por defecto (móvil, 4G simulado) para `/`, `/proyectos/` y `/aprende/que-es-enchapar/`, con `--output=json,html` y anotando `lighthouseVersion` y `fetchTime` del JSON.

**Hallazgos esperables que conviene verificar cuando se ejecute** (derivados del código, **no** son resultados de Lighthouse):
- Rendimiento: Tailwind CDN síncrono en `<head>`, que bloquea el render (`base.html:24`); JavaScript de terceros sin usar (HTMX sin uso, Lucide completo); estáticos sin compresión y con caché de 60 s (3c); logo PNG de 89 KB mostrado a 44 px; imágenes sin `srcset`.
- Accesibilidad: contrastes insuficientes (2c); falta el enlace para saltar al contenido; foco en los elementos ocultos del menú móvil; posibles nombres accesibles duplicados o confusos en CTAs con `aria-label` distinto del texto visible (`home.html:50`).
- Buenas prácticas y SEO: aviso de consola de Tailwind CDN; sin `robots.txt` (Lighthouse SEO lo revisa); sin canónica.

---

## 5. Trazabilidad con el SRS (`docs/SRS_p8_v3.0_IEEE.docx`, Tablas V-XI)

Texto extraído del `word/document.xml` del .docx (párrafos 173-262 del texto plano).

| ID | Título | Criterios de aceptación (resumen) | Estado | Evidencia |
|---|---|---|---|---|
| US-PP-01 | Página de inicio con llamada a la acción | AC1: hero visible sin scroll con título y propuesta de valor · AC2: botón visible en el hero que abre el chatbot · AC3: carga inicial < 3 s medida con Lighthouse en 4G · AC4: secciones de propuesta de valor con los servicios antes del pie | **PARCIAL** | AC1 y AC2: `home.html:16-59` (H1, descripción, "Cotiza tu proyecto" → `openChatWidget()`). AC4: servicios en `home.html:128-210`. **AC3 NO CONFIRMADO**: sin Lighthouse. Sin limitación de red, LCP = 0,75-0,85 s (3d), que no es una medición 4G |
| US-PP-02 | Sección Sobre nosotros | AC1: historia, misión, visión y valores | **CUMPLE** | `about.html:22-26` (historia), `:61-81` (misión, visión, valores). Nota: dice "más de 10 años" (`about.html:3,28`), mientras inicio dice "+20 años" (`home.html:38,43,98`) |
| US-PP-03 | Galería de proyectos realizados | AC1: galería con imagen, título y categoría · AC2: carga diferida y color de categoría de fondo mientras carga | **CUMPLE** | AC1: `projects.html:41-78` (imagen, insignia de categoría, `h2` con el nombre); 14/14 con foto. AC2: `loading="lazy"` (`projects.html:52`) y `style="background: {{ color }}10"` en el contenedor (`projects.html:48`) |
| US-PP-04 | Pie de página con contacto y enlaces legales | AC1: pie visible en todas las páginas con contacto · AC2: enlaces a Privacidad y Términos | **CUMPLE** | `base.html:104` lo incluye en todas las páginas del portal; contacto en `footer.html:56-80`; enlaces legales en `footer.html:90,92`. Nota: el número de WhatsApp está fijo en `footer.html:68` y `whatsapp_button.html:3` en lugar de usar `whatsapp_url` del context processor (`context_processors.py:27`) |
| US-PP-05 | Diseño adaptable | AC1: sin scroll horizontal en teléfono · AC2: columnas adecuadas en tableta · AC3: varias columnas en escritorio · AC4: se reajusta al rotar sin recargar | **CUMPLE** (AC4 por diseño) | AC1: 13/13 páginas sin desbordamiento a 320 px (Playwright). AC2: 2 columnas a 768 px. AC3: 3 columnas a 1440 px (`projects.html:41`). AC4: diseño CSS fluido y `MEDIA_COMPACTO.addEventListener('change', …)` en el chat (`chat.js:444`). La rotación física **no se probó** (NO CONFIRMADO en un dispositivo real) |
| US-PP-06 | Acceso permanente al chatbot | AC1: botón visible sin scroll · AC2: abre el chat sin redirigir · AC3: conversación y progreso conservados al cerrar y reabrir · AC4: en móvil, flotante en una esquina junto al botón de WhatsApp sin desplazar el contenido | **CUMPLE** | AC1: `#chat-widget-btn` con `position:fixed` (`custom.css:520-524`), incluido en `base.html:106`. AC2: panel en la misma página (`chat_widget.html:17`, `openChatWidget` en `chat.js:447`). AC3: `sessionStorage` `p8_chat_state` (`chat.js:22-40`). AC4: medido a 320 px, chat abajo a la derecha (245,565) y WhatsApp abajo a la izquierda (16,572), ambos `fixed`. "Junto a" se cumple como esquinas opuestas de la misma franja inferior |
| US-PP-07 | Páginas de Política de privacidad y Términos | AC1: página de privacidad completa conforme a la Ley 1581 de 2012 · AC2: términos completos y legibles · AC3: poder volver a la página anterior | **PARCIAL** | AC1: `privacy_policy.html:15-81` (responsable, datos, finalidad, derechos, consultas, conservación), **pero la fecha de vigencia está sin completar** (`:8`). La conformidad legal no la valida el código (NO CONFIRMADO). AC2: `terms_conditions.html:15-54`. AC3: no hay enlace de "volver" ni miga de pan en las páginas legales; se depende del botón Atrás del navegador y de la navbar/pie (`privacy_policy.html` y `terms_conditions.html` solo enlazan entre sí) |

Requisitos no funcionales relacionados del mismo SRS: **RNF-RD-01** ("Las páginas del portal cargan en menos de 3 s en conexión móvil 4G, medido con Lighthouse") está **NO CONFIRMADO** (sin Lighthouse). **RNF-US-01** ("WCAG 2.1 nivel AA", Should) está **PARCIAL**: hay contrastes insuficientes, falta el enlace para saltar al contenido y hay problemas de foco (2c).

---

## 6. Pantallas para capturas

Servir con la configuración de producción (o desarrollo) y usar una ventana con escala 1, salvo en móvil.

| Captura | URL | Ventana recomendada | Notas |
|---|---|---|---|
| Inicio, escritorio | `/` | 1440×900 (DPR 1) | Encuadra el hero completo con los dos CTAs y los botones flotantes. Para la página entera, captura de página completa |
| Inicio, móvil | `/` | 390×844 (DPR 3, perfil iPhone 12-14) | Muestra el hero centrado y los dos botones flotantes. Opcional: segunda captura con el menú hamburguesa abierto |
| Portafolio filtrado | `/proyectos/`, luego clic en **"Militar / Seguridad"** (4 proyectos) | 1440×900 | El filtro es solo JS: **no** sirve `?categoria=militar` (muestra los 14). Para mostrar la adaptación, repetir a 768×1024 (2 columnas) |
| Cobertura | `/cobertura/` | 1440×900 (bajar hasta que se vean juntos el mapa y las tarjetas) | El mapa está a la derecha de la cuadrícula de 2 columnas desde `lg` |
| Artículo de Aprende | `/aprende/que-es-enchapar/` | 1280×800 o 1440×900 | El cuerpo tiene `max-w-3xl`. Para mostrar el vínculo con el chatbot, capturar también una respuesta del chat donde aparezca un término subrayado (`.chat-glosario-term`) |

---

## Vacíos e inconsistencias

**No confirmado / no ejecutado**
1. **Lighthouse** no se ejecutó porque no está instalado (sección 4). Sin puntuaciones ni TBT. El AC3 de US-PP-01 y RNF-RD-01 quedan sin evidencia.
2. El contraste del texto del hero sobre la foto, la rotación física de dispositivos, la conformidad legal real de la Política y si markdown-it bloquea los enlaces `javascript:` en este proyecto.
3. Si la base de producción tiene los mismos 14 proyectos y 8 artículos (solo se consultó `db.sqlite3` de desarrollo; las mediciones sobre producción son coherentes con eso).
4. Si los precios fijos de `services_remodeling.html` (p. ej. `:52-76`) y `services_construction.html` coinciden con el documento de precios 04 vigente. No se comparó.
5. Las pruebas automáticas (`test_aprende.py`, `apps/chatbot/tests.py`) no se ejecutaron.

**Inconsistencias en el código**
6. `STATICFILES_STORAGE` (`base.py:138`) no tiene efecto en Django 6.0.6: en producción no hay manifiesto, hash ni compresión, y la caché es de 60 s (3c).
7. Años de experiencia: "más de 10 años" (`about.html:3,28`) frente a "+20 / más de 20 años" (`home.html:38,43,98`).
8. `?categoria=` y `active_category` se calculan en `ProjectsView` pero la plantilla los ignora; la URL de un filtro no se puede compartir.
9. El mapa SVG está duplicado en `home.html` y `coverage.html`; el README de `tools/geo-map` solo menciona `home.html`. La leyenda no explica el color gris de Pereira y Santander de Quilichao.
10. El número de WhatsApp está fijo en `footer.html:68` y `whatsapp_button.html:3`, mientras existe `WHATSAPP_NUMBER`/`whatsapp_url` configurable (`base.py:159`, `context_processors.py:26-27`).
11. Los colores se definen dos veces (`custom.css:5-31` y `base.html:29-37`), además de hexadecimales sueltos en plantillas y modelos.
12. HTMX se carga en todas las páginas, pero no se encontró uso de `hx-*` en el portal. `chat.js` se carga siempre con `defer` y no de forma diferida al primer uso, como pedía el CLAUDE.md §10.2.
13. El pie no enlaza Aprende ni Cobertura, y la navbar no enlaza Sobre nosotros ni Cobertura. Cobertura solo es accesible desde el CTA de inicio.
14. Archivo `static/images/hero/Fondo Hero P8 HQ.png` (9,6 MB) sin uso, pero publicado por `collectstatic`.
15. `og:image` es relativa; no hay `robots.txt`, `sitemap.xml`, canónicas ni páginas 404/500 propias.

**Diferencias con el SRS / CLAUDE.md**
16. US-PP-07: falta la fecha de vigencia (`privacy_policy.html:8`) y no hay una forma explícita de volver a la página anterior.
17. RNF-US-01 (WCAG AA): pares de contraste bajo el umbral (gray-400 sobre blanco 2,54:1; gray-500 sobre gray-900 3,67:1; blanco sobre acento, green-600 y ámbar ≈3,2-3,3:1), sin enlace de salto, menú móvil cerrado que recibe el foco y chat sin trampa de foco ni `aria-modal`.
18. En el CLAUDE.md: el menú móvil no es una superposición a pantalla completa (es un desplegable); los parciales `hero`, `service_card`, `project_card`, `stats_bar`, `cta_banner` y `chat_bubble` no existen; Remodelación no usa acordeón ni pestañas; Contacto no tiene mapa embebido; Sobre nosotros no tiene sección de equipo (NO ENCONTRADO).
19. Las dependencias de CDN no fijan versión (Tailwind, `lucide@latest`, `marked@12`, `dompurify@3`) y ninguna usa SRI.
