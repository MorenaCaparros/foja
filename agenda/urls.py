from django.urls import path

from . import views, views_feriados, views_google

urlpatterns = [
    path("", views.inicio, name="inicio"),
    path("agenda/", views.mes, name="agenda"),
    path("agenda/nuevo/", views.nuevo, name="agendar"),
    path("agenda/causas/", views.elegir_causa, name="agenda_causas"),
    path("causas/<int:pk>/agendar/", views.evento_nuevo, name="evento_nuevo"),
    path("agenda/<int:pk>/editar/", views.evento_editar, name="evento_editar"),
    path("agenda/<int:pk>/marcar/", views.evento_marcar, name="evento_marcar"),
    path("agenda/<int:pk>/borrar/", views.evento_borrar, name="evento_borrar"),
    path("feriados/", views_feriados.lista, name="feriados"),
    path("feriados/importar/", views_feriados.importar, name="feriados_importar"),
    path("feriados/nuevo/", views_feriados.nuevo, name="inhabil_nuevo"),
    path("feriados/<int:pk>/editar/", views_feriados.editar, name="inhabil_editar"),
    path("feriados/<int:pk>/confirmar/", views_feriados.confirmar, name="inhabil_confirmar"),
    path("feriados/confirmar/", views_feriados.confirmar, name="inhabiles_confirmar"),
    path("feriados/<int:pk>/borrar/", views_feriados.borrar, name="inhabil_borrar"),
    path("google/", views_google.estado, name="google"),
    path("google/conectar/", views_google.conectar, name="google_conectar"),
    path("google/volver/", views_google.volver, name="google_volver"),
    path("google/sincronizar/", views_google.sincronizar_ahora, name="google_sincronizar"),
    path("google/opciones/", views_google.opciones, name="google_opciones"),
    path("google/desconectar/", views_google.desconectar, name="google_desconectar"),
    path("agenda/<int:pk>/google/", views_google.revisar, name="google_revisar"),
]
