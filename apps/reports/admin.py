from django.contrib import admin

from .models import Assignment, Report, ReportUpdate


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


class ReadOnlyHistoryAdmin(admin.ModelAdmin):
    """Expose append-only workflow history without mutating controls."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ReportUpdate)
class ReportUpdateAdmin(ReadOnlyHistoryAdmin):
    list_display = (
        "report",
        "from_status",
        "to_status",
        "changed_by",
        "created_at",
    )
    list_filter = ("to_status",)
    search_fields = ("report__reference",)
    list_select_related = ("report", "changed_by")
    readonly_fields = (
        "report",
        "from_status",
        "to_status",
        "changed_by",
        "note",
        "created_at",
    )


@admin.register(Assignment)
class AssignmentAdmin(ReadOnlyHistoryAdmin):
    list_display = ("report", "technician", "assigned_by", "assigned_at")
    list_filter = ("technician", "assigned_by")
    search_fields = ("report__reference", "technician__username")
    list_select_related = ("report", "technician", "assigned_by")
    readonly_fields = ("report", "technician", "assigned_by", "assigned_at")
