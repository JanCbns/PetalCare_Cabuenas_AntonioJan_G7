import io
import os
import re
from pathlib import Path

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from PIL import Image

from accounts.models import CustomUser
from care.tests import PW, make_user

BASE = Path(settings.BASE_DIR)
APP_DIRS = ("accounts", "care", "dashboard", "plants", "petalcare")


class SourceAuditTests(SimpleTestCase):
    def python_files(self):
        for app in APP_DIRS:
            for path in (BASE / app).rglob("*.py"):
                if "migrations" in path.parts or path.name.startswith("test"):
                    continue
                yield path

    def test_no_raw_sql_in_application_code(self):
        pattern = re.compile(r"\.raw\(|\.extra\(|cursor\(|RawSQL")
        for path in self.python_files():
            self.assertIsNone(pattern.search(path.read_text(encoding="utf-8")), path)

    def test_no_safe_filter_or_mark_safe(self):
        for path in (BASE / "templates").rglob("*.html"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("|safe", text, path)
            self.assertNotIn("autoescape off", text, path)
        for path in self.python_files():
            self.assertNotIn("mark_safe", path.read_text(encoding="utf-8"), path)

    def test_every_post_form_has_csrf_token(self):
        for path in (BASE / "templates").rglob("*.html"):
            text = path.read_text(encoding="utf-8")
            for form in re.findall(r"<form[^>]*method=\"post\"[^>]*>(.*?)</form>", text, re.S | re.I):
                self.assertIn("csrf_token", form, path)
            self.assertNotRegex(text, r"<form(?![^>]*method=)", path)

    def test_env_file_is_ignored_by_git(self):
        self.assertIn(".env", (BASE / ".gitignore").read_text(encoding="utf-8").splitlines())


class SettingsTests(SimpleTestCase):
    def test_secret_key_and_debug_come_from_environment(self):
        text = (BASE / "petalcare" / "settings.py").read_text(encoding="utf-8")
        self.assertIn('os.getenv("SECRET_KEY")', text)
        self.assertIn('env_bool("DEBUG"', text)
        self.assertNotRegex(text, r"SECRET_KEY\s*=\s*[\"']")

    def test_debug_is_off_while_testing(self):
        self.assertFalse(settings.DEBUG)

    def test_allowed_hosts_is_not_wildcard(self):
        self.assertNotIn("*", settings.ALLOWED_HOSTS)


class StandardFeatureRegressionTests(TestCase):
    def test_register_login_dashboard_profile_logout(self):
        r = self.client.post(reverse("signup"), {
            "username": "newbie", "first_name": "New", "last_name": "Bie",
            "email": "newbie@example.com", "contact_number": "09171234567",
            "password1": PW, "password2": PW})
        self.assertRedirects(r, reverse("login"))
        self.client.post(reverse("login"), {"username": "newbie", "password": PW})
        self.assertEqual(self.client.get(reverse("owner_dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("profile")).status_code, 200)
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.client.post(reverse("logout"))
        self.assertEqual(self.client.get(reverse("profile")).status_code, 302)

    def test_admin_gets_admin_dashboard(self):
        make_user("boss", CustomUser.Role.ADMIN)
        self.client.login(username="boss", password=PW)
        self.assertEqual(self.client.get(reverse("admin_dashboard")).status_code, 200)

    def test_profile_photo_larger_than_2mb_is_rejected(self):
        make_user("pic")
        self.client.login(username="pic", password=PW)
        buf = io.BytesIO()
        Image.frombytes("RGB", (900, 900), os.urandom(900 * 900 * 3)).save(buf, "PNG")
        big = SimpleUploadedFile("big.png", buf.getvalue(), content_type="image/png")
        self.assertGreater(len(buf.getvalue()), 2 * 1024 * 1024)
        r = self.client.post(reverse("profile_edit"), {
            "first_name": "P", "last_name": "C", "email": "pic@example.com",
            "contact_number": "", "profile_photo": big})
        self.assertEqual(r.status_code, 200)
        self.assertIn("profile_photo", r.context["form"].errors)
