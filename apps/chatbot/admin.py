# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/admin.py
# -----------------------------------------------------------------------------
# Admin de Django para sesiones y mensajes del chat (solo consulta).
# =============================================================================
from django.contrib import admin
from .models import (AlertaConversacion, ChatMessage, ChatSession, ConsumoNubeDia, EncuestaSatisfaccion, EventoAlerta,
                     SugerenciaSemanal)


class ChatMessageInline(admin.TabularInline):
    model = ChatMessage
    extra = 0
    readonly_fields = ['role', 'content', 'timestamp', 'origen', 'duracion_ms', 'motivo_descarte', 'llamadas_modelo', 'eventos']
    can_delete = False


@admin.register(ChatSession)
class ChatSessionAdmin(admin.ModelAdmin):
    list_display = ['session_id', 'created_at', 'ultimo_paso', 'resultado', 'client_ip', 'message_count']
    readonly_fields = ['session_id', 'created_at', 'updated_at', 'client_ip', 'user_agent', 'ultimo_paso', 'resultado']
    inlines = [ChatMessageInline]

    def message_count(self, obj):
        return obj.messages.count()
    message_count.short_description = 'Mensajes'


@admin.register(ConsumoNubeDia)
class ConsumoNubeDiaAdmin(admin.ModelAdmin):
    """Consumo diario de la nube por modelo (solo lectura: lo escribe el chat)."""
    list_display = ['fecha', 'modelo', 'llamadas', 'tokens_contados', 'tokens_entrada', 'tokens_cache',
                    'tokens_salida', 'agotado', 'aviso_80']
    list_filter = ['modelo', 'agotado']
    date_hierarchy = 'fecha'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class EventoAlertaInline(admin.TabularInline):
    model = EventoAlerta
    extra = 0
    can_delete = False
    fields = ['fecha', 'tipo', 'usuario', 'detalle']
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(AlertaConversacion)
class AlertaConversacionAdmin(admin.ModelAdmin):
    """Alertas de conversación (se gestionan en el panel: /admin-p8/alertas/)."""
    list_display = ['pk', 'tipo', 'subtipo', 'nivel', 'estado', 'creada', 'sesion']
    list_filter = ['tipo', 'subtipo', 'nivel', 'estado']
    readonly_fields = ['sesion', 'tipo', 'subtipo', 'motivo', 'nivel', 'peso_nivel', 'creada', 'actualizada',
                       'atendida_por', 'atendida_en', 'notas', 'estado']
    inlines = [EventoAlertaInline]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SugerenciaSemanal)
class SugerenciaSemanalAdmin(admin.ModelAdmin):
    """Sugerencias del tablero de gestión (se gestionan en /admin-p8/tablero/)."""
    list_display = ['semana', 'regla', 'prioridad', 'estado', 'usuario', 'atendida_en']
    list_filter = ['regla', 'prioridad', 'estado']
    readonly_fields = ['semana', 'regla', 'prioridad', 'evidencia', 'texto', 'creada', 'actualizada']


@admin.register(EncuestaSatisfaccion)
class EncuestaSatisfaccionAdmin(admin.ModelAdmin):
    """N50: encuestas de satisfacción (solo lectura: las responde el cliente)."""
    list_display = ('fecha', 'calificacion', 'recomendaria', 'momento', 'mensajes_cliente', 'sesion')
    list_filter = ('recomendaria', 'momento', 'calificacion')
    readonly_fields = ('sesion', 'solicitud', 'calificacion', 'recomendaria', 'observaciones', 'momento',
                       'mensajes_cliente', 'fecha')

    def has_add_permission(self, request):
        return False
