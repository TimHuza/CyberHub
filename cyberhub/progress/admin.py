from django.contrib import admin

from progress.models import ActivityEvent


@admin.register(ActivityEvent)
class ActivityEventAdmin(admin.ModelAdmin):
    """Read-only: the activity log is history and shouldn't be edited by hand."""

    list_display = ["kind", "source", "user", "occurred_at"]
    list_filter = ["kind", "source"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
