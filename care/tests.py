from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import CustomUser
from plants.models import Plant
from .models import CareSchedule, CareTask, CareType

PW = "Str0ng-pass!"


def make_user(username, role=CustomUser.Role.PLANT_OWNER):
    return CustomUser.objects.create_user(
        username=username, email=f"{username}@example.com", password=PW, role=role)


def fmt(dt):
    return timezone.localtime(dt).strftime("%Y-%m-%dT%H:%M")


class CareBase(TestCase):
    def setUp(self):
        self.alice = make_user("alice")
        self.bob = make_user("bob")
        self.plant = Plant.objects.create(owner=self.alice, name="Monstera")
        self.water = CareType.objects.get(name="Watering")
        self.fert = CareType.objects.get(name="Fertilizing")
        self.client.login(username="alice", password=PW)

    def add_schedule(self, care_type=None, days=None, start=None):
        start = start or timezone.now() + timedelta(days=1)
        return self.client.post(
            reverse("schedule_add", args=[self.plant.pk]),
            {"care_type": (care_type or self.water).pk,
             "start_datetime": fmt(start),
             "repeat_interval_days": days if days is not None else ""})


class ScheduleTests(CareBase):
    def test_care_types_are_seeded(self):
        self.assertEqual(set(CareType.objects.values_list("name", flat=True)),
                         {"Watering", "Fertilizing", "Repotting"})

    def test_create_schedule_creates_first_task_and_links_user(self):
        r = self.add_schedule(days=3)
        self.assertRedirects(r, reverse("plant_detail", args=[self.plant.pk]))
        s = CareSchedule.objects.get()
        self.assertEqual(s.user, self.alice)
        t = s.tasks.get()
        self.assertEqual((t.status, t.user), ("PENDING", self.alice))
        self.assertEqual(t.due_datetime.replace(second=0, microsecond=0),
                         s.start_datetime.replace(second=0, microsecond=0))

    def test_one_schedule_per_care_type_per_plant(self):
        self.add_schedule()
        r = self.add_schedule()
        self.assertEqual(r.status_code, 200)               # form re-rendered with error
        self.assertIn("care_type", r.context["form"].errors)
        self.assertEqual(CareSchedule.objects.count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            CareSchedule.objects.create(plant=self.plant, care_type=self.water,
                                        start_datetime=timezone.now())

    def test_validation_errors(self):
        r = self.add_schedule(days=0)
        self.assertIn("repeat_interval_days", r.context["form"].errors)
        r = self.add_schedule(days=400)
        self.assertIn("repeat_interval_days", r.context["form"].errors)
        r = self.client.post(reverse("schedule_add", args=[self.plant.pk]),
                             {"care_type": self.water.pk, "start_datetime": ""})
        self.assertIn("start_datetime", r.context["form"].errors)
        r = self.client.post(reverse("schedule_add", args=[self.plant.pk]), {})
        self.assertIn("care_type", r.context["form"].errors)
        self.assertEqual(CareSchedule.objects.count(), 0)

    def test_inactive_care_type_is_not_offered(self):
        self.fert.is_active = False
        self.fert.save()
        r = self.add_schedule(care_type=self.fert)
        self.assertIn("care_type", r.context["form"].errors)

    def test_edit_moves_pending_task(self):
        self.add_schedule(days=2)
        s = CareSchedule.objects.get()
        new_start = timezone.now() + timedelta(days=5)
        self.client.post(reverse("schedule_edit", args=[s.pk]),
                         {"start_datetime": fmt(new_start), "repeat_interval_days": 7})
        s.refresh_from_db()
        self.assertEqual(s.repeat_interval_days, 7)
        self.assertEqual(s.tasks.count(), 1)
        self.assertEqual(fmt(s.tasks.get().due_datetime), fmt(new_start))

    def test_delete_schedule_removes_its_tasks(self):
        self.add_schedule()
        s = CareSchedule.objects.get()
        self.client.post(reverse("schedule_delete", args=[s.pk]))
        self.assertEqual(CareSchedule.objects.count(), 0)
        self.assertEqual(CareTask.objects.count(), 0)

    def test_deleting_plant_removes_history(self):
        self.add_schedule()
        self.client.post(reverse("plant_delete", args=[self.plant.pk]))
        self.assertEqual(CareTask.objects.count(), 0)

    def test_cannot_add_schedule_to_someone_elses_plant(self):
        bobs = Plant.objects.create(owner=self.bob, name="Cactus")
        r = self.client.get(reverse("schedule_add", args=[bobs.pk]))
        self.assertEqual(r.status_code, 404)


class TaskTests(CareBase):
    def make_task(self, days=None, due=None):
        self.add_schedule(days=days, start=due or timezone.now() + timedelta(hours=1))
        return CareTask.objects.get(status="PENDING")

    def test_done_on_one_time_schedule_creates_no_new_task(self):
        t = self.make_task()
        r = self.client.post(reverse("task_done", args=[t.pk]))
        self.assertRedirects(r, reverse("task_list"))
        t.refresh_from_db()
        self.assertEqual(t.status, "DONE")
        self.assertIsNotNone(t.completed_at)
        self.assertEqual(CareTask.objects.count(), 1)

    def test_recurring_done_and_skip_create_next_task(self):
        due = timezone.now() + timedelta(hours=1)
        t = self.make_task(days=3, due=due)
        self.client.post(reverse("task_done", args=[t.pk]))
        nxt = CareTask.objects.get(status="PENDING")
        self.assertEqual(nxt.due_datetime, t.due_datetime + timedelta(days=3))
        self.client.post(reverse("task_skip", args=[nxt.pk]))
        self.assertEqual(CareTask.objects.get(status="PENDING").due_datetime,
                         t.due_datetime + timedelta(days=6))
        self.assertEqual(CareTask.objects.filter(status="SKIPPED").count(), 1)

    def test_late_completion_records_missed_occurrences(self):
        t = self.make_task(days=2, due=timezone.now() - timedelta(days=5))
        self.client.post(reverse("task_done", args=[t.pk]))
        nxt = CareTask.objects.get(status="PENDING")
        self.assertGreater(nxt.due_datetime, timezone.now())
        self.assertEqual((nxt.due_datetime - t.due_datetime).days % 2, 0)
        missed = CareTask.objects.filter(status="MISSED").order_by("due_datetime")
        self.assertEqual(missed.count(), 2)
        self.assertTrue(all(m.due_datetime < timezone.now() for m in missed))
        self.assertTrue(all(m.completed_at is None for m in missed))

    def test_task_cannot_be_resolved_twice(self):
        t = self.make_task(days=3)
        self.client.post(reverse("task_done", args=[t.pk]))
        self.client.post(reverse("task_done", args=[t.pk]))
        self.assertEqual(CareTask.objects.filter(status="PENDING").count(), 1)
        self.assertEqual(CareTask.objects.filter(status="DONE").count(), 1)

    def test_resolve_requires_post(self):
        t = self.make_task()
        self.assertEqual(self.client.get(reverse("task_done", args=[t.pk])).status_code, 405)

    def test_other_users_task_is_off_limits(self):
        t = self.make_task()
        self.client.logout()
        self.client.login(username="bob", password=PW)
        self.assertEqual(self.client.post(reverse("task_done", args=[t.pk])).status_code, 404)
        t.refresh_from_db()
        self.assertEqual(t.status, "PENDING")
        self.assertNotContains(self.client.get(reverse("task_list")), "Monstera")

    def test_open_redirect_is_blocked(self):
        t = self.make_task()
        r = self.client.post(reverse("task_skip", args=[t.pk]), {"next": "https://evil.example/"})
        self.assertRedirects(r, reverse("task_list"))

    def test_task_list_filters(self):
        t = self.make_task(due=timezone.now() - timedelta(hours=2))
        self.assertContains(self.client.get(reverse("task_list"), {"status": "overdue"}), "Overdue")
        self.client.post(reverse("task_done", args=[t.pk]))
        self.assertContains(self.client.get(reverse("task_list"), {"status": "done"}), "Monstera")
        self.assertNotContains(self.client.get(reverse("task_list"), {"status": "pending"}), "Monstera")

    def test_only_one_pending_task_per_schedule_in_db(self):
        t = self.make_task()
        with self.assertRaises(IntegrityError), transaction.atomic():
            CareTask.objects.create(schedule=t.schedule, due_datetime=timezone.now())

    def test_admin_cannot_use_owner_pages(self):
        make_user("boss", CustomUser.Role.ADMIN)
        self.client.login(username="boss", password=PW)
        r = self.client.get(reverse("task_list"))
        self.assertRedirects(r, reverse("dashboard"), fetch_redirect_response=False)
