from django.contrib import admin
from django.urls import include, path
urlpatterns = [path('admin/', admin.site.urls), path('api/v1/', include('accounts.urls')), path('api/v1/', include('sellers.urls'))]
urlpatterns += [path('api/v1/', include('listings.urls'))]
urlpatterns += [path('api/v1/', include('engagement.urls')), path('api/v1/', include('messaging.urls'))]
