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

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Sesión de chat'
        verbose_name_plural = 'Sesiones de chat'

    def __str__(self):
        return f"Sesión {str(self.session_id)[:8]}… — {self.created_at.strftime('%Y-%m-%d %H:%M')}"

    def get_history(self) -> list:
        return [
            {'role': msg.role, 'content': msg.content}
            for msg in self.messages.all()
        ]


class ChatMessage(models.Model):
    ROLE_CHOICES = [('user', 'Usuario'), ('assistant', 'Asistente')]

    session = models.ForeignKey(ChatSession, on_delete=models.CASCADE, related_name='messages')
    role = models.CharField(max_length=10, choices=ROLE_CHOICES)
    content = models.TextField()
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['timestamp']
        verbose_name = 'Mensaje'
        verbose_name_plural = 'Mensajes'

    def __str__(self):
        return f"[{self.role}] {self.content[:60]}…"
