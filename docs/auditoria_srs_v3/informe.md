# Auditoría final de trazabilidad SRS ↔ código (versión 3)

**Documento auditado:** `docs/SRS_p8_v2.3_IEEE.docx` (versión 2.3, 27 de octubre de 2026), última versión del SRS.
**Código auditado:** `Web_p8/` al 28 de octubre de 2026. Rama `main`, último commit `d857cc5`, más los cambios sin commit, entre ellos la implementación documentada en `docs/implementacion_v2.3/cambios.md`. Todas las migraciones están aplicadas en `db.sqlite3`.
**Matriz completa:** `matriz_trazabilidad.csv`, con 213 criterios de 57 historias, 16 filas de RNF y 8 de secciones transversales. Cada fila trae estado, evidencia `archivo:línea` sobre el código actual y observación.
**Relación con las auditorías anteriores:** esta es la tercera auditoría completa de la serie (v2 → v2.1 → v2.2 → v2.3 → **v3**) y la de cierre. Reemplaza como referencia a `docs/auditoria_srs_v2.3/`, que reflejaba el mismo código antes de aplicar las migraciones.

**Escala:**
- **Implementado:** el código cumple el criterio tal como está escrito.
- **Parcial:** falta una parte.
- **Distinto:** existe, pero funciona diferente.
- **No implementado.**
- **No verificable estáticamente:** el criterio solo se comprueba ejecutando el sistema.

El estado de una historia es el peor de sus criterios.

---

## 1. Veredicto

**El SRS v2.3 y el código están alineados.** De los 213 criterios vigentes:
- 197 se cumplen tal como están escritos (92 %).
- 15 solo se pueden comprobar ejecutando el sistema (7 %).
- 1 se cumple en el código, pero no con la configuración actual (US-CB-07 AC2, por el número de WhatsApp).

No hay criterios «Distinto» ni «No implementado». Los controles de seguridad, legales y de integridad que la auditoría v2.2 dejó pendientes están implementados y probados.

Para cerrar el documento quedan **un ajuste de configuración y cuatro correcciones de redacción** (sección 5). Ninguno exige cambiar la lógica de la aplicación.

---

## 2. Evolución de la trazabilidad

| Auditoría | SRS | Criterios | Implementado | Parcial | Distinto | No impl. | No verificable |
|---|---|---:|---:|---:|---:|---:|---:|
| v2 | 2.0 | 224 | 112 (50 %) | 46 | 32 | 20 | 14 |
| v2.1 | 2.1 | 207 (+42 diferidos) | 188 (91 %) | 4 | 0 | 0 | 15 |
| v2.2 | 2.2 | 207 | 192 (93 %) | 0 | 0 | 0 | 15 |
| v2.3 (antes de implementar) | 2.3 | 213 | 190 (89 %) | 2 | 0 | 6 | 15 |
| **v3 (final)** | **2.3** | **213** | **197 (92 %)** | **1** | **0** | **0** | **15** |

Las versiones 2.1 y 2.2 alcanzaron al código ajustando el documento: reescribieron criterios y retiraron los que no estaban implementados, entre ellos la expiración de sesión, HTTPS con HSTS y la autorización de datos. La v2.3 tomó el camino contrario: restauró esos requisitos y el código se implementó para cumplirlos. Por eso el porcentaje final es menor que el de la v2.2, pero el alcance es mayor: 6 criterios y 7 RNF más.

---

## 3. Resumen por módulo

| Módulo | Criterios | Implementado | Parcial | No verificable |
|---|---:|---:|---:|---:|
| Portal público | 20 | 16 | 0 | 4 |
| Chatbot | 51 | 41 | 1 | 9 |
| Solicitudes y agenda | 51 | 51 | 0 | 0 |
| APU | 43 | 43 | 0 | 0 |
| Cotizaciones | 37 | 35 | 0 | 2 |
| Autenticación | 11 | 11 | 0 | 0 |
| **Total** | **213** | **197** | **1** | **15** |

**Por historia (57):**
- **46 implementadas.**
- **10 que solo se verifican ejecutando:** US-PP-01, US-PP-05, US-CB-01, US-CB-02, US-CB-04, US-CB-11, US-CB-13, US-CB-14, US-CO-01 y US-CO-05. Tienen el resto de sus criterios implementados.
- **1 parcial:** US-CB-07.

**Criterios no verificables (15):**

| Tipo de comprobación | Criterios |
|---|---|
| Rendimiento con Lighthouse | US-PP-01 AC3 |
| Diseño adaptable en navegadores y dispositivos | US-PP-05 AC1, AC3, AC4 |
| Respuesta del chatbot y comprensión del lenguaje | US-CB-01 AC3; US-CB-02 AC1-AC3 |
| Comportamiento controlado por el prompt del asesor | US-CB-04 AC3-AC4; US-CB-14 AC4 |
| Calidad del texto (subjetivos) | US-CB-11 AC3; US-CB-13 AC3 |
| Tiempo de generación y visualización del PDF | US-CO-01 AC2; US-CO-05 AC3 |

Se cierran con evidencia de ejecución: los reportes de Lighthouse, Botium y RAGAS.

---

## 4. Controles implementados para la v2.3

Detalle completo en `docs/implementacion_v2.3/cambios.md`.

| Requisito | Qué hace el sistema | Evidencia principal | Pruebas |
|---|---|---|---|
| US-CB-07 AC1, RNF-SEG-08, Tabla III | Antes del primer dato personal, el chatbot informa la finalidad, enlaza la Política de privacidad y pide «Acepto» / «No acepto». «Volver» funciona en ambos sentidos. | `conversation_manager.py:217-226, 1226-1291`; `router.py:53-54` | `test_volver_arbol.py:433` (9 casos) |
| US-CB-07 AC2 | «No acepto» no crea la solicitud ni guarda datos, ofrece WhatsApp y el asesor, y permite retomar con «Quiero cotizar». | `conversation_manager.py:1272-1287` | `test_autorizacion_datos.py:54` |
| US-GS-01 AC1 | La solicitud guarda la fecha de autorización. | `apps/portal/models.py:136-141` (migración `portal/0013`); `apps/chatbot/views.py:104` | `test_autorizacion_datos.py:46` |
| US-APU-17 AC5, Tabla LXX | «Volver a borrador» responde 403 si la cotización está Aprobada o Enviada. | `apps/apu/views.py:366-381` | `apps/apu/tests.py:672` |
| US-CO-11 AC2 | El error del reenvío dice «ya estaba enviada» o «quedó aprobada», según el estado real. | `apps/quotations/views.py:259-268` | `apps/quotations/tests.py:197, 213` |
| US-AUTH-02 AC1-AC3 | La sesión del panel expira tras 30 minutos de inactividad (configurable), cada acción reinicia el contador y el login avisa de la expiración. | `config/settings/base.py:32-33`; `admin_panel/views.py:26-31`; `login.html:21-25` | `admin_panel/tests.py:29, 35` |
| RNF-SEG-01, 3.1.4 | En producción: redirección a HTTPS, HSTS configurable y cookies seguras. | `production.py:33-37` | `admin_panel/tests.py:120` |
| RNF-SEG-06 | En producción no arranca sin `DJANGO_SECRET_KEY`. | `production.py:10-12` | `admin_panel/tests.py:114` |
| RNF-SEG-09 | En producción, la documentación OpenAPI exige sesión del Administrador Principal, sin Basic Auth. | `production.py:63-67`; `admin_panel/permissions.py:6-13` | `admin_panel/tests.py:68, 120` |
| RNF-CF-04 | En producción, los errores de Django y de la aplicación se registran en consola. | `production.py:39-57` | `admin_panel/tests.py:120` |
| Módulo 6 (rol único) | El rol Trabajador se retiró del código: no hay grupo ni distinción de permisos, y un usuario sin rol recibe 403. | `admin_panel/roles.py:10`; migración `admin_panel/0002`; `mixins.py:31-56` | `admin_panel/tests.py:130` y 3 tests reescritos |

---

## 5. Pendientes para cerrar el documento

### 5.1 Configuración: el WhatsApp del «No acepto» (US-CB-07 AC2, Parcial)

- **Qué pasa:** el mensaje de rechazo enlaza `https://wa.me/<WHATSAPP_NUMBER>` (`router.py:54`). En `.env` ese valor es el de ejemplo (`+573000000000`), y el valor por defecto de `config/settings/base.py:125` también. El número real de p8 (`573152537286`) está fijo en `templates/components/footer.html:68` y `templates/components/whatsapp_button.html:3`.
- **Efecto:** con la configuración actual, el cliente que rechaza la autorización recibe un enlace que no lleva a p8. Los tests no lo detectan, porque comprueban que el enlace exista y no a qué número apunta.
- **Corrección mínima:** `WHATSAPP_NUMBER=+573152537286` en `.env` y en las variables de producción. Con eso, el criterio pasa a Implementado.
- **Recomendada:** que el footer y el botón flotante usen también `whatsapp_url` (`apps/portal/context_processors.py:27`), para que el número tenga una sola fuente.

### 5.2 Redacción del SRS (para una v2.4)

| # | Ubicación | Estado | Problema | Propuesta |
|---|---|---|---|---|
| R-10 | Sección 3.2.6, introducción | Distinto | Dice que «el código conserva un grupo técnico Trabajador sin usuarios asignados». El código ya no lo conserva. | «El rol Trabajador previsto en la versión 1.0 se retiró del alcance funcional y del código: el panel solo admite usuarios del grupo Administrador Principal.» |
| R-11 | RNF-SEG-09 | Parcial | La restricción solo aplica en producción (en desarrollo la documentación sigue abierta), y el requisito no lo dice, a diferencia de RNF-SEG-01, -06 y CF-04. | «En producción, la documentación OpenAPI de la API solo es accesible para usuarios autenticados del panel.» |
| R-12 | Apéndice A.4, Tabla LXXIV | Parcial | No registra el retiro del rol Trabajador del código, y la fila «Módulo 6 / Introducción» cita `roles.py:8-11`, que ya no existe así. Las 11 filas «Implementación v2.3, fase 1-5» sí tienen respaldo en `cambios.md`. | Agregar «Rol Trabajador / Retirado del código / Implementación v2.3, fase A». Cambiar la evidencia de la fila del módulo 6 por `apps/admin_panel/migrations/0002_retirar_rol_trabajador.py`. |
| R-13 | Tabla I, fila 2.3 | — | Enumera los controles incorporados, pero no el retiro del rol del código. | Añadir «y retiro del rol Trabajador del código». |

### 5.3 Decisión de alcance

Con un único rol, **«Rechazar con un comentario»** (US-CO-06 AC1 y AC3) ya no devuelve la cotización a otra persona, aunque sigue registrando el motivo y conservando el número al regenerarla. El código la mantiene y cumple ambos criterios. Conviene que el SRS la conserve de forma explícita o la retire, para que el jurado no la lea como un resto del rol eliminado.

---

## 6. Requisitos no funcionales y secciones transversales

| Elemento | Estado | Observación |
|---|---|---|
| RNF-SEG-01, -02, -03, -04, -05, -06, -08 | Implementado | RNF-SEG-03 exceptúa de forma explícita los dos endpoints JSON del chatbot (`apps/chatbot/views.py:44, 212`), que se mantienen exentos de CSRF para las pruebas de Botium. |
| RNF-SEG-09 | Parcial (redacción) | Ver R-11. |
| RNF-IA-01, -02 | Implementado | Sin cambios. |
| RNF-IA-03, -04 | No verificable | Requieren ejecutar RAGAS y Botium. `generate_convos.py` incluye el paso «Acepto» y los casos TC110 y TC111. Las 46 conversaciones que pasan por la autorización se reprodujeron contra el router sin fallas. |
| RNF-CF-02, -04 | Implementado | — |
| RNF-MN-03, RNF-PT-02 | Implementado | RNF-PT-02 ya no afirma un despliegue; toda la configuración sensible sale de variables de entorno. |
| RNF-RD-01..05, CF-01, CF-03, US-01..05, MN-01, -02, -04 | No verificable | Rendimiento, disponibilidad y usabilidad. Requieren mediciones en ejecución. |
| 3.1.4, Tabla III, Tabla LXX, pila y contrato JSON | Implementado | El contrato `{reply, session_id, mode, options, selector}` no cambió. |
| 3.2.6 (introducción) | Distinto (redacción) | Ver R-10. |
| Apéndice A.4 | Parcial (redacción) | Ver R-12. |

`check --deploy` sobre la configuración de producción deja solo `security.W005` y `security.W021` (subdominios y *preload* de HSTS). Son esperadas mientras HSTS sea de una hora, y se activan junto con un HSTS largo cuando se confirme el dominio definitivo.

---

## 7. Evidencia de ejecución de esta auditoría

| Prueba | Resultado |
|---|---|
| `python manage.py test --parallel 1` (todo el proyecto) | **337 tests, OK** |
| `python -m pytest` sobre `test_volver_arbol.py`, `test_reintentos.py`, `test_routing_normalizacion.py` y `test_tema_sesion.py` | **128 passed** |
| `python manage.py showmigrations` | Sin migraciones pendientes |
| Reproducción contra el router de las convos de Botium que pasan por la autorización | 46 de 46 coinciden |
| `check --deploy` con la configuración de producción (SQLite en memoria; ver la sección 8) | 2 advertencias esperadas (W005, W021) |
| Base de datos local | Solo existe el grupo Administrador Principal. La tabla de solicitudes tiene la columna `autorizacion_datos_fecha`. |

---

## 8. Notas de entorno y deuda técnica (fuera del SRS)

- **`psycopg2-binary`** figura en `requirements.txt` pero no está instalado en `Web_p8/venv`. En esta máquina, la configuración de producción no se puede cargar contra PostgreSQL; las pruebas de producción usan SQLite en memoria.
- **`STATICFILES_STORAGE`** (`config/settings/base.py`) se retiró en Django 5.1, y el proyecto usa Django 6.0.6, así que hoy se ignora. El equivalente es `STORAGES["staticfiles"]`.
- **Sesión vencida durante una acción HTMX:** la redirección 302 inserta la página de login dentro del fragmento. Al recargar, el usuario llega al login con el aviso de expiración.
- **Botium:** TC06 y TC07 están escritos a mano y desactualizados respecto del árbol actual.
- **Tests:** usar `python manage.py test`. `pytest` sin `pytest-django` no crea base de datos de prueba.
- **Funcionalidad sin historia:** F-01 a F-35, sin cambios desde `docs/auditoria_srs_v2/informe.md`.

---

## 9. Recomendaciones para la sustentación

1. Aplicar la corrección de configuración de la sección 5.1 antes de cualquier demostración del rechazo de la autorización.
2. Publicar la v2.4 del SRS con R-10 a R-13 y la decisión de la sección 5.3. Con eso y la corrección de la sección 5.1, la trazabilidad queda en 198 criterios implementados y 15 no verificables, sin diferencias de redacción.
3. Anexar la evidencia de ejecución para los 15 criterios y los RNF no verificables: Lighthouse, Botium, RAGAS (`chatbot_p8/resultados_*.csv`) y `Reporte_Pruebas_Chatbot_p8.docx`.
4. Presentar la evolución de la sección 2 como parte de la metodología: el documento se ajustó al código en las versiones 2.1 y 2.2, y en la 2.3 el código se ajustó a requisitos legales y de seguridad que no conviene retirar.
