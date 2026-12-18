from django.urls import path

from . import views

urlpatterns = [
    path("cambios/", views.cambios, name="cambios"),
]
