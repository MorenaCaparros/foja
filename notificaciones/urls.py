from django.urls import path

from . import views

urlpatterns = [
    path("sw.js", views.trabajador, name="trabajador"),
    path("cuenta/avisos/", views.avisos, name="avisos"),
    path("cuenta/avisos/suscribir/", views.suscribir, name="avisos_suscribir"),
    path("cuenta/avisos/quitar/", views.quitar, name="avisos_quitar"),
    path("cuenta/avisos/probar/", views.probar, name="avisos_probar"),
    path("tareas/avisos/", views.tarea_avisos, name="tarea_avisos"),
]
