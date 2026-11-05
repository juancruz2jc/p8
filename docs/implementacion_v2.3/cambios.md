# Implementación de controles de seguridad, legales y de integridad (insumo para el SRS v2.3)

**Fecha:** 28 de octubre de 2026
**Base:** pendientes de `docs/auditoria_srs_v2.2/informe.md` (secciones 2, 4 y 5).
**Alcance:** Fases 1 a 5 y fase opcional A (retiro del rol Trabajador). La fase opcional B (bloqueo por intentos fallidos) no se implementó.
**Restricciones respetadas:** no se cambió el contrato JSON del chatbot (`{reply, session_id, mode, options, selector}`) ni se quitó `@csrf_exempt` de sus endpoints; los cambios de seguridad de producción están solo en `config/settings/production.py`; no se instalaron dependencias.

**Cómo se corren las pruebas.** Los tests con base de datos (`TestCase`) se corren con `python manage.py test`. Los del chatbot escritos al estilo pytest (clases sin `TestCase`: `test_volver_arbol.py`, `test_reintentos.py`, `test_routing_normalizacion.py`, `test_tema_sesion.py`) solo los recoge `pytest`. `pytest` sin `pytest-django` no crea base de datos de prueba, por eso los `TestCase` se corren con `manage.py test`.

## Resumen

| Fase | Requisito / historia | Cambio | Migración | Tests nuevos |
|---|---|---|---|---|
| 1 | US-CB-07, RNF-SEG-08 | Autorización de tratamiento de datos en el chatbot antes de pedir el primer dato personal | `portal/0013` | 11 |
| 2 | US-APU-17 | «Volver a borrador» rechazado en el servidor si la cotización está Aprobada o Enviada | — | 3 |
| 3 | US-AUTH-02 | Expiración de la sesión del panel por inactividad y aviso en el login | — | 5 |
| 4 | RNF-SEG-01, RNF-SEG-06, RNF-CF-04 | `SECRET_KEY` obligatoria, HTTPS + HSTS, `LOGGING`, documentación OpenAPI restringida | — | 3 |
| 5 | (detalle de cotizaciones) | Mensaje de error del reenvío según el estado real | — | 2 |
| A | Sección 3.2.6 (introducción del módulo 6), roles del panel | Retiro del rol Trabajador: el panel queda solo para el Administrador Principal | `admin_panel/0002` (datos) | 2 nuevos + 5 reescritos |

Resultado final: ver la sección «Resultado de la regresión completa».

---

## Fase 1. Autorización de tratamiento de datos (Ley 1581 de 2012)

**Cubre:** US-CB-07 (criterio de autorización, retirado en la v2.2 como D2) y RNF-SEG-08.

### Qué se cambió
- Nuevo paso del árbol `autorizacion_datos`, entre «Ir a la cotización» y la primera pregunta de la Fase 3 (municipio). Va antes de cualquier dato personal (dirección, nombre, celular, correo).
- El mensaje muestra el resumen de servicios, informa la finalidad («contactarte, gestionar tu solicitud y agendar la visita técnica») y enlaza la Política de privacidad (`url name` `privacy_policy`). Botones: **Acepto**, **No acepto** y **← Volver**. También se aceptan las respuestas escritas «acepto», «sí, acepto», «autorizo», «no acepto» y «no autorizo».
- **Acepto:** guarda la fecha y hora (UTC) y continúa con la Fase 3. La fecha viaja en la ficha y se guarda en la solicitud.
- **No acepto:** explica que sin autorización no se puede registrar la solicitud, enlaza WhatsApp y pasa al asesor (modo IA) sin perder el punto del árbol. No se crea la solicitud ni se guarda ningún dato personal. El botón «Quiero cotizar» vuelve a mostrar la autorización.
- **Volver:** desde la autorización regresa a «¿agregar otro servicio o ir a la cotización?». Desde la primera pregunta de la Fase 3 regresa a la autorización y borra la fecha registrada, de modo que se vuelve a pedir el consentimiento.
- El motor de reglas sigue sin depender de Django: los enlaces se le inyectan desde `router.py`, igual que la agenda.

### Evidencia
| Archivo:línea | Qué |
|---|---|
| `apps/chatbot/engine/rules/conversation_manager.py:223` | Constantes del paso (`SENTINEL_ACEPTO_DATOS`, `SENTINEL_NO_ACEPTO_DATOS`, frases escritas) |
| `apps/chatbot/engine/rules/conversation_manager.py:359` | `ConversationManager.__init__` recibe `url_politica` y `url_whatsapp` |
| `apps/chatbot/engine/rules/conversation_manager.py:1228` | «Ir a la cotización» lleva al paso de autorización (con el resumen) |
| `apps/chatbot/engine/rules/conversation_manager.py:1242` | Texto del aviso con finalidad y enlace a la política |
| `apps/chatbot/engine/rules/conversation_manager.py:1259` | `_avanzar_arbol_autorizacion`: Acepto / No acepto |
| `apps/chatbot/engine/rules/conversation_manager.py:620`, `:854` | Reconstrucción del menú y despacho del paso |
| `apps/chatbot/engine/rules/conversation_manager.py:1691` | `autorizacion_datos_fecha` en la ficha del proyecto |
| `apps/chatbot/engine/router.py:53-54` | Inyección de `reverse_lazy("privacy_policy")` y del enlace `wa.me` |
| `apps/portal/models.py:136` | Campo `ProjectInquiry.autorizacion_datos_fecha` (DateTimeField, nullable) |
| `apps/chatbot/views.py:104` | La solicitud se crea con la fecha de autorización |

### Migración
`apps/portal/migrations/0013_projectinquiry_autorizacion_datos_fecha.py`. Las solicitudes anteriores quedan con el campo vacío.

### Tests
- **Nuevos (DB):** `apps/chatbot/test_autorizacion_datos.py`
  - `:46` `test_aceptar_crea_la_solicitud_con_fecha_de_autorizacion`
  - `:54` `test_rechazar_no_crea_la_solicitud_ni_guarda_datos`
- **Nuevos (pytest):** `apps/chatbot/test_volver_arbol.py:433`, clase `TestAutorizacionDatos`. Son 7 funciones que suman 9 casos con la parametrización: aviso con enlace, Acepto, No acepto, reanudación, respuestas escritas, Volver desde la autorización y Volver desde la Fase 3.
- **Ajustados:** los tests existentes que pasaban por «Ir a la cotización» ahora incluyen «Acepto». Están en `tests.py`, `test_volver_arbol.py`, `test_reintentos.py`, `test_routing_normalizacion.py` y `test_appointment_integration.py`.

### Botium (no se ejecutó)
- `tests_botium/generate_convos.py`
  - `:81` `PREGUNTA_AUTORIZACION`: todo flujo proyectado incluye el paso «Acepto».
  - `:1310` `generar_autorizacion_datos`: dos convos nuevas.
- Se regeneraron los archivos: 44 convos ahora incluyen el paso «Acepto», y hay dos nuevas.
  - **TC110** `autorizacion_datos_no_acepto`
  - **TC111** `autorizacion_datos_volver`
- Ningún TC existente cambió de número.
- **Correcciones del generador:**
  - `:383` `_idx_mas_info`: TC36 y TC37 ubicaban turnos por índice fijo, que el paso nuevo desplazaba.
  - `:951` `PREGUNTA_AREA_M2`: TC91, TC92 y TC93 esperaban la palabra «área», que ya no aparece en la pregunta del área. Este fallo existía antes de esta entrega.
- **Verificación sin Botium:** se reprodujeron contra el router las 46 convos que pasan por la autorización. Las 46 coinciden.
- **Pendiente fuera de alcance:** TC06 y TC07 están escritas a mano, no las genera el script y ya estaban desactualizadas antes de esta entrega (no incluyen «más información» ni la dirección).

---

## Fase 2. Integridad del APU

**Cubre:** US-APU-17.

### Qué se cambió
`APUVolverBorradorView` consulta la cotización del APU. Si está **Aprobada** o **Enviada**, responde **403** sin cambiar el estado: el PDF que tiene el cliente quedaría con otro total. Antes, la regla solo existía en la plantilla, que ocultaba el botón (`templates/apu/apu_build.html:19`), y un POST directo reabría el APU. Sin cotización o con la cotización Rechazada, el APU se reabre igual que antes.

### Evidencia
- `apps/apu/views.py:379`: `APUVolverBorradorView`, con la validación en `:387`.

### Migraciones
Ninguna.

### Tests
`apps/apu/tests.py:672`, clase `VolverABorradorTests`:
- `test_cotizacion_enviada_no_se_reabre`: un POST directo responde 403 y el APU sigue completo.
- `test_cotizacion_aprobada_no_se_reabre`
- `test_sin_cotizacion_o_rechazada_si_se_reabre`

---

## Fase 3. Sesión del panel administrativo

**Cubre:** US-AUTH-02 (retirada en la v2.2; se puede restaurar).

### Qué se cambió
- `SESSION_COOKIE_AGE` se lee de `DJANGO_SESSION_COOKIE_AGE` (por defecto 1800 s = 30 min). `SESSION_SAVE_EVERY_REQUEST = True` renueva el vencimiento en cada request, así que el límite cuenta desde la última actividad.
- Está en `base.py` y no en `production.py` porque es una regla funcional que también debe verse en el entorno de desarrollo. También aplica al admin nativo de Django (`/admin/`).
- **Impacto en el chatbot: ninguno.** El chatbot no usa la sesión de Django: identifica la conversación con su propio `session_id` (UUID en el cuerpo del JSON, `ChatSession`). Un test lo verifica.
- Al llegar al login redirigido desde una página protegida (`?next=`), se muestra: «Inicia sesión para continuar. Si estabas trabajando, tu sesión pudo expirar por inactividad.» Con credenciales incorrectas se muestra solo el error de credenciales.
- `.env.example` documenta `DJANGO_SESSION_COOKIE_AGE`.

### Evidencia
| Archivo:línea | Qué |
|---|---|
| `config/settings/base.py:32-33` | `SESSION_COOKIE_AGE` y `SESSION_SAVE_EVERY_REQUEST` |
| `apps/admin_panel/views.py:30` | `aviso_sesion` en `PanelLoginView` |
| `templates/admin_panel/login.html:21` | Mensaje en el login |

### Migraciones
Ninguna.

### Tests
`apps/admin_panel/tests.py` (archivo nuevo):
- `:35` `test_sesion_inactiva_mas_alla_del_limite_redirige_al_login_con_aviso`
- `:29` `test_cada_request_renueva_el_vencimiento`
- `:25` `test_limite_por_defecto_de_30_minutos`
- `:42` `test_login_directo_no_muestra_el_aviso`
- `:49` `test_el_chatbot_no_crea_sesion_de_django`

### Riesgo conocido (sin cambios)
Si la sesión vence durante una acción HTMX del panel, la redirección 302 inserta la página de login dentro del fragmento. Al recargar, el usuario llega al login con el aviso.

---

## Fase 4. Configuración de producción

**Cubre:** RNF-SEG-01 (HTTPS y HSTS, retirado en la v2.2; se puede restaurar), RNF-SEG-06 (credenciales) y RNF-CF-04 (registro de errores).

### Qué se cambió (`config/settings/production.py`)
| Línea | Cambio |
|---|---|
| `:10-12` | `SECRET_KEY` obligatoria desde `DJANGO_SECRET_KEY`. Si falta o está vacía, se lanza `ImproperlyConfigured`. El valor por defecto de `base.py` queda solo para desarrollo. |
| `:33-37` | `SECURE_SSL_REDIRECT = True`, `SECURE_PROXY_SSL_HEADER`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`. `SECURE_HSTS_SECONDS` se lee de `DJANGO_SECURE_HSTS_SECONDS` (por defecto 3600). |
| `:42` | `LOGGING`: handler de consola para `django` y `django.request` (ERROR) y para los loggers de la aplicación (`apps.*`, WARNING). |
| `:65-66` | OpenAPI (`/api/schema/`, `/api/docs/swagger/`, `/api/docs/redoc/`) solo para usuarios del panel con sesión iniciada: `SERVE_PERMISSIONS` con `EsUsuarioDelPanel`. `SERVE_AUTHENTICATION` queda solo por sesión, porque los valores por defecto de DRF también aceptarían Basic Auth y permitirían probar contraseñas sin pasar por el login del panel ni quedar en `RegistroAcceso`. |

- `apps/admin_panel/permissions.py`: clase `EsUsuarioDelPanel`, con el mismo criterio que `RoleRequiredMixin`.
- En desarrollo, la documentación OpenAPI sigue abierta.

### `check --deploy`
El comando literal (`manage.py check --deploy --settings=config.settings.production`) no corre en `Web_p8/venv`. `psycopg2-binary` está en `requirements.txt` pero no instalado, y Django lo necesita para cargar los modelos. Se ejecutó el mismo chequeo cargando `production.py` sin cambios y reemplazando solo la base de datos por SQLite en memoria, con `DJANGO_SECRET_KEY` aleatoria y `DJANGO_ALLOWED_HOSTS=p8.example.com`. Quedan 2 advertencias:

- `security.W005`: `SECURE_HSTS_INCLUDE_SUBDOMAINS` no está activo.
- `security.W021`: `SECURE_HSTS_PRELOAD` no está activo.

Ambas son esperadas mientras HSTS sea corto (1 h). Se activan junto con un HSTS largo cuando se confirme el dominio definitivo. No hay otras advertencias.

### Migraciones
Ninguna.

### Tests
`apps/admin_panel/tests.py`:
- `:68` `test_solo_usuarios_del_panel`: la clase de permiso rechaza al usuario anónimo y al usuario sin rol, y deja pasar al Administrador Principal.
- `:114` `test_sin_secret_key_no_arranca`: en un proceso aparte con la configuración de producción.
- `:120` `test_https_logging_y_documentacion_restringida`, también en un proceso aparte. Verifica:
  - redirección HTTP→HTTPS (301)
  - cookies seguras y HSTS de 3600
  - los tres loggers configurados
  - 403 anónimo en el esquema y en Swagger

drf-spectacular lee `SERVE_PERMISSIONS` al importar sus vistas, por eso estos tests corren en un proceso aparte y no con `override_settings`.

---

## Fase 5. Detalle de cotizaciones: mensaje del reenvío

### Qué se cambió
Cuando falla el envío del correo, el mensaje depende del estado real de la cotización. Si ya estaba **Enviada** (reenvío), dice «La cotización ya estaba enviada al cliente, pero el reenvío del correo falló: …». Si se acaba de aprobar, se mantiene «quedó aprobada…».

### Evidencia
- `apps/quotations/views.py:273-274`

### Migraciones
Ninguna.

### Tests
`apps/quotations/tests.py`:
- `:197` `test_fallo_al_reenviar_una_enviada_no_dice_que_quedo_aprobada`
- `:213` `test_fallo_de_aprobar_y_enviar_dice_que_quedo_aprobada`

---

## Fase opcional A. Retiro del rol Trabajador

**Cubre:** la afirmación de la sección 3.2.6 del SRS («el rol Trabajador se eliminó»), que la auditoría v2.2 marcó como «Distinto» porque el código conservaba el grupo y los permisos por rol (`roles.py:8-11`). Con este cambio, el código coincide con el SRS.

### Qué se cambió
- **Rol único.** `apps/admin_panel/roles.py` solo define `ADMIN_GROUP`. Se eliminaron `WORKER_GROUP`, `ALL_PANEL_GROUPS` e `is_admin_principal`, que quedaron sin uso.
- **Acceso al panel.** `RoleRequiredMixin.allowed_groups = (ADMIN_GROUP,)` (`apps/admin_panel/mixins.py:45`). Un usuario autenticado sin el rol recibe 403, como antes. Se eliminaron `can_write`, la clave `visible_to` de `NAV_ITEMS` y `_get_user_role`; `user_role` es siempre «Administrador Principal» (`:88`).
- **Vistas.** Se quitaron las restricciones por rol, que ahora coinciden con el acceso general:
  - Catálogo: `allowed_groups` de las filas editables, la importación CSV y la plantilla; también `'can_write': True` en los fragmentos.
  - Cotizaciones: `ADMIN_ONLY` de aprobar, reenviar y rechazar.
- **Flujos que cambian.**
  - Listado de APU: muestra todos los APU (`apps/apu/views.py:244`). Antes, el Trabajador solo veía los suyos.
  - «Enviar cotización» del APU (`apps/apu/views.py:357`) tiene dos caminos:
    - «Enviar sin revisar»: aprueba y envía.
    - «Revisar el PDF y enviar»: deja la cotización en «Pendiente de aprobación» y abre la vista previa.
  - Se eliminó el camino «Enviar a aprobación» del Trabajador.
- **Estado «Pendiente de aprobación».** Se conserva con un nuevo significado: «revisar el PDF antes de enviarlo». «Aprobar y enviar», «Volver a editar el APU» y «Rechazar con comentario» siguen disponibles. Rechazar ya no es «devolverle la cotización a quien la preparó», pero se conserva porque deja el motivo registrado (decisión para el SRS: mantenerlo o retirarlo).
- **Plantillas.** Se eliminaron las ramas `can_write` y los textos «Solo un Administrador Principal puede…» en 8 plantillas, conservando la rama que antes veía el administrador:
  - `catalog/catalog_page.html`
  - `catalog/parametros_costo_page.html`
  - `catalog/_categoria_row.html`
  - `catalog/_item_row.html`
  - `catalog/_parametro_row.html`
  - `apu/_enviar_cotizacion.html`
  - `quotations/quotation_detail.html`
  - `requests_mgmt/_flujo.html`

  Además, `apu/apu_list.html` dice siempre «Todos los APU del equipo».
- **Documentación OpenAPI (fase 4).** `EsUsuarioDelPanel` exige el grupo Administrador Principal (`apps/admin_panel/permissions.py:13`).

### Migraciones
- `apps/admin_panel/migrations/0002_retirar_rol_trabajador.py` (datos): borra el grupo Trabajador. Los usuarios que solo lo tenían pierden el acceso al panel, pero no se borran (en la base de desarrollo, `prueba_trabajador`). La reversa vuelve a crear el grupo vacío.
- `apps/admin_panel/migrations/0001_create_roles.py`: los nombres de los grupos quedaron fijos dentro de la migración (antes los importaba de `roles.py`), para que el historial no dependa del código actual. No cambia lo que hace.

### Tests
- **Nuevos:** `apps/admin_panel/tests.py:130`, `RolUnicoTests`:
  - `test_solo_existe_el_grupo_administrador_principal`
  - `test_usuario_sin_rol_recibe_403_en_el_panel`
- **Reescritos.** Los tests que verificaban restricciones del Trabajador ahora verifican el límite real, que es el usuario sin rol:
  - `apps/catalog/tests.py:166` `test_un_usuario_sin_rol_no_puede_importar`
  - `apps/quotations/tests.py:93` `test_usuario_sin_rol_no_puede_aprobar_ni_rechazar`
  - `apps/requests_mgmt/tests.py:339` `test_usuario_sin_rol_no_puede_enviar_la_cotizacion`
  - `apps/quotations/tests.py:71` `test_generar_cotizacion_queda_pendiente_de_revision`
- **Ajustados:** los tests que usaban a un Trabajador como usuario normal (agenda, APU, solicitudes, cotizaciones) ahora usan un Administrador Principal.

---

## Resultado de la regresión completa

| Runner | Alcance | Resultado |
|---|---|---|
| `python manage.py test --parallel 1` | Todo el proyecto (todas las apps) | **337 tests, OK** |
| `python -m pytest` | `apps/chatbot/test_volver_arbol.py`, `test_reintentos.py`, `test_routing_normalizacion.py`, `test_tema_sesion.py` | **128 passed** |

Tras las fases 1 a 5 (antes de la fase A) eran 335 tests OK. Punto de partida antes de esta entrega: 288 tests OK con `manage.py test` (chatbot, apu, quotations, requests_mgmt, auditoria, agenda, catalog). No hay migraciones pendientes (`makemigrations --check`: «No changes detected»).

---

## Observaciones fuera de alcance (no se modificaron)
1. `psycopg2-binary` figura en `requirements.txt` pero no está instalado en `Web_p8/venv`. Sin él, la configuración de producción no se puede cargar en esta máquina.
2. `STATICFILES_STORAGE` (`config/settings/base.py`) se retiró en Django 5.1 y el proyecto usa Django 6.0.6, así que hoy se ignora. El equivalente actual es `STORAGES["staticfiles"]`.
3. TC06 y TC07 de Botium están escritas a mano y desactualizadas respecto del árbol actual.
4. La fecha de autorización se guarda en la solicitud, pero no se muestra en el panel (decisión de esta entrega).
5. Antes de usar el panel con esta versión hay que aplicar las migraciones (`python manage.py migrate`): `portal/0013` (fase 1) y `admin_panel/0002` (fase A).
6. **Bloqueo tras intentos fallidos (RNF-SEG-07), no implementado por decisión.** Sigue retirado del SRS. Si se retoma, la opción propuesta es un formulario de login propio que cuente los intentos fallidos de los últimos 15 minutos en `RegistroAcceso` (ya guarda `username`, `exito`, `fecha` e `ip` con índices) y rechace el acceso tras 5. Son unas 30 líneas, sin dependencias nuevas, frente a `django-axes`, que agrega dependencia, middleware, backend y migraciones, y duplica lo que ya registra `RegistroAcceso`.

## Sugerencias para el SRS v2.3
- **US-CB-07:** restaurar el criterio de autorización previa, expresa e informada antes del primer dato personal, con «No acepto» sin registro de datos. RNF-SEG-08 pasa a implementado.
- **US-APU-17:** agregar como criterio la validación en el servidor de «volver a borrador» (403 con cotización Aprobada o Enviada).
- **US-AUTH-02:** restaurarla, con expiración por inactividad configurable (30 min por defecto) y aviso en el login.
- **RNF-SEG-01:** restaurarlo («en producción, redirección a HTTPS, cookies seguras y HSTS configurable»). La frase de 3.1.4 sobre HTTPS deja de ser parcial.
- **RNF-SEG-06:** «en producción, la clave secreta solo se lee de variables de entorno y la aplicación no arranca sin ella».
- **RNF-CF-04:** «en producción, los errores de Django y de la aplicación se registran en la salida estándar».
- **Documentación de la API:** puede mencionarse como restringida a usuarios del panel en producción.
- **Sección 3.2.6 y matriz de roles:** el panel tiene un único rol (Administrador Principal); el Trabajador se retiró también del código. Conviene describir «Pendiente de aprobación» como «revisión del PDF antes del envío» y decidir si «Rechazar con comentario» sigue siendo un requisito.
