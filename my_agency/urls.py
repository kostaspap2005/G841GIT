from django.contrib import admin
from django.urls import path, include
from django.views.generic.base import RedirectView

urlpatterns = [
    # Αυτό κάνει το αυτόματο Redirect στην αρχική
    path('', RedirectView.as_view(url='/admin/', permanent=True)),
    
    path('admin/', admin.site.urls),
]