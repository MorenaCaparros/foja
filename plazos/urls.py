from django.urls import path

from . import views

urlpatterns = [
    path("plazos/", views.calculadora, name="plazos"),
    path("plazos/frecuentes/", views.frecuentes, name="plazos_frecuentes"),
    path("plazos/frecuentes/nuevo/", views.nuevo, name="plazo_nuevo"),
    path("plazos/frecuentes/<int:pk>/editar/", views.editar, name="plazo_editar"),
    path("plazos/frecuentes/<int:pk>/validar/", views.validar, name="plazo_validar"),
    path("plazos/frecuentes/validar/", views.validar, name="plazos_validar"),
    path("plazos/frecuentes/<int:pk>/borrar/", views.borrar, name="plazo_borrar"),
]
