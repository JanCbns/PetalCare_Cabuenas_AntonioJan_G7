from datetime import timedelta
from unittest import mock

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import CustomUser
from care.analytics import garden_summary
from care.forms import ScheduleForm
from care.models import MAX_MISSED_BACKFILL, CareSchedule, CareTask, CareType
from care.tests import PW, fmt, make_user
from plants.models import Plant


class CoreBase(TestCase):
    def setUp(self):
        self.alice = make_user("alice")
        self.bob = make_user("bob")
        self.water = CareType.objects.get(name="Watering")
        self.fert = CareType.objects.get(name="Fertilizing")
        self.plant = Plant.objects.create(owner=self.alice, name="Monstera")
        self.client.login(username="alice", password=PW)

    def schedule(self, plant=None, care_type=None, days=None, due=None):
        due = due or timezone.now() + timedelta(hours=2)
        s = CareSchedule.objects.create(plant=plant or self.plant,
                                        care_type=care_type or self.water,
                                        start_datetime=due, repeat_interval_days=days)
        t = CareTask.objects.create(schedule=s, due_datetime=due)
        return s, t


class TaskUndoTests(CoreBase):
    def test_undo_done_one_time_task(self):
        s, t = self.schedule()
        self.client.post(reverse("task_done", args=[t.pk]))
        r = self.client.post(reverse("task_undo", args=[t.pk]))
        self.assertRedirects(r, reverse("task_list"))
        t.refresh_from_db()
        self.assertEqual((t.status, t.completed_at), ("PENDING", None))

    def test_undo_skipped_recurring_task_removes_generated_tasks(self):
        s, t = self.schedule(days=3)
        self.client.post(reverse("task_skip", args=[t.pk]))
        self.assertEqual(s.tasks.count(), 2)
        self.client.post(reverse("task_undo", args=[t.pk]))
        self.assertEqual(s.tasks.count(), 1)
        t.refresh_from_db()
        self.assertEqual(t.status, "PENDING")

    def test_undo_removes_missed_occurrences_too(self):
        s, t = self.schedule(days=2, due=timezone.now() - timedelta(days=5))
        self.client.post(reverse("task_done", args=[t.pk]))
        self.assertEqual(s.tasks.filter(status="MISSED").count(), 2)
        self.client.post(reverse("task_undo", args=[t.pk]))
        self.assertEqual(s.tasks.count(), 1)
        self.assertEqual(s.tasks.get().status, "PENDING")

    def test_only_latest_recorded_task_can_be_undone(self):
        s, first = self.schedule(days=1, due=timezone.now() + timedelta(minutes=5))
        self.client.post(reverse("task_done", args=[first.pk]))
        second = s.tasks.get(status="PENDING")
        self.client.post(reverse("task_done", args=[second.pk]))
        self.client.post(reverse("task_undo", args=[first.pk]))
        first.refresh_from_db()
        self.assertEqual(first.status, "DONE")
        self.client.post(reverse("task_undo", args=[second.pk]))
        second.refresh_from_db()
        self.assertEqual(second.status, "PENDING")

    def test_pending_task_cannot_be_undone(self):
        s, t = self.schedule()
        r = self.client.post(reverse("task_undo", args=[t.pk]), follow=True)
        self.assertContains(r, "Only a recorded task can be undone.")

    def test_undo_button_only_on_latest_recorded_task(self):
        s, t = self.schedule()
        self.client.post(reverse("task_done", args=[t.pk]))
        r = self.client.get(reverse("task_list"), {"status": "done"})
        self.assertContains(r, reverse("task_undo", args=[t.pk]))


class MissedOccurrenceTests(CoreBase):
    def test_backfill_is_capped(self):
        s, t = self.schedule(days=1, due=timezone.now() - timedelta(days=300))
        self.client.post(reverse("task_done", args=[t.pk]))
        self.assertEqual(s.tasks.filter(status="MISSED").count(), MAX_MISSED_BACKFILL)
        self.assertGreater(s.tasks.get(status="PENDING").due_datetime, timezone.now())

    def test_missed_tasks_lower_on_time_rate(self):
        s, t = self.schedule(days=2, due=timezone.now() - timedelta(days=5))
        self.client.post(reverse("task_done", args=[t.pk]))
        g = garden_summary(self.alice)
        self.assertEqual((g["on_time"], g["denominator"]), (0, 3))

    def test_missed_filter_lists_missed_tasks(self):
        s, t = self.schedule(days=2, due=timezone.now() - timedelta(days=5))
        self.client.post(reverse("task_done", args=[t.pk]))
        r = self.client.get(reverse("task_list"), {"status": "missed"})
        self.assertEqual(len(r.context["tasks"]), 2)
        self.assertContains(r, "Missed")


class ValidationTests(CoreBase):
    def post_schedule(self, start):
        return self.client.post(reverse("schedule_add", args=[self.plant.pk]),
                                {"care_type": self.water.pk, "start_datetime": fmt(start)})

    def test_valid_schedule_is_saved(self):
        r = self.post_schedule(timezone.now() + timedelta(days=1))
        self.assertRedirects(r, reverse("plant_detail", args=[self.plant.pk]))
        self.assertEqual(CareSchedule.objects.count(), 1)

    def test_start_date_too_far_in_past_or_future_is_rejected(self):
        for start in (timezone.now() - timedelta(days=400), timezone.now() + timedelta(days=800)):
            r = self.post_schedule(start)
            self.assertIn("start_datetime", r.context["form"].errors)
        self.assertEqual(CareSchedule.objects.count(), 0)

    def test_garbage_input_is_rejected_not_crashing(self):
        r = self.client.post(reverse("schedule_add", args=[self.plant.pk]),
                             {"care_type": "abc", "start_datetime": "not-a-date",
                              "repeat_interval_days": "x"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.context["form"].errors), 3)

    def test_plant_notes_too_long_is_rejected(self):
        r = self.client.post(reverse("plant_add"), {"name": "Fern", "notes": "x" * 1001})
        self.assertIn("notes", r.context["form"].errors)
        self.assertFalse(Plant.objects.filter(name="Fern").exists())

    def test_double_submit_does_not_create_duplicates(self):
        data = {"name": "Fern", "species": "Pteridophyta"}
        self.client.post(reverse("plant_add"), data)
        r = self.client.post(reverse("plant_add"), data)
        self.assertIn("name", r.context["form"].errors)
        self.assertEqual(Plant.objects.filter(name="Fern").count(), 1)

    def test_success_and_error_messages_are_shown(self):
        r = self.client.post(reverse("plant_add"), {"name": "Fern"}, follow=True)
        self.assertContains(r, "Fern was added to your garden.")
        r = self.client.post(reverse("plant_add"), {"name": ""})
        self.assertContains(r, "Please fix the errors below.")

    def test_schedule_save_is_atomic(self):
        form = ScheduleForm({"care_type": self.water.pk,
                             "start_datetime": fmt(timezone.now() + timedelta(days=1))},
                            plant=self.plant)
        self.assertTrue(form.is_valid())
        with mock.patch.object(CareTask.objects, "create", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                form.save()
        self.assertEqual(CareSchedule.objects.count(), 0)


class AccessControlTests(CoreBase):
    def setUp(self):
        super().setUp()
        self.s, self.t = self.schedule()
        self.client.logout()

    def targets(self):
        return [
            ("get", "plant_detail", [self.plant.pk]),
            ("get", "plant_edit", [self.plant.pk]),
            ("get", "plant_delete", [self.plant.pk]),
            ("post", "plant_edit", [self.plant.pk]),
            ("post", "plant_delete", [self.plant.pk]),
            ("get", "schedule_add", [self.plant.pk]),
            ("get", "schedule_edit", [self.s.pk]),
            ("get", "schedule_delete", [self.s.pk]),
            ("post", "schedule_delete", [self.s.pk]),
            ("post", "task_done", [self.t.pk]),
            ("post", "task_skip", [self.t.pk]),
            ("post", "task_undo", [self.t.pk]),
        ]

    def test_login_required_for_every_core_view(self):
        urls = [("get", "plant_list", []), ("get", "plant_add", []), ("get", "task_list", []),
                ("get", "owner_dashboard", []), ("get", "profile", []), ("get", "profile_edit", [])]
        for method, name, args in urls + self.targets():
            r = getattr(self.client, method)(reverse(name, args=args))
            self.assertEqual(r.status_code, 302, (method, name))
            self.assertIn("/accounts/login/", r.url, (method, name))

    def test_other_users_cannot_reach_records_by_changing_the_id(self):
        self.client.login(username="bob", password=PW)
        for method, name, args in self.targets():
            r = getattr(self.client, method)(reverse(name, args=args))
            self.assertEqual(r.status_code, 404, (method, name))
        self.assertTrue(Plant.objects.filter(pk=self.plant.pk).exists())
        self.assertTrue(CareSchedule.objects.filter(pk=self.s.pk).exists())
        self.t.refresh_from_db()
        self.assertEqual(self.t.status, "PENDING")

    def test_admin_cannot_open_owner_pages(self):
        make_user("boss", CustomUser.Role.ADMIN)
        self.client.login(username="boss", password=PW)
        for name in ("plant_list", "plant_add", "task_list", "owner_dashboard"):
            r = self.client.get(reverse(name))
            self.assertRedirects(r, reverse("dashboard"), fetch_redirect_response=False)

    def test_task_actions_reject_get(self):
        self.client.login(username="alice", password=PW)
        for name in ("task_done", "task_skip", "task_undo"):
            self.assertEqual(self.client.get(reverse(name, args=[self.t.pk])).status_code, 405)
        self.t.refresh_from_db()
        self.assertEqual(self.t.status, "PENDING")

    def test_delete_pages_ask_for_confirmation_before_deleting(self):
        self.client.login(username="alice", password=PW)
        r = self.client.get(reverse("plant_delete", args=[self.plant.pk]))
        self.assertContains(r, "csrfmiddlewaretoken")
        self.assertTrue(Plant.objects.filter(pk=self.plant.pk).exists())
        r = self.client.get(reverse("schedule_delete", args=[self.s.pk]))
        self.assertContains(r, "csrfmiddlewaretoken")
        self.assertTrue(CareSchedule.objects.filter(pk=self.s.pk).exists())

    def test_post_without_csrf_token_is_rejected(self):
        strict = Client(enforce_csrf_checks=True)
        strict.login(username="alice", password=PW)
        r = strict.post(reverse("task_done", args=[self.t.pk]))
        self.assertEqual(r.status_code, 403)
        self.assertContains(r, "Request rejected", status_code=403)
        self.t.refresh_from_db()
        self.assertEqual(self.t.status, "PENDING")

    def test_open_redirect_is_blocked(self):
        self.client.login(username="alice", password=PW)
        for i, bad in enumerate(("https://evil.example/", "//evil.example/", "javascript:alert(1)")):
            s, t = self.schedule(plant=Plant.objects.create(owner=self.alice, name=f"plant {i}"))
            r = self.client.post(reverse("task_done", args=[t.pk]), {"next": bad})
            self.assertRedirects(r, reverse("task_list"), fetch_redirect_response=False)
        s, t = self.schedule(plant=Plant.objects.create(owner=self.alice, name="ok"))
        r = self.client.post(reverse("task_done", args=[t.pk]), {"next": "/plants/"})
        self.assertRedirects(r, "/plants/", fetch_redirect_response=False)

@override_settings(DEBUG=False)
class ErrorPageTests(CoreBase):
    def test_missing_records_show_custom_404(self):
        for url in (reverse("plant_detail", args=[999999]),
                    reverse("plant_detail", args=[10 ** 30]),
                    "/plants/abc/", "/no/such/page/"):
            r = self.client.get(url)
            self.assertContains(r, "Page not found", status_code=404)
            self.assertNotContains(r, "Traceback", status_code=404)

    def test_server_error_shows_custom_500(self):
        self.client.raise_request_exception = False
        with mock.patch("dashboard.views.dashboard_stats", side_effect=RuntimeError("boom")):
            r = self.client.get(reverse("owner_dashboard"))
        self.assertContains(r, "Something went wrong", status_code=500)
        self.assertNotContains(r, "RuntimeError", status_code=500)

    def test_invalid_page_number_does_not_crash(self):
        for page in ("abc", "999", "-1", "0"):
            self.assertEqual(self.client.get(reverse("task_list"), {"page": page}).status_code, 200)
