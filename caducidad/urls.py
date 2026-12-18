from django.urls import path

from . import views

urlpatterns = [
    path("caducidad/", views.lista, name="caducidad"),
    path("caducidad/<int:pk>/", views.detalle, name="control"),
    path("causas/<int:pk>/caducidad/", views.nuevo, name="control_nuevo"),
    path("caducidad/<int:pk>/editar/", views.editar, name="control_editar"),
    path("caducidad/<int:pk>/acto/", views.registrar_acto, name="control_acto"),
    path("caducidad/<int:pk>/borrar/", views.borrar, name="control_borrar"),
    path("caducidad/<int:pk>/suspension/", views.suspension_nueva, name="suspension_nueva"),
    path("suspensiones/<int:pk>/editar/", views.suspension_editar, name="suspension_editar"),
    path("suspensiones/<int:pk>/borrar/", views.suspension_borrar, name="suspension_borrar"),
    path("reglas/", views.reglas, name="reglas"),
    path("reglas/nueva/", views.regla_nueva, name="regla_nueva"),
    path("reglas/<int:pk>/editar/", views.regla_editar, name="regla_editar"),
    path("reglas/<int:pk>/validar/", views.regla_validar, name="regla_validar"),
    path("reglas/validar/", views.regla_validar, name="reglas_validar"),
    path("reglas/<int:pk>/borrar/", views.regla_borrar, name="regla_borrar"),
]
