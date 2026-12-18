from django.urls import path

from . import views

urlpatterns = [
    path("consultas/", views.lista, name="consultas"),
    path("consultas/numeros/", views.numeros, name="consultas_numeros"),
    path("consultas/nueva/", views.nueva, name="consulta_nueva"),
    path("consultas/<int:pk>/", views.detalle, name="consulta"),
    path("consultas/<int:pk>/editar/", views.editar, name="consulta_editar"),
    path("consultas/<int:pk>/borrar/", views.borrar, name="consulta_borrar"),
    path("consultas/<int:pk>/causa/", views.convertir, name="consulta_convertir"),
    path("consultas/<int:pk>/contactada/", views.contactada, name="consulta_contactada"),
]
