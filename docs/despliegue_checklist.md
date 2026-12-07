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
