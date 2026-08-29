/* p8 Construcción — Chat Widget JS */

const CHAT_API_URL = '/chatbot/api/mensaje/';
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

// ─── Widget open/close ────────────────────────────────────────────────
function openChatWidget() {
  const panel = document.getElementById('chat-panel');
  if (!panel) return;

  panel.classList.remove('hidden');
  panel.setAttribute('aria-hidden', 'false');
  chatState.isOpen = true;

  if (!chatState.initialized) {
    restoreSession();
    renderHistory();
    chatState.initialized = true;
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
async function sendMessage() {
  const input = document.getElementById('chat-input');
  const sendBtn = document.getElementById('chat-send-btn');
  if (!input || !sendBtn) return;

  const message = input.value.trim();
  if (!message) return;

  // Add user bubble
  addBubble('user', message);
  chatState.messages.push({ role: 'user', content: message });
  input.value = '';
  input.style.height = 'auto';

  // Disable input while waiting
  input.disabled = true;
  sendBtn.disabled = true;

  const typingEl = showTyping();

  try {
    const controller = new AbortController();
    // 3-minute timeout — the first request may need to warm up the model
    const timeoutId = setTimeout(() => controller.abort(), 180000);

    const resp = await fetch(CHAT_API_URL, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message,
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
