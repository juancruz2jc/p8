# Plantillas largas del chat (auditoría de diciembre de 2026)

Regla: **un mensaje, una idea, una pregunta**. Máximo 45 palabras para lo
que responde a un mensaje libre del cliente.

Cómo se auditó:

1. **Estáticas**: todas las constantes de texto de `apps/chatbot/engine/`
   (cadenas, tuplas y diccionarios de módulo y literales dentro de funciones,
   sin docstrings ni expresiones regulares), contando palabras visibles (sin la
   URL de los enlaces).
2. **Compuestas en tiempo de ejecución**: 15 mensajes libres frecuentes
   («hola», precio, «¿la visita tiene costo?», «¿cómo es el proceso?», «muy
   caro», «no sé»…) en los pasos idea, autorización, datos y resumen, con
   `LLM_PROVEEDOR=ninguno`.

## Antes de los cambios

| Palabras | Plantilla | Dónde sale | ¿Responde a un mensaje libre? | Qué se hizo |
|---|---|---|---|---|
| 133 | `ConversationManager._texto_autorizacion_datos` (texto legal completo) | Paso de autorización, la primera vez | No (paso del flujo) | Se deja: es el texto legal (lo valida el asesor). Sale **una vez por sesión**; después, una línea: «¿Autorizas el tratamiento de tus datos? (Política de privacidad)». La frase de la nube va una sola vez. |
| 59 | `AVISO_POLITICA_VIATICOS` | Resumen, si la obra es fuera de Popayán o rural | No | Se deja (regla de negocio; la valida el dueño). |
| 57 | `FAQ_BASE` «cobertura_nacional» | Pregunta por otras ciudades | Sí | **Acortada a 39.** |
| 54 | `FAQ_BASE` «proceso_general» | «¿Cómo es el proceso?» | Sí | **Acortada a 39.** |
| 53 | `FAQ_BASE` «portafolio_general» | «¿Qué experiencia tienen?» | Sí | Se deja completa (53): el dueño pidió conservar los nombres de los proyectos (ajuste N4). |
| 52 | `PRECIO_SIN_SERVICIO` (2 variantes, 47 y 52) | Pregunta de precio sin trabajo | Sí | **Acortadas a 33 y 33.** |
| 51 | `FAQ_BASE` «sistemas_construccion» | Pregunta por sistemas constructivos | Sí | **Acortada a 42.** |
| 47 | `PRECIO_INSISTE` (variante 1) | Insiste en el precio | Sí | **Acortada a 39.** |
| 47 | «Entiendo, y respetamos tu decisión…» | Botón «No acepto» de la autorización de la cotización | No (botón) | Se deja. |
| 91 | Ayuda «¿cómo es el proceso?» en el resumen (explicación + «Por ejemplo…» + el resumen completo) | Cualquier paso | Sí | `ayuda_turno.responder_meta`: frase + la pregunta en una frase. |
| 79 | Precio con servicio + la pregunta completa del paso | Toma de datos | Sí | `PRECIO_PRIMERA` acortada (26 palabras) y la pregunta del paso en una frase. |
| 77 | FAQ + «Retomando:» + pregunta completa del paso (mapa) | Toma de datos | Sí | La pregunta del paso en una frase (ver abajo). |
| 73 | Respaldo + «Retomando:» + resumen completo | Resumen | Sí | Igual. |
| 69 | «Para enviar tu solicitud, toca…» + resumen completo | Resumen, texto no reconocido | Sí | Igual. |
| 68 | «La visita es gratuita…» + pregunta del mapa | Toma de datos | Sí | Igual. |
| ~70 | Contacto con persona: «Claro, con gusto una persona… Resumen de tu solicitud… Servicio por definir…» + texto legal | Pedir una persona en cualquier paso | Sí | **Eliminada**: contacto sin cotización, 28 palabras. |
| ~60 | «Tienes toda la razón. Lo que me pediste es X, y ya quedó en tu solicitud. Sigamos: …» | «No me respondiste», «ya te dije» | Sí | **Eliminada** (eco de la ficha). |
| ~60 | Queja en un paso de datos: empatía + explicación + «Por ejemplo, …» + pregunta completa | Quejas | Sí | Nivel 1: frase + pregunta en una frase (máx. 45). |

**Regla general nueva** (`capa_intencion._despues`): si la respuesta a un
mensaje libre pasa de 45 palabras porque trae pegada la pregunta completa del
paso, la pregunta se reemplaza por su versión de una frase
(`meta_intencion.reformulacion`). Los botones y el selector (mapa, horario)
no cambian. No aplica al texto legal completo de la primera vez.

## Después de los cambios (lo que sigue por encima de 45)

| Palabras | Respuesta | Paso | Por qué se deja |
|---|---|---|---|
| 58 | FAQ aprobada de experiencia + pregunta abierta | Idea | Texto aprobado por el dueño (`faq_aprobada`): no se edita sin él. |
| 53–55 | Precio con servicio + oferta «Si me cuentas las medidas…» | Idea | Dos frases de la misma idea (precio y cómo obtenerlo). Revisar si se quiere más corto. |
| 53 | «La visita es gratis en Popayán…» + pregunta abierta | Idea | FAQ aprobada. |
| 51 | Cobertura + pregunta del paso | Idea / datos | La pregunta del paso ya va en una frase. |
| 48 | «Muy caro» → precio sin servicio + pregunta abierta | Idea | Revisar. |
| 47 | Instrucción del mapa tras «Acepto» | Autorización → datos | Paso del flujo (no es respuesta a un mensaje libre). |

No se dejó un script permanente: la auditoría se hizo con un recorrido del
árbol sintáctico de `apps/chatbot/engine/` y con el cliente simulado de las
pruebas (`apps/chatbot/test_meta_intencion.py`, que además exige máximo 45
palabras en todas las respuestas del nivel 1).
