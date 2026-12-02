# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/models.py
# -----------------------------------------------------------------------------
# ChatSession (una conversación: modo reglas/IA, estado JSON del motor en
# intake_state, puntaje y nivel) y ChatMessage (cada mensaje).
# Campo nuevo -> makemigrations chatbot -> migrate. El ESTADO del motor no
# necesita migración: vive en intake_state (ver router._ESTADO_FIELDS).
# =============================================================================
import uuid
from django.db import models


class ChatSession(models.Model):
    MODE_CHOICES = [('intake', 'Reglas (intake)'), ('ai', 'IA (RAG)')]

    session_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    client_ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True)
    mode = models.CharField(max_length=10, choices=MODE_CHOICES, default='intake')
    intake_state = models.JSONField(default=dict, blank=True)
    # Calificación progresiva de la sesión (ver engine/rules/calificacion.py),
    # también si nunca llega a solicitud. El panel solo cuenta sesiones por nivel.
    puntaje = models.PositiveSmallIntegerField(null=True, blank=True)
    nivel = models.CharField(max_length=15, blank=True, default='', db_index=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Sesión de chat'
        verbose_name_plural = 'Sesiones de chat'

    def __str__(self):
        return f"Sesión {str(self.session_id)[:8]}… — {self.created_at.strftime('%Y-%m-%d %H:%M')}"

    def get_history(self) -> list:
        return [
            {'role': msg.role, 'content': msg.display_content or msg.content}
            for msg in self.messages.all()
        ]


class ChatMessage(models.Model):
    ROLE_CHOICES = [('user', 'Usuario'), ('assistant', 'Asistente')]

    session = models.ForeignKey(ChatSession, on_delete=models.CASCADE, related_name='messages')
    role = models.CharField(max_length=10, choices=ROLE_CHOICES)
    # `content` es lo que de verdad procesa el motor de reglas/IA (para un
    # click de botón del árbol, el `value` interno — ej. "plomeria_electricidad",
    # "__ir_a_rag__"). `display_content` es el texto legible que el usuario
    # vio en su propia burbuja (el `label` del botón); vacío para mensajes
    # escritos a mano, donde ambos coinciden. Sin esto, reconstruir el
    # historial desde el backend (ver ChatStateView / `get_history`) solo
    # tenía el value crudo para mostrar — bug reportado: el historial
    # reconstruido mostraba "plomeria_electricidad" o "__ir_a_rag__"
    # literalmente en vez de la etiqueta legible.
    display_content = models.TextField(blank=True, default='')
    content = models.TextField()
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['timestamp']
        verbose_name = 'Mensaje'
        verbose_name_plural = 'Mensajes'

    def __str__(self):
        return f"[{self.role}] {self.content[:60]}…"
