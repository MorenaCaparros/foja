from django.urls import path

from . import views, views_cuentas, views_google

urlpatterns = [
    path("estudio/<int:pk>/elegir/", views.elegir, name="elegir_estudio"),
    path("estudio/nuevo/", views.nuevo, name="nuevo_estudio"),
    path("estudio/personas/", views.personas, name="personas_estudio"),
    path("estudio/ejemplo/", views.ejemplo, name="datos_ejemplo"),
    path("registro/", views_cuentas.registro, name="registro"),
    path("registro/confirmar/<str:codigo>/", views_cuentas.confirmar_registro, name="confirmar_registro"),
    path("invitacion/<str:codigo>/", views_cuentas.invitacion, name="invitacion"),
    path("ingresar/google/", views_google.empezar, name="google_ingreso"),
    path("ingresar/google/volver/", views_google.volver, name="google_ingreso_volver"),
    path("ingresar/google/cuenta-nueva/", views_google.cuenta_nueva, name="google_cuenta_nueva"),
    path("cuenta/google/desvincular/", views_google.desvincular, name="google_desvincular"),
]
