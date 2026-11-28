from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import CustomUser
from care.analytics import garden_summary
from care.models import CareSchedule, CareTask, CareType
from plants.models import Plant

PW = "Str0ng-pass!"


def make_user(username, role=CustomUser.Role.PLANT_OWNER):
    return CustomUser.objects.create_user(
        username=username, email=f"{username}@example.com", password=PW, role=role)


class DashboardTests(TestCase):
    def setUp(self):
        self.alice, self.bob = make_user("alice"), make_user("bob")
        self.types = {c.name: c for c in CareType.objects.all()}
        self.client.login(username="alice", password=PW)

    def task(self, owner, name, care, due, status="PENDING", completed=None):
        plant, _ = Plant.objects.get_or_create(owner=owner, name=name)
        sched, _ = CareSchedule.objects.get_or_create(
            plant=plant, care_type=self.types[care], defaults={"start_datetime": due})
        return CareTask.objects.create(schedule=sched, due_datetime=due,
                                       status=status, completed_at=completed)

    def test_owner_dashboard_counts_only_own_tasks(self):
        now = timezone.now()
        self.task(self.alice, "Fern", "Watering", now - timedelta(days=1))          # overdue
        self.task(self.alice, "Fern", "Fertilizing", now + timedelta(minutes=5))    # due today*
        self.task(self.alice, "Aloe", "Watering", now + timedelta(days=3))          # upcoming
        self.task(self.bob, "Cactus", "Watering", now - timedelta(days=1))          # not mine
        r = self.client.get(reverse("owner_dashboard"))
        self.assertEqual(r.context["total_plants"], 2)
        self.assertEqual(r.context["overdue"], 1)
        self.assertEqual(len(r.context["upcoming"]), 3)
        self.assertEqual(r.context["upcoming"][0].schedule.plant.name, "Fern")

    def test_upcoming_is_limited_to_seven(self):
        now = timezone.now()
        for i in range(9):
            self.task(self.alice, f"P{i}", "Watering", now + timedelta(days=i + 1))
        self.assertEqual(len(self.client.get(reverse("owner_dashboard")).context["upcoming"]), 7)

    def test_empty_dashboard(self):
        r = self.client.get(reverse("owner_dashboard"))
        self.assertContains(r, "Add your first plant")
        self.assertEqual((r.context["due_today"], r.context["overdue"]), (0, 0))

    def test_role_based_dashboards(self):
        self.assertRedirects(self.client.get(reverse("dashboard")),
                             reverse("owner_dashboard"), fetch_redirect_response=False)
        self.assertRedirects(self.client.get(reverse("admin_dashboard")),
                             reverse("dashboard"), fetch_redirect_response=False)
        make_user("boss", CustomUser.Role.ADMIN)
        self.client.login(username="boss", password=PW)
        r = self.client.get(reverse("admin_dashboard"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("total_plants", r.context)
        self.assertRedirects(self.client.get(reverse("owner_dashboard")),
                             reverse("dashboard"), fetch_redirect_response=False)


class GardenSummaryTests(TestCase):
    def setUp(self):
        self.alice = make_user("alice")
        self.types = {c.name: c for c in CareType.objects.all()}
        self.plant = Plant.objects.create(owner=self.alice, name="Fern")
        self.client.login(username="alice", password=PW)

    def make(self, care, due, status, completed=None):
        s, _ = CareSchedule.objects.get_or_create(
            plant=self.plant, care_type=self.types[care], defaults={"start_datetime": due})
        return CareTask.objects.create(schedule=s, due_datetime=due, status=status,
                                       completed_at=completed)

    def test_empty_summary(self):
        g = garden_summary(self.alice)
        self.assertEqual((g["rate"], g["total_done"], g["breakdown"]), (0, 0, []))
        self.assertEqual(len(g["weekly"]), 7)

    def test_rate_breakdown_and_weekly(self):
        now = timezone.now()
        self.make("Watering", now - timedelta(hours=5), "DONE", now - timedelta(hours=6))   # on time
        self.make("Fertilizing", now - timedelta(hours=5), "DONE", now - timedelta(hours=1))  # late
        self.make("Repotting", now - timedelta(days=1), "SKIPPED", now)
        self.make("Watering", now - timedelta(days=2), "PENDING")                            # overdue
        g = garden_summary(self.alice)
        self.assertEqual((g["on_time"], g["denominator"], g["rate"]), (1, 4, 25))
        self.assertEqual({s["label"]: s["value"] for s in g["breakdown"]},
                         {"Watering": 1, "Fertilizing": 1})
        self.assertEqual(g["weekly"][-1]["count"], 2)
        self.assertEqual(g["weekly_total"], 2)

    def test_summary_ignores_other_users(self):
        bob = make_user("bob")
        p = Plant.objects.create(owner=bob, name="Cactus")
        s = CareSchedule.objects.create(plant=p, care_type=self.types["Watering"],
                                        start_datetime=timezone.now())
        CareTask.objects.create(schedule=s, due_datetime=timezone.now(), status="DONE",
                                completed_at=timezone.now())
        self.assertEqual(garden_summary(self.alice)["total_done"], 0)

    def test_profile_page_shows_garden_summary(self):
        now = timezone.now()
        self.make("Watering", now - timedelta(hours=2), "DONE", now - timedelta(hours=3))
        r = self.client.get(reverse("profile"))
        self.assertContains(r, "Garden summary")
        self.assertContains(r, "100%")

    def test_admin_profile_has_no_garden_summary(self):
        make_user("boss", CustomUser.Role.ADMIN)
        self.client.login(username="boss", password=PW)
        self.assertNotContains(self.client.get(reverse("profile")), "Garden summary")

    def test_profile_edit_form_works(self):
        r = self.client.get(reverse("profile_edit"))
        self.assertContains(r, "<form")
        r = self.client.post(reverse("profile_edit"), {
            "first_name": "Al", "last_name": "Ice", "email": "al@example.com",
            "contact_number": "09171234567"})
        self.assertRedirects(r, reverse("profile"))
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.first_name, "Al")
        r = self.client.post(reverse("profile_edit"), {
            "first_name": "Al", "last_name": "Ice", "email": "al@example.com",
            "contact_number": "abc"})
        self.assertEqual(r.status_code, 200)
