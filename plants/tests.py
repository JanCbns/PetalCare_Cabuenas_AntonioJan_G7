from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import CustomUser
from .models import Plant, MAX_PLANTS_PER_USER


def make_user(username, role=CustomUser.Role.PLANT_OWNER):
    return CustomUser.objects.create_user(
        username=username, email=f"{username}@example.com",
        password="Str0ng-pass!", role=role)


class PlantCrudTests(TestCase):
    def setUp(self):
        self.alice = make_user("alice")
        self.bob = make_user("bob")
        self.client.login(username="alice", password="Str0ng-pass!")

    def test_login_required(self):
        self.client.logout()
        r = self.client.get(reverse("plant_list"))
        self.assertEqual(r.status_code, 302)
        self.assertIn("/accounts/login/", r.url)

    def test_create_links_plant_to_logged_in_user(self):
        r = self.client.post(reverse("plant_add"), {"name": "Monstera", "species": "Deliciosa"})
        plant = Plant.objects.get(name="Monstera")
        self.assertEqual(plant.owner, self.alice)
        self.assertRedirects(r, reverse("plant_detail", args=[plant.pk]))

    def test_name_required_and_future_date_rejected(self):
        r = self.client.post(reverse("plant_add"), {"name": ""})
        self.assertFormError(r.context["form"], "name", "This field is required.")
        tomorrow = timezone.localdate() + timedelta(days=1)
        r = self.client.post(reverse("plant_add"), {"name": "Fern", "date_acquired": tomorrow})
        self.assertIn("date_acquired", r.context["form"].errors)
        self.assertEqual(Plant.objects.count(), 0)

    def test_duplicate_name_is_case_insensitive_per_owner(self):
        Plant.objects.create(owner=self.alice, name="Fern")
        r = self.client.post(reverse("plant_add"), {"name": "fern"})
        self.assertIn("name", r.context["form"].errors)
        Plant.objects.create(owner=self.bob, name="Fern")  # other owner is fine

    def test_fifty_plant_limit(self):
        Plant.objects.bulk_create(
            [Plant(owner=self.alice, name=f"P{i}") for i in range(MAX_PLANTS_PER_USER)])
        r = self.client.post(reverse("plant_add"), {"name": "One too many"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(Plant.objects.filter(owner=self.alice).count(), MAX_PLANTS_PER_USER)

    def test_users_cannot_touch_each_others_plants(self):
        bobs = Plant.objects.create(owner=self.bob, name="Cactus")
        for name in ("plant_detail", "plant_edit", "plant_delete"):
            self.assertEqual(self.client.get(reverse(name, args=[bobs.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("plant_delete", args=[bobs.pk])).status_code, 404)
        self.assertTrue(Plant.objects.filter(pk=bobs.pk).exists())

    def test_list_only_shows_own_plants_and_search_works(self):
        Plant.objects.create(owner=self.alice, name="Pothos", species="Epipremnum")
        Plant.objects.create(owner=self.bob, name="Bobs Plant")
        r = self.client.get(reverse("plant_list"))
        self.assertContains(r, "Pothos")
        self.assertNotContains(r, "Bobs Plant")
        self.assertContains(self.client.get(reverse("plant_list"), {"q": "epip"}), "Pothos")
        self.assertNotContains(self.client.get(reverse("plant_list"), {"q": "zzz"}), "Pothos")

    def test_update_and_delete(self):
        p = Plant.objects.create(owner=self.alice, name="Aloe")
        self.client.post(reverse("plant_edit", args=[p.pk]), {"name": "Aloe Vera"})
        p.refresh_from_db()
        self.assertEqual(p.name, "Aloe Vera")
        self.client.post(reverse("plant_delete", args=[p.pk]))
        self.assertFalse(Plant.objects.filter(pk=p.pk).exists())

    def test_admin_role_is_redirected_away(self):
        make_user("boss", CustomUser.Role.ADMIN)
        self.client.login(username="boss", password="Str0ng-pass!")
        r = self.client.get(reverse("plant_list"))
        self.assertRedirects(r, reverse("dashboard"), fetch_redirect_response=False)
