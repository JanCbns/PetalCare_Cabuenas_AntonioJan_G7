
from django import forms
from django.db import transaction
from django.utils import timezone
from datetime import timedelta
from django.core.exceptions import ValidationError

from .models import CareSchedule, CareTask, CareType

DT_FORMAT = "%Y-%m-%dT%H:%M"


class ScheduleForm(forms.ModelForm):
    start_datetime = forms.DateTimeField(
        label="Start date and time",
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format=DT_FORMAT),
        input_formats=[DT_FORMAT, "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"],
        error_messages={
            "required": "Start date and time is required.",
            "invalid": "Enter a valid date and time."
        }
    )

    repeat_interval_days = forms.IntegerField(
        label="Repeat every (days)",
        required=False,
        min_value=1,
        max_value=365,
        help_text="Leave blank for a one-time task.",
        error_messages={
            "min_value": "Repeat interval must be at least 1 day.",
            "max_value": "Repeat interval cannot be more than 365 days."
        }
    )

    def clean_start_datetime(self):
        start = self.cleaned_data["start_datetime"]
        now = timezone.now()

        if start < now - timedelta(days=365):
            raise ValidationError(
                "Start date cannot be more than 365 days in the past."
            )

        if start > now + timedelta(days=730):
            raise ValidationError(
                "Start date cannot be more than 730 days in the future."
            )

        return start

    class Meta:
        model = CareSchedule
        fields = ("care_type", "start_datetime", "repeat_interval_days")

    def __init__(self, *args, plant, **kwargs):
        super().__init__(*args, **kwargs)
        self.plant = plant

        if self.instance.pk:
            del self.fields["care_type"]
        else:
            used = plant.schedules.values_list("care_type_id", flat=True)
            self.fields["care_type"].queryset = (
                CareType.objects.filter(is_active=True).exclude(pk__in=used)
            )
            self.fields["care_type"].empty_label = "Select a care type"
            self.fields["care_type"].error_messages["required"] = (
                "Please choose a care type."
            )

    def save(self, commit=True):
        schedule = super().save(commit=False)
        schedule.plant = self.plant

        with transaction.atomic():
            schedule.save()
            pending = schedule.tasks.filter(
                status=CareTask.Status.PENDING
            ).first()

            if pending is None:
                CareTask.objects.create(
                    schedule=schedule,
                    due_datetime=schedule.start_datetime
                )
            elif pending.due_datetime != schedule.start_datetime:
                pending.due_datetime = schedule.start_datetime
                pending.save()

        return schedule
