# N53 — Migración de SQLite a PostgreSQL

Estado: **Fases 0 y 1 aprobadas (15-dic-2026); Fases 2 y 3 aprobadas (16-dic-2026).** Ensayo de producción verificado (sección 18);
el corte lo ejecuta el dueño con la guía de la sección 17. `p8_produccion_ensayo` se conserva
hasta confirmar que el corte funcionó.
PostgreSQL ya funciona como motor opcional en desarrollo (`p8_desarrollo`).
El archivo de las pruebas con usuarios y el piloto ya están en PostgreSQL
(el piloto arranca con `-Motor postgres`); producción sigue en SQLite hasta que el
dueño ejecute la guía de corte (sección 17).

Reglas de la tarea, en resumen: ningún archivo `.sqlite3` se modifica, se mueve
ni se borra (se abren con `file:...?mode=ro&immutable=1` o se trabaja sobre una
copia hecha con la API de respaldo de SQLite); contraseñas nunca en el
repositorio, en los registros ni en pantalla; los volcados intermedios van a
`..\respaldos\migracion_postgres\` (fuera del repositorio, Ley 1581); SQLite
queda como vuelta atrás con `DB_MOTOR=sqlite` (valor por defecto) hasta que se
apruebe el corte de producción.

---

## 1. Inventario de las bases SQLite

Método: un script de solo lectura (fuera del repositorio) calculó tamaño, fecha
y SHA-256 de cada archivo **antes y después** de leerlo, y abrió cada base con
`mode=ro&immutable=1` solo después de comprobar que su `-wal` no existía o
estaba vacío (los cuatro `-wal` presentes miden 0 bytes). Resultado: los 38
archivos quedaron con el mismo tamaño, fecha y hash. Las bases de ChromaDB
(`chroma.sqlite3`) no son de Django y quedan fuera.

### 1.1 Archivos y duplicados

Hay 38 archivos y **19 contenidos distintos**. La carpeta
`..\respaldos\antes_postgres_20261215_1956\` es una copia exacta, byte a byte,
de las 12 bases de la raíz de `Web_p8` (mismos hashes). `db.sqlite3` y
`db.real.copia_20261203_1136.sqlite3` son idénticos.

| Archivo (raíz de `Web_p8` salvo que se indique) | Tamaño | Fecha | SHA-256 (inicio) | Qué es |
|---|---:|---|---|---|
| `db.sqlite3` | 9 244 672 | 03-dic 10:17 | `516138a628f8` | **Producción** (Waitress + túnel). Sin actividad desde el 3-dic |
| `db.real.copia_20261203_1136.sqlite3` | 9 244 672 | 03-dic 10:17 | `516138a628f8` | Copia idéntica de producción |
| `db.mejoras.sqlite3` | 9 244 672 | 09-dic 11:27 | `d6b1f00b7055` | **Desarrollo** (`DJANGO_SQLITE_PATH`) |
| `db.piloto.sqlite3` | 647 168 | 15-dic 14:51 | `f2c846c745a5` | **Piloto** actual (reiniciado el 13-dic) |
| `db.piloto.corrida1.sqlite3` | 1 986 560 | 13-dic 12:18 | `33755da63154` | **Pruebas con usuarios 10–12 dic** (evidencia del objetivo específico 3; la usan `resultados/cap3/`) |
| `..\respaldo_piloto_20261213.sqlite3` (raíz de `p8`) | 1 896 448 | 13-dic 11:56 | `554401cf4c2f` | Copia del piloto 22 min antes de cerrar la corrida 1 |
| `db.respaldo.sqlite3` | 9 244 672 | 01-dic 11:37 | `aded0fee5d08` | Respaldo antiguo de desarrollo |
| `db.backup_antes_wal_20261030_195535.sqlite3` | 9 244 672 | 30-oct | `b0f0e2e4224f` | Respaldo previo a WAL |
| `db.backup_antes_botium_20261028_210958.sqlite3` | 9 244 672 | 28-oct | `531dac361145` | Respaldo previo a Botium |
| `db.backup_antes_botium_20261028_182604.sqlite3` | 9 244 672 | 28-oct | `62ab0ffec42a` | Respaldo previo a Botium |
| `db.backup_antes_migrar_v2.3_20261028_101311.sqlite3` | 9 244 672 | 28-oct | `81f302cd4c8f` | Respaldo previo a v2.3 |
| `db.backup_antes_limpieza_20261019_165515.sqlite3` | 9 244 672 | 19-oct | `a8ffff2e59a0` | Respaldo previo a la limpieza del 19-oct (datos de desarrollo jul–oct) |
| `db.backup-20261017-215444.sqlite3` | 7 307 264 | 17-oct | `54ef4f68ea41` | Respaldo de `limpiar_agenda` |
| `resultados\db_prueba_EV3.sqlite3` y `resultados\_preliminar\…` (3) | 9 244 672 | 11/13-nov | `aa2b…`, `d6bb…`, `d9ee…` | Bases de la evaluación EV3 |
| `C:\p8_datos\…` (fuera del alcance pedido; se listaron para descartar datos únicos) | | 30-oct a 05-nov | | `demo_2_7`, 2 respaldos de `respaldar_bd` del 30-oct, `respaldo_pre_v1` (7 copias de las de arriba + un `db.sqlite3` del 4-nov) |

### 1.2 Migraciones aplicadas y pendientes

Código actual: `admin_panel 0003`, `agenda 0004`, `apu 0005`, `auditoria 0002`,
`catalog 0005`, `chatbot 0015`, `portal 0018`, `quotations 0003`,
`requests_mgmt 0005` (más las de Django: `auth 0012`, etc.). No hay migraciones
aplicadas sin archivo en ninguna base.

| Base | Última aplicada por app | Pendientes |
|---|---|---|
| `db.mejoras`, `db.piloto`, `db.piloto.corrida1`, `respaldo_piloto_20261213` | todas al día | **ninguna** |
| `db.sqlite3` (producción) | chatbot 0007, portal 0017, requests_mgmt 0004; resto al día | **10:** `chatbot 0008_origen_respaldo_y_motivo_descarte`, `0009_consumo_tokens_nube`, `0010_alertas_conversacion`, `0011_tablero_gestion`, `0012_etiquetas_origen_respaldo`, `0013_llamadas_modelo`, `0014_eventos_turno`, `0015_encuesta_satisfaccion`; `portal 0018_projectinquiry_con_cambios_cliente`; `requests_mgmt 0005_alter_eventosolicitud_tipo_cambiosolicitud` |
| Respaldos de oct-nov, EV3, `db.respaldo` | chatbot 0003, portal 0009–0013… | entre 27 y 45 |

Diferencia de esquema de producción con el código (todo lo agregan esas 10
migraciones): faltan 6 tablas (`chatbot_consumonubedia`, `_alertaconversacion`,
`_eventoalerta`, `_sugerenciasemanal`, `_encuestasatisfaccion`,
`requests_mgmt_cambiosolicitud`) y 17 columnas (13 en `chatbot_chatmessage`, 3
en `chatbot_chatsession`, 1 en `portal_projectinquiry`). Ninguna de las 10 tiene
`RunPython`: son solo de esquema. Ninguna migración del proyecto usa `RunSQL`
ni SQL propio de SQLite: todas corren igual en PostgreSQL.

### 1.3 Filas por tabla de las bases principales

| Tabla | producción | mejoras | piloto | corrida 1 | resp. piloto 13-dic | db.respaldo |
|---|---:|---:|---:|---:|---:|---:|
| agenda_appointment | 123 | 141 | 1 | 29 | 28 | 112 |
| apu_apu | 13 | 12 | 13 | 12 | 12 | 12 |
| apu_apucostparameter | 10 | 7 | 7 | 7 | 7 | 7 |
| apu_apuitem | 35 | 34 | 42 | 34 | 34 | 34 |
| apu_apumedicion | 10 | 9 | 14 | 9 | 9 | 9 |
| auditoria_accesodenegado | 0 | 0 | 0 | 0 | 0 | – |
| auditoria_registroacceso | 58 | 74 | 1 | 27 | 25 | 40 |
| auth_group | 3 | 3 | 3 | 3 | 3 | 1 |
| auth_group_permissions | 0 | 0 | 0 | 0 | 0 | 0 |
| auth_permission | 100 | 124 | 124 | 124 | 124 | 92 |
| auth_user | 5 | 5 | 5 | 5 | 5 | 5 |
| auth_user_groups | 2 | 2 | 2 | 2 | 2 | 2 |
| auth_user_user_permissions | 92 | 92 | 92 | 92 | 92 | 92 |
| catalog_catalogitem | 46 | 46 | 46 | 46 | 46 | 46 |
| catalog_categoriaitem | 8 | 8 | 8 | 8 | 8 | 8 |
| catalog_costparameter | 6 | 6 | 6 | 6 | 6 | 6 |
| catalog_pricehistory | 48 | 48 | 48 | 48 | 48 | 48 |
| chatbot_alertaconversacion | – | 334 | 0 | 17 | 17 | – |
| chatbot_chatmessage | 8 626 | 9 274 | 54 | 1 384 | 1 336 | 6 840 |
| chatbot_chatsession | 458 | 582 | 4 | 53 | 50 | 391 |
| chatbot_consumonubedia | – | 40 | 42 | 49 | 49 | – |
| chatbot_encuestasatisfaccion | – | 0 | 0 | 22 | 22 | – |
| chatbot_eventoalerta | – | 301 | 0 | 19 | 19 | – |
| chatbot_sugerenciasemanal | – | 11 | 0 | 4 | 4 | – |
| django_admin_log | 10 | 10 | 10 | 10 | 10 | 10 |
| django_content_type | 25 | 31 | 31 | 31 | 31 | 23 |
| django_migrations | 68 | 78 | 78 | 78 | 78 | 52 |
| django_session | 88 | 107 | 1 | 23 | 22 | 73 |
| portal_articuloeducativo | 8 | 8 | 8 | 8 | 8 | 8 |
| portal_galleryproject | 14 | 14 | 14 | 14 | 14 | 14 |
| portal_projectinquiry | 123 | 158 | 1 | 29 | 28 | 112 |
| quotations_quotation | 12 | 11 | 1 | 0 | 0 | 11 |
| quotations_sequencecounter | 1 | 1 | 1 | 1 | 1 | 1 |
| requests_mgmt_cambiosolicitud | – | 0 | 0 | 3 | 3 | – |
| requests_mgmt_eventosolicitud | 169 | 246 | 9 | 38 | 36 | – |

Rangos de fechas (UTC): producción, sesiones del 19-oct al 03-dic; mejoras, del
19-oct al 07-dic; corrida 1, del 10-dic al 13-dic 17:14; piloto actual, del
13-dic al 15-dic. En la ventana de las pruebas con usuarios que usa
`resultados/cap3` (10-dic 05:00 a 13-dic 05:00 UTC) la corrida 1 tiene **49 de
53 conversaciones, 1 308 de 1 384 mensajes, 27 de 29 solicitudes y 22 de 22
encuestas**. Lo demás es del 13-dic por la mañana, antes de cerrar el archivo.

### 1.4 ¿Las demás copias tienen datos que no estén en las principales?

Se comparó cada copia, fila por fila (tabla, clave primaria y contenido de las
columnas comunes), con las cuatro principales (`db.sqlite3`, `db.mejoras`,
`db.piloto`, `db.piloto.corrida1`). Sin contar `django_session` ni
`django_migrations`:

| Copia | Filas ausentes en las 4 principales | Misma clave, otro contenido | Lectura |
|---|---:|---:|---|
| `respaldo_piloto_20261213` | 0 | 3 | Subconjunto de la corrida 1 (difieren `last_login` y 2 contadores de consumo que siguieron sumando) |
| `db.respaldo` | 0 | 1 | Contenida (`last_login`) |
| `db.backup_antes_wal`, `…botium` (2), respaldos del 30-oct en `C:\p8_datos` | 0 | 6 | Versiones viejas de 2 usuarios, 2 ítems de catálogo, 1 cotización y el contador |
| `db.backup_antes_migrar_v2.3` | 2 | 6 | El rol «Trabajador» y su asignación (los retiró `admin_panel 0002`) |
| EV3 (3 archivos), `demo_2_7` | 0–2 | 1–1 535 | Mensajes reescritos por la evaluación o la demo; sin datos reales nuevos |
| `db.backup_antes_limpieza_20261019` | **20 038** | 9 | Datos de desarrollo de jul–oct borrados en la limpieza del 19-oct: 1 543 conversaciones, 17 991 mensajes, 417 solicitudes, 14 citas, 16 APU, 11 cotizaciones |
| `db.backup-20261017` | **19 793** | 9 | Lo mismo hasta el 13-oct, más 288 citas que ya no están en la del 19-oct |

### 1.5 Clasificación propuesta

| Origen | Destino | Cuándo |
|---|---|---|
| `db.mejoras.sqlite3` | `p8_desarrollo` | Fase 1 |
| `db.piloto.sqlite3` | `p8_piloto` | Fase 2 (piloto detenido) |
| `db.piloto.corrida1.sqlite3` (**no** `respaldo_piloto_20261213`, que es un subconjunto) | `p8_pruebas_usuarios_2026_12`, solo lectura para el rol de la aplicación | Fase 2 |
| `db.sqlite3` (copia tomada con la API de respaldo) | `p8_produccion_ensayo` y, en el corte, `p8_produccion` | Fase 3 |
| `db.backup_antes_limpieza_20261019` y `db.backup-20261017` | Archivo histórico (se quedan como `.sqlite3`). Alternativa: `p8_historico_2026_10`, ver decisión D5 | — |
| Todas las demás | Archivo histórico: no tienen datos que no estén en las principales | — |

---

## 2. Configuración y scripts que asumen SQLite

| Archivo | Qué asume | Cambio previsto |
|---|---|---|
| `config/settings/base.py` | Único motor SQLite; `NAME = DJANGO_SQLITE_PATH or db.sqlite3`; `transaction_mode IMMEDIATE`, PRAGMA WAL | `DB_MOTOR` (sqlite por defecto) y rama PostgreSQL con `DB_*` (Fase 1) |
| `config/settings/development.py` + `proteccion_bd.py` | Exige `DJANGO_SQLITE_PATH`; protege `db.sqlite3`; pruebas en `:memory:` | Misma guarda para PostgreSQL: con la configuración de desarrollo o de pruebas se niega a conectar a `p8_produccion*` (Fase 1) |
| `config/settings/production.py` | Hereda de base (no toca la base) | **Sin cambios** (todo va en base.py) |
| `config/settings/piloto.py` | Hereda de producción | Sin cambios |
| (No existe `config/settings/test.py`: las pruebas usan `development` con `:memory:`) | | |
| `.env.produccion` | `DJANGO_SQLITE_PATH=` vacío → `db.sqlite3`; `DJANGO_RESPALDOS_DIR=C:\p8_datos\respaldos`; 14 respaldos | Líneas nuevas que agrega el dueño (Fase 3) |
| `.env` / `.env.example` | `DATABASE_URL=` vacío, sin uso en el código | Reemplazar por `DB_*` documentadas |
| `operacion/_entorno.ps1` | Carga `.env.produccion` | Leer `DB_MOTOR`; la clave de PostgreSQL no se escribe en ningún archivo del repositorio (Fase 3) |
| `operacion/start_produccion.ps1` | Corre `migrate --noinput` en cada arranque | Con PostgreSQL, el rol de la aplicación no puede migrar: ver D8 (Fase 3) |
| `operacion/start_piloto.ps1` + `preparar_piloto.py` | Copia `db.mejoras` → `db.piloto` con la API de respaldo y limpia con `sqlite3` directo; se niega con otro nombre de archivo | Variante PostgreSQL con `CREATE DATABASE … TEMPLATE` o `pg_dump`/`pg_restore` y limpieza por SQL sobre `p8_piloto`; modo SQLite intacto (Fase 2) |
| `operacion/probar.ps1` | `DJANGO_SQLITE_PATH = db.mejoras.sqlite3` | Respetar `DB_MOTOR=postgres` → `p8_desarrollo`; la clave con `Read-Host -AsSecureString` (Fase 1) |
| `operacion/respaldo_diario.ps1` → `manage.py respaldar_bd` → `apps/core/respaldo.respaldar_sqlite` | API de respaldo de SQLite + `integrity_check` | `pg_dump -Fc` por base (Fase 2) |
| `operacion/programar_respaldo.ps1` | Registra la tarea «p8 Respaldo diario» | Se mantiene (Fase 2). **Hoy la tarea no está registrada** en este equipo y el último respaldo en `C:\p8_datos\respaldos` es del 30-oct: RNF-CF-03 no se cumple hoy |
| `apps/agenda/management/commands/limpiar_agenda.py` | Antes de borrar, `respaldar_sqlite(NAME)` | Con PostgreSQL, un `pg_dump` previo o negarse sin respaldo (Fase 1) |
| `apps/admin_panel/management/commands/generar_datos_demo_panel.py` | Solo corre con SQLite `db.mejoras*` | Ver D13 |
| `apps/quotations/numero.py` | Confía en `BEGIN IMMEDIATE`; reintenta ante «database is locked» | `select_for_update` (sección 3) |

Pruebas que abren archivos `.sqlite3` o dependen de SQLite:

| Prueba | Dependencia | Qué hacer |
|---|---|---|
| `apps.core.tests` (respaldo) | Crea bases SQLite temporales para probar `respaldar_sqlite` | Sigue valiendo (es la herramienta de la vuelta atrás); se suman pruebas del respaldo con `pg_dump` |
| `apps.core.test_proteccion_bd` | Guarda de `DJANGO_SQLITE_PATH` | Se amplía con la guarda de PostgreSQL |
| `apps.quotations.tests.NumeroConcurrenteTests` | Subproceso con un `.sqlite3` temporal; exige `journal_mode = wal` | Versión PostgreSQL (8 hilos × 15 números, sin repetidos) y la de SQLite se conserva cuando `DB_MOTOR=sqlite` |
| `apps.admin_panel.tests` (`SCRIPT_PRODUCCION`) | Fuerza SQLite en memoria para revisar ajustes de producción sin base | Sin cambio (no usa la base) |
| `apps.admin_panel.test_demo_panel` | `motivo_rechazo` exige el motor SQLite | Según D13 |
| `tests/diagnostico/test_preparar_piloto` | Bases SQLite temporales | Se amplía en la Fase 2 |
| `apps.requests_mgmt.tests` | Simula `_respaldar_sqlite` | Ajustar al nuevo respaldo |
| Pruebas con `pytest` (`conftest.py`) | Lógica pura, base en memoria | Siguen en SQLite en memoria |

---

## 3. Código que depende de SQLite y concurrencia

Búsqueda en `apps/`, `config/`, `operacion/`, `scripts/` y `chatbot_p8/`:

- **SQL propio, PRAGMA, `json_extract`, `connection.vendor`, `.raw()`, `.extra()`,
  `RawSQL`, `iregex`:** no hay en el código de la aplicación. Los PRAGMA están solo en
  `config/settings/base.py`, `apps/core/respaldo.py` y en pruebas. Los
  `strftime` encontrados son de Python (formato de fechas), no SQL.
- **Funciones de fecha en la base (`TruncDate`, `__date`, `ExtractHour`):** no se
  usan. El tablero agrupa por hora y día en Python con `timezone.localtime`.
  No cambia nada.
- **Búsquedas `__icontains` / `__iexact`** (listados del panel, agenda, APU,
  catálogo, conversaciones; `cliente_email__iexact` en `limites.py` y
  `clientes.py`): en SQLite solo ignoran mayúsculas en ASCII («jose» no
  encontraba «JOSÉ»). En PostgreSQL usan `UPPER(...) LIKE UPPER(...)` y sí
  ignoran mayúsculas con tildes y ñ. **Cambio visible y favorable.** Las tildes
  siguen contando en los dos motores («jose» ≠ «josé»): para ignorarlas haría
  falta la extensión `unaccent` (queda fuera de N53).
- **`__startswith`** con constantes (`motivo_descarte`, prefijos de la demo):
  en SQLite `LIKE` ignoraba mayúsculas ASCII y en PostgreSQL no; los valores
  son constantes del código, así que no cambia el resultado.
- **Ordenamiento por texto** (`ordering = ['nombre']` en el catálogo,
  `order_by('nombre')` en APU, `order_by('ultimo_paso')`): SQLite ordena por
  bytes (mayúsculas antes que minúsculas, «Á» y «Ñ» al final); con la
  intercalación ICU `es-CO` el orden será el del español. Cambio visible y
  favorable. Hay que revisar las pruebas que comparen listas ordenadas.
- **Orden sin `order_by`:** SQLite suele devolver el orden de inserción y
  PostgreSQL no lo garantiza. Una prueba que dependa de eso fallaría de forma
  intermitente. Se revisa en la Fase 1 corriendo cada grupo con PostgreSQL.
- **Longitud de los textos:** SQLite no hace cumplir `max_length` y PostgreSQL sí
  (`varchar(n)`). Hoy no hay ningún texto que se pase (sección 4), pero una
  escritura futura que se pase fallaría con `DataError` en vez de guardarse.
  Puntos que escriben texto del cliente sin formulario:
  `apps/chatbot/views.py:371` (crea la solicitud desde el chat) y los campos
  que llena el motor de conversación. En la Fase 1 se revisan y se recortan o
  validan donde haga falta (`user_agent` ya se recorta a 500).

Concurrencia (Waitress con 8 hilos y PostgreSQL en `READ COMMITTED`):

| Punto | Hoy (SQLite) | Con PostgreSQL | Acción |
|---|---|---|---|
| Número de cotización (`apps/quotations/numero.py`) | `get_or_create` + `+= 1` + `save()` dentro de `atomic()`; lo serializa `BEGIN IMMEDIATE` | **Pierde actualizaciones:** dos hilos leen el mismo `ultimo_numero` y repiten el número | `select_for_update()` sobre la fila del año dentro de `atomic()` (la fila se crea antes con `get_or_create`); se conserva el reintento ante `IntegrityError`. Prueba de 8 hilos portada a PostgreSQL |
| Consumo diario de la nube (`presupuesto_nube._sumar_dia`) | `get_or_create` + `update(F(c) + v)` | `F()` es atómico; el choque de `get_or_create` lo resuelve Django con un savepoint | Sin cambio; se prueba con hilos |
| Topes por minuto, sesiones por hora y repetidos (N52, `limites.py`) | Caché en memoria del proceso | Igual (no usa la base) | Sin cambio |
| Solicitudes por día por contacto o IP (N52, `limites.solicitud_permitida`) | Cuenta y luego crea (dos envíos simultáneos podrían pasar el tope en 1) | Igual | Sin cambio (tope de 3/día; el efecto es mínimo). Se puede cerrar con un bloqueo asesor si se quiere (D11) |
| Encuesta única por sesión (`views_encuesta.py`) | Restricción única + `IntegrityError` capturado fuera del `atomic()` | Igual | Sin cambio |
| Alertas y sugerencias (`get_or_create` + `UniqueConstraint`) | Idempotente | Igual | Sin cambio |
| Estado de la sesión del chat (`ChatSession.intake_state`, contadores) | Dos turnos simultáneos de la misma sesión: el último que guarda gana (el widget bloquea el envío mientras espera) | Igual | Sin cambio por defecto; opcional: `select_for_update` de la sesión durante el turno (D11) |
| Historial de precios del catálogo (`CatalogItem.save`) | `atomic()` | Igual | Sin cambio |

---

## 4. Riesgos de datos que SQLite acepta y PostgreSQL rechaza

Revisión campo por campo, con los metadatos de los 34 modelos (incluidas las
tablas intermedias muchos a muchos), sobre **cada una de las 19 bases
distintas**. Sin mostrar datos.

| Verificación | Casos (todas las bases) |
|---|---:|
| Texto más largo que `max_length` (CharField, SlugField, FileField) | 0 |
| Carácter NUL (`\x00`) en un texto | 0 |
| UTF-8 inválido o sustitutos UTF-16 sueltos | 0 |
| `\u0000` dentro de JSON (jsonb lo rechaza) | 0 |
| JSON inválido | 0 |
| Clave foránea huérfana (además, `PRAGMA foreign_key_check` = 0) | 0 |
| Fecha u hora inválida, o con zona escrita en el texto | 0 |
| Decimal con más decimales o más dígitos de los definidos | 0 |
| Valor fuera de las `choices` (vacío permitido aparte) | 0 |
| Booleano distinto de 0/1 | 0 |
| Entero guardado como texto, negativo en un campo positivo o fuera de rango | 0 |
| UUID o IP inválidos (`GenericIPAddressField` pasa a `inet`) | 0 |
| Nulo en un campo `NOT NULL` | 0 |
| Encuesta con calificación fuera de 1–10 | 0 |
| Tablas sin modelo (restos de modelos borrados) | 0 |
| `PRAGMA integrity_check` | `ok` en las 19 |

Lo único que difiere de PostgreSQL es la numeración: `sqlite_sequence` (las
tablas de Django en SQLite usan `AUTOINCREMENT`) va por delante del `max(id)`
cuando se borraron filas, y ese número nunca se reutiliza. Ejemplos:
`chatbot_chatmessage` en mejoras (secuencia 28 198, máximo 28 184);
`quotations_quotation` en la corrida 1 (25 con 0 filas);
`chatbot_alertaconversacion` en el piloto (334 con 0 filas). Para no
reutilizar identificadores, las secuencias de PostgreSQL se fijarán en
`max(sqlite_sequence, max(id))`, no solo en `max(id)` como hace
`sqlsequencereset`. El número de cotización (COT-AAAA-NNNN) no depende del id:
sale de `quotations_sequencecounter`, que se copia tal cual.

---

## 5. Señales y efectos secundarios al guardar

| Efecto | Dónde | ¿Se dispararía al cargar? | Cómo se evita |
|---|---|---|---|
| Receptores `user_logged_in` / `user_login_failed` (crean `RegistroAcceso`) | `apps/auditoria/signals.py` | No: solo con un inicio de sesión | No se inicia sesión |
| `CatalogItem.save()` crea `PriceHistory` | `apps/catalog/models.py` | Sí, si se usara `save()` | Inserción en bloque, sin `save()` |
| `save()`/`delete()` que rechazan cambios en registros inmutables (`RegistroAcceso`, `AccesoDenegado`, `EventoAlerta`) y querysets sin `update()`/`delete()` en bloque | auditoria, chatbot | Solo insertar está permitido | Solo se inserta (nunca `update`/`delete`) |
| `auto_now` / `auto_now_add` (36 campos de fecha) | varios modelos | **Sí**: `bulk_create` llama a `pre_save` y reescribiría las fechas con la hora de la carga | Inserción en modo «raw» (`_base_manager._insert(..., raw=True)`, lo mismo que hace `loaddata`) |
| Correos (solicitud, cita, cotización), eventos de solicitud, alertas, sugerencias | Funciones de servicio llamadas desde las vistas (`enviar_notificacion_*`, `eventos.registrar`, `alertas.*`) | No: el comando no llama vistas ni servicios | — |
| Migraciones de datos que siembran filas al correr `migrate` en la base vacía: roles (`admin_panel 0001/0003` crean grupos), `post_migrate` (tipos de contenido y permisos), `requests_mgmt 0002` y `catalog 0005` (sobre tablas vacías no crean nada) | migraciones | Sí, en el destino antes de copiar | El comando reemplaza esas filas sembradas por las del origen con sus mismos ids, dentro de la misma transacción (sección 6.1) |
| Precarga del RAG y revisión de la nube en `ChatbotConfig.ready()` | `apps/chatbot/apps.py` | Al arrancar Django | El comando corre con `CHATBOT_PRECARGAR=0` y `LLM_PROVEEDOR=ninguno`: sin Ollama ni nube |

---

## 6. Propuestas

### 6.1 Método de copia: comando de gestión propio (`migrar_desde_sqlite`)

| | Comando propio | `dumpdata`/`loaddata` | pgloader |
|---|---|---|---|
| Origen intacto | Alias `origen` con `mode=ro&immutable=1`, sin `init_command` ni `IMMEDIATE` | Necesita una configuración aparte apuntando al archivo; con la de desarrollo entra la guarda | Lee el archivo directamente |
| Tipos de Django (bool, Decimal, UUID `char(32)`→`uuid`, JSON→`jsonb`, fechas en UTC) | Los convierte el ORM en los dos lados | Sí | Tipos por afinidad de SQLite; crea su propio esquema, distinto del de las migraciones |
| Volcado intermedio con datos personales | Ninguno (memoria, en bloques) | Un JSON completo en disco | Ninguno |
| Tipos de contenido y permisos sembrados por `migrate` | Se reemplazan por los del origen con los mismos ids | Choque clásico de claves; hay que vaciar y usar claves naturales | No aplica |
| `auto_now` y señales | Inserción raw: sin señales ni `pre_save` | Raw: igual | No aplica |
| Verificación y deshacer ante cualquier diferencia | Integrada, en la misma transacción | Ninguna | Ninguna |
| Instalación | Nada nuevo | Nada nuevo | Software del sistema (en Windows, Docker o WSL): **lo prohíbe la regla 3** |

**Elección: comando propio.** Pasos:

1. Abre el origen en solo lectura; se niega a escribir en cualquier `.sqlite3`.
   Si el origen tiene migraciones pendientes (solo producción), toma una copia
   con la API de respaldo en `..\respaldos\migracion_postgres\tmp\` y aplica
   allí `migrate` (lista exacta en 1.2). La copia temporal se borra al terminar.
2. Exige que el destino tenga el esquema completo (`migrate`) y no tenga más
   datos que las filas sembradas por las migraciones; con `--reemplazar` pide
   escribir el nombre de la base para confirmar.
3. En **una transacción**: borra las filas sembradas (`auth_group*`,
   `auth_permission`, `django_content_type`), copia todos los modelos en orden
   de dependencias con sus claves primarias (también las tablas muchos a
   muchos, `django_admin_log` y `django_session` si se acuerda, ver D4), en
   bloques de 1 000 filas, en modo raw. `django_migrations` no se copia: el
   destino ya tiene la suya, y se verifica que coincida con la del origen.
4. Fija las secuencias en `max(sqlite_sequence, max(id))`.
5. Verifica antes de confirmar: conteo por tabla; suma de control SHA-256 de
   **todas** las filas y columnas por tabla, normalizadas igual en los dos
   lados (decimales normalizados, fechas en UTC ISO, JSON con claves
   ordenadas); comparación campo por campo de una muestra aleatoria (semilla
   en el reporte) contra los valores crudos de SQLite; `SET CONSTRAINTS ALL
   IMMEDIATE`; y las claves foráneas comprobadas con consultas. Cualquier
   diferencia hace fallar el comando y deshace todo.
6. Escribe el reporte (solo cifras y hashes) en `..\respaldos\migracion_postgres\`
   y un resumen en pantalla.

El JSON se compara por su significado: `jsonb` reordena claves y quita
espacios, así que el texto no sale idéntico byte a byte, pero el contenido sí.

### 6.2 Configuración

Variables, sin `dj-database-url`, para no codificar en una URL una clave con
caracteres especiales:

```
DB_MOTOR=sqlite            # sqlite (por defecto) | postgres
DB_NOMBRE=p8_desarrollo
DB_USUARIO=p8_app_dev
DB_CLAVE=                  # nunca en el repositorio; .env o variable del proceso
DB_HOST=127.0.0.1
DB_PUERTO=5432
DB_CONN_MAX_AGE=60         # Waitress reutiliza los 8 hilos; con CONN_HEALTH_CHECKS=True
DB_CONNECT_TIMEOUT=5
```

En PostgreSQL: `OPTIONS = {'connect_timeout': 5, 'application_name': 'p8-<entorno>'}`,
`CONN_HEALTH_CHECKS = True`, pruebas en `TEST.NAME = test_p8` con el rol de
pruebas. La guarda de desarrollo y pruebas se niega si `DB_NOMBRE` empieza por
`p8_produccion` (salvo `P8_CONFIRMO_BASE_REAL=1`, como hoy) y si el usuario es
el de producción. `DATABASE_URL` sale de `.env.example`.

Paquete: `psycopg[binary]>=3.2` en `requirements.txt` (psycopg 3 con
binarios, sin compilador). `psycopg2-binary` sale de requirements si no lo usa
nada más.

### 6.3 Roles y permisos

| Rol | Atributos | Permisos |
|---|---|---|
| `p8_propietario` | LOGIN, sin SUPERUSER, CREATEDB ni CREATEROLE | Dueño de las bases y del esquema `public`; corre `migrate` |
| `p8_app_prod` | LOGIN | CONNECT solo a `p8_produccion` (y a `_ensayo`); SELECT/INSERT/UPDATE/DELETE en tablas; USAGE/SELECT/UPDATE en secuencias; `ALTER DEFAULT PRIVILEGES` de `p8_propietario` para las tablas futuras |
| `p8_app_dev` | LOGIN | Lo mismo en `p8_desarrollo` |
| `p8_app_piloto` | LOGIN | Lo mismo en `p8_piloto` |
| `p8_lectura` | LOGIN | CONNECT y SELECT en `p8_pruebas_usuarios_2026_12` (para el análisis de la tesis y para que la aplicación lo abra en solo lectura) |
| `p8_pruebas` | LOGIN, **CREATEDB** | Solo crea y borra `test_p8`; sin CONNECT a las demás |

En cada base, `REVOKE CONNECT ON DATABASE … FROM PUBLIC` y
`REVOKE CREATE ON SCHEMA public FROM PUBLIC`. Autenticación
`scram-sha-256` en `127.0.0.1` (lo trae PostgreSQL 18 por defecto). Así, aunque
la configuración de desarrollo apuntara por error a `p8_produccion`, su
usuario no podría conectarse. Que haya un rol de aplicación por entorno es la
decisión D3.

### 6.4 Servidor, codificación e intercalación

- Servidor: hay tres PostgreSQL en este equipo: **13** (puerto 5433), **16**
  (5434) y **18** (5432). Django 6.0.6 exige PostgreSQL 14 o más: el 13 no
  sirve. Recomiendo el **18** (puerto 5432, el más nuevo y con soporte más
  largo). Decisión D1.
- `ENCODING 'UTF8'`, `LOCALE_PROVIDER icu`, `ICU_LOCALE 'es-CO'`,
  `TEMPLATE template0`. El servidor 18 trae ICU 77. Motivos: en Windows los
  nombres de locale de libc («Spanish_Colombia.1252») dependen de la versión
  del sistema y del código de página, y un cambio de Windows puede alterar el
  orden de los índices sin aviso. ICU tiene versión registrada (PostgreSQL
  avisa si cambia) y da el orden del español (ñ después de n; tildes
  secundarias). El proveedor `builtin` (`PG_UNICODE_FAST`) es más rápido pero
  ordena por código Unicode («Á» después de «Z»). Se mantiene la intercalación
  determinista (la única que admite índices únicos y `LIKE` sin problemas).

### 6.5 Pruebas

- `manage.py test` con `DB_MOTOR=postgres` crea `test_p8` con `p8_pruebas`
  (con `--keepdb` para no rehacer las 78 migraciones en cada grupo) y
  `--parallel 1`, como hoy.
- Grupos, uno a la vez, con cada motor: `apps.chatbot`, `tests.guiones`,
  `tests.diagnostico`, el resto de apps y la seguridad (`apps.chatbot.test_seguridad`
  y `apps.chatbot.test_limites`).
- Dependen de SQLite (sección 2): `apps.core.tests` (respaldo),
  `NumeroConcurrenteTests` (versión SQLite), `test_proteccion_bd` (parte
  SQLite), `test_preparar_piloto` (modo SQLite) y `test_demo_panel`. Con
  `DB_MOTOR=postgres` se correrán sus variantes PostgreSQL; las de SQLite
  siguen corriendo con `DB_MOTOR=sqlite`.

### 6.6 Respaldo diario

- `pg_dump -Fc` de cada base (`p8_produccion`, `p8_desarrollo`, `p8_piloto`,
  `p8_pruebas_usuarios_2026_12`) en `C:\p8_datos\respaldos\postgres\<base>\<base>-AAAAMMDD-HHMMSS.dump`,
  más `pg_dumpall --globals-only --no-role-passwords` (roles sin claves).
- Retención propuesta: los últimos **14 diarios** (como hoy) más **6
  mensuales** (el primero de cada mes). La base de las pruebas con usuarios no
  cambia: basta un respaldo semanal o mensual de ella.
- Cada corrida verifica el archivo con `pg_restore --list` y registra tamaño y
  SHA-256 en `logs_produccion\respaldo.log`.
- Prueba de restauración: un script restaura el último respaldo en una base
  temporal `p8_restauracion_prueba`, compara los conteos por tabla con la base
  original, borra la temporal y deja el resultado en el registro. Propuesta:
  una vez por semana, más a mano después de cada cambio.
- Clave para la tarea programada: `%APPDATA%\postgresql\pgpass.conf`, con
  permiso solo para el usuario de Windows (fuera del repositorio y de los
  registros).
- `media/` se sigue comprimiendo como hoy.
- Los respaldos quedan en el mismo disco que la base: para RNF-CF-03 conviene
  una copia fuera del equipo (D9).

---

## 7. Plan por fases

**Fase 0. Inventario y plan.** Terminada (este documento).

**Fase 1. Configuración y base de desarrollo** (no hay que detener nada)
1. `base.py`: `DB_MOTOR` y la rama PostgreSQL; guarda en `proteccion_bd.py`
   para PostgreSQL; `psycopg[binary]` en requirements; `.env.example`.
2. `operacion\postgres\crear_bases.ps1` (idempotente, con `-Seco`; pide las
   claves con `Read-Host -AsSecureString`; muestra un resumen sin claves).
3. `migrar_desde_sqlite` con sus pruebas (base SQLite pequeña con tildes, ñ,
   emojis, JSON anidado, decimales, fechas con microsegundos, muchos a muchos,
   claves foráneas nulas y secuencias con huecos).
4. Ajustes de código: `numero.py` (`select_for_update`), `limpiar_agenda`,
   `respaldar_bd` según el motor, `probar.ps1`, y los recortes de texto que
   aparezcan en la revisión de `max_length`.
5. `db.mejoras.sqlite3` → `p8_desarrollo` con su reporte.
6. Pruebas por grupo con PostgreSQL y con SQLite.
7. Prueba de humo en `runserver` sobre `p8_desarrollo` en el puerto 8000:
   portada, chat hasta el envío, panel, solicitudes, APU, PDF de la
   cotización, encuestas y CSV.

**Fase 2. Piloto y archivo de las pruebas con usuarios** (piloto detenido)
1. `db.piloto.sqlite3` → `p8_piloto`.
2. `db.piloto.corrida1.sqlite3` → `p8_pruebas_usuarios_2026_12`; comparar
   conversaciones (53), mensajes (1 384), solicitudes (29) y encuestas (22), y
   las cifras de la ventana 10–13 dic (49 / 1 308 / 27 / 22). Rol de la
   aplicación solo con lectura.
3. Las copias que se decidan en D5.
4. `start_piloto.ps1` y `preparar_piloto.py` con PostgreSQL (copia por
   `TEMPLATE` o `pg_dump`/`pg_restore`, limpieza, banner con motor y base),
   manteniendo el modo SQLite y el `-Seco`.
5. Respaldo con `pg_dump` (sección 6.6) y `programar_respaldo.ps1`.

**Fase 3. Producción: ensayo y guía de corte** (producción detenida mientras se
toma la copia)
1. Copia de `db.sqlite3` con la API de respaldo → `p8_produccion_ensayo`,
   aplicando las 10 migraciones pendientes en la copia temporal; reporte.
2. Prueba de humo local sobre el ensayo (no en el puerto 8765).
3. Cambios preparados en `start_produccion.ps1` y `_entorno.ps1` (sin cambiar
   nada mientras `DB_MOTOR` no sea `postgres`) y las líneas exactas para
   `.env.produccion`.
4. Guía de corte paso a paso con tiempos y vuelta atrás, aquí y en
   `docs/despliegue_checklist.md`. Estimado: la base de producción tiene unas
   10 000 filas (9 MB); la copia y la verificación tardan menos de un minuto.
   Ventana total de mantenimiento: unos 30–45 minutos, sobre todo pruebas de
   humo.

---

## 8. Decisiones que se pidieron en la Fase 0

Las respuestas están en la sección 9. Se conserva aquí lo que se preguntó.

- **D1. Servidor:** PostgreSQL **18** en el puerto 5432 (recomendado) o 16 en el
  5434. El 13 no es compatible con Django 6.
- **D2. Intercalación:** ICU `es-CO` (recomendado), o `builtin`
  `PG_UNICODE_FAST`, más rápido pero sin el orden del español.
- **D3. Roles:** un rol de aplicación por entorno (`p8_app_prod`, `p8_app_dev`,
  `p8_app_piloto`), recomendado, o uno solo `p8_app` para todos.
- **D4. `django_session`:** ¿se copian las sesiones? Recomiendo **sí**, para que
  la verificación cubra todas las tablas. Las vencidas no hacen daño, y el
  `SECRET_KEY` es el mismo, así que las vigentes siguen sirviendo.
- **D5. Datos de desarrollo de jul–oct** (`db.backup_antes_limpieza_20261019`,
  20 038 filas, y `db.backup-20261017`, 288 citas más): dejarlos solo como
  archivos `.sqlite3` (recomendado; fueron borrados a propósito en la
  limpieza), o migrarlos a una base `p8_historico_2026_10` de solo lectura.
- **D6. Archivo de las pruebas con usuarios:** origen
  `db.piloto.corrida1.sqlite3` completo, incluidas las 4 conversaciones del
  13-dic fuera de la ventana. `respaldo_piloto_20261213` no se migra (es un
  subconjunto). ¿De acuerdo?
- **D7. CSV de encuestas:** no existe `..\respaldos\pruebas_usuarios` ni ningún
  CSV de encuestas en `p8`. ¿Lo tienes en otro lugar? Si no, la verificación
  de la Fase 2 se hace solo contra el archivo SQLite (22 encuestas).
- **D8. `migrate` al arrancar producción:** el rol de la aplicación no puede
  cambiar el esquema. Opciones: (a) `start_produccion.ps1` corre `migrate` con
  `p8_propietario`, cuya clave pide con `Read-Host -AsSecureString` solo si
  hay migraciones pendientes (recomendado); (b) quitar el `migrate`
  automático y hacerlo a mano con la guía.
- **D9. Retención y copia externa:** 14 diarios + 6 mensuales. ¿A dónde va la
  copia fuera del equipo (disco externo, nube)? Además, hoy la tarea de
  respaldo no está registrada y el último respaldo es del 30-oct:
  ¿la registro en la Fase 2 aunque producción siga en SQLite mientras tanto?
- **D10. Secuencias:** fijarlas en `max(sqlite_sequence, max(id))`, sin
  reutilizar ids (recomendado), o en `max(id)`.
- **D11. Bloqueos opcionales:** ¿bloquear la fila de la sesión durante el
  turno del chat y cerrar con un bloqueo asesor la ventana del tope de
  solicitudes por día? Recomiendo no hacerlo en N53 (el comportamiento
  quedaría igual que hoy) y dejar solo el cambio obligatorio de `numero.py`.
- **D12. `pgpass.conf`** para la tarea programada del respaldo: ¿de acuerdo con
  guardarla en tu perfil de Windows, solo con tu permiso?
- **D13. `generar_datos_demo_panel`:** ¿que acepte también `p8_desarrollo` en
  PostgreSQL, o que siga solo con SQLite `db.mejoras*`?
- **D14. Volcados intermedios:** el comando no los genera (copia en memoria).
  Solo quedan la copia temporal de producción con migraciones (Fase 3) y los
  reportes con cifras, en `..\respaldos\migracion_postgres\`. Se borran
  cuando confirmes, al final.

---

## 9. Decisiones tomadas (aprobación de la Fase 0, 15-dic-2026)

| # | Decisión |
|---|---|
| D1 | PostgreSQL **18**, puerto 5432. Las instalaciones 13 (5433) y 16 (5434) existen, siguen como servicios automáticos y **no se tocan** (ni se desinstalan ni se cambia su configuración). |
| D2 | Intercalación ICU `es-CO`. PostgreSQL 18.3 la ofrece; `crear_bases.ps1` se detiene sin crear nada si un servidor no la tiene. |
| D3 | `p8_propietario` (dueño y migraciones); `p8_app_prod`, `p8_app_dev`, `p8_app_piloto` (solo datos); `p8_lectura` (solo lectura del archivo de las pruebas con usuarios); `p8_respaldo` (solo lectura de todas las bases, para `pg_dump`). Además `p8_pruebas` (CREATEDB) para las pruebas automáticas. |
| D4 | Se copia `django_session`. |
| D5 | Los datos de julio a octubre quedan solo como `.sqlite3` (sección 10). |
| D6 | Origen del archivo de las pruebas con usuarios: `db.piloto.corrida1.sqlite3` completo. La verificación de la Fase 2 mostrará la ventana 10–13 dic (49 conversaciones, 27 solicitudes, 22 encuestas) y el total (53 conversaciones, 22 encuestas). |
| D7 | Sin CSV previo: se verifica contra el SQLite. Al cerrar la Fase 2 se exporta el CSV desde `p8_pruebas_usuarios_2026_12` a `..\respaldos\pruebas_usuarios\` y se compara. |
| D8 | `start_produccion.ps1` no migra: corre `migrate --check` con el rol de la aplicación y, si hay pendientes, no arranca. Las migraciones se aplican a mano con `operacion\postgres\migrar_esquema.ps1` (rol dueño, clave con `Read-Host`). |
| D9 | 14 respaldos diarios y 6 mensuales; tarea programada registrada y probada en la Fase 2; `RESPALDO_DESTINO_EXTERNO` vacía por ahora (aviso en el registro). |
| D10 | Secuencias en `max(sqlite_sequence, max(id))`. |
| D11 | Solo el `select_for_update` de la numeración de cotizaciones. |
| D12 | `pgpass.conf` en el perfil de Windows, solo para `p8_respaldo`, con permisos solo para el usuario (Fase 2). |
| D13 | `generar_datos_demo_panel` acepta `p8_desarrollo` y se niega con `p8_produccion`, `p8_produccion_ensayo` y `p8_pruebas_usuarios_2026_12`. |
| D14 | Los volcados y reportes de `..\respaldos\migracion_postgres\` se borran al final, solo con confirmación. |

## 10. Archivo histórico que se queda en SQLite (D5)

Sin datos personales; solo qué es cada archivo. Ninguno se migra ni se modifica.

| Archivo | Contenido |
|---|---|
| `db.backup_antes_limpieza_20261019_165515.sqlite3` | Datos de desarrollo de julio a octubre de 2026 borrados a propósito en la limpieza del 19-oct: unas 1 543 conversaciones, 17 991 mensajes, 417 solicitudes, 14 citas, 16 APU y 11 cotizaciones de prueba. |
| `db.backup-20261017-215444.sqlite3` | Lo mismo hasta el 13-oct, más 288 citas de prueba que ya no están en el anterior (respaldo de `limpiar_agenda`). |
| `db.respaldo.sqlite3`, `db.backup_antes_wal_…`, `db.backup_antes_botium_…` (2), `db.backup_antes_migrar_v2.3_…` | Respaldos de desarrollo de octubre y 1-dic; todo su contenido está en las bases principales (salvo el rol «Trabajador», retirado a propósito). |
| `db.real.copia_20261203_1136.sqlite3` | Copia idéntica de `db.sqlite3` del 3-dic. |
| `..\respaldo_piloto_20261213.sqlite3` | Subconjunto de `db.piloto.corrida1.sqlite3`. |
| `resultados\db_prueba_EV3.sqlite3` y `resultados\_preliminar\…` | Bases de la evaluación EV3 (noviembre). |
| `..\respaldos\antes_postgres_20261215_1956\` | Copia exacta de las 12 bases de la raíz tomada antes de N53. |

## 11. Fase 1 — qué se hizo

**Configuración**
- `config/settings/motor_bd.py` (nuevo): `DB_MOTOR=sqlite|postgres` (vacío = sqlite). Con postgres: `DB_NOMBRE`, `DB_USUARIO`, `DB_CLAVE`, `DB_HOST` (127.0.0.1), `DB_PUERTO` (5432), `CONN_MAX_AGE` 60 s con `CONN_HEALTH_CHECKS` (Waitress usa 8 hilos: como mucho 8 conexiones persistentes), `connect_timeout` 5 s, `application_name=p8`. La base de pruebas `test_p8` se crea desde la plantilla `p8_plantilla_pruebas` (ICU es-CO, igual orden que las reales).
- `config/settings/proteccion_bd.py`: `revisar_postgres`, la guarda equivalente a la de `DJANGO_SQLITE_PATH`. Desarrollo y pruebas nunca usan `p8_produccion*` ni `p8_app_prod`; `p8_produccion_ensayo` solo con `P8_CONFIRMO_BASE_REAL=1`; las pruebas exigen una base `test_*` y su propio rol; el archivo de la tesis no admite comandos que escriben (solo `migrate` con `P8_ESQUEMA_ARCHIVO=1`, para crear su esquema en la Fase 2).
- `requirements.txt`: `psycopg[binary]>=3.2` (3.3.10). No se usa `dj-database-url`: las variables separadas evitan escapar la clave dentro de una URL.
- `.env.example`: variables `DB_*`. `.gitignore`: `*.dump`, `*.n53tmp.sqlite3*`, `migracion_postgres/`, `pruebas_usuarios/`.

**Scripts** (`operacion\postgres\`)
- `crear_bases.ps1` + `postgres_admin.py`: roles y bases, idempotente, `-Seco`, resumen sin claves (roles, dueño, codificación, intercalación, quién puede conectarse, reglas de `pg_hba.conf`). Las claves se piden con `Read-Host -AsSecureString`; al servidor llega el verificador SCRAM-SHA-256 calculado en el equipo, así que ni el registro de PostgreSQL puede mostrar una clave. `-GuardarEnEnv` genera las de `p8_app_dev` y `p8_pruebas` y las escribe en `.env` (ignorado por git), sin tocar `DB_MOTOR`. Permisos: `REVOKE ALL ON DATABASE … FROM PUBLIC`, `REVOKE CREATE ON SCHEMA public FROM PUBLIC`, DML + secuencias para el rol de la aplicación (también para las tablas futuras de `p8_propietario`), `pg_read_all_data` para `p8_respaldo`.
- `migrar_esquema.ps1 -Base <base> [-Seco]`: `migrate --plan`, confirmación y `migrate` con `p8_propietario`.

**Comando `migrar_desde_sqlite`** (`apps/core/migracion_sqlite.py`)
- `--origen`, `--destino`, `--seco`, `--reemplazar` (pide escribir el nombre de la base), `--reporte`, `--semilla`.
- Abre el origen con `mode=ro&immutable=1` (se niega si su `-wal` tiene datos) y se niega a escribir en cualquier SQLite. Si el origen tiene migraciones pendientes, las aplica en una copia tomada con la API de respaldo, en otro proceso, y la borra al terminar.
- Exige destino con el esquema completo de `migrate` y vacío (salvo las tablas que siembra `migrate`: tipos de contenido, permisos, grupos, migraciones).
- Copia todos los modelos (incluidos auth, permisos, grupos, sesiones y el registro del admin) con inserción cruda: conserva claves primarias y relaciones muchos a muchos, sin señales ni `auto_now`. Una sola transacción.
- Secuencias en `max(sqlite_sequence, max(id))`.
- Verifica conteos, SHA-256 por tabla sobre valores normalizados, una muestra al azar campo a campo (también el texto crudo), integridad referencial (`SET CONSTRAINTS ALL IMMEDIATE`), secuencias y el conjunto de migraciones. Cualquier diferencia deshace todo y deja un reporte `_FALLO`.

**Código ajustado** (sección 3)
- `apps/quotations/numero.py`: `select_for_update` en el contador (D11). Prueba de concurrencia en PostgreSQL: 8 hilos × 15 números, 120 únicos.
- `apps/core/respaldo.py`, `respaldar_bd`, `limpiar_agenda`: con PostgreSQL, `pg_dump -Fc` comprobado con `pg_restore --list`; la clave solo en el entorno del proceso hijo.
- `generar_datos_demo_panel`: D13.
- `apps/chatbot/views.py` + `apps/core/utils.recortar_a_max_length`: los textos de la solicitud se recortan a su largo máximo antes de guardar (PostgreSQL rechaza lo que SQLite guardaba entero); el registro dice solo el nombre del campo. Las citas ya se recortaban.
- `operacion\probar.ps1 -Motor postgres`.
- Número de WhatsApp unificado en +57 312 219 8088 (`+573122198088`): `.env.example`, guiones de prueba, pruebas, comentarios, `read2.txt` y documentación. Los resultados y evidencias históricas (`resultados\`, `docs\evidencias\`) se dejan como se registraron.

## 12. Fase 1 — resultados

### 12.1 `db.mejoras.sqlite3` → `p8_desarrollo`

Primero con `--seco` (verificado y deshecho) y después confirmado. Reporte completo:
`..\respaldos\migracion_postgres\migracion_db.mejoras_a_p8_desarrollo_20261215-212712.md` (y `.json`).

- SHA-256 del origen antes y después: `d6b1f00b70550e75a6baa0753237716eb22f5d311f82bcca810b6203412361b1` (sin cambios). Migraciones pendientes en el origen: ninguna.
- **35 de 35 tablas coinciden; 11 817 filas en el origen y 11 817 en el destino.** La columna «Muestra» es el número de filas comparadas campo a campo (todas si son 25 o menos).
- Comprobación independiente después de la copia: 0 claves foráneas huérfanas, 0 restricciones sin validar (36 FK, 23 CHECK, 18 UNIQUE), ninguna secuencia por debajo de su máximo id; base con proveedor ICU, locale `es-CO`.

Los SHA-256 se muestran con sus primeros 16 caracteres; el reporte JSON tiene los completos.

| Tabla | Filas origen | Filas destino | SHA-256 origen | SHA-256 destino | Muestra | Secuencia | ¿Coincide? |
|---|---:|---:|---|---|---:|---:|---|
| django_migrations | 78 | 78 | `4347cc40edaed031` | `4347cc40edaed031` | 25 | 78 | sí |
| chatbot_chatsession | 582 | 582 | `34ee0ed78d9a2171` | `34ee0ed78d9a2171` | 25 | 2188 | sí |
| portal_projectinquiry | 158 | 158 | `63f2bdb0e112c1ce` | `63f2bdb0e112c1ce` | 25 | 597 | sí |
| auth_user | 5 | 5 | `cff5c4429a9e9f67` | `cff5c4429a9e9f67` | 5 | 33 | sí |
| agenda_appointment | 141 | 141 | `8593c1b738959ae1` | `8593c1b738959ae1` | 25 | 448 | sí |
| apu_apu | 12 | 12 | `0dda72efd8106a0b` | `0dda72efd8106a0b` | 12 | 37 | sí |
| catalog_costparameter | 6 | 6 | `38c8d70822b80029` | `38c8d70822b80029` | 6 | 10 | sí |
| apu_apucostparameter | 7 | 7 | `8b204e163a2986a8` | `8b204e163a2986a8` | 7 | 35 | sí |
| catalog_categoriaitem | 8 | 8 | `3ef5607e8c4d4828` | `3ef5607e8c4d4828` | 8 | 15 | sí |
| catalog_catalogitem | 46 | 46 | `69274a10aeb9811c` | `69274a10aeb9811c` | 25 | 49 | sí |
| apu_apuitem | 34 | 34 | `af1c25bb02c09b6a` | `af1c25bb02c09b6a` | 25 | 76 | sí |
| apu_apumedicion | 9 | 9 | `7c63f108a1602da8` | `7c63f108a1602da8` | 9 | 11 | sí |
| auditoria_accesodenegado | 0 | 0 | `e3b0c44298fc1c14` | `e3b0c44298fc1c14` | 0 | 0 | sí |
| auditoria_registroacceso | 74 | 74 | `bda5e8dc89653a56` | `bda5e8dc89653a56` | 25 | 74 | sí |
| auth_group | 3 | 3 | `a57df983ce919837` | `a57df983ce919837` | 3 | 4 | sí |
| django_content_type | 31 | 31 | `fc41c905ec36d871` | `fc41c905ec36d871` | 25 | 31 | sí |
| auth_permission | 124 | 124 | `bb5a6979dc18e80c` | `bb5a6979dc18e80c` | 25 | 124 | sí |
| auth_group_permissions | 0 | 0 | `e3b0c44298fc1c14` | `e3b0c44298fc1c14` | 0 | 0 | sí |
| auth_user_groups | 2 | 2 | `bcd847d8eb19d6f7` | `bcd847d8eb19d6f7` | 2 | 27 | sí |
| auth_user_user_permissions | 92 | 92 | `907707c728dd86b3` | `907707c728dd86b3` | 25 | 92 | sí |
| catalog_pricehistory | 48 | 48 | `645b56077e433182` | `645b56077e433182` | 25 | 48 | sí |
| chatbot_alertaconversacion | 334 | 334 | `44befd0d6d794bc6` | `44befd0d6d794bc6` | 25 | 334 | sí |
| chatbot_chatmessage | 9274 | 9274 | `6f98e0734283372c` | `6f98e0734283372c` | 25 | 28198 | sí |
| chatbot_consumonubedia | 40 | 40 | `98f3ea127a0b40f8` | `98f3ea127a0b40f8` | 25 | 40 | sí |
| chatbot_encuestasatisfaccion | 0 | 0 | `e3b0c44298fc1c14` | `e3b0c44298fc1c14` | 0 | 2 | sí |
| chatbot_eventoalerta | 301 | 301 | `ebfee99d410aa604` | `ebfee99d410aa604` | 25 | 301 | sí |
| chatbot_sugerenciasemanal | 11 | 11 | `1ecb778e0f2fd39e` | `1ecb778e0f2fd39e` | 11 | 11 | sí |
| django_admin_log | 10 | 10 | `44704fab812f9959` | `44704fab812f9959` | 10 | 10 | sí |
| django_session | 107 | 107 | `6e4cc06420136a39` | `6e4cc06420136a39` | 25 |  | sí |
| portal_articuloeducativo | 8 | 8 | `c0f4994675ce17de` | `c0f4994675ce17de` | 8 | 8 | sí |
| portal_galleryproject | 14 | 14 | `2a806a8b9550e27d` | `2a806a8b9550e27d` | 14 | 14 | sí |
| quotations_quotation | 11 | 11 | `ee4d5755d773b10d` | `ee4d5755d773b10d` | 11 | 25 | sí |
| quotations_sequencecounter | 1 | 1 | `4af4061931a349f0` | `4af4061931a349f0` | 1 | 2 | sí |
| requests_mgmt_cambiosolicitud | 0 | 0 | `e3b0c44298fc1c14` | `e3b0c44298fc1c14` | 0 | 0 | sí |
| requests_mgmt_eventosolicitud | 246 | 246 | `7f4bd2b54b537980` | `7f4bd2b54b537980` | 25 | 246 | sí |

### 12.2 Pruebas

Un grupo a la vez, `--parallel 1`, sin nube ni Ollama (`LLM_PROVEEDOR=ninguno`, proveedores falsos en las pruebas). Con PostgreSQL la base de pruebas es `test_p8` (rol `p8_pruebas`, copiada de la plantilla ICU es-CO).

| Grupo | PostgreSQL | SQLite |
|---|---|---|
| `apps.chatbot` | 1 227 OK | 1 227 OK |
| `tests.guiones` | 643 OK | 643 OK |
| `tests.diagnostico` | 33 OK | 33 OK |
| Resto de las apps (`admin_panel`, `agenda`, `apu`, `auditoria`, `catalog`, `core`, `portal`, `quotations`, `requests_mgmt`) | 397 OK, 0 omitidas | 397 OK, 6 omitidas (las que solo corren con PostgreSQL) |
| Seguridad (`apps.chatbot.test_seguridad`, `apps.chatbot.test_limites`) | 50 OK | 50 OK |

Notas:
- La primera corrida del resto de las apps con PostgreSQL tuvo 5 fallas, todas en `apps.core.test_migrar_desde_sqlite`: Django 6 no deja que una prueba se conecte a alias que no declara, y el comando registra los suyos mientras corre. Se corrigió la prueba (los permite solo durante la llamada); el comando no cambió. Con eso, 9/9 y el grupo completo 397/397.
- La primera corrida de `tests.guiones` con SQLite falló en c110 por el número de WhatsApp (319 contra 219); se unificó en 219 y las dos corridas finales pasan.
- Las 6 pruebas que solo corren con PostgreSQL: la copia real de `migrar_desde_sqlite` (5, sobre una base SQLite pequeña con tildes, ñ, emojis, JSON, decimales, fechas con zona, relaciones muchos a muchos y un hueco al final de la numeración) y la concurrencia de la numeración de cotizaciones (8 hilos × 15).

### 12.3 Prueba de humo (servidor de desarrollo en el puerto 8000, `p8_desarrollo`, sin modelo)

Servidor `runserver 127.0.0.1:8000` con `DB_MOTOR=postgres`, `DB_NOMBRE=p8_desarrollo` y `LLM_PROVEEDOR=ninguno` (sin nube ni Ollama; responden las reglas). Peticiones HTTP reales (cookies y CSRF) desde un script fuera del repositorio. **32 de 32 comprobaciones OK.**

| Qué | Resultado |
|---|---|
| Portal: `/`, `/servicios/`, `/proyectos/`, `/contacto/`, `/politica-privacidad/` | 200; el inicio enlaza `wa.me/573122198088` y ya no el número anterior |
| Chat completo con datos ficticios (pintura de paredes, 40 m², solo mano de obra → resumen → autorización → mapa → municipio → zona → referencia → plazo → nombre, celular, correo → perfil → confirmar → franja) | 19 turnos, todos 200; solicitud creada y cita en estado «propuesta» con la franja elegida |
| Cierre y encuesta | Se ofrece al cerrar (`despues_de_envio`); guardada (201) con «ñandú», tildes y un emoji intactos |
| Panel (sesión temporal de un Administrador Principal, borrada al terminar) | Inicio, solicitudes, detalle de la solicitud nueva, búsqueda, tablero, conversaciones, agenda, APU, cotizaciones y encuestas: 200 |
| APU desde la solicitud + línea del catálogo con cantidad decimal (12,50) | Creado y vinculado; detalle 200 |
| Cotización desde el APU («revisar el PDF», sin correo) | `COT-2026-0012`: el contador migrado (11) siguió sin repetir número; PDF de 102 711 bytes (`%PDF`), detalle 200 |
| `encuestas.csv` y `tablero/quejas.csv` | 200; el CSV trae la encuesta con sus caracteres especiales |

Quedan en `p8_desarrollo`, identificadas, las filas de esta prueba y de la exploración previa del flujo sin modelo: 12 conversaciones (252 mensajes), 1 solicitud (#598, «Ana Prueba»), 1 cita, 1 APU (#38), 1 cotización (`COT-2026-0012`) y 1 encuesta. Es la base de desarrollo; se pueden dejar o borrar.

**Actualización (aprobación de la Fase 1):** esas filas se borraron en una sola transacción (11 tablas, 279 filas: 12 conversaciones con sus 252 mensajes, 2 alertas con sus 2 eventos, la encuesta, la solicitud #598 con sus 5 eventos, la cita, el APU #38 con su línea y `COT-2026-0012`) y el PDF de esa cotización. El contador sigue en 12: ese número queda usado. Reporte (solo cifras): `..\respaldos\migracion_postgres\borrado_humo_p8_desarrollo_20261215.json`.

## 13. Fase 2 — qué se hizo

### 13.1 Recortes de texto: nunca en silencio (punto 4 de la aprobación de la Fase 1)

Revisión de los `CharField` que reciben texto del cliente, en las 19 bases distintas (solo lectura). Los campos de texto libre de la solicitud (`descripcion`, `observaciones`, `notas_internas`, `motivo_descarte`) ya eran `TextField`, igual que el mensaje, las notas de la cita y las observaciones de la encuesta (esas se rechazan si pasan de 500, no se recortan): **sin migraciones**. Ningún valor real pasa de su límite; el único recorte real fue un título de cita del piloto (descripción de 188 caracteres → título de 200).

- `apps/core/utils.py`: `marcar_recorte` (corta a `largo − 1` y agrega «…»), `recortar_con_aviso` (lo mismo y una línea en el registro: `recorte modelo=… campo=… largo=… limite=… solicitud=…|sesion=…`, **nunca el texto**) y `recortar_a_max_length`, que ya no recorta los campos con opciones (un valor que no cabe es un error que debe verse).
- Dónde se usa: la solicitud del chat (`cliente_nombre`, `referencia`, `direccion`, `ubicacion_municipio`, `departamento`, `categoria_servicio`, con el id de la conversación); la cita (`titulo` 200 —opción (a), sigue `CharField`—, `ubicacion` 255); el nombre inicial del APU (200); las líneas sugeridas del APU (`servicio` 200, `descripcion_libre` 255); el historial de cambios y eventos de la solicitud (`valor_anterior` 255, `valor_nuevo` 500, `detalle` 255).
- Recortes silenciosos quitados: `extraer_direccion` (`[:255]`), la referencia del validador (`[:255]`), el geocodificador (`[:255]`), `agenda/services.py`, `apu/views.py`, `apu/sugerencias.py`, `requests_mgmt/cambios.py` y `eventos.py`. Los validadores ahora devuelven el texto entero; el recorte se hace (y se registra) al guardar.
- Pruebas: `apps/core/test_recortes.py` (600 caracteres en cada campo: «…», línea del registro sin el texto, guardado real en la base de la batería; los campos de opciones no se recortan y, en PostgreSQL, el valor que no cabe da error).

### 13.2 Archivo de las pruebas con usuarios (D5–D7)

- `operacion\postgres\cargar_archivo_pruebas.ps1` (una sola vez): esquema con `p8_propietario`, copia de prueba (`--seco`), copia real de `db.piloto.corrida1.sqlite3` completo y verificación. Pide las claves de `p8_propietario` y `p8_lectura` con `Read-Host -AsSecureString`.
- `config/settings/proteccion_bd.py`: la única llave para escribir en el archivo sigue siendo `P8_ESQUEMA_ARCHIVO=1`, que vive solo en ese script (y en `migrar_esquema.ps1`); ahora admite `migrate` y `migrar_desde_sqlite` **sin** `--reemplazar` (que además se niega si el destino ya tiene datos). Todo lo demás que escribe se detiene.
- `manage.py verificar_archivo_pruebas --origen … [--probar-lectura]` (solo lee):
  - D6: conversaciones, mensajes, solicitudes y encuestas en la ventana de `resultados/cap3` (10-dic 05:00 a 13-dic 05:00 UTC) y en total, en las dos bases, contra las cifras del inventario (ventana 49 / 1 308 / 27 / 22; total 53 / 1 384 / 29 / 22).
  - D7: CSV de encuestas exportado desde PostgreSQL a `..\respaldos\pruebas_usuarios\` con el mismo código que el panel (`apps/chatbot/encuestas.escribir_csv`, ahora compartido) y comparado byte a byte con el que sale del SQLite (este no se guarda).
  - Rol `p8_lectura`: lee; no puede insertar, modificar, borrar ni crear tablas (error de permisos de PostgreSQL).
  - Reporte con cifras y hashes en `..\respaldos\migracion_postgres\verificacion_p8_pruebas_usuarios_2026_12_*.json`.

### 13.3 Piloto

- `operacion\postgres\cargar_piloto.ps1`: copia `db.piloto.sqlite3` (solo lectura, sin limpiar) a `p8_piloto`; se niega si algo escucha en el puerto del piloto o si el `-wal` tiene datos. Esquema y copia con `p8_propietario`; al final, revisión con `p8_app_piloto` (migraciones exigidas, `migrate --check`, lo que se limpiaría).
- `operacion\start_piloto.ps1 -Motor sqlite|postgres` (por defecto `sqlite`, como antes). El motor lo fija el script, nunca `.env.produccion`. Con `postgres`: `p8_piloto` con `p8_app_piloto` (pide su clave), pregunta si limpiar los datos de pruebas (por defecto no) y, si faltan migraciones, **no arranca** (se aplican con `migrar_esquema.ps1 -Base p8_piloto`, como en D8).
- `operacion\preparar_piloto.py`: `contar-pg`, `limpiar-pg` (una transacción, claves foráneas comprobadas antes de confirmar) y `migraciones-pg`, solo sobre `p8_piloto`. Se agregó `chatbot_encuestasatisfaccion` a las tablas que se limpian: faltaba desde N50 y en SQLite (sin claves foráneas activas) dejaba encuestas huérfanas en la copia.

### 13.4 Respaldo diario de PostgreSQL (D9, D12)

- `operacion\postgres\respaldo_pg.py` (sin Django) y `respaldo_postgres.ps1` (lo corre la tarea):
  - Rol `p8_respaldo`; la clave solo en `pgpass.conf`.
  - Cada base que exista de `p8_produccion`, `p8_desarrollo`, `p8_piloto` y `p8_pruebas_usuarios_2026_12`: en una transacción `REPEATABLE READ` de solo lectura se exporta la instantánea, se toma la huella (filas y md5 de cada tabla) y `pg_dump --format=custom --snapshot` copia esa misma instantánea. El `.dump` se escribe como `.tmp`, se revisa con `pg_restore --list` y solo entonces toma su nombre; al lado, un `.json` con la huella, el tamaño y el SHA-256 (sin datos).
  - `pg_dumpall --globals-only --no-role-passwords` (roles y permisos; se descarta si trajera claves).
  - Retención: 14 diarios + el primero de cada uno de los últimos 6 meses.
  - `RESPALDO_DESTINO_EXTERNO` (variable de entorno o línea de `.env.produccion`; vacía por ahora): si está vacía, aviso en el registro y sigue; si tiene valor, copia lo nuevo, comprueba el SHA-256 y aplica la misma retención.
  - Carpeta `C:\p8_datos\respaldos\postgres\<base>\` (`RESPALDO_PG_DIR`); registro `logs_produccion\respaldo_postgres.log`.
- `respaldo_postgres.ps1 -Restaurar` (prueba de restauración, a mano): crea `p8_restauracion_prueba` desde `p8_plantilla_pruebas` con el rol `p8_pruebas` (de `.env`), restaura el último `.dump` de cada base, compara la huella con la del `.json` y borra la base.
- `programar_respaldo_postgres.ps1 [-Hora 02:30]`: tarea «p8 Respaldo PostgreSQL», con la sesión del usuario y `StartWhenAvailable`. Es aparte de «p8 Respaldo diario» (la base SQLite de producción); en el corte se decide si se unen.
- `configurar_pgpass.ps1 [-SoloRevisar]`: escribe la línea de `p8_respaldo` en `%APPDATA%\postgresql\pgpass.conf` (conserva y avisa de otras líneas), quita la herencia, deja control total solo al usuario de Windows y muestra los permisos (nunca la clave).
- Pruebas: `tests/diagnostico/test_respaldo_pg.py` (retención, aviso del destino externo, copia externa, huellas, escapes de `pgpass.conf` y permisos reales de un archivo temporal).

## 14. Fase 2 — resultados (16-dic-2026)

### 14.1 Cargas (scripts corridos por el dueño; claves pedidas con `Read-Host`)

| Origen (solo lectura) | Destino | Tablas | Filas | Diferencias | SHA-256 del origen, antes = después |
|---|---|---:|---:|---|---|
| `db.piloto.corrida1.sqlite3` (completo) | `p8_pruebas_usuarios_2026_12` | 35 | 2 235 | 0 | `33755da6315402828cd131587a69a470b6d7c41af13fc8067a7e9ca2ccad8b66` |
| `db.piloto.sqlite3` (piloto detenido, sin limpiar) | `p8_piloto` | 35 | 666 | 0 | `f2c846c745a55d57a0b39fd5a7111ac08fedb10a030b5e4ace5e347aaa982ddd` |

Ninguno de los dos orígenes necesitó migraciones en una copia temporal. Antes de cada copia real corrió la copia de prueba (`--seco`) con el mismo resultado. Reportes: `..\respaldos\migracion_postgres\migracion_db.piloto.corrida1_a_p8_pruebas_usuarios_2026_12_20261216-001255.*` y `migracion_db.piloto_a_p8_piloto_20261216-001359.*`.

### 14.2 Verificación del archivo (D6, D7)

| Cifra | Ventana 10-dic 05:00 a 13-dic 05:00 UTC (SQLite / PostgreSQL) | Total (SQLite / PostgreSQL) | Esperado |
|---|---|---|---|
| Conversaciones | 49 / 49 | 53 / 53 | 49 · 53 |
| Mensajes | 1 308 / 1 308 | 1 384 / 1 384 | 1 308 · 1 384 |
| Solicitudes | 27 / 27 | 29 / 29 | 27 · 29 |
| Encuestas | 22 / 22 | 22 / 22 | 22 · 22 |

- CSV de encuestas exportado desde `p8_pruebas_usuarios_2026_12`: 22 filas, **idéntico byte a byte** al que sale del SQLite con el mismo código. Archivo: `..\respaldos\pruebas_usuarios\encuestas_p8_pruebas_usuarios_2026_12_20261216-001305.csv` (datos personales: fuera del repositorio; se borra solo si el dueño lo confirma, D14).
- Rol `p8_lectura`: lee las encuestas; insertar, modificar, borrar y crear tablas → error de permisos. Reporte: `verificacion_p8_pruebas_usuarios_2026_12_20261216-001305.json`.

### 14.3 Piloto

- `p8_piloto` cargado y revisado con `p8_app_piloto` (migraciones exigidas y `migrate --check` OK). El piloto no se reinició; el próximo arranque lo hace el dueño con `start_piloto.ps1 -Motor postgres`.
- `start_piloto.ps1 -Motor postgres -Seco` probado antes de la carga: no toca `db.piloto.sqlite3` ni el puerto 8766.

### 14.4 Respaldo (D9, D12)

- `pgpass.conf` (`%APPDATA%\postgresql\pgpass.conf`): una sola entrada de permisos, `LAPTOP-99MECLN4\Juan Jose:(F)`, sin herencia (`configurar_pgpass.ps1 -SoloRevisar`).
- Tarea «p8 Respaldo PostgreSQL» registrada: diaria a las 02:30, con la sesión del usuario, `StartWhenAvailable`. Ejecución manual (`Start-ScheduledTask`) el 16-dic 00:14: resultado 0.

| Base | Archivo | Bytes | Tablas | Filas |
|---|---|---:|---:|---:|
| `p8_produccion` | (no existe todavía; se omite sin error) | – | – | – |
| `p8_desarrollo` | `p8_desarrollo-20261216-001448.dump` | 564 727 | 35 | 11 818 |
| `p8_piloto` | `p8_piloto-20261216-001448.dump` | 179 319 | 35 | 666 |
| `p8_pruebas_usuarios_2026_12` | `p8_pruebas_usuarios_2026_12-20261216-001448.dump` | 312 195 | 35 | 2 235 |
| roles y permisos | `_globales\globales-20261216-001448.sql` (sin claves) | | | |

  Aviso registrado: `RESPALDO_DESTINO_EXTERNO` vacía (los respaldos quedan solo en este equipo).
- Prueba de restauración (`respaldo_postgres.ps1 -Restaurar`): las tres bases restauradas en `p8_restauracion_prueba` son **idénticas a la huella** tomada al respaldar (filas y md5 de cada una de las 35 tablas); la base temporal quedó borrada. Detalle: `C:\p8_datos\respaldos\postgres\_restauraciones\restauracion-20261216-001505.json`.
- `p8_desarrollo` tiene 11 818 filas y no 11 817 como al migrar: la diferencia es una sugerencia semanal (`chatbot_sugerenciasemanal` #12, semana del 14-dic) que el tablero del panel generó durante la prueba de humo de la Fase 1. No estaba en la lista de filas a borrar; se deja hasta que el dueño decida.

### 14.5 Pruebas

Grupos completos, uno a la vez (`--parallel 1`), con el código final de la Fase 2 y después de las cargas:

| Grupo | PostgreSQL | SQLite |
|---|---|---|
| `apps.chatbot` | 1 227 OK | 1 227 OK |
| `tests.guiones` | 643 OK | 643 OK |
| `tests.diagnostico` | 47 OK | 47 OK (1 omitida: limpieza real del piloto, solo PostgreSQL) |
| Resto de las apps | 408 OK | 408 OK (8 omitidas: las que solo corren con PostgreSQL) |
| Seguridad (`test_seguridad`, `test_limites`) | 50 OK | 50 OK |

Nuevas en esta fase: `apps.core.test_recortes` (7), `verificar_archivo_pruebas` en `apps.core.test_migrar_desde_sqlite` (2, con PostgreSQL), la carga inicial del archivo en `apps.core.test_proteccion_bd`, `tests.diagnostico.test_respaldo_pg` (12) y `tests.diagnostico.test_preparar_piloto` (2 más).

### 14.6 Archivos SQLite

Los 38 `.sqlite3` del inventario están idénticos a la línea base de la Fase 0 (tamaño y SHA-256) y no quedó ninguna copia temporal (`*.n53tmp.sqlite3*`).

## 15. Aprobación de la Fase 2 (16-dic-2026) y lo que se hizo con cada respuesta

1. **Sugerencia semanal #12 de `p8_desarrollo`:** borrada en una transacción (regla S6, semana del 14-dic, creada por el tablero en la prueba de humo de la Fase 1). Sugerencias: 12 → 11; `p8_desarrollo` vuelve a 11 817 filas, como al migrar. Reporte: `..\respaldos\migracion_postgres\borrado_sugerencia12_p8_desarrollo_20261216.json`.
2. **El CSV de encuestas y los reportes de migración se quedan** en `..\respaldos\` (evidencia del trabajo de grado). Otros archivos intermedios con datos personales, para que el dueño decida (no se borró nada):

   | Ruta | Tamaño | Qué es |
   |---|---:|---|
   | `..\respaldos\antes_postgres_20261215_1956\` (12 `.sqlite3`) | 93 143 040 bytes en total | Copias de las bases tomadas antes de empezar la migración (producción, mejoras, piloto, corrida 1 y respaldos de octubre). Recomendación: conservarlas al menos hasta que el corte esté aprobado y la copia externa funcione. |

   Lo demás que quedó fuera del repositorio **no tiene datos personales**: las carpetas `%TEMP%\n53_prueba_*` y `%TEMP%\tmp*\` son bases sintéticas de las pruebas automáticas (Windows no dejó borrar algunas al terminar), y la carpeta de trabajo de la migración solo tiene scripts, cifras y hashes. `..\respaldos\migracion_postgres\tmp\` está vacía.
3. **`RESPALDO_DESTINO_EXTERNO`** la define el dueño antes del corte: cómo configurarla en 17.1; es un paso obligatorio previo al corte (17.0).
4. **Tarea «p8 Respaldo PostgreSQL»:** ya tenía las opciones pedidas; no hubo que cambiarla. Configuración final:

   | Ajuste | Valor |
   |---|---|
   | Disparador | diario, 02:30, habilitado |
   | `StartWhenAvailable` (corre en cuanto se pueda si se perdió una ejecución) | **True** |
   | `DisallowStartIfOnBatteries` (no arrancar con batería) | **False** (arranca con batería) |
   | `StopIfGoingOnBatteries` (detenerse al pasar a batería) | **False** (sigue con batería) |
   | Límite de ejecución | 2 horas |
   | Instancias múltiples | `IgnoreNew` |
   | Cuenta | `Juan Jose`, sesión interactiva, privilegios limitados (sin guardar la clave de Windows) |
   | Última ejecución automática | 16-dic 02:30, resultado 0 |

## 16. Fase 3 — qué se hizo

- **`operacion\_entorno.ps1`:** solo `.env.produccion` decide la base. Antes de leerlo se descartan las variables `DB_*` y `DJANGO_SQLITE_PATH` que traiga la terminal (así una terminal de desarrollo con `DB_MOTOR=postgres` no cambia producción; probado). `DB_MOTOR` vacío o ausente = `sqlite`; un valor distinto de `sqlite`/`postgres` detiene el arranque; con `postgres` exige `DB_NOMBRE` y `DB_USUARIO`. Trae la función `Leer-Clave` (`Read-Host -AsSecureString`).
- **`operacion\start_produccion.ps1` (D8):** con `DB_MOTOR=sqlite` hace exactamente lo de siempre (`migrate --noinput` sobre `db.sqlite3`). Con `postgres`: solo acepta `p8_produccion`; pide la clave de `DB_USUARIO` (`p8_app_prod`) si `.env.produccion` no trae `DB_CLAVE`; corre `migrate --check` y, si hay migraciones pendientes o no hay conexión, **no arranca** y dice que se apliquen con `operacion\postgres\migrar_esquema.ps1 -Base p8_produccion`. La clave vive solo en el proceso del script y en Waitress, y se borra al salir.
- **`operacion\postgres\cargar_produccion.ps1 -Base p8_produccion_ensayo|p8_produccion`:** un solo script para el ensayo y para el corte (el corte repite un camino ya probado). Se niega si algo escucha en el puerto 8765 o si `db.sqlite3-wal` tiene datos; esquema con `p8_propietario` (plan y confirmación), copia de prueba (`--seco`), copia real con confirmación, `migrate --check` con `p8_app_prod`, y SHA-256 de `db.sqlite3` antes y después (debe ser igual). Las 10 migraciones pendientes de `db.sqlite3` se aplican en una copia temporal (`..\respaldos\migracion_postgres\tmp`) que se borra al final. `-Reemplazar` solo con el ensayo.
- **`config\settings\ensayo_produccion.py`:** los ajustes de producción (HTTPS, cookies seguras, registro), pero solo con `p8_produccion_ensayo`, **sin enviar correos** (backend en memoria) y con `media/` en `..\respaldos\migracion_postgres\media_ensayo` (el PDF de la prueba no cae en la carpeta real).
- **`operacion\postgres\humo_ensayo.ps1` + `humo_ensayo.py`:** con `p8_app_prod` sobre el ensayo: `migrate --check`, `check --deploy`, `collectstatic` y Waitress con los parámetros de producción en `127.0.0.1:8767` (sin túnel; nunca 8765 ni 8766). Recorre por HTTP real, con `X-Forwarded-Proto: https` como `cloudflared`: portal, redirección a HTTPS y HSTS, chat por reglas hasta la cita, encuesta (ñ, tildes y emoji), panel con una sesión temporal de un Administrador Principal, APU, cotización (el número sigue al contador de producción +1, con `select_for_update`), PDF (en la carpeta del ensayo) y los CSV. Datos ficticios («Ana Ensayo»); reporte JSON sin datos personales en `..\respaldos\migracion_postgres\`. Al terminar detiene Waitress y borra `media_ensayo`.
- **Respaldo:** `respaldo_pg.py` ahora también guarda **`media/`** (PDF de cotizaciones y fotos) en `C:\p8_datos\respaldos\postgres\_media\media-<sello>.zip`, revisado con `testzip` antes de tomar su nombre, con `.json` (archivos, bytes, SHA-256), la misma retención y la copia externa verificada. Con eso la tarea «p8 Respaldo PostgreSQL» cubre todo lo de producción después del corte. La prueba de restauración revisa también el último zip, y `respaldo_postgres.ps1 -Restaurar` acepta `-Base` y `-Desde <carpeta>` (restaurar desde la copia externa). Además, el borrado de la base temporal se reintenta (hasta 1 minuto): justo después de una restauración grande el autovacuum de PostgreSQL puede estar trabajando en ella, y el rol de pruebas no puede detenerlo. Ese caso apareció al probar el respaldo con `media/` y quedó corregido.
- Prueba manual del 16-dic 08:11: respaldo con resultado 0 (`media`: 2 499 archivos, 93 MB) y prueba de restauración OK (tres bases idénticas a su huella y `media` íntegro).
- Antes de entregar el ensayo, `humo_ensayo.py` se probó con los ajustes de producción sobre una base temporal (`test_p8_humo`, copia de `db.mejoras.sqlite3` hecha con el rol de pruebas): 34/34; la base y la carpeta de la prueba se borraron.
- Pruebas nuevas: `tests.diagnostico.test_ensayo_produccion` (3) y, en `tests.diagnostico.test_respaldo_pg`, el zip de `media`, su revisión, el reintento del borrado y la base sin tablas (4).

## 17. Guía de corte de producción a PostgreSQL (la ejecuta el dueño)

Todo lo de esta sección lo corre el dueño, en una ventana de PowerShell propia desde `C:\Users\Juan Jose\Documents\p8\Web_p8`. Las claves se piden con `Read-Host` y no se guardan.

### 17.0 Requisitos previos (días antes; producción puede seguir funcionando)

- [ ] **Obligatorio: copia de respaldos fuera del equipo.** `RESPALDO_DESTINO_EXTERNO` configurada y comprobada (17.1). Sin esto no se hace el corte: los respaldos quedarían solo en este disco.
- [ ] Ensayo aprobado: sección 18 sin fallas (copia verificada y prueba de humo).
- [ ] `p8_produccion` existe vacía y `p8_app_prod` tiene clave: `operacion\postgres\crear_bases.ps1 -Bases p8_produccion_ensayo,p8_produccion` (ya hecho para el ensayo).
- [ ] Opcional, para acortar la ventana: crear el esquema de `p8_produccion` antes (`operacion\postgres\migrar_esquema.ps1 -Base p8_produccion`). La base sigue vacía; la copia de datos se hace en la ventana.
- [ ] Tener a mano las líneas de 17.2 (todavía **no** agregarlas a `.env.produccion`).
- [x] PDF de `media/` (18.6, 16-dic): los 8 de producción repuestos y los de prueba sin referencia movidos a un zip fuera del repositorio.
- [ ] Avisar a los usuarios del panel de la ventana de mantenimiento.

### 17.1 Cómo configurar `RESPALDO_DESTINO_EXTERNO`

1. Elegir el destino: una carpeta en un **disco externo** que se conecte a diario (recomendado, cifrado con BitLocker To Go) o una unidad de red. Los respaldos tienen datos personales (Ley 1581): si se elige una carpeta sincronizada con un servicio en la nube, eso es una transferencia a un tercero y debe quedar cubierta por la política de privacidad de la empresa.
2. Crear la carpeta, por ejemplo `E:\p8_respaldos`.
3. Agregar a `.env.produccion` la línea `RESPALDO_DESTINO_EXTERNO=E:\p8_respaldos` (sin comillas). La lee la tarea de respaldo aunque producción siga en SQLite.
4. Probar a mano: `Start-ScheduledTask -TaskName 'p8 Respaldo PostgreSQL'` y, al terminar, `Get-Content logs_produccion\respaldo_postgres.log -Tail 12`. Debe aparecer `Copia externa: N archivos en E:\p8_respaldos` y `Resultado: OK`; ya no debe aparecer el aviso de la variable vacía. El script compara el SHA-256 de cada `.dump` y `.zip` copiado y aplica la misma retención (14 + 6) en el destino.
5. Probar que la copia externa se puede restaurar: `operacion\postgres\respaldo_postgres.ps1 -Restaurar -Desde E:\p8_respaldos` → `Resultado de la restauración: OK`.
6. Si el disco no está conectado a las 02:30, la tarea termina con código 1 y el registro dice `ERROR en la copia externa`; los respaldos locales sí quedan. Con `StartWhenAvailable`, si el equipo estaba apagado, la tarea corre al encenderlo.

### 17.2 Líneas para `.env.produccion` (las agrega el dueño en el paso C4)

```
# N53: base de datos PostgreSQL (corte de producción)
DB_MOTOR=postgres
DB_NOMBRE=p8_produccion
DB_USUARIO=p8_app_prod
DB_HOST=127.0.0.1
DB_PUERTO=5432
DB_CONN_MAX_AGE=60
DB_CONNECT_TIMEOUT=5
```

- `DB_CLAVE` **no** va: `start_produccion.ps1` pide la clave de `p8_app_prod` en cada arranque. Si el dueño prefiere arrancar sin escribirla, puede agregar `DB_CLAVE=...` (el archivo está ignorado por git), sabiendo que la clave queda en texto plano en el disco.
- La línea `DJANGO_SQLITE_PATH=` (vacía) se deja como está: es la de la vuelta atrás.
- `RESPALDO_DESTINO_EXTERNO=...` ya debe estar desde 17.1.

### 17.3 Ventana de corte (unos 30 minutos)

| Paso | Qué hacer | Tiempo |
|---|---|---|
| C1 | Detener producción con Ctrl+C en su ventana. Comprobar: `Get-NetTCPConnection -LocalPort 8765 -State Listen` no devuelve nada y `(Get-Item db.sqlite3-wal).Length` es 0 (si no, arrancar y detener producción otra vez). | 1 min |
| C2 | Punto de vuelta atrás: `powershell -ExecutionPolicy Bypass -File operacion\respaldo_diario.ps1` (respaldo de `db.sqlite3` con la API de SQLite y `media-*.zip` en `C:\p8_datos\respaldos`) y anotar `(Get-FileHash db.sqlite3).Hash`. | 1–2 min |
| C3 | Copia: `powershell -ExecutionPolicy Bypass -File operacion\postgres\cargar_produccion.ps1 -Base p8_produccion` (clave de `p8_propietario`, confirmar el esquema y la copia; luego la clave de `p8_app_prod`). Debe terminar en `OK: p8_produccion cargada y verificada; db.sqlite3 sin cambios`. Si falla, no se cargó nada: ir a 17.4 (vuelta atrás) sin tocar `.env.produccion`. | 3–5 min |
| C4 | Agregar a `.env.produccion` las líneas de 17.2. | 1 min |
| C5 | Arrancar: `powershell -ExecutionPolicy Bypass -File operacion\start_produccion.ps1`. Pide la clave de `p8_app_prod`, muestra `== Base: PostgreSQL p8_produccion …` y `OK: esquema al dia.`, y luego la URL pública. | 2 min |
| C6 | Prueba de humo en producción (sin crear cotizaciones, para no gastar números): portada y servicios; el chat responde dos o tres mensajes; entrar al panel; abrir la lista de solicitudes y una solicitud real; abrir el PDF de una cotización existente; tablero; descargar el CSV de encuestas. | 10–15 min |
| C7 | Respaldo de la base nueva: `Start-ScheduledTask -TaskName 'p8 Respaldo PostgreSQL'`; en el registro debe aparecer `p8_produccion: p8_produccion-….dump` y `Copia externa`. Luego `operacion\postgres\respaldo_postgres.ps1 -Restaurar -Base p8_produccion` → `OK`. | 3–5 min |
| C8 | Decidir: si todo está bien, el corte queda hecho. Si algo falla, 17.4. | – |

### 17.4 Vuelta atrás

1. Detener producción (Ctrl+C).
2. En `.env.produccion`, cambiar `DB_MOTOR=postgres` por `DB_MOTOR=sqlite` (o borrar la línea). Las demás líneas `DB_*` se pueden dejar: con `sqlite` no se usan.
3. `operacion\start_produccion.ps1`: vuelve a `db.sqlite3`. Ojo: como en cualquier arranque con SQLite, `start_produccion.ps1` aplica a `db.sqlite3` las 10 migraciones que tiene pendientes. Si se quiere `db.sqlite3` exactamente como estaba, restaurar antes el respaldo del paso C2 (sección 6 de `read2.txt`).
4. Datos: hasta C8, `db.sqlite3` tiene todo (producción estuvo detenida y no se escribió en PostgreSQL más que la prueba de humo). Si la vuelta atrás ocurre **después** de reabrir, lo que se haya registrado en `p8_produccion` desde el corte (conversaciones, solicitudes, cotizaciones) **no está** en `db.sqlite3`: hay que pasarlo a mano o decidir antes de volver. Por eso la decisión se toma en C8, dentro de la ventana.
5. `p8_produccion` no se borra: queda para revisar qué falló.

### 17.5 Después del corte

- Revisar a diario, la primera semana, `logs_produccion\respaldo_postgres.log` (`p8_produccion`, `media`, `Copia externa`, `Resultado: OK`).
- Prueba de restauración una vez por semana (`respaldo_postgres.ps1 -Restaurar`), y siempre después de cambiar algo del respaldo.
- La tarea «p8 Respaldo diario» (SQLite) ya no hace falta: «p8 Respaldo PostgreSQL» respalda la base y `media/`. `respaldo_diario.ps1` queda para la vuelta atrás.
- `db.sqlite3` queda como archivo de solo lectura (no se borra).
- `p8_produccion_ensayo` y los reportes del ensayo se borran solo cuando el dueño lo confirme (D14). Para borrar la base: `& 'C:\Program Files\PostgreSQL\18\bin\psql.exe' -h 127.0.0.1 -U postgres -c "DROP DATABASE p8_produccion_ensayo"`.
- Las migraciones futuras ya no se aplican solas: después de actualizar el código, si `start_produccion.ps1` se detiene por migraciones pendientes, correr `operacion\postgres\migrar_esquema.ps1 -Base p8_produccion` y volver a arrancar.

## 18. Fase 3 — resultados del ensayo (16-dic-2026)

El dueño corrió los tres pasos sin errores, con producción detenida durante la copia: `crear_bases.ps1 -Bases p8_produccion_ensayo,p8_produccion`, `cargar_produccion.ps1 -Base p8_produccion_ensayo` y `humo_ensayo.ps1`.

### 18.1 Copia `db.sqlite3` → `p8_produccion_ensayo`

- 35 tablas, **10 201 filas** en el origen y en el destino; las 35 coinciden (filas, SHA-256 de todas las filas, muestra campo por campo y secuencias). Copia de prueba (`--seco`) con el mismo resultado.
- `db.sqlite3` sin cambios: SHA-256 `516138a628f8d147574c0a59d5ec49cdb5a60c146ed0e258ebfd7894741deba0` antes y después, igual a la línea base de la Fase 0.
- Las 10 migraciones pendientes (chatbot 0008–0015, portal 0018, requests_mgmt 0005) se aplicaron en la copia temporal, que se borró (`..\respaldos\migracion_postgres\tmp\` vacía). Por eso la huella de `django_migrations` cambia entre la copia de prueba y la real (las fechas de aplicación de esas 10 son distintas en cada copia temporal); en cada una, origen y destino coinciden.
- Cifras principales: 458 conversaciones, 8 626 mensajes, 123 solicitudes, 123 citas, 13 APU, 12 cotizaciones (contador 2026 en 12), 169 eventos de solicitudes, 5 usuarios, 88 sesiones.
- Reportes: `migracion_db_a_p8_produccion_ensayo_20261216-083649.*` (prueba) y `…-083659.*` (real).

### 18.2 Prueba de humo (`humo_ensayo.ps1`, 127.0.0.1:8767, rol `p8_app_prod`)

**34 de 34 comprobaciones OK**: `migrate --check` y `check --deploy` (solo los 3 avisos que producción ya tenía), portal, redirección a HTTPS y HSTS, chat por reglas en 19 turnos hasta la solicitud (#563) y la cita (#431), encuesta con ñ, tildes y emoji, nueve páginas del panel, búsqueda, APU (#39) con cantidad decimal, cotización **COT-2026-0013** (el contador siguió de 12 a 13 con `select_for_update`), PDF en la carpeta del ensayo (borrada al final; `media/` real sin cambios), CSV de encuestas y de quejas, y la sesión temporal del panel borrada. Sin correos (ajustes del ensayo). En el registro de Waitress solo aparece el aviso del geocodificador (`GEOCODER_CONTACTO` vacío), igual que en producción hoy. Reporte: `humo_ensayo_20261216-083757.json`.

Las filas de la prueba (Ana Ensayo) quedan en `p8_produccion_ensayo`, que no es la base del corte: `p8_produccion` se carga de nuevo desde `db.sqlite3`.

### 18.3 Tiempos

| Paso | Medido en el ensayo |
|---|---|
| Copia de prueba + copia real (desde que termina la de prueba hasta el reporte de la real) | 10 s (reportes de las 08:36:49 y 08:36:59) |
| Prueba de humo completa (Waitress arriba → reporte) | 25 s (08:37:38 → 08:38:03) |

El dueño no anotó el total de `cargar_produccion.ps1` con las confirmaciones y las claves; por las cifras, C3 de la guía cabe holgado en los 3–5 minutos previstos, y la ventana sigue estimada en unos 30 minutos (la mayor parte es la prueba de humo manual, C6).

### 18.4 Hallazgos del cierre de la fase (corregidos o para decidir)

1. **Respaldo con `p8_produccion` vacía (corregido).** Desde que existe `p8_produccion` (sin tablas hasta el corte), la tarea terminaba con error (`pg_restore --list` sin datos): lo habría hecho esta noche. Ahora una base sin tablas se omite con aviso; corrida manual de las 08:41: resultado 0.
2. **Las pruebas automáticas escribían PDF en `media/` (corregido).** `media/` es la carpeta real de producción: cada corrida de las pruebas dejaba ahí PDF ficticios. Ahora, en pruebas, `MEDIA_ROOT` es una carpeta temporal que se borra al terminar (`config/settings/development.py`; prueba `MediaEnPruebasTests`). Comprobado: `apps.quotations` completo sin cambiar `media/`.
3. **PDF de prueba acumulados en `media/cotizaciones/2026/` (para decidir).** De 2 545 archivos, solo 5 están referenciados por alguna base (`db.sqlite3`, `db.mejoras`, piloto, corrida 1, `p8_desarrollo`); los **2 540 restantes (93 984 793 bytes, del 8-nov al 16-dic)** no los referencia ninguna base y son de las pruebas. Entran en el respaldo diario (unos 94 MB por día). No se borró nada. → Resuelto en 18.6.
4. **Faltan 8 PDF de cotizaciones reales de producción (para decidir).** `db.sqlite3` referencia COT-2026-0002 a 0009 (octubre), pero esos archivos ya no están en `media/` (viene de antes de N53). Los 8 están en `C:\p8_datos\respaldos\media-20261030-201601.zip` (respaldo SQLite del 30-oct). Sin ellos, el panel no puede abrir esos PDF; conviene reponerlos antes del corte para que entren en el respaldo de PostgreSQL. → Resuelto en 18.6.

### 18.5 Pruebas por grupos y huellas (después de las correcciones de 18.4)

| Grupo | PostgreSQL (`p8_pruebas`) | SQLite |
|---|---|---|
| chatbot | 1 227 OK (587 s) | 1 227 OK (523 s) |
| guiones | 643 OK (1 353 s) | 643 OK (1 301 s) |
| diagnostico | 54 OK (11 s) | 54 OK, 1 omitida (9 s) |
| resto_apps | 408 OK (457 s) | 408 OK, 8 omitidas (439 s) |
| seguridad | 50 OK (23 s) | 50 OK (22 s) |

Las omitidas en SQLite son las marcadas «solo con DB_MOTOR=postgres» (copia desde SQLite, numeración con bloqueo, piloto). Al terminar, `media/` sigue con 2 545 archivos: las pruebas ya no escriben en él.

Huellas: **38 de 38 `.sqlite3` iguales** (tamaño y SHA-256) frente al inventario de la Fase 0; `db.sqlite3` = `516138a6…deba0`. No quedan copias temporales (`*n53tmp*`).

### 18.6 PDF de `media/` (16-dic, después de aprobar la Fase 3)

1. **Reposición.** Desde `C:\p8_datos\respaldos\media-20261030-201601.zip`, con el nombre exacto que guarda `db.sqlite3` y sin sobrescribir (apertura exclusiva): COT-2026-0002, 0003, 0004, `0005_3whhK8N`, 0006, 0007, `0008_s8lbYkJ` y `0009_SJrZACR` (8 archivos, 102 874 a 104 904 bytes cada uno, CRC del zip correcto y cabecera `%PDF`). Ahora **las 12 referencias de `db.sqlite3` apuntan a un archivo existente**. Reporte: `..\respaldos\migracion_postgres\reposicion_pdf_produccion_20261216.json`.
2. **PDF de prueba sin referencia.** Se buscaron rutas `cotizaciones/` y `projects/` en todas las columnas de texto de los 19 `.sqlite3` distintos y de `p8_desarrollo`, `p8_piloto`, `p8_pruebas_usuarios_2026_12`, `p8_produccion_ensayo` y `p8_produccion` (solo lectura; rol `p8_respaldo`): 23 rutas distintas. De los 2 553 archivos de `media/cotizaciones/2026/`, 14 están referenciados y se quedan; los **2 539 restantes (93 882 221 bytes)** se guardaron en `..\respaldos\media_huerfanos_20261216.zip` (93 992 453 bytes), se comprobó el zip (`testzip`, 2 539 entradas, mismo total de bytes y mismo CRC por archivo) y solo después se quitaron de `media/`. Reporte: `..\respaldos\migracion_postgres\huerfanos_media_20261216.json`. (En 18.4 se contaron 5 referenciados y 2 540 sin referencia; este recuento, con todas las bases, da 6 y 2 539 antes de la reposición.)
3. **Respaldo y restauración.** Tarea a mano a las 10:04: resultado 0; `media-20261216-100430.zip` con 14 archivos y 1 345 462 bytes (antes, 2 545 archivos y 94 511 126 bytes). `respaldo_postgres.ps1 -Restaurar`: las tres bases idénticas a su huella y el zip de `media` íntegro (`restauracion-20261216-100442.json`).
4. 38 de 38 `.sqlite3` siguen iguales (tamaño y SHA-256).

Quedan 9 rutas referenciadas sin archivo, todas de bases de prueba o de ensayo (`p8_desarrollo`, `p8_produccion_ensayo`, piloto): COT-2026-0010_zOyXQPy y COT-2026-0013 a 0019. Ninguna es de `db.sqlite3`.
