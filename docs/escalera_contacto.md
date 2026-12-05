# Escalera de contacto (diciembre de 2026)

Qué hace el chat cuando el cliente pide hablar con una persona. Objetivo: que
el chat **sostenga la conversación** y que el WhatsApp sea el **último**
recurso, nunca el primero. Implementación: `apps/chatbot/engine/contacto_persona.py`
(`escalar`, `atender`, `_atender_conversa`); estado en `capa["contacto_persona"]`
(el paso) y `capa["escalera"]` (peticiones, rechazo de datos, WhatsApp
mostrado, motivo, variantes usadas).

## Por qué (capturas S1 y S2)

- **S1**: al escribir «Quiero hablar con un asesor» salía la burbuja gris «Te
  voy a conectar con nuestro asistente de IA para ayudarte mejor con eso». La
  ponía `static/js/chat.js` cada vez que la respuesta pasaba a `mode = "ai"`
  (el contacto con una persona responde en ese modo). Era solo de la
  interfaz: **se quitó** en todos los flujos, y las conversaciones guardadas
  en el navegador la filtran al restaurarse.
- **S2**: en la autorización, «No, ahora mismo quiero tener ese contacto
  aquí» se tomó como «No acepto» porque el analizador aceptaba cualquier texto
  que **empezara** por «no» (`es_negacion`), y la respuesta de «No acepto»
  daba primero el WhatsApp. El número que salió (+573001112233) era de
  relleno (de un ejemplo de pruebas), no el de p8.

## Los escalones

| Escalón | Cuándo | Qué responde (máx. 45 palabras) | Botones |
|---|---|---|---|
| **E1 conversa** | Primera vez que pide una persona escribiéndolo (o la acción `pedir_persona` del modelo). | «Claro. Cuéntame en una frase qué necesitas y lo dejo listo para el equipo, o dime si prefieres que te contacten.» | Que me contacten · Prefiero contarte aquí |
| (cuenta su necesidad) | En E1 escribe lo que necesita, o toca «Prefiero contarte aquí» y luego lo escribe. | Sigue el camino normal (nivel 2 o 3). La frase queda en `capa["escalera"]["motivo"]`. La oferta no se repite por este camino. | Los del camino normal |
| **E2 datos** | Insiste, toca «Que me contacten», o toca el botón «Que una persona me contacte» / el enlace del widget. | Autorización (la versión corta de una línea si ya leyó el texto legal en la sesión), nombre y celular, con la validación local de siempre. | Acepto · No acepto; luego «Ya no, gracias» |
| **E3 rechaza datos** | «No acepto» (botón o respuesta limpia). | «Sin problema, no guardo nada. Seguimos por aquí: ¿en qué te ayudo?» **Sin WhatsApp.** | Seguir con mi cotización (si había una a medias) |
| **E4 en vivo** | «ahora mismo», «en vivo», «aquí mismo», «ya», «de inmediato»… y `CONTACTO_EN_VIVO = False`. | «Por este chat no puedo pasarte con alguien en vivo, pero apenas dejes tu nombre y celular el equipo te contacta por llamada o WhatsApp. Mientras tanto, yo te ayudo aquí.» (dos variantes) | Que me contacten (+ Prefiero contarte aquí en E1) |
| **Último recurso** | (a) ya rechazó los datos y vuelve a pedir una persona, o (b) pide expresamente WhatsApp u otro canal («¿tienen WhatsApp?», «número de contacto»). Una sola vez por sesión. | «Si prefieres, también puedes escribirnos por WhatsApp al +57…» (una frase). | Que me contacten |

Reglas comunes:

- Cada repetición cambia la respuesta (variantes por clave en
  `capa["escalera"]["variantes"]`). A la tercera petición seguida ya está en
  los datos (E2) y, si antes rechazó los datos, va el último recurso.
- Si ya usó el último recurso y vuelve a pedir una persona: «Cuando quieras,
  toca «Que me contacten»…» (sin repetir el número).
- Dentro de los datos, pedir otra vez una persona no reinicia nada: «Claro,
  en eso estamos.» / «Sí, ya casi: solo me falta tu permiso.» + la pregunta
  en una línea.
- «No, mejor otro día» en la autorización (del contacto o de la cotización):
  despedida amable, no guarda datos (`POSTERGA`, `POSTERGA_COTIZACION`).
- «Chao» durante el contacto: despedida sin pedir más datos.
- «No quiero que me llamen» (rechazo de la persona, N4): se cancela sin pedir
  datos y sigue la conversación.
- Un reclamo a la empresa (6C) conserva su oferta propia («¿Quieres que una
  persona del equipo de p8 te contacte?» Sí / No); su «No, gracias» ya no
  manda al WhatsApp.

## WhatsApp: número válido

`contacto_persona.whatsapp_valido()` devuelve el número solo si es mostrable.
Vacío o con cara de relleno (3001112233, 3000000000, 3001234567, secuencias
1234567, seis o más dígitos iguales seguidos, o pocos dígitos distintos) →
**nunca se muestra** (ni en la escalera, ni en la FAQ, ni en el enlace
`wa.me` del árbol) y la escalera sigue sin ese recurso. En producción
(`DEBUG=False`), `python manage.py check` avisa con `chatbot.W001`.

## Ajustes

| Ajuste | Por defecto | Qué hace |
|---|---|---|
| `CONTACTO_EN_VIVO` | `False` | Si algún día hay atención en vivo por el chat, E4 deja de dar la respuesta honesta. |
| `WHATSAPP_NUMBER` | `+573123198088` | Número del último recurso (validado). |
| `CONTACTO_PERSONA_TIEMPO` | vacío | Plazo que se promete en la confirmación. |

## Pruebas

- `python manage.py test tests.guiones` — guiones G1 a G12 (ver
  `docs/guiones_aceptacion.md`).
- `python manage.py test apps.chatbot.test_meta_intencion apps.chatbot.test_alertas`.
