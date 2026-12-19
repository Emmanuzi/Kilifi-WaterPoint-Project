from django.contrib import admin

from .models import Report


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = (
        "reference",
        "water_point",
        "category",
        "status",
        "created_at",
    )
    list_filter = ("status", "category")
    search_fields = ("reference",)
    list_select_related = ("water_point",)
    readonly_fields = ("reference", "status", "rejection_reason")
    fields = (
        "reference",
        "water_point",
        "category",
        "description",
        "photo",
        "reporter_phone",
        "status",
        "rejection_reason",
    )

    def has_add_permission(self, request):
        # Reports are created by the public submission service, not in admin.
        return False

    def has_delete_permission(self, request, obj=None):
        # Preserve report status history and water point relationships.
        return False
