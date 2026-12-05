# Guiones de aceptación del chat (diciembre de 2026)

Pruebas de aceptación **multi-turno** del chat de p8, pensadas para el
capítulo de pruebas. Los defectos de diciembre (capturas S1 y S2) solo
aparecían en conversaciones de varios turnos, por eso cada guion revisa
**cada turno**, no solo el final.

## Cómo se corren

```powershell
$env:DJANGO_SETTINGS_MODULE="config.settings.development"
python manage.py test tests.guiones
```

- Los guiones están en `tests/guiones/guiones.py` y el cliente simulado en
  `tests/guiones/motor.py`. Conversan por la **API real del widget**
  (`/chatbot/api/mensaje/`), con la base de datos de pruebas.
- Cada guion se corre **dos veces**: con un **proveedor de nube falso** (cuenta
  las llamadas; responde solo a las preguntas con «?» y descarta lo demás, así
  que deciden las reglas) y con `LLM_PROVEEDOR=ninguno`. Nunca se llama a la
  nube ni a Ollama.
- Con `GUIONES_INFORME=<ruta.md>` la prueba escribe la tabla de resultados y
  las transcripciones (de aquí salen las de este documento).

## Qué se revisa en cada turno

| Aserción | Detalle |
|---|---|
| Máximo de palabras | 45 en lo que responde a un mensaje escrito (los pasos del flujo, como el resumen, quedan fuera). |
| Textos prohibidos | Siempre: «Te voy a conectar con nuestro asistente» (S1), el número de relleno «+573001112233», «Servicio por definir». Además los de cada turno (p. ej. «WhatsApp al» antes del último recurso). |
| Botones esperados | Etiquetas exactas o que deban estar / no estar. |
| Origen | `reglas` (y cuántas veces se consultó al modelo, 0 por defecto) o **nivel 3**: con la nube falsa, que se enrutó al modelo (origen `llm_nube`, al menos una llamada) y que se usó su frase («Claro, te cuento con gusto.»); con `ninguno`, 0 llamadas y la respuesta honesta de respaldo. |
| Estado | Por ejemplo: que no quedó autorización de datos, la alerta `pidio_persona` o `reclamo_empresa`, «Terminó en contacto», las medidas pendientes, el WhatsApp una sola vez. |

## Guiones

| Id | Guion | Qué demuestra |
|---|---|---|
| G1 | Persona → «No, ahora mismo quiero tener ese contacto aquí» → pregunta libre | S2: no es «No acepto»; E4 honesto, sin WhatsApp; la conversación sigue y la pregunta libre va al modelo (nivel 3). |
| G2 | Persona → «Que me contacten» → «Acepto» → nombre → celular | E2 completo: confirmación, alerta `pidio_persona`, «Terminó en contacto», sin solicitud de cotización. |
| G3 | Persona → «Prefiero contarte aquí» → «quiero remodelar mi cocina» | La idea sigue por el camino normal, queda como motivo y la oferta de contacto no se repite. |
| G4 | Persona → «No acepto» → «entonces quiero hablar con alguien» → otra vez | E3 sin WhatsApp; luego el WhatsApp una sola vez (último recurso); después ya no se repite. |
| G5 | Pide una persona tres veces | Cada respuesta es distinta; no hay bucle; a la tercera está en los datos. |
| G6 | Autorización de la cotización: «no, mejor otro día» | No se guardan datos, despedida amable; no es el «No acepto» de las reglas. |
| G7 | Autorización: «no sé qué es eso de los datos» | Una frase de explicación, sin el texto legal completo, con Acepto / No acepto. |
| G8 | «quiero remodelar mi casa» → «No, mejor la cocina» | La idea se corrige a la cocina; empieza por «no» pero no es un rechazo. |
| G9 | Celular: «mi número es 3105551234 y gracias» | Se acepta el celular dentro de la frase. |
| G10 | Reclamo a la empresa | Contacto sin cotización, alerta `reclamo_empresa`. |
| G11 | «No me entiendes» dos veces | Reformula; la segunda vez ofrece además una persona. |
| G12 | «Cuánto cuesta una cocina» → «no sé las medidas» | Responde la política de precio, deja las medidas pendientes y avanza con la cocina. |

Además: validación del número de WhatsApp (relleno → nunca se muestra; la
escalera sigue sin ese recurso), advertencia `chatbot.W001` de
`manage.py check` en producción, la lista estricta de sí/no y que el widget ya
no tiene el mensaje de «cambio de motor».

## Resultados (4 de diciembre de 2026)

Ningún guion quedó pendiente. Todos pasan con los dos proveedores.

| Guion | Proveedor | Turnos | Llamadas al modelo | Orígenes | Resultado |
|---|---|---|---|---|---|
| G1 Persona y luego «No, ahora mismo quiero tener ese contacto aquí» (S1/S2) | nube_falsa | 3 | 1 | llm_nube, reglas | Pasa |
| G1 Persona y luego «No, ahora mismo quiero tener ese contacto aquí» (S1/S2) | ninguno | 3 | 0 | reglas | Pasa |
| G2 Persona → «Que me contacten» → «Acepto» → nombre → celular | nube_falsa | 5 | 0 | reglas | Pasa |
| G2 Persona → «Que me contacten» → «Acepto» → nombre → celular | ninguno | 5 | 0 | reglas | Pasa |
| G3 Persona → «Prefiero contarte aquí» → «quiero remodelar mi cocina» | nube_falsa | 4 | 0 | reglas | Pasa |
| G3 Persona → «Prefiero contarte aquí» → «quiero remodelar mi cocina» | ninguno | 4 | 0 | reglas | Pasa |
| G4 Persona → «No acepto» → «entonces quiero hablar con alguien» | nube_falsa | 5 | 0 | reglas | Pasa |
| G4 Persona → «No acepto» → «entonces quiero hablar con alguien» | ninguno | 5 | 0 | reglas | Pasa |
| G5 Pide una persona tres veces seguidas | nube_falsa | 3 | 0 | reglas | Pasa |
| G5 Pide una persona tres veces seguidas | ninguno | 3 | 0 | reglas | Pasa |
| G6 Autorización de la cotización: «no, mejor otro día» | nube_falsa | 6 | 2 | reglas | Pasa |
| G6 Autorización de la cotización: «no, mejor otro día» | ninguno | 6 | 0 | reglas | Pasa |
| G7 Autorización: «no sé qué es eso de los datos» | nube_falsa | 3 | 0 | reglas | Pasa |
| G7 Autorización: «no sé qué es eso de los datos» | ninguno | 3 | 0 | reglas | Pasa |
| G8 Idea «quiero remodelar mi casa» → «No, mejor la cocina» | nube_falsa | 2 | 4 | reglas | Pasa |
| G8 Idea «quiero remodelar mi casa» → «No, mejor la cocina» | ninguno | 2 | 0 | reglas | Pasa |
| G9 Celular dentro de una frase: «mi número es 3105551234 y gracias» | nube_falsa | 5 | 0 | reglas | Pasa |
| G9 Celular dentro de una frase: «mi número es 3105551234 y gracias» | ninguno | 5 | 0 | reglas | Pasa |
| G10 Reclamo a la empresa → contacto sin cotización | nube_falsa | 6 | 0 | reglas | Pasa |
| G10 Reclamo a la empresa → contacto sin cotización | ninguno | 6 | 0 | reglas | Pasa |
| G11 «No me entiendes» dos veces | nube_falsa | 3 | 2 | reglas | Pasa |
| G11 «No me entiendes» dos veces | ninguno | 3 | 0 | reglas | Pasa |
| G12 «Cuánto cuesta una cocina» → «no sé las medidas» | nube_falsa | 2 | 2 | reglas | Pasa |
| G12 «Cuánto cuesta una cocina» → «no sé las medidas» | ninguno | 2 | 0 | reglas | Pasa |

«Llamadas al modelo» cuenta las consultas al proveedor falso. Cuando hay
llamadas y el origen es `reglas`, el modelo se consultó pero no aportó una
respuesta válida y decidieron las reglas (así se comporta el falso con todo
lo que no es una pregunta).

## Conversaciones de las capturas

`scripts/reproducir_conversaciones.py --falso` reproduce las 14 conversaciones
de `docs/evidencias/` más las dos de las capturas (`CAPTURAS`: S1/S2 y «No,
quiero hablar con el asesor»), con el proveedor falso. Resultado
(`scripts/resultados/guiones_n5_falso/`): 16 conversaciones, 226 turnos, 0
errores, 0 respuestas repetidas dos veces seguidas, 0 turnos de más de 3 s.
En las dos capturas: ninguna burbuja de cambio de motor, ningún «No acepto»
por un «No, …» con contenido y ningún WhatsApp como primera opción. El
detector de «menús después de describir el trabajo» marca 21 turnos en las
evidencias: con el proveedor falso el modelo no interpreta descripciones,
así que esa cifra no es comparable con las corridas con Ollama
(`despues_N1`, 8).

## Transcripciones (proveedor falso)

### G1. Persona y luego «No, ahora mismo quiero tener ese contacto aquí» (S1/S2)

1. **Cliente:** Quiero hablar con un asesor  
   **Chat** (reglas, 0 llamadas): Claro. Cuéntame en una frase qué necesitas y lo dejo listo para el equipo, o dime si prefieres que te contacten.  
   Botones: Que me contacten, Prefiero contarte aquí
2. **Cliente:** No, ahora mismo quiero tener ese contacto aquí  
   **Chat** (reglas, 0 llamadas): Por este chat no puedo pasarte con alguien en vivo, pero apenas dejes tu nombre y celular el equipo te contacta por llamada o WhatsApp. Mientras tanto, yo te ayudo aquí.  
   Botones: Que me contacten, Prefiero contarte aquí
3. **Cliente:** ¿y ustedes trabajan los fines de semana?  
   **Chat** (llm_nube, 1 llamadas): Claro, te cuento con gusto.  ¿Qué trabajo tienes en mente? Cuéntamelo con tus palabras.  
   Botones: Ver lista de servicios

### G2. Persona → «Que me contacten» → «Acepto» → nombre → celular

1. **Cliente:** Quiero hablar con un asesor  
   **Chat** (reglas, 0 llamadas): Claro. Cuéntame en una frase qué necesitas y lo dejo listo para el equipo, o dime si prefieres que te contacten.  
   Botones: Que me contacten, Prefiero contarte aquí
2. **Cliente:** Que me contacten  
   **Chat** (reglas, 0 llamadas): Claro, con gusto. Para que una persona del equipo te contacte necesito tu permiso para guardar tus datos, tu nombre y tu celular ([Política de privacidad](/politica-privacidad/)). ¿Me autorizas?  
   Botones: Acepto, No acepto
3. **Cliente:** Acepto  
   **Chat** (reglas, 0 llamadas): Gracias. ¿Cuál es tu nombre y apellido?  
   Botones: Ya no, gracias
4. **Cliente:** Ana Gómez  
   **Chat** (reglas, 0 llamadas): Gracias, Ana. ¿A qué número de celular te pueden llamar?  
   Botones: Ya no, gracias
5. **Cliente:** 3105551234  
   **Chat** (reglas, 0 llamadas): Listo, Ana. Una persona del equipo de p8 te va a contactar al +573105551234.  
   Botones: —

### G3. Persona → «Prefiero contarte aquí» → «quiero remodelar mi cocina»

1. **Cliente:** Quiero hablar con un asesor  
   **Chat** (reglas, 0 llamadas): Claro. Cuéntame en una frase qué necesitas y lo dejo listo para el equipo, o dime si prefieres que te contacten.  
   Botones: Que me contacten, Prefiero contarte aquí
2. **Cliente:** Prefiero contarte aquí  
   **Chat** (reglas, 0 llamadas): Dale, cuéntame en una frase qué necesitas y lo vemos juntos.  
   Botones: —
3. **Cliente:** quiero remodelar mi cocina  
   **Chat** (reglas, 0 llamadas): Esto es lo que entendí: Remodelación integral de cocina (paquete), por lo que me contaste («remodelar mi cocina»). ¿Es eso?  
   Botones: Sí, es eso, Es otra cosa
4. **Cliente:** Sí, es eso  
   **Chat** (reglas, 0 llamadas): *Remodelación integral de cocina (paquete)* es un paquete que junta varios trabajos. Puede incluir demolición, nuevas redes, muebles, mesones, aparatos y acabados.  ¿Quieres cotizar el paquete completo, o solo una parte de la cocina (por ejemplo, solo los muebles o solo el mesón)?  
   Botones: Sí, el paquete completo, Solo una parte del paquete, ← Volver

### G4. Persona → «No acepto» → «entonces quiero hablar con alguien»

1. **Cliente:** Quiero hablar con un asesor  
   **Chat** (reglas, 0 llamadas): Claro. Cuéntame en una frase qué necesitas y lo dejo listo para el equipo, o dime si prefieres que te contacten.  
   Botones: Que me contacten, Prefiero contarte aquí
2. **Cliente:** Que me contacten  
   **Chat** (reglas, 0 llamadas): Claro, con gusto. Para que una persona del equipo te contacte necesito tu permiso para guardar tus datos, tu nombre y tu celular ([Política de privacidad](/politica-privacidad/)). ¿Me autorizas?  
   Botones: Acepto, No acepto
3. **Cliente:** No acepto  
   **Chat** (reglas, 0 llamadas): Sin problema, no guardo nada. Seguimos por aquí: ¿en qué te ayudo?  
   Botones: —
4. **Cliente:** entonces quiero hablar con alguien  
   **Chat** (reglas, 0 llamadas): Si prefieres, también puedes escribirnos por WhatsApp al +573123198088.  
   Botones: Que me contacten
5. **Cliente:** quiero hablar con una persona  
   **Chat** (reglas, 0 llamadas): Cuando quieras, toca «Que me contacten» y dejo tus datos para el equipo; mientras tanto, sigo aquí contigo.  
   Botones: Que me contacten

### G5. Pide una persona tres veces seguidas

1. **Cliente:** quiero hablar con un asesor  
   **Chat** (reglas, 0 llamadas): Claro. Cuéntame en una frase qué necesitas y lo dejo listo para el equipo, o dime si prefieres que te contacten.  
   Botones: Que me contacten, Prefiero contarte aquí
2. **Cliente:** quiero hablar con un asesor  
   **Chat** (reglas, 0 llamadas): Claro, con gusto. Para que una persona del equipo te contacte necesito tu permiso para guardar tus datos, tu nombre y tu celular ([Política de privacidad](/politica-privacidad/)). ¿Me autorizas?  
   Botones: Acepto, No acepto
3. **Cliente:** quiero hablar con un asesor  
   **Chat** (reglas, 0 llamadas): Claro, en eso estamos. ¿Autorizas el tratamiento de tus datos? ([Política de privacidad](/politica-privacidad/))  
   Botones: Acepto, No acepto

### G6. Autorización de la cotización: «no, mejor otro día»

1. **Cliente:** quiero cotizar  
   **Chat** (reglas, 2 llamadas): Claro. ¿Qué trabajo tienes en mente? Escríbelo como se lo contarías a un maestro, por ejemplo: «cambiar el piso de la sala» o «pintar la casa por dentro».  
   Botones: Ver lista de servicios
2. **Cliente:** plomeria_electricidad  
   **Chat** (reglas, 0 llamadas): Elige la opción que mejor describa el trabajo específico:  
   Botones: Cambio de tubería de agua potable, Cambio de tubería de aguas negras/residuales, Instalación de sanitario (inodoro), Instalación de lavamanos, Ver más, Otra cosa, ← Volver
3. **Cliente:** 13a  
   **Chat** (reglas, 0 llamadas): Perfecto: *Instalación de sanitario (inodoro)*.  Rango de referencia: • Solo mano de obra: $60.000 por unidad  _Este servicio se cotiza únicamente como mano de obra: no maneja un segundo nivel de precio con materiales._  _Precio de referencia; se confirma tras la visita de inspección gratuita._  ¿Quieres más información sobre este servicio, o seguimos?  
   Botones: Más información del servicio, Seguir con la cotización, ← Volver
4. **Cliente:** __seguimos__  
   **Chat** (reglas, 0 llamadas): Por ahora tienes 1 servicio en tu solicitud. ¿Quieres agregar otro servicio, o vamos a la cotización?  
   Botones: Agregar otro servicio, Ir a la cotización, ← Volver
5. **Cliente:** __ir_cotizacion__  
   **Chat** (reglas, 0 llamadas): Resumen de tu solicitud:  • Instalación de sanitario (inodoro): $60.000  Total estimado: $60.000  _Precio de referencia; se confirma tras la visita de inspección gratuita._  Antes de pedirte tus datos: para registrar tu solicitud necesitamos la ubicación de la obra (un punto en el mapa o la dirección que escribas, y una referencia para llegar), los detalles de tu proyecto, tu nombre, celular y correo. Los usaremos para contactarte, ubicar y agendar tu visita técnica, preparar tu cotización y, con lo que nos cuentes en esta conversación, clasificar tu solicitud para priorizar su atención, según nuestra [Política de privacidad](/politica-privacidad/) (Ley 1581 de 2012). El mapa usa OpenStreetMap, un servicio externo ubicado fuera de Colombia: al ver el mapa recibe tu dirección IP y la zona que consultas, y para obtener una dirección aproximada le enviamos solo las coordenadas del punto, nunca tu nombre ni tus datos de contacto. Usamos inteligencia artificial. Algunos mensajes (sin tus datos de contacto) pueden procesarse en un servicio externo ubicado fuera de Colombia. ¿Autorizas el tratamiento de tus datos personales para estos fines?  
   Botones: Acepto, No acepto, ← Volver
6. **Cliente:** no, mejor otro día  
   **Chat** (reglas, 0 llamadas): Listo, lo dejamos para otro día. No guardé tus datos personales; cuando quieras, retomamos tu cotización aquí mismo.  
   Botones: Seguir con mi cotización

### G7. Autorización: «no sé qué es eso de los datos»

1. **Cliente:** Quiero hablar con un asesor  
   **Chat** (reglas, 0 llamadas): Claro. Cuéntame en una frase qué necesitas y lo dejo listo para el equipo, o dime si prefieres que te contacten.  
   Botones: Que me contacten, Prefiero contarte aquí
2. **Cliente:** Que me contacten  
   **Chat** (reglas, 0 llamadas): Claro, con gusto. Para que una persona del equipo te contacte necesito tu permiso para guardar tus datos, tu nombre y tu celular ([Política de privacidad](/politica-privacidad/)). ¿Me autorizas?  
   Botones: Acepto, No acepto
3. **Cliente:** no sé qué es eso de los datos  
   **Chat** (reglas, 0 llamadas): Necesito tu permiso solo para guardar tus datos y que el equipo te contacte. ¿Autorizas el tratamiento de tus datos? ([Política de privacidad](/politica-privacidad/))  
   Botones: Acepto, No acepto

### G8. Idea «quiero remodelar mi casa» → «No, mejor la cocina»

1. **Cliente:** quiero remodelar mi casa  
   **Chat** (reglas, 2 llamadas): Entiendo, una casa. ¿Qué trabajo quieres hacer en ese espacio? Puede ser pintura, pisos, baños, cocina o lo que tengas en mente.  
   Botones: Ver lista de servicios
2. **Cliente:** No, mejor la cocina  
   **Chat** (reglas, 2 llamadas): Perfecto, vamos con la cocina. ¿Qué quieres hacer en la cocina?  
   Botones: Remodelarla completa, Mesón, Muebles o gabinetes, Enchape o piso, Otra cosa

### G9. Celular dentro de una frase: «mi número es 3105551234 y gracias»

1. **Cliente:** Quiero hablar con un asesor  
   **Chat** (reglas, 0 llamadas): Claro. Cuéntame en una frase qué necesitas y lo dejo listo para el equipo, o dime si prefieres que te contacten.  
   Botones: Que me contacten, Prefiero contarte aquí
2. **Cliente:** Que me contacten  
   **Chat** (reglas, 0 llamadas): Claro, con gusto. Para que una persona del equipo te contacte necesito tu permiso para guardar tus datos, tu nombre y tu celular ([Política de privacidad](/politica-privacidad/)). ¿Me autorizas?  
   Botones: Acepto, No acepto
3. **Cliente:** Acepto  
   **Chat** (reglas, 0 llamadas): Gracias. ¿Cuál es tu nombre y apellido?  
   Botones: Ya no, gracias
4. **Cliente:** Ana Gómez  
   **Chat** (reglas, 0 llamadas): Gracias, Ana. ¿A qué número de celular te pueden llamar?  
   Botones: Ya no, gracias
5. **Cliente:** mi número es 3105551234 y gracias  
   **Chat** (reglas, 0 llamadas): Listo, Ana. Una persona del equipo de p8 te va a contactar al +573105551234.  
   Botones: —

### G10. Reclamo a la empresa → contacto sin cotización

1. **Cliente:** hola  
   **Chat** (reglas, 0 llamadas): ¡Hola! Te ayudo con tu obra o remodelación. Escríbeme qué te gustaría arreglar, remodelar o construir, como «arreglar las paredes del cuarto» o «hacer un mesón en la cocina», o mira primero los servicios.  
   Botones: Ver qué servicios ofrecen, Tengo una idea
2. **Cliente:** me cobraron de más y nadie me responde  
   **Chat** (reglas, 0 llamadas): Lamento mucho lo que pasó, tienes toda la razón en reclamarnos. ¿Quieres que una persona del equipo de p8 te contacte para revisar tu caso? No necesitas pedir una cotización.  
   Botones: Sí, que me contacten, No, gracias
3. **Cliente:** Sí, que me contacten  
   **Chat** (reglas, 0 llamadas): Para que te contacten necesito tu nombre y tu celular. Los usamos solo para atender tu caso, según nuestra [Política de privacidad](/politica-privacidad/) (Ley 1581 de 2012). ¿Autorizas el tratamiento de esos datos?  
   Botones: Acepto, No acepto
4. **Cliente:** Acepto  
   **Chat** (reglas, 0 llamadas): Gracias. ¿Cuál es tu nombre y apellido?  
   Botones: Ya no, gracias
5. **Cliente:** Ana Gómez  
   **Chat** (reglas, 0 llamadas): Gracias, Ana. ¿A qué número de celular te pueden llamar?  
   Botones: Ya no, gracias
6. **Cliente:** 3105551234  
   **Chat** (reglas, 0 llamadas): Listo, Ana. Una persona del equipo de p8 te va a contactar al +573105551234 para atender tu reclamo.  
   Botones: —

### G11. «No me entiendes» dos veces

1. **Cliente:** quiero cotizar  
   **Chat** (reglas, 2 llamadas): Claro. ¿Qué trabajo tienes en mente? Escríbelo como se lo contarías a un maestro, por ejemplo: «cambiar el piso de la sala» o «pintar la casa por dentro».  
   Botones: Ver lista de servicios
2. **Cliente:** No me entiendes  
   **Chat** (reglas, 0 llamadas): Perdona, me expliqué mal. ¿Qué trabajo tienes en mente? Cuéntamelo con tus palabras.  
   Botones: Ver lista de servicios, Prefiero hablar con una persona
3. **Cliente:** No me entiendes  
   **Chat** (reglas, 0 llamadas): Tienes razón, perdona. ¿Qué trabajo tienes en mente? Cuéntamelo con tus palabras. Si prefieres, una persona del equipo te contacta: toca el botón de abajo.  
   Botones: Ver lista de servicios, Prefiero hablar con una persona

### G12. «Cuánto cuesta una cocina» → «no sé las medidas»

1. **Cliente:** Cuánto cuesta una cocina  
   **Chat** (reglas, 2 llamadas): Te soy sincero: *una cocina* cambia de precio según las medidas, los materiales y el lugar; en la visita técnica, que es gratis, se cotiza con exactitud. Si me cuentas las medidas aproximadas y cómo está el lugar hoy, dejo lista tu solicitud de *una cocina*.  
   Botones: Cotizar ese trabajo
2. **Cliente:** no sé las medidas  
   **Chat** (reglas, 0 llamadas): No te preocupes: si no sabes las medidas, las tomamos en la visita. Perfecto, vamos con la cocina. ¿Qué quieres hacer en la cocina?  
   Botones: Remodelarla completa, Mesón, Muebles o gabinetes, Enchape o piso, Otra cosa
