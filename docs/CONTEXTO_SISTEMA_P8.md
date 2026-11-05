# Plataforma Web p8: informe de contexto y funcionalidades

> **Para quien lea esto (persona o Claude).** Este documento describe qué hace hoy la plataforma de p8 Construcción & Remodelación. Sirve como contexto inicial para trabajar sobre el sistema.

| Dato | Valor |
|---|---|
| Fecha del informe | 30 de octubre de 2026 |
| Base del código | rama `main`, último commit `d857cc5` (25/10/2026), **más muchos cambios sin commit** |
| Fuente principal | Lectura directa del código y consultas a la base de desarrollo |
| Fuente secundaria | `docs/PANEL_ADMIN_REFERENCIA.md` (19/10/2026) para detalles de pantallas del panel |
| Pruebas ejecutadas hoy | 377 con `manage.py test` (OK) y 128 con `pytest` (OK) |

**Cómo leer este informe**
- Si este documento y el código no coinciden, manda el código.
- Los conteos de datos son de `db.sqlite3`, que hoy usan tanto desarrollo como producción y contiene datos de prueba.
- La sección 16 reúne los problemas conocidos. Conviene leerla antes de proponer cambios.
- `CLAUDE.md`, en la carpeta padre `p8/`, es el plan original de la Fase 1. Sirve como guía de estilo, pero ya no describe todo el sistema: por ejemplo, ubica `chatbot_p8/` fuera de `Web_p8/`, y hoy está dentro.

---

## 1. Qué es el sistema

p8 es una empresa de construcción y remodelación con sede en Popayán, Cauca (Colombia), que atiende proyectos residenciales, educativos, militares o de seguridad, y empresariales. La plataforma también es un **trabajo de grado** y tiene un SRS formal (última versión `docs/SRS_p8_v3.0_IEEE.docx`).

El sistema tiene tres partes:

1. **Portal público:** sitio informativo, proyectos y artículos educativos.
2. **Chatbot híbrido:** un árbol de botones por reglas capta la solicitud, y un asesor con IA local (RAG) resuelve dudas.
3. **Panel administrativo (`/admin-p8/`):** convierte cada solicitud en visita, presupuesto y cotización.

### Flujo de negocio de punta a punta

```
Cliente en el portal
  └─► Chatbot: elige servicios y ve precios de referencia
        └─► Autoriza el tratamiento de datos (Ley 1581)
              └─► Da ubicación y contacto, y elige un lunes para la visita
                    └─► Se crean la Solicitud y la Cita propuesta, y se avisa al equipo por correo
                          │
Panel administrativo      ▼
  Paso 1: Visita técnica   → confirmar la cita y avisar al cliente
  Paso 2: Armar APU        → medidas, líneas de costo y recargos
  Paso 3: Enviar cotización → PDF con número COT-AAAA-NNNN, por correo o WhatsApp
```

---

## 2. Stack y arquitectura

| Capa | Tecnología |
|---|---|
| Backend | Python 3.12.2, Django 6.0.6 (instalada; `requirements.txt` pide `django>=5.0`) |
| API | Django REST Framework y drf-spectacular (OpenAPI) |
| Base de datos | SQLite 3.43.1 en modo WAL, único motor en desarrollo y producción |
| Frontend | Plantillas de Django, Tailwind 3.4.17 compilado en el portal (`static/css/tailwind.css`, `npm run build:css`) y por CDN en el panel, HTMX 2.0.3 (solo en el panel), JavaScript sin framework, Lucide 1.69.0 en el portal (0.460.0 en el panel), Manrope autoalojada |
| Tipografía y color | Manrope; primario `#D42200`, acento `#F06000`, oscuro `#1A1A1A` |
| Chat en el navegador | `marked` y `DOMPurify` para mostrar Markdown de forma segura |
| IA | Ollama local con `qwen2.5:7b`, LangChain y ChromaDB |
| Embeddings | `paraphrase-multilingual-MiniLM-L12-v2` |
| PDF | WeasyPrint (en Windows necesita el runtime GTK3) |
| Markdown de artículos | `markdown-it-py` |
| Correo | Consola en desarrollo; SMTP en producción (`smtp.gmail.com` por defecto) |
| Estáticos y servidor | WhiteNoise y Waitress (Windows) |
| Publicación | Túnel rápido de Cloudflare (`cloudflared`) |
| Pruebas | Django test, pytest, Botium (conversaciones) y RAGAS (calidad del RAG) |

### Estructura del repositorio

```
Web_p8/
├── apps/
│   ├── portal/         Sitio público, solicitudes (modelo), proyectos, artículos
│   ├── chatbot/        API del chat, sesiones, motor de reglas y puente con el RAG
│   ├── admin_panel/    Login, inicio, permisos y listados del panel
│   ├── requests_mgmt/  Bandeja de solicitudes y flujo de 3 pasos (sin modelos propios)
│   ├── agenda/         Citas y disponibilidad de horarios
│   ├── apu/            Presupuestos internos
│   ├── catalog/        Catálogo, historial de precios y parámetros de costo
│   ├── quotations/     Cotizaciones, PDF y envío
│   ├── auditoria/      Registro inmutable de inicios de sesión
│   └── core/           Utilidades, respaldo de SQLite y comando respaldar_bd
├── chatbot_p8/         RAG independiente de Django: src/, scripts/, data/, evaluación
├── config/             settings/ (base, development, production) y urls.py
├── operacion/          Scripts de PowerShell: arranque de producción y respaldo diario
├── templates/          78 plantillas
├── static/             custom.css, main.js, chat.js, imágenes
├── tests_botium/       Conversaciones de prueba y su generador
├── resultados_evaluacion/  Informes de Botium y RAGAS
├── tools/geo-map/      Generador del mapa de Colombia
└── docs/               SRS, auditorías, guías e informes
```

### Mapa de rutas principal

| Ruta | Contenido | Acceso |
|---|---|---|
| `/` y páginas del portal | Sitio público | Público |
| `/chatbot/` | Chat en pantalla completa | Público |
| `/chatbot/api/...` | API JSON del chat | Público, sin CSRF |
| `/cotizaciones/<uuid>/descargar/` | PDF de una cotización aprobada o enviada | Público con enlace |
| `/admin-p8/` | Panel de trabajo | Rol Administrador Principal |
| `/admin/` | Admin nativo de Django | Usuarios staff |
| `/api/schema/`, `/api/docs/swagger/`, `/api/docs/redoc/` | Documentación OpenAPI | Abierta en desarrollo; rol del panel en producción |
| `/media/projects/...` | Fotos del portafolio | Público; en producción, `/media/` solo sirve esta carpeta |

---

## 3. Modelo de datos

| App | Modelo | Qué guarda | Filas actuales |
|---|---|---|---:|
| portal | `ProjectInquiry` | Solicitud creada por el chatbot | 106 |
| portal | `GalleryProject` | Proyecto del portafolio | 14 |
| portal | `ArticuloEducativo` | Artículo de `/aprende/` | 8 |
| chatbot | `ChatSession` | Conversación, modo, estado, IP y navegador | 367 |
| chatbot | `ChatMessage` | Cada mensaje | 6.422 |
| agenda | `Appointment` | Visita técnica | 106 |
| apu | `APU` | Presupuesto interno | 10 |
| apu | `APUItem` | Línea del presupuesto | 23 |
| apu | `APUCostParameter` | Recargo aplicado a un APU | 6 |
| apu | `APUMedicion` | Medida tomada en la visita | 6 |
| catalog | `CategoriaItem` | Categoría de ítems | 8 |
| catalog | `CatalogItem` | Material, mano de obra o servicio | 46 |
| catalog | `PriceHistory` | Cambio de precio de un ítem | 46 |
| catalog | `CostParameter` | Recargo disponible | 5 |
| quotations | `Quotation` | Cotización | 9 |
| quotations | `SequenceCounter` | Consecutivo anual | 1 |
| auditoria | `RegistroAcceso` | Inicio de sesión exitoso o fallido | 7 |

### Relaciones

```
ChatSession 1─* ChatMessage
ChatSession 1─* ProjectInquiry      (al borrar la sesión: SET_NULL)
ProjectInquiry 1─* Appointment      (al borrar la solicitud: SET_NULL)
ProjectInquiry 1─* APU              (al borrar la solicitud: SET_NULL)
APU 1─1 Quotation                   (al borrar el APU: CASCADE)
APU 1─* APUItem / APUCostParameter / APUMedicion (CASCADE)
CatalogItem 1─* PriceHistory        (CASCADE)
CategoriaItem 1─* CatalogItem       (PROTECT)
```

**Consecuencia importante:** borrar una solicitud **no** borra la sesión de chat, la cita, el APU ni la cotización. Varios de esos registros tienen copia propia de los datos del cliente.

### Estados

| Entidad | Estados | Reglas |
|---|---|---|
| Solicitud | `pendiente`, `contactado`, `descartado` | Descartar es definitivo y exige un motivo |
| Cita | `propuesta`, `confirmada`, `cancelada` | Cancelar no borra el registro y libera el horario |
| APU | `borrador`, `completo` | Solo se edita en borrador |
| Cotización | `pendiente_aprobacion`, `aprobada`, `rechazada`, `enviada` | «Aprobada» con error de envío significa que el correo falló |

---

## 4. Portal público

### Páginas

| URL | Página | Contenido |
|---|---|---|
| `/` | Inicio | Hero, estadísticas, servicios, proyectos destacados, proceso, llamado al chatbot, cobertura y confianza |
| `/sobre-nosotros/` | Sobre nosotros | Información de la empresa |
| `/servicios/` | Servicios | Entrada a las dos líneas |
| `/servicios/remodelacion/` | Remodelación | Detalle de servicios |
| `/servicios/construccion/` | Construcción | Detalle de servicios |
| `/proyectos/` | Proyectos | Portafolio con filtro por categoría |
| `/como-trabajamos/` | Proceso | Etapas de trabajo |
| `/aprende/` y `/aprende/<slug>/` | Aprende | Índice y artículos educativos |
| `/cobertura/` | Cobertura | Zonas de trabajo |
| `/contacto/` | Contacto | WhatsApp, sede y chatbot; no tiene formulario |
| `/politica-privacidad/` | Política de privacidad | Tratamiento de datos (ver sección 16) |
| `/terminos-condiciones/` | Términos | Condiciones del servicio |

### Funcionalidades
- **Widget de chat flotante** en el sitio y botón flotante de WhatsApp.
- **Portafolio:** 14 proyectos cargados (6 residenciales, 4 militares, 3 educativos, 1 empresarial), con foto subida desde el admin, foto del repositorio (`static/images/projects/<slug>.webp`) o ilustración SVG si no hay ninguna.
- **Sección Aprende:** 8 artículos en Markdown editables desde el admin, con `slug` estable porque el chatbot los enlaza:
  - Cómo tomar medidas para tu proyecto
  - Tipos de cubierta y techo
  - Qué es enchapar
  - Cómo es el proceso de instalar un piso
  - Qué es el estuco y sus acabados
  - Repello: qué es y por qué es necesario
  - Drywall vs. construcción tradicional
  - Qué son los viáticos y quién los paga
- **SEO básico:** meta descripción y Open Graph en `base.html`. No hay rutas de `robots.txt` ni `sitemap.xml`.
- **Control de caché:** con `DEBUG=False`, WhiteNoise sirve los estáticos desde el manifiesto (`STORAGES` en `config/settings/base.py`): nombres con hash, `Cache-Control: max-age=315360000, immutable` y copias `.gz`/`.br`. Requiere `collectstatic` tras cada cambio en `static/`.

### Comandos de carga
- `python manage.py load_projects`: carga el portafolio.
- `python manage.py load_articulos`: carga artículos sin pisar ediciones; `--actualizar` sí las sobrescribe.

---

## 5. Chatbot

Es la funcionalidad central. Combina dos motores, y un router decide turno a turno cuál responde.

| Motor | Tecnología | Para qué | Depende de Ollama |
|---|---|---|---|
| **Reglas** (`mode=intake`) | Máquina de estados, regex y palabras clave | Árbol de servicios, FAQ, captura de datos | No |
| **Asesor RAG** (`mode=ai`) | Búsqueda vectorial y LLM local | Preguntas abiertas | Sí |

**Principio de diseño:** los precios del árbol y la captura de datos nunca pasan por el LLM. Salen directamente de los datos, así que no pueden ser inventados.

### 5.1 Cómo decide el router (`apps/chatbot/engine/router.py`)

En cada turno aplica este orden:

0. **Confirmación de tema:** si el mensaje es el botón «Sí, continuar» o «No, elegir otra», lo resuelve.
1. **Árbol o contacto en curso:** siempre responden las reglas.
2. **Recuperación:** si llega el código de un botón del árbol y la sesión se perdió, arranca el árbol ahí en lugar de escalar a la IA.
3. **Control:** saludo, despedida, cancelar, vacío o intención de cotizar se resuelven por reglas.
4. **FAQ o fuera de tema:** por reglas, salvo que la sesión ya esté en modo IA o el usuario pida la IA.
5. **Todo lo demás:** va al asesor RAG.

Desde el asesor, frases como «quiero cotizar» o el botón «Quiero cotizar» retoman el árbol donde había quedado.

### 5.2 Árbol de servicios

La fuente es `chatbot_p8/data/arbol_servicios.json`: **69 servicios en 6 categorías**.

| Categoría (id) | Nombre | Servicios |
|---|---|---:|
| `pisos_paredes_pintura` | Pisos, paredes y pintura | 29 |
| `construccion_nueva` | Construcción nueva desde cero (obra gris) | 20 |
| `plomeria_electricidad` | Plomería o electricidad | 6 |
| `bano_cocina_integral` | Baño o cocina completos | 5 |
| `carpinteria` | Puertas, ventanas o muebles a medida | 5 |
| `fachada_exteriores` | Fachada o exteriores | 4 |

Cada servicio tiene descripción, unidad de cobro, precio solo mano de obra, precio con materiales (rangos mínimo y máximo), roles sugeridos y observaciones. Dos servicios no tienen precio y se cotizan después de la visita.

### 5.3 Recorrido de una solicitud

**Fase 1: elegir servicios (botones)**
1. Categoría, submenús y servicio.
2. Área o longitud, si el servicio se cobra por m² o ml. Ofrece ejemplos de medidas y acepta un número escrito.
3. Preferencia de precio: solo mano de obra o con materiales.
4. Precio estimado, calculado sin LLM.
5. «Más información» (una aclaración breve del RAG, sin salir del árbol) o seguir.
6. Agregar otro servicio o ir a la cotización. Una solicitud puede tener **varios servicios**.

**Fase 2: roles (interna).** Identifica el equipo necesario sin preguntarle al cliente. Solo pregunta si la navegación no resolvió un único servicio.

**Autorización de datos.** Antes de pedir cualquier dato personal, explica la finalidad, enlaza la política y ofrece:
- **Acepto:** guarda la fecha y hora, y continúa.
- **No acepto:** no crea la solicitud ni pide datos personales, ofrece WhatsApp (`wa.me/573123198088`) y pasa al asesor. Decir «quiero cotizar» vuelve a este paso. La sesión ya guardó la IP, el navegador y los mensajes, y el mensaje al cliente ya no dice lo contrario.
- **← Volver:** regresa al paso anterior.

**Fase 3: datos, en este orden**

| # | Campo | Notas |
|---|---|---|
| 1 | Municipio | |
| 2 | Zona | Botones urbana o rural. Después avisa de viáticos si aplica |
| 3 | Dirección exacta | Rural: vereda y referencia |
| 4 | Área | Solo si el árbol no la preguntó |
| 5 | Plazo esperado | Se convierte a días |
| 6 | Observaciones | Texto libre |
| 7 | Nombre completo | |
| 8 | Celular | Validado |
| 9 | Correo | Validado |
| 10 | Horario de visita | Menú con franjas libres reales |

**Al terminar**, en la misma petición:
1. Crea la `ProjectInquiry`.
2. Crea la `Appointment` en estado `propuesta`, con la franja elegida.
3. Envía un correo al equipo. Si el correo falla, no afecta al cliente.
4. Si otra conversación tomó la franja en ese momento, crea la cita sin fecha y se lo dice al cliente.

### 5.4 Comportamientos del motor de reglas
- **«← Volver»** en todos los menús salvo el primero y en cada pregunta de la Fase 3. Retrocede un paso usando copias guardadas del estado.
- **«Tengo una duda»:** pasa al asesor sin perder el punto del árbol.
- **Reintentos:** tras 2 intentos fallidos en un campo, lo salta sin bloquear al cliente.
- **Viáticos:** aplican si el municipio no es Popayán **o** la zona es rural. Si falta el dato, se asume que aplican.
- **Urgencia:** una regla de palabras clave marca `CRÍTICA` (por ejemplo, una fuga). Solo sirve para priorizar en el panel y no cambia la conversación.
- **Memoria de tema:** recuerda el último tema. Si el cliente dice «quiero cotizarlo», pregunta «¿es sobre ese tema?» antes de entrar al árbol.
- **Límite de datos:** la Fase 3 nunca pide cédula del contratista, certificados de alturas, ARL ni términos de pago.
- **Normalización:** compara sin tildes ni mayúsculas.

### 5.5 Preguntas frecuentes por reglas

Hay 23 FAQ en `knowledge_base.py`, agrupadas en cobertura, políticas, proceso, portafolio y servicios. Las FAQ cierran invitando a cotizar y resaltan términos del glosario.

**Reglas de negocio que comunica el chatbot**
- Sede en Popayán; cobertura en toda Colombia si el proyecto es viable.
- Visita gratuita en Popayán y zonas aledañas; fuera de ahí se acuerdan viáticos.
- Precio fijo: sin descuentos ni rebajas.
- Dos modalidades: solo mano de obra o mano de obra con materiales.
- Garantía de 3 meses sobre la mano de obra. No cubre mal uso, modificaciones de terceros ni materiales del cliente.
- Trabajo en alturas desde 1,80 m con personal certificado; su costo va incluido.
- Sin tamaño mínimo de proyecto.
- Los trabajos adicionales se cotizan por separado.
- Proceso de 6 etapas: contacto, agendamiento, visita, elaboración, envío y decisión del cliente.

### 5.6 Asesor RAG (`chatbot_p8/src/`)

**Base de conocimiento** (`chatbot_p8/data/documentos/`): cobertura, políticas, portafolio, precios, proceso y servicios de construcción y remodelación. Se indexa con `python scripts/indexar.py`; el índice no se versiona.

**Proceso de cada respuesta**
1. **Reformula** la pregunta con reglas: quita relleno y normaliza sinónimos, sin usar el LLM.
2. **Busca** con la pregunta original, la reformulada y una pista de la categoría actual. Se queda con los 4 mejores fragmentos.
3. **Genera** la respuesta con `temperature=0`, `num_ctx=4096` y `num_predict=320`.
4. **Verifica los precios citados.** Si alguna cifra no se comprueba, descarta la respuesta completa y ofrece la visita gratuita. Cada intervención queda en `chatbot_p8/logs/precios_no_verificados.csv`.
   - Primero compara con el precio real del servicio identificado.
   - Si no lo identifica, comprueba que la cifra esté en el contexto recuperado.
5. **Acorta** la respuesta en un borde de oración: 75 palabras, o 150 si el cliente pide detalle.
6. **Resalta términos** con enlace a `/aprende/<slug>/` y tooltip. Escapa el texto del LLM.
7. **Agrega un cierre comercial** escrito por el sistema y el botón «Quiero cotizar».

**Reglas del prompt:** no inventar precios ni estimarlos por analogía, usar la columna de precio correcta, no agendar por su cuenta y no tratar información fuera de alcance.

**Si Ollama no responde:** muestra un mensaje amable que remite a WhatsApp y omite el cierre comercial.

### 5.7 API del chat

| Método y ruta | Entrada | Salida |
|---|---|---|
| `POST /chatbot/api/mensaje/` | `{message, session_id?, display?}` | `{reply, session_id, mode, options, selector}` |
| `GET /chatbot/api/estado/?session_id=` | Parámetro opcional | `{session_id, mode, history, options, selector}` |
| `POST /chatbot/api/sesion/nueva/` | Sin cuerpo | `{session_id}` |

- `options` son botones `{label, value}`; `selector` es el menú de franjas de visita.
- Son anónimos y sin autenticación. Los POST están exentos de CSRF.
- El chatbot usa su propio `session_id` (UUID), no la sesión de Django.
- `content` guarda el valor interno y `display_content` lo que vio el cliente.
- Valores internos: `__acepto_datos__`, `__no_acepto_datos__`, `__volver__`, `__seguimos__`, `__mas_info__`, `__ir_cotizacion__`, `__franja__AAAA-MM-DDTHH:MM`.

### 5.8 Widget (`static/js/chat.js`)
- Abre y cierra un panel flotante; en móvil se adapta a la pantalla.
- Conserva la sesión en `sessionStorage` y reconstruye el historial real desde el servidor (`/api/estado/`).
- Dibuja botones y el menú de horarios; el texto libre sigue disponible.
- Muestra Markdown solo en las burbujas del bot, saneado con DOMPurify.
- Muestra un indicador de escritura mientras espera.

---

## 6. Panel administrativo: acceso e inicio

### Acceso y seguridad
- **Login propio** en `/admin-p8/login/`, distinto del de `/admin/`.
- **Rol único:** «Administrador Principal». El rol Trabajador se retiró del código.
- **Permisos:** sin sesión redirige al login; con sesión pero sin rol responde 403.
- **Expiración:** 30 minutos de inactividad, configurable con `DJANGO_SESSION_COOKIE_AGE`. El login avisa de la posible expiración.
- **Auditoría:** `RegistroAcceso` guarda cada intento en el panel y en el admin (usuario, resultado, fecha, IP, navegador y origen). No se puede editar ni borrar.
- **Bloqueo de login:** 5 intentos fallidos en 15 minutos por usuario e IP bloquean el acceso (`apps/auditoria/backends.py`). Un acceso exitoso reinicia el conteo.
- **Usuarios actuales:** `prueba_administrador` tiene el rol; `juanjose` es superusuario sin rol (403 en el panel, acceso a `/admin/`); `prueba_trabajador` y `usuario_sin_rol` siguen activos sin rol.

### Inicio (`/admin-p8/`)
- Saludo según la hora de Bogotá.
- Tarjetas por paso del flujo, con cuántas solicitudes están detenidas en cada uno y enlace al listado filtrado.
- Conteo aparte de APU y cotizaciones creados a mano.
- Pendientes: visitas por agendar o confirmar, cotizaciones por revisar y correos fallidos.
- Últimas 5 solicitudes pendientes, 8 cotizaciones recientes y 5 próximas visitas confirmadas.
- Accesos a Catálogo, Parámetros y APU.
- Contador de solicitudes pendientes en el menú lateral, visible desde cualquier pantalla.

### Flujo de 3 pasos (`apps/requests_mgmt/flujo.py`)

Aparece en la solicitud, la cita, el APU y la cotización.

| # | Paso | Hecho cuando | En curso cuando |
|---|---|---|---|
| 1 | Visita técnica | La cita está confirmada | La cita tiene horario sin confirmar |
| 2 | Armar APU | Hay un APU completo | Hay un APU en borrador |
| 3 | Enviar cotización | Hay una cotización enviada | Hay una pendiente o aprobada sin enviar |

- Los pasos se evalúan por separado: se puede armar el APU antes de la visita. El paso actual es el primero que falta.
- Una barra fija muestra los pasos y un recuadro indica «qué sigue», con el botón correspondiente.
- La solicitud pasa sola a «Contactada» al confirmar la visita, avisar al cliente o enviar la cotización. Nunca cambia una descartada.
- Una cotización rechazada devuelve el flujo al paso 2.

---

## 7. Solicitudes

**Listado (`/admin-p8/solicitudes/`)**
- Pestañas con contador: Por revisar (por defecto), Contactadas, Descartadas y Todas.
- Búsqueda por cliente, teléfono, correo, municipio, dirección o servicio.
- Filtros «Solo urgentes» y por paso (`?paso=visita|apu|enviar`).
- Orden: primero las críticas, luego las más recientes. 25 por página.

**Ficha (`/admin-p8/solicitudes/<id>/`)**
- Etiquetas de estado, urgencia y viáticos.
- Botones para WhatsApp (con saludo escrito), llamada y correo.
- Tabla de servicios con cantidad, tarifas, preferencia y equipo sugerido.
- Estimados, ubicación, plazo, observaciones y la conversación tal como la vio el cliente.
- Dirección con enlace a Google Maps.
- Visita técnica y APU vinculados.
- Gestión: estado y notas internas, que el cliente no ve.

**Descarte**
- Exige un motivo y es definitivo. También se valida en el modelo y en el admin de Django.
- El administrador elige si avisa al cliente por correo o por WhatsApp (mensaje ya escrito). Ese motivo sí le llega al cliente.

---

## 8. Agenda

**Reglas (`apps/agenda/disponibilidad.py`)**
- El chatbot ofrece solo **lunes**, incluidos festivos, en franjas de 2 horas que inician a las 8, 10, 12, 14 y 16.
- El chatbot muestra los próximos 4 lunes, sin incluir el de hoy. El panel muestra 8, más hoy si es lunes.
- Dos citas activas nunca pueden cruzarse. Las canceladas liberan el horario.
- El panel puede crear citas manuales, también validadas contra cruces.

**Listado:** filtros Todas, Sin horario, Por confirmar y Confirmadas; búsqueda y orden; agrupación por día; vista de pasadas y canceladas (`?ver=pasadas`).

**Ficha de la cita**
- Selector de franjas, con las ocupadas deshabilitadas, y preferencia del cliente.
- **Confirmar:** exige horario y que no haya choque; notifica al equipo por correo. **Al cliente no se le escribe solo.**
- **Avisar al cliente:** por WhatsApp (abre `wa.me` con el mensaje) o por correo. Hay dos textos: confirmación y reprogramación.
- **Cancelar:** cambia el estado sin borrar.
- **Visita realizada:** si está confirmada y la solicitud ya tiene APU, no se puede cambiar el horario ni cancelar.

**Comando:** `python manage.py limpiar_agenda [--si] [--con-solicitudes]` borra todas las citas para pruebas, con respaldo previo. La opción `--con-solicitudes` borra también solicitudes y sesiones de chat. Con la configuración de producción exige `--confirmo-produccion`. **No usarlo con datos reales:** con la configuración de desarrollo no hay ese freno y hoy ambas comparten la misma base.

---

## 9. APU (Análisis de Precios Unitarios)

Es el presupuesto interno con costos reales. **Nace vacío:** lo que el chatbot estimó solo se ofrece como referencia.

**Crear:** a mano o desde una solicitud (`?solicitud=<id>`), que precarga proyecto, cliente y teléfono.

**Referencia del chatbot:** una fila por servicio con la tarifa y un cálculo sugerido (punto medio × cantidad). Solo entra al APU con «Agregar al APU» y no duplica líneas.

**Medidas de la visita (opcionales)**

| Tipo | Fórmula | Resultado |
|---|---|---|
| Piso, techo o superficie | largo × ancho | m² |
| Paredes o muros | largo × alto − huecos | m² |
| Recorrido o longitud | longitud | ml |
| Mesón | largo × fondo | m² |
| Ventanas, puertas o muebles | ancho × alto × cantidad | m² |
| Volumen | largo × ancho × alto | m³ |
| Cantidad de unidades | cantidad | und |
| Otra medida | valor libre | la unidad escrita |

Se sugiere el tipo según el servicio. Varias medidas se suman, y el total rellena la cantidad de los ítems que se cobran en m² o ml.

**Líneas del presupuesto**
- **Del catálogo:** con precio y tipo congelados al agregarla, así que los cambios posteriores no alteran el APU. Solo se edita la cantidad.
- **Libre:** descripción, tipo, cantidad y precio escritos a mano.
- Las unidades y paquetes usan enteros; m² y ml admiten decimales.
- El mismo ítem con el mismo precio en el mismo servicio se suma a la línea existente.
- Los precios con más de 90 días se marcan para revisar.
- Las ediciones se hacen sin recargar (HTMX) y los totales se recalculan al instante.

**Recomendaciones (`apps/apu/recomendaciones.py`):** puntúa ítems activos por historial en ese servicio (4 puntos por APU, máximo 5 APU), palabras en común (3 puntos) y conceptos de obra relacionados (2 puntos). Muestra hasta 20 candidatos con el motivo de cada uno.

**Cálculo de totales (`apps/apu/calculo.py`)**
```
Subtotal por tipo = Σ (cantidad × precio congelado), para materiales, mano de obra y servicios
Cada subtotal + sus recargos (porcentaje del subtotal o valor fijo)
Base general = suma de los tres subtotales ya recargados
Total final = base general + recargos sobre el total general
```

**Enviar desde el APU**
- **Revisar el PDF y enviar:** marca el APU completo, genera la cotización pendiente y abre la vista previa.
- **Enviar sin revisar:** además la aprueba y envía.
- Exige al menos una línea y un correo válido.
- **Volver a borrador:** el servidor responde 403 si la cotización está aprobada o enviada, porque el cliente ya tiene ese total.

---

## 10. Cotizaciones

**Número:** `COT-AAAA-NNNN`, asignado de forma atómica por año. Si la base está bloqueada, reintenta hasta 5 veces (`apps/quotations/numero.py`).

**Ciclo de vida**
```
pendiente_aprobacion ── Aprobar y enviar ──► aprobada ── correo OK ──► enviada
       │                                        └─ correo falla: guarda el error y se puede reenviar
       ├── Volver a editar el APU ──► rechazada (APU a borrador; conserva el número)
       └── Rechazar con comentario ─► rechazada (APU a borrador; conserva el número)
```

**Funcionalidades**
- Vista previa del PDF dentro de la página, descarga y reenvío.
- Envío por correo con el PDF adjunto.
- Envío por WhatsApp con el enlace público.
- Enlace público con token UUID, sin login, solo si está aprobada o enviada; en otro caso responde 404.
- Alerta en el inicio si un correo falló.
- Vía alternativa en `/admin-p8/cotizaciones/nueva/`, a partir de un APU completo.
- Búsqueda por número, proyecto, cliente o correo, con varios órdenes.

Con un solo rol, «Pendiente de aprobación» significa «revisar el PDF antes de enviar».

---

## 11. Catálogo y parámetros de costo

**Catálogo (`/admin-p8/catalogo/`)**
- Categorías e ítems con edición en línea. **Se desactivan, no se borran.**
- Ítem: nombre, categoría, tipo (material, mano de obra o servicio), unidad (m², ml, unidad o paquete), precio y palabras clave.
- Las palabras clave hacen que el ítem se recomiende en el APU.
- **Historial de precios automático:** cada cambio de precio queda registrado (anterior, nuevo, fecha y variación).
- Búsqueda y filtro por categoría sin recargar.

**Importación por CSV**
- Dos pasos: analizar sin guardar, y luego importar lo elegido.
- Separa filas nuevas, duplicadas y con error. Las duplicadas solo se actualizan si el administrador lo elige.
- Límites: 2 MB y 5.000 filas. Hay una plantilla descargable.
- Columnas obligatorias: `nombre, categoria, tipo, unidad_medida, precio_base`. Opcionales: `palabras_clave, activo`.

**Parámetros de costo (`/admin-p8/parametros-costo/`)**
- Recargos de porcentaje o valor fijo, aplicables a un subtotal o al total general.
- Se activan o desactivan. Solo los activos aparecen en el APU, y su valor se congela al marcarlo.
- Los valores locales son de prueba (por ejemplo, «IVA» está en 25 %). **Hay que revisarlos antes de usarlos con clientes.**

---

## 12. Correos y mensajes

| Disparador | Destinatario | Automático |
|---|---|---|
| Llega una solicitud del chatbot | Equipo: nombre, teléfono, dirección, servicio y enlace | Sí |
| Se confirma una visita | Equipo | Sí |
| Aviso de visita por correo | Cliente | Al pulsar el botón |
| Aviso de visita por WhatsApp | Cliente | No; el administrador lo envía |
| Se aprueba o reenvía una cotización | Cliente, con PDF | Al pulsar el botón |
| Cotización por WhatsApp | Cliente, con enlace | No; el administrador lo envía |
| Descarte con aviso | Cliente | Por decisión del administrador |

El sistema no integra una API de WhatsApp: solo abre `wa.me` con el mensaje escrito. En desarrollo los correos se imprimen en la consola.

---

## 13. Seguridad y privacidad

**Implementado**
- En producción: `SECRET_KEY` obligatoria, redirección a HTTPS, cookies seguras, HSTS configurable (1 hora por defecto) y registro de errores en consola.
- Bloqueo de login por intentos fallidos.
- En producción, `/media/` solo sirve `projects/`: los PDF de cotización no se exponen por esa ruta.
- Waitress escucha solo en `127.0.0.1` y solo confía en los encabezados de proxy de `cloudflared`.
- OpenAPI restringido al rol del panel en producción, sin Basic Auth.
- Autorización de datos antes de pedir datos personales, con fecha guardada.
- Saneamiento de las respuestas del LLM (escape y DOMPurify).
- IA local: el LLM está fijo en `http://localhost:11434`, así que las conversaciones no van a servicios externos de IA.

**Datos personales guardados**
- `ProjectInquiry`: nombre, correo, teléfono, municipio, zona, dirección, servicios, cantidades, observaciones, conversación, IP y fecha de autorización.
- `ChatSession` y `ChatMessage`: IP, navegador, estado y mensajes, **desde el primer mensaje**.
- `Appointment`: nombre, teléfono, correo, dirección y preferencia de horario.
- `APU` y `Quotation`: nombre, teléfono y correo.
- Respaldos: copia de todo lo anterior, hasta 14 días, en `C:\p8_datos\respaldos`.

**No existe** borrado automático ni anonimización por antigüedad.

**Datos del responsable** (política de privacidad y chatbot)
- NIT `10290459-6`, correo `fabianyangana@gmail.com`.
- Teléfono y WhatsApp `312 319 8088` (`wa.me/573123198088`).
- La fecha de entrada en vigencia sigue pendiente: `[día] de [mes] de 2026`.

---

## 14. Configuración y operación

### Variables de entorno

Las leen `config/settings/` y están documentadas en `.env.example`. Desarrollo usa `.env`; producción, `.env.produccion` (ignorado por git).

| Variable | Uso |
|---|---|
| `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` | Núcleo de Django |
| `DJANGO_SESSION_COOKIE_AGE`, `DJANGO_SECURE_HSTS_SECONDS` | Sesión y HSTS |
| `DJANGO_SQLITE_PATH` | Ruta de la base; vacío usa `db.sqlite3` |
| `DJANGO_RESPALDOS_DIR`, `DJANGO_RESPALDOS_CONSERVAR` | Carpeta de respaldos y cuántos conservar |
| `CHATBOT_PATH` | Carpeta del RAG |
| `CHATBOT_PRECARGAR` | `0` evita cargar el RAG al arrancar |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` | SMTP |
| `NOTIFICACIONES_ADMIN_EMAIL` | Buzón del equipo |
| `WHATSAPP_NUMBER` | `+573123198088`. Enlace que da el chatbot; el código quita el `+` y los espacios |
| `AUDITORIA_CONFIAR_X_FORWARDED_FOR` | IP real detrás de un proxy, en el registro de accesos. Con Waitress queda en `False` |

### Base de datos

```python
'NAME': os.getenv('DJANGO_SQLITE_PATH') or BASE_DIR / 'db.sqlite3',
'OPTIONS': {
    'transaction_mode': 'IMMEDIATE',
    'timeout': 20,
    'init_command': 'PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA busy_timeout=20000;',
}
```

Con WAL, parte de los datos está en `db.sqlite3-wal`: **no copiar `db.sqlite3` a mano con el sistema en uso.**

### Puesta en marcha local

```powershell
cd Web_p8
.\venv\Scripts\activate
python manage.py migrate
python manage.py load_projects
python manage.py load_articulos
python manage.py runserver        # http://127.0.0.1:8000
ollama serve                      # en otra terminal; solo para el asesor RAG
```

Para reconstruir el índice del RAG, con el venv de `chatbot_p8`, desde `chatbot_p8/`: `python scripts/indexar.py`.

El proyecto usa **dos entornos virtuales**: `venv/` para Django y `chatbot_p8/venv/` para evaluar el RAG sin Django. Una dependencia que usen ambos debe instalarse en los dos.

### Producción

Corre en este equipo Windows. Waitress sirve Django en `127.0.0.1:8765` y un túnel rápido de Cloudflare lo publica en `https://<aleatorio>.trycloudflare.com`. Se probó por la URL pública el 30/10/2026; hoy está detenida.

```powershell
# Arrancar (Ctrl+C detiene). La URL queda en logs_produccion\url_publica.txt
powershell -ExecutionPolicy Bypass -File operacion\start_produccion.ps1

# Programar el respaldo diario de las 2:00 a. m. (una sola vez; aún no está registrado)
powershell -ExecutionPolicy Bypass -File operacion\programar_respaldo.ps1
```

**Respaldo:** `python manage.py respaldar_bd [--destino] [--conservar] [--incluir-media]` usa la API de respaldo de SQLite, comprueba la integridad de la copia y rota los anteriores. Los archivos quedan en `C:\p8_datos\respaldos`, en el mismo disco del sistema.

**Limitaciones de este despliegue**
- La URL cambia con cada reinicio del túnel, y los enlaces ya enviados dejan de funcionar.
- El equipo debe seguir encendido, sin suspensión, con internet y con el script en ejecución; tras un reinicio el arranque es manual.
- Los túneles rápidos no tienen garantía de disponibilidad y admiten hasta 200 peticiones simultáneas.
- Cloudflare corta las respuestas a los 125 s; una consulta larga al asesor puede mostrar un error.
- Hay una sola instancia de Ollama en un equipo de 8 GB: las consultas simultáneas se encolan.
- SQLite admite un solo escritor a la vez.
- `.env.produccion` aún no tiene las credenciales de correo.

---

## 15. Pruebas y calidad

| Suite | Comando | Último resultado |
|---|---|---|
| Django | `python manage.py test --parallel 1` | **377 OK**, 30/10/2026, unos 6 minutos |
| Pytest (chatbot) | `python -m pytest apps/chatbot/test_volver_arbol.py apps/chatbot/test_reintentos.py apps/chatbot/test_routing_normalizacion.py apps/chatbot/test_tema_sesion.py` | **128 OK**, 30/10/2026 |
| Botium | `botium-cli run --convos .\convos --timeout 120000` | **104 de 111** (93,7 %), 29/10/2026 |
| RAGAS | `python evaluar_chatbot.py` (`--smoke` para la versión rápida) | Ver abajo |

`pytest` no crea base de datos de prueba: los `TestCase` se corren con `manage.py test`, y las clases de estilo pytest solo con `pytest`.

**Fallos de Botium** (no se investigó su causa para este informe)
- TC63 y TC68: información bloqueada sobre ARL.
- TC83 a TC87: consistencia del precio de pintura de 2 manos, solo mano de obra.

**RAGAS:** promedio simple de las 20 preguntas de `chatbot_p8/resultados_2026-10-29_102156.csv`.

| Métrica | Valor |
|---|---:|
| Faithfulness | 0,776 |
| Answer relevancy | 0,517 |
| Context precision | 0,742 |
| Context recall | 0,863 |

**Trazabilidad con el SRS** (`docs/auditoria_srs_v3/informe.md`, sobre el SRS v2.3): de 213 criterios, 197 implementados, 15 no verificables sin ejecutar el sistema y 1 parcial. No se comprobó si el SRS v3.0 cambia estas cifras.

---

## 16. Problemas conocidos y pendientes

### Privacidad (prioridad alta)
1. **Fecha de la política sin definir.** `templates/portal/privacy_policy.html` todavía muestra `[día] de [mes] de 2026`. El correo, el NIT y el teléfono ya están corregidos.
2. **Finalidad casi igual.** El chatbot y la política ya coinciden en contacto, solicitud, visita y cotización. La política agrega «cumplir las obligaciones legales», pero el chatbot dice «solo».
3. **Cloudflare no mencionado en la política.** El tráfico del sitio pasa por ese tercero.
4. **Supresión manual e incompleta.** Se hace desde `/admin/`, porque el panel no tiene esa opción. Borrar una solicitud deja datos en la sesión, la cita, el APU, la cotización y los respaldos.
5. **Correo no mencionado en la política.** Los avisos llevan datos personales por SMTP a un buzón externo.
6. **Vigencia de la base de datos.** El artículo 13 del Decreto 1377 parece exigirla y la política no la declara expresamente. Debe revisarlo un abogado.

### Configuración
7. **Número de WhatsApp repetido.** El valor ya es el mismo en todas partes (`573123198088`), pero el footer y el botón flotante lo tienen escrito en la plantilla en vez de usar `WHATSAPP_NUMBER`.
8. **Ajustes sin efecto.** `CHATBOT_MODEL` y `OLLAMA_BASE_URL` existen en la configuración, pero el código no los usa: el modelo y la URL están fijos en `rag_pipeline.py`. Si Ollama corre en otro servidor, cambiar la variable no servirá.
9. **`STATICFILES_STORAGE` obsoleto.** Django 6 lo ignora; el equivalente es `STORAGES["staticfiles"]`.
10. **Base compartida.** Desarrollo y producción usan el mismo `db.sqlite3` y `media/`, por decisión del proyecto. Lo que se haga con `runserver` o `limpiar_agenda` afecta esos datos.
11. **Datos de prueba.** Siguen 106 solicitudes de prueba y el parámetro «IVA» en 25 %. También siguen activos `prueba_trabajador` y `usuario_sin_rol`, y falta un administrador real.
12. **Sin copia fuera del equipo.** Los respaldos están en el mismo disco, y la tarea diaria aún no está registrada.

### Funcionalidad y seguridad
13. **Sesión vencida con HTMX.** La página de login puede aparecer dentro de un fragmento; se resuelve recargando.
14. **Horario inconsistente en textos.** Las FAQ dicen «hasta las 7 p. m.», pero la última franja termina a las 6 p. m.
15. **La fecha de autorización** se guarda, pero no se muestra en el panel.
16. **IP del chatbot.** `_get_client_ip` confía siempre en `X-Forwarded-For`, a diferencia de la auditoría, donde es configurable.
17. **Sin límite de peticiones** configurado en la API pública del chat. El bloqueo de login frena intentos desde una misma IP, no un ataque desde muchas.
18. **Fuera de alcance por ahora:** no hay `robots.txt` ni `sitemap.xml`, y `Appointment.google_event_id` existe sin integración con Google Calendar. Tampoco existe un módulo de ejecución de proyectos.
19. **Restos temporales:** `PlaceholderView` y `CHATBOT_TEST_MENU_ENABLED` (menú de prueba, apagado por defecto).

### Documentación y repositorio
20. **`docs/PANEL_ADMIN_REFERENCIA.md` está desactualizado:** describe el rol Trabajador y dice que editar un precio no crea historial, cuando hoy el historial es automático. El `CLAUDE.md` y el SRS aún pueden mencionar PostgreSQL y Gunicorn, y las auditorías de `docs/` citan los números de WhatsApp anteriores como registro histórico.
21. **Botium:** TC06 y TC07 están escritos a mano y desactualizados.
22. **Muchos cambios sin commit.** Hay decenas de archivos modificados y sin seguimiento desde `d857cc5`. Hay que revisar `git status` antes de agregar archivos.

---

## 17. Guía para trabajar en este proyecto

**Convenciones**
- Código, comentarios e interfaz en español.
- Vistas basadas en clases; lógica en módulos aparte (`flujo.py`, `calculo.py`, `services.py`, `disponibilidad.py`).
- El motor de reglas no depende de Django: la agenda y los enlaces se le inyectan desde `router.py`.
- Los comentarios explican el porqué de cada decisión; conviene leerlos antes de cambiar la lógica.
- Se conservan copias de precios y parámetros en cada APU; el catálogo se desactiva, no se borra.

**No romper**
- El contrato JSON `{reply, session_id, mode, options, selector}`, que usan el widget y Botium.
- La regla de que los precios del árbol no pasen por el LLM.
- La verificación de precios del RAG.
- La autorización de datos antes del primer dato personal.
- La inmutabilidad de `RegistroAcceso`.
- La prohibición de reabrir un APU con cotización aprobada o enviada.

**Dónde tocar cada cosa**

| Si hay que cambiar... | Ir a |
|---|---|
| Decisión reglas o IA | `apps/chatbot/engine/router.py` |
| Pasos y textos del árbol y contacto | `apps/chatbot/engine/rules/conversation_manager.py` |
| Intenciones y palabras clave | `apps/chatbot/engine/rules/nlp_engine.py` |
| Validación de datos | `apps/chatbot/engine/rules/regex_validators.py` |
| FAQ | `apps/chatbot/engine/rules/knowledge_base.py` |
| Servicios y precios del árbol | `chatbot_p8/data/arbol_servicios.json` y `chatbot_p8/scripts/parse_arbol_servicios.py` |
| Conocimiento del RAG | `chatbot_p8/data/documentos/`, y luego reindexar |
| Prompt y modelo | `chatbot_p8/src/prompts.py` y `chatbot_p8/src/rag_pipeline.py` |
| Post-proceso de respuestas | `apps/chatbot/engine/respuesta_rag.py` y `glosario.py` |
| Creación de solicitud y cita | `apps/chatbot/views.py` |
| Widget | `static/js/chat.js` y `templates/components/chat_widget.html` |
| Flujo de 3 pasos | `apps/requests_mgmt/flujo.py` |
| Horarios | `apps/agenda/disponibilidad.py` |
| Avisos | `apps/agenda/avisos.py`, `apps/agenda/email.py`, `apps/requests_mgmt/avisos.py`, `apps/quotations/email.py` |
| Cálculo del APU | `apps/apu/calculo.py` |
| Recomendaciones y medidas | `apps/apu/recomendaciones.py` y `apps/apu/mediciones.py` |
| PDF de cotización | `apps/quotations/pdf.py` y `templates/quotations/pdf_cotizacion.html` |
| Configuración | `config/settings/` |
| Arranque de producción | `operacion/start_produccion.ps1` y `operacion/_entorno.ps1` |
| Respaldo | `apps/core/respaldo.py`, `apps/core/management/commands/respaldar_bd.py` y `operacion/respaldo_diario.ps1` |
| Bloqueo de login | `apps/auditoria/backends.py` |
| Política y número de WhatsApp | `templates/portal/privacy_policy.html`, `templates/components/footer.html`, `templates/components/whatsapp_button.html` y `WHATSAPP_NUMBER` |

**Documentos relacionados:** `docs/SRS_p8_v3.0_IEEE.docx`, `docs/auditoria_srs_v3/`, `docs/implementacion_v2.3/cambios.md`, `chatbot_p8/AUDITORIA_RAG.md`, `resultados_evaluacion/` y `README.md`.
