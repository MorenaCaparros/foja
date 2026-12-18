from django.urls import path

from . import views

urlpatterns = [
    path("personas/", views.lista, name="personas"),
    path("personas/elegir/", views.elegir, name="persona_elegir"),
    path("personas/nueva/", views.nueva, name="persona_nueva"),
    path("personas/<int:pk>/", views.ficha, name="persona"),
    path("personas/<int:pk>/editar/", views.editar, name="persona_editar"),
    path("personas/<int:pk>/archivos/subir/", views.archivo_subir, name="persona_archivo_subir"),
    path("personas/archivos/<int:pk>/", views.archivo_descargar, name="persona_archivo"),
    path("personas/archivos/<int:pk>/borrar/", views.archivo_borrar, name="persona_archivo_borrar"),
]
