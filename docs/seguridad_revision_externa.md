# Revisión externa de seguridad del sitio público (N57)

Endurecimiento del sitio público a partir de una revisión externa de caja negra.
Trabajo por fases: Fase 1 (bajo riesgo), Fase 2 (CSP en solo reporte), Fase 3
(diagnóstico de la sesión del chat y del bloqueo de inicio de sesión).
Ningún cambio es visible para el cliente.

## 1. Fase 1 — Bajo riesgo

### 1.1 Bibliotecas autoalojadas

Antes se cargaban de `unpkg.com`; ahora se sirven desde `static/vendor/<lib>@<versión>/`
con las mismas versiones exactas y con `integrity` (SHA-384) en `templates/base.html`.

| Biblioteca | Archivo servido | Bytes | SHA-384 (integrity) |
|---|---|---|---|
| lucide 1.69.0 | `static/vendor/lucide@1.69.0/lucide.min.js` | 479 846 | `sha384-6iN78+GkFbQdB1F7IuFcDqTN6chgnZXz63RQyfn/A7h3RSBsbBSdICClgxmW2nAX` |
| marked 12.0.2 | `static/vendor/marked@12.0.2/marked.min.js` | 35 479 | `sha384-/TQbtLCAerC3jgaim+N78RZSDYV7ryeoBCVqTuzRrFec2akfBkHS7ACQ3PQhvMVi` |
| dompurify 3.4.17 | `static/vendor/dompurify@3.4.17/purify.min.js` | 29 828 | `sha384-P0JNneQf81HOl9VwNXK76cQ9VMD6Nfsnepxb0cCOg8+UzEdzgPHAPV4wVQrvYQSx` |

SHA-256 (hex), para comparar con otras herramientas:

- lucide: `3194a24d2cdaff8097a4c6d81f0c648c66a40759564ac3de5e12ad1255a6bd5f`
- marked: `15fabce5b65898b32b03f5ed25e9f891a729ad4c0d6d877110a7744aa847a894`
- dompurify: `cd37898f9782adf54820c413191b5691803f0f137c799d6edcfd38523b4c2c31`

**Procedencia y verificación (16-dic-2026).** Para cada biblioteca:

1. Se descargó el paquete de npm (`https://registry.npmjs.org/<lib>/-/<lib>-<versión>.tgz`) y su
   SHA-512 coincidió con el `dist.integrity` publicado en el registro de npm.
2. El archivo se tomó de dentro de ese paquete (sin extraerlo a disco).
3. Se comparó byte a byte con el que servía unpkg en la URL anterior: idéntico.
4. Su SHA-256 coincidió con el que publica jsDelivr (`data.jsdelivr.com`, fuente independiente).
5. Con el archivo verificado se calculó el SHA-384 de la tabla.

Junto a cada archivo van su licencia (`LICENSE` o `LICENSE.md`) y, para lucide y DOMPurify, el
`.map` al que apunta la última línea del archivo (sin él, el manifiesto de collectstatic falla).

**Dos ajustes para que el hash se conserve:**

- `.gitattributes`: `static/vendor/** -text`. El repositorio usa `core.autocrlf=true` y, sin
  esto, git podría cambiar los fines de línea al sacar los archivos.
- `apps/core/almacenamiento.py`: el almacenamiento de producción (WhiteNoise con manifiesto)
  reescribía la línea `//# sourceMappingURL=` de lucide y DOMPurify; el archivo servido ya no
  coincidía con el `integrity` y el navegador lo habría bloqueado. Ahora `static/vendor/` se
  copia sin tocar (con nombre con hash, `.gz` y `.br` como el resto).

**Actualizar una biblioteca:** carpeta nueva `static/vendor/<lib>@<versión nueva>/`, repetir los
pasos 1 a 5, cambiar la ruta y el `integrity` en `base.html` y en
`apps/portal/test_seguridad_n57.py`, `collectstatic`.

**Leaflet 1.9.4 (sin cambios, propuesta).** Hoy viene de unpkg con `integrity` SHA-256 en
`base.html` (mapa del chat) y en dos plantillas del panel. El `integrity` ya impide que se sirva
un archivo alterado, así que el riesgo de integridad está cubierto. Conviene autoalojarlo igual,
por tres razones: el sitio no dependería de la disponibilidad de unpkg para el paso de ubicación;
unpkg dejaría de ver la IP de cada visitante; y la CSP de la Fase 2 quedaría con
`script-src 'self'` y `style-src 'self'` sin orígenes externos para esto. Requiere copiar también
`leaflet.css` y sus imágenes (`images/marker-icon.png`, etc.), que la hoja de estilo usa con
`url()`; con `apps/core/almacenamiento.py` el CSS queda intacto y su `integrity` sigue valiendo.
**Aprobado por el dueño y hecho como primer punto de la Fase 2** (sección 2.1).

**Fuera del alcance (panel, detrás de inicio de sesión):** `templates/base_admin.html` carga
`cdn.tailwindcss.com`, `lucide@0.460.0` y `htmx.org@2.0.3` de CDN sin `integrity`. Se tendrán en
cuenta en la CSP de la Fase 2.

### 1.2 Comentarios HTML que llegaban al navegador

Se revisaron los 223 comentarios `<!-- -->` de `templates/` que llegaban al navegador (los que
están dentro de `{% comment %}` o `{# #}` no salen). **87** mencionaban rutas o archivos internos,
vistas o modelos, variables de entorno, proveedores (CDN, mapas, modelos), herramientas, fases,
tiempos o detalles de implementación; se pasaron a `{# #}` (una línea) o
`{% comment %}…{% endcomment %}` (varias), con el texto intacto. Quedan **136**: rótulos de
estructura sin nada interno (`<!-- CTA -->`, `<!-- Step 1 -->`, `<!-- COMPONENTE: navbar -->`, nombres
de ciudades del mapa, títulos de sección del panel). La prueba
`apps.portal.test_seguridad_n57.ComentariosVisiblesTests` recorre las páginas públicas y falla si
un comentario visible vuelve a revelar algo interno.

Regla para adelante: un comentario con cualquier detalle interno va con `{# #}`, no con `<!-- -->`.

Lista de los 87 convertidos (archivo bajo `templates/` y línea antes del cambio; texto recortado):

- `403.html:35` — Un link directo a login no sirve acá: si el usuario sigue autenticado, PanelLoginView.redirect_authenticated_u
- `base.html:32` — Fuente Manrope autoalojada (precarga) — components/_fonts.html
- `base.html:37` — Tailwind compilado (npm run build:css; configuración en tailwind.config.js). Va DESPUÉS de custom.css a propós
- `base.html:60` — Leaflet (mapa del paso "ubicación" del chatbot). Versión fija con SRI. Los mosaicos de tile.openstreetmap.org 
- `base_admin.html:21` — Documento propio del panel administrativo — deliberadamente NO extiende templates/base.html del portal público
- `base_admin.html:27` — Google Fonts (Manrope) — declaración centralizada en components/_fonts.html
- `base_admin.html:58` — Sin ?v=: el manifiesto de WhiteNoise pone un hash en el nombre
- `base_admin.html:60` — Sistema de diseño del panel (tokens y componentes pd-*). Va después de custom.css: reutiliza sus colores de ma
- `base_admin.html:65` — Versión fija (antes @latest): unpkg resolvía "latest" con una redirección en cada carga y podía cambiar de ver
- `base_admin.html:69` — HTMX — primer uso real en el proyecto (Fase 2b, Catálogo/Parámetros de Costo: edición inline de filas). Misma 
- `base_admin.html:98` — Anuncios para lectores de pantalla (guardado / error de una acción HTMX que no recarga la página).
- `admin_panel/dashboard.html:55` — ═══ Flujo de trabajo: los mismos pasos de la ficha de cada solicitud ═══
- `admin_panel/dashboard.html:152` — ═══ Sesiones del chatbot por nivel (solo conteos, sin datos personales) ═══
- `admin_panel/_panel_base.html:19` — garantiza la cookie csrftoken antes de la primera petición HTMX (ver base_admin.html)
- `admin_panel/_panel_base.html:22` — Sidebar — siempre visible en desktop (lg+). Construido para este panel, no comparte markup con templates/compo
- `admin_panel/_panel_base.html:28` — Mismo archivo que templates/components/navbar.html del sitio público. El chip blanco es necesario porque el PN
- `admin_panel/_panel_base.html:64` — Mobile top bar + menú colapsable. Patrón de referencia: el hamburger de templates/components/navbar.html, reim
- `agenda/appointment_form.html:88` — Confirmación junto al horario (no solo arriba de la página, fuera de vista).
- `agenda/appointment_form.html:106` — Visita realizada (ya hay APU): sin selector; el horario viaja tal cual al guardar los datos.
- `agenda/appointment_form.html:109` — COMPONENTE: selector de franjas por lunes (radios con apariencia de botón). Plegado cuando la visita ya tiene 
- `agenda/appointment_form.html:208` — Con la visita cerrada el aviso ya se dio: queda a un clic por si hay que repetirlo.
- `apu/apu_build.html:39` — APU creado a mano (sin solicitud del chatbot): misma guía de "qué sigue", solo con los pasos que le aplican (A
- `apu/apu_build.html:74` — 3 columnas recién desde xl: entre 1024 y 1279px, con el sidebar del panel, la columna de líneas quedaba tan an
- `apu/apu_build.html:87` — Tabla + "agregar línea" en la misma tarjeta: lo que se agrega aparece como una fila más de la tabla, justo enc
- `apu/apu_build.html:130` — Totales + enviar cotización (fijos al hacer scroll en pantallas anchas)
- `apu/_enviar_cotizacion.html:9` — COMPONENTE: enviar cotización desde el APU (debajo de los totales). Un solo paso: marca el APU completo, gener
- `apu/_enviar_cotizacion.html:37` — Revisar primero es lo recomendado: abre la cotización directo en la vista previa del PDF, con «Aprobar y envia
- `apu/_item_edit_row_catalogo.html:9` — Solo cantidad editable: precio y tipo quedan congelados desde que se agregó la línea (snapshot), no dependen d
- `catalog/catalog_page.html:20` — El botón "Agregar" va junto al título (no al final de una lista larga); al tocarlo, el formulario se abre aquí
- `catalog/catalog_page.html:61` — Filtra sin recargar (como el buscador del APU): htmx trae la página y reemplaza solo #catalogo-items, así no s
- `catalog/item_detail.html:62` — Historial de precios: lo llena solo CatalogItem.save() en cada cambio.
- `catalog/_categoria_create_form.html:8` — A diferencia de _categoria_edit_row.html, esto vive en un <div> fuera de la tabla (#categoria-new-slot) — acá 
- `catalog/_categoria_edit_row.html:8` — Sin <form>: un <tr> es contenido de tabla, y <form> no es válido ahí (el parser HTML lo saca fuera de la tabla
- `catalog/_fecha_precio.html:8` — COMPONENTE: fecha del precio (auditoría de vigencia). Uso: include con fecha=... desactualizado=... y, opciona
- `catalog/_parametro_create_form.html:18` — Vista previa en vivo (ver extra_js de parametros_costo_page.html): dice en palabras cómo va a quedar aplicado,
- `chatbot/panel/conversacion_detail.html:64` — COMPONENTE: preguntas sin responder (el chat respondió con el respaldo)
- `chatbot/panel/_tablero_metricas.html:135` — ═══ 4. Origen de las respuestas, tiempos y nube ═══
- `components/chat_widget.html:13` — El catálogo de municipios usa el prefijo estático SIN el manifiesto: un despliegue sin collectstatic no tumba 
- `components/chat_widget.html:40` — Cerrado: aria-hidden + inert (sin foco por teclado). En pantalla completa (celular) chat.js agrega aria-modal=
- `components/chat_widget.html:67` — Aviso de la nube: solo con LLM_PROVEEDOR=nube (ver apps/chatbot/context_processors.py). Se cierra con la ×; el
- `components/chat_widget.html:84` — Messages injected by chat.js
- `components/_fonts.html:8` — Fuente del sitio — única fuente de verdad. Incluido desde templates/base.html y templates/base_admin.html. Man
- `portal/coverage.html:95` — Contorno real de Colombia + ciudades en su posición geográfica exacta (lat/lon reales proyectadas con d3-geo g
- `portal/coverage.html:100` — Colombia — contorno real (Natural Earth 1:50m vía world-atlas)
- `portal/coverage.html:104` — City dots — coordenadas proyectadas desde lat/lon reales
- `portal/home.html:23` — Imagen LCP del hero: se precarga para que no espere al CSS. Un preload por cada <source> del <picture> de abaj
- `portal/home.html:34` — ═══════════════════════════════════════════════ SECCIÓN 1 — HERO Fondo: foto real (casco p8) en static/images/
- `portal/home.html:44` — Dirección de arte: recortes centrados del original (1920x1081), a su altura nativa, que contienen todo lo que 
- `portal/home.html:60` — max-w limita el bloque al lado izquierdo (donde el overlay da contraste); el -translate-x lo desplaza ~40px má
- `portal/home.html:127` — ═══════════════════════════════════════════════ SECCIÓN 2 — STATS BAR ════════════════════════════════════════
- `portal/home.html:163` — ═══════════════════════════════════════════════ SECCIÓN 3 — SERVICIOS PREVIEW ════════════════════════════════
- `portal/home.html:249` — ═══════════════════════════════════════════════ SECCIÓN 4 — PROYECTOS PREVIEW ════════════════════════════════
- `portal/home.html:325` — ═══════════════════════════════════════════════ SECCIÓN 5 — PROCESO DE TRABAJO ═══════════════════════════════
- `portal/home.html:400` — ═══════════════════════════════════════════════ SECCIÓN 6 — CTA CHATBOT ══════════════════════════════════════
- `portal/home.html:430` — ═══════════════════════════════════════════════ SECCIÓN 7 — COBERTURA GEOGRÁFICA ═════════════════════════════
- `portal/home.html:466` — Contorno real de Colombia + ciudades en su posición geográfica exacta (lat/lon reales proyectadas con d3-geo g
- `portal/home.html:471` — Colombia — contorno real (Natural Earth 1:50m vía world-atlas)
- `portal/home.html:475` — City dots — coordenadas proyectadas desde lat/lon reales
- `portal/home.html:514` — ═══════════════════════════════════════════════ SECCIÓN 8 — GARANTÍAS Y POLÍTICAS ════════════════════════════
- `portal/learn_detail.html:39` — COMPONENTE: cuerpo del artículo (Markdown renderizado; estilos en .articulo-contenido)
- `portal/learn_detail.html:44` — Anterior / siguiente
- `portal/learn_index.html:38` — COMPONENTE: tarjetas de artículos (mismo estilo .service-card del resto del sitio)
- `portal/services_construction.html:45` — Fase 1
- `portal/services_construction.html:76` — Fase 2
- `portal/services_construction.html:100` — Fase 3
- `portal/services_construction.html:138` — Fase 5
- `quotations/quotation_detail.html:26` — Descargar va aparte: es para guardar el archivo, no para mandarlo. Los envíos (correo y WhatsApp) están juntos
- `quotations/quotation_detail.html:64` — COMPONENTE: visor del PDF. Pendiente de aprobación se abre solo (es lo que hay que revisar antes de enviar, si
- `quotations/quotation_detail.html:125` — Rechazar con comentario: deja registrado el motivo en la cotización (a diferencia de «Volver a editar el APU»)
- `quotations/quotation_detail.html:143` — COMPONENTE: enviar al cliente. Correo y WhatsApp juntos: son las dos formas de hacerle llegar la misma cotizac
- `quotations/_estado_badge.html:6` — Badge de estado de una Quotation — extraído de quotation_list.html para reutilizarlo también en el dashboard d
- `requests_mgmt/solicitud_detail.html:25` — Mini mapa del punto que marcó el cliente (mosaicos OSM con Referer).
- `requests_mgmt/solicitud_detail.html:70` — Recién descartada con aviso por WhatsApp: el mensaje queda listo a un clic.
- `requests_mgmt/solicitud_detail.html:88` — 3 columnas desde xl: entre 1024 y 1279px, con el sidebar del panel, la tabla de servicios no cabía en 2/3 del 
- `requests_mgmt/solicitud_detail.html:148` — COMPONENTE: prioridad de atención (calificación interna, el cliente no la ve)
- `requests_mgmt/solicitud_detail.html:180` — COMPONENTE: preguntas sin responder (el chat respondió con el respaldo)
- `requests_mgmt/solicitud_detail.html:196` — Altura acotada con scroll propio. El texto va pegado a las etiquetas a propósito: con whitespace-pre-* la sang
- `requests_mgmt/solicitud_detail.html:214` — COMPONENTE: cambios del cliente después del envío (N23, CambioSolicitud, solo lectura).
- `requests_mgmt/solicitud_detail.html:236` — COMPONENTE: historial de la solicitud (EventoSolicitud, solo lectura).
- `requests_mgmt/solicitud_detail.html:262` — COMPONENTE: perfil del cliente y prioridad estratégica (no cambian el puntaje ni los precios). Lo corrigen el 
- `requests_mgmt/solicitud_detail.html:409` — Descartar es definitivo: sin formulario, solo lo que quedó guardado. Un rol sin gestión (Trabajador experto) v
- `requests_mgmt/solicitud_detail.html:432` — COMPONENTE: descarte (motivo obligatorio + aviso opcional al cliente). Visible solo con estado "Descartado"; e
- `requests_mgmt/solicitud_detail.html:438` — A mano y no con _campo.html: el campo es opcional en el modelo y ese parcial le pondría "(opcional)", pero al 
- `requests_mgmt/solicitud_list.html:20` — Mapa emergente de la ubicación (un solo mapa compartido para toda la tabla).
- `requests_mgmt/solicitud_list.html:44` — Visitas por coordinar (N14): solicitudes sin fecha de visita
- `requests_mgmt/solicitud_list.html:184` — COMPONENTE: mapa emergente de la ubicación. Aparece al pasar el cursor o enfocar la ubicación (y con un toque 
- `requests_mgmt/_flujo.html:7` — COMPONENTE: flujo de la solicitud ("qué sigue") Recibe `flujo` = apps.requests_mgmt.flujo.contexto_flujo(...).

### 1.3 robots.txt, sitemap.xml y security.txt

- `/robots.txt` (`apps/portal/views_archivos.py`): `User-agent: *`, `Allow: /` y
  `Sitemap: <URL_PUBLICA>/sitemap.xml`. No existía. No lista rutas privadas a propósito: un
  `Disallow: /admin-p8/` las anunciaría.
- `/sitemap.xml` (`django.contrib.sitemaps`, `apps/portal/sitemaps.py`): inicio, servicios (y sus
  dos páginas), proyectos, cómo trabajamos, Aprende y sus artículos publicados, cobertura, sobre
  nosotros, contacto, política de privacidad y términos. Direcciones con `URL_PUBLICA` (en
  desarrollo, con el host de la petición). Sin panel, chat, API ni descargas de cotizaciones.
- `/.well-known/security.txt` (RFC 9116): `Contact`, `Expires`, `Preferred-Languages: es, en` y
  `Canonical`. Contacto y fecha salen de `SECURITY_TXT_CONTACTO` y `SECURITY_TXT_EXPIRA`
  (AAAA-MM-DD) en el `.env`; si falta uno, o la fecha ya pasó, responde 404. El dueño definió el
  correo (16-dic-2026); va solo en `.env.produccion`, no en el repositorio. Expiración inicial:
  2027-06-30. Renovarla antes de que venza (el RFC recomienda menos de un año).

### 1.4 `/chatbot/api/estado/`

- **Cómo se genera el `session_id`:** `ChatSession.session_id` es un `UUIDField` con
  `default=uuid.uuid4`: UUID versión 4, 122 bits aleatorios de `os.urandom` (generador del
  sistema operativo, apto para criptografía). Viaja como texto canónico de 36 caracteres
  (32 hexadecimales y 4 guiones). Lo crea `POST /chatbot/api/sesion/nueva/` (o el primer mensaje).
- **Antes:** un `session_id` inválido o inexistente respondía 200 con un estado vacío.
- **Ahora:** solo se acepta la forma canónica de 36 caracteres; inválido o inexistente responden
  **404** con el mismo cuerpo, `{"error": "No encontrado."}`, sin decir cuál de los dos fue. Sin
  `session_id` sigue el 200 con estado vacío.
- **Límite:** la consulta ya contaba en el límite por IP del chat (`CHATBOT_LIMITE_IP_MIN`, 150
  por minuto). Además, más de `SEGURIDAD_ESTADO_FALLIDOS_MIN` (20) consultas fallidas por minuto
  desde una IP dan **429** con `Retry-After: 60` hasta el minuto siguiente, también para un
  `session_id` válido. Sigue el interruptor de N52: con `SEGURIDAD_LIMITES=0` no hay tope. La IP es
  la misma de N52 (`Cf-Connecting-Ip` solo si la petición llega del túnel local).
- **Widget:** `static/js/chat.js` trata el 404 como antes trataba el 200 sin `session_id`: olvida
  la sesión y arranca de cero. Con una sesión válida recupera la conversación igual que antes.

### 1.5 Pruebas de la Fase 1

`apps.portal.test_seguridad_n57`, `apps.chatbot.test_estado_n57`, `apps.core.test_almacenamiento`
y la actualización de `apps.chatbot.test_api` (el 200 de sesión inexistente pasó a 404).

Las pruebas que arrancan el sitio con los ajustes de producción (`tests.diagnostico.test_dominio`,
`apps.admin_panel.tests.ConfiguracionProduccionTests`) leen `staticfiles/staticfiles.json`: tras
agregar un estático nuevo hay que correr `collectstatic` antes de esas pruebas (producción y piloto
lo corren solos al arrancar).

## 2. Fase 2 — CSP en modo de solo reporte

### 2.1 Leaflet autoalojado

Leaflet 1.9.4 (la misma versión) se sirve desde `static/vendor/leaflet@1.9.4/`: `leaflet.js`,
`leaflet.js.map`, `leaflet.css`, `images/` (las cinco imágenes que pide el CSS con `url(images/…)`)
y `LICENSE`. Se usa en `templates/base.html` (mapa del chat) y en
`templates/requests_mgmt/solicitud_detail.html` y `solicitud_list.html` (mapas del panel).

Verificación (16-dic-2026), igual que en 1.1: el SHA-512 del paquete de npm coincide con el del
registro; cada archivo, tomado de ese paquete, es igual byte a byte al de unpkg y su SHA-256 coincide
con el de jsDelivr. Además, `leaflet.js` y `leaflet.css` coinciden con los `integrity` SHA-256 que ya
tenían las plantillas. El `integrity` pasó a SHA-384, como las demás.

| Archivo | Bytes | Hash |
|---|---|---|
| `leaflet.js` | 147 552 | `sha384-cxOPjt7s7Iz04uaHJceBmS+qpjv2JkIHNVcuOrM+YHwZOmJGBXI00mdUXEq65HTH` |
| `leaflet.css` | 14 806 | `sha384-sHL9NAb7lN7rfvG5lfHpm643Xkcjzp4jFvuavGOndn6pjVqS6ny56CAt3nsEVT4H` |
| `leaflet.js.map` | 225 544 | SHA-256 `600a10dc5cd110de0699510d322afcbe01c7ca90b4c5f48adc20314c70aac753` |
| `images/layers.png` | 696 | SHA-256 `1dbbe9d028e292f36fcba8f8b3a28d5e8932754fc2215b9ac69e4cdecf5107c6` |
| `images/layers-2x.png` | 1 259 | SHA-256 `066daca850d8ffbef007af00b06eac0015728dee279c51f3cb6c716df7c42edf` |
| `images/marker-icon.png` | 1 466 | SHA-256 `574c3a5cca85f4114085b6841596d62f00d7c892c7b03f28cbfa301deb1dc437` |
| `images/marker-icon-2x.png` | 2 464 | SHA-256 `00179c4c1ee830d3a108412ae0d294f55776cfeb085c60129a39aa6fc4ae2528` |
| `images/marker-shadow.png` | 618 | SHA-256 `264f5c640339f042dd729062cfc04c17f8ea0f29882b538e3848ed8f10edb4da` |

El almacenamiento de producción deja estos archivos intactos (`apps/core/almacenamiento.py`), así
que el CSS sigue pidiendo `images/…` con su nombre original, que `collectstatic` también publica.
Los mosaicos del mapa siguen viniendo de `tile.openstreetmap.org` (no cambia).

**Pendiente:** el dueño confirma en el navegador que el mapa del chat y los del panel funcionan;
la CSP (2.2 en adelante) espera esa confirmación.
