from datetime import timedelta

from django.conf import settings
from django.db import models, transaction
from django.db.models import Q
from django.utils import timezone

MAX_MISSED_BACKFILL = 60


class CareType(models.Model):
    name = models.CharField(max_length=50, unique=True)
    description = models.CharField(max_length=200, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class CareSchedule(models.Model):
    plant = models.ForeignKey("plants.Plant", on_delete=models.CASCADE,
                              related_name="schedules")
    care_type = models.ForeignKey(CareType, on_delete=models.PROTECT,
                                  related_name="schedules")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="care_schedules")
    start_datetime = models.DateTimeField()
    repeat_interval_days = models.PositiveSmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["plant__name", "care_type__name"]
        constraints = [
            models.UniqueConstraint(fields=["plant", "care_type"],
                                    name="one_schedule_per_care_type_per_plant"),
            models.CheckConstraint(
                condition=Q(repeat_interval_days__isnull=True)
                | Q(repeat_interval_days__gte=1, repeat_interval_days__lte=365),
                name="repeat_interval_between_1_and_365"),
        ]

    def __str__(self):
        return f"{self.care_type} – {self.plant}"

    @property
    def is_recurring(self):
        return bool(self.repeat_interval_days)

    def save(self, *args, **kwargs):
        self.user_id = self.plant.owner_id
        super().save(*args, **kwargs)


class CareTask(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        DONE = "DONE", "Done"
        SKIPPED = "SKIPPED", "Skipped"
        MISSED = "MISSED", "Missed"

    schedule = models.ForeignKey(CareSchedule, on_delete=models.CASCADE,
                                 related_name="tasks")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="care_tasks")
    due_datetime = models.DateTimeField()
    status = models.CharField(max_length=10, choices=Status.choices,
                              default=Status.PENDING)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["due_datetime"]
        indexes = [models.Index(fields=["user", "status", "due_datetime"])]
        constraints = [
            models.UniqueConstraint(fields=["schedule"],
                                    condition=Q(status="PENDING"),
                                    name="one_pending_task_per_schedule"),
            models.CheckConstraint(
                condition=(Q(status__in=["PENDING", "MISSED"], completed_at__isnull=True)
                           | Q(status__in=["DONE", "SKIPPED"], completed_at__isnull=False)),
                name="task_completed_at_matches_status"),
        ]

    def __str__(self):
        return f"{self.schedule} due {self.due_datetime:%Y-%m-%d %H:%M}"

    def save(self, *args, **kwargs):
        self.user_id = self.schedule.user_id
        super().save(*args, **kwargs)

    @property
    def is_pending(self):
        return self.status == self.Status.PENDING

    @property
    def is_overdue(self):
        return self.is_pending and self.due_datetime < timezone.now()

    @property
    def is_due_today(self):
        return (self.is_pending and not self.is_overdue
                and timezone.localtime(self.due_datetime).date() == timezone.localdate())

    @property
    def finished_on_time(self):
        return (self.status == self.Status.DONE and self.completed_at is not None
                and self.completed_at <= self.due_datetime)

    def resolve(self, status):
        if status not in (self.Status.DONE, self.Status.SKIPPED):
            raise ValueError("Status must be DONE or SKIPPED.")
        with transaction.atomic():
            task = (CareTask.objects.select_for_update()
                    .select_related("schedule").get(pk=self.pk))
            if not task.is_pending:
                raise ValueError("This task has already been recorded.")
            now = timezone.now()
            task.status = status
            task.completed_at = now
            task.save()
            self.status, self.completed_at = task.status, task.completed_at
            interval = task.schedule.repeat_interval_days
            if not interval:
                return None
            step = timedelta(days=interval)
            next_due = task.due_datetime + step
            if next_due <= now:
                missed = (now - next_due) // step + 1
                if missed > MAX_MISSED_BACKFILL:
                    next_due += step * (missed - MAX_MISSED_BACKFILL)
                    missed = MAX_MISSED_BACKFILL
                for _ in range(missed):
                    CareTask.objects.create(schedule=task.schedule, due_datetime=next_due,
                                            status=self.Status.MISSED)
                    next_due += step
            return CareTask.objects.create(schedule=task.schedule, due_datetime=next_due)

    def reopen(self):
        with transaction.atomic():
            task = (CareTask.objects.select_for_update()
                    .select_related("schedule").get(pk=self.pk))
            if task.status not in (self.Status.DONE, self.Status.SKIPPED):
                raise ValueError("Only a recorded task can be undone.")
            latest = (CareTask.objects
                      .filter(schedule=task.schedule,
                              status__in=[self.Status.DONE, self.Status.SKIPPED])
                      .order_by("-completed_at", "-due_datetime", "-pk").first())
            if latest.pk != task.pk:
                raise ValueError("Only the most recently recorded task of a schedule can be undone.")
            CareTask.objects.filter(
                schedule=task.schedule, due_datetime__gt=task.due_datetime,
                status__in=[self.Status.PENDING, self.Status.MISSED]).delete()
            task.status = self.Status.PENDING
            task.completed_at = None
            task.save()
            self.status, self.completed_at = task.status, task.completed_at
