from django.urls import path

from . import views

urlpatterns = [
    path("ingresar/", views.Ingresar.as_view(), name="login"),
    path("primer-ingreso/", views.primer_ingreso, name="primer_ingreso"),
    path("esta-pc/", views.esta_pc, name="esta_pc"),
    path("esta-pc/backup/", views.backup_ahora, name="backup_ahora"),
    path("esta-pc/exportar/", views.exportar_todo, name="exportar_todo"),
    path("esta-pc/https/", views.cambiar_https, name="cambiar_https"),
    path("esta-pc/certificado/", views.bajar_certificado, name="bajar_certificado"),
]
