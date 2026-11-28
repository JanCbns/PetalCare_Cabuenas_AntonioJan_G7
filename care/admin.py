from django.contrib import admin
from .models import CareSchedule, CareTask, CareType


@admin.register(CareType)
class CareTypeAdmin(admin.ModelAdmin):
    list_display = ["name", "description", "is_active"]
    list_filter = ["is_active"]
    search_fields = ["name"]


@admin.register(CareSchedule)
class CareScheduleAdmin(admin.ModelAdmin):
    list_display = ["plant", "care_type", "user", "start_datetime", "repeat_interval_days"]
    list_filter = ["care_type"]
    search_fields = ["plant__name", "user__username"]


@admin.register(CareTask)
class CareTaskAdmin(admin.ModelAdmin):
    list_display = ["schedule", "user", "due_datetime", "status", "completed_at"]
    list_filter = ["status", "schedule__care_type"]
    search_fields = ["schedule__plant__name", "user__username"]
