from django.test import TestCase
from django.urls import reverse

from .models import CustomUser

PW = "Str0ng-pass!"


class StandardFeatureTests(TestCase):
    def test_registration_creates_plant_owner(self):
        r = self.client.post(reverse("signup"), {
            "username": "newbie", "first_name": "New", "last_name": "Bie",
            "email": "newbie@example.com", "contact_number": "09171234567",
            "password1": PW, "password2": PW})
        self.assertRedirects(r, reverse("login"))
        self.assertEqual(CustomUser.objects.get(username="newbie").role, "PLANT_OWNER")

    def test_registration_rejects_duplicate_email_and_weak_password(self):
        CustomUser.objects.create_user("a", "a@example.com", PW)
        r = self.client.post(reverse("signup"), {
            "username": "b", "first_name": "B", "last_name": "B", "email": "A@example.com",
            "password1": "123", "password2": "123"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("email", r.context["form"].errors)
        self.assertIn("password2", r.context["form"].errors)

    def test_login_logout_flow(self):
        CustomUser.objects.create_user("a", "a@example.com", PW)
        r = self.client.post(reverse("login"), {"username": "a", "password": PW})
        self.assertRedirects(r, reverse("dashboard"), fetch_redirect_response=False)
        self.client.post(reverse("logout"))
        self.assertEqual(self.client.get(reverse("owner_dashboard")).status_code, 302)

    def test_bad_login_shows_error(self):
        r = self.client.post(reverse("login"), {"username": "x", "password": "y"})
        self.assertContains(r, "Invalid username or password.")

    def test_superuser_is_forced_to_admin_role(self):
        u = CustomUser.objects.create_superuser("root", "root@example.com", PW)
        self.assertEqual(u.role, "ADMIN")
