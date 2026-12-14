from django.apps import AppConfig
from django.db.models.signals import post_migrate


class QuizConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "quiz"

    def ready(self):
        from . import signals  # noqa: F401  (delete par files hatane wale signals)
        from .access import create_missing_schools
        post_migrate.connect(create_missing_schools, sender=self,
                             dispatch_uid="quiz_create_missing_schools")
