from django.urls import path
from . import views
urlpatterns = [
    path('conversations/', views.conversations, name='conversations'),
    path('conversations/<int:pk>/', views.detail, name='conversation'),
    path('conversations/<int:pk>/messages/', views.messages, name='conversation-messages'),
    path('conversations/<int:pk>/read/', views.read, name='conversation-read'),
    path('conversations/<int:pk>/phone-consent/', views.phone_consent, name='phone-consent'),
]
