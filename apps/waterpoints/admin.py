from django.contrib import admin

from .models import Ward, WaterPoint


@admin.register(Ward)
class WardAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)


@admin.register(WaterPoint)
class WaterPointAdmin(admin.ModelAdmin):
    list_display = ("name", "ward", "status", "is_active")
    list_filter = ("ward", "status", "is_active")
    search_fields = ("name",)
    list_select_related = ("ward",)
    readonly_fields = ("status",)
    fields = (
        "name",
        "ward",
        "latitude",
        "longitude",
        "status",
        "is_active",
        "photo",
    )
