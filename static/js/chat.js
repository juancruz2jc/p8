/*
 * GUÍA DE MANTENIMIENTO — static/js/chat.js
 * ----------------------------------------------------------------------
 * WIDGET DEL CHATBOT (navegador). Envía mensajes a /chatbot/api/mensaje/,
 * pinta burbujas, botones (options), menú de franjas o mapa (selector) y guarda
 * el session_id en sessionStorage.
 * - Si cambias una URL de la API, cámbiala también en apps/chatbot/urls.py.
 * - Si cambias un id del HTML, revisa templates/components/chat_widget.html.
 * - El backend manda Markdown: se pinta con marked + DOMPurify (no lo quites).
 * - Espera: puntos animados, «Revisando tu mensaje…» a los 1,5 s y «Sigo con tu
 *   mensaje, dame unos segundos…» a los 6 s, en el mismo indicador (waitTimer).
 * - Un botón nuevo del chatbot NO requiere tocar este archivo: los botones se
 *   pintan genéricos desde "options" (label/value).
 * - 429 (muchos mensajes seguidos o conversación muy larga) y 400 por mensaje
 *   muy largo: el servidor manda el texto para el cliente en `reply`; se
 *   muestra como respuesta y el chat sigue usable (textoDeError).
 * Probar: abrir el sitio, conversar, recargar la página y ver que se conserva.
 *   Prueba automática del 429: python manage.py test apps.chatbot.test_limites
 * N46 (4d): renderOptions pinta un <a class="chat-option-btn"> cuando la
 * opción trae href relativo («/proyectos/#projects-grid»); abre en la misma
 * pestaña (la conversación se reconstruye desde el servidor).
 * N50: ENCUESTA DE SATISFACCIÓN (sección «Encuesta de satisfacción», al
 * final). Sale como tarjeta aparte cuando la respuesta trae `encuesta`
 * ({momento}) o con el enlace «Calificar el asistente» del pie. Se guarda en
 * chatState.encuesta (sessionStorage) para que sobreviva al cerrar el chat o
 * cambiar de página; se pinta después del mensaje `despuesDe`. Envío: POST
 * con X-CSRFToken a data-encuesta-url de #chat-panel. Textos de la tarjeta:
 * constantes ENC_*. Todo texto del cliente va con textContent (escapado).
 */
/* p8 Construcción — Chat Widget JS */

const CHAT_API_URL = '/chatbot/api/mensaje/';
const CHAT_STATE_URL = '/chatbot/api/estado/';
const NEW_SESSION_URL = '/chatbot/api/sesion/nueva/';
const STILL_PROCESSING_MESSAGE = 'Tu último mensaje puede seguir en proceso — si no ves la respuesta, dale unos segundos y vuelve a abrir el chat.';
// Solo se usa si, por algún motivo, el backend no pudo inyectar el
// data-welcome-message en el DOM (ver conversation_manager.MENSAJE_BIENVENIDA,
// la única fuente de verdad real del copy de bienvenida).
const FALLBACK_WELCOME_MESSAGE = 'Hola, soy el asistente virtual de p8. ¿En qué te puedo ayudar hoy?';

let chatState = {
  isOpen: false,
  sessionId: null,
  mode: 'intake',       // 'intake' (reglas) | 'ai' (RAG) — para detectar el escalamiento
  messages: [],        // [{role, content}]
  initialized: false,
  enviando: false,     // hay un turno esperando respuesta (evita envíos dobles)
  // N50: {sessionId, momento, despuesDe, estado: pendiente|enviada|descartada,
  // calificacion, recomendaria, observaciones} o null.
  encuesta: null,
  encuestaRespondida: false,  // el servidor dice que esta sesión ya respondió
};

// ─── Restore session from sessionStorage ─────────────────────────────
function restoreSession() {
  try {
    const saved = sessionStorage.getItem('p8_chat_state');
    if (saved) {
      const parsed = JSON.parse(saved);
      chatState.sessionId = parsed.sessionId || null;
      chatState.mode      = parsed.mode      || 'intake';
      // Conversaciones guardadas antes del cambio: se quita la burbuja gris
      // de "cambio de motor" que ya no se muestra.
      chatState.messages  = (parsed.messages || []).filter(
        (m) => !(m && m.role === 'system' && /^Te voy a conectar con nuestro asistente/.test(m.content || '')));
      chatState.encuesta = parsed.encuesta || null;
      chatState.encuestaRespondida = !!parsed.encuestaRespondida;
    }
  } catch (_) { /* ignore */ }
}

function saveSession() {
  try {
    sessionStorage.setItem('p8_chat_state', JSON.stringify({
      sessionId: chatState.sessionId,
      mode:      chatState.mode,
      messages:  chatState.messages,
      encuesta:  chatState.encuesta,
      encuestaRespondida: chatState.encuestaRespondida,
    }));
  } catch (_) { /* ignore */ }
}

// ─── DOM helpers ─────────────────────────────────────────────────────
function getMessagesContainer() {
  return document.getElementById('chat-messages');
}

function addBubble(role, content) {
  const container = getMessagesContainer();
  if (!container) return;

  const bubbleClass = role === 'user' ? 'user' : (role === 'system' ? 'system' : 'bot');
  const bubble = document.createElement('div');
  bubble.className = `chat-bubble ${bubbleClass}`;

  // Solo las burbujas del bot (motor de reglas + IA/RAG) se interpretan como
  // Markdown: la IA sí devuelve Markdown real (negrita, listas) y el motor
  // de reglas es texto plano sin sintaxis, así que renderizarlo no cambia
  // nada visualmente. El mensaje del propio usuario y los avisos de sistema
  // se muestran siempre como texto literal — no hay razón para interpretar
  // HTML/Markdown ahí.
  if (bubbleClass === 'bot' && window.marked && window.DOMPurify) {
    const html = window.marked.parse(content, { breaks: true });
    bubble.innerHTML = window.DOMPurify.sanitize(html);
  } else {
    bubble.textContent = content;
  }

  container.appendChild(bubble);
  container.scrollTop = container.scrollHeight;
  return bubble;
}

// Respuesta del asistente: el scroll deja a la vista el INICIO de la
// respuesta (con el último mensaje del cliente arriba si cabe), no el final.
// Si la respuesta (con sus botones) cabe entera, queda igual que antes: al
// final. Los mensajes del cliente y el indicador «escribiendo» siguen yendo
// al final (addBubble / showTyping).
function mostrarInicioRespuesta(bubble) {
  const container = getMessagesContainer();
  if (!container || !bubble) return;
  const alto = container.clientHeight;
  const final = container.scrollHeight - alto;
  const arriba = container.getBoundingClientRect().top - container.scrollTop;
  const posicion = el => el.getBoundingClientRect().top - arriba;
  const inicio = posicion(bubble);
  if (container.scrollHeight - inicio <= alto) {
    container.scrollTop = container.scrollHeight;  // cabe: como antes
    return;
  }
  const anterior = bubble.previousElementSibling;
  const desdeCliente = anterior && anterior.classList.contains('user')
    ? posicion(anterior) : inicio;
  // El mensaje del cliente arriba solo si con él todavía se ve el inicio de la respuesta.
  const destino = (inicio - desdeCliente) < alto / 3 ? desdeCliente : inicio;
  container.scrollTop = Math.max(0, Math.min(final, destino - 8));
}

function showTyping() {
  const container = getMessagesContainer();
  if (!container) return null;

  const el = document.createElement('div');
  el.className = 'chat-typing';
  el.id = 'chat-typing-indicator';
  el.innerHTML = '<span></span><span></span><span></span>';
  container.appendChild(el);
  container.scrollTop = container.scrollHeight;
  return el;
}

function removeTyping() {
  document.getElementById('chat-typing-indicator')?.remove();
}

// ─── Option buttons (Paso 2 del rediseño) ─────────────────────────────
// El backend puede acompañar una respuesta con `options`: una lista de
// {label, value} que el frontend renderiza como botones. Tocar un botón
// reusa el mismo POST que un mensaje escrito, mandando `value`; en el
// historial visual se muestra el `label` (texto legible), nunca el valor
// interno. El campo de texto libre sigue activo en paralelo siempre.
function clearOptionButtons() {
  document.getElementById('chat-options-container')?.remove();
  document.getElementById('chat-selector-container')?.remove();
}

// ─── Selector de horario de visita ────────────────────────────────────
// Paso final de la solicitud: el backend manda `selector` = {placeholder,
// groups: [{label: "Lunes 19 de octubre", options: [{label, value,
// display}]}]} con las franjas de lunes que siguen libres en la agenda del
// panel. Se muestra como un menú desplegable propio (no un <select>
// nativo, que no se puede estilizar) que se expande DENTRO del área de
// mensajes — un popover flotante quedaría recortado por el overflow del
// panel. Elegir una franja no la envía sola: hay que tocar "Agendar
// visita", para evitar reservas por un toque accidental.
let selectorSeq = 0;

// Inserta un control del turno antes de los botones (ej. "← Volver").
function insertTurnControl(wrap) {
  const container = getMessagesContainer();
  if (!container) return;
  const optionsWrap = document.getElementById('chat-options-container');
  if (optionsWrap) container.insertBefore(wrap, optionsWrap);
  else container.appendChild(wrap);
  container.scrollTop = container.scrollHeight;
}

function makeButton(text, className) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = className;
  b.textContent = text;
  return b;
}

// ─── Mapa del paso "ubicación" (selector.tipo === 'mapa') ─────────────
// Toca o arrastra el punto (o "Usar mi ubicación") y "Confirmar punto"
// manda "ubicacion:<lat>,<lng>" por el mismo endpoint del chat. El servidor
// valida el rango y hace la geocodificación inversa; el navegador solo pide
// mosaicos a tile.openstreetmap.org (con Referer, que OSM exige).
function renderMapPicker(selector) {
  const wrap = document.createElement('div');
  wrap.id = 'chat-selector-container';
  wrap.className = 'chat-map-picker';
  wrap.cerrarMenu = () => false;

  const note = document.createElement('p');
  note.className = 'chat-map-note';
  note.setAttribute('aria-live', 'polite');

  if (!window.L) {
    note.textContent = 'No pudimos cargar el mapa. Toca «No puedo usar el mapa» para escribir la dirección.';
    wrap.appendChild(note);
    insertTurnControl(wrap);
    return;
  }

  const mapEl = document.createElement('div');
  mapEl.className = 'chat-map';
  mapEl.setAttribute('aria-label', selector.aria_label || 'Mapa para marcar el lugar de la obra');
  const actions = document.createElement('div');
  actions.className = 'chat-map-actions';
  const geoBtn = makeButton('Usar mi ubicación', 'chat-map-geo');
  const confirmBtn = makeButton(selector.confirm_label || 'Confirmar punto', 'chat-slot-confirm');
  confirmBtn.disabled = true;
  actions.append(geoBtn, confirmBtn);
  note.textContent = 'Toca el mapa para poner el punto; puedes arrastrarlo para ajustarlo.';
  wrap.append(mapEl, note, actions);
  insertTurnControl(wrap);

  const map = L.map(mapEl, { scrollWheelZoom: false }).setView(selector.centro || [2.4448, -76.6147], selector.zoom || 13);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    referrerPolicy: 'strict-origin-when-cross-origin',
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>',
  }).addTo(map);
  // El panel puede estar cerrado u oculto al dibujarse (estado reconstruido):
  // Leaflet necesita recalcular su tamaño cuando el mapa se vuelve visible.
  if (window.ResizeObserver) new ResizeObserver(() => map.invalidateSize()).observe(mapEl);
  setTimeout(() => map.invalidateSize(), 60);

  let marker = null;
  function place(latlng) {
    if (!marker) {
      marker = L.marker(latlng, { draggable: true, title: 'Lugar de la obra' }).addTo(map);
    } else {
      marker.setLatLng(latlng);
    }
    confirmBtn.disabled = false;
  }
  if (Array.isArray(selector.punto)) place(selector.punto);
  map.on('click', (e) => place(e.latlng));

  // La geolocalización solo existe en contextos seguros (HTTPS o localhost).
  if (!window.isSecureContext || !navigator.geolocation) {
    geoBtn.disabled = true;
    note.textContent = 'Para usar tu ubicación hace falta una conexión segura. Marca el punto tocando el mapa.';
  }
  geoBtn.addEventListener('click', () => {
    geoBtn.disabled = true;
    note.textContent = 'Buscando tu ubicación…';
    navigator.geolocation.getCurrentPosition((pos) => {
      const ll = [pos.coords.latitude, pos.coords.longitude];
      place(ll);
      map.setView(ll, 17);
      note.textContent = 'Revisa que el punto quede en el lugar de la obra y toca «Confirmar punto».';
      geoBtn.disabled = false;
    }, (err) => {
      note.textContent = err && err.code === 1
        ? 'No diste permiso para usar tu ubicación. Marca el punto tocando el mapa.'
        : 'No pudimos obtener tu ubicación. Marca el punto tocando el mapa.';
      geoBtn.disabled = false;
    }, { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 });
  });

  confirmBtn.addEventListener('click', () => {
    if (!marker) return;
    const ll = marker.getLatLng();
    sendChatMessage(`ubicacion:${ll.lat.toFixed(6)},${ll.lng.toFixed(6)}`, '📍 Punto marcado en el mapa');
  });
}

// ─── Selector de municipio o centro poblado (selector.tipo === 'municipio') ───
// Dos niveles (departamento -> municipio o centro poblado) más un buscador. El
// catálogo es un archivo estático (static/data/divipola_selector.json), se
// descarga una sola vez y cada opción manda "__municipio__<código DANE>".
let catalogoMunicipios = null;

async function cargarCatalogoMunicipios() {
  if (catalogoMunicipios) return catalogoMunicipios;
  const url = getMessagesContainer()?.dataset.catalogoMunicipios;
  const resp = await fetch(url);
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
  catalogoMunicipios = await resp.json();
  return catalogoMunicipios;
}

function sinTildes(texto) {
  return (texto || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();
}

function renderMunicipioPicker(selector) {
  const wrap = document.createElement('div');
  wrap.id = 'chat-selector-container';
  wrap.className = 'chat-muni-picker';
  wrap.cerrarMenu = () => false;

  const search = document.createElement('input');
  search.type = 'search';
  search.className = 'chat-muni-search';
  search.placeholder = 'Busca tu municipio o centro poblado';
  search.setAttribute('aria-label', 'Buscar municipio o centro poblado');
  const results = document.createElement('div');
  results.className = 'chat-muni-results';
  results.setAttribute('role', 'listbox');
  results.setAttribute('aria-label', 'Resultados de la búsqueda');
  results.hidden = true;

  const dpto = document.createElement('select');
  dpto.className = 'chat-muni-select';
  dpto.setAttribute('aria-label', 'Departamento');
  const muni = document.createElement('select');
  muni.className = 'chat-muni-select';
  muni.setAttribute('aria-label', 'Municipio o centro poblado');
  muni.disabled = true;
  const note = document.createElement('p');
  note.className = 'chat-map-note';
  note.setAttribute('aria-live', 'polite');
  note.textContent = 'O elige primero el departamento y luego tu municipio o centro poblado. Si es una vereda, elige su municipio.';
  const confirmBtn = makeButton(selector.confirm_label || 'Elegir este lugar', 'chat-slot-confirm');
  confirmBtn.disabled = true;

  wrap.append(search, results, note, dpto, muni, confirmBtn);
  insertTurnControl(wrap);

  let seleccionado = null;
  let indice = [];
  function elegir(opcion) {
    seleccionado = opcion;
    confirmBtn.disabled = !opcion;
    if (opcion) note.textContent = `Elegiste: ${opcion.display}`;
  }
  function opcionSelect(texto, valor) {
    const o = document.createElement('option');
    o.textContent = texto;
    o.value = valor;
    return o;
  }

  cargarCatalogoMunicipios().then((cat) => {
    dpto.appendChild(opcionSelect('Elige el departamento', ''));
    cat.departamentos.forEach((d, i) => {
      dpto.appendChild(opcionSelect(d.n, String(i)));
      d.m.forEach((m) => {
        const value = cat.valor_prefijo + m.c;
        indice.push({ value, display: `${m.n} (${d.n})`, clave: sinTildes(m.n) });
        m.cp.forEach((cp) => indice.push({ value, display: `${cp} (${m.n}, ${d.n})`, clave: sinTildes(cp) }));
      });
    });
    muni.appendChild(opcionSelect('Luego, tu municipio o centro poblado', ''));
  }).catch(() => {
    note.textContent = 'No pudimos cargar la lista. Escribe el nombre de tu municipio en el chat.';
    dpto.disabled = true;
    search.disabled = true;
  });

  dpto.addEventListener('change', () => {
    muni.innerHTML = '';
    elegir(null);
    const d = catalogoMunicipios && catalogoMunicipios.departamentos[Number(dpto.value)];
    if (!d) {
      muni.appendChild(opcionSelect('Luego, tu municipio o centro poblado', ''));
      muni.disabled = true;
      return;
    }
    muni.appendChild(opcionSelect('Elige tu municipio o centro poblado', ''));
    d.m.forEach((m) => {
      const grupo = document.createElement('optgroup');
      grupo.label = m.n;
      const value = catalogoMunicipios.valor_prefijo + m.c;
      const o = opcionSelect(`${m.n} (casco urbano)`, value);
      o.dataset.display = `${m.n} (${d.n})`;
      grupo.appendChild(o);
      m.cp.forEach((cp) => {
        const oc = opcionSelect(cp, value);
        oc.dataset.display = `${cp} (${m.n}, ${d.n})`;
        grupo.appendChild(oc);
      });
      muni.appendChild(grupo);
    });
    muni.disabled = false;
  });
  muni.addEventListener('change', () => {
    const o = muni.selectedOptions[0];
    elegir(o && o.value ? { value: o.value, display: o.dataset.display || o.textContent } : null);
  });

  search.addEventListener('input', () => {
    const q = sinTildes(search.value);
    results.innerHTML = '';
    if (q.length < 2) { results.hidden = true; return; }
    const empiezan = indice.filter((it) => it.clave.startsWith(q));
    const contienen = indice.filter((it) => !it.clave.startsWith(q) && it.clave.includes(q));
    const lista = empiezan.concat(contienen).slice(0, 30);
    results.hidden = false;
    if (lista.length === 0) {
      const p = document.createElement('p');
      p.className = 'chat-map-note';
      p.textContent = 'No encontramos ese nombre. Prueba con el departamento.';
      results.appendChild(p);
      return;
    }
    lista.forEach((it) => {
      const b = makeButton(it.display, 'chat-muni-result');
      b.setAttribute('role', 'option');
      b.addEventListener('click', () => {
        results.querySelectorAll('.chat-muni-result').forEach((x) => x.classList.remove('selected'));
        b.classList.add('selected');
        elegir(it);
      });
      results.appendChild(b);
    });
  });

  confirmBtn.addEventListener('click', () => {
    if (seleccionado) sendChatMessage(seleccionado.value, seleccionado.display);
  });
}

function renderSelector(selector) {
  document.getElementById('chat-selector-container')?.remove();
  if (selector && selector.tipo === 'mapa') return renderMapPicker(selector);
  if (selector && selector.tipo === 'municipio') return renderMunicipioPicker(selector);
  if (!selector || !Array.isArray(selector.groups) || selector.groups.length === 0) return;

  const container = getMessagesContainer();
  if (!container) return;

  const uid = `chat-slot-${++selectorSeq}`;
  const wrap = document.createElement('div');
  wrap.id = 'chat-selector-container';
  wrap.className = 'chat-slot-picker';

  const trigger = document.createElement('button');
  trigger.type = 'button';
  trigger.className = 'chat-slot-trigger';
  trigger.setAttribute('aria-haspopup', 'listbox');
  trigger.setAttribute('aria-expanded', 'false');
  trigger.setAttribute('aria-controls', `${uid}-list`);
  trigger.innerHTML = `
    <svg class="chat-slot-icon" xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>
    <span class="chat-slot-trigger-text"></span>
    <svg class="chat-slot-chevron" xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="6 9 12 15 18 9"/></svg>`;
  const triggerText = trigger.querySelector('.chat-slot-trigger-text');
  triggerText.textContent = selector.placeholder || 'Elige día y hora';

  const list = document.createElement('div');
  list.id = `${uid}-list`;
  list.className = 'chat-slot-list';
  list.setAttribute('role', 'listbox');
  // `aria_label` / `confirm_label` son opcionales: el selector de
  // municipios (Fase 3) los manda; el de franjas usa estos por defecto.
  list.setAttribute('aria-label', selector.aria_label || 'Horarios disponibles para la visita');
  list.hidden = true;

  const optionEls = [];
  let selected = null;

  selector.groups.forEach((group, gi) => {
    if (!group || !Array.isArray(group.options) || group.options.length === 0) return;
    const groupEl = document.createElement('div');
    groupEl.className = 'chat-slot-group';
    groupEl.setAttribute('role', 'group');
    const heading = document.createElement('p');
    heading.className = 'chat-slot-day';
    heading.id = `${uid}-g${gi}`;
    heading.textContent = group.label;
    groupEl.setAttribute('aria-labelledby', heading.id);
    groupEl.appendChild(heading);

    const grid = document.createElement('div');
    grid.className = 'chat-slot-grid';
    group.options.forEach(opt => {
      if (!opt || typeof opt.value !== 'string') return;
      const el = document.createElement('div');
      el.className = 'chat-slot-option';
      el.id = `${uid}-o${optionEls.length}`;
      el.setAttribute('role', 'option');
      el.setAttribute('aria-selected', 'false');
      el.tabIndex = -1;
      el.textContent = opt.label;
      const index = optionEls.length;
      el.addEventListener('click', () => choose(index));
      grid.appendChild(el);
      optionEls.push({ el, opt });
    });
    groupEl.appendChild(grid);
    list.appendChild(groupEl);
  });

  if (optionEls.length === 0) return;

  const confirmBtn = document.createElement('button');
  confirmBtn.type = 'button';
  confirmBtn.className = 'chat-slot-confirm';
  confirmBtn.disabled = true;
  confirmBtn.textContent = selector.confirm_label || 'Agendar visita';
  confirmBtn.addEventListener('click', () => {
    if (!selected) return;
    sendChatMessage(selected.value, selected.display || selected.label);
  });

  function setOpen(open) {
    list.hidden = !open;
    trigger.setAttribute('aria-expanded', String(open));
    wrap.classList.toggle('open', open);
    if (open) {
      // El menú se abre hacia abajo dentro del log de mensajes: se lleva
      // el selector arriba del área visible para que se vea completo.
      const log = getMessagesContainer();
      if (log) log.scrollTop += wrap.getBoundingClientRect().top - log.getBoundingClientRect().top - 8;
      const idx = selected ? optionEls.findIndex(o => o.opt === selected) : 0;
      focusOption(Math.max(idx, 0));
    }
  }

  function focusOption(i) {
    const item = optionEls[Math.min(Math.max(i, 0), optionEls.length - 1)];
    item.el.focus({ preventScroll: true });
    item.el.scrollIntoView({ block: 'nearest' });
    list.setAttribute('aria-activedescendant', item.el.id);
  }

  function choose(i) {
    const item = optionEls[i];
    if (!item) return;
    selected = item.opt;
    optionEls.forEach(o => {
      const isSel = o === item;
      o.el.setAttribute('aria-selected', String(isSel));
      o.el.classList.toggle('selected', isSel);
    });
    triggerText.textContent = selected.display || selected.label;
    trigger.classList.add('has-value');
    confirmBtn.disabled = false;
    setOpen(false);
    trigger.focus();
  }

  trigger.addEventListener('click', () => setOpen(list.hidden));
  // Lo usa el Escape global (ver abajo): con el menú abierto, Escape solo
  // cierra el menú, no el widget completo.
  wrap.cerrarMenu = () => {
    if (list.hidden) return false;
    setOpen(false);
    trigger.focus();
    return true;
  };

  list.addEventListener('keydown', (e) => {
    const current = optionEls.findIndex(o => o.el === document.activeElement);
    const keys = {
      ArrowDown: current + 1, ArrowRight: current + 1,
      ArrowUp: current - 1, ArrowLeft: current - 1,
      Home: 0, End: optionEls.length - 1,
    };
    if (e.key in keys) {
      e.preventDefault();
      focusOption(keys[e.key]);
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      choose(current);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      wrap.cerrarMenu();
    }
  });

  wrap.append(trigger, list, confirmBtn);

  // Va antes de los botones (ej. "← Volver") del mismo turno.
  const optionsWrap = document.getElementById('chat-options-container');
  if (optionsWrap) container.insertBefore(wrap, optionsWrap);
  else container.appendChild(wrap);
  container.scrollTop = container.scrollHeight;
}

// Controles que acompañan la respuesta del bot en el turno actual.
function renderTurnControls(data) {
  renderOptions(data.options);
  renderSelector(data.selector);
}

function renderOptions(options) {
  clearOptionButtons();
  if (!Array.isArray(options) || options.length === 0) return;

  const container = getMessagesContainer();
  if (!container) return;

  const wrap = document.createElement('div');
  wrap.id = 'chat-options-container';
  wrap.className = 'chat-options';
  wrap.setAttribute('role', 'group');
  wrap.setAttribute('aria-label', 'Opciones sugeridas');

  options.forEach(opt => {
    // N46 (4d): botón-enlace ({label, value, href}) a una página del propio
    // sitio (ruta relativa, p. ej. «/proyectos/#projects-grid»). Abre en la
    // MISMA pestaña: la conversación no se pierde, porque el widget se
    // reconstruye desde el backend al cargar la página nueva.
    if (opt && typeof opt.href === 'string' && opt.href.startsWith('/') && !opt.href.startsWith('//')
        && typeof opt.label !== 'undefined') {
      const enlace = document.createElement('a');
      enlace.className = 'chat-option-btn';
      enlace.href = opt.href;
      enlace.textContent = opt.label;
      wrap.appendChild(enlace);
      return;
    }
    if (!opt || typeof opt.value === 'undefined' || typeof opt.label === 'undefined') return;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'chat-option-btn';
    btn.textContent = opt.label;
    btn.addEventListener('click', () => handleOptionClick(opt));
    wrap.appendChild(btn);
  });

  container.appendChild(wrap);
  container.scrollTop = container.scrollHeight;
}

function handleOptionClick(opt) {
  // El value interno viaja al backend como si fuera texto escrito; el
  // label es lo único que el usuario ve en su propia burbuja.
  sendChatMessage(opt.value, opt.label);
}

function renderHistory() {
  const container = getMessagesContainer();
  if (!container) return;
  container.innerHTML = '';

  const enc = encuestaVisible();
  let encuestaPintada = false;
  if (chatState.messages.length === 0) {
    const welcomeMessage = container.dataset.welcomeMessage || FALLBACK_WELCOME_MESSAGE;
    addBubble('bot', welcomeMessage);
  } else {
    chatState.messages.forEach((m, i) => {
      addBubble(m.role, m.content);
      // N50: la tarjeta va justo después del mensaje que la ofreció.
      if (enc && !encuestaPintada && enc.despuesDe === i + 1) {
        pintarEncuesta();
        encuestaPintada = true;
      }
    });
  }
  if (enc && !encuestaPintada) pintarEncuesta();
  actualizarEnlaceEncuesta();
}

// ─── Reconstrucción de estado desde el backend (Paso 3 del rediseño) ──
// Cierra el hueco que quedó del Paso 2 (los menús no sobrevivían a
// cerrar/reabrir el widget) y es, de paso, la mitigación real del bug de
// "el chatbot deja de pensar" reportado por el dueño: la causa confirmada
// es que este es un sitio multipágina (sin SPA) — navegar a otra página
// del sitio mientras el bot está respondiendo destruye el `fetch()` en
// curso junto con todo el contexto de JS. Reproducido con logs reales del
// servidor (ver resumen del addendum): el backend SÍ termina de procesar
// y SÍ guarda la respuesta en `ChatMessage` pese al "broken pipe" del
// cliente — el turno solo tarda lo que tarde en generarse (puede ser
// varios segundos si escala a IA). Esta función pide el historial real
// al backend cada vez que se abre el widget, en vez de confiar solo en
// `sessionStorage`, así que la respuesta que "se perdió" aparece la
// próxima vez que el usuario revisa.
//
// Si el último mensaje del historial reconstruido es del usuario (sin
// respuesta del bot todavía), se muestra un aviso corto en vez de dejarlo
// en silencio — evita que el turno todavía en proceso se vea como "no
// contestó nada".
//
async function syncStateFromServer() {
  if (!chatState.sessionId) {
    renderHistory();
    return;
  }

  try {
    const resp = await fetch(`${CHAT_STATE_URL}?session_id=${encodeURIComponent(chatState.sessionId)}`);
    // N57: el backend responde 404 a un session_id inválido o inexistente
    // (antes 200 con session_id null): se trata igual, arrancando de cero.
    if (!resp.ok && resp.status !== 404) throw new Error(`HTTP ${resp.status}`);
    const data = resp.status === 404 ? {} : await resp.json();

    if (!data.session_id) {
      // El backend no reconoce esta sesión (expiró, se borró, etc.):
      // arrancar de cero en vez de quedar atado a un sessionId muerto.
      chatState.sessionId = null;
      chatState.mode = 'intake';
      chatState.messages = [];
      chatState.encuesta = null;
      chatState.encuestaRespondida = false;
      renderHistory();
      saveSession();
      return;
    }

    chatState.mode = data.mode || 'intake';
    chatState.messages = data.history || [];
    chatState.encuestaRespondida = !!data.encuesta_respondida;
    renderHistory();

    const ultimoMensaje = chatState.messages[chatState.messages.length - 1];
    if (ultimoMensaje && ultimoMensaje.role === 'user') {
      addBubble('system', STILL_PROCESSING_MESSAGE);
    } else {
      renderTurnControls(data);
    }

    saveSession();
  } catch (_) {
    // Sin conexión o backend caído: se degrada a lo último que ya
    // teníamos localmente en vez de dejar el widget vacío.
    renderHistory();
  }
}

// Crea la sesión en el backend ANTES de que el usuario escriba nada. Sin
// esto, `chatState.sessionId` solo se establecía al recibir la respuesta
// del primer mensaje — si esa primera respuesta se interrumpía navegando
// a otra página (ver `syncStateFromServer`), no había ningún `session_id`
// guardado en `sessionStorage` con el cual reconstruir nada al volver: el
// intercambio completo (mensaje del usuario incluido) quedaba
// irrecuperable para el frontend, aunque el backend sí lo hubiera
// guardado. Falla en silencio (`catch` vacío): si esto no funciona, el
// primer mensaje simplemente sigue creando la sesión como antes.
async function asegurarSesion() {
  if (chatState.sessionId) return;
  try {
    const resp = await fetch(NEW_SESSION_URL, { method: 'POST' });
    if (!resp.ok) return;
    const data = await resp.json();
    if (data.session_id) {
      chatState.sessionId = data.session_id;
      saveSession();
    }
  } catch (_) { /* sin conexión: el primer mensaje creará la sesión igual */ }
}

// ─── Tamaño del panel en celular ──────────────────────────────────────
// En modo compacto (mismo media query que custom.css) el panel ocupa la
// pantalla completa. Pero "pantalla completa" en CSS (100%, 100dvh) no
// descuenta el teclado en iOS ni en varios Android: el panel quedaba más
// alto que lo visible, el navegador desplazaba todo hacia arriba y el
// header (con el botón de cerrar) se salía de la pantalla. visualViewport
// sí mide el área realmente visible, así que el panel se ajusta a ella.
const MEDIA_COMPACTO = window.matchMedia('(max-width: 640px), (max-height: 520px)');

function esCompacto() {
  return MEDIA_COMPACTO.matches;
}

function logEstaAlFinal(log) {
  return log.scrollHeight - log.scrollTop - log.clientHeight < 40;
}

function ajustarPanelAlViewport() {
  const panel = document.getElementById('chat-panel');
  if (!panel) return;
  const vv = window.visualViewport;
  if (!chatState.isOpen || !esCompacto() || !vv) {
    panel.style.height = '';
    panel.style.top = '';
    return;
  }
  const log = getMessagesContainer();
  const alFinal = log ? logEstaAlFinal(log) : false;
  panel.style.height = `${vv.height}px`;
  panel.style.top = `${vv.offsetTop}px`;
  // Si el usuario estaba leyendo lo último (lo normal al abrir el
  // teclado), se mantiene a la vista; si había subido a leer, no se mueve.
  if (log && alFinal) log.scrollTop = log.scrollHeight;
}

if (window.visualViewport) {
  window.visualViewport.addEventListener('resize', ajustarPanelAlViewport);
  window.visualViewport.addEventListener('scroll', ajustarPanelAlViewport);
}
window.addEventListener('resize', ajustarPanelAlViewport);
MEDIA_COMPACTO.addEventListener?.('change', ajustarPanelAlViewport);
MEDIA_COMPACTO.addEventListener?.('change', () => actualizarModalidad());

// ─── Accesibilidad: diálogo modal en pantalla completa ────────────────
// En modo compacto el panel tapa toda la página: es un diálogo modal
// (aria-modal) y Tab/Shift+Tab no deben salir de él. En escritorio es un
// panel flotante no modal: se puede seguir usando la página detrás.
const SELECTOR_ENFOCABLE = 'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

function actualizarModalidad() {
  const panel = document.getElementById('chat-panel');
  if (!panel) return;
  if (chatState.isOpen && esCompacto()) panel.setAttribute('aria-modal', 'true');
  else panel.removeAttribute('aria-modal');
}

function atraparFoco(e) {
  if (e.key !== 'Tab' || !chatState.isOpen || !esCompacto()) return;
  const panel = document.getElementById('chat-panel');
  const enfocables = [...panel.querySelectorAll(SELECTOR_ENFOCABLE)]
    .filter(el => el.offsetParent !== null || el === document.activeElement);
  if (!enfocables.length) return;
  const primero = enfocables[0];
  const ultimo = enfocables[enfocables.length - 1];
  if (!panel.contains(document.activeElement)) {
    e.preventDefault();
    (e.shiftKey ? ultimo : primero).focus();
  } else if (e.shiftKey && document.activeElement === primero) {
    e.preventDefault();
    ultimo.focus();
  } else if (!e.shiftKey && document.activeElement === ultimo) {
    e.preventDefault();
    primero.focus();
  }
}
document.addEventListener('keydown', atraparFoco);

// ─── Widget open/close ────────────────────────────────────────────────
function openChatWidget() {
  const panel = document.getElementById('chat-panel');
  if (!panel) return;

  panel.classList.remove('hidden');
  panel.setAttribute('aria-hidden', 'false');
  panel.inert = false;
  chatState.isOpen = true;
  document.documentElement.classList.add('chat-abierto');
  actualizarModalidad();
  ajustarPanelAlViewport();

  if (!chatState.initialized) {
    restoreSession();
    chatState.initialized = true;
    if (chatState.sessionId) {
      syncStateFromServer();
    } else {
      renderHistory();
      asegurarSesion();
    }
  }

  // En celular NO se enfoca el campo al abrir: abriría el teclado de
  // inmediato, tapando media pantalla antes de que la persona lea nada (y
  // la mayoría del flujo es con botones).
  // En pantalla completa el foco pasa al botón de cerrar (no abre el
  // teclado), para que la navegación por teclado quede dentro del diálogo.
  const input = document.getElementById('chat-input');
  if (input && !esCompacto()) setTimeout(() => input.focus(), 300);
  else if (esCompacto()) panel.querySelector('.chat-close-btn')?.focus({ preventScroll: true });
}

function closeChatWidget() {
  const panel = document.getElementById('chat-panel');
  if (!panel) return;
  document.getElementById('chat-input')?.blur();  // cierra el teclado en celular
  panel.classList.add('hidden');
  panel.setAttribute('aria-hidden', 'true');
  panel.inert = true;
  chatState.isOpen = false;
  document.documentElement.classList.remove('chat-abierto');
  actualizarModalidad();
  ajustarPanelAlViewport();
  document.getElementById('chat-widget-btn')?.focus({ preventScroll: true });
}

function toggleChatWidget() {
  chatState.isOpen ? closeChatWidget() : openChatWidget();
}

// ─── Send message ─────────────────────────────────────────────────────
// `message` es lo que viaja al backend (texto escrito, o el `value` interno
// de una opción tocada). `displayText` es lo que se muestra en la burbuja
// del usuario — por defecto el mismo `message`, salvo cuando viene de un
// botón, donde se muestra el `label` legible en su lugar.
async function sendChatMessage(message, displayText) {
  const input = document.getElementById('chat-input');
  const sendBtn = document.getElementById('chat-send-btn');
  if (!input || !sendBtn || chatState.enviando) return;
  chatState.enviando = true;

  const shown = (displayText !== undefined && displayText !== null) ? displayText : message;
  // Al terminar se devuelve el foco al campo de texto solo si la persona
  // estaba escribiendo (o en escritorio). Tras tocar un botón en celular,
  // enfocar el campo abría el teclado sin que nadie lo pidiera y hacía
  // saltar todo el panel.
  const devolverFoco = document.activeElement === input || !esCompacto();

  // Cualquier menú visible queda obsoleto en cuanto el usuario responde,
  // sea con un botón o escribiendo texto libre por encima.
  clearOptionButtons();

  addBubble('user', shown);
  chatState.messages.push({ role: 'user', content: shown });

  // El campo de texto NUNCA se bloquea por haber botones visibles; solo
  // queda en solo-lectura mientras espera la respuesta del turno actual.
  // readOnly y no disabled: disabled le quita el foco y, en celular, cierra
  // y vuelve a abrir el teclado en cada mensaje.
  input.readOnly = true;
  input.setAttribute('aria-busy', 'true');
  sendBtn.disabled = true;

  showTyping();
  // Si el turno tarda (el backend consultó al LLM local o al asesor), el
  // indicador lo dice en texto, no solo con los puntos animados.
  const slowTimer = setTimeout(() => {
    const typing = document.getElementById('chat-typing-indicator');
    if (typing && !typing.querySelector('.chat-typing-text')) {
      const label = document.createElement('em');
      label.className = 'chat-typing-text';
      label.textContent = 'Revisando tu mensaje…';
      typing.appendChild(label);
    }
  }, 1500);
  // A los 6 s sin respuesta, un aviso amable en el mismo indicador (un solo
  // texto que se reemplaza: nunca una burbuja ni un aviso duplicado).
  const waitTimer = setTimeout(() => {
    const typing = document.getElementById('chat-typing-indicator');
    if (!typing) return;
    let label = typing.querySelector('.chat-typing-text');
    if (!label) {
      label = document.createElement('em');
      label.className = 'chat-typing-text';
      typing.appendChild(label);
    }
    label.textContent = 'Sigo con tu mensaje, dame unos segundos…';
  }, 6000);
  // N18: con el modelo local (data-modelo-local="1" en #chat-panel), a los
  // 20 s el aviso dice que puede tardar un poco más; nunca pide escribir de
  // nuevo. El servidor responde siempre antes de 85 s (techo de los plazos).
  const panelChat = document.getElementById('chat-panel');
  const modeloLocal = !!(panelChat && panelChat.dataset.modeloLocal === '1');
  const longTimer = modeloLocal ? setTimeout(() => {
    const typing = document.getElementById('chat-typing-indicator');
    if (!typing) return;
    let label = typing.querySelector('.chat-typing-text');
    if (!label) {
      label = document.createElement('em');
      label.className = 'chat-typing-text';
      typing.appendChild(label);
    }
    label.textContent = 'Ya casi está tu respuesta; puede tardar un poco más.';
  }, 20000) : null;

  try {
    const controller = new AbortController();
    // A3: si el cliente cierra o deja la página con la respuesta en curso,
    // la petición se cancela en silencio (ver cancelarAlCerrar).
    peticionEnCurso = { controller, porCierre: false };
    // 3-minute timeout — the first request may need to warm up the model
    const timeoutId = setTimeout(() => controller.abort(), 180000);

    const resp = await fetch(CHAT_API_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message,
        // Se manda siempre; el backend lo descarta si es igual a `message`
        // (texto escrito a mano). Cuando difiere (click de botón), queda
        // guardado como `display_content` — así el historial reconstruido
        // desde el backend (ver syncStateFromServer) también puede mostrar
        // el label legible, no el value interno.
        display: shown,
        session_id: chatState.sessionId,
      }),
      signal: controller.signal,
    });
    clearTimeout(timeoutId);

    removeTyping();

    if (!resp.ok) {
      // Límite de mensajes (429) o mensaje muy largo (400): el servidor manda
      // un texto amable; se muestra y el `finally` deja el chat usable.
      const texto = await textoDeError(resp);
      if (texto) {
        addBubble('bot', texto);
        return;
      }
      throw new Error(`HTTP ${resp.status}`);
    }
    const data = await resp.json();

    chatState.sessionId = data.session_id;

    // Sin transiciones visibles: el cliente nunca ve un "cambio de motor"
    // (antes salía una burbuja gris al pasar al modo "ai"). La transparencia
    // la da el aviso superior de inteligencia artificial.
    chatState.mode = data.mode || chatState.mode;

    const burbuja = addBubble('bot', data.reply);
    chatState.messages.push({ role: 'assistant', content: data.reply });
    saveSession();

    // Paso 2 del rediseño: si el backend acompañó la respuesta con
    // `options`, se renderizan como botones debajo del último mensaje.
    // No se persisten en sessionStorage: son un affordance del turno
    // actual, no parte del historial de la conversación.
    renderTurnControls(data);
    // N50: el turno cerró la conversación: la encuesta, como tarjeta aparte.
    const ofrecioEncuesta = !!(data.encuesta && data.encuesta.momento);
    if (ofrecioEncuesta) mostrarEncuesta(data.encuesta.momento, false);
    // N14: una respuesta larga se muestra desde su inicio (ver la función).
    if (!ofrecioEncuesta) mostrarInicioRespuesta(burbuja);

  } catch (err) {
    removeTyping();
    if (peticionEnCurso && peticionEnCurso.porCierre) {
      // Cerró la ventana: sin burbuja de error. El servidor termina el
      // turno; al volver, el historial se reconstruye desde el backend.
      return;
    }
    const msg = err.name === 'AbortError'
      ? 'La respuesta tardó demasiado. El asistente está iniciando, intenta de nuevo en unos segundos.'
      : 'Lo siento, el asistente no está disponible en este momento. Contáctanos por WhatsApp.';
    addBubble('bot', msg);
  } finally {
    peticionEnCurso = null;
    clearTimeout(slowTimer);
    clearTimeout(waitTimer);
    if (longTimer) clearTimeout(longTimer);
    input.readOnly = false;
    input.removeAttribute('aria-busy');
    sendBtn.disabled = false;
    chatState.enviando = false;
    if (devolverFoco) input.focus({ preventScroll: true });
  }
}

// A3: petición del turno en curso ({controller, porCierre}) o null.
let peticionEnCurso = null;

// Al cerrar la ventana o salir de la página con un turno en curso, se
// cancela la petición sin mostrar error. El turno queda bien registrado en
// el servidor (termina igual) y, si el cliente no vuelve, la conversación
// pasa a "abandonada" a los 30 minutos al consultarla en el panel.
function cancelarAlCerrar() {
  if (!peticionEnCurso) return;
  peticionEnCurso.porCierre = true;
  try { peticionEnCurso.controller.abort(); } catch (_) { /* ya terminó */ }
}
window.addEventListener('pagehide', cancelarAlCerrar);

// Texto para el cliente en una respuesta 429/400 del chat ('' si no hay).
async function textoDeError(resp) {
  if (resp.status !== 429 && resp.status !== 400) return '';
  try {
    const data = await resp.json();
    return (data && typeof data.reply === 'string') ? data.reply : '';
  } catch (_) {
    return '';
  }
}

async function sendMessage() {
  const input = document.getElementById('chat-input');
  if (!input || chatState.enviando) return;  // no borra lo escrito si aún no llega la respuesta

  const message = input.value.trim();
  if (!message) return;

  input.value = '';
  input.style.height = 'auto';

  await sendChatMessage(message);
}

// ─── Event listeners ──────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  const sendBtn = document.getElementById('chat-send-btn');
  const input   = document.getElementById('chat-input');

  sendBtn?.addEventListener('click', sendMessage);

  input?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  });

  // Auto-resize textarea
  input?.addEventListener('input', () => {
    input.style.height = 'auto';
    input.style.height = Math.min(input.scrollHeight, 100) + 'px';
  });

  // Close on Escape
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || !chatState.isOpen) return;
    const picker = document.getElementById('chat-selector-container');
    if (picker && picker.cerrarMenu && picker.cerrarMenu()) return;
    closeChatWidget();
  });

  iniciarAvisoNube();
  iniciarEnlacePersona();
  iniciarEnlaceEncuesta();
});

// ─── Aviso de la nube (máximo 2 líneas, se puede cerrar) ──────────────
// El cierre se recuerda en esta sesión del navegador (sessionStorage, que
// puede no estar disponible: modo privado o almacenamiento bloqueado). El
// enlace «Aviso de privacidad» del pie lo vuelve a mostrar.
const CLAVE_AVISO_CERRADO = 'p8_aviso_nube_cerrado';

function avisoCerrado() {
  try { return window.sessionStorage.getItem(CLAVE_AVISO_CERRADO) === '1'; } catch (e) { return false; }
}

function recordarAviso(cerrado) {
  try {
    if (cerrado) window.sessionStorage.setItem(CLAVE_AVISO_CERRADO, '1');
    else window.sessionStorage.removeItem(CLAVE_AVISO_CERRADO);
  } catch (e) { /* sin almacenamiento: solo dura mientras la página esté abierta */ }
}

function mostrarAviso(visible) {
  const aviso = document.getElementById('chat-aviso-nube');
  const enlace = document.getElementById('chat-ver-aviso');
  if (!aviso) return;
  aviso.hidden = !visible;
  if (enlace) enlace.hidden = visible;
}

function iniciarAvisoNube() {
  const aviso = document.getElementById('chat-aviso-nube');
  if (!aviso) return;  // con proveedor local o ninguno no hay aviso
  mostrarAviso(!avisoCerrado());
  document.getElementById('chat-aviso-cerrar')?.addEventListener('click', () => {
    recordarAviso(true);
    mostrarAviso(false);
    document.getElementById('chat-input')?.focus();
  });
  document.getElementById('chat-ver-aviso')?.addEventListener('click', () => {
    recordarAviso(false);
    mostrarAviso(true);
  });
}

// ─── «Hablar con una persona» (pie del chat) ──────────────────────────
// Misma acción que el botón «Que una persona me contacte» del chat: envía
// el valor interno y en la burbuja se ve el texto del enlace.
function iniciarEnlacePersona() {
  const enlace = document.getElementById('chat-hablar-persona');
  if (!enlace) return;
  enlace.addEventListener('click', () => {
    const valor = enlace.dataset.valor;
    if (!valor) return;
    try {
      sendChatMessage(valor, enlace.textContent.trim());
    } catch (e) {
      console.warn('No se pudo pedir una persona', e);
    }
  });
}

// ─── Encuesta de satisfacción (N50) ───────────────────────────────────
// Tres preguntas en una tarjeta: calificación 1–10, si recomendaría el
// asistente y un comentario opcional. Una sola por sesión.
const ENC_TITULO = 'Tu opinión nos ayuda';
const ENC_P_CALIFICACION = '¿Cómo calificarías tu experiencia con el asistente?';
const ENC_P_RECOMENDARIA = '¿Recomendarías este asistente a un familiar o amigo?';
const ENC_P_OBSERVACIONES = '¿Algo que quieras contarnos? (opcional)';
const ENC_EXTREMO_MIN = '1 = muy mala';
const ENC_EXTREMO_MAX = '10 = excelente';
const ENC_RECOMENDARIA = [
  { valor: 'si', etiqueta: 'Sí' }, { valor: 'tal_vez', etiqueta: 'Tal vez' }, { valor: 'no', etiqueta: 'No' },
];
const ENC_NOTA = 'Tus respuestas se usan solo para mejorar el servicio.';
const ENC_GRACIAS = '¡Gracias por tu opinión! Nos ayuda a mejorar.';
const ENC_YA_RESPONDIDA = 'Esta conversación ya tiene tu opinión registrada. ¡Gracias!';
const ENC_ERROR = 'No pudimos guardar tu opinión. Intenta de nuevo en unos segundos.';
const ENC_MAX_OBSERVACIONES = 500;

// La encuesta de ESTA sesión (una guardada de otra sesión no cuenta).
function encuestaActual() {
  const enc = chatState.encuesta;
  return (enc && enc.sessionId && enc.sessionId === chatState.sessionId) ? enc : null;
}

function encuestaVisible() {
  const enc = encuestaActual();
  return (enc && (enc.estado === 'pendiente' || enc.estado === 'enviada')) ? enc : null;
}

function encuestaRespondida() {
  const enc = encuestaActual();
  return chatState.encuestaRespondida || !!(enc && enc.estado === 'enviada');
}

function actualizarEnlaceEncuesta() {
  const enlace = document.getElementById('chat-calificar');
  if (enlace) enlace.hidden = encuestaRespondida();
}

// Abre la tarjeta (momento: despues_de_envio | cierre_sin_envio | enlace_del_pie).
function mostrarEncuesta(momento, desdeEnlace) {
  if (!chatState.sessionId || encuestaRespondida()) return;
  const actual = encuestaActual();
  if (actual && actual.estado === 'pendiente') {
    enfocarEncuesta();
    return;
  }
  if (actual && actual.estado === 'descartada' && !desdeEnlace) return;  // «Ahora no»: solo el enlace la reabre
  chatState.encuesta = {
    sessionId: chatState.sessionId, momento, despuesDe: chatState.messages.length, estado: 'pendiente',
    calificacion: null, recomendaria: null, observaciones: '',
  };
  saveSession();
  pintarEncuesta();
  enfocarEncuesta();
}

function enfocarEncuesta() {
  const tarjeta = document.getElementById('chat-encuesta');
  if (!tarjeta) return;
  tarjeta.scrollIntoView({ block: 'start', behavior: 'smooth' });
  const primero = tarjeta.querySelector('.chat-encuesta-nota-btn[tabindex="0"]');
  if (primero && !esCompacto()) primero.focus({ preventScroll: true });
}

function csrfDelWidget() {
  const panel = document.getElementById('chat-panel');
  const token = panel && panel.dataset.csrf;
  if (token) return token;
  const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : '';
}

// Grupo de opciones con comportamiento de radio (flechas para moverse).
function grupoDeRadios(etiquetaId, opciones, seleccion, bloqueada, alElegir) {
  const grupo = document.createElement('div');
  grupo.setAttribute('role', 'radiogroup');
  grupo.setAttribute('aria-labelledby', etiquetaId);
  const botones = opciones.map((op, i) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = op.clase;
    b.textContent = op.texto;
    b.setAttribute('role', 'radio');
    b.setAttribute('aria-label', op.aria || op.texto);
    const elegido = seleccion === op.valor;
    b.setAttribute('aria-checked', elegido ? 'true' : 'false');
    b.tabIndex = (elegido || (seleccion === null && i === 0)) ? 0 : -1;
    if (bloqueada) {
      b.disabled = true;
    } else {
      b.addEventListener('click', () => alElegir(op.valor, i));
      b.addEventListener('keydown', (e) => {
        const paso = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
        if (!paso) return;
        e.preventDefault();
        const j = (i + paso + opciones.length) % opciones.length;
        alElegir(opciones[j].valor, j);
      });
    }
    grupo.appendChild(b);
    return b;
  });
  grupo.marcar = (valor, foco) => {
    botones.forEach((b, i) => {
      const elegido = opciones[i].valor === valor;
      b.setAttribute('aria-checked', elegido ? 'true' : 'false');
      b.tabIndex = elegido ? 0 : -1;
      if (elegido && foco) b.focus();
    });
  };
  return grupo;
}

function pintarEncuesta() {
  const container = getMessagesContainer();
  const enc = encuestaVisible();
  if (!container || !enc) return;
  document.getElementById('chat-encuesta')?.remove();
  document.getElementById('chat-encuesta-gracias')?.remove();
  const bloqueada = enc.estado === 'enviada';

  const tarjeta = document.createElement('section');
  tarjeta.id = 'chat-encuesta';
  tarjeta.className = 'chat-encuesta' + (bloqueada ? ' bloqueada' : '');
  tarjeta.setAttribute('aria-labelledby', 'chat-enc-titulo');

  const titulo = document.createElement('p');
  titulo.id = 'chat-enc-titulo';
  titulo.className = 'chat-encuesta-titulo';
  titulo.textContent = ENC_TITULO;
  tarjeta.appendChild(titulo);

  // a) Calificación de 1 a 10
  const pa = document.createElement('p');
  pa.id = 'chat-enc-p1';
  pa.className = 'chat-encuesta-pregunta';
  pa.textContent = ENC_P_CALIFICACION;
  tarjeta.appendChild(pa);
  const notas = [];
  for (let n = 1; n <= 10; n++) {
    notas.push({ valor: n, texto: String(n), aria: `Calificación ${n} de 10`, clase: 'chat-encuesta-nota-btn' });
  }
  const grupoNotas = grupoDeRadios('chat-enc-p1', notas, enc.calificacion, bloqueada, (valor) => {
    enc.calificacion = valor;
    grupoNotas.marcar(valor, true);
    actualizarEnviar();
    saveSession();
  });
  grupoNotas.className = 'chat-encuesta-notas';
  tarjeta.appendChild(grupoNotas);
  const extremos = document.createElement('div');
  extremos.className = 'chat-encuesta-extremos';
  extremos.setAttribute('aria-hidden', 'true');
  const eMin = document.createElement('span');
  eMin.textContent = ENC_EXTREMO_MIN;
  const eMax = document.createElement('span');
  eMax.textContent = ENC_EXTREMO_MAX;
  extremos.append(eMin, eMax);
  tarjeta.appendChild(extremos);

  // b) ¿Recomendaría?
  const pb = document.createElement('p');
  pb.id = 'chat-enc-p2';
  pb.className = 'chat-encuesta-pregunta';
  pb.textContent = ENC_P_RECOMENDARIA;
  tarjeta.appendChild(pb);
  const recs = ENC_RECOMENDARIA.map(r => ({ valor: r.valor, texto: r.etiqueta, clase: 'chat-encuesta-rec-btn' }));
  const grupoRec = grupoDeRadios('chat-enc-p2', recs, enc.recomendaria, bloqueada, (valor) => {
    enc.recomendaria = valor;
    grupoRec.marcar(valor, true);
    actualizarEnviar();
    saveSession();
  });
  grupoRec.className = 'chat-encuesta-recs';
  tarjeta.appendChild(grupoRec);

  // c) Comentario opcional con contador
  const pc = document.createElement('label');
  pc.htmlFor = 'chat-enc-obs';
  pc.className = 'chat-encuesta-pregunta';
  pc.textContent = ENC_P_OBSERVACIONES;
  tarjeta.appendChild(pc);
  const obs = document.createElement('textarea');
  obs.id = 'chat-enc-obs';
  obs.className = 'chat-encuesta-obs';
  obs.rows = 2;
  obs.maxLength = ENC_MAX_OBSERVACIONES;
  obs.value = enc.observaciones || '';
  obs.setAttribute('aria-describedby', 'chat-enc-contador');
  if (bloqueada) obs.readOnly = true;
  tarjeta.appendChild(obs);
  const contador = document.createElement('p');
  contador.id = 'chat-enc-contador';
  contador.className = 'chat-encuesta-contador';
  const pintarContador = () => { contador.textContent = `${obs.value.length}/${ENC_MAX_OBSERVACIONES}`; };
  pintarContador();
  obs.addEventListener('input', () => {
    pintarContador();
    enc.observaciones = obs.value;
    saveSession();
  });
  if (bloqueada && !obs.value) {
    obs.hidden = true;
    contador.hidden = true;
  }
  tarjeta.appendChild(contador);

  // Estado del envío (errores) y botones
  const estado = document.createElement('p');
  estado.className = 'chat-encuesta-estado';
  estado.setAttribute('role', 'status');
  tarjeta.appendChild(estado);

  let enviar = null;
  function actualizarEnviar() {
    if (enviar) enviar.disabled = !(enc.calificacion && enc.recomendaria);
  }
  if (!bloqueada) {
    const acciones = document.createElement('div');
    acciones.className = 'chat-encuesta-acciones';
    enviar = document.createElement('button');
    enviar.type = 'button';
    enviar.className = 'chat-encuesta-enviar';
    enviar.textContent = 'Enviar';
    enviar.addEventListener('click', () => enviarEncuesta(enc, enviar, estado));
    const ahoraNo = document.createElement('button');
    ahoraNo.type = 'button';
    ahoraNo.className = 'chat-encuesta-ahora-no';
    ahoraNo.textContent = 'Ahora no';
    ahoraNo.addEventListener('click', () => {
      enc.estado = 'descartada';
      saveSession();
      tarjeta.remove();
      document.getElementById('chat-input')?.focus({ preventScroll: true });
    });
    acciones.append(enviar, ahoraNo);
    tarjeta.appendChild(acciones);
    actualizarEnviar();
  }

  const nota = document.createElement('p');
  nota.className = 'chat-encuesta-nota';
  nota.textContent = ENC_NOTA;
  tarjeta.appendChild(nota);

  container.appendChild(tarjeta);
  if (bloqueada) {
    const gracias = addBubble('bot', ENC_GRACIAS);
    if (gracias) gracias.id = 'chat-encuesta-gracias';
  }
  container.scrollTop = container.scrollHeight;
}

async function enviarEncuesta(enc, boton, estado) {
  if (!(enc.calificacion && enc.recomendaria) || boton.disabled) return;
  const panel = document.getElementById('chat-panel');
  const url = (panel && panel.dataset.encuestaUrl) || '/chatbot/api/encuesta/';
  boton.disabled = true;
  estado.textContent = '';
  try {
    const resp = await fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfDelWidget() },
      body: JSON.stringify({
        session_id: chatState.sessionId,
        calificacion: enc.calificacion,
        recomendaria: enc.recomendaria,
        observaciones: (enc.observaciones || '').slice(0, ENC_MAX_OBSERVACIONES),
        momento: enc.momento,
      }),
    });
    if (resp.status === 201 || resp.status === 409) {
      enc.estado = 'enviada';
      chatState.encuestaRespondida = true;
      saveSession();
      pintarEncuesta();
      if (resp.status === 409) {
        const t = document.querySelector('#chat-encuesta .chat-encuesta-estado');
        if (t) t.textContent = ENC_YA_RESPONDIDA;
      }
      actualizarEnlaceEncuesta();
      return;
    }
    let texto = ENC_ERROR;
    if (resp.status === 429) {
      try { texto = (await resp.json()).error || ENC_ERROR; } catch (_) { /* texto por defecto */ }
    }
    estado.textContent = texto;
  } catch (err) {
    estado.textContent = ENC_ERROR;
  }
  boton.disabled = !(enc.calificacion && enc.recomendaria);
}

// «Calificar el asistente» (pie del chat): abre la tarjeta si esta sesión
// todavía no respondió la encuesta.
function iniciarEnlaceEncuesta() {
  const enlace = document.getElementById('chat-calificar');
  if (!enlace) return;
  actualizarEnlaceEncuesta();
  enlace.addEventListener('click', async () => {
    try {
      await asegurarSesion();
      if (!chatState.sessionId) return;
      mostrarEncuesta('enlace_del_pie', true);
    } catch (e) {
      console.warn('No se pudo abrir la encuesta', e);
    }
  });
}
