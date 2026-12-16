from django.contrib import admin
from django.urls import path

# Django serves only the admin panel. The public API lives in FastAPI (api/main.py).
urlpatterns = [path("admin/", admin.site.urls)]
