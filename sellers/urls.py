from django.urls import path
from . import views
urlpatterns = [
    path('sellers/', views.seller_list, name='seller-list'),
    path('sellers/<int:pk>/', views.seller_detail, name='seller-detail'),
    path('me/seller/', views.own_seller, name='own-seller'),
    path('me/seller/documents/', views.upload_document, name='seller-document-upload'),
    path('seller-documents/<int:pk>/', views.download_document, name='seller-document-download'),
]
