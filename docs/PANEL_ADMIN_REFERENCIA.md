# Panel de administración p8 — Documento de referencia funcional

> **Propósito.** Describir todo lo que hace el panel de administración (`/admin-p8/`) tal como está implementado hoy, como base para redactar el **documento de pruebas de usuario (UAT) del admin**.
>
> **Fuente.** Código del repositorio `Web_p8`, re-indexado con *codebase-memory* (2.343 nodos, 9.146 relaciones; 67 vistas del panel). Último commit al momento de redactar: `655ccad`. Todos los cambios posteriores están en el árbol de trabajo, sin commit todavía.
>
> **Fecha.** 19/10/2026.
>
> **Cómo usarlo para las pruebas.** Cada funcionalidad tiene un código `ADM-…`. Cada caso de prueba del documento UAT debería citar el código que verifica. Las secciones "Reglas y validaciones" listan los resultados esperados (incluidos los caminos de error); de ahí salen los casos negativos.

---

## Índice

1. [Visión general](#1-visión-general)
2. [Acceso, roles y permisos](#2-acceso-roles-y-permisos)
3. [Estructura común de las pantallas](#3-estructura-común-de-las-pantallas)
4. [Flujo de trabajo de una solicitud (3 pasos)](#4-flujo-de-trabajo-de-una-solicitud-3-pasos)
5. [Inicio (dashboard)](#5-inicio-dashboard)
6. [Solicitudes](#6-solicitudes)
7. [Agenda (visitas técnicas)](#7-agenda-visitas-técnicas)
8. [APU — Análisis de Precios Unitarios](#8-apu--análisis-de-precios-unitarios)
9. [Cotizaciones](#9-cotizaciones)
10. [Catálogo](#10-catálogo)
11. [Parámetros de costo](#11-parámetros-de-costo)
12. [Correos y mensajes que genera el panel](#12-correos-y-mensajes-que-genera-el-panel)
13. [Mapa de URLs](#13-mapa-de-urls)
14. [Estados de cada entidad](#14-estados-de-cada-entidad)
15. [Datos y preparación para las pruebas](#15-datos-y-preparación-para-las-pruebas)
16. [Fuera del alcance del panel](#16-fuera-del-alcance-del-panel)

---

## 1. Visión general

El panel es la herramienta interna de p8 para atender lo que llega del chatbot del sitio web y convertirlo en una cotización:

```
Cliente en el chatbot ──► Solicitud ──► Visita técnica (lunes) ──► APU (presupuesto interno) ──► Cotización (PDF) ──► Cliente
```

| Módulo (menú lateral) | Grupo del menú | Para qué sirve |
|---|---|---|
| Inicio | Gestión | Qué hay que hacer hoy, por paso del flujo. |
| Solicitudes | Gestión | Bandeja de entrada de lo que dejan los clientes en el chatbot. |
| Agenda | Gestión | Visitas técnicas: horario (solo lunes), confirmación y avisos al cliente. |
| APU | Gestión | Presupuesto interno: medidas de la visita, líneas, recargos y total; desde aquí se envía la cotización. |
| Cotizaciones | Gestión | PDF de cada cotización, aprobación, envío y reenvío. |
| Catálogo | Configuración | Precios base de materiales, mano de obra y servicios. |
| Parámetros de costo | Configuración | Recargos (IVA, imprevistos, zona rural…) que se marcan en cada APU. |

**Tecnología relevante para probar:** Django con plantillas de servidor. Muchas acciones se resuelven **sin recargar la página** (HTMX): edición en línea, agregar líneas o medidas, cambiar de página en el selector de ítems. Una barra de progreso fina arriba indica que una de estas acciones está en curso. Si falla, aparece un aviso rojo abajo a la derecha.

---

## 2. Acceso, roles y permisos

### ADM-ACC-01 · Inicio de sesión
- URL: `/admin-p8/login/`. Campos **Usuario** y **Contraseña**.
- Es un login propio del panel, distinto del `/admin/` de Django.
- Al entrar va a **Inicio**. Un usuario que ya tiene sesión y abre el login es enviado al Inicio.
- **Cerrar sesión**: botón al pie del menú lateral (y del menú móvil). Vuelve al login.

### ADM-ACC-02 · Control de acceso
- Sin sesión, cualquier URL `/admin-p8/...` redirige al login.
- Un usuario con sesión pero **sin** uno de los dos roles del panel recibe **403**: "Tu usuario no pertenece a un rol con acceso a esta sección del panel".

### ADM-ACC-03 · Roles
Hay dos grupos de Django: **Administrador Principal** y **Trabajador**. Ambos ven **todos** los módulos del menú. La diferencia está en las acciones:

| Acción | Administrador Principal | Trabajador |
|---|:---:|:---:|
| Ver solicitudes, agenda, APU, cotizaciones, catálogo, parámetros | ✅ | ✅ |
| Gestionar solicitudes (estado, notas, agendar) | ✅ | ✅ |
| Agenda: crear, editar horario, confirmar, cancelar, avisar al cliente | ✅ | ✅ |
| Crear y editar APU, medidas, líneas, recargos | ✅ | ✅ |
| Listado de APU | Todos los APU | **Solo los suyos** (abre cualquiera por URL directa) |
| "Enviar cotización" desde el APU | Genera, **aprueba y envía** en un paso (o "revisar el PDF primero") | Genera y la deja **pendiente de aprobación** |
| Aprobar, rechazar o reenviar una cotización | ✅ | ❌ (ve el mensaje "Solo un Administrador Principal puede…"; por URL: 403) |
| Catálogo: crear, editar, activar/desactivar categorías e ítems | ✅ | ❌ (solo lectura; por URL: 403) |
| Catálogo: "Registrar precio actual en historial" | ✅ | ❌ (403) |
| Parámetros de costo: crear, editar, activar/desactivar | ✅ | ❌ (solo lectura; por URL: 403) |

> El rol se muestra al pie del menú lateral, bajo el nombre del usuario.

---

## 3. Estructura común de las pantallas

### ADM-UI-01 · Menú lateral y menú móvil
- **Escritorio** (≥ 1024 px): menú lateral fijo con el logo, los grupos "Gestión" y "Configuración", y el usuario con su rol.
- **Móvil/tablet**: barra superior con botón ☰. El menú se despliega y, si no cabe, hace scroll por dentro.
- **Contador en "Solicitudes"**: número rojo con las solicitudes en estado *Pendiente de revisión*. Se ve desde cualquier pantalla.

### ADM-UI-02 · Mensajes
- Mensajes de éxito (verde), aviso (naranja) o error (rojo) arriba del contenido tras cada acción.
- Errores de acciones sin recarga (HTMX): aviso rojo abajo a la derecha por 6 s. Por ejemplo: "Sin conexión con el servidor…", "No tienes permiso para esta acción".

### ADM-UI-03 · Componente "Flujo de la solicitud" (qué sigue)
Aparece en **Solicitud**, **Cita**, **APU** y **Cotización** cuando vienen de una solicitud del chatbot (ver §4):
- **Barra de pasos fija** (queda pegada arriba al hacer scroll; en celular, bajo la barra del menú):
  - **Izquierda:** "Solicitud #N · Cliente" (enlace a la solicitud, salvo en la propia solicitud) y "va en el paso X de 3" / *Flujo completo* / *Descartada*.
  - **Los 3 pasos** (1 Visita técnica · 2 Armar APU · 3 Enviar cotización; en celular *Visita · APU · Envío*), cada uno con su estado (*Hecho*, *Por confirmar*, *En curso*, *Siguiente*, *Pendiente*).
  - **"Estás aquí":** el paso de la pantalla abierta (cita = 1, APU = 2, cotización = 3) se marca en oscuro.
  - **Cada paso es un enlace** y dice a dónde lleva ("→ La cita de la visita", "→ El APU", "→ La cotización COT-…", "→ Crear el APU"). Sin cita, el paso 1 la crea. El paso 3 queda deshabilitado ("Se habilita cuando el APU esté listo") hasta que haya un APU completo o una cotización.
- **Recuadro naranja "Siguiente paso · X de 3":** dice qué hacer y trae el botón que lo hace, con la línea "Te lleva a … (paso N)". Si el paso se hace en la misma pantalla, muestra una instrucción ("Estás en la cita: …") en lugar de un botón.

### ADM-UI-04 · Listados con búsqueda, orden y "Ver"
- **APU y Cotizaciones:** buscador, selector de orden y botón **"Ver"** (ícono de ojo) en cada fila.
- **Agenda y Catálogo:** tienen sus propios filtros (ver cada sección).

---

## 4. Flujo de trabajo de una solicitud (3 pasos)

Lógica en `apps/requests_mgmt/flujo.py`. Cada paso se evalúa por separado; el **paso actual** es el primero que falta.

| # | Paso | "Hecho" cuando | "En curso" | Acción del recuadro "Siguiente paso" |
|---|---|---|---|---|
| 1 | **Visita técnica** | La cita está **confirmada** | La cita tiene horario pero está *por confirmar* | Sin cita: **Elegir horario** (la crea). Con cita: **Revisar y confirmar visita** / **Elegir horario** |
| 2 | **Armar APU** | Hay un APU **completo** | Hay un APU en borrador | **Crear APU desde esta solicitud** o **Continuar APU** |
| 3 | **Enviar cotización** | Hay una cotización **enviada** | Cotización pendiente de aprobación o aprobada con correo fallido | **Revisar PDF y enviar cotización** / **Reenviar cotización** / **Ir al APU para enviarla** |

**Reglas clave:**
- **ADM-FLU-01** No hay paso "Contactar" aparte. La solicitud pasa sola a **Contactada** cuando se **confirma la visita**, cuando se **avisa al cliente** (WhatsApp o correo) o cuando se le **envía la cotización**. Nunca se cambia una solicitud *Descartada*.
- **ADM-FLU-02** Una solicitud **descartada** no tiene paso actual. Muestra "Esta solicitud está descartada…".
- **ADM-FLU-03** Con los 3 pasos hechos: "Flujo completo: la cotización ya se envió al cliente".
- **ADM-FLU-04** Una cotización **rechazada** devuelve su APU a borrador, así que el paso actual vuelve a ser "Armar APU".

---

## 5. Inicio (dashboard)

URL: `/admin-p8/`.

- **ADM-INI-01 · Saludo:** "Buenos días / Buenas tardes / Buenas noches" según la hora de Bogotá, más el nombre del usuario y la fecha.
- **ADM-INI-02 · "¿Qué hay que hacer?":**
  - **Tarjetas por paso:** una por cada paso del flujo (1 Visita técnica, 2 Armar APU, 3 Enviar cotización). Cada una muestra cuántas solicitudes (sin contar las descartadas) están detenidas en ese paso.
  - **Al tocar una tarjeta** se abre el listado de solicitudes filtrado por ese paso (`?paso=…`).
  - **Línea "+ N creado a mano"** (en "Armar APU" y "Enviar cotización"): suma los APU y cotizaciones que no vienen de una solicitud.
- **ADM-INI-03 · Alerta de correos fallidos:** aparece si alguna cotización no se pudo enviar. Lleva a Cotizaciones.
- **ADM-INI-04 · Solicitudes nuevas del chatbot:** las 5 últimas *Pendientes de revisión*, con la etiqueta "Urgente" si aplica.
- **ADM-INI-05 · Cotizaciones recientes:** las 8 últimas, con su estado. **Próximas visitas:** las 5 próximas citas **confirmadas**.
- **ADM-INI-06 · Accesos de configuración:** Catálogo (servicios activos), Parámetros de costo (activos) y APU (total y completos).

---

## 6. Solicitudes

### 6.1 Listado — `/admin-p8/solicitudes/`
- **ADM-SOL-01 · Pestañas de estado:** *Por revisar* (por defecto), *Contactadas*, *Descartadas* y *Todas*, cada una con su contador.
- **ADM-SOL-02 · Búsqueda:** por cliente, teléfono, correo, municipio, **dirección** o servicio. Se combina con la casilla **Solo urgentes**.
- **ADM-SOL-03 · Orden:** primero las de urgencia **CRÍTICA**, después de la más reciente a la más antigua.
- **ADM-SOL-04 · Filtro por paso (`?paso=visita|apu|enviar`):** al venir desde una tarjeta del Inicio aparece el aviso "Mostrando las solicitudes detenidas en el paso X de 3: …", con el enlace "Quitar este filtro". Con este filtro se buscan en *todos* los estados.
- **ADM-SOL-05 · Columnas:**
  - Recibida, Cliente (con teléfono), Servicio (y "N servicios" si son varios), Ubicación (municipio y zona).
  - Estimado solo mano de obra.
  - **Siguiente paso:** enlace a la ficha, o "Descartada" / "Completada".
- **ADM-SOL-06 · Paginación:** 25 por página, conservando la búsqueda y los filtros.

### 6.2 Ficha — `/admin-p8/solicitudes/<id>/`
- **ADM-SOL-07 · Encabezado:**
  - **Etiquetas:** número, estado, *Urgente* y *Aplican viáticos* (fuera de Popayán o zona rural).
  - **Datos:** nombre, servicio y fecha de recepción.
  - **Botones de contacto:**
    - **WhatsApp:** abre WhatsApp con un saludo ya escrito.
    - **Llamar:** enlace `tel:`.
    - **Correo:** enlace `mailto:`.
- **ADM-SOL-08 · Flujo de la solicitud:** la barra de pasos y el recuadro "Siguiente paso" de §3 (ADM-UI-03).
- **ADM-SOL-09 · Lo que pidió el cliente:**
  - **Tabla de servicios:** cantidad y unidad, tarifa solo mano de obra, tarifa con materiales, preferencia ("Solo mano de obra" o "Con materiales") y el equipo sugerido (roles).
  - **Datos del proyecto:** estimados totales, tipo de proyecto, área, ubicación, plazo, presupuesto (si se registró), aviso "se cotiza tras la visita" y observaciones del cliente.
- **ADM-SOL-10 · Conversación con el chatbot:** desplegable con todos los mensajes, tal como los vio el cliente.
- **ADM-SOL-11 · Contacto (columna lateral):** teléfono, correo y **dirección** con el enlace **"Ver en el mapa"** (Google Maps). Sin dirección se muestra "—".
- **ADM-SOL-12 · Visita técnica (columna lateral):**
  - **Datos:** fecha y hora, estado (*Confirmada* / *Por confirmar* / *Por agendar*), preferencia del cliente y el enlace **Abrir cita**.
  - **Sin cita:** botón **Agendar visita**, que crea la cita y abre su ficha. **Nunca crea una cita duplicada.**
  - **Visita confirmada (el flujo ya pasó al paso 2):** la tarjeta queda **plegada** ("Confirmada · lun 19/10, 08:00"); al abrirla, el horario y **Abrir la cita**.
- **ADM-SOL-13 · APU y cotización (columna lateral):** **solo aparece cuando ya existe al menos un APU**, y lista cada APU con su cotización y estado. Crear el APU **no** se hace aquí: es el paso 2 del flujo.
- **ADM-SOL-14 · Gestión interna:** cambiar el **Estado** (*Pendiente de revisión / Contactado / Descartado*) y escribir **Notas internas** (el cliente no las ve), con el botón **Guardar**.

---

## 7. Agenda (visitas técnicas)

**Regla de negocio:** las visitas son **solo los lunes**, en franjas de **2 horas**: 8:00, 10:00, 12:00, 14:00 y 16:00. Dos citas activas nunca se cruzan; una cita cancelada libera su horario. El chatbot ofrece los próximos 4 lunes; el panel, los próximos **8** (más el día de hoy si es lunes).

### 7.1 Listado — `/admin-p8/agenda/`
- **ADM-AGE-01 · Tarjetas-filtro:**
  - **Opciones:** *Todas*, *Sin horario*, *Por confirmar* y *Confirmadas*, cada una con su contador.
  - **Al tocar una** se filtra el listado.
- **ADM-AGE-02 · Búsqueda** por cliente, proyecto (título), dirección o teléfono.
- **ADM-AGE-03 · Orden:** *Fecha: más próxima primero* (por defecto), *Fecha: más lejana primero*, *Cliente: A → Z* y *Cliente: Z → A*.
- **ADM-AGE-04 · Agrupado:**
  - **Ordenando por fecha:** bloques por día ("Lunes 19 de octubre · N visitas"). Las visitas sin horario van en el bloque "Sin horario asignado", que sale primero.
  - **Ordenando por nombre:** una sola lista.
- **ADM-AGE-05 · Tarjeta de visita:**
  - **Contenido:** franja horaria, cliente, proyecto, dirección y teléfono.
  - **Color del borde según el estado:** verde *Confirmada*, ámbar *Por confirmar*, gris *Sin horario*, rojo *Cancelada*.
  - **Botón "Confirmar":** solo en las visitas *Por confirmar* y futuras.
  - **Botón "Ver" / "Elegir horario"** (ícono de ojo).
- **ADM-AGE-06 · Pasadas y canceladas** (`?ver=pasadas`): visitas con fecha pasada o canceladas, ordenadas de la más reciente a la más antigua. El botón **"Ver próximas"** regresa al listado normal.
- **ADM-AGE-07 · Nueva cita manual:** botón **"Nueva cita manual"** (ver §7.2).

### 7.2 Ficha de la visita — `/admin-p8/agenda/<id>/editar/` y `/admin-p8/agenda/nueva/`
- **ADM-AGE-08 · Encabezado:** título, cliente y estado (*Confirmada / Por confirmar / Sin horario / Cancelada*). Si viene de una solicitud, muestra la barra de pasos y el siguiente paso; con la visita confirmada, ese paso es "Crear APU desde esta solicitud".
- **ADM-AGE-09 · Horario de la visita.** El texto explicativo cambia según el caso:
  - **Sin horario:** el selector de franjas aparece **abierto**. Muestra los lunes con sus 5 franjas (hora de inicio y "hasta …"); las ocupadas salen grises, con la palabra *Ocupado*, y no se pueden elegir. Incluye la opción "Sin horario por ahora". Si el cliente dio una preferencia, se ve en "El cliente prefiere: …".
  - **Con horario (elegido por el cliente en el chatbot o guardado):** muestra el **horario actual** en grande y el selector **plegado**, con el botón **"Cambiar horario"**.
  - **Confirmada:** igual que el caso anterior, pero el botón dice **"Editar horario"** ("si surge un inconveniente").
  - **Al abrir el selector** el botón cambia a "Cerrar sin cambiar el horario". Si se cierra después de haber elegido otra franja, **se vuelve a marcar la franja actual**, así que al guardar no se mueve nada.
  - **Visita confirmada y el flujo ya en el APU (o después):** toda la tarjeta "Horario de la visita" queda **plegada** ("Confirmada · día, franja" y "Ábrelo solo si hay que cambiar el horario"), igual que "Volver a avisarle al cliente". No se pliega justo después de confirmar, de cambiar el horario ni con un aviso pendiente.
  - **ADM-AGE-09b · Visita realizada** (confirmada **y** la solicitud ya tiene APU): el horario queda **solo de lectura** con la etiqueta *Realizada* y el texto "La visita ya se realizó…". No hay selector de franjas, ni avisos al cliente, ni "Cancelar esta visita". El servidor también lo impide: cambiar el horario da el error "su horario no se puede cambiar" y cancelar da "no se puede cancelar". Los demás datos (teléfono, correo, notas) sí se pueden editar. Un APU creado **antes** de confirmar la visita no la bloquea.
- **ADM-AGE-10 · Datos de la visita y del cliente** (desplegable; abierto en una cita nueva o si hay errores): Título, Dirección, Nombre, Teléfono (para WhatsApp), Correo (para el aviso por correo) y Notas.
- **ADM-AGE-11 · Guardar cambios / Crear cita:**
  - **Si cambió el horario:** la página vuelve **a la tarjeta del horario** (`#horario`), con la etiqueta **"Guardado"** junto al horario actual y el aviso verde **"Cambio guardado. La visita quedó para el …"** debajo. Por confirmar, agrega "Cuando hables con el cliente, pulsa «Confirmar visita»".
  - **Visita confirmada a la que se le cambió el horario:** además, el aviso pide avisarle al cliente y el panel de aviso queda **resaltado** con el mensaje de *reprogramación*.
  - **Sin cambiar el horario:** mensaje arriba "Cita actualizada".
  - **Cita nueva:** se crea y se abre su ficha.
- **ADM-AGE-12 · Confirmar visita** (tarjeta lateral, solo si está *por confirmar* y tiene horario):
  - La cita pasa a *Confirmada*.
  - Se manda el **correo interno al equipo** (§12).
  - La solicitud queda *Contactada*.
  - El admin se queda en la ficha, con el panel de aviso resaltado.
  - **Al cliente no se le escribe automáticamente.**
- **ADM-AGE-13 · Avísale al cliente** (solo con la visita **confirmada**):
  - **Vista previa** del mensaje: *confirmación* o *cambio de horario*, con el día, la franja y la dirección.
  - **Avisar por WhatsApp:** abre `wa.me` en otra pestaña con el mensaje ya escrito. Solo si el celular es válido.
  - **Avisar por correo:** lo envía el sistema. Solo si la cita tiene correo.
  - **Sin celular ni correo:** la tarjeta indica dónde agregarlos.
  - **Cualquiera de los dos avisos** deja la solicitud *Contactada*.
- **ADM-AGE-14 · Cliente** (tarjeta lateral): nombre, celular (`tel:`), correo, dirección con "Ver en el mapa" y enlace a la solicitud.
- **ADM-AGE-15 · Cancelar esta visita:** pide confirmación. Cambia el estado a *Cancelada* sin borrar nada y libera el horario.

### 7.3 Reglas y validaciones de la agenda
- **ADM-AGE-16** Solo se aceptan franjas de la lista y que estén libres. Un valor manipulado o una hora suelta da el error "Elige uno de los horarios libres de la lista".
- **ADM-AGE-17** Si otra persona tomó la franja mientras tanto: "Ese horario se acaba de ocupar con «…». Elige otro".
- **ADM-AGE-18** **Confirmar** exige que la visita tenga horario ("Elige primero el horario…"), que no esté cancelada y que no choque con otra cita.
- **ADM-AGE-19** Guardar sin tocar el horario lo conserva, aunque sea un horario antiguo que no cae en lunes.

---

## 8. APU — Análisis de Precios Unitarios

### 8.1 Listado — `/admin-p8/apu/`
- **ADM-APU-01** Columnas: Proyecto (con enlace a "Solicitud #N" si viene del chatbot), Cliente, Estado (*Borrador/Completo*), Creado por, Actualizado y **Ver** (ícono de ojo).
- **ADM-APU-02** **Buscador** por proyecto, cliente, teléfono o servicio de la solicitud. **Orden:** actualizados más recientes (por defecto), más antiguos, Proyecto A → Z, Cliente A → Z.
- **ADM-APU-03** Un Trabajador solo ve sus propios APU en el listado.
- **ADM-APU-04** Botón **Nuevo APU**.

### 8.2 Crear APU — `/admin-p8/apu/nuevo/` (o `?solicitud=<id>`)
- **ADM-APU-05** Campos: Nombre del proyecto, Nombre del cliente y Teléfono.
- **ADM-APU-06** **Desde una solicitud:**
  - **Precarga:** nombre del proyecto (el servicio), cliente y teléfono.
  - **Vínculo:** el APU queda vinculado a la solicitud.
  - **Sin líneas:** el APU **nace vacío**; lo que mostró el chatbot aparece aparte, en "Referencia del chatbot" (ADM-APU-SUG).

### 8.3 Página del APU — `/admin-p8/apu/<id>/`
- **ADM-APU-07 · Encabezado:**
  - **Datos:** estado, proyecto, cliente y teléfono.
  - **Flujo:** si viene de una solicitud, la barra de pasos y el siguiente paso.
  - **APU a mano:** una guía equivalente ("Completar el APU", "Enviar la cotización", "Aprobar y enviar la cotización" o "Listo: …ya se envió").
- **ADM-APU-08 · Bloqueo:**
  - **APU *Completo*:** no se puede editar y muestra un candado con explicación.
  - **"Volver a borrador":** solo aparece si no hay cotización o si fue rechazada. Con una cotización viva, para corregir hay que **rechazarla**.

#### Referencia del chatbot (ADM-APU-SUG)
- **ADM-APU-SUG-01** Solo en APU **en borrador** que vienen de una solicitud. Tarjeta de borde punteado bajo "Medidas de la visita", **separada** de las líneas: no suma al total.
- **ADM-APU-SUG-02** **Una fila por servicio** pedido: tarifa de referencia por unidad (solo mano de obra o con materiales, según lo que eligió el cliente), y "Sugerido: precio medio × cantidad = subtotal" y el equipo sugerido. La cantidad es **lo medido en la visita** si ya se anotó en la misma unidad (m² o ml); si no, lo que estimó el cliente; si no, 1. Los servicios "incluidos sin costo" se muestran sin botón.
- **ADM-APU-SUG-03** **"Agregar al APU":** crea la línea libre (mano de obra, o servicio si la tarifa incluye materiales) en su servicio, sin recargar; la fila pasa a "Agregada al APU". Un segundo clic no la duplica. Si se borra la línea, la sugerencia vuelve a estar disponible. Sin tarifa, la línea queda en $0 con "(sin precio de referencia — completar)".

#### Medidas de la visita (ADM-APU-MED)
- **ADM-APU-MED-01** Un bloque **por cada servicio** del APU (los de la solicitud, los que ya tienen líneas o, en un APU a mano, el nombre del proyecto). Es **opcional**.
- **ADM-APU-MED-02** **Tipo de medida** con sus campos y fórmula:

  | Tipo | Campos | Resultado |
  |---|---|---|
  | Piso, techo o superficie | Largo, Ancho (m) | m² = largo × ancho |
  | Paredes o muros | Largo (suma de paredes), Alto (m), Descontar puertas y ventanas (m², opcional) | m² = largo × alto − descontar |
  | Recorrido o longitud | Longitud (m) | ml |
  | Mesón | Largo, Fondo (m) | m² |
  | Ventanas, puertas o muebles | Ancho, Alto (m), Cuántos iguales (entero) | m² = ancho × alto × cantidad |
  | Volumen | Largo, Ancho, Alto o profundidad (m) | m³ |
  | Cantidad de unidades | Cantidad (entero) | und |
  | Otra medida | Qué se midió, Valor, Unidad (m²/ml/m³/und) | lo escrito |

- **ADM-APU-MED-03** **Tipo sugerido según el servicio:**
  - **Fuente:** el mismo análisis por servicio del chatbot. Por ejemplo, Pintura → Paredes, Tubería → Recorrido, Inodoro → Unidades.
  - **Servicio escrito a mano:** se sugiere por palabras clave.
  - **Cambiar el tipo** cambia los campos sin recargar la página.
- **ADM-APU-MED-04** **Espacio o elemento** es opcional (por ejemplo "Habitación principal"). Se pueden guardar **varias medidas** por servicio, que se **suman** en el **"Total medido"** por unidad. Si el cliente estimó una medida en el chatbot, aparece al lado: "El cliente estimó ≈ …".
- **ADM-APU-MED-05** Cada medida muestra cómo se calculó (por ejemplo "8 × 5,5 m − 4 m² = 40 m²") y tiene el botón 🗑 para borrarla, que pide confirmación.
- **ADM-APU-MED-06** **Validaciones:**
  - **Campo obligatorio vacío:** "Falta este dato".
  - **No es un número, o es ≤ 0:** "Escribe un número mayor que 0".
  - **Decimal en un campo entero:** "Debe ser un número entero".
  - **Se descuenta más que el total:** "Lo que se descuenta no puede ser mayor que el total".
  - **"Otra medida":** pide el nombre y la unidad.
  - **Coma decimal:** se acepta (2,4).
- **ADM-APU-MED-07** **El total medido rellena la cantidad** de los ítems del catálogo que se cobran en **m² o ml** de ese servicio, al agregarlos, con la nota "Cantidad según las medidas de la visita". Los ítems por unidad no se rellenan.
- **ADM-APU-MED-08** Con el APU completo las medidas se ven, pero no se editan; un intento de agregar por URL da 403.

#### Líneas del presupuesto (ADM-APU-LIN)
- **ADM-APU-LIN-01** Tabla: Descripción, Tipo (*Material / Mano de obra / Servicio*), Cantidad, Precio unitario, Subtotal y Acciones (**Editar**, **Eliminar** con confirmación).
- **ADM-APU-LIN-02** Si el APU tiene **2 o más servicios**, la tabla se **agrupa por servicio** con un subtítulo. Las líneas sin servicio (anteriores a este cambio) van en "Líneas sin servicio asignado".
- **ADM-APU-LIN-03** **Editar una línea:**
  - **Del catálogo:** solo cambia la cantidad; el precio queda congelado.
  - **Libre:** cambian descripción, tipo, cantidad y precio.
  - **Teclado:** Enter guarda y Escape cancela.
- **ADM-APU-LIN-04** Al borrar la última línea vuelve el mensaje de tabla vacía. Los **totales** se recalculan al instante en cada cambio.

#### Agregar línea — paso a paso con recomendaciones (ADM-APU-ADD)
- **ADM-APU-ADD-01** **1. ¿Para qué servicio es?** Botones con cada servicio del APU. Si hay uno solo: "Agregando líneas a …".
- **ADM-APU-ADD-02** **2. Recomendados para este servicio:**
  - **Cuántos:** 4 por página (como máximo 20 candidatos), con "Anteriores" y "Más" y el contador "5–8 de N recomendados".
  - **Cada tarjeta:** nombre, categoría, tipo, precio por unidad, el **motivo** ("Usado en 3 APU de este servicio", "Coincide con «pintura»", "Se usa en este tipo de trabajo"), el campo de cantidad y el botón **Agregar**.
  - **Ítem ya presente:** muestra *Ya en el APU* y el botón cambia a **Sumar**. Al agregar se marca "Agregado ✓".
- **ADM-APU-ADD-03** **Cómo se recomienda** (`apps/apu/recomendaciones.py`):
  - **(a) Historial:** ítems usados antes en ese mismo servicio. Es lo que más pesa.
  - **(b) Palabras en común:** entre el servicio y el nombre, la categoría o las **palabras clave** del ítem. Compara sin tildes ni plural.
  - **(c) Diccionario de tipos de trabajo:** por ejemplo pintura → vinilo, rodillo, brocha, lija…
  - **Palabras ambiguas** (agua, pared, casa…): no bastan por sí solas.
  - **Solo ítems activos.**
- **ADM-APU-ADD-04** **3. Buscar en el catálogo:**
  - **Búsqueda:** buscador por nombre o palabra clave, que filtra al escribir, más botones de **categoría**.
  - **Resultados:** **6 por página**, con "Anterior" y "Siguiente".
  - **Sin búsqueda ni categoría:** "Elige una categoría o escribe…".
  - **Sin resultados:** enlace al Catálogo o a la línea libre.
- **ADM-APU-ADD-05** **Línea libre (algo que no está en el catálogo):** Descripción, Tipo, Cantidad y Precio unitario. Va al servicio elegido.
- **ADM-APU-ADD-06** **Cantidad según la unidad:**
  - **Unidad y Paquete:** se cuentan en enteros (el campo sube de 1 en 1). Un decimal da "«…» se cuenta por unidad: usa un número entero (1, 2, 3…)". Aplica también al editar la línea.
  - **m² y ml:** aceptan decimales.
- **ADM-APU-ADD-07** **Mismo ítem, mismo precio, mismo servicio:** se **suma** a la línea existente. Si el precio del catálogo cambió entretanto, va en una línea aparte.
- **ADM-APU-ADD-08** Al agregar, el panel conserva el servicio, la búsqueda y las páginas en que estaba.

#### Parámetros de costo y totales (ADM-APU-TOT)
- **ADM-APU-TOT-01** **Lista de parámetros:** muestra los parámetros de costo **activos** con casillas, cada uno con su tipo, valor y a qué aplica. Marcar o desmarcar recalcula el total al instante.
- **ADM-APU-TOT-02** **Totales** (`apps/apu/calculo.py`):
  1. **Subtotales:** Materiales, Mano de obra y Servicios = Σ cantidad × precio, por tipo.
  2. **Recargos por subtotal:** cada subtotal recibe los recargos que aplican a él (porcentaje sobre el subtotal, o valor fijo).
  3. **Base total general:** la suma de los tres subtotales ya con recargos.
  4. **Recargos sobre el total:** los que aplican al "Total general" se aplican sobre esa base.
  5. **Total:** base + recargos del total general.
- **ADM-APU-TOT-03** Los precios y los parámetros quedan **congelados** al agregarlos: cambiar el catálogo después no altera un APU ya armado.

#### Enviar cotización (ADM-APU-ENV) — tarjeta bajo los totales
- **ADM-APU-ENV-01** **Correo del cliente ya cargado:** el de la cotización anterior, si se rechazó, o el que dejó el cliente en el chatbot.
- **ADM-APU-ENV-02** **Administrador Principal:**
  - **"Revisar el PDF y enviar"** (botón principal): marca el APU completo, genera la cotización *pendiente de aprobación* y abre **directo la vista previa del PDF** (ADM-COT-09), con *Aprobar y enviar* y *Volver a editar el APU* al lado.
  - **"Enviar sin revisar"** (pide confirmación): marca el APU completo, genera el PDF, **aprueba y envía** el correo, y abre la cotización.
- **ADM-APU-ENV-03** **Trabajador:** **"Enviar a aprobación"** genera la cotización *pendiente*; un administrador la aprueba.
- **ADM-APU-ENV-04** **Validaciones:**
  - **APU sin líneas:** "Agrega al menos una línea…".
  - **Correo inválido:** error, y el APU sigue en borrador.
  - **Ya existe una cotización no rechazada:** lleva a esa cotización.
- **ADM-APU-ENV-05** **Cotización rechazada o devuelta a edición:** se **regenera conservando el mismo número**.
- **ADM-APU-ENV-06** **Con cotización viva:** la tarjeta muestra "COT-… enviada al cliente" o su estado, más el botón **Ver cotización**.

---

## 9. Cotizaciones

### 9.1 Listado — `/admin-p8/cotizaciones/`
- **ADM-COT-01** Columnas: Número (`COT-AAAA-NNNN`), Proyecto, Cliente, Estado, Creada y **Ver** (ícono de ojo).
- **ADM-COT-02** **Buscador** por número, proyecto, cliente o correo. **Orden:** más recientes (por defecto), más antiguas, Proyecto A → Z, Cliente A → Z.
- **ADM-COT-03** **"Nueva cotización"** (`/cotizaciones/nueva/`): lista los APU **completos** sin cotización o con una rechazada. Cada uno lleva a `/cotizaciones/generar/<apu>/`, que pide el correo del cliente y genera la cotización (*pendiente*). Es la vía alternativa al botón del APU.

### 9.2 Detalle — `/admin-p8/cotizaciones/<id>/`
- **ADM-COT-04 · Encabezado y datos:**
  - **Encabezado:** estado, número, proyecto y cliente, con los enlaces **Ver APU** y **Ver solicitud #N**.
  - **Botón:** **Descargar PDF** (descarga el archivo). Va aparte de los envíos al cliente.
  - **Cuerpo:** barra de pasos o guía, vista previa del PDF, datos de la cotización (correo, fechas de aprobación y envío, quién aprobó) y totales.
- **ADM-COT-05 · Acciones** (tarjeta junto al PDF; en celular, arriba):
  - **Pendiente de aprobación — "¿Todo bien en el PDF?":**
    - **Aprobar y enviar** (solo Administrador Principal): aprueba y envía el correo con el PDF.
    - **Volver a editar el APU** (ambos roles): retira la cotización (queda *rechazada* con el motivo "Se volvió a editar el APU antes de enviarla al cliente"), devuelve el APU a borrador y lo abre. Al enviarla de nuevo conserva el número.
    - **Rechazar con un comentario para quien la preparó** (desplegable, solo Administrador Principal): el motivo es **obligatorio**. El APU vuelve a borrador y el motivo se muestra en rojo.
  - **Aprobada o enviada — "Enviar al cliente":** **Reenviar por correo** (solo Administrador Principal) y **Enviar por WhatsApp** juntos. WhatsApp abre `wa.me` con el enlace público de descarga; solo aparece si el APU tiene un celular válido (si no, lo dice). Aprobada con el correo fallido: aviso rojo con el error y *Reenviar por correo* como botón principal.
  - **Rechazada:** "El APU volvió a borrador" y el botón **Ir al APU**.
  - **Trabajador:** ve la vista previa y *Volver a editar el APU*; para aprobar, "Solo un Administrador Principal puede aprobarla y enviarla".
- **ADM-COT-06 · Fallo del correo:** la cotización queda *aprobada* (no *enviada*), con el error guardado y visible, y aparece en el Inicio. Al reenviar con éxito pasa a *Enviada* y se borra el error.
- **ADM-COT-07 · Enlace público** `/cotizaciones/<token>/descargar/` (sin login): descarga el PDF **solo** si está aprobada o enviada; si no, da **404**. El token es un identificador largo y aleatorio, no el número de la cotización.
- **ADM-COT-08** Enviar o reenviar la cotización deja la solicitud de origen *Contactada* (salvo si está descartada).
- **ADM-COT-09 · Vista previa del PDF:** el PDF se ve **dentro de la página** (`/admin-p8/cotizaciones/<id>/pdf/`, solo con sesión del panel). **Abierta** si está pendiente de aprobación; plegada ("Ver el PDF de la cotización") en los demás estados. Debajo: "¿No se ve? … ábrelo en otra pestaña", para celulares que no muestran PDF incrustado.

---

## 10. Catálogo

URL: `/admin-p8/catalogo/`.

### 10.1 Categorías
- **ADM-CAT-01** **Botón "Agregar categoría"** junto al título de la sección. El formulario (Nombre, Activo) se abre ahí mismo, arriba de la tabla, con *Guardar* y *Cancelar*. La categoría nueva aparece **primera** en la tabla.
- **ADM-CAT-02** Tabla: Nombre, Estado (*Activo/Inactivo*) y Acciones (**Editar** en línea, **Desactivar/Activar**). Nada se borra.
- **ADM-CAT-03** **Paginación: 10 por página.**

### 10.2 Ítems
- **ADM-CAT-04** **Botón "Agregar ítem"** junto al título. Campos: Nombre, Categoría, Tipo (*Material / Mano de obra / Servicio*), Unidad (*m², ml, Unidad, Paquete*), Precio base (COP), **Palabras clave** y Activo. El ítem nuevo aparece primero.
- **ADM-CAT-05** **Filtros:** búsqueda por nombre o **palabra clave** y desplegable de categoría. **Filtran sin recargar la página** mientras se escribe o al cambiar la categoría (como el buscador del APU): solo se reemplaza la tabla de ítems, que muestra "N ítems encontrados · Limpiar filtros", y la URL se actualiza. Cambiar de página de ítems tampoco recarga. **Paginación: 15 por página.** Cada paginación conserva la búsqueda y la página de la otra lista.
- **ADM-CAT-06** **Tabla:**
  - **Columnas:** Nombre (con sus palabras clave 🏷 debajo), Categoría, Tipo, Unidad, Precio base, Estado y Acciones (Editar en línea, Desactivar/Activar).
  - **Editar en línea:** las palabras clave se editan bajo el nombre.
- **ADM-CAT-07** **Palabras clave:**
  - **Formato:** separadas por comas (por ejemplo "pintura, paredes, fachada").
  - **Para qué sirven:** hacen que el ítem se **recomiende** en el APU para servicios relacionados, aunque su nombre no lo diga.
- **ADM-CAT-08** **Detalle del ítem** (`/catalogo/items/<id>/detalle/`, al tocar el nombre):
  - **Contenido:** los datos del ítem y el **historial de precios**.
  - **"Registrar precio actual en historial"** (solo administrador): guarda el precio vigente con la fecha de hoy.
  - **Editar el precio no crea historial** por sí solo.
- **ADM-CAT-09** **Validaciones:**
  - **Precio:** debe ser mayor que 0.
  - **Nombre de categoría:** único.
  - **Teclado en la edición en línea:** Enter guarda y Escape cancela.
- **ADM-CAT-10** **Trabajador:** ve el catálogo en **solo lectura**, sin botones de agregar, editar ni activar. Por URL directa recibe 403.
- **ADM-CAT-11** **Ítem o categoría desactivados:** no se pueden elegir en el APU, pero los APU que ya los usan no cambian.

---

## 11. Parámetros de costo

URL: `/admin-p8/parametros-costo/`.

- **ADM-PAR-01** **Tabla:** Nombre, Tipo (*Porcentaje / Valor fijo*), Aplica a (*Subtotal materiales / Subtotal mano de obra / Subtotal servicios / Total general*), Valor (% o $), Estado y Acciones (Editar en línea, Desactivar/Activar).
- **ADM-PAR-02** **"Agregar parámetro":** el botón está al final de la tabla (en esta pantalla no se movió arriba). El formulario se abre en el lugar. Desplegable explicativo: "¿Cómo se aplican y cuáles conviene tener?".
- **ADM-PAR-03** **Efecto en el APU:**
  - **Parámetros activos:** solo estos aparecen como casillas en el APU.
  - **Congelado al marcar:** al marcarlo en un APU se copia su valor, así que editarlo después no cambia los APU ya armados.
- **ADM-PAR-04** **Trabajador:** solo lectura (por URL: 403).

---

## 12. Correos y mensajes que genera el panel

| Disparador | Destinatario | Contenido | Automático |
|---|---|---|:---:|
| Llega una solicitud del chatbot | Equipo (`NOTIFICACIONES_ADMIN_EMAIL`) | "Nueva solicitud de cotización": cliente, teléfono, **dirección**, servicio, visita solicitada y enlace al panel | ✅ (lo envía el chatbot) |
| **Confirmar visita** | Equipo | "Cita confirmada": fecha y hora, ubicación, teléfono, servicio y enlace | ✅ |
| **Avisar por correo** (visita) | Cliente | Confirmación o cambio de horario, con día, franja y dirección | ❌ El admin lo decide |
| **Avisar por WhatsApp** (visita) | Cliente | El mismo texto, abierto en WhatsApp con el mensaje ya escrito | ❌ El admin lo envía desde WhatsApp |
| **Aprobar y enviar / Reenviar** cotización | Cliente | Cotización COT-… con el **PDF adjunto** | ✅ al pulsar |
| **WhatsApp** en la cotización | Cliente | Enlace público para descargar el PDF | ❌ |

> **En desarrollo** los correos **no se envían**: se imprimen en la consola del servidor (`EMAIL_BACKEND` de consola). **En producción** salen por SMTP. Para las pruebas en un ambiente de prueba hay que definir qué servidor de correo se usa.

---

## 13. Mapa de URLs

Todas bajo `/admin-p8/` salvo indicación. Columna **Rol**: A = solo Administrador Principal; A/T = ambos roles.

| URL | Método | Qué hace | Rol |
|---|---|---|---|
| `login/` · `logout/` | GET/POST | Entrar / salir | — |
| `` (raíz) | GET | Inicio | A/T |
| `solicitudes/` | GET | Listado (`?estado=`, `?q=`, `?urgencia=critica`, `?paso=`, `?page=`) | A/T |
| `solicitudes/<id>/` | GET | Ficha | A/T |
| `solicitudes/<id>/gestion/` | POST | Guardar estado y notas | A/T |
| `solicitudes/<id>/agendar/` | POST | Crear (o abrir) la cita de la solicitud | A/T |
| `agenda/` | GET | Listado (`?ver=pasadas`, `?estado=`, `?q=`, `?orden=`) | A/T |
| `agenda/nueva/` | GET/POST | Nueva cita manual | A/T |
| `agenda/<id>/editar/` | GET/POST | Ficha de la visita (`?aviso=confirmada\|reprogramada`) | A/T |
| `agenda/<id>/confirmar/` · `cancelar/` | POST | Confirmar / cancelar | A/T |
| `agenda/<id>/avisar-whatsapp/` | GET | Marca "contactada" y abre WhatsApp | A/T |
| `agenda/<id>/avisar-correo/` | POST | Envía el aviso por correo | A/T |
| `apu/` · `apu/nuevo/` | GET / GET-POST | Listado (`?q=`, `?orden=`) / crear (`?solicitud=`) | A/T |
| `apu/<id>/` | GET | Página del APU (`?servicio=`) | A/T |
| `apu/<id>/enviar-cotizacion/` | POST | Enviar cotización (`accion=enviar\|revisar`) | A/T (envío directo solo A) |
| `apu/<id>/marcar-completo/` · `volver-a-borrador/` | POST | Cambiar estado del APU | A/T |
| `apu/<id>/selector/` | GET | Panel "Agregar línea" (`servicio`, `categoria`, `q`, `pag_rec`, `pag`, `solo=resultados\|recomendados`) | A/T |
| `apu/<id>/medidas/campos/` · `medidas/agregar/` · `apu/medidas/<id>/eliminar/` | GET/POST | Medidas de la visita | A/T |
| `apu/<id>/items/agregar-catalogo/` · `agregar-libre/` | POST | Agregar línea | A/T |
| `apu/items/<id>/` · `editar/` · `eliminar/` | GET/POST | Ver, editar o eliminar una línea | A/T |
| `apu/<id>/parametros/<id>/toggle/` | POST | Marcar o desmarcar un recargo | A/T |
| `cotizaciones/` · `nueva/` · `generar/<apu>/` | GET/POST | Listado / elegir APU / generar | A/T |
| `cotizaciones/<id>/` | GET | Detalle | A/T |
| `cotizaciones/<id>/aprobar/` · `rechazar/` · `reenviar/` | POST | Acciones de la cotización | **A** |
| `catalogo/` | GET | Catálogo (`?q=`, `?categoria=`, `?pag=`, `?pag_cat=`) | A/T |
| `catalogo/categorias/…` · `catalogo/items/…` (nueva, editar, toggle) | GET/POST | Gestión en línea | **A** |
| `catalogo/items/<id>/detalle/` | GET | Detalle e historial | A/T |
| `catalogo/items/<id>/detalle/registrar-precio/` | POST | Registrar precio en el historial | **A** |
| `parametros-costo/` | GET | Parámetros | A/T |
| `parametros-costo/…` (nuevo, editar, toggle) | GET/POST | Gestión en línea | **A** |
| `/cotizaciones/<token>/descargar/` *(fuera del panel)* | GET | Descarga pública del PDF | Público |

---

## 14. Estados de cada entidad

| Entidad | Estados | Cómo cambia |
|---|---|---|
| **Solicitud** | Pendiente de revisión → Contactado · Descartado | Manual en "Gestión interna". Automático a *Contactado* al confirmar la visita, avisar al cliente o enviar la cotización. |
| **Cita** | Propuesta (*Sin horario* / *Por confirmar*) → Confirmada · Cancelada | Guardar horario / Confirmar / Cancelar. *Pasada* es solo una etiqueta (fecha anterior a hoy). |
| **APU** | Borrador ⇄ Completo | "Enviar cotización" lo completa. "Volver a borrador" (si no hay cotización viva). Rechazar la cotización lo devuelve a borrador. |
| **Cotización** | Pendiente de aprobación → Aprobada → Enviada · Rechazada | Aprobar y enviar / correo fallido (se queda en Aprobada) / Reenviar / Rechazar (con motivo). Si se regenera vuelve a Pendiente con el mismo número. |
| **Ítem, Categoría, Parámetro** | Activo ⇄ Inactivo | Botón Desactivar/Activar. Nunca se borran. |

---

## 15. Datos y preparación para las pruebas

- **Usuarios:** crear al menos un usuario por rol (*Administrador Principal* y *Trabajador*) y uno **sin rol**, para probar el 403.
- **Solicitudes:** se generan completando el chatbot del sitio (con o sin horario elegido; con uno o varios servicios; dentro o fuera de Popayán).
  - **Datos de prueba viejos:** hoy la base de desarrollo tiene unas 400 solicitudes de pruebas automáticas ("Carlos Ramírez", "Marcela Díaz"…) que inflan los contadores.
- **Catálogo mínimo sugerido:** materiales con unidad *Unidad* y *m²* en varias categorías, con y sin palabras clave, para probar recomendaciones, paginación (más de 6 resultados y más de 4 recomendados) y la regla de cantidades enteras.
- **Parámetros:** al menos uno de cada combinación (porcentaje y valor fijo; sobre subtotal y sobre total general).
- **Agenda:** probar con franjas libres y ocupadas en el mismo lunes, y con una cita cancelada (debe liberar el horario).
- **Reiniciar la agenda:** `python manage.py limpiar_agenda` borra todas las citas, con respaldo previo de la base SQLite. Con `--con-solicitudes` también borra las solicitudes y las sesiones de chat.
- **Correo:** en desarrollo revisar la consola del servidor. En pruebas reales, configurar SMTP y un buzón de prueba.
- **Ancho de pantalla:** probar en escritorio (≥ 1280 px), tablet (768 px) y móvil (390 px). El menú lateral pasa a ☰ por debajo de 1024 px.

---

## 16. Fuera del alcance del panel

- **`/admin/` (admin de Django):** es la herramienta técnica para el superusuario y no forma parte del panel. Desde ahí también se ven las solicitudes, con dirección, viáticos y urgencia.
- **El chatbot y el portal público:** tienen su propio documento de pruebas (ver `CONTEXTO_PRUEBAS_CHATBOT.md` en la raíz del proyecto).
- **Edición de usuarios y roles:** se hace en `/admin/`; el panel no tiene pantalla para eso.
