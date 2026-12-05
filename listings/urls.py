from django.urls import path
from . import views
urlpatterns = [
    path('catalog/', views.catalog, name='catalog'),
    path('home/', views.home, name='home-data'),
    path('listings/', views.public_list, name='listing-list'),
    path('listings/facets/', views.facets, name='listing-facets'),
    path('listings/<int:pk>/', views.public_detail, name='listing-detail'),
    path('upcoming-litters/', views.upcoming_litters, name='upcoming-litters'),
    path('me/listings/', views.own_list, name='own-listings'),
    path('me/listings/<int:pk>/', views.own_detail, name='own-listing'),
    path('me/listings/<int:pk>/submit/', views.submit, name='submit-listing'),
    path('me/listings/<int:pk>/availability/', views.availability, name='listing-availability'),
    path('me/listings/<int:pk>/health-records/<int:item_id>/', views.health, name='listing-health-item'),
    path('me/listings/<int:pk>/<str:kind>/<int:item_id>/', views.media_item, name='listing-media-item'),
    path('me/listings/<int:pk>/health-records/', views.health, name='listing-health'),
    path('me/listings/<int:pk>/<str:kind>/', views.upload, name='listing-upload'),
    path('listing-photos/<int:pk>/', views.photo, name='listing-photo'),
    path('animal-documents/<int:pk>/', views.document, name='animal-document'),
    path('me/breeding/<str:kind>/', views.breeding_records, name='breeding-records'),
    path('me/breeding/<str:kind>/<int:pk>/', views.breeding_records, name='breeding-record'),
]
