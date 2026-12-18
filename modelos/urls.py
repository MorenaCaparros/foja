from django.urls import path

from . import views

urlpatterns = [
    path("modelos/", views.lista, name="modelos"),
    path("modelos/nuevo/", views.nuevo, name="modelo_nuevo"),
    path("modelos/<int:pk>/editar/", views.editar, name="modelo_editar"),
    path("modelos/<int:pk>/guardar/", views.guardar, name="modelo_guardar"),
    path("modelos/<int:pk>/borrar/", views.borrar, name="modelo_borrar"),
    path("causas/<int:pk>/desde-modelo/", views.usar, name="modelo_usar"),
]
