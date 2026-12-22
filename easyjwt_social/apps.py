from django.apps import AppConfig


class EasyJWTSocialConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "easyjwt_social"

    def ready(self):
        from . import checks  # noqa: F401  (registers the system checks)
