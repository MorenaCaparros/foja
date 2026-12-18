from django.urls import path

from . import cobros, views

urlpatterns = [
    path("honorarios/", views.lista, name="honorarios"),
    path("cobros/", cobros.lista, name="cobros"),
    path("honorarios/nuevo/", views.nuevo, name="honorario_nuevo"),
    path("causas/<int:pk>/honorarios/nuevo/", views.nuevo_en_causa, name="honorario_en_causa"),
    path("honorarios/<int:pk>/", views.detalle, name="honorario"),
    path("honorarios/<int:pk>/editar/", views.editar, name="honorario_editar"),
    path("honorarios/<int:pk>/borrar/", views.borrar, name="honorario_borrar"),
    path("honorarios/<int:pk>/pagos/nuevo/", views.pago_nuevo, name="pago_nuevo"),
    path("pagos/<int:pk>/borrar/", views.pago_borrar, name="pago_borrar"),
    path("causas/<int:pk>/gastos/nuevo/", views.gasto_nuevo, name="gasto_nuevo"),
    path("gastos/<int:pk>/editar/", views.gasto_editar, name="gasto_editar"),
    path("gastos/<int:pk>/borrar/", views.gasto_borrar, name="gasto_borrar"),
    path("unidades/", views.valores, name="valores"),
    path("unidades/nuevo/", views.valor_nuevo, name="valor_nuevo"),
    path("unidades/<int:pk>/editar/", views.valor_editar, name="valor_editar"),
    path("unidades/<int:pk>/borrar/", views.valor_borrar, name="valor_borrar"),
]
