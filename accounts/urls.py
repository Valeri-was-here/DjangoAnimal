from django.urls import path
from . import views
urlpatterns = [
    path('auth/csrf/', views.csrf, name='csrf'),
    path('auth/register/', views.register, name='register'),
    path('auth/login/', views.sign_in, name='login'),
    path('auth/logout/', views.sign_out, name='logout'),
    path('auth/password-reset/', views.password_reset, name='password-reset'),
    path('auth/password-reset/confirm/', views.password_reset_confirm, name='password-reset-confirm'),
    path('auth/verify-email/', views.verify_email, name='verify-email'),
    path('auth/verify-email/resend/', views.resend_verification, name='resend-verification'),
    path('me/', views.me, name='me'),
    path('me/password/', views.password_change, name='password-change'),
    path('me/email/', views.change_email, name='email-change'),
    path('auth/email-change/confirm/', views.confirm_email_change, name='email-change-confirm'),
    path('me/notification-preferences/', views.preferences, name='notification-preferences'),
]
