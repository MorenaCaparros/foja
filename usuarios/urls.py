from django.urls import path

from . import views

urlpatterns = [
    path("ingresar/codigo/", views.codigo, name="segundo_paso"),
    path("cuenta/", views.cuenta, name="cuenta"),
]
