from django.contrib import admin

from .models import Advisory


@admin.register(Advisory)
class AdvisoryAdmin(admin.ModelAdmin):
    list_display = ("ward", "message_excerpt", "is_active", "created_at")
    list_filter = ("ward", "is_active")
    search_fields = ("message",)
    list_select_related = ("ward", "created_by")
    fields = ("ward", "message", "created_by", "is_active")

    @admin.display(description="Message")
    def message_excerpt(self, obj):
        if len(obj.message) <= 60:
            return obj.message
        return f"{obj.message[:57]}..."
