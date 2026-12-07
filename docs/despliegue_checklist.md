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
| portal | 0018_projectinquiry_con_cambios_cliente | Marca «con cambios del cliente» en la solicitud |
| requests_mgmt | 0005_alter_eventosolicitud_tipo_cambiosolicitud | Tabla `CambioSolicitud` + tipo de evento «cambio del cliente» |

Cualquier otra: si `showmigrations` muestra otras `[ ]` (por ejemplo
portal 0017_perfil_cliente_prioridad, requests_mgmt 0004_evento_perfil_modificado,
o las últimas de admin_panel 0003, agenda 0004, apu 0005, auditoria 0002,
catalog 0005, quotations 0003), se aplican en el mismo paso. Última migración
de cada app en esta rama: admin_panel 0003, agenda 0004, apu 0005,
auditoria 0002, catalog 0005, chatbot 0014, portal 0018, quotations 0003,
requests_mgmt 0005.

### Orden

Django resuelve las dependencias solo; el orden que va a seguir es:

1. portal (hasta 0018)
2. requests_mgmt 0005 (depende de portal 0018)
3. chatbot 0008 → 0014 (en cadena)
4. el resto de apps con pendientes

- [ ] Revisar el plan sin aplicar: `python manage.py migrate --plan`
- [ ] Aplicar: lo hace `start_produccion.ps1` al arrancar (paso 5), o a mano
  con `python manage.py migrate --noinput` antes de arrancar. No migrar app por
  app salteando dependencias.

## 3. Variables de entorno nuevas (`.env.produccion`)

Comparar con `.env.example`. Nunca escribir claves en archivos del repositorio
ni pegarlas en el chat o en registros.

Modo y estimados:

- [ ] `LLM_MODO`: `reglas` (por defecto en base) o `conductor`. Decidir con el
  dueño; en development el valor por defecto es `conductor`.
- [ ] `CONDUCTOR_ESTIMADO_ACTIVO` (False por defecto): rango referencial por m²
  cuando el cliente pide precio.
- [ ] `CONDUCTOR_ESTIMADO_TOTAL_ACTIVO` (False por defecto): total aproximado
  cuando ya se conocen los m².

Plazos y cortacircuitos:

- [ ] `LLM_CONDUCTOR_TIMEOUT_S` (11)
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
| `LLM_NUBE2_MODELOS` | `gemini-3.5-flash-lite` | Segundo proveedor: absorbe lo que Groq no alcanza. |
| `LLM_NUBE2_URL_BASE` | `https://generativelanguage.googleapis.com/v1beta/openai/` | La de Gemini compatible con OpenAI. |
| `LLM_NUBE2_ESFUERZO` / `LLM_NUBE2_JSON_MODO` | `low` / `prompt` | Los de las baterías. |
| `LLM_NUBE2_RPM_MAX` / `LLM_NUBE2_TPD_MAX` | `60` / `1500000` | N41: topes locales de Gemini (antes no tenía): un fallo en bucle no dispara costos. Al llegar, responden las reglas. |
| `LLM_NUBE2_TPM_MAX` / `LLM_NUBE2_RPD_MAX` | (vacíos) | Sin tope salvo que se fijen. |

Para probar a mano con estos valores: `.\operacion\probar.ps1 -Modo nube`
(pregunta por Gemini y muestra en el banner los topes y plazos activos).

## 4. Archivos estáticos

- [ ] `python manage.py collectstatic --noinput` (también lo corre
  `start_produccion.ps1`). Cambiaron `static/js/chat.js` y
  `templates/components/chat_widget.html`.
- [ ] Después de arrancar, abrir el chat con recarga forzada (Ctrl+F5) para
  descartar un `chat.js` viejo en la caché.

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
