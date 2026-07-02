from django.urls import path
from . import views

urlpatterns = [
    path('', views.ChatView.as_view(), name='chat_full'),
    path('api/mensaje/', views.ChatMessageView.as_view(), name='chat_api'),
    path('api/sesion/nueva/', views.NewSessionView.as_view(), name='new_session'),
]
