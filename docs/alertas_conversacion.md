# Alertas de conversación

Las alertas de conversación permiten que el equipo de p8 vea y atienda las
quejas, los reclamos y las conversaciones que se pierden en el chat. No se
llaman PQR: son **alertas de conversación**.

Este documento describe la taxonomía de quejas, cómo se detectan con y sin
modelo de lenguaje, cuándo se crea cada alerta, el flujo de contacto ante un
reclamo y la pantalla del panel. Sirve como referencia del trabajo de grado.

## 1. Taxonomía de quejas

Cada mensaje del cliente que es una queja queda marcado con un **tipo** y un
**nivel** (bajo, medio o alto). La lista es fija (`apps/chatbot/engine/quejas.py`,
`TIPOS`).

| Tipo | Definición | Ejemplos |
|---|---|---|
| `no_entiende` | El cliente siente que el asistente no entiende o no responde lo que preguntó. | «no me entiendes nada»; «te pregunté por el baño y me hablas de pisos»; «eso no tiene sentido» |
| `repite` | El asistente vuelve a pedir algo que el cliente ya dijo, o repite el mismo texto. | «ya te dije que es en Popayán»; «otra vez lo mismo»; «pareces disco rayado» |
| `opciones` | Molestia con los menús, los botones o con dar vueltas sin llegar a lo que busca. | «tantas opciones, qué pereza»; «ninguna de esas me sirve»; «me hace dar vueltas» |
| `datos_o_textos` | Molestia con los datos que se piden o con textos largos o confusos (incluido el texto legal). | «¿para qué quieren mis datos?»; «texto muy largo»; «no entiendo qué tengo que hacer» |
| `lento` | El asistente tarda o parece haberse quedado pegado. | «muy lento»; «¿sigues ahí?»; «llevo rato esperando» |
| `quiere_persona` | Rechaza al asistente y pide una persona. | «no quiero hablar con un robot»; «pásame con alguien»; «quiero un humano» |
| `precio` | Queja por el precio o porque no le dan un precio. | «muy caro»; «solo quiero saber cuánto»; «no me dan precio» |
| `reclamo_empresa` | Queja por una obra, una cotización o una atención **ya recibida** de p8. | «el maestro que mandaron dejó todo sucio»; «nunca vinieron a la visita»; «me cobraron de más» |
| `otro` | Queja o insulto que no encaja en los tipos anteriores. | «esto es una porquería»; «pérdida de tiempo»; «estoy harto» |

### Niveles

- **Bajo**: queja leve (por defecto).
- **Medio**: pidió una persona; la capa de intención registró frustración de
  nivel 2; o hubo una señal de comportamiento o una queja anterior en la sesión.
- **Alto**: reclamo a la empresa; palabras fuertes o insultos; mensaje en
  mayúsculas sostenidas o con «!!!»; frustración de nivel 3.

La sesión guarda la queja **más grave** (`ChatSession.queja_tipo` y
`queja_nivel`): primero por nivel y, a igual nivel, por el orden de
`quejas.PRIORIDAD` (reclamo a la empresa primero).

## 2. Detección

### 2.1 Sin modelo (reglas)

`quejas.clasificar(texto, señales)`:

1. **Palabras**: frases por tipo (`FRASES`), ya normalizadas. Toleran errores
   de tipeo: letras repetidas («lentooo»), abreviaturas de chat («q», «xq»,
   «kiero», «uds»), palabras parecidas (similitud ≥ 0,8 en palabras de 4 letras
   o más) y hasta 2 palabras de relleno entre las de la frase («no **me
   estás** entendiendo»).
2. **Reclamo de obra**: frases como «quedó mal hecho» solo cuentan como
   reclamo si el mensaje habla de p8 («ustedes», «los que mandaron»,
   «la empresa»…). Así, «el techo quedó mal hecho y quiero arreglarlo» se
   atiende como un trabajo nuevo.
3. **Señales de comportamiento** (`apps/chatbot/alertas.py`,
   `senales_del_turno`):
   - el cliente repite el mismo mensaje que el anterior;
   - la respuesta anterior fue de respaldo (modelo de respaldo o aclaración
     de las reglas);
   - la respuesta anterior tardó más de 10 s;
   - el cliente rechazó el texto legal («No acepto»).
4. **Frustración de la capa de intención** (`frustracion_nivel` y
   `frustracion_motivo`, que ya existían) cuando se registró en ese turno.

Un clic en un botón nunca es una queja, salvo el rechazo del texto legal
(queda como `datos_o_textos`, nivel bajo).

### 2.2 Con modelo

La salida JSON del modelo admite la intención **`reclamo`** y el campo
opcional **`tipo_queja`** (uno de los tipos de arriba). El validador
(`entendimiento_modelo.validar_salida`) lo acepta solo si es un tipo válido;
si falta o no es válido queda en `null` y la queja se clasifica con las
reglas. La intención `reclamo` siempre equivale a `reclamo_empresa`.

Las instrucciones completa y corta lo explican (regla y campo en el formato;
los ejemplos de queja de la versión completa llevan `tipo_queja`). La parte
estática del prompt sigue igual en todos los turnos, para aprovechar la caché
de la nube. La versión corta sigue por debajo de 600 tokens.

## 3. Alertas

Modelo `AlertaConversacion`: sesión, tipo, subtipo (tipo de queja), motivo,
nivel, estado (nueva, en revisión, resuelta, descartada), notas, creada,
actualizada, atendida por y atendida en.

**Una alerta por sesión y tipo** (restricción única en la base y
`get_or_create`): la generación es idempotente. Si llega una queja más grave
del mismo tipo, la alerta sube de nivel (y queda en el historial); nunca baja.

| Tipo de alerta | Cuándo se crea | Nivel |
|---|---|---|
| `reclamo_empresa` | Mensaje clasificado como reclamo a la empresa. | Alto, con aviso por correo al administrador |
| `frustracion` | Queja de nivel medio o alto (que no sea reclamo ni pedido de persona). | El de la queja |
| `pidio_persona` | Pidió hablar con una persona. | Medio (o el de la queja) |
| `sin_avance` | 3 mensajes escritos seguidos sin avanzar de paso. | Medio; alto desde 6 |
| `abandono_sin_solicitud` | Ver 3.1. | Medio si se fue en la autorización, la toma de datos o tras el resumen; bajo si no |

### 3.1 Abandono sin solicitud

Se **calcula al leer** (no hay tareas programadas ni sesiones que queden «en
curso» para siempre): al abrir el panel de alertas se crean las de las
conversaciones con 3 o más mensajes del cliente, sin solicitud ni contacto y
con 30 minutos o más sin actividad (`CHATBOT_ABANDONO_MINUTOS`). El motivo
registra el **punto de pérdida**:

- sin idea (no contó qué trabajo quería);
- con la idea, antes de la autorización;
- en la autorización;
- en la toma de datos;
- tras el resumen.

### 3.2 Historial

Cada cambio queda en `EventoAlerta` (inmutable, como los registros de la
auditoría): alerta creada, nivel actualizado, cambio de estado (con la nota),
nota agregada, datos de contacto del cliente y aviso enviado al
administrador; con quién lo hizo (vacío si fue el chat).

## 4. Reclamo en el chat: contacto con una persona sin cotización

Ante un reclamo (por reglas o por el modelo), el chat
(`engine/contacto_persona.py`):

1. Reconoce el problema en una frase y ofrece que una persona del equipo lo
   contacte, sin pedir una cotización (botones «Sí, que me contacten» / «No,
   gracias»).
2. Si acepta: autorización de datos corta (Ley 1581 de 2012), nombre y
   celular. **No** pide servicio, medidas, dirección ni plazo.
3. Al terminar, la conversación queda como **«Terminó en contacto»** (no
   cuenta como abandono), la alerta de reclamo guarda «Contactar a … al …» y
   se avisa al administrador.

Si en la oferta el cliente escribe otra cosa, el flujo se cierra y la
conversación sigue normal.

El aviso al administrador usa el mismo mecanismo de correo de la agenda
(`EmailMessage` a `NOTIFICACIONES_ADMIN_EMAIL`), sin romper el chat si falla.

## 5. Panel

`/admin-p8/alertas/` (menú «Alertas», con el número de alertas nuevas):

- **Contadores**: nuevas, en revisión, resueltas y alertas por tipo de queja.
- **Listado**: filtros por tipo, tipo de queja, estado, nivel y fechas;
  ordenado por nivel (alto primero) y fecha; enlace a la conversación.
- **Detalle**: motivo, mensajes marcados como queja, conversación completa
  (con celulares y correos ocultos si el cliente no autorizó sus datos),
  cambio de estado, notas e historial.
- **Roles**: Administrador y Asesor ven y gestionan; el Trabajador experto no
  tiene acceso (403, registrado en la auditoría). URLs en la matriz `PERMISOS`
  (`alertas`, `alerta_detalle`, `alerta_gestion`).

## 6. Otros ajustes del chat

- **A1**: escribir el texto de una opción visible («pintura de paredes»,
  sin importar mayúsculas, tildes ni signos) es lo mismo que tocar el botón.
- **A2**: una conversación sin solicitud y sin actividad por más de 30 minutos
  se lee como abandonada (se verificó; no había defecto). Se agregó el
  resultado «Terminó en contacto».
- **A3**: si el cliente cierra la ventana con una respuesta en curso, el
  widget cancela la petición sin mostrar error. El servidor termina el turno
  y guarda los dos mensajes; sin más actividad, la conversación pasa a
  abandonada al leerla. Si el turno falla con una excepción, el chat responde
  una disculpa con la opción de contacto con una persona (origen respaldo,
  `motivo_descarte="excepcion"`), sin error 500.

Las quejas de nivel bajo quedan marcadas en el mensaje y cuentan en las
métricas del tablero de gestión (docs/tablero_gestion.md), pero no crean
alerta.

## 7. Pruebas

`python manage.py test apps.chatbot.test_alertas`: clasificación (8 o más
variantes por tipo, con errores de tipeo, y frases que no son queja),
señales, salida del modelo, generación idempotente, cliente simulado
(reclamo, frustración, persona), abandono, panel (filtros, orden,
contadores, gestión y permisos) y A1–A3.
