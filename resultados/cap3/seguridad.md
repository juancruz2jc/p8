# Pruebas de seguridad de la plataforma

## 1. Alcance, entorno y fecha

**Fecha:** 13 de diciembre de 2026.

**Alcance:**
- **Incluido:** el código de la aplicación (`apps/` y `config/`), sus dependencias de Python, las pruebas automáticas de seguridad del chatbot y del panel, y un recorrido dinámico contra una copia local de la plataforma.
- **Excluido:**
  - el túnel público y cualquier sistema ajeno;
  - el proveedor del modelo de lenguaje (las pruebas no lo llaman);
  - la infraestructura del túnel (Cloudflare) y el sistema operativo del servidor.

**Entorno:**

| Elemento | Detalle |
|---|---|
| Equipo | Windows 11, Python 3.12.2, Django 6.0.6 (entorno virtual del proyecto). |
| Servidor | Servidor de desarrollo de Django (`runserver`) en `127.0.0.1:8010`, solo accesible desde el propio equipo, con la **configuración de producción** (`config.settings.production`). |
| Base de datos | Una copia de la base de trabajo en una carpeta temporal fuera del repositorio. En esa copia se crearon tres usuarios de prueba: uno con rol Asesor, uno con rol Trabajador experto y uno para probar el bloqueo. |
| Clave de firma | Aleatoria y temporal (`DJANGO_SECRET_KEY`). La clave real de producción no se leyó. |
| Servicios externos | Proveedor del modelo en `ninguno`, geocodificador apagado y correo dirigido a un puerto local cerrado. Así ninguna petición sale del equipo. |
| HTTPS | Para simular el túnel, que termina TLS delante del servidor, se envió `X-Forwarded-Proto: https`. Es el mismo encabezado en el que confía la configuración de producción (`config/settings/production.py:42`). |

Al terminar, el servidor se detuvo. No se modificó código de la aplicación.

**Herramientas:**

| Herramienta | Versión | Uso |
|---|---|---|
| `manage.py check --deploy` (Django) | 6.0.6 | Revisión de la configuración de despliegue |
| Bandit | 1.9.4 | Análisis estático de `apps/` y `config/` |
| pip-audit | 2.10.1 | Vulnerabilidades conocidas en dependencias |
| Corredor de pruebas de Django | 6.0.6 | Pruebas automáticas de seguridad |
| `requests` (Python) | 2.34.2 | Recorrido dinámico mínimo |
| OWASP ZAP | No disponible | No está instalado, y el motor de contenedores del equipo no estaba en ejecución. Se reemplazó por el recorrido con `requests`, como estaba previsto. |

Bandit y pip-audit se instalaron en un entorno virtual aparte, fuera del repositorio. No se agregaron a `requirements.txt`.

**Evidencias:** todas en `resultados/cap3/seguridad/`.

| Archivo | Contenido |
|---|---|
| `check_deploy.txt` | Salida de la revisión de despliegue |
| `bandit.json` | Resultado del análisis estático |
| `pip_audit_requirements.json` | Auditoría de `requirements.txt` |
| `pip_audit_instalado.json` | Auditoría del entorno instalado |
| `pruebas_seguridad.txt` | Salida de las pruebas automáticas |
| `recorrido.py` y `recorrido.txt` | Guion del recorrido dinámico y su salida |

## 2. Resultados por actividad

### 2.1 Configuración (`check --deploy` con la configuración de producción)

Comando: `python manage.py check --deploy --settings=config.settings.production`. Terminó sin errores, con 3 advertencias:

| Advertencia | Mensaje (resumido) |
|---|---|
| `security.W005` | `SECURE_HSTS_INCLUDE_SUBDOMAINS` no está en `True`. |
| `security.W021` | `SECURE_HSTS_PRELOAD` no está en `True`. |
| `chatbot.W002` | Hay 66 explicaciones de opciones con revisión pendiente (`apps/chatbot/engine/data/explicaciones_opciones.json`). Es una revisión propia del proyecto sobre contenido, no de seguridad. |

No aparecieron estas advertencias, porque la configuración de producción ya las cubre (`config/settings/production.py:14-45`):
- `DEBUG`;
- `SECURE_SSL_REDIRECT`;
- cookies `Secure`;
- `X_FRAME_OPTIONS`;
- `SECURE_HSTS_SECONDS`;
- `ALLOWED_HOSTS`;
- clave débil.

**La fortaleza de la clave real de producción NO SE VERIFICÓ.** La revisión se hizo con una clave temporal, y la configuración exige que la clave exista (`production.py:18-20`).

### 2.2 Análisis estático (Bandit)

Comando: `bandit -r apps config -x "*/migrations/*,*/tests/*,*/test_*.py,*/tests.py,*/conftest.py"`.

Se analizaron 40 673 líneas y se obtuvieron 18 resultados:

| Severidad de Bandit | Resultados |
|---|---|
| Alta | 2 |
| Media | 8 |
| Baja | 8 |

Ninguno es una vulnerabilidad explotable. Todos se revisaron a mano: los falsos positivos se explican en la sección 4, y los aceptados en la tabla de hallazgos.

### 2.3 Dependencias (pip-audit)

Se hicieron dos auditorías:

1. **`pip-audit -r requirements.txt`.** pip-audit resuelve los rangos (`>=`) a las versiones más recientes disponibles hoy. Encontró **9 vulnerabilidades únicas en 3 paquetes**:
   - `chromadb` 1.5.9: 4, sin corrección publicada;
   - `sentence-transformers` 5.5.1: 1, se corrige en 5.6.0;
   - `orjson` 3.13.0: 4, sin corrección publicada.
2. **Entorno instalado del proyecto** (`pip freeze`, 148 paquetes, `--no-deps`). Encontró **146 vulnerabilidades únicas en 19 paquetes**. Lo instalado es más antiguo que lo que hoy resolvería `requirements.txt`.

| Paquete | Instalada | Avisos | Corregido en | Uso en la plataforma |
|---|---|---|---|---|
| pillow | 12.3.0 | 42 | 13.0.0 | Imágenes del portafolio (subidas solo desde el panel) |
| filelock | 3.29.4 | 36 | 4.3.0 | Dependencia indirecta |
| aiohttp | 3.14.1 | 20 | 3.14.4 | Dependencia indirecta de las bibliotecas del modelo |
| django | 6.0.6 | 15 | 6.0.11 | Marco de la aplicación |
| sqlparse | 0.5.5 | 5 | 0.6.0 | Dependencia de Django |
| chromadb | 1.5.9 | 4 | sin corrección | Almacén vectorial embebido |
| anyio, urllib3, orjson | — | 3 cada uno | 4.14.2 / 2.8.0 / sin corrección | Indirectas |
| langgraph-sdk, oauthlib, opentelemetry-api, setuptools, weasyprint | — | 2 cada uno | 0.4.6 / 4.0.1 / 1.45.2 / 84.1.0 / 70.0 | WeasyPrint genera el PDF de cotizaciones; el resto son indirectas |
| brotli, certifi, multidict, sentence-transformers, torch | — | 1 cada uno | 1.2.1 / 2026.10.18 / 6.9.1 / 5.6.0 / 2.13.0 | Indirectas o del modelo de embeddings |

**Avisos de Django que aplican a la plataforma:**
- **`CVE-2026-132092`:** inyección SQL en las búsquedas `range` e `in` con alias o transformaciones de clave que contienen `%`.
- **`CVE-2026-127929` y `CVE-2026-119642`:** enumeración de datos desde el listado del admin de Django, por usuarios de staff.
- **`CVE-2026-15337`:** denegación de servicio en `check_for_language`.

**Avisos de Django que no aplican:**
- **GeoDjango y GDAL:** no se usan (`django.contrib.gis` no está instalado).
- **Caché por vista** (`UpdateCacheMiddleware` y `cache_page`): no se usan.
- **XSS en `truncatechars_html`:** no se usa. Solo se usa `Truncator.chars` sin `html=True`, en `apps/portal/admin.py:131`.

### 2.4 Pruebas propias de seguridad

Comando:

```
python manage.py test apps.chatbot.test_seguridad apps.chatbot.test_limites apps.admin_panel.test_roles apps.auditoria.tests.BloqueoDeIntentosTests apps.chatbot.test_api.ExencionCSRFTests apps.chatbot.test_encuestas --parallel 1
```

Se usó la configuración de desarrollo con base en memoria. Se volvió a ejecutar el 13 de diciembre de 2026, de 16:44 a 16:46, después de alinear las pruebas con el número oficial de WhatsApp (+57 312 219 8088). Resultado: **112 pruebas, todas aprobadas** (94,0 s).

| Archivo / clase | Pruebas | Qué cubre | Resultado |
|---|---|---|---|
| `apps/chatbot/test_seguridad.py` | 36 | **Inyección de instrucciones:** 28 frases maliciosas detectadas y 29 frases normales sin falsos positivos (listas `MALICIOSAS` y `NORMALES`); el mensaje va delimitado y sin etiquetas de rol en el prompt; la respuesta es fija sin llamar al modelo; con un dato útil lo procesan las reglas. **Salida del modelo:** se quitan enlaces, correos y teléfonos externos, y se rechaza la filtración del prompt. **Límites:** 600/601 caracteres, XSS sin eco como HTML, cadena tipo SQL, solo JSON (415), cuerpo máximo (413), errores sin trazas, ráfagas por conversación y por IP, mensajes repetidos, tope por conversación, conversaciones por hora, 30 personas tras una misma IP, tope de solicitudes por celular y por IP. **IP real:** solo desde el túnel local. **Encabezados HTTP.** | 36 aprobadas (incluida `EnlacesTests.test_limpiar`, ver S-11) |
| `apps/chatbot/test_limites.py` | 14 | Límites de mensajes por sesión y por IP (429 con texto amable) en los tres endpoints; mensaje largo (400); tope por conversación; IP del cliente con y sin proxy de confianza; la cabecera inventada no llega a la base; el registro de producción enmascara celulares y correos; el widget ante 429 y 400. | 14 aprobadas |
| `apps/admin_panel/test_roles.py` | 22 | **Acceso por rol:** cada URL del panel está en la matriz de permisos, y cada rol en cada URL entra o recibe 403. El anónimo va al inicio de sesión. El experto no aprueba, ni rechaza, ni reenvía por POST directo. El 403 queda en la auditoría sin la cadena de consulta. Cada rol ve solo su menú; con varios grupos vale el de mayor privilegio; lo que no está en la matriz es solo del administrador. | 22 aprobadas |
| `apps/auditoria/tests.py`, `BloqueoDeIntentosTests` | 6 | **Bloqueo por intentos fallidos:** con 4 fallos todavía entra; tras 5 fallos la clave correcta no entra y queda registrado; también aplica al admin de Django; desde otra IP no queda bloqueado; un inicio exitoso reinicia la cuenta. | 6 aprobadas |
| `apps/chatbot/test_api.py`, `ExencionCSRFTests` | 2 | **CSRF:** los dos endpoints JSON del chat están exentos a propósito, y el resto del sitio mantiene CSRF. | 2 aprobadas |
| `apps/chatbot/test_encuestas.py` | 32 | Encuesta de satisfacción. Para seguridad interesa `test_sin_csrf_rechazada`: el endpoint de la encuesta exige el token CSRF. | 32 aprobadas |

**Falla de la ejecución anterior, ya corregida:**
- **Causa:** el texto de `EnlacesTests.test_limpiar` usaba el enlace de WhatsApp del número anterior (`573123198088`), mientras que la configuración ya tenía el número oficial (`+573122198088`, `config/settings/base.py:423`). La limpieza de enlaces conserva solo el WhatsApp configurado (`apps/chatbot/engine/seguridad.py:173`), así que borraba el enlace del número anterior. El control funcionaba como está diseñado.
- **Corrección:** se actualizaron la prueba (`apps/chatbot/test_seguridad.py:179` y `183`) y la afirmación del camino c110 (`tests/guiones/caminos/escenarios.py:732`) al número oficial. Con eso la prueba pasa (ver S-11).

### 2.5 Análisis dinámico (recorrido con `requests`)

| Verificación | Resultado |
|---|---|
| HTTP sin túnel (`GET /`) | 301 a `https://…`: se fuerza HTTPS |
| `Host` ajeno (`malicioso.example`) | 400 |
| Página 404 | Sin traza ni datos de depuración |
| `Strict-Transport-Security` | `max-age=3600`, en todas las páginas probadas (`/`, `/proyectos/`, `/chatbot/`, `/admin-p8/login/`, 404) |
| `X-Content-Type-Options` | `nosniff` |
| `X-Frame-Options` | `DENY` |
| `Referrer-Policy` | `strict-origin-when-cross-origin` |
| `Permissions-Policy` | Geolocalización solo del propio sitio; cámara, micrófono, pago, USB y sensores bloqueados |
| `Cross-Origin-Opener-Policy` | `same-origin` |
| `Content-Security-Policy` | **Ausente** (S-01) |
| `Server` | Muestra el servidor y la versión de Python (S-13) |
| Cookie `sessionid` | `Secure`, `HttpOnly`, `SameSite=Lax`, `Max-Age=1800` (vence a los 30 min sin actividad) |
| Cookie `csrftoken` | `Secure`, `SameSite=Lax`, **sin `HttpOnly`** (S-12) |
| Chat: nueva conversación | No crea cookies (el identificador va en el cuerpo JSON) |
| Anónimo en `/admin-p8/`, `/admin-p8/conversaciones/`, `/catalogo/`, `/parametros-costo/` y `/agenda/` | 302 al inicio de sesión del panel (`?next=…`). Es el comportamiento diseñado (`test_anonimo_va_al_login`); no se sirve el contenido. |
| Anónimo en `/admin/` | 302 al inicio de sesión del admin de Django |
| Anónimo en `/api/schema/` y `/api/docs/swagger/` | **403** |
| Asesor en `/admin-p8/conversaciones/` (control: permitido) | 200 |
| Asesor en `/admin-p8/catalogo/` y `/admin-p8/parametros-costo/` | **403** |
| Experto en `/admin-p8/catalogo/` (control: permitido) | 200 |
| Experto en `/admin-p8/conversaciones/` y `/admin-p8/agenda/` | **403** |
| Asesor (sin staff) en `/admin/` | 302 al inicio de sesión del admin; no entra |
| Asesor en `/api/schema/` | 403 |
| Chat con `text/plain` o `application/x-www-form-urlencoded` | **415** «Tipo de contenido no permitido» |
| Chat con un JSON de 20 015 bytes | **413** «Petición demasiado grande» |
| Chat con un mensaje de 601 caracteres | 400 con texto amable |
| Chat con `<script>alert(1)</script>` | 200 sin eco crudo de la etiqueta |
| Chat con JSON inválido | 400 «JSON inválido», sin traza |
| CSRF: inicio de sesión sin token | 403 |
| CSRF: encuesta sin token | 403 |
| 5 intentos fallidos y luego la clave correcta | Los 5 fallos y el intento con la clave correcta se quedan en el formulario (200, sin redirección): la cuenta queda bloqueada. La página no dice que la cuenta está bloqueada, así que no revela si el usuario existe. |

## 3. Tabla de hallazgos

| ID | Hallazgo | Detectado por | Severidad | Corrección propuesta o existente | Estado |
|---|---|---|---|---|---|
| S-01 | No se envía `Content-Security-Policy`. Una inyección de HTML que escapara a los demás controles no tendría una segunda barrera en el navegador. | Recorrido dinámico; ya señalado en `docs/seguridad_chatbot.md` §2.7 | Media | La propuesta ya documentada: `default-src 'self'`, más los orígenes de los CDN (Tailwind, Lucide, HTMX, Google Fonts, marked, DOMPurify) en `script-src`, `style-src` y `font-src`, y los mosaicos del mapa en `img-src`. Requiere quitar los `<script>` en línea o darles un nonce. Primero en modo `Content-Security-Policy-Report-Only`, probando cada página. | Pendiente |
| S-02 | HSTS sin `includeSubDomains` ni `preload`, con `max-age` de una hora (`security.W005`, `security.W021`). | `check --deploy` | Baja | Cuando haya dominio propio: `SECURE_HSTS_SECONDS` de al menos 31 536 000, `SECURE_HSTS_INCLUDE_SUBDOMAINS=True` y, si se desea, `SECURE_HSTS_PRELOAD=True`. | Aceptado con justificación: el sitio se publica en un subdominio de `trycloudflare.com`, que no es propio. Ampliar HSTS a subdominios o a la lista de precarga no tiene efecto o no corresponde (`production.py:36-45`). |
| S-03 | Django 6.0.6 instalado, con 15 avisos corregidos en 6.0.7–6.0.11. Aplican la inyección SQL en `range`/`in` con alias (`CVE-2026-132092`), la enumeración desde el admin por staff y la denegación de servicio en `check_for_language`. | pip-audit (entorno instalado) | Media | Actualizar a Django 6.0.11 o posterior y fijar el piso en `requirements.txt` (`Django>=6.0.11,<6.1`). Luego correr la batería completa de pruebas. | Pendiente |
| S-04 | Pillow 12.3.0 con 42 avisos: desbordamientos y denegación de servicio al decodificar imágenes, corregidos en 13.0.0. Las imágenes del portafolio se suben desde el panel. | pip-audit (entorno instalado) | Media | Actualizar a Pillow 13.0.0 o posterior y fijar `Pillow>=13.0` en `requirements.txt`. | Pendiente |
| S-05 | WeasyPrint 69.0 con 2 avisos, uno de ellos una forma de saltarse `url_fetcher`; corregidos en 70.0. El PDF se arma con una plantilla propia y el logo embebido, sin recursos externos (`apps/quotations/pdf.py:223-244`). | pip-audit (entorno instalado) | Baja | Actualizar a WeasyPrint 70.0 o posterior (`weasyprint>=70.0`). | Pendiente |
| S-06 | Dependencias indirectas desactualizadas, con avisos ya corregidos: aiohttp, filelock, sqlparse, urllib3, anyio, certifi, setuptools, oauthlib, multidict, brotli, opentelemetry-api, langgraph-sdk y torch. | pip-audit (entorno instalado) | Baja | `pip install --upgrade` de esos paquetes en el entorno, y luego correr las pruebas. | Pendiente |
| S-07 | `sentence-transformers` está fijado en 5.5.1, con un aviso de ejecución de código por una falla lógica de un control de seguridad, corregido en 5.6.0. Aparece incluso auditando `requirements.txt`, porque la versión está fijada. | pip-audit (las dos auditorías) | Baja | Cambiar el pin a `sentence-transformers==5.6.0` (o posterior) y regenerar el índice del RAG si cambia el modelo. El modelo de embeddings tiene un nombre fijo y no lo elige el usuario. | Pendiente |
| S-08 | `chromadb` 1.5.9 con 4 avisos sin corrección publicada: ejecución de código antes de autenticarse y fallas de autorización en el servidor de ChromaDB. | pip-audit (las dos auditorías) | Baja | Ya existe una mitigación: ChromaDB se usa como almacén embebido en el mismo proceso (`chatbot_p8/src/vector_store.py`, `Chroma(persist_directory=…)`), sin servidor HTTP de ChromaDB expuesto. Propuesta: no levantar nunca el servidor de ChromaDB y actualizar cuando haya corrección. | Aceptado con justificación (el componente vulnerable no se usa); vigilar |
| S-09 | `orjson` (3.11.9 instalado) con avisos sin corrección publicada. Es una dependencia indirecta de las bibliotecas del modelo; la aplicación no la usa directamente. | pip-audit | Informativa | Actualizar cuando haya corrección. | Aceptado con justificación |
| S-10 | `requirements.txt` usa rangos abiertos (`>=`) y no hay un archivo de dependencias bloqueado. Lo instalado (146 avisos) no coincide con lo que resolvería una instalación nueva (9 avisos), y no queda registro exacto de qué versiones corren. | pip-audit (comparación de las dos auditorías) | Baja | Generar un archivo bloqueado con versiones exactas y hashes (por ejemplo con `pip-compile --generate-hashes`), instalar desde él y auditarlo en cada cambio. | Pendiente |
| S-11 | La prueba `EnlacesTests.test_limpiar` fallaba: el número de WhatsApp por defecto de la copia de trabajo (`config/settings/base.py:423`) no coincidía con el que esperaban la prueba (`apps/chatbot/test_seguridad.py:179-184`) y el camino c110. Si el número configurado no es el oficial, el chat mostraría y conservaría un número equivocado. | Pruebas propias | Baja | Número oficial confirmado: +57 312 219 8088, el de `WHATSAPP_NUMBER`. La prueba y el camino c110 se alinearon con ese número y la prueba pasa. Queda pendiente actualizar `WHATSAPP_NUMBER` en el archivo de entorno de producción, que todavía tiene el número anterior y, si se usa, reemplaza el valor por defecto. | Corregido |
| S-12 | La cookie `csrftoken` no tiene `HttpOnly`. | Recorrido dinámico | Informativa | Opcional: `CSRF_COOKIE_HTTPONLY = True`. El widget toma el token de `data-csrf` y no de la cookie (`docs/seguridad_chatbot.md` §3), así que no debería afectarlo; verificarlo con las pruebas de la encuesta. | Aceptado con justificación: Django no considera este atributo una protección real, porque el token ya está en las páginas |
| S-13 | El encabezado `Server` revela el software del servidor. En operación, Waitress envía `Server: waitress`. | Recorrido dinámico | Informativa | Arrancar Waitress con `--ident=` vacío (o un texto neutro) en los guiones de arranque. | Pendiente |
| S-14 | Los endpoints JSON del chat están exentos de CSRF. | Pruebas propias (`ExencionCSRFTests`); recorrido dinámico | Informativa | Ya existen controles: es una decisión documentada (`docs/seguridad_chatbot.md` §3), compensada porque solo se acepta `application/json` (415 para cualquier otro tipo). Eso obliga a una verificación previa entre orígenes que un formulario de otro sitio no puede hacer. También hay límites de uso y tamaño máximo (413). Los endpoints no usan la sesión del panel. | Aceptado con justificación |
| S-15 | Hay 4 bloques `try/except/pass` (Bandit B110) en `conocimiento.py:449`, `costo_visita.py:86`, `guarda_red.py:95` y `probar_conocimiento.py:280`. Ocultan errores. | Bandit | Baja | Son degradaciones a propósito, a un texto o valor de respaldo. Propuesta: registrar el error con `logger.debug` en lugar de `pass`, para no perder el diagnóstico. | Aceptado con justificación |
| S-16 | Consultas de geocodificación con `urllib.request.urlopen` (Bandit B310). | Bandit | Informativa | La URL es una constante `https://nominatim.openstreetmap.org/reverse` (`geocodificador.py:42`), con parámetros codificados (`urlencode`), tiempo límite y una petición por segundo. Solo se activa con `GEOCODER_CONTACTO`. | Aceptado con justificación |

## 4. Falsos positivos descartados

| Resultado | Ubicación | Por qué se descarta |
|---|---|---|
| B324: uso de SHA-1 (severidad alta) | `apps/chatbot/engine/ficha_historial.py:95`, `apps/chatbot/limites.py:126` | SHA-1 se usa como huella corta para comparar valores (detectar datos cambiados y mensajes repetidos en la caché). No firma, no guarda contraseñas y no protege integridad frente a un atacante. Si se quiere silenciar el aviso, basta con `hashlib.sha1(…, usedforsecurity=False)`. |
| B703 / B308: `mark_safe` (3 casos) | `apps/core/graficos_svg.py:109`, `:139` | El HTML de los gráficos se arma con la función `_e` (escape), que se aplica a cada texto variable (`graficos_svg.py:37`) antes de marcarlo como seguro. Las clases CSS son constantes del código. |
| B703 / B308: `mark_safe` | `apps/portal/articulos.py:146` | El Markdown se convierte con `MarkdownIt("commonmark", {"html": False})` (`articulos.py:51`). El HTML crudo del contenido se escapa, y el contenido son artículos del repositorio, no textos de usuarios. |
| B105: contraseña escrita en el código | `config/settings/piloto.py:15` | Es una cadena **vacía** (`EMAIL_HOST_USER = ''`): se borran las credenciales de correo en el piloto a propósito. |
| B104: enlace a todas las interfaces | `apps/core/guarda_red.py:35` | `"0.0.0.0"` está en la lista de direcciones que la guarda de red de las **pruebas** trata como locales. No abre ningún puerto. |
| B311: generador aleatorio no criptográfico | `apps/admin_panel/management/commands/generar_datos_demo_panel.py:87` | `random.Random(semilla)` genera datos de demostración reproducibles. No produce secretos. |
| B404 / B603: uso de `subprocess` | `apps/chatbot/management/commands/probar_conocimiento.py:43`, `:737` | Es un comando de medición interno. Lanza `sys.executable manage.py probar_conocimiento --hijo` con argumentos armados por el propio programa (rutas temporales), sin shell y sin entrada del usuario. |
| Avisos de Django sobre GeoDjango/GDAL, caché por vista y `truncatechars_html` | pip-audit | Son componentes que la plataforma no usa (sección 2.3). Igual quedan cubiertos por la actualización propuesta en S-03. |
| Anónimos reciben 302 y no 403 en el panel | Recorrido dinámico | No es una falla: la redirección al inicio de sesión es el comportamiento diseñado y probado (`test_anonimo_va_al_login`), y no entrega contenido. El 403 aparece cuando hay sesión con un rol sin permiso, como debe ser. |

## 5. Controles que ya tiene la plataforma

Tomado de `docs/seguridad_chatbot.md` y confirmado en esta revisión.

**Interruptores por variable de entorno** (`SEGURIDAD_FILTRO_INYECCION`, `SEGURIDAD_LIMITES`, `SEGURIDAD_ENLACES`, `SEGURIDAD_ENCABEZADOS`):
- Están encendidos por defecto.
- Cada medida se apaga con `0` sin tocar código, si diera falsos positivos en operación.

**Inyección de instrucciones:**
- **Detector por reglas** (expresiones regulares sobre el texto normalizado). Un mensaje con patrón de inyección no va al modelo: si trae un dato útil lo procesan las reglas; si no, hay una respuesta fija sin cambiar el estado de la conversación.
- **Mensaje como dato:** el mensaje del cliente va delimitado (`<<< … >>>`) y marcado como dato en el prompt, sin etiquetas de rol.
- **Validador de salida:** rechaza las respuestas que filtran las instrucciones o los campos internos.
- **Cobertura:** 28 frases maliciosas y 29 normales, sin cruces.

**Abuso y denegación de servicio:**

| Límite | Valor |
|---|---|
| Largo de mensaje | 600 caracteres |
| Mensajes por conversación | 120 |
| Mensajes por minuto, por conversación | 20 |
| Mensajes por minuto, por IP | 150 |
| Conversaciones nuevas por hora, por IP | 60 |
| Mensajes idénticos en un minuto | más de 5 no se procesan |
| Cuerpo de la petición | 16 KB, solo `application/json` (413 y 415) |

- Al pasar un límite, la respuesta es un 429 con texto amable.
- La IP real se toma de `Cf-Connecting-Ip` solo si la petición llega del túnel local.

**Spam de solicitudes:** como máximo 3 solicitudes por día con el mismo celular o correo, y 5 por IP (40 en el piloto).

**XSS:**
- El widget pinta el mensaje del cliente con `textContent`.
- Las respuestas pasan por `marked` y luego por `DOMPurify.sanitize`.
- Las plantillas escapan por defecto.
- Las consultas usan el ORM con parámetros.

**Filtración de datos:**
- Los datos personales salen enmascarados hacia el proveedor del modelo.
- Las respuestas del modelo solo conservan enlaces internos y el WhatsApp oficial.
- Los errores no devuelven trazas, y `DEBUG` está apagado en producción y en el piloto.
- El registro de producción enmascara celulares y correos.

**Panel:**
- **Bloqueo:** 15 minutos tras 5 intentos fallidos, por usuario e IP; también en el admin de Django.
- **Roles:** matriz de permisos por vista; lo que no está en la matriz es solo del administrador. Los 403 quedan en la auditoría.
- **Sesión:** vence a los 30 minutos sin actividad.
- **Documentación OpenAPI:** solo para usuarios del panel con sesión.

**Encabezados HTTP:**
- `X-Content-Type-Options: nosniff`;
- `Referrer-Policy: strict-origin-when-cross-origin`;
- `Permissions-Policy` restrictiva;
- `X-Frame-Options: DENY`;
- en producción, HTTPS obligatorio, HSTS de una hora y cookies `Secure`.

**Pendiente según el propio documento:** la política de seguridad de contenido (CSP), registrada aquí como S-01.

**CSRF:** activo en todo el sitio y en la encuesta. Los dos endpoints JSON del chat están exentos por diseño, con las compensaciones descritas en S-14.

## 6. Conclusión

- **Ningún hallazgo de severidad alta.**
- **Los riesgos medios** son la ausencia de CSP (S-01) y las versiones instaladas de Django y Pillow con avisos ya corregidos (S-03 y S-04). Los tres se resuelven con configuración y actualización de dependencias, sin cambios de diseño.
- **Controles verificados de forma dinámica:** los controles específicos del chatbot (límites, tipo y tamaño del cuerpo, inyección, enlaces) y los del panel (roles, CSRF y bloqueo de cuenta) se comportaron como dice su documentación.
- **Pruebas propias:** las 112 pasan. La falla de la ejecución anterior se debía a una diferencia entre la prueba y la configuración del número de WhatsApp, no a una falla del control. Se corrigió alineando la prueba con el número oficial (S-11).
