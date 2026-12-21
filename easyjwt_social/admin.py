from django.contrib import admin

from .models import SocialAccount


@admin.register(SocialAccount)
class SocialAccountAdmin(admin.ModelAdmin):
    list_display = ("provider", "uid", "user", "creation_date")
    list_filter = ("provider",)
    search_fields = ("uid",)
    raw_id_fields = ("user",)
    list_select_related = ("user",)
