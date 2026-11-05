# Auditoría de trazabilidad SRS v2.3 ↔ código

**Documento auditado:** `docs/SRS_p8_v2.3_IEEE.docx` (versión 2.3, 27 de octubre de 2026)
**Código auditado:** `Web_p8/` en su estado actual: rama `main`, último commit `d857cc5`, más los cambios sin commit, entre ellos la implementación documentada en `docs/implementacion_v2.3/cambios.md` (fases 1 a 5 y fase opcional A).
**Método:**
- Lectura estática de cada criterio contra el código.
- Ejecución de las pruebas:
  - `manage.py test`: 337 tests en OK.
  - `pytest` sobre los tests del chatbot sin base de datos: 128 en OK.
- Reproducción, contra el enrutador, de las 46 conversaciones de Botium que pasan por la autorización de datos. Botium no se ejecutó.
- `check --deploy` con la configuración de producción.
- Consulta de solo lectura del estado de las migraciones en `db.sqlite3`.

**Matriz completa:** `matriz_trazabilidad.csv`, con 213 criterios de 57 historias, 16 filas de RNF y 8 de secciones transversales. Las referencias `archivo:línea` de esta matriz corresponden al código actual. Las que cambiaron por la implementación se recalcularon contra la versión previa de cada archivo y se revisaron a mano.
**Esta versión reemplaza** a la auditoría v2.3 anterior, que se hizo antes de la implementación y concluyó que la v2.3 describía controles inexistentes.

---

## 0. Conclusión

**La v2.3 ya describe el código.** Los 6 criterios no implementados y los 2 parciales de la auditoría anterior están resueltos: autorización de datos, fecha de autorización, bloqueo de «volver a borrador», mensaje del reenvío y expiración de sesión. También lo están los 7 RNF que no se cumplían y las 3 afirmaciones transversales que dependían de ellos. Las referencias «Implementación v2.3, fase 1-5» del Apéndice A.4 ahora tienen respaldo en `docs/implementacion_v2.3/cambios.md`.

Quedan cuatro puntos, ninguno grave:
1. **El enlace de WhatsApp del «No acepto» no llega a p8 con la configuración actual** (US-CB-07 AC2). Se arregla configurando una variable de entorno.
2. **La introducción del módulo 6 se quedó atrás de la fase A:** dice que el código conserva el grupo Trabajador, y el código ya lo eliminó.
3. **RNF-SEG-09** no dice «en producción», y la restricción solo aplica ahí.
4. **El Apéndice A.4** no registra la fase A.

---

## 1. Resumen

| Módulo | Criterios | Implementado | Parcial | Distinto | No impl. | No verificable |
|---|---:|---:|---:|---:|---:|---:|
| Portal | 20 | 16 | 0 | 0 | 0 | 4 |
| Chatbot | 51 | 41 | **1** | 0 | 0 | 9 |
| Solicitudes y agenda | 51 | 51 | 0 | 0 | 0 | 0 |
| APU | 43 | 43 | 0 | 0 | 0 | 0 |
| Cotizaciones | 37 | 35 | 0 | 0 | 0 | 2 |
| Autenticación | 11 | 11 | 0 | 0 | 0 | 0 |
| **Total** | **213** | **197 (92 %)** | **1** | **0** | **0** | **15** |

| | v2.2 | v2.3 antes de implementar | v2.3 ahora |
|---|---:|---:|---:|
| Historias / criterios | 56 / 207 | 57 / 213 | 57 / 213 |
| Implementado | 192 (93 %) | 190 (89 %) | **197 (92 %)** |
| Parcial / No implementado | 0 / 0 | 2 / 6 | **1 / 0** |
| RNF no cumplidos (de los evaluables) | 5 parciales | 7 no impl., 2 parciales | **1 parcial (redacción)** |
| Afirmaciones transversales con diferencias | 2 | 6 | **2 (redacción)** |

**Por historia:**
- 46 implementadas.
- 10 que solo se verifican ejecutando: US-PP-01, US-PP-05, US-CB-01, US-CB-02, US-CB-04, US-CB-11, US-CB-13, US-CB-14, US-CO-01 y US-CO-05.
- 1 parcial: US-CB-07.

Los 15 criterios no verificables son los mismos de la v2.2: Lighthouse, navegadores, tiempos y comportamiento controlado por el prompt.

---

## 2. Criterios resueltos por la implementación

| Criterio | Antes | Ahora | Evidencia |
|---|---|---|---|
| **US-CB-07 AC1** (aviso, enlace y botones «Acepto» / «No acepto») | No implementado | Implementado | `conversation_manager.py:217-226, 1226-1234, 1242-1257`; `router.py:53-54`; tests `test_volver_arbol.py:433` |
| **US-CB-07 AC2** (rechazo de la autorización) | No implementado | **Parcial** | `conversation_manager.py:1272-1287`; `test_autorizacion_datos.py:54`. Ver la sección 3. |
| **US-GS-01 AC1** (fecha de autorización en la solicitud) | Parcial | Implementado | `apps/portal/models.py:136-141` (migración `portal/0013`); `apps/chatbot/views.py:104`; `test_autorizacion_datos.py:46` |
| **US-APU-17 AC5** (403 al volver a borrador con cotización Aprobada o Enviada) | No implementado | Implementado | `apps/apu/views.py:366-381`; `apps/apu/tests.py:672` |
| **US-CO-11 AC2** (mensaje según el estado real) | Parcial | Implementado | `apps/quotations/views.py:259-268`; `apps/quotations/tests.py:197, 213` |
| **US-AUTH-02 AC1-AC3** (expiración por inactividad) | No implementado | Implementado | `config/settings/base.py:32-33`; `apps/admin_panel/views.py:26-31`; `templates/admin_panel/login.html:21-25`; `apps/admin_panel/tests.py:29, 35` |

**Coherencia con el resto del flujo.** El paso de autorización va después de «Ir a la cotización» y antes de la primera pregunta de la Fase 3 (municipio), así que precede a cualquier dato personal. Los criterios vecinos siguen cumpliéndose:
- **US-CB-06 AC6:** el resumen de la estimación se muestra al pasar a la captura de datos, ahora junto con la solicitud de autorización.
- **US-CB-05 AC4:** «Volver» funciona en ambos sentidos. Desde la autorización regresa a «agregar servicio», y desde la primera pregunta de contacto regresa a la autorización y borra la fecha registrada.
- **Tabla III, paso 3:** el orden es el mismo que describe la tabla: estimación, autorización, ubicación y contacto.

**Fase A (retiro del rol Trabajador).** No cambia ningún criterio, porque desde la v2.0 el SRS describe un único usuario interno. Sí hace más fieles a US-AUTH-01 AC4 y US-CO-06 AC5: el panel ya no distingue permisos por rol, y un usuario sin el grupo Administrador Principal recibe 403.

---

## 3. Hallazgo de configuración: el WhatsApp del «No acepto»

| | |
|---|---|
| **Criterio** | US-CB-07 AC2: «…le ofrece el contacto por WhatsApp…» |
| **Qué pasa** | El mensaje enlaza `https://wa.me/<WHATSAPP_NUMBER>`, que se arma en `router.py:54` con `settings.WHATSAPP_NUMBER`. En `.env` ese valor es el de ejemplo (`+573000000000`), y el valor por defecto de `config/settings/base.py:125` también. El número real de p8 (`573152537286`) está fijo en `templates/components/footer.html:68` y en `templates/components/whatsapp_button.html:3`. |
| **Efecto** | Con la configuración actual, el cliente que rechaza la autorización recibe un enlace de WhatsApp que no lleva a p8. El código cumple el criterio, pero la configuración no. |
| **Cómo cerrarlo** | Mínimo: `WHATSAPP_NUMBER=+573152537286` en `.env` y en las variables de entorno de producción. Recomendado: que el footer y el botón flotante usen también `whatsapp_url` (`apps/portal/context_processors.py:27`), para tener una sola fuente del número. |

Los tests no detectan este problema: comprueban que el enlace exista (`https://wa.me/`), no a qué número apunta.

---

## 4. Requisitos no funcionales y secciones transversales

| Elemento | Estado | Hallazgo |
|---|---|---|
| **RNF-SEG-01** (HTTPS, HSTS y cookies seguras) | Implementado | `production.py:33-37`. `check --deploy` deja solo `security.W005` y `security.W021` (subdominios y *preload* de HSTS), esperadas mientras HSTS sea de 1 h. |
| **RNF-SEG-06** (clave secreta obligatoria) | Implementado | `production.py:10-12`: sin `DJANGO_SECRET_KEY`, o con ella vacía, lanza `ImproperlyConfigured`. |
| **RNF-SEG-08** (autorización Ley 1581) | Implementado | Aviso con finalidad, enlace a la política, autorización expresa y fecha registrada. Ver la sección 3 por el enlace de WhatsApp. |
| **RNF-SEG-09** (OpenAPI solo para el panel) | Parcial (redacción) | En producción, `/api/schema/` y `/api/docs/` exigen sesión del Administrador Principal, sin Basic Auth (`production.py:63-67`, `permissions.py:6-13`). En desarrollo siguen abiertos, y el requisito no dice «en producción» (R-11). |
| **RNF-CF-04** (registro de errores en producción) | Implementado | `LOGGING` en `production.py:39-57`. |
| **RNF-PT-02** (despliegue en PaaS por variables de entorno) | Implementado | Toda la configuración sensible sale del entorno. No hay Procfile, pero el requisito, reescrito en la v2.3, ya no lo exige. |
| **3.1.4** («en producción … se aplica HSTS») | Implementado | Igual que RNF-SEG-01. |
| **Tabla III, paso 3** («autoriza el tratamiento de sus datos») | Implementado | `conversation_manager.py:1226-1291`. |
| **Tabla LXX, APU** («el servidor rechaza esa acción…») | Implementado | `apps/apu/views.py:366-381`. |
| **Introducción del módulo 6** («el código conserva un grupo técnico Trabajador sin usuarios asignados») | Distinto | La fase A eliminó el grupo (`apps/admin_panel/migrations/0002_retirar_rol_trabajador.py`) y la distinción de permisos por rol. Ahora el SRS se queda corto respecto del código (R-10). |
| **Apéndice A.4** (evidencia de la v2.3) | Parcial (redacción) | Las 11 filas «Implementación v2.3, fase 1-5» tienen respaldo. Falta la fila de la fase A, y la fila «Módulo 6 / Introducción» cita `roles.py:8-11`, que ya no existe así (R-12). |
| RNF-SEG-02, -03, -04, -05, IA-01, IA-02, CF-02, MN-03, pila y contrato JSON | Implementado | Sin cambios. El contrato `{reply, session_id, mode, options, selector}` y la exención CSRF de los dos endpoints del chatbot se mantienen (`apps/chatbot/views.py:44, 212`). |
| RNF-IA-03, IA-04, RD, CF-01, CF-03, US, MN-01, -02, -04 | No verificable | Requieren ejecución. `generate_convos.py` ya incluye el paso «Acepto» y los casos TC110 y TC111. |

---

## 5. Correcciones de redacción para una v2.4

| # | Ubicación | Problema | Propuesta |
|---|---|---|---|
| R-10 | Sección 3.2.6, introducción | Dice que el código conserva un grupo técnico Trabajador sin usuarios. La fase A lo eliminó. | «El rol Trabajador previsto en la versión 1.0 se retiró del alcance funcional y del código: el panel solo admite usuarios del grupo Administrador Principal.» |
| R-11 | RNF-SEG-09 | No dice que la restricción es de producción, como sí lo dicen RNF-SEG-01, -06 y CF-04. | «En producción, la documentación OpenAPI de la API solo es accesible para usuarios autenticados del panel.» |
| R-12 | Apéndice A.4, Tabla LXXIV | Falta la fase A, y la fila del módulo 6 cita evidencia obsoleta. | Agregar «Rol Trabajador / Retirado del código / Implementación v2.3, fase A». Cambiar la evidencia de la fila «Módulo 6 / Introducción» por `apps/admin_panel/migrations/0002_retirar_rol_trabajador.py`. |
| R-13 | Tabla I, fila 2.3 | Enumera los controles incorporados, pero no el retiro del grupo Trabajador del código. | Añadir «y retiro del rol Trabajador del código». |

Decisión pendiente, que viene de la fase A: con un único rol, **«Rechazar con un comentario»** (US-CO-06 AC1 y AC3) ya no sirve para devolver la cotización a otra persona, aunque sigue registrando el motivo. El código la conserva. Conviene que el SRS la mantenga de forma consciente o la retire.

---

## 6. Notas de entorno (no son defectos del código)

- **Migraciones pendientes en `db.sqlite3` local:** `portal/0013_projectinquiry_autorizacion_datos_fecha` y `admin_panel/0002_retirar_rol_trabajador`. Hasta correr `python manage.py migrate`, la base local conserva el grupo Trabajador (con el usuario `prueba_trabajador`) y no tiene la columna de la fecha de autorización.
- **`psycopg2-binary`** figura en `requirements.txt` pero no está instalado en `Web_p8/venv`. Por eso `check --deploy --settings=config.settings.production` no corre tal cual en esta máquina; se ejecutó con la configuración de producción y SQLite en memoria.
- **Tests:** usar `python manage.py test`. `pytest` sin `pytest-django` no crea base de datos de prueba; solo sirve para los tests del chatbot escritos sin `TestCase`.
- **Botium:** TC06 y TC07 están escritos a mano y desactualizados respecto del árbol actual (no incluyen «más información» ni la dirección).
- **Funcionalidad sin historia:** F-01 a F-35, sin cambios (ver `docs/auditoria_srs_v2/informe.md`).
