from django.urls import path

from . import views

urlpatterns = [
    path("estudio/drive/", views.estado, name="drive"),
    path("estudio/drive/conectar/", views.conectar, name="drive_conectar"),
    path("estudio/drive/revisar/", views.revisar, name="drive_revisar"),
    path("estudio/drive/ejemplo/", views.ejemplo, name="drive_ejemplo"),
    path("estudio/drive/desconectar/", views.desconectar, name="drive_desconectar"),
]
