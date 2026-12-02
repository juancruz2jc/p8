# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/admin.py
# -----------------------------------------------------------------------------
# Admin de Django para sesiones y mensajes del chat (solo consulta).
# =============================================================================
from django.contrib import admin
from .models import ChatSession, ChatMessage


class ChatMessageInline(admin.TabularInline):
    model = ChatMessage
    extra = 0
    readonly_fields = ['role', 'content', 'timestamp']
    can_delete = False


@admin.register(ChatSession)
class ChatSessionAdmin(admin.ModelAdmin):
    list_display = ['session_id', 'created_at', 'client_ip', 'message_count']
    readonly_fields = ['session_id', 'created_at', 'updated_at', 'client_ip', 'user_agent']
    inlines = [ChatMessageInline]

    def message_count(self, obj):
        return obj.messages.count()
    message_count.short_description = 'Mensajes'
