from django.urls import path

from . import views

urlpatterns = [
    path("liquidacion/", views.calcular, name="liquidacion"),
]
