# =============================================================================
# GUÍA DE MANTENIMIENTO — apps/chatbot/urls.py
# -----------------------------------------------------------------------------
# Rutas del chatbot (/chatbot/...). Si cambias una URL de la API, cámbiala
# también en static/js/chat.js (CHAT_API_URL, CHAT_STATE_URL, NEW_SESSION_URL).
# =============================================================================
from django.urls import path
from . import views, views_encuesta

urlpatterns = [
    path('', views.ChatView.as_view(), name='chat_full'),
    path('api/mensaje/', views.ChatMessageView.as_view(), name='chat_api'),
    path('api/estado/', views.ChatStateView.as_view(), name='chat_state'),
    path('api/sesion/nueva/', views.NewSessionView.as_view(), name='new_session'),
    # N50: encuesta de satisfacción (con CSRF, ver views_encuesta.py)
    path('api/encuesta/', views_encuesta.EncuestaView.as_view(), name='chat_encuesta'),
]
