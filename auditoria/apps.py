from django.apps import AppConfig


class AuditoriaConfig(AppConfig):
    name = "auditoria"
    verbose_name = "Registro de cambios"

    def ready(self):
        from . import registro

        registro.conectar()
