from django.apps import AppConfig


class EstudiosConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "estudios"
    verbose_name = "estudios"

    def ready(self):
        from . import senales  # noqa: F401
