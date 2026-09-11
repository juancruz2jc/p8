/* p8 Construcción — Chat Widget JS */

const CHAT_API_URL = '/chatbot/api/mensaje/';
const CHAT_STATE_URL = '/chatbot/api/estado/';
const NEW_SESSION_URL = '/chatbot/api/sesion/nueva/';
const STILL_PROCESSING_MESSAGE = 'Tu último mensaje puede seguir en proceso — si no ves la respuesta, dale unos segundos y vuelve a abrir el chat.';
const AI_HANDOFF_MESSAGE = 'Te voy a conectar con nuestro asistente de IA para ayudarte mejor con eso 🤖';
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
};

// ─── Restore session from sessionStorage ─────────────────────────────
function restoreSession() {
  try {
    const saved = sessionStorage.getItem('p8_chat_state');
    if (saved) {
      const parsed = JSON.parse(saved);
      chatState.sessionId = parsed.sessionId || null;
      chatState.mode      = parsed.mode      || 'intake';
      chatState.messages  = parsed.messages  || [];
    }
  } catch (_) { /* ignore */ }
}

function saveSession() {
  try {
    sessionStorage.setItem('p8_chat_state', JSON.stringify({
      sessionId: chatState.sessionId,
      mode:      chatState.mode,
      messages:  chatState.messages,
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

  if (chatState.messages.length === 0) {
    const welcomeMessage = container.dataset.welcomeMessage || FALLBACK_WELCOME_MESSAGE;
    addBubble('bot', welcomeMessage);
  } else {
    chatState.messages.forEach(m => addBubble(m.role, m.content));
  }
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
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();

    if (!data.session_id) {
      // El backend no reconoce esta sesión (expiró, se borró, etc.):
      // arrancar de cero en vez de quedar atado a un sessionId muerto.
      chatState.sessionId = null;
      chatState.mode = 'intake';
      chatState.messages = [];
      renderHistory();
      saveSession();
      return;
    }

    chatState.mode = data.mode || 'intake';
    chatState.messages = data.history || [];
    renderHistory();

    const ultimoMensaje = chatState.messages[chatState.messages.length - 1];
    if (ultimoMensaje && ultimoMensaje.role === 'user') {
      addBubble('system', STILL_PROCESSING_MESSAGE);
    } else {
      renderOptions(data.options);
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

// ─── Widget open/close ────────────────────────────────────────────────
function openChatWidget() {
  const panel = document.getElementById('chat-panel');
  if (!panel) return;

  panel.classList.remove('hidden');
  panel.setAttribute('aria-hidden', 'false');
  chatState.isOpen = true;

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

  const input = document.getElementById('chat-input');
  if (input) setTimeout(() => input.focus(), 300);
}

function closeChatWidget() {
  const panel = document.getElementById('chat-panel');
  if (!panel) return;
  panel.classList.add('hidden');
  panel.setAttribute('aria-hidden', 'true');
  chatState.isOpen = false;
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
  if (!input || !sendBtn) return;

  const shown = (displayText !== undefined && displayText !== null) ? displayText : message;

  // Cualquier menú visible queda obsoleto en cuanto el usuario responde,
  // sea con un botón o escribiendo texto libre por encima.
  clearOptionButtons();

  addBubble('user', shown);
  chatState.messages.push({ role: 'user', content: shown });

  // El campo de texto NUNCA se bloquea por haber botones visibles; solo se
  // deshabilita brevemente mientras espera la respuesta del turno actual,
  // igual que ya pasaba antes de este cambio.
  input.disabled = true;
  sendBtn.disabled = true;

  showTyping();

  try {
    const controller = new AbortController();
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

    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();

    chatState.sessionId = data.session_id;

    const justEscalated = data.mode === 'ai' && chatState.mode !== 'ai';
    if (justEscalated) {
      addBubble('system', AI_HANDOFF_MESSAGE);
      chatState.messages.push({ role: 'system', content: AI_HANDOFF_MESSAGE });
    }
    chatState.mode = data.mode || chatState.mode;

    addBubble('bot', data.reply);
    chatState.messages.push({ role: 'assistant', content: data.reply });
    saveSession();

    // Paso 2 del rediseño: si el backend acompañó la respuesta con
    // `options`, se renderizan como botones debajo del último mensaje.
    // No se persisten en sessionStorage: son un affordance del turno
    // actual, no parte del historial de la conversación.
    renderOptions(data.options);

  } catch (err) {
    removeTyping();
    const msg = err.name === 'AbortError'
      ? 'La respuesta tardó demasiado. El asistente está iniciando, intenta de nuevo en unos segundos.'
      : 'Lo siento, el asistente no está disponible en este momento. Contáctanos por WhatsApp.';
    addBubble('bot', msg);
  } finally {
    input.disabled = false;
    sendBtn.disabled = false;
    input.focus();
  }
}

async function sendMessage() {
  const input = document.getElementById('chat-input');
  if (!input) return;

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
    if (e.key === 'Escape' && chatState.isOpen) closeChatWidget();
  });
});
