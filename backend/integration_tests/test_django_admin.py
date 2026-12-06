"""Integration tests for Django Admin routing, access control, and static assets."""

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase


class DjangoAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user_model = get_user_model()
        cls.superuser = user_model.objects.create_superuser(
            username="root-admin",
            email="root-admin@example.com",
            password="strong-admin-password-123",
        )
        cls.staff_forbidden = user_model.objects.create_user(
            username="plain-user",
            password="plain-user-password-123",
        )

    def test_admin_requires_staff_and_serves_registered_models(self):
        anon = self.client.get("/admin/")
        self.assertEqual(anon.status_code, 302)
        self.assertIn("/admin/login/", anon["Location"])

        self.client.force_login(self.staff_forbidden)
        denied = self.client.get("/admin/")
        self.assertEqual(denied.status_code, 302)
        self.assertIn("/admin/login/", denied["Location"])

        self.client.force_login(self.superuser)
        index = self.client.get("/admin/")
        self.assertEqual(index.status_code, 200)
        body = index.content.decode()
        self.assertIn("FreshCore", body)
        self.assertIn("/admin/catalog/branch/", body)
        self.assertIn("/admin/storage/order/", body)
        self.assertIn("/admin/planning/dailyplan/", body)

        call_command("collectstatic", interactive=False, verbosity=0)
        css = self.client.get("/static/admin/css/base.css")
        self.assertEqual(css.status_code, 200)
