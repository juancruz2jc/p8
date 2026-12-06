# Modo conductor (Fase 1)

El modelo entiende y conversa en **todo el texto libre**; el código decide
solo lo concreto (eventos, formatos, sí/no, saludos, despedidas, pedir una
persona) y **valida** cada salida del modelo antes de mostrarla. Si el modelo
falla o su salida no pasa el validador, responde la red de seguridad de
siempre (modo «reglas»), con las invariantes I1–I4 intactas.

Criterios que cumple:

1. Un dato dicho una vez no se vuelve a pedir.
2. Ninguna pregunta se repite seguida.
3. Una queja, un desahogo o una pregunta nunca consumen un paso.
4. Sin bucles ni preguntas que resurgen después de pedir una persona, enviar
   la solicitud o despedirse.
5. Si el modelo falla: la red de seguridad actual, sin romper I1–I4.

---

## Verificación (Paso 0)

### Plazos del turno antes del modo conductor

| Límite | Valor | Dónde | Efecto |
|---|---|---|---|
| `ENTENDIMIENTO_PLAZO_S` | **4 s** | `config/settings/base.py`; `entendimiento_modelo._llamar_rotando` | Es el **primer corte**: ese plazo se reparte entre los modelos de la rotación, así que los 8 s de `LLM_TIMEOUT_NUBE_S` nunca llegan a aplicarse en el turno. Con una nube lenta, el turno caía al respaldo a los ~4 s. |
| `LLM_TIMEOUT_NUBE_S` | 8 s | `llm_cliente.llamar_nube` | Corta después del anterior (no actuaba). |
| `LLM_LOCAL_TIMEOUT` | 12 s | `llm_cliente.plazo_turno_local` | Modelo local en el turno. |
| `MODELO_CIRCUITO_*` | 2 fallos seguidos → 3 min sin modelo en la sesión | `circuito_modelo` | Cortacircuitos. |
| Navegador | 180 s | `static/js/chat.js` (`AbortController`) | Muy por encima de los anteriores. |
| Vista / servidor de desarrollo | sin corte | — | No corta antes. En producción, gunicorn corta a los **30 s** por defecto (ver «Tiempos»). |

En modo conductor el turno usa su propio plazo, `LLM_CONDUCTOR_TIMEOUT_S`
(11 s, acotado a 10–12 s), y no pasa por el corte de 4 s.

### Reglas que respondían texto libre sin el modelo

La tabla completa está en `docs/orden_decision_turno.md` («Tres niveles» y
«Manejadores que respondían texto no limpio»). En resumen, con el modo
«reglas» decidían sin el modelo:

| Nivel / manejador | Texto que atendía | Modo conductor |
|---|---|---|
| Nivel 0: botones, opción escrita igual a una visible | evento | Sigue en reglas (evento). |
| Nivel 0: `contacto_persona.atender` (escalera activa) | todo el texto mientras la escalera está activa | Reglas, **salvo** tras «Prefiero contarte aquí»: la frase con la necesidad va al modelo (`contacto_persona.cede_al_modelo`). |
| Nivel 1: `meta_intencion` — pedir persona, cancelar | intención explícita | Sigue en reglas. |
| Nivel 1: `meta_intencion` — queja, «no entiendo», «ya te dije», «no sé las medidas» | texto libre con matiz | **Al modelo** (el validador impide que la queja avance un paso). |
| Nivel 1: reclamo a la empresa (6C) | texto libre | **Al modelo** (si falla, 6C como siempre). |
| Nivel 2: dato válido del paso, sí/no, opción escrita | entrada limpia | Sigue en reglas (formato, sí/no). |
| FAQ corta (≤ 9 palabras) y trabajo exacto del catálogo (≤ 12 palabras) | texto libre corto | **Al modelo**, con DATOS_EMPRESA. |
| `preguntas_turno` (precio), clasificador, máquina de estados | texto libre | **Al modelo**; quedan como red de seguridad. |

---

## Arquitectura

```
capa_intencion.atender
 └─ _atender
     ├─ conductor.regla_del_turno ─── lista cerrada → reglas (flujo de siempre)
     ├─ None (texto libre) ─────────── conductor.atender
     │    ├─ conductor_estado.sincronizar   (estado único desde sesion.datos y la ficha)
     │    ├─ conductor_modelo.entrada / llamar (JSON, datos personales enmascarados)
     │    ├─ conductor_validador.validar     (rechaza o descarta; 1 reintento con explicación)
     │    └─ conductor._aplicar              (actualiza el estado; la pregunta y los botones los pone el código)
     │    └─ None → red de seguridad (todo el flujo de reglas, como en modo «reglas»)
     └─ invariantes.aplicar (I1–I4)
 └─ conductor.despues  (modo, pendiente, historial, sin bucles tras persona / despedida)
```

| Archivo | Qué hace |
|---|---|
| `apps/chatbot/engine/conductor.py` | Flag, lista cerrada de reglas, turno del modelo, aplicación del plan y `despues`. |
| `apps/chatbot/engine/conductor_estado.py` | Estado único: ficha por servicio, datos generales, solicitud, modo, pendiente. |
| `apps/chatbot/engine/conductor_modos.py` | Modos y tabla de transiciones. |
| `apps/chatbot/engine/conductor_modelo.py` | Mensaje de sistema, entrada JSON, llamada con rotación y plazo. |
| `apps/chatbot/engine/conductor_validador.py` | Validación de la salida del modelo. |

### Estado único (`capa["conductor"]`)

```json
{"modo": "recogiendo_solicitud",
 "servicios": [{"clave": "...", "tipo": {"valor": "arreglar la canal", "origen": "dicho", "evidencia": "..."},
                "lineal": true,
                "medida": {"valor": {"valor": 6.0, "unidad": "ml"}, "origen": "dicho", "evidencia": "6 metros"},
                "cantidad": null}],
 "general": {"ubicacion": {...}, "zona": {...}, "plazo": {...}, "nombre": {...}, "telefono": {...},
             "correo": {...}, "consentimiento": {...}},
 "solicitud": {"enviada": {...}, "visita_agendada": {...}, "visita_fecha": {...}},
 "pendiente": {"campo": "medida", "texto": "¿...?", "retomas": 0},
 "preguntas": ["..."], "historial": [...], "rechazos": [...], "turnos": 7}
```

- Cada campo lleva **origen**: `dicho` (el cliente), `deducido` o
  `confirmado` (el flujo o un botón).
- Los servicios no se duplican (`clave_servicio`: palabras en singular, ordenadas).
- Una canal, cerca o baranda es **lineal**: su medida va en `ml`, nunca en m².
- «No sé las medidas» queda como respondido (`pendiente_visita`): se toman en
  la visita y no se vuelve a preguntar.
- El estado se sincroniza en cada turno con `sesion.datos`, la ficha de
  detalles y `idea_aplicada` (espejos en los dos sentidos), así el flujo de la
  solicitud no pide lo que el cliente ya dijo.

---

## Reglas frente al modelo

| Quién | Qué decide |
|---|---|
| **Reglas** (`regla_del_turno`, lista cerrada) | Eventos: botones, envío de formularios, pin del mapa (`ubicacion:lat,lng`), franjas de la agenda. Formato: celular, correo y el dato limpio del paso. Sí / no **a una pregunta del flujo** (si la última pregunta fue del modelo, el «sí», el «no» o el dato suelto van al modelo). Saludo corto, despedida, salida («no quiero seguir»). Pedir una persona en forma explícita. La escalera de contacto mientras está activa. |
| **Modelo** | Todo lo demás: lo que cuenta el cliente, preguntas, quejas, desahogos, matices («no quiero que me llamen, sigamos por aquí»), medidas en frase, cambios de idea. |
| **Código, siempre** | Los pasos obligatorios: **solo** consentimiento, ubicación y contacto (con sus botones y validadores). La pregunta canónica de cada dato y los botones. Las cifras de precio (solo las del sistema). |

---

## Esquema JSON del modelo

Entrada (mensaje de usuario):

```json
{"ESTADO": {"modo": "...", "servicios": [...], "general": {"telefono": "dado|falta", "...": "..."},
            "solicitud": {...}, "pregunta_pendiente": "medida|null", "ya_sabido": ["servicio", "medida"]},
 "DATOS_EMPRESA": ["texto aprobado", "..."],
 "HISTORIAL": [{"rol": "cliente|asistente", "texto": "... (enmascarado)"}],
 "MENSAJE": "... (enmascarado: [TELEFONO], [CORREO], [NOMBRE] ...)",
 "CORRECCION": "solo en el reintento: qué falló y qué se espera"}
```

Salida:

```json
{"actualizaciones": [{"campo": "medida", "valor": 6, "unidad": "ml", "servicio": "", "evidencia": "6 metros"}],
 "accion": "responder|preguntar_dato|ofrecer_persona|pedir_consentimiento|pedir_ubicacion|pedir_contacto|cerrar",
 "campo": "medida",
 "respuesta": "Perfecto, anoto unos 6 metros de canal."}
```

Los datos de contacto nunca viajan al modelo: solo «dado» o «falta».

---

## Validador

Rechazos de la **respuesta** (se reintenta una vez con la explicación; si
vuelve a fallar, red de seguridad):

| Código | Cuándo |
|---|---|
| `sin_json` | La salida no trae un objeto JSON. |
| `sin_respuesta` | Texto vacío o de más de 600 caracteres. |
| `dato_empresa_no_aprobado` | Cifras o afirmaciones de la empresa (precio, garantía, horario, cobertura, plazo de obra) que no están en DATOS_EMPRESA, el mensaje o el estado. |
| `eco_datos_personales` | Repite un teléfono, correo, dirección, nombre o una marca de enmascarado. |
| `pregunta_repetida` | La pregunta final (la del modelo o la que agregará el código) es la misma que la anterior (I2). |
| `dato_ya_sabido` | Pregunta algo que ya está en el estado o que acaba de recibir (I1). |
| `pregunta_en_modo_sin_pendiente` | Pide datos en contacto_con_persona, solicitud_enviada o cerrada. |

Normalizaciones (no rechazan; se auditan como descarte y la respuesta sigue):

| Código | Cuándo | Qué hace el código |
|---|---|---|
| `accion_normalizada` | Acción desconocida (`aceptar_y_avanzar`, `despedirse`…) o `preguntar_dato` sin campo válido. | Usa el sinónimo (`SINONIMOS_ACCION`) o `responder`. |
| `pregunta_del_flujo` | El modelo pide barrio, ciudad, referencia, nombre, celular o correo (con `preguntar_dato` o en el texto). | Quita esa pregunta y, si ya hay un trabajo anotado, sigue el paso obligatorio (`pedir_consentimiento`, o `pedir_contacto` tras la autorización). Esos datos los pide el flujo después de «Acepto». |

Descartes de **actualizaciones** (la respuesta puede servir; el dato no se guarda):

| Código | Cuándo |
|---|---|
| `sin_evidencia` | La evidencia no está, tal cual, en el mensaje. |
| `tipo_invalido` | No pasa el tipado (número, unidad, zona, plazo, formato de contacto). |
| `lineal_en_m2` | Medida de una canal, cerca o baranda en m². |
| `contacto_sin_consentimiento` | Nombre, celular o correo antes de la autorización. |
| `campo_solo_reglas` | Consentimiento o estado de la solicitud (solo botones y flujo). |
| `queja_no_avanza` | El mensaje es una queja: no avanza ningún paso. |

**Auditoría**: cada rechazo queda en `capa["conductor"]["rechazos"]` (turno,
tipo y código, sin datos personales), en la traza del turno
(`traza_turno.marcar_descarte("conductor_<código>")`) y en el log
(`conductor rechazo=<código>`). La app `apps.auditoria` solo registra accesos
al panel, por eso no se usó.

---

## Modos

| Modo | Pendiente | Entra con |
|---|---|---|
| `explorando` | no | inicio; desvío repetido; tema nuevo tras contacto, envío o despedida |
| `recogiendo_solicitud` | sí (se retoma **una** vez y se suelta) | pedir un dato |
| `contacto_con_persona` | no | pedir una persona |
| `solicitud_enviada` | no | la solicitud creada |
| `cerrada` | no | despedida o salida |

La tabla está en `conductor_modos.TRANSICIONES` y la prueban
`apps/chatbot/test_conductor.py` (`ModosTests`). Tras despedirse o tras el
contacto con una persona, «ok», «gracias», «sí» o un dato suelto reciben un
cierre corto (`conductor.CIERRES`) y ningún paso anterior vuelve a aparecer.

---

## Tiempos

- `LLM_CONDUCTOR_TIMEOUT_S` = 11 s (se acota a 10–12 s).
- Un intento y **un reintento con otro modelo** (`LLM_NUBE_MODELOS`); con un
  solo modelo, el mismo. Los 400 / 429 / 5xx de la rotación **no** abren el
  cortacircuitos; solo un plazo vencido o una caída cuentan.
- La llamada de corrección (tras un rechazo del validador) se hace una sola
  vez, sin rotación: el turno espera como máximo dos plazos (~22 s) antes de
  la red de seguridad.
- Si el modelo responde dentro de un paso del flujo (por ejemplo, una queja en
  el paso del mapa), siguen a la vista los botones y el selector del paso (mapa
  o franjas), y no se retoma una pregunta ya respondida.
- Widget: indicador «escribiendo» y, a los 6 s, «Sigo con tu mensaje, dame
  unos segundos…» en el mismo indicador (sin duplicados). El navegador corta
  a los 180 s.
- **Producción**: subir el `--timeout` de gunicorn a 60 s o más (por defecto
  corta a los 30 s).

---

## Flags

| Variable | Valor | Efecto |
|---|---|---|
| `LLM_MODO` | `conductor` | Modo conductor. Es el valor por defecto en `config.settings.development` (fuera de las pruebas). |
| `LLM_MODO` | `reglas` | Comportamiento de siempre. Por defecto en `base.py`, producción y pruebas. |
| `LLM_CONDUCTOR_TIMEOUT_S` | 10–12 (11) | Plazo de cada llamada del modo conductor. |
| `LLM_PROVEEDOR` | `ninguno` | Sin modelo: el modo conductor se desactiva solo (`conductor.activo()`) y responde la red de seguridad. |

### Volver a «reglas» en un minuto

1. En `.env`: `LLM_MODO=reglas`.
2. Reiniciar el servidor (`runserver` o el servicio de gunicorn).

No hay migraciones ni datos que tocar: el estado `capa["conductor"]` se ignora
en modo «reglas».

---

## Pruebas

```bash
python manage.py test apps.chatbot.test_conductor --parallel 1
python manage.py test tests.guiones.test_conductor_guiones --parallel 1
```

- `apps/chatbot/test_conductor.py`: tabla de modos, cada rechazo y descarte,
  estado único, rotación y plazo, lista cerrada de reglas, reintento y red de
  seguridad, una prueba por invariante I1–I4 en modo conductor.
- `tests/guiones/test_conductor_guiones.py`: el canal de 6 m, las puertas
  (repello) y la C27, con salidas simuladas del modelo
  (`tests/guiones/conductor_falso.py`). Cada uno verifica: sin volver a pedir,
  sin pregunta repetida, sin bucle tras persona o despedida, queja no
  consumida y pin del mapa como evento (0 llamadas al modelo).
- El resto de la batería corre en modo «reglas» (`LLM_MODO=reglas` en
  pruebas).
