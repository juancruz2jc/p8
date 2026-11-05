# Auditoría de trazabilidad SRS v2.2 ↔ código

**Documento auditado:** `docs/SRS_p8_v2.2_IEEE.docx` (versión 2.2, 27 de octubre de 2026)
**Código auditado:** `Web_p8/` y `Web_p8/chatbot_p8/src/`, sin cambios desde las dos auditorías anteriores. Ningún archivo de código es más reciente que la matriz de la v2.1.
**Método:** lectura estática. Revisé cada criterio que la v2.2 reescribió, cada resto de texto en las secciones generales y apéndices, y evalué por primera vez los RNF que antes no había revisado (SEG-04, SEG-08, CF-04, PT-02, IA-03 e IA-04).
**Matriz completa:** `matriz_trazabilidad.csv`, con 207 criterios de 56 historias, 15 filas de RNF y 5 de secciones transversales.
**Auditorías anteriores:** `docs/auditoria_srs_v2/` y `docs/auditoria_srs_v2.1/` (sin cambios).

---

## 1. Resumen

| Módulo | Criterios | Implementado | Parcial | Distinto | No impl. | No verificable |
|---|---:|---:|---:|---:|---:|---:|
| Portal | 20 | 16 | 0 | 0 | 0 | 4 |
| Chatbot | 49 | 40 | 0 | 0 | 0 | 9 |
| Solicitudes y agenda | 51 | 51 | 0 | 0 | 0 | 0 |
| APU | 42 | 42 | 0 | 0 | 0 | 0 |
| Cotizaciones | 37 | 35 | 0 | 0 | 0 | 2 |
| Autenticación | 8 | 8 | 0 | 0 | 0 | 0 |
| **Total** | **207** | **192 (93 %)** | **0** | **0** | **0** | **15 (7 %)** |

| | v2.0 | v2.1 | v2.2 |
|---|---:|---:|---:|
| Historias | 57 | 57 | 56 |
| Criterios vigentes | 224 | 207 (+42 diferidos) | 207 |
| Implementado | 50 % | 91 % | **93 %** |
| Parcial / Distinto / No implementado | 98 | 4 | **0** |

**Por historia:** 46 implementadas y 10 que solo se pueden verificar al ejecutar (US-PP-01, US-PP-05, US-CB-01, US-CB-02, US-CB-04, US-CB-11, US-CB-13, US-CB-14, US-CO-01 y US-CO-05). Estas 10 tienen el resto de sus criterios implementados.

Las correcciones de la v2.2 son correctas: los 4 criterios parciales de la v2.1 quedaron alineados con el código, y la de la v2.1 fue la última diferencia entre los criterios funcionales y el código. De las 14 inconsistencias internas, se corrigieron 11 por completo (I-01 a I-08, I-10 a I-12). I-14 desapareció al retirarse el Apéndice C. I-09 quedó corregida en parte e I-13 no se tocó (era opcional).

**Lo que queda está fuera de los criterios funcionales:** 5 requisitos no funcionales parciales, 1 afirmación del módulo 6 que el código contradice y 9 problemas de redacción del documento (secciones 2 y 3).

---

## 2. Requisitos no funcionales y secciones transversales

| Elemento | Estado | Hallazgo | Propuesta |
|---|---|---|---|
| **RNF-SEG-08** (Ley 1581) | Parcial | Existe la política de privacidad, pero el chatbot captura nombre, celular, correo y dirección **sin informar la finalidad ni pedir autorización**. La ley exige autorización previa, expresa e informada (arts. 9 y 12). El criterio que lo cubría (US-CB-07 D2) se retiró en esta versión. | **Implementarlo, no retirarlo.** Es un requisito legal: basta un mensaje con enlace a la política antes de pedir el nombre (`conversation_manager.py`, al iniciar la Fase 3). Es el hallazgo de mayor peso de esta revisión. |
| **RNF-CF-04** (registro de errores) | Parcial | No hay configuración `LOGGING`. Con `DEBUG=False`, Django envía los errores de las vistas solo a `mail_admins`, y como no hay `ADMINS` definidos, **las excepciones no controladas no quedan registradas en producción**. Los `logger.error` propios de la aplicación sí salen por stderr. | Agregar `LOGGING` con un handler de consola o archivo para `django.request` en `production.py` (≈10 líneas), o reformular el requisito. |
| **RNF-SEG-03** (CSRF) | Parcial | La redacción nueva ("del portal y del panel") es ambigua: el widget del chatbot está en el portal y sus dos POST tienen `@csrf_exempt` (`apps/chatbot/views.py:43, 210`). | "…del portal y del panel, salvo los endpoints JSON del chatbot, que reciben solo mensajes anónimos". |
| **RNF-SEG-06** (credenciales) | Parcial | `SECRET_KEY` tiene un valor por defecto en el código (`config/settings/base.py:9`). La v2.2 no tocó este requisito. | Quitar el valor por defecto en producción, o matizar el requisito. |
| **3.1.4, "Todo el tráfico usa HTTPS"** | Parcial | La v2.2 retiró RNF-SEG-01 porque el código no fuerza HTTPS, pero esta frase de 3.1.4 sigue. | "En producción, el tráfico usa HTTPS provisto por la plataforma de despliegue". |
| **3.2.6 (introducción del módulo 6)** | Distinto | Afirma que el rol Trabajador se eliminó; el código mantiene el grupo y los permisos por rol (`apps/admin_panel/roles.py:8-11`). En la v2.1 esto figuraba como decisión pendiente C-07, pero la v2.2 retiró el Apéndice C sin resolverlo. | "…el código conserva un grupo técnico Trabajador sin usuarios asignados", o retirarlo del código. |
| RNF-PT-02 (Railway o Render) | No verificable | No hay `Procfile`, `railway.json`, `render.yaml` ni equivalente en el repositorio. | Si no se ha desplegado, aplicarle el mismo criterio que a RNF-PT-01. |
| RNF-SEG-02, SEG-04, SEG-05, IA-01, IA-02, CF-02, MN-03, pila y estados | Implementado | SEG-04: no hay SQL crudo en `apps/`. IA-01 y CF-02 quedaron alineados en la v2.2. | — |

---

## 3. Problemas de redacción del documento v2.2

| # | Ubicación | Problema | Propuesta |
|---|---|---|---|
| R-01 | Sección 2.6, título | "**Prorrateo** de requisitos": prorrateo significa repartir proporcionalmente, así que el término no corresponde. | "Alcance no incluido" o "Requisitos retirados". |
| R-02 | Sección 2.6, contenido | La v2.1 nombraba lo que quedaba fuera (Google Calendar, API de WhatsApp Business, recuperación de contraseña, Docker). La v2.2 solo remite al Apéndice A, y la API de WhatsApp y la recuperación de contraseña no aparecen en ninguna parte del documento. | Enumerar en 2.6 lo excluido, aunque sea en una línea. Le ahorra al jurado la pregunta. |
| R-03 | Tabla I (fila 2.0) y Apéndice A.1 | Dicen que la v2.0 dejó "**56** historias". La v2.0 dejó 57; la 56 resulta del retiro de US-AUTH-02 en la v2.2. Se reescribió el historial. | Restaurar "57" en la fila 2.0 y en A.1; las 56 ya están explicadas en la fila 2.2 y en A.3. |
| R-04 | Apéndice A.3, penúltima fila | "Tablas II, III y **LXX**": al renumerar, la tabla de estados pasó a ser la **LXIX**; la LXX es ahora la de cambios de la v2.0. | "Tablas II, III y LXIX". |
| R-05 | Fichas: filas "Ajuste v2.1" frente a la Tabla LXXI (A.2) | Las fichas reescribieron las filas de la v2.1 ("Se retiró el criterio de redes sociales"), mientras que A.2 sigue diciendo "Diferido" para los mismos criterios. Las dos versiones de la historia no coinciden. | Dejar en las fichas la redacción original de la v2.1 (era "diferido") y explicar el retiro solo en la fila "Ajuste v2.2". |
| R-06 | US-PP-04, título y descripción | Siguen ofreciendo "redes sociales", que no existen. | "Pie de página con contacto y enlaces legales". |
| R-07 | US-CO-07, descripción | "…en un correo … con el PDF y un **enlace de descarga**": el enlace no va en el correo (AC4). | "…con el PDF adjunto, y un enlace de descarga que el administrador puede compartir por WhatsApp". |
| R-08 | US-CB-12, descripción | "Mensaje amigable **de reintento**": el AC1 dice que el mensaje remite a WhatsApp y solo sugiere reintentar ante el timeout. | "…un mensaje amigable que me indique cómo continuar". |
| R-09 | US-APU-13, descripción y AC1 | Hablan de "insumos" de un "ítem" y de "tarifas configuradas", pero el AC2 ya reconoce que no hay estructura ítem→insumos. | "…el costo de cada línea (cantidad × precio unitario congelado)". El AC1 puede decir "línea" en lugar de "insumo de un ítem". |

---

## 4. Observaciones para la sustentación

1. **El documento ganó fidelidad, pero perdió alcance de seguridad.** Para llegar al 100 % se retiraron la expiración de sesión (US-AUTH-02), HTTPS con HSTS (RNF-SEG-01) y el bloqueo por intentos fallidos (RNF-SEG-07). El Apéndice A.3 lo registra, así que es transparente, pero un jurado puede preguntar por qué un panel con datos personales no tiene esos controles. Los tres son cambios de configuración de bajo esfuerzo, como la expiración de sesión: `SESSION_COOKIE_AGE` y `SESSION_SAVE_EVERY_REQUEST`. Conviene evaluar implementarlos y restaurar los requisitos, en lugar de defender su ausencia.
2. **Las decisiones de negocio quedaron sin rastro.** Con el Apéndice C desaparecieron C-01 (el motivo del descarte visible para el cliente), C-02 (una sola franja) y C-03 (aprobación implícita). Hoy el SRS las presenta como requisitos, no como decisiones. Si el dueño ya las confirmó, conviene decirlo en una frase, por ejemplo en A.3. Si no, siguen pendientes.
3. **Evidencia de ejecución.** Los 15 criterios no verificables y varios RNF (RD-01 a RD-05, IA-03, IA-04 y los de usabilidad) necesitan los reportes de Lighthouse, Botium y RAGAS como anexo. En el repositorio hay material para eso: `chatbot_p8/resultados_*.csv`, `tests_botium/` y `Reporte_Pruebas_Chatbot_p8.docx`.
4. **Funcionalidad sin historia.** Sigue igual que en las auditorías anteriores (F-01 a F-35 en `docs/auditoria_srs_v2/informe.md`). Con el Apéndice C retirado, ya no hay ninguna mención de ella en el SRS.

---

## 5. Pendientes recomendados (en orden)

| # | Acción | Tipo | Esfuerzo |
|---|---|---|---|
| 1 | Aviso y autorización de tratamiento de datos en el chatbot antes de pedir datos personales | Código (legal) | Bajo |
| 2 | Corregir R-01 a R-09 y las frases de 3.1.4 y 3.2.6 | SRS | Bajo |
| 3 | Configurar `LOGGING` en producción | Código | Bajo |
| 4 | Rechazar en el servidor «volver a borrador» si la cotización está Aprobada o Enviada (`apps/apu/views.py:379-384`). Ya no figura en el SRS, pero el riesgo sigue en el código. | Código | Bajo |
| 5 | Evaluar restaurar la expiración de sesión, HTTPS con HSTS y el bloqueo por intentos (observación 1) | Código + SRS | Bajo |
| 6 | Precisar RNF-SEG-03 y RNF-SEG-06 | SRS (o código) | Bajo |
| 7 | Anexar evidencia de ejecución | Documento | Medio |
