from django.urls import path
from . import views
urlpatterns = [
    path('me/favorites/', views.favorites, name='favorites'),
    path('me/favorites/<int:pk>/', views.favorite, name='favorite'),
    path('me/follows/', views.follows, name='follows'),
    path('me/follows/<int:pk>/', views.follow, name='follow'),
    path('me/searches/', views.searches, name='saved-searches'),
    path('me/searches/<int:pk>/', views.search_item, name='saved-search'),
    path('me/recent-views/', views.recent, name='recent-views'),
    path('me/notifications/', views.notifications, name='notifications'),
    path('me/notifications/<int:pk>/read/', views.mark_notification, name='notification-read'),
    path('me/counts/', views.counts, name='account-counts'),
    path('sellers/<int:pk>/reviews/', views.reviews, name='seller-reviews'),
    path('listings/<int:pk>/reports/', views.report, name='listing-report'),
]
