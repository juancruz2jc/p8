# Orden de decisión por turno del chat

## Modo conductor (diciembre de 2026, Fase 1; reparto N13, correcciones N14)

Con `LLM_MODO=conductor` (por defecto en desarrollo) y un modelo disponible,
el **modelo conduce el proyecto** y las **reglas conducen la fase de datos**
(consentimiento → nombre → teléfono → correo → mapa → resumen → envío).

0. Al entrar (`capa_intencion.atender`), **antes del consentimiento**: el
   nombre, el celular, el correo y la dirección del mensaje se guardan solo
   en memoria (`conductor_datos`) y todo el turno ve el texto enmascarado.
1. En `capa_intencion._atender`, tras leer la opción escrita,
   `conductor.decidir`:
   - botones del conductor: «Sí, sigamos» abre la fase de datos; «Todavía no»
     vuelve a conversar; «Cotizar» con un trabajo anotado abre la fase de datos;
   - **fase de datos**: la respuesta del paso validada por formato va directo
     al flujo; datos de otro paso van a su campo; una pregunta o queja en un
     paso **cerrado** (`conductor_config.CAMPOS_SIN_PREGUNTAS`) recibe la
     respuesta fija; en un paso **abierto** responde el modelo y la regla
     retoma el paso una vez; al segundo desvío, una persona;
   - **lista cerrada** (`regla_del_turno`): eventos, pin del mapa, persona,
     despedida, salida, escalera de contacto activa → el flujo de abajo;
   - oferta pendiente + «sí» / «todavía no», o «quiero cotizar / agendar» →
     reglas del conductor;
   - todo lo demás, **incluido el saludo** → el modelo (`conductor.atender`):
     acciones `responder`, `preguntar_dato` (solo datos del proyecto),
     `ofrecer_persona`, `cerrar`, `proponer_cotizacion` (con mínimos, N14:
     trabajo y medida o cantidad → «¿Seguimos con la cotización?»; el barrio
     o la ciudad no se preguntan).
   - **N14, antes del modelo** (en este orden): el camino «Hablar con una
     persona» del precio si está activo; los botones del precio (seguir /
     persona) y de la persona (sí / no); la fase de datos; el cierre tras la
     persona («¿Tienes alguna otra pregunta o ya finalizamos?»); «ok» justo
     después de la respuesta guiada de precio → seguir; la despedida según
     el estado («solo preguntaba», «gracias» con la solicitud enviada); con
     la solicitud enviada, «¿para cuándo quedó la visita?» desde el estado;
     y una pregunta de precio sin medidas → `PRECIO_GUIADO` con dos botones.
   - En la fase de datos: «Ningún horario me sirve» (botón o escrito) →
     visita por coordinar; «no tengo correo / celular» → se sigue (basta
     uno); el pin del mapa va directo a las reglas, sin entendimiento.
   - Políticas (materiales, pagos, garantía, plazos, cobertura, horarios,
     descuentos, licencias): sin entrada aprobada, `POLITICA_SEGURA`;
     materiales, siempre las dos modalidades (`conductor_politicas`).
2. Si el modelo falla o el validador lo rechaza dos veces: **un texto según
   el motivo** (`conductor.texto_por_motivo`; «no te entendí» solo si falló
   la comprensión) y, al segundo fallo de comprensión seguido, una persona.
   Ningún manejador de los niveles de abajo interpreta ese texto.
3. Después de las invariantes (I1–I4), `conductor.despues` actualiza el modo,
   el historial y, al confirmar el resumen, responde con el modelo las dudas
   guardadas en los pasos cerrados. N14: la **guarda de ofertas de persona**
   (`_guarda_persona`) deja como máximo una cada 5 turnos y solo en los casos
   permitidos (la pidió, el precio, la segunda queja o el segundo fallo).

Detalle, acciones por modo, `CAMPOS_SIN_PREGUNTAS`, esquema JSON, validador y
cómo volver a «reglas» en un minuto (`LLM_MODO=reglas` en `.env` y reiniciar):
`docs/modo_conductor.md`. Con `LLM_MODO=reglas`, o sin proveedor de modelo,
todo lo que sigue aplica sin cambios.

## Principio rector (diciembre de 2026)

1. **Las reglas resuelven solo la entrada limpia**: un botón exacto, un dato
   válido, un sí o un no claros, un saludo o una despedida, o una
   meta-intención explícita (pedir una persona, queja, cancelar, «no
   entiendo»). También una pregunta **corta** (9 palabras o menos) cuyo tema
   encuentran, iguales y sin empate, la FAQ aprobada y la base de
   conocimiento, y un trabajo exacto del catálogo en 12 palabras o menos.
2. **Todo lo demás va al modelo** (nube o local) con el paso, la ficha y el
   bloque **DATOS_EMPRESA** (las 2 entradas aprobadas más parecidas de
   `data/conocimiento_p8.json`, unos 220 tokens como máximo).
3. **El respaldo es el último recurso**: solo si el modelo no está, vence su
   plazo, no tiene cupo, falla o el validador descarta su frase. Sin modelo,
   una coincidencia fuerte con un dato aprobado responde ese texto; si no, el
   **respaldo cálido** (tres variantes, sin repetir, 45 palabras como máximo),
   y la pregunta queda anotada.
4. Ningún manejador de reglas, FAQ por reglas ni plantilla de «sin dato»
   responde un mensaje no limpio antes de consultar al modelo. Lo prueban
   `tests/guiones/test_conocimiento.py` (matriz y guiones G13 a G23).

### Por qué (conversación real con el modelo local, Parte 0)

Con `LLM_PROVEEDOR=local` y Ollama encendido, los cuatro turnos de la
conversación salieron como «Motor de reglas»:

| Turno del cliente | Decidió | Origen guardado | ¿Modelo? | Plantilla |
|---|---|---|---|---|
| «Quiero hablar con un asesor» | Nivel 1 (`nivel1_pedir_persona`) | reglas | No (correcto) | E1 de la escalera |
| «Prefiero contarte aquí» | `contacto_persona` (botón escrito) | reglas | No (correcto) | «Dale, cuéntame en una frase…» |
| «Es que tengo una idea de obra, aún cruda y quisiera ver si ustedes me pueden prestar ese servicio» | `idea_primero` → FAQ `servicios_ofrecidos` (señal `faq_clara`) | reglas | **No** | Catálogo completo |
| «Solo prestan sus servicios en Popaán?» | `_pregunta` → asesor (`duda_segura`) | reglas | Asesor local, sin dato | «Ese dato no lo tengo a la mano…» |

- **F1, el modelo nunca entendió el turno.** Era una decisión de diseño (6A),
  no un defecto: `entendimiento_modelo.activo()` exigía
  `LLM_PROVEEDOR == "nube"`, y `capa_intencion._usar_modelo()` excluía el
  proveedor local («queda fuera del camino crítico»). Ahora el nivel 3 corre
  también con el proveedor local (`ENTENDIMIENTO_LOCAL=True` por defecto).
- **F2, «Popaán».** La FAQ aprobada y la búsqueda del asesor no toleraban
  errores de tipeo, así que «popaan» no encontró «popayan» y el asesor cayó
  en la plantilla fija. Ahora `conocimiento.buscar_conocimiento` corrige con
  difflib (parecido ≥ 0,8, misma primera letra) y reconoce sinónimos.
- **F3, el mensaje largo tomado como FAQ.** «…me pueden **prestar** ese
  **servicio**» casó con el patrón «servicio prestan» de
  `servicios_ofrecidos`, y `necesita_modelo` daba la señal `faq_clara` sin
  límite de largo. Ahora la FAQ por reglas exige 9 palabras o menos y el tema
  confirmado por la base de conocimiento. Sin modelo, el caso «tengo una idea
  sin detalle» responde «Claro que sí, con gusto. Cuéntame cómo la imaginas,
  aunque sea a grandes rasgos.», sin catálogo.
- **F4, el dato existía pero no llegaba.** La sede en Popayán y la cobertura
  con viáticos estaban en `faq_aprobada.json` y `FAQ_BASE`, pero el asesor no
  los veía y el modelo no los recibía. Ahora van en DATOS_EMPRESA.
- **El origen.** Un turno donde el modelo no respondió quedaba como
  «reglas», y la etiqueta decía «Motor de reglas». Ahora es `respaldo`, con
  su motivo (ver «Origen visible»).

### Manejadores que respondían texto no limpio sin consultar al modelo (0d)

| Manejador | Con nube | Con local (antes) | Arreglo |
|---|---|---|---|
| `decision_modelo.necesita_modelo` señal `faq_clara` → `idea_primero._responder_faq` / `responder_faq` | Sí, sin límite de largo | Sí | 9 palabras o menos y tema confirmado por `conocimiento.confirma_faq` (sin empate) |
| `necesita_modelo` señal `trabajo_limpio` | Sí, sin límite de largo | Sí | 12 palabras o menos |
| `idea_primero.atender`: FAQ aprobada también para mensajes que no son preguntas | Solo si el modelo fallaba | Sí | 9 palabras o menos y tema confirmado |
| `capa_intencion._pregunta` / `router` asesor → `duda_segura` → «Ese dato no lo tengo a la mano» | Solo si el modelo fallaba | Sí | `duda_segura.sin_modelo`: dato aprobado o respaldo cálido |
| `router` paso 3 (FAQ de `nlp_engine` / `FAQ_BASE`, p. ej. «trabajan en…») | Solo si el modelo fallaba | Sí | Sigue para mensajes cortos; máximo 45 palabras |
| `preguntas_turno.atender` (precio): «¿me cobran el transporte…?» como precio de obra | Solo si el modelo fallaba | Sí | Si la base encuentra con fuerza otro tema (viáticos, visita…), no responde como precio |
| `intencion_turno` (clasificador) y la máquina de estados | Solo si el modelo fallaba | Sí | Sin cambio: ahora solo actúan tras el modelo o sin modelo |

## Tres niveles (vigente desde diciembre de 2026)

Todo mensaje escrito por el cliente pasa primero por estos niveles, **antes
de cualquier manejador de paso** (incluido el de la autorización de datos).
Implementación: `capa_intencion.atender` → `meta_intencion.py`.

| Nivel | Qué atiende | Quién decide | Modelo |
|---|---|---|---|
| 0 | Botones (valores `__…`, opción escrita igual a una visible) y el flujo de contacto con una persona si está activo (`contacto_persona.atender`). | Código | Nunca |
| 1 | **Meta-intenciones**: `pedir_persona` («quiero hablar con un/el/mi/algún asesor», «kiero hablar con alguien», «me pasas con un humano», «quiero que me llamen», «No, quiero hablar con el asesor»); reclamo a la empresa (6C); **queja o frustración** de nivel medio o alto, y siempre «no me entiendes» / «ya te lo dije» sin más contenido (`quejas.py`); **no entiendo** («no entiendo», «¿qué?», «¿cómo así?»); **cancelar** («cancelar», «ya no quiero»); «no sé las medidas» fuera de su paso. Tolera errores de tipeo (`quejas.normalizar` + parecido de palabras ≥ 0,8). | `meta_intencion.detectar` | Nunca (0 llamadas) |
| 2 | **Respuesta limpia a la pregunta del paso**: el dato válido del campo (con o sin relleno), sí/no a la última pregunta, la opción escrita. | Reglas y validadores locales (`decision_modelo.dato_sin_relleno`, `dato_limpio`, `ayuda_turno.valor_si_no`) | Nunca |
| 3 | Todo lo demás. | El modelo, en la nube o el local (`decision_modelo.necesita_modelo` → `turno_con_modelo`), con DATOS_EMPRESA. Sin modelo o si falla: lo aprobado con coincidencia fuerte y, al final, el **respaldo cálido**. | Solo aquí |

**Regla de oro**: ningún manejador de paso consume texto libre que no sea una
respuesta limpia a SU pregunta.

### Respuesta limpia estricta (sí / no y botones)

En un paso con botones o con una pregunta de sí o no, un texto libre es
respuesta limpia **solo** si es igual a la etiqueta de un botón o si es una
respuesta corta de **máximo 3 palabras** de esta lista: sí, si, no, acepto,
no acepto, autorizo, ok, okey, dale, listo, claro, vale, perfecto, correcto,
de una, no gracias, para nada («por favor» de cortesía no cuenta). Una frase
que empieza con sí o no y trae más contenido («No, ahora mismo quiero tener
ese contacto aquí», «no, mejor otro día», «No, mejor la cocina») **no** es
limpia: pasa por las meta-intenciones (nivel 1) y el nivel 3.
Implementación: `regex_validators.respuesta_corta` / `si_corto` / `no_corto`.

Pasos revisados (todos usaban antes «empieza por sí/no», `es_afirmacion` /
`es_negacion`):

| Paso | Dónde |
|---|---|
| Autorización del contacto con una persona (S2) | `contacto_persona.atender` (paso `autorizacion`) |
| Oferta de contacto tras un reclamo (Sí / No) | `contacto_persona.atender` (paso `ofrecer`) |
| E1 de la escalera («Que me contacten» / «Prefiero contarte aquí») | `contacto_persona._atender_conversa` |
| Autorización de la cotización: «no, mejor otro día» | `capa_intencion.atender` → `contacto_persona.posterga_respuesta` |
| Confirmar la idea («¿Es eso?») y trabajo especial | `idea_primero` (confirmación, «es otra cosa», «no» a la oferta, «no sé») |
| Trabajo personalizado, idea, paquete y corrección («¿es correcto?») | `conversation_manager` (`SENTINEL_PERSONALIZADO_SI`, `SENTINEL_IDEA_CONFIRMAR`, paquete, `SENTINEL_CONFIRMAR_CORRECCION`) |
| Intención «sí/no» del clasificador | `intencion_turno` (respuesta corta) |
| Sí / no contra la pregunta pendiente y la última pregunta | `preguntas_turno.si_o_no` (máx. 3 palabras), `ayuda_turno.valor_si_no` |

La autorización de la **cotización** ya era estricta (`FRASES_ACEPTO_DATOS` /
`FRASES_NO_ACEPTO_DATOS`, frase exacta).

Respuestas del nivel 1 (`meta_intencion.responder`): máximo 45 palabras; una
frase que reconoce + la pregunta del paso en una frase
(`ayuda_turno.EXPLICACION_*`; en la autorización: «Necesito tu permiso solo
para guardar tus datos y que el equipo te contacte.») + los botones del paso y
«Prefiero hablar con una persona». Nunca el texto legal completo, «Por
ejemplo, toca Acepto», «Resumen de tu solicitud» ni «visita técnica» como
respuesta genérica.

**Pedir una persona** (`contacto_persona.iniciar_persona` → `escalar`): sin
cotización y por la **escalera de contacto** (`docs/escalera_contacto.md`):
E1 conversa primero («Cuéntame en una frase qué necesitas…» con «Que me
contacten» / «Prefiero contarte aquí»); E2 si insiste o toca «Que me
contacten»: autorización (corta si ya leyó el texto legal), nombre y celular;
E3 si no acepta: «Sin problema, no guardo nada…», **sin WhatsApp**; E4 si
pide contacto inmediato y `CONTACTO_EN_VIVO` es False: respuesta honesta. El
WhatsApp es el último recurso, una vez por sesión y solo si el número es
válido. Confirmación sin prometer tiempos (`CONTACTO_PERSONA_TIEMPO`), alerta
`pidio_persona` y «Terminó en contacto». Si había una cotización a medias, el
botón «Seguir con mi cotización» va en un mensaje aparte. El botón «Que una
persona me contacte» y el enlace del widget van directo a E2; lo escrito y
la acción `pedir_persona` del modelo pasan por E1. El widget nunca muestra un
mensaje de «cambio de motor» (antes: «Te voy a conectar con nuestro
asistente de IA…»).
Si durante ese contacto el cliente dice «quiero cotizar» o cuenta un trabajo
(`meta_intencion.cambia_a_cotizar`), el contacto se cierra y sigue la
cotización. «No entiendo» en la autorización del contacto NO es «No acepto».

**Rechazo de la persona** (N4): «no quiero hablar con un asesor», «no
necesito un asesor», «prefiero seguir por aquí», «no quiero que me llamen»
(`intencion_turno.RECHAZA_PERSONA_REGEX`) no es queja: «Listo, seguimos por
aquí.» + la pregunta del paso, sin el botón de persona. Si había un contacto
en curso, se cancela sin pedir más datos.

**Lo ambiguo no se resuelve por reglas** (N4): «me pueden llamar mañana
después de las 5», «quiero una persona de confianza para la obra»
(`PERSONA_AMBIGUA_REGEX`) no piden contacto; y las palabras fuertes sobre la
obra («qué fastidio la gotera», «no entiendo por qué se agrieta la pared»)
no son queja (`frustracion_por_reglas`). Siguen al paso o al nivel 3.
Matrices de falsos positivos en `apps/chatbot/test_meta_intencion.py`.

**Botón de persona**: toda queja lo trae («Prefiero hablar con una
persona»); «no entiendo» y las meta-preguntas solo si el paso no tiene
botones. Nunca después de que ya la pidió (P3). La oferta con texto («¿O
prefieres que una persona…?») sigue con su tope (P2).

**Repetición** (parte 4): si el cliente escribe casi el mismo mensaje
(similitud ≥ 0,6, 2+ palabras) en el mismo paso sin haber avanzado, ese
mensaje no vuelve al manejador del paso: va al modelo (nivel 3) y, sin
modelo, al respaldo honesto («Perdona, creo que no te entendí bien.» + la
pregunta en una frase + botones). A la segunda repetición se ofrece primero a
una persona. Memoria: `capa["repeticion"]`.

**Respaldo honesto**: `duda_segura.RESPUESTA_SEGURA` = «Ese dato no lo tengo a
la mano; una persona del equipo te lo confirma.» con el botón «Que una
persona me contacte» y los del paso. «Visita técnica» solo sale si el cliente
la menciona o como paso del flujo.

La tabla siguiente detalla el orden de las reglas dentro de los niveles 2 y 3.

Con `LLM_PROVEEDOR=nube`, antes del paso 1 va el entendimiento por modelo
(N3): si el mensaje no es una respuesta limpia, el modelo entiende y redacta
una frase y el código decide (ver `docs/senales_necesita_modelo.md`). Si el
modelo falla o el turno es limpio, sigue esta tabla.

Cada mensaje que escribe el cliente pasa por estos pasos en orden. El primero
que lo atiende responde y los siguientes no se ejecutan. El modelo de lenguaje
nunca decide el siguiente paso ni calcula precios.

| # | Paso | Qué atiende | Dónde vive |
|---|------|-------------|------------|
| 1 | Botones y comandos | Clics (valores que empiezan con `__`, valores de las opciones mostradas, tokens del árbol). | `capa_intencion._es_boton` → `preguntas_turno.atender_boton` (`__pt_cotizar_tema__`) e `idea_primero.atender_boton` |
| 2 | Datos estructurados | Correo, celular o medidas válidos en el paso que los pide; mensajes que solo traen datos de contacto. Pasan directo al paso. | `preguntas_turno.atender` (usa `comprension_turno.pasa_validador`, `idea_primero._solo_datos_de_contacto` y `regex_validators.interpretar_medidas`) |
| 2b | Excepción | Una pregunta explícita por un dato ("¿para qué necesitan la dirección?") se atiende en el paso 4 aunque también pasaría como texto libre del campo dirección. | `preguntas_turno.atender` (primeras líneas) |
| 2c | Sí / no contra la última pregunta del asistente | Si la respuesta anterior preguntaba algo con una opción de sí y otra de no (persona, trabajo especial, "¿es correcto?"), un "sí" o "no" corto se toma como ese botón. Así un "no" a "¿Prefieres que una persona te contacte?" no rechaza la autorización de datos que hay debajo. | `ayuda_turno.registrar_si_no` (al final del turno) y `ayuda_turno.valor_si_no` (al inicio del siguiente) |
| 3 | Sí / no contra la pregunta pendiente | Respuestas cortas (hasta 3 palabras, lista estricta) que son "sí" o "no". Solo estas se resuelven contra la pregunta; cualquier otra cosa es una intención nueva y sigue al paso 4. | `preguntas_turno.si_o_no`; la resuelve quien preguntó (`idea_primero._responder_pendiente`, confirmación del árbol, toma de datos) |
| 4 | Pregunta o precio | "¿Por qué me piden este dato?" → explicación fija (`EXPLICACIONES`) y se retoma la pregunta. Pregunta de precio → política de precios sin cifras y el servicio queda como tema actual; si insiste, segunda respuesta más directa (cotización formal al correo). | `preguntas_turno.atender` |
| 4b | Ayuda y recuperación | Meta-preguntas sobre las opciones o el proceso, "¿qué?", "no me respondiste", confusión, molestia y despedida: explicación fija del paso con ejemplo, retomar la última idea o despedirse sin menú. Nunca ofrece una persona por sí solo. | `ayuda_turno.atender` |
| 4c | Trabajo en el paso de dirección | Un trabajo contado en el paso de dirección o referencia se anota como idea y se vuelve a pedir el dato; una dirección real sigue igual. | `idea_primero.idea_en_direccion` |
| 5 | Léxico y reglas de intención | Descripción del trabajo, servicios del catálogo, preguntas abiertas, FAQ aprobada, clasificador de intención, máquina de estados. | `idea_primero.atender`, `faq_aprobada`, `intencion_turno`, `conversation_manager` |
| 6 | Modelo con JSON estricto | Solo lo ambiguo y solo con un proveedor en la nube; la salida pasa por un validador. Con `LLM_PROVEEDOR=local` este paso no se usa en la toma de datos: el campo repregunta con su propio texto (`origen="sin_llm"`). | `comprension_turno._consultar_llm`, `llm_cliente` |
| 5b | Botón de un menú anterior | Etiqueta escrita de un botón que ya no está a la vista (después del léxico). | `ayuda_turno.atender_boton_anterior` |
| 7 | Respuesta segura | El asesor (con la búsqueda en los documentos) o la respuesta fija de respaldo cuando nada de lo anterior aplica. La respuesta del asesor se descarta (respuesta fija) si trae cifras que no salen del mensaje ni de lo consultado, o si es de otro tema. | `router` → `adapter.get_response`, `duda_segura`, `validador_asesor` |

## Persona como último recurso

Después de responder (`capa_intencion._despues`) se cuenta cuántos turnos
escritos seguidos van sin avance real (`ayuda_turno.huella`: ideas, datos y
servicios capturados). Se ofrece una persona solo si:

- el cliente la pidió con un verbo de petición (`intencion_turno.pide_humano`), o
- van 3 turnos sin avance y el turno actual tampoco se resolvió (molestia,
  ayuda o texto ambiguo).

Además: máximo 1 oferta cada 8 turnos y 2 por sesión, y nunca si ya la pidió.

## Contexto del turno

Al final de cada turno (`capa_intencion._despues` → `preguntas_turno.actualizar_contexto`)
se guarda en `intake_state["capa"]["contexto"]`:

- `servicio_actual`: el servicio del que se está hablando (`nombre`, `texto`, `clave`, `unidad`).
  Lo reemplaza un servicio nuevo nombrado y se borra con "otro tema", "otra cosa" u "otro servicio".
- `ultima_pregunta`: tipo (pregunta pendiente o paso del flujo), texto y etiquetas de las opciones.
- `ultima_peticion`: intención y texto del último mensaje escrito por el cliente.
- `ultima_idea`: la última idea de trabajo que contó (sin "quiero..." ni la queja), para
  responder "no me respondiste" con lo que pidió.

"Eso", "ese", "lo mismo" y "lo de antes" se resuelven contra `servicio_actual`
(`preguntas_turno.tiene_referencia`). Un detalle ("¿y en pvc?") se combina con
el tema actual solo si el servicio resultante es una de las opciones del detalle.

## Efecto en la latencia

Medido con `python scripts/medir_orden_turno.py --salida <nombre>`. Las 46 frases de
`tests/frases_independientes_N1.csv` se pasan en tres puntos de la conversación
(inicio, después de "hola" y en el paso del correo), con el asesor simulado.

| Punto | Turnos que llamaban al modelo (antes) | Turnos que llaman al modelo (después) | Mediana de las reglas antes | Mediana de las reglas después |
|-------|---|---|---|---|
| Inicio | 38 | 15 | 22.3 ms | 17.3 ms |
| Después de "hola" | 7 | 0 | 21.1 ms | 13.3 ms |
| Paso del correo | 14 | 2 | 9.2 ms | 7.6 ms |
| **Total (138 turnos)** | **59** (590–885 s con el modelo local) | **17** (170–255 s) | 18.2 ms | 11.3 ms |

Las reglas nuevas no añaden tiempo apreciable (la mediana bajó porque más
turnos se resuelven antes). El ahorro grande es en llamadas al modelo: cada
una tarda de 10 a 15 s con el modelo local.

Resultados: `scripts/resultados/orden_turno_antes_N1.txt` y
`scripts/resultados/orden_turno_despues_N1.txt`.

## Modelo local en el nivel 3 (diciembre de 2026)

| Ajuste | Por defecto | Qué hace |
|---|---|---|
| `ENTENDIMIENTO_LOCAL` | `True` | Con `LLM_PROVEEDOR=local`, el nivel 3 usa Ollama: instrucciones cortas (`instrucciones_modelo_corta.md`, sin cambios), salida JSON y las mismas guardas. `False`: deciden las reglas y el asesor, como antes. |
| `LLM_LOCAL_MODELO` | `CHATBOT_MODEL` (qwen2.5:7b) | Modelo local. |
| `LLM_LOCAL_TIMEOUT` | `12` s | Plazo de la llamada. Al vencer: respaldo cálido, origen `respaldo`, motivo `timeout`. No se llama a otro modelo en ese turno. |

El modelo de la nube y sus plazos no cambian. Con la nube sin cupo en todos
los modelos de la lista (`presupuesto_nube`), el turno cuenta como «modelo no
disponible»: respaldo con motivo `cupo`.

## Origen visible (panel y traza)

| Valor guardado | Etiqueta | Cuándo |
|---|---|---|
| `reglas` | Reglas | Entrada limpia resuelta por las reglas. |
| `validador` | Reglas (validador de datos) | Dato rechazado por un validador local. |
| `llm_nube` | Modelo (nube) | Respondió un modelo de la nube, también el segundo de la lista (su nombre queda en `modelo_nube`). |
| `llm_local` | Modelo local | Respondió el modelo local; `duracion_ms` guarda el tiempo del turno. |
| `respaldo` | Respaldo (sin modelo) | El modelo no respondió o su frase se descartó. Motivo en `motivo_descarte`: `timeout`, `no_disponible`, `cupo`, `excepcion`, `sin_dato` o el de la guarda que la descartó (`cifra`, `promesa`, `lugar_no_aprobado`, `repetida`, `larga`…, la familia «descarte del validador»). |

Un respaldo **nunca** se muestra como «Motor de reglas» (esa etiqueta ya no
existe). Una pregunta de la empresa que el modelo respondió sin dato aprobado
(tema por confirmar) queda con origen de modelo y motivo `sin_dato`: así
aparece en la sugerencia S2 del tablero y en «Preguntas del cliente sin
responder» de la ficha.

## Matriz de pruebas (9a)

`tests/guiones/test_conocimiento.py`, `MatrizTests`: 35 mensajes con errores
de tipeo (31 no limpios y 4 limpios), con cinco proveedores falsos (nube,
local, ninguno, nube caída y local caído).

| Comprobación | Resultado |
|---|---|
| Con modelo (nube o local), cada mensaje no limpio llega al modelo y el modelo recibe DATOS_EMPRESA con su encabezado | 31 de 31, con los dos proveedores |
| Con el modelo caído: respaldo con motivo `no_disponible` (nunca «reglas») y el dato aprobado o el respaldo cálido | 31 de 31, con los dos proveedores caídos |
| Las entradas limpias se resuelven sin llamar al modelo | «cuanto cobran x una visita?», «¿dan garantía?», «¿puedo ver trabajos anteriores?», «kiero remodelar mi baño», «holas», «atienden en piendamo?», «y si la obra queda mal, me responden?», «tienen experiencia con colegios?», «necesito a alguien que me revise unas goteras urgentes» |
| Ninguna respuesta dice «Ese dato no lo tengo a la mano» ni pasa de 45 palabras | Todas |


## El modelo agota el tiempo (G24, diciembre de 2026)

Conversación real con el modelo local: Ollama agotó los 12 s en cada turno no
limpio, así que todo salió por el respaldo.

| Falla | Causa | Arreglo |
|---|---|---|
| D1. «Te soy sincero: *presupuesto te llevará hacer una remodelacion de tu casa…* cambia de precio…» | `preguntas_turno.servicio_del_texto` usaba como nombre del servicio la frase del cliente pasada a segunda persona (`idea_primero._a_segunda_persona`) cuando el léxico no daba un servicio exacto; la plantilla de precio la metía entre asteriscos. | El nombre sale solo del catálogo o del léxico («las paredes»); sin nombre claro, la versión genérica. Sin asteriscos. Revisión de todas las plantillas (Parte 1, abajo). |
| D2. «No entiendo bien tu mensaje» → «Con calma, vamos paso a paso…» + la pregunta del paso | Ninguna meta-intención cubría comentarios sobre el mensaje del chat; «no entiendo» + «tu mensaje» no casaba con `no_entiendo`, y el turno terminó en la molestia leve de `ayuda_turno` con la pregunta del paso. | Nueva meta-intención de nivel 1 `sobre_mensaje_previo` (`engine/mensaje_previo.py`). |
| D3. «Ese mensaje está mal redactado?» → «Buena pregunta. Eso prefiero que te lo confirme el equipo…» | Con «?» se tomó como pregunta de la empresa; el modelo agotó el tiempo y el respaldo lo mandó a «sin dato». | Igual que D2: disculpa y reformulación, nunca «sin dato». |
| D4. Cuatro respuestas seguidas con «¿Agregamos otro servicio o vamos a la cotización?» | `decision_modelo.responder_y_retomar`, `preguntas_turno._con_retoma` y `meta_intencion.reformulacion` agregan la pregunta del paso sin mirar los mensajes anteriores (`pregunta_corta` solo alterna dos variantes). | `capa_intencion._sin_cierre_repetido` (Parte 3). |
| D5. ~12,4 s por turno para recibir una plantilla | Cada turno no limpio volvía a llamar al modelo y esperaba el plazo completo. | Cortacircuitos (`engine/circuito_modelo.py`, Parte 4). |

El nivel 3 ya recibía un historial (4 turnos de hasta 160 caracteres), sin un
tope propio: se recortaba solo si el estado completo no cabía.

### Plantillas sin eco (Parte 1)

Ninguna plantilla inserta la frase del cliente ni pedazos de ella, con o sin
cambio de pronombres. Solo se interpolan valores validados: nombres del
catálogo o del léxico, nombre y ciudad validados, conteos y medidas ya
interpretadas. La prueba `tests/guiones/test_sin_eco.py` recorre con `ast`
todas las plantillas de `apps/chatbot/engine` y falla si encuentra una
interpolación de texto libre. Las excepciones, cada una con su motivo, están
en `PERMITIDAS`: contexto para el modelo, el resumen de la solicitud que el
cliente revisa y las medidas ya interpretadas. Plantillas cambiadas:

| Dónde | Antes | Ahora |
|---|---|---|
| `preguntas_turno.PRECIO_PRIMERA` / `_responder_precio` | «El valor de *{frase del cliente}*…», «Te soy sincero: *{…}* cambia de precio…» | Nombre del catálogo o del léxico, sin asteriscos: «Te soy sincero: el precio de las paredes cambia según…». Sin nombre claro: la versión genérica. |
| `preguntas_turno.PRECIO_OFERTA` | «…dejo lista tu solicitud de {servicio}.» | «…dejo lista tu solicitud.» (no repite el nombre largo; máximo 45 palabras) |
| `idea_primero.CONFIRMAR` | «Entendí: {nombre} («{texto}»). ¿Es lo que necesitas?» | «Entendí: {nombre}. ¿Es lo que necesitas?» / «Por lo que me contaste, entendí: {nombre}. ¿Es eso?» |
| `idea_primero.OTRA_COSA` | «…qué necesitas con «{texto}»…» | «Claro. Cuéntame con otras palabras qué necesitas y lo anoto tal cual.» / «Sin problema. ¿Qué tienes en mente? Escríbelo como te salga y lo dejo anotado.» |
| `idea_primero.ESPECIAL` | «Lo anoto como trabajo especial: «{texto}»…» | «Lo anoto como trabajo especial, tal como me lo contaste…» / «Queda anotado como trabajo especial, con tus palabras…» |
| `idea_primero.NO_SE_ELEGIR` | «…lo dejo anotado como «{texto}»…» | «Tranquilo: lo dejo anotado así y el maestro lo define contigo en la visita.» / «No hay problema: queda anotado y en la visita lo definen juntos.» |
| `idea_primero._nombre_corto` («Vamos por partes…») | ««{frase}»» | Nombre del catálogo o del léxico; si no hay, «un trabajo especial». |
| `idea_primero._registrar_especial` | «…trabajo especial: «{nombre armado con la frase}»» | «Actualicé ese trabajo especial con lo que me cuentas.» / «Ese trabajo ya lo tengo anotado como trabajo especial.» |
| `idea_primero.anotar_en_contacto` | «Anotado: tu idea es «{frase en 2.ª persona}»…» | «Anotado: tu idea queda en tu solicitud, con tus palabras. La revisa el dueño en la visita.» |
| `idea_primero.idea_en_direccion`, `decision_modelo.registrar_trabajo` | «Anotado: «{frase}» queda en tu solicitud…» | «Anotado: esa idea queda en tu solicitud y la revisan en la visita.» / «Anotado: ese trabajo queda en tu solicitud.» |
| `capa_intencion.paso_actual` (trabajo especial) | «¿Agrego «{nombre}» a tu solicitud…?» | «¿Agrego ese trabajo a tu solicitud como trabajo especial?» |
| `conversation_manager.confirmar_tema` | «…¿quieres cotizar esto que me contaste: «{resumen}»?» | «Con gusto. Por lo que veníamos hablando, ¿quieres cotizar el trabajo que me contaste?» |
| `conversation_manager` (necesidad anotada) | «Anoté lo que me contaste: «{resumen}»…» | «Anoté lo que me contaste…» |
| `ayuda_turno` («ya te dije…») | El tema recordado tomaba la frase como nombre. | El tema guarda la frase solo como texto interno (sin nombre visible). |

### Comentarios sobre el mensaje anterior (Parte 2)

Nivel 1, meta-intención `sobre_mensaje_previo`: «no entiendo bien tu
mensaje», «no se entiende», «está mal redactado», «no tiene sentido», «qué
dijiste», «qué quisiste decir», «explícame lo que dijiste», «repítelo»,
«dímelo más claro» y variantes con errores de tipeo («mensje», «ke kisiste
decir»). Nunca corrige una palabra de obra («repello»). Va antes de la queja.

- **Respuesta:** una disculpa corta (tres variantes) y el mensaje anterior
  del chat en simple, en 45 palabras como máximo. Sin pedir autorización ni
  cotización y sin pasar por «sin dato».
- **Con modelo** (y el cortacircuitos cerrado), el modelo recibe
  `mensaje_previo_asistente` (enmascarado) y una `tarea` en la parte
  dinámica; su frase pasa las guardas.
- **Sin modelo o si falla:** `mensaje_previo.version_corta`, que usa la
  versión corta registrada para la plantilla (`VERSIONES_CORTAS`) o, si no
  hay, la primera idea del mensaje y su pregunta.
- **Varias veces seguidas:** se reformula el mismo mensaje de antes, no la
  reformulación. A la segunda vez seguida, se ofrece una persona.
- **En la autorización de datos:** la respuesta corta de siempre
  (`REFORMULA_AUTORIZACION`).

### Cierre sin repetición (Parte 3)

`capa_intencion._sin_cierre_repetido` actúa sobre toda respuesta a un texto
libre que no sea un dato ni una corrección:

- Si la pregunta de retoma ya cerró uno de los dos mensajes anteriores del
  asistente, o salió en los últimos 3 turnos, se quita. Se compara la
  pregunta, aunque cambie la redacción: «¿Agregamos otro servicio…?» y
  «¿Quieres agregar otro servicio…?» cuentan como la misma.
- Si el cliente hizo una pregunta, en su lugar va una invitación abierta
  (`INVITACIONES`, cuatro frases que rotan y no se repiten en 3 turnos). Si
  no, el mensaje termina en la respuesta.
- Los botones del paso siguen a la vista.
- Si una respuesta pasa de 45 palabras, el cierre largo («Cuando quieras,
  seguimos… ¿Agregamos…?») queda en su pregunta o en «¿Qué quieres hacer?».

### Cortacircuitos del modelo (Parte 4)

`engine/circuito_modelo.py`. Cuenta como fallo: plazo vencido, modelo caído o
error. No cuentan el cupo de la nube ni un JSON inválido, porque en esos
casos el modelo respondió a tiempo.

| Ajuste | Por defecto | Efecto |
|---|---|---|
| `MODELO_CIRCUITO_FALLOS_SESION` | 2 | Fallos seguidos en una conversación… |
| `MODELO_CIRCUITO_MIN_SESION` | 3 | …y minutos sin llamar al modelo en ella (respaldo directo). |
| `MODELO_CIRCUITO_FALLOS_GLOBAL` | 4 | Fallos en total (todas las conversaciones)… |
| `MODELO_CIRCUITO_VENTANA_MIN` | 5 | …en esta ventana de minutos… |
| `MODELO_CIRCUITO_MIN_GLOBAL` | 2 | …y minutos sin modelo para todas. |

Pasado el plazo, la llamada siguiente es de prueba: si el modelo responde, el
circuito se cierra; si falla, se abre de nuevo. El turno omitido queda con
origen `respaldo` y motivo `circuito_abierto`: se ve en la traza, en el panel
y en el tablero, en la tarjeta «Respuestas de respaldo» («con el modelo en
pausa»). El estado de la sesión se guarda en `capa["n3"]["circuito"]`. El
estado global vive en la memoria del proceso: con varios procesos de
gunicorn, cada uno lleva su propia cuenta. La ruta del asesor
(`duda_segura.responder_o_respaldo`) también respeta el circuito.

### Historial al modelo (Parte 5)

`decision_modelo.historial_para_modelo` envía los 2 últimos turnos (cliente y
asistente):

- Lo del cliente va con `enmascarar`; lo del asistente, con
  `enmascarar_asistente` (solo contacto y nombres conocidos).
- Tope de unos 150 tokens (`MAX_TOKENS_HISTORIAL`): se recorta primero lo más
  viejo y luego lo más largo.
- Va en la parte dinámica, antes de DATOS_EMPRESA y del mensaje.
- `scripts/evaluar_modelo.py --estimar` muestra su peso en la columna
  «historial medio» (ya va dentro del «prompt medio»).

### Pruebas

- `tests/guiones/test_mensaje_previo.py`:
  - G24 con el modelo local lento y sin modelo;
  - el historial enmascarado en el prompt y la reformulación con el mensaje
    anterior;
  - la matriz de 16 frases en 6 pasos y la autorización;
  - el cortacircuitos por sesión, global, configurable y en el tablero;
  - el cierre sin repetición.
- `tests/guiones/test_sin_eco.py`: la revisión de plantillas y 10 frases
  libres con el modelo lento y sin modelo.
- Reproductor: `python scripts/reproducir_conversaciones.py --falso
  --proveedor-falso local_lento --salida g24_local_lento` (captura
  `captura_g24_mensaje_previo`).

## Reparar sin modelo: ficha con historial (G25, diciembre de 2026)

### El problema

En una conversación real el modelo local agotó el plazo en dos turnos y el
cortacircuitos se abrió; desde ahí todo fue respaldo:

| Turno | Mensaje del cliente | Qué pasó | Causa |
|---|---|---|---|
| T2 | «como estas?» | 12 s de espera y la bienvenida otra vez | No había regla de charla social: la señal `saludo_despedida` exige `rv.es_saludo`, y «cómo estás» no lo es. El turno fue al modelo y, al vencer, `idea_primero` respondió con `_bienvenida`. |
| T4 | «Pintar las paredes de mi casa» | Llamó al modelo (12 s perdidos) | `_trabajo_limpio` exigía que cada trabajo fuera `tipo == "servicio"`; «pintar las paredes» es la familia `pintura_interior` (`tipo == "elegir"`, empaste o solo pintura). Con el segundo vencimiento se abrió el circuito. |
| T5 | «ok» | La pregunta de la pintura se cambió por la pregunta abierta | `_bienvenida` reemplazó la pregunta pendiente «elegir». |
| T8 | «Quisiera saber si ustedes hacen varios servicios o solo uno y el tema de cotización cómo se maneja?» | «Listo, el baño. ¿Qué quieres hacer en el baño?» | Con el circuito abierto, la pregunta pendiente «abierta» llamó a `lexico.resolver`. «varios» pasó a singular («vario»), y en la fonética b/v queda «bario», a una letra de «banio» (baño, 5 letras, distancia 1 permitida). El turno se tomó como un trabajo nuevo. |
| T9 | «No te hablé de ningún baño» | «¿Qué tienes en mente?» y la pintura perdida | La regla `ningun` de la pregunta «elegir» del baño llevó a `_otra_cosa`. La pintura ya se había perdido: la ficha tenía una sola pregunta pendiente y `_idea` la había reemplazado. |
| T11 a T15 | «Nada que ver», «No me entiendes», «Ya te lo dije» | «¿Qué trabajo tienes en mente?» cada vez | La queja del nivel 1 reformula la pregunta del paso, sin memoria de la ficha. La persona de la 2.ª queja no se ofrecía porque `pidio_persona` estaba activo desde T6. |

### Manejadores que, con el modelo caído, respondían una pregunta de la empresa con un flujo de trabajo

- `idea_primero._responder_pendiente`, ramas «abierta» y «elegir»: `lexico.resolver` sobre la pregunta.
- `idea_primero.atender` → `_idea`: `describe_trabajo` deja pasar las preguntas que traen palabra de precio.
- `contacto_persona._atender_conversa`: tras «Prefiero contarte aquí» cierra el contacto y deja el texto al camino normal (que lo tomaba como trabajo).
- `meta_intencion.cambia_a_cotizar`: la palabra «cotización» dentro de una pregunta.
- La base de conocimiento: «solo hacen» (de `cobertura_popayan`) ganaba sobre los servicios.

### Orden sin modelo (vigente)

1. **Meta-intenciones** (`meta_intencion.detectar`): persona, rechazo de persona, sobre el mensaje anterior, cancelar.
2. **Reparaciones** (`reparacion.py`), en este orden:
   - la respuesta a una corrección pendiente;
   - la corrección («no te hablé de X», «quita X», «no pedí X», «eso no»);
   - la queja de no entender («ya te lo dije», «no me entiendes», «nada que ver», «otra vez lo mismo»);
   - la charla social («cómo estás», «qué tal», «gracias», «ok», «jaja», «perfecto», «listo», «buenas»).
3. **Respuesta limpia** al paso: botones, datos, sí/no a la última pregunta.
4. **Preguntas** sobre la empresa (`pregunta_empresa.py`):
   - nunca abren un trabajo;
   - las de dos partes se responden con 2 entradas aprobadas de coincidencia fuerte (una por parte) en unas 70 palabras, **antes** de llamar al modelo (nivel 2 antes del 3; con modelo también);
   - las de una parte siguen la ruta de dudas (el asesor con el modelo o, sin modelo, `duda_segura.sin_modelo` con la misma base);
   - sin coincidencia fuerte, respaldo cálido;
   - la pregunta pendiente y sus botones se conservan.
5. **Trabajos** por léxico (`idea_primero`): solo con un pedido.
6. **Respaldo cálido**.

El manejador de trabajos del catálogo nunca responde preguntas.

### Historial de la ficha con deshacer (Parte 1)

La «ficha» es lo que el chat tiene anotado del trabajo del cliente:

- los servicios agregados;
- el servicio en curso;
- la pregunta pendiente con su trabajo;
- la cola de trabajos;
- los datos validados (solo el campo, nunca el valor).

`capa_intencion.atender` toma una instantánea antes y después de cada turno.
`ficha_historial.registrar_turno` guarda cada diferencia en
`capa["ficha"]["historial"]`, dentro de la sesión, sin migración. Cada
entrada lleva:

- el turno y la acción: agregado, cambiado, quitado, movido, restaurado o deshecho;
- el origen: `reglas`, `modelo` o `cliente` (un clic);
- el disparador: la regla, las palabras del cliente y si fue un error de tipeo (`traza_turno.marcar_disparador`);
- lo que había antes (`previo`).

Comportamiento:

- Contar un trabajo nuevo mientras otro espera respuesta ya no lo borra: el anterior pasa a la cola («Anoto para después …»). La excepción es que el cliente diga que cambia de idea («mejor…», «en vez de…»).
- La corrección quita **solo** el elemento que nombra (`ficha_historial.deshacer`). Si ese elemento había reemplazado la pregunta anterior, la restaura y la saca de la cola.
- Sin objeto claro («eso no»), la corrección pregunta antes: «¿Quitamos el piso y seguimos con la pintura de las paredes en tu casa?» (Sí, quítalo / No, déjalo).
- Si nombra algo que no está anotado: «Tienes razón, perdona; eso no queda anotado. Sigo con …».

### Detección prudente (Parte 2)

- **Preguntas de la empresa.** Una pregunta es de la empresa si tiene «?», una interrogativa, «ustedes», «cómo se maneja», «hacen», «cuánto», «quisiera saber»… y no trae un pedido explícito («¿me pueden pintar la sala?», «quiero cotizar…»). Nunca abre un trabajo: ni la pregunta pendiente ni el clasificador lo hacen.
- **Lo que suena igual** cuenta como igual, sin confirmación: b/v, s/z/ce/ci, k/c/qu, ll/y, la h muda.
- **El error de tipeo**:
  - se corrige solo en palabras de 5 letras o más, a distancia 1, contra el léxico;
  - nunca en una palabra común (`lexico.PROTEGIDAS`, ampliada con «varios», «mismo», «tema», «maneja»…);
  - un trabajo hallado solo por tipeo pide confirmación: «¿Te refieres a …?» (Sí, eso / No, otra cosa).
- La traza guarda el disparador de cada detección.

### Regla «limpio» (Parte 3)

Un trabajo claro se resuelve por reglas, sin llamar al modelo
(`decision_modelo._trabajo_limpio`, hasta 14 palabras). Es claro cuando:

- es un servicio del catálogo, o una familia del léxico con un verbo de obra («pintar las paredes de mi casa»);
- no trae «?», queja ni palabras de duda («no sé», «creo», «tal vez»…).

### Charla social y reparaciones (Partes 4 y 5)

- **Charla social.** Respuesta corta y cálida con variantes que no se repiten.
  - Sin un paso a medias, agrega una retoma suave que nunca es la pregunta del turno anterior: «Cuando quieras, seguimos con …».
  - A mitad de un paso (elegir, árbol, datos), solo el acuse: la pregunta y sus botones quedan.
  - «ok», «listo» y «perfecto» son la respuesta limpia cuando el paso pide sí o no.
- **Quejas seguidas**, contadas en `capa["reparacion"]`:
  1. lo anotado + «¿Seguimos con eso o prefieres cambiarlo?» (Seguir con eso / Cambiar el trabajo);
  2. una persona («Que me contacten»), aunque la haya pedido antes sin dejar sus datos;
  3. el último recurso de la escalera (WhatsApp una vez, o «Que me contacten»);
  4. y siguientes: frases sin pregunta.

  Solo se usan nombres del catálogo o del léxico y el lugar validado; nunca la frase del cliente.

### Arranque en frío del modelo local (Parte 7)

- `LLM_LOCAL_KEEP_ALIVE` (30m) manda sobre `OLLAMA_KEEP_ALIVE`.
- Al arrancar, `apps.py` precalienta el modelo local en el mismo hilo de la precarga del RAG (primero el modelo), sin bloquear; se apaga con `CHATBOT_PRECALENTAR_LOCAL=False` o con `CHATBOT_PRECARGAR=0`.
- La primera llamada tras más tiempo que el keep_alive sin uso usa `LLM_LOCAL_TIMEOUT_FRIO` (40 s). Si vence ese plazo, **no cuenta** para el cortacircuitos; la siguiente ya no es en frío.
- La nube no cambia.

### Decisión de cada turno (Parte 8b)

`capa["decision"]` (y las últimas 40 en `capa["decisiones"]`) guarda:

- `nivel`: 1 reglas, 2 base de conocimiento, 3 modelo, 4 respaldo;
- `intencion` y `accion`;
- `llamada_modelo`;
- los cambios de la ficha del turno.

La marca el manejador que decide (`traza_turno.marcar_decision`); si ninguno la marca, se deduce de la intención. Las pruebas afirman la decisión, no solo el texto.

### Pruebas

- `tests/guiones/test_g25_reparacion.py`:
  - G25 con el falso `local_vence_2` (vence en las dos primeras llamadas), con el circuito abierto desde el inicio y sin proveedor;
  - la matriz de 20 preguntas, 15 correcciones y 15 frases sociales.
  - en G25 ningún turno llama al modelo: T2 y T4 son reglas y T8 la base de conocimiento.
- `apps/chatbot/test_reparacion_ficha.py`: tipeo, preguntas de la empresa, regla «limpio» contando llamadas, charla social y arranque en frío.
- Reproductor: `python scripts/reproducir_conversaciones.py --falso --proveedor-falso local_vence_2 --salida g25` (captura `captura_g25_reparacion`).

## Batería en cero y guarda de red (diciembre de 2026)

- **Sin proveedor no es una falla.** Con `LLM_PROVEEDOR=ninguno`, igual que con
  `local`, el clasificador de la toma de datos (`rules/comprension_turno.py`)
  no consulta el modelo: origen `sin_llm` y el campo repregunta con su propio
  texto («ahorita no me acuerdo» en el correo). El menú «No estoy seguro de
  haberte entendido» queda solo para la nube elegida que no responde
  (`llm_fallo`).
- **La despedida no borra la pregunta pendiente** («chao», «hasta luego»):
  la despedida promete «cuando vuelvas, seguimos donde íbamos» y así es; sin
  botones en el mensaje de despedida.
- **Precalentar el modelo local** solo con `LLM_PROVEEDOR=local`, con
  `CHATBOT_PRECALENTAR_LOCAL` encendido y nunca en las pruebas
  (`entendimiento_modelo.debe_precalentar`, `settings.EN_PRUEBAS`).
- **Guarda de red en las pruebas** (`apps/core/guarda_red.py`): corta toda
  conexión fuera de esta máquina y al puerto de Ollama. La prueba que lo
  intente falla con «GUARDA DE PRUEBAS: la prueba intentó una llamada REAL
  a …», aunque el código atrape el error. La activan
  `apps/core/test_runner.py` (`TEST_RUNNER`, para `manage.py test`) y
  `conftest.py` (pytest). Un servidor falso en otro puerto local sí se permite.
- **Pruebas que dependían del entorno**: cada una fija su proveedor con
  `override_settings` (no depende de `LLM_PROVEEDOR` de la consola).

## G26: la ficha como fuente de verdad (diciembre de 2026)

### El problema

En una conversación real con la nube conectada, el cliente dijo en el primer
mensaje «Tengo mi casa de dos pisos, quiero cambiarle la pintura» y, durante
once turnos, el asistente le volvió a preguntar «¿Qué trabajo tienes en
mente?», incluso pidiendo disculpas por repetir. La causa no fue una sola:

| Turno | Qué pasó | Capa | Causa |
|---|---|---|---|
| T3 | «¿Qué quieres pintar?»; casa y dos pisos se pierden | reglas (`idea_primero`) | nada guardaba el inmueble ni los pisos |
| T7, T9 | el modelo dice «visita técnica gratuita»; se descarta | modelo → respaldo | `visita_fuera_de_lugar` y `promesa` dependían de la etiqueta del modelo, no de que el cliente preguntó el precio |
| T7 | la pintura desaparece de la ficha | `decision_modelo.responder_y_retomar` | en el paso «inicio» abría la pregunta del trabajo y borraba la que esperaba (pintura) |
| T11–T15 | «¿Qué trabajo tienes en mente?» tres veces, con disculpas | `meta_intencion.reformulacion` | la pregunta salía de una constante (`PREGUNTAS_CORTAS["inicio"]`), sin mirar la ficha |
| T21 | «Toda la casa» reemplaza la pintura por «una casa» | `idea_primero._solo_lugar_escrito` → `_idea` | un lugar sin trabajo se tomaba como idea nueva |
| T21 | HTTP 400 `json_validate_failed`; circuito abierto en T23 | `entendimiento_modelo._llamar_rotando` | solo el 429 rotaba; con `LLM_NUBE_ESFUERZO` vacío el modelo razonaba sin límite y agotaba los 180 tokens de salida |

### La ficha como fuente de verdad

La ficha es lo anotado en la sesión: los trabajos (`ficha_historial`) y,
desde G26, los **detalles de la obra** en `capa["detalles"]`
(`engine/detalles_obra.py`): inmueble, pisos, «toda la casa», m²
aproximados, por dentro o por fuera, el espacio («solo el baño»), la ciudad,
el plazo y si pidió un estimado. Se extraen por reglas **antes** del turno
(`capa_intencion._anotar_detalles`), así ninguna capa (reglas, modelo o
respaldo) los puede perder. Los textos se arman con los valores
normalizados («Anoto: casa de dos pisos.»), nunca con la frase del cliente.

### Un solo punto elige la siguiente pregunta

`engine/siguiente_pregunta.py`, función `siguiente_pregunta(ficha, contexto)`,
elige la pregunta por lo que **falta**, en este orden: trabajo → alcance (la
pregunta abierta del trabajo, p. ej. qué partes pintar) → tipo de inmueble →
pisos (si es una casa) → medidas aproximadas → ubicación → plazo.
`contexto["evitar"]` lleva las preguntas que no se pueden repetir. Con el
trabajo anotado nunca devuelve «¿Qué trabajo tienes en mente?»; sin el
trabajo, no pregunta lo demás.

Las plantillas que antes preguntaban con una constante ahora la consultan:
`decision_modelo.pregunta_corta` (paso «inicio»),
`decision_modelo.responder_y_retomar`, `meta_intencion.reformulacion` (quejas,
«no te entiendo», rechazo de persona) y la oferta de persona de
`ayuda_turno` (con ficha ya no pide el trabajo). Las demás (respaldo de
dudas, `PIDE_REPETIR`, `RETOMAS`, plantillas de precio sin servicio) solo se
usan sin trabajo en curso; si alguna llegara a pedirlo, la corrige la
guarda I1 antes de enviar.

Pintura tiene su propio alcance: paredes por dentro, fachada o exterior,
techos y **«Toda la casa»** (todas las opciones a la vez). «Todas esas» elige
todas las opciones del turno anterior (`idea_primero._elegir_todas`): la
primera sigue y las demás quedan en la cola. Un mensaje que es **solo
detalles** («toda la casa», «de dos pisos») con un trabajo esperando no lo
reemplaza: queda en la ficha y se retoma la pregunta.

### Invariantes (I1–I5)

`engine/invariantes.py` revisa **cada** respuesta justo antes de enviarla,
la haya producido la capa que sea (I5, en `capa_intencion.atender`):

- **I1.** Ninguna respuesta pide algo que la ficha ya tiene (el trabajo, el
  inmueble, los pisos, las medidas, la ciudad): se cambia por la que falta.
- **I2.** Ninguna respuesta termina con la misma pregunta que la anterior:
  se reconoce lo anotado («Tengo anotado: …») y se propone otro paso (otra
  pregunta de la ficha; si el paso tiene botones, se invita a elegir entre
  ellos; sin trabajo, la lista de servicios; si no hay nada más, una persona).
  No es un bucle, y I2 no aplica, cuando el cliente hizo una pregunta (se
  responde y se retoma el paso) o tocó un botón. En la toma de datos y en un
  paso con botones, I2 solo aplica tras un reclamo explícito («ya te dije»,
  «no me respondiste»): ahí el dato hace falta, su pregunta sigue cerrando la
  respuesta y la oferta de una persona va justo antes.
- **I3.** Una disculpa nunca va seguida de una pregunta que ya se repitió (dos
  veces en las últimas tres respuestas) o que el cliente reclamó, salvo que
  la respuesta ya ofrezca una persona. Reformular **una vez** la pregunta que
  el cliente no entendió («no entiendo», G24) sí se permite.
- **I4.** A la segunda señal seguida de molestia («ya te dije», «no me
  entiendes»…) se ofrece una persona, salvo que ya la haya pedido o
  rechazado.

Lo que hizo la
guarda queda en `capa["invariantes"]["aplicadas"]`. El arnés de guiones
(`tests/guiones/motor.verificar_invariantes`) verifica I1–I4 en cada turno de
todos los guiones, y el reproductor de evidencias las cuenta.

### Regla «limpio» (G26, 3b)

Un trabajo se resuelve sin el modelo solo si el léxico y los detalles de la
obra consumen **todo** el mensaje (`decision_modelo._trabajo_limpio`): si
queda una palabra con contenido que nadie conoce, lo entiende el modelo. El
acuse de los detalles entendidos («Anoto: casa, 2 pisos.») lo agrega la
guarda cuando el mensaje trae pisos, «toda la casa» o solo detalles; no
cuando es una pregunta o un pedido de precio (la respuesta los atiende y el
detalle queda igual en la ficha). El acuse usa los valores normalizados para
no repetir la frase del cliente (sin eco).

### Pedido de estimado

Con el trabajo anotado, «quisiera un precio», «dame un estimado» o «cuánto
me sale» los atiende `engine/estimado.py` antes del modelo: (i) dice con
honestidad que un número sin ver el sitio puede fallar; (ii) explica qué
datos permiten un estimado serio; (iii) pregunta el que falta; (iv) anota
«pidió estimado» en la ficha. A la segunda insistencia ofrece una persona.
No hay cifras en esos textos. El validador del modelo ahora deja decir que
la visita técnica es gratuita y que allí se cotiza cuando el cliente
pregunta por precio o por el proceso (con sus palabras, sin depender de la
etiqueta del modelo). En desarrollo, la frase descartada queda enmascarada
en `capa["n3"]["descartada_dev"]`; en producción, nunca.

### Rotación de modelos de la nube

- Un 400 `json_validate_failed` (aunque `failed_generation` venga vacío), un
  429 o un 5xx **no** cuentan enseguida para el cortacircuitos: se prueba el
  siguiente modelo de `LLM_NUBE_MODELOS`. Solo si se agotan todos cuenta como
  falla. Otros errores (401, 400 de parámetros) cuentan de inmediato.
- El modelo que devolvió `json_validate_failed` queda «frágil»
  `LLM_NUBE_FRAGIL_MIN` minutos y la rotación lo salta.
- El motivo guarda el código HTTP y el `code` del error, enmascarado
  (`respaldo excepcion:http_400:json_validate_failed`); nunca el mensaje ni la
  generación fallida.
- Las llamadas fallidas también cuentan en el presupuesto de tokens.
- Por modelo: esfuerzo de razonamiento (`LLM_NUBE_ESFUERZO`, «low» por
  defecto), tope de salida (`LLM_NUBE_MAX_TOKENS`, 600; antes 180 fijo en
  `MAX_TOKENS_SALIDA`) y cómo ocultar el razonamiento
  (`LLM_NUBE_OCULTAR_RAZONAMIENTO`: `include_reasoning` o `reasoning_format`,
  excluyentes). `LLM_NUBE_AJUSTES_POR_MODELO` los cambia para un modelo.
- `LLM_PROVEEDOR=nube` con la clave, la URL o el modelo vacíos: `manage.py
  check` da ERROR `chatbot.E001` nombrando la variable (en producción el
  arranque se detiene); el chat responde con el respaldo, motivo `sin_clave`
  o `sin_configuracion`, y **nunca** cae en silencio a Ollama (el local solo
  con `LLM_PROVEEDOR=local`).
- Al arrancar el servidor, una línea con el proveedor efectivo, la URL, los
  modelos y si hay clave (nunca la clave), con AVISOS EN MAYÚSCULAS.
- `manage.py diagnostico_nube` revisa todo sin llamar; con `--llamar` hace
  una llamada de prueba por modelo (la corre el dueño a mano).

### Pruebas

- `apps/chatbot/test_g26_unidades.py`: detalles, «limpio», siguiente
  pregunta, rotación (400/429/5xx sin abrir el circuito, frágil, presupuesto,
  código enmascarado), validador, check y arranque.
- `tests/guiones/test_g26_conversacion.py`: la conversación real con la nube
  falsa (429 en T21, 400 en T23) y solo con reglas; la matriz de 20 mensajes
  con detalles y 15 pedidos de estimado.

## G27 (dic-2026): plazos, cortacircuitos y opciones explicadas

- **Antes del nivel 1**, `explica_opciones` (capa_intencion._atender): con una
  pregunta de opciones pendiente (`tipo: "elegir"`) y un «explícame», «no sé
  qué es eso», «cuál me conviene», el chat explica las opciones (máx. 60
  palabras, contenido general de `data/explicaciones_opciones.json`) y suma el
  botón «No sé, que lo defina el técnico» (`__ip_tecnico__`), que anota el
  trabajo «por definir en la visita» y avanza. Nunca repite la pregunta tal
  cual; a la tercera vez seguida, una persona (si se puede ofrecer).
- **Plazos (B1)**: ningún turno espera al local más de `LLM_LOCAL_TIMEOUT`
  (12 s) ni a la nube más de `LLM_TIMEOUT_NUBE_S` (8 s). Local frío: respaldo
  (motivo `frio`, no cuenta) y calentamiento en segundo plano.
- **Cortacircuitos (B2)**: `llm_cliente.completar` (en turno) y el RAG lo
  consultan antes y le cuentan el resultado después.
- **Motivo (B8)**: `motivo:proveedor:fase`, p. ej. `timeout:local:entendimiento`,
  `circuito_abierto:local:rag`. `traza_turno.es_motivo_respaldo` mira la
  primera parte; el tablero cuenta por prefijo.
- **I2 (B6)**: preguntar algo o no entender solo exime si la respuesta explicó
  algo antes de la pregunta (o es la reformulación de G24); un reclamo con la
  misma pregunta siempre es bucle.
- **B7**: «tu pregunta anotada» solo con registro en `capa["preguntas_anotadas"]`.

Pruebas: `tests/guiones/test_g27_conversacion.py` (C27 con el local que
siempre vence, plazos y llamadas con el circuito abierto, 15 tipeos, 15
medidas, 15 «no sé qué es eso»).
