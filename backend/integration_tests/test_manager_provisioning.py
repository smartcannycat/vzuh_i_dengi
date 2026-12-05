from io import StringIO
from secrets import token_urlsafe
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, TestCase

from backend.catalog.models import Branch
from backend.storage.models import BranchManager


class ManagerProvisioningTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for code in ("center", "west", "east"):
            Branch.objects.create(code=code, name=code.capitalize())
        Branch.objects.create(code="closed", name="Closed", is_active=False)

    def setUp(self):
        self.username = "manager-pilot"
        self.password = token_urlsafe(24)

    def provision(self, *branches, passwords=None):
        args = [self.username]
        for branch in branches:
            args.extend(("--branch", branch))
        stdout = StringIO()
        with patch(
            "backend.storage.management.commands.create_manager.getpass",
            side_effect=(self.password, self.password)
            if passwords is None
            else passwords,
        ):
            call_command("create_manager", *args, stdout=stdout)
        return stdout.getvalue()

    def test_create_manager_and_sign_in_with_only_assigned_branches(self):
        self.assertNotIn(self.password, self.provision("west", "center", "west"))
        user = get_user_model().objects.get(username=self.username)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertNotEqual(user.password, self.password)
        self.assertEqual(BranchManager.objects.filter(user=user).count(), 2)

        client = Client(enforce_csrf_checks=True)
        client.get("/api/v1/session")
        response = client.post(
            "/api/v1/session/login",
            {"username": self.username, "password": self.password},
            content_type="application/json",
            headers={"X-CSRFToken": client.cookies["csrftoken"].value},
        )
        self.assertEqual(response.status_code, 200)
        self.assertCountEqual(
            [branch["branch_id"] for branch in response.json()["branches"]],
            ["center", "west"],
        )
        allowed = client.get("/api/v1/branches/center/plan")
        self.assertEqual(
            (allowed.status_code, allowed.json()["code"]), (409, "plan_not_ready")
        )
        denied = client.get("/api/v1/branches/east/plan")
        self.assertEqual(
            (denied.status_code, denied.json()["code"]), (403, "branch_access_denied")
        )

    def test_reject_invalid_branches_without_creating_an_account(self):
        for branch in ("unknown", "closed"):
            with self.subTest(branch=branch):
                with self.assertRaisesRegex(
                    CommandError, f"inactive branches \\({branch}\\)"
                ):
                    self.provision("center", branch)
                self.assertFalse(
                    get_user_model().objects.filter(username=self.username).exists()
                )
                self.assertFalse(BranchManager.objects.exists())

    def test_reject_duplicate_username_without_changing_assignments_or_password(self):
        self.provision("center")
        user = get_user_model().objects.get(username=self.username)
        original_hash = user.password
        new_password = token_urlsafe(24)
        with self.assertRaisesRegex(CommandError, "username already exists"):
            self.provision("east", passwords=(new_password, new_password))
        user.refresh_from_db()
        self.assertEqual(user.password, original_hash)
        self.assertEqual(
            list(
                BranchManager.objects.filter(user=user).values_list(
                    "branch_id", flat=True
                )
            ),
            ["center"],
        )

    def test_reject_weak_password_and_mismatched_confirmation(self):
        with self.assertRaisesRegex(CommandError, "too common"):
            self.provision("center", passwords=("password", "password"))
        with self.assertRaisesRegex(CommandError, "Passwords do not match"):
            self.provision("center", passwords=(self.password, token_urlsafe(24)))
        self.assertFalse(
            get_user_model().objects.filter(username=self.username).exists()
        )
