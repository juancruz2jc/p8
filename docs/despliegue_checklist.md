# Checklist de despliegue — rama modo-conductor (N15–N24)

> Solo documentación. Nada de esto se aplicó en producción. Seguir el orden y
> marcar cada casilla. Si un paso falla, parar y restaurar la copia (paso 1).

## 0. Antes de empezar

- [ ] Ventana sin clientes en el chat (el arranque migra la base).
- [ ] Código de la rama ya revisado y con sus commits (esta lista no hace commits).
- [ ] Pruebas en verde en el equipo de desarrollo, por grupos y de uno en uno:
  - `python manage.py test apps.chatbot --parallel 1`
  - `python manage.py test tests.guiones --parallel 1`
  - `python manage.py test apps.admin_panel apps.agenda apps.apu apps.auditoria apps.catalog apps.core apps.portal apps.quotations apps.requests_mgmt --parallel 1`
- [ ] Detener el sistema en producción (Ctrl+C en la ventana de
  `operacion\start_produccion.ps1`).

## 1. Copia de seguridad previa (obligatoria)

`operacion\start_produccion.ps1` corre `migrate --noinput` y `collectstatic`
**al arrancar**. Por eso la copia va antes de traer el código nuevo y antes de
arrancar.

- [ ] Con el sistema detenido y los settings de producción:
  `python manage.py respaldar_bd --incluir-media`
  (usa la API de respaldo de SQLite; no copiar `db.sqlite3` a mano: con WAL,
  parte de los datos está en `db.sqlite3-wal`).
- [ ] Comprobar que se crearon `db-AAAAMMDD-HHMMSS.sqlite3` y
  `media-AAAAMMDD-HHMMSS.zip` y anotar sus nombres aquí: ______________________
- [ ] Copiar ese respaldo también a un USB (contiene datos personales: no a una
  carpeta compartida).
- [ ] Copia de `.env.produccion` (sin mostrar ni pegar claves en ningún lado).

## 2. Ver qué migraciones faltan en producción

La lista real la da la base de producción, no este documento:

- [ ] `python manage.py showmigrations` con los settings de producción. Anotar
  todas las que salgan con `[ ]`.

Migraciones de la rama que se espera ver pendientes (todas de esquema: ninguna
tiene `RunPython`, ninguna mueve datos):

| App | Migración | Qué hace |
|---|---|---|
| chatbot | 0008_origen_respaldo_y_motivo_descarte | Campo de origen del respaldo y motivo de descarte |
| chatbot | 0009_consumo_tokens_nube | Consumo de tokens de la nube (tabla + campos) |
| chatbot | 0010_alertas_conversacion | Alertas de conversación (tablas, campos, restricción) |
| chatbot | 0011_tablero_gestion | Tablero de gestión (tabla + campos) |
| chatbot | 0012_etiquetas_origen_respaldo | Etiquetas del origen de la respuesta |
| chatbot | 0013_llamadas_modelo | Llamadas al modelo por mensaje |
| chatbot | 0014_eventos_turno | Eventos del turno (traza) |
| chatbot | 0015_encuesta_satisfaccion | N50: encuesta de satisfacción (tabla `EncuestaSatisfaccion`, una por sesión, con restricción de calificación 1–10) + campo `ChatSession.encuesta_ofrecida` |
| portal | 0018_projectinquiry_con_cambios_cliente | Marca «con cambios del cliente» en la solicitud |
| requests_mgmt | 0005_alter_eventosolicitud_tipo_cambiosolicitud | Tabla `CambioSolicitud` + tipo de evento «cambio del cliente» |

Cualquier otra: si `showmigrations` muestra otras `[ ]` (por ejemplo
portal 0017_perfil_cliente_prioridad, requests_mgmt 0004_evento_perfil_modificado,
o las últimas de admin_panel 0003, agenda 0004, apu 0005, auditoria 0002,
catalog 0005, quotations 0003), se aplican en el mismo paso. Última migración
de cada app en esta rama: admin_panel 0003, agenda 0004, apu 0005,
auditoria 0002, catalog 0005, chatbot 0015, portal 0018, quotations 0003,
requests_mgmt 0005.

### Orden

Django resuelve las dependencias solo; el orden que va a seguir es:

1. portal (hasta 0018)
2. requests_mgmt 0005 (depende de portal 0018)
3. chatbot 0008 → 0015 (en cadena; 0015 depende de portal 0018)
4. el resto de apps con pendientes

- [ ] Revisar el plan sin aplicar: `python manage.py migrate --plan`
- [ ] Aplicar: lo hace `start_produccion.ps1` al arrancar (paso 5), o a mano
  con `python manage.py migrate --noinput` antes de arrancar. No migrar app por
  app salteando dependencias.

## 3. Variables de entorno nuevas (`.env.produccion`)

Comparar con `.env.example`. Nunca escribir claves en archivos del repositorio
ni pegarlas en el chat o en registros.

Modo y estimados:

- [ ] `LLM_MODO=conductor` (**obligatoria**, confirmada en N42b; ver
  «Variables obligatorias» abajo). Sin ella, base.py usa `reglas`.
- [ ] `CONDUCTOR_ESTIMADO_ACTIVO` (False por defecto): rango referencial por m²
  cuando el cliente pide precio.
- [ ] `CONDUCTOR_ESTIMADO_TOTAL_ACTIVO` (False por defecto): total aproximado
  cuando ya se conocen los m².
  Las dos en `True` son **obligatorias** desde N47 (ver «Variables obligatorias»).

Plazos y cortacircuitos:

- [ ] `LLM_CONDUCTOR_TIMEOUT_S` (11)
- [ ] `CONDUCTOR_PLAZO_TURNO_S` (8), N46: tope de TODO el turno (todas las
  llamadas al modelo del mismo mensaje juntas). Cada llamada usa lo que queda
  del turno (si es menos que su propio plazo); con menos de 0,3 s no se llama
  y responden las reglas. Así un turno no pasa de ~8 s aunque haya
  entendimiento + conductor + reintento.
- [ ] `LLM_LOCAL_TIMEOUT_S` (45) y `LLM_LOCAL_TIMEOUT_FRIO_S` (80): elegir con
  el p95 de `python manage.py medir_modelo_local`.
- [ ] `LLM_INTERRUPTOR_FALLOS` (2) y `LLM_INTERRUPTOR_PAUSA_S` (180)
- [ ] `LLM_RESPALDO_LOCAL` (0)
- [ ] `LLM_PRESUPUESTO_TURNO_S` (85)
- [ ] Revisar que siguen bien `LLM_TIMEOUT_NUBE_S`, `LLM_TIMEOUT_LOCAL_S`,
  `LLM_TIMEOUT_CLASIFICADOR_S`, `LLM_LOCAL_TIMEOUT`, `LLM_LOCAL_TIMEOUT_FRIO` y
  los `MODELO_CIRCUITO_*`.

Gemini (segundo proveedor de nube, `LLM_NUBE2_*`), solo si se va a usar:

- [ ] `LLM_NUBE2_CLAVE`: la escribe el dueño directamente en `.env.produccion`.
- [ ] `LLM_NUBE2_URL_BASE` (`https://generativelanguage.googleapis.com/v1beta/openai/`)
- [ ] `LLM_NUBE2_MODELOS`: solo modelos que respondan (los que daban 404 en la
  prueba de proveedores quedan fuera).
- [ ] `LLM_NUBE2_ESFUERZO` (low), `LLM_NUBE2_TIMEOUT_S` (15),
  `LLM_NUBE2_JSON_MODO` (prompt), `LLM_NUBE2_MAX_TOKENS` (500)

Proveedor principal:

- [ ] `LLM_PROVEEDOR`: `local`, `nube` o `ninguno`, según lo decidido. Con
  `nube`, la configuración y la clave de `LLM_NUBE_*` tienen que estar.

**Variables obligatorias del despliegue final** (sin ellas el chat no
funciona como se probó; valores en 3b):

- [ ] `LLM_MODO=conductor`
- [ ] Groq: `LLM_PROVEEDOR=nube`, `LLM_NUBE_URL_BASE`, `LLM_NUBE_MODELOS`,
  `LLM_NUBE_CLAVE` (la escribe el dueño) y los topes `LLM_NUBE_TPM_MAX`,
  `LLM_NUBE_TPD_MAX`, `LLM_NUBE_RPM_MAX`, `LLM_NUBE_RPD_MAX`.
- [ ] Gemini: `LLM_NUBE2_MODELOS`, `LLM_NUBE2_URL_BASE`, `LLM_NUBE2_CLAVE`
  (la escribe el dueño), `LLM_NUBE2_ESFUERZO`, `LLM_NUBE2_JSON_MODO`.
- [ ] `CONDUCTOR_ESTIMADO_ACTIVO=True` y `CONDUCTOR_ESTIMADO_TOTAL_ACTIVO=True`
  (N47). **Sin ellas el chatbot no da estimados**: base.py las deja en False y
  todo pedido de precio recibe el texto sin cifras. Fue la causa del fallo del
  piloto del 8 de diciembre de 2026 (el lanzador del piloto no las encendía;
  `operacion/start_piloto.ps1` ya las enciende). En producción van en
  `.env.produccion` (las escribe el dueño).
- [ ] Seguridad del chat (N52, `docs/seguridad_chatbot.md`): `SEGURIDAD_FILTRO_INYECCION=1`,
  `SEGURIDAD_LIMITES=1`, `SEGURIDAD_ENLACES=1`, `SEGURIDAD_ENCABEZADOS=1`. Encendidas por
  defecto en base.py; se escriben explícitas para que conste. Cada una se apaga con `0` sin
  tocar código si da falsos positivos. Cifras (valores por defecto): `SEGURIDAD_MENSAJE_MAX=600`,
  `SEGURIDAD_MENSAJES_MAX_SESION=120`, `CHATBOT_LIMITE_IP_MIN=150` (antes 60),
  `SEGURIDAD_IP_SESIONES_HORA=60`, `SEGURIDAD_REPETIDOS_MIN=5`,
  `SEGURIDAD_SOLICITUDES_CONTACTO_DIA=3`, `SEGURIDAD_SOLICITUDES_IP_DIA=5` (el piloto usa 40:
  todos salen por la misma red), `SEGURIDAD_CUERPO_MAX=16384`. Con `CHATBOT_CONFIAR_PROXY=True`
  (production.py), la IP de Cloudflare solo se cree si la petición llega del túnel local.

### 3b. Valores recomendados para el piloto (N41, ~5 sesiones a la vez)

Desde N41 TODAS las llamadas a la nube pasan por los cupos locales
(`presupuesto_nube`): el entendimiento, las tareas cortas y también el
conductor (Groq y Gemini). Al llegar a un tope no se llama: sigue el modelo
siguiente, luego Gemini y al final las reglas (nunca un error al cliente).
La tabla de capacidad simulada está en `tests/diagnostico/simular_capacidad.py`
(sin red; supuestos al principio del archivo).

| Variable | Valor para el piloto | Por qué |
|---|---|---|
| `LLM_MODO` | `conductor` | El modo probado en las baterías N30–N41. |
| `LLM_PROVEEDOR` | `nube` | Groq como principal. |
| `LLM_NUBE_MODELOS` | `openai/gpt-oss-20b,qwen/qwen3.8-27b,openai/gpt-oss-120b` | Cada modelo tiene su propio cupo en Groq: tres modelos ≈ tres veces la capacidad por minuto. El conductor los rota (el que no tiene cupo se salta sin gastar un intento). |
| `LLM_NUBE_TPM_MAX` / `LLM_NUBE_TPD_MAX` | `6500` / `180000` | Por debajo de los límites del proveedor (los de las baterías). Subirlos solo si la cuenta de Groq permite más. |
| `LLM_NUBE_RPM_MAX` / `LLM_NUBE_RPD_MAX` | `25` / `950` | Ídem. |
| `LLM_NUBE_RESERVA_SALIDA` | `250` | Lo que se aparta de salida antes de llamar (N41). Antes se apartaba el techo entero (600) y el cupo por minuto se llenaba con salida que no llegaba; al volver se ajusta con el uso real. |
| `LLM_NUBE_MAX_TOKENS` | `600` | Sigue siendo el techo de cada llamada (los modelos que razonan gastan parte). |
| `ENTENDIMIENTO_PLAZO_S` | `6` | N41 (antes 4): con 4 s el entendimiento caía al respaldo con la nube algo lenta («timeout:nube:entendimiento» a 4,3 s en la prueba en vivo). |
| `LLM_CONDUCTOR_TIMEOUT_S` / `LLM_TIMEOUT_NUBE_S` | `11` / `8` | Sin cambio. |
| `CONDUCTOR_PLAZO_TURNO_S` | `8` | N46: plazo total del turno; recorta cada llamada a lo que queda (hallazgo 3b de la batería 20261208_113638: varias llamadas seguidas alargaban el turno). |
| `LLM_NUBE2_MODELOS` | `gemini-3.5-flash-lite` | Segundo proveedor: absorbe lo que Groq no alcanza. |
| `LLM_NUBE2_URL_BASE` | `https://generativelanguage.googleapis.com/v1beta/openai/` | La de Gemini compatible con OpenAI. |
| `LLM_NUBE2_ESFUERZO` / `LLM_NUBE2_JSON_MODO` | `low` / `prompt` | Los de las baterías. |
| `LLM_NUBE2_RPM_MAX` / `LLM_NUBE2_TPD_MAX` | `60` / `1500000` | N41: topes locales de Gemini (antes no tenía): un fallo en bucle no dispara costos. Al llegar, responden las reglas. |
| `LLM_NUBE2_TPM_MAX` / `LLM_NUBE2_RPD_MAX` | (vacíos) | Sin tope salvo que se fijen. |

Para probar a mano con estos valores: `.\operacion\probar.ps1 -Modo nube`
(pregunta por Gemini y muestra en el banner los topes y plazos activos).

### 3c. Piloto por túnel (N42)

`operacion\start_piloto.ps1` levanta el sitio para el piloto (personas
externas desde el celular) con Waitress y un túnel rápido de Cloudflare,
sobre `db.piloto.sqlite3`. No usa `db.sqlite3` ni cambia nada de producción:
carga `.env.produccion` (clave secreta) y pisa, solo en su proceso, la base,
`LLM_MODO=conductor`, las variables `LLM_*` del piloto y los ajustes:
`config.settings.piloto` = los de producción **sin envío de correo** (cada
correo queda como archivo en `logs_piloto/correos/`).

**Arrancar** (desde `Web_p8`):

```powershell
powershell -ExecutionPolicy Bypass -File operacion\start_piloto.ps1 -Seco   # primero: qué haría, sin arrancar nada
powershell -ExecutionPolicy Bypass -File operacion\start_piloto.ps1
```

- La primera vez copia `db.mejoras.sqlite3` y limpia en la copia los datos de
  pruebas (conversaciones, solicitudes, citas, cotizaciones, accesos,
  sesiones); muestra cuántos registros salieron de cada tabla. Si
  `db.piloto.sqlite3` ya existe, pregunta antes de sobrescribirla (por
  defecto la conserva: así no se pierden los datos del piloto al reiniciar).
- Pide la clave de Groq y, si se quiere, la de Gemini (no se muestran ni se
  guardan).
- Comparte la URL pública solo si el banner dice **LISTO**: el script ya
  comprobó la portada por HTTPS, la cookie CSRF segura y un POST con token.
- La URL cambia en cada arranque: avísala de nuevo si reinicias.
- **Contraseñas del panel**: el panel queda accesible por la URL pública. Si
  las de los administradores copiados a `db.piloto.sqlite3` no son fuertes,
  cámbialas antes de compartir la URL (en otra consola; solo afecta a
  `db.piloto.sqlite3`):

  ```powershell
  . .\operacion\_entorno.ps1
  $env:DJANGO_SETTINGS_MODULE = 'config.settings.piloto'
  $env:DJANGO_SQLITE_PATH = "$PWD\db.piloto.sqlite3"; $env:LLM_PROVEEDOR = 'ninguno'
  .\venv\Scripts\python.exe manage.py shell -c "from django.contrib.auth.models import User; print(list(User.objects.filter(is_active=True, is_staff=True).values_list('username', flat=True)))"
  .\venv\Scripts\python.exe manage.py changepassword <usuario>
  ```

**Apagar**: Ctrl+C en la ventana del script: detiene Waitress y el túnel.
Si la ventana se cerró con la X, quedan corriendo; ciérralos con
`taskkill /IM cloudflared.exe /F` y `taskkill /IM waitress-serve.exe /T /F`
(ojo: también cerrarían los de producción si corre en la misma máquina).

**Ver los datos**: el panel (`<URL pública>/admin-p8/`, o
`http://127.0.0.1:8766/admin-p8/` mientras corre) muestra las solicitudes y
las conversaciones del piloto.

**Exportar** (con el piloto apagado, en una consola nueva):

```powershell
. .\operacion\_entorno.ps1
$env:DJANGO_SETTINGS_MODULE = 'config.settings.piloto'
$env:DJANGO_SQLITE_PATH = "$PWD\db.piloto.sqlite3"; $env:LLM_PROVEEDOR = 'ninguno'
.\venv\Scripts\python.exe manage.py dumpdata portal.ProjectInquiry chatbot.ChatSession chatbot.ChatMessage agenda.Appointment --indent 2 -o piloto_datos.json
```

O copia `db.piloto.sqlite3` entero. Ambos tienen datos personales de los
participantes (Ley 1581): guárdalos fuera del repositorio y bórralos cuando
ya no hagan falta.

**Limpiar después**: borra `db.piloto.sqlite3` (y `-wal`/`-shm` si existen),
o arranca otra vez el script y responde «s» a sobrescribir. Los registros y
los correos (`logs_piloto/correos/`) quedan en `logs_piloto/` (no se
versiona; los correos tienen datos personales: bórralos también).

## 4. Archivos estáticos

- [ ] `python manage.py collectstatic --noinput` (también lo corre
  `start_produccion.ps1`). Cambiaron `static/js/chat.js` y
  `templates/components/chat_widget.html`.
- [ ] Después de arrancar, abrir el chat con recarga forzada (Ctrl+F5) para
  descartar un `chat.js` viejo en la caché.

## 4b. Base de conocimiento (ChromaDB): reindexar sin duplicar (N46)

> **Advertencia:** `chatbot_p8/scripts/indexar.py` **agrega** los fragmentos a
> la colección `p8_conocimiento`; **no la reemplaza**. Si se corre sin borrarla
> antes, quedan juntos los textos viejos y los nuevos (por ejemplo, precios
> anteriores del 04), y el chatbot puede recuperar los viejos.

Con el servidor **detenido** (la aplicación mantiene abierta la base), desde
`Web_p8\` en PowerShell:

- [ ] Copia de la base actual (por si hay que volver):
  `Copy-Item -Recurse chatbot_p8\data\chromadb chatbot_p8\data\chromadb_respaldo_AAAAMMDD`
- [ ] Borrar la colección:
  ```powershell
  cd chatbot_p8
  ..\venv\Scripts\python.exe -c "import chromadb; chromadb.PersistentClient(path='data/chromadb').delete_collection('p8_conocimiento')"
  ```
- [ ] Reindexar (sigue en `chatbot_p8\`):
  `..\venv\Scripts\python.exe scripts\indexar.py`
- [ ] Comprobar que el número de vectores es igual al de fragmentos: la salida
  dice «Total fragmentos generados: N» y «Base vectorial creada con N
  vectores» (el 8-dic-2026: 342 y 342). Si los vectores son más que los
  fragmentos, la colección no se borró: repetir los dos pasos anteriores.
- [ ] `cd ..` para volver a `Web_p8\`.

La ruta es la misma para producción y para el piloto:
`<CHATBOT_PATH>\data\chromadb`, con `CHATBOT_PATH=chatbot_p8` (en `.env` y
`.env.produccion`), es decir `Web_p8\chatbot_p8\data\chromadb`.

## 5. Arranque y verificación

- [ ] `powershell -ExecutionPolicy Bypass -File operacion\start_produccion.ps1`
- [ ] `python manage.py showmigrations`: ya no queda ninguna `[ ]`.
- [ ] Revisar `logs_produccion\` por errores del arranque.
- [ ] Conversación corta de prueba: pedir un servicio, el precio y llegar al
  resumen **sin enviar** la solicitud (para no crear datos de prueba).
- [ ] Panel: abrir una solicitud real y ver que aparece la sección «Cambios del
  cliente después del envío» (vacía si no hay cambios).
- [ ] Admin: se ven `CambioSolicitud` (solo lectura) y los modelos del chatbot.

## 6. Limpieza de datos de prueba

Se hace **después** del respaldo del paso 1, para poder volver atrás.

- [ ] Identificar en el panel o el admin las solicitudes y conversaciones de
  prueba: nombres con «Prueba», correos `@ejemplo.com`, celulares de ejemplo
  (3001112233, 3001234567) y las sesiones que hizo el equipo para probar.
- [ ] Borrarlas una por una desde el admin (al borrar la solicitud se borran sus
  eventos y cambios; las sesiones de chat se borran aparte).
- [ ] `generar_datos_demo_panel --limpiar` solo sirve para `db.mejoras*`: no se
  usa en producción.
- [ ] **No** usar `limpiar_agenda` en producción salvo que se quiera borrar
  **todas** las citas (y con `--con-solicitudes`, todas las solicitudes y
  sesiones): no distingue datos de prueba de datos reales.
- [ ] No tocar `db.mejoras.sqlite3` ni las bases de desarrollo: no viajan a
  producción.

## 7. Si algo sale mal

- [ ] Detener el sistema.
- [ ] Restaurar el `db-AAAAMMDD-HHMMSS.sqlite3` del paso 1 como `db.sqlite3`
  (con el sistema detenido, y quitando los `db.sqlite3-wal`/`-shm` que
  queden) y el `media-*.zip` si hizo falta.
- [ ] Volver al código anterior y arrancar.

## 8. Corte de producción a PostgreSQL (N53)

> Guía completa, con tiempos y vuelta atrás: `docs/migracion_postgres.md`,
> sección 17. La ejecuta el dueño. Después del corte, `start_produccion.ps1`
> **ya no migra**: con `DB_MOTOR=postgres` solo revisa (`migrate --check`) y no
> arranca si faltan migraciones; se aplican con
> `operacion\postgres\migrar_esquema.ps1 -Base p8_produccion`. Los pasos 1, 2, 5
> y 7 de arriba (respaldo con `respaldar_bd`, `showmigrations`, restaurar el
> `.sqlite3`) valen mientras producción siga en SQLite.

Antes (producción puede seguir funcionando):

- [ ] **Obligatorio:** `RESPALDO_DESTINO_EXTERNO` en `.env.produccion`, probada con
  la tarea «p8 Respaldo PostgreSQL» (`Copia externa: … Resultado: OK`) y con
  `operacion\postgres\respaldo_postgres.ps1 -Restaurar -Desde <carpeta externa>`.
- [ ] Ensayo aprobado (`cargar_produccion.ps1 -Base p8_produccion_ensayo` y `humo_ensayo.ps1`).
- [ ] `p8_produccion` creada y vacía; clave de `p8_app_prod` a mano.
- [x] PDF de `media/` (16-dic): repuestos los 8 de producción (COT-2026-0002 a 0009) y
  los 2 539 de prueba sin referencia movidos a `..\respaldos\media_huerfanos_20261216.zip`
  (`docs/migracion_postgres.md`, 18.6).

Ventana (unos 30 minutos):

- [ ] C1. Detener producción; puerto 8765 libre y `db.sqlite3-wal` en 0 bytes.
- [ ] C2. `operacion\respaldo_diario.ps1` (respaldo SQLite + media) y anotar el SHA-256 de `db.sqlite3`.
- [ ] C3. `operacion\postgres\cargar_produccion.ps1 -Base p8_produccion` → `OK: p8_produccion cargada y verificada`.
- [ ] C4. Agregar a `.env.produccion` las líneas `DB_*` de la sección 17.2.
- [ ] C5. `operacion\start_produccion.ps1` → `== Base: PostgreSQL p8_produccion` y `OK: esquema al dia.`
- [ ] C6. Prueba de humo sin crear cotizaciones (portal, chat, panel, PDF existente, CSV).
- [ ] C7. Tarea de respaldo a mano (aparece `p8_produccion`) y `respaldo_postgres.ps1 -Restaurar -Base p8_produccion` → OK.
- [ ] C8. Decidir dentro de la ventana.

Vuelta atrás: Ctrl+C, `DB_MOTOR=sqlite` en `.env.produccion` y arrancar (detalle y
límites en la sección 17.4).

## 9. Configuración del chatbot en producción (N54)

Producción responde como el piloto evaluado el 10 y 11 de diciembre: modo conductor con Groq
(y Gemini si se agrega), estimados encendidos y las medidas `SEGURIDAD_*` de N52. Conserva lo
suyo: `config.settings.production`, correo SMTP real, `p8_produccion` con `p8_app_prod`,
puerto 8765 y túnel.

- **Dónde está:** el bloque «Modelo de lenguaje» de `.env.produccion`. La plantilla, sin claves,
  es `operacion/env_produccion_chatbot.txt`: reemplaza el bloque anterior completo.
- **Claves:** nunca en `.env.produccion` ni en el repositorio. `start_produccion.ps1` pide la de
  Groq (obligatoria: sin ella no arranca) y pregunta por la de Gemini (`s/N`; si no, el banner
  dice «Gemini: APAGADO»). Solo viven en la memoria del proceso y se borran al salir.
- **Comandos auxiliares** (`migrate`, `collectstatic`, respaldos, `migrar_esquema.ps1`): corren
  sin modelo; `_entorno.ps1` deja `LLM_PROVEEDOR=ninguno` hasta que `start_produccion.ps1` tiene
  las claves.
- **Revisar antes de arrancar:** `operacion\start_produccion.ps1 -Seco` muestra motor y base,
  proveedor y modelos, topes, Gemini, estimados, `SEGURIDAD_*`, correo y puertos, sin pedir
  claves ni arrancar nada. `python manage.py config_chatbot` da la lista completa.
- **Verificación con llamada:** `start_produccion.ps1 -VerificarNube` hace una llamada corta por
  modelo de Groq antes de abrir el túnel (consume cupo). Si ninguno responde, lo dice en rojo y
  pregunta si arrancar de todos modos (por defecto no).
- **Distinto a propósito respecto del piloto:** correo, base, puerto, `SEGURIDAD_SOLICITUDES_IP_DIA`
  (producción 5, piloto 40), `SEGURIDAD_SOLICITUDES_CONTACTO_DIA` (3 en los dos) y la precarga del
  índice al arrancar (`CHATBOT_PRECARGAR`: producción sí, piloto no; no cambia las respuestas).
- **Prueba:** `python manage.py test tests.diagnostico.test_config_chatbot` compara la configuración
  efectiva de producción (plantilla y, si ya usa la nube, el `.env.produccion` real) con la del
  piloto. Si cambias una variable `LLM_*`, `CONDUCTOR_*` o `SEGURIDAD_*` en `start_piloto.ps1`,
  cámbiala también en la plantilla y en `.env.produccion`.
- **Vuelta atrás:** dejar `LLM_PROVEEDOR=local` en `.env.produccion` (o quitar el bloque) y
  reiniciar: vuelve el modelo local con Ollama, como antes de N54.

**Producción y piloto no deben correr a la vez con las mismas claves de Groq.** Cada base lleva
su propio contador diario (`ConsumoNubeDia`), así que ninguna ve lo que gasta la otra y juntas
pueden pasar el límite diario del proveedor; entonces el chat de las dos responde solo con
Gemini o con las reglas. Los banners de `start_produccion.ps1` y `start_piloto.ps1` lo avisan en
rojo si el otro puerto (8766 u 8765) está escuchando.

- [ ] Reemplazar el bloque «Modelo de lenguaje» de `.env.produccion` por `operacion/env_produccion_chatbot.txt`.
- [ ] `operacion\start_produccion.ps1 -Seco` → `modo conductor, proveedor nube` y los valores esperados.
- [ ] `python manage.py test tests.diagnostico.test_config_chatbot` → la prueba del `.env.produccion` real ya no se omite y pasa.
- [ ] Piloto detenido (8766 libre).
- [ ] Reiniciar producción: clave de Groq y, si se quiere, la de Gemini.
- [ ] Prueba en la URL pública: una pregunta de precio sin medidas (debe dar el rango) y la política de privacidad (sección 6: servicio externo fuera de Colombia).

## 10. Dominio y túnel con nombre (N55)

Producción se publica en **https://p8construcciones.dev** (dominio comprado en Cloudflare) por un **túnel con nombre** de Cloudflare que corre como **servicio de Windows `cloudflared`**. Publica `p8construcciones.dev` y `www.p8construcciones.dev` hacia `http://127.0.0.1:8765`. El túnel rápido (`*.trycloudflare.com`) ya no se usa en producción; el piloto (8766) sigue con él.

**Cómo se creó** (resumen; los nombres del menú de Cloudflare pueden cambiar):
1. Panel de Cloudflare → Zero Trust → Networks → Tunnels → *Create a tunnel* (tipo Cloudflared), con un nombre (anótalo aquí: `________`).
2. Conector para Windows: en una terminal **de administrador**, `cloudflared.exe service install <TOKEN>`. El token **solo** se pega en esa orden: nunca en `.env.produccion`, en el repositorio, en un chat ni en un registro.
3. *Public hostnames*: `p8construcciones.dev` → `HTTP` `127.0.0.1:8765`, y `www.p8construcciones.dev` → lo mismo. Cloudflare crea los registros DNS.

**Qué hace Django** (`config/settings/dominio.py`, `production.py`):
- `ALLOWED_HOSTS` y `CSRF_TRUSTED_ORIGINS` salen de `DOMINIO_PUBLICO`: el dominio y `www.`, con `https://`. Los locales (`127.0.0.1`, `localhost`) siguen.
- `*.trycloudflare.com` solo con `PERMITIR_TRYCLOUDFLARE=1` (apagado por defecto). `start_produccion.ps1` lo enciende **solo dentro de su proceso** cuando `TUNEL_MODO=rapido`.
- `www.p8construcciones.dev/...` → `https://p8construcciones.dev/...` con **301**, conservando la ruta y la consulta (`apps/core/middleware_dominio.py`).
- HTTPS igual que antes: Cloudflare termina TLS y `cloudflared` local reenvía por HTTP con `X-Forwarded-Proto` y el `Host` original (no hace falta `USE_X_FORWARDED_HOST`). Las cookies de sesión y CSRF siguen siendo `Secure`.
- **IP real:** `cloudflared` corre en esta máquina, así que la petición llega desde `127.0.0.1` con `Cf-Connecting-Ip`, como con el túnel rápido. Los límites por IP siguen viendo la IP del cliente.
- **Enlaces absolutos** (correos de cita nueva y confirmada, alertas, CSV del panel, WhatsApp de la cotización, `og:image`): `URL_PUBLICA` (`apps/core/url_publica.py`). Los enlaces del chat (botón de proyectos, política de privacidad) son relativos a propósito.
- **HSTS:** `DJANGO_SECURE_HSTS_SECONDS` (propuesta: 86400 las primeras dos semanas, luego 31536000). Sin `includeSubDomains` ni `preload` salvo decisión del dueño. El TLD `.dev` ya obliga HTTPS en los navegadores.

**`.env.produccion`:**
```
DOMINIO_PUBLICO=p8construcciones.dev
URL_PUBLICA=https://p8construcciones.dev
TUNEL_MODO=servicio
# PERMITIR_TRYCLOUDFLARE=1   (solo en emergencias)
```

**`start_produccion.ps1` con `TUNEL_MODO=servicio`:**
- No lanza el túnel rápido.
- Comprueba que el servicio `cloudflared` está en ejecución. Si no lo está, no arranca y explica cómo iniciarlo; el script **nunca** inicia ni detiene el servicio.
- Tras Waitress, prueba que `https://p8construcciones.dev/` responde 200 (hasta 45 s) y lo muestra en el banner, con el panel `https://p8construcciones.dev/admin-p8/`.
- **Ctrl+C** detiene solo Waitress.
- `-Seco` muestra el estado del servicio sin llamar al dominio.

**Ver el estado del servicio:**
- `Get-Service cloudflared` (o `sc.exe query cloudflared`): debe decir `Running`.
- Panel de Cloudflare → Tunnels: el túnel debe estar *Healthy*.
- Registros: Visor de eventos → Registros de Windows → Aplicación, origen `cloudflared`.

**Si el token se filtra** (rotarlo):
1. En el panel de Cloudflare → Tunnels → el túnel: renueva el token (*Refresh/Rotate token*). Si la opción no aparece, crea un túnel nuevo con los mismos *public hostnames* y borra el viejo.
2. En una terminal de administrador: `cloudflared.exe service uninstall`, luego `cloudflared.exe service install <TOKEN_NUEVO>`.
3. `Get-Service cloudflared` → `Running`, y abre `https://p8construcciones.dev/`. El token viejo deja de servir.

**Si el servicio se cae:**
1. En una terminal de administrador: `Start-Service cloudflared`.
2. Si no arranca, revisa el Visor de eventos y el estado en el panel de Cloudflare (conexión a Internet, token revocado).
3. Mientras tanto, sal del paso con el túnel rápido (abajo).
4. Opcional, decisión del dueño: que Windows lo reinicie solo con `sc.exe failure cloudflared reset= 86400 actions= restart/60000`.

**Vuelta atrás a `TUNEL_MODO=rapido`:**
1. Pon `TUNEL_MODO=rapido` en `.env.produccion` (o borra la línea) y reinicia producción.
2. Vuelve el túnel rápido: URL `*.trycloudflare.com` nueva en cada arranque, en `logs_produccion\url_publica.txt`. Los enlaces de los correos usan esa URL.
3. Si el servicio sigue corriendo, el dominio también sigue funcionando. Para quitarlo: `Stop-Service cloudflared` (administrador).

**Checklist:**
- [ ] `Get-Service cloudflared` → `Running`; túnel *Healthy* en Cloudflare.
- [ ] Líneas de dominio y túnel en `.env.produccion`.
- [ ] `operacion\start_produccion.ps1 -Seco` → `Tunel: servicio de Windows 'cloudflared' ... Running`, URL pública y panel con el dominio.
- [ ] Reiniciar producción → banner `Comprobacion: https://p8construcciones.dev/ -> 200 OK`.
- [ ] `https://www.p8construcciones.dev/proyectos/` lleva a `https://p8construcciones.dev/proyectos/`.
- [ ] Iniciar sesión en `https://p8construcciones.dev/admin-p8/` (CSRF) y confirmar una visita de prueba: el enlace del correo empieza por `https://p8construcciones.dev/`.
- [ ] Una conversación en el chat: en el panel, la IP de la sesión es la del cliente, no `127.0.0.1`.

## 11. Evidencia del piloto (N56)

Deja en el panel de producción las conversaciones de las pruebas con usuarios
(10–12 dic, ventana del capítulo 3: **49 conversaciones, 1 308 mensajes,
27 solicitudes, 22 encuestas**) con la etiqueta «Piloto», y quita los datos de
prueba internos. Lo aprobado está en `..\respaldos\n56\limpiar_ids_produccion.json`
(solo ids): se borran 450 conversaciones, 109 solicitudes con sus 109 citas,
los APU 34, 36 y 37 y las cotizaciones 22, 24 y 25; pasan a «Demo» 14 solicitudes
(440–446, 553, 556–561) con sus 14 citas y 11 conversaciones; la conversación
2065 queda real. Lo creado después del 16-dic no está en la lista y no se toca.
Auditoría de accesos, `django_admin_log` y `django_session` no se tocan.
Lo corre el dueño. Comando: `manage.py evidencia_piloto` (guía en
`apps/core/evidencia_piloto.py`); script: `operacion\postgres\evidencia_piloto.ps1`.

Roles: el archivo `p8_pruebas_usuarios_2026_12` se lee siempre con `p8_respaldo`
(pgpass, conexión aparte de solo lectura); en producción escribe `p8_app_prod`
(clave tecleada con Read-Host); el esquema lo cambia `p8_propietario`.
`p8_respaldo` nunca escribe.

Antes (producción puede seguir funcionando):

- [ ] Ensayo aprobado sobre `p8_produccion_ensayo` (mismos pasos 3 a 5 con
  `-Base p8_produccion_ensayo` y `limpiar_ids_ensayo.json`).
- [ ] Código de N56 en producción (sin arrancar todavía con él).

Ventana (unos 20 minutos):

- [ ] E1. **Detener** producción: Ctrl+C en la ventana de `operacion\start_produccion.ps1`;
  el puerto 8765 queda libre (el script de `-Modo aplicar` no sigue si está ocupado).
- [ ] E2. **Respaldo:** `operacion\postgres\respaldo_postgres.ps1` → `p8_produccion` con
  `Resultado: OK` (anotar el nombre del `.dump`).
- [ ] E3. **Esquema:** `operacion\postgres\migrar_esquema.ps1 -Base p8_produccion` (clave de
  `p8_propietario`). Plan esperado: `agenda 0005_origen_n56`, `chatbot 0016_origen_n56`,
  `portal 0019_origen_n56` → `OK: p8_produccion tiene todas las migraciones.`
- [ ] E4. **Simular:** `operacion\postgres\evidencia_piloto.ps1 -Base p8_produccion -Modo simular`
  (sin clave). Debe decir `Ventana 2026-12-10 a 2026-12-12 … conversaciones 49, mensajes 1308,
  solicitudes 27, encuestas 22`, los conteos de arriba en «Se borran» y «Pasan a demo»,
  `PDF … 3 (faltan en media/: 0)`, y terminar en `Simulación completa: no se escribió nada.`
  Si para (ventana que no cuadra, ids que no existen, una fila fuera de la lista que
  apunta a algo que se borra), **no seguir**: no cambió nada.
- [ ] E5. **Aplicar:** `operacion\postgres\evidencia_piloto.ps1 -Base p8_produccion -Modo aplicar`
  (clave de `p8_app_prod`). Termina en `Listo: limpieza e importación confirmadas.` con las
  verificaciones `OK` (conteos, SHA-256 de los mensajes, llaves foráneas, huella de lo que
  no está en la lista). Ante cualquier diferencia hace rollback y no cambia nada.
  Deja en `..\respaldos\n56\`: `eliminados_p8_produccion_*.json` (con datos: no sale de
  la carpeta), `correspondencia_*.json` (ids del archivo → ids nuevos) y `resumen_*.json`;
  y en `..\respaldos\media_pruebas_*.zip` los PDF de las cotizaciones borradas.
- [ ] E6. **Arrancar:** `operacion\start_produccion.ps1` → `OK: esquema al dia.` (el panel se
  necesita en marcha para revisar).
- [ ] E7. **Revisión en el panel**, enseguida (si algo no está bien: detener y vuelta atrás): Conversaciones → Origen «Piloto» = 49 con la etiqueta; Solicitudes
  (estado «Todas») → «Piloto» = 27 y «Demo» = 14; Agenda → «Pasadas y canceladas» con las
  citas «Piloto» canceladas y «Prueba piloto» en las notas; una conversación del piloto
  sin autorización de datos sigue con el celular y el correo ocultos; una solicitud
  «Piloto» no muestra el botón de WhatsApp.

Vuelta atrás: detener y restaurar el `.dump` del paso E2 con
`operacion\postgres\respaldo_postgres.ps1 -Restaurar -Base p8_produccion`; los PDF
vuelven desde `media_pruebas_*.zip` a `media\` con la misma ruta.

Qué cambia en el sistema (N56): `origen` (real, piloto, demo) e `id_origen` en
conversación, solicitud y cita; filtro «Origen» y etiqueta en los listados y fichas del
panel. Lo que no es real no envía correos ni arma enlaces de WhatsApp, no ocupa cupos
de agenda, no cuenta en los límites de abuso y no genera alertas nuevas
(`apps/core/origen.py`).

## 12. Correo (N57B)

El sistema envía correos de verdad con Gmail (SMTP con **contraseña de aplicación**). Lo
decide una sola línea de `.env.produccion`:

- `CORREO_ACTIVO=1`: Gmail (`smtp.gmail.com:587`, STARTTLS, 15 s de espera).
- `CORREO_ACTIVO=0` (o sin la línea): los correos se escriben en
  `logs_produccion\correos\` y no sale nada.

La contraseña de aplicación **nunca** va en `.env.produccion`, en el repositorio, en los
logs ni en la pantalla. `start_produccion.ps1` la pide con `Read-Host -AsSecureString`
y la deja solo en la memoria del proceso (y de Waitress). Si `.env.produccion` trae
`EMAIL_HOST_PASSWORD`, se ignora y el banner avisa que hay que borrar esa línea.

### Antes de activarlo (una vez)

- [ ] La cuenta de Gmail tiene la **verificación en dos pasos** activada.
- [ ] Generar una contraseña de aplicación: Cuenta de Google → Seguridad → Contraseñas de
  aplicaciones. Guardarla en el gestor de contraseñas, no en un archivo. Si se pierde o se
  filtra, se revoca allí mismo y se genera otra.
- [ ] En `.env.produccion` (bloque «Correo»):
  ```
  CORREO_ACTIVO=1
  EMAIL_HOST_USER=<cuenta>@gmail.com
  DEFAULT_FROM_EMAIL=p8 Construcción & Remodelación <<cuenta>@gmail.com>
  CORREO_RESPONDER_A=<correo que responde a los clientes>
  NOTIFICACIONES_ADMIN_EMAIL=<bandeja del equipo>
  ```
  Y **borrar** la línea `EMAIL_HOST_PASSWORD=...`. `EMAIL_HOST` y `EMAIL_PORT` ya no se
  usan (Gmail es fijo). Gmail solo envía como la propia cuenta o un alias verificado:
  `DEFAULT_FROM_EMAIL` debe llevar esa dirección.

### Al arrancar

- [ ] `start_produccion.ps1` pide «Contrasena de aplicacion de Gmail (<cuenta>)». Los
  espacios entre los grupos de 4 se quitan solos.
- [ ] Hace un **login SMTP de prueba sin enviar nada**
  (`manage.py probar_correo --solo-login`).
  - Si entra: el banner dice `Correo: Gmail activo (<cuenta>)`, en verde.
  - Si falla: muestra el motivo (contraseña, red, TLS) y pregunta si seguir con el correo en
    archivo. Con «s» arranca con `Correo: EN ARCHIVO`, en rojo, y el motivo; con «N» no
    arranca.
- [ ] Prueba real, una vez, en una ventana de PowerShell **nueva** desde `Web_p8`. El
  comando corre aparte, necesita las dos claves en su propio proceso y deja el intento en
  auditoría:
  ```powershell
  . .\operacion\_entorno.ps1
  $env:DB_CLAVE = Leer-Clave 'Clave de p8_app_prod'
  $env:CORREO_CLAVE_APP = (Leer-Clave 'Contrasena de aplicacion de Gmail') -replace '\s', ''
  python manage.py probar_correo <su-correo>
  Remove-Item Env:CORREO_CLAVE_APP, Env:DB_CLAVE
  ```
  Debe decir `OK: correo de prueba enviado por SMTP a ...` y el correo debe llegar (revisar
  también la carpeta de spam).

### Qué correos salen

| Correo | Lo dispara | Destino |
|---|---|---|
| Solicitud nueva | el chat crea la solicitud | equipo (`NOTIFICACIONES_ADMIN_EMAIL`) |
| Visita confirmada | «Confirmar» en la agenda | equipo |
| Alerta de conversación | reclamo o pedido de persona en el chat | equipo |
| Visita confirmada o reprogramada | botón «Avisar por correo» de la cita | cliente |
| Solicitud descartada | descartar con «avisar por correo» | cliente |
| Cotización (PDF + enlace de descarga) | «Aprobar y enviar» o «Reenviar por correo» | cliente |

Todos llevan versión en texto y en HTML, y sus enlaces usan `URL_PUBLICA`
(`https://p8construcciones.dev`). Nunca salen correos:
- para registros de piloto o demo;
- sin correo de destino;
- al cliente, si la solicitud vino del chat sin autorización de datos.

### Si un correo falla

La acción del panel o del chat **sigue** (la visita queda confirmada, la solicitud
descartada, la cotización aprobada). El intento queda en auditoría (Admin de Django →
Auditoría → Envíos de correo), con el tipo, el registro, el destino enmascarado y
«falló» con el motivo, nunca con el contenido. La ficha de la cita, la solicitud o la
alerta muestra «Correo no enviado» con el botón **Reenviar**. La cotización conserva su
propio «Reenviar por correo».

Volver al correo en archivo: `CORREO_ACTIVO=0` y reiniciar producción.
